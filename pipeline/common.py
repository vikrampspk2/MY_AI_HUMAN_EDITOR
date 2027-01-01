"""Shared timeline constants and helpers — V3 1:1 Carbon-Copy Aaradhana Choreography (stdlib only)."""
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
QA_FRAMES = (1, 96, 120, 216, 252, 292, 396, 458)

# Exact measured Aaradhana reference timings (1:1 carbon copy)
DEFAULT_SLAMS = (248, 262, 276, 288)
DEFAULT_HERO_STRIKES = (
    # (start_frame, end_frame, kind)
    (191, 198, "pullback_arc"),
    (248, 260, "bl_to_tr"),
    (286, 322, "tl_to_br"),
)
DEFAULT_SKY_STRIKES = (
    # Non-stop 0.5s Aaradhana storm cadence all the way through F477
    (356, 368, "upper_left"),
    (370, 380, "cloud_roll_right"),
    (382, 394, "double_left_right"),
    (395, 405, "internal_cloud_flash"),
    (406, 420, "wide_web"),
    (428, 442, "double_vert_left_center"),
    (450, 464, "massive_center_right"),
    (465, 477, "final_cloud_flash"),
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


def slam_frames(beats=None):
    """Exact Aaradhana Z-depth slam frames for 7, 0, M, M."""
    return list(DEFAULT_SLAMS)


def hero_strikes(beats=None):
    """Exact Aaradhana behind-text fractal plasma lightning windows."""
    return list(DEFAULT_HERO_STRIKES)


def sky_strikes(beats=None):
    """Exact Aaradhana non-stop Act 4 storm-sky windows right through F477."""
    return list(DEFAULT_SKY_STRIKES)
