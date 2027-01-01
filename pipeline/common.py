"""Shared timeline constants and helpers (stdlib only: Blender imports this too)."""
import json
from pathlib import Path

W, H, FPS, N = 1920, 810, 24, 477
DUR = N / FPS  # 19.875s exactly
HERO_END = 335
ACT4 = 336
WM_N = 48
SHARDS = 16
CLEAN = "DEVI_70MM_THEATRE_CLEAN.mp4"
MARKED = "DEVI_70MM_THEATRE_mr_vikky__07.mp4"
QA_FRAMES = (2, 45, 115, 205, 295, 395, 435, 458)

# Exact V2 Aaradhana 1:1 choreography windows
DEFAULT_SLAMS = (240, 254, 268, 282)
DEFAULT_HERO_STRIKES = (
    # (start_frame, end_frame, kind)
    (193, 199, "pullback_arc"),
    (238, 258, "bl_to_tr"),
    (284, 308, "tl_to_br"),
    (302, 324, "tl_to_br_peak"),
)
DEFAULT_SKY_STRIKES = (
    # Continuous active storm lightning ALL THE WAY through F477
    (362, 376, "upper_left"),
    (388, 404, "left_and_right"),
    (426, 442, "cloud_flash_center"),
    (446, 468, "peak_vertical_right"),
    (469, 477, "trailing_crackle"),
)


def shard_frames(shard_idx, total_shards=SHARDS):
    """Distribute ALL 477 frames (1..477) evenly across 16 shards (~30 frames/shard)."""
    return list(range(1 + shard_idx, N + 1, total_shards))


def t2f(t):
    return int(round(t * FPS)) + 1


def load_beats(build):
    p = Path(build) / "beats.json"
    if not p.exists():
        return {"peaks": [], "engine": "none"}
    try:
        return json.loads(p.read_text())
    except Exception:
        return {"peaks": [], "engine": "invalid"}


def nearest_peak(beats, target_frame, max_dist=3):
    """Tightly snap target_frame to strongest librosa onset peak within +-max_dist frames."""
    best_f, best_score = target_frame, -1.0
    for p in beats.get("peaks", []):
        f = t2f(p["t"])
        d = abs(f - target_frame)
        if d <= max_dist:
            score = float(p.get("s", 0.5)) - 0.08 * d
            if score > best_score:
                best_f, best_score = f, score
    return best_f


def slam_frames(beats):
    """Four Z-depth impact frames for 7, 0, M, M tightly snapped near F240/F254/F268/F282."""
    out = []
    min_gap = 11
    for target in DEFAULT_SLAMS:
        snapped = nearest_peak(beats, target, max_dist=3)
        if out and snapped < out[-1] + min_gap:
            snapped = out[-1] + min_gap
        out.append(max(236, min(290, snapped)))
    return out


def hero_strikes(beats):
    """Behind-text razor-thin 3D fractal lightning windows (locked to V2 timings)."""
    return list(DEFAULT_HERO_STRIKES)


def sky_strikes(beats):
    """Act 4 continuous storm-sky lightning windows right up to F477."""
    # Keep exact locked windows (tiny +-2 frame beat nudge only on non-trailing strikes)
    windows = []
    for s, e, kind in DEFAULT_SKY_STRIKES:
        if kind == "trailing_crackle":
            windows.append((s, e, kind))
        else:
            dur = e - s
            ns = nearest_peak(beats, s, max_dist=2)
            ns = max(s - 2, min(s + 2, ns))
            windows.append((ns, min(N, ns + dur), kind))
    return windows


def flash_envelope(frame, beats):
    """Subtle beat-reactive luminance envelope (0..1)."""
    env = 0.0
    for s, e, kind in sky_strikes(beats):
        if s <= frame <= e:
            mid = s + (e - s) * 0.25
            d = abs(frame - mid) / max(1.0, (e - s) * 0.75)
            amp = 0.85 if "peak" in kind else (0.35 if "trailing" in kind else 0.65)
            env = max(env, amp * max(0.0, 1.0 - d))
    return env
