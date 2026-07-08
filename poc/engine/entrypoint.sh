#!/bin/sh
set -e

ASSETS_DIR="${ASSETS_DIR:-/assets}"
mkdir -p "$ASSETS_DIR"

# Generate self-contained demo assets so the PoC needs no binary files in git.
gen() {
    name="$1"; label="$2"; secs="$3"; src="$4"
    f="$ASSETS_DIR/$name.mp4"
    [ -f "$f" ] && return
    echo "generating $f ..."
    ffmpeg -loglevel error -y \
        -f lavfi -i "$src=size=1280x720:rate=25" \
        -f lavfi -i "sine=frequency=$5:sample_rate=48000" \
        -t "$secs" \
        -vf "drawtext=text='$label  %{pts\\:hms}':fontsize=52:fontcolor=white:box=1:boxcolor=black@0.6:x=(w-tw)/2:y=(h-th)/2" \
        -c:v libx264 -preset veryfast -pix_fmt yuv420p -g 50 \
        -c:a aac -b:a 128k -ac 2 \
        "$f"
}

gen "news-pkg-a" "NEWS PACKAGE A" 30 "testsrc2"  440
gen "news-pkg-b" "NEWS PACKAGE B" 30 "smptebars" 660
gen "ad-break"   "AD BREAK"       10 "testsrc"   880

# SRT output relay: the engine emits MPEG-TS on local UDP; srt-live-transmit
# serves it as an SRT listener that any transcoder (MediaLive etc.) can pull.
SRT_PORT="${SRT_PORT:-9998}"
UDP_PORT="${UDP_PORT:-10000}"
(
    while true; do
        srt-live-transmit -q "udp://:${UDP_PORT}" "srt://:${SRT_PORT}?mode=listener" || true
        sleep 1
    done
) &

export OUTPUT_URI="${OUTPUT_URI:-udp://127.0.0.1:${UDP_PORT}}"
exec uvicorn app:app --host 0.0.0.0 --port 8080
