# shorts-studio

An open-source, **100% local-first production studio** for creating high-retention, Zack D. Films–style vertical videos (`1080x1920`) for YouTube Shorts and Instagram Reels.

Combines the best workflow patterns from open-source video & AI-agent studios:
- **Curiosity-loop storyboards & style bibles** (`pipeline/storyboard_tools.py`)
- **Zero-dead-air neural voiceover + millisecond word alignment** (`edge-tts` + FFmpeg)
- **Procedural foley SFX pack + `-14 LUFS` mastering** (`sfx/generate_sfx.py`)
- **Four pluggable visual engines:**
  1. **`threejs` (Fastest 3D on CPU/iGPU):** Code-driven Three.js / WebGL scenes rendered at 30fps via Playwright + local Chrome/Edge (`render_threejs.py`)
  2. **`clips` (Google Flow / Omni / Veo Bridge):** Import `.mp4` clips exported from Google Flow (`flow-mcp`, `Auto-Flow`, or web UI), optionally crop watermarks, sync to tight narration, and add kinetic captions (`render_clips.py`)
  3. **`blender` (True 3D Anatomical & Mannequin CGI):** Headless Blender `BLENDER_EEVEE` scenes with CC0 `.glb` models (`render_3d.py`, `models/`)
  4. **`images` / `omni_api`:** 2.5D Ken Burns motion (`render_short.py`) or `gemini-omni-1.2-flash` API (`omni_generate.py`)
- **Built-in MCP Server (`mcp_server.py`):** Exposes project scaffolding, validation, clip import, and rendering to Antigravity, Claude Code, or Cursor.

---

## Setup (Windows / Python 3.10+)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe .\sfx\generate_sfx.py
```

Also install **FFmpeg** (`winget install Gyan.FFmpeg`) and optionally **Blender** (`winget install BlenderFoundation.Blender`) for the `blender` backend.

---

## Quick Start CLI (`studio.py`)

```powershell
# 1. Create a new project (writes storyboard.json, style_bible.json, omni_prompts.txt, flow_batch.json)
.\.venv\Scripts\python.exe .\studio.py new sneeze-physics --title "What Happens When You Hold In a Sneeze"

# 2. Check pacing, word count, and media readiness
.\.venv\Scripts\python.exe .\studio.py check sneeze-physics

# 3A. Render fast code-driven Three.js 3D Short (~30-60s)
.\.venv\Scripts\python.exe .\studio.py build kallanai-dam --backend threejs

# 3B. Import clips generated in Google Flow / Omni web UI and render immediately
.\.venv\Scripts\python.exe .\studio.py import-clips sneeze-physics "$env:USERPROFILE\Downloads\flow-clips" --render

# 3C. Render true 3D Blender Short
.\.venv\Scripts\python.exe .\studio.py build kallanai-dam --backend blender
```

---

## Connect as an MCP Server (Antigravity / Claude / Cursor)

Add this to your `mcp_config.json` (in Antigravity: `...` → **Manage MCP Servers** → **View raw config**):

```json
{
  "mcpServers": {
    "shorts-studio": {
      "command": "C:\\Users\\Hemant\\.gemini\\antigravity\\scratch\\shorts-studio\\.venv\\Scripts\\python.exe",
      "args": ["C:\\Users\\Hemant\\.gemini\\antigravity\\scratch\\shorts-studio\\mcp_server.py"]
    }
  }
}
```

Pair `shorts-studio` with your own Google Flow workflow (or manual web exports) to handle all narration, SFX, callouts, and word-highlighted captions locally at **\$0 cost**.
