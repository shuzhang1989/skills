# Narrative & Editorial Taste Principles

Visual craft only amplifies a clear argument. Apply these **topic-agnostic** editorial principles to *any* presentation — regardless of subject matter, slide count, or audience.

---

## 1. Let Structure Follow the Argument (Never a Canned Template)

Do **not** force every talk into a fixed number of slides or a rigid outline. Instead, shape the arc around the listener's mental model:

- **Context before complexity**: Before diving into intricate details, spend 30–60 seconds anchoring *why this matters*, *what constraint makes it hard*, and *what role/perspective the speaker brings*.
- **Earn the conclusion**: Present concrete evidence, tradeoffs, or mechanisms *before* claiming victory — outcomes land far harder once the audience appreciates the difficulty.
- **One job per slide**: Every slide should answer one clear question. If two consecutive slides repeat the same point, merge them or elevate one to a distinct layer (e.g., *Structural Foundation* vs. *Day-to-Day Execution*).
- **Pacing buffer**: For timed talks, design core delivery for ~75–80% of the allotted slot so live questions never force you to sprint through your closing slides.

---

## 2. Title Craft — Synthesize a Thesis, Never List the Layout

A slide title is the single sentence you want the audience to remember if they forget every bullet.

| Anti-Pattern (Enumerating Below) | Tasteful Alternative (Coherent Thesis) |
| :--- | :--- |
| *"Section A, Section B & Section C"* | Name the **shared outcome or tension** those 3 items solve. |
| *"Team Setup, Tooling & Process"* | *"Rebuilding the Foundation for Speed"* |
| *"Feature 1, Feature 2 & Feature 3"* | *"Scaling Throughput Without Losing Quality"* |
| *"Results & Next Steps"* | *"Three-Month Step-Change & Open Tradeoffs"* |

- Keep titles to **4–7 words** on a single line.
- Italicize (`<em>`) the **1–3 pivotal words** in the primary accent color (`--coral`) to create instant visual hierarchy.
- Use the subtitle (≤ 1 crisp line) to bridge the headline to the visual below — never repeat the title verbatim.

---

## 3. Plain Language for Smart Outsiders

Always optimize for **fast comprehension by intelligent people outside your immediate specialty**:

- **Ban unexplained jargon**: Replace internal acronyms, team shorthand, cryptic thresholds, and clever-sounding buzzword pairs with direct plain-English mechanisms.
- **Prefer concrete nouns and verbs**: Describe *what actually happens* instead of abstract corporate abstractions (*"aligning stakeholders across verticals"* → *"two teams working behind one clean interface"*).
- **Read diagram labels aloud**: Short labels can accidentally invert meaning (e.g., `"System + Errors"` reads as if the system *has* errors rather than *blocks* them — write `"System · Error-Free"` or `"Blocks Errors"`).

---

## 4. Visual Density & The 30% Copy-Cut Rule

Slides fail when they are **either** cramped documents **or** hollow billboards with 60% empty space.

1. **Draft for accuracy first**, ensuring no critical nuance is omitted.
2. **Cut ~30% of words globally**:
   - Bullets: aim for **8–14 words** each, **2–3 bullets per card** (max 4 in rare synthesis cards).
   - Format bullets consistently: **`<strong>Crisp Lead-in:</strong> concrete payoff`**.
3. **Visual rhythm & symmetry**:
   - In multi-column layouts (`2`, `3`, or `N` sibling cards), tune copy length so parallel cards end at balanced heights — eliminate single-word orphan wraps on the last line of one card when siblings sit cleanly on 2 lines.
4. **Move deep backup material off the main stage**:
   - Details that only come up if someone asks belong in **Speaker Notes** or an optional **Q&A Reference Vault**, never crammed into 9pt slide footnotes.

---

## 5. Constructive, Grounded Tone

- Frame architectural or organizational pivots around **constraints, incentives, and evidence** — never by blaming or dismissing previous teams or approaches.
- Acknowledge real tradeoffs openly (what you gave up to get speed, where an approach breaks, what stays manual). Honesty builds immediate credibility with senior technical audiences.

---

## 6. Confidentiality & Desensitization Hygiene (When External)

When presenting externally (interviews, conferences, partner briefings, public talks), audit every visible element **and** underlying HTML/JS/CSS source:

- [ ] **No raw proprietary metrics**: Use honest relative or order-of-magnitude phrasing (`~2× on the same baseline`, `Multi-M scale`, `Order-of-magnitude faster`, `Step-Change ↑`) unless exact public numbers are explicitly cleared.
- [ ] **No internal codenames, IDs, or private tooling**: Strip internal project names, ticket/PR numbers, internal CLI/cluster names, and private group aliases.
- [ ] **No unnamed-permission vendor or customer details**: Generalize to clear domain descriptors (`enterprise SaaS stacks`, `external domain experts`, `internal pilot teams`).
- [ ] **No unreleased plans**: Keep forward-looking statements conceptual unless explicitly approved for external sharing.
- [ ] **No raw internal screenshots**: Reconstruct UI previews cleanly as desensitized native HTML/SVG vectors.

---

## 7. End-to-End Consistency Protocol

After *any* structural revision (reordering slides, renaming a section, adding/removing tabs, refining a concept), run a top-to-bottom check:

1. **Signposts match reality**: Cover agenda/overview cards, navigation bar pills, and closing quick-jump buttons match current slide titles and order.
2. **Numbering is unbroken**: Eyebrow indices (`01, 02, …` or `Part 01, 02, …`) never skip or duplicate numbers.
3. **Terminology is unified**: The same concept uses the exact same name on Slide 1, in diagrams, in summaries, in Speaker Notes, and in any Reference Vault.
4. **Zero stale leftovers**: Grep the source for retired titles, removed acronyms, dead CSS classes, or banned strings.
