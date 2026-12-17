"""Open the draft render for review on the chaptered browser review console (review_page.py).
Listen with --poll WORK and acknowledge applied batches with --ack WORK BATCH_ID.
usage: review.py PROJECT [VIDEO] [--chapter CID] [--no-open] [--port 8791] [--timeout 7200]"""
import argparse, glob, json, os, re, sys

from common import (compute_chapter_spans, die, parse_script, probe, project_paths,
                    resolve_chapter_mood, resolve_voice, strip_pause_markers, validate_scenes)
from review_page import handle_review_control, serve, words_between, write_page


def describe(vis):
    vt = vis["type"]
    if vt == "title":
        return f"title: {vis['headline']}"
    if vt == "card":
        return "card: " + " / ".join([vis["title"], *vis["rows"]])
    if vt == "flow":
        return "flow: " + " -> ".join(n["label"] for n in vis["nodes"])
    if vt == "compare":
        return f"compare: {vis['left']['heading']} vs {vis['right']['heading']}"
    if vt == "number":
        return f"number: {vis['value']} ({vis['label']})"
    if vt == "code":
        return f"code: {vis['title']}"
    if vt in ("image", "clip"):
        tail = f" ({vis['caption']})" if vis.get("caption") else ""
        return f"{vt}: {vis['src']}{tail}"
    if vt == "quote":
        snippet = vis["text"][:48] + ("..." if len(vis["text"]) > 48 else "")
        return f'quote: "{snippet}" ({vis["author"]})'
    return f"{vt}: {vis['src']}"


def _resolve_video(paths, slug, explicit_video=None, chapter_id=None):
    if explicit_video:
        return os.path.abspath(explicit_video)
    renders_dir = paths["renders"]
    if chapter_id:
        draft = os.path.join(renders_dir, f"{slug}-{chapter_id}-draft.mp4")
        if os.path.isfile(draft):
            return os.path.abspath(draft)
        cands = glob.glob(os.path.join(renders_dir, f"*-{chapter_id}-draft.mp4")) + glob.glob(
            os.path.join(renders_dir, f"*-{chapter_id}.mp4")
        )
        if cands:
            return os.path.abspath(max(cands, key=os.path.getmtime))
        sys.exit(f"No render found for chapter '{chapter_id}'. Run render.py --chapter {chapter_id} first.")

    renders = glob.glob(os.path.join(renders_dir, "*.mp4"))
    if not renders:
        sys.exit("No render to review. Run render.py --draft first.")
    ver_pat = re.compile(rf"^{re.escape(slug)}-v\d+\.mp4$")
    exact = [p for p in renders if ver_pat.match(os.path.basename(p))]
    if exact:
        return os.path.abspath(max(exact, key=os.path.getmtime))
    non_draft = [p for p in renders if not os.path.basename(p).endswith("-draft.mp4")]
    return os.path.abspath(max(non_draft or renders, key=os.path.getmtime))


def build_review_page(paths, video, page, chapter_id=None):
    script = parse_script(paths["script"])
    mode, _ = resolve_voice(script, paths["root"])
    dur = probe(paths["narration"])[2] if (mode != "none" and os.path.isfile(paths["narration"])) else None
    validated = validate_scenes(script, paths["root"], dur, check_files=False)
    compute_chapter_spans(script, validated)

    if os.path.isfile(paths["words"]):
        with open(paths["words"], encoding="utf-8") as fh:
            words = json.load(fh)
    else:
        words = []

    raw_chapters = script["chapters"]
    time_offset = 0.0
    if chapter_id:
        target = next((ch for ch in raw_chapters if ch["id"] == chapter_id), None)
        if target is None:
            known = ", ".join(ch["id"] for ch in raw_chapters)
            die(f"unknown chapter '{chapter_id}' (defined: {known})")
        time_offset = float(target["start"] or 0.0)
        ch_end = float(target["end"] or 0.0)
        raw_chapters = [target]
        validated = [sc for sc in validated if sc.get("chapter") == chapter_id]
        words = [
            {
                "text": w["text"],
                "start": max(0.0, round(float(w["start"]) - time_offset, 3)),
                "end": max(0.0, round(float(w["end"]) - time_offset, 3)),
            }
            for w in words
            if w.get("end", 0.0) > time_offset + 0.02 and w.get("start", 0.0) < ch_end - 0.02
        ]

    scenes = []
    for sc in validated:
        s0 = max(0.0, round(float(sc["start"]) - time_offset, 4))
        s1 = max(s0, round(float(sc["end"]) - time_offset, 4))
        spoken = words_between(words, s0, s1) if words else ""
        if not spoken:
            spoken = strip_pause_markers(script["narration"].get(sc["id"], ""))
        scenes.append({
            "id": sc["id"],
            "chapter": sc.get("chapter") or "c01",
            "shot": sc.get("shot") or "",
            "start": s0,
            "end": s1,
            "layout": sc["visual"]["type"],
            "visual": describe(sc["visual"]),
            "spoken": spoken,
        })

    by_ch = {}
    for sc in scenes:
        by_ch.setdefault(sc["chapter"], []).append(sc)

    chapters = []
    for ch in raw_chapters:
        ch_scenes = by_ch.get(ch["id"], [])
        c_start = max(0.0, round(float(ch["start"]) - time_offset, 4)) if ch.get("start") is not None else (
            ch_scenes[0]["start"] if ch_scenes else 0.0
        )
        c_end = max(c_start, round(float(ch["end"]) - time_offset, 4)) if ch.get("end") is not None else (
            ch_scenes[-1]["end"] if ch_scenes else c_start
        )
        chapters.append({
            "id": ch["id"],
            "title": ch["title"],
            "start": c_start,
            "end": c_end,
            "mood": resolve_chapter_mood(ch, script),
            "mode": ch.get("mode", script.get("mode", "motion")),
            "scene_ids": [sc["id"] for sc in ch_scenes] or list(ch.get("scene_ids", [])),
        })

    write_page(paths["root"], page, video, scenes, chapters=chapters, words=words)
    return scenes, chapters, words


def main():
    if handle_review_control():
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("video", nargs="?")
    ap.add_argument("--chapter", dest="chapter", help="Review a single chapter draft (e.g. c02)")
    ap.add_argument("--no-open", action="store_true")
    ap.add_argument("--port", type=int, default=8791)
    ap.add_argument("--timeout", type=int, default=7200)
    a = ap.parse_args()
    paths = project_paths(a.project)
    slug = os.path.basename(paths["root"])
    video = _resolve_video(paths, slug, a.video, a.chapter)
    page = os.path.join(paths["work"], "review", "index.html")
    scenes, chapters, words = build_review_page(paths, video, page, chapter_id=a.chapter)
    serve(
        paths["root"],
        page,
        os.path.join(paths["work"], "feedback.md"),
        scenes,
        video,
        a.port,
        not a.no_open,
        a.timeout,
        words=words,
        chapters=chapters,
    )


if __name__ == "__main__":
    main()
