# DEVI 70MM theatre intro (1920x810, 24 fps, 19.875 s)

**One-time setup:** move `ci/devi_70mm_render.yml` to `.github/workflows/devi_70mm_render.yml`
(open the file on GitHub, edit, change the path in the file name box, commit).

**Run it:** Actions → **DEVI 70MM Theatre Render** → Run workflow, or

    gh workflow run devi_70mm_render.yml -R vikrampspk2/MY_AI_HUMAN_EDITOR -f mode=preview

| Input | Meaning |
|---|---|
| `mode` | `full` (two MP4s) or `preview` (six stills, CPU only) |
| `force_cpu` | skip Kaggle |
| `audio_start` | song offset in seconds; `auto` puts the biggest energy jump on the first 70MM slam |

Kaggle GPU is tried first. If it is not running within 180 s, 16 CPU shards take over.
Results are in the run's artifacts, a GitHub Release, and GoFile/Litterbox (`LINKS.txt`).

Secrets: `KAGGLE_USERNAME`, `KAGGLE_KEY`; optional `YT_COOKIES_B64` if YouTube blocks the runner.
If it still blocks, commit the track as `assets/audio.m4a`.

Offline checks: `python3 pipeline/selftest.py`
