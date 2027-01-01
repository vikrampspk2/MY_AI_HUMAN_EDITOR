"""Offline self-test for timeline sharding, V2 lightning coverage, and roofline sky matte."""
import tempfile
from pathlib import Path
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
    hero_cnt = sum(1 for f in flat if 1 <= f <= C.HERO_END)
    sky_cnt = sum(1 for f in flat if C.ACT4 <= f <= C.N)
    assert hero_cnt == 335 and sky_cnt == 142, f"unexpected split hero={hero_cnt} sky={sky_cnt}"


def test_beats_and_strikes():
    sample_beats = [
        {"peaks": []},
        {"peaks": [{"t": 10.0, "s": 1.0}, {"t": 10.58, "s": 0.9}, {"t": 11.17, "s": 0.8}]},
        {"peaks": [{"t": i / 10.0, "s": (i % 7) / 6.0} for i in range(200)]},
    ]
    for b in sample_beats:
        slams = C.slam_frames(b)
        assert len(slams) == 4 and slams == sorted(slams)
        assert min(np.diff(slams)) >= 11
        assert 236 <= slams[0] and slams[-1] <= 290
        h_s = C.hero_strikes(b)
        assert len(h_s) == 4
        s_s = C.sky_strikes(b)
        assert len(s_s) == 5, f"expected 5 continuous Act 4 windows, got {len(s_s)}"
        assert s_s[-1][1] == C.N, f"expected lightning active through F{C.N}, got {s_s[-1]}"
        for s0, s1, _ in s_s:
            assert C.ACT4 <= s0 < s1 <= C.N
    assert C.QA_FRAMES == (2, 45, 115, 205, 295, 395, 435, 458)


def test_matte():
    assert prep.PHOTO.exists(), f"Missing required photo: {prep.PHOTO}"
    with tempfile.TemporaryDirectory() as tmp:
        alpha = matte.make(prep.PHOTO, tmp)
        frac = float(alpha.mean())
        assert 0.15 < frac < 0.45, f"unexpected sky coverage: {frac:.3f}"
        lower = float(alpha[int(alpha.shape[0] * 0.54):].max())
        assert lower == 0.0, f"sky matte leaked into lower building: {lower}"
        assert (Path(tmp) / "sky_matte.png").exists()
        assert (Path(tmp) / "qa_sky_mask.jpg").exists()


if __name__ == "__main__":
    test_sharding()
    test_beats_and_strikes()
    test_matte()
    print("SELFTEST V2 OK")
