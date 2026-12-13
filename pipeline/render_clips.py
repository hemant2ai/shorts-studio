"""Assemble raw video clips (e.g., Google Omni web exports) into a 1080x1920 Short.

Handles arbitrary MP4/MOV clips (or fallback still images), optionally trims the
bottom-right watermark, matches each clip to the beat's silence-trimmed TTS
duration, overlays callout pills, mixes SFX + ambient tension bed, burns kinetic
word-highlighted ASS captions, and normalizes audio to -14 LUFS.

Usage:
  python pipeline/render_clips.py <storyboard.json> [--out output_clips.mp4]
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from common import STUDIO_ROOT, find_binary
from render_short import (
    FPS,
    HEIGHT,
    OVERSAMPLE_H,
    OVERSAMPLE_W,
    WIDTH,
    _create_callout_overlay,
    _motion_filter,
    _write_captions_ass,
)
from tts_sync import build_voiceover


def _probe_duration(ffprobe: str, path: Path) -> float:
    out = subprocess.check_output(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    ).strip()
    return float(out)


def _has_audio_stream(ffprobe: str, path: Path) -> bool:
    out = subprocess.check_output(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        text=True,
    ).strip()
    return out == "audio"


def _watermark_crop_filter(mode: Any) -> str:
    if not mode:
        return ""
    if str(mode).lower() == "wide":
        return "crop=iw*0.90:ih*0.90:iw*0.05:ih*0.03,"
    # Bottom-right biased crop (7.5% bottom / 6.5% right) cleanly clears Flow's corner diamond without cropping heads
    return "crop=iw*0.92:ih*0.92:iw*0.015:ih*0.005,"


def render_clips_short(
    storyboard_path: Path,
    out_name: str = "output_clips.mp4",
) -> Path:
    project_dir = storyboard_path.parent
    build_dir = project_dir / "build"
    clips_dir = build_dir / "clips_norm"
    overlays_dir = build_dir / "overlays"
    clips_dir.mkdir(parents=True, exist_ok=True)
    overlays_dir.mkdir(parents=True, exist_ok=True)

    timeline_path = build_dir / "timeline.json"
    if not timeline_path.exists():
        timeline_path = build_voiceover(storyboard_path)

    storyboard = json.loads(storyboard_path.read_text(encoding="utf-8"))
    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
    default_crop_wm = storyboard.get("crop_watermark", "corner")
    clip_audio_gain = float(storyboard.get("clip_audio_gain", 0.24))
    show_progress_bar = bool(storyboard.get("progress_bar", False))

    ffmpeg = find_binary("ffmpeg")
    ffprobe = find_binary("ffprobe")
    sfx_dir = STUDIO_ROOT / "sfx"

    clip_paths: list[Path] = []
    foley_paths: list[Path] = []
    sfx_events: list[tuple[Path, float, float]] = []

    for beat, tbeat in zip(storyboard["beats"], timeline["beats"]):
        beat_id = tbeat["id"]
        target_dur = float(tbeat["duration"])
        out_clip = clips_dir / f"{beat_id}.mp4"
        out_foley = clips_dir / f"{beat_id}_foley.wav"
        callout = (beat.get("callout") or "").strip()

        clip_rel = beat.get("clip")
        if clip_rel:
            src_clip = (project_dir / clip_rel).resolve()
            if not src_clip.exists():
                raise FileNotFoundError(f"Missing beat clip: {src_clip}")

            src_total = _probe_duration(ffprobe, src_clip)
            c_start = float(beat.get("clip_start", 0.0))
            c_end = float(beat.get("clip_end", src_total))
            c_end = min(src_total, max(c_start + 0.2, c_end))
            seg_dur = c_end - c_start

            crop_wm = beat.get("crop_watermark", default_crop_wm)
            wm_filter = _watermark_crop_filter(crop_wm)

            # Match clip segment smoothly to target narration beat duration
            ratio = target_dur / seg_dur
            if 0.72 <= ratio <= 1.38:
                pts_filter = f"setpts={ratio:.6f}*(PTS-STARTPTS),"
                loop_args: list[str] = []
            else:
                pts_filter = "setpts=PTS-STARTPTS,"
                loop_args = ["-stream_loop", "-1"] if seg_dur < target_dur else []

            base_vf = (
                f"trim=start={c_start:.4f}:end={c_end:.4f},{pts_filter}"
                f"{wm_filter}"
                f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={WIDTH}:{HEIGHT},unsharp=5:5:0.6:5:5:0.0,fps={FPS},setsar=1"
            )
            cmd = [ffmpeg, "-y", "-v", "error", *loop_args, "-i", str(src_clip)]

            if clip_audio_gain > 0 and _has_audio_stream(ffprobe, src_clip):
                tempo = seg_dur / target_dur if 0.72 <= ratio <= 1.38 else 1.0
                tempo = min(1.5, max(0.65, tempo))
                fade_st = max(0.0, target_dur - 0.05)
                af = (
                    f"atrim=start={c_start:.4f}:end={c_end:.4f},asetpts=PTS-STARTPTS,"
                    f"atempo={tempo:.5f},aresample=44100,aformat=channel_layouts=stereo,"
                    f"afade=t=in:d=0.04,afade=t=out:st={fade_st:.4f}:d=0.05,"
                    f"apad=whole_dur={target_dur:.4f},atrim=0:{target_dur:.4f}"
                )
                subprocess.run(
                    [
                        ffmpeg,
                        "-y",
                        "-v",
                        "error",
                        *loop_args,
                        "-i",
                        str(src_clip),
                        "-vn",
                        "-af",
                        af,
                        "-c:a",
                        "pcm_s16le",
                        str(out_foley),
                    ],
                    check=True,
                )
            else:
                subprocess.run(
                    [
                        ffmpeg,
                        "-y",
                        "-v",
                        "error",
                        "-f",
                        "lavfi",
                        "-i",
                        "anullsrc=r=44100:cl=stereo",
                        "-t",
                        f"{target_dur:.4f}",
                        "-c:a",
                        "pcm_s16le",
                        str(out_foley),
                    ],
                    check=True,
                )
        else:
            img_rel = beat.get("image")
            if not img_rel:
                raise ValueError(f"Beat {beat_id} must specify 'clip' or 'image'.")
            img_path = (project_dir / img_rel).resolve()
            if not img_path.exists():
                raise FileNotFoundError(f"Missing beat image: {img_path}")
            frames = max(2, int(round(target_dur * FPS)))
            zoom_expr = _motion_filter(beat.get("motion", "zoom_in"), frames)
            base_vf = (
                f"scale={OVERSAMPLE_W}:{OVERSAMPLE_H}:force_original_aspect_ratio=increase,"
                f"crop={OVERSAMPLE_W}:{OVERSAMPLE_H},{zoom_expr},setsar=1"
            )
            cmd = [ffmpeg, "-y", "-v", "error", "-i", str(img_path)]
            subprocess.run(
                [
                    ffmpeg,
                    "-y",
                    "-v",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    "anullsrc=r=44100:cl=stereo",
                    "-t",
                    f"{target_dur:.4f}",
                    "-c:a",
                    "pcm_s16le",
                    str(out_foley),
                ],
                check=True,
            )
        foley_paths.append(out_foley)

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
                "-an",
                "-t",
                f"{target_dur:.4f}",
                "-r",
                str(FPS),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "18",
                str(out_clip),
            ]
        )
        subprocess.run(cmd, check=True)
        clip_paths.append(out_clip)

        sfx_name = (beat.get("sfx") or "none").strip().lower()
        if sfx_name != "none":
            sfx_file = sfx_dir / f"{sfx_name}.wav"
            if sfx_file.exists():
                when = float(tbeat["start"])
                if sfx_name == "riser":
                    when = max(0.0, float(tbeat["end"]) - 1.15)
                gain = 0.45 if sfx_name in {"whoosh", "riser", "thud"} else 0.35
                sfx_events.append((sfx_file, when, gain))

    v_concat = build_dir / "clips_concat.txt"
    v_concat.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in clip_paths),
        encoding="utf-8",
    )
    raw_video = build_dir / "clips_no_subs.mp4"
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

    foley_concat = build_dir / "foley_concat.txt"
    foley_concat.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in foley_paths),
        encoding="utf-8",
    )
    clip_foley_wav = build_dir / "clip_foley.wav"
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
            str(foley_concat),
            "-c:a",
            "pcm_s16le",
            str(clip_foley_wav),
        ],
        check=True,
    )

    narration_wav = project_dir / timeline["narration_wav"]
    total_dur = float(timeline["total_duration"])
    mixed_audio = build_dir / "mixed_audio_clips.wav"

    audio_inputs = ["-i", str(narration_wav)]
    filter_parts = ["[0:a]volume=1.0[narr]"]
    mix_labels = ["[narr]"]
    next_idx = 1

    if clip_audio_gain > 0 and clip_foley_wav.exists():
        audio_inputs.extend(["-i", str(clip_foley_wav)])
        filter_parts.append(
            f"[{next_idx}:a]atrim=0:{total_dur:.4f},volume={clip_audio_gain:.3f}[foley]"
        )
        mix_labels.append("[foley]")
        next_idx += 1

    ambient_wav = sfx_dir / "ambient_tension.wav"
    if ambient_wav.exists():
        audio_inputs.extend(["-stream_loop", "-1", "-i", str(ambient_wav)])
        fade_out_start = max(0.0, total_dur - 0.8)
        filter_parts.append(
            f"[{next_idx}:a]atrim=0:{total_dur:.4f},volume=0.07,"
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

    ass_path = build_dir / "captions.ass"
    _write_captions_ass(timeline, ass_path)

    output_mp4 = project_dir / out_name
    if show_progress_bar:
        fc_final = (
            f"[0:v]ass=captions.ass[sub];"
            f"color=c=#38BDF8@0.9:s={WIDTH}x8:r={FPS}:d={total_dur:.4f}[bar];"
            f"[sub][bar]overlay=x='-w+(w*(t/{total_dur:.4f}))':y=0:shortest=1[vout]"
        )
    else:
        fc_final = "[0:v]ass=captions.ass[vout]"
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
    print(f"Rendered clip-assembled Short -> {output_mp4}")
    return output_mp4


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(
            "Usage: python render_clips.py <storyboard.json> [--out output_clips.mp4]"
        )
    out_file = "output_clips.mp4"
    if "--out" in sys.argv:
        idx = sys.argv.index("--out")
        if idx + 1 < len(sys.argv):
            out_file = sys.argv[idx + 1]
    render_clips_short(Path(sys.argv[1]).resolve(), out_name=out_file)
