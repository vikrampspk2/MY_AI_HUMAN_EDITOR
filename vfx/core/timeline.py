"""Single source of truth. n is 0-based: n = 0..476, t = n/24. 477 frames = 19.875 s."""
import json
from pathlib import Path

FPS, N, W, H = 24, 477, 1920, 810
SHOTS = [("welcome",0,91), ("smoke_whip",92,101), ("devi",102,227), ("slam70mm",228,335), ("theatre",336,476)]
LETTER_ARRIVE = {"W":2, "E":12, "L":21, "C":30, "O":39, "M":48, "E2":57}   # each flight = 9 frames
SLAMS = {"7":252, "0":264, "M1":276, "M2":288}
# theatre sky cues: (frame, x0,y0, x1,y1 as fractions of W/H, strength). y1 may go below the roofline.
STRIKES = [(360,.16,-.02,.24,.62,1.0),(384,.20,0,.14,.60,1.0),(384,.64,-.02,.70,.55,.9),
           (408,.10,0,.30,.55,1.0),(408,.52,-.03,.46,.45,.9),(408,.88,0,.72,.52,1.0),
           (432,.22,0,.18,.62,1.0),(433,.48,-.02,.53,.44,1.0),(444,.50,0,.56,.30,.4),
           (456,.34,-.03,.28,.66,1.0)]
# sheet-lightning keyframes per cloud light group: (frame, upper_left, center, upper_right)
FLASH = [(336,0,0,0),(348,0,0,0),(360,.15,0,0),(366,0,0,0),(372,0,0,.9),(380,0,0,.25),(384,.45,.15,.4),
         (392,.08,.04,.08),(396,1.0,.85,.15),(402,.4,.35,.1),(408,.55,.5,.5),(415,.15,.1,.1),(420,0,0,0),
         (431,0,0,0),(432,.7,.5,0),(438,.1,.1,0),(444,.05,.12,.03),(452,.02,.02,.02),(456,.65,.4,.05),
         (462,.15,.1,.05),(468,1.0,.95,.9),(476,.85,.80,.75)]


def _apply_config_overrides():
    cfg_path = Path(__file__).resolve().parents[1] / "config.json"
    if not cfg_path.exists():
        return
    try:
        cfg = json.loads(cfg_path.read_text())
    except Exception:
        return
    if isinstance(cfg.get("slams"), dict):
        for k, v in cfg["slams"].items():
            if k in SLAMS:
                SLAMS[k] = int(v)
    if isinstance(cfg.get("strikes_spec"), list) and cfg["strikes_spec"]:
        STRIKES.clear()
        for s in cfg["strikes_spec"]:
            STRIKES.append((int(s[0]), float(s[1]), float(s[2]), float(s[3]), float(s[4]), float(s[5])))
    elif isinstance(cfg.get("strike_frames"), list) and len(cfg["strike_frames"]) == len(STRIKES):
        for i, f in enumerate(cfg["strike_frames"]):
            s = STRIKES[i]
            STRIKES[i] = (int(f), s[1], s[2], s[3], s[4], s[5])


_apply_config_overrides()


def shot(n):
    return next(s for s, a, b in SHOTS if a <= n <= b)

def zoom(n):
    """Theatre pull-out: 2.15x at 336, cubic ease-out, exactly 1.0x from 408 on."""
    p = min(max((n - 336) / 72.0, 0.0), 1.0)
    return 1.0 + 1.15 * (1.0 - p) ** 3

def flash(n):
    import numpy as np
    k = np.array(FLASH, float)
    return [float(np.interp(n, k[:,0], k[:,i])) for i in (1, 2, 3)]

def shard_frames(shard, total=16):
    return list(range(shard, N, total))          # interleaved so heavy shots spread evenly

def active_strikes(n):
    """-> [(index, (x0,y0,x1,y1), brightness)]; brightness peaks exactly on the cue frame."""
    try:
        from .lightning import envelope
    except ImportError:
        from lightning import envelope
    return [(i, s[1:5], s[5]*envelope(n - s[0] + 1)) for i, s in enumerate(STRIKES) if envelope(n - s[0] + 1) > 0]
