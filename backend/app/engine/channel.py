"""Per-channel runtime + registry. Connects each channel's engine to the
asset DB, the as-run log, and status broadcasting. API routers and the
scheduler only ever talk to this module."""

import datetime as dt
import logging
import threading

from .. import config
from ..db import SessionLocal
from ..models import AsRunEntry, Asset, Channel as ChannelRow
from . import ffmpeg as ff
from .supervisor import Engine

log = logging.getLogger("channel")


class ChannelRuntime:
    def __init__(self, channel_id: int, name: str):
        self.id = channel_id
        self.name = name
        self.engine = Engine(
            preview_dir=config.preview_dir(channel_id),
            overlay_dir=config.overlay_dir(channel_id),
            slate_label=f"{name}  •  STAND BY",
            on_program_end=self._on_program_end,
            on_fatal=self._on_fatal,
        )
        self.current_asset_id: int | None = None
        self.last_error: str | None = None
        self._lock = threading.Lock()

    # -------------------------------------------------------------- lifecycle

    def start(self):
        with self._lock:
            self.engine.start()
            self.current_asset_id = None
            self.last_error = None
            self._log_as_run(None, "Slate", "start")
        registry.ping()

    def stop(self):
        with self._lock:
            self.engine.stop()
            self.current_asset_id = None
        registry.ping()

    # -------------------------------------------------------------- switching

    def take_asset(self, asset_id: int, reason: str = "manual"):
        db = SessionLocal()
        try:
            asset = db.get(Asset, asset_id)
        finally:
            db.close()
        if asset is None or asset.channel_id != self.id:
            raise LookupError(f"asset {asset_id} not found in channel {self.id}")
        if asset.kind == "graphic":
            raise ValueError("graphic assets are overlay art — they can't be taken to air")
        cmd = ff.producer_cmd(
            asset.location,
            is_live=asset.is_live,
            has_audio=asset.audio_codec is not None,
            loop=(asset.kind == "filler"),
        )
        self.engine.take(f"asset:{asset.id}:{asset.name}", cmd)
        self.current_asset_id = asset.id
        self._log_as_run(asset.id, asset.name, reason)
        registry.ping()

    def take_slate(self, reason: str = "manual"):
        self.engine.take_slate()
        self.current_asset_id = None
        self._log_as_run(None, "Slate", reason)
        registry.ping()

    # -------------------------------------------------------------- overlays

    def resolve_graphic(self, asset_id: int | None) -> str | None:
        if asset_id is None:
            return None
        db = SessionLocal()
        try:
            asset = db.get(Asset, asset_id)
        finally:
            db.close()
        if asset is None or asset.channel_id != self.id:
            raise LookupError(f"asset {asset_id} not found in channel {self.id}")
        if asset.source_type != "file":
            raise ValueError("overlay art must be an uploaded image file")
        return asset.location

    # -------------------------------------------------------------- callbacks

    def _on_program_end(self, ended_name: str):
        self.current_asset_id = None
        self._log_as_run(None, "Slate", "fallback")
        db = SessionLocal()
        try:
            filler = (
                db.query(Asset)
                .filter(Asset.channel_id == self.id,
                        Asset.kind == "filler",
                        Asset.source_type == "file")
                .order_by(Asset.id)
                .first()
            )
        finally:
            db.close()
        if filler is not None:
            try:
                self.take_asset(filler.id, reason="fallback")
            except Exception as e:  # noqa: BLE001
                log.warning("channel %s: filler fallback failed: %s", self.id, e)
        registry.ping()

    def _on_fatal(self, message: str):
        self.last_error = message
        log.error("channel %s fatal: %s", self.id, message)
        registry.ping()

    # ------------------------------------------------------------------ misc

    def _log_as_run(self, asset_id: int | None, name: str, reason: str):
        db = SessionLocal()
        try:
            db.add(AsRunEntry(channel_id=self.id, asset_id=asset_id,
                              asset_name=name, reason=reason,
                              started_at=dt.datetime.now(dt.timezone.utc)))
            db.commit()
        finally:
            db.close()

    def status(self) -> dict:
        s = self.engine.status()
        s["id"] = self.id
        s["name"] = self.name
        s["current_asset_id"] = self.current_asset_id
        s["last_error"] = self.last_error
        s["preview"] = f"/preview/{self.id}/live.m3u8" if s["running"] else None
        s["house_format"] = (
            f"{config.HOUSE_WIDTH}x{config.HOUSE_HEIGHT}p{config.HOUSE_FPS}"
        )
        return s


class Registry:
    """channel_id -> ChannelRuntime, lazily constructed from DB rows."""

    def __init__(self):
        self._runtimes: dict[int, ChannelRuntime] = {}
        self._lock = threading.Lock()
        self._notify = None

    def set_notifier(self, fn):
        self._notify = fn

    def ping(self):
        if self._notify:
            try:
                self._notify()
            except Exception:  # noqa: BLE001
                pass

    def get(self, channel_id: int) -> ChannelRuntime:
        with self._lock:
            rt = self._runtimes.get(channel_id)
            if rt is not None:
                return rt
        db = SessionLocal()
        try:
            row = db.get(ChannelRow, channel_id)
        finally:
            db.close()
        if row is None:
            raise LookupError(f"channel {channel_id} not found")
        with self._lock:
            rt = self._runtimes.get(channel_id)
            if rt is None:
                rt = ChannelRuntime(row.id, row.name)
                self._runtimes[channel_id] = rt
            return rt

    def drop(self, channel_id: int):
        with self._lock:
            rt = self._runtimes.pop(channel_id, None)
        if rt is not None and rt.engine.running:
            rt.engine.stop()

    def running(self) -> list[ChannelRuntime]:
        with self._lock:
            return [rt for rt in self._runtimes.values() if rt.engine.running]

    def statuses(self) -> dict:
        db = SessionLocal()
        try:
            rows = db.query(ChannelRow).order_by(ChannelRow.id).all()
        finally:
            db.close()
        out = {}
        for row in rows:
            with self._lock:
                rt = self._runtimes.get(row.id)
            if rt is not None:
                out[str(row.id)] = rt.status()
            else:
                out[str(row.id)] = {
                    "id": row.id, "name": row.name, "running": False,
                    "program": "slate", "uptime": 0, "overlays": {},
                    "outputs": [], "current_asset_id": None,
                    "last_error": None, "preview": None,
                    "house_format": f"{config.HOUSE_WIDTH}x{config.HOUSE_HEIGHT}p{config.HOUSE_FPS}",
                }
        return out

    def stop_all(self):
        with self._lock:
            rts = list(self._runtimes.values())
        for rt in rts:
            if rt.engine.running:
                rt.engine.stop()


registry = Registry()
