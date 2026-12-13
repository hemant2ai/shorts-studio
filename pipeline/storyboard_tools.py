"""Project scaffolding, storyboard validation, Flow prompt export, and clip importer."""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from common import STUDIO_ROOT, find_binary

PROJECTS_DIR = STUDIO_ROOT / "projects"


def create_project(slug: str, title: str, beats_count: int = 8) -> Path:
    """Scaffold a new Short project with storyboard.json and style_bible.json."""
    clean_slug = re.sub(r"[^a-z0-9-]+", "-", slug.lower()).strip("-")
    if not clean_slug:
        raise ValueError("Project slug must contain alphanumeric characters.")

    proj_dir = PROJECTS_DIR / clean_slug
    (proj_dir / "assets").mkdir(parents=True, exist_ok=True)
    (proj_dir / "clips").mkdir(parents=True, exist_ok=True)
    (proj_dir / "build").mkdir(parents=True, exist_ok=True)

    style_bible = {
        "visual_style": "Clean stylized 3D CGI studio render, smooth matte clay-plastic materials, dramatic rim lighting, vertical 9:16 composition, no embedded text",
        "character_sheet": "Stylized matte grey-and-cobalt anatomical/engineer dummy mannequin with expressive proportions",
        "voice": "en-US-AndrewNeural",
        "rate": "+12%",
    }
    (proj_dir / "style_bible.json").write_text(
        json.dumps(style_bible, indent=2), encoding="utf-8"
    )

    beats = []
    for i in range(1, beats_count + 1):
        beats.append(
            {
                "id": f"beat_{i:02d}",
                "narration": f"Beat {i} narration line.",
                "image": f"assets/beat_{i:02d}.png",
                "image_prompt": f"3D scene for beat {i}",
                "video_prompt": f"Smooth 3D CGI animation for beat {i}, no subtitles, no on-screen text, silent 3D animation",
                "motion": "zoom_in" if i % 2 else "pan_right",
                "callout": "",
                "sfx": "whoosh" if i > 1 else "thud",
            }
        )

    storyboard = {
        "title": title,
        "voice": style_bible["voice"],
        "rate": style_bible["rate"],
        "crop_watermark": "corner",
        "clip_audio_gain": 0.24,
        "progress_bar": False,
        "style_prefix": style_bible["visual_style"] + ", ",
        "beats": beats,
    }
    sb_path = proj_dir / "storyboard.json"
    sb_path.write_text(json.dumps(storyboard, indent=2), encoding="utf-8")
    export_flow_prompts(sb_path)
    return proj_dir


def validate_storyboard(storyboard_path: Path) -> dict[str, Any]:
    """Validate retention rules (hook, word count, beat count) and media readiness."""
    sb = json.loads(storyboard_path.read_text(encoding="utf-8"))
    proj_dir = storyboard_path.parent
    beats = sb.get("beats", [])

    total_words = sum(len(b.get("narration", "").split()) for b in beats)
    first_hook = (beats[0].get("narration", "") if beats else "").lower()
    weak_starts = ("did you know", "have you ever", "hey guys", "welcome")

    warnings: list[str] = []
    if any(first_hook.startswith(w) for w in weak_starts):
        warnings.append("Beat 1 starts with a slow cliche phrase; drop directly into action.")
    if not (8 <= len(beats) <= 18):
        warnings.append(f"Beat count is {len(beats)} (recommended 8-18 for tight pacing).")
    if total_words > 165:
        warnings.append(f"Total words={total_words} (may exceed 50s; target 105-150 words).")

    missing_clips = [
        b["id"] for b in beats if b.get("clip") and not (proj_dir / b["clip"]).exists()
    ]
    missing_images = [
        b["id"] for b in beats if b.get("image") and not (proj_dir / b["image"]).exists()
    ]

    return {
        "title": sb.get("title"),
        "beats": len(beats),
        "total_words": total_words,
        "missing_clips": missing_clips,
        "missing_images": missing_images,
        "warnings": warnings,
    }


def export_flow_prompts(storyboard_path: Path) -> tuple[Path, Path]:
    """Write human-readable omni_prompts.txt and machine-readable flow_batch.json."""
    sb = json.loads(storyboard_path.read_text(encoding="utf-8"))
    proj_dir = storyboard_path.parent
    prefix = sb.get("style_prefix", "")

    lines = [
        f"# Prompts for {sb.get('title', proj_dir.name)} (9:16, silent/no text)",
        "",
    ]
    batch: list[dict[str, Any]] = []
    for idx, b in enumerate(sb.get("beats", []), 1):
        bid = b.get("id", f"beat_{idx:02d}")
        raw = b.get("video_prompt") or b.get("image_prompt") or b.get("narration", "")
        full_prompt = f"{prefix}{raw}".strip()
        lines.append(f"{idx}. **{bid}:** {full_prompt}")
        batch.append(
            {
                "id": bid,
                "aspect_ratio": "9:16",
                "output": f"clips/{bid}.mp4",
                "prompt": full_prompt,
            }
        )

    txt_path = proj_dir / "omni_prompts.txt"
    json_path = proj_dir / "flow_batch.json"
    txt_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    json_path.write_text(json.dumps(batch, indent=2), encoding="utf-8")
    return txt_path, json_path


def import_clips_from_dir(
    storyboard_path: Path,
    source_dir: Path,
    crop_watermark: bool = True,
) -> list[str]:
    """Import ordered MP4/MOV clips from a download folder into project clips/."""
    proj_dir = storyboard_path.parent
    clips_dir = proj_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    sb = json.loads(storyboard_path.read_text(encoding="utf-8"))
    beats = sb.get("beats", [])

    candidates = sorted(
        [
            p
            for p in source_dir.iterdir()
            if p.is_file() and p.suffix.lower() in {".mp4", ".mov", ".webm"}
        ],
        key=lambda p: (p.name.lower(), p.stat().st_mtime),
    )
    if not candidates:
        raise FileNotFoundError(f"No .mp4/.mov/.webm files found in {source_dir}")

    imported: list[str] = []
    sb["crop_watermark"] = crop_watermark
    for beat, src in zip(beats, candidates):
        bid = beat["id"]
        rel = f"clips/{bid}{src.suffix.lower()}"
        shutil.copy2(src, proj_dir / rel)
        beat["clip"] = rel
        imported.append(f"{src.name} -> {rel}")

    storyboard_path.write_text(json.dumps(sb, indent=2), encoding="utf-8")
    return imported


def create_zack_extend_plan(
    slug: str,
    title: str,
    topic_line: str,
    extend_prompts: list[str] | None = None,
    base_seconds: int = 7,
    extend_seconds: int = 8,
    resolution: str = "360p",
    model: str = "Omni 1.2 Flash",
) -> Path:
    """Create a concise 7s + 8s (~15s) Zackdfilms Flow generate + raw Extend plan."""
    clean_slug = re.sub(r"[^a-z0-9-]+", "-", slug.lower()).strip("-")
    if not clean_slug:
        raise ValueError("Project slug must contain alphanumeric characters.")

    proj_dir = PROJECTS_DIR / clean_slug
    proj_dir.mkdir(parents=True, exist_ok=True)

    rate = 1 if resolution == "360p" else 3
    exts = extend_prompts or [
        "zackdfilms — reveal the real physics mechanism and complete the payoff with the same character and voice.",
    ]
    part1_credits = 10 if model == "Veo 3.1 - Lite" else base_seconds * rate
    plan = {
        "slug": clean_slug,
        "title": title,
        "workflow": "flow_zack_extend",
        "credit_note": (
            f"{resolution} ({rate} cr/s) + free local 1080p FFmpeg upscale"
            if model != "Veo 3.1 - Lite"
            else "Veo 3.1 - Lite (10 credits fixed 8s)"
        ),
        "part_01": {
            "tool": "flow_generate",
            "project": clean_slug,
            "type": "video",
            "aspect_ratio": "9:16",
            "model": model,
            "resolution": resolution if model != "Veo 3.1 - Lite" else None,
            "duration": base_seconds if model != "Veo 3.1 - Lite" else None,
            "download_quality": "original" if resolution == "360p" else "upscaled",
            "on_screen_text": True,
            "max_credits": max(10, part1_credits),
            "prompt": f"zackdfilms on {topic_line.strip()}",
        },
        "extensions": [
            {
                "tool": "flow_extend",
                "project": f"{clean_slug}-extended",
                "seconds": extend_seconds,
                "download_quality": "original" if resolution == "360p" else "upscaled",
                "on_screen_text": True,
                "raw": True,
                "max_credits": extend_seconds * rate,
                "prompt": p.strip(),
            }
            for p in exts
        ],
    }
    plan_path = proj_dir / "zack_extend_plan.json"
    plan_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")

    lines = [
        f"# Zackdfilms Concise Extend Plan ({base_seconds}s + {extend_seconds}s = {base_seconds + extend_seconds * len(exts)}s, {resolution}): {title}",
        "",
        f"1. [Part 1 | {base_seconds}s | {part1_credits} cr] {plan['part_01']['prompt']}",
    ]
    for idx, ex in enumerate(plan["extensions"], 2):
        lines.append(
            f"{idx}. [Extend {idx - 1} | +{ex['seconds']}s | {ex['max_credits']} cr | raw=true] {ex['prompt']}"
        )
    (proj_dir / "zack_prompts.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return plan_path


def clean_flow_master(
    video_path: Path,
    out_path: Path | None = None,
    mark_cx: int | None = None,
    mark_cy: int | None = None,
    mark_r: int = 34,
) -> Path:
    """Remove Flow's bottom-right sparkle mark and upscale cleanly to 1080x1920 keeping native audio."""
    src = video_path.resolve()
    if not src.exists():
        raise FileNotFoundError(f"Missing video: {src}")

    ffprobe = find_binary("ffprobe")
    ffmpeg = find_binary("ffmpeg")
    dims = subprocess.check_output(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "csv=p=0",
            str(src),
        ],
        text=True,
    ).strip()
    w_str, h_str = dims.split(",")
    w, h = int(w_str), int(h_str)

    # Default Flow/Omni bottom-right sparkle coordinates scaled from verified 720x1280 position (599, 1158)
    cx = mark_cx if mark_cx is not None else int(round(w * (599 / 720)))
    cy = mark_cy if mark_cy is not None else int(round(h * (1158 / 1280)))
    r = max(14, int(round(mark_r * (min(w, h) / 720))))

    target = (out_path or src.with_name(f"{src.stem}_clean_1080p.mp4")).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    pgm_path = target.parent / "mark.pgm"

    buf = bytearray(w * h)
    for y in range(max(0, cy - r - 2), min(h, cy + r + 3)):
        ay = abs(y - cy) / r
        row_off = y * w
        for x in range(max(0, cx - r - 2), min(w, cx + r + 3)):
            ax = abs(x - cx) / r
            if math.pow(ax * ax, 1 / 3) + math.pow(ay * ay, 1 / 3) <= 1.18:
                buf[row_off + x] = 255
    pgm_path.write_bytes(f"P5\n{w} {h}\n255\n".encode("ascii") + bytes(buf))

    try:
        vf = "removelogo=filename=mark.pgm,scale=1080:1920:flags=lanczos,unsharp=5:5:0.45:5:5:0.0,fps=30"
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-v",
                "error",
                "-i",
                str(src),
                "-vf",
                vf,
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "copy",
                "-movflags",
                "+faststart",
                str(target),
            ],
            cwd=str(target.parent),
            check=True,
        )
    finally:
        if pgm_path.exists():
            pgm_path.unlink()

    return target
