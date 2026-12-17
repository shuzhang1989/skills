"""Render script.md into chapter-cached, parallel-rendered explainer video with embedded chapter markers.
usage: render.py PROJECT [--style STYLE] [--draft] [--share] [--preview] [--at t1,t2,...]
                 [--chapter c01,c02] [--jobs N] [--no-cache]
--preview builds hf/ (skipping audio), snapshots keyframes into work/preview/<cid>/, and tiles contact sheets.
--chapter c02 builds/renders (or previews) only the named chapter(s).
--draft renders fast for review.
--share also writes a smaller 720p copy to renders/share/.
--jobs N controls parallel chapter render concurrency (default: min(4, max(1, cpu_count // 2))).
--no-cache forces re-rendering chapters even if content hash matches work/chapter_cache/."""
import argparse, glob, json, math, os, re, shutil, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor, as_completed

from build import build
from common import FPS, die, hf_cmd, hf_env, parse_script, probe_video_frames, project_paths, resolve_aspect, run


def hyperframes(*args, allow_fail=False, raise_err=False):
    p = subprocess.run(hf_cmd(*args), capture_output=True, text=True, env=hf_env())
    if p.returncode and not allow_fail:
        msg = f"hyperframes {args[0]} failed:\n{(p.stdout + p.stderr)[-1500:]}"
        if raise_err:
            raise RuntimeError(msg)
        die(msg)
    return p


def _default_jobs():
    return min(4, max(1, (os.cpu_count() or 2) // 2))


def next_version(renders, slug):
    os.makedirs(renders, exist_ok=True)
    taken = [int(m.group(1)) for f in os.listdir(renders) if (m := re.fullmatch(rf"{re.escape(slug)}-v(\d+)\.mp4", f))]
    return os.path.join(renders, f"{slug}-v{max(taken, default=0) + 1}.mp4")


def prune(out, final):
    """Keep the newest two drafts + saved final; a final render replaces every earlier version."""
    renders = os.path.dirname(out)
    m_out = re.fullmatch(r"(.+)-v\d+\.mp4", os.path.basename(out))
    if not m_out:
        return
    slug = m_out.group(1)
    versions = {int(m.group(1)): f for f in os.listdir(renders) if (m := re.fullmatch(rf"{re.escape(slug)}-v(\d+)\.mp4", f))}
    marker = os.path.join(renders, ".final")
    if final:
        keep = {os.path.basename(out)}
        open(marker, "w", encoding="utf-8").write(os.path.basename(out))
    else:
        saved = open(marker, encoding="utf-8").read().strip() if os.path.exists(marker) else ""
        drafts = [versions[n] for n in sorted(versions) if versions[n] != saved]
        keep = {saved, *drafts[-2:]}
    for name in versions.values():
        if name not in keep:
            for path in (os.path.join(renders, name), os.path.join(renders, "share", name)):
                if os.path.exists(path):
                    os.remove(path)


def prune_chapter_cache(cache_dir, active_paths=(), keep_per_chapter=2):
    """Keep the newest N cached MP4s per chapter id (never deleting files used in the current run)."""
    if not os.path.isdir(cache_dir):
        return
    active = {os.path.abspath(p) for p in active_paths}
    by_ch = {}
    for fn in os.listdir(cache_dir):
        m = re.fullmatch(r"([A-Za-z0-9_-]+)-(?:draft|looks)-[0-9a-f]{16}\.mp4", fn)
        if not m:
            continue
        full = os.path.abspath(os.path.join(cache_dir, fn))
        by_ch.setdefault(m.group(1), []).append(full)
    for cid, files in by_ch.items():
        files.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        keep = set(files[:keep_per_chapter]) | (set(files) & active)
        for p in files:
            if p not in keep and os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass


def encode_share_copy(src, dst, share_scale):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if sys.platform == "darwin":
        r = subprocess.run([
            "ffmpeg", "-v", "error", "-y", "-i", src, "-vf", f"scale={share_scale}",
            "-c:v", "h264_videotoolbox", "-b:v", "2200k", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", dst,
        ], capture_output=True, text=True)
        if r.returncode == 0:
            return
    run([
        "ffmpeg", "-v", "error", "-y", "-i", src, "-vf", f"scale={share_scale}",
        "-c:v", "libx264", "-crf", "26", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", dst,
    ])


def _tile_contact(pngs, out_jpg, tile_wh, cols=4):
    if not pngs:
        return
    os.makedirs(os.path.dirname(os.path.abspath(out_jpg)), exist_ok=True)
    if len(pngs) == 1:
        run(["ffmpeg", "-v", "error", "-y", "-i", pngs[0], "-vf", f"scale={tile_wh}", "-frames:v", "1", "-q:v", "3", out_jpg])
        return
    eff_cols = min(cols, len(pngs))
    rows = max(1, math.ceil(len(pngs) / eff_cols))
    cmd = ["ffmpeg", "-v", "error", "-y"]
    for p_img in pngs:
        cmd += ["-i", p_img]
    inputs_tag = "".join(f"[{idx}:v]scale={tile_wh}[s{idx}];" for idx in range(len(pngs)))
    concat_in = "".join(f"[s{idx}]" for idx in range(len(pngs)))
    vf = f"{inputs_tag}{concat_in}concat=n={len(pngs)}:v=1:a=0,tile={eff_cols}x{rows}"
    cmd += ["-filter_complex", vf, "-frames:v", "1", "-q:v", "3", out_jpg]
    run(cmd)


def _sample_even(items, cap):
    if len(items) <= cap:
        return list(items)
    if cap <= 1:
        return [items[0]]
    idxs = [round(i * (len(items) - 1) / (cap - 1)) for i in range(cap)]
    return [items[i] for i in idxs]


def _probe_safe(path):
    try:
        return probe_video_frames(path)
    except (SystemExit, Exception):
        return None


def _probe_timescale(path):
    try:
        r = subprocess.run([
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=time_base", "-of", "json", path,
        ], capture_output=True, text=True)
        if r.returncode == 0:
            streams = json.loads(r.stdout).get("streams", [])
            if streams:
                tb = streams[0].get("time_base", "")
                if "/" in tb:
                    return int(tb.split("/", 1)[1])
    except Exception:
        pass
    return None


def _is_valid_cached_chapter(cache_path, W, H, expected_frames):
    if not os.path.isfile(cache_path) or os.path.getsize(cache_path) < 1024:
        return False
    info = _probe_safe(cache_path)
    if not info:
        return False
    cw, ch_h, cfps, nb, _ = info
    return cw == W and ch_h == H and abs(cfps - FPS) < 0.1 and nb == expected_frames


def _normalize_frame_count(src_mp4, dst_mp4, expected_frames, actual_frames):
    """Trim or clone-pad +/- 1..2 frames cleanly while preserving video track timescale for -c:v copy concat."""
    tb = _probe_timescale(src_mp4)
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", src_mp4]
    if actual_frames < expected_frames:
        pad_s = (expected_frames - actual_frames + 1) / FPS
        cmd += ["-vf", f"tpad=stop_mode=clone:stop_duration={pad_s:.4f}"]
    cmd += [
        "-frames:v", str(expected_frames),
        "-r", str(FPS),
        "-an",
        "-c:v", "libx264", "-crf", "17", "-preset", "veryfast", "-pix_fmt", "yuv420p",
    ]
    if tb and tb > 0:
        cmd += ["-video_track_timescale", str(tb)]
    cmd += ["-movflags", "+faststart", dst_mp4]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"ffmpeg frame-count normalization failed:\n{(r.stderr or r.stdout)[-1000:]}")


def _render_and_cache_chapter(ch, quality, W, H, cache_dir, cache_path):
    """Render one chapter to temp MP4, verify/normalize exact n_frames, and atomically move into cache_path."""
    cid = ch["id"]
    expected_frames = ch["n_frames"]
    t0 = time.monotonic()
    fd, tmp_raw = tempfile.mkstemp(dir=cache_dir, prefix=f".tmp-{cid}-raw-", suffix=".mp4")
    os.close(fd)
    tmp_norm = None
    try:
        rendered = False
        if sys.platform == "darwin":
            p = hyperframes("render", ch["hf_dir"], "-o", tmp_raw, "--quality", quality, "--gpu", allow_fail=True)
            rendered = (p.returncode == 0 and os.path.isfile(tmp_raw) and os.path.getsize(tmp_raw) > 1024)
        if not rendered:
            hyperframes("render", ch["hf_dir"], "-o", tmp_raw, "--quality", quality, raise_err=True)

        info = _probe_safe(tmp_raw)
        if not info:
            raise RuntimeError(f"chapter {cid}: ffprobe could not read rendered video {tmp_raw}")
        cw, ch_h, cfps, nb, _ = info
        if cw != W or ch_h != H:
            raise RuntimeError(f"chapter {cid}: rendered size {cw}x{ch_h} != expected {W}x{H}")

        diff = nb - expected_frames
        if abs(diff) > 2:
            raise RuntimeError(
                f"chapter {cid}: rendered {nb} frames, expected {expected_frames} (off by {diff:+d} frames > 2)"
            )

        final_src = tmp_raw
        if diff != 0:
            fd2, tmp_norm = tempfile.mkstemp(dir=cache_dir, prefix=f".tmp-{cid}-norm-", suffix=".mp4")
            os.close(fd2)
            _normalize_frame_count(tmp_raw, tmp_norm, expected_frames, nb)
            norm_info = _probe_safe(tmp_norm)
            if not norm_info or norm_info[3] != expected_frames:
                got = norm_info[3] if norm_info else "unreadable"
                raise RuntimeError(f"chapter {cid}: frame normalization yielded {got} frames, expected {expected_frames}")
            final_src = tmp_norm

        os.replace(final_src, cache_path)
        if final_src == tmp_raw:
            tmp_raw = None
        else:
            tmp_norm = None
        return time.monotonic() - t0
    finally:
        for p in (tmp_raw, tmp_norm):
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                except OSError:
                    pass


def _escape_ffmeta(val):
    s = str(val or "").replace("\r", " ").replace("\n", " ")
    return re.sub(r"([=;#\\])", r"\\\1", s)


def _write_ffmetadata(path, chapters):
    lines = [";FFMETADATA1"]
    for ch in chapters:
        start_ms = int(round(ch["start_frame"] * 1000 / FPS))
        end_ms = int(round(ch["end_frame"] * 1000 / FPS))
        lines.extend([
            "[CHAPTER]",
            "TIMEBASE=1/1000",
            f"START={start_ms}",
            f"END={end_ms}",
            f"title={_escape_ffmeta(ch['title'])}",
        ])
    open(path, "w", encoding="utf-8").write("\n".join(lines) + "\n")


def _snapshot_chapter(ch, out_dir, at_str=None, n_frames=8):
    os.makedirs(out_dir, exist_ok=True)
    for old_png in glob.glob(os.path.join(out_dir, "*.png")):
        os.remove(old_png)
    hyperframes("lint", ch["hf_dir"], raise_err=True)
    snap_args = ["snapshot", ch["hf_dir"], "-o", out_dir, "--describe", "false"]
    if at_str:
        snap_args += ["--at", at_str, "--no-end"]
    else:
        snap_args += ["--frames", str(n_frames)]
    hyperframes(*snap_args, raise_err=True)
    return sorted(glob.glob(os.path.join(out_dir, "*.png")))


def _run_preview(a, paths, aspect_name, chapter_ids, jobs):
    tile_wh = {"16:9": "480:270", "9:16": "270:480", "1:1": "360:360"}[aspect_name]
    prev_root = os.path.join(paths["work"], "preview")
    os.makedirs(prev_root, exist_ok=True)

    built = build(a.project, style_arg=a.style, chapter_ids=chapter_ids, skip_audio=True)
    chapters = built["chapters"]

    if chapter_ids:
        for ch in chapters:
            cid = ch["id"]
            ch_dir = os.path.join(prev_root, cid)
            try:
                pngs = _snapshot_chapter(ch, ch_dir, at_str=a.at, n_frames=8)
            except RuntimeError as err:
                die(str(err))
            contact = os.path.join(prev_root, f"{cid}-contact.jpg")
            _tile_contact(pngs, contact, tile_wh, cols=4)
            print(f"Captured {len(pngs)} preview snapshots for {cid} ({ch['duration']:.2f}s) -> {contact} (frames in {ch_dir})")
        return

    # Full-film preview across all chapters
    n_ch = len(chapters)
    per_ch_frames = 8 if n_ch <= 2 else 6
    ch_at_map = {}
    if a.at:
        try:
            global_ts = [float(x.strip()) for x in a.at.split(",") if x.strip()]
        except ValueError:
            die(f"--at must be comma-separated seconds, got '{a.at}'")
        for t in global_ts:
            target = chapters[-1]
            for ch in chapters:
                if t < ch["end"] or ch is chapters[-1]:
                    target = ch
                    break
            t_loc = max(0.0, min(max(0.0, target["duration"] - 0.05), t - target["start"]))
            ch_at_map.setdefault(target["id"], []).append(f"{t_loc:.3f}")
        work_chapters = [ch for ch in chapters if ch["id"] in ch_at_map]
    else:
        work_chapters = chapters

    results = {}
    if jobs > 1 and len(work_chapters) > 1:
        with ThreadPoolExecutor(max_workers=min(jobs, len(work_chapters))) as pool:
            futs = {
                pool.submit(
                    _snapshot_chapter,
                    ch,
                    os.path.join(prev_root, ch["id"]),
                    ",".join(ch_at_map[ch["id"]]) if a.at else None,
                    per_ch_frames,
                ): ch["id"]
                for ch in work_chapters
            }
            for fut in as_completed(futs):
                cid = futs[fut]
                try:
                    results[cid] = fut.result()
                except RuntimeError as err:
                    die(str(err))
    else:
        for ch in work_chapters:
            try:
                results[ch["id"]] = _snapshot_chapter(
                    ch,
                    os.path.join(prev_root, ch["id"]),
                    ",".join(ch_at_map[ch["id"]]) if a.at else None,
                    per_ch_frames,
                )
            except RuntimeError as err:
                die(str(err))

    all_pngs = []
    per_ch_contacts = []
    for ch in work_chapters:
        cid = ch["id"]
        pngs = results.get(cid, [])
        all_pngs.extend(pngs)
        if n_ch >= 2 and pngs:
            c_jpg = os.path.join(prev_root, f"{cid}-contact.jpg")
            _tile_contact(pngs, c_jpg, tile_wh, cols=4)
            per_ch_contacts.append(c_jpg)

    master_contact = os.path.join(prev_root, "contact.jpg")
    master_pngs = _sample_even(all_pngs, 32)
    _tile_contact(master_pngs, master_contact, tile_wh, cols=4)
    extra = f" + {len(per_ch_contacts)} chapter contact sheet(s)" if per_ch_contacts else ""
    print(
        f"Captured {len(all_pngs)} preview snapshots across {len(work_chapters)} chapter(s) "
        f"({built['duration']:.2f}s) -> {master_contact}{extra} (frames in {prev_root})"
    )


def _render_dirty_chapters(chapters, quality, W, H, cache_dir, no_cache, jobs):
    """Check chapter cache, lint dirty chapters, render dirty chapters in parallel, return status + cache paths."""
    os.makedirs(cache_dir, exist_ok=True)
    cache_paths = {}
    status = {}
    dirty = []

    for ch in chapters:
        cid = ch["id"]
        cpath = os.path.join(cache_dir, f"{cid}-{quality}-{ch['content_hash']}.mp4")
        cache_paths[cid] = cpath
        if (not no_cache) and _is_valid_cached_chapter(cpath, W, H, ch["n_frames"]):
            status[cid] = ("CACHED", 0.0)
        else:
            dirty.append(ch)

    # Lint all dirty chapters before spending Chrome render time
    for ch in dirty:
        hyperframes("lint", ch["hf_dir"])

    if dirty:
        if jobs > 1 and len(dirty) > 1:
            with ThreadPoolExecutor(max_workers=min(jobs, len(dirty))) as pool:
                futs = {
                    pool.submit(_render_and_cache_chapter, ch, quality, W, H, cache_dir, cache_paths[ch["id"]]): ch["id"]
                    for ch in dirty
                }
                for fut in as_completed(futs):
                    cid = futs[fut]
                    try:
                        elapsed = fut.result()
                    except RuntimeError as err:
                        die(str(err))
                    status[cid] = ("RENDERED", elapsed)
        else:
            for ch in dirty:
                cid = ch["id"]
                try:
                    elapsed = _render_and_cache_chapter(ch, quality, W, H, cache_dir, cache_paths[cid])
                except RuntimeError as err:
                    die(str(err))
                status[cid] = ("RENDERED", elapsed)

    print("Chapter render summary:")
    for ch in chapters:
        cid = ch["id"]
        st, elapsed = status[cid]
        if st == "CACHED":
            print(f"  {cid}: CACHED ({ch['n_frames']} frames, {ch['duration']:.2f}s)")
        else:
            print(f"  {cid}: RENDERED ({elapsed:.1f}s, {ch['n_frames']} frames, {ch['duration']:.2f}s)")
    return cache_paths


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--style")
    ap.add_argument("--draft", action="store_true")
    ap.add_argument("--share", action="store_true", help="Also write a smaller 720p copy in renders/share/")
    ap.add_argument("--preview", action="store_true", help="Fast keyframe snapshot check into work/preview/")
    ap.add_argument("--at", help="Comma-separated timestamps in seconds for --preview")
    ap.add_argument("--chapter", help="Comma-separated chapter IDs to build/render/preview (e.g. c01,c02)")
    ap.add_argument("--jobs", type=int, default=_default_jobs(), help="Parallel chapter render workers")
    ap.add_argument("--no-cache", action="store_true", help="Ignore work/chapter_cache/ and re-render chapters")
    a = ap.parse_args()

    if not shutil.which("npx") and not shutil.which("node"):
        die("HyperFrames needs Node.js 22 or newer: https://nodejs.org")

    jobs = max(1, int(a.jobs))
    paths = project_paths(a.project)
    aspect_name, (W, H) = resolve_aspect(parse_script(paths["script"]))
    share_scale = {"16:9": "1280:720", "9:16": "720:1280", "1:1": "720:720"}[aspect_name]
    chapter_ids = [c.strip() for c in a.chapter.split(",") if c.strip()] if a.chapter else None

    if a.preview:
        _run_preview(a, paths, aspect_name, chapter_ids, jobs)
        return

    quality = "draft" if a.draft else "looks"
    slug = os.path.basename(paths["root"])

    # Single/subset chapter render mode
    if chapter_ids:
        built = build(a.project, style_arg=a.style, chapter_ids=chapter_ids, skip_audio=False)
        chapters = built["chapters"]
        cache_paths = _render_dirty_chapters(chapters, quality, W, H, paths["chapter_cache"], a.no_cache, jobs)
        os.makedirs(paths["renders"], exist_ok=True)
        suffix = "draft" if a.draft else "final"
        for ch in chapters:
            cid = ch["id"]
            ch_mp4 = cache_paths[cid]
            ch_mix = os.path.join(ch["hf_dir"], "assets", "mix.wav")
            out = os.path.join(paths["renders"], f"{slug}-{cid}-{suffix}.mp4")
            run([
                "ffmpeg", "-v", "error", "-y", "-i", ch_mp4, "-i", ch_mix,
                "-map", "0:v", "-map", "1:a",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
                "-frames:v", str(ch["n_frames"]), "-t", f"{ch['duration']:.6f}",
                "-movflags", "+faststart", out,
            ])
            if a.share:
                share = os.path.join(paths["renders"], "share", os.path.basename(out))
                encode_share_copy(out, share, share_scale)
                print(f"Rendered chapter {cid}: {out} ({ch['duration']:.2f}s), share copy at {share}")
            else:
                print(f"Rendered chapter {cid}: {out} ({ch['duration']:.2f}s)")
        prune_chapter_cache(paths["chapter_cache"], active_paths=cache_paths.values(), keep_per_chapter=2)
        return

    # Full-film render mode
    built = build(a.project, style_arg=a.style, chapter_ids=None, skip_audio=False)
    chapters = built["chapters"]
    dur = built["duration"]
    total_frames = built["total_frames"]
    master_mix = built["mix"]

    cache_paths = _render_dirty_chapters(chapters, quality, W, H, paths["chapter_cache"], a.no_cache, jobs)
    out = next_version(paths["renders"], slug)

    with tempfile.TemporaryDirectory() as tmp:
        ffmeta = os.path.join(tmp, "chapters.ffmeta")
        _write_ffmetadata(ffmeta, chapters)

        if len(chapters) > 1:
            concat_txt = os.path.join(tmp, "concat.txt")
            with open(concat_txt, "w", encoding="utf-8") as fh:
                for ch in chapters:
                    escaped = os.path.abspath(cache_paths[ch["id"]]).replace("'", "'\\''")
                    fh.write(f"file '{escaped}'\n")
            cmd = [
                "ffmpeg", "-v", "error", "-y",
                "-f", "concat", "-safe", "0", "-i", concat_txt,
                "-i", master_mix,
                "-i", ffmeta,
                "-map", "0:v", "-map", "1:a", "-map_metadata", "2", "-map_chapters", "2",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
                "-frames:v", str(total_frames), "-t", f"{dur:.6f}",
                "-movflags", "+faststart", out,
            ]
        else:
            ch0_mp4 = cache_paths[chapters[0]["id"]]
            cmd = [
                "ffmpeg", "-v", "error", "-y",
                "-i", ch0_mp4,
                "-i", master_mix,
                "-i", ffmeta,
                "-map", "0:v", "-map", "1:a", "-map_metadata", "2", "-map_chapters", "2",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
                "-frames:v", str(total_frames), "-t", f"{dur:.6f}",
                "-movflags", "+faststart", out,
            ]
        run(cmd)

    prune_chapter_cache(paths["chapter_cache"], active_paths=cache_paths.values(), keep_per_chapter=2)

    if a.share:
        share = os.path.join(paths["renders"], "share", os.path.basename(out))
        encode_share_copy(out, share, share_scale)
        prune(out, final=not a.draft)
        print(f"Rendered {out} ({dur:.2f}s, {len(chapters)} chapter(s)), share copy at {share}. Run qa.py next.")
    else:
        prune(out, final=not a.draft)
        print(f"Rendered {out} ({dur:.2f}s, {len(chapters)} chapter(s)). Run qa.py next.")


if __name__ == "__main__":
    main()
