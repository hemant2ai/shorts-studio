"""Generate silence-trimmed neural TTS voiceover and word-level timestamps."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import edge_tts

from common import find_binary


def _probe_duration(ffprobe: str, media_path: Path) -> float:
    cmd = [
        ffprobe,
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    out = subprocess.check_output(cmd, text=True).strip()
    return float(out)


async def _synth_beat(
    text: str, voice: str, rate: str, raw_mp3: Path
) -> list[dict[str, Any]]:
    for boundary in ("WordBoundary", "SentenceBoundary"):
        communicate = edge_tts.Communicate(
            text, voice=voice, rate=rate, boundary=boundary
        )
        words: list[dict[str, Any]] = []
        try:
            with open(raw_mp3, "wb") as f:
                async for chunk in communicate.stream():
                    ctype = chunk.get("type")
                    if ctype == "audio":
                        f.write(chunk["data"])
                    elif ctype == "WordBoundary":
                        start_s = chunk["offset"] / 10_000_000.0
                        dur_s = chunk["duration"] / 10_000_000.0
                        words.append(
                            {
                                "word": chunk["text"],
                                "start": start_s,
                                "end": start_s + dur_s,
                            }
                        )
            return words
        except edge_tts.exceptions.NoAudioReceived:
            if boundary == "SentenceBoundary":
                raise
    return []


def _fallback_words(text: str, duration: float) -> list[dict[str, Any]]:
    tokens = text.split()
    if not tokens:
        return []
    total_chars = sum(max(1, len(t)) for t in tokens)
    cursor = 0.0
    words = []
    for tok in tokens:
        share = (max(1, len(tok)) / total_chars) * duration
        words.append({"word": tok, "start": cursor, "end": cursor + share})
        cursor += share
    return words


def build_voiceover(storyboard_path: Path) -> Path:
    project_dir = storyboard_path.parent
    build_dir = project_dir / "build"
    beats_audio_dir = build_dir / "beats_audio"
    beats_audio_dir.mkdir(parents=True, exist_ok=True)

    storyboard = json.loads(storyboard_path.read_text(encoding="utf-8"))
    voice = storyboard.get("voice", "en-US-AndrewNeural")
    rate = storyboard.get("rate", "+12%")

    ffmpeg = find_binary("ffmpeg")
    ffprobe = find_binary("ffprobe")

    timeline_beats: list[dict[str, Any]] = []
    trimmed_files: list[Path] = []
    cursor = 0.0

    for idx, beat in enumerate(storyboard["beats"]):
        beat_id = beat.get("id", f"beat_{idx + 1:02d}")
        text = beat["narration"].strip()
        raw_mp3 = beats_audio_dir / f"{beat_id}_raw.mp3"
        trimmed_wav = beats_audio_dir / f"{beat_id}.wav"

        words = asyncio.run(_synth_beat(text, voice, rate, raw_mp3))
        raw_dur = _probe_duration(ffprobe, raw_mp3)

        if words:
            lead_cut = max(0.0, words[0]["start"] - 0.03)
            tail_end = min(raw_dur, words[-1]["end"] + 0.07)
            if tail_end <= lead_cut + 0.15:
                lead_cut = 0.0
                tail_end = raw_dur
        else:
            lead_cut = 0.0
            tail_end = raw_dur
            words = _fallback_words(text, raw_dur)

        cmd = [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-ss",
            f"{lead_cut:.4f}",
            "-to",
            f"{tail_end:.4f}",
            "-i",
            str(raw_mp3),
            "-ar",
            "44100",
            "-ac",
            "2",
            str(trimmed_wav),
        ]
        subprocess.run(cmd, check=True)
        trimmed_dur = _probe_duration(ffprobe, trimmed_wav)

        shifted_words = []
        for w in words:
            ws = max(0.0, w["start"] - lead_cut)
            we = min(trimmed_dur, max(ws + 0.04, w["end"] - lead_cut))
            shifted_words.append(
                {
                    "word": w["word"],
                    "start": round(cursor + ws, 4),
                    "end": round(cursor + we, 4),
                }
            )

        timeline_beats.append(
            {
                "id": beat_id,
                "start": round(cursor, 4),
                "end": round(cursor + trimmed_dur, 4),
                "duration": round(trimmed_dur, 4),
                "audio": str(trimmed_wav.relative_to(project_dir)),
                "words": shifted_words,
            }
        )
        trimmed_files.append(trimmed_wav)
        cursor += trimmed_dur

    concat_txt = build_dir / "audio_concat.txt"
    concat_txt.write_text(
        "\n".join(f"file '{p.resolve().as_posix()}'" for p in trimmed_files),
        encoding="utf-8",
    )
    narration_wav = build_dir / "narration.wav"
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
            str(concat_txt),
            "-c:a",
            "pcm_s16le",
            str(narration_wav),
        ],
        check=True,
    )

    timeline = {
        "total_duration": round(cursor, 4),
        "narration_wav": str(narration_wav.relative_to(project_dir)),
        "beats": timeline_beats,
    }
    timeline_path = build_dir / "timeline.json"
    timeline_path.write_text(json.dumps(timeline, indent=2), encoding="utf-8")
    print(f"Built voiceover ({timeline['total_duration']:.2f}s) -> {timeline_path}")
    return timeline_path


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python tts_sync.py <path/to/storyboard.json>")
    build_voiceover(Path(sys.argv[1]).resolve())
