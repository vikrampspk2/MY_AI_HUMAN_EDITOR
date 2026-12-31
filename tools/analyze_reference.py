"""Reverse-engineer the Drive reference video into build/ref_blueprint.json."""
import argparse
import difflib
import shutil
from pathlib import Path

import cv2
import numpy as np

from common import REFERENCE_ID, ffprobe, ocr_engine, retry, run, write_json


def download(out):
    override = sorted(Path("assets").glob("reference.*"))
    if override:
        shutil.copy(override[0], out)
        return "repo-override"
    import gdown

    def attempt():
        out.unlink(missing_ok=True)
        gdown.download(id=REFERENCE_ID, output=str(out), quiet=False)
        if not out.is_file() or out.stat().st_size < 100_000:
            raise RuntimeError("Drive download failed: share as 'Anyone with the link' or commit assets/reference.mp4")
        if not any(s["codec_type"] == "video" for s in ffprobe(out)["streams"]):
            raise RuntimeError("Downloaded file has no video stream")

    retry(attempt, "gdown")
    return "google-drive"


def scene_cuts(path):
    from scenedetect import SceneManager, open_video
    from scenedetect.detectors import AdaptiveDetector
    manager = SceneManager()
    manager.add_detector(AdaptiveDetector(min_scene_len=6))
    manager.detect_scenes(open_video(str(path)))
    return [round(start.get_seconds(), 3) for start, _ in manager.get_scene_list()][1:]


def motion_metrics(path):
    """Per frame: luma, flow magnitude, pan x, radial (dolly) flow, saturation, value."""
    cap = cv2.VideoCapture(str(path))
    rows, prev, unit = [], None, None
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        h = max(2, round(320 * frame.shape[0] / frame.shape[1]))
        small = cv2.resize(frame, (320, h))
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        mag = dx = radial = 0.0
        if prev is not None:
            flow = cv2.calcOpticalFlowFarneback(prev, gray, None, 0.5, 3, 15, 3, 5, 1.2, 0)
            if unit is None:
                yy, xx = np.mgrid[0:h, 0:320].astype(np.float32)
                xx -= 160
                yy -= h / 2
                r = np.hypot(xx, yy) + 1e-3
                unit = (xx / r, yy / r)
            mag = float(np.hypot(flow[..., 0], flow[..., 1]).mean())
            dx = float(np.median(flow[..., 0]))
            radial = float((flow[..., 0] * unit[0] + flow[..., 1] * unit[1]).mean())
        rows.append((float(gray.mean()), mag, dx, radial, float(hsv[..., 1].mean()), float(hsv[..., 2].mean())))
        prev = gray
    cap.release()
    if len(rows) < 48:
        raise RuntimeError(f"Reference decode too short: {len(rows)} frames")
    return np.array(rows)


def norm(v):
    lo, hi = np.percentile(v, 5), np.percentile(v, 95)
    return np.clip((v - lo) / (hi - lo + 1e-6), 0, 1)


def impact_frames(luma):
    delta = np.diff(luma, prepend=luma[0])
    threshold = max(8.0, delta.mean() + 2.5 * delta.std())
    hits = []
    for i in np.where(delta > threshold)[0]:
        if not hits or i - hits[-1] > 4:
            hits.append(int(i))
    return hits


def ocr_timeline(path, duration):
    engine, read = ocr_engine()
    cap = cv2.VideoCapture(str(path))
    hits = []
    for t in np.arange(0.1, duration, max(0.25, duration / 160)):
        cap.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000)
        ok, frame = cap.read()
        if not ok:
            continue
        height = round(960 * frame.shape[0] / frame.shape[1])
        for text, conf, box in read(cv2.resize(frame, (960, height))):
            if conf < 0.35 or sum(c.isalnum() for c in text) < 3:
                continue
            xs, ys = [float(p[0]) for p in box], [float(p[1]) for p in box]
            hits.append({"t": round(float(t), 2), "text": text, "conf": round(conf, 2),
                         "box": [min(xs) / 960, min(ys) / height,
                                 (max(xs) - min(xs)) / 960, (max(ys) - min(ys)) / height]})
    cap.release()
    return engine, hits


def text_entry(hits):
    for hit in hits:
        if difflib.SequenceMatcher(None, hit["text"].lower(), "welcome").ratio() > 0.55:
            return hit["t"]
    return hits[0]["t"] if hits else None


def reference_beats(video, out_dir):
    if not any(s["codec_type"] == "audio" for s in ffprobe(video)["streams"]):
        return []
    import librosa
    wav = out_dir / "reference.ref.wav"
    run(["ffmpeg", "-y", "-i", video, "-vn", "-ac", "1", "-ar", "22050", wav])
    y, sr = librosa.load(str(wav), sr=22050)
    _, beats = librosa.beat.beat_track(y=y, sr=sr, units="time")
    wav.unlink()
    return [round(float(b), 3) for b in beats]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=Path)
    out_dir = ap.parse_args().out
    out_dir.mkdir(parents=True, exist_ok=True)
    video = out_dir / "reference.mp4"
    source = download(video)
    info = ffprobe(video)
    stream = next(s for s in info["streams"] if s["codec_type"] == "video")
    num, den = map(float, stream["avg_frame_rate"].split("/"))
    fps, duration = num / den, float(info["format"]["duration"])
    cuts = scene_cuts(video)
    m = motion_metrics(video)
    luma, mag = m[:, 0], m[:, 1]
    impacts = impact_frames(luma)
    score = norm(np.maximum(np.diff(luma, prepend=luma[0]), 0)) + norm(mag) + 0.5 * norm(m[:, 4])
    score = np.convolve(score, np.ones(7) / 7, mode="same")
    a, b = int(0.22 * len(score)), int(0.6 * len(score))
    hero_time = (a + int(np.argmax(score[a:b]))) / fps
    engine, hits = ocr_timeline(video, duration)
    beats = reference_beats(video, out_dir)
    on_beat = float(np.mean([min(abs(c - x) for x in beats) < 0.12 for c in cuts])) if beats and cuts else 0.0
    keys = ("pix_fmt", "color_space", "color_transfer", "color_primaries")
    write_json(out_dir / "ref_blueprint.json", {
        "source": source,
        "meta": {"duration": duration, "fps": fps, "width": stream["width"], "height": stream["height"],
                 **{k: stream.get(k) for k in keys}},
        "cuts": cuts, "impacts": [round(i / fps, 3) for i in impacts], "hero_time": round(hero_time, 3),
        "velocity": norm(mag).round(3).tolist(), "luma": (luma / 255).round(3).tolist(),
        "pan_x": m[:, 2].round(3).tolist(), "dolly": m[:, 3].round(3).tolist(),
        "ocr_engine": engine, "text_hits": hits, "text_entry_time": text_entry(hits),
        "beats": beats, "cuts_on_beat_ratio": round(on_beat, 3),
    })
    print(f"BLUEPRINT source={source} duration={duration:.2f}s cuts={len(cuts)} impacts={len(impacts)} "
          f"hero={hero_time:.2f}s ocr_hits={len(hits)}")


if __name__ == "__main__":
    main()
