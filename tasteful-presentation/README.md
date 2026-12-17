# Tasteful Presentation Skill

An opinionated, **topic-agnostic** Agent Skill for building **editorial, native-4K, self-contained interactive HTML presentations** — for any subject, any slide count, and any audience.

Created by [Shu Zhang](https://github.com/shuzhang1989) as part of [`shuzhang1989/skills`](https://github.com/shuzhang1989/skills).

---

## Philosophy: Taste, Not Rigid Templates

This skill **never** forces a canned outline, fixed slide count, or hardcoded tab layout. **You own the topic, narrative arc, and structure.** This skill encodes the *editorial discipline*, *visual taste*, *progressive pacing*, and *4K engineering craft* that make complex ideas effortless to follow.

| Principle | What It Enforces |
| :--- | :--- |
| **Thesis Headlines, Never Lists** | Every slide title synthesizes one coherent 4–6 word thesis (`<em>` italic accent) — never enumerating the cards or tabs below. |
| **Plain Language First** | Write so intelligent listeners outside your domain grasp every slide in two seconds — zero insider jargon or corporate filler. |
| **Balanced Density & 30% Copy Cut** | Neither walls of prose nor giant empty voids; crisp bold lead-ins, visual height parity across sibling cards, zero orphan line wraps. |
| **Diagram First, Text Second** | Custom inline `<svg>` diagrams and purposeful interactive primitives over decorative fluff or misleading charts. |
| **Step-0 Progressive Spotlight** | Every progressive slide — with **any `K` cards or `K` tabs** — lands calmly at `0/K` and steps `0 → 1 → … → K` at the speaker's exact pace. |
| **Warm Editorial Paper × Ink** | Alabaster canvas (`#FAF8F3`), crisp cards, deep charcoal heroes, and 4 disciplined semantic accents (Coral, Cobalt, Teal, Amber) in Light + Dark mode (`T`). |
| **True Native 4K Vector HTML** | Single offline `file://` HTML file using a dynamic `--u` CSS scale unit (zero `transform: scale()` bitmap blur), edge-to-edge 4K Fullscreen (`F`), and 4K vector PDF export. |
| **Mandatory Headless Chrome QA** | Automated verifier (`scripts/verify_deck.py`) checking console errors, `dx/dy == 0`, native `3840×2160` rendering, Step-0 defaults, SVG text bounds, and optional confidentiality scans. |

---

## Directory Structure

```text
tasteful-presentation/
├── SKILL.md                        # Core Agent Skill (taste philosophy, visual grammar & adaptive workflow)
├── agents/
│   └── openai.yaml                 # Agent UI manifest
├── references/
│   ├── design-system.md            # Warm Editorial palette (Light+Dark), typography, native 4K --u math & composable primitives
│   ├── narrative-taste.md          # Topic-agnostic editorial craft: thesis headlines, 30% copy cut, tone, confidentiality & audits
│   └── interactive-patterns.md     # Data-driven Step-0 spotlight, N-tab reveals, purposeful demos, Notes & optional Vault
├── assets/
│   └── deck-starter-template.html  # Topic-agnostic native-4K engine (auto-discovers any M slides, any K cards, any K tabs)
└── scripts/
    └── verify_deck.py              # Headless Chrome/Playwright QA verifier
```

---

## Installation

Copy or symlink `tasteful-presentation/` from [`shuzhang1989/skills`](https://github.com/shuzhang1989/skills) into your agent's skills directory:

- **Antigravity**: `~/.gemini/skills/tasteful-presentation` or `.agents/skills/tasteful-presentation`
- **Claude Code**: `~/.claude/skills/tasteful-presentation`
- **Codex**: `~/.codex/skills/tasteful-presentation`

---

## Quick Verification

Open `assets/deck-starter-template.html` directly in any browser (`file://`, zero build step), or run the automated Chrome QA verifier:

```bash
pip install playwright
python3 scripts/verify_deck.py assets/deck-starter-template.html \
  --out-dir /tmp/deck_qa \
  --ban "OptionalConfidentialTerm1,OptionalTerm2"
```

### Built-In Keyboard Controls
- `←` / `→` or `PageUp` / `PageDown`: Step focus points/tabs (`0 → 1 → … → K`) and navigate slides
- `Space`: Step forward (or trigger active demo)
- `A`: Show All / reset to Step `0` on current slide
- `S`: Toggle Progressive Focus mode globally
- `1–9`, `0`: Direct slide jump
- `N`: Toggle Speaker Notes & live timer
- `Q`: Toggle optional Q&A Reference Vault
- `T`: Toggle Light / Dark editorial theme
- `F`: Edge-to-edge native 4K Fullscreen (`Esc` exits)

---

## License

MIT © 2026 [Shu Zhang](https://github.com/shuzhang1989)
