# Skills

A collection of reusable AI agent skills.

## Available Skills

| Skill | Description | Entrypoint |
| :--- | :--- | :--- |
| **`video-explainer-plus`** | Turn any topic, paper, codebase, doc, or URL into a deep 1-to-10-minute chaptered explainer video (`600s` max) in Motion, Illustrated, 3D, or Hybrid style with a shared visual bible, parallel chapter authoring and content-hash cached rendering, evolving multi-chapter music, 13-check QA (including Gemini ASR voice intelligibility verification), and a chaptered browser review console. | [`video-explainer-plus/SKILL.md`](video-explainer-plus/SKILL.md) |
| **`tasteful-presentation`** | Build editorial, native-4K, self-contained interactive HTML presentations for any topic, slide count, or audience. Encodes pure presentation taste and visual craft — thesis headlines, plain-language clarity, balanced density, diagram-first visuals, data-driven Step-0 progressive focus for any `K` cards/tabs, Warm Editorial Paper × Ink styling, true native 4K vector HTML, and automated headless Chrome QA. | [`tasteful-presentation/SKILL.md`](tasteful-presentation/SKILL.md) |

## Quick Start (`video-explainer-plus`)

1. Copy or symlink `video-explainer-plus/` into your agent's skills directory (for example `~/.gemini/skills/video-explainer-plus` or `~/.claude/skills/video-explainer-plus`).
2. Run first-time environment setup:
   ```bash
   ./video-explainer-plus/scripts/setup.sh          # core tools + headless Chrome + Three.js cache
   ./video-explainer-plus/scripts/setup.sh --voice  # optional local English Kokoro TTS + Parakeet alignment
   ```
3. For cloud Gemini TTS (`Voice: gemini[:voice]`), Lyria music generation, or Check #13 Gemini ASR voice verification, set `GEMINI_API_KEY` in your environment or in `~/.config/video-explainer-plus/.env`.

## Quick Start (`tasteful-presentation`)

1. Copy or symlink `tasteful-presentation/` into your agent's skills directory (for example `~/.gemini/skills/tasteful-presentation`, `~/.claude/skills/tasteful-presentation`, or `~/.codex/skills/tasteful-presentation`).
2. Preview the zero-dependency 4K starter directly in any browser (`tasteful-presentation/assets/deck-starter-template.html`), or run the headless Chrome QA verifier:
   ```bash
   python3 tasteful-presentation/scripts/verify_deck.py \
     tasteful-presentation/assets/deck-starter-template.html --out-dir /tmp/deck_qa
   ```
