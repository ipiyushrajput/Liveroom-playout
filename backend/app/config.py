"""Central configuration. Everything is env-overridable, paths are pathlib
(works on Linux and Windows), and all runtime data lives under DATA_DIR.
"""

import os
from pathlib import Path

# repo_root/backend/app/config.py -> repo_root
ROOT_DIR = Path(__file__).resolve().parent.parent.parent

DATA_DIR = Path(os.environ.get("LIVEROOM_DATA", ROOT_DIR / "data"))
MEDIA_DIR = DATA_DIR / "media"          # uploaded assets (rows are channel-scoped)
CHANNELS_DIR = DATA_DIR / "channels"    # per-channel runtime dirs
DB_PATH = DATA_DIR / "liveroom.db"


def preview_dir(channel_id: int) -> Path:
    # HLS files live directly here so the /preview static mount (on
    # CHANNELS_DIR) serves them as /preview/{channel_id}/live.m3u8
    return CHANNELS_DIR / str(channel_id)


def overlay_dir(channel_id: int) -> Path:
    return CHANNELS_DIR / str(channel_id) / "overlays"

# house format — every producer conforms sources to this before the encoder
HOUSE_WIDTH = int(os.environ.get("HOUSE_WIDTH", "1280"))
HOUSE_HEIGHT = int(os.environ.get("HOUSE_HEIGHT", "720"))
HOUSE_FPS = int(os.environ.get("HOUSE_FPS", "25"))
HOUSE_AUDIO_RATE = 48000

# final encode
VIDEO_BITRATE_K = int(os.environ.get("VIDEO_BITRATE_KBPS", "3000"))
AUDIO_BITRATE_K = 128
GOP_SECONDS = 2

# HLS output (always on; doubles as UI preview)
HLS_SEGMENT_SECONDS = 2
HLS_LIST_SIZE = 6

API_HOST = os.environ.get("LIVEROOM_HOST", "0.0.0.0")
API_PORT = int(os.environ.get("LIVEROOM_PORT", "8080"))


def ensure_dirs() -> None:
    for d in (DATA_DIR, MEDIA_DIR, CHANNELS_DIR):
        d.mkdir(parents=True, exist_ok=True)
