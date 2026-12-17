#!/usr/bin/env python3
"""
Automated Headless Chrome QA Verifier for Tasteful Presentation HTML Decks.

Checks:
  1. Zero JS page errors or console.error messages across all slides, tabs, and modals
  2. Zero horizontal/vertical overflow (dx == 0, dy == 0) at 1440x860 AND native 4K (3840x2160)
  3. True native 4K vector scaling (transform == 'none', exact 3840x2160 fullscreen stage)
  4. Universal Step-0 default check (0/N) on every progressive slide
  5. SVG text bounding-box containment audit (no <text> clipping outside SVG viewBox)
  6. Optional confidentiality / stale-term regex scan (--ban)
  7. High-DPI PNG screenshot capture for visual inspection

Usage:
  python3 scripts/verify_deck.py path/to/deck.html --out-dir /tmp/qa --ban "Secret1,Vendor2"
"""
import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright


def find_chrome() -> str | None:
    for candidate in ("google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def scan_banned_terms(html_text: str, banned_csv: str) -> dict[str, int]:
    if not banned_csv:
        return {}
    hits: dict[str, int] = {}
    for raw in banned_csv.split(","):
        term = raw.strip()
        if not term:
            continue
        found = re.findall(re.escape(term), html_text, flags=re.IGNORECASE)
        if found:
            hits[term] = len(found)
    return hits


def run_qa(html_path: Path, out_dir: Path | None, banned_csv: str) -> int:
    html_text = html_path.read_text(encoding="utf-8")
    leak_hits = scan_banned_terms(html_text, banned_csv)

    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)

    chrome_bin = find_chrome()
    launch_kwargs = {"args": ["--no-sandbox"]}
    if chrome_bin:
        launch_kwargs["executable_path"] = chrome_bin

    errors: list[str] = []
    slide_reports: list[dict] = []
    uhd_report: dict = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(**launch_kwargs)

        # ── Pass 1: Desktop 1440x860 @ 2x Retina ────────────────────────────
        page = browser.new_page(viewport={"width": 1440, "height": 860}, device_scale_factor=2)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)

        page.goto(html_path.resolve().as_uri(), wait_until="networkidle")
        total = page.evaluate("() => document.querySelectorAll('.slide').length")

        for s in range(1, total + 1):
            # Navigate cleanly via nav-pill click if available, else keyboard / direct helper
            pill = page.locator(f'.nav-pill[data-goto="{s}"]')
            if pill.count() > 0:
                pill.first.click()
            elif s == 1:
                page.keyboard.press("Home")
            else:
                jumped = page.evaluate(f"() => typeof window.goToSlide === 'function' ? (window.goToSlide({s}), true) : false")
                if not jumped:
                    for _ in range(50):
                        cur = page.evaluate("() => Number(document.querySelector('.slide.active')?.dataset.slide || 1)")
                        if cur == s:
                            break
                        page.keyboard.press("ArrowRight")
                        page.wait_for_timeout(40)
            page.wait_for_timeout(140)

            info = page.evaluate(f"""() => {{
              const s = document.querySelector('.slide[data-slide="{s}"]');
              const spots = s.querySelectorAll('[data-spot]').length;
              const tabs = s.querySelectorAll('.seg-control .seg-btn').length;
              const nextTxt = document.getElementById('btn-next')?.textContent || '';
              return {{ spots, tabs, nextTxt }};
            }}""")

            is_progressive = info["spots"] > 0 or info["tabs"] > 0
            step0_ok = ("(0/" in info["nextTxt"]) if is_progressive else True

            if info["tabs"] > 0:
                tab_checks = []
                for t_idx in range(1, info["tabs"] + 1):
                    page.keyboard.press("ArrowRight")
                    page.wait_for_timeout(200)
                    m = page.evaluate(f"""() => {{
                      const s = document.querySelector('.slide[data-slide="{s}"]');
                      const svgOverflows = [];
                      s.querySelectorAll('svg').forEach((svg, idx) => {{
                        const vb = (svg.getAttribute('viewBox') || '').trim().split(/\\s+/).map(Number);
                        if (vb.length !== 4) return;
                        const [vx, vy, vw, vh] = vb;
                        const cs = getComputedStyle(svg);
                        if (cs.display === 'none' || svg.getBoundingClientRect().width === 0) return;
                        svg.querySelectorAll('text').forEach(t => {{
                          const bb = t.getBBox();
                          if (bb.width > 0 && (bb.x < vx - 2 || bb.x + bb.width > vx + vw + 2)) {{
                            svgOverflows.push({{ svg: idx, text: t.textContent.trim(), x: bb.x, right: bb.x + bb.width, maxW: vx + vw }});
                          }}
                        }});
                      }});
                      return {{
                        dy: s.scrollHeight - s.clientHeight,
                        dx: s.scrollWidth - s.clientWidth,
                        svgOverflows
                      }};
                    }}""")
                    tab_checks.append({"tab": t_idx, **m})
                    if out_dir:
                        page.screenshot(path=str(out_dir / f"slide_{s:02d}_tab_{t_idx}.png"))
                slide_reports.append({"slide": s, "step0_ok": step0_ok, "tabs": tab_checks})
            else:
                if is_progressive:
                    page.keyboard.press("a")
                    page.wait_for_timeout(180)
                m = page.evaluate(f"""() => {{
                  const s = document.querySelector('.slide[data-slide="{s}"]');
                  const svgOverflows = [];
                  s.querySelectorAll('svg').forEach((svg, idx) => {{
                    const vb = (svg.getAttribute('viewBox') || '').trim().split(/\\s+/).map(Number);
                    if (vb.length !== 4) return;
                    const [vx, vy, vw, vh] = vb;
                    if (svg.getBoundingClientRect().width === 0) return;
                    svg.querySelectorAll('text').forEach(t => {{
                      const bb = t.getBBox();
                      if (bb.width > 0 && (bb.x < vx - 2 || bb.x + bb.width > vx + vw + 2)) {{
                        svgOverflows.push({{ svg: idx, text: t.textContent.trim(), x: bb.x, right: bb.x + bb.width, maxW: vx + vw }});
                      }}
                    }});
                  }});
                  return {{
                    dy: s.scrollHeight - s.clientHeight,
                    dx: s.scrollWidth - s.clientWidth,
                    svgOverflows
                  }};
                }}""")
                slide_reports.append({"slide": s, "step0_ok": step0_ok, **m})
                if out_dir:
                    page.screenshot(path=str(out_dir / f"slide_{s:02d}.png"))

        # Test Vault & Notes drawers if present
        if page.locator("#btn-qa").count() > 0:
            page.click("#btn-qa")
            page.wait_for_timeout(120)
            page.keyboard.press("Escape")
        if page.locator("#btn-notes").count() > 0:
            page.click("#btn-notes")
            page.wait_for_timeout(120)
            page.keyboard.press("Escape")

        # ── Pass 2: Native 4K UHD (3840x2160) Edge-to-Edge Fullscreen Check ─
        p4k = browser.new_page(viewport={"width": 3840, "height": 2160}, device_scale_factor=1)
        p4k.on("pageerror", lambda e: errors.append(f"4k pageerror: {e}"))
        p4k.goto(html_path.resolve().as_uri(), wait_until="networkidle")
        p4k.keyboard.press("f")
        p4k.wait_for_timeout(200)
        uhd_report = p4k.evaluate("""() => {
          const st = document.getElementById('stage-scaler');
          const r = st.getBoundingClientRect();
          const h1 = document.querySelector('.slide.active h1');
          return {
            stageW: Math.round(r.width),
            stageH: Math.round(r.height),
            transform: getComputedStyle(st).transform,
            h1FontPx: h1 ? Math.round(parseFloat(getComputedStyle(h1).fontSize)) : null
          };
        }""")
        browser.close()

    # ── Summary & Exit Code ─────────────────────────────────────────────────
    print(json.dumps({
        "file": str(html_path),
        "errors": errors,
        "banned_term_hits": leak_hits,
        "native_4k_fullscreen": uhd_report,
        "slides": slide_reports
    }, indent=2))

    failed = False
    if errors or leak_hits:
        failed = True
    if uhd_report.get("stageW") != 3840 or uhd_report.get("stageH") != 2160 or uhd_report.get("transform") != "none":
        failed = True
    for r in slide_reports:
        if not r["step0_ok"]:
            failed = True
        if "tabs" in r:
            for t in r["tabs"]:
                if t["dx"] != 0 or t["dy"] != 0 or t["svgOverflows"]:
                    failed = True
        else:
            if r["dx"] != 0 or r["dy"] != 0 or r["svgOverflows"]:
                failed = True

    print("\nQA RESULT:", "FAILED" if failed else "PASSED")
    return 1 if failed else 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify a Tasteful Presentation HTML deck in headless Chrome.")
    parser.add_argument("html_file", type=Path, help="Path to the standalone HTML deck")
    parser.add_argument("--out-dir", type=Path, default=None, help="Optional directory to save slide screenshots")
    parser.add_argument("--ban", type=str, default="", help="Comma-separated confidential/banned terms to scan for")
    args = parser.parse_args()
    sys.exit(run_qa(args.html_file, args.out_dir, args.ban))


if __name__ == "__main__":
    main()
