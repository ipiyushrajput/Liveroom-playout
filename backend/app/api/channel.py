"""Channel lifecycle + status + switcher + overlays."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..engine.channel import channel

router = APIRouter(prefix="/api/channel", tags=["channel"])


class StartBody(BaseModel):
    srt_url: str | None = None    # e.g. srt://host:9998 (caller) — optional push
    rtmp_url: str | None = None   # e.g. rtmp://a.rtmp.youtube.com/live2/KEY


@router.post("/start")
def start(body: StartBody | None = None):
    if channel.engine.running:
        raise HTTPException(409, "channel already running")
    body = body or StartBody()
    try:
        channel.start(srt_url=body.srt_url, rtmp_url=body.rtmp_url)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"failed to start channel: {e}")
    return channel.status()


@router.post("/stop")
def stop():
    channel.stop()
    return channel.status()


@router.get("/status")
def status():
    return channel.status()


@router.post("/take/slate")
def take_slate():
    if not channel.engine.running:
        raise HTTPException(409, "channel is not running")
    channel.take_slate()
    return channel.status()


@router.post("/take/{asset_id}")
def take(asset_id: int):
    if not channel.engine.running:
        raise HTTPException(409, "channel is not running")
    try:
        channel.take_asset(asset_id)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except RuntimeError as e:
        raise HTTPException(502, str(e))
    return channel.status()


class OverlayBody(BaseModel):
    ticker: str | None = None
    bug: str | None = None
    ticker_off: bool = False
    bug_off: bool = False


@router.post("/overlay")
def overlay(body: OverlayBody):
    channel.engine.set_overlay(body.ticker, body.bug,
                               body.ticker_off, body.bug_off)
    # ping UIs
    channel._ping()  # noqa: SLF001
    return channel.status()
