import datetime as dt

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Boolean
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base

# asset kinds: content | ad | filler | graphic (image for bands/PIP art/logo)
# source types: file (uploaded/local) | url (srt/rtmp/hls/http/rtsp/udp...)


class Channel(Base):
    __tablename__ = "channels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime, default=lambda: dt.datetime.now(dt.timezone.utc)
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Asset(Base):
    __tablename__ = "assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id"),
                                            default=1, index=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    kind: Mapped[str] = mapped_column(String, default="content")
    source_type: Mapped[str] = mapped_column(String, default="file")
    # file assets: absolute path; url assets: the url itself
    location: Mapped[str] = mapped_column(String, nullable=False)
    is_live: Mapped[bool] = mapped_column(Boolean, default=False)
    duration: Mapped[float | None] = mapped_column(Float, nullable=True)
    video_codec: Mapped[str | None] = mapped_column(String, nullable=True)
    audio_codec: Mapped[str | None] = mapped_column(String, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime, default=lambda: dt.datetime.now(dt.timezone.utc)
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "channel_id": self.channel_id,
            "name": self.name,
            "kind": self.kind,
            "source_type": self.source_type,
            "location": self.location,
            "is_live": self.is_live,
            "duration": self.duration,
            "video_codec": self.video_codec,
            "audio_codec": self.audio_codec,
            "width": self.width,
            "height": self.height,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class RundownItem(Base):
    __tablename__ = "rundown_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel_id: Mapped[int] = mapped_column(ForeignKey("channels.id"),
                                            default=1, index=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), nullable=False)
    # absolute UTC start time
    start_at: Mapped[dt.datetime] = mapped_column(DateTime, nullable=False)
    # optional duration override (seconds); None = play to asset end / next item
    duration: Mapped[float | None] = mapped_column(Float, nullable=True)
    note: Mapped[str | None] = mapped_column(String, nullable=True)

    def to_dict(self, asset: Asset | None = None) -> dict:
        return {
            "id": self.id,
            "channel_id": self.channel_id,
            "asset_id": self.asset_id,
            "asset": asset.to_dict() if asset else None,
            "start_at": self.start_at.replace(tzinfo=dt.timezone.utc).isoformat(),
            "duration": self.duration,
            "note": self.note,
        }


class AsRunEntry(Base):
    __tablename__ = "as_run_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    channel_id: Mapped[int] = mapped_column(Integer, default=1, index=True)
    asset_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    asset_name: Mapped[str] = mapped_column(String, nullable=False)
    reason: Mapped[str] = mapped_column(String, nullable=False)  # manual|scheduled|fallback
    started_at: Mapped[dt.datetime] = mapped_column(
        DateTime, default=lambda: dt.datetime.now(dt.timezone.utc)
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "asset_id": self.asset_id,
            "asset_name": self.asset_name,
            "reason": self.reason,
            "started_at": self.started_at.replace(tzinfo=dt.timezone.utc).isoformat(),
        }
