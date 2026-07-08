"""REST control API for the Liveroom PoC playout engine.

Endpoints:
  GET  /status                      what's on air, sources, overlays
  GET  /sources                     source registry
  POST /sources                     {"id": "pkg1", "uri": "file:///assets/news-a.mp4", "name": "..."}
  DELETE /sources/{id}
  POST /take/{id}                   the one-click switch ("slate" always exists)
  POST /overlay                     {"ticker": "...", "bug": "..."} / {"ticker_off": true, ...}
"""

import glob
import logging
import os
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from pipeline import PlayoutEngine

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("api")

OUTPUT_URI = os.environ.get("OUTPUT_URI", "srt://:9998?mode=listener")
WIDTH = int(os.environ.get("HOUSE_WIDTH", "1280"))
HEIGHT = int(os.environ.get("HOUSE_HEIGHT", "720"))
FPS = int(os.environ.get("HOUSE_FPS", "25"))
BITRATE = int(os.environ.get("VIDEO_BITRATE_KBPS", "3000"))
ASSETS_DIR = os.environ.get("ASSETS_DIR", "/assets")

engine: Optional[PlayoutEngine] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global engine
    engine = PlayoutEngine(OUTPUT_URI, WIDTH, HEIGHT, FPS, BITRATE)
    engine.start()
    # auto-register any assets shipped with the PoC so the demo works instantly
    for path in sorted(glob.glob(os.path.join(ASSETS_DIR, "*.mp4"))):
        sid = os.path.splitext(os.path.basename(path))[0]
        try:
            engine.add_source(sid, f"file://{path}", name=sid.replace("-", " ").title())
            log.info("registered asset %s", sid)
        except ValueError:
            pass
    yield
    engine.stop()


app = FastAPI(title="Liveroom PoC playout engine", lifespan=lifespan)


class NewSource(BaseModel):
    id: str
    uri: str
    name: Optional[str] = None


class Overlay(BaseModel):
    ticker: Optional[str] = None
    bug: Optional[str] = None
    ticker_off: bool = False
    bug_off: bool = False


@app.get("/status")
def status():
    return engine.status()


@app.get("/sources")
def sources():
    return engine.status()["sources"]


@app.post("/sources", status_code=201)
def add_source(body: NewSource):
    try:
        return engine.add_source(body.id, body.uri, body.name)
    except ValueError as e:
        raise HTTPException(409, str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"failed to attach source: {e}")


@app.delete("/sources/{sid}")
def remove_source(sid: str):
    try:
        engine.remove_source(sid)
    except ValueError as e:
        raise HTTPException(404, str(e))
    return {"removed": sid}


@app.post("/take/{sid}")
def take(sid: str):
    try:
        return engine.take(sid)
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.post("/overlay")
def overlay(body: Overlay):
    return engine.set_overlay(body.ticker, body.bug, body.ticker_off, body.bug_off)
