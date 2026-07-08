# Liveroom Playout — Cloud Live Playout Architecture

A cloud-based "newsroom / live-event studio" platform: operators upload VOD assets, bring in
live feeds, schedule them on a rundown, and at any moment hot-switch between sources, roll
graphics/ads/fillers — all stitched into **one continuous mezzanine stream (SRT/RTMP)** that
feeds any third-party transcoder (e.g. AWS Elemental MediaLive).

---

## 1. How the professionals do it (research summary)

### TVU Channel (cloud playout / FAST channels)

- Calendar-style scheduling: anyone who can use a web calendar can build a 24/7 channel —
  drag program blocks (files, live feeds, templates) onto a timeline.
- **Live break-ins at any time**: a running scheduled item can be interrupted instantly for
  breaking news, then the schedule resumes.
- Live sources are *paired streams* imported into the schedule: RTMP push, SRT, hardware
  transceivers, TVU Anywhere (bonded cellular apps).
- Graphics: scheduled or manually-inserted overlays, tickers/crawls, EPG output.
- Ad support: scheduled breaks, manual breaks, full **SCTE-35 passthrough** for downstream
  dynamic ad insertion.
- One channel, many simultaneous outputs: linear TV, OTT, pop-up channels, social.

### LiveU Studio (cloud vision mixing / production)

- 100% cloud-native vision mixer operated from the browser: switch up to 12 sources,
  audio mixing, remote guests, graphics.
- Inputs across protocols — LRT (LiveU's bonded protocol), **SRT, RTMP, RTP**, VOD files,
  remote guests (WebRTC) — all **frame-accurately synchronized** before switching.
- One-click distribution to many destinations: RTMP(S), SRT, HLS, MPEG-TS, DASH, CDNs,
  social platforms, and hardware receivers for linear output.

### The key insight (what both share under the hood)

Both products run an **always-on media engine per channel** in the cloud that:

1. **Normalizes every source to a "house format"** — one raster, framerate and audio layout
   (e.g. 1080p25, 48 kHz stereo). Live feeds are decoded and conformed on arrival; files are
   conformed on upload or on the fly.
2. **Switches on an uncompressed mixing bus** — cuts happen on raw frames, so they are
   frame-accurate and invisible to everything downstream. Nobody splices compressed
   bitstreams mid-GOP.
3. **Re-encodes exactly once** into a continuous mezzanine stream whose timestamps never
   reset. The downstream transcoder/CDN never sees a discontinuity — it just sees one
   endless live stream.
4. **Separates contribution from production**: flaky field feeds terminate at an ingest
   gateway (with buffering/retry/failover); the engine pulls a clean local copy.
5. **Never goes black**: a slate/filler layer sits at the bottom of the bus, so loss of any
   input degrades to filler, not to output failure.

This is exactly the model we adopt.

---

## 2. Requirements

### Functional

| # | Requirement |
|---|-------------|
| F1 | Upload VOD assets (MP4/MOV/MXF…) which become schedulable sources |
| F2 | Ingest live feeds via SRT and RTMP push (field encoders, OBS, bonded units) |
| F3 | Build a rundown/schedule (playlist with start times, loop fillers, ad breaks) |
| F4 | Manual override at any moment: one-click TAKE to any source, interrupting the schedule |
| F5 | Graphics: logo bug, lower-thirds, ticker/crawl, full-screen slates |
| F6 | Ads & fillers: manual or scheduled break-ins that return to programming afterwards |
| F7 | Single continuous program output as **SRT (preferred) or RTMP** for a third-party transcoder |
| F8 | Live preview/multiview of all sources and program output in the browser |
| F9 | Multi-channel: each channel is independent (own sources, schedule, output) |

### Non-functional

| # | Requirement |
|---|-------------|
| N1 | Output never stops while the channel is running (slate on input loss) |
| N2 | Switch executes < 500 ms after the click; the cut itself is frame-accurate |
| N3 | Glass-to-glass latency budget: contribution (~1–3 s SRT) + engine (~0.5 s) + transcoder/CDN |
| N4 | 24/7 operation; engine restart recovers automatically to slate + schedule position |
| N5 | Horizontal scaling: 1 channel = 1 engine instance; channels are independent |
| N6 | Cloud-agnostic core (containers); optional AWS conveniences at the edges |

---

## 3. High-level architecture

```mermaid
flowchart LR
    subgraph Contribution["CONTRIBUTION (field)"]
        CAM["Field encoder / bonded unit<br/>(SRT push)"]
        OBS["OBS / vMix / studio<br/>(RTMP push)"]
        UP["Operator uploads<br/>MP4 files"]
    end

    subgraph Cloud["CLOUD PLATFORM"]
        subgraph Ingest["Ingest plane"]
            GW["Ingest Gateway<br/>(MediaMTX)<br/>SRT + RTMP in,<br/>preview out"]
            S3[("Object storage<br/>(S3) VOD assets")]
            NORM["Normalizer<br/>(FFmpeg jobs:<br/>conform to house format,<br/>thumbnails, validation)"]
        end

        subgraph Engine["Playout engine (per channel, GStreamer)"]
            MIX["Raw mixing bus<br/>compositor + audiomixer<br/>slate always at bottom"]
            OVL["Overlay branch<br/>bug / ticker / lower-third"]
            ENC["Single encode<br/>H.264 + AAC → MPEG-TS"]
        end

        subgraph Control["Control plane"]
            API["Channel API<br/>(REST + WebSocket)"]
            SCHED["Scheduler / automation clock<br/>executes the rundown"]
            DB[("Postgres<br/>channels, sources,<br/>rundowns, as-run log")]
        end

        UI["Operator UI (browser)<br/>multiviewer · rundown editor ·<br/>one-click switcher · overlay panel"]
    end

    subgraph Downstream["DISTRIBUTION (out of scope)"]
        ML["Third-party transcoder<br/>(AWS MediaLive, …)"]
        PKG["Packager/CDN<br/>(MediaPackage, CloudFront)"]
    end

    CAM -- SRT --> GW
    OBS -- RTMP --> GW
    UP --> S3 --> NORM --> S3
    GW -- "clean local pull" --> MIX
    S3 -- "file playback" --> MIX
    MIX --> OVL --> ENC
    ENC -- "mezzanine SRT/RTMP<br/>(continuous, never resets)" --> ML --> PKG
    UI <--> API
    API <--> DB
    SCHED --> API
    API -- "take / add source / overlay" --> Engine
    GW -- "low-latency previews (WebRTC/HLS)" --> UI
```

### 3.1 Ingest plane

- **Live contribution — MediaMTX gateway.** Terminates SRT (caller mode from the field)
  and RTMP push. Why a gateway instead of feeding the engine directly:
  - flaky field links reconnect against the gateway, not against the production bus;
  - one ingest point fans out to (a) the engine, (b) browser previews (WebRTC/LL-HLS),
    (c) optional archive recording;
  - protocol conversion for free (SRT⇄RTMP⇄WebRTC⇄HLS).
- **VOD ingest.** Upload → S3 → a normalization job (FFmpeg in a container / Lambda /
  ECS task) conforms the file to house format (constant framerate, target raster, loudness
  to −23 LUFS EBU R128 / −24 LKFS ATSC), generates thumbnails and duration metadata,
  and registers the asset. Normalizing on upload keeps the playout engine's CPU flat and
  playback bulletproof.
- **Optional AWS edge:** AWS MediaConnect in front of the gateway when customers need
  managed, SLA-backed contribution with 2022-7 style redundancy.

### 3.2 Playout engine (the data plane — one process per channel)

The heart of the system. A GStreamer pipeline that never stops:

```mermaid
flowchart LR
    SLATE["Slate/filler<br/>(looped file or generator)<br/>z-order 0 — always present"] --> COMP
    SRC1["Source branch: MP4<br/>urisourcebin → decode →<br/>conform video+audio"] --> COMP["compositor<br/>(video bus)"]
    SRC2["Source branch: live SRT<br/>srtsrc → tsdemux → decode →<br/>conform video+audio"] --> COMP
    SRC1 --> AMIX["audiomixer<br/>(audio bus)"]
    SRC2 --> AMIX
    SLATE --> AMIX
    COMP --> OVL["overlays<br/>(bug, ticker, lower-third)"]
    OVL --> VENC["x264enc<br/>zerolatency, fixed GOP"]
    AMIX --> AENC["aac encode"]
    VENC --> MUX["mpegtsmux"]
    AENC --> MUX
    MUX --> OUT["srtsink (listener)<br/>and/or rtmp2sink"]
```

Design rules:

- **House format**: everything is conformed to one raster/rate (default 1920×1080p25,
  48 kHz stereo, progressive) *before* touching the bus — `videoconvert · videoscale ·
  videorate` + `audioconvert · audioresample`.
- **Switching = z-order/alpha flip on the compositor + mute flip on the audiomixer.**
  The encoder keeps encoding the bus output; PTS never resets; downstream never knows.
- **Slate at z-order 0** guarantees N1: if a live source stalls or a file ends early, the
  viewer sees the slate/filler, never black or a dropped connection. (`fallbackswitch`
  from gst-plugins-rs is the hardened version of this for per-source failover.)
- **Sources attach/detach dynamically** via request pads while the pipeline runs — this is
  the standard GStreamer dynamic-pipeline pattern, and is what makes "add a feed at any
  time" possible without output interruption.
- **Single encode, fixed cadence**: constant GOP (e.g. 1 s / keyint 25), CBR-ish bitrate
  (6–10 Mb/s mezzanine), zerolatency tune — ideal, stable input for MediaLive.
- **Output**: the engine emits the muxed TS on **local UDP** and a co-located
  `srt-live-transmit` relay serves it as an **SRT listener** so the transcoder *pulls*
  (survives transcoder restarts). Keeping the SRT server out of the engine process
  isolates libsrt from the control-plane runtime (a real crash class we hit in the PoC)
  and the same UDP handoff can feed AWS MediaConnect directly. Optionally a parallel
  `tee` to a local HLS preview for the UI's program monitor.
- **Ad breaks / SCTE-35** (roadmap): the engine injects SCTE-35 splice markers into the TS
  at break start/end (`mpegtsmux` supports SCTE sections), so downstream ad insertion
  (MediaTailor etc.) works exactly as with TVU Channel.

### 3.3 Control plane

- **Channel API** (FastAPI): CRUD for channels/sources/rundowns; runtime commands
  (`take`, `preview`, `overlay on/off`, `break`) forwarded to the channel's engine over an
  internal control channel; WebSocket for live status (what's on air, countdown, levels).
- **Scheduler / automation clock**: a per-channel worker that walks the rundown —
  at item boundaries it issues the same `take` commands an operator would. Manual TAKE
  simply preempts it; the scheduler re-syncs at the next boundary (classic broadcast
  automation behavior). Runs from Postgres state so an engine restart resumes correctly.
- **State (Postgres)**: channels, sources, assets, rundowns, as-run log (what actually
  aired and when — needed for ad reconciliation and compliance).

### 3.4 Operator UI

- **Multiviewer**: WebRTC/LL-HLS previews of every input (served by MediaMTX) + program
  output — sub-second monitoring in the browser, no plugins.
- **Switcher panel**: one click per source = `POST /channels/{id}/take` (optionally
  preview/program two-step like a real vision mixer).
- **Rundown editor**: calendar/timeline of items (asset, live feed, ad break, filler loop).
- **Overlay panel**: toggle bug/ticker/lower-thirds, edit ticker text live.

### 3.5 Handoff to the transcoder

The platform's product is the **mezzanine stream**: one continuous H.264/AAC MPEG-TS over
SRT (or RTMP). For AWS MediaLive: create an SRT-caller (or RTMP push) input pointing at the
engine's listener endpoint → MediaLive transcodes the ABR ladder → MediaPackage/CDN.
Because switching happens upstream on raw frames, MediaLive sees zero discontinuities.

---

## 4. Key engineering decisions

| Decision | Choice | Why |
|---|---|---|
| Where to switch | **Decode-to-raw mixing bus** (not TS splicing, not encoder input switching) | Frame-accurate, works across arbitrary codecs/rasters, enables overlays/transitions; splicing compressed streams mid-GOP is fragile and misaligned |
| Engine framework | **GStreamer** (PyGObject control) | Dynamic pipelines at runtime, compositor/audiomixer request pads, SRT/RTMP/TS elements built in, `fallbackswitch` for failover; FFmpeg is superb at transcoding but not at live pipeline rewiring |
| Normalize when | **On upload** for files, on arrival for live | Keeps playout CPU predictable; a bad file fails at ingest, not on air |
| Output posture | **SRT listener** mezzanine (TS-over-UDP loop into an `srt-live-transmit` relay) | Transcoder can drop/reconnect without touching the engine; SRT gives ARQ+encryption over public internet; the relay keeps libsrt's server out of the engine process |
| Contribution isolation | **MediaMTX gateway** between field and engine | Reconnects, protocol conversion, previews and recording without loading the engine |
| Never-black | Slate layer at z-order 0 (+ `fallbackswitch` per source later) | Input loss degrades to filler; output cadence never breaks |
| Scaling unit | **1 channel = 1 engine container** | Channels are isolated; scheduling channels across nodes is a plain orchestration problem (ECS/K8s) |
| Cloud posture | Containers everywhere; AWS (MediaConnect/MediaLive/S3) only at the edges | Core stays portable; AWS pieces are swappable |
| Redundancy (later) | Active/passive engine pair, same schedule clock, downstream input failover in MediaLive | Matches MediaLive's dual-input failover model |

**Latency budget** (typical): field encoder 0.3 s → SRT contribution 0.8–2 s (2–4× RTT) →
gateway ≈0 → engine bus+encode 0.3–0.6 s → mezzanine SRT 0.3–0.8 s → **~2–4 s into the
transcoder**, well inside live-news tolerances.

---

## 5. Execution roadmap

### Phase 0 — Proof of concept ✅ (this repo, `poc/`)
Single channel in Docker Compose: MediaMTX gateway + GStreamer engine + REST API.
Proves: MP4 ⇄ live ⇄ filler hot-switching on one click with a continuous SRT output,
plus a basic logo/ticker overlay. Acceptance: PTS-continuous output across switches.

### Phase 1 — Single-channel MVP (4–8 weeks)
- Control plane: Postgres, channel/source/asset CRUD, auth.
- VOD upload → S3 → normalization worker → asset library.
- Scheduler executing rundowns; manual TAKE preemption; as-run log.
- Operator UI: multiviewer (WebRTC via MediaMTX), switcher, rundown editor.
- Engine hardening: `fallbackswitch` per source, auto-reconnect, restart-to-slate recovery.
- Documented MediaLive hookup (SRT input → HLS out) as the reference downstream.

### Phase 2 — Production platform (8–16 weeks)
- Multi-tenant, multi-channel orchestration (ECS/K8s operator: 1 channel = 1 pod).
- Redundant engines + MediaLive dual-input failover.
- SCTE-35 insertion for ad breaks; break templates; ad reconciliation from as-run log.
- EPG export, recording/archive of program output, metrics (Prometheus) + alerting.

### Phase 3 — Differentiators
- HTML5 graphics engine (wpe/CEF → compositor layer) for rich lower-thirds/tickers.
- Transitions (dissolve/wipe via compositor alpha ramps), audio ducking.
- Remote guests (WebRTC contribution), clip trimming in the browser, AI captions/logging.

---

## 6. Repository layout

```
docs/ARCHITECTURE.md   ← this document
poc/                   ← Phase 0 proof of concept (see poc/README.md)
  docker-compose.yml   ← gateway + engine + sim
  engine/              ← GStreamer playout engine + REST API
  gateway/             ← MediaMTX ingest gateway config
  sim/                 ← fake "field reporter" feed + sample asset generator
```

## 7. Sources

- [TVU Channel — Cloud Playout & FAST Channel Scheduling](https://www.tvunetworks.com/products/tvu-channel/)
- [TVU Networks — Cloud Playout guide](https://www.tvunetworks.com/guides/cloud-playout/)
- [TVU Channel story — SCTE ad-supported playout](https://www.tvunetworks.com/story/tvu-channel/)
- [LiveU Studio — Cloud Video Production](https://www.liveu.tv/products/produce/liveu-studio)
- [LiveU Studio brochure (PDF)](https://www.liveu.tv/wp-content/uploads/2024/09/LiveU-Studio-Brochure.pdf)
- [LiveU Studio support — SRT/RTMP sources](https://studiosupport.liveu.tv/hc/en-us/articles/17094653172123-Pull-live-source)
- [AWS MediaLive — input switching schedule](https://docs.aws.amazon.com/medialive/latest/ug/working-with-schedule.html)
- [AWS blog — automatic failover of file and live inputs](https://aws.amazon.com/blogs/media/how-to-automatic-failover-of-file-and-live-inputs-in-aws-elemental-medialive/)
- [MediaMTX — multi-protocol media server](https://github.com/bluenviron/mediamtx)
- [GStreamer — open source multimedia framework](https://gstreamer.freedesktop.org/)
