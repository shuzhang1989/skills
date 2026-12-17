"""Measure a rendered explainer video (full film or single chapter), run 13 quality checks, and export visual QA frames.
usage: qa.py PROJECT [VIDEO] [--chapter CID] [--skip-asr]
When --chapter is omitted, VIDEO defaults to the newest full render (renders/<slug>-v*.mp4).
When --chapter CID is given, VIDEO defaults to renders/<slug>-<cid>-draft.mp4 and checks are scoped to that chapter.
Writes work/qa/report.md, overview.jpg, chapters/<cid>.jpg, opening.jpg, chapter_transitions.jpg, cuts/*.jpg, and contact.jpg."""
import argparse, base64
from concurrent.futures import ThreadPoolExecutor
import difflib, glob, json, math, os, re, shutil, subprocess, sys, tempfile, urllib.error, urllib.request

import numpy as np

from common import (CJK_RE, FPS, captions_enabled, compute_chapter_spans, die, has_cjk, hf_cmd, hf_env,
                    parse_json_output, parse_script, project_paths, resolve_aspect, resolve_max_duration,
                    resolve_voice, run, setting, settings_key, strip_pause_markers)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
GEMINI_ASR_MODEL = os.environ.get("VEP_ASR_MODEL", "gemini-2.5-flash")
ASR_MIN_MEAN_SIM = 0.72
ASR_MIN_SLICE_SIM = 0.58

DURATION_GRACE_SECONDS = 2.0
MOTION_FPS = 2.0
MOTION_W, MOTION_H = 80, 45
MOTION_UPPER_ROWS = 36           # y = 0..35 inclusive (upper 80% visual canvas; excludes y > 35 caption band)
MOTION_DIFF_THRESH = 0.25        # mean grayscale diff (0..255) per 0.5s interval
MOTION_MAX_FROZEN_INTERVALS = 8  # 8 intervals * 0.5s = 4.0s frozen stretch limit
MOTION_MIN_ACTIVE_RATIO = 0.65   # required active interval ratio for videos >= 8.0s
MOTION_MIN_RATIO_DURATION = 8.0

VARIETY_PAIR_DIFF_THRESH = 3.5   # mean abs diff (0..255) below which two consecutive scenes look near-identical
VARIETY_MAX_SAME_RUN = 2         # >= 3 consecutive scenes (< 3.5 pairwise diff) fails (2 consecutive low-diff pairs)
VARIETY_MAX_SHOT_RUN = 3         # > 3 consecutive scenes with identical non-empty shot tag (excl. long-take) fails

PACING_MAX_SCENE_SEC = 28.0      # non-long-take scene duration ceiling
PACING_MAX_WPM = 205.0           # Latin speaking rate ceiling
PACING_MAX_CPM = 340.0           # CJK speaking rate ceiling
MAX_FULL_FILM_CUTS = 24          # cap non-chapter scene cuts on long films to keep QA fast


def _fmt_mmss(sec):
    sec = max(0.0, float(sec))
    return f"{int(sec // 60):02d}:{int(sec % 60):02d}"


def _fmt_short_mmss(sec):
    sec = max(0.0, float(sec))
    return f"{int(sec // 60)}:{int(sec % 60):02d}"


# ---------- check helpers (pure functions for direct unit testing) ----------

def duration_cap_check(vdur, max_duration, grace=DURATION_GRACE_SECONDS):
    limit = max_duration + grace
    ok = vdur <= limit
    if ok:
        detail = f"{vdur:.2f}s <= {max_duration:g}s (+{grace:g}s grace = {limit:g}s)"
    else:
        detail = (
            f"FAIL {vdur:.2f}s > {limit:g}s ({max_duration:g}s cap + {grace:g}s grace; "
            f"trim script or set Max duration: in script.md)"
        )
    return ("Duration cap (duration_cap)", ok, detail)


def evaluate_motion_liveliness(diffs, vdur):
    label = "Motion liveliness (motion_liveliness)"
    diffs = np.asarray(diffs, dtype=np.float64)
    total = int(diffs.size)
    if total == 0:
        return (label, True, f"short clip ({vdur:.2f}s, <2 sampled frames)")

    active = int(np.sum(diffs >= MOTION_DIFF_THRESH))
    active_ratio = active / total
    mean_diff = float(np.mean(diffs))

    max_frozen_run = 0
    worst_start_idx = 0
    cur_run = 0
    cur_start_idx = 0
    for idx, d in enumerate(diffs):
        if d < MOTION_DIFF_THRESH:
            if cur_run == 0:
                cur_start_idx = idx
            cur_run += 1
            if cur_run > max_frozen_run:
                max_frozen_run = cur_run
                worst_start_idx = cur_start_idx
        else:
            cur_run = 0

    max_frozen_sec = max_frozen_run / MOTION_FPS
    worst_start_sec = worst_start_idx / MOTION_FPS
    worst_end_sec = (worst_start_idx + max_frozen_run) / MOTION_FPS
    worst_stamp = f"[{_fmt_mmss(worst_start_sec)}]"

    no_frozen_stretch = max_frozen_run < MOTION_MAX_FROZEN_INTERVALS
    enforce_ratio = vdur >= MOTION_MIN_RATIO_DURATION
    ratio_ok = (active_ratio >= MOTION_MIN_ACTIVE_RATIO) if enforce_ratio else True
    ok = no_frozen_stretch and ratio_ok

    ratio_note = (
        f"active={active_ratio:.0%} ({active}/{total} >= {MOTION_DIFF_THRESH:g})"
        if enforce_ratio else
        f"active={active_ratio:.0%} ({active}/{total}, short <{MOTION_MIN_RATIO_DURATION:g}s)"
    )
    frozen_note = f"max_frozen={max_frozen_sec:.1f}s (<4.0s)"
    diff_note = f"mean_diff={mean_diff:.2f}"

    if ok:
        detail = f"{ratio_note}, {frozen_note}, {diff_note}"
    else:
        reasons = []
        if not no_frozen_stretch:
            reasons.append(
                f"frozen stretch {max_frozen_sec:.1f}s >= 4.0s at {worst_stamp} "
                f"({_fmt_mmss(worst_start_sec)}-{_fmt_mmss(worst_end_sec)}, "
                f"{max_frozen_run} intervals < {MOTION_DIFF_THRESH:g})"
            )
        if not ratio_ok:
            reasons.append(
                f"active ratio {active_ratio:.0%} < {MOTION_MIN_ACTIVE_RATIO:.0%} "
                f"({active}/{total}, worst still at {worst_stamp})"
            )
        detail = f"FAIL {'; '.join(reasons)} [{diff_note}]"
    return (label, ok, detail)


def evaluate_visual_variety(scenes, midpoint_frames):
    """Check consecutive scene midpoints for static template repetition and shot-tag monotony.

    scenes: list of scene dicts with at least 'id' (and optional 'shot').
    midpoint_frames: sequence aligned with scenes; each item is a 2D grayscale array (H, W) or None.
    """
    label = "Visual variety (visual_variety)"
    n = len(scenes)
    if n < 3:
        return (label, True, f"short film ({n} scenes < 3; skipped)")

    # 1. Pairwise upper-canvas diffs between consecutive scene midpoints
    pair_diffs = []
    for i in range(n - 1):
        a = midpoint_frames[i] if i < len(midpoint_frames) else None
        b = midpoint_frames[i + 1] if (i + 1) < len(midpoint_frames) else None
        if a is None or b is None:
            pair_diffs.append(None)
            continue
        arr_a = np.asarray(a, dtype=np.float32)
        arr_b = np.asarray(b, dtype=np.float32)
        if arr_a.ndim == 2 and arr_a.shape[0] > MOTION_UPPER_ROWS:
            arr_a = arr_a[:MOTION_UPPER_ROWS, :]
        if arr_b.ndim == 2 and arr_b.shape[0] > MOTION_UPPER_ROWS:
            arr_b = arr_b[:MOTION_UPPER_ROWS, :]
        pair_diffs.append(float(np.mean(np.abs(arr_a - arr_b))))

    valid_diffs = [d for d in pair_diffs if d is not None]
    if not valid_diffs:
        return (label, False, "FAIL could not extract scene midpoint frames")

    min_diff = min(valid_diffs)
    mean_diff = float(np.mean(valid_diffs))

    # Flag any consecutive run of >= 3 scenes where adjacent pairwise diffs are < VARIETY_PAIR_DIFF_THRESH
    # (>= 2 consecutive low-diff pairs means >= 3 consecutive scenes).
    visual_runs = []
    i = 0
    while i < len(pair_diffs):
        if pair_diffs[i] is not None and pair_diffs[i] < VARIETY_PAIR_DIFF_THRESH:
            j = i
            while j < len(pair_diffs) and pair_diffs[j] is not None and pair_diffs[j] < VARIETY_PAIR_DIFF_THRESH:
                j += 1
            run_scene_count = (j - i) + 1
            if run_scene_count >= 3:
                sids = [scenes[k]["id"] for k in range(i, j + 1)]
                visual_runs.append(sids)
            i = j
        else:
            i += 1

    # 2. Check > 3 consecutive scenes with the exact same populated shot tag (excluding long-take)
    shot_runs = []
    i = 0
    while i < n:
        tag = (scenes[i].get("shot") or "").strip().lower()
        if not tag or tag == "long-take":
            i += 1
            continue
        j = i + 1
        while j < n and (scenes[j].get("shot") or "").strip().lower() == tag:
            j += 1
        if (j - i) > VARIETY_MAX_SHOT_RUN:
            shot_runs.append((tag, [scenes[k]["id"] for k in range(i, j)]))
        i = j

    ok = (not visual_runs) and (not shot_runs)
    stats = f"min_pair_diff={min_diff:.2f}, mean_pair_diff={mean_diff:.2f}"
    if ok:
        return (label, True, f"{stats} ({n} scenes)")

    reasons = []
    if visual_runs:
        offenders = ", ".join("..".join([r[0], r[-1]]) + f" ({','.join(r)})" for r in visual_runs)
        reasons.append(f">=3 consecutive near-identical scenes (diff<{VARIETY_PAIR_DIFF_THRESH:g}): {offenders}")
    if shot_runs:
        offenders = ", ".join(f"shot={tag} on {','.join(sids)}" for tag, sids in shot_runs)
        reasons.append(f">3 consecutive identical shot tags: {offenders}")
    return (label, False, f"FAIL {'; '.join(reasons)} [{stats}]")


def evaluate_pacing_rhythm(scenes, words=None, has_voice=True, duration=None):
    """Check max non-long-take scene duration (<= 28.0s) and speaking rate (<= 205 WPM or <= 340 CPM)."""
    label = "Pacing rhythm (pacing_rhythm)"
    timed = [sc for sc in scenes if sc.get("start") is not None and sc.get("end") is not None]
    if not timed:
        return (label, True, "no timed scenes")

    durs = []
    over_scenes = []
    max_scene_dur = 0.0
    max_scene_id = ""
    max_scene_long_take = False
    for sc in timed:
        sd = max(0.0, float(sc["end"]) - float(sc["start"]))
        durs.append(sd)
        shot_val = (sc.get("shot") or "").strip().lower()
        note_val = (sc.get("note") or "").strip().lower()
        is_long_take = (shot_val == "long-take") or ("long-take" in note_val)
        if sd >= max_scene_dur:
            max_scene_dur = sd
            max_scene_id = sc["id"]
            max_scene_long_take = is_long_take
        if not is_long_take and sd > PACING_MAX_SCENE_SEC:
            over_scenes.append((sc["id"], sd))

    avg_scene_dur = float(np.mean(durs))
    total_dur = float(duration) if (duration is not None and duration > 0) else max(
        0.001, float(timed[-1]["end"]) - float(timed[0]["start"])
    )

    rate_ok = True
    rate_note = "unvoiced"
    rate_reason = ""
    if has_voice and words:
        non_empty = [w for w in words if (w.get("text") or "").strip()]
        if non_empty:
            full_text = " ".join(w["text"].strip() for w in non_empty)
            cjk_count = len(CJK_RE.findall(full_text))
            latin_tokens = re.findall(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*", full_text)
            latin_chars = sum(len(t) for t in latin_tokens)
            cjk_dominant = has_cjk(full_text) and (cjk_count >= 0.25 * max(1, cjk_count + latin_chars))

            starts = [float(w["start"]) for w in non_empty if w.get("start") is not None]
            ends = [float(w["end"]) for w in non_empty if w.get("end") is not None]
            speech_span = (max(ends) - min(starts)) if (starts and ends) else total_dur
            eff_dur = speech_span if (speech_span >= 2.0 and len(non_empty) >= 5) else max(speech_span, total_dur)
            eff_dur = max(0.5, eff_dur)
            minutes = eff_dur / 60.0

            if cjk_dominant:
                units = cjk_count + len(latin_tokens)
                cpm = units / minutes
                rate_note = f"{cpm:.0f} CPM"
                if eff_dur >= 2.0 and cpm > PACING_MAX_CPM:
                    rate_ok = False
                    rate_reason = f"speech rate {cpm:.0f} CPM > {PACING_MAX_CPM:g} CPM"
            else:
                word_count = sum(len(w["text"].split()) for w in non_empty)
                wpm = word_count / minutes
                rate_note = f"{wpm:.0f} WPM"
                if eff_dur >= 2.0 and wpm > PACING_MAX_WPM:
                    rate_ok = False
                    rate_reason = f"speech rate {wpm:.0f} WPM > {PACING_MAX_WPM:g} WPM"
        else:
            rate_note = "no words"
    elif has_voice:
        rate_note = "no words.json"

    max_tag = f"{max_scene_dur:.1f}s ({max_scene_id}{', long-take' if max_scene_long_take else ''})"
    summary = f"max_scene={max_tag}, avg_scene={avg_scene_dur:.1f}s, {rate_note}"
    ok = (not over_scenes) and rate_ok
    if ok:
        return (label, True, summary)

    reasons = []
    if over_scenes:
        bad = ", ".join(f"{sid}={sd:.1f}s" for sid, sd in over_scenes)
        reasons.append(f"scene(s) exceed {PACING_MAX_SCENE_SEC:g}s without long-take: {bad}")
    if rate_reason:
        reasons.append(rate_reason)
    return (label, False, f"FAIL {'; '.join(reasons)} [{summary}]")


_CN_DIGIT = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_CN_UNIT = {"十": 10, "百": 100, "千": 1000}


def _cn_num_to_digits(match):
    s = match.group(0)
    if not any(u in s for u in "十百千万亿"):
        if len(s) >= 2:
            return "".join(str(_CN_DIGIT[ch]) for ch in s if ch in _CN_DIGIT)
        return s
    total, sec, cur, has_val = 0, 0, 0, False
    for ch in s:
        if ch in _CN_DIGIT:
            cur, has_val = _CN_DIGIT[ch], True
        elif ch in _CN_UNIT:
            if not has_val:
                cur = 1
            sec += cur * _CN_UNIT[ch]
            cur, has_val = 0, False
        elif ch == "万":
            sec += cur
            total += (sec or 1) * 10000
            sec, cur, has_val = 0, 0, False
        elif ch == "亿":
            sec += cur
            total += (sec or 1) * 100000000
            sec, cur, has_val = 0, 0, False
    val = total + sec + cur
    return str(val) if val > 0 else s


def _normalize_asr_text(text):
    s = strip_pause_markers(text or "").lower()
    s = re.sub(r"[零〇一二两三四五六七八九十百千万亿]{2,}", _cn_num_to_digits, s)
    s = re.sub(r"[^\w\u3400-\u4dbf\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]+", "", s)
    return s


def _asr_one_slice(audio_src, sc, expected_text, api_key):
    t0 = max(0.0, float(sc["start"]))
    dur = max(1.0, min(22.0, float(sc["end"]) - t0))
    with tempfile.TemporaryDirectory(prefix="vep_asr_") as tmp:
        wav = os.path.join(tmp, f"{sc['id']}.wav")
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t0:.3f}", "-t", f"{dur:.3f}",
             "-i", audio_src, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav])
        audio_b64 = base64.b64encode(open(wav, "rb").read()).decode("ascii")
    body = json.dumps({
        "contents": [{
            "parts": [
                {"inline_data": {"mime_type": "audio/wav", "data": audio_b64}},
                {"text": "Transcribe all spoken words in this audio clip verbatim. Output only the raw transcript with no commentary, prefix, or quotes."},
            ]
        }],
        "generationConfig": {"temperature": 0},
    }).encode("utf-8")
    url = f"{GEMINI_API_BASE}/models/{GEMINI_ASR_MODEL}:generateContent"
    asr_raw, last_err = "", ""
    for _attempt in range(2):
        req = urllib.request.Request(
            url,
            data=body,
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                res = json.loads(r.read() or b"{}")
            parts = (res.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
            asr_raw = "".join(p.get("text", "") for p in parts).strip()
            if asr_raw:
                last_err = ""
                break
            last_err = "empty ASR response"
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:200].replace(api_key, "[redacted]")
            last_err = f"HTTP {e.code}: {msg}"
            if e.code not in (429, 500, 502, 503, 504):
                break
        except Exception as e:
            last_err = str(e).replace(api_key, "[redacted]")[:200]
    if last_err or not asr_raw:
        return sc["id"], None, "", last_err or "empty ASR response"
    n_exp = _normalize_asr_text(expected_text)
    n_asr = _normalize_asr_text(asr_raw)
    sim = difflib.SequenceMatcher(None, n_exp, n_asr).ratio() if (n_exp and n_asr) else 0.0
    return sc["id"], sim, asr_raw, ""


def evaluate_voice_asr(audio_src, scenes, narration_map, has_voice=True, skip_asr=False):
    """Check #13: spot-check synthesized voice intelligibility via Gemini ASR (catches mangled/corrupt TTS)."""
    label = "Voice intelligibility (ASR spot-check)"
    if not has_voice:
        return (label, True, "unvoiced mode (skipped)", [])
    if skip_asr:
        return (label, True, "skipped via --skip-asr", [])
    api_key = settings_key()
    if not api_key:
        return (label, True, "skipped (GEMINI_API_KEY not set)", [])
    voiced = [
        sc for sc in scenes
        if sc.get("start") is not None and sc.get("end") is not None
        and (float(sc["end"]) - float(sc["start"])) >= 3.0
        and strip_pause_markers(narration_map.get(sc["id"], "")).strip()
    ]
    if not voiced:
        return (label, True, "no voiced scenes >= 3s", [])
    picks = voiced if len(voiced) <= 3 else [voiced[0], voiced[len(voiced) // 2], voiced[-1]]

    with ThreadPoolExecutor(max_workers=min(3, len(picks))) as pool:
        futs = [pool.submit(_asr_one_slice, audio_src, sc, narration_map.get(sc["id"], ""), api_key) for sc in picks]
        results = [f.result() for f in futs]

    scored = [r for r in results if r[1] is not None]
    if not scored:
        errs = "; ".join(f"{sid}: {err}" for sid, _, _, err in results)
        return (label, False, f"ASR probe failed ({errs})", [])

    sims = [r[1] for r in scored]
    mean_sim = sum(sims) / len(sims)
    min_sim = min(sims)
    ok = (mean_sim >= ASR_MIN_MEAN_SIM) and (min_sim >= ASR_MIN_SLICE_SIM)
    summary = ", ".join(f"{sid}={sim:.0%}" for sid, sim, _, _ in scored)
    notes = []
    if not ok:
        for sid, sim, asr_raw, _ in scored:
            exp = strip_pause_markers(narration_map.get(sid, "")).strip()
            notes.append(f"[{sid} {sim:.0%}] expected: {exp[:80]} | heard: {asr_raw[:80]}")
    detail = f"mean={mean_sim:.0%}, min={min_sim:.0%} ({summary})"
    if not ok:
        detail += f" (requires mean>={ASR_MIN_MEAN_SIM:.0%}, min>={ASR_MIN_SLICE_SIM:.0%})"
    return (label, ok, detail, notes)


# ---------- media probes & ffmpeg extractors ----------

def extract_upper_canvas_diffs(video):
    p = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", video,
         "-vf", f"fps={MOTION_FPS:g},scale={MOTION_W}:{MOTION_H}",
         "-an", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        capture_output=True,
    )
    if p.returncode != 0:
        return np.array([], dtype=np.float64)
    frame_bytes = MOTION_W * MOTION_H
    n_frames = len(p.stdout) // frame_bytes
    if n_frames < 2:
        return np.array([], dtype=np.float64)
    buf = np.frombuffer(p.stdout[:n_frames * frame_bytes], dtype=np.uint8)
    upper = buf.reshape(n_frames, MOTION_H, MOTION_W)[:, :MOTION_UPPER_ROWS, :].astype(np.float32)
    return np.mean(np.abs(upper[1:] - upper[:-1]), axis=(1, 2)).astype(np.float64)


def _extract_one_gray_upper(video, timestamp):
    p = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{timestamp:.3f}", "-i", video,
         "-frames:v", "1", "-vf", f"scale={MOTION_W}:{MOTION_H}",
         "-an", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        capture_output=True,
    )
    frame_bytes = MOTION_W * MOTION_H
    if p.returncode != 0 or len(p.stdout) < frame_bytes:
        return None
    buf = np.frombuffer(p.stdout[:frame_bytes], dtype=np.uint8)
    return buf.reshape(MOTION_H, MOTION_W)[:MOTION_UPPER_ROWS, :].copy()


def extract_scene_midpoint_frames(video, scenes, vdur, max_workers=6):
    if not scenes:
        return []
    safe_end = max(0.0, vdur - 1.0 / FPS)
    mids = []
    for sc in scenes:
        if sc.get("start") is None or sc.get("end") is None:
            mids.append(None)
        else:
            mid = 0.5 * (float(sc["start"]) + float(sc["end"]))
            mids.append(max(0.0, min(safe_end, mid)))

    def grab(t):
        return None if t is None else _extract_one_gray_upper(video, t)

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        return list(pool.map(grab, mids))


def loudness(video):
    err = subprocess.run(["ffmpeg", "-i", video, "-af", "ebur128=peak=true", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    i = re.findall(r"I:\s+(-?[\d.]+)\s+LUFS", err)
    tp = re.findall(r"Peak:\s+(-?inf|-?[\d.]+)\s+dBFS", err, re.I)
    lufs_val = float(i[-1]) if i else None
    peak_val = float("-inf") if (tp and tp[-1].lower() == "-inf") else (float(tp[-1]) if tp else None)
    return lufs_val, peak_val


def streams(video):
    info = json.loads(run([
        "ffprobe", "-v", "error", "-count_frames",
        "-show_entries", "stream=codec_type,width,height,r_frame_rate,nb_read_frames,duration",
        "-of", "json", video,
    ]).stdout)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    return v, a


def black_frames(video):
    err = subprocess.run(["ffmpeg", "-i", video, "-vf", "blackdetect=d=0.03:pix_th=0.08", "-an", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    return re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", err)


# ---------- HyperFrames multi-chapter check ----------

def resolve_hf_targets(paths, chapters, chapter_filter=None):
    hf_chapters = paths["hf_chapters"]
    legacy_hf = paths["hf"]
    legacy_exists = os.path.isfile(os.path.join(legacy_hf, "index.html"))

    if chapter_filter:
        ch_dir = os.path.join(hf_chapters, chapter_filter)
        if os.path.isdir(ch_dir):
            return [(chapter_filter, ch_dir)]
        if legacy_exists and len(chapters) == 1 and chapters[0].get("implicit"):
            return [(chapter_filter, legacy_hf)]
        return [(chapter_filter, ch_dir)]

    if os.path.isdir(hf_chapters):
        targets = [(ch["id"], os.path.join(hf_chapters, ch["id"])) for ch in chapters]
        if targets and (any(os.path.isdir(d) for _, d in targets) or not legacy_exists):
            return targets
    return [("hf", legacy_hf)]


def _check_one_hf_dir(tag, hf_dir, captions_on, W, H):
    if not os.path.isdir(hf_dir):
        return (tag, False, 1, 0, [f"[{tag}/missing/error] directory not found: {hf_dir}"])
    cmd = hf_cmd("check", hf_dir, "--json")
    if captions_on:
        y0 = 0.83 if W >= H else 0.73
        cmd.append(f"--caption-zone=x0=0;y0={y0};x1=1;y1=1;severity=warning")
    p = subprocess.run(cmd, capture_output=True, text=True, env=hf_env())
    try:
        data = parse_json_output(p.stdout, f"hyperframes check ({tag})")
    except SystemExit as err:
        return (tag, False, 1, 0, [f"[{tag}/cli/error] {err}"])
    sections = ("lint", "runtime", "layout", "contrast")
    errs = sum(data.get(sec, {}).get("errorCount", 0) for sec in sections)
    warns = sum(data.get(sec, {}).get("warningCount", 0) for sec in sections)
    notes = []
    for sec in sections:
        for f in data.get(sec, {}).get("findings", [])[:6]:
            sev = f.get("severity", "info")
            msg = f.get("message") or f.get("detail") or f.get("code") or str(f)
            notes.append(f"[{tag}/{sec}/{sev}] {msg}")
    ok = (errs == 0 and p.returncode == 0)
    if not ok and errs == 0:
        errs = 1
        notes.append(f"[{tag}/cli/error] hyperframes check exited {p.returncode}")
    return (tag, ok, errs, warns, notes)


def run_hyperframes_checks(targets, captions_on, W, H):
    if not targets:
        return False, "no hf/ targets found", []
    with ThreadPoolExecutor(max_workers=min(4, len(targets))) as pool:
        futs = [pool.submit(_check_one_hf_dir, tag, d, captions_on, W, H) for tag, d in targets]
        results = [f.result() for f in futs]

    total_errs = sum(r[2] for r in results)
    total_warns = sum(r[3] for r in results)
    all_ok = all(r[1] for r in results) and total_errs == 0
    all_notes = [note for r in results for note in r[4]]
    if len(results) == 1:
        detail = f"errors={total_errs}, warnings={total_warns} ({results[0][0]})"
    else:
        bad = [f"{r[0]}:{r[2]}" for r in results if r[2] > 0]
        extra = f", failing: {', '.join(bad)}" if bad else ""
        detail = f"errors={total_errs}, warnings={total_warns} ({len(results)} chapters{extra})"
    return all_ok, detail, all_notes


# ---------- visual QA artifact generators ----------

def _tile_extracted_frames(video, timestamps, tile_wh, cols, out_path, max_workers=6):
    if not timestamps:
        return
    rows = max(1, math.ceil(len(timestamps) / cols))
    with tempfile.TemporaryDirectory() as tmp:
        def grab(pair):
            idx, t = pair
            dst = os.path.join(tmp, f"{idx:04d}.png")
            run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", video,
                 "-frames:v", "1", "-vf", f"scale={tile_wh}", dst])
            return dst

        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            list(pool.map(grab, enumerate(timestamps, 1)))

        run(["ffmpeg", "-v", "error", "-y", "-framerate", "1", "-i", os.path.join(tmp, "%04d.png"),
             "-vf", f"tile={cols}x{rows}:padding=4:margin=4:color=0x171614",
             "-frames:v", "1", "-q:v", "3", out_path])


def build_overview_sheet(video, scenes, vdur, tile_wh, out_path):
    safe_end = max(0.0, vdur - 1.0 / FPS)
    mids = [
        max(0.0, min(safe_end, 0.5 * (float(sc["start"]) + float(sc["end"]))))
        for sc in scenes if sc.get("start") is not None and sc.get("end") is not None
    ]
    if not mids:
        n = max(1, min(12, int(round(vdur / 5.0)) or 1))
        mids = [min(safe_end, (i + 0.5) * (vdur / n)) for i in range(n)]
    cols = min(6, len(mids))
    _tile_extracted_frames(video, mids, tile_wh, cols, out_path)


def build_chapter_contact_sheet(video, start, dur, tile_wh, out_path):
    dur = max(0.2, float(dur))
    c_fps = 1.0 if dur <= 60.0 else 0.5
    cols = 6
    rows = max(1, math.ceil(max(1, dur * c_fps) / cols))
    # Clamp input duration strictly via trim before fps/tile so tile never pulls frames from the next chapter.
    trim_dur = max(0.2, dur - 0.05)
    run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, start):.3f}", "-t", f"{trim_dur:.3f}", "-i", video,
         "-vf", f"trim=duration={trim_dur:.3f},setpts=PTS-STARTPTS,fps={c_fps:g},scale={tile_wh},tile={cols}x{rows}",
         "-frames:v", "1", "-q:v", "3", out_path])


def build_chapter_transitions_sheet(video, chapters, vdur, tile_wh, out_path):
    if len(chapters) < 2:
        if os.path.exists(out_path):
            os.remove(out_path)
        return False
    safe_end = max(0.0, vdur - 1.0 / FPS)
    offsets = (-0.2, -0.05, 0.1, 0.5)
    stamps = []
    for ch in chapters[1:]:
        tb = float(ch["start"])
        for off in offsets:
            stamps.append(max(0.0, min(safe_end, tb + off)))
    _tile_extracted_frames(video, stamps, tile_wh, 4, out_path)
    return True


def select_cut_scenes(scenes, chapters, chapter_mode=False):
    """Select boundary cut scenes: all in chapter mode or <= 24 cuts, else all chapter transitions + up to 24 scene cuts."""
    candidates = [sc for sc in scenes[1:] if sc.get("start") is not None]
    if chapter_mode or len(candidates) <= MAX_FULL_FILM_CUTS:
        return candidates
    ch_starts = {ch["scene_ids"][0] for ch in chapters[1:] if ch.get("scene_ids")}
    must = [sc for sc in candidates if sc["id"] in ch_starts]
    rest = [sc for sc in candidates if sc["id"] not in ch_starts]
    if len(rest) > MAX_FULL_FILM_CUTS:
        idxs = np.linspace(0, len(rest) - 1, MAX_FULL_FILM_CUTS, dtype=int)
        rest = [rest[int(i)] for i in sorted(set(idxs))]
    keep_ids = {sc["id"] for sc in must} | {sc["id"] for sc in rest}
    return [sc for sc in candidates if sc["id"] in keep_ids]


# ---------- CLI & scope resolution ----------

def resolve_video_path(paths, slug, explicit_video=None, chapter_id=None):
    if explicit_video:
        if not os.path.isfile(explicit_video):
            die(f"video not found: {explicit_video}")
        return explicit_video
    renders_dir = paths["renders"]
    if chapter_id:
        draft = os.path.join(renders_dir, f"{slug}-{chapter_id}-draft.mp4")
        if os.path.isfile(draft):
            return draft
        cands = glob.glob(os.path.join(renders_dir, f"*-{chapter_id}-draft.mp4")) + glob.glob(
            os.path.join(renders_dir, f"*-{chapter_id}.mp4")
        )
        if cands:
            return max(cands, key=os.path.getmtime)
        die(f"no chapter render found for '{chapter_id}' (expected {draft}). Run render.py --chapter {chapter_id} first.")

    # Prefer full-film versioned renders (<slug>-vN.mp4), never accidentally grabbing a chapter draft.
    all_mp4 = glob.glob(os.path.join(renders_dir, "*.mp4"))
    if not all_mp4:
        die("no rendered video found in renders/. Run render.py first.")
    ver_pat = re.compile(rf"^{re.escape(slug)}-v\d+\.mp4$")
    exact = [p for p in all_mp4 if ver_pat.match(os.path.basename(p))]
    if exact:
        return max(exact, key=os.path.getmtime)
    any_ver = [p for p in all_mp4 if re.search(r"-v\d+\.mp4$", os.path.basename(p))]
    if any_ver:
        return max(any_ver, key=os.path.getmtime)
    non_draft = [p for p in all_mp4 if not os.path.basename(p).endswith("-draft.mp4")]
    return max(non_draft or all_mp4, key=os.path.getmtime)


def scope_to_chapter(script, words, chapter_id, vdur):
    """Return chapter-local copies of (chapters, scenes, words) for --chapter QA."""
    ch = next((c for c in script["chapters"] if c["id"] == chapter_id), None)
    if ch is None:
        known = ", ".join(c["id"] for c in script["chapters"])
        die(f"unknown chapter '{chapter_id}' (defined: {known})")

    g_start = float(ch["start"]) if ch.get("start") is not None else 0.0
    g_end = float(ch["end"]) if ch.get("end") is not None else (g_start + vdur)
    scoped_scenes = []
    for sc in script["scenes"]:
        if sc.get("chapter") != chapter_id:
            continue
        item = dict(sc)
        if item.get("start") is not None:
            item["start"] = max(0.0, round(float(item["start"]) - g_start, 4))
        if item.get("end") is not None:
            item["end"] = min(vdur, max(item["start"] or 0.0, round(float(item["end"]) - g_start, 4)))
        scoped_scenes.append(item)
    if scoped_scenes and scoped_scenes[-1].get("end") is not None and abs(scoped_scenes[-1]["end"] - vdur) <= 0.6:
        scoped_scenes[-1]["end"] = vdur

    scoped_ch = dict(ch)
    scoped_ch["start"] = 0.0
    scoped_ch["end"] = vdur
    scoped_ch["duration"] = vdur
    scoped_ch["scenes"] = scoped_scenes

    scoped_words = []
    for w in words:
        if w.get("end", 0.0) > g_start + 0.02 and w.get("start", 0.0) < g_end - 0.02:
            scoped_words.append({
                "text": w["text"],
                "start": max(0.0, round(float(w["start"]) - g_start, 3)),
                "end": min(vdur, max(0.0, round(float(w["end"]) - g_start, 3))),
            })
    return [scoped_ch], scoped_scenes, scoped_words


def format_chapter_table(chapters):
    rows = [
        "## Chapters",
        "",
        "| id | title | start-end | dur | scenes |",
        "| --- | --- | --- | --- | --- |",
    ]
    for ch in chapters:
        s0 = ch.get("start")
        s1 = ch.get("end")
        dur = ch.get("duration")
        span = f"{_fmt_short_mmss(s0)}-{_fmt_short_mmss(s1)}" if (s0 is not None and s1 is not None) else "-"
        dur_s = f"{dur:.1f}s" if dur is not None else "-"
        sids = ch.get("scene_ids") or [sc["id"] for sc in ch.get("scenes", [])]
        if not sids:
            sc_str = "0"
        elif len(sids) == 1:
            sc_str = f"{sids[0]} (1)"
        else:
            sc_str = f"{sids[0]}..{sids[-1]} ({len(sids)})"
        title = str(ch.get("title", "")).replace("|", "/")
        rows.append(f"| {ch['id']} | {title} | {span} | {dur_s} | {sc_str} |")
    return rows


def main():
    ap = argparse.ArgumentParser(description="Run 13-check QA and export visual inspection grids for a rendered explainer.")
    ap.add_argument("project", help="Project directory containing script.md and renders/")
    ap.add_argument("video", nargs="?", help="Optional explicit MP4 path")
    ap.add_argument("--chapter", dest="chapter", help="Scope QA to a single chapter ID (e.g. c02)")
    ap.add_argument("--skip-asr", action="store_true", help="Skip Check #13 Gemini ASR voice intelligibility spot-check")
    args = ap.parse_args()

    paths = project_paths(args.project)
    slug = os.path.basename(paths["root"])
    video = resolve_video_path(paths, slug, args.video, args.chapter)

    script = parse_script(paths["script"])
    if all(sc["start"] is not None and sc["end"] is not None for sc in script["scenes"]):
        compute_chapter_spans(script, script["scenes"])

    aspect_name, (W, H) = resolve_aspect(script)
    max_duration = resolve_max_duration(script)
    voice_mode, _ = resolve_voice(script, paths["root"])
    has_voice = voice_mode != "none"
    music = setting(script, "music")
    has_music = bool(music and music.lower() != "none")
    words = json.load(open(paths["words"], encoding="utf-8")) if os.path.isfile(paths["words"]) else []
    captions_on = captions_enabled(script, paths["root"]) and bool(words)

    qa = os.path.join(paths["work"], "qa")
    cuts_dir = os.path.join(qa, "cuts")
    ch_qa_dir = os.path.join(qa, "chapters")
    os.makedirs(cuts_dir, exist_ok=True)
    os.makedirs(ch_qa_dir, exist_ok=True)
    for f in glob.glob(os.path.join(cuts_dir, "*.jpg")):
        os.remove(f)
    if not args.chapter:
        for f in glob.glob(os.path.join(ch_qa_dir, "*.jpg")):
            os.remove(f)

    if aspect_name == "16:9":
        tile_wh, o_wh, cut_wh, cut_tile = "384:216", "480:270", "320:180", "5x2"
    elif aspect_name == "9:16":
        tile_wh, o_wh, cut_wh, cut_tile = "216:384", "270:480", "162:288", "10x1"
    else:
        tile_wh, o_wh, cut_wh, cut_tile = "288:288", "360:360", "240:240", "5x2"

    hf_targets = resolve_hf_targets(paths, script["chapters"], args.chapter)

    with ThreadPoolExecutor(max_workers=6) as pool:
        fut_streams = pool.submit(streams, video)
        fut_loud = pool.submit(loudness, video)
        fut_black = pool.submit(black_frames, video)
        fut_motion = pool.submit(extract_upper_canvas_diffs, video)
        fut_hf = pool.submit(run_hyperframes_checks, hf_targets, captions_on, W, H)

        v, a = fut_streams.result()
        num, den = (int(x) for x in v["r_frame_rate"].split("/"))
        vdur = float(v["duration"])
        adur = float(a["duration"]) if a else 0.0

        if args.chapter:
            scoped_chapters, scoped_scenes, scoped_words = scope_to_chapter(script, words, args.chapter, vdur)
        else:
            scoped_chapters = script["chapters"]
            scoped_scenes = script["scenes"]
            scoped_words = words

        fut_midpoints = pool.submit(extract_scene_midpoint_frames, video, scoped_scenes, vdur)
        asr_src = paths["narration"] if (not args.chapter and os.path.isfile(paths["narration"])) else video
        fut_asr = pool.submit(evaluate_voice_asr, asr_src, scoped_scenes, script.get("narration", {}), has_voice, args.skip_asr)

        overview_path = os.path.join(qa, "overview.jpg")
        opening_path = os.path.join(qa, "opening.jpg")
        trans_path = os.path.join(qa, "chapter_transitions.jpg")
        contact_path = os.path.join(qa, "contact.jpg")

        img_futs = [
            pool.submit(build_overview_sheet, video, scoped_scenes, vdur, tile_wh, overview_path),
            pool.submit(
                run,
                ["ffmpeg", "-v", "error", "-y", "-t", "3", "-i", video,
                 "-vf", f"fps=6,scale={o_wh},tile=6x3", "-frames:v", "1", opening_path],
            ),
            pool.submit(build_chapter_transitions_sheet, video, scoped_chapters, vdur, tile_wh, trans_path),
        ]

        for ch in scoped_chapters:
            ch_start = float(ch["start"]) if ch.get("start") is not None else 0.0
            ch_dur = float(ch["duration"]) if ch.get("duration") is not None else vdur
            ch_out = os.path.join(ch_qa_dir, f"{ch['id']}.jpg")
            img_futs.append(pool.submit(build_chapter_contact_sheet, video, ch_start, ch_dur, tile_wh, ch_out))

        for sc in select_cut_scenes(scoped_scenes, scoped_chapters, chapter_mode=bool(args.chapter)):
            t = max(0.0, float(sc["start"]) - 5 / FPS)
            img_futs.append(pool.submit(
                run,
                ["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", video,
                 "-vf", f"scale={cut_wh},tile={cut_tile}", "-frames:v", "1",
                 os.path.join(cuts_dir, f"{sc['id']}_{sc['start']:.2f}.jpg")],
            ))

        lufs_val, peak_val = fut_loud.result()
        blacks = fut_black.result()
        motion_diffs = fut_motion.result()
        hf_ok, hf_detail, hf_notes = fut_hf.result()
        midpoint_frames = fut_midpoints.result()
        asr_name, asr_ok, asr_detail, asr_notes = fut_asr.result()
        for f in img_futs:
            f.result()

    # Compatibility copy: contact.jpg = chapters/<c01>.jpg when 1 chapter, else overview.jpg
    single_ch_img = os.path.join(ch_qa_dir, f"{scoped_chapters[0]['id']}.jpg") if len(scoped_chapters) == 1 else ""
    if len(scoped_chapters) == 1 and os.path.isfile(single_ch_img):
        shutil.copy2(single_ch_img, contact_path)
    elif os.path.isfile(overview_path):
        shutil.copy2(overview_path, contact_path)

    loudness_check = (
        ("Loudness is -15 to -13 LUFS", lufs_val is not None and -15 <= lufs_val <= -13, f"{lufs_val} LUFS")
        if (has_voice or has_music) else
        ("Audio mode is unvoiced (no loudness target)", True, f"{lufs_val} LUFS (SFX/silent)")
    )
    peak_str = "-inf dBFS" if peak_val is not None and math.isinf(peak_val) else f"{peak_val} dBFS"

    checks = [
        (f"Size is {W}x{H}", v["width"] == W and v["height"] == H, f"{v['width']}x{v['height']}"),
        ("Frame rate is 30", abs(num / den - FPS) < 1e-3, f"{num / den:g} fps"),
        ("Has audio", a is not None, "yes" if a else "no audio stream"),
        ("Audio and video lengths match within 1 frame", a is not None and abs(vdur - adur) <= 1 / FPS,
         f"video {vdur:.3f}s, audio {adur:.3f}s"),
        duration_cap_check(vdur, max_duration),
        loudness_check,
        ("Peak is at or below -1.0 dBFS", peak_val is not None and peak_val <= -1.0, peak_str),
        ("No black gaps", not blacks, ", ".join(f"{s}-{e}s" for s, e in blacks) or "none"),
        evaluate_motion_liveliness(motion_diffs, vdur),
        ("HyperFrames check (lint/runtime/layout/contrast)", hf_ok, hf_detail),
        evaluate_visual_variety(scoped_scenes, midpoint_frames),
        evaluate_pacing_rhythm(scoped_scenes, scoped_words, has_voice=has_voice, duration=vdur),
        (asr_name, asr_ok, asr_detail),
    ]

    passed = sum(1 for _, ok, _ in checks if ok)
    scope_tag = f" [chapter {args.chapter}]" if args.chapter else ""
    lines = [f"# QA: {os.path.basename(video)}{scope_tag} ({passed}/{len(checks)} checks)", ""]
    lines += [f"- [{'x' if ok else ' '}] {name}: {detail}" for name, ok, detail in checks]
    lines += ["", *format_chapter_table(scoped_chapters)]
    if hf_notes:
        lines += ["", "## HyperFrames check findings", *hf_notes]
    if asr_notes:
        lines += ["", "## Voice ASR spot-check findings", *asr_notes]

    artifacts = ["overview.jpg", "chapters/*.jpg", "opening.jpg"]
    if len(scoped_chapters) >= 2 and os.path.isfile(trans_path):
        artifacts.append("chapter_transitions.jpg")
    artifacts += ["cuts/*.jpg", "contact.jpg"]
    lines += ["", f"Inspect {', '.join(artifacts)} in {qa}."]

    with open(os.path.join(qa, "report.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\nFiles in {qa}")
    sys.exit(0 if all(ok for _, ok, _ in checks) else 1)


if __name__ == "__main__":
    main()
