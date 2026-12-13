"""Automated local video QA analyzer (ffprobe, LUFS loudness, silence gaps, key frames)."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from common import find_binary


def _parse_ebur128(stderr_text: str) -> dict[str, float | None]:
    lufs = None
    lra = None
    m_i = re.findall(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", stderr_text)
    if m_i:
        lufs = float(m_i[-1])
    m_lra = re.findall(r"LRA:\s*(-?\d+(?:\.\d+)?)\s*LU", stderr_text)
    if m_lra:
        lra = float(m_lra[-1])
    return {"integrated_lufs": lufs, "lra_lu": lra}


def _detect_silences(ffmpeg: str, video_path: Path) -> list[dict[str, float]]:
    proc = subprocess.run(
        [
            ffmpeg,
            "-i",
            str(video_path),
            "-af",
            "silencedetect=noise=-35dB:d=0.6",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
    )
    starts = [
        float(m.group(1))
        for m in re.finditer(r"silence_start:\s*(\d+(?:\.\d+)?)", proc.stderr)
    ]
    ends = [
        (float(m.group(1)), float(m.group(2)))
        for m in re.finditer(
            r"silence_end:\s*(\d+(?:\.\d+)?)\s*\|\s*silence_duration:\s*(\d+(?:\.\d+)?)",
            proc.stderr,
        )
    ]
    gaps = []
    for idx, (end_t, dur) in enumerate(ends):
        start_t = starts[idx] if idx < len(starts) else max(0.0, end_t - dur)
        gaps.append({"start": round(start_t, 2), "end": round(end_t, 2), "duration": round(dur, 2)})
    return gaps


def analyze_video_qa(video_path: Path, out_dir: Path | None = None) -> dict[str, Any]:
    """Probe streams, measure loudness/silences, extract 5 inspection frames, and save qa_report.json."""
    src = video_path.resolve()
    if not src.exists():
        raise FileNotFoundError(f"Video not found: {src}")

    ffprobe = find_binary("ffprobe")
    ffmpeg = find_binary("ffmpeg")

    probe_raw = subprocess.check_output(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,codec_name,width,height,r_frame_rate,channels,sample_rate,duration:format=duration,size,bit_rate",
            "-of",
            "json",
            str(src),
        ],
        text=True,
    )
    probe_json = json.loads(probe_raw)
    streams = probe_json.get("streams", [])
    fmt = probe_json.get("format", {})
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), {})
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), {})

    duration = float(fmt.get("duration") or v_stream.get("duration") or 0.0)
    fps_raw = str(v_stream.get("r_frame_rate", "0/1"))
    num, _, den = fps_raw.partition("/")
    fps = round(float(num) / max(1.0, float(den or 1)), 2)

    ebur_proc = subprocess.run(
        [ffmpeg, "-i", str(src), "-af", "ebur128", "-f", "null", "-"],
        capture_output=True,
        text=True,
    )
    loudness = _parse_ebur128(ebur_proc.stderr) if a_stream else {"integrated_lufs": None, "lra_lu": None}
    silences = _detect_silences(ffmpeg, src) if a_stream else []

    report_dir = (out_dir or (src.parent / "build")).resolve()
    frames_dir = report_dir / "qa_frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    stamps = sorted(
        {
            round(max(0.2, min(max(0.2, duration - 0.3), t)), 2)
            for t in (0.5, duration * 0.25, duration * 0.5, duration * 0.75, max(0.3, duration - 0.4))
        }
    )
    frame_paths: list[str] = []
    for t in stamps:
        fp = frames_dir / f"{src.stem}_{t:.2f}s.jpg"
        subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-ss", str(t), "-i", str(src), "-frames:v", "1", str(fp)],
            check=True,
        )
        frame_paths.append(str(fp))

    report: dict[str, Any] = {
        "video": str(src),
        "size_mb": round(int(fmt.get("size", 0)) / (1024 * 1024), 2),
        "duration_s": round(duration, 2),
        "width": int(v_stream.get("width", 0)),
        "height": int(v_stream.get("height", 0)),
        "fps": fps,
        "video_codec": v_stream.get("codec_name"),
        "has_audio": bool(a_stream),
        "audio_codec": a_stream.get("codec_name"),
        "integrated_lufs": loudness["integrated_lufs"],
        "lra_lu": loudness["lra_lu"],
        "silence_gaps_over_0_6s": silences,
        "frames": frame_paths,
    }
    report_path = report_dir / "qa_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    report["report_path"] = str(report_path)
    return report


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python video_qa.py <video.mp4>")
    print(json.dumps(analyze_video_qa(Path(sys.argv[1])), indent=2))
