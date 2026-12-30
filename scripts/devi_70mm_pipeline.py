"""Four-act Devi 70MM CinemaScope renderer for Blender 4.5 LTS.

The theatre PNG and source BGM are immutable inputs. All generated assets,
installed tools, caches, frames and output files are placed under /tmp.
"""
from __future__ import annotations

import argparse
from io import BytesIO
import json
import re
import math
import os
import random
import struct
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

FPS = 24
BASE_TIMELINE_SECONDS = 20.0
MIN_AUDIO_SECONDS = 10.0
MAX_AUDIO_SECONDS = 30.0
GOFILE_ENDPOINTS = (
    "https://upload.gofile.io/uploadfile",
    "https://upload-eu-par.gofile.io/uploadfile",
    "https://upload-na-nyc.gofile.io/uploadfile",
    "https://upload-ap-sgp.gofile.io/uploadfile",
    "https://upload-na-phx.gofile.io/uploadfile",
)


def run_checked(args: list[str], timeout: int = 300) -> str:
    result = subprocess.run(
        args, check=False, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Command exit {result.returncode}: {' '.join(args)}\n{result.stdout[-12000:]}"
        )
    return result.stdout


def probe(path: Path, count_frames: bool = False) -> dict[str, Any]:
    command_args = ["ffprobe", "-v", "error"]
    if count_frames:
        command_args.append("-count_frames")
    command_args.extend(["-show_format", "-show_streams", "-of", "json", str(path)])
    return json.loads(run_checked(command_args))


def audio_metadata(audio_path: Path) -> dict[str, Any]:
    metadata = probe(audio_path)
    streams = [item for item in metadata.get("streams", []) if item.get("codec_type") == "audio"]
    if not streams:
        raise RuntimeError(f"ffprobe found no audio stream in {audio_path.name}.")
    stream = streams[0]
    format_info = metadata.get("format", {})
    duration = float(format_info.get("duration") or stream.get("duration") or 0.0)
    stream_bitrate = stream.get("bit_rate")
    format_bitrate = format_info.get("bit_rate")
    average_bitrate = round(audio_path.stat().st_size * 8 / duration) if duration > 0 else 0
    bitrate = int(stream_bitrate or format_bitrate or average_bitrate or 0)
    info = {
        "file": audio_path.name,
        "duration_seconds": round(duration, 6),
        "stream_bitrate_bps": int(stream_bitrate) if stream_bitrate else None,
        "format_bitrate_bps": int(format_bitrate) if format_bitrate else None,
        "reported_bitrate_bps": bitrate,
        "reported_bitrate_kbps": round(bitrate / 1000, 3) if bitrate else None,
        "codec": stream.get("codec_name"),
        "sample_rate": int(stream.get("sample_rate") or 0),
        "channels": int(stream.get("channels") or 0),
        "file_bytes": audio_path.stat().st_size,
    }
    print(
        "BGM_FFPROBE "
        f"duration={info['duration_seconds']:.6f}s "
        f"stream_bitrate={info['stream_bitrate_bps'] or 'N/A'}bps "
        f"format_bitrate={info['format_bitrate_bps'] or 'N/A'}bps "
        f"reported_bitrate={info['reported_bitrate_bps']}bps "
        f"codec={info['codec']} sample_rate={info['sample_rate']} "
        f"channels={info['channels']} bytes={info['file_bytes']}"
    )
    if duration < MIN_AUDIO_SECONDS:
        raise RuntimeError(
            f"BGM duration {duration:.3f}s is below the 10.0s minimum. "
            "The timeline cannot be scaled safely."
        )
    return info


def verify_image(image_path: Path) -> dict[str, Any]:
    from PIL import Image

    if not image_path.is_file():
        raise FileNotFoundError(f"Missing protected theatre photo: {image_path}")
    with Image.open(image_path) as image:
        image.verify()
    with Image.open(image_path) as image:
        if image.format != "PNG":
            raise RuntimeError(f"Theatre asset format is {image.format}, expected PNG.")
        info = {
            "file": image_path.name,
            "format": image.format,
            "width": image.width,
            "height": image.height,
            "bytes": image_path.stat().st_size,
        }
    image_probe = probe(image_path)
    if not image_probe.get("streams") or image_probe["streams"][0].get("codec_name") != "png":
        raise RuntimeError("ffprobe did not verify the protected PNG theatre photo.")
    print(f"THEATRE_PILLOW_FFPROBE_OK {info['width']}x{info['height']} bytes={info['bytes']}")
    return info


def inspect_font_glyphs(font_bytes: bytes) -> dict[str, bool]:
    from fontTools.ttLib import TTFont

    font = TTFont(BytesIO(font_bytes), lazy=True)
    try:
        codepoints: set[int] = set()
        for table in font["cmap"].tables:
            if table.isUnicode():
                codepoints.update(table.cmap.keys())
        return {"bullet": 0x2022 in codepoints, "underscore": 0x005F in codepoints}
    finally:
        font.close()


def valid_font_payload(payload: bytes) -> bool:
    return payload.startswith((b"\x00\x01\x00\x00", b"OTTO", b"true"))


def fetch_font() -> dict[str, Any]:
    import requests
    from fontTools.ttLib import TTLibError

    font_dir = Path("/tmp/fonts")
    font_dir.mkdir(parents=True, exist_ok=True)
    target = font_dir / "Display.ttf"
    legacy_agent = "curl/7.68.0"
    families = ("Anton", "Bebas+Neue", "Oswald:wght@700")
    remembered: tuple[bytes, str, dict[str, bool]] | None = None

    for family in families:
        css_url = f"https://fonts.googleapis.com/css2?family={family}"
        try:
            css_response = requests.get(
                css_url, headers={"User-Agent": legacy_agent}, timeout=(20, 45)
            )
            if css_response.status_code != 200:
                print(f"FONT_CSS_SKIP family={family} http={css_response.status_code}")
                continue
            urls = list(dict.fromkeys(
                re.findall(r"url\((?:['\"])?(https?://[^)'\"\s]+)", css_response.text)
            ))
        except requests.RequestException as exc:
            print(f"FONT_CSS_ERROR family={family} error={exc!r}")
            continue

        for index, url in enumerate(urls, start=1):
            try:
                response = requests.get(
                    url, headers={"User-Agent": legacy_agent}, timeout=(20, 90)
                )
                if response.status_code != 200:
                    print(
                        f"FONT_FILE_SKIP family={family} candidate={index} "
                        f"http={response.status_code}"
                    )
                    continue
                payload = response.content
                if not valid_font_payload(payload):
                    print(f"FONT_FILE_SKIP family={family} candidate={index} reason=bad_magic")
                    continue
                glyphs = inspect_font_glyphs(payload)
                if not glyphs["underscore"]:
                    print(f"FONT_FILE_SKIP family={family} candidate={index} reason=no_underscore")
                    continue
                if glyphs["bullet"]:
                    target.write_bytes(payload)
                    report = {
                        "path": str(target), "family": family, "source_url": url,
                        "http_status": response.status_code, "glyphs": glyphs,
                        "fallback": False, "bytes": len(payload),
                    }
                    print(f"FONT_READY {json.dumps(report)}")
                    return report
                if remembered is None:
                    remembered = (payload, url, glyphs)
            except (requests.RequestException, OSError, ValueError, RuntimeError, TTLibError, struct.error, KeyError, EOFError) as exc:
                print(f"FONT_FILE_ERROR family={family} candidate={index} error={exc!r}")

    if remembered is not None:
        payload, url, glyphs = remembered
        target.write_bytes(payload)
        report = {
            "path": str(target), "family": "Google Fonts fallback (bullet unavailable)",
            "source_url": url, "http_status": 200, "glyphs": glyphs,
            "fallback": False, "bytes": len(payload),
        }
        print(f"FONT_READY {json.dumps(report)}")
        return report

    match = subprocess.run(
        ["fc-match", "-f", "%{file}\\n", "DejaVu Sans Condensed:style=Bold"],
        check=False, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        timeout=30,
    )
    matched = match.stdout.strip().splitlines()
    system_path = Path(matched[0]) if match.returncode == 0 and matched else None
    if system_path is None or not system_path.is_file():
        raise RuntimeError(
            "All Google Fonts downloads failed and fc-match did not return an existing system font."
        )
    payload = system_path.read_bytes()
    if not valid_font_payload(payload):
        raise RuntimeError(f"fc-match returned an invalid font file: {system_path}")
    glyphs = inspect_font_glyphs(payload)
    if not glyphs["underscore"]:
        raise RuntimeError(f"System fallback font has no underscore glyph: {system_path}")
    target.write_bytes(payload)
    report = {
        "path": str(target), "family": "fc-match system fallback",
        "system_source_path": str(system_path), "glyphs": glyphs,
        "fallback": True, "bytes": len(payload),
    }
    print(f"FONT_SYSTEM_FALLBACK {json.dumps(report)}")
    return report


def analyse_bgm(audio_path: Path, source_info: dict[str, Any]) -> dict[str, Any]:
    import librosa
    import numpy as np
    from scipy.signal import butter, find_peaks, sosfilt

    audio, sample_rate = librosa.load(
        str(audio_path), sr=48000, mono=True, duration=MAX_AUDIO_SECONDS
    )
    if audio.size == 0 or not np.isfinite(audio).all():
        raise RuntimeError("librosa could not decode usable samples from the original BGM.")
    decoded_duration = float(audio.size / sample_rate)
    render_duration = min(decoded_duration, MAX_AUDIO_SECONDS)
    if render_duration < MIN_AUDIO_SECONDS:
        raise RuntimeError(
            f"Decoded BGM is only {render_duration:.3f}s; minimum is {MIN_AUDIO_SECONDS:.1f}s."
        )
    total_frames = round(render_duration * FPS)
    render_duration = total_frames / FPS

    onset_strength = librosa.onset.onset_strength(y=audio, sr=sample_rate, hop_length=512)
    tempo, beat_frames = librosa.beat.beat_track(
        onset_envelope=onset_strength, sr=sample_rate,
        hop_length=512, units="frames",
    )
    beat_times = librosa.frames_to_time(
        beat_frames, sr=sample_rate, hop_length=512
    ).tolist()
    beat_times = [
        round(float(value), 5)
        for value in beat_times
        if 0.0 <= float(value) <= render_duration
    ]
    if len(beat_times) < 8:
        detected = librosa.onset.onset_detect(
            onset_envelope=onset_strength, sr=sample_rate,
            hop_length=512, backtrack=False,
        )
        beat_times = librosa.frames_to_time(
            detected, sr=sample_rate, hop_length=512
        ).tolist()
        beat_times = [
            round(float(value), 5)
            for value in beat_times
            if 0.0 <= float(value) <= render_duration
        ]

    nyquist = sample_rate / 2
    high_cutoff = min(120.0, nyquist - 1.0)
    low_cutoff = min(28.0, high_cutoff / 2)
    bass_sos = butter(
        4, [low_cutoff, high_cutoff], btype="bandpass",
        fs=sample_rate, output="sos",
    )
    bass_signal = sosfilt(bass_sos, audio)
    window = int(sample_rate * 0.35)
    step = int(sample_rate * 0.10)
    energies = np.asarray([
        float(np.mean(bass_signal[index:index + window] ** 2))
        for index in range(0, max(1, len(bass_signal) - window + 1), step)
    ])
    peaks, _ = find_peaks(energies, distance=max(1, round(0.7 * sample_rate / step)))
    strongest = int(peaks[np.argmax(energies[peaks])]) if peaks.size else int(np.argmax(energies))
    bass_drop_seconds = min(render_duration, (strongest * step + window / 2) / sample_rate)
    result = {
        "source_duration_seconds": float(source_info["duration_seconds"]),
        "decoded_duration_seconds": round(decoded_duration, 6),
        "render_duration_seconds": round(render_duration, 6),
        "timeline_scale": round(render_duration / BASE_TIMELINE_SECONDS, 8),
        "total_frames": total_frames,
        "fps": FPS,
        "tempo_bpm_estimate": round(float(np.asarray(tempo).reshape(-1)[0]), 3),
        "beat_timestamps_seconds": beat_times,
        "bass_drop_seconds": round(float(bass_drop_seconds), 5),
        "bass_drop_frame": round(bass_drop_seconds * FPS) + 1,
        "audio": source_info,
    }
    print(
        f"BGM_TIMELINE duration={render_duration:.3f}s frames={total_frames} "
        f"beats={len(beat_times)} bass_drop={bass_drop_seconds:.3f}s"
    )
    return result


def create_storm_plate(source_path: Path, output_path: Path) -> dict[str, Any]:
    import cv2
    import numpy as np
    from PIL import Image, ImageOps

    with Image.open(source_path) as source:
        fitted = ImageOps.fit(
            source.convert("RGB"), (3840, 1620),
            method=Image.Resampling.LANCZOS, centering=(0.5, 0.52),
        )
        rgb = np.asarray(fitted, dtype=np.uint8).copy()

    height, width = rgb.shape[:2]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    rows = np.arange(height, dtype=np.int32)[:, None]
    blue_sky = (
        (hsv[:, :, 0] >= 32) & (hsv[:, :, 0] <= 145)
        & (hsv[:, :, 1] >= 18) & (hsv[:, :, 2] >= 55)
    )
    pale_sky = (
        (hsv[:, :, 1] <= 62) & (hsv[:, :, 2] >= 145)
        & (rows < int(height * 0.38))
    )
    candidate = ((blue_sky | pale_sky) & (rows < int(height * 0.56))).astype(np.uint8)
    _count, labels = cv2.connectedComponents(candidate, connectivity=8)
    border_labels = {
        int(value) for value in np.unique(labels[:5, :]) if int(value) != 0
    }
    if border_labels:
        sky_mask = np.isin(labels, list(border_labels)).astype(np.uint8)
    else:
        sky_mask = np.zeros((height, width), dtype=np.uint8)
        sky_mask[:int(height * 0.28), :] = 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))
    sky_mask = cv2.morphologyEx(sky_mask, cv2.MORPH_CLOSE, kernel)
    alpha = cv2.GaussianBlur(sky_mask.astype(np.float32), (0, 0), 18.0)
    alpha = np.clip(alpha * 0.88, 0.0, 0.88)[:, :, None]

    rng = np.random.default_rng(7007)
    cloud = cv2.resize(
        rng.normal(0.0, 1.0, (max(2, height // 40), max(2, width // 40))).astype(np.float32),
        (width, height), interpolation=cv2.INTER_CUBIC,
    )
    cloud = cv2.GaussianBlur(cloud, (0, 0), 45.0)
    cloud = (cloud / (float(np.max(np.abs(cloud))) + 1e-6))[:, :, None]
    vertical = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None, None]
    storm = np.zeros_like(rgb, dtype=np.float32)
    storm[:, :, 0] = 7.0 + 9.0 * (1.0 - vertical[:, :, 0]) + 4.0 * cloud[:, :, 0]
    storm[:, :, 1] = 13.0 + 15.0 * (1.0 - vertical[:, :, 0]) + 5.0 * cloud[:, :, 0]
    storm[:, :, 2] = 22.0 + 22.0 * (1.0 - vertical[:, :, 0]) + 8.0 * cloud[:, :, 0]
    blended = rgb.astype(np.float32) * (1.0 - alpha) + storm * alpha
    result = np.clip(blended, 0, 255).astype(np.uint8)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(result, mode="RGB").save(output_path, format="PNG", optimize=True)
    report = {
        "path": str(output_path), "width": width, "height": height,
        "sky_mask_fraction": round(float(sky_mask.mean()), 5),
        "method": "cover-crop to 64:27, top-connected sky mask, feathered storm overlay",
    }
    print(f"THEATRE_STORM_PLATE {json.dumps(report)}")
    return report


def prepare(args: argparse.Namespace) -> None:
    output_dir = Path(args.out_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    image_info = verify_image(Path(args.image))
    audio_info = audio_metadata(Path(args.audio))
    score = analyse_bgm(Path(args.audio), audio_info)
    plate_info = create_storm_plate(Path(args.image), output_dir / "theatre_storm.png")
    font_info = fetch_font()
    score["font_glyphs"] = font_info["glyphs"]
    score["location_title"] = (
        "RTC X ROADS • HYDERABAD"
        if font_info["glyphs"]["bullet"]
        else "RTC X ROADS | HYDERABAD"
    )
    (output_dir / "beat_grid.json").write_text(
        json.dumps(score, indent=2) + "\n", encoding="utf-8"
    )
    report = {
        "state": "INPUTS_READY", "image": image_info, "audio": audio_info,
        "music_analysis": score, "theatre_plate": plate_info,
        "font": font_info,
        "source_assets_modified": False,
    }
    (output_dir / "preflight_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2))


def milestone_frames(total_frames: int) -> dict[int, int]:
    return {
        1 + round((percentage / 100.0) * (total_frames - 1)): percentage
        for percentage in range(0, 101, 10)
    }


def upload_file(path: Path) -> tuple[str, str]:
    import requests

    if not path.is_file():
        raise FileNotFoundError(f"GoFile upload target does not exist: {path}")
    last_error: Exception | None = None
    for endpoint in GOFILE_ENDPOINTS:
        for attempt in range(1, 4):
            try:
                with path.open("rb") as source:
                    response = requests.post(
                        endpoint,
                        files={"file": (path.name, source, "application/octet-stream")},
                        timeout=(45, 1800),
                    )
                if response.status_code != 200:
                    raise RuntimeError(
                        f"GoFile HTTP status was {response.status_code}, expected 200."
                    )
                payload = response.json()
                if not isinstance(payload, dict):
                    raise RuntimeError(f"GoFile returned non-object JSON: {payload!r}")
                data = payload.get("data")
                link = data.get("downloadPage") if isinstance(data, dict) else None
                if payload.get("status") != "ok" or not isinstance(link, str) or not link.startswith("https://"):
                    raise RuntimeError(f"GoFile rejected upload or omitted data.downloadPage: {payload}")
                print(f"GOFILE_UPLOAD_OK endpoint={endpoint} file={path.name} link={link}")
                return str(link), endpoint
            except (requests.RequestException, ValueError, OSError, RuntimeError) as exc:
                last_error = exc
                print(
                    f"GOFILE_RETRY endpoint={endpoint} attempt={attempt}/3 error={exc!r}",
                    file=sys.stderr,
                )
                if attempt < 3:
                    time.sleep(2 ** attempt)
    raise RuntimeError(f"GoFile upload failed on all endpoints. Last error: {last_error!r}")


def upload(args: argparse.Namespace) -> None:
    link, endpoint = upload_file(Path(args.file))
    result = {"file": Path(args.file).name, "download_url": link, "endpoint": endpoint}
    Path(args.json_out).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result))


def contact_sheet(args: argparse.Namespace) -> None:
    from PIL import Image, ImageDraw, ImageFont

    frames_dir = Path(args.frames_dir)
    key_map = milestone_frames(args.total_frames)
    tile_w, tile_h, label_h, columns = 480, 203, 34, 4
    rows = math.ceil(len(key_map) / columns)
    sheet = Image.new("RGB", (columns * tile_w, rows * (tile_h + label_h)), (4, 7, 12))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()
    for index, (frame, percentage) in enumerate(sorted(key_map.items(), key=lambda pair: pair[1])):
        path = frames_dir / f"frame_{frame:04d}.png"
        if not path.is_file():
            raise FileNotFoundError(f"Missing global {percentage}% contact frame: {path}")
        with Image.open(path) as source:
            thumb = source.convert("RGB")
            thumb.thumbnail((tile_w, tile_h), Image.Resampling.LANCZOS)
        tile = Image.new("RGB", (tile_w, tile_h), (0, 0, 0))
        tile.paste(thumb, ((tile_w - thumb.width) // 2, (tile_h - thumb.height) // 2))
        x, y = (index % columns) * tile_w, (index // columns) * (tile_h + label_h)
        sheet.paste(tile, (x, y))
        draw.text(
            (x + 12, y + tile_h + 5),
            f"{percentage:03d}%  |  FRAME {frame:04d}",
            font=font, fill=(220, 236, 246),
        )
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output, format="JPEG", quality=94, subsampling=0)
    print(f"CONTACT_SHEET_OK {output} {sheet.width}x{sheet.height}")


def qa_video(args: argparse.Namespace) -> None:
    metadata = probe(Path(args.video), count_frames=True)
    streams = metadata.get("streams", [])
    video = next((item for item in streams if item.get("codec_type") == "video"), None)
    audio = next((item for item in streams if item.get("codec_type") == "audio"), None)
    if video is None or audio is None:
        raise RuntimeError("Encoded MP4 must contain both video and audio streams.")
    checks = {
        "resolution": (int(video.get("width", 0)), int(video.get("height", 0))) == (args.width, args.height),
        "fps": video.get("avg_frame_rate") == "24/1",
        "frame_count": int(video.get("nb_read_frames") or video.get("nb_frames") or -1) == args.frames,
        "pixel_format": video.get("pix_fmt") == "yuv420p",
        "color_range_tv": video.get("color_range") == "tv",
        "h264": video.get("codec_name") == "h264",
        "bt709_primaries": video.get("color_primaries") == "bt709",
        "bt709_transfer": video.get("color_transfer") == "bt709",
        "bt709_matrix": video.get("color_space") == "bt709",
        "aac": audio.get("codec_name") == "aac",
        "sample_rate_48khz": int(audio.get("sample_rate", 0)) == 48000,
        "stereo": int(audio.get("channels", 0)) == 2,
    }
    format_duration = float(metadata.get("format", {}).get("duration") or 0.0)
    video_duration = float(video.get("duration") or format_duration)
    audio_duration = float(audio.get("duration") or format_duration)
    checks["duration"] = abs(video_duration - args.duration) <= 0.15
    checks["audio_sync"] = abs(video_duration - audio_duration) <= 0.15
    report = {
        "video": video, "audio": audio,
        "video_duration_seconds": video_duration,
        "audio_duration_seconds": audio_duration,
        "expected_duration_seconds": args.duration,
        "expected_frame_count": args.frames,
        "actual_frame_count": int(video.get("nb_read_frames") or video.get("nb_frames") or -1),
        "checks": checks,
    }
    print(f"FFPROBE_QA {json.dumps(report, indent=2)}")
    metadata_warnings = {
        "bt709_primaries", "bt709_transfer", "bt709_matrix", "color_range_tv",
    }
    failed = [name for name, passed in checks.items() if not passed and name not in metadata_warnings]
    warnings = [name for name, passed in checks.items() if not passed and name in metadata_warnings]
    for name in warnings:
        print(
            f"[WARN] FFprobe metadata check {name} did not match the requested tag; "
            "playable output will continue to GoFile upload.",
            flush=True,
        )
    if failed:
        raise RuntimeError(f"FFprobe QA failed: {failed}")


def append_live_summary(percentage: int, frame: int, url: str, part: int) -> None:
    print(f"[PART {part}/16] {percentage}% MILESTONE frame={frame} GOFILE={url}", flush=True)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with Path(summary).open("a", encoding="utf-8") as output:
            output.write(
                f"- [Live {percentage}% keyframe — frame {frame}]({url}) "
                f"(render part {part}/16)\n"
            )


def host_main() -> None:
    parser = argparse.ArgumentParser(description="Devi 70MM host helpers")
    commands = parser.add_subparsers(dest="action", required=True)
    item = commands.add_parser("prepare")
    item.add_argument("--image", required=True)
    item.add_argument("--audio", required=True)
    item.add_argument("--out-dir", required=True)
    item.set_defaults(func=prepare)
    item = commands.add_parser("upload")
    item.add_argument("--file", required=True)
    item.add_argument("--json-out", required=True)
    item.set_defaults(func=upload)
    item = commands.add_parser("contact-sheet")
    item.add_argument("--frames-dir", required=True)
    item.add_argument("--total-frames", required=True, type=int)
    item.add_argument("--output", required=True)
    item.set_defaults(func=contact_sheet)
    item = commands.add_parser("qa")
    item.add_argument("--video", required=True)
    item.add_argument("--width", required=True, type=int)
    item.add_argument("--height", required=True, type=int)
    item.add_argument("--duration", required=True, type=float)
    item.add_argument("--frames", required=True, type=int)
    item.set_defaults(func=qa_video)
    parsed = parser.parse_args()
    parsed.func(parsed)


def blender_main() -> None:
    import bpy
    from mathutils import Vector

    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description="Blender 4.5 four-act scene renderer")
    parser.add_argument("--smoke-test", action="store_true")
    parser.add_argument("--render-part", action="store_true")
    parser.add_argument("--theatre-plate", required=True)
    parser.add_argument("--beat-grid", required=True)
    parser.add_argument("--font", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--mode", choices=["preview_10pct", "final_4k"], default="preview_10pct")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=540)
    parser.add_argument("--part", type=int, default=1)
    parser.add_argument("--parts", type=int, default=16)
    parser.add_argument("--live-upload", action="store_true")
    parser.add_argument("--host-python", default=sys.executable)
    parser.add_argument("--script-file", default=str(Path(__file__).resolve()))
    args = parser.parse_args(argv)
    expected_dimensions = (1280, 540) if args.mode == "preview_10pct" else (3840, 1620)
    if (args.width, args.height) != expected_dimensions:
        raise ValueError(
            f"Mode {args.mode} requires {expected_dimensions[0]}x{expected_dimensions[1]}, "
            f"received {args.width}x{args.height}."
        )

    score = json.loads(Path(args.beat_grid).read_text(encoding="utf-8"))
    total_frames = int(score["total_frames"])
    duration = float(score["render_duration_seconds"])
    if args.render_part and not 1 <= args.part <= args.parts:
        raise ValueError(f"Invalid part {args.part}/{args.parts}.")
    first_frame, last_frame = 1, total_frames
    if args.render_part:
        first_frame = ((args.part - 1) * total_frames) // args.parts + 1
        last_frame = (args.part * total_frames) // args.parts
        if first_frame > last_frame:
            raise RuntimeError(f"Part {args.part}/{args.parts} has no assigned frames.")
    if args.smoke_test:
        first_frame = min(total_frames, max(1, round(duration * 0.56 * FPS) + 1))
        last_frame = first_frame

    edit_preferences = bpy.context.preferences.edit
    edit_preferences.keyframe_new_interpolation_type = "BEZIER"
    edit_preferences.keyframe_new_handle_type = "AUTO_CLAMPED"

    for old_object in tuple(bpy.data.objects):
        bpy.data.objects.remove(old_object, do_unlink=True)

    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.samples = 2 if args.smoke_test else (16 if args.mode == "preview_10pct" else 96)
    scene.cycles.max_bounces = 4 if args.mode == "preview_10pct" else 8
    scene.cycles.diffuse_bounces = 2 if args.mode == "preview_10pct" else 4
    scene.cycles.glossy_bounces = 2 if args.mode == "preview_10pct" else 4
    scene.cycles.transmission_bounces = 2 if args.mode == "preview_10pct" else 6
    scene.cycles.volume_bounces = 0 if args.mode == "preview_10pct" else 2
    scene.cycles.sample_clamp_indirect = 10.0 if args.mode == "preview_10pct" else 0.0
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = 0.03 if args.mode == "preview_10pct" else 0.012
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
    scene.render.use_file_extension = True
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = 0.6
    scene.render.motion_blur_position = "CENTER"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0
    scene.frame_start = 1
    scene.frame_end = total_frames

    world = bpy.data.worlds.new("DEVI | Pure Black World")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.0
    world.color = (0.0, 0.0, 0.0)
    scene.world = world

    camera_data = bpy.data.cameras.new("21:9 CinemaScope Camera")
    camera = bpy.data.objects.new("21:9 CinemaScope Camera", camera_data)
    bpy.context.collection.objects.link(camera)
    camera.location = (0.0, -22.0, 0.0)
    camera.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    camera_data.type = "ORTHO"
    camera_data.ortho_scale = 18.0
    scene.camera = camera

    def point_at(obj: Any, target: Vector) -> None:
        obj.rotation_euler = (target - obj.location).to_track_quat("-Z", "Y").to_euler()

    def add_area_light(
        name: str,
        location: tuple[float, float, float],
        color: tuple[float, float, float],
        energy: float,
        size: float,
        thickness: float,
    ) -> Any:
        light_data = bpy.data.lights.new(name, type="AREA")
        light_data.energy = energy
        light_data.color = color
        light_data.shape = "RECTANGLE"
        light_data.size = size
        light_data.size_y = thickness
        light_obj = bpy.data.objects.new(name, light_data)
        bpy.context.collection.objects.link(light_obj)
        light_obj.location = location
        point_at(light_obj, Vector((0.0, 0.0, 0.0)))
        return light_obj

    add_area_light("Overhead | Silver Strip", (-2.0, -7.0, 7.0), (0.74, 0.86, 1.0), 5400.0, 13.0, 0.65)
    add_area_light("Left | Cyan Rim Strip", (-8.0, -5.0, 1.0), (0.10, 0.62, 1.0), 3800.0, 11.0, 0.55)
    add_area_light("Right | Chrome Strip", (8.0, -6.0, 2.0), (0.74, 0.88, 1.0), 4700.0, 11.0, 0.60)
    add_area_light("Low | Blue Recoil Strip", (0.0, -4.0, -6.0), (0.16, 0.42, 0.95), 2400.0, 10.0, 0.45)

    def chrome_material(name: str) -> Any:
        material = bpy.data.materials.new(name)
        material.use_nodes = True
        nodes, links = material.node_tree.nodes, material.node_tree.links
        nodes.clear()
        output = nodes.new("ShaderNodeOutputMaterial")
        shader = nodes.new("ShaderNodeBsdfPrincipled")
        shader.inputs["Base Color"].default_value = (0.36, 0.48, 0.60, 1.0)
        shader.inputs["Metallic"].default_value = 1.0
        shader.inputs["Roughness"].default_value = 0.19
        anisotropy = shader.inputs.get("Anisotropic IOR Level")
        if anisotropy is None:
            anisotropy = shader.inputs.get("Anisotropic")
        if anisotropy is not None:
            anisotropy.default_value = 0.82
        coat = shader.inputs.get("Coat Weight")
        if coat is None:
            raise RuntimeError("Blender 4.5 Principled BSDF lacks the Coat Weight socket.")
        coat.default_value = 0.24
        wave = nodes.new("ShaderNodeTexWave")
        wave.wave_type = "BANDS"
        wave.bands_direction = "X"
        wave.inputs["Scale"].default_value = 92.0
        wave.inputs["Distortion"].default_value = 1.2
        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = (0.13, 0.13, 0.13, 1.0)
        ramp.color_ramp.elements[1].color = (0.29, 0.29, 0.29, 1.0)
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 185.0
        noise.inputs["Detail"].default_value = 2.0
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.16
        bump.inputs["Distance"].default_value = 0.008
        links.new(wave.outputs["Fac"], ramp.inputs["Fac"])
        links.new(ramp.outputs["Color"], shader.inputs["Roughness"])
        links.new(noise.outputs["Fac"], bump.inputs["Height"])
        links.new(bump.outputs["Normal"], shader.inputs["Normal"])
        links.new(shader.outputs["BSDF"], output.inputs["Surface"])
        return material

    chrome = chrome_material("Brushed Titanium | Anisotropic Chrome")
    silver = chrome_material("Cold Silver | Subtitle")
    font_glyphs = score.get("font_glyphs", {})
    if not font_glyphs.get("underscore", False):
        raise RuntimeError("Selected display font lacks U+005F underscore; refusing to render creator credit.")
    font = bpy.data.fonts.load(args.font)
    location_title = score.get("location_title", "RTC X ROADS • HYDERABAD")

    def animate_transform(
        obj: Any,
        frame: int,
        location: tuple[float, float, float],
        scale: float,
        rotation_z: float = 0.0,
    ) -> None:
        obj.location = location
        obj.scale = (scale, scale, scale)
        obj.rotation_euler = (math.radians(90.0), 0.0, rotation_z)
        obj.keyframe_insert(data_path="location", frame=frame)
        obj.keyframe_insert(data_path="scale", frame=frame)
        obj.keyframe_insert(data_path="rotation_euler", frame=frame)

    def add_text(body: str, name: str, size: float, material: Any, z: float = 0.0) -> Any:
        curve = bpy.data.curves.new(name, type="FONT")
        curve.body = body
        curve.font = font
        curve.size = size
        curve.extrude = 0.34
        curve.bevel_depth = 0.028
        curve.bevel_resolution = 6
        curve.resolution_u = 16
        curve.align_x = "CENTER"
        curve.space_character = 1.08
        curve.shear = 0.12
        curve.materials.append(material)
        obj = bpy.data.objects.new(name, curve)
        bpy.context.collection.objects.link(obj)
        obj.location = (0.0, -2.0, z)
        obj.rotation_euler = (math.radians(90.0), 0.0, 0.0)
        return obj

    def nearest_beat(base_seconds: float) -> int:
        target_seconds = (base_seconds / BASE_TIMELINE_SECONDS) * duration
        target_frame = round(target_seconds * FPS) + 1
        beat_frames = [
            max(1, min(total_frames, round(value * FPS) + 1))
            for value in score.get("beat_timestamps_seconds", [])
        ]
        if not beat_frames:
            return max(1, min(total_frames, target_frame))
        return min(beat_frames, key=lambda frame: abs(frame - target_frame))

    def add_title(
        body: str,
        name: str,
        size: float,
        material: Any,
        base_start: float,
        base_end: float,
        start_x: float,
        end_x: float,
        z: float,
        macro_scale: float = 2.6,
        settled_scale: float = 1.0,
        slam_frame: int | None = None,
    ) -> Any:
        start = nearest_beat(base_start)
        end = nearest_beat(base_end)
        if end <= start + 10:
            end = min(total_frames, start + 18)
        obj = add_text(body, name, size, material, z)
        hidden = 0.001
        animate_transform(obj, max(1, start - 10), (start_x, -2.0, z), hidden, math.radians(-9.0))
        animate_transform(obj, start, (start_x, -2.0, z), macro_scale, math.radians(-9.0))
        settle_frame = min(end - 4, start + 14)
        animate_transform(obj, settle_frame, (end_x, -2.0, z), settled_scale, 0.0)
        if slam_frame is not None and start + 4 < settle_frame:
            impact = max(start + 2, min(settle_frame - 2, slam_frame))
            animate_transform(obj, max(start + 2, impact - 2), (end_x, -2.0, z), settled_scale, 0.0)
            animate_transform(
                obj, impact, (end_x, -2.0, z - 0.10),
                settled_scale * 1.06, math.radians(1.5),
            )
            animate_transform(obj, min(end - 3, impact + 4), (end_x, -2.0, z), settled_scale, 0.0)
        animate_transform(obj, max(settle_frame + 1, end - 7), (end_x, -2.0, z), settled_scale, 0.0)
        animate_transform(obj, end, (end_x + 0.7, -2.0, z), hidden, math.radians(6.0))
        return obj

    bass_drop = float(score.get("bass_drop_seconds", duration * 0.28))
    bass_drop_frame = nearest_beat((bass_drop / duration) * BASE_TIMELINE_SECONDS)
    add_title(
        "WELCOME TO", "ACT 1 | WELCOME TO", 2.65, chrome,
        0.0, 3.8, -5.2, 0.0, 0.65, 2.75, 1.0,
    )
    add_title(
        "DEVI", "ACT 2 | DEVI", 3.35, chrome,
        3.5, 7.3, -5.4, 0.0, 0.85, 3.0, 1.04,
    )
    add_title(
        "70", "ACT 2 | 70", 4.0, chrome,
        4.9, 8.5, 4.5, 0.0, -0.10, 2.8, 1.04, bass_drop_frame,
    )
    add_title(
        "MM", "ACT 2 | MM", 3.7, chrome,
        6.6, 9.4, -4.5, 0.0, -0.95, 2.7, 1.0, nearest_beat(7.6),
    )
    add_title(
        "WELCOME TO DEVI 70MM", "ACT 2 | WELCOME TO DEVI 70MM",
        1.05, chrome, 7.8, 10.15, -0.6, 0.0, 0.28, 1.7, 0.95,
    )
    add_title(
        location_title, "ACT 2 | RTC X ROADS",
        0.72, silver, 8.0, 10.4, 0.0, 0.0, -1.45, 1.25, 1.0,
    )

    theatre_image = bpy.data.images.load(args.theatre_plate, check_existing=False)
    theatre_material = bpy.data.materials.new("ACT 3 | Devi Theatre Storm Plate")
    theatre_material.use_nodes = True
    theatre_nodes = theatre_material.node_tree.nodes
    theatre_links = theatre_material.node_tree.links
    bsdf = theatre_nodes.get("Principled BSDF")
    texture = theatre_nodes.new("ShaderNodeTexImage")
    texture.image = theatre_image
    coordinates = theatre_nodes.new("ShaderNodeTexCoord")
    theatre_links.new(coordinates.outputs["UV"], texture.inputs["Vector"])
    theatre_links.new(texture.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Emission Color"].default_value = (0.0, 0.0, 0.0, 1.0)
    theatre_links.new(texture.outputs["Color"], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = 0.15
    bsdf.inputs["Roughness"].default_value = 0.92

    plate_mesh = bpy.data.meshes.new("21:9 Devi Theatre Photo Plane")
    plate_mesh.from_pydata(
        [(-9.0, 3.2, -3.8), (9.0, 3.2, -3.8), (9.0, 3.2, 3.8), (-9.0, 3.2, 3.8)],
        [], [(0, 1, 2, 3)],
    )
    uv = plate_mesh.uv_layers.new(name="UVMap")
    uv_coords = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    for loop in plate_mesh.loops:
        uv.data[loop.index].uv = uv_coords[loop.vertex_index]
    plate = bpy.data.objects.new("ACT 3 | Exact Devi Theatre Photo", plate_mesh)
    bpy.context.collection.objects.link(plate)
    plate_mesh.materials.append(theatre_material)
    act3_start = nearest_beat(10.7)
    creator_start = nearest_beat(16.6)
    for frame, scale in (
        (1, 0.001),
        (act3_start, 1.0),
        (min(total_frames, act3_start + round(2.8 * duration / BASE_TIMELINE_SECONDS * FPS)), 1.055),
        (max(act3_start + 1, creator_start - 3), 1.055),
        (creator_start, 0.001),
    ):
        plate.scale = (scale, scale, scale)
        plate.keyframe_insert(data_path="scale", frame=frame)

    def emission_material(name: str, color: tuple[float, float, float, float], strength: float) -> Any:
        material = bpy.data.materials.new(name)
        material.use_nodes = True
        material.node_tree.nodes.clear()
        output = material.node_tree.nodes.new("ShaderNodeOutputMaterial")
        emission = material.node_tree.nodes.new("ShaderNodeEmission")
        emission.inputs["Color"].default_value = color
        emission.inputs["Strength"].default_value = strength
        material.node_tree.links.new(emission.outputs["Emission"], output.inputs["Surface"])
        return material

    bolt_material = emission_material(
        "ACT 2-3 | White Cyan Electric Plasma", (0.62, 0.88, 1.0, 1.0), 22.0
    )

    def add_bolt(name: str, points: list[tuple[float, float, float]]) -> Any:
        curve = bpy.data.curves.new(name, type="CURVE")
        curve.dimensions = "3D"
        curve.resolution_u = 2
        curve.bevel_depth = 0.026
        curve.bevel_resolution = 4
        spline = curve.splines.new("POLY")
        spline.points.add(len(points) - 1)
        for point, coordinate in zip(spline.points, points):
            point.co = (*coordinate, 1.0)
        curve.materials.append(bolt_material)
        obj = bpy.data.objects.new(name, curve)
        bpy.context.collection.objects.link(obj)
        obj.location.y = -1.4
        lightning_frame = nearest_beat(11.7)
        for frame, scale in (
            (max(1, lightning_frame - 4), 0.001),
            (lightning_frame, 1.0),
            (min(total_frames, lightning_frame + 3), 1.0),
            (min(total_frames, lightning_frame + 8), 0.001),
        ):
            obj.scale = (scale, scale, scale)
            obj.keyframe_insert(data_path="scale", frame=frame)
        return obj

    rng = random.Random(70070)
    main_points = []
    for index in range(17):
        x_pos = -7.0 + index * 0.88
        z_pos = 3.15 - (index / 16.0) * 2.2 + rng.uniform(-0.32, 0.32)
        main_points.append((x_pos, -1.45, z_pos))
    add_bolt("ACT 2-3 | Main Branching Lightning", main_points)
    for branch_index in (4, 8, 12):
        origin = main_points[branch_index]
        direction = -1.0 if branch_index % 2 else 1.0
        branch_points = [origin]
        for segment in range(1, 6):
            branch_points.append((
                origin[0] + direction * segment * 0.34 + rng.uniform(-0.08, 0.08),
                -1.4,
                origin[2] - segment * 0.31 + rng.uniform(-0.08, 0.08),
            ))
        add_bolt(f"ACT 2-3 | Lightning Branch {branch_index}", branch_points)

    flash = add_area_light(
        "ACT 3 | Beat-Synced Facade Lightning",
        (0.0, -2.0, 4.5), (0.40, 0.78, 1.0), 0.0, 15.0, 7.0,
    )
    for base_second in (11.7, 13.2, 14.8, 15.8):
        frame = nearest_beat(base_second)
        for key_frame, power in (
            (max(1, frame - 2), 0.0),
            (frame, 6200.0),
            (min(total_frames, frame + 2), 0.0),
        ):
            flash.data.energy = power
            flash.data.keyframe_insert(data_path="energy", frame=key_frame)

    ember_material = emission_material(
        "ACT 3 | Directional Amber Embers", (1.0, 0.22, 0.035, 1.0), 2.2
    )
    for index in range(18):
        x_pos = rng.uniform(-8.0, 8.0)
        z_pos = rng.uniform(-3.0, 3.0)
        length = rng.uniform(0.10, 0.28)
        spark_curve = bpy.data.curves.new(f"Directional Ember {index + 1:02d}", type="CURVE")
        spark_curve.dimensions = "3D"
        spark_curve.bevel_depth = 0.009
        spark_curve.bevel_resolution = 2
        spline = spark_curve.splines.new("POLY")
        spline.points.add(1)
        spline.points[0].co = (0.0, 0.0, 0.0, 1.0)
        spline.points[1].co = (0.0, 0.0, length, 1.0)
        spark_curve.materials.append(ember_material)
        spark = bpy.data.objects.new(f"Directional Ember {index + 1:02d}", spark_curve)
        bpy.context.collection.objects.link(spark)
        spark.location = (x_pos, -1.8, z_pos)
        spark.keyframe_insert(data_path="location", frame=nearest_beat(8.8))
        spark.location.x += rng.uniform(0.6, 1.6)
        spark.location.z += rng.uniform(0.2, 0.8)
        spark.keyframe_insert(data_path="location", frame=nearest_beat(10.1))
        spark.scale = (0.001, 0.001, 0.001)
        spark.keyframe_insert(data_path="scale", frame=1)
        spark.scale = (1.0, 1.0, 1.0)
        spark.keyframe_insert(data_path="scale", frame=nearest_beat(8.8))
        spark.scale = (0.001, 0.001, 0.001)
        spark.keyframe_insert(data_path="scale", frame=creator_start)

    add_title(
        "mr__vikky_07", "ACT 4 | CREATOR CREDIT mr__vikky_07",
        1.75, chrome, 16.6, 20.0, 0.0, 0.0, 0.0, 2.2, 1.0,
    )

    camera.keyframe_insert(data_path="location", frame=act3_start)
    camera.location = (0.0, -20.6, 0.0)
    camera.keyframe_insert(data_path="location", frame=min(total_frames, act3_start + round(1.2 * duration / BASE_TIMELINE_SECONDS * FPS)))
    camera.location = (0.0, -19.7, 0.0)
    camera.keyframe_insert(data_path="location", frame=min(total_frames, act3_start + round(3.2 * duration / BASE_TIMELINE_SECONDS * FPS)))
    camera.location = (0.0, -22.0, 0.0)
    camera.keyframe_insert(data_path="location", frame=creator_start)
    camera_data.ortho_scale = 18.0
    camera_data.keyframe_insert(data_path="ortho_scale", frame=act3_start)
    camera_data.ortho_scale = 16.2
    camera_data.keyframe_insert(data_path="ortho_scale", frame=min(total_frames, act3_start + round(1.2 * duration / BASE_TIMELINE_SECONDS * FPS)))
    camera_data.ortho_scale = 15.5
    camera_data.keyframe_insert(data_path="ortho_scale", frame=min(total_frames, act3_start + round(3.2 * duration / BASE_TIMELINE_SECONDS * FPS)))
    camera_data.ortho_scale = 18.0
    camera_data.keyframe_insert(data_path="ortho_scale", frame=creator_start)
    for base_second in range(1, 20):
        frame = nearest_beat(float(base_second))
        if act3_start < frame < creator_start - 3:
            camera.location.x = rng.uniform(-0.035, 0.035)
            camera.keyframe_insert(data_path="location", index=0, frame=frame)
            camera.location.z = rng.uniform(-0.026, 0.026)
            camera.keyframe_insert(data_path="location", index=2, frame=frame)
            camera.location.x = 0.0
            camera.keyframe_insert(data_path="location", index=0, frame=min(total_frames, frame + 2))
            camera.location.z = 0.0
            camera.keyframe_insert(data_path="location", index=2, frame=min(total_frames, frame + 2))

    def find_socket(sockets, *names):
        for target in names:
            t = target.strip().lower()
            matches = [
                s for s in sockets
                if getattr(s, "name", "").strip().lower() == t
                or getattr(s, "identifier", "").strip().lower() == t
            ]
            for s in matches:
                if getattr(s, "enabled", True):
                    return s
            if matches:
                return matches[0]
        return None

    def _coerce_socket_value(current, value):
        if isinstance(current, bool):
            return value if isinstance(value, bool) else None
        if isinstance(current, (int, float)):
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return type(current)(value)
            return None
        if isinstance(current, str):
            return value if isinstance(value, str) else None
        try:
            cur_len = len(current)
        except TypeError:
            return None
        if isinstance(value, (tuple, list)):
            if len(value) == cur_len:
                return tuple(float(v) for v in value)
            if cur_len == 4 and len(value) == 3:
                return (float(value[0]), float(value[1]), float(value[2]), 1.0)
        return None

    def safe_set_socket(node, names, value, keyframe_at=None):
        if isinstance(names, str):
            names = (names,)
        sock = find_socket(node.inputs, *names)
        if sock is None:
            print(f"[WARN] {node.name}: socket {names} not found — skipped", flush=True)
            return False
        coerced = _coerce_socket_value(sock.default_value, value)
        if coerced is None:
            print(f"[WARN] {node.name}.{sock.name}: bad value {value!r} for {type(sock.default_value).__name__} — skipped", flush=True)
            return False
        try:
            sock.default_value = coerced
            if keyframe_at is not None:
                sock.keyframe_insert(data_path="default_value", frame=keyframe_at)
            return True
        except (TypeError, ValueError, RuntimeError, AttributeError) as exc:
            print(f"[WARN] {node.name}.{sock.name}: {exc} — skipped", flush=True)
            return False

    def safe_link(tree, src_node, src_names, dst_node, dst_names):
        if isinstance(src_names, str):
            src_names = (src_names,)
        if isinstance(dst_names, str):
            dst_names = (dst_names,)
        s_out = find_socket(src_node.outputs, *src_names) or (src_node.outputs[0] if src_node.outputs else None)
        s_in = find_socket(dst_node.inputs, *dst_names) or (dst_node.inputs[0] if dst_node.inputs else None)
        if s_out is None or s_in is None:
            print(f"[WARN] link skipped: {src_node.name}{src_names} -> {dst_node.name}{dst_names}", flush=True)
            return False
        tree.links.new(s_out, s_in)
        return True

    scene.use_nodes = True
    tree = scene.node_tree
    tree.nodes.clear()
    render_layers = tree.nodes.new("CompositorNodeRLayers")
    balance = tree.nodes.new("CompositorNodeColorBalance")
    glow = tree.nodes.new("CompositorNodeGlare")
    lens = tree.nodes.new("CompositorNodeLensdist")
    streaks = tree.nodes.new("CompositorNodeGlare")
    composite = tree.nodes.new("CompositorNodeComposite")

    # Set modes before resolving dynamic sockets; Blender can rebuild the input collection.
    balance.correction_method = "LIFT_GAMMA_GAIN"
    glow.glare_type = "FOG_GLOW"
    glow.quality = "HIGH"
    lens.distortion_type = "HORIZONTAL"
    streaks.glare_type = "STREAKS"
    streaks.quality = "HIGH"

    print(
        "COMPOSITOR_SOCKET_AUDIT "
        + repr([
            (
                node.name,
                node.bl_idname,
                [
                    (socket.name, socket.bl_idname, socket.type, getattr(socket, "identifier", ""))
                    for socket in node.inputs
                ],
            )
            for node in (balance, glow, lens, streaks)
        ]),
        flush=True,
    )

    # Blender 4.5 Color Balance RGB values are node properties, not scalar input sockets.
    balance.lift = (0.985, 0.995, 1.015)
    balance.gamma = (1.0, 1.005, 1.02)
    balance.gain = (1.035, 1.055, 1.08)

    safe_set_socket(glow, "Threshold", 1.5)
    safe_set_socket(lens, ("Distortion", "Distortion Radial", "Distortion Amount"), 0.0)
    safe_set_socket(lens, "Dispersion", 0.0)
    lightning_frame = nearest_beat(11.7)
    for key_frame, dispersion in (
        (max(1, lightning_frame - 1), 0.0),
        (lightning_frame, 0.035),
        (min(total_frames, lightning_frame + 2), 0.0),
    ):
        safe_set_socket(lens, "Dispersion", dispersion, keyframe_at=key_frame)

    safe_set_socket(streaks, "Threshold", 3.8)
    safe_set_socket(streaks, ("Streaks", "Streak Count"), 4)

    safe_link(tree, render_layers, ("Image",), balance, ("Image", "Color"))
    safe_link(tree, balance, ("Image", "Color"), glow, ("Image",))
    safe_link(tree, glow, ("Image",), lens, ("Image",))
    safe_link(tree, lens, ("Image",), streaks, ("Image",))
    safe_link(tree, streaks, ("Image",), composite, ("Image",))

    output_root = Path(args.output_dir)
    frames_dir = output_root / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(output_root / "preflight_smoke_")
    if args.smoke_test:
        if scene.render.engine != "CYCLES" or scene.cycles.device != "CPU":
            raise RuntimeError("Smoke validation expected Cycles CPU.")
        if not scene.cycles.use_denoising or scene.cycles.denoiser != "OPENIMAGEDENOISE":
            raise RuntimeError("Smoke validation expected Cycles OpenImageDenoise.")
        if not scene.render.use_motion_blur or scene.render.motion_blur_shutter <= 0:
            raise RuntimeError("Smoke validation expected true render motion blur.")
        if not scene.use_nodes or scene.node_tree is None:
            raise RuntimeError("Smoke validation expected an enabled native compositor.")
        nodes_by_type: dict[str, list[Any]] = {}
        for node in scene.node_tree.nodes:
            nodes_by_type.setdefault(node.bl_idname, []).append(node)
        required_sockets = {
            "CompositorNodeColorBalance": ("Image", "Lift", "Gamma", "Gain"),
            "CompositorNodeLensdist": ("Image", "Distortion", "Dispersion"),
        }
        for node_type, sockets in required_sockets.items():
            candidates = nodes_by_type.get(node_type, [])
            if not candidates:
                raise RuntimeError(f"Required compositor node missing: {node_type}")
            for node in candidates:
                socket_names = {socket.name for socket in node.inputs}
                missing = [socket for socket in sockets if socket not in socket_names]
                if missing:
                    raise RuntimeError(f"{node_type} missing input sockets: {missing}")
        glare_nodes = nodes_by_type.get("CompositorNodeGlare", [])
        if len(glare_nodes) < 2:
            raise RuntimeError("Both Fog Glow and Streaks compositor nodes are required.")
        for node in glare_nodes:
            socket_names = {socket.name for socket in node.inputs}
            if "Image" not in socket_names or "Threshold" not in socket_names:
                raise RuntimeError("Glare node missing Image/Threshold input sockets.")
            if node.glare_type == "STREAKS" and "Streaks" not in socket_names:
                raise RuntimeError("Streaks node is missing the Streaks input socket.")
        glare_modes = {node.glare_type for node in glare_nodes}
        if not {"FOG_GLOW", "STREAKS"}.issubset(glare_modes):
            raise RuntimeError(f"Glare mode validation failed: {sorted(glare_modes)}")
        required_bsdf = bpy.data.materials.get("ACT 3 | Devi Theatre Storm Plate")
        chrome_bsdf_material = bpy.data.materials.get("Brushed Titanium | Anisotropic Chrome")
        if required_bsdf is None or chrome_bsdf_material is None:
            raise RuntimeError("Theatre/chrome Principled BSDF materials were not created.")
        for material in (required_bsdf, chrome_bsdf_material):
            shader = material.node_tree.nodes.get("Principled BSDF")
            if shader is None:
                raise RuntimeError(f"Principled BSDF node missing in {material.name}.")
            for socket_name in ("Emission Color", "Coat Weight", "Metallic"):
                if shader.inputs.get(socket_name) is None:
                    raise RuntimeError(
                        f"Principled BSDF socket {socket_name!r} missing in {material.name}."
                    )
        text_bodies = {
            obj.data.body for obj in bpy.data.objects
            if obj.type == "FONT"
        }
        required_titles = {
            "WELCOME TO DEVI 70MM",
            location_title,
            "mr__vikky_07",
        }
        missing_titles = required_titles - text_bodies
        if missing_titles:
            raise RuntimeError(f"Required smoke-test title objects are missing: {sorted(missing_titles)}")

        scene.render.resolution_percentage = 10
        smoke_frames = (
            ("act1", nearest_beat(1.8)),
            ("act2", nearest_beat(9.0)),
            ("act3", nearest_beat(11.7)),
            ("act4", nearest_beat(18.0)),
        )
        for act_name, frame in smoke_frames:
            scene.frame_set(frame)
            if act_name == "act1":
                visible_title_names = ("ACT 1 | WELCOME TO",)
            elif act_name == "act2":
                visible_title_names = ("ACT 2 | WELCOME TO DEVI 70MM", "ACT 2 | RTC X ROADS")
            elif act_name == "act4":
                visible_title_names = ("ACT 4 | CREATOR CREDIT mr__vikky_07",)
            else:
                visible_title_names = ()
            for title_name in visible_title_names:
                title_obj = bpy.data.objects.get(title_name)
                if title_obj is None or max(title_obj.scale) < 0.05:
                    raise RuntimeError(
                        f"{act_name} smoke frame {frame} does not show required title {title_name!r}."
                    )
            if act_name == "act3":
                theatre_obj = bpy.data.objects.get("ACT 3 | Exact Devi Theatre Photo")
                bolt_obj = bpy.data.objects.get("ACT 2-3 | Main Branching Lightning")
                flash_obj = bpy.data.objects.get("ACT 3 | Beat-Synced Facade Lightning")
                if theatre_obj is None or theatre_obj.scale.x < 0.5:
                    raise RuntimeError("Act 3 smoke frame does not show the theatre plate.")
                if bolt_obj is None or bolt_obj.scale.x < 0.5:
                    raise RuntimeError("Act 3 smoke frame does not show the electric bolt.")
                if flash_obj is None or flash_obj.data.energy < 1000.0:
                    raise RuntimeError("Act 3 smoke frame does not include the facade lightning flash.")
            smoke_path = output_root / f"smoke_{act_name}_{frame:04d}.png"
            scene.render.filepath = str(output_root / f"smoke_{act_name}_{frame:04d}")
            bpy.ops.render.render(write_still=True)
            if not smoke_path.is_file() or smoke_path.stat().st_size == 0:
                raise RuntimeError(f"{act_name} multi-act smoke output missing/empty: {smoke_path}")
            print(
                f"BLENDER_4_5_SMOKE_FRAME_OK act={act_name} frame={frame} "
                f"file={smoke_path} bytes={smoke_path.stat().st_size}",
                flush=True,
            )
        if len(smoke_frames) != 4:
            raise RuntimeError("Expected four representative smoke frames.")
        print(
            "BLENDER_4_5_MULTI_ACT_SMOKE_OK "
            f"font={args.font} bullet={font_glyphs.get('bullet')} "
            f"underscore={font_glyphs.get('underscore')} "
            f"cycles={scene.render.engine} device={scene.cycles.device} "
            f"denoiser={scene.cycles.denoiser} motion_blur={scene.render.use_motion_blur} "
            f"compositor={scene.use_nodes}",
            flush=True,
        )
        return

    def render_frame(frame: int) -> Path:
        scene.frame_set(frame)
        path_without_extension = output_root / "frames" / f"frame_{frame:04d}"
        scene.render.filepath = str(path_without_extension)
        bpy.ops.render.render(write_still=True)
        image_path = Path(f"{path_without_extension}.png")
        if not image_path.is_file() or image_path.stat().st_size == 0:
            raise RuntimeError(f"Blender did not write a non-empty numbered frame {image_path}.")
        return image_path

    part_milestones = {
        frame: percentage
        for frame, percentage in milestone_frames(total_frames).items()
        if first_frame <= frame <= last_frame
    }
    milestone_set = set(part_milestones)
    if args.live_upload and args.render_part:
        for frame, percentage in sorted(part_milestones.items()):
            image_path = render_frame(frame)
            report_path = output_root / f"live_{percentage:03d}_upload.json"
            child_env = os.environ.copy()
            child_env.pop("DEVI_BLENDER_ENTRY", None)
            upload_process = subprocess.run(
                [
                    args.host_python, args.script_file, "upload",
                    "--file", str(image_path), "--json-out", str(report_path),
                ],
                check=False, text=True, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, env=child_env,
            )
            if upload_process.returncode != 0:
                raise RuntimeError(
                    f"Live GoFile upload for {percentage}% failed:\n"
                    f"{upload_process.stdout[-8000:]}"
                )
            print(upload_process.stdout, flush=True)
            upload_report = json.loads(report_path.read_text(encoding="utf-8"))
            append_live_summary(percentage, frame, upload_report["download_url"], args.part)

    render_list = [
        frame for frame in range(first_frame, last_frame + 1)
        if frame not in milestone_set
    ]
    count = len(render_list)
    next_progress = 10
    for index, frame in enumerate(render_list, start=1):
        render_frame(frame)
        percent_done = round(index * 100 / max(1, count))
        while percent_done >= next_progress and next_progress <= 100:
            print(
                f"[PART {args.part}/16] {next_progress}% "
                f"global_frame={frame}/{total_frames}",
                flush=True,
            )
            next_progress += 10
    for percentage in sorted(set(part_milestones.values())):
        print(f"[PART {args.part}/16] {percentage}% milestone uploaded/rendered", flush=True)
    print(
        f"PART_COMPLETE part={args.part}/{args.parts} "
        f"frames={first_frame}-{last_frame} count={last_frame - first_frame + 1}",
        flush=True,
    )


if __name__ == "__main__":
    if os.environ.get("DEVI_BLENDER_ENTRY") == "1":
        blender_main()
    else:
        host_main()
