# Liveroom Playout — Proof of Concept

Proves the core claim of the [architecture](../docs/ARCHITECTURE.md): **switch between an
MP4 clip, a live feed and a slate/filler on one API call while the SRT output runs
uninterrupted** — the stream a downstream transcoder (e.g. AWS MediaLive) sees never
disconnects and never resets timestamps.

```
sim-feed (ffmpeg "field reporter")
   │ SRT push
   ▼
gateway (MediaMTX)  ◄── OBS / your encoder can push here too (RTMP :1935, SRT :8890)
   │ engine pulls clean copy
   ▼
engine (GStreamer): slate + clips + live on a raw mixing bus ─► x264/AAC ─► MPEG-TS
   │ REST control :8080                             │ local UDP
   └── POST /take/{source} = the one-click switch   ▼
                             srt-live-transmit relay ─► SRT listener :9998 (transcoder pulls)
```

## Run it

```bash
cd poc
docker compose up -d --build            # gateway + engine (demo clips auto-generated)
docker compose --profile demo up -d sim-feed   # start the fake live field feed
```

Watch the program output (this is exactly what MediaLive would ingest):

```bash
ffplay "srt://localhost:9998?mode=caller"
```

You'll see the **slate** — the channel is on air even with nothing scheduled.

## The demo

```bash
# What do we have?
curl -s localhost:8080/status | jq

# Register the live field feed (engine pulls it from the gateway, stays hot)
curl -s -X POST localhost:8080/sources \
  -H 'content-type: application/json' \
  -d '{"id":"field1","uri":"srt://gateway:8890?streamid=read:feed1","name":"Field reporter 1"}' | jq

# ONE-CLICK SWITCHING — watch ffplay while you run these:
curl -s -X POST localhost:8080/take/news-pkg-a | jq .program   # roll a clip
curl -s -X POST localhost:8080/take/field1     | jq .program   # break in live
curl -s -X POST localhost:8080/take/ad-break   | jq .program   # cut to an ad
curl -s -X POST localhost:8080/take/news-pkg-b | jq .program   # next package
curl -s -X POST localhost:8080/take/slate      | jq .program   # back to filler

# Overlays on the running output:
curl -s -X POST localhost:8080/overlay \
  -d '{"bug":"LIVEROOM","ticker":"BREAKING: cloud playout PoC is on air ++ switch live feeds, clips, ads with one click ++"}' \
  -H 'content-type: application/json' | jq .overlays
curl -s -X POST localhost:8080/overlay -d '{"ticker_off":true,"bug_off":true}' \
  -H 'content-type: application/json' | jq .overlays
```

Playout semantics built in:

- **Clips roll from the start on TAKE** (clip-player behavior) and when a clip **ends, the
  channel automatically returns to slate** — the output never goes black.
- **Live sources stay hot** once registered, so a TAKE to them is instant.
- If a source errors or drops, the engine falls back to slate and keeps the output alive.

## Prove the output is continuous

While switching, record and inspect the transport stream:

```bash
ffmpeg -y -i "srt://localhost:9998?mode=caller" -t 60 -c copy /tmp/program.ts
ffprobe -hide_banner /tmp/program.ts          # one video + one audio stream
# PTS should increase monotonically across every switch you performed:
ffprobe -v error -select_streams v:0 -show_entries frame=pts_time -of csv /tmp/program.ts | tail
```

## Feed it to a real transcoder (AWS MediaLive)

1. Expose the engine's `9998/udp` publicly (or run the PoC on an EC2 instance).
2. MediaLive → Create input → **SRT caller** → point it at `srt://<host>:9998`.
3. Attach the input to a channel with your ABR ladder → MediaPackage/CDN.

MediaLive sees one continuous live stream; all switching stays upstream in the engine.

## Push your own live source

OBS → Settings → Stream → Server `rtmp://<host>:1935/mycam`, then:

```bash
curl -s -X POST localhost:8080/sources -H 'content-type: application/json' \
  -d '{"id":"mycam","uri":"rtmp://gateway:1935/mycam","name":"OBS cam"}'
curl -s -X POST localhost:8080/take/mycam
```

Preview any gateway input in the browser: `http://localhost:8888/feed1` (HLS) or
`http://localhost:8889/feed1` (WebRTC).

## What this PoC is not (yet)

No scheduler/rundown, no multiview UI, no SCTE-35 ad markers, no redundancy, single
channel only — that's Phase 1+ in the [roadmap](../docs/ARCHITECTURE.md#5-execution-roadmap).
