"""Fractal branching lightning. Coarse shape is fixed per strike; fine detail re-seeds per frame (crackle)."""
import numpy as np, cv2

def _path(a, b, seed, frame, levels=9, rough=0.17, fine_from=6):
    pts = np.array([a, b], np.float64)
    for lv in range(levels):
        rng = np.random.default_rng([seed, lv] if lv < fine_from else [seed, lv, frame])
        d = pts[1:] - pts[:-1]
        nrm = np.stack([-d[:,1], d[:,0]], 1)                      # length == segment length
        mid = (pts[1:] + pts[:-1]) / 2 + nrm * (rng.standard_normal(len(d))[:,None] * (rough if lv < fine_from else rough*0.6))
        new = np.empty((len(pts) + len(mid), 2)); new[0::2] = pts; new[1::2] = mid
        pts = new
    return pts

def bolt(a, b, seed, frame, branches=7, depth=0):
    """-> list of (points, width_px, intensity)"""
    main = _path(a, b, seed, frame, levels=9 - 2*depth, fine_from=max(6 - 2*depth, 3))
    out = [(main, 2.4 * 0.55**depth, 1.0 * 0.5**depth)]
    if depth < 2:
        rng = np.random.default_rng([seed, 99, depth])
        axis = np.subtract(b, a).astype(float)
        for i in range(branches if depth == 0 else 2):
            t = rng.uniform(0.08, 0.82)
            p = main[int(t * (len(main) - 1))]
            ang = np.radians(rng.uniform(22, 55) * rng.choice([-1, 1]))
            R = np.array([[np.cos(ang), -np.sin(ang)], [np.sin(ang), np.cos(ang)]])
            end = p + R @ axis * (1 - t) * rng.uniform(0.30, 0.65)
            out += bolt(p, end, seed*131 + i + 1, frame, branches, depth + 1)
    return out

def render(strokes, w, h, gain=1.0, ss=3):
    """-> float32 linear-light layer [h,w]: thin AA core + tight halo + faint air glow."""
    core = np.zeros((h*ss, w*ss), np.uint8)
    for pts, width, inten in sorted(strokes, key=lambda s: s[2]):
        n = len(pts) - 1
        for k in range(8):                                        # taper towards the tip
            seg = pts[k*n//8 : (k+1)*n//8 + 1]
            if len(seg) < 2: continue
            th = max(1, int(round(width * ss * (1 - 0.08*k))))
            val = int(255 * min(1.0, inten * (1 - 0.05*k)))
            cv2.polylines(core, [np.round(seg*ss*16).astype(np.int32)], False, val, th, cv2.LINE_AA, shift=4)
    c = cv2.resize(core, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    out = 1.6*c + 0.9*cv2.GaussianBlur(c, (0,0), 2.2) + 0.7*cv2.GaussianBlur(c, (0,0), 11)
    return out * gain

def envelope(age):
    """Per-frame brightness of one strike: leader, return stroke, restrikes, decay (24 fps)."""
    e = [0.55, 1.0, 0.35, 0.85, 0.45, 0.22, 0.10]
    return e[age] if 0 <= age < len(e) else 0.0
