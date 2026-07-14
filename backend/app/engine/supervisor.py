"""The playout engine (one instance per channel).

    producer ffmpeg ─► [relay A] ─► composer ffmpeg (optional) ─► [relay B] ─► encoder ffmpeg
    (per program item)              squeeze layouts / logo /                   ticker+bug drawtext,
                                    static text; restartable                   final encode
                                                                                ├─ HLS preview (always)
                                                                                └─ TS on stdout ─► [fan-out] ─► pusher ffmpegs
                                                                                                     srt-caller/srt-listener/rtmp

- Switching sources swaps which producer feeds the chain (pre-rolled, atomic).
- Changing squeeze-overlay layout / logo / static text restarts only the small
  composer process; the encoder and every live output keep running.
- Live outputs are independent ``-c copy`` pusher processes fed from a bounded
  per-output queue: a stalled or dead output can never stall the channel, and
  pushers auto-restart while marked live (an SRT listener re-arms itself).

Cross-platform: stdin/stdout pipes only, kill()/terminate() only, pathlib.
"""

import itertools
import logging
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable, Optional

from .. import config
from . import ffmpeg as ff
from .overlays import OVERLAY_TYPES, OverlayState, T_OUT, composer_cmd

log = logging.getLogger("engine")

CHUNK = 65536
PREROLL_TIMEOUT = 12.0    # live URLs can take a few seconds to join
OUT_QUEUE_CHUNKS = 256    # per-output backlog (~16 MB) before dropping oldest


class Producer:
    def __init__(self, name: str, cmd: list[str]):
        self.name = name
        self.stopped = False  # set on intentional kills (switch-away, shutdown)
        self.proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )

    def read(self, n: int) -> bytes:
        return self.proc.stdout.read(n)

    def alive(self) -> bool:
        return self.proc.poll() is None

    def stop(self):
        self.stopped = True
        if self.alive():
            self.proc.kill()
        try:
            self.proc.stdout.close()
        except OSError:
            pass


class Output:
    """A live output pusher (rtmp / srt-caller / srt-listener)."""

    _ids = itertools.count(1)

    def __init__(self, kind: str, target: str):
        self.id = next(Output._ids)
        self.kind = kind
        self.target = target
        self.live = True          # cleared on stop-live
        self.restarts = -1        # first spawn brings it to 0
        self.proc: Optional[subprocess.Popen] = None
        self.queue: deque[bytes] = deque(maxlen=OUT_QUEUE_CHUNKS)
        self.cond = threading.Condition()
        self.thread = threading.Thread(target=self._run, daemon=True,
                                       name=f"out-{self.id}")
        self.thread.start()

    def feed(self, chunk: bytes):
        with self.cond:
            self.queue.append(chunk)  # deque maxlen drops oldest when stalled
            self.cond.notify()

    def _run(self):
        while self.live:
            self.restarts += 1
            try:
                self.proc = subprocess.Popen(
                    ff.pusher_cmd(self.kind, self.target),
                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, bufsize=0,
                )
            except OSError as e:
                log.error("output %s: spawn failed: %s", self.id, e)
                time.sleep(2)
                continue
            log.info("output %s up: %s %s (attempt %d)",
                     self.id, self.kind, self.target, self.restarts)
            try:
                while self.live:
                    with self.cond:
                        while not self.queue and self.live:
                            self.cond.wait(timeout=1.0)
                        chunk = self.queue.popleft() if self.queue else None
                    if chunk:
                        self.proc.stdin.write(chunk)
            except (BrokenPipeError, OSError):
                if self.live:
                    log.warning("output %s (%s %s) dropped — restarting",
                                self.id, self.kind, self.target)
                    time.sleep(1.5)
            finally:
                if self.proc and self.proc.poll() is None and not self.live:
                    self.proc.kill()
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
        log.info("output %s stopped", self.id)

    def stop(self):
        self.live = False
        with self.cond:
            self.cond.notify()

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "target": self.target,
            "connected": self.proc is not None and self.proc.poll() is None,
            "restarts": max(0, self.restarts),
        }


class Engine:
    """Single-channel playout engine."""

    def __init__(self, preview_dir: Path, overlay_dir: Path,
                 slate_label: str = "LIVEROOM  •  STAND BY",
                 on_program_end: Optional[Callable[[str], None]] = None,
                 on_fatal: Optional[Callable[[str], None]] = None):
        self.preview_dir = preview_dir
        self.overlay_dir = overlay_dir
        self.slate_label = slate_label
        self.encoder: Optional[subprocess.Popen] = None
        self.producer: Optional[Producer] = None
        self.composer: Optional[subprocess.Popen] = None
        self._pending: Optional[tuple[Producer, bytes]] = None
        self._swap_lock = threading.Lock()
        self._sink_lock = threading.RLock()   # guards composer/current sink
        self._enc_write_lock = threading.Lock()
        self._running = False
        self.program = "slate"
        self.started_at: Optional[float] = None
        self.on_program_end = on_program_end
        self.on_fatal = on_fatal
        self.overlay = OverlayState()
        self._overlay_timer: Optional[threading.Timer] = None
        self.outputs: dict[int, Output] = {}

    # ------------------------------------------------------------- lifecycle

    def start(self):
        if self._running:
            raise RuntimeError("engine already running")
        self.preview_dir.mkdir(parents=True, exist_ok=True)
        self.overlay_dir.mkdir(parents=True, exist_ok=True)
        self._init_overlay_files()
        # clear stale HLS files (overlays/ subdir lives here too — keep it)
        for pattern in ("*.m3u8", "*.ts"):
            for f in self.preview_dir.glob(pattern):
                try:
                    f.unlink()
                except OSError:
                    pass

        self.encoder = subprocess.Popen(
            ff.encoder_cmd(),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, bufsize=0,
            cwd=str(self.preview_dir),
        )
        self.overlay = OverlayState()
        self.composer = None
        self.producer = Producer("slate", ff.slate_cmd(self.slate_label))
        self.program = "slate"
        self._running = True
        self.started_at = time.time()
        threading.Thread(target=self._relay_a, daemon=True, name="relayA").start()
        threading.Thread(target=self._fanout, daemon=True, name="fanout").start()
        threading.Thread(target=self._watch_encoder_stderr, daemon=True).start()
        log.info("engine started (preview=%s)", self.preview_dir)

    def stop(self):
        self._running = False
        self._cancel_overlay_timer()
        for out in list(self.outputs.values()):
            out.stop()
        self.outputs.clear()
        if self.producer:
            self.producer.stop()
        with self._swap_lock:
            if self._pending:
                self._pending[0].stop()
                self._pending = None
        with self._sink_lock:
            if self.composer and self.composer.poll() is None:
                self.composer.kill()
            self.composer = None
        if self.encoder and self.encoder.poll() is None:
            try:
                self.encoder.stdin.close()
            except OSError:
                pass
            try:
                self.encoder.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.encoder.kill()
        self.encoder = None
        self.producer = None
        self.program = "slate"
        self.started_at = None
        log.info("engine stopped")

    @property
    def running(self) -> bool:
        return self._running and self.encoder is not None \
            and self.encoder.poll() is None

    # ------------------------------------------------------------- switching

    def take(self, name: str, cmd: list[str]) -> None:
        if not self.running:
            raise RuntimeError("engine is not running")
        candidate = Producer(name, cmd)
        first = self._preroll(candidate)
        if first is None:
            candidate.stop()
            raise RuntimeError(f"source '{name}' produced no data "
                               f"(unreachable URL or bad file?)")
        with self._swap_lock:
            if self._pending:            # a take raced us; newest wins
                self._pending[0].stop()
            self._pending = (candidate, first)
            old = self.producer
        if old:
            old.stop()  # unblock the relay if the outgoing source is stalled
        self.program = name
        log.info("TAKE -> %s", name)

    def take_slate(self):
        self.take("slate", ff.slate_cmd(self.slate_label))

    @staticmethod
    def _preroll(p: Producer) -> bytes | None:
        box: dict = {}

        def reader():
            box["data"] = p.read(CHUNK)

        t = threading.Thread(target=reader, daemon=True)
        t.start()
        t.join(PREROLL_TIMEOUT)
        data = box.get("data")
        return data if data else None

    # ---------------------------------------------------------------- relays

    def _relay_a(self):
        """producer -> (composer stdin | encoder stdin)."""
        while self._running:
            with self._swap_lock:
                if self._pending:
                    new, first = self._pending
                    self._pending = None
                    old = self.producer
                    self.producer = new
                    if old:
                        old.stop()
                    if not self._write_sink(first):
                        break

            chunk = self.producer.read(CHUNK)
            if not chunk:
                if not self._running:
                    break
                ended = self.producer.name
                if self.producer.stopped:
                    continue  # intentional kill; pending swap handles the rest
                log.info("producer '%s' ended", ended)
                with self._swap_lock:
                    if self._pending is None:
                        self.producer.stop()
                        self.producer = Producer(
                            "slate", ff.slate_cmd(self.slate_label))
                        self.program = "slate"
                if self.on_program_end and ended != "slate":
                    try:
                        self.on_program_end(ended)
                    except Exception:  # noqa: BLE001
                        log.exception("on_program_end callback failed")
                continue

            if not self._write_sink(chunk):
                break
        log.info("relay A exited")

    def _write_sink(self, data: bytes) -> bool:
        """Write program bytes to the current sink (composer if active)."""
        with self._sink_lock:
            comp = self.composer
        if comp is not None:
            try:
                comp.stdin.write(data)
                return True
            except (BrokenPipeError, OSError):
                # composer died unexpectedly — drop to bypass, clear overlay
                log.error("composer died; bypassing overlays")
                with self._sink_lock:
                    if self.composer is comp:
                        self.composer = None
                        self.overlay = OverlayState()
                return self._write_encoder(data)
        return self._write_encoder(data)

    def _relay_b(self, comp: subprocess.Popen):
        """composer stdout -> encoder stdin (one thread per composer)."""
        while True:
            chunk = comp.stdout.read(CHUNK)
            if not chunk:
                break
            if not self._write_encoder(chunk):
                break
        log.info("relay B exited")

    def _write_encoder(self, data: bytes) -> bool:
        try:
            with self._enc_write_lock:
                self.encoder.stdin.write(data)
            return True
        except (BrokenPipeError, OSError):
            if self._running:
                log.error("output encoder died")
                self._running = False
                if self.on_fatal:
                    try:
                        self.on_fatal("output encoder terminated")
                    except Exception:  # noqa: BLE001
                        pass
            return False

    # --------------------------------------------------------------- fan-out

    def _fanout(self):
        """encoder TS stdout -> every live output's queue."""
        enc = self.encoder
        while self._running and enc.poll() is None:
            chunk = enc.stdout.read(CHUNK)
            if not chunk:
                break
            for out in list(self.outputs.values()):
                out.feed(chunk)
        log.info("fanout exited")

    def add_output(self, kind: str, target: str) -> dict:
        if not self.running:
            raise RuntimeError("engine is not running")
        if kind not in ("rtmp", "srt-caller", "srt-listener"):
            raise ValueError(f"unknown output kind '{kind}'")
        ff.pusher_cmd(kind, target)  # validate early
        out = Output(kind, target)
        self.outputs[out.id] = out
        return out.to_dict()

    def remove_output(self, output_id: int):
        out = self.outputs.pop(output_id, None)
        if out is None:
            raise LookupError(f"output {output_id} not found")
        out.stop()

    # ------------------------------------------------------ overlay composer

    def set_text_overlay(self, ticker=None, bug=None,
                         ticker_off=False, bug_off=False):
        """Instant text overlays (encoder drawtext textfile+reload)."""
        if ticker is not None:
            (self.overlay_dir / "ticker.txt").write_text(ticker, encoding="utf-8")
        if ticker_off:
            (self.overlay_dir / "ticker.txt").write_text("", encoding="utf-8")
        if bug is not None:
            (self.overlay_dir / "bug.txt").write_text(bug, encoding="utf-8")
        if bug_off:
            (self.overlay_dir / "bug.txt").write_text("", encoding="utf-8")

    def set_composer_overlay(self, *, layout: str | None = "keep",
                             art_path: str | None = "keep",
                             duration: float | None = "keep",
                             logo_path: str | None = "keep",
                             logo_pos: str = None,
                             text: str | None = "keep",
                             text_pos: str = None):
        """Update squeeze layout / logo / static text; rebuilds the composer.
        Pass the string "keep" (default) to leave a field unchanged; None
        clears it."""
        if not self.running:
            raise RuntimeError("engine is not running")
        st = self.overlay
        new = OverlayState(
            layout=st.layout if layout == "keep" else layout,
            art_path=st.art_path if art_path == "keep" else art_path,
            duration=st.duration if duration == "keep" else duration,
            logo_path=st.logo_path if logo_path == "keep" else logo_path,
            logo_pos=logo_pos or st.logo_pos,
            text=st.text if text == "keep" else text,
            text_pos=text_pos or st.text_pos,
        )
        if new.layout is not None and new.layout not in OVERLAY_TYPES:
            raise ValueError(f"unknown layout '{new.layout}'")
        if not new.layout:
            new.duration = None
        self._apply_overlay(new)

    def _apply_overlay(self, new: OverlayState):
        self._cancel_overlay_timer()
        with self._sink_lock:
            old = self.composer
            if new.active():
                comp = subprocess.Popen(
                    composer_cmd(ff.ffmpeg_bin(), new),
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, bufsize=0,
                )
                self.composer = comp
                threading.Thread(target=self._relay_b, args=(comp,),
                                 daemon=True, name="relayB").start()
            else:
                self.composer = None
            self.overlay = new
            if old is not None and old.poll() is None:
                old.kill()
        log.info("overlay -> %s", new.to_dict())
        if new.layout and new.duration:
            # auto-clear the layout after its envelope has fully played out
            self._overlay_timer = threading.Timer(
                new.duration + T_OUT, self._overlay_expired)
            self._overlay_timer.daemon = True
            self._overlay_timer.start()

    def _overlay_expired(self):
        try:
            self.set_composer_overlay(layout=None, art_path=None, duration=None)
        except Exception:  # noqa: BLE001
            pass

    def _cancel_overlay_timer(self):
        if self._overlay_timer is not None:
            self._overlay_timer.cancel()
            self._overlay_timer = None

    # ---------------------------------------------------------------- status

    def _init_overlay_files(self):
        for name in ("ticker.txt", "bug.txt"):
            path = self.overlay_dir / name
            if not path.exists():
                path.write_text("", encoding="utf-8")

    def text_overlay_state(self) -> dict:
        def read(name):
            p = self.overlay_dir / name
            txt = p.read_text(encoding="utf-8") if p.exists() else ""
            return txt or None
        return {"ticker": read("ticker.txt"), "bug": read("bug.txt")}

    def _watch_encoder_stderr(self):
        enc = self.encoder
        if not enc or not enc.stderr:
            return
        for line in iter(enc.stderr.readline, b""):
            txt = line.decode(errors="replace").rstrip()
            if txt:
                log.warning("encoder: %s", txt)

    def status(self) -> dict:
        ov = self.overlay.to_dict()
        ov.update(self.text_overlay_state() if self.running
                  else {"ticker": None, "bug": None})
        return {
            "running": self.running,
            "program": self.program,
            "uptime": round(time.time() - self.started_at, 1) if self.started_at else 0,
            "overlays": ov,
            "outputs": [o.to_dict() for o in self.outputs.values()],
        }
