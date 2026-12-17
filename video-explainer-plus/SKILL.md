---
name: video-explainer-plus
description: Turn any topic, paper, codebase, doc, or URL into a deep 1-to-10-minute chaptered explainer video (600s max) in Motion, Illustrated, 3D, or Hybrid style with a shared visual bible, parallel chapter authoring and cached rendering, evolving multi-chapter music, 13-check QA (including Gemini ASR voice intelligibility verification), and a chaptered review console. Use when the user asks for a deep-dive, multi-chapter, or long-form (2 to 10 minute) explainer video, or invokes /video-explainer-plus or /video-explianer-plux.
---
# Video Explainer Plus

Input: a topic, paper, codebase, doc, or rough notes. Output: one `renders/<slug>-vN.mp4` up to 10 minutes (`600s`) at 1920x1080 (`16:9`) and 30 fps (or `9:16` / `1:1` when requested), with embedded MP4 chapter markers, `blueprint.md`, `script.md`, `graphics/shared.js`, and per-chapter `graphics/c01.html..c0N.html` files.

You direct the story, narration, shared visual bible, and chapter graphics. The scripts fetch media, synthesize voice with calibrated pauses, align words per chapter, compile chapter-isolated HyperFrames bundles, render dirty chapters in parallel with content-hash caching, run 13-check QA (including Gemini ASR voice intelligibility spot-check), and serve the chaptered browser review console. Read [storycraft.md](storycraft.md) before writing scripts longer than 2 minutes. Read [reference.md](reference.md) for commands, `script.md` syntax, and v2 engine APIs.

On first use, run `setup.sh` (or `setup.sh --voice` for local English Kokoro TTS and Parakeet alignment). It shares `~/.cache/video-explainer/venv` with `/video-explainer` so existing installs need no re-download. For cloud voice synthesis (`Voice: gemini[:voice]`), Lyria music generation, or Check #13 Gemini ASR verification, set `GEMINI_API_KEY=...` in your environment or in `~/.config/video-explainer-plus/.env` (or `~/.config/video-explainer/.env`).

## 1. Pick mode, runtime tier, and audience

Support four visual modes (`Mode:` in `script.md`, default `motion`):

1. **Motion (default)** (`Mode: motion`): Full-frame 2D kinetic graphics, live SVG data flows, animated charts, callout pins, split reveals, and persistent chapter HUD on `ExplainerStage`. Fastest and lowest token cost.
2. **Illustrated** (`Mode: illustrated`): Hand-drawn gouache and pastel picture-book animation with 10 fps line boil, sketch charts, X-ray cutaway lenses, and word-synced characters on `StoryBrush` and `IllustratedStage`. Uses about 5x the tokens of Motion.
3. **3D** (`Mode: 3d`): Smooth Catmull-Rom Three.js flythroughs with studio bloom, flow tubes, 3D charts, exploded assemblies, and per-chapter GPU disposal on `Studio3D`. Uses about 6x the tokens of Motion.
4. **Hybrid** (`Mode: hybrid`): Assigns `motion`, `illustrated`, or `3d` per chapter in `## Chapters` (for example, Illustrated for intuitive framing and Motion or 3D for deep architectural cutaways).

Pick a runtime tier matched to the topic's real depth (never pad a 90-second topic to 10 minutes):

- **Short (1 to 2 min):** 1 chapter, 5 to 9 scenes, 135 to 290 spoken words.
- **Deep dive (3 to 5 min):** 3 to 5 chapters, 16 to 30 scenes, 450 to 780 spoken words.
- **Documentary (6 to 10 min):** 5 to 8 chapters, 30 to 55 scenes, 850 to 1,500 spoken words (`Max duration: 600` default).

If the user already named a mode and length or asked for defaults, proceed immediately (`Mode: motion`, captions on, `Audience: general`). Otherwise, present the numbered modes with token ratios, ask for preferred length tier and burned-in captions (on by default), and wait for their reply.

## 2. Research and write `blueprint.md`

Create one project folder (`graphics/`, `media/`, `captures/`) where the user asks, else `projects_dir` from `style.json`, else the current folder.

Verify every claim, number, formula, benchmark, quote, and step against the user's files or primary sources. Pull real photos, clips, or page captures (`media.py`, `capture.py`) when they ground the story, and inspect every downloaded asset.

For any video over 2 minutes, write `blueprint.md` BEFORE `script.md`, following [storycraft.md](storycraft.md):

1. **Opening paradox or question:** Lands in 3 seconds and reads clearly with sound off.
2. **One concrete running thread:** One specific example (packet, ledger, query, experiment, or user) carried across all chapters so every mechanism acts on the same artifact.
3. **Persistent Mental Model Map:** One spatial diagram introduced in Chapter 1 and revisited at chapter pivots with the active subsystem illuminated.
4. **Four-layer depth ladder across chapters:** Hook and broken naive intuition, mental model before jargon, deep mechanics plus failure modes and ablations, and synthesis back to the map.
5. **Chapter table with shot-scale and mood arc:** Plan 45 to 110s per chapter, distinct moods (`tension`, `focus`, `cosmic`, `wonder`, `warm`, `resolve`), and varied shot types (`wide`, `medium`, `closeup`, `cutaway`, `split`, `data`, `map`) so consecutive scenes never collapse into repeated templates.

## 3. Write `script.md`, narrate, and align

Write `script.md` with `## Chapters`, `## Narration`, `## Scenes` (including `chapter` and `shot` columns), `## Sound`, `## Caption fixes`, and `## Emphasis`:

- **Target 8 to 16 seconds per scene (hard cap 28s unless `shot: long-take`).** Keep one core idea per scene and `130 to 155 WPM` in English (`220 to 270 CPM` in Chinese).
- **Write spoken copy with breathing room.** Insert `[breath]` (`0.45s`) or `[pause 0.6s]` after surprising numbers or key turns in the explanation. Set `Chapter breath: 0.65` for automatic inter-chapter pauses. Cut throat-clearing openers, AI-slop adjectives, and bullet-list narration.
- **Match `Audience:`.** Default `general` uses plain language and concrete mental models before naming terms. Switch to `eli5` (physical metaphors, zero jargon) or `technical` (protocols, math, tradeoffs, real numbers) when requested.
- **Set evolving audio and verified TTS:** `Music: synth:auto` uses each chapter's `mood` column with 3-second crossfades instead of looping one short progression. Use `Voice: kokoro:af_heart` ONLY for English/Latin narration. **NEVER use `kokoro` for Chinese/CJK** (`kokoro-onnx` uses `espeak-ng cmn` IPA, which corrupts Mandarin speech; `narrate.py` blocks it). For Chinese or bilingual Chinese+English narration, ALWAYS use `Voice: gemini:Orus` (default CJK, crisp bilingual tech narrator) or `Voice: gemini:Leda` (`narrate.py` synthesizes via the Gemini REST API using `GEMINI_API_KEY` with pitch-preserving `Voice speed:` support).

Run `narrate.py "$P"` (add `--workers 3` for `gemini`). It synthesizes cached per-scene audio, honors inline pauses and chapter breaths, aligns words per chapter (Parakeet for English; natural phrase-boundary acoustic aligner for CJK), syncs `start`/`end` into `script.md`, and writes both `work/transcript.md` and per-chapter `work/chapters/<cid>_transcript.md`.

## 4. Build `graphics/shared.js` and chapter graphics

Write `graphics/shared.js` FIRST. `build.py` auto-injects it into every chapter graphic right after the stage engine. Put the shared visual bible inside `window.FilmShared`:

- Canonical palette and typography helpers.
- `drawSystemMap(target, activeChapterId, progress)` so every chapter zooms out to the exact same Persistent Mental Model Map.
- Shared character rigs, icon factories, and baked sprite builders reused across chapters.

Author chapter graphics in **chapter-local time (`0..chapter.duration`)** using `stage.scene("s05")` and `stage.cue("s05", "keyword")` (both auto-shifted by `build.py`):

- **Single-chapter video (`<= 2m`):** Author `graphics/c01.html` directly in one agent.
- **Multi-chapter video (`2+` chapters):** Fan out **one subagent per chapter** in parallel. Each subagent owns ONLY its own `graphics/<cid>.html` file and reads `blueprint.md`, `graphics/shared.js`, `work/chapters/<cid>_transcript.md`, and [reference.md](reference.md). Tell each subagent to run `render.py "$P" --chapter <cid> --preview`, inspect `work/preview/<cid>-contact.jpg`, and fix framing, contrast, or slide-like frames before returning.

Visual craft rules for every chapter:

- **Build on the v2 engines.** Mount the persistent chapter HUD (`stage.mountChapterHUD()` / `stage.drawChapterTab()` / `studio.mountChapterHUD()`), open non-first chapters with a 1.2s chapter bridge or Mental Model Map zoom-in, and use built-in comprehension helpers (`animateFlow`, `drawChart`, `calloutPin`, `splitReveal`, `drawArrow`, `drawSketchChart`, `xrayLens`, `makeFlowTube`, `makeExplodedAssembly`).
- **Make it a moving film, never slides.** One hero visual fills 60 to 85% of the frame and visibly transforms every 2 to 3 seconds. Rotate shot scales (`wide`, `medium`, `closeup`, `cutaway`, `split`, `data`) and never repeat the same layout template across 3 consecutive scenes.
- **Keep labels crisp and above captions.** Callouts stay 1 to 4 words (`28px+`), WCAG AA contrast, above `y < 860` (`16:9`) or `y < 1400` (`9:16`).
- **Keep every frame deterministic on seek.** Bind state to `onTick` / `onDraw` and finish with `.finalize()`. Skip `Math.random()`. Use `stage.registerZone` (Motion), `stage.sceneRouter` (Illustrated), or `studio.registerAct` with GPU disposal (3D).

## 5. Parallel draft render, 13-check QA, and fresh-eyes audit

1. **Draft render with chapter caching:** Run `render.py "$P" --draft --jobs 3`. Dirty chapters render in parallel and cache in `work/chapter_cache/`. Unchanged chapters reuse cached MP4s instantly, even when an earlier chapter changes duration.
2. **Run 13-check QA:** Run `qa.py "$P"`. Fix every failure until `13/13` checks pass (including `visual_variety`, `pacing_rhythm`, and Check #13 Gemini ASR voice intelligibility spot-check, which catches mangled TTS or language mismatches automatically).
3. **Per-chapter fresh-eyes visual audit:** Inspect `work/qa/overview.jpg`, `work/qa/opening.jpg`, `work/qa/chapter_transitions.jpg`, and every `work/qa/chapters/<cid>.jpg`. For videos with 3+ chapters, give each chapter's contact sheet (or pairs of chapters) plus the hook line and mode to a fresh subagent and ask four questions:
   - Does any scene read as a static slide or repeated template?
   - Do the first 15 seconds and every chapter opening grab attention visually?
   - Can a viewer understand the mechanism from the visuals alone, without reading walls of text?
   - Are any labels clipped, colliding with captions, low-contrast, or generic clip art?
   Fix every yes in that chapter's `graphics/<cid>.html`, re-run `render.py "$P" --draft --jobs 4` (only edited chapters re-render), and re-verify.

## 6. Chaptered browser review and final delivery

1. **Browser review loop:** Start `review.py "$P"` in the background, share its URL, and poll with `review.py --poll "$P/work"` in the foreground. The review console provides a 2-tier chapter and zoomable scene ruler, clickable transcript rail, categorized notes, and prior batch history.
2. **Fast incremental fixes:** Apply user notes to `script.md` or only the affected `graphics/<cid>.html`. Re-run `narrate.py "$P"` only if spoken text changed (only dirty chapters re-align), re-render `--draft --jobs 4` (only dirty chapters re-render), refresh with `review.py "$P" --no-open`, run `review.py --ack "$P/work" BATCH_ID`, and poll until approved.
3. **Final 1080p delivery and playback:** Run `render.py "$P" --share --jobs 3` and `qa.py "$P"`. Verify every item in [eval.md](eval.md). For browser playback of long MP4s, serve through `review.py` (which supports HTTP `206` Range seeking) or upload the `--share` 720p copy / 1080p master to any HTTP Range-capable host rather than plain `python3 -m http.server`. Ask the user to verify voice pacing and chapter music transitions, and report the final `.mp4` path, playable URL (if hosted), duration, chapter count, and loudness.