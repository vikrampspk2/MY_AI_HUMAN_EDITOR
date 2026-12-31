"""Locked constants and small helpers shared by every DEVI 70MM stage."""
import json
import subprocess
import time
from pathlib import Path

FPS = 24
WIDTH, HEIGHT = 3840, 1620
PARTS = 16
WELCOME, HERO, SIGNATURE = "WELCOME", "DEVI 70MM", "VIKKY"
WATERMARK = "mr_vikky_07"
REFERENCE_ID = "165v1OCHQPjc6vLLmkfgbyF-xPbAAoPyJ"
REFERENCE_URL = f"https://drive.google.com/file/d/{REFERENCE_ID}/view?usp=drivesdk"
AUDIO_URL = "https://youtu.be/sZFu2HMfeZM?si=5sS0NwSpCKjM3fdn"
PHOTO = "4ec806eb-e90b-4500-baae-46ed0eba9b3f.png"
PHOTO_BLOB = "b1c86aa5d16ac2fc22b861fc19b1f14808e91131"
CLEAN_NAME = "DEVI_70MM_4K_CLEAN_MASTER.mp4"
WM_NAME = "DEVI_70MM_4K_WATERMARKED_mr_vikky_07.mp4"


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def run(cmd, timeout=7200):
    result = subprocess.run([str(c) for c in cmd], text=True, capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{cmd[0]} exit {result.returncode}: {result.stderr[-3000:]}")
    return result


def ffprobe(path):
    return json.loads(run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", path]).stdout)


def retry(fn, label, attempts=4, base=8):
    for n in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:
            print(f"[RETRY {label} {n}/{attempts}] {exc}", flush=True)
            if n == attempts:
                raise
            time.sleep(base * 2 ** (n - 1))


def read_json(path):
    return json.loads(Path(path).read_text())


def write_json(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, indent=1))


def frame_path(folder, frame):
    return Path(folder) / f"frame_{frame:05d}.png"


def ocr_engine():
    """Return (name, read(bgr_image) -> [(text, confidence, 4-point box)])."""
    try:
        import easyocr
        reader = easyocr.Reader(["en"], gpu=False, verbose=False)
        return "easyocr", lambda img: [(t, float(c), b) for b, t, c in reader.readtext(img)]
    except Exception as exc:
        print(f"[WARN] EasyOCR unavailable, using Tesseract: {exc}")
        import pytesseract

        def read(img):
            d = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT, config="--psm 11")
            out = []
            for i, text in enumerate(d["text"]):
                if text.strip() and float(d["conf"][i]) > 0:
                    x, y, w, h = (d[k][i] for k in ("left", "top", "width", "height"))
                    out.append((text, float(d["conf"][i]) / 100, [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]))
            return out

        return "tesseract", read
