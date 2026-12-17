# Data-Driven Interactive Patterns & Presenter Chrome

Interactivity exists to **control audience attention at the speaker's exact rhythm** and **make dynamic mechanisms tangible**. Every pattern below is **fully data-driven** — zero hardcoded slide indices, zero fixed tab counts (`2, 3, … N`), and zero fixed card counts.

---

## 1. Universal Step-0 Progressive Spotlight (`data-spot="1..K"`)

Instead of dumping a multi-point slide all at once (causing the audience to read ahead) or exploding a tight talk into 30 shallow slides, spotlight points sequentially:

- **Default entry (`0/K`)**: Landing on any progressive slide shows all `K` cards/sections gently dimmed (`opacity: 0.18; filter: blur(1.2u);`). The listener absorbs the slide's thesis title and spatial layout first.
- **Stepping**:
  - `→` / `PageDown` / `Space`: advances `0 → 1 → 2 → … → K → next slide`.
  - `←` / `PageUp`: steps back `K → … → 1 → 0 → previous slide` (with previous slide revealed on backward entry).
  - Clicking any dimmed card or tab jumps straight to that point.
  - `A`: toggles **Show All** vs. Step `0` on the current slide.
  - `S`: toggles Focus mode globally (`deck.classList.toggle('spot-off')`).

### Critical Implementation Rule (Avoid Falsy-`0` Bug)
Because Step `0` is falsy in JavaScript, **never** write `spotState[n] || 1`. Always check explicitly:

```javascript
const st = spotState[n] !== undefined ? spotState[n] : min;
```

### Container-Level Spotlight
When a row of cards (e.g., a 4-KPI strip) should light up together as one step (`data-spot="1"`), suppress the outer wrapper's box-shadow on `.spot-current` and elevate the child `.card` elements directly so no awkward outer frame appears.

---

## 2. Auto-Discovered `N`-Tab Progressive Reveal (`data-tab-group`)

Never hardcode a fixed tab count (like "always 3 tabs") or hardcode slide numbers in JS. Drive tabbed slides purely from semantic HTML attributes:

```html
<section class="slide" data-slide="3" data-tab-group="my-topic">
  <div class="seg-control">
    <button class="seg-btn" data-tab="overview">1 · Overview</button>
    <button class="seg-btn" data-tab="details">2 · Details</button>
    <!-- Add as many tabs (2, 3, 4, ... N) as the content warrants -->
  </div>

  <!-- Optional clickable summary strip synced with the tabs -->
  <div class="tab-strip">
    <button class="tab-card" data-tab="overview" data-spot="1">…</button>
    <button class="tab-card" data-tab="details"  data-spot="2">…</button>
  </div>

  <div class="tab-panel" data-tab-panel="overview">…</div>
  <div class="tab-panel" data-tab-panel="details">…</div>
</section>
```

At runtime, the engine inspects each slide's `.seg-control [data-tab]` list (`K` tabs of any length):
- **Step `0/K`**: All tab buttons receive `.tab-upcoming`, any synced `.tab-card` buttons clear `.active`, and the first `[data-tab-panel]` renders as a dimmed `.panel-upcoming` silhouette (`opacity: 0.16; filter: blur(1.2u); pointer-events: none;`).
- **Step `1..K`**: Activates tab `i`, highlights matching `[data-tab="val"]` controls and `[data-tab-panel="val"]`, and fires an optional custom hook (`onTabActivate(slide, val)`) for canvas/SVG animations.

---

## 3. Purposeful Interactive Primitives (Use Only When Motion Teaches)

Reach for lightweight, deterministic interactive widgets **only** when static art leaves a mechanism unclear:

- **Layer Toggle / Flow Particles**: Toggle subsystems on a complex architecture SVG (`requestAnimationFrame` particles moving along `<path>` curves via `getPointAtLength()`, paused automatically when leaving the slide) + clickable nodes updating a bottom caption bar.
- **Time / State Scrubber**: Play button + range slider + discrete state pills to show how a system evolves across stages or time cutoffs.
- **Interactive Probe / Toggle Matrix**: Clickable scenario buttons revealing concrete inputs, boundary enforcement, and outputs inside one compact stage.
- **Stepped Pipeline Simulation**: One-click `▶` timed animation highlighting how items pass, fail, or recover through a multi-stage workflow.

---

## 4. Optional Presenter Chrome (All Keyboard-Accessible)

Keep chrome slim and unobtrusive; hide it completely in edge-to-edge 4K Fullscreen (`F`):

- **Top Navigation Bar**: Brand title, auto-generated or semantic slide pills (`1..M`), and compact utility toggles (`Focus [S]`, optional `Vault [Q]`, optional `Notes [N]`, `Theme [T]`, `Full [F]`).
- **Speaker Notes Drawer (`N`)**: Optional slide-over drawer reading `data-notes` or a `NOTES` map, paired with a configurable live pacing timer (`Start / Pause / Reset`).
- **Backup Reference Vault (`Q`)**: Optional modal holding arbitrary deep-dive reference cards (`VAULT` keys — 2, 4, or any `K` entries) so dense Q&A details stay one click away without cluttering the main slides.
- **Keyboard Map**:
  - `←/→` or `PageUp/PageDown`: Step focus/tabs & navigate slides
  - `Space`: Advance step (or trigger an active demo via `data-space-trigger`)
  - `A`: Show All / Reset to Step `0`
  - `S`: Toggle Focus Mode globally
  - `1–9`, `0`: Direct slide jump
  - `N` Notes · `Q` Vault · `T` Light/Dark · `F` 4K Fullscreen · `Esc` Close / Exit
