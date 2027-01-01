"""Devbox-only audio mux, QA verification, GitHub release & GoFile mirror delivery."""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vfx" / "core"))

import audio as A
import qa

CLEAN_NAME = "DEVI_70MM_THEATRE_CLEAN.mp4"
MARKED_NAME = "DEVI_70MM_THEATRE_mr_vikky__07.mp4"


def load_mono(path, sr=48000):
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
        check=True, capture_output=True,
    ).stdout
    return __import__("numpy").frombuffer(raw, __import__("numpy").float32)


def mux_audio(silent_mp4, audio_src, out_mp4, drop_s, target_s=14.0, dur=19.875, work_dir=Path("/tmp/audio")):
    """Bug fix #4: split trim/pad from 2-pass linear loudnorm, apply resample+afade AFTER pass 2!"""
    work_dir.mkdir(parents=True, exist_ok=True)
    off = drop_s - target_s
    if off >= 0:
        head = f"atrim=start={off:.3f},asetpts=PTS-STARTPTS"
    else:
        head = f"adelay={int(round(-off * 1000))}:all=1"

    trimmed_wav = work_dir / "trimmed_48k.wav"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-i", str(audio_src),
        "-af", f"{head},apad,atrim=end={dur:.3f},asetpts=PTS-STARTPTS",
        "-ar", "48000", "-ac", "2", "-c:a", "pcm_s24le", str(trimmed_wav),
    ], check=True)

    # Pass 1: measure loudness
    p1 = subprocess.run([
        "ffmpeg", "-hide_banner", "-i", str(trimmed_wav),
        "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
        "-f", "null", "-",
    ], check=True, capture_output=True, text=True).stderr
    m = json.loads(p1[p1.rindex("{"):p1.rindex("}") + 1])

    # Pass 2: linear=true loudnorm, THEN aresample=48000,afade=t=out:st=19.275:d=0.6
    af = (
        f"loudnorm=I=-14:TP=-1.5:LRA=11"
        f":measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
        f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true,"
        f"aresample=48000,afade=t=out:st={dur - 0.6:.3f}:d=0.6"
    )
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-i", str(silent_mp4),
        "-i", str(trimmed_wav),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy",
        "-af", af,
        "-c:a", "aac", "-b:a", "320k", "-ac", "2", "-ar", "48000",
        "-t", f"{dur:.3f}",
        "-movflags", "+faststart",
        str(out_mp4),
    ], check=True)
    print(f"[deliver] muxed {out_mp4} (drop_s={drop_s:.3f}, target_s={target_s:.3f}, off={off:+.3f}s, I_in={m['input_i']})", flush=True)


def upload_gofile(path):
    """Upload MP4 to GoFile using server-selection API (same reliable logic as publish.py)."""
    try:
        srv_raw = subprocess.run(
            ["curl", "-sS", "--fail", "--max-time", "20", "https://api.gofile.io/servers"],
            check=True, capture_output=True, text=True,
        ).stdout
        servers = json.loads(srv_raw).get("data", {}).get("servers", [])
        server = servers[0]["name"] if servers else "store1"
        upload_url = f"https://{server}.gofile.io/contents/uploadfile"
    except Exception:
        upload_url = "https://upload.gofile.io/uploadfile"

    for attempt in range(1, 3):
        try:
            raw = subprocess.run(
                ["curl", "-sS", "--fail", "--max-time", "300", "-F", f"file=@{path}", upload_url],
                check=True, capture_output=True, text=True,
            ).stdout
            res = json.loads(raw)
            if res.get("status") == "ok" and res.get("data", {}).get("downloadPage"):
                return res["data"]["downloadPage"]
        except Exception as e:
            print(f"[deliver] GoFile attempt {attempt}/2 failed for {path.name}: {e}", flush=True)
            time.sleep(5)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--silent-clean", required=True)
    ap.add_argument("--silent-marked", required=True)
    ap.add_argument("--audio", required=True)
    ap.add_argument("--ref-audio", default="/tmp/ref/ref_audio.wav")
    ap.add_argument("--out-dir", default="/tmp/deliver")
    ap.add_argument("--config", default=str(ROOT / "vfx" / "config.json"))
    ap.add_argument("--no-release", action="store_true")
    args = ap.parse_args()

    audio_p = Path(args.audio)
    if not audio_p.exists() or audio_p.stat().st_size < 10_000:
        raise SystemExit(f"FATAL: missing audio file: {audio_p}")

    cfg = json.loads(Path(args.config).read_text())
    drop_s = float(cfg["drop_s"])
    target_s = float(cfg.get("audio_target_s", 14.0))

    # Hard check: similarity vs reference MUST be < 0.6
    ref_p = Path(args.ref_audio)
    if ref_p.exists():
        sim = A.similarity(load_mono(ref_p), load_mono(audio_p), 48000)
        print(f"[deliver] similarity(ref, audio) = {sim:.4f}", flush=True)
        if sim >= 0.6:
            raise SystemExit(f"FATAL: wrong track supplied (similarity={sim:.4f} >= 0.6)!")

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    clean_mp4 = out_dir / CLEAN_NAME
    marked_mp4 = out_dir / MARKED_NAME

    mux_audio(args.silent_clean, audio_p, clean_mp4, drop_s, target_s)
    mux_audio(args.silent_marked, audio_p, marked_mp4, drop_s, target_s)

    print("[deliver] Running delivery QA gates...", flush=True)
    print(qa.check_delivery_mp4(clean_mp4), flush=True)
    print(qa.check_delivery_mp4(marked_mp4), flush=True)

    # GoFile mirrors (non-fatal)
    for p in (clean_mp4, marked_mp4):
        url = upload_gofile(p)
        print(f"[deliver] GoFile {p.name}: {url or 'FAILED'}", flush=True)


if __name__ == "__main__":
    main()
