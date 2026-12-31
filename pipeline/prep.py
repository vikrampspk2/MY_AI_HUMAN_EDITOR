"""Download inputs, cut the audio window, extract beats, build the sky matte."""
import base64, json, os, subprocess, sys, time, urllib.request
from pathlib import Path
import numpy as np
from common import DUR, FPS
import matte

ROOT = Path(__file__).resolve().parents[1]
PHOTO = ROOT / "4ec806eb-e90b-4500-baae-46ed0eba9b3f.png"
YT = "http://www.youtube.com/watch?v=sZFu2HMfeZM"
DRIVE = "https://drive.google.com/uc?id=165v1OCHQPjc6vLLmkfgbyF-xPbAAoPyJ"
FONT = "https://raw.githubusercontent.com/google/fonts/main/ofl/anton/Anton-Regular.ttf"
DROP_AT = 227 / FPS  # where "auto" places the biggest energy jump (first 70MM slam)


def retry(what, fn, tries=3):
    for i in range(1, tries + 1):
        try:
            return fn()
        except Exception as e:
            print(f"[prep] {what} attempt {i}/{tries} failed: {e}", flush=True)
            if i == tries:
                raise
            time.sleep(10 * i)


def run(*cmd):
    subprocess.run([str(c) for c in cmd], check=True)


def source_audio(build):
    for pat in ("assets/audio.*", "assets/namaste_master.*"):
        hit = sorted(ROOT.glob(pat))
        if hit:
            print(f"[prep] using local audio override {hit[0].name}")
            return hit[0]
    cmd = [sys.executable, "-m", "yt_dlp", "--no-playlist", "-f", "bestaudio/best",
           "-o", build / "yt_src.%(ext)s", YT]
    if os.environ.get("YT_COOKIES_B64"):
        jar = build.parent / ".yt_cookies.txt"  # outside build/, never uploaded
        jar.write_bytes(base64.b64decode(os.environ["YT_COOKIES_B64"]))
        cmd[3:3] = ["--cookies", jar]
    retry("yt-dlp", lambda: run(*cmd))
    return next(p for p in build.glob("yt_src.*") if p.suffix != ".part")


def pick_start(mono, sr):
    hop = sr // 10
    rms = np.array([np.sqrt(np.mean(mono[i:i + hop] ** 2) + 1e-12) for i in range(0, len(mono) - hop, hop)])
    best, start = 0.0, 0.0
    for k in range(int(DROP_AT * 10), len(rms) - int((DUR - DROP_AT) * 10)):
        jump = rms[k:k + 15].mean() - rms[k - 15:k].mean()
        if jump > best:
            best, start = jump, k / 10 - DROP_AT
    return max(0.0, start)


def cut_audio(build, src):
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
                         check=True, capture_output=True).stdout
    want = os.environ.get("AUDIO_START", "auto").strip() or "auto"
    start = pick_start(np.frombuffer(pcm, np.float32), 8000) if want == "auto" else float(want)
    run("ffmpeg", "-y", "-v", "error", "-ss", f"{start:.3f}", "-i", src, "-af", "apad",
        "-t", f"{DUR:.3f}", "-ac", "2", "-ar", "48000", build / "audio.wav")
    return start


def beats(build, start):
    wav = build / "audio.wav"
    try:
        import librosa
        y, sr = librosa.load(str(wav), sr=22050, mono=True)
        env = librosa.onset.onset_strength(y=y, sr=sr)
        idx = librosa.onset.onset_detect(onset_envelope=env, sr=sr, units="frames")
        times = librosa.frames_to_time(idx, sr=sr)
        strength = env[idx]
        engine = "librosa"
    except ImportError:
        pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(wav), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
                             check=True, capture_output=True).stdout
        y = np.frombuffer(pcm, np.float32)
        e = np.array([np.sqrt(np.mean(y[i:i + 256] ** 2) + 1e-12) for i in range(0, len(y) - 256, 256)])
        flux = np.maximum(np.diff(e, prepend=e[0]), 0)
        idx = [i for i in range(1, len(flux) - 1)
               if flux[i] >= flux[i - 1] and flux[i] > flux[i + 1] and flux[i] > flux.mean() + flux.std()]
        times, strength, engine = np.array(idx) * 256 / 8000, flux[idx], "numpy-fallback"
    top = float(max(strength, default=1)) or 1.0
    peaks = [{"t": round(float(t), 3), "s": round(float(s) / top, 3)} for t, s in zip(times, strength)]
    data = {"engine": engine, "audio_start": round(start, 3), "peaks": peaks}
    (build / "beats.json").write_text(json.dumps(data, indent=1))
    print(f"[prep] beats: {len(peaks)} onsets via {engine}, audio window starts at {start:.2f}s")


def fetch(url, dest):
    with urllib.request.urlopen(url, timeout=60) as r:
        dest.write_bytes(r.read())


def main(build="build"):
    build = Path(build).resolve()
    build.mkdir(parents=True, exist_ok=True)
    if not PHOTO.exists():
        sys.exit(f"FATAL: theatre photograph missing: {PHOTO.name}")
    matte.make(PHOTO, build)
    retry("font", lambda: fetch(FONT, build / "Anton-Regular.ttf"))
    try:
        retry("gdown", lambda: run(sys.executable, "-m", "gdown", DRIVE, "-O", build / "reference.mp4"))
    except Exception:
        print("::warning::Reference video unavailable; the QA grid will have no comparison column.")
    start = cut_audio(build, source_audio(build))
    beats(build, start)
    for p in build.glob("yt_src.*"):
        p.unlink()


if __name__ == "__main__":
    main(*sys.argv[1:])
