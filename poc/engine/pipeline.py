"""Liveroom PoC playout engine.

One always-running GStreamer pipeline per channel:

    slate (generator, z-order 0)  ─┐
    live source branches (hot)    ─┼─► compositor ─► overlays ─► x264 ─► mpegtsmux ─► srtsink
    file source branch (on take)  ─┘      audiomixer ──────────► aac ──┘

Switching = flipping alpha (video) + volume (audio) on the mixer pads, so the
encoded output stream is continuous: no disconnects, no timestamp resets.

Source semantics (mirrors real playout):
  * "live" sources (srt://, rtmp://) attach when registered and stay hot,
    so a TAKE to them is instant.
  * "file" sources (file://) roll from the start on TAKE — like a clip player.
    On EOS the engine automatically returns to slate and detaches the clip.
"""

import logging
import threading
from dataclasses import dataclass, field
from typing import Callable, Dict, Optional

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst  # noqa: E402

log = logging.getLogger("playout")

MIXER_LATENCY_NS = 200 * Gst.MSECOND


@dataclass
class Source:
    id: str
    uri: str
    name: str
    kind: str  # "live" | "file"
    # runtime state
    branch: Optional[Gst.Bin] = None
    comp_pad: Optional[Gst.Pad] = None
    amix_pad: Optional[Gst.Pad] = None
    linked_video: bool = False
    linked_audio: bool = False
    state: str = "registered"  # registered | attaching | ready | on_air | ended
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)


class PlayoutEngine:
    def __init__(
        self,
        output_uri: str,
        width: int = 1280,
        height: int = 720,
        fps: int = 25,
        video_bitrate_kbps: int = 3000,
    ):
        Gst.init(None)
        self.output_uri = output_uri
        self.width = width
        self.height = height
        self.fps = fps
        self.video_bitrate_kbps = video_bitrate_kbps

        self.sources: Dict[str, Source] = {}
        self.program: str = "slate"
        self._lock = threading.RLock()

        self._loop = GLib.MainLoop()
        self._loop_thread: Optional[threading.Thread] = None

        self._build_core()

    # ------------------------------------------------------------------ core

    def _build_core(self):
        self.pipeline = Gst.Pipeline.new("playout")

        def make(factory, name, **props):
            el = Gst.ElementFactory.make(factory, name)
            if el is None:
                raise RuntimeError(f"missing GStreamer element: {factory}")
            for k, v in props.items():
                el.set_property(k.replace("_", "-"), v)
            self.pipeline.add(el)
            return el

        vcaps = Gst.Caps.from_string(
            f"video/x-raw,format=I420,width={self.width},height={self.height},"
            f"framerate={self.fps}/1,pixel-aspect-ratio=1/1"
        )
        acaps = Gst.Caps.from_string("audio/x-raw,format=S16LE,rate=48000,channels=2,layout=interleaved")
        self._vcaps, self._acaps = vcaps, acaps

        # --- mixing bus ---------------------------------------------------
        self.compositor = make("compositor", "vmix", latency=MIXER_LATENCY_NS)
        self.audiomixer = make("audiomixer", "amix", latency=MIXER_LATENCY_NS)

        vmixcaps = make("capsfilter", "vmixcaps", caps=vcaps)
        amixcaps = make("capsfilter", "amixcaps", caps=acaps)

        # --- overlays -----------------------------------------------------
        self.bug = make(
            "textoverlay", "bug",
            text="", silent=True, valignment="top", halignment="right",
            font_desc="Sans Bold 24", shaded_background=True, xpad=40, ypad=30,
        )
        self.ticker = make(
            "textoverlay", "ticker",
            text="", silent=True, valignment="bottom", halignment="center",
            font_desc="Sans Bold 22", shaded_background=True, ypad=20,
        )

        # --- encode + mux + output ----------------------------------------
        venc_q = make("queue", "venc_q")
        venc = make(
            "x264enc", "venc",
            tune="zerolatency", speed_preset="veryfast",
            bitrate=self.video_bitrate_kbps, key_int_max=self.fps * 2,
            bframes=0,
        )
        vparse = make("h264parse", "vparse", config_interval=-1)
        aenc_q = make("queue", "aenc_q")
        aenc_conv = make("audioconvert", "aenc_conv")  # avenc_aac wants F32LE
        aenc = make("avenc_aac", "aenc", bitrate=128000)
        aparse = make("aacparse", "aparse")
        # alignment=7 packs 7 TS packets per buffer -> ideal SRT payload (1316 B)
        mux = make("mpegtsmux", "mux", alignment=7)
        out_q = make("queue", "out_q")
        if self.output_uri.startswith("udp://"):
            # default posture: hand the TS to a local srt-live-transmit relay
            # (or straight to MediaConnect) over UDP. Keeps the SRT server out
            # of this process — libsrt's accept path is not safe under every
            # host runtime (segfaults observed with uvicorn's signal setup).
            from urllib.parse import urlparse

            u = urlparse(self.output_uri)
            self.sink = make("udpsink", "out", host=u.hostname or "127.0.0.1",
                             port=u.port or 10000, sync=False)
        elif self.output_uri.startswith("srt://"):
            self.sink = make("srtsink", "out", uri=self.output_uri, wait_for_connection=False)
        elif self.output_uri.startswith("rtmp://"):
            raise NotImplementedError(
                "RTMP output needs flvmux instead of mpegtsmux; PoC ships SRT — "
                "point your transcoder at the srt:// listener"
            )
        else:
            self.sink = make("filesink", "out", location=self.output_uri)

        assert self.compositor.link(vmixcaps)
        assert vmixcaps.link(self.bug)
        assert self.bug.link(self.ticker)
        assert self.ticker.link(venc_q)
        assert venc_q.link(venc)
        assert venc.link(vparse)
        assert vparse.link(mux)

        assert self.audiomixer.link(amixcaps)
        assert amixcaps.link(aenc_q)
        assert aenc_q.link(aenc_conv)
        assert aenc_conv.link(aenc)
        assert aenc.link(aparse)
        assert aparse.link(mux)

        assert mux.link(out_q)
        assert out_q.link(self.sink)

        # --- slate (always-on bottom layer) -------------------------------
        self._build_slate()

        bus = self.pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message", self._on_bus_message)

    def _build_slate(self):
        b = Gst.parse_bin_from_description(
            "videotestsrc is-live=true pattern=smpte name=sv ! "
            f"video/x-raw,width={self.width},height={self.height},framerate={self.fps}/1 ! "
            "textoverlay text=\"LIVEROOM SLATE\" font-desc=\"Sans Bold 48\" "
            " valignment=center halignment=center shaded-background=true ! "
            "queue name=svq "
            "audiotestsrc is-live=true wave=silence name=sa ! "
            "audio/x-raw,format=S16LE,rate=48000,channels=2 ! queue name=saq",
            False,
        )
        b.set_name("slate_branch")
        self.pipeline.add(b)

        vq = b.get_by_name("svq")
        aq = b.get_by_name("saq")
        vpad = self.compositor.request_pad_simple("sink_%u")
        apad = self.audiomixer.request_pad_simple("sink_%u")
        vpad.set_property("zorder", 0)
        vpad.set_property("alpha", 1.0)
        apad.set_property("volume", 1.0)

        Gst.Element.link_pads(vq, "src", self.compositor, vpad.get_name())
        Gst.Element.link_pads(aq, "src", self.audiomixer, apad.get_name())

        slate = Source(id="slate", uri="generator://slate", name="Slate / Filler", kind="live")
        slate.branch, slate.comp_pad, slate.amix_pad = b, vpad, apad
        slate.linked_video = slate.linked_audio = True
        slate.state = "on_air"
        self.sources["slate"] = slate

    # ----------------------------------------------------------------- glib

    def start(self):
        self._loop_thread = threading.Thread(target=self._loop.run, daemon=True, name="glib-loop")
        self._loop_thread.start()
        ret = self.pipeline.set_state(Gst.State.PLAYING)
        if ret == Gst.StateChangeReturn.FAILURE:
            raise RuntimeError("pipeline failed to start")
        log.info("pipeline PLAYING, output -> %s", self.output_uri)

    def stop(self):
        self.pipeline.set_state(Gst.State.NULL)
        self._loop.quit()

    def _in_glib(self, fn: Callable, *args):
        """Run fn on the GLib main loop and wait for it (pipeline surgery must
        not race the streaming threads)."""
        done = threading.Event()
        box = {}

        def wrapper():
            try:
                box["r"] = fn(*args)
            except Exception as e:  # noqa: BLE001
                box["e"] = e
            done.set()
            return False

        GLib.idle_add(wrapper)
        if not done.wait(timeout=10):
            raise TimeoutError("GLib main loop did not respond")
        if "e" in box:
            raise box["e"]
        return box.get("r")

    # -------------------------------------------------------------- sources

    def add_source(self, sid: str, uri: str, name: Optional[str] = None) -> dict:
        with self._lock:
            if sid in self.sources:
                raise ValueError(f"source '{sid}' already exists")
            kind = "file" if uri.startswith("file://") else "live"
            src = Source(id=sid, uri=uri, name=name or sid, kind=kind)
            self.sources[sid] = src
        if kind == "live":
            # live feeds stay hot so TAKE is instant
            self._in_glib(self._attach_branch, src)
        return self.describe(src)

    def remove_source(self, sid: str):
        with self._lock:
            src = self.sources.get(sid)
            if not src or sid == "slate":
                raise ValueError(f"cannot remove '{sid}'")
            if self.program == sid:
                self.take("slate")
            self.sources.pop(sid)
        if src.branch is not None:
            self._in_glib(self._detach_branch, src)

    def take(self, sid: str) -> dict:
        with self._lock:
            src = self.sources.get(sid)
            if not src:
                raise ValueError(f"unknown source '{sid}'")
            previous = self.program
            if previous == sid and src.state == "on_air":
                return self.status()

            if src.kind == "file":
                # clip player semantics: (re)roll from the start
                if src.branch is not None:
                    self._in_glib(self._detach_branch, src)
                self._in_glib(self._attach_branch, src)
            elif src.branch is None:
                self._in_glib(self._attach_branch, src)

            self.program = sid
            self._in_glib(self._switch_to, src)

            prev = self.sources.get(previous)
            if prev and prev.kind == "file" and prev.branch is not None and previous != sid:
                # a clip that leaves program is despooled
                self._in_glib(self._detach_branch, prev)
                prev.state = "registered"
            return self.status()

    def set_overlay(self, ticker: Optional[str] = None, bug: Optional[str] = None,
                    ticker_off: bool = False, bug_off: bool = False) -> dict:
        def apply():
            if ticker is not None:
                self.ticker.set_property("text", "  " + ticker + "  ")
                self.ticker.set_property("silent", False)
            if ticker_off:
                self.ticker.set_property("silent", True)
            if bug is not None:
                self.bug.set_property("text", " " + bug + " ")
                self.bug.set_property("silent", False)
            if bug_off:
                self.bug.set_property("silent", True)

        self._in_glib(apply)
        return self.status()

    # ------------------------------------------------- pipeline surgery ----

    def _running_time(self) -> int:
        clock = self.pipeline.get_clock()
        if clock is None:
            return 0
        return clock.get_time() - self.pipeline.get_base_time()

    def _attach_branch(self, src: Source):
        """Build decode+conform branch for a source and wire it to the mixers
        (invisible: alpha=0 / volume=0) while the pipeline keeps running."""
        log.info("attach %s (%s)", src.id, src.uri)
        src.state = "attaching"

        b = Gst.Bin.new(f"branch_{src.id}")

        dec = Gst.ElementFactory.make("uridecodebin", f"dec_{src.id}")
        dec.set_property("uri", src.uri)

        vchain = Gst.parse_bin_from_description(
            "queue max-size-time=2000000000 max-size-buffers=0 max-size-bytes=0 ! "
            "videoconvert ! videoscale ! videorate ! "
            f"video/x-raw,format=I420,width={self.width},height={self.height},"
            f"framerate={self.fps}/1,pixel-aspect-ratio=1/1 ! "
            "queue", True,
        )
        vchain.set_name(f"vchain_{src.id}")
        achain = Gst.parse_bin_from_description(
            "queue max-size-time=2000000000 max-size-buffers=0 max-size-bytes=0 ! "
            "audioconvert ! audioresample ! "
            "audio/x-raw,format=S16LE,rate=48000,channels=2 ! queue", True,
        )
        achain.set_name(f"achain_{src.id}")

        b.add(dec)
        b.add(vchain)
        b.add(achain)
        b.add_pad(Gst.GhostPad.new("vsrc", vchain.get_static_pad("src")))
        b.add_pad(Gst.GhostPad.new("asrc", achain.get_static_pad("src")))

        dec.connect("pad-added", self._on_decode_pad, src, vchain, achain)

        self.pipeline.add(b)
        src.branch = b

        # mixer pads, invisible until TAKE
        vpad = self.compositor.request_pad_simple("sink_%u")
        apad = self.audiomixer.request_pad_simple("sink_%u")
        vpad.set_property("alpha", 0.0)
        vpad.set_property("zorder", 10)
        apad.set_property("volume", 0.0)
        # shift the branch's running time to "now" so its first frames are not
        # considered late by the aggregators
        offset = self._running_time()
        vpad.set_offset(offset)
        apad.set_offset(offset)
        src.comp_pad, src.amix_pad = vpad, apad

        b.get_static_pad("vsrc").link(vpad)
        b.get_static_pad("asrc").link(apad)

        # EOS watch (files ending, live feeds dropping)
        b.get_static_pad("vsrc").add_probe(
            Gst.PadProbeType.EVENT_DOWNSTREAM, self._on_branch_event, src
        )

        b.sync_state_with_parent()

    def _on_decode_pad(self, dec, pad, src: Source, vchain, achain):
        caps = pad.get_current_caps() or pad.query_caps(None)
        s = caps.get_structure(0).get_name()
        with src._lock:
            if s.startswith("video/") and not src.linked_video:
                if pad.link(vchain.get_static_pad("sink")) == Gst.PadLinkReturn.OK:
                    src.linked_video = True
                    src.state = "ready" if src.state != "on_air" else src.state
                    log.info("%s: video linked (%s)", src.id, s)
            elif s.startswith("audio/") and not src.linked_audio:
                if pad.link(achain.get_static_pad("sink")) == Gst.PadLinkReturn.OK:
                    src.linked_audio = True
                    log.info("%s: audio linked (%s)", src.id, s)

    def _on_branch_event(self, gpad, info, src: Source):
        ev = info.get_event()
        if ev is not None and ev.type == Gst.EventType.EOS:
            log.info("%s: EOS", src.id)
            GLib.idle_add(self._on_branch_eos, src)
        return Gst.PadProbeReturn.OK

    def _on_branch_eos(self, src: Source):
        with self._lock:
            was_program = self.program == src.id
            src.state = "ended"
        if was_program:
            log.info("%s ended while on air -> back to slate", src.id)
            self.program = "slate"
            self._switch_to(self.sources["slate"])
        if src.kind == "file":
            self._detach_branch(src)
            src.state = "registered"
        return False

    def _detach_branch(self, src: Source):
        b = src.branch
        if b is None:
            return
        log.info("detach %s", src.id)
        for ghost, mixer, mpad in (
            ("vsrc", self.compositor, src.comp_pad),
            ("asrc", self.audiomixer, src.amix_pad),
        ):
            gp = b.get_static_pad(ghost)
            if mpad is not None:
                gp.unlink(mpad)
                mixer.release_request_pad(mpad)
        b.set_state(Gst.State.NULL)
        self.pipeline.remove(b)
        src.branch = src.comp_pad = src.amix_pad = None
        src.linked_video = src.linked_audio = False

    def _switch_to(self, target: Source):
        """The actual cut: one pad to alpha/volume 1, everything else to 0."""
        for s in self.sources.values():
            if s.comp_pad is None:
                continue
            on = s.id == target.id
            if s.id == "slate":
                # slate stays fully opaque at z-order 0: it is the fallback
                # layer and is simply covered by whichever source is on air
                s.comp_pad.set_property("alpha", 1.0)
                s.amix_pad.set_property("volume", 1.0 if on else 0.0)
                s.state = "on_air" if on else "ready"
                continue
            s.comp_pad.set_property("alpha", 1.0 if on else 0.0)
            s.amix_pad.set_property("volume", 1.0 if on else 0.0)
            s.state = "on_air" if on else ("ready" if s.state in ("ready", "on_air") else s.state)
        log.info("PROGRAM -> %s", target.id)

    # -------------------------------------------------------------- status

    def describe(self, s: Source) -> dict:
        return {
            "id": s.id,
            "name": s.name,
            "uri": s.uri,
            "kind": s.kind,
            "state": s.state,
            "on_air": self.program == s.id,
            "video": s.linked_video,
            "audio": s.linked_audio,
        }

    def status(self) -> dict:
        return {
            "program": self.program,
            "output": self.output_uri,
            "house_format": f"{self.width}x{self.height}p{self.fps}",
            "overlays": {
                "bug": None if self.bug.get_property("silent") else self.bug.get_property("text").strip(),
                "ticker": None if self.ticker.get_property("silent") else self.ticker.get_property("text").strip(),
            },
            "sources": [self.describe(s) for s in self.sources.values()],
        }

    # ------------------------------------------------------------------ bus

    def _on_bus_message(self, bus, msg):
        t = msg.type
        if t == Gst.MessageType.ERROR:
            err, dbg = msg.parse_error()
            src_name = msg.src.get_name() if msg.src else "?"
            log.error("gst error from %s: %s (%s)", src_name, err.message, dbg)
            # errors inside a source branch must not kill the channel:
            # drop the branch and fall back to slate
            for s in list(self.sources.values()):
                if s.branch is not None and s.id != "slate" and self._is_in_branch(msg.src, s):
                    GLib.idle_add(self._on_branch_eos, s)
                    return
        elif t == Gst.MessageType.WARNING:
            w, dbg = msg.parse_warning()
            log.warning("gst warning: %s", w.message)

    @staticmethod
    def _is_in_branch(obj, src: Source) -> bool:
        el = obj
        while el is not None:
            if el is src.branch:
                return True
            el = el.get_parent()
        return False
