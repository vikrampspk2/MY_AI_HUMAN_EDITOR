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

# Verified Aaradhana 1:1 fallback flash/event envelope (used when ref video is unavailable)
DEFAULT_SLAMS = (240, 256, 270, 284)
DEFAULT_HERO_STRIKES = (
    # (start_frame, end_frame, kind)
    (193, 198, "pullback_arc"),
    (238, 252, "lower_left"),
    (286, 302, "main_diag"),
    (304, 326, "main_diag_peak"),
)
DEFAULT_SKY_STRIKES = (
    # (start_frame, end_frame, kind)
    (358, 368, "upper_left"),
    (382, 394, "upper_left_fork"),
    (428, 442, "top_center_vertical"),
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


def nearest_peak(beats, target_frame, max_dist=5):
    """Snap target_frame to strongest librosa onset peak within +-max_dist frames."""
    best_f, best_score = target_frame, -1.0
    for p in beats.get("peaks", []):
        f = t2f(p["t"])
        d = abs(f - target_frame)
        if d <= max_dist:
            score = float(p.get("s", 0.5)) - 0.04 * d
            if score > best_score:
                best_f, best_score = f, score
    return best_f


def slam_frames(beats):
    """Four impact frames for 7, 0, M, M snapped to nearest librosa beat peaks."""
    out = []
    min_gap = 10
    for target in DEFAULT_SLAMS:
        snapped = nearest_peak(beats, target, max_dist=5)
        if out and snapped < out[-1] + min_gap:
            snapped = out[-1] + min_gap
        out.append(max(232, min(306, snapped)))
    return out


def hero_strikes(beats):
    """Behind-text 3D lightning windows for Pull-Back + Act 3 (beat-snapped)."""
    slams = slam_frames(beats)
    s0 = max(236, min(244, slams[0]))
    s3 = max(284, min(296, slams[3]))
    # Subtle early pullback crack + lower-left crack + blazing main diagonal bolts
    return [
        (193, 198, "pullback_arc"),
        (s0 - 2, s0 + 12, "lower_left"),
        (s3 + 2, min(312, s3 + 18), "main_diag"),
        (min(304, s3 + 14), 326, "main_diag_peak"),
    ]


def sky_strikes(beats):
    """Act 4 3D storm-sky lightning windows (beat-snapped to librosa peaks)."""
    windows = []
    for s, e, kind in DEFAULT_SKY_STRIKES:
        dur = e - s
        ns = nearest_peak(beats, s, max_dist=5)
        ns = max(ACT4 + 6, min(N - dur - 2, ns))
        windows.append((ns, ns + dur, kind))
    return windows


def flash_envelope(frame, beats):
    """Optional subtle beat-reactive global luminance hint (0..1)."""
    env = 0.0
    for s, e, kind in sky_strikes(beats):
        if s <= frame <= e:
            mid = s + (e - s) * 0.25
            d = abs(frame - mid) / max(1.0, (e - s) * 0.75)
            amp = 1.0 if "vertical" in kind else 0.75
            env = max(env, amp * max(0.0, 1.0 - d))
    return env
