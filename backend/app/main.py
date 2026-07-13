"""Liveroom Playout backend.

Serves: the REST control-plane API, the WebSocket status feed, the HLS
program output (/preview), uploaded media (/media), and — when built — the
React frontend as static files at /.
"""

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config
from .api import assets, channel as channel_api, rundown
from .db import Base, engine as db_engine
from .engine import ffmpeg as ff
from .engine.channel import channel
from .scheduler import scheduler
from .ws import hub

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("main")

FRONTEND_DIST = config.ROOT_DIR / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.ensure_dirs()
    Base.metadata.create_all(db_engine)
    version = ff.check_ffmpeg()
    if version:
        log.info("ffmpeg found: %s", version)
    else:
        log.error("ffmpeg NOT found — install it and/or set LIVEROOM_FFMPEG")
    hub.install(asyncio.get_running_loop())
    scheduler.start()
    heartbeat = asyncio.create_task(hub.heartbeat())
    yield
    heartbeat.cancel()
    if channel.engine.running:
        channel.stop()


app = FastAPI(title="Liveroom Playout", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"],
                   allow_headers=["*"])

app.include_router(assets.router)
app.include_router(channel_api.router)
app.include_router(rundown.router)


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await hub.handle(ws)


@app.get("/api/health")
def health():
    return {"ok": True, "ffmpeg": ff.check_ffmpeg() is not None,
            "channel_running": channel.engine.running}


config.ensure_dirs()
app.mount("/preview", StaticFiles(directory=str(config.PREVIEW_DIR)), name="preview")
app.mount("/media", StaticFiles(directory=str(config.MEDIA_DIR)), name="media")

if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")),
              name="fe-assets")

    @app.get("/{path:path}")
    def spa(path: str):
        target = FRONTEND_DIST / path
        if path and target.is_file():
            return FileResponse(target)
        return FileResponse(FRONTEND_DIST / "index.html")
else:
    @app.get("/")
    def no_frontend():
        return JSONResponse({
            "message": "Liveroom Playout API is running. Frontend not built yet "
                       "— run the setup script (scripts/setup.sh or setup.ps1), "
                       "or use the API docs at /docs.",
        })
