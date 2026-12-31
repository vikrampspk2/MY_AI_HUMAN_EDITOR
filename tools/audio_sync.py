"""Fetch the YouTube track, find the bass drop and lock the whole timeline to it."""
import argparse
import base64
import os
import shutil
from pathlib import Path

import numpy as np

from common import AUDIO_URL, FPS, WELCOME, clamp, read_json, retry, run, write_json


def fetch(out_dir):
    override = sorted(Path("assets").glob("namaste_master.*"))
    if override:
        source = override[0]
    else:
        import yt_dlp
        cookies = None
        if os.environ.get("YT_COOKIES_B64"):
            cookies = out_dir / "yt_cookies.txt"
            cookies.write_bytes(base64.b64decode(os.environ["YT_COOKIES_B64"]))
        clients = [None, ["android_vr"], ["tv"], ["web_safari"], ["mweb"], ["ios"]]
        calls = iter(clients)

        def attempt():
            client = next(calls)
            options = {"format": "bestaudio/best", "outtmpl": str(out_dir / "yt_audio.%(ext)s"),
                       "noplaylist": True, "retries": 3, "overwrites": True}
            if client:
                options["extractor_args"] = {"youtube": {"player_client": client}}
            if cookies:
                options["cookiefile"] = str(cookies)
            with yt_dlp.YoutubeDL(options) as ydl:
                return Path(ydl.prepare_filename(ydl.extract_info(AUDIO_URL, download=True)))

        try:
            source = retry(attempt, "yt-dlp", attempts=len(clients), base=5)
        except Exception as exc:
            raise SystemExit("YouTube download blocked. Add secret YT_COOKIES_B64 (base64 cookies.txt) "
                             f"or commit assets/namaste_master.m4a. Last error: {exc}")
        finally:
            if cookies:
                cookies.unlink(missing_ok=True)
    wav = out_dir / "namaste_master.wav"
    run(["ffmpeg", "-y", "-i", source, "-vn", "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", wav])
    if not override:
        source.unlink(missing_ok=True)
    return wav


def analyse(wav, length):
    import librosa
    y, sr = librosa.load(str(wav), sr=48000, mono=True)
    hop = 512
    rate = sr / hop
    duration = len(y) / sr
    spec = np.abs(librosa.stft(y, n_fft=4096, hop_length=hop))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=4096)
    bass, high = spec[freqs < 160].mean(0), spec[freqs > 5000].mean(0)
    onset = librosa.onset.onset_strength(y=librosa.effects.percussive(y), sr=sr, hop_length=hop)
    n = min(len(bass), len(onset))
    bass, high, onset = bass[:n], high[:n], onset[:n]
    # Drop = largest jump of low-band energy (2 s after minus 2 s before), leaving room for the finale.
    win = int(2 * rate)
    total = np.concatenate([[0.0], np.cumsum(bass)])
    idx = np.arange(max(int(4 * rate), win), min(int((duration - 0.55 * length) * rate), n - win))
    if not len(idx):
        raise RuntimeError(f"Track too short ({duration:.1f}s) to place a drop")
    jump = total[idx + win] - 2 * total[idx] + total[idx - win]
    coarse = int(idx[np.argmax(jump)])
    r = int(0.35 * rate)
    drop_i = coarse - r + int(np.argmax(onset[coarse - r:coarse + r] * bass[coarse - r:coarse + r]))
    smooth = np.convolve(high, np.ones(20) / 20, "same")
    start = max(0, drop_i - int(6 * rate))
    riser = start + int(np.argmax(smooth[start:max(start + 1, drop_i - 4)]))
    quiet_a = max(0, drop_i - int(10 * rate))
    quiet = quiet_a + int(np.argmin(np.convolve(bass, np.ones(40) / 40, "same")[quiet_a:max(quiet_a + 1, drop_i - int(2 * rate))]))
    _, beats = librosa.beat.beat_track(onset_envelope=onset, sr=sr, hop_length=hop, units="time")
    peaks = librosa.onset.onset_detect(onset_envelope=onset, sr=sr, hop_length=hop, units="frames")
    cut_off = np.percentile(onset[peaks], 80) if len(peaks) else 0
    return {"duration": duration, "drop": drop_i / rate, "riser": riser / rate, "buildup": quiet / rate,
            "beats": [float(b) for b in beats], "strong": [p / rate for p in peaks if onset[p] >= cut_off]}


def lock_timeline(bp, song, length):
    scale = length / bp["meta"]["duration"]
    want = clamp(bp["hero_time"] * scale, 0.28 * length, 0.5 * length)
    start = clamp(song["drop"] - want, 0.0, max(0.0, song["duration"] - length))
    total = int(round(length * FPS))

    def frame(sec):
        return int(round(sec * FPS)) + 1

    hero = frame(song["drop"] - start)
    beats = [frame(b - start) for b in song["beats"] if 0 <= b - start < length]

    def snap(f, window=18):
        near = [b for b in beats if abs(b - f) <= window]
        return min(near, key=lambda b: abs(b - f)) if near else f

    ref_cuts = [frame(c * scale) for c in bp["cuts"]]

    def boundary(ratio):
        target = hero + int((total - hero) * ratio)
        near = [c for c in ref_cuts if abs(c - target) <= 30]
        return snap(min(near, key=lambda c: abs(c - target)) if near else target)

    signature = min(boundary(0.73), total - 84)
    facade = clamp(boundary(0.40), hero + 60, signature - 60)
    if not 72 < hero < facade < signature < total:
        raise RuntimeError(f"Bad timeline hero={hero} facade={facade} signature={signature} total={total}")
    cuts = []
    on_beat = bp.get("cuts_on_beat_ratio", 0) >= 0.4
    for cut in ref_cuts:
        cut = snap(cut, 6) if on_beat else cut
        if 12 < cut < total - 24 and all(abs(cut - x) >= 18 for x in [1, hero, facade, signature] + cuts):
            cuts.append(cut)
    impacts = [hero, facade, signature]
    for f in [frame(t * scale) for t in bp["impacts"]] + [frame(t - start) for t in song["strong"] if t > song["drop"]]:
        if 1 < f < total - 12 and all(abs(f - x) >= 12 for x in impacts):
            impacts.append(f)
    beat_len = int(np.median(np.diff(beats))) if len(beats) > 2 else 12
    entry = bp.get("text_entry_time")
    first = clamp(frame(entry * scale if entry is not None else 0.8), 6, max(6, hero - 71))
    step = clamp(min(beat_len // 2, (hero - 50 - first) // (len(WELCOME) - 1)), 3, 14)

    def curve(values):
        return np.interp(np.linspace(0, 1, total), np.linspace(0, 1, len(values)), values).round(3).tolist()

    return {
        "fps": FPS, "duration": total / FPS, "total_frames": total, "audio_start": round(start, 4),
        "drop_time_song": round(song["drop"], 4), "drop_frame": hero,
        "riser_frame": int(clamp(frame(song["riser"] - start), 1, hero)),
        "buildup_frame": int(clamp(frame(song["buildup"] - start), 1, hero)),
        "beats": beats, "cuts": sorted(cuts), "impacts": sorted(impacts),
        "letters": [first + i * step for i in range(len(WELCOME))],
        "acts": {"welcome": [1, hero - 1], "hero": [hero, facade - 1],
                 "facade": [facade, signature - 1], "signature": [signature, total]},
        "velocity": curve(bp["velocity"]), "luma": curve(bp["luma"]),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--blueprint", required=True)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    bp = read_json(args.blueprint)
    wav = fetch(args.out)
    length = clamp(bp["meta"]["duration"], 18.0, 40.0)
    beat_map = lock_timeline(bp, analyse(wav, length), length)
    write_json(args.out / "beat_map.json", beat_map)
    print("BEAT_MAP " + " ".join(f"{k}={beat_map[k]}" for k in ("duration", "audio_start", "drop_frame", "acts")))


if __name__ == "__main__":
    main()
