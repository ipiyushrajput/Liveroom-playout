#!/bin/sh
# Simulated field reporter: endless test pattern + burnt-in clock + tone,
# pushed to the ingest gateway as SRT (like a bonded field unit would).
set -e

GATEWAY="${GATEWAY:-gateway}"
STREAM="${STREAM:-feed1}"

exec ffmpeg -loglevel warning -re \
    -f lavfi -i "testsrc2=size=1280x720:rate=25" \
    -f lavfi -i "sine=frequency=220:sample_rate=48000" \
    -vf "drawtext=text='LIVE FIELD FEED  %{localtime}':fontsize=48:fontcolor=yellow:box=1:boxcolor=black@0.6:x=(w-tw)/2:y=80" \
    -c:v libx264 -preset veryfast -tune zerolatency -b:v 2500k -g 50 -pix_fmt yuv420p \
    -c:a aac -b:a 128k -ac 2 \
    -f mpegts "srt://${GATEWAY}:8890?streamid=publish:${STREAM}"
