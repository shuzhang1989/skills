"""Synthesize or align narration for script.md, producing work/narration.wav, work/words.json,
work/transcript.md, and per-chapter work/chapters/<cid>_transcript.md files.
usage: narrate.py PROJECT [--no-sync] [--workers N]
Supports:
  Voice: none               (unvoiced mode; validates explicit scene durations, writes silent narration.wav)
  Voice: kokoro[:voice_id]  (local Kokoro-82M via HyperFrames, cached per scene, chunk-aligned per chapter)
  Voice: gemini[:voice]     (parallel cloud Gemini TTS with backoff retry, cached per scene, chunk-aligned)
  Voice: path/to/audio.m4a  (bring-your-own recording, chunk-aligned via Parakeet)"""
import argparse, base64, hashlib, http.client, importlib.util, json, math, os, random, re, shutil, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request, wave
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
from common import (FPS, SETTINGS_ENV, captions_enabled, compute_chapter_spans, die, energy_db,
                    frames, has_cjk, hf_cmd, hf_env, parse_json_output, parse_script, probe,
                    project_paths, read_wav_mono, resolve_chapter_mood, resolve_voice, run,
                    setting, settings_key, silence_threshold, split_narration_pauses,
                    strip_pause_markers, validate_scenes)

SR = 48000
SAMPLES_PER_FRAME = SR // FPS   # 1600 exact samples per frame at 48 kHz / 30 fps
API = "https://generativelanguage.googleapis.com/v1beta"
GEMINI_TTS_MODEL = "gemini-3.8-flash-tts"
MAX_ALIGN_CHUNK_S = 120.0
RETRYABLE_HTTP_CODES = (429, 500, 502, 503, 504)
_PARAKEET_READY = False
_KOKORO_MODEL = None


def _atomic_write_text(path, text):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), prefix=".tmp-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def _atomic_write_json(path, obj):
    _atomic_write_text(path, json.dumps(obj, indent=1, ensure_ascii=False))


def write_wav_mono(path, pcm_float):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    clipped = np.clip(pcm_float, -1.0, 1.0)
    int16 = (clipped * 32767.0).astype(np.int16)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), prefix=".tmp-", suffix=".wav")
    os.close(fd)
    try:
        with wave.open(tmp, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(SR)
            wf.writeframes(int16.tobytes())
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def ensure_parakeet():
    global _PARAKEET_READY
    if _PARAKEET_READY:
        return
    p = subprocess.run(hf_cmd("models", "list", "--json"), capture_output=True, text=True, env=hf_env())
    if p.returncode == 0:
        data = parse_json_output(p.stdout, "hyperframes models list")
        for m in data.get("models", []):
            if m.get("engine") == "parakeet" and m.get("installed"):
                _PARAKEET_READY = True
                return
    r = subprocess.run(hf_cmd("models", "install", "parakeet"), capture_output=True, text=True, env=hf_env())
    if r.returncode:
        die("could not install Parakeet model:\n" + (r.stdout + r.stderr)[-800:])
    _PARAKEET_READY = True


def trim_ends(words, audio_path, hop=0.01):
    """End each word where speech energy actually drops, avoiding trailing dead air in word timings."""
    with tempfile.TemporaryDirectory() as tmp:
        wav = os.path.join(tmp, "voice16k.wav")
        run(["ffmpeg", "-v", "error", "-y", "-i", audio_path, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav])
        db = energy_db(*read_wav_mono(wav), hop_s=hop)
    thr = silence_threshold(db)
    for w in words:
        k = min(len(db) - 1, int(w["end"] / hop))
        floor = int((w["start"] + 0.08) / hop)
        while k > floor and db[k] < thr:
            k -= 1
        w["end"] = round(min(w["end"], max(w["start"] + 0.08, k * hop + 0.05)), 3)
    return words


def align_words(audio_path):
    ensure_parakeet()
    with tempfile.TemporaryDirectory() as tmp:
        p = subprocess.run(
            hf_cmd("transcribe", os.path.abspath(audio_path), "--engine", "parakeet", "--json", "-d", tmp),
            capture_output=True, text=True, env=hf_env(),
        )
        if p.returncode:
            die("Parakeet alignment failed. Run setup.sh --voice.\n" + (p.stdout + p.stderr)[-800:])
        info = parse_json_output(p.stdout, "hyperframes transcribe")
        raw_words = json.load(open(info["transcriptPath"], encoding="utf-8"))
    words = [
        {"text": w["text"].strip(), "start": round(float(w["start"]), 3), "end": round(float(w["end"]), 3)}
        for w in raw_words if w.get("text", "").strip()
    ]
    return trim_ends(words, audio_path)


def align_words_chunked(audio_path, max_chunk_s=MAX_ALIGN_CHUNK_S):
    """Align long BYO audio files in <= max_chunk_s chunks split on low-energy valleys to prevent Parakeet drift/OOM."""
    pcm, sr = read_wav_mono(audio_path)
    dur = len(pcm) / sr
    if dur <= max_chunk_s + 10.0:
        return align_words(audio_path)
    hop_s = 0.05
    db = energy_db(pcm, sr, hop_s=hop_s)
    cuts = [0.0]
    t = 0.0
    while t + max_chunk_s < dur:
        lo_t = max(t + 40.0, t + max_chunk_s - 20.0)
        hi_t = min(dur - 5.0, t + max_chunk_s)
        lo_i = max(0, int(lo_t / hop_s))
        hi_i = min(len(db), int(hi_t / hop_s))
        if hi_i > lo_i:
            cut_i = lo_i + int(np.argmin(db[lo_i:hi_i]))
            cut_t = cut_i * hop_s
        else:
            cut_t = hi_t
        cuts.append(cut_t)
        t = cut_t
    cuts.append(dur)

    all_words = []
    with tempfile.TemporaryDirectory() as tmp:
        for idx, (c0, c1) in enumerate(zip(cuts, cuts[1:])):
            i0, i1 = int(round(c0 * sr)), min(len(pcm), int(round(c1 * sr)))
            if i1 <= i0:
                continue
            chunk_wav = os.path.join(tmp, f"chunk_{idx}.wav")
            write_wav_mono(chunk_wav, pcm[i0:i1])
            for w in align_words(chunk_wav):
                all_words.append({
                    "text": w["text"],
                    "start": round(w["start"] + c0, 3),
                    "end": round(w["end"] + c0, 3),
                })
    return all_words


def _kokoro_lang(voice_id, text=""):
    prefix = (voice_id or "").lower()[:2]
    lang_map = {"zf": "cmn", "zm": "cmn", "bf": "en-gb", "bm": "en-gb", "jf": "ja", "jm": "ja",
                "ef": "es", "em": "es", "ff": "fr-fr", "hf": "hi", "hm": "hi", "if": "it", "im": "it", "pf": "pt-br", "pm": "pt-br"}
    if prefix in lang_map:
        return lang_map[prefix]
    return "cmn" if has_cjk(text) else "en-us"


def _kokoro_split_create(model, text, voice_id, speed):
    lang = _kokoro_lang(voice_id, text)
    try:
        return model.create(text, voice=voice_id, speed=float(speed), lang=lang)
    except IndexError as err:
        if "size 510" not in str(err) or len(text) < 2:
            raise
        mid = len(text) // 2
        cuts = [i + 1 for i, ch in enumerate(text) if (ch in "。！？!?\n" or ch.isspace()) and 0 < i < len(text) - 1]
        at = min(cuts, key=lambda i: abs(i - mid)) if cuts else mid
        ls, lr = _kokoro_split_create(model, text[:at], voice_id, speed)
        rs, _ = _kokoro_split_create(model, text[at:], voice_id, speed)
        return np.concatenate([np.asarray(ls), np.asarray(rs)]), lr


def synth_kokoro(text, voice_id, speed, out_wav):
    global _KOKORO_MODEL
    if not importlib.util.find_spec("kokoro_onnx") or not importlib.util.find_spec("soundfile"):
        die("Kokoro TTS requires kokoro-onnx and soundfile. Run setup.sh --voice first.")
    model_path = os.path.expanduser("~/.cache/hyperframes/tts/models/kokoro-v1.0.onnx")
    voices_path = os.path.expanduser("~/.cache/hyperframes/tts/voices/voices-v1.0.bin")
    if os.path.isfile(model_path) and os.path.isfile(voices_path):
        import kokoro_onnx, soundfile as sf
        if _KOKORO_MODEL is None:
            _KOKORO_MODEL = kokoro_onnx.Kokoro(model_path, voices_path)
        samples, sr = _kokoro_split_create(_KOKORO_MODEL, text, voice_id, speed)
        sf.write(out_wav, samples, sr)
        return
    with tempfile.TemporaryDirectory() as tmp:
        txt = os.path.join(tmp, "line.txt")
        open(txt, "w", encoding="utf-8").write(text)
        env = hf_env({"HYPERFRAMES_PYTHON": sys.executable})
        p = subprocess.run(
            hf_cmd("tts", "--text-file", txt, "-v", voice_id, "-s", str(speed), "-o", out_wav, "--json"),
            capture_output=True, text=True, env=env,
        )
        if p.returncode:
            die("Kokoro TTS failed:\n" + (p.stdout + p.stderr)[-800:])
        res = parse_json_output(p.stdout, "hyperframes tts")
        if not res.get("ok"):
            die(f"Kokoro TTS failed: {res.get('error', 'unknown error')}")


def _pcm_to_wav_bytes(pcm, mime):
    rate_m = re.search(r"(?:^|;)\s*rate=(\d+)(?:;|$)", mime or "", re.I)
    rate = int(rate_m.group(1)) if rate_m else 24000
    hdr = bytearray(44)
    hdr[0:4] = b"RIFF"
    hdr[4:8] = (36 + len(pcm)).to_bytes(4, "little")
    hdr[8:12] = b"WAVE"
    hdr[12:16] = b"fmt "
    hdr[16:20] = (16).to_bytes(4, "little")
    hdr[20:22] = (1).to_bytes(2, "little")
    hdr[22:24] = (1).to_bytes(2, "little")
    hdr[24:28] = rate.to_bytes(4, "little")
    hdr[28:32] = (rate * 2).to_bytes(4, "little")
    hdr[32:34] = (2).to_bytes(2, "little")
    hdr[34:36] = (16).to_bytes(2, "little")
    hdr[36:40] = b"data"
    hdr[40:44] = len(pcm).to_bytes(4, "little")
    return bytes(hdr) + pcm


def synth_gemini(text, voice_id, model, style_prompt, out_wav, max_attempts=4):
    """Synthesize text via the public Gemini TTS REST API using GEMINI_API_KEY."""
    key = settings_key()
    if not key:
        die(f"Voice: gemini needs GEMINI_API_KEY in env or {SETTINGS_ENV} (key at https://aistudio.google.com/apikey).")
    modern = model.startswith("gemini-3.8-")
    content = {
        "type": "text",
        "text": (f"Read the following text with this delivery: {style_prompt}\n\n{text}" if (not modern and style_prompt) else text),
    }
    if modern and style_prompt:
        content["annotations"] = [{"type": "speech_metadata", "style": style_prompt}]
    body = {
        "model": model,
        "input": [{"type": "user_input", "content": [content]}],
        "response_format": {"type": "audio", "mime_type": "audio/wav"} if modern else {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": voice_id}]},
        "store": False,
    }
    raw_body = json.dumps(body).encode()
    last_err = None
    payload = None

    for attempt in range(max_attempts):
        req = urllib.request.Request(
            f"{API}/interactions",
            data=raw_body,
            headers={"x-goog-api-key": key, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                payload = json.loads(r.read() or b"{}")
            break
        except urllib.error.HTTPError as e:
            msg = e.read().decode(errors="replace")[:600].replace(key, "[redacted]")
            last_err = f"Gemini TTS HTTP {e.code}: {msg}"
            if e.code in RETRYABLE_HTTP_CODES and attempt + 1 < max_attempts:
                retry_after = 0.0
                if e.headers and e.headers.get("Retry-After"):
                    try:
                        retry_after = float(e.headers.get("Retry-After"))
                    except ValueError:
                        retry_after = 0.0
                backoff = min(30.0, max(retry_after, 1.5 * (2 ** attempt) + random.uniform(0.15, 0.75)))
                time.sleep(backoff)
                continue
            die(last_err)
        except (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionError, http.client.HTTPException) as e:
            last_err = f"Gemini TTS transient error: {str(e).replace(key, '[redacted]')}"
            if attempt + 1 < max_attempts:
                backoff = min(30.0, 1.5 * (2 ** attempt) + random.uniform(0.15, 0.75))
                time.sleep(backoff)
                continue
            die(last_err)
        except Exception as e:
            die(f"Gemini TTS request failed: {str(e).replace(key, '[redacted]')}")

    if payload is None:
        die(last_err or "Gemini TTS request failed")

    for step in payload.get("steps", []):
        if step.get("type") == "model_output":
            for item in step.get("content", []):
                if item.get("type") == "audio" and item.get("data"):
                    raw = base64.b64decode(item["data"])
                    mime = item.get("mime_type", "")
                    if not modern and mime.lower().startswith("audio/l16"):
                        raw = _pcm_to_wav_bytes(raw, mime)
                    open(out_wav, "wb").write(raw)
                    return
    die(f"Gemini TTS returned no audio: {json.dumps(payload)[:400]}")


def _decode_and_trim_speech(raw_audio, lead_pad=0.04, trail_pad=0.08, tempo=1.0):
    """Resample raw TTS clip to 48 kHz mono float32, optionally apply pitch-preserving atempo, and trim dead air."""
    with tempfile.TemporaryDirectory() as tmp:
        mono = os.path.join(tmp, "mono.wav")
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", raw_audio, "-vn"]
        eff_tempo = max(0.75, min(1.40, float(tempo or 1.0)))
        if abs(eff_tempo - 1.0) > 0.01:
            cmd += ["-af", f"atempo={eff_tempo:.4f}"]
        cmd += ["-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", mono]
        run(cmd)
        pcm, _ = read_wav_mono(mono)
    hop_s = 0.01
    hop = int(SR * hop_s)
    db = energy_db(pcm, SR, hop_s=hop_s)
    thr = silence_threshold(db)
    active = np.where(db > thr)[0]
    if len(active):
        i0 = max(0, int(active[0] * hop - lead_pad * SR))
        i1 = min(len(pcm), int((active[-1] + 1) * hop + trail_pad * SR))
        return pcm[i0:i1].astype(np.float32)
    return pcm.astype(np.float32)


def _pad_and_quantize_pcm(core_pcm, out_wav, tail_s=0.26, lead_s=0.08):
    """Add lead/tail breath margins, quantize to exact video frames (1600 samples/frame), and write out_wav."""
    lead = np.zeros(int(round(lead_s * SR)), dtype=np.float32)
    trail = np.zeros(int(round(tail_s * SR)), dtype=np.float32)
    combined = np.concatenate([lead, core_pcm.astype(np.float32), trail])
    n_frames = max(15, int(np.ceil(len(combined) / SAMPLES_PER_FRAME)))
    target_samples = n_frames * SAMPLES_PER_FRAME
    if len(combined) < target_samples:
        combined = np.concatenate([combined, np.zeros(target_samples - len(combined), dtype=np.float32)])
    else:
        combined = combined[:target_samples]
    write_wav_mono(out_wav, combined)
    return n_frames / FPS


def trim_and_pad_scene(raw_audio, out_wav, is_last=False, tail_s=None):
    """Trim leading/trailing dead air, add breath margins, and quantize to exact video frames."""
    core = _decode_and_trim_speech(raw_audio, lead_pad=0.04, trail_pad=0.08)
    eff_tail = tail_s if tail_s is not None else (0.50 if is_last else 0.26)
    return _pad_and_quantize_pcm(core, out_wav, tail_s=eff_tail)


def synth_scene_with_pauses(parts, mode, voice_val, speed, model, style_prompt, out_wav, tail_s):
    """Synthesize each text sub-segment, stitch exact silence for [breath]/[pause Xs] markers, then pad & quantize."""
    has_pauses = any(kind == "pause" for kind, _ in parts)
    stitched = []
    with tempfile.TemporaryDirectory() as tmp:
        for p_idx, (kind, val) in enumerate(parts):
            if kind == "pause":
                stitched.append(np.zeros(int(round(float(val) * SR)), dtype=np.float32))
            else:
                raw = os.path.join(tmp, f"seg_{p_idx}.wav")
                if mode == "kokoro":
                    synth_kokoro(val, voice_val, speed, raw)
                else:
                    synth_gemini(val, voice_val, model, style_prompt, raw)
                # Tighter inner margins when stitching around explicit pauses so pause durations remain exact.
                seg_pcm = _decode_and_trim_speech(
                    raw,
                    lead_pad=0.025 if has_pauses else 0.04,
                    trail_pad=0.045 if has_pauses else 0.08,
                    tempo=speed if mode == "gemini" else 1.0,
                )
                stitched.append(seg_pcm)
    core = np.concatenate(stitched) if stitched else np.zeros(0, dtype=np.float32)
    return _pad_and_quantize_pcm(core, out_wav, tail_s=tail_s)


def sync_script_times(script_path, updated_scenes):
    """Update start and end columns in script.md's ## Scenes table dynamically by header column index."""
    lines = open(script_path, encoding="utf-8").read().splitlines(keepends=True)
    by_line = {sc["line"]: sc for sc in updated_scenes}
    out = []
    in_scenes = False
    start_idx = None
    end_idx = None
    expected_cols = None

    for idx, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith("## "):
            in_scenes = s[3:].strip().lower().startswith("scenes")
            start_idx = end_idx = expected_cols = None
            out.append(line)
            continue

        if in_scenes and s.startswith("|") and start_idx is None:
            raw_hdr = line.rstrip("\r\n").strip()
            cols = [re.sub(r"[\s-]+", "_", c.strip().lower()) for c in raw_hdr.strip("|").split("|")]
            if "start" in cols and "end" in cols:
                start_idx = cols.index("start")
                end_idx = cols.index("end")
                expected_cols = len(cols)
            out.append(line)
            continue

        if in_scenes and idx in by_line and start_idx is not None and end_idx is not None:
            sc = by_line[idx]
            ending = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
            raw = line.rstrip("\r\n")
            lead_pipe = raw.lstrip().startswith("|")
            trail_pipe = raw.rstrip().endswith("|")
            lead_ws = raw[: len(raw) - len(raw.lstrip())]
            parts = raw.strip().strip("|").split("|")
            if len(parts) == expected_cols and max(start_idx, end_idx) < len(parts):
                parts[start_idx] = f" {sc['start']:.2f} "
                parts[end_idx] = f" {sc['end']:.2f} "
                rebuilt = "|".join(parts)
                if lead_pipe:
                    rebuilt = "|" + rebuilt
                if trail_pipe:
                    rebuilt = rebuilt + "|"
                out.append(lead_ws + rebuilt + ending)
                continue

        out.append(line)
    _atomic_write_text(script_path, "".join(out))


def format_scene_cues(words, base_t, prefix="+"):
    if not words:
        return "(none)"
    return " ".join(f"{w['text']}({prefix}{max(0.0, w['start'] - base_t):.2f})" for w in words)


def write_transcripts(paths, script, total_dur, scenes, narration_map, all_words):
    """Write both full-film work/transcript.md (grouped by chapters) and per-chapter work/chapters/<cid>_transcript.md."""
    chapters = compute_chapter_spans(script, scenes)
    lines = [
        "# transcript",
        "",
        f"Duration: {total_dur:.2f}s ({frames(total_dur)} frames at {FPS} fps). "
        f"Chapters: {len(chapters)}. Scenes: {len(scenes)}. Words: {len(all_words)}.",
        "Times inside `Cues (scene-local s)` are +0.00s from each scene's start; `Cues (chapter-local s)` are @0.00s from the chapter's start.",
        "",
    ]

    os.makedirs(paths["chapters_work"], exist_ok=True)
    for ch in chapters:
        cid = ch["id"]
        ch_t0 = ch["start"] if ch["start"] is not None else 0.0
        ch_t1 = ch["end"] if ch["end"] is not None else total_dur
        ch_dur = ch["duration"] if ch["duration"] is not None else max(0.0, ch_t1 - ch_t0)
        ch_mood = resolve_chapter_mood(ch, script)
        ch_scenes = ch.get("scenes", [])
        ch_words = [w for w in all_words if w["end"] > ch_t0 + 0.01 and w["start"] < ch_t1 - 0.01]

        lines.append(
            f"## Chapter {cid}: {ch['title']} [{ch_t0:.2f}-{ch_t1:.2f}] "
            f"(duration: {ch_dur:.2f}s, frames: {ch['n_frames']}, mode: {ch['mode']}, mood: {ch_mood})"
        )
        lines.append("")

        ch_lines = [
            f"# Chapter {cid}: {ch['title']}",
            "",
            f"Chapter-local span: 0.00s - {ch_dur:.2f}s ({ch['n_frames']} frames at {FPS} fps). "
            f"Mode: {ch['mode']}. Mood: {ch_mood}. Scenes: {len(ch_scenes)}. Words: {len(ch_words)}.",
        ]
        if ch.get("palette") or ch.get("motif") or ch.get("goal"):
            meta_bits = []
            if ch.get("palette"):
                meta_bits.append(f"Palette: {ch['palette']}")
            if ch.get("motif"):
                meta_bits.append(f"Motif: {ch['motif']}")
            if ch.get("goal"):
                meta_bits.append(f"Goal: {ch['goal']}")
            ch_lines.append(" | ".join(meta_bits))
        ch_lines.extend([
            "Use `@chapter_s` for chapter-level GSAP timelines (`graphics/<cid>.html`) and `+scene_s` for beat offsets within each scene.",
            "",
        ])

        for sc in ch_scenes:
            sid, t0, t1 = sc["id"], sc["start"], sc["end"]
            dur = t1 - t0
            ct0 = max(0.0, t0 - ch_t0)
            ct1 = max(ct0, t1 - ch_t0)
            shot_str = f", shot: {sc['shot']}" if sc.get("shot") else ""
            lines.append(f"### {sid} [{t0:.2f}-{t1:.2f}] (duration: {dur:.2f}s, chapter: @{ct0:.2f}-@{ct1:.2f}{shot_str})")
            ch_lines.append(f"## {sid} [@{ct0:.2f}-{ct1:.2f}] (duration: {dur:.2f}s{shot_str})")

            spoken = narration_map.get(sid, "").strip()
            if spoken:
                lines.append(spoken)
                ch_lines.append(spoken)

            local_words = [w for w in all_words if w["end"] > t0 + 0.02 and w["start"] < t1 - 0.02]
            if local_words:
                scene_cues = "Cues (scene-local s): " + format_scene_cues(local_words, t0, prefix="+")
                ch_cues = "Cues (chapter-local s): " + format_scene_cues(local_words, ch_t0, prefix="@")
                lines.append(scene_cues)
                lines.append(ch_cues)
                ch_lines.append(scene_cues)
                ch_lines.append(ch_cues)
                if ch_t0 > 0:
                    lines.append("Cues (global s): " + format_scene_cues(local_words, 0.0, prefix="@"))
            lines.append("")
            ch_lines.append("")

        ch_path = os.path.join(paths["chapters_work"], f"{cid}_transcript.md")
        _atomic_write_text(ch_path, "\n".join(ch_lines))

    _atomic_write_text(paths["transcript"], "\n".join(lines))


def _tokenize_spoken(text):
    clean = strip_pause_markers(text)
    if not clean:
        return []
    if not has_cjk(clean):
        return clean.split()
    return re.findall(
        r"[A-Za-z0-9_.'’%$-]+[.,!?;:]*|[\u3400-\u4dbf\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af][，。！？；：、,.!?;:]*|\S+",
        clean,
    )


def proportional_words(scenes, narration_map):
    """Fallback word timing when Captions: on is paired with Voice: none (respects pause markers & CJK)."""
    out = []
    for sc in scenes:
        raw = narration_map.get(sc["id"], "").strip()
        if not raw:
            continue
        parts = split_narration_pauses(raw)
        dur = sc["end"] - sc["start"]
        pad_l = min(0.12, dur * 0.1)
        pad_r = min(0.15, dur * 0.1)
        span = max(0.2, dur - pad_l - pad_r)

        pause_total = sum(v for k, v in parts if k == "pause")
        pause_scale = min(1.0, (span * 0.45) / pause_total) if pause_total > 0 else 1.0
        speech_span = max(0.15, span - pause_total * pause_scale)

        seg_tokens = [(_tokenize_spoken(v) if k == "text" else v) for k, v in parts]
        all_toks = [t for item in seg_tokens if isinstance(item, list) for t in item]
        if not all_toks:
            continue
        total_w = sum(max(2, len(t) + 1) for t in all_toks)
        cur = sc["start"] + pad_l
        for (kind, _), item in zip(parts, seg_tokens):
            if kind == "pause":
                cur += item * pause_scale
            else:
                for tok in item:
                    w = max(2, len(tok) + 1)
                    dt = speech_span * (w / total_w)
                    out.append({"text": tok, "start": round(cur, 3), "end": round(cur + dt * 0.9, 3)})
                    cur += dt
    return out


def _split_cjk_clauses(text, max_len=18):
    """Split Chinese/CJK narration into natural readable clauses without slicing words, numerals, or leaving 1-char orphans."""
    clean = re.sub(r"\s+", " ", (text or "").strip())
    if not clean:
        return []
    # Keep enumeration commas (、) intact unless a clause is too long
    raw_clauses = [c.strip() for c in re.findall(r"[^，。！？；：]+[，。！？；：]*", clean) if c.strip()]

    def _vlen(s):
        return sum(0.55 if ch.isascii() else 1.0 for ch in s)

    cn_num = set("零一二两三四五六七八九十百千万亿几多")
    pre_break = ("以及", "并且", "但是", "或者", "通过", "针对", "围绕", "超过", "来自", "因为", "所以", "而且", "然后", "接着", "守在", "直接", "自己")
    pre_break_1 = set("和与并但而让把将对向在从到经用以由像为")
    post_break_1 = set("的了着过里中上下前后时内、是")
    bad_tail = set("和与并但而让把将对向在从到经用以由仅很最每各这那守步衍")
    bad_head = set("的了着过器体者化度性员队骤出生")

    def _boundary_score(s, pos, target):
        left, right = s[:pos], s[pos:]
        a, b = s[pos - 1], s[pos]
        if a.isascii() and b.isascii() and (a.isalnum() or a in "._-/") and (b.isalnum() or b in "._-/"):
            return -999
        if a in cn_num and b in cn_num:
            return -999
        if _vlen(left.strip()) < 4.5 or _vlen(right.strip()) < 4.5:
            return -500
        score = -abs(pos - target) * 1.3
        if a == "、":
            score += 28
        if a.isspace() or b.isspace():
            score += 8
        if any(right.startswith(w) for w in pre_break):
            score += 28
        elif b in pre_break_1:
            score += 18
        if a in post_break_1:
            score += 14
        if a in bad_tail:
            score -= 26
        if b in bad_head:
            score -= 34
        if any(left.endswith(w) for w in ("智能", "校验", "代理", "服务", "安全", "攻击", "防御", "凭证", "存储", "权限", "模型", "衍生", "单次")):
            score -= 28
        return score

    out = []
    for cl in raw_clauses:
        if _vlen(cl) <= max_len:
            out.append(cl)
            continue
        rem = cl
        while rem:
            if _vlen(rem) <= max_len:
                out.append(rem.strip())
                break
            n_parts = max(2, math.ceil(_vlen(rem) / max_len))
            # Find char index corresponding to ~1/n_parts of visual length
            goal_v = _vlen(rem) / n_parts
            acc, target = 0.0, len(rem) // 2
            for idx, ch in enumerate(rem):
                acc += 0.55 if ch.isascii() else 1.0
                if acc >= goal_v:
                    target = idx + 1
                    break
            lo = max(4, target - 6)
            hi = min(len(rem) - 4, target + 6)
            while hi > lo and _vlen(rem[:hi]) > max_len + 1.5:
                hi -= 1
            cut = target if hi < lo else max(range(lo, hi + 1), key=lambda k: _boundary_score(rem, k, target))
            piece = rem[:cut].strip()
            if piece:
                out.append(piece)
            rem = rem[cut:].lstrip()
    return [c for c in out if c]


def align_cjk_scene(raw_text, pcm, sr=SR):
    """Align CJK narration clauses acoustically against actual TTS waveform energy spans and silence valleys."""
    parts = split_narration_pauses(raw_text)
    if not parts:
        return []
    dur = len(pcm) / sr
    hop_s = 0.01
    db = energy_db(pcm, sr, hop_s=hop_s)
    thr = silence_threshold(db)
    active = np.where(db > thr)[0]
    if not len(active):
        return []
    speech_start = max(0.0, active[0] * hop_s)
    speech_end = min(dur, (active[-1] + 1) * hop_s)

    # Detect internal speech islands separated by >= 0.14s acoustic pauses
    islands = []
    cur_s = active[0]
    cur_e = active[0]
    for a in active[1:]:
        if (a - cur_e) * hop_s >= 0.14:
            islands.append((cur_s * hop_s, (cur_e + 1) * hop_s))
            cur_s = a
        cur_e = a
    islands.append((cur_s * hop_s, (cur_e + 1) * hop_s))

    # Build flat list of (clause_text, pause_after_s)
    clauses = []
    for idx, (kind, val) in enumerate(parts):
        if kind == "pause":
            if clauses:
                clauses[-1] = (clauses[-1][0], clauses[-1][1] + float(val))
        else:
            for cl in _split_cjk_clauses(val):
                # Subtle extra weight for sentence-ending punctuation
                p_after = 0.22 if cl[-1:] in "。！？" else (0.12 if cl[-1:] in "，；：、" else 0.04)
                clauses.append((cl, p_after))
    if not clauses:
        return []

    # Map clauses across acoustic speech span proportionally to character weight + pause weight,
    # snapping starts/ends cleanly to active voice energy so captions never hang on silence.
    weights = []
    for cl, p_after in clauses:
        cjk_n = len(re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", cl))
        other_n = len(re.sub(r"[\u3400-\u4dbf\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af\s，。！？；：、,.!?;:]", "", cl))
        char_w = max(1.0, cjk_n * 1.0 + other_n * 0.45)
        weights.append((char_w, p_after))

    total_span = max(0.2, speech_end - speech_start)
    # Match explicit silence valleys when island count matches clause count, else energy-weighted allocation
    if len(islands) == len(clauses):
        return [
            {"text": cl, "start": round(float(s0), 3), "end": round(float(max(s0 + 0.12, s1)), 3)}
            for (cl, _), (s0, s1) in zip(clauses, islands)
        ]

    # Allocate total acoustic speech time across clauses using speech+pause weights, then tighten ends to energy
    raw_units = [cw * 0.21 + pa for cw, pa in weights]
    total_u = sum(raw_units) or 1.0
    out = []
    cur = speech_start
    for (cl, pa), (cw, _), ru in zip(clauses, weights, raw_units):
        slot = total_span * (ru / total_u)
        spoken_frac = (cw * 0.21) / max(0.05, ru)
        t0 = cur
        t1 = min(speech_end, cur + max(0.18, slot * min(0.96, spoken_frac + 0.08)))
        # Snap end back if trailing frames are silent
        k = min(len(db) - 1, int(t1 / hop_s))
        floor = int((t0 + 0.12) / hop_s)
        while k > floor and db[k] < thr:
            k -= 1
        t1 = max(t0 + 0.12, min(t1, k * hop_s + 0.05))
        out.append({"text": cl, "start": round(float(t0), 3), "end": round(float(t1), 3)})
        cur += slot
    return out


def _align_dirty_chapters(need_align, scenes, pcm_chunks, narration_map=None):
    """Align dirty scenes per chapter (acoustic CJK clause aligner for CJK scenes; chunked Parakeet for Latin)."""
    if not need_align:
        return
    narration_map = narration_map or {}
    parakeet_items = []
    for item in need_align:
        idx, c_wav, c_words = item
        sid = scenes[idx]["id"]
        raw_text = narration_map.get(sid, "").strip()
        if has_cjk(raw_text):
            _atomic_write_json(c_words, align_cjk_scene(raw_text, pcm_chunks[idx], sr=SR))
        else:
            parakeet_items.append(item)

    if not parakeet_items:
        return
    by_chapter = {}
    for item in parakeet_items:
        idx = item[0]
        by_chapter.setdefault(scenes[idx]["chapter"], []).append(item)

    for cid, items in by_chapter.items():
        # Pack chapter's dirty scenes into batches <= MAX_ALIGN_CHUNK_S
        batches = []
        cur_batch, cur_dur = [], 0.0
        for item in items:
            idx = item[0]
            s_dur = len(pcm_chunks[idx]) / SR
            if cur_batch and cur_dur + s_dur > MAX_ALIGN_CHUNK_S:
                batches.append(cur_batch)
                cur_batch, cur_dur = [], 0.0
            cur_batch.append(item)
            cur_dur += s_dur
        if cur_batch:
            batches.append(cur_batch)

        for batch in batches:
            if len(batch) == 1:
                _, c_wav, c_words = batch[0]
                _atomic_write_json(c_words, align_words(c_wav))
                continue
            with tempfile.TemporaryDirectory() as tmp:
                batch_wav = os.path.join(tmp, f"{cid}_align.wav")
                batch_pcms = []
                windows = []
                bt = 0.0
                for idx, _, c_words in batch:
                    pcm = pcm_chunks[idx]
                    d = len(pcm) / SR
                    batch_pcms.append(pcm)
                    windows.append((bt, bt + d, c_words))
                    bt += d
                write_wav_mono(batch_wav, np.concatenate(batch_pcms))
                batch_words = align_words(batch_wav)

            for b_i, (bt0, bt1, c_words) in enumerate(windows):
                lo = float("-inf") if b_i == 0 else bt0
                hi = float("inf") if b_i == len(windows) - 1 else bt1
                sliced = [
                    {
                        "text": w["text"],
                        "start": round(max(0.0, w["start"] - bt0), 3),
                        "end": round(max(0.04, min(bt1 - bt0, w["end"] - bt0)), 3),
                    }
                    for w in batch_words
                    if lo <= 0.5 * (w["start"] + w["end"]) < hi
                ]
                _atomic_write_json(c_words, sliced)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--no-sync", action="store_true", help="Do not update start/end times inside script.md")
    ap.add_argument("--workers", type=int, default=4, help="Parallel workers for Gemini cloud TTS (default: 4)")
    a = ap.parse_args()

    paths = project_paths(a.project)
    os.makedirs(paths["work"], exist_ok=True)
    script = parse_script(paths["script"])
    mode, voice_val = resolve_voice(script, paths["root"])

    if mode == "none":
        scenes = validate_scenes(script, paths["root"], check_files=False)
        total_dur = frames(scenes[-1]["end"]) / FPS
        write_wav_mono(paths["narration"], np.zeros(int(round(total_dur * SR)), dtype=np.float32))
        words = proportional_words(scenes, script["narration"]) if captions_enabled(script, paths["root"]) else []
        _atomic_write_json(paths["words"], words)
        write_transcripts(paths, script, total_dur, scenes, script["narration"], words)
        print(f"Unvoiced timeline ready: {len(scenes)} scenes across {len(script['chapters'])} chapter(s), {total_dur:.2f}s -> {paths['transcript']}")
        return

    if mode == "file":
        if not os.path.isfile(voice_val):
            die(f"voice audio file not found: {voice_val}")
        run(["ffmpeg", "-v", "error", "-y", "-i", voice_val, "-vn", "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", paths["narration"]])
        _, _, dur = probe(paths["narration"])
        words = align_words_chunked(paths["narration"])
        _atomic_write_json(paths["words"], words)
        scenes = validate_scenes(script, paths["root"], dur, check_files=False)
        write_transcripts(paths, script, dur, scenes, script["narration"], words)
        print(f"Aligned {len(words)} words across {len(script['chapters'])} chapter(s) ({dur:.2f}s) -> {paths['words']} and {paths['transcript']}")
        return

    # mode in ("kokoro", "gemini")
    if not script["scenes"]:
        die("script.md has no rows under '## Scenes'")
    if mode == "kokoro" and any(has_cjk(t) for t in script["narration"].values()):
        die(
            "Kokoro ONNX uses espeak-ng cmn IPA instead of misaki-zh phonemes, which corrupts "
            "Mandarin/CJK pronunciation. Set 'Voice: gemini:Orus' (male, best bilingual tech narrator) "
            "or 'Voice: gemini:Leda' in script.md instead."
        )
    speed = float(setting(script, "voice speed", "1.0"))
    style_prompt = setting(script, "voice style", "")
    model = setting(script, "voice model", GEMINI_TTS_MODEL)
    chapter_breath = float(script["chapter_breath"])
    cache_dir = os.path.join(paths["work"], "voice_cache")
    os.makedirs(cache_dir, exist_ok=True)

    chapters = script["chapters"]
    non_final_ch_ends = {ch["scene_ids"][-1] for ch in chapters[:-1] if ch["scene_ids"]}
    n_scenes = len(script["scenes"])

    # Plan synthesis jobs and cache keys first so Gemini TTS can run in parallel cleanly.
    jobs = []
    synth_tasks = []
    for idx, sc in enumerate(script["scenes"]):
        sid = sc["id"]
        raw_text = script["narration"].get(sid, "").strip()
        is_last = idx == n_scenes - 1
        if is_last:
            tail_s = 0.50
        elif sid in non_final_ch_ends:
            tail_s = chapter_breath
        else:
            tail_s = 0.26

        parts = split_narration_pauses(raw_text) if raw_text else []
        has_speech = any(k == "text" for k, _ in parts)
        if parts:
            sig = json.dumps([
                mode,
                "api" if mode == "gemini" else "kokoro",
                voice_val,
                speed,
                style_prompt if mode == "gemini" else "",
                model if mode == "gemini" else "",
                round(tail_s, 3),
                parts,
            ], ensure_ascii=False)
            h = hashlib.sha256(sig.encode("utf-8")).hexdigest()[:16]
            c_wav = os.path.join(cache_dir, f"{sid}-{h}.wav")
            c_words = os.path.join(cache_dir, f"{sid}-{h}.words.json")
            jobs.append({"idx": idx, "sc": sc, "parts": parts, "has_speech": has_speech, "c_wav": c_wav, "c_words": c_words, "tail_s": tail_s})
            if not os.path.isfile(c_wav):
                synth_tasks.append((idx, parts, c_wav, tail_s))
        else:
            jobs.append({"idx": idx, "sc": sc, "parts": [], "has_speech": False, "c_wav": None, "c_words": None, "tail_s": tail_s})

    if synth_tasks:
        workers = max(1, int(a.workers)) if mode == "gemini" else 1
        if workers > 1 and len(synth_tasks) > 1:
            with ThreadPoolExecutor(max_workers=min(workers, len(synth_tasks))) as pool:
                futs = {
                    pool.submit(
                        synth_scene_with_pauses, parts, mode, voice_val, speed, model, style_prompt, c_wav, tail_s
                    ): idx
                    for idx, parts, c_wav, tail_s in synth_tasks
                }
                for fut in as_completed(futs):
                    fut.result()
        else:
            for _, parts, c_wav, tail_s in synth_tasks:
                synth_scene_with_pauses(parts, mode, voice_val, speed, model, style_prompt, c_wav, tail_s)

    pcm_chunks = []
    scene_meta = []
    need_align = []
    cursor_frames = 0

    for job in jobs:
        idx = job["idx"]
        sc = job["sc"]
        c_wav, c_words = job["c_wav"], job["c_words"]
        if c_wav:
            pcm, _ = read_wav_mono(c_wav)
            # Enforce exact integer-frame length even on legacy cached files
            n_fr = max(15, int(round(len(pcm) / SAMPLES_PER_FRAME)))
            target = n_fr * SAMPLES_PER_FRAME
            if len(pcm) < target:
                pcm = np.concatenate([pcm, np.zeros(target - len(pcm), dtype=np.float32)])
            elif len(pcm) > target:
                pcm = pcm[:target]
            if job["has_speech"] and not os.path.isfile(c_words):
                need_align.append((idx, c_wav, c_words))
            elif not job["has_speech"] and not os.path.isfile(c_words):
                _atomic_write_json(c_words, [])
        else:
            dur_raw = (sc["end"] - sc["start"]) if (sc["start"] is not None and sc["end"] is not None and sc["end"] > sc["start"]) else 2.5
            n_fr = max(15, frames(dur_raw))
            pcm = np.zeros(n_fr * SAMPLES_PER_FRAME, dtype=np.float32)

        t0 = cursor_frames / FPS
        cursor_frames += n_fr
        t1 = cursor_frames / FPS
        pcm_chunks.append(pcm)
        sc["start"] = round(t0, 2)
        sc["end"] = round(t1, 2)
        scene_meta.append((t0, t1, c_words))

    full_pcm = np.concatenate(pcm_chunks) if pcm_chunks else np.zeros(SAMPLES_PER_FRAME, dtype=np.float32)
    write_wav_mono(paths["narration"], full_pcm)
    total_dur = cursor_frames / FPS
    script["scenes"][-1]["end"] = round(total_dur, 2)

    _align_dirty_chapters(need_align, script["scenes"], pcm_chunks, script["narration"])

    all_words = []
    for t0, _, c_words in scene_meta:
        if c_words and os.path.isfile(c_words):
            for k, w in enumerate(json.load(open(c_words, encoding="utf-8"))):
                prev = all_words[-1] if all_words else None
                if k == 0 and prev and prev["text"] == w["text"] and w["start"] + t0 - prev["end"] < 0.05:
                    continue
                all_words.append({
                    "text": w["text"],
                    "start": round(w["start"] + t0, 3),
                    "end": round(w["end"] + t0, 3),
                })

    _atomic_write_json(paths["words"], all_words)
    if not a.no_sync:
        sync_script_times(paths["script"], script["scenes"])
    write_transcripts(paths, script, total_dur, script["scenes"], script["narration"], all_words)
    print(
        f"Narrated {n_scenes} scenes across {len(chapters)} chapter(s) ({mode}:{voice_val}), "
        f"{len(all_words)} words, {total_dur:.2f}s -> {paths['transcript']}"
    )


if __name__ == "__main__":
    main()
