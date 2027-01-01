"""Cinema SFX builder for DEVI 70MM v6.

Downloads/uses real CC thunder recordings from Wikimedia Commons (/tmp/audio/sfx/),
synthesizes punchy metallic 'PAT-PAT-PAT-PAT' sub-slams + stereo air-whooshes +
theatre reveal boom, applies subtle transient BGM ducking (-2.5 dB / 90 ms),
and outputs a 48 kHz 24-bit stereo SFX + ducked BGM master ready for 2-pass loudnorm.
"""
import argparse
import json
import subprocess
from pathlib import Path

import numpy as np

SR = 48000
DUR = 19.875
NS = int(round(SR * DUR))


def load_stereo(path):
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "2", "-ar", str(SR), "-f", "f32le", "-"],
        check=True, capture_output=True,
    ).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()


def write_wav_s24(arr, path):
    arr = np.clip(arr, -0.999, 0.999).astype(np.float32)
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-",
         "-c:a", "pcm_s24le", str(path)],
        input=arr.tobytes(), check=True,
    )


def place(buf, clip, start_s, gain=1.0, fade_in=0.005, fade_out=0.06):
    i0 = int(round(start_s * SR))
    if i0 >= len(buf) or len(clip) == 0:
        return
    c = clip.astype(np.float32).copy()
    fi = min(int(fade_in * SR), len(c) // 2)
    fo = min(int(fade_out * SR), len(c) // 2)
    if fi > 1:
        c[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
    if fo > 1:
        c[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]
    n = min(len(c), len(buf) - i0)
    if i0 < 0:
        skip = -i0
        if skip >= len(c):
            return
        n = min(len(c) - skip, len(buf))
        buf[:n] += c[skip:skip + n] * gain
    else:
        buf[i0:i0 + n] += c[:n] * gain


def extract_loudest_window(clip, pre_s=0.04, dur_s=2.6, search_start_s=0.0, search_end_s=None):
    """Find sharpest transient thunder crack peak in real recording."""
    s0 = int(search_start_s * SR)
    s1 = int(search_end_s * SR) if search_end_s else len(clip)
    seg = clip[s0:s1]
    mono = seg.mean(axis=1)
    hop = int(0.01 * SR)
    m = len(mono) // hop
    env = np.sqrt((mono[:m * hop].reshape(m, hop) ** 2).mean(axis=1) + 1e-12)
    # Sharpest rise + high energy score
    rise = np.maximum(np.diff(env, prepend=env[0]), 0.0)
    score = rise * 0.65 + env * 0.35
    pk = int(np.argmax(score)) * hop + s0
    a = max(0, pk - int(pre_s * SR))
    b = min(len(clip), a + int(dur_s * SR))
    out = clip[a:b].copy()
    norm = max(float(np.abs(out).max()), 1e-4)
    return out / norm


def make_pat_slam(weight=1.0, heaviest=False, seed=1):
    """Punchy metallic cinema 'PAT' slam: tight 55-120 Hz sub-drop + crisp 1.5-4.5 kHz slap + 220ms dark hall tail."""
    rng = np.random.default_rng(seed)
    dur = 0.65 if heaviest else 0.42
    t = np.arange(int(dur * SR), dtype=np.float32) / SR

    # 1. Tight sub-punch pitch drop (125 Hz -> 48 Hz)
    f0 = 132.0 if not heaviest else 118.0
    f1 = 50.0 if not heaviest else 40.0
    freq = f1 + (f0 - f1) * np.exp(-t * 28.0)
    phase = 2.0 * np.pi * np.cumsum(freq) / SR
    sub = np.sin(phase) * np.exp(-t * (10.5 if not heaviest else 6.8))

    # 2. Crisp metallic 'PAT' slap transient (band-passed noise burst 1.5-4.5 kHz)
    raw_n = rng.standard_normal(len(t)).astype(np.float32)
    # Simple FFT bandpass 1.5-4.5 kHz
    sp = np.fft.rfft(raw_n)
    freqs = np.fft.rfftfreq(len(t), 1.0 / SR)
    bp = np.exp(-0.5 * ((freqs - 2800.0) / 1100.0) ** 2)
    slap = np.fft.irfft(sp * bp, n=len(t)).astype(np.float32)
    slap /= max(float(np.abs(slap).max()), 1e-4)
    slap *= np.exp(-t * 42.0) * 0.85

    # 3. 220ms dark hall reflection tail (stereo spread)
    rev_l = np.zeros_like(t)
    rev_r = np.zeros_like(t)
    for d_ms, g_l, g_r in [(24, 0.22, 0.14), (58, 0.14, 0.20), (112, 0.09, 0.11), (185, 0.05, 0.06)]:
        di = int(d_ms * 0.001 * SR)
        if di < len(t):
            rev_l[di:] += slap[:-di] * g_l + sub[:-di] * (g_l * 0.45)
            rev_r[di:] += slap[:-di] * g_r + sub[:-di] * (g_r * 0.45)

    L = (sub * 0.92 + slap * 0.78 + rev_l) * weight
    R = (sub * 0.92 + slap * 0.74 + rev_r) * weight
    st = np.stack([L, R], axis=1)
    st = np.tanh(st * 1.45) / np.tanh(1.45)  # warm cinema transient saturation
    return st


def make_whoosh(dur=0.45, pan_dir=1.0, heavy=False, seed=2):
    """Smooth stereo air-whoosh sweeping L->R (or R->L)."""
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    t = np.linspace(0.0, 1.0, n, dtype=np.float32)
    raw = rng.standard_normal(n).astype(np.float32)
    # Time-varying bandpass approximation via layered filtered bands
    sp = np.fft.rfft(raw)
    freqs = np.fft.rfftfreq(n, 1.0 / SR)
    low = np.fft.irfft(sp * np.exp(-0.5 * ((freqs - 280.0) / 180.0) ** 2), n=n)
    mid = np.fft.irfft(sp * np.exp(-0.5 * ((freqs - 950.0) / 500.0) ** 2), n=n)
    hi = np.fft.irfft(sp * np.exp(-0.5 * ((freqs - 2600.0) / 1100.0) ** 2), n=n)
    env = np.maximum(0.0, np.sin(np.pi * t)) ** (1.6 if heavy else 2.2)
    body = (low * (1.2 if heavy else 0.5) + mid * 0.8 + hi * 0.45 * (t ** 0.7)) * env
    body /= max(float(np.abs(body).max()), 1e-4)
    pan = 0.5 + 0.45 * pan_dir * (2.0 * t - 1.0)
    return np.stack([body * np.sqrt(1.0 - pan), body * np.sqrt(pan)], axis=1)


def make_reveal_boom(seed=9):
    """MASSIVE cinema sub-bass theatre smash-cut boom at n=336 (14.000s)."""
    rng = np.random.default_rng(seed)
    dur = 2.1
    t = np.arange(int(dur * SR), dtype=np.float32) / SR
    freq = 32.0 + 78.0 * np.exp(-t * 14.0)
    sub = np.sin(2.0 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 2.1)
    hit = rng.standard_normal(len(t)).astype(np.float32)
    sp = np.fft.rfft(hit)
    freqs = np.fft.rfftfreq(len(t), 1.0 / SR)
    lp = np.fft.irfft(sp * np.exp(-0.5 * (freqs / 420.0) ** 2), n=len(t)).astype(np.float32)
    lp /= max(float(np.abs(lp).max()), 1e-4)
    boom = sub * 0.95 + lp * np.exp(-t * 4.5) * 0.65
    boom = np.tanh(boom * 1.6) / np.tanh(1.6)
    return np.stack([boom, boom], axis=1)


def build_sfx_and_mix(bgm_wav, out_wav, sfx_dir="/tmp/audio/sfx"):
    bgm = load_stereo(bgm_wav)
    if len(bgm) < NS:
        pad = np.zeros((NS - len(bgm), 2), dtype=np.float32)
        bgm = np.vstack([bgm, pad])
    else:
        bgm = bgm[:NS]

    sfx = np.zeros((NS, 2), dtype=np.float32)

    # Load real Wikimedia CC thunder recordings
    sfx_dir = Path(sfx_dir)
    th_files = [sfx_dir / f for f in ("Thunder_crack_2B.ogg", "Thunder_Claps.ogg", "Thunder.ogg") if (sfx_dir / f).exists()]
    real_thunders = []
    for p in th_files:
        try:
            real_thunders.append((p.name, load_stereo(p)))
        except Exception as e:
            print(f"[sfx] WARN cannot load {p.name}: {e}")

    print(f"[sfx] Loaded {len(real_thunders)} real CC thunder recordings: {[n for n,_ in real_thunders]}")
    if real_thunders:
        t_crack = extract_loudest_window(real_thunders[0][1], pre_s=0.02, dur_s=2.4)
        t_clap = extract_loudest_window(real_thunders[min(1, len(real_thunders)-1)][1], pre_s=0.02, dur_s=3.2)
        t_roll = extract_loudest_window(real_thunders[-1][1], pre_s=0.05, dur_s=4.2)
        # Alternate mid-segments so strikes sound distinct and natural
        raw0 = real_thunders[0][1]
        t_crack2 = extract_loudest_window(raw0, pre_s=0.02, dur_s=2.6, search_start_s=min(8.0, len(raw0)/SR*0.3))
        raw1 = real_thunders[min(1, len(real_thunders)-1)][1]
        t_clap2 = extract_loudest_window(raw1, pre_s=0.02, dur_s=3.0, search_start_s=min(12.0, len(raw1)/SR*0.35))
    else:
        raise RuntimeError("No real Wikimedia thunder recordings found!")

    # 1. WELCOME letter flight stereo whooshes (subtle cinema sweep)
    for idx, f_arr in enumerate((2, 12, 21, 30, 39, 48, 57)):
        place(sfx, make_whoosh(0.32, pan_dir=-1.0 if idx % 2 == 0 else 1.0, seed=10 + idx),
              max(0.0, (f_arr - 6) / 24.0), gain=0.14)

    # 2. Heavy smoke whip (n=92 = 3.833s) & DEVI pullback whip (n=180 = 7.500s) & lock hit (n=216 = 9.000s)
    place(sfx, make_whoosh(0.62, pan_dir=-1.0, heavy=True, seed=31), 92 / 24.0 - 0.12, gain=0.42)
    place(sfx, make_whoosh(0.55, pan_dir=1.0, heavy=True, seed=32), 180 / 24.0 - 0.10, gain=0.36)
    place(sfx, make_pat_slam(weight=0.55, heaviest=False, seed=33), 216 / 24.0, gain=0.38)

    # 3. PUNCHY "PAT - PAT - PAT - PAT" SLAM HITS ON 70 MM (exact landing frames!)
    place(sfx, make_pat_slam(weight=0.95, heaviest=False, seed=41), 252 / 24.0, gain=0.82)  # 7 @ 10.500s
    place(sfx, make_pat_slam(weight=0.98, heaviest=False, seed=42), 264 / 24.0, gain=0.86)  # 0 @ 11.000s
    place(sfx, make_pat_slam(weight=1.00, heaviest=False, seed=43), 276 / 24.0, gain=0.90)  # M @ 11.500s
    place(sfx, make_pat_slam(weight=1.05, heaviest=True,  seed=44), 288 / 24.0, gain=0.98)  # M @ 12.000s (heaviest!)

    # Real thunder cracks behind Act 3 lightning bolts
    place(sfx, t_crack,  252 / 24.0, gain=0.46)
    place(sfx, t_clap,   288 / 24.0, gain=0.62)

    # 4. MASSIVE sub-bass theatre reveal boom at n=336 (14.000s smash-cut!)
    place(sfx, make_reveal_boom(seed=99), 336 / 24.0, gain=0.85, fade_in=0.004, fade_out=0.25)

    # 5. Act 4 real thunder cracks + rolling garjanalu dead-on every lightning strike!
    place(sfx, t_crack2, 360 / 24.0, gain=0.52)   # 15.000s
    place(sfx, t_clap2,  384 / 24.0, gain=0.62)   # 16.000s
    place(sfx, t_crack,  408 / 24.0, gain=0.68)   # 17.000s
    place(sfx, t_clap,   432 / 24.0, gain=0.58)   # 18.000s
    place(sfx, t_crack2, 456 / 24.0, gain=0.64)   # 19.000s
    place(sfx, t_roll,   464 / 24.0, gain=0.55)   # 19.333s -> climax rolling thunder!

    # 6. Transient ducking (-2.5 dB for 90 ms) on BGM right on each 70 MM slam & reveal boom!
    duck_env = np.ones(NS, dtype=np.float32)
    duck_gain = 10.0 ** (-2.5 / 20.0)  # 0.7499 (-2.5 dB)
    for t_hit in (252/24.0, 264/24.0, 276/24.0, 288/24.0, 336/24.0):
        i0 = max(0, int(round(t_hit * SR)) - int(0.006 * SR))
        i_hold = min(NS, i0 + int(0.090 * SR))
        i_rel = min(NS, i_hold + int(0.065 * SR))
        if i_hold > i0:
            duck_env[i0:i_hold] = np.minimum(duck_env[i0:i_hold], duck_gain)
        if i_rel > i_hold:
            rel = np.linspace(duck_gain, 1.0, i_rel - i_hold, dtype=np.float32)
            duck_env[i_hold:i_rel] = np.minimum(duck_env[i_hold:i_rel], rel)

    # Balance BGM + SFX so "pat-pat" slams & thunder punch unmistakably through without clipping
    mixed = bgm * duck_env[:, None] * 0.72 + sfx * 0.78
    assert np.isfinite(mixed).all(), "FATAL: non-finite sample in cinema mix!"
    # Soft safety limiter before loudnorm
    peak = float(np.abs(mixed).max())
    if peak > 0.96:
        mixed *= (0.96 / peak)
    write_wav_s24(mixed, out_wav)
    print(f"[sfx] Wrote cinema mix {out_wav} (peak={float(np.abs(mixed).max()):.3f}, dur={NS/SR:.3f}s)")

    # Print transient peak dB report around key cues
    mono = mixed.mean(axis=1)
    for label, t_c in [("7 slam", 10.50), ("0 slam", 11.00), ("M1 slam", 11.50), ("M2 slam", 12.00),
                       ("reveal", 14.00), ("strike360", 15.00), ("strike384", 16.00),
                       ("strike408", 17.00), ("strike432", 18.00), ("strike456", 19.00)]:
        seg = mono[int((t_c - 0.02) * SR):min(NS, int((t_c + 0.12) * SR))]
        pk_db = 20.0 * np.log10(max(float(np.abs(seg).max()), 1e-6))
        print(f"  [sfx:cue] {label:10s} @{t_c:5.2f}s  peak={pk_db:6.2f} dBFS")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--bgm", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--sfx-dir", default="/tmp/audio/sfx")
    a = ap.parse_args()
    build_sfx_and_mix(a.bgm, a.out, a.sfx_dir)
