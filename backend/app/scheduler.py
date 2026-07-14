"""Rundown scheduler: one asyncio loop that fires TAKEs at item boundaries
for every running channel independently.

Behavior (classic broadcast automation):
- when the clock crosses INTO a rundown item's start time, that item is taken;
- a manual TAKE holds until the next item boundary (the scheduler only acts on
  boundary crossings, never re-asserts mid-item);
- when an item has an explicit duration and it expires with no next item
  starting, the channel returns to slate/filler;
- channels that aren't running are skipped.
"""

import asyncio
import datetime as dt
import logging

from .db import SessionLocal
from .engine.channel import registry
from .models import RundownItem

log = logging.getLogger("scheduler")

TICK = 1.0


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)  # db stores naive UTC


class Scheduler:
    def __init__(self):
        self.enabled = True
        self._last_fired: dict[int, int | None] = {}
        self._end_handled: dict[int, int | None] = {}
        self._task: asyncio.Task | None = None

    def start(self):
        self._task = asyncio.create_task(self._run())

    async def _run(self):
        log.info("scheduler running")
        while True:
            try:
                if self.enabled:
                    await asyncio.to_thread(self._tick_all)
            except Exception:  # noqa: BLE001
                log.exception("scheduler tick failed")
            await asyncio.sleep(TICK)

    def _tick_all(self):
        for rt in registry.running():
            try:
                self._tick(rt)
            except Exception:  # noqa: BLE001
                log.exception("scheduler tick failed for channel %s", rt.id)

    def _tick(self, rt):
        now = _now()
        cid = rt.id
        db = SessionLocal()
        try:
            items = (
                db.query(RundownItem)
                .filter(RundownItem.channel_id == cid,
                        RundownItem.start_at <= now)
                .order_by(RundownItem.start_at.desc())
                .all()
            )
            nxt = (
                db.query(RundownItem)
                .filter(RundownItem.channel_id == cid,
                        RundownItem.start_at > now)
                .order_by(RundownItem.start_at.asc())
                .first()
            )
        finally:
            db.close()

        current = items[0] if items else None
        if current is None:
            return

        # boundary crossing: newest due item not yet fired
        if current.id != self._last_fired.get(cid):
            self._last_fired[cid] = current.id
            # skip items whose whole window already passed (e.g. server restart)
            age = (now - current.start_at).total_seconds()
            expired = (current.duration is not None and age > current.duration) or \
                      (current.duration is None and age > 3600)
            if expired:
                return
            try:
                rt.take_asset(current.asset_id, reason="scheduled")
                log.info("channel %s: scheduled take, rundown item %s", cid, current.id)
            except Exception as e:  # noqa: BLE001
                log.warning("channel %s: scheduled take failed for item %s: %s",
                            cid, current.id, e)
            return

        # duration expiry: item over, nothing else due yet -> slate/filler
        if current.duration is not None and self._end_handled.get(cid) != current.id:
            age = (now - current.start_at).total_seconds()
            if age >= current.duration and (nxt is None or nxt.start_at > now):
                self._end_handled[cid] = current.id
                if rt.current_asset_id == current.asset_id:
                    try:
                        rt.take_slate(reason="scheduled-end")
                        log.info("channel %s: item %s reached duration, back to slate",
                                 cid, current.id)
                    except Exception as e:  # noqa: BLE001
                        log.warning("channel %s: scheduled-end take failed: %s", cid, e)


scheduler = Scheduler()
