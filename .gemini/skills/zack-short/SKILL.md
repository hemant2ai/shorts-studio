---
name: zack-short
description: Write and assemble high-retention Zack D. Films-style YouTube Shorts and Instagram Reels storyboards for the local shorts-studio pipeline.
---

# Zack-Style Viral Short Blueprint

Use this skill whenever creating a new Short/Reel inside `shorts-studio`.

## Retention Rules (Non-Negotiable)

1. **0–2s Instant Hook:** Never start with "Did you know", "Have you ever", or greetings. Drop straight into the weird consequence, threat, or action in the first sentence.
2. **Word Count:** Target **105–135 words** (~38–48 seconds at brisk `+12%` neural narration). Every extra word hurts retention.
3. **1.5–2.5s Visual Beats:** Split the script into **12–18 micro-beats**. Each beat must literally depict what the narration says (no generic abstract filler).
4. **Visual Consistency:** Keep a single unified art style across every beat of a project (e.g., *"clean stylized 3D CGI medical/anatomical studio render on a dark slate-blue backdrop, Pixar/Zack-style smooth clay-plastic materials, dramatic rim lighting, no text in image"*).
5. **Callouts & Foley:** Add short 2–4 word `callout` labels only on key mechanical/scientific reveals, and pick an `sfx` cue (`whoosh`, `pop`, `thud`, `riser`, `tick`, `ding`) on transitions and reveals.
6. **Seamless Loop:** Write the final beat so its ending clause sets up or flows smoothly back into beat 1.

## `storyboard.json` Schema

```json
{
  "title": "Short Title",
  "voice": "en-US-AndrewNeural",
  "rate": "+12%",
  "style_prefix": "Clean stylized 3D CGI studio render, smooth matte clay-plastic textures, dramatic rim lighting, dark slate background, vertical 9:16 composition, no embedded text, ",
  "beats": [
    {
      "id": "beat_01",
      "narration": "That sharp pain in your head isn't actually your brain freezing.",
      "image": "assets/beat_01.png",
      "image_prompt": "Close-up 3D cutaway of a stylized translucent human head glowing icy blue at the roof of the mouth while the brain stays warm pink",
      "motion": "zoom_in",
      "callout": "NOT YOUR BRAIN",
      "sfx": "thud"
    }
  ]
}
```

Supported `motion` presets: `zoom_in`, `zoom_out`, `pan_left`, `pan_right`, `shake`, `pulse`.
Supported `sfx` cues: `none`, `whoosh`, `pop`, `thud`, `riser`, `tick`, `ding`.

## Video Clip Beats (Google Omni Web / API)

For real moving video beats, replace or pair `"image"` with:
- `"clip": "clips/beat_01.mp4"` (plus optional `"clip_start"`, `"clip_end"`, `"crop_watermark": true`)
- `"video_prompt": "..."` (used by `pipeline/omni_generate.py` with `gemini-omni-1.2-flash`)

Always prompt Omni with `"no subtitles, no on-screen text, no voiceover, silent 3D animation"` so `render_clips.py` adds clean word-highlighted captions and SFX without overlapping baked text.
