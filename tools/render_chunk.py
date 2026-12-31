"""Run inside Blender: GPU/CPU detect, render frames with retry, per-frame QA and time budget."""
import argparse
import math
import sys
import time
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import PARTS, frame_path, read_json, write_json


def pick_device(scene):
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.get_devices()
        if any(d.type == kind for d in prefs.devices):
            for device in prefs.devices:
                device.use = device.type == kind
            scene.cycles.device = "GPU"
            return kind
    scene.cycles.device = "CPU"
    return "CPU"


def defect(path, size):
    if not path.is_file() or path.stat().st_size == 0:
        return "missing"
    try:
        img = bpy.data.images.load(str(path), check_existing=False)
        w, h = img.size
        channels = img.channels
        pixels = np.empty(w * h * channels, dtype=np.float32)
        img.pixels.foreach_get(pixels)
        bpy.data.images.remove(img)
    except RuntimeError as exc:
        return f"corrupt: {exc}"
    if (w, h) != size:
        return f"size {w}x{h}"
    a = pixels.reshape(h, w, channels)[::4, ::4, :3]
    if np.percentile(a @ np.array([0.2126, 0.7152, 0.0722], np.float32), 99.9) < 0.03:
        return "dead-black"
    if ((a[..., 0] > 0.98) & (a[..., 1] < 0.02) & (a[..., 2] > 0.98)).mean() > 0.002:
        return "magenta"
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", required=True, type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--part", type=int)
    ap.add_argument("--frames")
    ap.add_argument("--deadline-min", type=float, default=290)
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--calibrate", action="store_true")
    args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    scene = bpy.context.scene
    print(f"DEVICE {pick_device(scene)}")
    settings_file = args.build / "render_settings.json"
    if settings_file.exists() and not (args.smoke or args.calibrate):
        settings = read_json(settings_file)
        scene.cycles.samples = settings["samples"]
        scene.cycles.volume_step_rate = settings["volume_step_rate"]
    total = scene.frame_end
    out = (args.out or args.build / "calibration").resolve()
    out.mkdir(parents=True, exist_ok=True)
    smoke = read_json(args.build / "smoke.json")["frames"]
    if args.smoke:
        todo, scene.cycles.samples, scene.render.resolution_percentage = smoke, 8, 25
    elif args.calibrate:
        todo, scene.cycles.samples = [smoke[1]], 16
    elif args.frames:
        todo = [int(f) for f in args.frames.split(",")]
    else:  # interleaved split balances heavy and light acts across the 16 runners
        todo = list(range(args.part, total + 1, PARTS))
    percent = scene.render.resolution_percentage
    size = (scene.render.resolution_x * percent // 100, scene.render.resolution_y * percent // 100)
    begin, rendered, failed = time.time(), 0, []
    for index, frame in enumerate(todo):
        path = frame_path(out, frame)
        if not args.calibrate and defect(path, size) is None:
            continue
        for attempt in range(1, 4):
            path.unlink(missing_ok=True)
            tick = time.time()
            try:
                scene.frame_set(frame)
                scene.render.filepath = str(path)
                bpy.ops.render.render(write_still=True)
                problem = defect(path, size)
            except RuntimeError as exc:
                problem = f"render error: {exc}"
            print(f"FRAME {frame} attempt={attempt} seconds={time.time() - tick:.0f} "
                  f"samples={scene.cycles.samples} result={problem or 'OK'}", flush=True)
            if not problem:
                break
        else:
            path.unlink(missing_ok=True)
            failed.append(frame)
        rendered += 1
        elapsed = time.time() - begin
        left = len(todo) - index - 1
        if left and elapsed / rendered * left > args.deadline_min * 60 - elapsed and scene.cycles.samples > 12:
            scene.cycles.samples = max(12, int(scene.cycles.samples * 0.7))
        if left and elapsed > args.deadline_min * 60:
            failed += todo[index + 1:]
            break
    if args.calibrate and not failed:
        seconds = time.time() - begin
        budget = 270 * 60 / math.ceil(total / PARTS)
        samples = int(max(12, min(96, 16 * budget * 0.75 / seconds)))
        step = 6.0 if seconds > budget else 3.0
        write_json(settings_file, {"samples": samples, "volume_step_rate": step,
                                   "seconds_at_16_samples": round(seconds, 1), "budget_per_frame": round(budget)})
        print(f"CALIBRATION seconds@16={seconds:.0f} budget={budget:.0f} samples={samples}")
    if failed:
        print(f"FAILED_FRAMES {failed}")
        sys.exit(1)


main()
