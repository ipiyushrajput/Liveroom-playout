"""The playout engine: one always-running output-encoder FFmpeg process fed by
exactly one producer FFmpeg process at a time, through a Python byte relay.

Switching sources = spawn the new producer, wait for its first bytes
(pre-roll), then atomically swap which stdout the relay pumps and kill the
old producer. The encoder's stdin never closes, so the HLS/SRT/RTMP output
stream never stops — the downstream player/transcoder just sees one
continuous feed.

Cross-platform notes: only stdin/stdout pipes (no extra fds, no named pipes),
subprocess kill()/terminate() only (no POSIX signals), pathlib paths.
"""

import logging
import subprocess
import threading
import time
from typing import Callable, Optional

from .. import config
from . import ffmpeg as ff

log = logging.getLogger("engine")

CHUNK = 65536
PREROLL_TIMEOUT = 12.0  # live URLs can take a few seconds to join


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


class Engine:
    """Single-channel playout engine."""

    def __init__(self, on_program_end: Optional[Callable[[str], None]] = None,
                 on_fatal: Optional[Callable[[str], None]] = None):
        self.encoder: Optional[subprocess.Popen] = None
        self.producer: Optional[Producer] = None
        self._pending: Optional[tuple[Producer, bytes]] = None
        self._swap_lock = threading.Lock()
        self._relay_thread: Optional[threading.Thread] = None
        self._running = False
        self.program = "slate"
        self.started_at: Optional[float] = None
        self.on_program_end = on_program_end   # called with ended program name
        self.on_fatal = on_fatal
        self.srt_url: Optional[str] = None
        self.rtmp_url: Optional[str] = None

    # ------------------------------------------------------------- lifecycle

    def start(self, srt_url: str | None = None, rtmp_url: str | None = None):
        if self._running:
            raise RuntimeError("engine already running")
        config.ensure_dirs()
        self._init_overlay_files()
        # clear stale HLS files so the player starts at the live edge
        for f in config.PREVIEW_DIR.glob("*"):
            try:
                f.unlink()
            except OSError:
                pass

        self.srt_url, self.rtmp_url = srt_url, rtmp_url
        self.encoder = subprocess.Popen(
            ff.encoder_cmd(srt_url, rtmp_url),
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE, bufsize=0,
            cwd=str(config.PREVIEW_DIR),
        )
        self.producer = Producer("slate", ff.slate_cmd())
        self.program = "slate"
        self._running = True
        self.started_at = time.time()
        self._relay_thread = threading.Thread(
            target=self._relay, daemon=True, name="relay")
        self._relay_thread.start()
        threading.Thread(target=self._watch_encoder_stderr, daemon=True).start()
        log.info("engine started (srt=%s rtmp=%s)", srt_url, rtmp_url)

    def stop(self):
        self._running = False
        if self.producer:
            self.producer.stop()
        with self._swap_lock:
            if self._pending:
                self._pending[0].stop()
                self._pending = None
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
        """Switch program to a new producer. Blocks until the new source
        delivered its first bytes (pre-roll), then swaps atomically."""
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
            # unblock the relay if the outgoing source is stalled; the
            # pending swap (already pre-rolled) is applied immediately after
            old.stop()
        self.program = name
        log.info("TAKE -> %s", name)

    def take_slate(self):
        self.take("slate", ff.slate_cmd())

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

    # ----------------------------------------------------------------- relay

    def _relay(self):
        """Pump bytes producer -> encoder stdin forever; handle swaps and
        producer EOS. Runs in its own thread for the engine's lifetime."""
        while self._running:
            with self._swap_lock:
                if self._pending:
                    new, first = self._pending
                    self._pending = None
                    old = self.producer
                    self.producer = new
                    if old:
                        old.stop()
                    if not self._write_out(first):
                        break

            chunk = self.producer.read(CHUNK)
            if not chunk:
                if not self._running:
                    break
                ended = self.producer.name
                intentional = self.producer.stopped
                if intentional:
                    # killed by a take/shutdown — the pending swap (if any)
                    # is handled at the top of the loop; nothing to do here
                    continue
                # natural end (file EOS, dead URL, crashed process): fall back
                # so the output never stops; the channel layer decides what's
                # next via on_program_end
                log.info("producer '%s' ended", ended)
                with self._swap_lock:
                    if self._pending is None:
                        self.producer.stop()
                        self.producer = Producer("slate", ff.slate_cmd())
                        self.program = "slate"
                if self.on_program_end and ended != "slate":
                    try:
                        self.on_program_end(ended)
                    except Exception:  # noqa: BLE001
                        log.exception("on_program_end callback failed")
                continue

            if not self._write_out(chunk):
                break

        log.info("relay loop exited")

    def _write_out(self, data: bytes) -> bool:
        try:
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

    def _watch_encoder_stderr(self):
        enc = self.encoder
        if not enc or not enc.stderr:
            return
        for line in iter(enc.stderr.readline, b""):
            txt = line.decode(errors="replace").rstrip()
            if txt:
                log.warning("encoder: %s", txt)

    # ---------------------------------------------------------------- extras

    @staticmethod
    def _init_overlay_files():
        for name in ("ticker.txt", "bug.txt"):
            path = config.OVERLAY_DIR / name
            if not path.exists():
                path.write_text("", encoding="utf-8")

    def set_overlay(self, ticker: str | None = None, bug: str | None = None,
                    ticker_off: bool = False, bug_off: bool = False):
        if ticker is not None:
            (config.OVERLAY_DIR / "ticker.txt").write_text(ticker, encoding="utf-8")
        if ticker_off:
            (config.OVERLAY_DIR / "ticker.txt").write_text("", encoding="utf-8")
        if bug is not None:
            (config.OVERLAY_DIR / "bug.txt").write_text(bug, encoding="utf-8")
        if bug_off:
            (config.OVERLAY_DIR / "bug.txt").write_text("", encoding="utf-8")

    def overlay_state(self) -> dict:
        def read(name):
            p = config.OVERLAY_DIR / name
            txt = p.read_text(encoding="utf-8") if p.exists() else ""
            return txt or None
        return {"ticker": read("ticker.txt"), "bug": read("bug.txt")}

    def status(self) -> dict:
        return {
            "running": self.running,
            "program": self.program,
            "uptime": round(time.time() - self.started_at, 1) if self.started_at else 0,
            "overlays": self.overlay_state() if self.running else {"ticker": None, "bug": None},
            "outputs": {
                "hls": "/preview/live.m3u8" if self.running else None,
                "srt": self.srt_url,
                "rtmp": self.rtmp_url,
            },
        }
