# Liveroom Playout

A self-hosted **cloud playout studio**: upload video files, register live URL sources
(SRT / RTMP / HLS / HTTP / MP4), schedule them on a rundown, and **hot-switch the running
program with one click** — ads, fillers, and text overlays included — while one continuous
output stream runs the whole time (HLS always, plus optional SRT/RTMP push into any
transcoder such as AWS MediaLive).

- **Backend:** Python (FastAPI) · **Frontend:** React (Vite) · **All video processing:** FFmpeg
- **No Docker, no GStreamer** — runs natively on **Linux and Windows**
- Design background: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) ·
  earlier GStreamer proof-of-concept kept in [`poc/`](poc/)

```
uploads (MP4/MOV/…) ─┐   ┌──────────────── playout engine (FFmpeg) ───────────────┐
URL sources          ├──►│ producer ffmpeg ══ MPEG-TS bytes ══► output encoder     │──► HLS  /preview/live.m3u8
(srt/rtmp/hls/http)  │   │ (conforms source     (Python relay)  (overlays + x264/  │──► SRT  (optional push)
slate & fillers ─────┘   │  to house format)                     AAC, never stops) │──► RTMP (optional push)
                         └──────────▲──────────────────────────────────▲───────────┘
                             TAKE (one click / scheduler)      drawtext ticker+bug
```

Switching spawns a new pre-rolled producer and swaps which bytes feed the always-running
encoder — the output stream never disconnects and its timestamps never reset.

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

1. **Start the channel** (top-right button). Optionally enter an SRT and/or RTMP push URL —
   e.g. your transcoder's ingest (`srt://host:9998`, `rtmp://.../streamkey`). HLS output is
   always on regardless. You'll see the built-in slate in the PROGRAM monitor within ~5–10 s.
2. **Asset Library tab** — drag-drop video files (tag them `content`, `ad`, or `filler`) and
   add URL sources: `srt://`, `rtmp://`, `rtsp://`, `udp://`, live `.m3u8`, or plain
   `https://…/file.mp4`. A `filler` file loops forever and is also used automatically when a
   clip ends.
3. **Switcher tab** — click any source to **TAKE** it to air (< 1 s). Clips roll from their
   start; live URLs join the live feed. When a clip ends the engine cuts to your filler (or
   slate) by itself — the output never goes black. Set **ticker** and **bug** overlay text;
   they appear on the output within a frame, and `Off` removes them.
4. **Rundown tab** — schedule assets at wall-clock times (optional fixed duration). The
   scheduler fires the TAKEs; a manual TAKE holds until the next scheduled boundary. The
   as-run log shows what actually aired and why (`manual` / `scheduled` / `fallback`).
5. **Consume the output**:
   - HLS: `http://<host>:8080/preview/live.m3u8` (any player: VLC, hls.js, `ffplay`)
   - SRT/RTMP: whatever push URLs you configured at channel start — point them at
     MediaLive/OBS/nginx-rtmp/etc.

## 5. API quick reference

| Method & path | Purpose |
|---|---|
| `POST /api/channel/start` `{srt_url?, rtmp_url?}` | go on air |
| `POST /api/channel/stop` | off air |
| `GET  /api/channel/status` | program, overlays, outputs, uptime |
| `POST /api/channel/take/{asset_id}` / `take/slate` | the one-click switch |
| `POST /api/channel/overlay` `{ticker?, bug?, ticker_off?, bug_off?}` | overlays |
| `POST /api/assets` (multipart) / `POST /api/assets/url` | add assets |
| `GET/DELETE /api/assets[/{id}]` | library |
| `GET/POST/DELETE /api/rundown[/{id}]` | schedule |
| `GET /api/rundown/asrun` | as-run log |
| `WS /ws` | live status push |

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

Single channel · switch is clean but not frame-accurate (sub-second splice; the
frame-accurate raw-mixing design is documented in `docs/ARCHITECTURE.md`) · no auth ·
no SCTE-35 markers yet · RTMP *push into* the app isn't supported — bring pull URLs
(the engine pulls SRT/RTMP/HLS directly).
