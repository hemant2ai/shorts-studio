"""Fast code-driven 3D WebGL/Three.js Short renderer using Playwright + local Chrome/Edge.

Serves the studio directory over a temporary localhost HTTP server, runs the
Three.js scene in headless Chrome/Edge (D3D11 ANGLE), streams raw JPEG blobs
straight to FFmpeg image2pipe, and composites callouts, captions, and SFX.

Usage:
  python pipeline/render_threejs.py <storyboard.json> <scene.html> [--out output_threejs.mp4]
"""

from __future__ import annotations

import functools
import http.server
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import STUDIO_ROOT, find_binary
from render_3d import _build_mixed_audio
from render_short import HEIGHT, WIDTH, _create_callout_overlay, _write_captions_ass
from tts_sync import build_voiceover

FPS_WEBGL = 20


def find_browser_exe() -> str:
    """Locate Chrome or Edge executable already installed on Windows."""
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    raise FileNotFoundError("Could not find Chrome or Edge executable for Playwright.")


def ensure_three_vendor() -> Path:
    """Ensure local three.min.js exists under vendor/ for fast offline rendering."""
    vendor_dir = STUDIO_ROOT / "vendor"
    vendor_dir.mkdir(parents=True, exist_ok=True)
    three_js = vendor_dir / "three.min.js"
    if not three_js.exists():
        import urllib.request

        url = "https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.min.js"
        urllib.request.urlretrieve(url, three_js)
    return three_js


def render_threejs_short(
    storyboard_path: Path,
    scene_html: Path,
    out_name: str = "output_threejs.mp4",
) -> Path:
    project_dir = storyboard_path.parent
    build_dir = project_dir / "build"
    overlays_dir = build_dir / "overlays"
    overlays_dir.mkdir(parents=True, exist_ok=True)

    timeline_path = build_dir / "timeline.json"
    if not timeline_path.exists():
        timeline_path = build_voiceover(storyboard_path)

    storyboard = json.loads(storyboard_path.read_text(encoding="utf-8"))
    timeline = json.loads(timeline_path.read_text(encoding="utf-8"))
    total_dur = float(timeline["total_duration"])
    total_frames = max(20, int(round(total_dur * FPS_WEBGL)))

    ffmpeg = find_binary("ffmpeg")
    ensure_three_vendor()
    browser_exe = find_browser_exe()

    raw_video = build_dir / "threejs_no_subs.mp4"
    ff_proc = subprocess.Popen(
        [
            ffmpeg,
            "-y",
            "-v",
            "error",
            "-f",
            "image2pipe",
            "-vcodec",
            "mjpeg",
            "-r",
            str(FPS_WEBGL),
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            str(raw_video),
        ],
        stdin=subprocess.PIPE,
    )

    done_event = threading.Event()
    frame_counter = {"n": 0}

    class StudioHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length > 0 else b""
            if self.path.startswith("/__frame"):
                if ff_proc.stdin and body:
                    ff_proc.stdin.write(body)
                frame_counter["n"] += 1
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")
            elif self.path.startswith("/__done"):
                done_event.set()
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"done")
            else:
                self.send_response(404)
                self.end_headers()

    handler = functools.partial(StudioHandler, directory=str(STUDIO_ROOT))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    srv_thread = threading.Thread(target=server.serve_forever, daemon=True)
    srv_thread.start()

    rel_scene = scene_html.resolve().relative_to(STUDIO_ROOT).as_posix()
    page_url = f"http://127.0.0.1:{port}/{rel_scene}"

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=browser_exe,
                headless=True,
                args=[
                    "--use-gl=angle",
                    "--use-angle=d3d11",
                    "--ignore-gpu-blocklist",
                ],
            )
            page = browser.new_page(viewport={"width": 540, "height": 960})
            page.goto(page_url, wait_until="load")
            page.evaluate(
                "async ([tl, tf, fps, up, dn]) => await window.streamAllFrames(tl, tf, fps, up, dn)",
                [
                    timeline,
                    total_frames,
                    FPS_WEBGL,
                    f"http://127.0.0.1:{port}/__frame",
                    f"http://127.0.0.1:{port}/__done",
                ],
            )
            done_event.wait(timeout=180)
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        if ff_proc.stdin:
            ff_proc.stdin.close()
        rc = ff_proc.wait()
        if rc != 0:
            raise RuntimeError(f"FFmpeg image2pipe exited with code {rc}")

    print(f"Captured {frame_counter['n']} Three.js frames -> {raw_video}")

    mixed_audio = build_dir / "mixed_audio_threejs.wav"
    _build_mixed_audio(storyboard, timeline, project_dir, mixed_audio, ffmpeg)

    ass_path = build_dir / "captions.ass"
    _write_captions_ass(timeline, ass_path)

    inputs = ["-i", str(raw_video), "-i", str(mixed_audio)]
    filter_parts = [f"[0:v]scale={WIDTH}:{HEIGHT}:flags=lanczos,fps=30,format=yuv420p[base]"]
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

    output_mp4 = project_dir / out_name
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
            str(output_mp4),
        ],
        cwd=str(build_dir),
        check=True,
    )
    print(f"Rendered Three.js 3D Short -> {output_mp4}")
    return output_mp4


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(
            "Usage: python render_threejs.py <storyboard.json> <scene.html> [--out output_threejs.mp4]"
        )
    out_file = "output_threejs.mp4"
    if "--out" in sys.argv:
        idx = sys.argv.index("--out")
        if idx + 1 < len(sys.argv):
            out_file = sys.argv[idx + 1]
    render_threejs_short(
        Path(sys.argv[1]).resolve(),
        Path(sys.argv[2]).resolve(),
        out_name=out_file,
    )
