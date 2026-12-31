"""Shared timeline constants and helpers (stdlib only: Blender imports this too)."""
import json
from pathlib import Path

W, H, FPS, N = 1920, 810, 24, 477
DUR = N / FPS
HERO_END, ACT4, WM_N, SHARDS = 334, 335, 48, 16
PREVIEW = [1, 120, 195, 294, 385, 445]
CLEAN, MARKED = "DEVI_70MM_THEATRE_CLEAN.mp4", "DEVI_70MM_THEATRE_mr_vikky__07.mp4"


def shard_frames(i, n=SHARDS):
    return list(range(1 + i, HERO_END + 1, n))


def t2f(t):
    return int(round(t * FPS)) + 1


def load_beats(build):
    p = Path(build) / "beats.json"
    return json.loads(p.read_text()) if p.exists() else {"peaks": []}


def _spaced(beats, lo, hi, gap, limit, taken=()):
    out = list(taken)
    for p in sorted(beats.get("peaks", []), key=lambda p: -p["s"]):
        f = t2f(p["t"])
        if len(out) < limit and lo <= f <= hi and all(abs(f - g) >= gap for g in out):
            out.append(f)
    return out


def slam_frames(beats):
    """Four impact frames for 7, 0, M, M: beat peaks first, even spacing to fill gaps."""
    got = _spaced(beats, 236, 310, 10, 4)
    for d in (238, 258, 278, 298):
        if len(got) < 4 and all(abs(d - g) >= 10 for g in got):
            got.append(d)
    return sorted(got)


def strike_frames(beats):
    """Lightning strikes on the hero acts (one brief arc at F212, then the slams)."""
    return [212] + sorted(_spaced(beats, 232, 326, 8, 9, slam_frames(beats)))


def sky_strikes(beats):
    got = sorted(_spaced(beats, 340, 470, 14, 8))
    return got if len(got) >= 3 else [346, 372, 398, 424, 452]
