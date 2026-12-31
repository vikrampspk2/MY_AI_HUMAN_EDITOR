"""Watch the rendered frames and final MP4s before delivery."""
import argparse
import difflib
import json
import re
import struct
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

from common import (CLEAN_NAME, FPS, HEIGHT, PARTS, WIDTH, WM_NAME, ffprobe, frame_path,
                    ocr_engine, read_json, write_json)


def scan(folder, total):
    errors, previous, still = [], None, 0
    for frame in range(1, total + 1):
        path = frame_path(folder, frame)
        if not path.is_file() or path.stat().st_size == 0:
            errors.append(f"frame {frame}: missing/0-byte")
            continue
        size = struct.unpack(">II", path.read_bytes()[16:24])
        img = cv2.imread(str(path), cv2.IMREAD_REDUCED_COLOR_4)
        if img is None or size != (WIDTH, HEIGHT):
            errors.append(f"frame {frame}: corrupt or wrong size {size}")
            continue
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        if np.percentile(gray, 99.9) < 8:
            errors.append(f"frame {frame}: dead black")
        b, g, r = cv2.split(img)
        if ((b > 250) & (g < 5) & (r > 250)).mean() > 0.002:
            errors.append(f"frame {frame}: missing-texture magenta")
        if previous is not None:
            still = still + 1 if cv2.absdiff(img, previous).mean() < 0.05 else 0
            if still == 12:
                errors.append(f"frame {frame}: frozen for 12+ frames")
        previous = img
    return errors


def ocr_titles(folder, frames):
    engine, read = ocr_engine()
    results = {}
    for title, frame in frames.items():
        img = cv2.imread(str(frame_path(folder, frame)))
        if img is None:
            continue
        found = "".join(t for t, _, _ in read(cv2.resize(img, (1280, 540))))
        a, b = (re.sub(r"[^A-Z0-9]", "", s.upper()) for s in (title, found))
        results[title] = {"frame": frame, "read": found, "score": round(difflib.SequenceMatcher(None, a, b).ratio(), 2)}
    return engine, results


def check_video(path, total):
    errors = []
    info = ffprobe(path)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    expected = {"width": WIDTH, "height": HEIGHT, "avg_frame_rate": f"{FPS}/1", "codec_name": "h264",
                "pix_fmt": "yuv420p", "color_space": "bt709", "color_transfer": "bt709", "color_primaries": "bt709"}
    errors += [f"{path.name}: {k}={v.get(k)} expected {val}" for k, val in expected.items() if v.get(k) != val]
    if a is None:
        return errors + [f"{path.name}: no audio"], None
    if abs(float(v["duration"]) - float(a["duration"])) > 0.1 or abs(float(v["duration"]) - total / FPS) > 0.1:
        errors.append(f"{path.name}: duration v={v['duration']} a={a['duration']}")
    log = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path), "-vn", "-af", "loudnorm=print_format=json",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    loud = json.loads(log[log.rindex("{"):log.rindex("}") + 1])
    lufs, peak = float(loud["input_i"]), float(loud["input_tp"])
    if not -16.5 <= lufs <= -11.5 or peak > 0.0:
        errors.append(f"{path.name}: loudness I={lufs} TP={peak}")
    return errors, {"lufs": lufs, "true_peak": peak}


def contact_sheet(folder, total, out):
    tiles = []
    for part in range(PARTS):
        target = int((part + 0.5) * total / PARTS)
        frame = max(part + 1, target - ((target - 1 - part) % PARTS))
        img = cv2.imread(str(frame_path(folder, frame)))
        tile = np.zeros((405, 960, 3), np.uint8) if img is None else cv2.resize(img, (960, 405), interpolation=cv2.INTER_AREA)
        cv2.putText(tile, f"part {part + 1:02d}  frame {frame}", (18, 385), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        tiles.append(tile)
    cv2.imwrite(str(out), np.vstack([np.hstack(tiles[i:i + 4]) for i in range(0, PARTS, 4)]))


def main():
    ap = argparse.ArgumentParser()
    for name in ("--build", "--frames", "--out"):
        ap.add_argument(name, required=True, type=Path)
    args = ap.parse_args()
    total = read_json(args.build / "beat_map.json")["total_frames"]
    errors = scan(args.frames, total)
    contact_sheet(args.frames, total, args.out / "qa_grid_16.png")
    engine, titles = ocr_titles(args.frames, read_json(args.build / "smoke.json")["title_frames"])
    warnings = [f"OCR {t}: read {r['read']!r} score {r['score']}" for t, r in titles.items() if r["score"] < 0.6]
    loudness = {}
    for name in (CLEAN_NAME, WM_NAME):
        found, loudness[name] = check_video(args.out / name, total)
        errors += found
    write_json(args.out / "qa_report.json", {"passed": not errors, "errors": errors[:200], "warnings": warnings,
                                             "ocr_engine": engine, "titles": titles, "loudness": loudness})
    print(f"QA errors={len(errors)} warnings={len(warnings)}")
    for line in errors[:30] + warnings:
        print(line)
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
