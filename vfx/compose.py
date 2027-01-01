"""Linear-light NumPy compositor for DEVI 70MM v6.

Reads half-float RGBA EXRs via OpenEXR.File(path).channels().
Enforces:
  - Rec.709 monochrome on Acts 1-3
  - Inverted building_alpha = 1.0 - sky_matte with INTER_LINEAR + clip [0, 1]
  - Exact photo copy where building_alpha == 1.0 and n >= 408
  - Dither ONLY where building_alpha < 1.0
  - 2px rim fringe cleanup
"""
import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np
import OpenEXR

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vfx" / "core"))
sys.path.insert(0, str(ROOT / "pipeline"))

import comp as C
import lightning as Lg
import matte
import timeline as T

PHOTO_PATH = ROOT / "4ec806eb-e90b-4500-baae-46ed0eba9b3f.png"
W, H = T.W, T.H


# --------------------------------------------------------------------------- #
# EXR reader (OpenEXR 3.4 File API)
# --------------------------------------------------------------------------- #
def read_exr_rgba(path):
    f = OpenEXR.File(str(path))
    ch = f.channels()
    if "RGBA" in ch:
        arr = np.asarray(ch["RGBA"].pixels, dtype=np.float32)
        if arr.shape[2] == 4:
            return arr
        out = np.ones((arr.shape[0], arr.shape[1], 4), dtype=np.float32)
        out[..., :arr.shape[2]] = arr
        return out
    # Fallback separate R/G/B/A channels
    r = np.asarray(ch["R"].pixels, dtype=np.float32)
    g = np.asarray(ch["G"].pixels, dtype=np.float32)
    b = np.asarray(ch["B"].pixels, dtype=np.float32)
    a = np.asarray(ch["A"].pixels, dtype=np.float32) if "A" in ch else np.ones_like(r)
    return np.stack([r, g, b, a], axis=-1)


def to_luma(rgb):
    return (0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]).astype(np.float32)


def cover_crop_safe(img, tw, th, roof_frac, interp=cv2.INTER_LANCZOS4):
    """Dynamic cover_crop matching pipeline/composite.py with lower_bleed=0.0 safety."""
    k = max(tw / img.shape[1], th / img.shape[0])
    nw, nh = max(tw, round(img.shape[1] * k)), max(th, round(img.shape[0] * k))
    resized = cv2.resize(img, (nw, nh), interpolation=interp)
    y_max = max(0, nh - th)
    y0 = int(np.clip(roof_frac * nh - 0.14 * th, 0, y_max))
    x0 = (nw - tw) // 2
    return resized[y0:y0 + th, x0:x0 + tw]


def load_theatre_plate(matte_cache=None):
    """Load cover-cropped BGR->RGB u8 photo and inverted building_alpha [0..1] float32."""
    photo_bgr = cv2.imread(str(PHOTO_PATH), cv2.IMREAD_COLOR)
    if photo_bgr is None:
        raise RuntimeError(f"Cannot read theatre photo: {PHOTO_PATH}")

    if matte_cache and Path(matte_cache).exists():
        sky_u8 = cv2.imread(str(matte_cache), cv2.IMREAD_GRAYSCALE)
    else:
        tmp = Path("/tmp/devi_matte_cache")
        sky_f = matte.make(PHOTO_PATH, tmp)
        sky_u8 = np.uint8(np.clip(sky_f * 255.0 + 0.5, 0, 255))

    sky_rows = np.where((sky_u8 < 128).mean(axis=1) > 0.04)[0]
    roof = float(sky_rows[0]) / sky_u8.shape[0] if len(sky_rows) else 0.18

    # Photo uses Lanczos4; matte uses INTER_LINEAR (Bug fix #2 & #3 — zero Lanczos negative lobes!)
    photo_crop_bgr = cover_crop_safe(photo_bgr, W, H, roof, interp=cv2.INTER_LANCZOS4)
    sky_crop_u8 = cover_crop_safe(sky_u8, W, H, roof, interp=cv2.INTER_LINEAR)

    # CRITICAL Bug fix #2: pipeline/matte.py outputs 1.0=sky, 0.0=building -> INVERT!
    building_alpha = np.clip(1.0 - sky_crop_u8.astype(np.float32) / 255.0, 0.0, 1.0)
    assert building_alpha[int(H * 0.8), W // 2] == 1.0, "building_alpha center-bottom != 1.0!"
    assert building_alpha[5, W // 2] == 0.0, f"building_alpha top-sky != 0.0 ({building_alpha[5, W // 2]})!"

    # 2px rim fringe cleanup: replace cool original-sky colour contamination strictly within 2px edge
    edge_ring = ((building_alpha > 0.0) & (building_alpha < 1.0))
    dil = cv2.dilate(edge_ring.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    pure_fg = (building_alpha == 1.0)
    rim = dil & (~pure_fg)
    photo_rgb_u8 = cv2.cvtColor(photo_crop_bgr, cv2.COLOR_BGR2RGB)
    photo_clean_u8 = photo_rgb_u8.copy()
    if np.any(rim):
        # Pull warm building color from immediate inner pixel for rim-only fringe suppression
        fg_u8 = pure_fg.astype(np.float32)
        num = cv2.GaussianBlur(photo_rgb_u8.astype(np.float32) * fg_u8[..., None], (0, 0), 1.6)
        den = cv2.GaussianBlur(fg_u8, (0, 0), 1.6)[..., None] + 1e-5
        repaired = np.clip(num / den, 0, 255).astype(np.uint8)
        photo_clean_u8[rim] = repaired[rim]

    return photo_rgb_u8, photo_clean_u8, building_alpha


def act_gain_for(n, cfg):
    a = T.shot(n)
    return float(cfg.get("act_gain", {}).get(a, 1.0))


def behind_text_bolt(n):
    """Acts 2-3 physical behind-text fractal branching bolts (strictly occluded by letters)."""
    bolt_img = np.zeros((H, W), dtype=np.float32)
    if 190 <= n <= 196:
        b = Lg.envelope(n - 192 + 1) * 0.75
        if b > 0:
            bolt_img += Lg.render(Lg.bolt((W * 0.36, 0), (W * 0.33, H * 0.85), 41, n, branches=6), W, H, gain=b)
    if 252 <= n <= 258:
        b = Lg.envelope(n - 252 + 1) * 0.90
        if b > 0:
            bolt_img += Lg.render(Lg.bolt((W * 0.24, H * 1.02), (W * 0.72, -H * 0.02), 52, n, branches=7), W, H, gain=b)
    if 288 <= n <= 323:
        # Persistent second bolt top-center-left -> bottom-right, brightness 0.8 with crackle
        pulse = 0.80 * (0.72 + 0.28 * np.sin((n - 288) * 0.9 + 0.4) ** 2)
        if n in (288, 289, 290, 291):
            pulse *= Lg.envelope(n - 288 + 1)
        bolt_img += Lg.render(Lg.bolt((W * 0.42, -H * 0.02), (W * 0.76, H * 1.02), 77, n, branches=7), W, H, gain=pulse)
    return bolt_img


def compose_act123(n, exr_dir, cfg, no_bolt=False):
    text_path = exr_dir / f"text_{n:04d}.exr"
    if text_path.exists():
        t_rgba = read_exr_rgba(text_path)
        if t_rgba.shape[1] != W or t_rgba.shape[0] != H:
            t_rgba = cv2.resize(t_rgba, (W, H), interpolation=cv2.INTER_CUBIC)
        t_lin = np.maximum(0.0, to_luma(t_rgba[..., :3]) * act_gain_for(n, cfg))
        t_alpha = np.clip(t_rgba[..., 3], 0.0, 1.0)
        # Apply shoulder in unpremultiplied space so edges stay clean, keeping midtones (0.23) linear
        safe_a = np.maximum(t_alpha, 1e-4)
        t_unp = np.where(t_alpha > 1e-4, t_lin / safe_a, 0.0)
        t_luma = C.shoulder(t_unp, knee=0.42) * t_alpha
    else:
        t_luma = np.zeros((H, W), dtype=np.float32)
        t_alpha = np.zeros((H, W), dtype=np.float32)

    # Ensure strictly premultiplied check & faint outer aura on locked DEVI (n=216..251)
    fg_premult = np.repeat(t_luma[..., None], 3, axis=2)
    aura = np.zeros((H, W), dtype=np.float32)
    if 216 <= n <= 251:
        aura = cv2.GaussianBlur(t_alpha, (0, 0), 5.0) * (1.0 - t_alpha) * 0.10

    # Smoke layer (half-res transparent EXR)
    smoke_path = exr_dir / f"smoke_{n:04d}.exr"
    if smoke_path.exists():
        s_rgba = read_exr_rgba(smoke_path)
        s_luma = cv2.resize(to_luma(s_rgba[..., :3]), (W, H), interpolation=cv2.INTER_LINEAR)
        # Smoke gain calibrated for rolling storm look
        s_gain = 1.65 if (92 <= n <= 101) else 1.25
        s_luma = s_luma * s_gain
    else:
        s_luma = np.zeros((H, W), dtype=np.float32)

    # Background back-to-front: black + sparks + smoke + bolt
    sp = C.sparks(n, W, H, count=26, seed=7) * (0.38 if n < 102 else 0.25)
    bolt = np.zeros((H, W), dtype=np.float32) if no_bolt else behind_text_bolt(n)
    bg_scalar = np.maximum(0.0, sp + s_luma + bolt + aura)
    bg_lin = np.repeat(C.shoulder(bg_scalar)[..., None], 3, axis=2)

    # Letters physically occlude bolt & smoke via premultiplied over()!
    out_lin = C.over(fg_premult, t_alpha, bg_lin)

    # Force pure pitch black where everything is zero
    out_lin = np.maximum(0.0, out_lin)
    out_u8 = C.to_u8(out_lin, n)
    # Enforce strict monochrome max channel diff <= 2
    g = out_u8[..., 0]
    return np.stack([g, g, g], axis=-1), t_alpha


def drift_clouds(sky_img, n):
    """Smooth rolling cloud drift over act 4 (~18 px pan, +6% scale over n=336..476)."""
    p = min(max((n - 336) / 140.0, 0.0), 1.0)
    sc = 1.0 + 0.06 * p
    dx = 18.0 * p
    dy = 5.0 * np.sin(p * np.pi)
    sh, sw = sky_img.shape[:2]
    cx, cy = sw * 0.5, sh * 0.5
    M = np.float32([[sc, 0, cx * (1 - sc) + dx], [0, sc, cy * (1 - sc) + dy]])
    return cv2.warpAffine(sky_img, M, (sw, sh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)


def spatial_masks(w):
    """Smooth horizontal cosine windows for L/C/R cloud isolation (zero bleed on single-side flashes)."""
    x = np.linspace(0.0, 1.0, w, dtype=np.float32)
    mL = np.ones_like(x)
    selL = (x > 0.28) & (x < 0.50)
    mL[selL] = 0.5 * (1.0 + np.cos(np.pi * (x[selL] - 0.28) / (0.50 - 0.28)))
    mL[x >= 0.50] = 0.0

    mC = np.zeros_like(x)
    selC = (x > 0.22) & (x < 0.78)
    mC[selC] = 0.5 * (1.0 + np.cos(np.pi * (x[selC] - 0.50) / 0.28))

    mR = np.ones_like(x)
    selR = (x > 0.50) & (x < 0.72)
    mR[selR] = 0.5 * (1.0 - np.cos(np.pi * (x[selR] - 0.50) / (0.72 - 0.50)))
    mR[x <= 0.50] = 0.0
    return mL[None, :, None], mC[None, :, None], mR[None, :, None]


_SPATIAL_MASKS_CACHE = {}


def _cloud_lull_attenuation(n):
    """Keep night sky cleaner between strikes (00:17.25-00:18.0 & 00:18.5-00:18.75) with smooth ramps."""
    # Quiet window 1: n=414..431 (17.25s..17.96s), smooth 3-frame fade edges
    def ramp(x, a, b, fade=3.0):
        if x <= a - fade or x >= b + fade:
            return 1.0
        if a <= x <= b:
            return 0.16
        t = (x - (a - fade)) / fade if x < a else ((b + fade) - x) / fade
        return 1.0 - 0.84 * (0.5 - 0.5 * np.cos(np.pi * t))
    return float(min(ramp(n, 415.0, 429.0, 3.0), ramp(n, 444.0, 450.0, 2.5)))


def build_theatre_sky(n, basis_L, basis_C, basis_R, cfg):
    cgamma = float(cfg.get("cloud_gamma", 1.55))
    bgain = float(cfg.get("act4_bolt_gain", 1.35))
    weights_map = cfg.get("act4_weights_lcr")
    if isinstance(weights_map, dict) and str(n) in weights_map:
        wL, wC, wR = [float(x) for x in weights_map[str(n)]]
    else:
        cg = float(cfg.get("cloud_gain", 0.56))
        wL, wC, wR = [cg * float(x) for x in T.flash(n)]

    # Drift and center-crop 2304x972 basis to 1920x810 BEFORE applying exact spatial zone masks
    def prep(b):
        if b.shape[1] != 2304 or b.shape[0] != 972:
            b = cv2.resize(b, (2304, 972), interpolation=cv2.INTER_CUBIC)
        bd = drift_clouds(b, n)
        bh, bw = bd.shape[:2]
        x0, y0 = (bw - W) // 2, (bh - H) // 2
        return bd[y0:y0 + H, x0:x0 + W]

    if W not in _SPATIAL_MASKS_CACHE:
        _SPATIAL_MASKS_CACHE[W] = spatial_masks(W)
    mL, mC, mR = _SPATIAL_MASKS_CACHE[W]

    if wL == 0.0 and wC == 0.0 and wR == 0.0:
        sky_crop = np.zeros((H, W, 3), dtype=np.float32)
    else:
        cL = prep(basis_L) if wL > 0.0 else 0.0
        cC = prep(basis_C) if wC > 0.0 else 0.0
        cR = prep(basis_R) if wR > 0.0 else 0.0
        num = (wL * mL * cL) + (wC * mC * cC) + (wR * mR * cR)
        act_m = (mL if wL > 0.0 else 0.0) + (mC if wC > 0.0 else 0.0) + (mR if wR > 0.0 else 0.0)
        cloud_raw = np.where(act_m > 1.0, num / np.maximum(act_m, 1e-4), num)
        clouds = np.power(np.clip(cloud_raw, 0.0, None), cgamma)
        # Cut cloud peak brightness by ~35% & apply soft filmic shoulder BEFORE bolts so peaks glow storm silver-grey
        lull = _cloud_lull_attenuation(n)
        clouds = clouds * (0.65 * lull)
        # Soft ceiling around ~0.52 linear (sRGB ~190) — moody storm silver-grey, zero harsh white blobs!
        sky_crop = 0.52 * C.shoulder(clouds / 0.52, knee=0.35)

    # Add crisp fractal sky lightning strikes AFTER softening clouds so bolts stay bright (max 250-255)!
    bolts = np.zeros((H, W), dtype=np.float32)
    for i, (fx0, fy0, fx1, fy1), br in T.active_strikes(n):
        bolts += Lg.render(Lg.bolt((fx0 * W, fy0 * H), (fx1 * W, fy1 * H), 100 + i, n, branches=7),
                           W, H, gain=br * bgain)
    sky_total = C.shoulder(np.maximum(0.0, sky_crop + bolts[..., None]))
    return sky_total


def compose_theatre(n, photo_raw_u8, photo_clean_u8, building_alpha, basis_L, basis_C, basis_R, cfg):
    z = T.zoom(n)
    sky = build_theatre_sky(n, basis_L, basis_C, basis_R, cfg)
    photo_lin = C.to_lin(photo_clean_u8.astype(np.float32) / 255.0)

    # Parallax: sky zooms 1 + 0.6*(z-1), photo + building_alpha zoom z together
    z_sky = 1.0 + 0.6 * (z - 1.0)
    sky_z = C.zoom_about(sky, z_sky, W * 0.5, H * 0.5, interp=cv2.INTER_LANCZOS4, clip=(0.0, None))
    photo_z = C.zoom_about(photo_lin, z, W * 0.5, H * 0.5, interp=cv2.INTER_LANCZOS4, clip=(0.0, 1.0))
    # Bug fix #3: INTER_LINEAR + clip [0, 1] on building_alpha (ZERO Lanczos ringing halos!)
    alpha_z = C.zoom_about(building_alpha, z, W * 0.5, H * 0.5, interp=cv2.INTER_LINEAR, clip=(0.0, 1.0))

    # Stepped entry zoom blur on n=336..348 (12 zoom samples back over 1.5 frames)
    if 336 <= n <= 348:
        K = 12
        shutter = 1.5
        acc = np.zeros((H, W, 3), dtype=np.float32)
        for k in range(K):
            t_sub = max(336.0, float(n) - shutter * k / (K - 1))
            ps = min(max((t_sub - 336.0) / 72.0, 0.0), 1.0)
            zs = 1.0 + 1.15 * (1.0 - ps) ** 3
            zs_sky = 1.0 + 0.6 * (zs - 1.0)
            sk = C.zoom_about(sky, zs_sky, W * 0.5, H * 0.5, interp=cv2.INTER_LINEAR, clip=(0.0, None))
            ph = C.zoom_about(photo_lin, zs, W * 0.5, H * 0.5, interp=cv2.INTER_LINEAR, clip=(0.0, 1.0))
            al = C.zoom_about(building_alpha, zs, W * 0.5, H * 0.5, interp=cv2.INTER_LINEAR, clip=(0.0, 1.0))
            acc += ph * al[..., None] + sk * (1.0 - al[..., None])
        comp_lin = acc / float(K)
    else:
        comp_lin = photo_z * alpha_z[..., None] + sky_z * (1.0 - alpha_z[..., None])

    # Dither ONLY where building_alpha < 1 (preserve exact building tone!)
    dithered_u8 = C.to_u8(comp_lin, n)
    plain_u8 = np.clip(C.to_srgb(comp_lin) * 255.0 + 0.5, 0, 255).astype(np.uint8)
    out_u8 = np.where((alpha_z < 1.0)[..., None], dithered_u8, plain_u8)

    # HARD BUILDING LOCK: n >= 408 and alpha == 1 -> copy cover-cropped photo bytes EXACTLY!
    if n >= 408:
        exact_mask = (building_alpha == 1.0)
        out_u8[exact_mask] = photo_raw_u8[exact_mask]
    return out_u8


def apply_watermark(frame_rgb_u8, wm_exr_dir, n):
    """Apply extruded beveled `mr_vikky__07` watermark loop + soft shadow (offset 5,6, sigma 4, op 0.55)."""
    wm_path = wm_exr_dir / f"wm_{n % 96:02d}.exr"
    if not wm_path.exists():
        return frame_rgb_u8
    wm_rgba = read_exr_rgba(wm_path)
    wm_w = int(round(W * 0.18))
    wm_h = int(round(wm_w * wm_rgba.shape[0] / wm_rgba.shape[1]))
    wm_r = cv2.resize(wm_rgba, (wm_w, wm_h), interpolation=cv2.INTER_AREA)
    wm_luma = np.clip(to_luma(wm_r[..., :3]), 0.0, 1.0)
    wm_a = np.clip(wm_r[..., 3], 0.0, 1.0)
    wm_srgb = np.repeat(C.to_srgb(wm_luma)[..., None], 3, axis=2) * 255.0

    x = W - wm_w - int(round(W * 0.05))
    y = H - wm_h - int(round(H * 0.06))

    out = frame_rgb_u8.astype(np.float32)
    # Soft drop shadow inside ROI only (keeps rest of frame bit-identical!)
    sh_sigma = 7.0 if n >= 336 else 4.0
    sh_op = 0.78 if n >= 336 else 0.55
    pad = 32 if n >= 336 else 24
    rx0, ry0 = max(0, x - pad), max(0, y - pad)
    rx1, ry1 = min(W, x + wm_w + pad), min(H, y + wm_h + pad)
    sh_buf = np.zeros((ry1 - ry0, rx1 - rx0), dtype=np.float32)
    sh_buf[y - ry0:y - ry0 + wm_h, x - rx0:x - rx0 + wm_w] = wm_a
    sh_blur = cv2.GaussianBlur(sh_buf, (0, 0), sh_sigma)
    M = np.float32([[1, 0, 5], [0, 1, 6]])
    sh_off = cv2.warpAffine(sh_blur, M, (rx1 - rx0, ry1 - ry0), borderValue=0.0)
    out[ry0:ry1, rx0:rx1] *= (1.0 - sh_op * sh_off[..., None])

    roi = out[y:y + wm_h, x:x + wm_w]
    out[y:y + wm_h, x:x + wm_w] = roi * (1.0 - wm_a[..., None]) + wm_srgb * wm_a[..., None]
    return np.clip(out + 0.5, 0, 255).astype(np.uint8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exr-dir", required=True)
    ap.add_argument("--plates-dir", default="")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--frames", default="")
    ap.add_argument("--config", default=str(ROOT / "vfx" / "config.json"))
    ap.add_argument("--no-bolt", action="store_true")
    ap.add_argument("--no-watermark", action="store_true")
    ap.add_argument("--matte-cache", default="")
    args = ap.parse_args()

    cfg = json.loads(Path(args.config).read_text())
    exr_dir = Path(args.exr_dir)
    plates_dir = Path(args.plates_dir) if args.plates_dir else exr_dir
    out_dir = Path(args.out_dir)
    (out_dir / "clean").mkdir(parents=True, exist_ok=True)
    (out_dir / "marked").mkdir(parents=True, exist_ok=True)

    frames = []
    if args.frames:
        for part in args.frames.split(","):
            part = part.strip()
            if "-" in part:
                a, b = part.split("-", 1)
                frames.extend(range(int(a), int(b) + 1))
            elif part:
                frames.append(int(part))
    else:
        frames = list(range(T.N))

    need_theatre = any(n >= 336 for n in frames)
    if need_theatre:
        photo_raw, photo_clean, building_alpha = load_theatre_plate(args.matte_cache)
        bL = read_exr_rgba(plates_dir / "cloud_L.exr")[..., :3]
        bC = read_exr_rgba(plates_dir / "cloud_C.exr")[..., :3]
        bR = read_exr_rgba(plates_dir / "cloud_R.exr")[..., :3]
        # Convert cloud basis to crisp cool-grey monochrome with slight storm steel tint
        def norm_cloud(c):
            lum = to_luma(c)
            return np.stack([lum * 0.96, lum * 0.98, lum * 1.04], axis=-1)
        bL, bC, bR = norm_cloud(bL), norm_cloud(bC), norm_cloud(bR)

    wm_dir = plates_dir if (plates_dir / "wm_00.exr").exists() else exr_dir

    for n in frames:
        if n < 336:
            clean_rgb, _ = compose_act123(n, exr_dir, cfg, no_bolt=args.no_bolt)
        else:
            clean_rgb = compose_theatre(n, photo_raw, photo_clean, building_alpha, bL, bC, bR, cfg)
        cv2.imwrite(str(out_dir / "clean" / f"{n:04d}.png"), cv2.cvtColor(clean_rgb, cv2.COLOR_RGB2BGR),
                    [cv2.IMWRITE_PNG_COMPRESSION, 1])
        if not args.no_watermark:
            marked_rgb = apply_watermark(clean_rgb, wm_dir, n)
            cv2.imwrite(str(out_dir / "marked" / f"{n:04d}.png"), cv2.cvtColor(marked_rgb, cv2.COLOR_RGB2BGR),
                        [cv2.IMWRITE_PNG_COMPRESSION, 1])
        print(f"[compose] n={n:03d} ok", flush=True)


if __name__ == "__main__":
    main()
