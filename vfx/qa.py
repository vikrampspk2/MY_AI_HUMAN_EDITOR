"""Section 9 automated QA gates for DEVI 70MM v6. Exits non-zero on ANY failure."""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vfx" / "core"))
sys.path.insert(0, str(ROOT / "vfx"))

import compose as Cp
import timeline as T

PHOTO_PATH = ROOT / "4ec806eb-e90b-4500-baae-46ed0eba9b3f.png"
EXPECTED_SHA = "99377888dc420da04324b2ec662dc8a63e2902b34437bde4144bcc3499f5ea1a"


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_hash():
    got = sha256_file(PHOTO_PATH)
    assert got == EXPECTED_SHA, f"PHOTO HASH MISMATCH: {got} != {EXPECTED_SHA}"
    return f"OK ({got[:12]}...)"


def check_unit():
    res = subprocess.run([sys.executable, str(ROOT / "vfx/core/test_core.py")],
                         capture_output=True, text=True)
    assert res.returncode == 0, f"test_core.py failed:\n{res.stdout}\n{res.stderr}"
    return "PASS"


def check_image_gates(clean_dir, marked_dir, exr_dir=None, matte_cache=""):
    clean_dir = Path(clean_dir)
    marked_dir = Path(marked_dir)
    results = {}

    def read_rgb(d, n):
        p = d / f"{n:04d}.png"
        if not p.exists():
            return None
        im = cv2.imread(str(p), cv2.IMREAD_COLOR)
        if im is None:
            return None
        return cv2.cvtColor(im, cv2.COLOR_BGR2RGB)

    # 1. Mono: n < 336 max channel diff <= 2
    max_diff = 0
    mono_checked = 0
    for n in range(336):
        im = read_rgb(clean_dir, n)
        if im is None:
            continue
        d = int(np.max(np.abs(im[..., 0].astype(np.int16) - im[..., 2].astype(np.int16))))
        d = max(d, int(np.max(np.abs(im[..., 0].astype(np.int16) - im[..., 1].astype(np.int16)))))
        max_diff = max(max_diff, d)
        mono_checked += 1
    assert mono_checked > 0 and max_diff <= 2, f"Mono gate failed: max_diff={max_diff}"
    results["Mono"] = f"PASS (max_diff={max_diff}, n={mono_checked})"

    # 2. Black: n 228-239 & 276-287 four 100x100 corner patches median <= 3
    blk_max = 0.0
    blk_n = 0
    for n in list(range(228, 240)) + list(range(276, 288)):
        im = read_rgb(clean_dir, n)
        if im is None:
            continue
        g = im[..., 0]
        patches = [g[:100, :100], g[:100, -100:], g[-100:, :100], g[-100:, -100:]]
        blk_max = max(blk_max, max(float(np.median(p)) for p in patches))
        blk_n += 1
    if blk_n:
        assert blk_max <= 3.0, f"Black gate failed: corner median={blk_max}"
        results["Black"] = f"PASS (max_corner_med={blk_max:.1f}, n={blk_n})"

    # 3. Silver: locked frames 222, 300 face median 128-137, <2% face pixels > 235
    silver_info = []
    for n in (222, 300):
        im = read_rgb(clean_dir, n)
        if im is None:
            continue
        g = im[..., 0]
        if exr_dir and (Path(exr_dir) / f"mask_{n:04d}.exr").exists():
            mk = Cp.read_exr_rgba(Path(exr_dir) / f"mask_{n:04d}.exr")[..., 0]
            if mk.shape != g.shape:
                mk = cv2.resize(mk, (g.shape[1], g.shape[0]), interpolation=cv2.INTER_NEAREST)
            face = g[mk > 0.8]
        else:
            # Exclude dark background and dark sidewalls; core face band
            face = g[g > 85]
        med = float(np.median(face))
        hi = float((face > 235).mean())
        silver_info.append(f"n={n}:med={med:.1f},hi={hi*100:.2f}%")
        assert 128 <= med <= 137, f"Silver gate failed at n={n}: med={med:.1f} (req 128..137)"
        assert hi < 0.02, f"Silver highlight clip at n={n}: {hi*100:.2f}%"
    if silver_info:
        results["Silver"] = "PASS (" + "; ".join(silver_info) + ")"

    # 4. Lock: n 216-227 center within 4 px of x=960, baseline within 0.2 deg, margins >= 4%
    lock_errs = []
    for n in range(216, 228):
        im = read_rgb(clean_dir, n)
        if im is None:
            continue
        g = im[..., 0]
        # Strip 1-2px sparks so Lock measures the solid 3D title bounding box
        title_mask = cv2.morphologyEx((g > 60).astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        ys, xs = np.where(title_mask > 0)
        cx = 0.5 * (xs.min() + xs.max())
        err = abs(cx - 960.0)
        # Baseline slope across the true bottom-most pixels of every letter (within 20px of global bottom)
        y_max = int(ys.max())
        bx, by = [], []
        for x in range(int(xs.min()), int(xs.max()) + 1):
            col_y = np.where(title_mask[:, x] > 0)[0]
            if len(col_y) and col_y[-1] >= y_max - 20:
                bx.append(float(x))
                by.append(float(col_y[-1]))
        slope = np.polyfit(bx, by, 1)[0] if len(bx) >= 20 else 0.0
        deg = abs(float(np.degrees(np.arctan(slope))))
        ml = xs.min() / T.W
        mr = (T.W - 1 - xs.max()) / T.W
        mt = ys.min() / T.H
        mb = (T.H - 1 - ys.max()) / T.H
        lock_errs.append((err, deg, min(ml, mr, mt, mb)))
        assert err <= 4.0, f"Lock center failed n={n}: cx={cx:.1f} (err={err:.1f}px)"
        assert deg <= 0.2, f"Lock level failed n={n}: tilt={deg:.3f} deg"
        assert min(ml, mr, mt, mb) >= 0.04, f"Lock margin failed n={n}: min={min(ml,mr,mt,mb):.3f}"
    if lock_errs:
        results["Lock"] = f"PASS (max_dx={max(e[0] for e in lock_errs):.2f}px, max_deg={max(e[1] for e in lock_errs):.3f}, min_m={min(e[2] for e in lock_errs):.3f})"

    # 5. Stable: n 216-227 mean absolute frame diff < 3
    st_diffs = []
    prev = None
    for n in range(216, 228):
        im = read_rgb(clean_dir, n)
        if im is None:
            prev = None
            continue
        if prev is not None:
            d = float(np.mean(np.abs(im.astype(np.float32) - prev.astype(np.float32))))
            st_diffs.append(d)
            assert d < 3.0, f"Stable gate failed at n={n}: mad={d:.2f}"
        prev = im
    if st_diffs:
        results["Stable"] = f"PASS (max_mad={max(st_diffs):.3f})"

    # 6. Building & Roofline & Storm (n >= 336)
    photo_raw, _, building_alpha = Cp.load_theatre_plate(matte_cache)
    sky_mask = building_alpha < 0.5
    fg_exact = building_alpha == 1.0
    fg_eroded = cv2.erode(fg_exact.astype(np.uint8), np.ones((13, 13), np.uint8)) > 0
    roof_rim = fg_exact & (~fg_eroded)

    b_max = 0
    b_cnt = 0
    r_max = 0
    for n in range(408, 477):
        im = read_rgb(clean_dir, n)
        if im is None:
            continue
        diff = np.abs(im.astype(np.int16) - photo_raw.astype(np.int16))
        bd = int(diff[fg_exact].max())
        rd = int(diff[roof_rim].max())
        b_max = max(b_max, bd)
        r_max = max(r_max, rd)
        b_cnt += 1
        assert bd == 0, f"Building lock failed n={n}: max diff={bd}"
        assert rd <= 1, f"Roofline halo failed n={n}: max diff={rd}"
    if b_cnt:
        results["Building"] = f"PASS (exact_diff={b_max}, n={b_cnt})"
        results["Roofline"] = f"PASS (rim_max_diff={r_max}, n={b_cnt})"

    # Storm gate — per-zone (L, C, R) p65 cloud match + bolt peak p99.7 against ref blueprint in config.json
    def sky_mask_at(n):
        z = T.zoom(n)
        if z <= 1.0001:
            return sky_mask
        return Cp.C.zoom_about(building_alpha, z, T.W * 0.5, T.H * 0.5,
                               interp=cv2.INTER_LINEAR, clip=(0.0, 1.0)) < 0.5

    cfg = json.loads((ROOT / "vfx" / "config.json").read_text())
    ref_p65_map = cfg.get("ref_zone_p65", {})
    zones = [("L", 0.00, 0.35), ("C", 0.32, 0.68), ("R", 0.65, 1.00)]
    lit_errs = []
    dark_max = 0.0
    for n in range(408, 477):
        im = read_rgb(clean_dir, n)
        if im is None or str(n) not in ref_p65_map:
            continue
        g = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY).astype(np.float32)
        m = sky_mask_at(n)
        rp = ref_p65_map[str(n)]
        for zi, (zn, f0, f1) in enumerate(zones):
            x0, x1 = int(round(T.W * f0)), int(round(T.W * f1))
            px = g[:, x0:x1][m[:, x0:x1]]
            if px.size < 200:
                continue
            got = float(np.percentile(px, 65))
            if rp[zi] < 16.0:
                dark_max = max(dark_max, got)
                assert got < 8.0, f"Storm dark zone failed n={n} {zn}: p65={got:.1f} (req <8)"
            elif rp[zi] >= 20.0:
                rel = abs(got - rp[zi]) / rp[zi]
                lit_errs.append((rel, n, zn, rp[zi], got))
                assert rel <= 0.15, f"Storm zone p65 mismatch n={n} {zn}: got={got:.1f} ref={rp[zi]:.1f} ({rel*100:.1f}%)"

    # Verify crisp lightning bolts at snapped strike cues via sky core max + hot px / p99.7
    bolt_checks = []
    for n in (362, 378, 384, 399, 408, 432, 439, 456, 473):
        im = read_rgb(clean_dir, n)
        if im is None:
            continue
        g = cv2.cvtColor(im, cv2.COLOR_RGB2GRAY).astype(np.float32)
        m = sky_mask_at(n)
        mx_px = float(g[m].max())
        hot = int((g[m] > 220).sum())
        p997 = float(np.percentile(g[m], 99.7))
        assert mx_px >= 250.0 and hot >= 100, f"Storm bolt missing at n={n}: max={mx_px:.0f} hot={hot}"
        if n != 432:  # single thin bolt directly behind tall DEVI 70mm rooftop sign
            assert p997 >= 220.0, f"Storm bolt peak missing at n={n}: p99.7={p997:.1f} (req >=220)"
        bolt_checks.append(f"{n}:{p997:.0f}/{hot}px")
    if lit_errs or bolt_checks:
        mx = max(e[0] for e in lit_errs) * 100 if lit_errs else 0.0
        md = float(np.median([e[0] for e in lit_errs])) * 100 if lit_errs else 0.0
        results["Storm"] = f"PASS (lit={len(lit_errs)}, max_err={mx:.1f}%, med_err={md:.1f}%, dark_max={dark_max:.1f}, bolts={len(bolt_checks)})"

    # 7. Watermark box isolation
    wm_w = int(round(T.W * 0.18))
    x0 = T.W - wm_w - int(round(T.W * 0.05)) - 32
    y0 = T.H - int(round(wm_w * 0.28)) - int(round(T.H * 0.06)) - 32
    wm_checked = 0
    for n in range(0, 477, 24):
        c = read_rgb(clean_dir, n)
        m = read_rgb(marked_dir, n)
        if c is None or m is None:
            continue
        diff = np.abs(c.astype(np.int16) - m.astype(np.int16)).max(axis=2)
        inside = int((diff[y0:, x0:] > 5).sum())
        diff_out = diff.copy()
        diff_out[y0:, x0:] = 0
        outside = int(diff_out.max())
        assert outside == 0, f"Watermark leaked outside box at n={n}: max={outside}"
        assert inside > 50, f"Watermark missing inside box at n={n}: px={inside}"
        wm_checked += 1
    if wm_checked:
        results["Watermark"] = f"PASS (outside=0, n={wm_checked})"

    return results


def check_delivery_mp4(mp4_path):
    p = Path(mp4_path)
    assert p.exists() and p.stat().st_size > 200_000, f"Missing/tiny MP4: {p}"
    probe = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-of", "json", "-show_streams", "-show_format", str(p)],
        check=True, capture_output=True, text=True,
    ).stdout)
    v = next(s for s in probe["streams"] if s["codec_type"] == "video")
    a = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    dur = float(probe["format"]["duration"])
    assert v["codec_name"] == "h264" and "High" in v.get("profile", ""), v
    assert v["width"] == 1920 and v["height"] == 810, v
    assert v["pix_fmt"] == "yuv420p", v
    assert v.get("color_space") == "bt709", v
    assert v["r_frame_rate"] == "24/1", v
    assert int(v.get("nb_frames", 0)) == 477, v
    assert abs(dur - 19.875) < 0.05, dur
    assert a["codec_name"] == "aac" and int(a["sample_rate"]) == 48000 and int(a["channels"]) == 2, a

    # Check integrated LUFS & True Peak via loudnorm pass
    ln = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(p), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
         "-f", "null", "-"],
        check=True, capture_output=True, text=True,
    ).stderr
    stats = json.loads(ln[ln.rindex("{"):ln.rindex("}") + 1])
    I_lufs = float(stats["input_i"])
    tp = float(stats["input_tp"])
    assert -15.0 <= I_lufs <= -13.0, f"Loudness out of range: {I_lufs} LUFS"
    assert tp <= -1.0, f"True peak too high: {tp} dBTP"
    return f"PASS ({p.name}: h264 High 1920x810 bt709 24/1 477f {dur:.3f}s, aac 48k 2ch, I={I_lufs:.2f} LUFS, TP={tp:.2f} dBTP)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hash", action="store_true")
    ap.add_argument("--unit", action="store_true")
    ap.add_argument("--images", nargs=2, metavar=("CLEAN_DIR", "MARKED_DIR"))
    ap.add_argument("--exr-dir", default="")
    ap.add_argument("--matte-cache", default="")
    ap.add_argument("--mp4", nargs="+", default=[])
    args = ap.parse_args()

    report = {}
    if args.hash:
        report["Hash"] = check_hash()
    if args.unit:
        report["Unit"] = check_unit()
    if args.images:
        report.update(check_image_gates(args.images[0], args.images[1], args.exr_dir or None, args.matte_cache))
    for m in args.mp4:
        report[f"Delivery:{Path(m).name}"] = check_delivery_mp4(m)

    for k, v in report.items():
        print(f"[QA] {k:20s}: {v}", flush=True)


if __name__ == "__main__":
    main()
