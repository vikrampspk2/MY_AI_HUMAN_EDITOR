"""Private-only delivery stub — public GitHub Releases and GoFile uploads are permanently disabled."""
import sys
from pathlib import Path


def main(out_dir="out"):
    out = Path(out_dir)
    mp4s = sorted(p for p in out.iterdir() if p.is_file() and p.suffix.lower() == ".mp4") if out.exists() else []
    print(
        "[publish] PUBLIC PUBLISHING DISABLED (privacy lock). "
        "Upload final MP4s exclusively to the user's private Google Drive folder `Devi_70MM_Final`.",
        flush=True,
    )
    if mp4s:
        print("[publish] Local MP4s awaiting private Drive upload:", [p.name for p in mp4s], flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
