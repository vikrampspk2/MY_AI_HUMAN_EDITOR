"""Final parallel CPU compositor & encoder — V2 Cinema-Grade (ZERO fake 2D smoke/lightning/text).

Composites:
  - F1..335: genuine Blender 4.5.18 Cycles hero renders (strictly monochrome dark brushed silver)
             with stacked horizontal shutter trails on fast whip frames (F1-10, F86-106, F183-206,
             F328-335) and clean smash dissolve into Act 4 at F331..335.
  - F336..477: crisp warm natural true-color Devi 70MM facade over genuine Blender 4.5.18
               dark charcoal 3D volumetric storm sky + continuous razor-thin fractal 3D lightning
               all the way to F477, via locked feathered roofline sky_matte.png, cubic ease-out
               pull-back 1.85x -> 1.0x (F336..408), entry motion blur (F336..348).
  - Dual masters:
      1. DEVI_70MM_THEATRE_CLEAN.mp4 (100% clean)
      2. DEVI_70MM_THEATRE_mr_vikky__07.mp4 (genuine 3D brushed gunmetal-silver Blender watermark)
"""
import argparse
import json
import os
import shutil
import subprocess
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

import common as C

ROOT = Path(__file__).resolve().parents[1]
PHOTO = ROOT / "4ec806eb-e90b-4500-baae-46ed0eba9b3f.png"
W, H = C.W, C.H
ZMAX = 1.85
FADE_OUT_SEC = 0.6
CTX = {}


def cover_crop(img, target_w, target_h, roof_frac):
    """Cover-crop photo/matte to 21:9 keeping full warm theatre & roofline well-framed."""
    k = max(target_w / img.shape[1], target_h / img.shape[0])
    resized = cv2.resize(
        img,
        (max(target_w, round(img.shape[1] * k)), max(target_h, round(img.shape[0] * k))),
        interpolation=cv2.INTER_LANCZOS4 if k >= 1.0 else cv2.INTER_AREA,
    )
    y_max = max(0, resized.shape[0] - target_h)
    y0 = int(np.clip(roof_frac * resized.shape[0] - 0.14 * target_h, 0, y_max))
    x0 = (resized.shape[1] - target_w) // 2
    return resized[y0:y0 + target_h, x0:x0 + target_w]


def _init_worker(build_str):
    cv2.setNumThreads(1)
    build = Path(build_str)
    photo = cv2.imread(str(PHOTO), cv2.IMREAD_COLOR)
    if photo is None:
        raise RuntimeError(f"cannot read {PHOTO}")
    alpha = cv2.imread(str(build / "sky_matte.png"), cv2.IMREAD_GRAYSCALE)
    if alpha is None:
        raise RuntimeError(f"missing {build / 'sky_matte.png'}")
    sky_rows = np.where((alpha < 128).mean(axis=1) > 0.04)[0]
    roof = float(sky_rows[0]) / alpha.shape[0] if len(sky_rows) else 0.18

    # Keep Devi 70MM theatre building 100% crisp warm natural true-color (NEVER tint blue or darken)
    photo_fit = cover_crop(photo, W, H, roof).astype(np.float32) / 255.0
    alpha_fit = cover_crop(alpha, W, H, roof).astype(np.float32)[..., None] / 255.0
    CTX.update(build=build, photo=photo_fit, alpha=alpha_fit)


def _zoom_frame(img, z):
    if z <= 1.0005:
        return img
    cx, cy = W * 0.5, H * 0.5
    m = np.float32([[z, 0.0, cx - z * cx], [0.0, z, cy - z * cy]])
    return cv2.warpAffine(img, m, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def _directional_shutter_blur(img, radius_px):
    """Crisp Gaussian-weighted horizontal shutter motion trail (AE Force Motion Blur feel)."""
    k = int(radius_px) | 1
    if k < 3:
        return img
    # Build 1D horizontal kernel peaking at center with crisp silky motion falloff
    return cv2.GaussianBlur(img, (k, 1), sigmaX=k * 0.28, sigmaY=0.1, borderType=cv2.BORDER_REPLICATE)


def _whip_blur_radius(f):
    """Stacked directional shutter trail radius on fast whip windows only."""
    if 1 <= f <= 10:
        return 3 + 38 * ((11 - f) / 10.0) ** 1.5
    if 86 <= f <= 106:
        bell = 1.0 - abs(f - 96) / 11.0
        return 3 + 52 * max(0.0, bell) ** 1.2
    if 183 <= f <= 206:
        bell = 1.0 - abs(f - 194) / 12.0
        return 3 + 34 * max(0.0, bell) ** 1.4
    if 328 <= f <= 335:
        return 3 + 58 * ((f - 327) / 8.0) ** 1.4
    return 0


def _theatre_frame(f):
    """Composite crisp warm theatre photo over genuine Blender dark charcoal 3D storm sky."""
    sky_path = CTX["build"] / "frames" / f"sky_{f:04d}.png"
    sky_img = cv2.imread(str(sky_path), cv2.IMREAD_COLOR)
    if sky_img is None:
        raise RuntimeError(f"missing Blender storm sky frame {f}: {sky_path}")
    if (sky_img.shape[1], sky_img.shape[0]) != (W, H):
        sky_img = cv2.resize(sky_img, (W, H), interpolation=cv2.INTER_CUBIC)
    sky_f = sky_img.astype(np.float32) / 255.0

    a = CTX["alpha"]
    t = min(max((f - C.ACT4) / (408 - C.ACT4), 0.0), 1.0)
    z = 1.0 + (ZMAX - 1.0) * ((1.0 - t) ** 3)  # cubic ease-out 1.85x -> 1.0x by F408

    photo_z = _zoom_frame(CTX["photo"], z)
    alpha_z = _zoom_frame(a[..., 0], z)[..., None]

    # Building stays 100% warm true-color; dark storm sky + razor lightning fill behind roofline
    out = np.clip(photo_z * (1.0 - alpha_z) + sky_f * alpha_z, 0.0, 1.0)

    # Heavy directional entry motion blur settling cleanly F336..348
    if f <= 348:
        rad = 3 + 64 * (((349 - f) / 13.0) ** 1.8)
        out = _directional_shutter_blur(out, rad)
    return out


def _hero_frame(f):
    """Read genuine Blender 4.5.18 hero frame (strictly monochrome dark gunmetal silver/white)."""
    path = CTX["build"] / "frames" / f"hero_{f:04d}.png"
    img = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if img is None:
        raise RuntimeError(f"missing Blender hero frame {f}: {path}")
    if (img.shape[1], img.shape[0]) != (W, H):
        img = cv2.resize(img, (W, H), interpolation=cv2.INTER_CUBIC)
    grey = cv2.cvtColor(img.astype(np.float32) / 255.0, cv2.COLOR_BGR2GRAY)
    out = cv2.merge([grey, grey, grey])

    # Crisp directional shutter motion trail on fast whip windows
    rad = _whip_blur_radius(f)
    if rad >= 3:
        out = _directional_shutter_blur(out, rad)

    # Intense whip/zoom smash dissolve into Act 4 theatre reveal (F331..335)
    if f >= 331:
        mix = (f - 330) / 6.0
        rev = _theatre_frame(C.ACT4)
        out = out * (1.0 - mix) + rev * mix
    return np.clip(out, 0.0, 1.0)


def _apply_3d_watermark(frame, f):
    """Blend genuine Blender 3D brushed gunmetal-silver mr_vikky__07 watermark + soft drop shadow."""
    idx = (f - 1) % C.WM_N
    wm_path = CTX["build"] / "wm" / f"wm_{idx:02d}.png"
    wm = cv2.imread(str(wm_path), cv2.IMREAD_UNCHANGED)
    if wm is None:
        raise RuntimeError(f"missing 3D watermark frame {wm_path}")
    if wm.shape[2] != 4:
        raise RuntimeError(f"3D watermark frame missing alpha channel: {wm_path}")

    wm_w, wm_h = 390, 84
    wm_r = cv2.resize(wm, (wm_w, wm_h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    wm_gray = cv2.cvtColor(wm_r[..., :3], cv2.COLOR_BGR2GRAY)
    wm_rgb = cv2.merge([wm_gray, wm_gray, wm_gray])
    wm_a = wm_r[..., 3:4]

    x = W - wm_w - int(W * 0.028)
    y = H - wm_h - int(H * 0.035)

    shadow_canvas = np.zeros((H, W), dtype=np.float32)
    shadow_canvas[y:y + wm_h, x:x + wm_w] = wm_a[..., 0]
    m_shift = np.float32([[1.0, 0.0, 4.0], [0.0, 1.0, 5.0]])
    shadow = cv2.warpAffine(cv2.GaussianBlur(shadow_canvas, (0, 0), 5.5), m_shift, (W, H))

    out = frame * (1.0 - 0.65 * shadow[..., None])
    roi = out[y:y + wm_h, x:x + wm_w]
    out[y:y + wm_h, x:x + wm_w] = roi * (1.0 - wm_a * 0.94) + wm_rgb * (wm_a * 0.94)
    return np.clip(out, 0.0, 1.0)


def _compose_one(args):
    f, dest_str = args
    dest = Path(dest_str)
    img = _hero_frame(f) if f <= C.HERO_END else _theatre_frame(f)
    marked = _apply_3d_watermark(img, f)
    cv2.imwrite(str(dest / "clean" / f"{f:04d}.png"), np.uint8(np.clip(img * 255.0 + 0.5, 0, 255)),
                [cv2.IMWRITE_PNG_COMPRESSION, 1])
    cv2.imwrite(str(dest / "marked" / f"{f:04d}.png"), np.uint8(np.clip(marked * 255.0 + 0.5, 0, 255)),
                [cv2.IMWRITE_PNG_COMPRESSION, 1])
    return f


def _is_valid_png(path):
    return path.exists() and path.stat().st_size > 1000 and cv2.imread(str(path), cv2.IMREAD_UNCHANGED) is not None


def recover_missing(build):
    """Safety net: re-render any missing or corrupt Blender frame locally before encoding."""
    missing_frames = []
    for f in range(1, C.HERO_END + 1):
        if not _is_valid_png(build / "frames" / f"hero_{f:04d}.png"):
            missing_frames.append(f)
    for f in range(C.ACT4, C.N + 1):
        if not _is_valid_png(build / "frames" / f"sky_{f:04d}.png"):
            missing_frames.append(f)
    missing_wm = [i for i in range(C.WM_N) if not _is_valid_png(build / "wm" / f"wm_{i:02d}.png")]

    blender = os.environ.get("BLENDER", str(ROOT / ".blender/blender"))
    for flag, items, folder, fmt in (
        ("--frames", missing_frames, "frames", "{:04d}.png"),
        ("--watermark", missing_wm, "wm", "wm_{:02d}.png"),
    ):
        if not items:
            continue
        print(f"::warning::auto-repairing {len(items)} missing/corrupt {folder} files via Blender", flush=True)
        if not Path(blender).exists():
            raise RuntimeError(f"Blender binary missing at {blender} while repairing {len(items)} frames")
        for i in items:
            if folder == "frames":
                (build / folder / f"hero_{i:04d}.png").unlink(missing_ok=True)
                (build / folder / f"sky_{i:04d}.png").unlink(missing_ok=True)
            else:
                (build / folder / fmt.format(i)).unlink(missing_ok=True)
        subprocess.run([
            blender, "-b", "--factory-startup", "--python-exit-code", "1",
            "-P", str(ROOT / "pipeline/render_3d.py"), "--",
            "--build", str(build), flag, ",".join(map(str, items)),
        ], check=True)


def _loudnorm_filter(wav):
    base = "loudnorm=I=-14:TP=-1.0:LRA=11"
    res = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(wav), "-af", base + ":print_format=json", "-f", "null", "-"],
        check=True, capture_output=True, text=True,
    )
    err = res.stderr
    m = json.loads(err[err.rindex("{"):err.rindex("}") + 1])
    if "inf" in str(m.get("input_i", "")):
        return base
    return (
        f"{base}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
        f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true"
    )


def encode_master(frames_dir, wav, out_mp4):
    """Encode cinema-grade 1080p 21:9 Rec.709 H.264 High Profile + 48kHz 320k AAC with 0.6s fade-out."""
    fade_start = max(0.0, C.DUR - FADE_OUT_SEC)
    af = f"{_loudnorm_filter(wav)},apad,atrim=0:{C.DUR:.3f},afade=t=out:st={fade_start:.3f}:d={FADE_OUT_SEC:.3f}"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-framerate", str(C.FPS),
        "-i", str(frames_dir / "%04d.png"),
        "-i", str(wav),
        "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
        "-c:v", "libx264", "-profile:v", "high", "-crf", "14", "-preset", "medium",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
        "-af", af,
        "-ar", "48000", "-ac", "2", "-c:a", "aac", "-b:a", "320k",
        "-t", f"{C.DUR:.3f}",
        "-movflags", "+faststart",
        str(out_mp4),
    ], check=True)


def validate_mp4(path):
    if not path.exists() or path.stat().st_size < 100_000:
        raise RuntimeError(f"invalid or empty output file: {path}")
    info = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-of", "json", "-show_streams", "-show_format", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout)
    v = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    a = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    dur = float(info.get("format", {}).get("duration", 0.0))
    ok = (
        len(v) == 1
        and len(a) == 1
        and v[0].get("width") == W
        and v[0].get("height") == H
        and v[0].get("r_frame_rate") == "24/1"
        and abs(dur - C.DUR) < 0.15
    )
    if not ok:
        raise RuntimeError(f"MP4 validation failed for {path}: dur={dur:.3f} video={v[:1]} audio={len(a)}")
    size_mb = path.stat().st_size / (1024 * 1024)
    print(f"[qa] {path.name}: VERIFIED {W}x{H} @ 24fps, {dur:.3f}s, {size_mb:.2f} MB, AAC audio OK", flush=True)


def build_qa_grid(build, comp_dir, out_dir):
    ref = build / "reference.mp4"
    rows = []
    for f in C.QA_FRAMES:
        clean_f = comp_dir / "clean" / f"{f:04d}.png"
        if not clean_f.exists():
            continue
        ours = cv2.resize(cv2.imread(str(clean_f)), (640, 270))
        if ref.exists():
            raw = subprocess.run([
                "ffmpeg", "-v", "error", "-ss", f"{(f - 1) / C.FPS:.3f}", "-i", str(ref),
                "-frames:v", "1",
                "-vf", "scale=640:270:force_original_aspect_ratio=decrease,pad=640:270:(ow-iw)/2:(oh-ih)/2",
                "-f", "image2pipe", "-c:v", "png", "-",
            ], capture_output=True).stdout
            other = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR) if raw else np.zeros_like(ours)
        else:
            other = np.zeros_like(ours)
        row = np.hstack([ours, other])
        label = f"F{f:03d}  DEVI 70MM V2 | Aaradhana Ref"
        cv2.putText(row, label, (11, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(row, label, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.56, (255, 255, 255), 1, cv2.LINE_AA)
        rows.append(row)
    if rows:
        cv2.imwrite(str(out_dir / "qa_grid_comparison.jpg"), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 92])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", default="build")
    ap.add_argument("--out", default="out")
    A = ap.parse_args()
    build = Path(A.build).resolve()
    out = Path(A.out).resolve()
    comp = build / "comp"
    for d in (comp / "clean", comp / "marked", out):
        d.mkdir(parents=True, exist_ok=True)

    beats = C.load_beats(build)
    print(f"[composite] audio_source={beats.get('audio_source', 'unknown')} peaks={len(beats.get('peaks', []))}", flush=True)

    recover_missing(build)

    jobs = [(f, str(comp)) for f in range(1, C.N + 1)]
    workers = max(1, os.cpu_count() or 2)
    print(f"[composite] compositing {C.N} frames across {workers} CPU workers...", flush=True)
    with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker, initargs=(str(build),)) as ex:
        list(ex.map(_compose_one, jobs, chunksize=8))

    if (build / "qa_sky_mask.jpg").exists():
        shutil.copy2(build / "qa_sky_mask.jpg", out / "qa_sky_mask.jpg")
    build_qa_grid(build, comp, out)

    wav = build / "audio.wav"
    clean_mp4 = out / C.CLEAN
    marked_mp4 = out / C.MARKED
    print(f"[composite] encoding {C.CLEAN}...", flush=True)
    encode_master(comp / "clean", wav, clean_mp4)
    print(f"[composite] encoding {C.MARKED}...", flush=True)
    encode_master(comp / "marked", wav, marked_mp4)

    validate_mp4(clean_mp4)
    validate_mp4(marked_mp4)


if __name__ == "__main__":
    main()
