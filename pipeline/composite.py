"""Composite all 477 frames, encode the two masters, write QA images."""
import argparse, json, os, shutil, subprocess, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import cv2
import numpy as np
import common as C
from prep import PHOTO, ROOT

W, H = C.W, C.H
CTX = {}
ZMAX = 1.8


def noise(shape, cell, seed):
    rng = np.random.default_rng(seed)
    g = rng.random((int(shape[0] / cell) + 3, int(shape[1] / cell) + 3)).astype(np.float32)
    return cv2.resize(g, None, fx=cell, fy=cell, interpolation=cv2.INTER_CUBIC)[:shape[0], :shape[1]]


def fbm(shape, cell, seed, octaves=5):
    out = sum(noise(shape, max(cell / 2 ** i, 1.5), seed + i) * 0.5 ** i for i in range(octaves))
    return out / (2 - 0.5 ** (octaves - 1))


def scroll(a, dx, dy=0):
    m = np.float32([[1, 0, dx], [0, 1, dy]])
    return cv2.warpAffine(a, m, (a.shape[1], a.shape[0]), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def screen(a, b):
    return 1 - (1 - a) * (1 - np.clip(b, 0, 1))


def cover(img, roof):
    """Cover-crop to 21:9 at ZMAX resolution, keeping about 20% sky above the roofline."""
    cw, ch = int(W * ZMAX), int(H * ZMAX)
    k = max(cw / img.shape[1], ch / img.shape[0])
    img = cv2.resize(img, (max(cw, round(img.shape[1] * k)), max(ch, round(img.shape[0] * k))),
                     interpolation=cv2.INTER_LANCZOS4)
    y0 = int(np.clip(roof * img.shape[0] - 0.2 * ch, 0, img.shape[0] - ch))
    x0 = (img.shape[1] - cw) // 2
    return img[y0:y0 + ch, x0:x0 + cw]


def init(build):
    cv2.setNumThreads(1)
    build = Path(build)
    photo = cv2.imread(str(PHOTO))
    alpha = cv2.imread(str(build / "sky_matte.png"), cv2.IMREAD_GRAYSCALE)
    sky_rows = np.where((alpha < 128).mean(axis=1) > 0.04)[0]
    roof = sky_rows[0] / alpha.shape[0] if len(sky_rows) else 0.2
    p = cover(photo, roof).astype(np.float32) / 255
    p = np.clip(p + 0.10 * (p - 0.5) * (1 - np.abs(2 * p - 1)), 0, 1)  # gentle S-curve, hue-neutral
    half = (H // 2, W // 2)
    CTX.update(build=build, photo=p, alpha=cover(alpha, roof).astype(np.float32)[..., None] / 255,
               beats=C.load_beats(build), smoke=fbm((H // 2, W // 2), 110, 11),
               cloud=fbm(half, 210, 21), warp=fbm(half, 160, 31), detail=fbm(half, 60, 41))


def sky(f):
    """Black sky, domain-warped rolling cloud and forked strikes. Returns grey float at canvas size."""
    t = (f - C.ACT4) / C.FPS
    h, w = CTX["cloud"].shape
    xx, yy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    warp = scroll(CTX["warp"], t * 14)
    cl = cv2.remap(scroll(CTX["cloud"], -t * 9), xx + (warp - 0.5) * 120, yy + (CTX["detail"] - 0.5) * 80,
                   cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    cl = np.clip((cl * 0.75 + scroll(CTX["detail"], -t * 26) * 0.25 - 0.42) * 2.6, 0, 1)
    light = cl * 0.3
    for n, hit in enumerate(C.sky_strikes(CTX["beats"])):
        age = f - hit
        if not 0 <= age < 8:
            continue
        power = (1.0, 0.7, 0.95, 0.6, 0.4, 0.25, 0.15, 0.08)[age]
        rng = np.random.default_rng(1000 + n)
        cx = w * (0.18 + 0.64 * ((n * 0.618) % 1))
        core = np.zeros((h, w), np.float32)

        def fork(x, y, steps, width):
            for i in range(steps):
                nx, ny = x + rng.normal(0, 14), y + rng.uniform(7, 17)
                cv2.line(core, (int(x), int(y)), (int(nx), int(ny)), 1.0, width, cv2.LINE_AA)
                if width > 1 and rng.random() < 0.18:
                    fork(nx, ny, steps // 3, 1)
                x, y = nx, ny

        fork(cx, -5, 30, 2)
        glow = cv2.GaussianBlur(core, (0, 0), 5) * 2.5 + cv2.GaussianBlur(core, (0, 0), 24) * 4
        flash = np.exp(-(((xx - cx) / (w * 0.22)) ** 2 + ((yy - h * 0.15) / (h * 0.35)) ** 2))
        light = light + (core + glow + flash * (0.25 + cl * 0.9)) * power
    return cv2.resize(np.clip(light, 0, 1), (int(W * ZMAX), int(H * ZMAX)), interpolation=cv2.INTER_CUBIC)


def theatre(f):
    a = CTX["alpha"]
    canvas = CTX["photo"] * (1 - a) + sky(f)[..., None] * a
    t = min(max((f - C.ACT4) / (412 - C.ACT4), 0), 1)
    z = 1 + (ZMAX - 1) * (1 - t) ** 3
    k = z / ZMAX
    cx, cy = canvas.shape[1] / 2, canvas.shape[0] / 2
    m = np.float32([[k, 0, W / 2 - k * cx], [0, k, H / 2 - k * cy]])
    mode = cv2.INTER_AREA if k < 0.75 else cv2.INTER_CUBIC
    out = np.clip(cv2.warpAffine(canvas, m, (W, H), flags=mode, borderMode=cv2.BORDER_REPLICATE), 0, 1)
    if f <= 346:
        size = int(3 + 70 * ((347 - f) / 12) ** 2) | 1
        out = cv2.blur(out, (size, 1))
    return out


def hero(f):
    path = CTX["build"] / "frames" / f"hero_{f:04d}.png"
    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise RuntimeError(f"missing hero frame {f}")
    rgb = img[..., :3].astype(np.float32) / 255
    if img.shape[2] == 4:
        rgb *= img[..., 3:].astype(np.float32) / 255
    grey = cv2.cvtColor(rgb, cv2.COLOR_BGR2GRAY)  # strictly silver and white
    if (grey.shape[1], grey.shape[0]) != (W, H):
        grey = cv2.resize(grey, (W, H))
    if f <= 100:
        sm = CTX["smoke"]
        puff = np.clip((scroll(sm, f * 3.2, -f * 0.7) * scroll(sm, f * 1.4 + 300, f * 0.5) - 0.2) * 3, 0, 1)
        puff = cv2.resize(puff, (W, H))
        side = np.clip(1 - np.arange(W, dtype=np.float32) / (W * 0.6), 0, 1)[None, :]
        whip = max(0.0, 1 - abs(f - 96) / 5)
        amount = side * max(0.0, 1 - f / 80) * 0.9 + whip * 0.95
        grey = screen(grey, puff * amount)
        if whip > 0:
            grey = cv2.blur(grey, (int(1 + 260 * whip) | 1, 1))
    for hit in C.strike_frames(CTX["beats"]):
        if 0 <= f - hit < 3:
            grey = screen(grey, np.float32((0.10, 0.05, 0.02)[f - hit]))
    out = cv2.merge([grey, grey, grey])
    if f >= 327:
        mix = (f - 326) / 9
        out = out * (1 - mix) + theatre(C.ACT4) * mix
    return out


def watermark(frame, f):
    wm = cv2.imread(str(CTX["build"] / "wm" / f"wm_{(f - 1) % C.WM_N:02d}.png"), cv2.IMREAD_UNCHANGED)
    if wm is None:  # preview renders only a few loop phases
        any_wm = sorted((CTX["build"] / "wm").glob("wm_*.png"))
        wm = cv2.imread(str(any_wm[0]), cv2.IMREAD_UNCHANGED)
    wm = cv2.resize(wm, (420, 90), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    h, w = wm.shape[:2]
    x, y = W - w - int(W * 0.035), H - h - int(H * 0.04)
    a = np.zeros((H, W), np.float32)
    a[y:y + h, x:x + w] = wm[..., 3]
    shadow = scroll(cv2.GaussianBlur(a, (0, 0), 6), 5, 7)
    out = frame * (1 - 0.65 * shadow[..., None])
    al = wm[..., 3:]
    out[y:y + h, x:x + w] = out[y:y + h, x:x + w] * (1 - al) + wm[..., :3] * al
    return out


def one(job):
    f, dest = job
    img = hero(f) if f <= C.HERO_END else theatre(f)
    for name, data in (("clean", img), ("marked", watermark(img, f))):
        cv2.imwrite(str(dest / name / f"{f:04d}.png"), np.uint8(np.clip(data, 0, 1) * 255 + 0.5),
                    [cv2.IMWRITE_PNG_COMPRESSION, 1])
    return f


def loudnorm(wav):
    base = "loudnorm=I=-14:TP=-1.0:LRA=11"
    err = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(wav), "-af", base + ":print_format=json",
                          "-f", "null", "-"], check=True, capture_output=True, text=True).stderr
    m = json.loads(err[err.rindex("{"):err.rindex("}") + 1])
    if "inf" in str(m["input_i"]):
        return base
    return (f"{base}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
            f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")


def encode(frames, wav, out):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-framerate", str(C.FPS), "-i", str(frames / "%04d.png"),
                    "-i", str(wav), "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                    "-c:v", "libx264", "-profile:v", "high", "-crf", "14", "-preset", "slow",
                    "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
                    "-af", loudnorm(wav) + ",apad", "-ar", "48000", "-c:a", "aac", "-b:a", "320k",
                    "-t", f"{C.DUR:.3f}", "-movflags", "+faststart", str(out)], check=True)


def qa_grid(build, dest, frames, out):
    rows = []
    ref = build / "reference.mp4"
    for f in frames:
        ours = cv2.resize(cv2.imread(str(dest / "clean" / f"{f:04d}.png")), (640, 270))
        other = np.zeros_like(ours)
        if ref.exists():
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{(f - 1) / C.FPS:.3f}", "-i", str(ref),
                                  "-frames:v", "1", "-vf", "scale=640:270:force_original_aspect_ratio=decrease,"
                                  "pad=640:270:(ow-iw)/2:(oh-ih)/2", "-f", "image2pipe", "-c:v", "png", "-"],
                                 capture_output=True).stdout
            if raw:
                other = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        row = np.hstack([ours, other])
        cv2.putText(row, f"F{f}  render | reference", (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 1)
        rows.append(row)
    cv2.imwrite(str(out / "qa_grid_comparison.jpg"), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 90])


def recover(build):
    """Safety net: re-render any missing or corrupt 3D frame on this machine."""
    def bad(p):
        return cv2.imread(str(p), cv2.IMREAD_UNCHANGED) is None
    missing = [f for f in range(1, C.HERO_END + 1) if bad(build / "frames" / f"hero_{f:04d}.png")]
    wm = [i for i in range(C.WM_N) if bad(build / "wm" / f"wm_{i:02d}.png")]
    for flag, items, folder, fmt in (("--frames", missing, "frames", "hero_{:04d}.png"),
                                     ("--watermark", wm, "wm", "wm_{:02d}.png")):
        if not items:
            continue
        print(f"::warning::re-rendering {len(items)} missing {folder} files")
        for i in items:
            (build / folder / fmt.format(i)).unlink(missing_ok=True)
        subprocess.run([os.environ.get("BLENDER", str(ROOT / ".blender/blender")), "-b", "--factory-startup",
                        "--python-exit-code", "1", "-P", str(ROOT / "pipeline/render_3d.py"), "--",
                        "--build", str(build), flag, ",".join(map(str, items))], check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", default="build")
    ap.add_argument("--out", default="out")
    ap.add_argument("--preview", action="store_true")
    A = ap.parse_args()
    build, out = Path(A.build).resolve(), Path(A.out).resolve()
    dest = build / "comp"
    for d in (dest / "clean", dest / "marked", out):
        d.mkdir(parents=True, exist_ok=True)
    if not A.preview:
        recover(build)
    frames = C.PREVIEW if A.preview else list(range(1, C.N + 1))
    with ProcessPoolExecutor(max_workers=os.cpu_count(), initializer=init, initargs=(str(build),)) as ex:
        list(ex.map(one, [(f, dest) for f in frames], chunksize=4))
    shutil.copy2(build / "qa_sky_mask.jpg", out / "qa_sky_mask.jpg")
    qa_grid(build, dest, C.PREVIEW, out)
    if A.preview:
        for f in frames:
            shutil.copy2(dest / "marked" / f"{f:04d}.png", out / f"preview_F{f:03d}.png")
        return
    encode(dest / "clean", build / "audio.wav", out / C.CLEAN)
    encode(dest / "marked", build / "audio.wav", out / C.MARKED)
    for name in (C.CLEAN, C.MARKED):
        validate(out / name)


def validate(path):
    """Raise unless the file is 1920x810, 24 fps, ~19.875 s with an audio stream."""
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-of", "json", "-show_streams", "-show_format",
                                      str(path)], check=True, capture_output=True, text=True).stdout)
    v = [s for s in info["streams"] if s["codec_type"] == "video"]
    a = [s for s in info["streams"] if s["codec_type"] == "audio"]
    dur = float(info["format"]["duration"])
    ok = v and a and (v[0]["width"], v[0]["height"], v[0]["r_frame_rate"]) == (W, H, "24/1") and abs(dur - C.DUR) < 0.1
    if not ok:
        raise RuntimeError(f"invalid master {path}: duration={dur} video={v[:1]} audio={len(a)}")
    print(f"[qa] {Path(path).name}: OK ({dur:.3f}s)")


if __name__ == "__main__":
    main()
