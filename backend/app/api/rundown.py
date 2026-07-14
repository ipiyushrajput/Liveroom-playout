"""Per-channel rundown (schedule) CRUD + as-run log."""

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import AsRunEntry, Asset, Channel, RundownItem

router = APIRouter(prefix="/api/channels/{channel_id}/rundown", tags=["rundown"])


def _require_channel(db: Session, channel_id: int):
    if db.get(Channel, channel_id) is None:
        raise HTTPException(404, "channel not found")


def _parse_utc(value: str) -> dt.datetime:
    try:
        t = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(422, f"invalid datetime: {value!r} (use ISO 8601)")
    if t.tzinfo is not None:
        t = t.astimezone(dt.timezone.utc).replace(tzinfo=None)
    return t


@router.get("")
def list_items(channel_id: int, db: Session = Depends(get_db)):
    _require_channel(db, channel_id)
    items = (db.query(RundownItem)
             .filter(RundownItem.channel_id == channel_id)
             .order_by(RundownItem.start_at).all())
    assets = {a.id: a for a in db.query(Asset)
              .filter(Asset.channel_id == channel_id).all()}
    return [i.to_dict(assets.get(i.asset_id)) for i in items]


class NewItem(BaseModel):
    asset_id: int
    start_at: str          # ISO 8601; naive values are treated as UTC
    duration: float | None = None
    note: str | None = None


@router.post("", status_code=201)
def add_item(channel_id: int, body: NewItem, db: Session = Depends(get_db)):
    _require_channel(db, channel_id)
    asset = db.get(Asset, body.asset_id)
    if not asset or asset.channel_id != channel_id:
        raise HTTPException(404, "asset not found in this channel")
    if asset.kind == "graphic":
        raise HTTPException(422, "graphic assets cannot be scheduled to air")
    item = RundownItem(channel_id=channel_id, asset_id=body.asset_id,
                       start_at=_parse_utc(body.start_at),
                       duration=body.duration, note=body.note)
    db.add(item)
    db.commit()
    return item.to_dict(asset)


@router.delete("/{item_id}")
def delete_item(channel_id: int, item_id: int, db: Session = Depends(get_db)):
    item = db.get(RundownItem, item_id)
    if not item or item.channel_id != channel_id:
        raise HTTPException(404, "rundown item not found")
    db.delete(item)
    db.commit()
    return {"deleted": item_id}


@router.get("/asrun")
def as_run(channel_id: int, limit: int = 50, db: Session = Depends(get_db)):
    _require_channel(db, channel_id)
    entries = (db.query(AsRunEntry)
               .filter(AsRunEntry.channel_id == channel_id)
               .order_by(AsRunEntry.id.desc()).limit(limit).all())
    return [e.to_dict() for e in entries]
