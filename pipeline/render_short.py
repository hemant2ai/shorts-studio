"""Render a 1080x1920 vertical Short with 2.5D motion, callouts, captions, and SFX."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from common import STUDIO_ROOT, find_binary

WIDTH = 1080
HEIGHT = 1920
FPS = 30
OVERSAMPLE_W = 1440
OVERSAMPLE_H = 2560


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        Path("C:/Windows/Fonts/arialbd.ttf"),
        Path("C:/Windows/Fonts/segoeuib.ttf"),
        Path("C:/Windows/Fonts/impact.ttf"),
    ]
    for c in candidates:
        if c.exists():
            return ImageFont.truetype(str(c), size)
    return ImageFont.load_default()


def _create_callout_overlay(text: str, out_path: Path) -> None:
    """Create a sleek translucent pill badge overlay at the upper-safe zone."""
    img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font = _load_font(44)
    label = text.strip().upper()
    bbox = draw.textbbox((0, 0), label, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad_x, pad_y = 38, 20
    box_w = tw + pad_x * 2
    box_h = th + pad_y * 2
    x0 = (WIDTH - box_w) // 2
    y0 = 210
    x1 = x0 + box_w
    y1 = y0 + box_h
    draw.rounded_rectangle(
        [x0, y0, x1, y1],
        radius=26,
        fill=(12, 18, 28, 210),
        outline=(56, 189, 248, 235),
        width=4,
    )
    draw.text(
        (x0 + pad_x, y0 + pad_y - 4),
        label,
        font=font,
        fill=(248, 250, 252, 255),
    )
    img.save(out_path)


def _format_ass_time(seconds: float) -> str:
    cs = max(0, int(round(seconds * 100)))
    h = cs // 360000
    cs %= 360000
    m = cs // 6000
    cs %= 6000
    s = cs // 100
    cs %= 100
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _escape_ass(text: str) -> str:
    return text.replace("{", "(").replace("}", ")").replace("\\", "")


def _write_captions_ass(timeline: dict[str, Any], ass_path: Path) -> None:
    """Generate kinetic 2-3 word chunk ASS captions with active-word highlight."""
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial Black,76,&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,7,3,2,70,70,430,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    # Group words into punchy 2-3 word chunks strictly per beat so captions never bleed across scene cuts
    chunks: list[list[dict[str, Any]]] = []
    for beat in timeline["beats"]:
        current: list[dict[str, Any]] = []
        for w in beat.get("words", []):
            current.append(w)
            char_len = sum(len(x["word"]) for x in current)
            if (
                len(current) >= 3
                or (len(current) >= 2 and char_len >= 12)
                or char_len >= 15
                or w["word"].endswith((".", "!", "?", ","))
            ):
                chunks.append(current)
                current = []
        if current:
            chunks.append(current)

    events: list[str] = []
    for chunk in chunks:
        for active_idx, active_word in enumerate(chunk):
            start = active_word["start"]
            if active_idx + 1 < len(chunk):
                end = max(start + 0.05, chunk[active_idx + 1]["start"])
            else:
                end = max(start + 0.06, active_word["end"])

            parts = []
            for idx, item in enumerate(chunk):
                clean = _escape_ass(item["word"].upper())
                if idx == active_idx:
                    parts.append(r"{\c&H001CE8FF&\fscx108\fscy108}" + clean + r"{\r}")
                else:
                    parts.append(clean)
            line_text = " ".join(parts)
            events.append(
                f"Dialogue: 0,{_format_ass_time(start)},{_format_ass_time(end)},Default,,0,0,0,,{line_text}"
            )

    ass_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def _motion_filter(motion: str, frames: int) -> str:
    """Return an FFmpeg zoompan expression tailored for smooth vertical 2.5D motion."""
    f = max(1, frames)
    if motion == "zoom_out":
        return (
            f"zoompan=z='1.16-0.16*(on/{f})':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={f}:s={WIDTH}x{HEIGHT}:fps={FPS}"
        )
    if motion == "pan_left":
        return (
            f"zoompan=z='1.14':"
            f"x='(iw-iw/zoom)*(1-on/{f})':y='ih/2-(ih/zoom/2)':"
            f"d={f}:s={WIDTH}x{HEIGHT}:fps={FPS}"
        )
    if motion == "pan_right":
        return (
            f"zoompan=z='1.14':"
            f"x='(iw-iw/zoom)*(on/{f})':y='ih/2-(ih/zoom/2)':"
            f"d={f}:s={WIDTH}x{HEIGHT}:fps={FPS}"
        )
    if motion == "shake":
        return (
            f"zoompan=z='1.12':"
            f"x='iw/2-(iw/zoom/2)+if(lt(on,10),14*sin(on*2.3),0)':"
            f"y='ih/2-(ih/zoom/2)+if(lt(on,10),12*cos(on*2.7),0)':"
            f"d={f}:s={WIDTH}x{HEIGHT}:fps={FPS}"
        )
    if motion == "pulse":
        return (
            f"zoompan=z='1.06+0.04*sin(on*0.25)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={f}:s={WIDTH}x{HEIGHT}:fps={FPS}"
        )
    # Default: zoom_in
    return (
        f"zoompan=z='1.0+0.15*(on/{f})':"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={f}:s={WIDTH}x{HEIGHT}:fps={FPS}"
    )


def render_short(storyboard_path: Path, skip_clips: bool = False) -> Path:
    project_dir = storyboard_path.parent
    build_dir = project_dir / "build"
    clips_dir = build_dir / "clips"
    overlays_dir = build_dir / "overlays"
    clips_dir.mkdir(parents=True, exist_ok=True)
    overlays_dir.mkdir(parents=True, exist_ok=True)

    timeline_path = build_dir / "timeline.json"
    if not timeline_path.exists():
        raise FileNotFoundError(
            f"Missing {timeline_path}. Run pipeline/tts_sync.py first."
        )

    storyboard = json.loads(storyboard_path.read_text(encoding="utf-8"))
    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))

    ffmpeg = find_binary("ffmpeg")
    sfx_dir = STUDIO_ROOT / "sfx"

    clip_paths: list[Path] = []
    sfx_events: list[tuple[Path, float, float]] = []

    for idx, (beat, tbeat) in enumerate(zip(storyboard["beats"], timeline["beats"])):
        beat_id = tbeat["id"]
        dur = float(tbeat["duration"])
        frames = max(2, int(round(dur * FPS)))
        img_path = (project_dir / beat["image"]).resolve()
        if not img_path.exists():
            raise FileNotFoundError(f"Missing beat image: {img_path}")

        motion = beat.get("motion", "zoom_in")
        callout = (beat.get("callout") or "").strip()
        clip_path = clips_dir / f"{beat_id}.mp4"

        if not (skip_clips and clip_path.exists()):
            zoom_expr = _motion_filter(motion, frames)
            base_vf = (
                f"scale={OVERSAMPLE_W}:{OVERSAMPLE_H}:force_original_aspect_ratio=increase,"
                f"crop={OVERSAMPLE_W}:{OVERSAMPLE_H},{zoom_expr},setsar=1"
            )

            cmd = [ffmpeg, "-y", "-v", "error", "-i", str(img_path)]
            if callout:
                overlay_png = overlays_dir / f"{beat_id}_callout.png"
                _create_callout_overlay(callout, overlay_png)
                cmd.extend(["-i", str(overlay_png)])
                fc = f"[0:v]{base_vf}[bg];[bg][1:v]overlay=0:0:format=auto,format=yuv420p[v]"
                cmd.extend(["-filter_complex", fc, "-map", "[v]"])
            else:
                cmd.extend(["-vf", f"{base_vf},format=yuv420p"])

            cmd.extend(
                [
                    "-t",
                    f"{dur:.4f}",
                    "-r",
                    str(FPS),
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "18",
                    str(clip_path),
                ]
            )
            subprocess.run(cmd, check=True)

        clip_paths.append(clip_path)

        sfx_name = (beat.get("sfx") or "none").strip().lower()
        if sfx_name != "none":
            sfx_file = sfx_dir / f"{sfx_name}.wav"
            if sfx_file.exists():
                when = float(tbeat["start"])
                if sfx_name == "riser":
                    when = max(0.0, float(tbeat["end"]) - 1.15)
                gain = 0.45 if sfx_name in {"whoosh", "riser", "thud"} else 0.35
                sfx_events.append((sfx_file, when, gain))

    # Concatenate video clips
    v_concat = build_dir / "video_concat.txt"
    v_concat.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in clip_paths),
        encoding="utf-8",
    )
    raw_video = build_dir / "video_no_subs.mp4"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(v_concat),
            "-c",
            "copy",
            str(raw_video),
        ],
        check=True,
    )

    # Mix narration + ambient tension bed + beat SFX
    narration_wav = project_dir / timeline["narration_wav"]
    total_dur = float(timeline["total_duration"])
    mixed_audio = build_dir / "mixed_audio.wav"

    audio_inputs = ["-i", str(narration_wav)]
    filter_parts = ["[0:a]volume=1.0[narr]"]
    mix_labels = ["[narr]"]
    next_idx = 1

    ambient_wav = sfx_dir / "ambient_tension.wav"
    if ambient_wav.exists():
        audio_inputs.extend(["-stream_loop", "-1", "-i", str(ambient_wav)])
        fade_out_start = max(0.0, total_dur - 0.8)
        filter_parts.append(
            f"[{next_idx}:a]atrim=0:{total_dur:.4f},volume=0.12,"
            f"afade=t=out:st={fade_out_start:.4f}:d=0.8[amb]"
        )
        mix_labels.append("[amb]")
        next_idx += 1

    for sfx_file, delay_s, gain in sfx_events:
        delay_ms = max(0, int(round(delay_s * 1000)))
        audio_inputs.extend(["-i", str(sfx_file)])
        lbl = f"[sfx{next_idx}]"
        filter_parts.append(
            f"[{next_idx}:a]aresample=44100,aformat=channel_layouts=stereo,"
            f"volume={gain},adelay={delay_ms}|{delay_ms}{lbl}"
        )
        mix_labels.append(lbl)
        next_idx += 1

    filter_parts.append(
        f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0,"
        f"loudnorm=I=-14:TP=-1.5:LRA=7[aout]"
    )

    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-v",
            "error",
            *audio_inputs,
            "-filter_complex",
            ";".join(filter_parts),
            "-map",
            "[aout]",
            "-c:a",
            "pcm_s16le",
            str(mixed_audio),
        ],
        check=True,
    )

    # Burn kinetic ASS captions + subtle top progress bar + attach mixed audio
    ass_path = build_dir / "captions.ass"
    _write_captions_ass(timeline, ass_path)

    output_mp4 = project_dir / "output.mp4"
    fc_final = (
        f"[0:v]ass=captions.ass[sub];"
        f"color=c=#38BDF8@0.9:s={WIDTH}x8:r={FPS}:d={total_dur:.4f}[bar];"
        f"[sub][bar]overlay=x='-w+(w*(t/{total_dur:.4f}))':y=0:shortest=1[vout]"
    )
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-i",
            str(raw_video),
            "-i",
            str(mixed_audio),
            "-filter_complex",
            fc_final,
            "-map",
            "[vout]",
            "-map",
            "1:a",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "19",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(output_mp4),
        ],
        cwd=str(build_dir),
        check=True,
    )

    print(f"Rendered final Short -> {output_mp4}")
    return output_mp4


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python render_short.py <path/to/storyboard.json> [--skip-clips]")
    skip = "--skip-clips" in sys.argv[2:]
    render_short(Path(sys.argv[1]).resolve(), skip_clips=skip)
