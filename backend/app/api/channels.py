"""Channel CRUD + lifecycle + switcher + overlays + live outputs."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..db import get_db
from ..engine.channel import registry
from ..models import AsRunEntry, Asset, Channel, RundownItem

router = APIRouter(prefix="/api/channels", tags=["channels"])


def get_runtime(channel_id: int):
    try:
        return registry.get(channel_id)
    except LookupError as e:
        raise HTTPException(404, str(e))


# ------------------------------------------------------------------- CRUD

@router.get("")
def list_channels(db: Session = Depends(get_db)):
    return [c.to_dict() for c in db.query(Channel).order_by(Channel.id).all()]


class NewChannel(BaseModel):
    name: str


@router.post("", status_code=201)
def create_channel(body: NewChannel, db: Session = Depends(get_db)):
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "channel name required")
    ch = Channel(name=name)
    db.add(ch)
    db.commit()
    return ch.to_dict()


@router.delete("/{channel_id}")
def delete_channel(channel_id: int, db: Session = Depends(get_db)):
    ch = db.get(Channel, channel_id)
    if not ch:
        raise HTTPException(404, "channel not found")
    if len(db.query(Channel).all()) == 1:
        raise HTTPException(409, "cannot delete the last channel")
    registry.drop(channel_id)
    db.query(RundownItem).filter(RundownItem.channel_id == channel_id).delete()
    db.query(AsRunEntry).filter(AsRunEntry.channel_id == channel_id).delete()
    db.query(Asset).filter(Asset.channel_id == channel_id).delete()
    db.delete(ch)
    db.commit()
    registry.ping()
    return {"deleted": channel_id}


# -------------------------------------------------------------- lifecycle

@router.post("/{channel_id}/start")
def start(channel_id: int):
    rt = get_runtime(channel_id)
    if rt.engine.running:
        raise HTTPException(409, "channel already running")
    try:
        rt.start()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"failed to start channel: {e}")
    return rt.status()


@router.post("/{channel_id}/stop")
def stop(channel_id: int):
    rt = get_runtime(channel_id)
    rt.stop()
    return rt.status()


@router.get("/{channel_id}/status")
def status(channel_id: int):
    return get_runtime(channel_id).status()


# --------------------------------------------------------------- switcher

@router.post("/{channel_id}/take/slate")
def take_slate(channel_id: int):
    rt = get_runtime(channel_id)
    if not rt.engine.running:
        raise HTTPException(409, "channel is not running")
    rt.take_slate()
    return rt.status()


@router.post("/{channel_id}/take/{asset_id}")
def take(channel_id: int, asset_id: int):
    rt = get_runtime(channel_id)
    if not rt.engine.running:
        raise HTTPException(409, "channel is not running")
    try:
        rt.take_asset(asset_id)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))
    except RuntimeError as e:
        raise HTTPException(502, str(e))
    return rt.status()


# --------------------------------------------------------------- overlays

class OverlayBody(BaseModel):
    # instant text overlays (encoder drawtext, no restart)
    ticker: str | None = None
    bug: str | None = None
    ticker_off: bool = False
    bug_off: bool = False
    # composer overlays (squeeze layouts / logo / static text)
    layout: str | None = None          # lband|top_band|bottom_band|pip|none
    art_asset_id: int | None = None
    duration: float | None = None      # auto-clear the layout after N seconds
    logo_asset_id: int | None = None
    logo_pos: str | None = None        # tl|tr|bl|br
    logo_off: bool = False
    text: str | None = None
    text_pos: str | None = None        # top|center|bottom
    text_off: bool = False


@router.post("/{channel_id}/overlay")
def overlay(channel_id: int, body: OverlayBody):
    rt = get_runtime(channel_id)
    if not rt.engine.running:
        raise HTTPException(409, "channel is not running")

    rt.engine.set_text_overlay(body.ticker, body.bug,
                               body.ticker_off, body.bug_off)

    kwargs: dict = {}
    if body.layout is not None:
        kwargs["layout"] = None if body.layout in ("none", "") else body.layout
        kwargs["duration"] = body.duration
        try:
            kwargs["art_path"] = rt.resolve_graphic(body.art_asset_id)
        except (LookupError, ValueError) as e:
            raise HTTPException(422, str(e))
    if body.logo_off:
        kwargs["logo_path"] = None
    elif body.logo_asset_id is not None:
        try:
            kwargs["logo_path"] = rt.resolve_graphic(body.logo_asset_id)
        except (LookupError, ValueError) as e:
            raise HTTPException(422, str(e))
    if body.logo_pos:
        kwargs["logo_pos"] = body.logo_pos
    if body.text_off:
        kwargs["text"] = None
    elif body.text is not None:
        kwargs["text"] = body.text
    if body.text_pos:
        kwargs["text_pos"] = body.text_pos

    if kwargs:
        try:
            rt.engine.set_composer_overlay(**kwargs)
        except ValueError as e:
            raise HTTPException(422, str(e))
    registry.ping()
    return rt.status()


# ----------------------------------------------------------- live outputs

class NewOutput(BaseModel):
    kind: str      # rtmp | srt-caller | srt-listener
    target: str    # rtmp url / srt url / listener port


@router.post("/{channel_id}/outputs", status_code=201)
def add_output(channel_id: int, body: NewOutput):
    rt = get_runtime(channel_id)
    try:
        out = rt.engine.add_output(body.kind, body.target.strip())
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))
    registry.ping()
    return out


@router.delete("/{channel_id}/outputs/{output_id}")
def remove_output(channel_id: int, output_id: int):
    rt = get_runtime(channel_id)
    try:
        rt.engine.remove_output(output_id)
    except LookupError as e:
        raise HTTPException(404, str(e))
    registry.ping()
    return {"removed": output_id}
