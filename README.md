# Liveroom Playout

A cloud live playout platform — a "newsroom / live-event studio in the cloud" in the spirit
of LiveU Studio and TVU Channel. Operators upload VOD files, bring in live SRT/RTMP feeds,
schedule them on a rundown, and hot-switch between sources / overlays / ads / fillers at any
moment. Everything is stitched into **one continuous SRT/RTMP mezzanine output** that feeds
any third-party transcoder (e.g. AWS Elemental MediaLive).

## Contents

- **[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)** — the full solution: research on how
  LiveU/TVU do it, requirements, high-level architecture (ingest, playout engine, control
  plane, operator UI), key engineering decisions, and a phased execution roadmap.
- **[`poc/`](poc/)** — a runnable proof of concept (Docker Compose): a GStreamer playout
  engine that switches between an MP4 file, a live feed and a filler slate on one API call,
  with a logo/ticker overlay, emitting a continuous SRT output you can point a transcoder at.
  See [`poc/README.md`](poc/README.md) for the demo walkthrough.

## The core idea

```
live feeds (SRT/RTMP) ─┐
MP4 assets (S3)        ├─► ingest gateway ─► GStreamer mixing bus ─► single encode ─► SRT/RTMP ─► MediaLive / any transcoder
slate & fillers        ┘        ▲                  ▲ overlays
                                └── operator "TAKE" (one click) / scheduler
```

Switching happens on **raw frames inside the engine**, so the output stream never
disconnects, never resets timestamps, and the downstream transcoder never notices a switch.
