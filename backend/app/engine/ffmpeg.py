"""FFmpeg command builders + ffprobe wrapper.

Everything video-related is plain FFmpeg, spawned with argument lists
(never shell=True) so commands behave identically on Linux and Windows.

The engine pipeline (see supervisor.py):

    producer ffmpeg  --mpegts bytes-->  output encoder ffmpeg
    (one per program item,               (never restarts: overlays,
     conforms source to house format)     final encode, HLS + SRT/RTMP)
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

from .. import config

LIVE_SCHEMES = ("srt://", "rtmp://", "rtmps://", "rtsp://", "udp://", "rtp://")


def ffmpeg_bin() -> str:
    return os.environ.get("LIVEROOM_FFMPEG") or shutil.which("ffmpeg") or "ffmpeg"


def ffprobe_bin() -> str:
    return os.environ.get("LIVEROOM_FFPROBE") or shutil.which("ffprobe") or "ffprobe"


def check_ffmpeg() -> str | None:
    """Return the ffmpeg version string, or None if not runnable."""
    try:
        out = subprocess.run(
            [ffmpeg_bin(), "-version"], capture_output=True, text=True, timeout=15
        )
        return out.stdout.splitlines()[0] if out.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def probe(location: str, timeout: float = 20.0) -> dict | None:
    """ffprobe a file path or URL; returns parsed JSON or None on failure."""
    cmd = [
        ffprobe_bin(), "-v", "error",
        "-print_format", "json", "-show_format", "-show_streams",
        "-analyzeduration", "3000000", "-probesize", "5000000",
        location,
    ]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if out.returncode != 0:
            return None
        return json.loads(out.stdout)
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return None


def is_live_url(url: str, probe_data: dict | None) -> bool:
    if url.lower().startswith(LIVE_SCHEMES):
        return True
    if probe_data:
        dur = (probe_data.get("format") or {}).get("duration")
        return dur is None  # no duration => live-ish (e.g. live HLS)
    return ".m3u8" in url.lower()


# --------------------------------------------------------------------------
# producers: conform any source to house-format MPEG-TS on stdout
# --------------------------------------------------------------------------

def _conform_args(has_audio: bool) -> list[str]:
    w, h, fps = config.HOUSE_WIDTH, config.HOUSE_HEIGHT, config.HOUSE_FPS
    vf = (
        f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
        f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
        f"fps={fps},format=yuv420p"
    )
    args = ["-vf", vf]
    if has_audio:
        args += ["-af", f"aresample={config.HOUSE_AUDIO_RATE}:async=1000",
                 "-ac", "2"]
    # cheap intermediate encode; the output encoder does the real one
    args += [
        "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
        "-b:v", "6000k", "-g", str(config.HOUSE_FPS),
        "-c:a", "mp2", "-b:a", "192k", "-ar", str(config.HOUSE_AUDIO_RATE),
        "-muxpreload", "0", "-muxdelay", "0",
        "-f", "mpegts", "pipe:1",
    ]
    return args


def producer_cmd(location: str, *, is_live: bool, has_audio: bool,
                 loop: bool = False) -> list[str]:
    """Producer for a file path or URL source."""
    cmd = [ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-nostdin"]
    if not is_live:
        cmd += ["-re"]                      # pace files at realtime
        if loop:
            cmd += ["-stream_loop", "-1"]   # fillers loop forever
    else:
        # live pulls: keep joining latency low, survive jitter
        cmd += ["-fflags", "nobuffer", "-flags", "low_delay"]
    cmd += ["-i", location]
    if not has_audio:
        # guarantee an audio track so the encoder never sees it vanish
        cmd += ["-f", "lavfi", "-i",
                f"anullsrc=r={config.HOUSE_AUDIO_RATE}:cl=stereo",
                "-map", "0:v:0", "-map", "1:a:0", "-shortest"]
    else:
        cmd += ["-map", "0:v:0", "-map", "0:a:0"]
    cmd += _conform_args(has_audio=True)
    return cmd


def slate_cmd(label: str = "LIVEROOM  •  STAND BY") -> list[str]:
    """Built-in generated slate: never depends on any asset existing."""
    w, h, fps = config.HOUSE_WIDTH, config.HOUSE_HEIGHT, config.HOUSE_FPS
    vsrc = f"smptehdbars=size={w}x{h}:rate={fps}"
    vf = (
        f"drawtext=text='{label}':font=Sans:fontsize={h // 14}:fontcolor=white:"
        "borderw=3:bordercolor=black:x=(w-tw)/2:y=(h-th)/2,"
        "format=yuv420p"
    )
    return [
        ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-nostdin",
        "-re",
        "-f", "lavfi", "-i", vsrc,
        "-f", "lavfi", "-i", f"anullsrc=r={config.HOUSE_AUDIO_RATE}:cl=stereo",
        "-map", "0:v:0", "-map", "1:a:0",
        "-vf", vf,
        "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
        "-b:v", "4000k", "-g", str(fps),
        "-c:a", "mp2", "-b:a", "192k", "-ar", str(config.HOUSE_AUDIO_RATE),
        "-muxpreload", "0", "-muxdelay", "0",
        "-f", "mpegts", "pipe:1",
    ]


# --------------------------------------------------------------------------
# output encoder: pipe in, overlays, single encode, HLS (+ optional SRT/RTMP)
# --------------------------------------------------------------------------

def _overlay_filters() -> str:
    """drawtext with textfile+reload=1: the API toggles overlays just by
    rewriting these files — no encoder restart, applied within a frame.
    Paths are relative because the encoder runs with cwd = the channel dir
    (dodges Windows drive-colon escaping inside filter strings)."""
    font = "font=Sans"
    fontfile = os.environ.get("LIVEROOM_FONTFILE")
    if fontfile:
        escaped = fontfile.replace("\\", "/").replace(":", "\\:")
        font = f"fontfile='{escaped}'"
    h = config.HOUSE_HEIGHT
    bug = (
        f"drawtext=textfile=overlays/bug.txt:reload=1:{font}:"
        f"fontsize={h // 20}:fontcolor=white:borderw=3:bordercolor=black:"
        f"x=w-tw-40:y=36"
    )
    ticker = (
        f"drawtext=textfile=overlays/ticker.txt:reload=1:{font}:"
        f"fontsize={h // 24}:fontcolor=white:borderw=3:bordercolor=black:"
        f"x=w-mod(t*{config.HOUSE_WIDTH // 8}\\,w+tw):y=h-th-24"
    )
    return f"{bug},{ticker}"


def encoder_cmd() -> list[str]:
    """The per-channel output encoder. One encode, two fixed sinks:
    HLS preview files (cwd = the channel's preview dir) and MPEG-TS on
    stdout — Python fans stdout out to the live output pushers, so outputs
    can be attached/detached without ever touching this process."""
    fps = config.HOUSE_FPS
    gop = fps * config.GOP_SECONDS
    hls_opts = (
        f"f=hls:hls_time={config.HLS_SEGMENT_SECONDS}:"
        f"hls_list_size={config.HLS_LIST_SIZE}:"
        "hls_flags=delete_segments+independent_segments:"
        "hls_segment_filename=seg_%05d.ts"
    )
    return [
        ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-nostdin",
        # tolerate the timestamp reset that happens at every producer swap
        "-fflags", "+genpts+igndts+discardcorrupt",
        "-f", "mpegts", "-i", "pipe:0",
        "-vf", _overlay_filters() + f",fps={fps}",
        "-fps_mode", "cfr",
        "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
        "-b:v", f"{config.VIDEO_BITRATE_K}k",
        "-maxrate", f"{config.VIDEO_BITRATE_K}k",
        "-bufsize", f"{config.VIDEO_BITRATE_K * 2}k",
        "-g", str(gop), "-keyint_min", str(gop), "-sc_threshold", "0",
        "-c:a", "aac", "-b:a", f"{config.AUDIO_BITRATE_K}k",
        "-ar", str(config.HOUSE_AUDIO_RATE), "-ac", "2",
        "-map", "0:v:0", "-map", "0:a:0",
        "-flags", "+global_header",
        "-f", "tee", f"[{hls_opts}]live.m3u8|[f=mpegts]pipe:1",
    ]


# --------------------------------------------------------------------------
# live output pushers: -c copy relays fed by the encoder's TS stdout
# --------------------------------------------------------------------------

def pusher_cmd(kind: str, target: str) -> list[str]:
    """One live output. kind: 'rtmp' | 'srt-caller' | 'srt-listener'.
    target: rtmp url, srt url, or (listener) a port number/url."""
    base = [ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-nostdin",
            "-f", "mpegts", "-i", "pipe:0", "-c", "copy"]
    if kind == "rtmp":
        return base + ["-f", "flv", target]
    if kind == "srt-caller":
        url = target if target.startswith("srt://") else f"srt://{target}"
        sep = "&" if "?" in url else "?"
        return base + ["-f", "mpegts", f"{url}{sep}mode=caller"
                       if "mode=" not in url else url]
    if kind == "srt-listener":
        port = target.strip()
        if port.startswith("srt://"):
            url = port
            sep = "&" if "?" in url else "?"
            if "mode=" not in url:
                url = f"{url}{sep}mode=listener"
        else:
            url = f"srt://0.0.0.0:{port}?mode=listener"
        return base + ["-f", "mpegts", url]
    raise ValueError(f"unknown output kind: {kind}")
