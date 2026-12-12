"""Project scaffolding, storyboard validation, Flow prompt export, and clip importer."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

from common import STUDIO_ROOT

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
        "crop_watermark": True,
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
