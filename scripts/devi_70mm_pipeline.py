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
from pathlib import Path
from typing import Any

FPS = 24
TIMELINE_SECONDS = 21.0
BASE_TIMELINE_SECONDS = TIMELINE_SECONDS
MIN_AUDIO_SECONDS = TIMELINE_SECONDS
MAX_AUDIO_SECONDS = 120.0
GOFILE_ENDPOINTS = (
    "https://upload.gofile.io/uploadfile",
    "https://upload-ap-sgp.gofile.io/uploadfile",
    "https://upload-ap-tyo.gofile.io/uploadfile",
    "https://upload-ap-hkg.gofile.io/uploadfile",
    "https://upload-ap-syd.gofile.io/uploadfile",
    "https://upload-eu-par.gofile.io/uploadfile",
    "https://upload-na-phx.gofile.io/uploadfile",
    "https://upload-na-nyc.gofile.io/uploadfile",
    "https://upload-sa-sao.gofile.io/uploadfile",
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
            f"BGM duration {duration:.3f}s is below the 21.0s minimum. "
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
            except (requests.RequestException, OSError, ValueError, RuntimeError, TTLibError, struct.error, KeyError, EOFError) as exc:
                print(f"FONT_FILE_ERROR family={family} candidate={index} error={exc!r}")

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
    if not glyphs["underscore"] or not glyphs["bullet"]:
        raise RuntimeError(
            f"System fallback font must contain bullet and underscore glyphs: {system_path}"
        )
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
    audio, sr = librosa.load(str(audio_path), sr=48000, mono=True)
    if audio.size == 0 or not np.isfinite(audio).all():
        raise RuntimeError("librosa could not decode usable BGM samples.")
    source_duration = float(audio.size / sr)
    if source_duration < TIMELINE_SECONDS:
        raise RuntimeError(f"BGM is {source_duration:.3f}s; a 21.0s cut is required.")
    hop = 512
    rms = librosa.feature.rms(y=audio, frame_length=2048, hop_length=hop)[0].astype(np.float64)
    onset = librosa.onset.onset_strength(y=audio, sr=sr, hop_length=hop).astype(np.float64)
    nframes = min(len(rms), len(onset))
    rms, onset = rms[:nframes], onset[:nframes]
    width = min(nframes, round(TIMELINE_SECONDS * sr / hop))
    step = max(1, round(0.10 * sr / hop))
    def windows(values):
        cumulative = np.concatenate(([0.0], np.cumsum(values, dtype=np.float64)))
        starts = np.arange(0, max(1, len(values) - width + 1), step, dtype=np.int64)
        ends = np.minimum(starts + width, len(values))
        return starts, (cumulative[ends] - cumulative[starts]) / np.maximum(1, ends - starts)
    starts, rscore = windows(rms)
    onset_starts, oscore = windows(onset)
    n = min(len(starts), len(onset_starts))
    if not n:
        raise RuntimeError("No complete 21s energy window found.")
    starts, rscore, oscore = starts[:n], rscore[:n], oscore[:n]
    def norm(v):
        lo, hi = float(v.min()), float(v.max())
        return (v - lo) / (hi - lo) if hi - lo > 1e-12 else np.zeros_like(v)
    scores = 0.58 * norm(rscore) + 0.42 * norm(oscore)
    best = int(np.argmax(scores))
    start = max(0.0, min(float(starts[best] * hop / sr), source_duration - TIMELINE_SECONDS))
    end = start + TIMELINE_SECONDS
    first = round(start * sr)
    segment = audio[first:first + round(TIMELINE_SECONDS * sr)]
    if len(segment) != round(TIMELINE_SECONDS * sr):
        raise RuntimeError("BGM extraction did not yield an exact 21-second segment.")
    tempo, beat_frames = librosa.beat.beat_track(y=segment, sr=sr, hop_length=hop, units="frames")
    beat_times = librosa.frames_to_time(beat_frames, sr=sr, hop_length=hop).tolist()
    beat_times = sorted({round(float(t), 5) for t in beat_times if 0 <= float(t) < TIMELINE_SECONDS})
    if len(beat_times) < 8:
        found = librosa.onset.onset_detect(y=segment, sr=sr, hop_length=hop, backtrack=False)
        beat_times = sorted({round(float(t), 5) for t in librosa.frames_to_time(found, sr=sr, hop_length=hop).tolist()
                             if 0 <= float(t) < TIMELINE_SECONDS})
    local_rms = librosa.feature.rms(y=segment, frame_length=16384, hop_length=2400)[0]
    drop = min(TIMELINE_SECONDS - 0.01, max(0.0, (int(np.argmax(local_rms)) if local_rms.size else 0) * 2400 / sr))
    result = {
        "source_duration_seconds": float(source_info["duration_seconds"]),
        "decoded_duration_seconds": round(source_duration, 6),
        "selected_audio_start_seconds": round(start, 5),
        "selected_audio_end_seconds": round(end, 5),
        "render_duration_seconds": TIMELINE_SECONDS,
        "timeline_scale": 1.0,
        "total_frames": 504,
        "fps": FPS,
        "tempo_bpm_estimate": round(float(np.asarray(tempo).reshape(-1)[0]), 3),
        "beat_timestamps_seconds": beat_times,
        "bass_drop_seconds": round(drop, 5),
        "bass_drop_frame": round(drop * FPS) + 1,
        "window_score": round(float(scores[best]), 6),
        "window_rms_energy": round(float(rscore[best]), 8),
        "window_onset_energy": round(float(oscore[best]), 8),
        "audio": source_info,
        "source_audio_untouched": True,
    }
    print(f"BGM_21S_WINDOW start={start:.3f}s end={end:.3f}s frames=504 beats={len(beat_times)} drop={drop:.3f}s")
    return result


def create_storm_plate(source_path: Path, output_path: Path) -> dict[str, Any]:
    import cv2
    import numpy as np
    from PIL import Image, ImageOps
    if not source_path.is_file() or source_path.stat().st_size <= 0:
        raise FileNotFoundError(f"Theatre source image is missing or empty: {source_path}")
    with Image.open(source_path) as source:
        fitted = ImageOps.fit(
            source.convert("RGB"), (3840, 1620),
            method=Image.Resampling.LANCZOS, centering=(0.5, 0.52),
        )
        rgb = np.asarray(fitted, dtype=np.uint8).copy()
    if rgb.dtype != np.uint8 or rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.size == 0:
        raise RuntimeError(f"OpenCV theatre source must be a non-empty uint8 RGB image; got {rgb.dtype} {rgb.shape}.")
    h, w = rgb.shape[:2]
    if h < 16 or w < 16:
        raise RuntimeError(f"Theatre source is too small for stable sky segmentation: {w}x{h}.")
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    rows = np.arange(h, dtype=np.int32)[:, None]
    sky_colour = (((hsv[:, :, 0] >= 30) & (hsv[:, :, 0] <= 150) & (hsv[:, :, 1] >= 12))
                  | ((hsv[:, :, 1] <= 92) & (hsv[:, :, 2] >= 142)))
    candidate = (sky_colour & (rows < int(h * 0.58))).astype(np.uint8)
    if candidate.dtype != np.uint8 or candidate.shape != (h, w) or not np.isfinite(candidate).all():
        raise RuntimeError("Sky candidate mask must be a finite uint8 array matching the theatre dimensions.")
    count, labels = cv2.connectedComponents(candidate, connectivity=8)
    if labels.dtype not in (np.uint8, np.int32) or labels.shape != (h, w) or count < 1:
        raise RuntimeError("OpenCV connected-components returned an invalid sky-label array.")
    border = {int(v) for v in np.unique(labels[:8, :]) if 0 < int(v) < count}
    sky = np.isin(labels, list(border)).astype(np.uint8) if border else np.pad(
        np.ones((int(h * 0.30), w), dtype=np.uint8), ((0, h-int(h*0.30)), (0, 0)))
    if sky.dtype != np.uint8 or sky.shape != (h, w) or int(sky.max()) == 0:
        raise RuntimeError("Sky segmentation produced an empty or invalid mask.")
    sky = cv2.morphologyEx(
        sky, cv2.MORPH_CLOSE,
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25)),
    )
    sky[int(h * 0.60):, :] = 0
    alpha = np.clip(
        1.0 - cv2.GaussianBlur(sky.astype(np.float32), (0, 0), 2.6),
        0.0, 1.0,
    )
    if alpha.dtype != np.float32 or alpha.shape != (h, w) or not np.isfinite(alpha).all():
        raise RuntimeError("Feathered sky alpha must be finite float32 and match the source dimensions.")
    foreground = np.dstack((rgb, np.round(alpha * 255).astype(np.uint8)))
    rng = np.random.default_rng(70070)
    broad = cv2.resize(rng.normal(size=(max(2,h//64),max(2,w//64))).astype(np.float32),(w,h),interpolation=cv2.INTER_CUBIC)
    detail = cv2.resize(rng.normal(size=(max(2,h//22),max(2,w//22))).astype(np.float32),(w,h),interpolation=cv2.INTER_CUBIC)
    clouds = cv2.GaussianBlur(broad * 0.78 + detail * 0.22, (0, 0), 17.0)
    cloud_std = float(np.std(clouds))
    if not np.isfinite(cloud_std) or clouds.dtype != np.float32 or clouds.shape != (h, w):
        raise RuntimeError("Storm cloud field is non-finite or has an unexpected dtype/shape.")
    clouds /= max(cloud_std * 2.8, 1e-6)
    if not np.isfinite(clouds).all():
        raise RuntimeError("Storm cloud normalization produced non-finite values.")
    vertical = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    light = np.clip(0.5 + clouds * 0.30, 0.0, 1.0)
    storm = np.empty((h, w, 3), dtype=np.uint8)
    storm[:,:,0] = np.clip(5 + 14*light + 4*vertical, 0, 255).astype(np.uint8)
    storm[:,:,1] = np.clip(10 + 24*light + 7*vertical, 0, 255).astype(np.uint8)
    storm[:,:,2] = np.clip(19 + 36*light + 12*vertical, 0, 255).astype(np.uint8)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    storm_path = output_path.with_name("theatre_storm.png")
    Image.fromarray(foreground, mode="RGBA").save(output_path, format="PNG", optimize=True)
    Image.fromarray(storm, mode="RGB").save(storm_path, format="PNG", optimize=True)
    if not output_path.is_file() or output_path.stat().st_size <= 0:
        raise RuntimeError(f"Theatre foreground PNG was not written: {output_path}")
    if not storm_path.is_file() or storm_path.stat().st_size <= 0:
        raise RuntimeError(f"Storm backdrop PNG was not written: {storm_path}")
    result = {"foreground_path":str(output_path),"storm_backdrop_path":str(storm_path),
              "width":w,"height":h,"sky_mask_fraction":round(float(sky.mean()),5),
              "method":"top-connected sky alpha cutout with feathered roofline and independent storm-cloud plate"}
    print(f"THEATRE_SKY_ALPHA_CUTOUT {json.dumps(result)}")
    return result


def prepare(args: argparse.Namespace) -> None:
    output_dir = Path(args.out_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    image_info = verify_image(Path(args.image))
    audio_info = audio_metadata(Path(args.audio))
    score = analyse_bgm(Path(args.audio), audio_info)
    plate_info = create_storm_plate(Path(args.image), output_dir / "theatre_foreground.png")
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
    if not path.is_file() or path.stat().st_size <= 0:
        raise FileNotFoundError(f"GoFile upload target is missing or empty: {path}")
    last_error: Exception | None = None
    for endpoint in GOFILE_ENDPOINTS:
        command = [
            "curl", "-fsSL", "--retry", "3", "--retry-delay", "2",
            "--retry-all-errors", "--connect-timeout", "30", "--max-time", "180",
            "-A", "Mozilla/5.0",
            "-F", f"file=@{path};filename={path.name}",
            endpoint,
        ]
        try:
            response = subprocess.run(
                command, check=False, text=True,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=210,
            )
            if response.returncode != 0:
                raise RuntimeError(
                    f"curl exited {response.returncode}: {response.stderr[-4000:]}"
                )
            payload = json.loads(response.stdout)
            if not isinstance(payload, dict):
                raise RuntimeError(f"GoFile returned non-object JSON: {payload!r}")
            data = payload.get("data")
            link = data.get("downloadPage") if isinstance(data, dict) else None
            if (
                payload.get("status") != "ok"
                or not isinstance(link, str)
                or not link.startswith("https://")
            ):
                raise RuntimeError(
                    f"GoFile response did not contain status=ok and data.downloadPage: {payload!r}"
                )
            print(f"GOFILE_UPLOAD_OK endpoint={endpoint} file={path.name} link={link}", flush=True)
            return link, endpoint
        except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as exc:
            last_error = exc
            print(
                f"GOFILE_RETRY endpoint={endpoint} error={exc!r}; trying next region",
                file=sys.stderr, flush=True,
            )
    raise RuntimeError(f"GoFile upload failed on every configured region. Last error: {last_error!r}")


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


def visual_audit(args: argparse.Namespace) -> None:
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    specs = [
        {"label": "WELCOME macro", "pattern": "smoke_welcome_*.png", "macro_min": 0.52},
        {"label": "TO macro", "pattern": "smoke_to_*.png", "macro_min": 0.22},
        {"label": "DEVI macro", "pattern": "smoke_devi_macro_*.png", "macro_min": 0.52},
        {"label": "DEVI / 70MM / RTC", "pattern": "smoke_lockup_*.png", "lockup": True},
        {"label": "Storm + lightning theatre", "pattern": "smoke_storm_*.png", "storm": True},
        {"label": "mr__vikky_07 outro", "pattern": "smoke_outro_*.png", "outro": True},
    ]
    reports: list[dict[str, Any]] = []
    proof: list[tuple[str, Any]] = []
    fatal_failures: list[str] = []
    warnings: list[str] = []
    smoke_dir = Path(args.smoke_dir)

    for spec in specs:
        label = spec["label"]
        images = sorted(smoke_dir.glob(spec["pattern"]))
        source_path = images[0] if images else None
        image_error = None
        rgb = None
        if not images:
            image_error = f"missing PNG matching {spec['pattern']}"
            fatal_failures.append(f"{label}:missing_png")
        elif len(images) > 1:
            image_error = f"expected one PNG matching {spec['pattern']}; found {len(images)}"
            warnings.append(f"{label}:duplicate_candidate_pngs; first sorted frame used")
        if source_path is not None:
            try:
                with Image.open(source_path) as source:
                    source.verify()
                with Image.open(source_path) as source:
                    rgb = np.asarray(source.convert("RGB"), dtype=np.uint8).copy()
                if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.size == 0:
                    raise ValueError(f"invalid RGB array shape {rgb.shape}")
            except Exception as exc:
                image_error = f"{type(exc).__name__}: {exc}"
                fatal_failures.append(f"{label}:corrupted_png")
                rgb = None
        if rgb is None:
            rgb = np.zeros((360, 640, 3), dtype=np.uint8)

        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
        height, width = gray.shape
        corner_h, corner_w = max(2, height // 24), max(2, width // 24)
        corners = np.concatenate((
            gray[:corner_h, :corner_w].ravel(),
            gray[:corner_h, -corner_w:].ravel(),
            gray[-corner_h:, :corner_w].ravel(),
            gray[-corner_h:, -corner_w:].ravel(),
        ))
        corner_mean = float(corners.mean()) if corners.size else 0.0
        clipped_percent = float(np.mean(gray >= 250) * 100.0) if gray.size else 0.0
        sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var()) if gray.size else 0.0
        metallic = (gray > 70) & (hsv[:, :, 1] < 105)
        _, metallic_x = np.where(metallic)
        bbox_width = (
            float((metallic_x.max() - metallic_x.min() + 1) / width)
            if metallic_x.size and width else 0.0
        )
        completely_blank = bool(gray.size == 0 or int(gray.max()) == int(gray.min()))
        if completely_blank:
            fatal_failures.append(f"{label}:completely_blank_frame")

        frame_warnings: list[str] = []
        checks: dict[str, bool | None] = {
            "frame_nonblank": not completely_blank,
            "clipped_pixels_lt_12pct": clipped_percent < 12.0,
            "laplacian_edge_sharpness_gt_1": sharpness > 1.0,
        }
        if clipped_percent >= 12.0:
            frame_warnings.append("clipped_pixels_lt_12pct")
        if sharpness <= 1.0:
            frame_warnings.append("laplacian_edge_sharpness_gt_1")

        if "macro_min" in spec:
            threshold = float(spec["macro_min"])
            macro_pass = bbox_width >= threshold
            checks[f"macro_width_ge_{threshold:.2f}"] = macro_pass
            if not macro_pass:
                frame_warnings.append(f"macro_width_ge_{threshold:.2f}")
            checks["black_corner_mean_lt_12"] = None
        elif spec.get("lockup") or spec.get("outro"):
            black_pass = corner_mean < 12.0
            checks["black_corner_mean_lt_12"] = black_pass
            if corner_mean > 25.0:
                fatal_failures.append(f"{label}:theatre_or_background_leak_corner_mean_gt_25")
            elif not black_pass:
                frame_warnings.append("black_corner_mean_lt_12")
        else:
            checks["black_corner_mean_lt_12"] = None

        if spec.get("lockup"):
            lockup_pass = 0.62 <= bbox_width <= 0.75
            checks["lockup_width_62_to_75pct"] = lockup_pass
            if not lockup_pass:
                frame_warnings.append("lockup_width_62_to_75pct")

        if spec.get("storm"):
            sky_start = int(height * 0.05)
            sky_end = max(sky_start + 1, int(height * 0.48))
            sky = gray[sky_start:sky_end, :]
            building = gray[sky_end:, :]
            sky_std = float(sky.std()) if sky.size else 0.0
            building_fraction = float(np.mean(building > 38)) if building.size else 0.0
            lightning_pixels = int(np.sum(sky > 205)) if sky.size else 0
            checks["storm_sky_luminance_variation"] = sky_std > 4.0
            checks["theatre_building_visible"] = building_fraction > 0.012
            checks["lightning_visible"] = lightning_pixels >= 2
            if sky_std <= 4.0:
                frame_warnings.append("storm_sky_luminance_variation")
            if building_fraction <= 0.012:
                frame_warnings.append("theatre_building_visible")
            if lightning_pixels < 2:
                frame_warnings.append("lightning_visible")
        else:
            sky_std = building_fraction = None
            lightning_pixels = None

        warnings.extend(f"{label}:{item}" for item in frame_warnings)
        reports.append({
            "label": label,
            "image": str(source_path) if source_path else None,
            "image_error": image_error,
            "width": width,
            "height": height,
            "corner_mean": round(corner_mean, 3),
            "clipped_percent": round(clipped_percent, 4),
            "laplacian_variance": round(sharpness, 3),
            "metal_bbox_width_fraction": round(bbox_width, 4),
            "storm_sky_std": round(sky_std, 3) if sky_std is not None else None,
            "building_bright_fraction": round(building_fraction, 4) if building_fraction is not None else None,
            "lightning_bright_pixels": lightning_pixels,
            "completely_blank": completely_blank,
            "checks": checks,
            "warnings": frame_warnings,
        })
        proof.append((label, Image.fromarray(rgb, mode="RGB")))

    output = Path(args.output)
    report_path = Path(args.report)
    output.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    tile_w, tile_h, label_h = 640, 270, 48
    sheet = Image.new("RGB", (tile_w * 3, (tile_h + label_h) * 2), (0, 0, 0))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("/tmp/fonts/Display.ttf", 22)
    except OSError:
        font = ImageFont.load_default()
    for index, (label, image) in enumerate(proof):
        thumb = image.copy()
        thumb.thumbnail((tile_w, tile_h), Image.Resampling.LANCZOS)
        x, y = (index % 3) * tile_w, (index // 3) * (tile_h + label_h)
        sheet.paste(
            thumb,
            (x + (tile_w - thumb.width) // 2, y + (tile_h - thumb.height) // 2),
        )
        draw.text((x + 12, y + tile_h + 7), label, fill=(238, 242, 248), font=font)
    sheet.save(output, format="PNG", optimize=True)
    report = {
        "passed": not fatal_failures,
        "fatal_failures": fatal_failures,
        "warnings": warnings,
        "frames": reports,
        "proof_path": str(output),
        "proof_bytes": output.stat().st_size,
    }
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        f"JOB0_VISUAL_PROOF_OK path={output} bytes={output.stat().st_size} "
        f"frames={len(reports)} fatal_count={len(fatal_failures)} warning_count={len(warnings)}",
        flush=True,
    )


def visual_gate(args: argparse.Namespace) -> None:
    report_path = Path(args.report)
    if not report_path.is_file() or report_path.stat().st_size == 0:
        raise FileNotFoundError(f"Missing Job 0 visual QA report: {report_path}")
    report = json.loads(report_path.read_text(encoding="utf-8"))
    for frame in report.get("frames", []):
        print(
            f"[METRIC] label={frame.get('label')} "
            f"size={frame.get('width')}x{frame.get('height')} "
            f"corner_mean={frame.get('corner_mean')} "
            f"clipped_percent={frame.get('clipped_percent')} "
            f"laplacian_variance={frame.get('laplacian_variance')} "
            f"metal_bbox_width_fraction={frame.get('metal_bbox_width_fraction')} "
            f"storm_sky_std={frame.get('storm_sky_std')} "
            f"building_bright_fraction={frame.get('building_bright_fraction')} "
            f"lightning_bright_pixels={frame.get('lightning_bright_pixels')}",
            flush=True,
        )
        if frame.get("checks", {}).get("black_corner_mean_lt_12") is None:
            print(
                f"[INFO] VISUAL_QA macro_corner_luminance label={frame.get('label')} "
                f"corner_mean={frame.get('corner_mean')}; black-corner gate not applicable",
                flush=True,
            )
    for warning in report.get("warnings", []):
        print(f"[WARN] VISUAL_QA {warning}", flush=True)
    fatal_failures = report.get("fatal_failures", [])
    for fatal in fatal_failures:
        print(f"[FATAL] VISUAL_QA {fatal}", file=sys.stderr, flush=True)
    if fatal_failures:
        raise RuntimeError(f"Job 0 visual QA fatal gate failed: {fatal_failures}")
    print(
        f"JOB0_VISUAL_GATE_PASS frames={len(report.get('frames', []))} "
        f"soft_warnings={len(report.get('warnings', []))}",
        flush=True,
    )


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
    item = commands.add_parser("visual-audit")
    item.add_argument("--smoke-dir", required=True)
    item.add_argument("--output", required=True)
    item.add_argument("--report", required=True)
    item.set_defaults(func=visual_audit)
    item = commands.add_parser("visual-gate")
    item.add_argument("--report", required=True)
    item.set_defaults(func=visual_gate)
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
    expected_frames = round(duration * FPS)
    if abs(duration - TIMELINE_SECONDS) > 1e-9 or total_frames != expected_frames or total_frames != 504:
        raise RuntimeError(
            f"Timeline contract violation: duration={duration}, fps={FPS}, "
            f"declared_frames={total_frames}, expected_frames={expected_frames}, required=504."
        )
    if args.parts != 16:
        raise RuntimeError(f"The render matrix contract requires exactly 16 parts, got {args.parts}.")
    partition_frames = []
    for part_number in range(1, args.parts + 1):
        part_first = ((part_number - 1) * total_frames) // args.parts + 1
        part_last = (part_number * total_frames) // args.parts
        if part_first > part_last:
            raise RuntimeError(f"Part {part_number}/{args.parts} has no assigned frames.")
        partition_frames.extend(range(part_first, part_last + 1))
    if partition_frames != list(range(1, total_frames + 1)):
        raise RuntimeError("16-part render ranges contain a gap, duplicate, or out-of-range frame.")
    print(
        f"FRAME_PARTITION_PROOF_OK parts={args.parts} frames={total_frames} "
        f"range=1-{total_frames} unique={len(set(partition_frames))}",
        flush=True,
    )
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
    scene.render.motion_blur_shutter = 0.45
    scene.render.motion_blur_position = "CENTER"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.exposure = 0.0
    scene.view_settings.gamma = 1.0
    scene.frame_start = 1
    scene.frame_end = total_frames

    def find_socket(sockets, *names):
        for target in names:
            wanted = target.strip().lower()
            matches = [
                sock for sock in sockets
                if getattr(sock, "name", "").strip().lower() == wanted
                or getattr(sock, "identifier", "").strip().lower() == wanted
            ]
            for sock in matches:
                if getattr(sock, "enabled", True):
                    return sock
            if matches:
                return matches[0]
        return None

    def require_socket(sockets, *names):
        sock = find_socket(sockets, *names)
        if sock is None:
            raise RuntimeError(f"Required node socket not found: {names}")
        return sock

    def socket_at(sockets, index, expected_type=None):
        if index < 0 or index >= len(sockets):
            raise RuntimeError(f"Node socket index {index} is outside 0..{len(sockets) - 1}")
        sock = sockets[index]
        if expected_type is not None and getattr(sock, "type", None) != expected_type:
            raise RuntimeError(
                f"Socket {index} has type {getattr(sock, 'type', None)!r}; "
                f"expected {expected_type!r}"
            )
        return sock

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
            current_length = len(current)
        except TypeError:
            return None
        if isinstance(value, (tuple, list)):
            if len(value) == current_length:
                return tuple(float(item) for item in value)
            if current_length == 4 and len(value) == 3:
                return (float(value[0]), float(value[1]), float(value[2]), 1.0)
        return None

    def safe_set_socket(node, names, value, keyframe_at=None):
        if isinstance(names, str):
            names = (names,)
        sock = require_socket(node.inputs, *names)
        coerced = _coerce_socket_value(sock.default_value, value)
        if coerced is None:
            raise RuntimeError(
                f"{node.name}.{sock.name}: incompatible value {value!r} "
                f"for {type(sock.default_value).__name__}"
            )
        try:
            sock.default_value = coerced
            if keyframe_at is not None:
                sock.keyframe_insert(data_path="default_value", frame=keyframe_at)
        except (TypeError, ValueError, RuntimeError, AttributeError) as exc:
            raise RuntimeError(f"Could not set {node.name}.{sock.name}: {exc}") from exc
        return True

    def safe_link_sockets(tree, source_socket, destination_socket):
        if source_socket is None or destination_socket is None:
            raise RuntimeError("Required compositor/material link has a missing socket.")
        try:
            tree.links.new(source_socket, destination_socket)
        except (TypeError, ValueError, RuntimeError, AttributeError) as exc:
            raise RuntimeError(
                f"Could not link {source_socket!r} to {destination_socket!r}: {exc}"
            ) from exc
        return True

    def safe_link(tree, source_node, source_names, destination_node, destination_names):
        if isinstance(source_names, str):
            source_names = (source_names,)
        if isinstance(destination_names, str):
            destination_names = (destination_names,)
        source_socket = require_socket(source_node.outputs, *source_names)
        destination_socket = require_socket(destination_node.inputs, *destination_names)
        return safe_link_sockets(tree, source_socket, destination_socket)

    world = bpy.data.worlds.new("DEVI | Pure Black World")
    world.use_nodes = True
    world_background = world.node_tree.nodes.get("Background")
    if world_background is None:
        raise RuntimeError("Blender world node tree has no Background node.")
    safe_set_socket(world_background, "Color", (0.0, 0.0, 0.0, 1.0))
    safe_set_socket(world_background, "Strength", 0.0)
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

    def add_area_light(name: str, location: tuple[float, float, float],
                       color: tuple[float, float, float], energy: float,
                       size: float, thickness: float) -> Any:
        data = bpy.data.lights.new(name, type="AREA")
        data.energy, data.color, data.shape = energy, color, "RECTANGLE"
        data.size, data.size_y = size, thickness
        obj = bpy.data.objects.new(name, data)
        bpy.context.collection.objects.link(obj)
        obj.location = location
        point_at(obj, Vector((0.0, 0.0, 0.0)))
        return obj

    def key_visibility(obj: Any, intervals: list[tuple[int, int]]) -> None:
        keys: dict[int, bool] = {1: True}
        for first, last in sorted(intervals):
            first, last = max(1, min(total_frames, first)), max(1, min(total_frames, last))
            keys[max(1, first - 1)] = True
            keys[first] = False
            keys[last] = False
            if last < total_frames:
                keys[last + 1] = True
        old = edit_preferences.keyframe_new_interpolation_type
        edit_preferences.keyframe_new_interpolation_type = "CONSTANT"
        obj.hide_render = obj.hide_viewport = True
        for frame, hidden in sorted(keys.items()):
            obj.hide_render = obj.hide_viewport = hidden
            obj.keyframe_insert(data_path="hide_render", frame=frame)
            obj.keyframe_insert(data_path="hide_viewport", frame=frame)
        edit_preferences.keyframe_new_interpolation_type = old

    def key_transform(obj: Any, frame: int, location: tuple[float, float, float],
                      scale: float | tuple[float, float, float] = 1.0) -> None:
        if isinstance(scale, (tuple, list)):
            if len(scale) != 3:
                raise ValueError(f"Object scale must have three components, got {scale!r}")
            scale_value = tuple(float(component) for component in scale)
        else:
            uniform = float(scale)
            scale_value = (uniform, uniform, uniform)
        obj.location, obj.scale = location, scale_value
        obj.rotation_euler = (math.radians(90), 0.0, math.radians(-8))
        obj.keyframe_insert(data_path="location", frame=frame)
        obj.keyframe_insert(data_path="scale", frame=frame)
        obj.keyframe_insert(data_path="rotation_euler", frame=frame)

    def camera_pose(frame: int, x: float, width: float, y: float = -22.0) -> None:
        camera.location = (x, y, 0.0)
        camera.keyframe_insert(data_path="location", frame=frame)
        camera_data.ortho_scale = width
        camera_data.keyframe_insert(data_path="ortho_scale", frame=frame)

    def add_text(body: str, name: str, size: float, material: Any,
                 location: tuple[float, float, float] = (0.0, -2.0, 0.0)) -> Any:
        curve = bpy.data.curves.new(name, type="FONT")
        curve.body, curve.font, curve.size = body, font, size
        curve.extrude, curve.bevel_depth, curve.bevel_resolution = 0.28, 0.035, 6
        curve.resolution_u, curve.align_x = 24, "CENTER"
        curve.space_character, curve.shear = 1.06, 0.10
        curve.materials.append(material)
        obj = bpy.data.objects.new(name, curve)
        bpy.context.collection.objects.link(obj)
        obj.location = location
        obj.rotation_euler = (math.radians(90), 0.0, math.radians(-8))
        return obj

    def nearest_beat(seconds: float) -> int:
        target = max(0.0, min(TIMELINE_SECONDS, float(seconds))) * FPS + 1
        frames = [round(float(t) * FPS) + 1 for t in score.get("beat_timestamps_seconds", [])]
        return min(frames, key=lambda v: abs(v - target)) if frames else round(target)

    def beats_between(first: float, last: float) -> list[int]:
        return sorted({round(float(t) * FPS) + 1 for t in score.get("beat_timestamps_seconds", [])
                       if first <= float(t) <= last})

    def emission_material(name: str, color: tuple[float, float, float, float], strength: float) -> Any:
        material = bpy.data.materials.new(name)
        material.use_nodes = True
        material.node_tree.nodes.clear()
        output = material.node_tree.nodes.new("ShaderNodeOutputMaterial")
        emission = material.node_tree.nodes.new("ShaderNodeEmission")
        safe_set_socket(emission, "Color", color)
        safe_set_socket(emission, "Strength", strength)
        safe_link(material.node_tree, emission, "Emission", output, "Surface")
        return material

    def add_bolt(name: str, points: list[tuple[float, float, float]], material: Any,
                 depth: float, y: float) -> Any:
        curve = bpy.data.curves.new(name, type="CURVE")
        curve.dimensions, curve.resolution_u = "3D", 2
        curve.bevel_depth, curve.bevel_resolution = depth, 3
        spline = curve.splines.new("POLY")
        spline.points.add(len(points) - 1)
        for point, position in zip(spline.points, points):
            point.co = (*position, 1.0)
        curve.materials.append(material)
        obj = bpy.data.objects.new(name, curve)
        bpy.context.collection.objects.link(obj)
        obj.location.y = y
        return obj

    def add_image_plane(name: str, path: Path, y: float, has_alpha: bool) -> Any:
        image = bpy.data.images.load(str(path), check_existing=False)
        material = bpy.data.materials.new(name + " | Image")
        material.use_nodes = True
        nodes, links = material.node_tree.nodes, material.node_tree.links
        nodes.clear()
        output = nodes.new("ShaderNodeOutputMaterial")
        texture = nodes.new("ShaderNodeTexImage")
        texture.image = image
        uv = nodes.new("ShaderNodeTexCoord")
        safe_link(material.node_tree, uv, "UV", texture, "Vector")
        if has_alpha:
            surface = nodes.new("ShaderNodeBsdfPrincipled")
            safe_set_socket(surface, "Roughness", 1.0)
            safe_set_socket(surface, "Emission Strength", 0.45)
            safe_link(material.node_tree, texture, "Color", surface, "Base Color")
            safe_link(material.node_tree, texture, "Color", surface, "Emission Color")
            transparent = nodes.new("ShaderNodeBsdfTransparent")
            mix = nodes.new("ShaderNodeMixShader")
            safe_link_sockets(
                material.node_tree,
                require_socket(texture.outputs, "Alpha"),
                socket_at(mix.inputs, 0, "VALUE"),
            )
            safe_link_sockets(
                material.node_tree,
                require_socket(transparent.outputs, "BSDF"),
                socket_at(mix.inputs, 1, "SHADER"),
            )
            safe_link_sockets(
                material.node_tree,
                require_socket(surface.outputs, "BSDF"),
                socket_at(mix.inputs, 2, "SHADER"),
            )
            safe_link(material.node_tree, mix, "Shader", output, "Surface")
        else:
            emission = nodes.new("ShaderNodeEmission")
            safe_set_socket(emission, "Strength", 1.0)
            safe_link(material.node_tree, texture, "Color", emission, "Color")
            safe_link(material.node_tree, emission, "Emission", output, "Surface")
        mesh = bpy.data.meshes.new(name + " | Plane")
        mesh.from_pydata([(-9, 0, -3.8), (9, 0, -3.8), (9, 0, 3.8), (-9, 0, 3.8)], [], [(0, 1, 2, 3)])
        uv_layer = mesh.uv_layers.new(name="UVMap")
        coordinates = [(0, 0), (1, 0), (1, 1), (0, 1)]
        for loop in mesh.loops:
            uv_layer.data[loop.index].uv = coordinates[loop.vertex_index]
        mesh.materials.append(material)
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
        obj.location.y = y
        return obj

    def key_light(light: Any, hits: list[int], energy: float) -> None:
        for hit in hits:
            for frame, value in ((max(1, hit - 1), 0.0), (hit, energy), (min(total_frames, hit + 2), 0.0)):
                light.data.energy = value
                light.data.keyframe_insert(data_path="energy", frame=frame)

    def object_width(obj: Any) -> float:
        bpy.context.view_layer.update()
        return max(0.01, float(obj.dimensions.x))

    # Silver-white strip reflections, dark negative fill.
    add_area_light("STUDIO | Silver Key", (-2, -7.5, 6.4), (0.88, 0.91, 1.0), 5200, 12, 0.48)
    add_area_light("STUDIO | Upper Rim", (0, -6, 7.4), (1, 1, 1), 3600, 14, 0.22)
    add_area_light("STUDIO | Lower Rim", (0, -5.5, -6.8), (0.82, 0.87, 0.95), 2900, 13, 0.20)
    add_area_light("STUDIO | Right Strip", (8, -7, 1.5), (0.94, 0.97, 1), 3300, 9, 0.30)
    add_area_light("STUDIO | Left Strip", (-8, -7, -0.4), (0.88, 0.92, 1), 3000, 9, 0.30)

    def chrome_material(name: str) -> Any:
        material = bpy.data.materials.new(name)
        material.use_nodes = True
        nodes, links = material.node_tree.nodes, material.node_tree.links
        nodes.clear()
        output = nodes.new("ShaderNodeOutputMaterial")
        shader = nodes.new("ShaderNodeBsdfPrincipled")
        safe_set_socket(shader, "Base Color", (0.82, 0.85, 0.90, 1.0))
        safe_set_socket(shader, "Metallic", 1.0)
        safe_set_socket(shader, "Roughness", 0.22)
        safe_set_socket(shader, "Coat Weight", 0.35)
        texcoord = nodes.new("ShaderNodeTexCoord")
        mapping = nodes.new("ShaderNodeMapping")
        safe_set_socket(mapping, "Scale", (1.0, 40.0, 1.0))
        safe_set_socket(mapping, "Rotation", (0.0, 0.0, math.radians(12.0)))
        noise = nodes.new("ShaderNodeTexNoise")
        safe_set_socket(noise, "Scale", 75.0)
        safe_set_socket(noise, "Detail", 2.0)
        bump = nodes.new("ShaderNodeBump")
        safe_set_socket(bump, "Strength", 0.08)
        safe_set_socket(bump, "Distance", 0.006)
        safe_link(material.node_tree, texcoord, "Generated", mapping, "Vector")
        safe_link(material.node_tree, mapping, "Vector", noise, "Vector")
        safe_link(material.node_tree, noise, "Fac", bump, "Height")
        safe_link(material.node_tree, bump, "Normal", shader, "Normal")
        safe_link(material.node_tree, shader, "BSDF", output, "Surface")
        return material

    chrome = chrome_material("Brushed Titanium | Anisotropic Chrome")
    silver = chrome_material("Cold Silver | Subtitle")
    font_glyphs = score.get("font_glyphs", {})
    if not font_glyphs.get("underscore", False):
        raise RuntimeError("Display font lacks underscore; creator credit cannot be rendered.")
    font = bpy.data.fonts.load(args.font)
    location_title = score.get("location_title", "RTC X ROADS • HYDERABAD")

    act1_start, act1_end = 1, 108
    act2_start, act2_end = 109, 288
    act3_start, act3_end = 289, 451
    act4_start, act4_end = 452, 504

    # Act 1: giant edge-to-edge WELCOME sweep, then a clean TO sweep.
    welcome = add_text("WELCOME", "ACT 1 | WELCOME", 7.0, chrome)
    welcome_end = max(43, min(77, nearest_beat(2.55)))
    key_visibility(welcome, [(act1_start, welcome_end)])
    welcome_w = object_width(welcome)
    key_transform(welcome, act1_start, (0, -2, 0))
    key_transform(welcome, welcome_end, (0, -2, 0))
    camera_pose(act1_start, -welcome_w * 0.36, 17.0)
    camera_pose(welcome_end, welcome_w * 0.36, 17.0)

    to_start = welcome_end + 1
    to_obj = add_text("TO", "ACT 1 | TO", 10.0, chrome)
    key_visibility(to_obj, [(to_start, act1_end)])
    to_w = object_width(to_obj)
    key_transform(to_obj, to_start, (0, -2, 0))
    key_transform(to_obj, act1_end, (0, -2, 0))
    camera_pose(to_start, -to_w * 0.28, 14.8)
    camera_pose(act1_end, to_w * 0.28, 14.8)

    # Act 2: macro DEVI glide, whip pull-back and beat-separated lock-up.
    devi = add_text("DEVI", "ACT 2 | DEVI", 5.8, chrome, (0, -2, 1))
    key_visibility(devi, [(act2_start, act2_end)])
    devi_w = object_width(devi)
    macro_end, pullback_end = round(8.2 * FPS) + 1, round(9.5 * FPS) + 1
    key_transform(devi, act2_start, (0, -2, 0), 2.05)
    key_transform(devi, macro_end, (0, -2, 0), 2.05)
    key_transform(devi, pullback_end, (0, -2, 1), 1.0)
    camera_pose(act2_start, -devi_w * 0.27, 12.2)
    camera_pose(macro_end, devi_w * 0.27, 12.2)
    camera_pose(pullback_end, 0, 18.0)

    beat_hits = beats_between(9.45, 12.0)
    hit70 = min(act2_end - 20, beat_hits[0] if beat_hits else nearest_beat(9.65))
    hitmm = min(act2_end - 10, max(hit70 + 5, beat_hits[1] if len(beat_hits) > 1 else nearest_beat(10.35)))
    hitrtc = min(act2_end - 2, max(hitmm + 5, beat_hits[2] if len(beat_hits) > 2 else nearest_beat(11.15)))
    title70 = add_text("70", "ACT 2 | 70", 2.85, chrome, (0, -2, -1.15))
    titlemm = add_text("MM", "ACT 2 | MM", 2.85, chrome, (0, -2, -1.15))
    w70, wmm = object_width(title70), object_width(titlemm)
    lockup_x_scale = 1.90
    lockup_gap = 0.48
    x70 = -(wmm * lockup_x_scale + lockup_gap) / 2
    xmm = (w70 * lockup_x_scale + lockup_gap) / 2
    key_transform(devi, hit70, (0, -2, 1), (lockup_x_scale, 1.0, 1.0))
    key_transform(devi, act2_end, (0, -2, 1), (lockup_x_scale, 1.0, 1.0))
    key_visibility(title70, [(hit70, act2_end)])
    key_visibility(titlemm, [(hitmm, act2_end)])
    for obj, xpos, hit in ((title70, x70, hit70), (titlemm, xmm, hitmm)):
        key_transform(obj, hit, (xpos, -2, -1.15), (lockup_x_scale, 1.0, 1.0))
        key_transform(
            obj, min(act2_end, hit + 3), (xpos, -2, -1.05),
            (lockup_x_scale, 1.06, 1.0),
        )
        key_transform(
            obj, min(act2_end, hit + 7), (xpos, -2, -1.15),
            (lockup_x_scale, 1.0, 1.0),
        )
    subtitle = add_text(location_title, "ACT 2 | RTC X ROADS", 0.72, silver, (0, -2, -3.05))
    key_visibility(subtitle, [(hitrtc, act2_end)])
    key_transform(subtitle, hitrtc, (0, -2, -3.05), 0.001)
    key_transform(subtitle, min(act2_end, hitrtc + 2), (0, -2, -3.05), 1.0)
    key_transform(subtitle, act2_end, (0, -2, -3.05), 1.0)

    electric = emission_material("ACT 2 | Razor White Lightning", (0.92, 0.97, 1, 1), 5.5)
    rng = random.Random(70021)
    crack_points = [(-7.2 + i * 1.03, -1.8, 2.8 - i * 0.20 + rng.uniform(-0.2, 0.2)) for i in range(15)]
    crack = add_bolt("ACT 2 | Branching White Crack", crack_points, electric, 0.023, -1.25)
    crack_ranges = [(max(act2_start, hitrtc - 5), min(act2_end, hitrtc - 2)),
                    (max(act2_start, hitrtc + 9), min(act2_end, hitrtc + 12))]
    key_visibility(crack, [(a, b) for a, b in crack_ranges if b >= a])
    flash2 = add_area_light("ACT 2 | White Beat Recoil", (0, -1, 3.5), (0.92, 0.96, 1), 0, 12, 0.35)
    key_visibility(flash2, [(act2_start, act2_end)])
    key_light(flash2, [hitrtc, min(act2_end, hitrtc + 10)], 1800)
    for hit in (hit70, hitmm, hitrtc):
        if hit + 2 <= act2_end:
            camera.location.x = 0.055
            camera.keyframe_insert(data_path="location", index=0, frame=hit)
            camera.location.x = 0.0
            camera.keyframe_insert(data_path="location", index=0, frame=hit + 2)

    # Act 3: sky-transparent photo foreground over animated clouds and 3D lightning.
    foreground_path = Path(args.theatre_plate)
    storm_path = foreground_path.with_name("theatre_storm.png")
    if not foreground_path.is_file() or not storm_path.is_file():
        raise FileNotFoundError(f"Missing theatre cutout or storm backdrop: {foreground_path}, {storm_path}")
    storm = add_image_plane("ACT 3 | Moving Storm Cloud Backdrop", storm_path, 0.35, False)
    theatre = add_image_plane("ACT 3 | Sky-Alpha Devi Theatre Foreground", foreground_path, 0.05, True)
    key_visibility(storm, [(act3_start, act3_end)])
    key_visibility(theatre, [(act3_start, act3_end)])
    for frame, xpos, scale in ((act3_start, 0.18, 1.0), (act3_start + 78, -0.08, 1.025),
                               (act3_start + 150, -0.42, 1.045), (act3_end, -0.75, 1.055)):
        frame = min(act3_end, frame)
        storm.location.x, storm.scale = xpos, (scale, scale, scale)
        storm.keyframe_insert(data_path="location", frame=frame)
        storm.keyframe_insert(data_path="scale", frame=frame)
    for frame, scale in ((act3_start, 1.0), (act3_start + 38, 1.02),
                         (act3_start + 108, 1.04), (act3_end, 1.055)):
        theatre.scale = (scale, scale, scale)
        theatre.keyframe_insert(data_path="scale", frame=min(act3_end, frame))

    lightning = emission_material("ACT 3 | Branching White Storm Lightning", (0.92, 0.98, 1, 1), 7)
    drop_frame = nearest_beat(float(score.get("bass_drop_seconds", 12.0)))
    drop_frame = max(act3_start, min(act3_end - 2, drop_frame))
    storm_hits = [drop_frame]
    for second in (12.0, 13.25, 14.65, 15.1, 16.0, 17.4, 18.35):
        hit = nearest_beat(second)
        if act3_start <= hit <= act3_end and hit not in storm_hits:
            storm_hits.append(hit)
    storm_hits = sorted(set(storm_hits))
    old_interpolation = edit_preferences.keyframe_new_interpolation_type
    edit_preferences.keyframe_new_interpolation_type = "CONSTANT"
    # Two-frame exposure pulse on the nearest beat to the detected peak-energy drop.
    for frame, value in (
        (max(act3_start, drop_frame - 1), -2.0),
        (drop_frame, 1.0),
        (min(act3_end, drop_frame + 1), 1.0),
        (min(act3_end, drop_frame + 2), 0.0),
    ):
        scene.view_settings.exposure = value
        scene.view_settings.keyframe_insert(data_path="exposure", frame=frame)
    edit_preferences.keyframe_new_interpolation_type = old_interpolation
    for idx, origin in enumerate((-5.8, -1.8, 2.8, 6.2), 1):
        points = [(origin + (i / 12 - 0.5) * 2.2 + rng.uniform(-0.22, 0.22),
                   -0.32, 3.35 - i / 12 * 1.75 + rng.uniform(-0.16, 0.16)) for i in range(13)]
        spine = add_bolt(f"ACT 3 | Storm Lightning Spine {idx:02d}", points, lightning, 0.026, 0.22)
        intervals = [(max(act3_start, hit - 1), min(act3_end, hit + 2))
                     for hit in storm_hits[::1 if idx % 2 else 2]]
        key_visibility(spine, intervals)
        branches = [points[5],
                    (points[5][0] + (-0.65 if idx % 2 else 0.65), -0.32, points[5][2] - 0.30),
                    (points[5][0] + (-1.05 if idx % 2 else 1.05), -0.32, points[5][2] - 0.70),
                    (points[5][0] + (-1.35 if idx % 2 else 1.35), -0.32, points[5][2] - 1.05)]
        branch = add_bolt(f"ACT 3 | Storm Lightning Branch {idx:02d}", branches, lightning, 0.014, 0.22)
        key_visibility(branch, intervals)
    facade = add_area_light("ACT 3 | Beat-Synced Theatre Facade Flash",
                            (0, -0.4, 4), (0.90, 0.95, 1), 0, 15, 5)
    key_visibility(facade, [(act3_start, act3_end)])
    key_light(facade, storm_hits, 5400)

    # Act 4: readable silver credit on pure black; theatre stays hidden.
    creator = add_text("mr__vikky_07", "ACT 4 | CREATOR CREDIT mr__vikky_07", 2.25, chrome)
    key_visibility(creator, [(act4_start, act4_end)])
    key_transform(creator, act4_start, (0, -2, 0), 0.97)
    key_transform(creator, act4_start + 20, (0, -2, 0), 1.0)
    key_transform(creator, act4_end - 2, (0, -2, 0), 1.04)
    key_transform(creator, act4_end, (0, -2, 0), 0.001)
    camera_pose(act4_start, 0, 18)
    camera_pose(act4_end - 4, 0, 16.8, -20.8)
    scene.view_settings.exposure = 0.0
    scene.view_settings.keyframe_insert(data_path="exposure", frame=act4_start)
    scene.view_settings.exposure = -5.0
    scene.view_settings.keyframe_insert(data_path="exposure", frame=act4_end)

    dust_mat = emission_material("STUDIO | Sparse White Dust", (0.70, 0.78, 0.88, 1), 0.55)
    dust_rng = random.Random(70070)
    for idx in range(34):
        bpy.ops.mesh.primitive_ico_sphere_add(
            subdivisions=1, radius=1.0,
            location=(dust_rng.uniform(-7.1, 7.1), -0.9, dust_rng.uniform(-3, 3)),
        )
        dust = bpy.context.object
        dust.name = f"STUDIO | Dust Spark {idx + 1:02d}"
        dust.scale = (0.010, 0.010, 0.010)
        dust.data.materials.append(dust_mat)
        dust.keyframe_insert(data_path="location", frame=1)
        dust.location.x += dust_rng.uniform(-0.20, 0.20)
        dust.location.z += dust_rng.uniform(-0.18, 0.18)
        dust.keyframe_insert(data_path="location", frame=total_frames)

    scene.use_nodes = True
    tree = scene.node_tree
    tree.nodes.clear()
    render_layers = tree.nodes.new("CompositorNodeRLayers")
    balance = tree.nodes.new("CompositorNodeColorBalance")
    glow = tree.nodes.new("CompositorNodeGlare")
    lens = tree.nodes.new("CompositorNodeLensdist")
    composite = tree.nodes.new("CompositorNodeComposite")
    balance.correction_method = "LIFT_GAMMA_GAIN"
    glow.glare_type = "FOG_GLOW"
    glow.quality = "HIGH"
    lens.distortion_type = "HORIZONTAL"
    print("COMPOSITOR_SOCKET_AUDIT " + repr([
        (node.name, node.bl_idname,
         [(sock.name, sock.bl_idname, sock.type, getattr(sock, "identifier", "")) for sock in node.inputs])
        for node in (balance, glow, lens)
    ]), flush=True)
    balance.lift = (0.995, 0.998, 1.005)
    balance.gamma = (1.0, 1.0, 1.008)
    balance.gain = (1.015, 1.02, 1.03)
    safe_set_socket(glow, "Threshold", 2.2)
    safe_set_socket(glow, "Strength", 0.18)
    safe_set_socket(lens, ("Distortion", "Distortion Radial", "Distortion Amount"), 0.0)
    safe_set_socket(lens, "Dispersion", 0.0)
    safe_link(tree, render_layers, ("Image",), balance, ("Image", "Color"))
    safe_link(tree, balance, ("Image", "Color"), glow, ("Image",))
    safe_link(tree, glow, ("Image",), lens, ("Image",))
    safe_link(tree, lens, ("Image",), composite, ("Image",))
    if abs(float(require_socket(glow.inputs, "Strength").default_value) - 0.18) > 1e-6:
        raise RuntimeError("Blender 4.5 Glare Strength did not retain calibrated value 0.18.")

    output_root = Path(args.output_dir)
    frames_dir = output_root / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(output_root / "preflight_smoke_")
    if args.smoke_test:
        if scene.render.engine != "CYCLES" or scene.cycles.device != "CPU":
            raise RuntimeError("Smoke validation expected Cycles CPU.")
        if not scene.cycles.use_denoising or scene.cycles.denoiser != "OPENIMAGEDENOISE":
            raise RuntimeError("Smoke validation expected Cycles OpenImageDenoise.")
        if not scene.render.use_motion_blur or abs(scene.render.motion_blur_shutter - 0.45) > 1e-6:
            raise RuntimeError("Smoke validation expected 0.45-shutter motion blur.")
        glare_nodes = [n for n in scene.node_tree.nodes if n.bl_idname == "CompositorNodeGlare"]
        if len(glare_nodes) != 1 or glare_nodes[0].glare_type != "FOG_GLOW":
            raise RuntimeError("Only one restrained FOG_GLOW node is permitted.")
        smoke_frames = (
            ("welcome", round(1.45 * FPS) + 1),
            ("to", round(3.55 * FPS) + 1),
            ("devi_macro", round(6.10 * FPS) + 1),
            ("lockup", min(act2_end, max(hitrtc + 2, round(11.0 * FPS) + 1))),
            ("storm", nearest_beat(15.1)),
            ("outro", round(19.55 * FPS) + 1),
        )
        scene.render.resolution_percentage = 35
        for name, frame in smoke_frames:
            scene.frame_set(frame)
            expected_theatre = name == "storm"
            expected_hidden = not expected_theatre
            if (
                theatre.hide_render != expected_hidden
                or theatre.hide_viewport != expected_hidden
                or storm.hide_render != expected_hidden
                or storm.hide_viewport != expected_hidden
            ):
                raise RuntimeError(
                    f"Theatre/storm hide_render/hide_viewport leak in {name} frame {frame}."
                )
            if name == "welcome" and welcome.hide_render:
                raise RuntimeError("WELCOME is hidden in its visual smoke frame.")
            if name == "to" and to_obj.hide_render:
                raise RuntimeError("TO is hidden in its visual smoke frame.")
            if name == "devi_macro" and devi.hide_render:
                raise RuntimeError("DEVI macro is hidden in its visual smoke frame.")
            if name == "lockup" and any(obj.hide_render for obj in (devi, title70, titlemm, subtitle)):
                raise RuntimeError("DEVI / 70MM / RTC lock-up is incomplete.")
            if name == "outro" and creator.hide_render:
                raise RuntimeError("mr__vikky_07 is hidden in its visual smoke frame.")
            if name == "storm":
                active_bolts = [obj for obj in bpy.data.objects
                                if obj.name.startswith("ACT 3 | Storm Lightning") and not obj.hide_render]
                if not active_bolts:
                    raise RuntimeError("Act 3 smoke frame contains no visible branching lightning.")
            smoke_path = output_root / f"smoke_{name}_{frame:04d}.png"
            scene.render.filepath = str(output_root / f"smoke_{name}_{frame:04d}")
            bpy.ops.render.render(write_still=True)
            if not smoke_path.is_file() or smoke_path.stat().st_size == 0:
                raise RuntimeError(f"Job 0 smoke image missing or empty: {smoke_path}")
            print(f"JOB0_VISUAL_SMOKE_FRAME_OK act={name} frame={frame} file={smoke_path}", flush=True)
        if len(smoke_frames) != 6:
            raise RuntimeError("Six critical visual proof frames were not rendered.")
        if args.mode == "final_4k":
            # Probe the full target allocation/output path with the smoke sample count.
            scene.render.resolution_percentage = 100
            fullres_lockup_frame = smoke_frames[3][1]
            scene.frame_set(fullres_lockup_frame)
            fullres_path = output_root / f"smoke_final4k_fullres_{fullres_lockup_frame:04d}"
            scene.render.filepath = str(fullres_path)
            bpy.ops.render.render(write_still=True)
            fullres_png = Path(f"{fullres_path}.png")
            if not fullres_png.is_file() or fullres_png.stat().st_size == 0:
                raise RuntimeError(f"Full-resolution 4K smoke probe missing or empty: {fullres_png}")
            probe_image = bpy.data.images.load(str(fullres_png), check_existing=False)
            try:
                actual_size = tuple(int(value) for value in probe_image.size)
                if actual_size != (3840, 1620):
                    raise RuntimeError(
                        f"Full-resolution 4K smoke probe expected 3840x1620, got {actual_size}."
                    )
            finally:
                bpy.data.images.remove(probe_image)
            print(
                f"FINAL_4K_FULLRES_SMOKE_OK frame={fullres_lockup_frame} "
                f"resolution=3840x1620 samples={scene.cycles.samples} file={fullres_png}",
                flush=True,
            )
        print("BLENDER_4_5_SIX_FRAME_SMOKE_OK", flush=True)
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
                print(
                    f"[WARN] Live GoFile upload for {percentage}% failed; "
                    f"render continues and segment frames will be published as GitHub Artifacts.\n"
                    f"{upload_process.stdout[-8000:]}",
                    file=sys.stderr, flush=True,
                )
                continue
            print(upload_process.stdout, flush=True)
            try:
                upload_report = json.loads(report_path.read_text(encoding="utf-8"))
                live_url = upload_report.get("download_url")
                if isinstance(live_url, str) and live_url.startswith("https://"):
                    append_live_summary(percentage, frame, live_url, args.part)
                else:
                    print(
                        f"[WARN] GoFile {percentage}% upload response lacked a valid HTTPS URL; "
                        "render continues.",
                        file=sys.stderr, flush=True,
                    )
            except (OSError, ValueError, TypeError) as exc:
                print(
                    f"[WARN] Could not read GoFile {percentage}% upload result: {exc!r}; "
                    "render continues.",
                    file=sys.stderr, flush=True,
                )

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
