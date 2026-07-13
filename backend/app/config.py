"""Central configuration. Everything is env-overridable, paths are pathlib
(works on Linux and Windows), and all runtime data lives under DATA_DIR.
"""

import os
from pathlib import Path

# repo_root/backend/app/config.py -> repo_root
ROOT_DIR = Path(__file__).resolve().parent.parent.parent

DATA_DIR = Path(os.environ.get("LIVEROOM_DATA", ROOT_DIR / "data"))
MEDIA_DIR = DATA_DIR / "media"          # uploaded assets
PREVIEW_DIR = DATA_DIR / "preview"      # HLS output (also the UI preview)
OVERLAY_DIR = DATA_DIR / "overlays"     # ticker.txt / bug.txt / logo images
DB_PATH = DATA_DIR / "liveroom.db"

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
    for d in (DATA_DIR, MEDIA_DIR, PREVIEW_DIR, OVERLAY_DIR):
        d.mkdir(parents=True, exist_ok=True)
