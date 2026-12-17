# Video Explainer Plus reference

Set `S` to this skill's `scripts` folder and `P` to the project folder. Run Python scripts through `$S/py`, which shares the isolated venv at `~/.cache/video-explainer/venv`. HyperFrames runs via local cached binary or `npx`, pinned to `0.9.79`.

```bash
S="$HOME/.gemini/config/skills/video-explainer-plus/scripts"
P=~/Videos/explainers/how-tcp-really-works
mkdir -p "$P/graphics" "$P/media" "$P/captures"
```

## Commands

```bash
# First use: check tools, install headless Chrome (~390 MB), cache Three.js
$S/setup.sh

# Add local Kokoro TTS + Parakeet word alignment (~980 MB additional)
$S/setup.sh --voice

# 1. Optional web/local media & captures (recorded in work/media-sources.json)
$S/py $S/media.py image "wikimedia:Claude Shannon" "$P/media/shannon.jpg"
$S/py $S/media.py image "https://example.com/diagram.png" "$P/media/diagram.png" --credit "Example Lab"
$S/py $S/media.py clip "https://example.com/demo.mp4" "$P/media/demo.mp4" --start 2 --duration 6 --credit "Demo"
$S/py $S/capture.py "https://example.com/docs" "$P/captures/docs.png"

# 2. Optional Lyria music bed (GEMINI_API_KEY in env or ~/.config/video-explainer-plus/.env)
$S/py $S/generate.py music "$P/music.mp3" --prompt "warm minimal synth pulse, soft marimba, 100 bpm" --seconds 120

# 3. Narrate and align per chapter (writes work/narration.wav, work/words.json, work/transcript.md, work/chapters/<cid>_transcript.md, syncs script.md)
$S/py $S/narrate.py "$P"                  # local English Kokoro or Voice: none (Kokoro blocked on CJK!)
$S/py $S/narrate.py "$P" --workers 3      # parallel Gemini TTS (via Gemini REST API using GEMINI_API_KEY; default CJK voice: gemini:Orus)

# 4. Fast per-chapter preview (~3s), single-chapter draft (~15s), or full parallel cached draft render
$S/py $S/render.py "$P" --chapter c01 --preview   # writes work/preview/c01-contact.jpg
$S/py $S/render.py "$P" --preview                 # writes work/preview/contact.jpg + per-chapter sheets
$S/py $S/render.py "$P" --chapter c02 --draft     # standalone renders/<slug>-c02-draft.mp4
$S/py $S/render.py "$P" --draft --jobs 3          # parallel dirty-chapter render + cached lossless concat + MP4 chapters

# 5. 13-check QA (overview.jpg, chapters/<cid>.jpg, opening.jpg, chapter_transitions.jpg, report.md + Check #13 Gemini ASR voice check)
$S/py $S/qa.py "$P"
$S/py $S/qa.py "$P" --chapter c02

# 6. Chaptered browser review console (2-tier chapter/scene ruler, transcript tab, categorized notes)
$S/py $S/review.py "$P"                  # keep alive in background; later drafts use --no-open
$S/py $S/review.py --poll "$P/work"      # run in foreground while user reviews
$S/py $S/review.py --ack "$P/work" BATCH_ID

# 7. Final 1080p delivery render and QA (pass --share only when a 720p copy in renders/share/ is wanted)
$S/py $S/render.py "$P" --jobs 4
$S/py $S/qa.py "$P"
```

### Chapter cache invariance

Each chapter `cK` compiles into `hf/chapters/<cid>/` in **chapter-local time (`0..chapter.duration`)** and caches its rendered MP4 under `work/chapter_cache/<cid>-<quality>-<hash>.mp4`. The content hash depends ONLY on chapter-local inputs (`graphics/<cid>.html`, `graphics/shared.js`, `style.json`, chapter scenes/words/captions, chapter titles, and referenced media), NOT sibling chapter durations. Editing Chapter 1 NEVER invalidates Chapters 2..N. Pass `--no-cache` to force a clean rebuild.

### 13-check `qa.py` suite

`qa.py` writes `work/qa/report.md`, `overview.jpg` (1 tile per scene), `chapters/<cid>.jpg` (readable per-chapter contact sheets), `opening.jpg` (first 3s), `chapter_transitions.jpg` (boundary strips across chapters), and `cuts/*.jpg`:

1. Dimensions match `Aspect` (`1920x1080`, `1080x1920`, or `1080x1080`).
2. Frame rate is `30 fps`.
3. Audio stream present.
4. A/V duration match within 1 frame (`<= 0.033s`).
5. `duration_cap` (`<= Max duration + 2.0s`; default `600s`).
6. Loudness between `-15` and `-13 LUFS` (when voiced or scored).
7. True peak `<= -1.0 dBFS`.
8. Zero black gaps.
9. `motion_liveliness` (`< 4.0s` max frozen stretch, `>= 65%` active 0.5s intervals on upper 80% canvas).
10. `hyperframes check` across every `hf/chapters/<cid>/` (`errors=0`).
11. `visual_variety`: consecutive scene midpoint diffs reject `>= 3` near-identical static layouts in a row (and flag `> 3` identical consecutive `shot` tags).
12. `pacing_rhythm`: rejects scenes `> 28s` (unless `shot: long-take`) and rushed speaking rates (`> 205 WPM` Latin / `> 340 CPM` CJK).
13. `voice_asr_check` (when `GEMINI_API_KEY` is set and voiced): spot-checks 3 scenes (`start`, `middle`, `end`) via Gemini REST ASR against `## Narration` (with Chinese/Arabic numeral normalization) and fails if `mean < 72%` or `min < 58%` (catches corrupted phonemes or language mismatches automatically; override only with `--skip-asr`).

## `script.md` format

Scripts without `## Chapters` synthesize one implicit chapter `c01` and work identically.

```markdown
# script.md: how-tcp-really-works

Mode: motion
Aspect: 16:9
Audience: general
Max duration: 600
Chapter breath: 0.65
Chapter hud: auto
Style: blueprint
Voice: kokoro:af_heart
Voice speed: 1.0
Captions: auto
Music: synth:auto
Music level: -19
Sound effects: on

## Chapters
| id | title | mood | mode | palette | motif | goal |
|---|---|---|---|---|---|---|
| c01 | The Lost Packet | tension | motion | blueprint | system-map | Show naive retry collapsing under congestion |
| c02 | Sliding Windows | focus | motion | blueprint | cutaway | Reveal window mechanics on the same packet stream |
| c03 | Congestion Signals | resolve | motion | blueprint | system-map | Prove AIMD stability and answer opening question |

## Narration
- s01: Send ten thousand packets into a full router and nine thousand vanish. [breath] Why does retrying faster make the jam worse?
- s02: Watch one 1500-byte packet carrying your video frame hit the bottleneck queue.
- s03: TCP solves this by pacing packets inside a moving window. [pause 0.6s] Here is what the window actually controls.

## Scenes
| id | chapter | start | end | shot | visual | note |
|---|---|---|---|---|---|---|
| s01 | c01 | auto | auto | map | graphic: graphics/c01.html | full network map + congestion flood |
| s02 | c01 | auto | auto | closeup | graphic: graphics/c01.html | macro packet #42 entering full queue |
| s03 | c02 | auto | auto | cutaway | graphic: graphics/c02.html | x-ray view of sliding window ring |

## Sound
- @s01+0.20: sub_drop 0.7
- @s02:bottleneck: impact 0.75 pan=-0.2
- @s03:window: reveal 0.7

## Caption fixes
- T C P -> TCP

## Emphasis
- moving window
- nine thousand vanish
```

### Settings

- `Mode`: `motion` (default), `illustrated`, `3d`, or `hybrid` (per-chapter mode via `## Chapters` `mode` column).
- `Aspect`: `16:9` (`1920x1080`), `9:16` (`1080x1920`), or `1:1` (`1080x1080`).
- `Audience`: `general` (default), `eli5`, or `technical`.
- `Max duration`: seconds or minutes (`600` / `10m` default).
- `Chapter breath`: silence in seconds appended to each non-final chapter (`0.65` default, `0..3.0`).
- `Chapter hud`: `auto` (default: on when `>= 2` chapters), `on`, or `off`.
- `Style`: `default`, `paper`, `blueprint`, or path to a `.json` file.
- `Voice`: `kokoro[:voice_id]`, `gemini[:VoiceName]` (optional `Voice style:` and `Voice model:`), `<audio_path>`, or `none`. Narration lines support inline `[breath]` (`0.45s`) and `[pause 0.6s]` markers.
- `Captions`: `auto`, `on`, or `off`. CJK scripts auto-detect Chinese/Japanese/Korean glyphs, switch to compact CJK chunking without spurious spaces, and auto-bind a local/system CJK font if the style font lacks CJK glyphs.
- `Music`: `synth:auto` (chapter-mood score with 3s crossfades), `synth[:cosmic|warm|minimal|tension|wonder|resolve|pulse|focus]`, `<audio_path>`, or `none`. `Music level` (`-19` voiced, `-14` unvoiced), `Music lift` (`start-end`).
- `Sound effects`: `on` / `subtle` / `studio` / `off`. `## Sound` kinds: `whoosh`, `zoom`, `impact`, `boom`, `sub_drop`, `riser`, `rumble`, `chime`, `shimmer`, `pop`, `tick`, `pulse`, `tap`, `air`, `chapter_turn`, `reveal`.
- `Transition`: `motion` (default) or `cut`.

## `graphics/shared.js` and `window.__EXPLAINER_DATA__`

When `$P/graphics/shared.js` exists, `build.py` stages it into every chapter and auto-injects `<script src="../assets/shared.js"></script>` immediately after the stage engine. Export shared palette tokens, reusable character/icon factories, and a Persistent Mental Model Map renderer on `window.FilmShared`.

Inside every chapter graphic, `window.__EXPLAINER_DATA__` exposes chapter-local timing:

- `width`, `height`, `fps`, `duration` (this chapter's duration), `mode`, `audience`, `chapterHud`
- `chapter`: `{ id, index, count, title, mood, palette, motif, start, end, duration }`
- `chapters`: `[{ id, index, title, mood, motif }, ...]`
- `scenes`: this chapter's scenes shifted to `0..duration` (plus `globalStart`, `globalEnd`, `shot`, `note`)
- `words`: this chapter's aligned words shifted to `0..duration`

## Built-in single-beat visuals

Same syntax as `/video-explainer` (`title:`, `card:`, `flow:`, `compare:`, `number:`, `code:`, `image:`, `clip:`, `quote:`, `page:`, `receipt:`, `graphic:`). Reserve single-beat built-ins for occasional punctuation; build core chapters as living `graphic: graphics/c01.html..c0N.html` compositions.

## Mode 1: `Motion` (`ExplainerStage` v2 + `stage.css`)

Auto-injected into chapter `graphics/*.html`: `stage.css`, `gsap@3.14.2`, `explainer-data.js`, `stage.js`, and `shared.js` (if `graphics/shared.js` exists).

- **CSS kit (`stage.css`):** All v1 classes (`.st-stage` with `.paper`/`.blueprint` full theme parity, `.st-backdrop`, `.st-parallax`, `.st-cam*`, `.st-zone` with automatic `[data-active="false"] { display: none }`, `.st-badge*`, `.st-media-card`, `.st-quote-card`, `.st-kinetic*`, `.st-clipping*`, `.st-highlight`, `.st-stamp*`, `.st-3d-rig*`, `.st-phone-shell`, `.st-metric`, `.st-flash`), plus v2 Chapter HUD (`.st-ch-hud`, `.st-ch-pills`, `.st-ch-pill`), Chapter Card (`.st-chapter-card`), and Comprehension Kit (`.st-callout`, `.st-code-card`, `.st-compare-split` + `.st-split-divider`, `.st-diagram-node`, `.st-chart-card`, `.st-browser-shell`, `.st-terminal-shell`).
- **Stage API (`stage.js`):**
  - Core & O(1) timing: `ExplainerStage.create(compId, { duration, drift })`, `scene(sid)`, `cue(sid, phrase, fallback)`, `forScene(sid, (sc) => ...)`, `atScene(sid, offset)`, `registerZone(sel, sidOrRange, pad)`.
  - Camera & backdrops: `camInit`, `camTo`, `whipTo`, `zoomThrough`, `shake`, `setDrift`, `mountBackdrop("#backdrop", { preset: "cosmos" | "paper" | "blueprint", onDraw })`, `setMoodTrack([{ t, preset, accent, bg }])`.
  - Chapter HUD & bridge: `mountChapterHUD({ brand, force })`, `chapterCard({ num, title, subtitle }, t, dur)`.
  - Choreography and comprehension helpers: `popIn`, `fadeOut`, `implode`, `drawStroke`, `highlightSweep`, `stampSlam`, `kineticPunch`, `kenBurns`, `counter`, `animateFlow(pathSel, t, dur, { count, radius, color, glow, repeat, speed })`, `calloutPin({ ax, ay, lx, ly, label, color, align, end }, t, dur)` (uses `.st-stage` viewport coordinates `0..W`, `0..H`), `drawChart(canvasOrSel, { type: "line" | "bar" | "area" | "slope", labels, series, title, yMin, yMax }, t, dur)`, `splitReveal(leftSel, rightSel, dividerSel, t, dur, { fromPct, toPct })`, `morphPath(pathSel, dFrom, dTo, t, dur)`, `highlightRegion(sel, t, dur, opts)`.
  - Lifecycle: `onTick((t, camPose) => ...)`, `refreshDomCache()`, `seek(t)`, `finalize()`.

```html
<template id="c01-tpl">
  <div data-composition-id="c01-comp" data-width="1920" data-height="1080" data-duration="20.00">
    <div class="st-stage blueprint">
      <canvas id="backdrop" class="st-backdrop" data-layout-allow-overflow></canvas>
      <div id="cam-shake" class="st-cam-shake"><div id="cam-pivot" class="st-cam-pivot"><div id="cam" class="st-cam">
        <div id="z-map" class="st-zone" style="left:0;top:0">
          <svg width="1600" height="800" viewBox="-800 -400 1600 800" style="position:absolute;left:-800px;top:-400px;overflow:visible" data-layout-allow-overflow>
            <path id="pkt-path" d="M -520 40 C -220 -180 220 -180 520 40" fill="none" stroke="#38bdf8" stroke-width="6" />
          </svg>
        </div>
        <div id="z-chart" class="st-zone" style="left:1900px;top:0">
          <canvas id="perf-chart" width="960" height="480" style="position:absolute;left:-480px;top:-240px"></canvas>
        </div>
      </div></div></div>
    </div>
    <script>
      const stage = ExplainerStage.create("c01-comp");
      stage.camInit({ x: 0, y: 0, scale: 1 }).mountBackdrop("#backdrop", { preset: "blueprint" });
      stage.mountChapterHUD({ brand: "DEEP DIVE" });
      stage.registerZone("#z-map", "s01").registerZone("#z-chart", "s02");
      stage.forScene("s01", (sc) => {
        stage.drawStroke("#pkt-path", sc.at(0.2), 1.1).animateFlow("#pkt-path", sc.at(0.5), sc.dur, { count: 5, color: "#38bdf8" });
        stage.calloutPin({ ax: 960, ay: 377, lx: 1140, ly: 277, label: "BOTTLENECK", end: sc.end - 0.2 }, sc.cue("bottleneck", 1.5), 0.6);
      });
      stage.forScene("s02", (sc) => {
        stage.whipTo(sc.start, { x: 1900, scale: 1.04 });
        stage.drawChart("#perf-chart", { type: "line", title: "Throughput", labels: ["1x", "2x", "4x", "8x"], series: [{ name: "New", values: [22, 48, 79, 94], color: "#34d399" }] }, sc.at(0.3), 2.2);
      });
      stage.finalize();
    </script>
  </div>
</template>
```

## Mode 2: `Illustrated` (`StoryBrush` v2 + `IllustratedStage` v2)

Auto-injected when chapter mode is `illustrated` (or `IllustratedStage` / `StoryBrush` appears). `paperGrain` is offscreen-cached, `sceneAt`/`speechAt` use binary search, and `spriteCache` holds 1,200 LRU slots (`B.clearSprites(prefix)` available).

- **`StoryBrush`:** All v1 brush & baking helpers (`bake`, `bakeBoil`, `pickBoil`, `clearSprites`, `spriteCount`, `paperGrain`, `gouacheFill`, `fillPastel`, `fillStriped`, `crayonStroke`, `drawBlush`, `drawDryRibbon`, `drawHairLock`, `mulberry32`, `noise2`, `fbm2`) and `StoryBrush.palette` (`paperCream`, `paperWarm`, `paperKraft`, `nightIndigo`, `nightPrussian`, `charcoalInk`, `chalkWhite`, `sunGold`, `coralRed`, `tealSea`, `cobaltSky`, `cardiganPurple`, `cardiganMustard`, `shirtBlue`, `blushRose`), plus v2 comprehension helpers:
  - `B.drawArrow(ctx, p0, p1, { color, width, progress, bend, seed })`
  - `B.drawCallout(ctx, text, x, y, { targetX, targetY, accent, maxWidth, size, progress })`
  - `B.drawSketchChart(ctx, { x, y, w, h }, { type: "bar" | "line", title, labels, values, suffix }, progress, { dark, seed })`
- **`IllustratedStage.mount(compId, "#canvas", opts)`:**
  - `stage.sceneRouter({ s01: (frame) => ..., s02: (frame) => ... })` (each handler receives `{ ctx, W, H, t, lt, p, scene, prevScene, nextScene, speech, palette, brush, safeBottomY }`).
  - `stage.drawChapterTab(ctx, opts)` (persistent top book-tab HUD) and `stage.drawChapterCard(ctx, { start, dur, title, subtitle, accent })`.
  - `stage.xrayLens(ctx, cx, cy, radius, (g) => ..., { rimColor, bg, grid })` (circular cutaway mask exposing internal mechanics).
  - Plus `withCamera`, `pageWipe`, `drawLabel`, `blinkAt`, `scene`, `sceneAt`, `cue`, `speechAt`, `onDraw`, `finalize`.

## Mode 3: `3D` (`Studio3D` v2 + optional `blender_export.py`)

Auto-injected when chapter mode is `3d` (or `Studio3D` / `THREE.` appears): cached `three.min.js` (`r149`) and `studio3d.js`.

- **`Studio3D.create(compId, "#webgl", opts)`:**
  - Studio PMREM lighting, HalfFloat bloom + ACES Filmic composer, `studio.materials` (`titaniumBrushed`, `titaniumDark`, `chromeMirror`, `mattePlaque`, `sapphireGlass`, `vaultGold`, `emeraldCore`, `emissiveGlow`), `studio.mountChapterHUD(opts)`.
  - **Smooth C2 Catmull-Rom `cameraSpline`:** `studio.setCameraPath([{ t, pos, target, fov, roll, linear }, ...])`.
  - **Pure seek-safe `faceCamera(mesh, opts)`** and `clampAboveCaptions(mesh)`.
  - **Instance-scoped lazy Acts with GPU disposal:** `studio.registerAct(name, [t0, t1], (studio) => ({ group, update(t), getCameraPose(t) }))` automatically disposes geometries, materials, and `CanvasTexture`s outside `keepWindow` while preserving shared `envMap`.
  - **Declarative atmosphere:** `studio.setAtmosphereTrack([{ t, bg, fog, fogDensity, keyColor, rimColor, exposure, bloomStrength }])`.
  - **3D comprehension helpers:**
    - `studio.makeFlowTube(points, { color, count, radius, speed })` -> `{ group, curve, update(t) }`
    - `studio.makeDiagramCard(title, lines, { width, badge, accent, bg })` -> `Mesh` (with `.userData.updateCard`)
    - `studio.makeBarChart3D(bars, { maxHeight, barWidth, prefix, suffix })` -> `{ group, update(progress) }`
    - `studio.makeExplodedAssembly(parts, { guides, guideColor })` -> `{ group, update(expandFactor) }`
- **Optional headless Blender exporter (`$S/blender_export.py`):** Same API as `/video-explainer` to pack sculpted/fractured meshes into `$P/media/studio_assets.js`.

## Chaptered browser review shortcuts

- `Space`: play or pause
- `,` / `.` (hold `Shift` for 1s): step frame
- `[` / `]`: previous or next scene
- `Shift+[` / `Shift+]`: previous or next chapter
- `J` / `K` / `L`: shuttle playback
- `N`: focus new comment input

## `style.json` lookup order

`--style` -> `<project>/style.json` -> `Style:` in `script.md` -> `~/.config/video-explainer-plus/style.json` -> `~/.config/video-explainer/style.json` -> `styles/default.json`.
