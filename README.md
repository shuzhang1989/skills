# Skills

A collection of reusable AI agent skills.

## Available Skills

| Skill | Description | Entrypoint |
| :--- | :--- | :--- |
| **`video-explainer-plus`** | Turn any topic, paper, codebase, doc, or URL into a deep 1-to-10-minute chaptered explainer video (`600s` max) in Motion, Illustrated, 3D, or Hybrid style with a shared visual bible, parallel chapter authoring and content-hash cached rendering, evolving multi-chapter music, 13-check QA (including Gemini ASR voice intelligibility verification), and a chaptered browser review console. | [`video-explainer-plus/SKILL.md`](video-explainer-plus/SKILL.md) |

## Quick Start (`video-explainer-plus`)

1. Copy or symlink `video-explainer-plus/` into your agent's skills directory (for example `~/.gemini/skills/video-explainer-plus` or `~/.claude/skills/video-explainer-plus`).
2. Run first-time environment setup:
   ```bash
   ./video-explainer-plus/scripts/setup.sh          # core tools + headless Chrome + Three.js cache
   ./video-explainer-plus/scripts/setup.sh --voice  # optional local English Kokoro TTS + Parakeet alignment
   ```
3. For cloud Gemini TTS (`Voice: gemini[:voice]`), Lyria music generation, or Check #13 Gemini ASR voice verification, set `GEMINI_API_KEY` in your environment or in `~/.config/video-explainer-plus/.env`.
