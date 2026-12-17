"""Procedural motion-graphics sound effects and multi-chapter ambient synth score engine.
Synthesizes studio-clean motion cues (whooshes, sub-drops, risers, rumbles, chimes, pops, ticks,
chapter_turn, reveal) and speech-pocketed multi-mood ambient beds in pure NumPy at 48 kHz stereo
with float32 buffers and FFT/block low-pass filtering so 600s renders in < 3s and < 250 MB RAM."""
import re

import numpy as np

try:
    from common import parse_sound_line
except ImportError:
    def parse_sound_line(line, line_no=0):
        """Parse '- @s05:iron: rumble 0.8 2.2s pan=-0.3' -> dict(anchor, kind, intensity, duration, pan)."""
        s = re.sub(r"^-\s*", "", line.strip())
        m = re.match(r"^(@[A-Za-z0-9_-]+(?::[^:]+?)?(?:[+-]\d+(?:\.\d+)?)?|\d+(?:\.\d+)?)\s*:\s*(.+)$", s)
        if not m:
            raise ValueError(f"script.md line {line_no}: sound cue must look like '- @s03:word: chime 0.8', got '{line.strip()}'")
        anchor, rest = m.group(1).strip(), m.group(2).strip()
        tokens = rest.split()
        if not tokens:
            raise ValueError(f"script.md line {line_no}: missing sound effect name in '{line.strip()}'")
        kind = tokens[0].lower()
        intensity, duration, pan = 1.0, None, 0.0
        for tok in tokens[1:]:
            low = tok.lower()
            if low.startswith("pan="):
                pan = float(low.split("=", 1)[1])
            elif low.startswith("dur="):
                duration = float(low.split("=", 1)[1].rstrip("s"))
            elif low.endswith("s") and re.fullmatch(r"\d+(?:\.\d+)?s", low):
                duration = float(low[:-1])
            elif re.fullmatch(r"\d+(?:\.\d+)?", low):
                intensity = float(low)
        return {"anchor": anchor, "kind": kind, "intensity": intensity, "duration": duration, "pan": pan, "line": line_no}

SR = 48000

CHORD_BANKS = {
    "cosmic": [
        (73.42, 146.83, 220.00, 261.63, 329.63, 440.00),   # Dm9
        (58.27, 116.54, 174.61, 220.00, 293.66, 392.00),   # Bbmaj9(#11)
        (87.31, 174.61, 261.63, 329.63, 392.00, 523.25),   # Fmaj9
        (65.41, 130.81, 196.00, 246.94, 293.66, 392.00),   # Cmaj9
    ],
    "warm": [
        (87.31, 174.61, 220.00, 261.63, 392.00),           # Fmaj9
        (73.42, 146.83, 220.00, 261.63, 329.63),           # Dm9
        (58.27, 116.54, 174.61, 220.00, 293.66),           # Bbmaj7
        (65.41, 130.81, 196.00, 220.00, 329.63),           # C6/9
    ],
    "minimal": [
        (73.42, 146.83, 220.00, 329.63),                   # D5 add9
        (65.41, 130.81, 196.00, 293.66),                   # C5 add9
        (58.27, 116.54, 174.61, 261.63),                   # Bb5 add9
        (65.41, 130.81, 196.00, 293.66),                   # C5 add9
    ],
    "tension": [
        (73.42, 146.83, 220.00, 233.08, 329.63),           # Dm(add9, b6)
        (65.41, 130.81, 196.00, 233.08, 293.66),           # Cm9
        (58.27, 116.54, 174.61, 207.65, 293.66),           # Bbm(maj7/9) suspense
        (55.00, 110.00, 164.81, 233.08, 277.18),           # A7(b9) resolve tension
    ],
    "wonder": [
        (87.31, 174.61, 261.63, 329.63, 392.00, 493.88),   # Fmaj9(#11) lydian lift
        (98.00, 196.00, 293.66, 329.63, 440.00, 587.33),   # G6/9 open
        (55.00, 110.00, 164.81, 246.94, 293.66, 392.00),   # Am11 airy
        (65.41, 130.81, 196.00, 293.66, 329.63, 493.88),   # Cmaj9 wide
    ],
    "resolve": [
        (73.42, 146.83, 220.00, 293.66, 369.99, 440.00),   # Dmaj9 warm bright
        (98.00, 196.00, 246.94, 293.66, 369.99, 440.00),   # Gmaj9
        (61.74, 123.47, 185.00, 220.00, 293.66, 369.99),   # Bm9
        (55.00, 110.00, 164.81, 220.00, 277.18, 369.99),   # A6/9
    ],
    "pulse": [
        (73.42, 146.83, 220.00, 261.63, 349.23),           # Dm7
        (65.41, 130.81, 196.00, 293.66, 392.00),           # Csus2
        (58.27, 116.54, 174.61, 220.00, 293.66),           # Bbmaj7
        (55.00, 110.00, 196.00, 261.63, 329.63),           # Am7
    ],
    "focus": [
        (55.00, 110.00, 164.81, 246.94, 261.63),           # Am9
        (87.31, 174.61, 220.00, 261.63, 329.63),           # Fmaj7
        (65.41, 130.81, 196.00, 293.66, 329.63),           # Cmaj9
        (98.00, 196.00, 261.63, 293.66, 392.00),           # Gsus4
    ],
}

MOOD_PROFILES = {
    "cosmic":  {"chord_dur": 8.5, "lp_hz": 680.0, "pulse_hz": 0.0,  "pulse_depth": 0.0,  "harm2": 0.22, "detune": 0.0022, "shimmer": 0.0},
    "warm":    {"chord_dur": 8.0, "lp_hz": 720.0, "pulse_hz": 0.0,  "pulse_depth": 0.0,  "harm2": 0.24, "detune": 0.0018, "shimmer": 0.0},
    "minimal": {"chord_dur": 9.5, "lp_hz": 580.0, "pulse_hz": 0.0,  "pulse_depth": 0.0,  "harm2": 0.12, "detune": 0.0014, "shimmer": 0.0},
    "tension": {"chord_dur": 7.0, "lp_hz": 540.0, "pulse_hz": 1.5,  "pulse_depth": 0.15, "harm2": 0.18, "detune": 0.0032, "shimmer": 0.0},
    "wonder":  {"chord_dur": 9.0, "lp_hz": 820.0, "pulse_hz": 0.0,  "pulse_depth": 0.0,  "harm2": 0.28, "detune": 0.0026, "shimmer": 0.08},
    "resolve": {"chord_dur": 9.5, "lp_hz": 780.0, "pulse_hz": 0.0,  "pulse_depth": 0.0,  "harm2": 0.26, "detune": 0.0020, "shimmer": 0.06},
    "pulse":   {"chord_dur": 6.5, "lp_hz": 640.0, "pulse_hz": 2.0,  "pulse_depth": 0.22, "harm2": 0.20, "detune": 0.0018, "shimmer": 0.0},
    "focus":   {"chord_dur": 7.5, "lp_hz": 600.0, "pulse_hz": 1.25, "pulse_depth": 0.12, "harm2": 0.14, "detune": 0.0015, "shimmer": 0.0},
}


def _next_smooth_len(n):
    """Smallest 2-3-5 smooth integer >= n for fast pocketfft transforms."""
    n = max(16, int(n))
    best = 1 << (n - 1).bit_length()
    p5 = 1
    while p5 < best:
        p3 = p5
        while p3 < best:
            rem = (n + p3 - 1) // p3
            p2 = 1 << (rem - 1).bit_length() if rem > 1 else 1
            cand = p3 * p2
            if cand < best:
                best = cand
            p3 *= 3
        p5 *= 5
    return best


def _one_pole_lp(x, cutoff_hz, sr=SR):
    """Fast FFT 1-pole low-pass filter (or exact short recursion); keeps speech band uncluttered."""
    n = len(x)
    if n == 0:
        return x.astype(np.float32, copy=False)
    fc = max(20.0, float(cutoff_hz))
    if n <= 4096 and x.ndim == 1:
        rc = 1.0 / (2.0 * np.pi * fc)
        dt = 1.0 / sr
        alpha = dt / (rc + dt)
        out = np.empty(n, dtype=np.float32)
        y = 0.0
        for i in range(n):
            y += alpha * (float(x[i]) - y)
            out[i] = y
        return out
    pad = min(4096, max(64, int(sr / fc * 3)))
    n_fft = _next_smooth_len(n + pad)
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / sr)
    h = (1.0 / (1.0 + 1j * (freqs / fc))).astype(np.complex64)
    if x.ndim == 2:
        X = np.fft.rfft(x, n=n_fft, axis=0)
        X *= h[:, None]
        return np.fft.irfft(X, n=n_fft, axis=0)[:n].astype(np.float32)
    X = np.fft.rfft(x, n=n_fft)
    X *= h
    return np.fft.irfft(X, n=n_fft)[:n].astype(np.float32)


def _stereo_pan(mono, pan=0.0):
    """Equal-power stereo panner (-1.0 left .. +1.0 right)."""
    p = float(np.clip(pan, -1.0, 1.0))
    angle = (p + 1.0) * (np.pi / 4.0)
    m = np.asarray(mono, dtype=np.float32)
    return np.column_stack([m * np.float32(np.cos(angle)), m * np.float32(np.sin(angle))])


def _fade_edges(sig, attack_s=0.008, release_s=0.03, sr=SR):
    n = len(sig)
    if n == 0:
        return sig
    na = min(n // 2, max(1, int(attack_s * sr)))
    nr = min(n // 2, max(1, int(release_s * sr)))
    out = np.asarray(sig, dtype=np.float32).copy()
    if na > 1:
        env_a = (0.5 * (1.0 - np.cos(np.pi * np.linspace(0.0, 1.0, na, dtype=np.float32)))).astype(np.float32)
        if out.ndim == 2:
            out[:na] *= env_a[:, None]
        else:
            out[:na] *= env_a
    if nr > 1:
        env_r = (0.5 * (1.0 + np.cos(np.pi * np.linspace(0.0, 1.0, nr, dtype=np.float32)))).astype(np.float32)
        if out.ndim == 2:
            out[-nr:] *= env_r[:, None]
        else:
            out[-nr:] *= env_r
    return out


def _fade_edges_inplace(bed, attack_s=0.8, release_s=1.2, sr=SR):
    """Apply smooth raised-cosine fade in/out in-place with negligible temporary RAM."""
    n = len(bed)
    if n == 0:
        return bed
    na = min(n // 2, max(1, int(attack_s * sr)))
    nr = min(n // 2, max(1, int(release_s * sr)))
    if na > 1:
        env_a = (0.5 * (1.0 - np.cos(np.pi * np.linspace(0.0, 1.0, na, dtype=np.float32)))).astype(np.float32)
        bed[:na] *= env_a[:, None]
    if nr > 1:
        env_r = (0.5 * (1.0 + np.cos(np.pi * np.linspace(0.0, 1.0, nr, dtype=np.float32)))).astype(np.float32)
        bed[-nr:] *= env_r[:, None]
    return bed


def _stereo_wash(stereo, sr=SR):
    """Lush stereo feedback delay wash (Haas + multi-tap) for short cues."""
    out = np.asarray(stereo, dtype=np.float32).copy()
    return _stereo_wash_inplace(out, sr=sr)


def _stereo_wash_inplace(stereo, sr=SR):
    """Exact in-place multi-tap stereo wash iterating backwards so zero extra full-length buffer is allocated."""
    n = len(stereo)
    taps = [(int(delay_s * sr), np.float32(gain), swap) for delay_s, gain, swap in (
        (0.113, 0.26, 0), (0.179, 0.22, 1), (0.293, 0.16, 1), (0.419, 0.12, 0)
    )]
    valid = [t for t in taps if 0 < t[0] < n]
    if not valid:
        return stereo
    min_d = min(d for d, _, _ in valid)
    block = max(1, min(min_d, 16384))
    # Walking backwards by step <= min_d guarantees stereo[i - d : j - d] is strictly unmodified original signal.
    end = n
    while end > min_d:
        start = max(min_d, end - block)
        dst = stereo[start:end]
        for d, gain, swap in valid:
            s0 = start - d
            if s0 >= 0:
                src = stereo[s0:end - d]
                if swap:
                    dst[:, 0] += src[:, 1] * gain
                    dst[:, 1] += src[:, 0] * gain
                else:
                    dst += src * gain
            else:
                e0 = end - d
                if e0 > 0:
                    off = -s0
                    src = stereo[0:e0]
                    if swap:
                        dst[off:, 0] += src[:, 1] * gain
                        dst[off:, 1] += src[:, 0] * gain
                    else:
                        dst[off:] += src * gain
        end = start
    return stereo


def _catmull_rom_weights(factor):
    """Return (4, factor) float32 Catmull-Rom basis weights for integer upsampling."""
    t = np.arange(factor, dtype=np.float32) / np.float32(factor)
    t2 = t * t
    t3 = t2 * t
    return np.stack([
        np.float32(0.5) * (-t + np.float32(2.0) * t2 - t3),
        np.float32(0.5) * (np.float32(2.0) - np.float32(5.0) * t2 + np.float32(3.0) * t3),
        np.float32(0.5) * (t + np.float32(4.0) * t2 - np.float32(3.0) * t3),
        np.float32(0.5) * (-t2 + t3),
    ], axis=0)


def _catmull_rom_add_inplace(dst, y_low, factor):
    """Cache-friendly float32 Catmull-Rom cubic upsampling added directly into dst."""
    m_hi = len(dst)
    if factor == 1:
        dst += y_low[:m_hi]
        return
    n_low = len(y_low)
    padded = np.empty((n_low + 3, 2), dtype=np.float32)
    padded[0] = y_low[0]
    padded[1:n_low + 1] = y_low
    padded[n_low + 1] = y_low[-1]
    padded[n_low + 2] = y_low[-1]
    W = _catmull_rom_weights(factor)  # (4, factor)
    blk = 4096
    for i0 in range(0, n_low, blk):
        i1 = min(n_low, i0 + blk)
        hi0 = i0 * factor
        hi1 = min(m_hi, i1 * factor)
        if hi1 <= hi0:
            break
        m = i1 - i0
        # Stack 4 stencil taps (m, 2, 4) and contract with W (4, factor) -> (m, 2, factor) -> (m*factor, 2)
        p = np.stack([padded[i0:i1], padded[i0 + 1:i1 + 1], padded[i0 + 2:i1 + 2], padded[i0 + 3:i1 + 3]], axis=2)
        up = np.matmul(p, W).transpose(0, 2, 1).reshape(m * factor, 2)
        dst[hi0:hi1] += up[:hi1 - hi0]


def _lp_low(chunk_low, lp_hz, sr_low):
    """Apply exact 1-pole LP via FFT at sr_low in float32."""
    m_low = len(chunk_low)
    pad_low = min(512, max(32, int(sr_low / max(50.0, lp_hz) * 3)))
    n_fft_low = _next_smooth_len(m_low + pad_low)
    X_low = np.fft.rfft(chunk_low, n=n_fft_low, axis=0)
    freqs = np.fft.rfftfreq(n_fft_low, d=1.0 / sr_low)
    h = (1.0 / (1.0 + 1j * (freqs / max(20.0, lp_hz)))).astype(np.complex64)
    nyq = 0.5 * sr_low
    roll = np.clip((nyq - freqs) / (0.15 * nyq), 0.0, 1.0)
    h *= (0.5 - 0.5 * np.cos(np.pi * roll)).astype(np.float32)
    X_low *= h[:, None]
    return np.fft.irfft(X_low, n=n_fft_low, axis=0)[:m_low].astype(np.float32)


def _normalize_segments(duration, mood, chapter_segments):
    if not chapter_segments:
        return [(0.0, float(duration), (mood or "cosmic").strip().lower())]
    cleaned = []
    for seg in chapter_segments:
        s0, s1, sm = float(seg[0]), float(seg[1]), str(seg[2] or mood or "cosmic").strip().lower()
        s0 = max(0.0, min(float(duration), s0))
        s1 = max(s0, min(float(duration), s1))
        if s1 > s0:
            cleaned.append((s0, s1, sm))
    if not cleaned:
        return [(0.0, float(duration), (mood or "cosmic").strip().lower())]
    cleaned.sort(key=lambda x: x[0])
    return cleaned


def _segment_boundary_envelope_low(t_start_s, m_low, sr_low, seg_start, seg_end, xf_in, xf_out):
    """Raised-cosine segment envelope evaluated at sr_low centered at chapter boundaries."""
    t_end_s = t_start_s + m_low / sr_low
    need_in = xf_in > 0.0 and t_start_s < (seg_start + 0.5 * xf_in)
    need_out = xf_out > 0.0 and t_end_s > (seg_end - 0.5 * xf_out)
    if not need_in and not need_out:
        return None
    t = np.float32(t_start_s) + np.arange(m_low, dtype=np.float32) / np.float32(sr_low)
    env = np.ones(m_low, dtype=np.float32)
    if need_in:
        u = np.clip((t - np.float32(seg_start - 0.5 * xf_in)) / np.float32(xf_in), 0.0, 1.0)
        env *= np.float32(0.5) * (np.float32(1.0) - np.cos(np.float32(np.pi) * u))
    if need_out:
        u = np.clip((t - np.float32(seg_end - 0.5 * xf_out)) / np.float32(xf_out), 0.0, 1.0)
        env *= np.float32(0.5) * (np.float32(1.0) + np.cos(np.float32(np.pi) * u))
    return env


def synth_ambient_score(duration, mood="cosmic", sr=SR, chapter_segments=None):
    """Generate a warm, slow-evolving stereo float32 ambient synth bed pocketed around spoken voice.
    When chapter_segments=[(start_s, end_s, mood), ...] is given, smoothly crossfades across chapters
    using 2.75s raised-cosine blends and varies chord voicing, LP warmth, and muted pulse density per mood."""
    duration = max(0.05, float(duration))
    n = max(1, int(round(duration * sr)))
    bed = np.zeros((n, 2), dtype=np.float32)

    segs = _normalize_segments(duration, mood, chapter_segments)
    # Compute symmetric boundary crossfade widths (2.75s default, clamped for short chapters).
    n_segs = len(segs)
    b_xf = []
    for k in range(n_segs - 1):
        d_prev = segs[k][1] - segs[k][0]
        d_next = segs[k + 1][1] - segs[k + 1][0]
        b_xf.append(min(2.75, 0.45 * d_prev, 0.45 * d_next))

    # Pad harmonics sit below 1.6 kHz; synthesizing at sr/8 (6 kHz at 48 kHz) cuts trig work 8x with zero aliasing.
    decim = 8 if (sr % 8 == 0 and sr >= 32000) else (4 if (sr % 4 == 0 and sr >= 16000) else 1)
    sr_low = sr / decim
    two_pi = np.float32(2.0 * np.pi)

    for seg_idx, (seg_start, seg_end, seg_mood) in enumerate(segs):
        key = seg_mood if seg_mood in CHORD_BANKS else "cosmic"
        chords = CHORD_BANKS[key]
        prof = MOOD_PROFILES[key]
        chord_dur = prof["chord_dur"]
        lp_hz = prof["lp_hz"]
        pulse_hz = prof["pulse_hz"]
        pulse_depth = prof["pulse_depth"]
        harm2 = np.float32(prof["harm2"])
        detune_amt = prof["detune"]
        shimmer_amt = np.float32(prof["shimmer"])

        xf_in = b_xf[seg_idx - 1] if seg_idx > 0 else 0.0
        xf_out = b_xf[seg_idx] if seg_idx < n_segs - 1 else 0.0
        win_start = max(0.0, seg_start - 0.5 * xf_in)
        win_end = min(duration, seg_end + 0.5 * xf_out)
        seg_span = win_end - win_start
        if seg_span <= 0:
            continue

        chord_xf = min(2.4, max(0.4, 0.35 * chord_dur))
        n_slots = max(1, int(np.ceil(seg_span / chord_dur)) + 1)

        for slot in range(n_slots):
            t0 = win_start + slot * chord_dur - (chord_xf if slot > 0 else 0.0)
            t1 = win_start + (slot + 1) * chord_dur + chord_xf
            i0 = max(0, int(round(max(win_start, t0) * sr)))
            i1 = min(n, int(round(min(win_end, t1) * sr)))
            if i1 <= i0:
                continue
            m_hi = i1 - i0
            m_low = max(4, int(np.ceil(m_hi / decim)))
            t = (np.arange(m_low, dtype=np.float32) / np.float32(sr_low))
            freqs = chords[(slot + seg_idx) % len(chords)]

            # Smooth raised-cosine crossfade envelope per chord slot at sr_low.
            env_low = np.ones(m_low, dtype=np.float32)
            fi = min(m_low // 2, int(chord_xf * sr_low)) if slot > 0 else min(m_low // 3, int(1.1 * sr_low))
            fo = min(m_low // 2, int(chord_xf * sr_low))
            if fi > 1:
                env_low[:fi] = np.float32(0.5) * (np.float32(1.0) - np.cos(np.float32(np.pi) * np.linspace(0.0, 1.0, fi, dtype=np.float32)))
            if fo > 1:
                env_low[-fo:] = np.float32(0.5) * (np.float32(1.0) + np.cos(np.float32(np.pi) * np.linspace(0.0, 1.0, fo, dtype=np.float32)))

            if pulse_hz > 0.0 and pulse_depth > 0.0:
                pulse_t = t + np.float32(i0 / sr)
                pulse_wave = np.float32(0.5) + np.float32(0.5) * np.sin(two_pi * np.float32(pulse_hz) * pulse_t)
                pulse_env = np.float32(1.0 - pulse_depth) + np.float32(pulse_depth) * (pulse_wave * pulse_wave)
            else:
                pulse_env = None

            chunk_low = np.zeros((m_low, 2), dtype=np.float32)
            for idx, f in enumerate(freqs):
                # Weight bass/low-mid warmly; keep upper voices delicate so 1-3 kHz stays clear for speech.
                weight = np.float32(0.42 if idx == 0 else (0.30 if idx == 1 else 0.16 / (1.0 + 0.32 * (idx - 2))))
                detune = 1.0 + detune_amt if (idx % 2 == 0) else 1.0 - detune_amt
                ph_l = np.float32(0.7 * idx + 0.4 * slot + 0.3 * seg_idx)
                ph_r = np.float32(1.9 * idx + 0.9 * slot + 0.5 * seg_idx)
                lfo = np.float32(0.85) + np.float32(0.15) * np.sin(two_pi * np.float32(0.09 + 0.02 * idx) * t + np.float32(idx))
                if pulse_env is not None and idx >= 1:
                    lfo = lfo * pulse_env

                th_l = two_pi * np.float32(f) * t + ph_l
                th_r = two_pi * np.float32(f * detune) * t + ph_r
                s_l = np.sin(th_l)
                s_r = np.sin(th_r)
                # Second harmonic via trig identity sin(2a) = 2*sin(a)*cos(a) avoids extra phase arrays.
                sig_l = s_l + harm2 * (np.float32(2.0) * s_l * np.cos(th_l))
                sig_r = s_r + harm2 * (np.float32(2.0) * s_r * np.cos(th_r))
                if shimmer_amt > 0.0 and idx == len(freqs) - 1 and f * 2.0 < 0.4 * sr_low:
                    sig_l = sig_l + shimmer_amt * np.sin(two_pi * np.float32(f * 2.0) * t + ph_r)
                    sig_r = sig_r + shimmer_amt * np.sin(two_pi * np.float32(f * 2.0 / detune) * t + ph_l)
                w_lfo = weight * lfo
                chunk_low[:, 0] += w_lfo * sig_l
                chunk_low[:, 1] += w_lfo * sig_r

            chunk_low *= env_low[:, None]
            y_low = _lp_low(chunk_low, lp_hz, sr_low)
            b_env = _segment_boundary_envelope_low(i0 / sr, m_low, sr_low, seg_start, seg_end, xf_in, xf_out)
            if b_env is not None:
                y_low *= b_env[:, None]
            _catmull_rom_add_inplace(bed[i0:i1], y_low, decim)

    _stereo_wash_inplace(bed, sr=sr)
    peak = max(float(bed.max()), float(-bed.min())) + 1e-9
    bed *= np.float32(0.22 / peak)
    return _fade_edges_inplace(bed, attack_s=0.8, release_s=1.2, sr=sr)


def synth_cue(kind, intensity=1.0, pan=0.0, duration=None, seed=0, sr=SR):
    """Synthesize a single stereo float32 sound effect cue at 48 kHz."""
    kind = (kind or "tap").strip().lower()
    gain = float(np.clip(intensity, 0.05, 2.0))
    rng = np.random.default_rng(101 + abs(hash((kind, seed))) % 10000)

    if kind == "tap":
        n = int((duration or 0.045) * sr)
        x = rng.standard_normal(n) * np.exp(-np.linspace(0, 9.5, n))
        x = np.convolve(x, np.ones(18) / 18, "same")
        x /= np.max(np.abs(x)) + 1e-9
        return _stereo_pan(x * 0.045 * gain, pan)

    if kind == "tick":
        n = int((duration or 0.038) * sr)
        t = np.arange(n, dtype=np.float64) / sr
        x = (0.7 * np.sin(2 * np.pi * 1380 * t) + 0.3 * np.sin(2 * np.pi * 2850 * t)) * np.exp(-t * 135.0)
        x /= np.max(np.abs(x)) + 1e-9
        return _fade_edges(_stereo_pan(x * 0.048 * gain, pan), 0.001, 0.008, sr)

    if kind == "pop":
        n = int((duration or 0.095) * sr)
        t = np.arange(n, dtype=np.float64) / sr
        freq = 250.0 + 230.0 * np.exp(-t * 36.0)
        phase = 2.0 * np.pi * np.cumsum(freq) / sr
        x = np.sin(phase) * np.exp(-t * 34.0)
        x /= np.max(np.abs(x)) + 1e-9
        return _fade_edges(_stereo_pan(x * 0.072 * gain, pan), 0.002, 0.02, sr)

    if kind in ("air", "whoosh", "pan"):
        dur = duration or (0.30 if kind == "air" else 0.46)
        n = int(dur * sr)
        t = np.linspace(0.0, 1.0, n)
        noise = rng.standard_normal(n)
        low1 = _one_pole_lp(noise, 950.0 if kind == "whoosh" else 620.0, sr).astype(np.float64)
        low2 = _one_pole_lp(low1, 180.0, sr).astype(np.float64)
        band = low1 - 0.72 * low2
        f_glide = 130.0 + 150.0 * np.sin(np.pi * t)
        tonal = 0.22 * np.sin(2.0 * np.pi * np.cumsum(f_glide) / sr)
        env = np.sin(np.pi * t) ** 1.7
        mono = (band / (np.max(np.abs(band)) + 1e-9) + tonal) * env
        mono /= np.max(np.abs(mono)) + 1e-9
        amp = (0.035 if kind == "air" else 0.075) * gain
        p0 = np.clip(pan - 0.35, -0.9, 0.9)
        p1 = np.clip(pan + 0.35, -0.9, 0.9)
        angles = (np.linspace(p0, p1, n) + 1.0) * (np.pi / 4.0)
        return np.column_stack([mono * np.cos(angles), mono * np.sin(angles)]).astype(np.float32) * np.float32(amp)

    if kind == "zoom":
        dur = duration or 0.54
        n = int(dur * sr)
        t = np.linspace(0.0, 1.0, n)
        noise = _one_pole_lp(rng.standard_normal(n), 780.0, sr).astype(np.float64)
        noise /= np.max(np.abs(noise)) + 1e-9
        f_glide = 92.0 + 190.0 * (t ** 1.4)
        body = np.sin(2.0 * np.pi * np.cumsum(f_glide) / sr)
        env = np.sin(np.pi * t) ** 1.5
        mono = (0.58 * noise + 0.42 * body) * env
        mono /= np.max(np.abs(mono)) + 1e-9
        return _stereo_pan(mono * 0.078 * gain, pan)

    if kind in ("impact", "boom", "sub_drop"):
        dur = duration or (1.15 if kind == "sub_drop" else (0.95 if kind == "boom" else 0.72))
        n = int(dur * sr)
        t = np.arange(n, dtype=np.float64) / sr
        f_start = 128.0 if kind == "sub_drop" else (105.0 if kind == "boom" else 94.0)
        f_end = 28.0 if kind == "sub_drop" else 33.0
        decay = 4.2 if kind == "sub_drop" else (4.8 if kind == "boom" else 6.5)
        freq = f_end + (f_start - f_end) * np.exp(-t * 11.5)
        phase = 2.0 * np.pi * np.cumsum(freq) / sr
        sub = np.tanh(1.45 * np.sin(phase)) * np.exp(-t * decay)
        thud = _one_pole_lp(rng.standard_normal(n), 420.0 if kind == "boom" else 310.0, sr).astype(np.float64)
        thud = (thud / (np.max(np.abs(thud)) + 1e-9)) * np.exp(-t * (6.0 if kind == "boom" else 12.0))
        mono = 0.76 * sub + 0.24 * thud
        mono /= np.max(np.abs(mono)) + 1e-9
        amp = (0.155 if kind == "boom" else 0.135) * gain
        return _stereo_wash(_fade_edges(_stereo_pan(mono * amp, pan), 0.005, 0.06, sr), sr)

    if kind == "riser":
        dur = duration or 1.15
        n = int(dur * sr)
        t = np.linspace(0.0, 1.0, n)
        f1 = 110.0 * (2.0 ** (t * 1.25))
        f2 = 164.81 * (2.0 ** (t * 1.25))
        harm = 0.6 * np.sin(2 * np.pi * np.cumsum(f1) / sr) + 0.4 * np.sin(2 * np.pi * np.cumsum(f2) / sr)
        air = _one_pole_lp(rng.standard_normal(n), 1100.0, sr).astype(np.float64)
        air /= np.max(np.abs(air)) + 1e-9
        mono = (0.55 * harm + 0.45 * air) * (t ** 2.0)
        mono /= np.max(np.abs(mono)) + 1e-9
        return _fade_edges(_stereo_pan(mono * 0.082 * gain, pan), 0.04, 0.03, sr)

    if kind == "rumble":
        dur = duration or 1.90
        n = int(dur * sr)
        t = np.arange(n, dtype=np.float64) / sr
        noise = _one_pole_lp(rng.standard_normal(n), 95.0, sr).astype(np.float64)
        noise /= np.max(np.abs(noise)) + 1e-9
        drone = 0.55 * np.sin(2 * np.pi * 46.25 * t) + 0.45 * np.sin(2 * np.pi * 69.3 * t + 0.6 * np.sin(2 * np.pi * 3.2 * t))
        env = np.sin(np.pi * np.linspace(0.0, 1.0, n)) ** 1.1
        mono = (0.55 * noise + 0.45 * drone) * env
        mono /= np.max(np.abs(mono)) + 1e-9
        return _fade_edges(_stereo_pan(mono * 0.095 * gain, pan), 0.08, 0.12, sr)

    if kind == "chime":
        dur = duration or 0.85
        n = int(dur * sr)
        t = np.arange(n, dtype=np.float64) / sr
        x = (
            0.55 * np.sin(2 * np.pi * 587.33 * t) * np.exp(-t * 4.5)
            + 0.30 * np.sin(2 * np.pi * 880.00 * t) * np.exp(-t * 6.0)
            + 0.15 * np.sin(2 * np.pi * 1318.51 * t) * np.exp(-t * 8.5)
        )
        x /= np.max(np.abs(x)) + 1e-9
        return _stereo_wash(_fade_edges(_stereo_pan(x * 0.072 * gain, pan), 0.004, 0.05, sr), sr)

    if kind == "shimmer":
        dur = duration or 1.25
        n = int(dur * sr)
        out = np.zeros((n, 2), dtype=np.float32)
        notes = (587.33, 659.25, 880.00, 1046.50, 1318.51)
        for idx, f in enumerate(notes):
            i0 = int(idx * 0.065 * sr)
            if i0 >= n:
                break
            m = n - i0
            t = np.arange(m, dtype=np.float64) / sr
            note = np.sin(2 * np.pi * f * t) * np.exp(-t * (4.2 + 0.5 * idx))
            p = np.clip(pan + (-0.45 + 0.22 * idx), -0.85, 0.85)
            out[i0:] += _fade_edges(_stereo_pan(note, p), 0.003, 0.04, sr)
        out /= float(np.max(np.abs(out))) + 1e-9
        return _stereo_wash(out * np.float32(0.078 * gain), sr)

    if kind == "pulse":
        dur = duration or 0.42
        n = int(dur * sr)
        t = np.arange(n, dtype=np.float64) / sr
        x = np.zeros(n, dtype=np.float64)
        for offset, amp_k in ((0.0, 1.0), (0.16, 0.55)):
            i0 = int(offset * sr)
            if i0 < n:
                tt = t[: n - i0]
                ping = (0.65 * np.sin(2 * np.pi * 330.0 * tt) + 0.35 * np.sin(2 * np.pi * 660.0 * tt)) * np.exp(-tt * 18.0)
                x[i0:] += amp_k * ping
        x /= np.max(np.abs(x)) + 1e-9
        return _stereo_wash(_fade_edges(_stereo_pan(x * 0.068 * gain, pan), 0.003, 0.03, sr), sr)

    if kind == "chapter_turn":
        # Warm subtle documentary chapter-divider velvet swell + soft harmonic fifth chime.
        dur = duration or 1.25
        n = int(dur * sr)
        t = np.arange(n, dtype=np.float64) / sr
        u = np.linspace(0.0, 1.0, n)
        # Soft low-passed breath swell leading into the chime peak around t=0.22s
        noise = rng.standard_normal(n)
        sw = _one_pole_lp(noise, 460.0, sr).astype(np.float64) - 0.65 * _one_pole_lp(noise, 120.0, sr).astype(np.float64)
        sw /= np.max(np.abs(sw)) + 1e-9
        swell_env = (np.sin(np.pi * np.minimum(1.0, u / 0.52)) ** 1.6) * (u <= 0.52)
        swell = _stereo_pan(sw * swell_env * 0.32, pan)

        # Warm mellow D4 + A4 + soft D5/E5 bell bloom starting slightly into the swell
        out = swell.copy()
        i_chime = min(n - 1, int(0.14 * sr))
        m = n - i_chime
        tc = np.arange(m, dtype=np.float64) / sr
        attack = 1.0 - np.exp(-tc * 34.0)
        bell_l = attack * (
            0.52 * np.sin(2 * np.pi * 293.66 * tc) * np.exp(-tc * 2.6)
            + 0.32 * np.sin(2 * np.pi * 440.00 * tc) * np.exp(-tc * 3.4)
            + 0.16 * np.sin(2 * np.pi * 587.33 * tc) * np.exp(-tc * 4.8)
        )
        bell_r = attack * (
            0.52 * np.sin(2 * np.pi * 294.30 * tc + 0.3) * np.exp(-tc * 2.6)
            + 0.32 * np.sin(2 * np.pi * 439.10 * tc + 0.6) * np.exp(-tc * 3.4)
            + 0.16 * np.sin(2 * np.pi * 659.25 * tc + 0.9) * np.exp(-tc * 5.2)
        )
        bell = np.column_stack([bell_l, bell_r]).astype(np.float32)
        bell /= float(np.max(np.abs(bell))) + 1e-9
        out[i_chime:] += bell * np.float32(0.85)
        out /= float(np.max(np.abs(out))) + 1e-9
        return _stereo_wash(_fade_edges(out * np.float32(0.064 * gain), 0.025, 0.14, sr), sr)

    if kind == "reveal":
        # Crisp soft glassy reveal: delicate airy brush + upward harmonic glass triad.
        dur = duration or 0.58
        n = int(dur * sr)
        u = np.linspace(0.0, 1.0, n)
        noise = rng.standard_normal(n)
        air = _one_pole_lp(noise, 1800.0, sr).astype(np.float64) - 0.82 * _one_pole_lp(noise, 420.0, sr).astype(np.float64)
        air /= np.max(np.abs(air)) + 1e-9
        air_env = (np.sin(np.pi * np.minimum(1.0, u / 0.55)) ** 1.8) * (u <= 0.55)
        out = _stereo_pan(air * air_env * 0.24, pan)

        notes = ((0.00, 659.25, -0.22), (0.045, 987.77, 0.05), (0.095, 1318.51, 0.26))
        for off_s, freq, p_off in notes:
            i0 = int(off_s * sr)
            if i0 >= n:
                continue
            m = n - i0
            t = np.arange(m, dtype=np.float64) / sr
            glass = (0.72 * np.sin(2 * np.pi * freq * t) + 0.28 * np.sin(2 * np.pi * freq * 2.0 * t)) * (1.0 - np.exp(-t * 140.0)) * np.exp(-t * 8.2)
            out[i0:] += _fade_edges(_stereo_pan(glass * 0.45, np.clip(pan + p_off, -0.85, 0.85)), 0.002, 0.04, sr)
        out /= float(np.max(np.abs(out))) + 1e-9
        return _stereo_wash(_fade_edges(out * np.float32(0.066 * gain), 0.004, 0.06, sr), sr)

    return synth_cue("tap", intensity=gain, pan=pan, sr=sr)


def _norm_tok(w):
    return re.sub(r"[^\w]+", "", str(w).lower())


def resolve_cue_time(spec, scenes, words, total_dur):
    """Resolve a ## Sound anchor into seconds:
      - '12.40'                 -> 12.40s
      - '@s05+1.20' / '@s05'    -> scene s05 start + 1.20s
      - '@s05:iron'             -> exact start of word/phrase 'iron' in scene s05 (fallback: midpoint)
      - '@s06:supernova-0.90'   -> 0.90s before spoken 'supernova' in scene s06
    """
    raw = spec.strip()
    if not raw.startswith("@"):
        return max(0.0, min(total_dur, float(raw)))

    body = raw[1:]
    offset = 0.0
    m_off = re.search(r"([+-]\d+(?:\.\d+)?)\s*$", body)
    if m_off:
        offset = float(m_off.group(1))
        body = body[: m_off.start()].strip()

    sid, _, phrase = body.partition(":")
    sid = sid.strip()
    phrase = phrase.strip()
    sc = next((s for s in scenes if s["id"] == sid), None)
    if sc is None:
        return max(0.0, min(total_dur, offset))

    if not phrase:
        return max(0.0, min(total_dur, sc["start"] + offset))

    targets = [_norm_tok(t) for t in phrase.split() if _norm_tok(t)]
    local_words = [w for w in words if w["end"] > sc["start"] and w["start"] < sc["end"]]
    if targets and local_words:
        toks = [_norm_tok(w["text"]) for w in local_words]
        k = len(targets)
        for i in range(len(toks) - k + 1):
            if toks[i:i + k] == targets:
                return max(0.0, min(total_dur, float(local_words[i]["start"]) + offset))
        for i, tok in enumerate(toks):
            if tok.startswith(targets[0]) or targets[0] in tok:
                return max(0.0, min(total_dur, float(local_words[i]["start"]) + offset))

    fallback = sc["start"] + 0.35 * (sc["end"] - sc["start"]) + offset
    return max(0.0, min(total_dur, fallback))
