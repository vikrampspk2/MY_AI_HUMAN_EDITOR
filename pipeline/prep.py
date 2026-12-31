"""Download exact inputs, extract 48kHz WAV + librosa beats, inspect ref video, build sky matte."""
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
DRIVE_URL = "https://drive.google.com/file/d/165v1OCHQPjc6vLLmkfgbyF-xPbAAoPyJ/view?usp=drivesdk"
FONT_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/anton/Anton-Regular.ttf"
DROP_AT = 240 / FPS  # align biggest energy jump to the first 70MM slam if AUDIO_START=auto


def ensure_deno_on_path():
    deno_bin = Path.home() / ".deno" / "bin"
    if deno_bin.exists() and str(deno_bin) not in os.environ.get("PATH", ""):
        os.environ["PATH"] = f"{deno_bin}:{os.environ.get('PATH', '')}"
    path = shutil.which("deno")
    if path:
        print(f"[prep] deno found at {path}", flush=True)
    else:
        print("[prep] WARNING: deno not found on PATH; yt-dlp JS challenges may fail", flush=True)
    return path


def run(cmd, check=True, capture=False):
    return subprocess.run(
        [str(c) for c in cmd],
        check=check,
        capture_output=capture,
        text=capture,
    )


def download_audio_ytdlp(build):
    """Try yt-dlp with Deno JS runtime + multi-client fallback (android_vr, tv, ios, web)."""
    clients = ["android_vr", "tv", "ios", "web"]
    jar = None
    if os.environ.get("YT_COOKIES_B64"):
        jar = build.parent / ".yt_cookies.txt"
        jar.write_bytes(base64.b64decode(os.environ["YT_COOKIES_B64"]))

    out_tmpl = str(build / "yt_src.%(ext)s")
    for client in clients:
        # Clean partial remnants from prior attempts
        for p in build.glob("yt_src.*"):
            p.unlink(missing_ok=True)
        cmd = [
            sys.executable, "-m", "yt_dlp",
            "--no-playlist",
            "--no-warnings",
            "--js-runtimes", "deno",
            "--extractor-args", f"youtube:player_client={client}",
            "--retries", "3",
            "--fragment-retries", "3",
            "-f", "bestaudio/best",
            "-o", out_tmpl,
        ]
        if jar and jar.exists():
            cmd.extend(["--cookies", str(jar)])
        cmd.append(YT_URL)
        print(f"[prep] yt-dlp attempt client={client}", flush=True)
        res = run(cmd, check=False, capture=True)
        if res.returncode == 0:
            hits = [p for p in build.glob("yt_src.*") if p.suffix not in (".part", ".ytdl") and p.stat().st_size > 10000]
            if hits:
                print(f"[prep] yt-dlp succeeded ({client}): {hits[0].name} ({hits[0].stat().st_size} bytes)", flush=True)
                return hits[0]
        err_tail = (res.stderr or res.stdout or "").strip().splitlines()[-3:]
        print(f"[prep] yt-dlp client={client} failed (rc={res.returncode}): {' | '.join(err_tail)}", flush=True)
    return None


def download_audio_pytubefix(build):
    """Automatic fallback to pytubefix (ANDROID_VR / WEB) for the EXACT same YouTube URL."""
    try:
        from pytubefix import YouTube
    except ImportError as e:
        print(f"[prep] pytubefix unavailable: {e}", flush=True)
        return None

    for client in ("ANDROID_VR", "WEB"):
        for p in build.glob("yt_fix.*"):
            p.unlink(missing_ok=True)
        try:
            print(f"[prep] pytubefix attempt client={client}", flush=True)
            yt = YouTube(YT_URL, client=client)
            stream = yt.streams.filter(only_audio=True).order_by("abr").desc().first()
            if stream is None:
                stream = yt.streams.get_audio_only()
            if stream is None:
                raise RuntimeError("no audio stream returned")
            out_path = Path(stream.download(output_path=str(build), filename=f"yt_fix.{stream.subtype or 'm4a'}"))
            if out_path.exists() and out_path.stat().st_size > 10000:
                print(f"[prep] pytubefix succeeded ({client}): {out_path.name} ({out_path.stat().st_size} bytes)", flush=True)
                return out_path
        except Exception as e:
            print(f"[prep] pytubefix client={client} failed: {e}", flush=True)
    return None


def source_audio(build):
    ensure_deno_on_path()
    for fn in (download_audio_ytdlp, download_audio_pytubefix):
        hit = fn(build)
        if hit is not None:
            return hit
    raise RuntimeError(
        f"FATAL: failed to download YouTube audio from {YT_URL} via both yt-dlp (Deno) and pytubefix. "
        "Refusing to produce a silent or wrong-audio video."
    )


def pick_start(mono, sr):
    hop = sr // 10
    rms = np.array([np.sqrt(np.mean(mono[i:i + hop] ** 2) + 1e-12) for i in range(0, max(hop, len(mono) - hop), hop)])
    if len(rms) <= int(DUR * 10) + 5:
        return 0.0
    best, start = -1.0, 0.0
    lo = int(DROP_AT * 10)
    hi = max(lo + 1, len(rms) - int((DUR - DROP_AT) * 10))
    for k in range(lo, hi):
        pre = rms[max(0, k - 15):k]
        post = rms[k:min(len(rms), k + 15)]
        if len(pre) == 0 or len(post) == 0:
            continue
        jump = float(post.mean() - pre.mean())
        if jump > best:
            best, start = jump, k / 10.0 - DROP_AT
    return max(0.0, start)


def cut_audio(build, src):
    """Convert downloaded track to 48kHz stereo WAV trimmed strictly to 19.875s."""
    pcm = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(src), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
        check=True, capture_output=True,
    ).stdout
    mono = np.frombuffer(pcm, np.float32)
    if mono.size < 8000:
        raise RuntimeError(f"FATAL: downloaded audio is too short ({mono.size} samples)")
    want = os.environ.get("AUDIO_START", "auto").strip() or "auto"
    start = pick_start(mono, 8000) if want == "auto" else max(0.0, float(want))
    wav = build / "audio.wav"
    run([
        "ffmpeg", "-y", "-v", "error",
        "-ss", f"{start:.3f}",
        "-i", str(src),
        "-af", "apad",
        "-t", f"{DUR:.3f}",
        "-ac", "2", "-ar", "48000",
        str(wav),
    ])
    # Verify WAV is non-silent
    check_pcm = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(wav), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
        check=True, capture_output=True,
    ).stdout
    wav_rms = float(np.sqrt(np.mean(np.frombuffer(check_pcm, np.float32) ** 2) + 1e-12))
    print(f"[prep] audio.wav ready: start={start:.3f}s dur={DUR:.3f}s rms={wav_rms:.5f}", flush=True)
    if wav_rms < 1e-4:
        raise RuntimeError("FATAL: extracted audio.wav is silent!")
    return start


def extract_beats(build, start):
    import librosa
    wav = build / "audio.wav"
    y, sr = librosa.load(str(wav), sr=22050, mono=True)
    env = librosa.onset.onset_strength(y=y, sr=sr)
    idx = librosa.onset.onset_detect(onset_envelope=env, sr=sr, units="frames", backtrack=False)
    times = librosa.frames_to_time(idx, sr=sr)
    strength = env[idx] if len(idx) else np.array([], dtype=np.float32)
    top = float(np.max(strength)) if len(strength) else 1.0
    if top <= 0:
        top = 1.0
    peaks = [{"t": round(float(t), 3), "s": round(float(s) / top, 3)} for t, s in zip(times, strength)]
    # Beat-track tempo estimate
    tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
    tempo_val = float(np.asarray(tempo).reshape(-1)[0]) if np.asarray(tempo).size else 0.0
    return {"engine": "librosa", "audio_start": round(start, 3), "tempo_bpm": round(tempo_val, 2), "peaks": peaks}


def download_reference(build):
    """Download Aaradhana reference video from Google Drive via gdown --fuzzy (non-fatal)."""
    ref = build / "reference.mp4"
    for attempt in range(1, 4):
        try:
            print(f"[prep] gdown --fuzzy attempt {attempt}/3", flush=True)
            run([sys.executable, "-m", "gdown", "--fuzzy", DRIVE_URL, "-O", str(ref)])
            if ref.exists() and ref.stat().st_size > 100_000:
                print(f"[prep] reference.mp4 downloaded ({ref.stat().st_size} bytes)", flush=True)
                return ref
        except Exception as e:
            print(f"[prep] gdown attempt {attempt}/3 failed: {e}", flush=True)
            ref.unlink(missing_ok=True)
            time.sleep(6 * attempt)
    print("::warning::Aaradhana reference video unavailable (Drive rate-limit); using verified 477-frame envelope table.", flush=True)
    return None


def inspect_reference(ref_path):
    """Inspect downloaded reference video via ffprobe + OpenCV luminance envelope."""
    meta = {
        "available": False,
        "width": W,
        "height": H,
        "fps": FPS,
        "duration": DUR,
        "frames": N,
        "luminance_envelope": [],
    }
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
        cap = cv2.VideoCapture(str(ref_path))
        lums = []
        while len(lums) < N:
            ok, frame = cap.read()
            if not ok:
                break
            small = cv2.resize(frame, (160, 68), interpolation=cv2.INTER_AREA)
            lums.append(round(float(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).mean()) / 255.0, 4))
        cap.release()
        if lums:
            meta["frames"] = len(lums)
            meta["luminance_envelope"] = lums
            meta["available"] = True
        print(
            f"[prep] reference inspected: {meta['width']}x{meta['height']} @ {meta['fps']}fps, "
            f"{meta['duration']}s, {meta['frames']} sampled frames",
            flush=True,
        )
    except Exception as e:
        print(f"::warning::reference inspection failed ({e}); using verified envelope table.", flush=True)
    return meta


def download_font(build):
    dest = build / "Anton-Regular.ttf"
    for attempt in range(1, 4):
        try:
            req = urllib.request.Request(FONT_URL, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
            if len(data) > 20_000:
                dest.write_bytes(data)
                print(f"[prep] Anton-Regular.ttf ready ({len(data)} bytes)", flush=True)
                return dest
        except Exception as e:
            print(f"[prep] font download attempt {attempt}/3 failed: {e}", flush=True)
            time.sleep(5 * attempt)
    # Fallback to system LiberationSans-Bold.ttf
    sys_font = Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf")
    if sys_font.exists():
        shutil.copy2(sys_font, dest)
        print(f"::warning::Anton-Regular.ttf unavailable; fell back to {sys_font}", flush=True)
        return dest
    raise RuntimeError("FATAL: neither Anton-Regular.ttf nor LiberationSans-Bold.ttf available")


def main(build="build"):
    build = Path(build).resolve()
    build.mkdir(parents=True, exist_ok=True)
    if not PHOTO.exists():
        sys.exit(f"FATAL: theatre photograph missing: {PHOTO}")
    matte.make(PHOTO, build)
    download_font(build)
    ref_path = download_reference(build)
    ref_meta = inspect_reference(ref_path)
    src = source_audio(build)
    start = cut_audio(build, src)
    beats_data = extract_beats(build, start)
    beats_data["reference"] = ref_meta
    (build / "beats.json").write_text(json.dumps(beats_data, indent=1))
    print(f"[prep] beats.json written: {len(beats_data['peaks'])} peaks via librosa, bpm={beats_data['tempo_bpm']}", flush=True)
    for pat in ("yt_src.*", "yt_fix.*"):
        for p in build.glob(pat):
            p.unlink(missing_ok=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
