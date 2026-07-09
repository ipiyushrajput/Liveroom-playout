"""Channel manager: the one place that connects the engine to the asset DB,
the as-run log, and live status broadcasting. API routers and the scheduler
only ever talk to this singleton."""

import datetime as dt
import logging
import threading

from .. import config
from ..db import SessionLocal
from ..models import AsRunEntry, Asset
from . import ffmpeg as ff
from .supervisor import Engine

log = logging.getLogger("channel")


class Channel:
    def __init__(self):
        self.engine = Engine(on_program_end=self._on_program_end,
                             on_fatal=self._on_fatal)
        self.current_asset_id: int | None = None
        self.last_error: str | None = None
        self._lock = threading.Lock()
        self._notify = None  # set by ws layer: callable() -> schedules broadcast

    def set_notifier(self, fn):
        self._notify = fn

    def _ping(self):
        if self._notify:
            try:
                self._notify()
            except Exception:  # noqa: BLE001
                pass

    # -------------------------------------------------------------- lifecycle

    def start(self, srt_url: str | None = None, rtmp_url: str | None = None):
        with self._lock:
            self.engine.start(srt_url=srt_url or None, rtmp_url=rtmp_url or None)
            self.current_asset_id = None
            self.last_error = None
            self._log_as_run(None, "Slate", "start")
        self._ping()

    def stop(self):
        with self._lock:
            self.engine.stop()
            self.current_asset_id = None
        self._ping()

    # -------------------------------------------------------------- switching

    def take_asset(self, asset_id: int, reason: str = "manual"):
        db = SessionLocal()
        try:
            asset = db.get(Asset, asset_id)
        finally:
            db.close()
        if asset is None:
            raise LookupError(f"asset {asset_id} not found")
        cmd = ff.producer_cmd(
            asset.location,
            is_live=asset.is_live,
            has_audio=asset.audio_codec is not None,
            loop=(asset.kind == "filler"),
        )
        self.engine.take(f"asset:{asset.id}:{asset.name}", cmd)
        self.current_asset_id = asset.id
        self._log_as_run(asset.id, asset.name, reason)
        self._ping()

    def take_slate(self, reason: str = "manual"):
        self.engine.take_slate()
        self.current_asset_id = None
        self._log_as_run(None, "Slate", reason)
        self._ping()

    # -------------------------------------------------------------- callbacks

    def _on_program_end(self, ended_name: str):
        """A clip finished (or a live URL dropped). Engine already cut to the
        built-in slate; try to upgrade that to a tagged filler asset."""
        self.current_asset_id = None
        self._log_as_run(None, "Slate", "fallback")
        db = SessionLocal()
        try:
            filler = (
                db.query(Asset)
                .filter(Asset.kind == "filler", Asset.source_type == "file")
                .order_by(Asset.id)
                .first()
            )
        finally:
            db.close()
        if filler is not None:
            try:
                self.take_asset(filler.id, reason="fallback")
            except Exception as e:  # noqa: BLE001
                log.warning("filler fallback failed: %s", e)
        self._ping()

    def _on_fatal(self, message: str):
        self.last_error = message
        log.error("fatal: %s", message)
        self._ping()

    # ------------------------------------------------------------------ misc

    def _log_as_run(self, asset_id: int | None, name: str, reason: str):
        db = SessionLocal()
        try:
            db.add(AsRunEntry(asset_id=asset_id, asset_name=name, reason=reason,
                              started_at=dt.datetime.now(dt.timezone.utc)))
            db.commit()
        finally:
            db.close()

    def status(self) -> dict:
        s = self.engine.status()
        s["current_asset_id"] = self.current_asset_id
        s["last_error"] = self.last_error
        s["house_format"] = (
            f"{config.HOUSE_WIDTH}x{config.HOUSE_HEIGHT}p{config.HOUSE_FPS}"
        )
        return s


channel = Channel()
