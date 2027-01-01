"""Download verified inputs (chamfered font, Poly Haven HDRI EXR, reference video, audio, sky matte)."""
import base64
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import cv2
import numpy as np

from common import DUR, FPS, H, N, W
import matte

ROOT = Path(__file__).resolve().parents[1]
PHOTO = ROOT / "4ec806eb-e90b-4500-baae-46ed0eba9b3f.png"
YT_URL = "https://youtu.be/sZFu2HMfeZM?si=8G5ld0OLEpOh2SZ-"
DRIVE_ID = "165v1OCHQPjc6vLLmkfgbyF-xPbAAoPyJ"

FONT_CANDIDATES = (
    ("SairaCondensed-Black.ttf", "https://github.com/google/fonts/raw/main/ofl/sairacondensed/SairaCondensed-Black.ttf"),
    ("ChakraPetch-Bold.ttf", "https://github.com/google/fonts/raw/main/ofl/chakrapetch/ChakraPetch-Bold.ttf"),
    ("Anton-Regular.ttf", "https://raw.githubusercontent.com/google/fonts/main/ofl/anton/Anton-Regular.ttf"),
)
HDRI_CANDIDATES = ("studio_small_09", "studio_small_08")


def ensure_deno_on_path():
    deno_bin = Path.home() / ".deno" / "bin"
    if deno_bin.exists() and str(deno_bin) not in os.environ.get("PATH", ""):
        os.environ["PATH"] = f"{deno_bin}:{os.environ.get('PATH', '')}"
    return shutil.which("deno")


def run(cmd, check=True, capture=False):
    return subprocess.run(
        [str(c) for c in cmd],
        check=check,
        capture_output=capture,
        text=capture,
    )


def download_font(build):
    """Download chamfered athletic condensed font (SairaCondensed-Black -> ChakraPetch -> Anton)."""
    dest = build / "hero_font.ttf"
    for name, url in FONT_CANDIDATES:
        for attempt in range(1, 3):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=45) as r:
                    data = r.read()
                if len(data) > 20_000:
                    dest.write_bytes(data)
                    print(f"[prep] font ready: {name} -> hero_font.ttf ({len(data)} bytes)", flush=True)
                    return dest
            except Exception as e:
                print(f"[prep] font {name} attempt {attempt}/2 failed: {e}", flush=True)
                time.sleep(2 * attempt)
    sys_font = Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf")
    if sys_font.exists():
        shutil.copy2(sys_font, dest)
        print(f"::warning::fell back to {sys_font}", flush=True)
        return dest
    raise RuntimeError("FATAL: no usable font found")


def download_hdri(build):
    """Fetch verified Poly Haven 1k studio softbox EXR for Element-3D reflections (non-fatal)."""
    dest = build / "studio_1k.exr"
    for slug in HDRI_CANDIDATES:
        try:
            req = urllib.request.Request(
                f"https://api.polyhaven.com/files/{slug}",
                headers={"User-Agent": "Mozilla/5.0"},
            )
            with urllib.request.urlopen(req, timeout=30) as r:
                meta = json.loads(r.read())
            exr_url = meta["hdri"]["1k"]["exr"]["url"]
            req2 = urllib.request.Request(exr_url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req2, timeout=60) as r2:
                data = r2.read()
            if len(data) > 100_000:
                dest.write_bytes(data)
                print(f"[prep] studio HDRI ready: {slug} ({len(data)} bytes)", flush=True)
                return dest
        except Exception as e:
            print(f"[prep] Poly Haven HDRI {slug} failed: {e}", flush=True)
    print("::warning::Poly Haven HDRI unavailable; render_3d.py will use procedural strip-light world.", flush=True)
    return None


def download_reference(build):
    """Download Aaradhana reference video from Google Drive (direct verified URL + gdown fallback)."""
    ref = build / "reference.mp4"
    direct_url = f"https://drive.usercontent.google.com/download?id={DRIVE_ID}&export=download&confirm=t"
    drive_uc = f"https://drive.google.com/uc?id={DRIVE_ID}"
    for attempt in range(1, 3):
        try:
            run([
                "curl", "-fL", "--retry", "3", "--retry-all-errors", "--max-time", "180",
                "-o", str(ref), direct_url,
            ])
            if ref.exists() and ref.stat().st_size > 1_000_000:
                print(f"[prep] reference.mp4 ready via curl ({ref.stat().st_size} bytes)", flush=True)
                return ref
            ref.unlink(missing_ok=True)
        except Exception as e:
            print(f"[prep] curl Drive attempt {attempt}/2 failed: {e}", flush=True)
            ref.unlink(missing_ok=True)
            time.sleep(4 * attempt)
    for attempt in range(1, 3):
        try:
            run([sys.executable, "-m", "gdown", drive_uc, "-O", str(ref)])
            if ref.exists() and ref.stat().st_size > 1_000_000:
                print(f"[prep] reference.mp4 ready via gdown ({ref.stat().st_size} bytes)", flush=True)
                return ref
            ref.unlink(missing_ok=True)
        except Exception as e:
            print(f"[prep] gdown attempt {attempt}/2 failed: {e}", flush=True)
            ref.unlink(missing_ok=True)
            time.sleep(5 * attempt)
    print("::warning::Aaradhana reference video unavailable.", flush=True)
    return None


def inspect_reference(ref_path):
    meta = {"available": False, "width": W, "height": H, "fps": FPS, "duration": DUR, "frames": N}
    if ref_path is None or not ref_path.exists():
        return meta
    try:
        probe = run([
            "ffprobe", "-v", "error", "-of", "json",
            "-show_streams", "-show_format", str(ref_path),
        ], capture=True).stdout
        info = json.loads(probe)
        v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
        if v:
            meta["width"] = int(v.get("width", W))
            meta["height"] = int(v.get("height", H))
            num, den = (v.get("r_frame_rate", f"{FPS}/1") or f"{FPS}/1").split("/")
            meta["fps"] = round(float(num) / max(1.0, float(den)), 3)
        meta["duration"] = round(float(info.get("format", {}).get("duration", DUR)), 3)
        meta["available"] = True
        print(f"[prep] ref inspected: {meta['width']}x{meta['height']} @ {meta['fps']}fps, {meta['duration']}s", flush=True)
    except Exception as e:
        print(f"::warning::ref inspection failed: {e}", flush=True)
    return meta


def source_audio(build, ref_path=None):
    """Priority: assets/audio.* -> single YouTube attempt (Deno+yt-dlp / pytubefix) -> reference audio."""
    local_hits = sorted(p for p in (ROOT / "assets").glob("audio.*") if p.is_file() and p.stat().st_size > 10_000)
    if local_hits:
        print(f"[prep] audio source: local {local_hits[0].name}", flush=True)
        return local_hits[0], "assets"

    ensure_deno_on_path()
    jar = None
    if os.environ.get("YT_COOKIES_B64"):
        jar = build.parent / ".yt_cookies.txt"
        jar.write_bytes(base64.b64decode(os.environ["YT_COOKIES_B64"]))

    # Single clean YouTube attempt via yt-dlp (Deno JS runtime) then pytubefix
    out_tmpl = str(build / "yt_src.%(ext)s")
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--no-playlist", "--no-warnings", "--js-runtimes", "deno",
        "--extractor-args", "youtube:player_client=android_vr",
        "-f", "bestaudio/best", "-o", out_tmpl,
    ]
    if jar and jar.exists():
        cmd.extend(["--cookies", str(jar)])
    cmd.append(YT_URL)
    res = run(cmd, check=False, capture=True)
    if res.returncode == 0:
        hits = [p for p in build.glob("yt_src.*") if p.suffix not in (".part", ".ytdl") and p.stat().st_size > 10_000]
        if hits:
            print(f"[prep] audio source: youtube (yt-dlp) {hits[0].name}", flush=True)
            return hits[0], "youtube"
    print(f"[prep] yt-dlp blocked/failed (rc={res.returncode}); trying pytubefix once...", flush=True)

    try:
        from pytubefix import YouTube
        yt = YouTube(YT_URL, client="ANDROID_VR")
        s = yt.streams.filter(only_audio=True).order_by("abr").desc().first()
        if s is not None:
            p = Path(s.download(output_path=str(build), filename=f"yt_fix.{s.subtype or 'm4a'}"))
            if p.exists() and p.stat().st_size > 10_000:
                print(f"[prep] audio source: youtube (pytubefix) {p.name}", flush=True)
                return p, "youtube"
    except Exception as e:
        print(f"[prep] pytubefix blocked/failed: {e}", flush=True)

    if ref_path is not None and ref_path.exists() and ref_path.stat().st_size > 100_000:
        print("::warning::YouTube blocked datacenter IP; falling back cleanly to Aaradhana reference audio.", flush=True)
        return ref_path, "reference"
    raise RuntimeError("FATAL: no audio source available")


def pick_start(mono, sr):
    hop = sr // 10
    rms = np.array([np.sqrt(np.mean(mono[i:i + hop] ** 2) + 1e-12) for i in range(0, max(hop, len(mono) - hop), hop)])
    if len(rms) <= int(DUR * 10) + 5:
        return 0.0
    drop_at = 248 / FPS
    best, start = -1.0, 0.0
    lo = int(drop_at * 10)
    hi = max(lo + 1, len(rms) - int((DUR - drop_at) * 10))
    for k in range(lo, hi):
        pre = rms[max(0, k - 15):k]
        post = rms[k:min(len(rms), k + 15)]
        if len(pre) and len(post):
            jump = float(post.mean() - pre.mean())
            if jump > best:
                best, start = jump, k / 10.0 - drop_at
    return max(0.0, start)


def cut_audio(build, src, force_start=None):
    pcm = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(src), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
        check=True, capture_output=True,
    ).stdout
    mono = np.frombuffer(pcm, np.float32)
    start = max(0.0, float(force_start)) if force_start is not None else pick_start(mono, 8000)
    wav = build / "audio.wav"
    run([
        "ffmpeg", "-y", "-v", "error",
        "-ss", f"{start:.3f}", "-i", str(src),
        "-af", "apad", "-t", f"{DUR:.3f}",
        "-ac", "2", "-ar", "48000", str(wav),
    ])
    print(f"[prep] audio.wav ready: start={start:.3f}s dur={DUR:.3f}s", flush=True)
    return start


def extract_beats(build, start):
    import librosa
    y, sr = librosa.load(str(build / "audio.wav"), sr=22050, mono=True)
    env = librosa.onset.onset_strength(y=y, sr=sr)
    idx = librosa.onset.onset_detect(onset_envelope=env, sr=sr, units="frames")
    times = librosa.frames_to_time(idx, sr=sr)
    strength = env[idx] if len(idx) else np.array([], dtype=np.float32)
    top = float(np.max(strength)) if len(strength) else 1.0
    peaks = [{"t": round(float(t), 3), "s": round(float(s) / (top or 1.0), 3)} for t, s in zip(times, strength)]
    tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
    bpm = float(np.asarray(tempo).reshape(-1)[0]) if np.asarray(tempo).size else 0.0
    return {"engine": "librosa", "audio_start": round(start, 3), "tempo_bpm": round(bpm, 2), "peaks": peaks}


def main(build="build"):
    build = Path(build).resolve()
    build.mkdir(parents=True, exist_ok=True)
    if not PHOTO.exists():
        sys.exit(f"FATAL: missing theatre photo: {PHOTO}")
    matte.make(PHOTO, build)
    download_font(build)
    download_hdri(build)
    ref_path = download_reference(build)
    ref_meta = inspect_reference(ref_path)
    src, audio_src = source_audio(build, ref_path)
    start = cut_audio(build, src, force_start=0.0 if audio_src == "reference" else None)
    beats_data = extract_beats(build, start)
    beats_data["audio_source"] = audio_src
    beats_data["reference"] = ref_meta
    (build / "beats.json").write_text(json.dumps(beats_data, indent=1))
    print(f"[prep] DONE: audio_source={audio_src} peaks={len(beats_data['peaks'])}", flush=True)
    for pat in ("yt_src.*", "yt_fix.*"):
        for p in build.glob(pat):
            p.unlink(missing_ok=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
