"""GitHub Release + GoFile (Litterbox fallback); writes LINKS.txt and the step summary."""
import json, os, subprocess, sys, time
from pathlib import Path


def sh(*cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=900).stdout.strip()


def mirror(path):
    for attempt in range(2):
        try:
            res = json.loads(sh("curl", "-sS", "--fail", "-F", f"file=@{path}", "https://upload.gofile.io/uploadfile"))
            if res.get("status") == "ok":
                return "GoFile", res["data"]["downloadPage"]
        except Exception as e:
            print(f"[publish] GoFile attempt {attempt + 1} failed: {e}")
            time.sleep(10)
    try:
        url = sh("curl", "-sS", "--fail", "-F", "reqtype=fileupload", "-F", "time=72h", "-F",
                 f"fileToUpload=@{path}", "https://litterbox.catbox.moe/resources/internals/api.php")
        if url.startswith("https://"):
            return "Litterbox 72h", url
    except Exception as e:
        print(f"[publish] Litterbox failed: {e}")
    return None


def main(out="out"):
    out = Path(out)
    files = sorted(p for p in out.iterdir() if p.suffix in (".mp4", ".jpg", ".png"))
    repo, run = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_RUN_ID"]
    tag = f"devi70mm-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}-{run}"
    sh("gh", "release", "create", tag, *map(str, files), "--title", tag,
       "--notes", f"Render run https://github.com/{repo}/actions/runs/{run}", "--latest=false")
    lines = [f"## DEVI 70MM: {tag}", ""]
    for p in files:
        lines.append(f"- [{p.name}](https://github.com/{repo}/releases/download/{tag}/{p.name})")
    for p in files:
        if p.suffix == ".mp4":
            hit = mirror(p)
            lines.append(f"- {hit[0]} mirror of {p.name}: {hit[1]}" if hit else f"- no mirror for {p.name}")
    text = "\n".join(lines) + "\n"
    (out / "LINKS.txt").write_text(text)
    sh("gh", "release", "upload", tag, str(out / "LINKS.txt"))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f:
            f.write(text)
    print(text)


if __name__ == "__main__":
    main(*sys.argv[1:])
