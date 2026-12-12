"""Render a true 3D Blender Short and composite callouts, captions, SFX, and audio."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from common import STUDIO_ROOT, find_binary, find_blender
from render_short import HEIGHT, WIDTH, _create_callout_overlay, _write_captions_ass

FPS_3D = 20


def _build_mixed_audio(
    storyboard: dict,
    timeline: dict,
    project_dir: Path,
    mixed_audio: Path,
    ffmpeg: str,
) -> None:
    """Mix silence-trimmed narration, ambient tension bed, and beat SFX."""
    sfx_dir = STUDIO_ROOT / "sfx"
    narration_wav = project_dir / timeline["narration_wav"]
    total_dur = float(timeline["total_duration"])

    sfx_events: list[tuple[Path, float, float]] = []
    for beat, tbeat in zip(storyboard["beats"], timeline["beats"]):
        sfx_name = (beat.get("sfx") or "none").strip().lower()
        if sfx_name == "none":
            continue
        sfx_file = sfx_dir / f"{sfx_name}.wav"
        if not sfx_file.exists():
            continue
        when = float(tbeat["start"])
        if sfx_name == "riser":
            when = max(0.0, float(tbeat["end"]) - 1.15)
        gain = 0.45 if sfx_name in {"whoosh", "riser", "thud"} else 0.35
        sfx_events.append((sfx_file, when, gain))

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


def render_3d_short(
    storyboard_path: Path,
    scene_script: Path,
    skip_blender: bool = False,
) -> Path:
    project_dir = storyboard_path.parent
    build_dir = project_dir / "build"
    frames_dir = build_dir / "frames_3d"
    overlays_dir = build_dir / "overlays"
    overlays_dir.mkdir(parents=True, exist_ok=True)

    timeline_path = build_dir / "timeline.json"
    if not timeline_path.exists():
        raise FileNotFoundError(
            f"Missing {timeline_path}. Run pipeline/tts_sync.py first."
        )

    storyboard = json.loads(storyboard_path.read_text(encoding="utf-8"))
    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
    total_dur = float(timeline["total_duration"])

    if not skip_blender:
        blender = find_blender()
        subprocess.run(
            [
                blender,
                "-b",
                "--gpu-backend",
                "opengl",
                "--python",
                str(scene_script),
                "--",
                str(timeline_path),
                str(frames_dir),
            ],
            check=True,
        )

    ffmpeg = find_binary("ffmpeg")
    mixed_audio = build_dir / "mixed_audio.wav"
    if not mixed_audio.exists():
        _build_mixed_audio(storyboard, timeline, project_dir, mixed_audio, ffmpeg)

    ass_path = build_dir / "captions.ass"
    _write_captions_ass(timeline, ass_path)

    # Pre-render callout overlays per beat and overlay with time-window enable expressions
    inputs = [
        "-framerate",
        str(FPS_3D),
        "-i",
        str(frames_dir / "frame_%04d.png"),
        "-i",
        str(mixed_audio),
    ]
    filter_parts = [
        f"[0:v]scale={WIDTH}:{HEIGHT}:flags=lanczos,fps=30,format=yuv420p[base]"
    ]
    cur_label = "[base]"
    next_idx = 2

    for beat, tbeat in zip(storyboard["beats"], timeline["beats"]):
        callout = (beat.get("callout") or "").strip()
        if not callout:
            continue
        overlay_png = overlays_dir / f"{tbeat['id']}_callout.png"
        if not overlay_png.exists():
            _create_callout_overlay(callout, overlay_png)
        inputs.extend(["-i", str(overlay_png)])
        out_label = f"[ov{next_idx}]"
        s_t = float(tbeat["start"])
        e_t = float(tbeat["end"])
        filter_parts.append(
            f"{cur_label}[{next_idx}:v]overlay=0:0:enable='between(t,{s_t:.4f},{e_t:.4f})'{out_label}"
        )
        cur_label = out_label
        next_idx += 1

    filter_parts.append(f"{cur_label}ass=captions.ass[sub]")
    filter_parts.append(
        f"color=c=#38BDF8@0.9:s={WIDTH}x8:r=30:d={total_dur:.4f}[bar]"
    )
    filter_parts.append(
        f"[sub][bar]overlay=x='-w+(w*(t/{total_dur:.4f}))':y=0:shortest=1[vout]"
    )

    output_3d = project_dir / "output_3d.mp4"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-v",
            "error",
            *inputs,
            "-filter_complex",
            ";".join(filter_parts),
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
            str(output_3d),
        ],
        cwd=str(build_dir),
        check=True,
    )
    print(f"Rendered true 3D Short -> {output_3d}")
    return output_3d


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(
            "Usage: python render_3d.py <storyboard.json> <scene_script.py> [--skip-blender]"
        )
    skip = "--skip-blender" in sys.argv[3:]
    render_3d_short(
        Path(sys.argv[1]).resolve(),
        Path(sys.argv[2]).resolve(),
        skip_blender=skip,
    )
