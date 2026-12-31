"""Precision top-border connected LAB+HSV + GrabCut roofline sky matte.

Built to cleanly isolate dark stormy skies (including bright clouds and any
pre-existing lightning bolt glow in the sky) while keeping the warm theatre
facade, side silhouettes, and rooftop DEVI 70mm LED sign 100% untouched.
"""
import sys
from pathlib import Path
import cv2
import numpy as np


def _top_connected(mask):
    _, lab = cv2.connectedComponents(mask.astype(np.uint8), connectivity=8)
    ids = np.unique(lab[0])
    return np.isin(lab, ids[ids != 0])


def _is_warm_structure(img_bgr, hsv, lab):
    """Detect definite warm red/gold/cream facade and deep red roof pixels.
    Excludes cool blue/violet lightning glow (where B >= R and LAB b* <= 0)."""
    b = img_bgr[..., 0].astype(np.float32)
    r = img_bgr[..., 2].astype(np.float32)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    a_ch = lab[..., 1].astype(np.float32) - 128.0
    b_ch = lab[..., 2].astype(np.float32) - 128.0
    warm_rb = (r - b > 14) & (v > 18)
    red_roof = ((h >= 162) | (h <= 26)) & (s > 55) & (v > 16) & (r > b + 10)
    warm_lab = ((a_ch > 10.0) & (r > b + 10)) | (b_ch > 10.0)
    return warm_rb | red_roof | warm_lab


def _candidate_sky(img_bgr):
    """Top-border connected sky mask capturing dark storm clouds AND pale-blue/violet lightning glow."""
    h, _ = img_bgr.shape[:2]
    lab = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    strip_h = max(4, h // 45)
    strip = lab[:strip_h].reshape(-1, 3)
    ref = np.median(strip, axis=0)
    chroma_dist = np.sqrt((lab[..., 1] - ref[1]) ** 2 + (lab[..., 2] - ref[2]) ** 2)
    full_dist = np.sqrt(((lab - ref) * (0.30, 1.0, 1.0)) ** 2).sum(axis=2)

    b = img_bgr[..., 0].astype(np.float32)
    g = img_bgr[..., 1].astype(np.float32)
    r = img_bgr[..., 2].astype(np.float32)
    b_ch = lab[..., 2] - 128.0

    # Storm sky pixels are cool blue-grey; lightning cores & glows are bright white/violet-blue
    cool_storm = (b >= r - 8) & (b >= g - 8) & (chroma_dist < 48.0)
    lightning_glow = (b_ch <= 6.0) & (b >= r - 10) & (hsv[..., 2] > 55)
    warm_fg = _is_warm_structure(img_bgr, hsv, lab)

    raw = ((full_dist < 48.0) | cool_storm | lightning_glow) & (~warm_fg)
    # Exclude very dark neutral silhouettes of distant buildings/trees along lower horizon
    dark_neutral_horizon = (hsv[..., 2] < 24) & (np.abs(b - r) < 12)
    raw[int(h * 0.43):][dark_neutral_horizon[int(h * 0.43):]] = False
    # Hard definite-foreground floor: lower half stays strictly building/plaza
    raw[int(h * 0.54):] = False
    return _top_connected(raw)


def _find_rooftop_sign_box(img_bgr):
    """Tightly locate a rectangular cool-colored rooftop LED sign box above the red roof."""
    h, w = img_bgr.shape[:2]
    x0, x1 = int(w * 0.36), int(w * 0.64)
    y0, y1 = 0, int(h * 0.20)
    roi = img_bgr[y0:y1, x0:x1]
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)

    # Locate the dense bright white LED text band of the sign (e.g. DEVI 70mm)
    white_text = gray > 205
    gx = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
    stroke_rows = ((gx > 150) | white_text).sum(axis=1)
    rows = np.where(stroke_rows > max(18, (x1 - x0) * 0.055))[0]
    if len(rows) < 6:
        return None
    ly0, ly1 = int(rows.min()), int(rows.max())
    # Use horizontal morphological closing so wide letter spaces ("DEVI 70mm") stay one single box
    band_u8 = (((gx[ly0:ly1 + 1] > 150) | white_text[ly0:ly1 + 1]).astype(np.uint8)) * 255
    closed = cv2.morphologyEx(band_u8, cv2.MORPH_CLOSE, np.ones((3, max(15, int(w * 0.03))), np.uint8))
    num_l, lab, stats, _ = cv2.connectedComponentsWithStats(closed, connectivity=8)
    if num_l <= 1:
        return None
    best = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    lx0 = int(stats[best, cv2.CC_STAT_LEFT])
    lx1 = lx0 + int(stats[best, cv2.CC_STAT_WIDTH])
    if (lx1 - lx0) < (x1 - x0) * 0.25:
        return None

    # Hug the text box tightly with minimal LED panel bezel margin
    pad_x = max(5, int(w * 0.008))
    pad_top = max(3, int(h * 0.010))
    pad_bot = max(4, int(h * 0.018))
    sx0 = max(0, x0 + lx0 - pad_x)
    sx1 = min(w, x0 + lx1 + pad_x)
    sy0 = max(0, y0 + ly0 - pad_top)
    sy1 = min(h, y0 + ly1 + pad_bot)

    # Verify warm roof structure sits immediately below the sign box
    hsv = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2HSV)
    lab_img = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    warm = _is_warm_structure(img_bgr, hsv, lab_img)
    if warm[sy1:min(h, sy1 + int(h * 0.12)), sx0:sx1].mean() < 0.25:
        return None
    bw, bh = sx1 - sx0, sy1 - sy0
    if bw < w * 0.08 or bw > w * 0.22 or bh < h * 0.04 or bh > h * 0.14:
        return None
    return (sx0, sx1, sy0, sy1)


def segment(img_bgr):
    """Generate clean [0..1] float32 sky matte (1.0 = sky, 0.0 = foreground building)."""
    h, w = img_bgr.shape[:2]
    scale = min(1.0, 1100.0 / w)
    small = cv2.resize(img_bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    sh, sw = small.shape[:2]

    cand = _candidate_sky(small)
    sign_box = _find_rooftop_sign_box(small)
    sign_mask = np.zeros((sh, sw), dtype=bool)
    if sign_box is not None:
        sx0, sx1, sy0, sy1 = sign_box
        sign_mask[sy0:sy1, sx0:sx1] = True
        cand[sign_mask] = False

    # GrabCut refinement: FGD = sky, BGD = building
    hsv_s = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    lab_s = cv2.cvtColor(small, cv2.COLOR_BGR2LAB).astype(np.float32)
    warm_s = _is_warm_structure(small, hsv_s, lab_s)

    gc = np.where(cand, cv2.GC_PR_FGD, cv2.GC_PR_BGD).astype(np.uint8)
    top_strip_h = max(6, int(sh * 0.035))
    eroded = cv2.erode(cand.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    gc[:top_strip_h][eroded[:top_strip_h]] = cv2.GC_FGD

    # Definite foreground: lower 46% + all warm facade/roof + protected rooftop sign
    gc[int(sh * 0.54):] = cv2.GC_BGD
    gc[warm_s] = cv2.GC_BGD
    gc[sign_mask] = cv2.GC_BGD
    # Protect dark neutral neighboring buildings below y=43%
    dark_horizon = (hsv_s[..., 2] < 24) & (np.abs(small[..., 0].astype(np.float32) - small[..., 2].astype(np.float32)) < 12)
    gc[int(sh * 0.43):][dark_horizon[int(sh * 0.43):]] = cv2.GC_BGD

    result = cand
    if (gc == cv2.GC_FGD).sum() > 80 and (gc == cv2.GC_BGD).sum() > 500:
        cv2.setRNGSeed(7)
        bg_model = np.zeros((1, 65), np.float64)
        fg_model = np.zeros((1, 65), np.float64)
        cv2.grabCut(small, gc, None, bg_model, fg_model, 5, cv2.GC_INIT_WITH_MASK)
        cut = (gc == cv2.GC_FGD) | (gc == cv2.GC_PR_FGD)
        # Union back any pale-white lightning bolt glow surrounded by sky above the roofline
        b_ch = lab_s[..., 2] - 128.0
        b_f = small[..., 0].astype(np.float32)
        r_f = small[..., 2].astype(np.float32)
        bolt_core = (b_ch <= 6.0) & (b_f >= r_f - 10.0) & (hsv_s[..., 2] > 60) & (~warm_s) & (~sign_mask)
        bolt_core[int(sh * 0.43):] = False
        cut = cut | bolt_core
        cut[warm_s] = False
        cut[sign_mask] = False
        cut[int(sh * 0.54):] = False
        cut[int(sh * 0.43):][dark_horizon[int(sh * 0.43):]] = False
        cut = _top_connected(cut)
        if 0.05 < cut.mean() < 0.55 and cut.sum() > 0.5 * cand.sum():
            result = cut

    # Fill any tiny isolated non-building holes inside the sky (e.g. bright bolt tips)
    fg = (~result).astype(np.uint8)
    _, lab, stats, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
    bottom_ids = np.unique(lab[sh - 1])
    keep_fg = np.isin(lab, bottom_ids[bottom_ids != 0])
    for i in range(1, len(stats)):
        if stats[i, cv2.CC_STAT_AREA] > sh * sw * 0.008:
            keep_fg |= (lab == i)
    result = (~keep_fg) & (~warm_s) & (~sign_mask)
    result = _top_connected(result)

    # Clean 1-2px burrs along the roofline
    result_u8 = cv2.morphologyEx(result.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    result_u8 = cv2.morphologyEx(result_u8, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    result_u8[sign_mask] = 0
    result_u8[warm_s] = 0
    result_u8[int(sh * 0.54):] = 0
    result = _top_connected(result_u8 > 0)

    # Upscale matte to full resolution + edge-preserving feather (zero halo/bleed)
    alpha = cv2.resize(result.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
    alpha_soft = cv2.bilateralFilter(alpha.astype(np.float32), 7, 0.22, 4.0)
    alpha_soft = cv2.GaussianBlur(alpha_soft, (0, 0), 0.9)
    alpha_final = np.clip((alpha_soft - 0.50) * 2.2 + 0.5, 0.0, 1.0)
    # Hard safety guarantee: ZERO bleed anywhere in lower building
    alpha_final[int(h * 0.54):] = 0.0
    return alpha_final.astype(np.float32)


def make(photo, build):
    img = cv2.imread(str(photo), cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError(f"cannot read theatre photo: {photo}")
    alpha = segment(img)
    frac = float(alpha.mean())
    lower_bleed = float(alpha[int(img.shape[0] * 0.54):].max())
    if not 0.05 < frac < 0.55:
        print(f"::warning::sky matte covers {frac:.1%} of the photo; inspect qa_sky_mask.jpg")
    if lower_bleed > 0.0:
        raise RuntimeError(f"sky matte bled into lower building: max={lower_bleed}")
    build = Path(build)
    build.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(build / "sky_matte.png"), np.uint8(np.clip(alpha * 255.0 + 0.5, 0, 255)))
    tint = img.astype(np.float32) * (1.0 - alpha[..., None] * 0.55) + np.array([255.0, 0.0, 255.0]) * (alpha[..., None] * 0.55)
    cv2.imwrite(str(build / "qa_sky_mask.jpg"), np.uint8(np.clip(tint, 0, 255)), [cv2.IMWRITE_JPEG_QUALITY, 92])
    print(f"[matte] sky covers {frac:.1%}, lower_building_bleed={lower_bleed:.4f}")
    return alpha


if __name__ == "__main__":
    make(*sys.argv[1:3])
