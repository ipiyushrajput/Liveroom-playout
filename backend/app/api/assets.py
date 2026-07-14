"""Per-channel asset library: multipart uploads (video or graphic images),
URL sources (SRT/RTMP/HLS/HTTP/MP4…), kind tagging, ffprobe metadata."""

import re
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import config
from ..db import get_db
from ..engine import ffmpeg as ff
from ..engine.channel import registry
from ..models import Asset, Channel, RundownItem

router = APIRouter(prefix="/api/channels/{channel_id}/assets", tags=["assets"])

KINDS = {"content", "ad", "filler", "graphic"}
CHUNK = 1024 * 1024


def _require_channel(db: Session, channel_id: int):
    if db.get(Channel, channel_id) is None:
        raise HTTPException(404, "channel not found")


def _safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "upload"


def _apply_probe(asset: Asset, data: dict | None):
    if not data:
        return
    fmt = data.get("format") or {}
    if fmt.get("duration"):
        try:
            asset.duration = float(fmt["duration"])
        except ValueError:
            pass
    for s in data.get("streams", []):
        if s.get("codec_type") == "video" and asset.video_codec is None:
            asset.video_codec = s.get("codec_name")
            asset.width = s.get("width")
            asset.height = s.get("height")
        elif s.get("codec_type") == "audio" and asset.audio_codec is None:
            asset.audio_codec = s.get("codec_name")


@router.get("")
def list_assets(channel_id: int, db: Session = Depends(get_db)):
    _require_channel(db, channel_id)
    return [a.to_dict() for a in
            db.query(Asset).filter(Asset.channel_id == channel_id)
            .order_by(Asset.id).all()]


@router.post("", status_code=201)
async def upload_asset(channel_id: int, file: UploadFile,
                       name: str = Form(None), kind: str = Form("content"),
                       db: Session = Depends(get_db)):
    _require_channel(db, channel_id)
    if kind not in KINDS:
        raise HTTPException(422, f"kind must be one of {sorted(KINDS)}")
    config.ensure_dirs()
    fname = f"{uuid.uuid4().hex[:8]}_{_safe_name(file.filename or 'upload')}"
    dest: Path = config.MEDIA_DIR / fname
    with dest.open("wb") as out:
        while True:
            chunk = await file.read(CHUNK)
            if not chunk:
                break
            out.write(chunk)

    data = ff.probe(str(dest))
    has_video = data and any(s.get("codec_type") == "video"
                             for s in data.get("streams", []))
    if not has_video:
        dest.unlink(missing_ok=True)
        raise HTTPException(422, "file is not a playable video or image "
                                 "(ffprobe found no video stream)")
    # graphics are still images; everything else must have a duration or be
    # a container ffmpeg can pace
    asset = Asset(channel_id=channel_id, name=name or (file.filename or fname),
                  kind=kind, source_type="file", location=str(dest),
                  is_live=False)
    _apply_probe(asset, data)
    db.add(asset)
    db.commit()
    return asset.to_dict()


class UrlAsset(BaseModel):
    url: str
    name: str | None = None
    kind: str = "content"


@router.post("/url", status_code=201)
def add_url_asset(channel_id: int, body: UrlAsset,
                  db: Session = Depends(get_db)):
    _require_channel(db, channel_id)
    if body.kind not in KINDS:
        raise HTTPException(422, f"kind must be one of {sorted(KINDS)}")
    if body.kind == "graphic":
        raise HTTPException(422, "graphics must be uploaded files")
    url = body.url.strip()
    allowed = ("http://", "https://") + ff.LIVE_SCHEMES
    if not url.lower().startswith(allowed):
        raise HTTPException(422, f"unsupported url scheme (allowed: {allowed})")

    # probing a live URL can block ~seconds; acceptable at registration time.
    # unreachable now != invalid (a field encoder may simply not be pushing
    # yet), so failure to probe never rejects a live-scheme URL.
    data = ff.probe(url, timeout=12)
    live = ff.is_live_url(url, data)
    asset = Asset(channel_id=channel_id, name=body.name or url, kind=body.kind,
                  source_type="url", location=url, is_live=live)
    _apply_probe(asset, data)
    db.add(asset)
    db.commit()
    return asset.to_dict()


@router.delete("/{asset_id}")
def delete_asset(channel_id: int, asset_id: int, db: Session = Depends(get_db)):
    asset = db.get(Asset, asset_id)
    if not asset or asset.channel_id != channel_id:
        raise HTTPException(404, "asset not found")
    try:
        rt = registry.get(channel_id)
        if rt.current_asset_id == asset_id:
            raise HTTPException(409, "asset is on air — take something else first")
    except LookupError:
        pass
    db.query(RundownItem).filter(RundownItem.asset_id == asset_id).delete()
    db.delete(asset)
    db.commit()
    if asset.source_type == "file":
        Path(asset.location).unlink(missing_ok=True)
    return {"deleted": asset_id}
