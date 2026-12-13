"""Unified CLI for shorts-studio (scaffold, validate, import Flow/Omni clips, render)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent
PIPELINE_DIR = STUDIO_ROOT / "pipeline"
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))

from omni_generate import generate_omni_clips
from render_3d import render_3d_short
from render_clips import render_clips_short
from render_short import render_short
from render_threejs import render_threejs_short
from storyboard_tools import (
    PROJECTS_DIR,
    clean_flow_master,
    create_project,
    create_zack_extend_plan,
    export_flow_prompts,
    import_clips_from_dir,
    validate_storyboard,
)
from topic_engine import (
    list_topics,
    mark_topic_status,
    pick_next_topics,
    refresh_topics_with_ollama,
)
from tts_sync import build_voiceover
from video_qa import analyze_video_qa
from zack_critic import compare_with_zackdfilms


def _resolve_sb(project: str) -> Path:
    p = Path(project)
    if p.is_file():
        return p.resolve()
    sb = PROJECTS_DIR / project / "storyboard.json"
    if not sb.exists():
        raise FileNotFoundError(f"Could not find storyboard at {sb}")
    return sb


def main() -> None:
    parser = argparse.ArgumentParser(description="shorts-studio CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_new = sub.add_parser("new", help="Create a new Short project")
    p_new.add_argument("slug")
    p_new.add_argument("--title", required=True)
    p_new.add_argument("--beats", type=int, default=8)

    p_chk = sub.add_parser("check", help="Validate storyboard pacing & assets")
    p_chk.add_argument("project")

    p_exp = sub.add_parser("prompts", help="Export Flow/Omni prompt files")
    p_exp.add_argument("project")

    p_imp = sub.add_parser("import-clips", help="Import downloaded Flow/Omni MP4s")
    p_imp.add_argument("project")
    p_imp.add_argument("source_dir")
    p_imp.add_argument("--no-crop", action="store_true")
    p_imp.add_argument("--render", action="store_true")

    p_zack = sub.add_parser("zack-plan", help="Create concise 7s+8s Zackdfilms Flow generate + extend plan")
    p_zack.add_argument("slug")
    p_zack.add_argument("--title", required=True)
    p_zack.add_argument("--topic", required=True)
    p_zack.add_argument("--base-seconds", type=int, default=7)
    p_zack.add_argument("--extend-seconds", type=int, default=8)
    p_zack.add_argument("--resolution", choices=["360p", "720p"], default="360p")

    p_clean = sub.add_parser("clean-flow", help="Remove Flow corner mark and upscale MP4 to 1080x1920 keeping audio")
    p_clean.add_argument("video")
    p_clean.add_argument("--out")

    p_qa = sub.add_parser("qa", help="Run automated video QA (ffprobe, LUFS, silence, frames)")
    p_qa.add_argument("video")

    p_crit = sub.add_parser("critique", help="Compare project video against Zack D. Films rubric")
    p_crit.add_argument("project")
    p_crit.add_argument("--credits", type=int)

    p_bld = sub.add_parser("build", help="Render voiceover + video Short")
    p_bld.add_argument("project")
    p_bld.add_argument(
        "--backend",
        choices=["threejs", "blender", "clips", "images", "omni_api"],
        default="threejs",
    )
    p_bld.add_argument("--scene", help="Path to Three.js HTML or Blender scene .py")
    p_bld.add_argument("--out", help="Output filename inside project directory")
    p_bld.add_argument("--refresh-tts", action="store_true", help="Re-synthesize voiceover even if timeline.json exists")

    p_top = sub.add_parser("topics", help="Manage automated India topic queue")
    p_top.add_argument("action", choices=["list", "next", "refresh"])
    p_top.add_argument("--count", type=int, default=3)

    p_bat = sub.add_parser("batch", help="Render multiple ready projects in sequence")
    p_bat.add_argument("projects", nargs="+")
    p_bat.add_argument("--backend", choices=["threejs", "blender", "clips", "images"], default="threejs")

    sub.add_parser("mcp", help="Run local MCP server over stdio")

    args = parser.parse_args()

    if args.cmd == "new":
        proj = create_project(args.slug, args.title, beats_count=args.beats)
        print(f"Created project -> {proj}")
    elif args.cmd == "check":
        report = validate_storyboard(_resolve_sb(args.project))
        for k, v in report.items():
            print(f"{k}: {v}")
    elif args.cmd == "prompts":
        txt, js = export_flow_prompts(_resolve_sb(args.project))
        print(f"Exported: {txt} and {js}")
    elif args.cmd == "import-clips":
        sb = _resolve_sb(args.project)
        mapped = import_clips_from_dir(
            sb, Path(args.source_dir).resolve(), crop_watermark=not args.no_crop
        )
        for line in mapped:
            print("Imported:", line)
        if args.render:
            build_voiceover(sb)
            render_clips_short(sb, out_name="output_clips.mp4")
    elif args.cmd == "zack-plan":
        plan = create_zack_extend_plan(
            args.slug,
            args.title,
            args.topic,
            base_seconds=args.base_seconds,
            extend_seconds=args.extend_seconds,
            resolution=args.resolution,
        )
        print(f"Created concise Zackdfilms Extend plan -> {plan}")
    elif args.cmd == "clean-flow":
        out = clean_flow_master(
            Path(args.video), Path(args.out) if args.out else None
        )
        print(f"Cleaned Flow master -> {out}")
    elif args.cmd == "qa":
        import json as _json

        print(_json.dumps(analyze_video_qa(Path(args.video)), indent=2))
    elif args.cmd == "critique":
        import json as _json

        p = Path(args.project)
        proj = p.resolve() if p.is_dir() else PROJECTS_DIR / args.project
        print(_json.dumps(compare_with_zackdfilms(proj, credits_spent=args.credits), indent=2))
    elif args.cmd == "build":
        sb = _resolve_sb(args.project)
        proj = sb.parent
        tl = proj / "build" / "timeline.json"
        if args.refresh_tts or not tl.exists():
            build_voiceover(sb)
        if args.backend == "images":
            render_short(sb)
        elif args.backend == "clips":
            render_clips_short(sb, out_name=args.out or "output_clips.mp4")
        elif args.backend == "omni_api":
            generate_omni_clips(sb, auto_render=True)
        elif args.backend == "blender":
            scene = (
                Path(args.scene).resolve()
                if args.scene
                else STUDIO_ROOT / "pipeline" / "scenes" / f"{proj.name.replace('-', '_')}_3d.py"
            )
            render_3d_short(sb, scene)
        elif args.backend == "threejs":
            scene = (
                Path(args.scene).resolve()
                if args.scene
                else STUDIO_ROOT / "pipeline" / "scenes" / f"{proj.name.split('-')[0]}_threejs.html"
            )
            render_threejs_short(sb, scene, out_name=args.out or "output_threejs.mp4")
        mark_topic_status(proj.name, "produced")
    elif args.cmd == "topics":
        if args.action == "list":
            for t in list_topics():
                print(f"[{t['status']:8s}] ({t['viral_score']}) {t['slug']} — {t['title']}")
        elif args.action == "next":
            for t in pick_next_topics(args.count):
                print(f"({t['viral_score']}) {t['slug']} | {t['category']} | {t['hook']}")
        elif args.action == "refresh":
            added = refresh_topics_with_ollama(args.count)
            print(f"Added {len(added)} new topics.")
    elif args.cmd == "batch":
        for pname in args.projects:
            sb = _resolve_sb(pname)
            proj = sb.parent
            tl = proj / "build" / "timeline.json"
            if not tl.exists():
                build_voiceover(sb)
            if args.backend == "threejs":
                scene = STUDIO_ROOT / "pipeline" / "scenes" / f"{proj.name.replace('-', '_')}_threejs.html"
                if not scene.exists():
                    scene = STUDIO_ROOT / "pipeline" / "scenes" / f"{proj.name.split('-')[0]}_threejs.html"
                render_threejs_short(sb, scene)
            elif args.backend == "images":
                render_short(sb)
            elif args.backend == "clips":
                render_clips_short(sb)
            mark_topic_status(proj.name, "produced")
    elif args.cmd == "mcp":
        import mcp_server

        mcp_server.mcp.run()


if __name__ == "__main__":
    main()
