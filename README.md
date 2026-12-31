# DEVI 70MM Theatre Intro — Pure 16-Shard CPU Blender 4.5.18 LTS Pipeline

Genuine 3D theatre-grade 1080p 21:9 CinemaScope intro (`1920x810`, `24.000 fps`, `19.875s` / `477` frames), rendered end-to-end in **Blender 4.5.18 LTS Cycles** across **16 parallel GitHub Actions CPU shards** (`64` vCPUs total).

## Outputs (both generated on every push to `main`)
1. `DEVI_70MM_THEATRE_CLEAN.mp4` — 100% clean theatre master (Rec.709 H.264 High Profile CRF 14, 48kHz 320k AAC `-14 LUFS` with 0.6s fade-out).
2. `DEVI_70MM_THEATRE_mr_vikky__07.mp4` — Identical master with genuine 3D extruded brushed-silver `mr_vikky__07` watermark loop + soft drop shadow in bottom-right safe area.

## Workflow
- File: `.github/workflows/devi_70mm_render.yml`
- Triggers immediately on `push` to `main` or manual `workflow_dispatch`.
- **Job 1 (`prep`)**: installs `ffmpeg`, `deno`, `yt-dlp[default]`, `pytubefix`, `gdown`, `librosa`, downloads audio & Aaradhana reference video, builds `beats.json` + `sky_matte.png`, caches official `blender-4.5.18-linux-x64.tar.xz`, runs Blender 4.5.18 API smoke gate.
- **Job 2 (`render_shards`)**: 16 parallel CPU shards render all 477 frames (`F1–335` hero 3D + volumetric smoke + behind-text 3D lightning + sparks + glare; `F336–477` 3D volumetric storm sky + 3D forked lightning + glare). Shard 0 also renders the 48-frame 3D `mr_vikky__07` watermark loop.
- **Job 3 (`assemble_publish`)**: merges all shards, composites Act 4 warm true-color Devi 70MM theatre photo (`4ec806eb-e90b-4500-baae-46ed0eba9b3f.png`) over the Blender 3D storm sky via feathered roofline matte, encodes and `ffprobe`-validates both MP4s, and publishes to Actions Artifacts, a permanent GitHub Release, and GoFile/Litterbox mirrors (`LINKS.txt` + Step Summary).

## Local Check
```bash
python3 pipeline/selftest.py
```
