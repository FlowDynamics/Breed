"""Synthesize Hollywood-grade 48kHz stereo trailer score, SFX, and cinema-mixed VO.

Also generates exact synchronized SRT subtitles (`BREED_Trailer_DE.srt`, `BREED_Trailer_EN.srt`).
Pure NumPy + stdlib wave + FFmpeg (no scipy dependency).
"""
import json
import math
import os
import wave
import numpy as np

SR = 48000
DURATION = 74.0
N = int(round(DURATION * SR))

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
AUDIO_DIR = os.path.join(BASE_DIR, "audio")


# ---------------------------------------------------------------------------
# DSP helpers (pure NumPy, fast, zero-clipping)
# ---------------------------------------------------------------------------

def fft_eq(x: np.ndarray, gain_fn) -> np.ndarray:
    """Apply smooth frequency-domain gain curve to 1D float32/64 array."""
    n_orig = len(x)
    n_fft = 1 << (n_orig - 1).bit_length()
    spec = np.fft.rfft(x.astype(np.float64), n=n_fft)
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / SR)
    gains = gain_fn(freqs)
    spec *= gains
    out = np.fft.irfft(spec, n=n_fft)[:n_orig]
    return out.astype(np.float32)


def smooth_lp_1d(x: np.ndarray, cutoff_hz: float, order: int = 2) -> np.ndarray:
    """Butterworth-like magnitude low-pass via FFT."""
    fc = max(20.0, float(cutoff_hz))
    return fft_eq(x, lambda f: 1.0 / np.sqrt(1.0 + (f / fc) ** (2 * order)))


def smooth_bp_1d(x: np.ndarray, lo_hz: float, hi_hz: float, order: int = 2) -> np.ndarray:
    lo = max(15.0, float(lo_hz))
    hi = max(lo + 20.0, float(hi_hz))
    def g(f):
        f_safe = np.maximum(f, 1e-3)
        hp = 1.0 / np.sqrt(1.0 + (lo / f_safe) ** (2 * order))
        lp = 1.0 / np.sqrt(1.0 + (f_safe / hi) ** (2 * order))
        hp[0] = 0.0
        return hp * lp
    return fft_eq(x, g)


def smooth_hp_1d(x: np.ndarray, cutoff_hz: float, order: int = 2) -> np.ndarray:
    fc = max(10.0, float(cutoff_hz))
    def g(f):
        f_safe = np.maximum(f, 1e-3)
        res = 1.0 / np.sqrt(1.0 + (fc / f_safe) ** (2 * order))
        res[0] = 0.0
        return res
    return fft_eq(x, g)


def dynamic_lp_crossfade(x: np.ndarray, cutoffs: list[float], env_01: np.ndarray) -> np.ndarray:
    """Fast time-varying low-pass filter by crossfading between pre-filtered bands."""
    bands = [smooth_lp_1d(x, c, order=3) for c in cutoffs]
    k = len(cutoffs) - 1
    pos = np.clip(env_01, 0.0, 1.0) * k
    idx = np.minimum(pos.astype(np.int32), k - 1)
    frac = (pos - idx).astype(np.float32)
    out = np.zeros_like(x, dtype=np.float32)
    for i in range(k):
        mask = (idx == i)
        if np.any(mask):
            out[mask] = bands[i][mask] * (1.0 - frac[mask]) + bands[i + 1][mask] * frac[mask]
    return out


def stereo_reverb_taps(sig_l: np.ndarray, sig_r: np.ndarray, wet: float = 0.25,
                       decay: float = 0.52, bright_hz: float = 3400.0) -> tuple[np.ndarray, np.ndarray]:
    """Lush dark cinema cavern/corridor multi-tap stereo reverb (fast vectorized)."""
    n = len(sig_l)
    mono = 0.5 * (sig_l + sig_r)
    taps_l = [0.029, 0.047, 0.071, 0.109, 0.157, 0.223, 0.311, 0.431, 0.587, 0.773, 1.019, 1.321]
    taps_r = [0.037, 0.053, 0.083, 0.127, 0.179, 0.251, 0.347, 0.467, 0.641, 0.839, 1.097, 1.409]
    wl = np.zeros(n, dtype=np.float32)
    wr = np.zeros(n, dtype=np.float32)
    for i, (tl, tr) in enumerate(zip(taps_l, taps_r)):
        g = (decay ** (i * 0.55)) * (0.34 if i < 4 else 0.24)
        sign = 1.0 if (i % 2 == 0) else -1.0
        dl = int(tl * SR)
        dr = int(tr * SR)
        if dl < n:
            wl[dl:] += mono[:n - dl] * (g * sign)
        if dr < n:
            wr[dr:] += mono[:n - dr] * (g * (-sign if i % 3 == 0 else sign))
    wl = smooth_lp_1d(wl, bright_hz, order=2)
    wr = smooth_lp_1d(wr, bright_hz, order=2)
    wl = smooth_hp_1d(wl, 75.0, order=1)
    wr = smooth_hp_1d(wr, 75.0, order=1)
    return sig_l + wl * wet, sig_r + wr * wet


def add_stereo(buf: np.ndarray, t0: float, sig_l: np.ndarray, sig_r: np.ndarray | None = None,
               gain: float = 1.0, pan: float = 0.0):
    """Mix mono or stereo snippet into stereo buffer [N, 2] at time t0 seconds."""
    i0 = int(round(t0 * SR))
    if i0 >= N:
        return
    if sig_r is None:
        ang = (np.clip(pan, -1.0, 1.0) + 1.0) * (math.pi * 0.25)
        gl = gain * math.cos(ang) * math.sqrt(2.0)
        gr = gain * math.sin(ang) * math.sqrt(2.0)
        sl = sig_l * gl
        sr = sig_l * gr
    else:
        sl = sig_l * gain
        sr = sig_r * gain
    start_src = 0
    if i0 < 0:
        start_src = -i0
        i0 = 0
    length = min(len(sl) - start_src, N - i0)
    if length <= 0:
        return
    buf[i0:i0 + length, 0] += sl[start_src:start_src + length]
    buf[i0:i0 + length, 1] += sr[start_src:start_src + length]


def load_wav_mono(path: str) -> np.ndarray:
    with wave.open(path, "rb") as wf:
        raw = wf.readframes(wf.getnframes())
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        if wf.getnchannels() == 2:
            arr = 0.5 * (arr[0::2] + arr[1::2])
        return arr


def save_wav_stereo(path: str, buf: np.ndarray):
    clipped = np.clip(buf, -1.0, 1.0)
    pcm = (clipped * 32767.0).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


def moving_avg(x: np.ndarray, win_samples: int) -> np.ndarray:
    w = max(1, int(win_samples))
    cs = np.cumsum(np.insert(x.astype(np.float64), 0, 0.0))
    pad_l = w // 2
    pad_r = w - 1 - pad_l
    xp = np.pad(x.astype(np.float64), (pad_l, pad_r), mode="edge")
    cs = np.cumsum(np.insert(xp, 0, 0.0))
    return ((cs[w:] - cs[:-w]) / w).astype(np.float32)


def soft_limit(buf: np.ndarray, ceiling_db: float = -1.2) -> np.ndarray:
    ceil = 10.0 ** (ceiling_db / 20.0)
    peak = float(np.max(np.abs(buf)))
    if peak > 1e-6:
        # Gentle musical saturation above 0.72, then scale peak precisely
        drive = 1.15
        shaped = np.tanh(buf * drive) / math.tanh(drive)
        p2 = float(np.max(np.abs(shaped)))
        return (shaped * (ceil / max(p2, 1e-6))).astype(np.float32)
    return buf.astype(np.float32)


# ---------------------------------------------------------------------------
# Procedural Hollywood Sound Generators
# ---------------------------------------------------------------------------

def make_braaam(dur: float = 4.6, intensity: float = 1.0, seed: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """Massive Hans-Zimmer / Alien trailer brass BRAAAM + sub-drop + anvil."""
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float64)

    # Slight ominous pitch bend down right after impact
    bend = 1.0 - 0.018 * (1.0 - np.exp(-t * 1.4))
    # D1=36.71, A1=55.00, D2=73.42, F2=87.31 (dark minor), D3=146.83
    base_freqs = [
        (36.71, 1.00, [-0.004, 0.0, 0.004]),
        (55.00, 0.55, [-0.005, 0.005]),
        (73.42, 0.85, [-0.007, -0.002, 0.003, 0.008]),
        (87.31, 0.26, [-0.004, 0.004]),
        (110.00, 0.30, [-0.006, 0.006]),
        (146.83, 0.42, [-0.009, 0.0, 0.009]),
    ]
    sl = np.zeros(n, dtype=np.float64)
    sr = np.zeros(n, dtype=np.float64)
    for f0, amp, dets in base_freqs:
        for j, d in enumerate(dets):
            ph0 = rng.uniform(0, 2 * math.pi)
            freq_t = f0 * (1.0 + d) * bend
            phase = ph0 + 2 * math.pi * np.cumsum(freq_t) / SR
            # Rich band-limited-ish saw + pulse hybrid
            saw = (2.0 * ((phase / (2 * math.pi)) % 1.0) - 1.0)
            brass = saw * 0.72 + np.sin(phase) * 0.28
            pan = 0.5 + 0.38 * (1.0 if j % 2 == 0 else -1.0) * (0.4 if f0 < 60 else 1.0)
            sl += brass * (amp * (1.0 - pan))
            sr += brass * (amp * pan)

    # Dynamic brass filter opening sharply then slowly closing
    flt_env = (1.0 - np.exp(-t / 0.035)) * np.exp(-t * 0.72)
    sl_f = dynamic_lp_crossfade(sl.astype(np.float32), [140, 380, 950, 2200, 4200], flt_env)
    sr_f = dynamic_lp_crossfade(sr.astype(np.float32), [140, 380, 950, 2200, 4200], flt_env)

    amp_env = (1.0 - np.exp(-t / 0.018)) * np.exp(-t * 0.62)
    fade_end = np.clip((dur - t) / 0.45, 0.0, 1.0)
    amp_env = (amp_env * fade_end).astype(np.float32)

    # Saturate brass growl
    sl_f = np.tanh(sl_f * 2.1) * amp_env * 0.65
    sr_f = np.tanh(sr_f * 2.1) * amp_env * 0.65

    # Chest-thumping sub-drop 72Hz -> 27Hz
    f_sub = 27.0 + 45.0 * np.exp(-t * 4.2)
    ph_sub = 2 * math.pi * np.cumsum(f_sub) / SR
    sub_env = (1.0 - np.exp(-t / 0.008)) * np.exp(-t * 1.15) * fade_end
    sub = (np.sin(ph_sub) * sub_env * 0.82).astype(np.float32)

    # Sharp impact noise burst + metallic anvil transient
    nz = rng.standard_normal(n).astype(np.float32)
    hit_nz = smooth_bp_1d(nz, 180, 4600, order=2) * np.exp(-t * 11.0).astype(np.float32) * 0.55
    anvil = (
        np.sin(2 * math.pi * 612.0 * t) * 0.4
        + np.sin(2 * math.pi * 1185.0 * t) * 0.35
        + np.sin(2 * math.pi * 1840.0 * t) * 0.25
    ).astype(np.float32) * np.exp(-t * 7.5).astype(np.float32) * 0.16

    out_l = (sl_f + sub + hit_nz + anvil) * intensity
    out_r = (sr_f + sub + hit_nz * 0.96 - anvil * 0.85) * intensity
    return stereo_reverb_taps(out_l, out_r, wet=0.38, decay=0.62, bright_hz=2600.0)


def make_sonar_ping(freq: float = 2680.0, dur: float = 0.85, gain: float = 0.22) -> tuple[np.ndarray, np.ndarray]:
    """Iconic Alien-style motion tracker sonar ping with stereo corridor echo."""
    n = int(dur * SR)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float32)
    env = (1.0 - np.exp(-t / 0.0025)) * np.exp(-t * 17.5)
    # Slight double harmonic chirp
    s = (
        np.sin(2 * math.pi * freq * t) * 0.78
        + np.sin(2 * math.pi * (freq * 1.502) * t) * 0.18 * np.exp(-t * 12.0)
        + np.sin(2 * math.pi * (freq * 0.5) * t) * 0.16
    ) * env * gain
    sl = s.copy()
    sr = s.copy() * 0.92
    # Stereo metallic delay taps
    for dt, g, side in [(0.11, 0.36, -0.5), (0.23, 0.19, 0.55), (0.38, 0.09, -0.35)]:
        d = int(dt * SR)
        if d < n:
            sl[d:] += s[:n - d] * g * (1.0 - max(0.0, side))
            sr[d:] += s[:n - d] * g * (1.0 + min(0.0, side))
    return sl, sr


def make_war_drum(dur: float = 0.95, pitch_hi: float = 128.0, pitch_lo: float = 40.0,
                  punch: float = 1.0, seed: int = 10) -> tuple[np.ndarray, np.ndarray]:
    """Deep cinematic industrial taiko / war-drum hit."""
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float64)
    f = pitch_lo + (pitch_hi - pitch_lo) * np.exp(-t * 22.0)
    ph = 2 * math.pi * np.cumsum(f) / SR
    body = np.sin(ph) * (1.0 - np.exp(-t / 0.003)) * np.exp(-t * 4.8)
    skin_nz = smooth_bp_1d(rng.standard_normal(n).astype(np.float32), 260, 2900, order=2)
    slap = skin_nz * np.exp(-t * 26.0).astype(np.float32) * 0.45
    core = np.tanh((body.astype(np.float32) * 1.25 + slap) * 1.4) * 0.62 * punch
    return stereo_reverb_taps(core, core * 0.98, wet=0.22, decay=0.45, bright_hz=2100.0)


def make_heartbeat(gain: float = 0.55) -> np.ndarray:
    """Double low heartbeat thump (lub-dub)."""
    dur = 0.72
    n = int(dur * SR)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float64)
    out = np.zeros(n, dtype=np.float64)
    for dt, f0, f1, amp in [(0.0, 74.0, 32.0, 1.0), (0.21, 62.0, 29.0, 0.68)]:
        mask = t >= dt
        tt = t[mask] - dt
        f = f1 + (f0 - f1) * np.exp(-tt * 20.0)
        ph = 2 * math.pi * np.cumsum(f) / SR
        out[mask] += np.sin(ph) * (1.0 - np.exp(-tt / 0.008)) * np.exp(-tt * 11.0) * amp
    return (out * gain).astype(np.float32)


def make_pulse_rifle_burst(rounds: int = 5, rate_hz: float = 12.5, seed: int = 42) -> np.ndarray:
    """Crisp Aliens-style M41A pulse rifle staccato burst."""
    rng = np.random.default_rng(seed)
    step = 1.0 / rate_hz
    dur = rounds * step + 0.18
    n = int(dur * SR)
    out = np.zeros(n, dtype=np.float32)
    r_n = int(0.14 * SR)
    tr = np.linspace(0.0, 0.14, r_n, endpoint=False, dtype=np.float32)
    for i in range(rounds):
        i0 = int((i * step + rng.uniform(-0.003, 0.003)) * SR)
        nz = rng.standard_normal(r_n).astype(np.float32)
        crack = smooth_bp_1d(nz, 900, 5800, order=2) * np.exp(-tr * 42.0)
        thump = np.sin(2 * math.pi * (155.0 * np.exp(-tr * 24.0) + 65.0) * tr) * np.exp(-tr * 36.0) * 0.55
        # Signature metallic bolt clack
        clack = np.sin(2 * math.pi * (1750 + i * 25) * tr) * np.exp(-tr * 65.0) * 0.22
        shot = np.tanh((crack * 1.4 + thump + clack) * 1.6) * rng.uniform(0.85, 1.05)
        l = min(r_n, n - i0)
        if i0 >= 0 and l > 0:
            out[i0:i0 + l] += shot[:l]
    return out


def make_acid_sizzle(dur: float = 2.6, seed: int = 77) -> np.ndarray:
    """Corrosive bubbling acid hiss."""
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float32)
    nz = rng.standard_normal(n).astype(np.float32)
    hiss = smooth_bp_1d(nz, 2800, 10500, order=2)
    # Bubbling irregular amplitude modulation
    mod = 0.55 + 0.45 * np.sin(2 * math.pi * 13.7 * t) * np.sin(2 * math.pi * 5.3 * t + 0.8)
    crackle = (np.abs(rng.standard_normal(n)) > 3.1).astype(np.float32) * rng.uniform(-1, 1, n).astype(np.float32)
    crackle = smooth_bp_1d(crackle, 4000, 11000, order=1) * 1.6
    env = np.clip(t / 0.14, 0.0, 1.0) * np.clip((dur - t) / 0.45, 0.0, 1.0)
    return (hiss * mod * 0.45 + crackle * 0.4) * env


def make_flamethrower(dur: float = 3.2, seed: int = 88) -> tuple[np.ndarray, np.ndarray]:
    """Roaring flamethrower jet sweeping right-to-left in stereo."""
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float32)
    nz = rng.standard_normal(n).astype(np.float32)
    roar_lo = smooth_bp_1d(nz, 90, 540, order=2)
    roar_hi = smooth_bp_1d(nz, 550, 2400, order=2)
    flicker = 0.65 + 0.35 * np.sin(2 * math.pi * 8.2 * t + 0.3 * np.sin(2 * math.pi * 2.1 * t))
    env = (1.0 - np.exp(-t / 0.12)) * np.clip((dur - t) / 0.55, 0.0, 1.0)
    ign = smooth_bp_1d(rng.standard_normal(n).astype(np.float32), 200, 3200, order=2) * np.exp(-t * 9.0) * 0.9
    mono = np.tanh((roar_lo * 1.6 + roar_hi * 0.55 * flicker + ign) * 1.1) * env
    # Pan sweeps from right (+0.65) to left (-0.55) matching pyro marine -> colossus
    pan = 0.65 - 1.2 * (t / dur)
    gl = np.sqrt(0.5 * (1.0 - pan))
    gr = np.sqrt(0.5 * (1.0 + pan))
    return mono * gl, mono * gr


def make_tank_boom(dur: float = 2.4, seed: int = 99) -> tuple[np.ndarray, np.ndarray]:
    """Heavy siege tank cannon explosion."""
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float64)
    f = 26.0 + 115.0 * np.exp(-t * 14.0)
    ph = 2 * math.pi * np.cumsum(f) / SR
    sub = np.sin(ph) * np.exp(-t * 2.4)
    nz = rng.standard_normal(n).astype(np.float32)
    crack = smooth_bp_1d(nz, 300, 6200, order=2) * np.exp(-t * 18.0).astype(np.float32) * 1.1
    rumble = smooth_lp_1d(nz, 240, order=2) * np.exp(-t * 1.8).astype(np.float32) * 1.3
    mono = np.tanh((sub.astype(np.float32) * 0.95 + crack + rumble) * 1.35) * 0.78
    return stereo_reverb_taps(mono * 0.85, mono * 1.0, wet=0.35, decay=0.58, bright_hz=1800.0)


def make_electric_arc(dur: float = 0.85, seed: int = 123) -> np.ndarray:
    """High-voltage cyan Web-Brood electric arc crackle."""
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float32)
    nz = rng.standard_normal(n).astype(np.float32)
    buzz = np.sign(np.sin(2 * math.pi * 118.0 * t)) * 0.25 + smooth_bp_1d(nz, 1800, 8800, order=2) * 1.2
    gate = (np.sin(2 * math.pi * 24.0 * t + rng.uniform(0, 6)) > -0.15).astype(np.float32)
    env = np.clip(t / 0.03, 0.0, 1.0) * np.exp(-t * 2.8)
    return smooth_hp_1d(buzz * gate * env, 450.0, order=2) * 0.45


def make_riser(dur: float = 5.4, f_start: float = 75.0, f_end: float = 1650.0, seed: int = 202) -> tuple[np.ndarray, np.ndarray]:
    """Terrifying accelerating turbine + dissonant bowed-string screech riser."""
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float64)
    u = t / dur
    curve = u ** 2.2
    f1 = f_start * ((f_end / f_start) ** curve)
    f2 = f1 * (1.0 + 0.062 * u)  # dissonant minor-2nd horror rub
    f3 = f1 * 0.502
    ph1 = 2 * math.pi * np.cumsum(f1) / SR
    ph2 = 2 * math.pi * np.cumsum(f2) / SR
    ph3 = 2 * math.pi * np.cumsum(f3) / SR
    saw1 = 2.0 * ((ph1 / (2 * math.pi)) % 1.0) - 1.0
    saw2 = 2.0 * ((ph2 / (2 * math.pi)) % 1.0) - 1.0
    tonal_l = (saw1 * 0.5 + np.sin(ph3) * 0.5).astype(np.float32)
    tonal_r = (saw2 * 0.5 + np.sin(ph3 + 0.7) * 0.5).astype(np.float32)
    nz = rng.standard_normal(n).astype(np.float32)
    whoosh = dynamic_lp_crossfade(nz, [200, 600, 1600, 4200, 9000], curve.astype(np.float32))
    env = (u ** 1.85).astype(np.float32) * np.clip((dur - t) / 0.015, 0.0, 1.0).astype(np.float32)
    # Flutter acceleration near end
    flutter = (0.82 + 0.18 * np.sin(2 * math.pi * (4.0 + 26.0 * curve) * t)).astype(np.float32)
    sl = smooth_lp_1d(tonal_l * 0.35 + whoosh * 0.65, 6500.0, order=2) * env * flutter
    sr = smooth_lp_1d(tonal_r * 0.35 + whoosh * 0.65, 6500.0, order=2) * env * flutter
    return sl, sr


def make_glitch_slash(dur: float = 0.22, seed: int = 303) -> tuple[np.ndarray, np.ndarray]:
    """Sharp metallic smash-cut whoosh/slash."""
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float32)
    nz = smooth_bp_1d(rng.standard_normal(n).astype(np.float32), 1400, 9500, order=2)
    env = (1.0 - np.exp(-t / 0.004)) * np.exp(-t * 19.0)
    f = 1800.0 * np.exp(-t * 14.0) + 320.0
    chirp = np.sin(2 * math.pi * np.cumsum(f) / SR).astype(np.float32) * 0.45
    s = (nz * 0.9 + chirp) * env
    return s, np.roll(s, 96) * 0.92


def make_telemetry_tick(freq: float = 1380.0, dur: float = 0.045) -> np.ndarray:
    n = int(dur * SR)
    t = np.linspace(0.0, dur, n, endpoint=False, dtype=np.float32)
    return np.sin(2 * math.pi * freq * t) * np.exp(-t * 75.0) * 0.22


def process_cinema_vo(mono: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Give edge-tts narrator deep, warm, dark Hollywood cinema trailer treatment."""
    # Pad tail for corridor reverb decay
    pad = np.zeros(int(1.6 * SR), dtype=np.float32)
    x = np.concatenate([mono, pad])

    # EQ: clean rumble below 45Hz, warm chest boost 85-175Hz (+4.5dB), mild mud cut 340Hz (-1.5dB), presence 3.2-5.5kHz (+2.8dB)
    def vo_curve(f):
        f_s = np.maximum(f, 1.0)
        hp = 1.0 / np.sqrt(1.0 + (45.0 / f_s) ** 4)
        warm = 1.0 + 0.65 * np.exp(-((np.log2(f_s / 122.0)) / 0.65) ** 2)
        mud = 1.0 - 0.16 * np.exp(-((np.log2(f_s / 350.0)) / 0.50) ** 2)
        pres = 1.0 + 0.36 * np.exp(-((np.log2(f_s / 3900.0)) / 0.72) ** 2)
        deess = 1.0 - 0.22 * np.exp(-((np.log2(f_s / 7800.0)) / 0.35) ** 2)
        g = hp * warm * mud * pres * deess
        g[0] = 0.0
        return g

    x = fft_eq(x, vo_curve)

    # Smooth RMS soft-knee compression for authoritative trailer density
    env = np.sqrt(moving_avg(x * x, int(0.025 * SR)) + 1e-8)
    thresh = 0.10
    ratio = 3.2
    gain = np.where(env > thresh, (thresh + (env - thresh) / ratio) / env, 1.0).astype(np.float32)
    gain = moving_avg(gain, int(0.015 * SR))
    x_comp = np.tanh(x * gain * 1.45) * 0.85

    # Subtle peak normalize per clip so voice stays super consistent
    pk = float(np.max(np.abs(x_comp)))
    if pk > 1e-4:
        x_comp = x_comp * (0.86 / pk)

    # Subtle dark metallic starship corridor reverb (wet=0.17 keeps crystal intelligibility!)
    sl, sr = stereo_reverb_taps(x_comp, x_comp, wet=0.17, decay=0.46, bright_hz=2300.0)
    return sl, sr


# ---------------------------------------------------------------------------
# Build Master Score & SFX Bed (74.0s shared timing grid for DE & EN)
# ---------------------------------------------------------------------------

MONTAGE_CUTS = [57.50, 58.35, 59.05, 59.65, 60.15, 60.60, 61.05, 61.45]
SILENCE_START = 62.90
TITLE_SLAM_T = 63.50


def build_score_and_sfx() -> np.ndarray:
    print("Synthesizing 74.0s dark D-Phrygian Hollywood trailer score & SFX...")
    rng = np.random.default_rng(2026)
    bed = np.zeros((N, 2), dtype=np.float32)
    t = np.linspace(0.0, DURATION, N, endpoint=False, dtype=np.float64)

    # 1. Continuous deep D-Phrygian sub-bass & horror drone bed (choked during 62.90-63.50 dead silence!)
    lfo1 = 0.5 + 0.5 * np.sin(2 * math.pi * 0.11 * t)
    lfo2 = 0.5 + 0.5 * np.sin(2 * math.pi * 0.073 * t + 1.4)
    d1 = np.sin(2 * math.pi * 36.71 * t)
    d1_det = np.sin(2 * math.pi * 36.89 * t + 0.5)
    a1 = np.sin(2 * math.pi * 55.00 * t + 0.2) * (0.28 + 0.18 * lfo1)
    # Eerie minor-2nd Eb1 (38.89Hz) swells during horror Act I & Climax
    eb_env = (
        np.exp(-((t - 8.0) / 5.5) ** 2) * 0.26
        + np.exp(-((t - 15.8) / 3.2) ** 2) * 0.34
        + np.exp(-((t - 60.5) / 2.6) ** 2) * 0.32
    )
    eb1 = np.sin(2 * math.pi * 38.89 * t) * eb_env
    # Bowed cold metallic high harmonic pad (D4/Eb4/A3 very quiet & moody)
    pad_l = (
        np.sin(2 * math.pi * 146.83 * t + 0.3 * np.sin(2 * math.pi * 0.21 * t)) * 0.11
        + np.sin(2 * math.pi * 155.56 * t) * eb_env * 0.22
        + np.sin(2 * math.pi * 220.00 * t) * 0.07 * lfo2
    )
    pad_r = (
        np.sin(2 * math.pi * 147.25 * t + 0.3 * np.sin(2 * math.pi * 0.19 * t + 1.0)) * 0.11
        + np.sin(2 * math.pi * 156.05 * t) * eb_env * 0.22
        + np.sin(2 * math.pi * 219.45 * t) * 0.07 * (1.0 - lfo2)
    )
    # Dark cold starship wind/airlock noise floor
    wind_nz = rng.standard_normal(N).astype(np.float32)
    wind = smooth_bp_1d(wind_nz, 65, 420, order=2) * (0.09 + 0.05 * lfo2.astype(np.float32))

    # Macro drone envelope
    drone_env = np.clip(t / 1.8, 0.0, 1.0)
    drone_env *= np.where(t < 18.5, 0.72 + 0.28 * np.clip((t - 3.5) / 14.0, 0.0, 1.0), 1.0)
    drone_env *= np.where((t >= 49.5) & (t < 57.5), 0.76, 1.0)
    drone_env *= np.where(t >= 68.5, 0.62 * np.clip((DURATION - t) / 2.2, 0.0, 1.0), 1.0)

    bed[:, 0] += ((d1 * 0.42 + d1_det * 0.16 + a1 + eb1 + pad_l) * drone_env * 0.55).astype(np.float32) + wind * drone_env.astype(np.float32)
    bed[:, 1] += ((d1 * 0.40 + d1_det * 0.18 + a1 * 0.95 + eb1 + pad_r) * drone_env * 0.55).astype(np.float32) + np.roll(wind, 420) * drone_env.astype(np.float32)

    # 2. Cold Open (0:00 - 0:03.5) telemetry clicks & alert beep
    for k, tk in enumerate([0.22, 0.34, 0.46, 0.62, 0.74, 0.88, 1.05, 1.18, 1.32, 1.48, 2.15, 2.27, 2.40]):
        freq = 1520.0 if tk > 2.0 else (1180.0 + (k % 3) * 140.0)
        add_stereo(bed, tk, make_telemetry_tick(freq, 0.04), gain=0.45, pan=(-0.25 if k % 2 == 0 else 0.25))
    # Bio-hazard low amber warning double-beep at 2.15 & 2.65
    for tb in [2.15, 2.65]:
        nb = int(0.18 * SR)
        tt = np.linspace(0, 0.18, nb, endpoint=False, dtype=np.float32)
        beep = np.sin(2 * math.pi * 622.25 * tt) * np.clip(tt / 0.008, 0, 1) * np.exp(-tt * 14.0) * 0.16
        add_stereo(bed, tb, beep, gain=0.9, pan=0.0)

    # 3. Sonar Pings: Cold Open + Act I Orbit + Accelerating Act I Tracker!
    for tp, g, f in [(1.65, 0.16, 2580.0), (5.2, 0.17, 2650.0), (8.6, 0.19, 2660.0)]:
        pl, pr = make_sonar_ping(f, 0.9, g)
        add_stereo(bed, tp, pl, pr)

    tracker_pings = [
        (11.35, 0.21, 2680), (12.55, 0.23, 2690), (13.65, 0.25, 2705),
        (14.55, 0.27, 2720), (15.32, 0.29, 2740), (15.98, 0.31, 2765),
        (16.52, 0.33, 2790), (16.98, 0.35, 2820), (17.36, 0.37, 2860),
        (17.68, 0.39, 2900), (17.95, 0.41, 2945), (18.18, 0.43, 2990),
    ]
    for tp, g, f in tracker_pings:
        pl, pr = make_sonar_ping(float(f), 0.72, g)
        add_stereo(bed, tp, pl, pr, gain=0.95)
    # Faint sparking panel crackles in corridor
    add_stereo(bed, 12.1, make_electric_arc(0.45, seed=11), gain=0.22, pan=-0.65)
    add_stereo(bed, 15.7, make_electric_arc(0.38, seed=12), gain=0.26, pan=-0.65)
    # Short tension riser into Title Card Slam 1 (18.5)
    rl, rr = make_riser(2.1, 80.0, 920.0, seed=15)
    add_stereo(bed, 16.4, rl, rr, gain=0.42)

    # 4. MASSIVE LAYERED BRAAAM HITS (0:18.5, 0:35.0, 0:42.5, 1:03.5!)
    for tb, dur, inten, sd in [
        (18.50, 3.4, 0.92, 101),
        (35.00, 3.8, 0.90, 102),
        (42.50, 3.9, 0.94, 103),
        (TITLE_SLAM_T, 5.2, 1.15, 104),
    ]:
        bl, br = make_braaam(dur, inten, seed=sd)
        add_stereo(bed, tb, bl, br)

    # 5. Industrial War Drums + Pulsing Ostinato (Act II: 20.5 - 49.5)
    beat = 60.0 / 112.0  # ~0.5357s per beat
    t_cur = 20.50
    step_idx = 0
    while t_cur < 49.35:
        bar_pos = step_idx % 8
        # Build intensity across Act II
        act_prog = (t_cur - 20.5) / 29.0
        base_g = 0.48 + 0.30 * act_prog
        if bar_pos == 0:
            dl, dr = make_war_drum(0.95, 132, 38, punch=1.12 * base_g, seed=500 + step_idx)
            add_stereo(bed, t_cur, dl, dr)
        elif bar_pos == 4:
            dl, dr = make_war_drum(0.85, 118, 42, punch=0.92 * base_g, seed=500 + step_idx)
            add_stereo(bed, t_cur, dl, dr)
        elif bar_pos in (2, 6) and t_cur >= 28.0:
            dl, dr = make_war_drum(0.55, 155, 58, punch=0.58 * base_g, seed=500 + step_idx)
            add_stereo(bed, t_cur, dl, dr)
        elif bar_pos == 7 and t_cur >= 35.0:
            # Driving syncopated pickup hit
            dl, dr = make_war_drum(0.42, 180, 72, punch=0.52 * base_g, seed=500 + step_idx)
            add_stereo(bed, t_cur, dl, dr)
        # Subtle metallic industrial hi-tick on every step
        if t_cur >= 21.0:
            nt = int(0.06 * SR)
            tt = np.linspace(0, 0.06, nt, endpoint=False, dtype=np.float32)
            tick = smooth_bp_1d(rng.standard_normal(nt).astype(np.float32), 4500, 10500, order=2) * np.exp(-tt * 65.0)
            pan = -0.35 if (step_idx % 2 == 0) else 0.35
            add_stereo(bed, t_cur, tick, gain=0.14 * (0.7 + 0.5 * act_prog), pan=pan)
        # Heartbeat pulse under early Act II Corridor Stalkers
        if t_cur < 27.5 and bar_pos in (0, 4):
            add_stereo(bed, t_cur, make_heartbeat(0.32), gain=0.8)
        t_cur += beat * 0.5
        step_idx += 1

    # Low chugging D-Phrygian synth pulse in Act II (20.5 - 49.5)
    t_ost = 20.5
    notes_act2 = [36.71, 36.71, 38.89, 36.71, 43.65, 36.71, 38.89, 55.00]
    ni = 0
    while t_ost < 49.2:
        fn = notes_act2[(ni // 4) % len(notes_act2)] * 2.0  # D2 range
        nd = int(0.24 * SR)
        tt = np.linspace(0, 0.24, nd, endpoint=False, dtype=np.float32)
        ph = 2 * math.pi * fn * tt
        saw = 2.0 * ((ph / (2 * math.pi)) % 1.0) - 1.0
        pulse = smooth_lp_1d(saw, 280.0 + 180.0 * ((t_ost - 20.5) / 29.0), order=2)
        env = (1.0 - np.exp(-tt / 0.008)) * np.exp(-tt * 10.5)
        add_stereo(bed, t_ost, pulse * env, gain=0.17, pan=0.08 * math.sin(ni * 0.7))
        t_ost += beat * 0.5
        ni += 1

    # Impact hit on Acid Breach cut (28.0)
    dl, dr = make_war_drum(1.2, 145, 34, punch=1.25, seed=280)
    add_stereo(bed, 28.0, dl, dr)

    # 6. Battle SFX — Acid Breach (28.0 - 35.0)
    for tr, rds, pn, sd in [
        (28.25, 6, -0.35, 401), (29.55, 5, -0.30, 402),
        (31.05, 7, -0.35, 403), (32.45, 5, -0.28, 404), (33.70, 6, -0.32, 405),
    ]:
        add_stereo(bed, tr, make_pulse_rifle_burst(rds, 13.0, seed=sd), gain=0.25, pan=pn)
    add_stereo(bed, 28.85, make_acid_sizzle(2.9, seed=71), gain=0.34, pan=0.48)
    add_stereo(bed, 32.55, make_acid_sizzle(2.1, seed=72), gain=0.30, pan=0.55)
    # Short whoosh into Fire vs Titan (35.0)
    rl2, rr2 = make_riser(1.1, 110, 720, seed=73)
    add_stereo(bed, 33.9, rl2, rr2, gain=0.28)

    # 7. Battle SFX — Fire vs Titan (35.0 - 42.5)
    fl1, fr1 = make_flamethrower(3.3, seed=81)
    add_stereo(bed, 35.25, fl1, fr1, gain=0.40)
    fl2, fr2 = make_flamethrower(2.8, seed=82)
    add_stereo(bed, 39.20, fl2, fr2, gain=0.38)
    # Heavy Colossus footsteps
    for ts in [36.85, 38.95, 40.95]:
        sl, sr = make_war_drum(0.75, 92, 31, punch=0.78, seed=int(ts * 10))
        add_stereo(bed, ts, sl, sr, gain=0.75)

    # 8. Battle SFX — Total Hangar War (42.5 - 49.5)
    tl1, tr1 = make_tank_boom(2.4, seed=91)
    add_stereo(bed, 44.50, tl1, tr1, gain=0.72)
    tl2, tr2 = make_tank_boom(2.0, seed=92)
    add_stereo(bed, 48.10, tl2, tr2, gain=0.62)
    for tr, rds, pn, sd in [
        (42.95, 6, 0.42, 411), (45.35, 8, 0.55, 412),
        (46.55, 5, 0.35, 413), (47.45, 7, 0.48, 414),
    ]:
        add_stereo(bed, tr, make_pulse_rifle_burst(rds, 14.2, seed=sd), gain=0.22, pan=pn)
    add_stereo(bed, 43.75, make_electric_arc(0.9, seed=131), gain=0.32, pan=-0.62)
    add_stereo(bed, 46.85, make_electric_arc(0.85, seed=132), gain=0.30, pan=-0.58)

    # 9. Act III Gameplay Reveal (49.5 - 57.5) — sleek dark tactical pulse
    dl_gp, dr_gp = make_war_drum(1.1, 130, 36, punch=0.95, seed=495)
    add_stereo(bed, 49.50, dl_gp, dr_gp)
    arp_notes = [146.83, 220.00, 174.61, 220.00, 155.56, 220.00, 174.61, 293.66]  # D-Phrygian sleek arp
    t_gp = 49.50
    gi = 0
    step_gp = 0.25  # crisp 120 BPM 8th-note grid
    while t_gp < 57.35:
        fa = arp_notes[gi % len(arp_notes)]
        nd = int(0.22 * SR)
        tt = np.linspace(0, 0.22, nd, endpoint=False, dtype=np.float32)
        s = (np.sin(2 * math.pi * fa * tt) * 0.65 + np.sin(2 * math.pi * fa * 2.0 * tt) * 0.25)
        env = (1.0 - np.exp(-tt / 0.004)) * np.exp(-tt * 11.5)
        add_stereo(bed, t_gp, s * env, gain=0.11, pan=-0.32 if gi % 2 == 0 else 0.32)
        if gi % 2 == 0:
            # Tight sub-kick
            nk = int(0.32 * SR)
            tk = np.linspace(0, 0.32, nk, endpoint=False, dtype=np.float64)
            fk = 38.0 + 78.0 * np.exp(-tk * 26.0)
            kick = np.sin(2 * math.pi * np.cumsum(fk) / SR) * np.exp(-tk * 8.5)
            add_stereo(bed, t_gp, kick.astype(np.float32), gain=0.34)
        t_gp += step_gp
        gi += 1
    # Subtle holographic UI ping when phones arrive & swap
    for tui, fui in [(49.85, 1174.66), (50.35, 1479.98), (53.65, 1760.0)]:
        pl, pr = make_sonar_ping(fui, 0.45, 0.09)
        add_stereo(bed, tui, pl, pr)

    # 10. Act III Rapid-Fire Climax Montage (57.50 - 62.90) -> DEAD SILENCE (62.90 - 63.50)
    for idx, tc in enumerate(MONTAGE_CUTS):
        prog = idx / max(1, len(MONTAGE_CUTS) - 1)
        dl, dr = make_war_drum(0.75, 145 + 30 * prog, 36, punch=1.05 + 0.25 * prog, seed=700 + idx)
        add_stereo(bed, tc, dl, dr)
        gl, gr = make_glitch_slash(0.24, seed=750 + idx)
        add_stereo(bed, tc, gl, gr, gain=0.38 + 0.16 * prog)
    # Rapid double-time snare/tom roll under blade_reaper closeup (61.45 - 62.85)
    t_roll = 61.50
    ri = 0
    while t_roll < 62.84:
        prog = (t_roll - 61.50) / 1.35
        dl, dr = make_war_drum(0.30, 160 + 50 * prog, 52, punch=0.45 + 0.45 * prog, seed=820 + ri)
        add_stereo(bed, t_roll, dl, dr, gain=0.72)
        t_roll += max(0.085, 0.17 - 0.075 * prog)
        ri += 1
    # Massive terrifying rising turbine/string screech into 62.89!
    rl_cl, rr_cl = make_riser(5.38, 68.0, 1920.0, seed=901)
    add_stereo(bed, 57.50, rl_cl, rr_cl, gain=0.66)

    # HARD CHOKE TO DEAD SILENCE at 62.90 - 63.50 (15ms micro-fade so zero click!)
    i_sil0 = int(SILENCE_START * SR)
    i_sil1 = int(TITLE_SLAM_T * SR)
    fade_n = int(0.018 * SR)
    if i_sil0 > fade_n:
        bed[i_sil0 - fade_n:i_sil0] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)[:, None]
    bed[i_sil0:i_sil1] = 0.0

    # Single chilling heartbeat + lone sonar ping inside the dead silence!
    add_stereo(bed, 62.94, make_heartbeat(0.36), gain=0.9)
    pl_s, pr_s = make_sonar_ping(2980.0, 0.52, 0.24)
    add_stereo(bed, 63.06, pl_s, pr_s)
    # Tiny mute ramp right before 63.50 slam
    bed[i_sil1 - int(0.008 * SR):i_sil1] *= np.linspace(1.0, 0.0, int(0.008 * SR), dtype=np.float32)[:, None]

    # Re-add Title Slam BRAAAM right at 63.50 (above it was already added, ensure intact starting at 63.50)
    # Shimmering horror glass/metal decay ring on Title Slam
    nt_sh = int(3.8 * SR)
    ts_sh = np.linspace(0, 3.8, nt_sh, endpoint=False, dtype=np.float32)
    shimmer = (
        np.sin(2 * math.pi * 587.33 * ts_sh) * 0.25
        + np.sin(2 * math.pi * 880.0 * ts_sh) * 0.18
        + np.sin(2 * math.pi * 1174.66 * ts_sh) * 0.12
    ) * np.exp(-ts_sh * 0.85) * 0.15
    add_stereo(bed, TITLE_SLAM_T, shimmer, np.roll(shimmer, 220), gain=0.95)

    # 11. Outro (68.5 - 74.0) subtle dark pulse + final sonar ping
    add_stereo(bed, 68.50, make_heartbeat(0.30), gain=0.85)
    pl_end, pr_end = make_sonar_ping(2620.0, 1.15, 0.19)
    add_stereo(bed, 72.15, pl_end, pr_end)

    # Clean final fade-out 73.1 -> 74.0
    i_fo = int(73.1 * SR)
    bed[i_fo:] *= np.linspace(1.0, 0.0, N - i_fo, dtype=np.float32)[:, None] ** 1.6

    # DC remove below 24Hz
    bed[:, 0] = smooth_hp_1d(bed[:, 0], 24.0, order=2)
    bed[:, 1] = smooth_hp_1d(bed[:, 1], 24.0, order=2)
    return bed


# ---------------------------------------------------------------------------
# Voiceover Placement, Sidechain Ducking & SRT Export
# ---------------------------------------------------------------------------

def fmt_srt_time(sec: float) -> str:
    ms = int(round(max(0.0, sec) * 1000.0))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


SRT_DISPLAY = {
    "de": {
        "vo_de_1":  "Sektor Acheron IV.\nSeit sechs Tagen funkt die Nostromo-IX ... kein einziges Signal.",
        "vo_de_2":  "Sie dachten, die Menschen halten die Stellung.\nDoch im Dunkeln ... erwacht der Schwarm.",
        "vo_de_3":  "Fünf tödliche Alien-Arten.\nVon lautlosen Lauerern ...",
        "vo_de_4a": "... über ätzende Säure-Brut ...",
        "vo_de_4b": "... bis zum unaufhaltsamen Koloss.",
        "vo_de_5":  "Gegen Space Marines, Geschütze,\nFlammenwerfer und Belagerungspanzer.",
        "vo_de_6":  "Plane jeden Zug. Mutier deinen Schwarm.\nErobere jedes Deck – in Echtzeit.",
        "vo_de_7":  "BREED.",
        "vo_de_8":  "Jetzt kostenlos für Android bei Google Play.",
    },
    "en": {
        "vo_en_1":  "Sector Acheron IV.\nFor six days, the Nostromo-IX has sent ... no signal.",
        "vo_en_2":  "They thought the marines could hold the line.\nBut in the dark ... the brood awakens.",
        "vo_en_3":  "Five lethal alien species.\nFrom silent Stalkers ...",
        "vo_en_4a": "... to corrosive Acid Brood ...",
        "vo_en_4b": "... to the unstoppable Colossus.",
        "vo_en_5":  "Against Space Marines, auto-turrets,\npyro guards, and siege tanks.",
        "vo_en_6":  "Plan every move. Mutate your brood.\nConquer every deck – in real time.",
        "vo_en_7":  "BREED.",
        "vo_en_8":  "Download free on Android – now on Google Play.",
    },
}

# Desired target windows (slot_start, slot_end) for centering/fitting VO cleanly inside each scene
VO_SLOTS = [
    ("1",  3.75, 10.85),
    ("2",  11.30, 18.05),
    ("3",  21.15, 27.60),
    ("4a", 29.10, 34.40),
    ("4b", 36.10, 41.90),
    ("5",  43.00, 49.15),
    ("6",  49.95, 57.25),
    ("7",  64.15, 67.80),
    ("8",  69.00, 73.10),
]


def mix_language(lang: str, bed: np.ndarray, vo_meta: dict):
    vo_bus = np.zeros((N, 2), dtype=np.float32)
    vo_dry_env = np.zeros(N, dtype=np.float32)
    srt_entries = []

    print(f"\n--- Mixing {lang.upper()} VO & Ducking ---")
    for suffix, w0, w1 in VO_SLOTS:
        key = f"vo_{lang}_{suffix}"
        info = vo_meta[lang][key]
        raw = load_wav_mono(info["wav"])
        dur = len(raw) / float(SR)
        # Fit comfortably inside window: slight lead offset, or pull back if longer than window
        avail = w1 - w0
        if dur <= avail:
            if suffix in ("4a", "4b"):
                t_start = w0 + min(0.55, (avail - dur) * 0.35)
            elif suffix == "7":
                t_start = w0 + 0.15  # punch right after initial 63.50 BRAAAM transient!
            else:
                t_start = w0 + min(0.25, (avail - dur) * 0.25)
        else:
            t_start = max(0.0, w1 - dur)
            print(f"  [WARN] {key} dur={dur:.2f}s > slot {avail:.2f}s -> placed at {t_start:.2f}s")

        t_end = t_start + dur
        # Dry envelope for sidechain ducking
        i0 = int(round(t_start * SR))
        ln = min(len(raw), N - i0)
        if ln > 0:
            duck_weight = 0.55 if suffix == "7" else 1.0  # let BRAAAM stay huge on "BREED."
            vo_dry_env[i0:i0 + ln] = np.maximum(vo_dry_env[i0:i0 + ln], np.abs(raw[:ln]) * duck_weight)

        sl, sr = process_cinema_vo(raw)
        vo_gain = 1.08 if suffix == "7" else 0.98
        add_stereo(vo_bus, t_start, sl, sr, gain=vo_gain)

        srt_entries.append((t_start, t_end, SRT_DISPLAY[lang][key]))
        print(f"  {key:10s}: {t_start:6.2f}s -> {t_end:6.2f}s ({dur:4.2f}s)")

    # Add cold-open visual telemetry cue to SRT for completeness? Keep SRT faithful to spoken + key title
    # Smooth sidechain ducking curve (fast anticipation + smooth tail release)
    env_rms = moving_avg(vo_dry_env, int(0.18 * SR))
    # Binary-ish smooth gate scaled to [0..1]
    activity = np.clip((env_rms - 0.012) / 0.065, 0.0, 1.0)
    # Asymmetric anticipation/release smoothing
    activity = moving_avg(np.roll(activity, -int(0.06 * SR)), int(0.28 * SR))
    duck_gain = (1.0 - 0.58 * activity).astype(np.float32)  # ~ -7.5 dB when speaking

    mix = bed * duck_gain[:, None] * 0.86 + vo_bus * 0.95
    mix = soft_limit(mix, ceiling_db=-1.2)

    out_wav = os.path.join(AUDIO_DIR, f"mix_{lang}.wav")
    save_wav_stereo(out_wav, mix)
    rms_db = 20.0 * math.log10(max(float(np.sqrt(np.mean(mix ** 2))), 1e-9))
    pk_db = 20.0 * math.log10(max(float(np.max(np.abs(mix))), 1e-9))
    print(f"Saved {out_wav} | Peak: {pk_db:.2f} dBFS | Integrated RMS: {rms_db:.2f} dBFS")

    # Write synchronized SRT
    srt_path = os.path.join(BASE_DIR, f"BREED_Trailer_{lang.upper()}.srt")
    with open(srt_path, "w", encoding="utf-8") as f:
        for idx, (ts, te, txt) in enumerate(srt_entries, start=1):
            f.write(f"{idx}\n{fmt_srt_time(ts)} --> {fmt_srt_time(te + 0.18)}\n{txt}\n\n")
    print(f"Saved {srt_path} ({len(srt_entries)} cues)")


def main():
    meta_path = os.path.join(AUDIO_DIR, "vo_meta.json")
    with open(meta_path, "r", encoding="utf-8") as f:
        vo_meta = json.load(f)
    bed = build_score_and_sfx()
    mix_language("de", bed, vo_meta)
    mix_language("en", bed, vo_meta)
    print("\nALL AUDIO MIXES & SUBTITLES COMPLETE.")


if __name__ == "__main__":
    main()
