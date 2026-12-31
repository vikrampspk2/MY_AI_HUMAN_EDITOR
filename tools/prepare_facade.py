"""Sky alpha mask for the real theatre photo. Uniform scaling only; pixels are never stretched."""
import argparse
import hashlib
from pathlib import Path

import cv2
import numpy as np

from common import PHOTO, PHOTO_BLOB, write_json


def git_blob(path):
    data = Path(path).read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def sky_mask(img):
    s = min(1.0, 900 / img.shape[1])
    small = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    sh = small.shape[0]
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    texture = cv2.GaussianBlur(np.abs(cv2.Laplacian(gray, cv2.CV_32F)), (0, 0), 2)
    hue, sat, val = cv2.split(hsv)
    colour = ((hue >= 85) & (hue <= 135) & (sat > 25)) | ((sat < 70) & (val > 150)) | ((val < 90) & (sat < 120))
    rows = np.arange(sh)[:, None]
    candidate = (colour & (texture < 6) & (rows < sh * 0.6)).astype(np.uint8)
    _, labels = cv2.connectedComponents(candidate)
    top = [v for v in np.unique(labels[:3]) if v != 0]
    sky = np.isin(labels, top)
    fraction = float(sky.mean())
    if not 0.02 <= fraction <= 0.55:
        return np.zeros(img.shape[:2], np.float32), 0.0
    mask = np.where(sky, cv2.GC_PR_BGD, cv2.GC_PR_FGD).astype(np.uint8)
    mask[cv2.erode(sky.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0] = cv2.GC_BGD
    mask[int(sh * 0.68):] = cv2.GC_FGD
    cv2.grabCut(small, mask, None, np.zeros((1, 65)), np.zeros((1, 65)), 4, cv2.GC_INIT_WITH_MASK)
    refined = ((mask == cv2.GC_BGD) | (mask == cv2.GC_PR_BGD)) & (rows < sh * 0.65)
    if refined.mean() <= fraction * 1.35 + 0.02:
        sky = refined
    full = cv2.resize(sky.astype(np.float32), (img.shape[1], img.shape[0]))
    return cv2.GaussianBlur(full, (0, 0), 1.5), float(sky.mean())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=Path)
    out = ap.parse_args().out
    out.mkdir(parents=True, exist_ok=True)
    if git_blob(PHOTO) != PHOTO_BLOB:
        raise SystemExit("Theatre photo differs from the locked original")
    img = cv2.imread(PHOTO, cv2.IMREAD_COLOR)
    scale = min(max(1.0, 1944 / img.shape[0]), 4096 / img.shape[1])
    if scale != 1.0:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_LANCZOS4)
    h, w = img.shape[:2]
    sky, fraction = sky_mask(img)
    alpha = 1.0 - sky
    x = np.arange(w, dtype=np.float32)
    y = np.arange(h, dtype=np.float32)
    alpha *= np.clip(np.minimum(x, w - 1 - x) / (0.05 * w), 0, 1)[None, :]
    alpha *= np.clip((h - 1 - y) / (0.04 * h), 0, 1)[:, None]
    cv2.imwrite(str(out / "facade_rgba.png"), np.dstack([img, (alpha * 255).astype(np.uint8)]))
    write_json(out / "facade_info.json", {"aspect": w / h, "width": w, "height": h, "sky_fraction": round(fraction, 4)})
    print(f"FACADE {w}x{h} sky_fraction={fraction:.3f}")


if __name__ == "__main__":
    main()
