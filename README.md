# Liveroom Playout

A self-hosted **multi-channel cloud playout studio**: create channels, upload video
files, register live URL sources (SRT / RTMP / HLS / HTTP / MP4), schedule them on a
per-channel rundown, and **hot-switch the running program with one click** — ads, fillers,
squeeze-back overlays (L-band / top band / bottom band / PIP), logo, static text, ticker
and bug included — while one continuous output stream runs the whole time. Start a channel
to warm it up with an HLS preview, then **GO LIVE** with the outputs you choose: SRT
(caller or listener), RTMP, HLS — several at once, attach/detach while running.

- **Backend:** Python (FastAPI) · **Frontend:** React (Vite) · **All video processing:** FFmpeg
- **No Docker, no GStreamer** — runs natively on **Linux and Windows**
- Design background: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) ·
  earlier GStreamer proof-of-concept kept in [`poc/`](poc/)

```
uploads (MP4/MOV/…) ─┐  ┌──────────────────── playout engine (FFmpeg, per channel) ─────────────────────┐
URL sources          ├─►│ producer ══ TS ══► composer (optional) ══ TS ══► output encoder                │─► HLS /preview/{id}/live.m3u8
(srt/rtmp/hls/http)  │  │ (conforms to       L-band/top/bottom/PIP         ticker+bug drawtext,          │─► TS stdout ─► pushers:
slate & fillers ─────┘  │  house format)     + logo + static text          final encode (never restarts) │      SRT caller | SRT listener | RTMP
                        └───────▲───────────────────▲────────────────────────────────────────────────────┘      (N at once, add/remove live)
                        TAKE (click/scheduler)   overlay changes restart only this small stage
```

Switching spawns a new pre-rolled producer and swaps which bytes feed the always-running
encoder — the output stream never disconnects and its timestamps never reset. Squeeze
overlays run in a small restartable "composer" stage with an eased animation (geometry
ported from Instream-Overlay), so changing layouts never drops the outputs either.

---

## 1. Prerequisites

| Tool | Linux | Windows |
|---|---|---|
| Python 3.10+ | `sudo apt install python3 python3-venv` | [python.org](https://www.python.org/downloads/) (tick **Add to PATH**) |
| Node.js 18+ | `sudo apt install nodejs npm` (or nodesource) | [nodejs.org](https://nodejs.org) |
| FFmpeg | `sudo apt install ffmpeg` | `winget install Gyan.FFmpeg` (includes SRT support), then reopen the terminal |

Check: `ffmpeg -version`, `python3 --version` (Windows: `python --version`), `node --version`.

## 2. Setup (one time)

```bash
# Linux / macOS
git clone <this repo> && cd Liveroom-playout
bash scripts/setup.sh
```

```powershell
# Windows PowerShell
git clone <this repo>; cd Liveroom-playout
.\scripts\setup.ps1
# if scripts are blocked:  Set-ExecutionPolicy -Scope Process Bypass
```

This creates a Python venv, installs backend deps, and builds the React frontend.

## 3. Run

```bash
# Linux / macOS
bash scripts/start.sh
```

```powershell
# Windows
.\scripts\start.ps1
```

Open **http://localhost:8080** — the UI, API (`/docs`), and the HLS output are all served
from this one process. (Change port: set `LIVEROOM_PORT`.)

## 4. Using it (walkthrough)

1. **Pick or create a channel** in the channel bar. Every channel has its own assets,
   rundown, overlays, outputs, and engine.
2. **Start the channel** — the engine warms up and the HLS preview appears in the PROGRAM
   monitor within ~5–10 s (slate on air).
3. **GO LIVE** — choose the output form(s):
   - **SRT listener**: the server listens on a port; your transcoder/player *calls in*
     (`srt://<host>:<port>` from MediaLive, ffplay, OBS…). Re-arms automatically when the
     client disconnects.
   - **SRT caller**: pushes to a remote SRT listener (MediaConnect, another server).
   - **RTMP**: pushes to any RTMP ingest (YouTube/Twitch/nginx-rtmp…).
   Add several at once; stop any output with its × chip — the channel keeps running.
4. **Asset Library tab** — drag-drop video files (tag them `content`, `ad`, `filler`) and
   images (tag `graphic` — used for band art, PIP background, logo), and add URL sources:
   `srt://`, `rtmp://`, `rtsp://`, `udp://`, live `.m3u8`, or `https://…/file.mp4`. A
   `filler` file loops forever and is used automatically when a clip ends.
5. **Switcher tab** — click any source to **TAKE** it to air (< 1 s). Clips roll from
   their start; live URLs join the live feed; when a clip ends the engine falls back to
   filler/slate by itself. Overlays:
   - **Squeeze layouts**: L-band, top band, bottom band, PIP — with an eased squeeze
     animation and an optional `graphic` image as band art / PIP backdrop, plus an
     optional auto-remove duration (animates back out).
   - **Logo** (corner selectable) and **static text** (top/center/bottom).
   - **Ticker & bug**: instant text, applied within a frame.
6. **Rundown tab** — schedule assets at wall-clock times (optional fixed duration). The
   scheduler fires the TAKEs per channel; a manual TAKE holds until the next boundary; the
   as-run log shows what aired and why (`manual` / `scheduled` / `fallback`).

## 5. API quick reference

| Method & path | Purpose |
|---|---|
| `GET/POST/DELETE /api/channels[/{cid}]` | channels |
| `POST /api/channels/{cid}/start` / `stop` | engine warm-up (HLS preview) / off air |
| `GET  /api/channels/{cid}/status` | program, overlays, outputs, uptime |
| `POST /api/channels/{cid}/outputs` `{kind, target}` | GO LIVE: `rtmp`, `srt-caller`, `srt-listener` |
| `DELETE /api/channels/{cid}/outputs/{oid}` | stop one live output |
| `POST /api/channels/{cid}/take/{asset_id}` / `take/slate` | the one-click switch |
| `POST /api/channels/{cid}/overlay` | `{ticker, bug, layout, art_asset_id, duration, logo_asset_id, logo_pos, text, text_pos, *_off}` |
| `POST /api/channels/{cid}/assets` (multipart) / `assets/url` | add assets (videos + `graphic` images) |
| `GET/DELETE /api/channels/{cid}/assets[/{id}]` | library |
| `GET/POST/DELETE /api/channels/{cid}/rundown[/{id}]` | schedule |
| `GET /api/channels/{cid}/rundown/asrun` | as-run log |
| `WS /ws` | live status push (all channels) |

Interactive docs: `http://localhost:8080/docs`.

## 6. Configuration (environment variables)

| Var | Default | Meaning |
|---|---|---|
| `LIVEROOM_PORT` / `LIVEROOM_HOST` | `8080` / `0.0.0.0` | API/UI bind |
| `LIVEROOM_DATA` | `./data` | media, HLS output, overlays, SQLite DB |
| `HOUSE_WIDTH/HEIGHT/FPS` | `1280/720/25` | house format |
| `VIDEO_BITRATE_KBPS` | `3000` | output bitrate |
| `LIVEROOM_FFMPEG` / `LIVEROOM_FFPROBE` | from `PATH` | explicit binary paths |
| `LIVEROOM_FONTFILE` | system default | font for overlays/slate (set this on Windows if overlay text doesn't render, e.g. `C:\Windows\Fonts\arial.ttf`) |

## 7. Development

```bash
# backend with reload
./.venv/bin/python -m uvicorn app.main:app --app-dir backend --reload --port 8080
# frontend dev server with hot reload (proxies to :8080)
cd frontend && npm run dev     # http://localhost:5173
```

## 8. Current limits (by design, this milestone)

Switches and overlay-layout changes are clean but not frame-accurate (sub-second splice;
the frame-accurate raw-mixing design is documented in `docs/ARCHITECTURE.md`) · no auth ·
no SCTE-35 markers yet · RTMP *push into* the app isn't supported — bring pull URLs
(the engine pulls SRT/RTMP/HLS directly).
