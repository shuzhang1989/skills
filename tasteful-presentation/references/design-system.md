# Design System — Warm Editorial Paper × Ink (Native 4K Vector)

This visual system pairs **editorial print calm** with **sharp engineering diagrams** rendered natively at any screen resolution up to **4K UHD (`3840×2160`)**. It is strictly topic-agnostic and adapts cleanly to any number of slides, columns, or tabs.

---

## 1. Color Palette (Light + Dark Editorial Modes)

Ground every deck in a warm paper-and-ink neutral palette paired with **at most 4 disciplined semantic accents**. Never use harsh pure-black-with-neon-rainbow gradients or arbitrary ad-hoc colors.

### Neutral Surfaces & Ink

| Token | Light Mode (Default) | Dark Mode (`[data-theme="dark"]`) | Role |
| :--- | :--- | :--- | :--- |
| `--backdrop` | `#EAE5DC` | `#0A0B0D` | Outer viewport surround behind the 16:9 stage |
| `--bg` | `#FAF8F3` | `#131519` | Primary slide canvas (warm alabaster / deep slate) |
| `--bg-subtle` | `#F1EDE4` | `#1A1D23` | Segmented tab tracks, quiet pills |
| `--surface` | `#FFFFFF` | `#1D2027` | Elevated content cards |
| `--surface-tint` | `#F5F1E9` | `#242831` | Diagram wells, inset callouts, secondary blocks |
| `--ink-surface` | `#17181B` | `#0D0F13` | High-contrast dark hero cards, chat/terminal mocks, summary banners |
| `--ink` | `#141413` | `#F5F2EB` | Primary headlines and bold lead-ins |
| `--ink-secondary` | `#43413C` | `#C2BEB4` | Body text and bullets |
| `--ink-muted` | `#706C63` | `#8A867D` | Captions, metadata, timestamps |
| `--border` | `rgba(20, 20, 19, 0.11)` | `rgba(244, 240, 232, 0.11)` | Hairline borders |
| `--border-strong` | `rgba(20, 20, 19, 0.22)` | `rgba(244, 240, 232, 0.24)` | Active controls & diagram strokes |

### 4 Semantic Accents (Assign Consistent Meaning Per Deck)

| Accent | Light Hex | Dark Hex | Typical Semantic Role |
| :--- | :--- | :--- | :--- |
| **Coral** (`--coral`) | `#D45531` | `#F27550` | Primary thesis italic emphasis, urgency, alerts, problem/pivot highlight |
| **Cobalt** (`--cobalt`) | `#2351D1` | `#6490FF` | Systems, data/infrastructure, offline/analytical layers |
| **Teal** (`--teal`) | `#0C785C` | `#2DC098` | Verified outcomes, production paths, safety walls, clean flow |
| **Amber** (`--amber`) | `#B2660A` | `#EAA640` | Human gates, guardrails, external feedback, key warnings |

Each accent includes translucent `-soft` fills (`~10–15%`) and `-border` strokes (`~28–38%`) for crisp contrast without visual heaviness.

---

## 2. Unified Typography Hierarchy (Zero Cross-Slide Drift)

Use zero external font downloads — rely on refined native OS stacks so offline `file://` rendering is instantaneous and identical across laptops:

```css
--font-serif: "Iowan Old Style", "Palatino Linotype", "Book Antiqua", Georgia, Cambria, serif;
--font-sans:  -apple-system, BlinkMacSystemFont, "SF Pro Display", "Inter", "Segoe UI", Roboto, sans-serif;
--font-mono:  "SF Mono", "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
```

| Role | Family | Size (`* var(--u)`) | Weight / Treatment |
| :--- | :--- | :--- | :--- |
| Eyebrow / Section Kicker | Mono | `11.5u` | `700`, uppercase, `0.09em` tracking, `--coral` |
| Slide Headline (`h1`) | Serif | `38u` | `500`, `-0.025em` tracking; pivotal phrase in `<em>` italic `--coral` |
| Slide Subtitle | Sans | `16u` | `400`, `--ink-secondary`, `1.36` line-height |
| Card Kicker | Mono | `10.5–11.5u` | `700–800`, uppercase, accent color |
| Card Heading (`h2`) | Serif | `24–29u` | `500`, `-0.02em` tracking |
| Sub-panel Heading (`h3`) | Serif | `20–23u` | `500` |
| Body / Bullets | Sans | `14.5–15.6u` | `400` copy + `700` `<strong>` lead-ins, `1.42` line-height |
| SVG Labels | Sans / Mono | `8.5–13px` in viewBox | `700–800` node titles, `400–600` sub-labels |

**Rule of Consistency**: Every slide shares this exact typographic scale. Never randomly swap font families or shrink one slide's headers to cram extra text in — cut words instead.

---

## 3. Native 4K UHD (`3840×2160`) Vector Scaling (`--u` Unit)

**Never** build a fixed `1280×720` box and scale it with `transform: scale(...)`: browsers rasterize transformed containers into a low-res GPU texture and upscale it, making text and SVGs fuzzy on 4K/Retina screens.

Instead, drive the entire 16:9 stage from a single dynamic CSS custom property `--u`:

```javascript
function fitStage() {
  const r = stageOuter.getBoundingClientRect();
  const isFs = deck.classList.contains('is-fullscreen');
  const padX = isFs ? 0 : Math.max(20, Math.min(48, r.width * 0.025));
  const padY = isFs ? 0 : Math.max(14, Math.min(36, r.height * 0.024));
  const u = Math.min(Math.max(320, r.width - padX) / 1280, Math.max(180, r.height - padY) / 720);
  stageScaler.style.setProperty('--u', `${u.toFixed(6)}px`);
}
```

- Express every stage dimension, font size, radius, gap, and shadow as `calc(N * var(--u))`.
- On a `3840×2160` fullscreen monitor, `--u = 3.000000px` → the stage renders natively at `3840 × 2160` pixels with `transform: none`!
- Set `svg { shape-rendering: geometricPrecision; text-rendering: geometricPrecision; }`.
- Always end CSS keyframe entry animations on `to { opacity: 1; transform: none; }`.
- Call `fitStage()` **synchronously** (plus `requestAnimationFrame(fitStage)`) on fullscreen toggle so 4K fullscreen expands with zero frame lag.
- Include `@media (min-width: 2200px)` for crisp 4K windowed chrome and `@media print` (`@page { size: 3840px 2160px; margin: 0; }`, `--u: 3px !important`) for razor-sharp 4K vector PDF export.

---

## 4. Composable Layout Primitives (Mix Freely for Any Content)

Rather than locking into fixed slide slots, compose each slide from clean 16:9 building blocks (`1280u × 720u`, padding `28u 36u 24u`, gap `16u`):

- **Dark Hero + Bottom Signpost Row**: High-contrast `.ink-surface` stage (left narrative + right bespoke vector diagram) paired with `N` clickable overview cards below.
- **Dark Anchor Banner + `N`-Column Visual Cards**: Compact dark thesis/contrast strip on top + `2`, `3`, or `4` equal cards below, each with a `4u` accent top rule, inset SVG diagram well (`.viz-well`), and 2–3 crisp bullets.
- **Full-Bleed Interactive Diagram Stage**: One generous white frame holding a large `<svg>` diagram + slim interactive caption bar below (great for architectures, pipelines, or conceptual maps).
- **`N`-Column Symmetric Comparison**: `2` or `3` balanced cards comparing problems, approaches, or tradeoffs — each pairing a compact SVG with crisp bullets.
- **`N`-Tab Progressive Stage (Optional Synced Summary Strip)**: Segmented control (`2, 3, … N` tabs) driving swappable panels (diagram + explanation, live simulation, or before/after comparison), optionally paired with a top clickable `N`-card overview strip.
- **Compact Metric Strip + Asymmetric Split**: Top `N`-card directional/metric strip (`flex-shrink: 0`) + bottom 2-column dark/light split (e.g., key lessons vs. concrete deliverables) so nothing stretches into empty vertical space.
- **Closing Hero + Vector Showcase / Reference Dock**: Dark closing banner with quick-jump pills (`↩`) back to key slides + optional clean showcase visual + optional slim clickable Reference Vault dock.

---

## 5. Anti-Slop Rules

- **No** neon/purple cyber gradients, drop-shadow bloat, or floating glassmorphism blobs.
- **No** emoji-decorated bullet lists (use disciplined accent bullet dots and rare semantic glyphs like `✓`, `✕`, `→`, `▶`).
- **No** decorative filler badges or ungrounded charts/gauges.
- **No** cramped SVG labels — leave ≥ `10px` horizontal viewBox padding on both sides of every `<text>` inside a `<rect>`.
- **No** low-res raster screenshots pasted onto a 4K vector slide unless showing actual photography; reconstruct UI mockups cleanly in HTML/SVG.
