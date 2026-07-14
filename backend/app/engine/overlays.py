"""Squeeze-back overlay layouts (L-band, top band, bottom band, PIP), logo and
static text — the ffmpeg "composer" stage.

Pocket geometry and the eased squeeze animation are ported from
ipiyushrajput/Instream-Overlay (backend/codecs.py): POCKETS fractions verbatim,
same smoothstep easing, same fade-in-lockstep for the band art. Adapted from
per-HLS-segment transcoding to one continuous live stream: event_offset is 0
(the composer starts when the overlay activates); with no known end the squeeze
ramps in and holds; when a duration is given the full in+out envelope is baked
in (art fades out in lock-step) and the layout auto-clears afterwards.

The composer is a separate ffmpeg process between the producer relay and the
always-running output encoder, so changing layouts never touches the encoder
or the live outputs.
"""

from dataclasses import dataclass, field
from typing import Optional

from .. import config

# The four squeeze-back overlay types. Each defines the "pocket" the main video
# is squeezed into, as fractions of the full frame: (frac_w, frac_h, frac_x,
# frac_y), from the 1920x1080 spec, applied to any resolution.
# ``pip`` layers the ad/full image BEHIND the (shrunken) video.
OVERLAY_TYPES = {"lband", "top_band", "bottom_band", "pip"}

POCKETS = {
    # video squeezes to top-right; band art fills the freed left/bottom area.
    "lband":       (1460 / 1920, 780 / 1080, 460 / 1920, 0.0),
    # video pushed down; band art across the top.
    "top_band":    (1.0,         930 / 1080, 0.0,         150 / 1080),
    # video pushed up; band art across the bottom.
    "bottom_band": (1.0,         840 / 1080, 0.0,         0.0),
    # video shrinks into a PIP window; ad art fills the rest (behind).
    "pip":         (820 / 1920,  460 / 1080, 1010 / 1920, 310 / 1080),
}

LOGO_POSITIONS = {"tl", "tr", "bl", "br"}
TEXT_POSITIONS = {"top", "center", "bottom"}

T_IN = 0.6   # squeeze-in seconds (smoothstep)
T_OUT = 0.6  # squeeze-out seconds (when a duration is set)


@dataclass
class OverlayState:
    """Everything the composer renders. Held by the engine; any change
    rebuilds the composer process."""
    layout: Optional[str] = None          # one of OVERLAY_TYPES or None
    art_path: Optional[str] = None        # band/ad art image (file path)
    duration: Optional[float] = None      # auto-clear after this many seconds
    logo_path: Optional[str] = None
    logo_pos: str = "tr"
    text: Optional[str] = None
    text_pos: str = "bottom"

    def active(self) -> bool:
        return bool(self.layout or self.logo_path or self.text)

    def to_dict(self) -> dict:
        return {
            "layout": self.layout,
            "art_path": self.art_path,
            "duration": self.duration,
            "logo_path": self.logo_path,
            "logo_pos": self.logo_pos,
            "text": self.text,
            "text_pos": self.text_pos,
        }


def _smoothstep_expr(duration: Optional[float], t_in: float, t_out: float) -> str:
    """Eased squeeze factor e(t) in [0,1]. Continuous-stream form of the
    Instream-Overlay expression with event_offset=0: ramp 0->1 over [0,t_in];
    hold; if duration is known, ramp 1->0 over [duration-t_out, duration]."""
    if duration is None:
        s = f"(clip(t/{t_in:.3f},0,1))"
    else:
        d_off = max(0.0, duration - t_out)
        s = (f"(clip(t/{t_in:.3f},0,1)*"
             f"(1-clip((t-{d_off:.3f})/{t_out:.3f},0,1)))")
    return f"({s}*{s}*(3-2*{s}))"  # smoothstep


def _art_alpha_ops(duration: Optional[float], t_in: float, t_out: float) -> str:
    """fade alpha ops that keep the band art in lock-step with the squeeze, so
    the graphic is gone the instant the video returns to full frame."""
    ops = [f"fade=t=in:st=0:d={t_in:.3f}:alpha=1"]
    if duration is not None:
        st = max(0.0, duration - t_out)
        ops.append(f"fade=t=out:st={st:.4f}:d={t_out:.3f}:alpha=1")
    return "," + ",".join(ops)


def _esc_text(text: str) -> str:
    """Escape for a drawtext text= value inside -filter_complex."""
    out = text.replace("\\", "\\\\")
    for ch in (":", "'", ",", ";", "[", "]", "%"):
        out = out.replace(ch, "\\" + ch)
    return out


def build_composer_filter(state: OverlayState, art_input: Optional[int],
                          logo_input: Optional[int]) -> str:
    """-filter_complex for the composer. Input 0 = program video (mpegts pipe);
    art_input/logo_input are the ffmpeg input indices of those images (None if
    absent). Output pad [outv]."""
    W, H, fps = config.HOUSE_WIDTH, config.HOUSE_HEIGHT, config.HOUSE_FPS
    parts: list[str] = []
    cur = "[0:v]"

    if state.layout:
        fw, fh, fx, fy = POCKETS[state.layout]
        Wt = max(2, round(W * fw))
        Ht = max(2, round(H * fh))
        Xt = round(W * fx)
        Yt = round(H * fy)
        E = _smoothstep_expr(state.duration, T_IN, T_OUT)
        wexpr = f"floor(({W}-({E})*({W}-{Wt}))/2)*2"
        hexpr = f"floor(({H}-({E})*({H}-{Ht}))/2)*2"
        xexpr = f"({E})*{Xt}"
        yexpr = f"({E})*{Yt}"

        # fast_bilinear is markedly cheaper and imperceptible for the moving
        # squeeze; only the animated pocket scale needs per-frame eval.
        parts.append(
            f"{cur}scale=w='{wexpr}':h='{hexpr}':eval=frame:flags=fast_bilinear,"
            f"setsar=1[sq]"
        )
        parts.append(f"color=c=black:s={W}x{H}:r={fps}[bg]")
        if art_input is not None:
            alpha = _art_alpha_ops(state.duration, T_IN, T_OUT)
            parts.append(
                f"[{art_input}:v]scale={W}:{H}:flags=fast_bilinear,"
                f"format=rgba{alpha}[art]"
            )
        if state.layout == "pip" and art_input is not None:
            # ad art behind, shrunken video on top
            parts.append("[bg][art]overlay=0:0:shortest=1[base]")
            parts.append(
                f"[base][sq]overlay=x='{xexpr}':y='{yexpr}':eval=frame:shortest=1[m]"
            )
        else:
            # bands: video on black, band art on top (transparent pocket
            # reveals the video). Art overlay is static at 0:0 — its
            # time-varying alpha is baked into [art] via fade.
            parts.append(
                f"[bg][sq]overlay=x='{xexpr}':y='{yexpr}':eval=frame:shortest=1"
                + ("[m0]" if art_input is not None else "[m]")
            )
            if art_input is not None:
                parts.append("[m0][art]overlay=0:0:shortest=1[m]")
        cur = "[m]"

    if logo_input is not None:
        margin = 40
        lh = H // 8
        parts.append(f"[{logo_input}:v]scale=-1:{lh}[logo]")
        pos = {
            "tl": f"{margin}:{margin}",
            "tr": f"main_w-overlay_w-{margin}:{margin}",
            "bl": f"{margin}:main_h-overlay_h-{margin}",
            "br": f"main_w-overlay_w-{margin}:main_h-overlay_h-{margin}",
        }[state.logo_pos if state.logo_pos in LOGO_POSITIONS else "tr"]
        parts.append(f"{cur}[logo]overlay={pos}[l]")
        cur = "[l]"

    if state.text:
        font = f"fontsize={H // 16}:fontcolor=white:borderw=4:bordercolor=black"
        y = {
            "top": "h*0.08",
            "center": "(h-th)/2",
            "bottom": "h-th-h*0.08",
        }[state.text_pos if state.text_pos in TEXT_POSITIONS else "bottom"]
        parts.append(
            f"{cur}drawtext=text='{_esc_text(state.text)}':font=Sans:{font}:"
            f"x=(w-tw)/2:y={y}[t]"
        )
        cur = "[t]"

    parts.append(f"{cur}format=yuv420p[outv]")
    return ";".join(parts)


def composer_cmd(ffmpeg_bin: str, state: OverlayState) -> list[str]:
    """The composer process: program TS on stdin, composited TS on stdout.
    Audio passes through untouched (-c:a copy) so only video is re-encoded."""
    cmd = [ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-nostdin",
           "-fflags", "+genpts+igndts",
           "-f", "mpegts", "-i", "pipe:0"]
    art_input = logo_input = None
    n = 1
    if state.layout and state.art_path:
        cmd += ["-loop", "1", "-i", state.art_path]
        art_input = n
        n += 1
    if state.logo_path:
        cmd += ["-loop", "1", "-i", state.logo_path]
        logo_input = n
        n += 1

    cmd += [
        "-filter_complex", build_composer_filter(state, art_input, logo_input),
        "-map", "[outv]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
        "-b:v", "6000k", "-g", str(config.HOUSE_FPS),
        "-c:a", "copy",
        "-muxpreload", "0", "-muxdelay", "0",
        "-f", "mpegts", "pipe:1",
    ]
    return cmd
