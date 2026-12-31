"""Top-connected roofline sky matte: colour seeds -> GrabCut -> edge-preserving feather."""
import sys
from pathlib import Path
import cv2
import numpy as np


def top_connected(mask):
    _, lab = cv2.connectedComponents(mask.astype(np.uint8), connectivity=8)
    ids = np.unique(lab[0])
    return np.isin(lab, ids[ids != 0])


def candidate(img):
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    strip = lab[:max(4, img.shape[0] // 40)].reshape(-1, 3)
    ref = np.median(strip, axis=0)
    dist = np.sqrt((((lab - ref) * (0.6, 1.0, 1.0)) ** 2).sum(axis=2))
    tol = float(np.clip(np.percentile(dist[:strip.shape[0] // img.shape[1]], 90) * 1.8, 12, 30))
    bright = (hsv[..., 2] > 170) & (hsv[..., 1] < 70) & (dist < tol * 2)
    mask = (dist < tol) | bright
    mask[int(img.shape[0] * 0.86):] = False
    return top_connected(mask)


def segment(img):
    h, w = img.shape[:2]
    scale = min(1.0, 1100 / w)
    small = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    sh = small.shape[0]
    cand = candidate(small)
    gc = np.where(cand, cv2.GC_PR_FGD, cv2.GC_PR_BGD).astype(np.uint8)  # "FGD" = sky here
    core = cv2.erode(cand.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    gc[core & (np.arange(sh)[:, None] < sh * 0.25)] = cv2.GC_FGD
    gc[int(sh * 0.86):] = cv2.GC_BGD
    result = cand
    if (gc == cv2.GC_FGD).sum() > 100:
        cv2.setRNGSeed(7)
        bg, fg = np.zeros((1, 65)), np.zeros((1, 65))
        cv2.grabCut(small, gc, None, bg, fg, 5, cv2.GC_INIT_WITH_MASK)
        cut = top_connected((gc == cv2.GC_FGD) | (gc == cv2.GC_PR_FGD))
        if 0.02 < cut.mean() < 0.75 and cut.sum() > 0.5 * cand.sum():
            result = cut
    alpha = cv2.resize(result.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
    if hasattr(cv2, "ximgproc"):
        guide = img.astype(np.float32) / 255
        alpha = cv2.ximgproc.guidedFilter(guide, alpha.astype(np.float32), max(3, w // 500), 1e-4)
    else:
        alpha = cv2.bilateralFilter(alpha.astype(np.float32), 7, 0.2, 5)
    return np.clip((alpha - 0.5) * 1.6 + 0.5, 0, 1)


def make(photo, build):
    img = cv2.imread(str(photo), cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError(f"cannot read {photo}")
    alpha = segment(img)
    frac = float(alpha.mean())
    if not 0.02 < frac < 0.75:
        print(f"::warning::sky matte covers {frac:.0%} of the photo; inspect qa_sky_mask.jpg")
    build = Path(build)
    build.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(build / "sky_matte.png"), (alpha * 255).astype(np.uint8))
    tint = img * (1 - alpha[..., None] * 0.6) + np.array((255, 0, 255)) * (alpha[..., None] * 0.6)
    cv2.imwrite(str(build / "qa_sky_mask.jpg"), tint.astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 90])
    print(f"[matte] sky covers {frac:.1%}")
    return alpha


if __name__ == "__main__":
    make(*sys.argv[1:3])
