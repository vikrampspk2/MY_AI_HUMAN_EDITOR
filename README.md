# DEVI 70MM: 4K 21:9 cinema welcome intro

All CI logic is in `tools/ci.sh`. The workflow is a thin shim: copy `ci/devi_70mm_render.yml` to
`.github/workflows/devi_70mm_render.yml` once (needs a login or token with `workflow` scope).
After that, push a change to `trigger.txt` to render.

1. **prep** analyses the Drive reference, fetches the YouTube track, locks the timeline to the bass drop,
   builds and gates the Blender scene, then smoke-tests and calibrates samples.
2. **render** renders 16 interleaved parts on parallel runners.
3. **assemble** recovers missing frames, masters the clean and `mr_vikky_07` MP4s, runs QA and uploads.

Progress and GoFile links are written to `STATUS.md`.

## If a download is blocked
- YouTube: add secret `YT_COOKIES_B64` (base64 `cookies.txt`) or commit `assets/namaste_master.m4a`.
- Drive: share the file as "Anyone with the link" or commit `assets/reference.mp4`.
