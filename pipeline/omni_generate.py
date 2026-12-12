"""Generate 9:16 Omni Flash video clips for every beat in a storyboard.json.

Uses the official gemini-omni-1.2-flash SDK script shipped with the Gemini API
plugin (or falls back to the `gemini-api` CLI), then calls render_clips.py to
assemble the final Short with voiceover, SFX, and kinetic captions.

Prerequisites:
  1. Set GEMINI_API_KEY env var (or run `gemini-api configure --api-key "..."`).
  2. Ensure Google AI Studio / Gemini API billing/quota is active for `gemini-omni-1.2-flash`.

Usage:
  python pipeline/omni_generate.py <storyboard.json> [--resolution 720p] [--duration 5] [--render]
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from common import find_binary
from render_clips import render_clips_short

PLUGIN_GEN_VIDEO = Path(
    r"C:\Users\Hemant\.gemini\config\plugins\gemini-api\skills\gemini-omni-flash-api\scripts\video\generate_video.py"
)


def _check_auth() -> bool:
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GEMINI_ACCESS_TOKEN"):
        return True
    try:
        cli = find_binary("gemini-api")
        res = subprocess.run(
            [cli, "whoami"],
            capture_output=True,
            text=True,
            check=False,
        )
        return res.returncode == 0
    except FileNotFoundError:
        return False


def generate_omni_clips(
    storyboard_path: Path,
    resolution: str = "720p",
    duration: int = 5,
    use_first_frame: bool = False,
    auto_render: bool = False,
) -> None:
    if not _check_auth():
        raise SystemExit(
            "No Gemini API key configured.\n"
            "Set one via PowerShell:\n"
            '  $env:GEMINI_API_KEY = "YOUR_API_KEY"\n'
            "Or store it permanently in your OS keychain:\n"
            '  gemini-api configure --api-key "YOUR_API_KEY"'
        )

    project_dir = storyboard_path.parent
    clips_dir = project_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    storyboard = json.loads(storyboard_path.read_text(encoding="utf-8"))
    style_prefix = storyboard.get("style_prefix", "")
    py = sys.executable

    updated = False
    for idx, beat in enumerate(storyboard["beats"], 1):
        beat_id = beat.get("id", f"beat_{idx:02d}")
        clip_rel = beat.get("clip") or f"clips/{beat_id}.mp4"
        clip_out = (project_dir / clip_rel).resolve()

        if clip_out.exists() and clip_out.stat().st_size > 10_000:
            print(f"[skip] {beat_id}: {clip_out} already exists")
            beat["clip"] = clip_rel
            continue

        raw_prompt = beat.get("video_prompt") or beat.get("image_prompt") or beat["narration"]
        prompt = f"{style_prefix}{raw_prompt} Smooth 3D cinematic camera motion, no text or subtitles."

        if PLUGIN_GEN_VIDEO.exists() and os.environ.get("GEMINI_API_KEY"):
            cmd = [
                py,
                str(PLUGIN_GEN_VIDEO),
                prompt,
                "--aspect-ratio",
                "9:16",
                "--resolution",
                resolution,
                "--duration",
                str(duration),
                "--output",
                str(clip_out),
            ]
            img_rel = beat.get("image")
            if use_first_frame and img_rel and (project_dir / img_rel).exists():
                cmd.extend(["--first-frame", str((project_dir / img_rel).resolve())])
        else:
            cli = find_binary("gemini-api")
            cmd = [
                cli,
                "video",
                prompt,
                "-m",
                "gemini-omni-1.2-flash",
                "--aspect-ratio",
                "9:16",
                "--resolution",
                resolution,
                "--out",
                str(clip_out),
            ]
            img_rel = beat.get("image")
            if use_first_frame and img_rel and (project_dir / img_rel).exists():
                cmd.extend(["-i", str((project_dir / img_rel).resolve())])

        print(f"[gen] {beat_id} -> {clip_out.name}")
        subprocess.run(cmd, check=True)
        beat["clip"] = clip_rel
        updated = True

    if updated:
        storyboard_path.write_text(json.dumps(storyboard, indent=2), encoding="utf-8")

    if auto_render:
        render_clips_short(storyboard_path, out_name="output_omni.mp4")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(
            "Usage: python omni_generate.py <storyboard.json> [--resolution 720p] [--duration 5] [--first-frame] [--render]"
        )
    res = "720p"
    dur = 5
    if "--resolution" in sys.argv:
        res = sys.argv[sys.argv.index("--resolution") + 1]
    if "--duration" in sys.argv:
        dur = int(sys.argv[sys.argv.index("--duration") + 1])
    use_ff = "--first-frame" in sys.argv
    do_render = "--render" in sys.argv

    generate_omni_clips(
        Path(sys.argv[1]).resolve(),
        resolution=res,
        duration=dur,
        use_first_frame=use_ff,
        auto_render=do_render,
    )
