"""Offline checks for everything that does not need Blender: python3 pipeline/selftest.py"""
import os, subprocess, sys, tempfile
from pathlib import Path
import cv2
import numpy as np
import common as C
import kaggle_runner as K
import matte, prep


def fake_clock(states):
    t = [0.0]
    it = iter(states)
    last = [states[-1]]

    def status():
        last[0] = next(it, last[0])
        return f'x/y has status "KernelWorkerStatus.{last[0]}"'

    ready, why = K.watch(status, now=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s))
    return ready, why, t[0]


def test_watchdog():
    assert K.normalise('a/b has status "KernelWorkerStatus.QUEUED"') == "queued"
    assert K.normalise("queued\n") == "queued"
    assert K.normalise('has status "KernelWorkerStatus.CANCEL_ACKNOWLEDGED"') == "cancelacknowledged"
    assert K.normalise("403 Client Error: Forbidden") == "unknown"
    ready, _, t = fake_clock(["QUEUED"])
    assert not ready and t == 180
    ready, _, t = fake_clock(["SOMETHING"])
    assert not ready and t == 180
    assert fake_clock(["QUEUED", "RUNNING", "RUNNING", "COMPLETE"])[0]
    assert fake_clock(["ERROR", "QUEUED", "RUNNING", "RUNNING", "COMPLETE"])[0]  # stale first answer
    ready, why, t = fake_clock(["QUEUED", "QUEUED", "ERROR"])
    assert not ready and "error" in why and t == 30
    ready, why, _ = fake_clock(["RUNNING"])
    assert not ready and "40 minute" in why


def test_timeline():
    frames = sorted(f for i in range(C.SHARDS) for f in C.shard_frames(i))
    assert frames == list(range(1, 335))
    for peaks in ([], [{"t": 9.9, "s": 1}], [{"t": i / 10, "s": i % 7} for i in range(198)]):
        s = C.slam_frames({"peaks": peaks})
        assert len(s) == 4 and s == sorted(s) and min(np.diff(s)) >= 10 and 236 <= s[0] and s[-1] <= 310
        assert len(C.sky_strikes({"peaks": peaks})) >= 3


def test_matte(tmp):
    photo = prep.PHOTO
    if not photo.exists():  # synthetic facade with a stepped roofline against a flat sky
        img = np.full((900, 1600, 3), (235, 205, 180), np.uint8)
        cv2.rectangle(img, (100, 320), (1500, 900), (60, 90, 150), -1)
        cv2.rectangle(img, (600, 200), (1000, 320), (40, 60, 120), -1)
        cv2.rectangle(img, (300, 500), (500, 700), (235, 205, 180), -1)  # sky-coloured window
        photo = tmp / "synthetic.png"
        cv2.imwrite(str(photo), img)
    alpha = matte.make(photo, tmp)
    if photo != prep.PHOTO:
        assert alpha[50, 50] > 0.95 and alpha[600, 800] < 0.05 and alpha[600, 400] < 0.05
        assert alpha[250, 800] < 0.05 and alpha[250, 200] > 0.95
    return photo


if __name__ == "__main__":
    test_watchdog()
    test_timeline()
    test_matte(Path(tempfile.mkdtemp()))
    print("SELFTEST OK")
