# Storycraft and visual direction for 3-to-10-minute explainers

A 1-minute explainer tells one sharp anecdote. A 5-to-10-minute explainer builds a durable mental model that still makes sense a week later. Stretching a 1-minute script to 10 minutes fails unless you design **depth**, **visual variety**, and **cognitive pacing** up front.

## 1. The four-layer depth ladder

Structure every 3-to-10-minute film across four escalating layers (typically 4 to 7 chapters):

| Layer | Typical chapters | Job for the viewer's brain | Failure if skipped |
|---|---|---|---|
| **1. Hook and broken intuition** | Ch 1 (45 to 75s) | Pose one sharp paradox in 3 seconds, introduce the concrete running example, and watch the obvious naive approach fail visibly. | Viewer does not feel why the problem is hard. |
| **2. Spatial mental model first** | Ch 2 (60 to 90s) | Introduce the **Persistent Mental Model Map** as a concrete physical or spatial layout BEFORE naming acronyms, formulas, or protocols. | Viewer drowns in unexplained vocabulary. |
| **3. Deep mechanism, edge cases, and proof** | Ch 3 to N-1 (60 to 110s each) | Dive into each subsystem on the running example. Include at least one **second-order catch** (failure mode, hidden cost, ablation, or boundary where the method stops helping) backed by real verified numbers. | Film feels shallow or promotional instead of insightful. |
| **4. Synthesis and payoff** | Final Ch (50 to 80s) | Zoom back out to the full Mental Model Map with every piece now illuminated. Answer the opening question directly and state honest limits. | Viewer remembers isolated facts but not the whole system. |

### Depth rules

- **Explain "why this way and not the obvious way."** Every core mechanism gets a concrete counterexample showing what breaks if you remove it (an ablation or failure trace).
- **Trace one concrete artifact end-to-end.** Pick one specific number, packet, ledger row, query, or user in Chapter 1 and carry that exact artifact through every chapter. Never reset to a new unrelated toy example in Chapter 4.
- **Earn every technical term.** Show the visual behavior first, name the term second, and anchor the label right onto the visual object (`1 to 4` words).
- **Include honest boundary conditions.** Deep explainers earn trust by showing where the system ties, slows down, or still has open gaps.

## 2. Comprehensibility engineering over 10 minutes

Human working memory holds about 3 to 4 active chunks at once. Over 10 minutes, viewers get lost unless you build structural memory aids into the film:

1. **Persistent Mental Model Map (`shared.js`):** Build one clean top-level system map function in `graphics/shared.js`. Show it in Chapter 1, then zoom back to it for 2 to 4 seconds at the start of later chapters with the new chapter's region lit up and previous regions marked complete.
2. **Persistent Chapter HUD:** Enable `Chapter hud: auto` (on for 2+ chapters) so a quiet top progress bar always anchors where the viewer is in the story without competing with the main canvas.
3. **One idea per scene (`8 to 16s` target):** Split any 25-second explanation into two distinct visual beats, such as a `medium` setup followed by a `closeup` mechanism. Never hold one dense diagram on screen for 30 seconds while narrating three separate points.
4. **Visual-verbal complementarity:** Never put the spoken sentence on screen as a paragraph or bulleted box. Narration explains *why* and *what changed*; the canvas shows *geometry, motion, state transitions, and the key numeric delta*.
5. **Calibrated breathing room:**
   - Target `130 to 155 WPM` in English (`220 to 270 CPM` in Chinese) instead of rushed short-form cadence.
   - Insert `[breath]` (`0.45s`) or `[pause 0.6s]` in `## Narration` right after a counterintuitive reveal or key benchmark jump.
   - Keep `Chapter breath: 0.65` between chapters so the music shifts and the viewer resets attention.

## 3. Visual craft and anti-slide grammar

Long explainers fail visually in two predictable ways: turning into dark-mode dashboard slides, or repeating the exact same wide shot 20 times. Prevent both with explicit **shot-scale rotation** and **purpose-built comprehension helpers**.

### Shot-scale grammar (`shot` column in `## Scenes`)

Assign one shot tag per scene and **never repeat the same shot scale more than twice in a row**:

- `map`: Full Persistent Mental Model Map zoomed out with the active chapter subsystem lit up.
- `wide`: Living environment or full multi-node architecture in motion.
- `medium`: Primary actor or core module transforming the running example.
- `closeup`: Macro dive into a single equation, byte, gear, token, or decision gate (filling 70%+ of the frame).
- `cutaway`: X-ray lens (`stage.xrayLens`), exploded 3D assembly (`makeExplodedAssembly`), or translucent cross-section exposing hidden internals.
- `split`: Side-by-side or curtain-wipe comparison (`stage.splitReveal`) contrasting Naive vs New or Before vs After.
- `data`: Animated curve, bar, or slope chart (`stage.drawChart`, `B.drawSketchChart`, `studio.makeBarChart3D`) grounded directly in the film's visual world (never a sterile floating slide card).

### Visual anti-patterns and their structural fixes

| Failure pattern | Why it happens | Structural fix in `video-explainer-plus` |
|---|---|---|
| **Dashboard slide deck** | Title banner + 3 static metric boxes held for 24s while opacity fades in. | Limit scenes to 8 to 16s; animate live packets (`animateFlow`), live curves (`drawChart`), and camera dives (`zoomThrough` / `camTo`). |
| **Same wide shot x15** | One wide desk or 4-character row reused across every scene to save tokens. | Enforce shot rotation (`wide -> closeup -> cutaway -> split -> data`) checked by `qa.py`'s `visual_variety`. |
| **Monolithic `world.html` fatigue** | One agent writes 2,000+ lines in one pass and runs out of craft budget by minute 4. | Split into `graphics/shared.js` + one focused 300 to 600 line `graphics/<cid>.html` per chapter, built by parallel subagents. |
| **Audio hypnosis** | Same 34-second 4-chord synth loop repeats 18 times over 10 minutes. | Set `Music: synth:auto` and assign per-chapter moods (`tension -> focus -> wonder -> resolve`). |
| **Unreadable 50-row QA contact sheet** | 300 tiny tiles hide layout bugs in minute 7. | Inspect `work/qa/overview.jpg` plus each readable per-chapter `work/qa/chapters/<cid>.jpg`. |

## 4. `blueprint.md` template

Write this compact blueprint before `script.md` for every video longer than 2 minutes:

```markdown
# Blueprint: <slug>

- **Target runtime:** ~6m 30s (390s) | **Mode:** motion | **Audience:** general | **Style:** blueprint
- **Opening paradox (0 to 3s, readable muted):** <question or shocking number>
- **Running thread (carried Ch 1 -> Ch N):** <exact concrete artifact, e.g. one $85.15 signed ledger>
- **Persistent Mental Model Map (`shared.js`):** <spatial diagram with N named regions>
- **Closing payoff:** <exact direct answer to opening question>

## Chapters
| id | title | layer | target_s | mood | mode | motif / setpiece | key visual transformation |
|---|---|---|---|---|---|---|---|
| c01 | The Invisible Tax | Hook + Broken Intuition | 60s | tension | motion | Map + Failing Trace | Naive flow hits bottleneck; red queue floods |
| c02 | The Spatial Model | Mental Model First | 75s | focus | motion | Blueprint Cutaway | Zoom into 3 chambers; label parts after action |
| c03 | Inside the Mechanism | Deep Mechanism | 90s | cosmic | motion | Macro Close-Up | Running artifact steps through gate with live packets |
| c04 | The Hidden Catch | Edge Case + Ablation | 85s | pulse | motion | Split + Data Curve | Remove safety gate -> curve crashes; restore -> climbs |
| c05 | The Full Picture | Synthesis + Payoff | 65s | resolve | motion | Full Illuminated Map | Zoom out to complete map; answer opening paradox |
```

## 5. Parallel chapter subagent brief template

When dispatching chapter builders (`graphics/c01.html` .. `graphics/c0N.html`) in parallel, give each subagent ONLY its own slice so it pours 100% of its focus into 60 to 90 seconds of craft:

- **Files to read:** `<P>/blueprint.md`, `<P>/graphics/shared.js`, `<P>/work/chapters/<cid>_transcript.md`, and `<SKILL_DIR>/reference.md`.
- **Single owned output file:** `<P>/graphics/<cid>.html` (do NOT edit `script.md`, `shared.js`, or other chapters).
- **Contract:**
  - Use chapter-local timing (`stage.scene("<sid>")` and `stage.cue("<sid>", "<word>")` are already shifted to `0..chapter.duration`).
  - Mount the persistent chapter HUD (`stage.mountChapterHUD()` / `stage.drawChapterTab()` / `studio.mountChapterHUD()`).
  - Open chapter (for `c02+`) with a 1.2 to 2.0s visual bridge or `FilmShared.drawSystemMap(...)` highlight so the viewer sees where this chapter fits.
  - Honor every scene's `shot` tag (`wide`, `medium`, `closeup`, `cutaway`, `split`, `data`, `map`) and visibly transform the hero visual every 2 to 3 seconds.
  - Keep every label 1 to 4 words, `28px+`, high contrast, and above the caption band (`y < 860` on `16:9`).
- **Self-verification before finishing:** Run `$S/py $S/render.py "$P" --chapter <cid> --preview`, open `<P>/work/preview/<cid>-contact.jpg`, fix any framing, contrast, clipping, or slide-like frames, and report what you verified.
