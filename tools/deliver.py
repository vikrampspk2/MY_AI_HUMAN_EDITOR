"""Find missing frames, master both MP4s from one frame sequence, upload, summarise."""
import argparse
import json
import os
import subprocess
from pathlib import Path

from common import (CLEAN_NAME, FPS, HEIGHT, WATERMARK, WIDTH, WM_NAME, frame_path, read_json, run)

GOFILE = ("https://upload.gofile.io/uploadfile", "https://upload-ap-sgp.gofile.io/uploadfile",
          "https://upload-eu-par.gofile.io/uploadfile", "https://upload-na-nyc.gofile.io/uploadfile")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def missing(args):
    import cv2
    total = read_json(args.build / "beat_map.json")["total_frames"]
    bad = []
    for frame in range(1, total + 1):
        path = frame_path(args.frames, frame)
        img = cv2.imread(str(path), cv2.IMREAD_REDUCED_COLOR_4) if path.is_file() and path.stat().st_size else None
        if img is None or img.shape[:2] != (HEIGHT // 4, WIDTH // 4):
            path.unlink(missing_ok=True)
            bad.append(str(frame))
    print(",".join(bad))


def loudnorm(source, target):
    base = "loudnorm=I=-14:TP=-1.5:LRA=11"
    log = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(source), "-af", base + ":print_format=json",
                          "-f", "null", "-"], capture_output=True, text=True, check=True).stderr
    m = json.loads(log[log.rindex("{"):log.rindex("}") + 1])
    run(["ffmpeg", "-y", "-i", source, "-af",
         f"{base}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
         f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true", "-ar", "48000", target])


def encode(args):
    bm = read_json(args.build / "beat_map.json")
    seconds = bm["total_frames"] / FPS
    args.out.mkdir(parents=True, exist_ok=True)
    cut, master = args.build / "cut.wav", args.build / "mastered.wav"
    run(["ffmpeg", "-y", "-ss", bm["audio_start"], "-t", seconds, "-i", args.build / "namaste_master.wav", "-af",
         f"afade=t=in:d=0.08,afade=t=out:st={seconds - 0.9:.3f}:d=0.9,apad", "-t", seconds, "-ar", "48000", cut])
    loudnorm(cut, master)
    mark = args.build / "watermark.txt"
    mark.write_text(WATERMARK)
    assert mark.read_text() == "mr_vikky_07"
    text = f"drawtext=fontfile={FONT}:textfile={mark}:shadowcolor=black@0.6:shadowx=3:shadowy=3"
    graph = (f"[0:v]fade=t=in:d=0.25,fade=t=out:st={seconds - 0.6:.3f}:d=0.6,"
             "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,"
             "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv,split[clean][pre];"
             f"[pre]{text}:fontcolor=white@0.6:fontsize=68:x=w-tw-90:y=h-th-70,"
             f"{text}:fontcolor=white@0.18:fontsize=170:x=(w-tw)/2:y=(h-th)/2[marked]")
    codec = ["-c:v", "libx264", "-preset", "slow", "-crf", "15", "-profile:v", "high", "-r", str(FPS), "-g", "48",
             "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
             "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-t", str(seconds), "-movflags", "+faststart"]
    run(["ffmpeg", "-y", "-framerate", FPS, "-start_number", "1", "-i", args.frames / "frame_%05d.png", "-i", master,
         "-filter_complex", graph, "-map", "[clean]", "-map", "1:a", *codec, args.out / CLEAN_NAME,
         "-map", "[marked]", "-map", "1:a", *codec, args.out / WM_NAME], timeout=14400)
    print("ENCODE_OK")


def upload(args):
    lines = ["## DEVI 70MM deliverables"]
    for name in (CLEAN_NAME, WM_NAME, "qa_grid_16.png"):
        link = None
        for endpoint in GOFILE * 2:
            result = subprocess.run(["curl", "-fsS", "--retry", "2", "--connect-timeout", "30", "--max-time", "3600",
                                     "-F", f"file=@{args.out / name}", endpoint], capture_output=True, text=True)
            try:
                link = json.loads(result.stdout)["data"]["downloadPage"]
                break
            except (ValueError, KeyError, TypeError):
                print(f"[WARN] GoFile retry {name}: {result.stderr[-300:]}")
        lines.append(f"- [{name}]({link})" if link else f"- {name}: GoFile failed, use the Actions artifact")
    text = "\n".join(lines)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as handle:
            handle.write(text + "\n")


def summary(args):
    bm, bp = read_json(args.build / "beat_map.json"), read_json(args.build / "ref_blueprint.json")
    for k in ("duration", "total_frames", "audio_start", "drop_time_song", "drop_frame", "acts"):
        print(f"{k}: {bm[k]}")
    print(f"reference: {bp['source']} {bp['meta']['duration']:.2f}s cuts={len(bp['cuts'])} "
          f"impacts={len(bp['impacts'])} ocr={bp['ocr_engine']} hits={len(bp['text_hits'])}")
    for name in ("facade_info.json", "render_settings.json"):
        print(f"{name}: {read_json(args.build / name)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["missing", "encode", "upload", "summary"])
    for name in ("--build", "--frames", "--out"):
        ap.add_argument(name, type=Path)
    args = ap.parse_args()
    globals()[args.command](args)


if __name__ == "__main__":
    main()
