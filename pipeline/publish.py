"""Publish BOTH masters to GitHub Release + GoFile (Litterbox 72h fallback) and $GITHUB_STEP_SUMMARY."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path


def sh(cmd, timeout=900):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=timeout).stdout.strip()


def upload_mirror(path):
    """Upload MP4 to GoFile, automatically falling back to Litterbox 72h."""
    for attempt in range(1, 3):
        try:
            raw = sh([
                "curl", "-sS", "--fail", "--max-time", "300",
                "-F", f"file=@{path}",
                "https://upload.gofile.io/uploadfile",
            ])
            res = json.loads(raw)
            if res.get("status") == "ok" and res.get("data", {}).get("downloadPage"):
                return "GoFile", res["data"]["downloadPage"]
        except Exception as e:
            print(f"[publish] GoFile attempt {attempt}/2 failed for {path.name}: {e}", flush=True)
            time.sleep(8)
    try:
        url = sh([
            "curl", "-sS", "--fail", "--max-time", "300",
            "-F", "reqtype=fileupload",
            "-F", "time=72h",
            "-F", f"fileToUpload=@{path}",
            "https://litterbox.catbox.moe/resources/internals/api.php",
        ])
        if url.startswith("https://"):
            return "Litterbox (72h)", url
    except Exception as e:
        print(f"[publish] Litterbox fallback failed for {path.name}: {e}", flush=True)
    return None


def main(out_dir="out"):
    out = Path(out_dir)
    files = sorted(p for p in out.iterdir() if p.is_file() and p.suffix.lower() in (".mp4", ".jpg", ".png"))
    mp4s = [p for p in files if p.suffix.lower() == ".mp4"]
    if len(mp4s) < 2:
        raise RuntimeError(f"Expected 2 final MP4s in {out}, found: {[p.name for p in mp4s]}")

    repo = os.environ["GITHUB_REPOSITORY"]
    run_id = os.environ["GITHUB_RUN_ID"]
    tag = f"devi70mm-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}"

    sh([
        "gh", "release", "create", tag,
        *[str(p) for p in files],
        "--title", tag,
        "--notes", f"DEVI 70MM 16-shard CPU Blender 4.5.18 LTS render\nRun: https://github.com/{repo}/actions/runs/{run_id}",
        "--latest=true",
    ])

    lines = [
        f"## DEVI 70MM Theatre Masters (`{tag}`)",
        "",
        "### Permanent GitHub Release (1-tap download)",
    ]
    for p in files:
        mb = p.stat().st_size / (1024 * 1024)
        url = f"https://github.com/{repo}/releases/download/{tag}/{p.name}"
        lines.append(f"- [{p.name}]({url}) ({mb:.2f} MB)")

    lines.append("")
    lines.append("### Direct Mirror Links")
    for p in mp4s:
        hit = upload_mirror(p)
        if hit:
            lines.append(f"- **{hit[0]}** — `{p.name}`: {hit[1]}")
        else:
            lines.append(f"- Mirror unavailable for `{p.name}` (use GitHub Release link above)")

    text = "\n".join(lines) + "\n"
    links_file = out / "LINKS.txt"
    links_file.write_text(text)
    sh(["gh", "release", "upload", tag, str(links_file), "--clobber"])

    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a") as fh:
            fh.write(text)
    print(text, flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
