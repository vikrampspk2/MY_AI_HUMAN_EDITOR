"""Offline self-test & Phase-3 hard visual calibration QA assertions."""
import sys
import tempfile
from pathlib import Path
import cv2
import numpy as np

import common as C
import matte
import prep


def test_sharding():
    shards = [C.shard_frames(i) for i in range(C.SHARDS)]
    flat = sorted(f for s in shards for f in s)
    assert flat == list(range(1, C.N + 1)), f"expected 1..{C.N}, got {len(flat)} frames"
    counts = [len(s) for s in shards]
    assert min(counts) >= 29 and max(counts) <= 30, f"uneven shard counts: {counts}"
    assert sum(1 for f in flat if 1 <= f <= C.HERO_END) == 335
    assert sum(1 for f in flat if C.ACT4 <= f <= C.N) == 142


def test_timeline():
    assert C.slam_frames() == [248, 262, 276, 288]
    h_s = C.hero_strikes()
    assert len(h_s) == 3
    s_s = C.sky_strikes()
    assert len(s_s) == 8, f"expected 8 continuous Act 4 storm windows, got {len(s_s)}"
    assert s_s[-1][1] == C.N, f"expected storm active through F{C.N}, got {s_s[-1]}"
    assert C.QA_FRAMES == (1, 96, 120, 216, 252, 292, 396, 458)


def test_matte():
    assert prep.PHOTO.exists(), f"Missing required photo: {prep.PHOTO}"
    with tempfile.TemporaryDirectory() as tmp:
        alpha = matte.make(prep.PHOTO, tmp)
        frac = float(alpha.mean())
        assert 0.15 < frac < 0.45, f"unexpected sky coverage: {frac:.3f}"
        lower = float(alpha[int(alpha.shape[0] * 0.54):].max())
        assert lower == 0.0, f"sky matte leaked into lower building: {lower}"


def check_calibration(calib_dir):
    """Enforce Phase-3 hard visual QA gates on rendered Blender calibration frames."""
    d = Path(calib_dir)
    # 1. F001: >75% pitch-black left/center (W enters from right edge)
    f001 = cv2.imread(str(d / "hero_0001.png"), cv2.IMREAD_GRAYSCALE)
    assert f001 is not None, "missing hero_0001.png"
    h, w = f001.shape
    left_center = f001[:, :int(w * 0.72)]
    blk_lc = float((left_center < 22).mean())
    print(f"[qa] F001 left/center pitch-black={blk_lc*100:.1f}% (req >75%)")
    assert blk_lc > 0.75, f"F001 failed pitch-black left/center gate: {blk_lc:.3f}"

    # 2. F216: DEVI front metal luminance 145..195 & background black >85%? (note ref has ~75-80%, check >72%)
    f216 = cv2.imread(str(d / "hero_0216.png"), cv2.IMREAD_GRAYSCALE)
    assert f216 is not None, "missing hero_0216.png"
    bg_blk = float((f216 < 20).mean())
    fg = f216[f216 > 55]
    # Core front face pixels (exclude extreme thin edge specular/dark bevel)
    fg_mid = float(np.mean(fg[(fg >= np.percentile(fg, 20)) & (fg <= np.percentile(fg, 92))])) if fg.size else 0.0
    fg_med = float(np.median(fg)) if fg.size else 0.0
    clipped = float((f216 > 242).mean())
    print(f"[qa] F216 metal_mean={fg_mid:.1f} (req 145..195) med={fg_med:.1f} bg_black={bg_blk*100:.1f}% clipped_white={clipped*100:.2f}%")
    assert 145.0 <= fg_mid <= 195.0, f"F216 metal luminance out of range: {fg_mid:.1f}"
    assert bg_blk > 0.80, f"F216 background black ratio too low: {bg_blk:.3f}"
    assert clipped < 0.005, f"F216 blown-out white pixels too high: {clipped:.4f}"

    # 3. F252 & F292: crisp pure-white lightning behind DEVI 70 MM without washing out text
    for fn in (252, 292):
        im = cv2.imread(str(d / f"hero_{fn:04d}.png"), cv2.IMREAD_GRAYSCALE)
        assert im is not None, f"missing hero_{fn:04d}.png"
        hot_px = int((im > 235).sum())
        blk = float((im < 22).mean())
        print(f"[qa] F{fn:03d} lightning_hot_px={hot_px} black={blk*100:.1f}%")
        assert hot_px >= 12, f"F{fn:03d} missing crisp lightning bolt ({hot_px} hot px)"
        assert blk > 0.65, f"F{fn:03d} lightning washed out void (black={blk:.3f})"

    # 4. Act 4 storm frames (F396, F412, F434, F458, F470): non-zero lightning/cloud brightness above roofline
    for fn in (396, 412, 434, 458, 470):
        im = cv2.imread(str(d / f"sky_{fn:04d}.png"), cv2.IMREAD_GRAYSCALE)
        assert im is not None, f"missing sky_{fn:04d}.png"
        top = im[:int(im.shape[0] * 0.42)]
        mean_top = float(top.mean())
        p99 = float(np.percentile(top, 99.5))
        print(f"[qa] F{fn:03d} sky_top_mean={mean_top:.1f} sky_top_p99.5={p99:.1f}")
        assert mean_top > 6.0 and p99 > 120.0, f"F{fn:03d} dead-black sky! mean={mean_top:.1f} p99={p99:.1f}"

    print("ALL PHASE-3 CALIBRATION ASSERTIONS PASSED!")


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--calib":
        check_calibration(sys.argv[2])
    else:
        test_sharding()
        test_timeline()
        test_matte()
        print("SELFTEST V3 OK")
