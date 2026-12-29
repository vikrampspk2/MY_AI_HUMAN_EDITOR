#!/usr/bin/env python3
"""Devi 70mm four-act CinemaScope render pipeline for Blender 4.5 LTS.

Source photo and BGM are immutable inputs. All generated files and installed tools
are written under /tmp or the workflow artifact directory.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

FPS = 24
PROMO_SECONDS = 20.0


def command(args: list[str], timeout: int = 300) -> str:
    result = subprocess.run(args, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=timeout, check=False)
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}): {' '.join(args)}\n{result.stdout[-10000:]}")
    return result.stdout


def ffprobe(path: Path) -> dict[str, Any]:
    return json.loads(command([
        "ffprobe", "-v", "error", "-show_format", "-show_streams",
        "-of", "json", str(path),
    ]))


def fetch_font() -> Path:
    folder = Path("/tmp/fonts")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "Anton.ttf"
    url = "https://raw.githubusercontent.com/google/fonts/main/ofl/anton/Anton%5Bwdth%2Cwght%5D.ttf"
    request = urllib.request.Request(url, headers={"User-Agent": "Devi70mm/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read()
    if not data.startswith((b"\x00\x01\x00\x00", b"OTTO")):
        raise RuntimeError("Anton download is not a valid OpenType font.")
    target.write_bytes(data)
    return target


def media_preflight(image_path: Path, audio_path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    from PIL import Image

    if not image_path.is_file() or not audio_path.is_file():
        raise FileNotFoundError(f"Missing protected theatre/BGM assets: {image_path} ; {audio_path}")
    with Image.open(image_path) as image:
        image.verify()
    with Image.open(image_path) as image:
        image_info = {
            "name": image_path.name, "format": image.format,
            "width": image.width, "height": image.height,
            "bytes": image_path.stat().st_size,
        }
    image_probe = ffprobe(image_path)
    if not image_probe.get("streams") or image_probe["streams"][0].get("codec_name") != "png":
        raise RuntimeError("ffprobe failed to verify the theatre PNG.")
    audio_probe = ffprobe(audio_path)
    audio_streams = [s for s in audio_probe.get("streams", []) if s.get("codec_type") == "audio"]
    if not audio_streams:
        raise RuntimeError("ffprobe found no audio stream in the BGM.")
    audio_duration = float(audio_probe.get("format", {}).get("duration", 0))
    if audio_duration < 19.0:
        raise RuntimeError(f"BGM duration is only {audio_duration:.3f}s; minimum is 19s.")
    audio_info = {
        "name": audio_path.name, "codec": audio_streams[0].get("codec_name"),
        "sample_rate": audio_streams[0].get("sample_rate"),
        "channels": audio_streams[0].get("channels"),
        "duration_seconds": audio_duration, "bytes": audio_path.stat().st_size,
    }
    return image_info, audio_info


def analyse_bgm(audio_path: Path) -> dict[str, Any]:
    import librosa
    import numpy as np
    from scipy.signal import butter, find_peaks, sosfilt

    audio, sr = librosa.load(str(audio_path), sr=48000, mono=True)
    if audio.size == 0 or not np.isfinite(audio).all():
        raise RuntimeError("BGM decode returned no usable samples.")
    source_duration = float(audio.size / sr)
    total_frames = int(round(min(PROMO_SECONDS, source_duration) * FPS))
    duration = total_frames / FPS
    if total_frames < 19 * FPS:
        raise RuntimeError("BGM is too short for a 19–21 second promo.")
    onset = librosa.onset.onset_strength(y=audio, sr=sr, hop_length=512)
    tempo, beat_frames = librosa.beat.beat_track(
        onset_envelope=onset, sr=sr, hop_length=512, units="frames"
    )
    beats = librosa.frames_to_time(beat_frames, sr=sr, hop_length=512).tolist()
    beats = [round(float(t), 4) for t in beats if 0 <= float(t) <= duration]
    if len(beats) < 8:
        frames = librosa.onset.onset_detect(onset_envelope=onset, sr=sr, hop_length=512)
        beats = librosa.frames_to_time(frames, sr=sr, hop_length=512).tolist()
        beats = [round(float(t), 4) for t in beats if 0 <= float(t) <= duration]
    bass_filter = butter(4, [28, 120], btype="bandpass", fs=sr, output="sos")
    bass = sosfilt(bass_filter, audio)
    window, step = int(sr * 0.35), int(sr * 0.10)
    energy = np.asarray([
        float(np.mean(bass[i:i + window] ** 2))
        for i in range(0, max(1, len(bass) - window + 1), step)
    ])
    peaks, _ = find_peaks(energy, distance=max(1, int(0.7 * sr / step)))
    peak = int(peaks[np.argmax(energy[peaks])]) if peaks.size else int(np.argmax(energy))
    bass_drop = min(duration, (peak * step + window / 2) / sr)
    return {
        "source_duration_seconds": round(source_duration, 4),
        "render_duration_seconds": round(duration, 4),
        "total_frames": total_frames, "fps": FPS,
        "tempo_bpm_estimate": round(float(np.asarray(tempo).reshape(-1)[0]), 3),
        "beat_timestamps_seconds": beats,
        "bass_drop_seconds": round(float(bass_drop), 4),
        "bass_drop_frame": int(round(bass_drop * FPS)) + 1,
    }


def create_storm_plate(source_path: Path, output_path: Path) -> dict[str, Any]:
    import cv2
    import numpy as np
    from PIL import Image, ImageOps

    with Image.open(source_path) as source:
        photo = ImageOps.fit(source.convert("RGB"), (3840, 1620),
                             method=Image.Resampling.LANCZOS, centering=(0.5, 0.52))
        rgb = np.asarray(photo, dtype=np.uint8).copy()
    h, w = rgb.shape[:2]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    rows = np.arange(h, dtype=np.int32)[:, None]
    blue = (hsv[:, :, 0] >= 32) & (hsv[:, :, 0] <= 145) & (hsv[:, :, 1] >= 18) & (hsv[:, :, 2] >= 55)
    pale = (hsv[:, :, 1] <= 62) & (hsv[:, :, 2] >= 145) & (rows < int(h * 0.38))
    candidates = ((blue | pale) & (rows < int(h * 0.54))).astype(np.uint8)
    _count, labels = cv2.connectedComponents(candidates, connectivity=8)
    border_labels = {int(v) for v in np.unique(labels[:5, :]) if int(v) != 0}
    if border_labels:
        mask = np.isin(labels, list(border_labels)).astype(np.uint8)
    else:
        mask = np.zeros((h, w), dtype=np.uint8)
        mask[:int(h * 0.30), :] = 1
    mask = cv2.morphologyEx(
        mask, cv2.MORPH_CLOSE,
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31)),
    )
    alpha = np.clip(cv2.GaussianBlur(mask.astype(np.float32), (0, 0), 18) * 0.90, 0, 0.90)[:, :, None]
    rng = np.random.default_rng(7007)
    cloud = cv2.resize(
        rng.normal(0, 1, (max(2, h // 40), max(2, w // 40))).astype(np.float32),
        (w, h), interpolation=cv2.INTER_CUBIC,
    )
    cloud = cv2.GaussianBlur(cloud, (0, 0), 45)
    cloud = (cloud / (float(np.max(np.abs(cloud))) + 1e-6))[:, :, None]
    y = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    storm = np.zeros_like(rgb, dtype=np.float32)
    storm[:, :, 0] = 7 + 9 * (1 - y[:, :, 0]) + 4 * cloud[:, :, 0]
    storm[:, :, 1] = 13 + 15 * (1 - y[:, :, 0]) + 5 * cloud[:, :, 0]
    storm[:, :, 2] = 22 + 22 * (1 - y[:, :, 0]) + 8 * cloud[:, :, 0]
    result = np.clip(rgb.astype(np.float32) * (1 - alpha) + storm * alpha, 0, 255).astype(np.uint8)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(result, mode="RGB").save(output_path, format="PNG", optimize=True)
    return {
        "path": str(output_path), "width": w, "height": h,
        "sky_mask_fraction": round(float(mask.mean()), 4),
        "method": "21:9 cover crop, top-connected sky segmentation and feathered storm overlay",
    }


def prepare(args: argparse.Namespace) -> None:
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    image_info, audio_info = media_preflight(Path(args.image), Path(args.audio))
    score = analyse_bgm(Path(args.audio))
    plate = create_storm_plate(Path(args.image), out / "theatre_storm.png")
    font = fetch_font()
    (out / "beat_grid.json").write_text(json.dumps(score, indent=2) + "\n", encoding="utf-8")
    report = {
        "state": "PREFLIGHT_INPUTS_OK", "image": image_info, "audio": audio_info,
        "music_analysis": score, "theatre_plate": plate,
        "font": {"path": str(font), "bytes": font.stat().st_size},
        "source_assets_modified": False,
    }
    (out / "preflight_report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


def extract_keys(args: argparse.Namespace) -> None:
    from PIL import Image

    frame_dir, key_dir = Path(args.frames_dir), Path(args.key_dir)
    key_dir.mkdir(parents=True, exist_ok=True)
    keyframes = {
        1 + round(pct / 100 * (args.total_frames - 1)): pct
        for pct in range(0, 101, 10)
    }
    for frame, pct in keyframes.items():
        if not args.start_frame <= frame <= args.end_frame:
            continue
        path = frame_dir / f"frame_{frame:04d}.png"
        if not path.is_file():
            raise FileNotFoundError(f"Missing {pct}% contact frame: {path}")
        with Image.open(path) as source:
            thumb = source.convert("RGB")
            thumb.thumbnail((960, 405), Image.Resampling.LANCZOS)
            tile = Image.new("RGB", (960, 405), "black")
            tile.paste(thumb, ((960 - thumb.width) // 2, (405 - thumb.height) // 2))
            tile.save(key_dir / f"key_{frame:04d}_{pct:03d}pct.jpg",
                      format="JPEG", quality=92, subsampling=0)
    print("Part contact frames extracted.")


def contact_sheet(args: argparse.Namespace) -> None:
    from PIL import Image, ImageDraw, ImageFont

    paths = sorted(Path(args.key_dir).glob("key_*pct.jpg"))
    if len(paths) != 11:
        raise RuntimeError(f"Expected 11 contact frames (0%..100%); found {len(paths)}.")
    tile_w, tile_h, label_h = 480, 203, 34
    sheet = Image.new("RGB", (1920, 3 * (tile_h + label_h)), (4, 7, 12))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("/tmp/fonts/Anton.ttf", 23)
    except OSError:
        font = ImageFont.load_default()
    for index, path in enumerate(paths):
        with Image.open(path) as source:
            image = source.convert("RGB")
            image.thumbnail((tile_w, tile_h), Image.Resampling.LANCZOS)
        tile = Image.new("RGB", (tile_w, tile_h), "black")
        tile.paste(image, ((tile_w - image.width) // 2, (tile_h - image.height) // 2))
        x, y = (index % 4) * tile_w, (index // 4) * (tile_h + label_h)
        sheet.paste(tile, (x, y))
        pct = path.stem.split("_")[-1].replace("pct", "")
        draw.text((x + 12, y + tile_h + 5), f"{int(pct):03d}%  |  FRAME {path.stem.split('_')[1]}",
                  font=font, fill=(220, 236, 246))
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    sheet.save(args.output, format="JPEG", quality=94, subsampling=0)
    print(f"Contact sheet ready: {args.output}")


def upload_file(path: Path) -> tuple[str, str]:
    import requests

    servers_api = "https://api.gofile.io/servers"
    auto_endpoint = "https://upload.gofile.io/uploadfile"
    selected, note = "", ""
    try:
        response = requests.get(servers_api, timeout=25)
        response.raise_for_status()
        data = response.json()
        servers = data.get("data", {}).get("servers", [])
        if data.get("status") == "ok" and servers:
            first = servers[0]
            server_name = first.get("name") if isinstance(first, dict) else str(first)
            host = server_name if ".gofile.io" in server_name else f"{server_name}.gofile.io"
            selected = f"https://{host}/uploadFile"
            note = f"Dynamic server selected from {servers_api}: {host}"
        else:
            note = f"{servers_api} returned no available server list; using GoFile automatic upload."
    except Exception as exc:
        note = f"Dynamic server discovery error: {exc!r}; using GoFile automatic upload."
    endpoint = selected or auto_endpoint
    last_error: Exception | None = None
    attempts = [(endpoint, 4)] + ([(auto_endpoint, 3)] if selected else [])
    for target, retry_count in attempts:
        for attempt in range(1, retry_count + 1):
            try:
                with path.open("rb") as handle:
                    response = requests.post(
                        target, files={"file": (path.name, handle, "application/octet-stream")},
                        timeout=(45, 1800),
                    )
                response.raise_for_status()
                result = response.json()
                link = result.get("data", {}).get("downloadPage")
                if result.get("status") != "ok" or not link:
                    raise RuntimeError(f"GoFile returned non-success response: {result}")
                print(f"GoFile route: {note}")
                print(f"GoFile uploaded {path.name}: {link}")
                return str(link), note
            except Exception as exc:
                last_error = exc
                print(f"GoFile upload retry {attempt}/{retry_count}: {exc!r}", file=sys.stderr)
                if attempt < retry_count:
                    time.sleep(2 ** attempt)
    raise RuntimeError(f"GoFile upload failed after retries: {last_error!r}")


def upload(args: argparse.Namespace) -> None:
    url, route = upload_file(Path(args.file))
    result = {"file": Path(args.file).name, "download_url": url, "route": route}
    Path(args.json_out).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


def qa(args: argparse.Namespace) -> None:
    metadata = ffprobe(Path(args.video))
    streams = metadata.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video is None or audio is None:
        raise RuntimeError("MP4 is missing video or audio stream.")
    checks = {
        "resolution": (int(video.get("width", 0)), int(video.get("height", 0))) == (args.width, args.height),
        "fps": video.get("avg_frame_rate") == "24/1",
        "pixel_format": video.get("pix_fmt") == "yuv420p",
        "h264": video.get("codec_name") == "h264",
        "bt709_primaries": video.get("color_primaries") == "bt709",
        "bt709_transfer": video.get("color_transfer") == "bt709",
        "bt709_matrix": video.get("color_space") == "bt709",
        "aac": audio.get("codec_name") == "aac",
        "48khz": int(audio.get("sample_rate", 0)) == 48000,
        "stereo": int(audio.get("channels", 0)) == 2,
    }
    vdur = float(video.get("duration", metadata.get("format", {}).get("duration", 0)))
    adur = float(audio.get("duration", metadata.get("format", {}).get("duration", 0)))
    checks["duration"] = abs(vdur - args.duration) <= 0.08
    checks["audio_sync"] = abs(vdur - adur) <= 0.08
    print(json.dumps({"video": video, "audio": audio, "checks": checks,
                      "video_duration": vdur, "audio_duration": adur}, indent=2))
    if not all(checks.values()):
        raise RuntimeError(f"ffprobe QA failed: {[key for key, value in checks.items() if not value]}")


def host_main() -> None:
    parser = argparse.ArgumentParser()
    subs = parser.add_subparsers(dest="action", required=True)
    p = subs.add_parser("prepare")
    p.add_argument("--image", required=True)
    p.add_argument("--audio", required=True)
    p.add_argument("--out-dir", required=True)
    p.set_defaults(func=prepare)
    p = subs.add_parser("extract-keys")
    p.add_argument("--frames-dir", required=True)
    p.add_argument("--key-dir", required=True)
    p.add_argument("--total-frames", type=int, required=True)
    p.add_argument("--start-frame", type=int, required=True)
    p.add_argument("--end-frame", type=int, required=True)
    p.set_defaults(func=extract_keys)
    p = subs.add_parser("contact-sheet")
    p.add_argument("--key-dir", required=True)
    p.add_argument("--output", required=True)
    p.set_defaults(func=contact_sheet)
    p = subs.add_parser("upload")
    p.add_argument("--file", required=True)
    p.add_argument("--json-out", required=True)
    p.set_defaults(func=upload)
    p = subs.add_parser("qa")
    p.add_argument("--video", required=True)
    p.add_argument("--width", type=int, required=True)
    p.add_argument("--height", type=int, required=True)
    p.add_argument("--duration", type=float, required=True)
    p.set_defaults(func=qa)
    parsed = parser.parse_args()
    parsed.func(parsed)


def blender_main() -> None:
    import bpy
    from mathutils import Vector

    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke-test", action="store_true")
    parser.add_argument("--render-part", action="store_true")
    parser.add_argument("--theatre-plate", required=True)
    parser.add_argument("--beat-grid", required=True)
    parser.add_argument("--font", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--mode", choices=["preview_10pct", "final_4k"], default="preview_10pct")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=540)
    parser.add_argument("--start-frame", type=int, default=1)
    parser.add_argument("--end-frame", type=int, default=480)
    args = parser.parse_args(argv)
    score = json.loads(Path(args.beat_grid).read_text(encoding="utf-8"))
    total = int(score["total_frames"])
    start, end = 1, total
    if args.render_part:
        start, end = args.start_frame, args.end_frame
        if not 1 <= start <= end <= total:
            raise ValueError("Invalid matrix frame range.")
    if args.smoke_test:
        start = end = min(total, int(round(11.0 * FPS)) + 1)

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 2 if args.smoke_test else (24 if args.mode == "preview_10pct" else 96)
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.015 if args.mode == "final_4k" else 0.03
    scene.cycles.use_persistent_data = True
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 4
    scene.render.resolution_x = args.width
    scene.render.resolution_y = args.height
    scene.render.resolution_percentage = 100
    scene.render.fps = FPS
    scene.render.fps_base = 1.0
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.compression = 8
    scene.render.film_transparent = False
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.6
    scene.render.motion_blur_position = "CENTER"
    scene.render.use_file_extension = True
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0

    world = bpy.data.worlds.new("DEVI | Absolute Black") if not bpy.data.worlds else bpy.data.worlds[0]
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0, 0, 0, 1)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.0
    world.color = (0, 0, 0)

    bpy.ops.object.camera_add(location=(0, -22, 0))
    camera = bpy.context.object
    camera.name = "21:9 CinemaScope Camera"
    camera.rotation_euler = (math.radians(90), 0, 0)
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = 18.0
    scene.camera = camera

    def point_at(obj: Any, target: Vector) -> None:
        obj.rotation_euler = (target - obj.location).to_track_quat("-Z", "Y").to_euler()

    def light(name: str, location: tuple[float, float, float],
              color: tuple[float, float, float], energy: float,
              size: float, thickness: float) -> Any:
        bpy.ops.object.light_add(type="AREA", location=location)
        obj = bpy.context.object
        obj.name = name
        obj.data.energy = energy
        obj.data.color = color
        obj.data.shape = "RECTANGLE"
        obj.data.size = size
        obj.data.size_y = thickness
        point_at(obj, Vector((0, 0, 0)))
        return obj

    light("Overhead | Silver Studio Strip", (-2, -7, 7), (0.74, 0.86, 1.0), 5400, 13, 0.65)
    light("Left | Cyan Rim Strip", (-8, -5, 1), (0.10, 0.62, 1.0), 3800, 11, 0.55)
    light("Right | Chrome Strip", (8, -6, 2), (0.74, 0.88, 1.0), 4700, 11, 0.60)
    light("Low | Blue Recoil Strip", (0, -4, -6), (0.16, 0.42, 0.95), 2400, 10, 0.45)

    def chrome(name: str) -> Any:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        nodes, links = mat.node_tree.nodes, mat.node_tree.links
        nodes.clear()
        out = nodes.new("ShaderNodeOutputMaterial")
        bsdf = nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.inputs["Base Color"].default_value = (0.36, 0.48, 0.60, 1)
        bsdf.inputs["Metallic"].default_value = 1.0
        bsdf.inputs["Roughness"].default_value = 0.19
        anisotropy = bsdf.inputs.get("Anisotropic IOR Level") or bsdf.inputs.get("Anisotropic")
        if anisotropy is not None:
            anisotropy.default_value = 0.82
        coat = bsdf.inputs.get("Coat Weight")
        if coat is not None:
            coat.default_value = 0.24
        wave = nodes.new("ShaderNodeTexWave")
        wave.wave_type = "BANDS"
        wave.bands_direction = "X"
        wave.inputs["Scale"].default_value = 92.0
        wave.inputs["Distortion"].default_value = 1.2
        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = (0.13, 0.13, 0.13, 1)
        ramp.color_ramp.elements[1].color = (0.29, 0.29, 0.29, 1)
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 185
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.16
        bump.inputs["Distance"].default_value = 0.008
        links.new(wave.outputs["Fac"], ramp.inputs["Fac"])
        links.new(ramp.outputs["Color"], bsdf.inputs["Roughness"])
        links.new(noise.outputs["Fac"], bump.inputs["Height"])
        links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
        links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
        return mat

    chrome_mat = chrome("Brushed Titanium | Anisotropic Chrome")
    silver_mat = chrome("Cold Silver | Subtitle")

    def smooth(obj: Any) -> None:
        if obj.animation_data and obj.animation_data.action:
            for curve in obj.animation_data.action.fcurves:
                for point in curve.keyframe_points:
                    point.interpolation = "BEZIER"
                    point.handle_left_type = "AUTO_CLAMPED"
                    point.handle_right_type = "AUTO_CLAMPED"

    def animate(obj: Any, frame: int, loc: tuple[float, float, float],
                scale: float, tilt: float = 0.0) -> None:
        obj.location = loc
        obj.scale = (scale, scale, scale)
        obj.rotation_euler = (math.radians(90), 0, tilt)
        obj.keyframe_insert(data_path="location", frame=frame)
        obj.keyframe_insert(data_path="scale", frame=frame)
        obj.keyframe_insert(data_path="rotation_euler", frame=frame)
        smooth(obj)

    font = bpy.data.fonts.load(args.font)

    def title(body: str, name: str, size: float, mat: Any,
              first: int, last: int, x0: float, x1: float, z: float,
              big: float = 2.6, settle: float = 1.0,
              slam: int | None = None) -> Any:
        curve = bpy.data.curves.new(name, "FONT")
        curve.body = body
        curve.font = font
        curve.size = size
        curve.extrude = 0.34
        curve.bevel_depth = 0.028
        curve.bevel_resolution = 6
        curve.resolution_u = 16
        curve.align_x = "CENTER"
        curve.space_character = 1.08
        obj = bpy.data.objects.new(name, curve)
        bpy.context.collection.objects.link(obj)
        curve.materials.append(mat)
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.convert(target="MESH")
        obj = bpy.context.object
        obj.select_set(False)
        for vertex in obj.data.vertices:
            vertex.co.x += 0.16 * vertex.co.y
        hidden = 0.001
        animate(obj, max(1, first - 10), (x0, -2, z), hidden, math.radians(-9))
        animate(obj, first, (x0, -2, z), big, math.radians(-9))
        animate(obj, min(last - 3, first + 12), (x1, -2, z), settle)
        if slam is not None and first < slam < last - 3:
            animate(obj, slam - 2, (x1, -2, z), settle)
            animate(obj, slam, (x1, -2, z - 0.1), settle * 1.06, math.radians(1.5))
            animate(obj, slam + 4, (x1, -2, z), settle)
        animate(obj, last - 7, (x1, -2, z), settle)
        animate(obj, last, (x1 + 0.8, -2, z), hidden, math.radians(6))
        return obj

    beat_frames = [
        max(1, min(total, round(float(t) * FPS) + 1))
        for t in score.get("beat_timestamps_seconds", [])
    ]

    def beat(seconds: float) -> int:
        target = round(seconds * FPS) + 1
        return min(beat_frames, key=lambda frame: abs(frame - target)) if beat_frames else target

    act3_start, creator_start = beat(11.0), beat(16.6)
    title("WELCOME TO", "ACT 1 | WELCOME TO", 2.65, chrome_mat,
          1, beat(4.3), -5.2, 0, 0.65, 2.7, 1.0)
    title("DEVI", "ACT 2 | DEVI", 3.3, chrome_mat,
          beat(3.5), beat(8.9), -5.4, 0, 0.85, 3.0, 1.05)
    bass_drop_frame = int(score.get("bass_drop_frame", beat(5.7)))
    bass_drop_beat = min(beat_frames, key=lambda frame: abs(frame - bass_drop_frame)) if beat_frames else beat(5.7)
    title("70", "ACT 2 | 70", 4.0, chrome_mat,
          beat(5.1), beat(10.2), 4.5, 0, -0.10, 2.8, 1.04, bass_drop_beat)
    title("MM", "ACT 2 | MM", 3.7, chrome_mat,
          beat(7.1), beat(11.0), -4.5, 0, -0.95, 2.7, 1.0, beat(7.6))
    title("RTC X ROADS • HYDERABAD", "ACT 2 | LOCATION", 0.73, silver_mat,
          beat(8.1), beat(11.0), 0, 0, -2.35, 1.25, 1.0)

    # The processed plate is derived from the exact protected photo; source stays untouched.
    photo = bpy.data.images.load(args.theatre_plate, check_existing=False)
    plate_mat = bpy.data.materials.new("ACT 3 | Storm Theatre Photo")
    plate_mat.use_nodes = True
    nodes, links = plate_mat.node_tree.nodes, plate_mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = photo
    tex_coords = nodes.new("ShaderNodeTexCoord")
    links.new(tex_coords.outputs["UV"], tex.inputs["Vector"])
    links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    emission = bsdf.inputs.get("Emission Color")
    emission_strength = bsdf.inputs.get("Emission Strength")
    if emission is not None:
        links.new(tex.outputs["Color"], emission)
    if emission_strength is not None:
        emission_strength.default_value = 0.15
    bsdf.inputs["Roughness"].default_value = 0.92
    mesh = bpy.data.meshes.new("21:9 Theatre Plate")
    mesh.from_pydata(
        [(-9, 3.2, -3.8), (9, 3.2, -3.8), (9, 3.2, 3.8), (-9, 3.2, 3.8)],
        [], [(0, 1, 2, 3)],
    )
    uv = mesh.uv_layers.new(name="UVMap")
    uv_coords = [(0, 0), (1, 0), (1, 1), (0, 1)]
    for loop in mesh.loops:
        uv.data[loop.index].uv = uv_coords[loop.vertex_index]
    plane = bpy.data.objects.new("ACT 3 | Exact Theatre Photo", mesh)
    bpy.context.collection.objects.link(plane)
    mesh.materials.append(plate_mat)
    for frame, scale in ((1, 0.001), (act3_start, 1.0),
                         (min(total, act3_start + 85), 1.055),
                         (max(act3_start + 86, creator_start - 3), 1.055),
                         (creator_start, 0.001)):
        plane.scale = (scale, scale, scale)
        plane.keyframe_insert(data_path="scale", frame=frame)
    smooth(plane)

    def emission_mat(name: str, color: tuple[float, float, float, float],
                     strength: float) -> Any:
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        mat.node_tree.nodes.clear()
        out = mat.node_tree.nodes.new("ShaderNodeOutputMaterial")
        emit = mat.node_tree.nodes.new("ShaderNodeEmission")
        emit.inputs["Color"].default_value = color
        emit.inputs["Strength"].default_value = strength
        mat.node_tree.links.new(emit.outputs["Emission"], out.inputs["Surface"])
        return mat

    lightning_mat = emission_mat("Electric | White-Cyan", (0.62, 0.88, 1, 1), 22)
    rng = random.Random(70070)

    def lightning(name: str, coords: list[tuple[float, float, float]]) -> Any:
        data = bpy.data.curves.new(name, "CURVE")
        data.dimensions = "3D"
        data.bevel_depth = 0.026
        data.bevel_resolution = 4
        line = data.splines.new("POLY")
        line.points.add(len(coords) - 1)
        for point, coord in zip(line.points, coords):
            point.co = (*coord, 1)
        obj = bpy.data.objects.new(name, data)
        bpy.context.collection.objects.link(obj)
        data.materials.append(lightning_mat)
        obj.location.y = -1.5
        for frame, scale in ((max(1, beat(10.7) - 4), 0.001),
                             (beat(10.7), 1.0),
                             (min(total, beat(10.7) + 3), 1.0),
                             (min(total, beat(10.7) + 8), 0.001)):
            obj.scale = (scale, scale, scale)
            obj.keyframe_insert(data_path="scale", frame=frame)
        smooth(obj)
        return obj

    trunk = []
    for index in range(17):
        x = -7 + index * 0.88
        z = 3.15 - index / 16 * 2.2 + rng.uniform(-0.32, 0.32)
        trunk.append((x, -1.45, z))
    lightning("ACT 2-3 | Main Branching Bolt", trunk)
    for branch_index in (4, 8, 12):
        origin = trunk[branch_index]
        branch = [origin]
        direction = -1 if branch_index % 2 else 1
        for segment in range(1, 6):
            branch.append((origin[0] + direction * segment * 0.34,
                           -1.4, origin[2] - segment * 0.31 + rng.uniform(-0.08, 0.08)))
        lightning(f"ACT 2-3 | Bolt Branch {branch_index}", branch)

    flash = light("ACT 3 | Beat Lightning Facade Flash", (0, -2, 4.5),
                  (0.40, 0.78, 1.0), 0, 15, 7)
    for when in (11.7, 13.2, 14.8, 17.0):
        frame = beat(when)
        for key_frame, intensity in ((max(1, frame - 2), 0),
                                     (frame, 6200),
                                     (min(total, frame + 2), 0)):
            flash.data.energy = intensity
            flash.data.keyframe_insert(data_path="energy", frame=key_frame)

    ember = emission_mat("Directional Embers", (1, 0.22, 0.035, 1), 2.2)
    for index in range(22):
        x, z, length = rng.uniform(-8.2, 8.2), rng.uniform(-3.2, 3.2), rng.uniform(0.10, 0.28)
        bpy.ops.mesh.primitive_cube_add(size=1, location=(x, -1.9, z))
        spark = bpy.context.object
        spark.name = f"Directional Ember {index + 1:02d}"
        spark.dimensions = (0.012, 0.012, length)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        spark.data.materials.append(ember)
        for frame, scale in ((1, 0.001), (beat(8.8), 1.0),
                             (creator_start, 0.001)):
            spark.scale = (scale, scale, scale)
            spark.keyframe_insert(data_path="scale", frame=frame)
        spark.location.x = x + rng.uniform(0.7, 2.0)
        spark.location.z = z + rng.uniform(0.3, 0.9)
        spark.keyframe_insert(data_path="location", frame=beat(10.1))
        smooth(spark)

    # Act 4 creator credit follows the theatre reveal; spelling is exact.
    title("mr__vikky_07", "ACT 4 | mr__vikky_07", 1.72, chrome_mat,
          creator_start, total, 0, 0, 0, 2.2, 1.0, beat(17.1))
    title("EDIT • VFX", "ACT 4 | Creator Caption", 0.62, silver_mat,
          creator_start, total, 0, 0, 1.45, 1.45, 1.0)

    # Act 3 camera push-in/settle, then beat-synced micro recoil on X/Z only.
    camera.location = (0.0, -22.0, 0.0)
    camera.keyframe_insert(data_path="location", frame=act3_start)
    camera.location = (0.0, -20.6, 0.0)
    camera.keyframe_insert(data_path="location", frame=min(total, act3_start + 28))
    camera.location = (0.0, -19.7, 0.0)
    camera.keyframe_insert(data_path="location", frame=min(total, act3_start + 78))
    camera.location = (0.0, -19.7, 0.0)
    camera.keyframe_insert(data_path="location", frame=max(act3_start + 79, creator_start - 4))
    camera.location = (0.0, -22.0, 0.0)
    camera.keyframe_insert(data_path="location", frame=creator_start)
    camera.data.ortho_scale = 18.0
    camera.data.keyframe_insert(data_path="ortho_scale", frame=act3_start)
    camera.data.ortho_scale = 16.2
    camera.data.keyframe_insert(data_path="ortho_scale", frame=min(total, act3_start + 28))
    camera.data.ortho_scale = 15.5
    camera.data.keyframe_insert(data_path="ortho_scale", frame=min(total, act3_start + 78))
    camera.data.ortho_scale = 15.5
    camera.data.keyframe_insert(data_path="ortho_scale", frame=max(act3_start + 79, creator_start - 4))
    camera.data.ortho_scale = 18.0
    camera.data.keyframe_insert(data_path="ortho_scale", frame=creator_start)
    for frame in beat_frames:
        if 30 < frame < total - 12:
            camera.location.x = rng.uniform(-0.035, 0.035)
            camera.keyframe_insert(data_path="location", index=0, frame=frame)
            camera.location.z = rng.uniform(-0.026, 0.026)
            camera.keyframe_insert(data_path="location", index=2, frame=frame)
            camera.location.x = 0.0
            camera.keyframe_insert(data_path="location", index=0, frame=min(total, frame + 2))
            camera.location.z = 0.0
            camera.keyframe_insert(data_path="location", index=2, frame=min(total, frame + 2))
    smooth(camera)

    scene.use_nodes = True
    scene.render.use_compositing = True
    tree = scene.node_tree
    tree.nodes.clear()
    layers = tree.nodes.new("CompositorNodeRLayers")
    balance = tree.nodes.new("CompositorNodeColorBalance")
    balance.correction_method = "LIFT_GAMMA_GAIN"
    balance.lift = (0.985, 0.995, 1.015)
    balance.gamma = (1.0, 1.005, 1.02)
    balance.gain = (1.035, 1.055, 1.08)
    glow = tree.nodes.new("CompositorNodeGlare")
    glow.glare_type = "FOG_GLOW"
    glow.quality = "HIGH"
    glow.threshold = 1.5
    rgb_hit = tree.nodes.new("CompositorNodeLensdist")
    rgb_hit.distortion_type = "HORIZONTAL"
    rgb_hit.inputs["Distortion"].default_value = 0.0
    rgb_hit.inputs["Dispersion"].default_value = 0.0
    for frame, amount in ((max(1, lightning_frame - 1), 0.0),
                          (lightning_frame, 0.035),
                          (min(total, lightning_frame + 2), 0.0)):
        rgb_hit.inputs["Dispersion"].default_value = amount
        rgb_hit.inputs["Dispersion"].keyframe_insert(data_path="default_value", frame=frame)
    streaks = tree.nodes.new("CompositorNodeGlare")
    streaks.glare_type = "STREAKS"
    streaks.quality = "HIGH"
    streaks.threshold = 3.8
    streaks.streaks = 4
    composite = tree.nodes.new("CompositorNodeComposite")
    tree.links.new(layers.outputs["Image"], balance.inputs["Image"])
    tree.links.new(balance.outputs["Image"], glow.inputs["Image"])
    tree.links.new(glow.outputs["Image"], rgb_hit.inputs["Image"])
    tree.links.new(rgb_hit.outputs["Image"], streaks.inputs["Image"])
    tree.links.new(streaks.outputs["Image"], composite.inputs["Image"])

    for action in bpy.data.actions:
        for fcurve in action.fcurves:
            for point in fcurve.keyframe_points:
                point.interpolation = "BEZIER"
                point.handle_left_type = "AUTO_CLAMPED"
                point.handle_right_type = "AUTO_CLAMPED"

    out = Path(args.output_dir)
    frames_dir = out / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    scene.frame_start = 1
    scene.frame_end = total
    scene.render.filepath = str(frames_dir / "frame_")
    if args.smoke_test:
        scene.render.resolution_percentage = 10
        scene.cycles.samples = 2
        scene.render.filepath = str(out / "preflight_smoke_")
        scene.frame_set(start)
        bpy.ops.render.render(write_still=True)
        smoke = out / f"preflight_smoke_{start:04d}.png"
        if not smoke.is_file():
            raise RuntimeError("One-frame Cycles/OIDN/compositor smoke output is missing.")
        print(f"BLENDER_4_5_CYCLES_OIDN_COMPOSITOR_SMOKE_OK {smoke}")
        return

    for frame in range(start, end + 1):
        scene.frame_set(frame)
        bpy.ops.render.render(write_still=True)
        if frame == start or frame == end or frame % 10 == 0:
            print(f"DEVI_RENDER_PROGRESS frame={frame}/{total}")


if __name__ == "__main__":
    if os.environ.get("DEVI_BLENDER_ENTRY") == "1":
        blender_main()
    else:
        host_main()
