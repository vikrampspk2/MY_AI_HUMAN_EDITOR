"""All compositing is NumPy in linear light. Blender never composites."""
import numpy as np, cv2

def to_lin(s):  return np.where(s <= 0.04045, s/12.92, ((s+0.055)/1.055)**2.4).astype(np.float32)
def to_srgb(l):
    l = np.clip(l, 0, 1)
    return np.where(l <= 0.0031308, l*12.92, 1.055*np.power(l, 1/2.4) - 0.055).astype(np.float32)

def shoulder(l, knee=0.8):
    return np.where(l < knee, l, knee + (1-knee)*(1 - np.exp(-(l-knee)/(1-knee))))

def over(fg_premult, alpha, bg):                 # behind-text bolt: bg = bolt, fg = letters
    return fg_premult + bg*(1 - alpha[..., None])

def to_u8(lin, n):                               # deterministic triangular dither, mono-safe
    s = to_srgb(lin)
    rng = np.random.default_rng(n)
    d = (rng.random(s.shape[:2]) - rng.random(s.shape[:2]))[..., None]
    return np.clip(s*255 + d*0.9 + 0.5*(s > 1/510), 0, 255).astype(np.uint8)

def zoom_about(img, z, cx, cy, interp=cv2.INTER_LANCZOS4, clip=None):
    M = np.float32([[z, 0, cx*(1-z)], [0, z, cy*(1-z)]])
    out = cv2.warpAffine(img, M, (img.shape[1], img.shape[0]), flags=interp,
                         borderMode=cv2.BORDER_REFLECT_101)
    if clip is not None:
        lo, hi = clip
        out = np.clip(out, lo, hi) if hi is not None else np.maximum(out, lo)
    return out

def sparks(n, w, h, count=26, seed=7):
    """1-2 px faint ash streaks at 72-90 degrees; stateless, so any shard gets the same frame."""
    rng = np.random.default_rng(seed)
    x0, y0 = rng.random(count)*w, rng.random(count)*h
    ang = np.radians(rng.uniform(72, 90, count)); spd = rng.uniform(5, 14, count)
    ln, br = rng.uniform(5, 18, count), rng.uniform(0.15, 0.55, count)
    img = np.zeros((h, w), np.uint8)
    for i in range(count):
        dx, dy = np.cos(ang[i]), -np.sin(ang[i])
        x = (x0[i] + dx*spd[i]*n) % w; y = (y0[i] + dy*spd[i]*n) % h
        cv2.line(img, (int(x), int(y)), (int(x+dx*ln[i]), int(y+dy*ln[i])),
                 int(255*br[i]), 1 + (i % 5 == 0), cv2.LINE_AA)
    return img.astype(np.float32)/255
