---
name: tasteful-presentation
description: Build editorial, native-4K, self-contained interactive HTML presentations for any topic, length, or audience. Encodes pure presentation taste, visual design philosophy, and interaction craft — thesis-driven headlines, plain-language clarity, balanced density, diagram-first visuals, data-driven Step-0 progressive focus for any number of points or tabs, Warm Editorial Paper × Ink styling, true native 4K vector HTML, and mandatory headless Chrome QA — without ever prescribing a rigid topic or fixed slide outline.
---

# Tasteful Presentation Skill

A topic-agnostic design and editorial skill for crafting **calm, authoritative, native-4K interactive HTML presentations** — whether the user is building a 5-slide product pitch, a 12-slide engineering deep dive, a research lecture, a design critique, or a technical interview walkthrough.

**The user owns the topic, narrative flow, slide count, and tab count. This skill encodes the *taste*, *visual grammar*, *editorial discipline*, and *rendering craft*.**

---

## Core Philosophy & Taste Principles

Apply these principles to **any** topic and **any** deck structure:

1. **Thesis Headlines — Never Enumerate What's Below**
   - Every slide title states **one coherent takeaway** (typically 4–6 words, with italic accent emphasis `<em>` on the pivotal phrase).
   - **Never** title a slide `"X, Y & Z"` when the cards or tabs directly below already read X, Y, and Z. Synthesize the unifying idea in the headline and let the layout unpack the parts.
2. **Plain Language Over Insider Jargon**
   - Write so a sharp listener *outside* the speaker's immediate sub-domain grasps every slide in two seconds.
   - Strip opaque acronyms, arbitrary internal thresholds, corporate buzzwords, and insider shorthand. If a label needs a footnote to decode, rewrite it in plain language.
3. **Balanced Density & The 30% Copy Cut**
   - Reject both extremes: walls of prose **and** hollow slides drowning in dead whitespace.
   - After drafting, ruthlessly **cut ~30% of word count**: prefer crisp bold lead-ins (`<strong>Lead-in:</strong> concrete point`), tight scannable bullets (typically ≤ 10–14 words), and matching line-height symmetry across sibling cards (zero awkward single-word orphan wraps).
4. **Diagram First, Text Second**
   - Whenever a concept involves flow, hierarchy, tradeoffs, scale, or before → after change (`✕ Old Pattern` → `New Approach`), express it through a **custom inline `<svg>` diagram** or a clean visual primitive — not paragraphs.
   - Remove decorative filler, meaningless gauges, or misleading charts that add ink without adding understanding.
5. **Progressive Audience Focus (Step-0 Default Spotlight)**
   - Dense multi-point slides don't need to be shattered into 30 shallow slides — **if** the speaker controls visual focus.
   - On any slide with `K` sequential cards or `K` tabs (whether `K = 2, 3, 4, … N`), start at **Step `0/K`** (structure visible as a calm dimmed silhouette, nothing highlighted yet). Advance `0 → 1 → … → K → next slide` via `→` / `Space`, reverse via `←`, jump directly on click, reveal all with `A`, or toggle Focus mode with `S`.
6. **Purposeful Interactivity, Never Gimmicks**
   - Use interactive states (toggleable layers, step-through simulations, scrubbers, clickable probes, expandable reference drawers) **only** when motion or state transitions genuinely clarify a dynamic mechanism. Static concepts stay calm and static.
7. **Zero Redundancy & End-to-End Consistency**
   - Every slide earns a distinct, non-overlapping role in the user's narrative.
   - Navigation labels, cover/overview signposts, section eyebrows, diagram labels, speaker notes, and optional backup reference cards must stay 100% consistent after every edit.
8. **Confidentiality & Honesty Hygiene (When Audience Requires It)**
   - For external or public talks, strip proprietary raw metrics, confidential partner/customer names, internal codenames, unreleased plans, and raw internal screenshots — replacing them with honest directional evidence and clean native vector reconstructions.
9. **True Native 4K Vector HTML (Offline & Dependency-Free)**
   - Deliver **one self-contained `.html` file** that runs directly via `file://` with zero external CDNs, zero webfont requests, and zero broken cross-origin embeds.
   - **Never** upscale a fixed `1280×720` canvas with CSS `transform: scale()` (which blurs text and SVGs on 4K/Retina displays). Scale all dimensions, fonts, strokes, and spacing natively via a dynamic `--u` CSS pixel unit so `3840×2160` renders razor-sharp vector outlines (`transform: none`).

---

## Bundled Resources

Load these references as needed while crafting a deck:

- **`references/design-system.md`** — Warm Editorial Paper × Ink visual language (Light + Dark mode), unified typography hierarchy, native 4K `--u` vector math, composable N-column / N-tab layout primitives, and Anti-Slop checklist.
- **`references/narrative-taste.md`** — Topic-agnostic editorial craft: thesis-headline rewrites, plain-language filtering, 30% copy-cut discipline, constructive tone, optional confidentiality checklist, and cross-slide consistency audit.
- **`references/interactive-patterns.md`** — Data-driven Step-0 progressive spotlight engine (auto-adapting to any `M` slides, any `K` cards, and any `K` tabs), purposeful interactive primitives, optional Presenter Notes drawer + timer, optional Q&A Reference Vault, edge-to-edge 4K Fullscreen, and 4K vector PDF export.
- **`assets/deck-starter-template.html`** — Minimal, completely topic-agnostic native-4K interactive HTML engine starter showcasing composable layouts (`Hero`, `N-Card Spotlight`, `N-Tab Stage`, `Closing + Optional Vault`).
- **`scripts/verify_deck.py`** — Automated headless Chrome/Playwright QA gate verifying zero console errors, zero overflow (`dx == 0, dy == 0`), native 4K vector fullscreen (`3840×2160`, `transform: none`), Step-0 spotlight behavior, SVG text bounds (`getBBox()`), and optional banned-term scanning.

---

## Adaptive Authoring Workflow

Never force a canned slide count, fixed tab count, or rigid outline. Let the **user's material and goals** dictate structure; let this skill dictate **craft**.

### 1. Align on the User's Material & Constraints
- Capture the user's **topic, audience, time budget, desired arc** (or propose a clean custom outline tailored to their content — whether 4 slides or 20), and any **confidentiality rules**.
- If the user has a video clip, link cleanly (`target="_blank"`) rather than embedding fragile cross-origin iframes that fail on `file://`.

### 2. Compose Layouts to Fit Each Slide's Job
- Read `references/design-system.md` and start from `assets/deck-starter-template.html`.
- Pick the cleanest composable primitive per slide — single dark hero, 2-column contrast, `N`-column visual cards, full-bleed diagram, `N`-tab deep dive (`N` chosen strictly by content!), split visual + bullets, or closing + optional backup reference dock.
- Keep typography **100% uniform** across every slide.

### 3. Design Visuals First, Then Apply the 30% Copy Cut
- Author bespoke inline `<svg viewBox="...">` visuals with generous internal horizontal padding (`≥ 10px` in viewBox units on both sides of every text label).
- Use the 4 semantic accents purposefully (Coral, Cobalt, Teal, Amber) — never decorative rainbow styling.
- Cut ~30% of copy, verify parallel bullet height parity, and remove any card/label that repeats another slide or adds clutter.

### 4. Wire Progressive Focus & Presenter Chrome
- Follow `references/interactive-patterns.md`: mark sequential focus groups with `data-spot="1..K"` and any multi-tab slide with `data-tab-group` so Step-0 progressive reveal works automatically for any slide count and any tab count `K`.
- Add concise Speaker Notes (`N`) if helpful for live delivery, and an optional clickable Reference Vault (`Q`) for deep backup details that shouldn't crowd main slides.

### 5. Consistency Audit & Mandatory Headless Chrome QA
1. Audit every slide, nav pill, diagram label, note, and modal for internal consistency and (if external) confidentiality.
2. Run headless Chrome verification across desktop and native 4K:

```bash
python3 scripts/verify_deck.py path/to/deck.html \
  --out-dir /tmp/deck_qa \
  --ban "OptionalConfidentialTerm1,OptionalTerm2"
```

3. Confirm **all gates pass** (`0` console/JS errors, `dx == 0 && dy == 0` on every slide & every tab, `3840×2160` native `transform: none`, `step0_ok == true`, `0` SVG overflows, `0` banned hits) and **visually inspect rendered PNG screenshots** of every new or edited slide before presenting the deck.

### 6. Iterate Like a Ruthless Editor
Treat user taste critiques ("too sparse", "title just lists tabs", "too wordy", "this card duplicates the next slide", "make this clearer for outsiders") as **structural improvements**, keeping every slide, nav label, and note synchronized and Chrome-verified on every pass.
