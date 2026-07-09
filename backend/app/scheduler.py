"""Rundown scheduler: an asyncio loop that fires TAKEs at item boundaries.

Behavior (classic broadcast automation):
- when the clock crosses INTO a rundown item's start time, that item is taken;
- a manual TAKE holds until the next item boundary (the scheduler only acts on
  boundary crossings, never re-asserts mid-item);
- when an item has an explicit duration and it expires with no next item
  starting, the channel returns to slate/filler;
- if the channel isn't running, boundaries are skipped (logged only).
"""

import asyncio
import datetime as dt
import logging

from .db import SessionLocal
from .engine.channel import channel
from .models import RundownItem

log = logging.getLogger("scheduler")

TICK = 1.0


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)  # db stores naive UTC


class Scheduler:
    def __init__(self):
        self.enabled = True
        self._last_fired_id: int | None = None
        self._last_end_handled: int | None = None
        self._task: asyncio.Task | None = None

    def start(self):
        self._task = asyncio.create_task(self._run())

    async def _run(self):
        log.info("scheduler running")
        while True:
            try:
                if self.enabled and channel.engine.running:
                    await asyncio.to_thread(self._tick)
            except Exception:  # noqa: BLE001
                log.exception("scheduler tick failed")
            await asyncio.sleep(TICK)

    def _tick(self):
        now = _now()
        db = SessionLocal()
        try:
            items = (
                db.query(RundownItem)
                .filter(RundownItem.start_at <= now)
                .order_by(RundownItem.start_at.desc())
                .all()
            )
            nxt = (
                db.query(RundownItem)
                .filter(RundownItem.start_at > now)
                .order_by(RundownItem.start_at.asc())
                .first()
            )
        finally:
            db.close()

        current = items[0] if items else None
        if current is None:
            return

        # boundary crossing: newest due item not yet fired
        if current.id != self._last_fired_id:
            self._last_fired_id = current.id
            # skip items whose whole window already passed (e.g. server restart)
            age = (now - current.start_at).total_seconds()
            expired = (current.duration is not None and age > current.duration) or \
                      (current.duration is None and age > 3600)
            if expired:
                return
            try:
                channel.take_asset(current.asset_id, reason="scheduled")
                log.info("scheduled take: rundown item %s", current.id)
            except Exception as e:  # noqa: BLE001
                log.warning("scheduled take failed for item %s: %s", current.id, e)
            return

        # duration expiry: item over, nothing else due yet -> slate/filler
        if current.duration is not None and self._last_end_handled != current.id:
            age = (now - current.start_at).total_seconds()
            if age >= current.duration and (nxt is None or nxt.start_at > now):
                self._last_end_handled = current.id
                if channel.current_asset_id == current.asset_id:
                    try:
                        channel.take_slate(reason="scheduled-end")
                        log.info("rundown item %s reached duration, back to slate",
                                 current.id)
                    except Exception as e:  # noqa: BLE001
                        log.warning("scheduled-end take failed: %s", e)


scheduler = Scheduler()
