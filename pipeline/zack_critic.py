"""Benchmark rendered Shorts against Zack D. Films retention, pacing, audio, and prompt standards."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from video_qa import analyze_video_qa


def compare_with_zackdfilms(
    project_dir: Path,
    video_path: Path | None = None,
    credits_spent: int | None = None,
) -> dict[str, Any]:
    """Evaluate a project MP4 + plan/storyboard against the Zack D. Films rubric."""
    proj = project_dir.resolve()
    candidates = [
        video_path,
        proj / "output_extended_clean.mp4",
        proj / "output_clips_v2.mp4",
        proj / "output_clips.mp4",
    ]
    target_mp4 = next((p for p in candidates if p and p.exists()), None)
    if not target_mp4:
        mp4s = sorted(proj.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not mp4s:
            raise FileNotFoundError(f"No .mp4 found inside {proj}")
        target_mp4 = mp4s[0]

    qa = analyze_video_qa(target_mp4, out_dir=proj / "build")
    plan_file = proj / "zack_extend_plan.json"
    sb_file = proj / "storyboard.json"
    plan = json.loads(plan_file.read_text(encoding="utf-8")) if plan_file.exists() else None
    sb = json.loads(sb_file.read_text(encoding="utf-8")) if sb_file.exists() else None

    score = 0
    findings: list[str] = []
    actions: list[str] = []

    # 1. Vertical 9:16 1080x1920 format (20 pts)
    w, h = qa["width"], qa["height"]
    if w == 1080 and h == 1920:
        score += 20
        findings.append("Format: Exact 1080x1920 9:16 social master.")
    elif h > w and h >= 1280:
        score += 14
        findings.append(f"Format: Vertical {w}x{h}; upscale to 1080x1920 via clean_flow_master.")
        actions.append("Run clean-flow to upscale cleanly to 1080x1920 and remove corner mark.")
    else:
        score += 5
        actions.append("Re-render at vertical 9:16 1080x1920.")

    # 2. Story completeness & Short-form duration sweet spot (25 pts)
    dur = float(qa["duration_s"])
    if 14.0 <= dur <= 42.0:
        score += 25
        findings.append(f"Duration & arc: {dur:.2f}s fits Zack D. Films 15-40s complete-story sweet spot.")
    elif 11.0 <= dur < 14.0:
        score += 15
        findings.append(f"Duration: {dur:.2f}s is slightly short for setup + twist.")
        actions.append("Use 7s base + 8s Extend (15s total) so twist has room to land.")
    elif dur < 11.0:
        score += 8
        findings.append(f"Duration: {dur:.2f}s (single clip likely cuts off before payoff).")
        actions.append("Extend with +8s raw flow_extend prompt to finish the story.")
    else:
        score += 16
        findings.append(f"Duration: {dur:.2f}s runs long; tighten narration/cuts below 42s.")

    # 3. Audio loudness & silence gaps (25 pts)
    lufs = qa.get("integrated_lufs")
    silences = qa.get("silence_gaps_over_0_6s", [])
    if qa["has_audio"] and lufs is not None:
        if -16.0 <= lufs <= -12.5:
            score += 18
            findings.append(f"Audio loudness: {lufs:.1f} LUFS (YouTube Shorts / Reels optimal).")
        else:
            score += 10
            findings.append(f"Audio loudness: {lufs:.1f} LUFS (target -14.0 LUFS).")
            actions.append("Normalize audio to -14 LUFS.")
        if not silences:
            score += 7
        else:
            score += 2
            findings.append(f"Dead air detected: {len(silences)} silence gap(s) > 0.6s.")
            actions.append("Tighten beats or voiceover timing to eliminate >0.6s pauses.")
    else:
        actions.append("Missing audio stream; preserve Flow native voice/foley instead of -an.")

    # 4. Prompt conciseness & Zackdfilms style locking (20 pts)
    if plan:
        p1 = plan.get("part_01", {}).get("prompt", "")
        exts = plan.get("extensions", [])
        all_prompts = [p1] + [e.get("prompt", "") for e in exts]
        max_words = max((len(p.split()) for p in all_prompts), default=0)
        has_prefix = p1.lower().startswith("zackdfilms")
        if has_prefix and max_words <= 25:
            score += 20
            findings.append(f"Prompts: Zackdfilms prefix + concise prompts (max {max_words} words).")
        else:
            score += 12
            actions.append("Keep Part 1 and Extend prompts under 25 words with raw=true.")
    elif sb:
        beats = sb.get("beats", [])
        avg_beat = dur / max(1, len(beats))
        if len(beats) >= 8 and avg_beat <= 4.0:
            score += 18
            findings.append(f"Pacing: {len(beats)} beats, {avg_beat:.2f}s avg shot.")
        else:
            score += 10
            findings.append(f"Pacing: {len(beats)} beats averaging {avg_beat:.2f}s (slower than Zack's ~2.5-3.5s).")
            actions.append("Use 7s base + 8s Extend or more 3s cuts for higher retention.")
    else:
        score += 15
        findings.append("No plan/storyboard JSON present; evaluated media output directly.")

    # 5. Credit efficiency (10 pts)
    if credits_spent is not None and dur > 0:
        cps = credits_spent / dur
        if cps <= 1.5:
            score += 10
            findings.append(f"Credit efficiency: {credits_spent} credits / {dur:.1f}s ({cps:.2f} cr/s).")
        elif cps <= 3.2:
            score += 7
            findings.append(f"Credit efficiency: {credits_spent} credits / {dur:.1f}s ({cps:.2f} cr/s).")
            actions.append("Test drafts at 360p (1 cr/s) + local 1080p upscale to save 67% credits.")
        else:
            score += 4
            actions.append("Reduce credits/sec using 360p + local 1080p upscale or Veo 3.1 Lite (10 cr/8s).")
    else:
        score += 8

    tier = (
        "Viral-Ready (Zack Benchmark)"
        if score >= 88
        else "Strong — Ready for Polish"
        if score >= 75
        else "Needs Tightening"
    )
    critic = {
        "project": proj.name,
        "video": str(target_mp4),
        "score_out_of_100": score,
        "tier": tier,
        "findings": findings,
        "recommended_actions": actions,
        "qa_report": qa.get("report_path"),
    }
    critic_path = proj / "build" / "critic_report.json"
    critic_path.write_text(json.dumps(critic, indent=2), encoding="utf-8")
    critic["critic_path"] = str(critic_path)
    return critic


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python zack_critic.py <project_dir>")
    print(json.dumps(compare_with_zackdfilms(Path(sys.argv[1])), indent=2))
