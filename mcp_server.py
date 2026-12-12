"""Local MCP server exposing shorts-studio workflows to Antigravity, Claude, or Cursor."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

STUDIO_ROOT = Path(__file__).resolve().parent
PIPELINE_DIR = STUDIO_ROOT / "pipeline"
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

from render_clips import render_clips_short
from render_short import render_short
from render_threejs import render_threejs_short
from storyboard_tools import (
    PROJECTS_DIR,
    create_project,
    export_flow_prompts,
    import_clips_from_dir,
    validate_storyboard,
)
from tts_sync import build_voiceover

mcp = MCPServer("shorts-studio")


@mcp.tool()
def list_projects() -> list[dict[str, Any]]:
    """List all projects in shorts-studio/projects with available outputs."""
    out = []
    if not PROJECTS_DIR.exists():
        return out
    for p in sorted(PROJECTS_DIR.iterdir()):
        sb = p / "storyboard.json"
        if not sb.exists():
            continue
        outputs = [f.name for f in p.glob("*.mp4")]
        out.append({"slug": p.name, "storyboard": str(sb), "outputs": outputs})
    return out


@mcp.tool()
def create_short_project(slug: str, title: str, beats_count: int = 8) -> str:
    """Create a new Short project with storyboard.json, style_bible.json, and Flow prompts."""
    proj = create_project(slug, title, beats_count=beats_count)
    return str(proj)


@mcp.tool()
def check_storyboard(project_slug: str) -> dict[str, Any]:
    """Validate script word count, hook quality, and missing clips/images."""
    return validate_storyboard(PROJECTS_DIR / project_slug / "storyboard.json")


@mcp.tool()
def export_prompts(project_slug: str) -> dict[str, str]:
    """Export Flow/Omni prompt files (omni_prompts.txt and flow_batch.json)."""
    txt, js = export_flow_prompts(PROJECTS_DIR / project_slug / "storyboard.json")
    return {"omni_prompts": str(txt), "flow_batch": str(js)}


@mcp.tool()
def import_flow_clips(
    project_slug: str,
    source_dir: str,
    crop_watermark: bool = True,
) -> list[str]:
    """Import ordered MP4/MOV clips from a Flow/Omni download folder into the project."""
    return import_clips_from_dir(
        PROJECTS_DIR / project_slug / "storyboard.json",
        Path(source_dir).resolve(),
        crop_watermark=crop_watermark,
    )


@mcp.tool()
def render_short_video(
    project_slug: str,
    backend: str = "clips",
    scene_file: str = "",
) -> str:
    """Synthesize voiceover + SFX + captions and render final MP4 ('clips', 'images', or 'threejs')."""
    sb = PROJECTS_DIR / project_slug / "storyboard.json"
    build_voiceover(sb)
    if backend == "images":
        return str(render_short(sb))
    if backend == "threejs":
        if not scene_file:
            raise ValueError("scene_file is required for threejs backend.")
        return str(render_threejs_short(sb, Path(scene_file).resolve()))
    return str(render_clips_short(sb, out_name="output_clips.mp4"))


if __name__ == "__main__":
    mcp.run()
