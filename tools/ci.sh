#!/usr/bin/env bash
# All CI logic lives here, so changing it never needs a token with `workflow` scope.
# Usage: ci.sh prep | render <part> | assemble
set -euo pipefail
export PYTHONUNBUFFERED=1
MODE="$1"
BL=/tmp/blender/blender
LOG=/tmp/ci.log
STAGE=setup
exec > >(tee -a "$LOG") 2>&1

status() { bash tools/status.sh "$1" "${2:-}"; }
finish() {
  rc=$?
  if [ "$rc" -ne 0 ] && [ "$MODE" != render ]; then sleep 2; status "${MODE}_FAILED at $STAGE" "$LOG"; fi
  exit "$rc"
}
trap finish EXIT
chunk() { "$BL" -b build/devi_70mm_master.blend --python-exit-code 1 -P tools/render_chunk.py -- --build build "$@"; }
install_blender() {
  BLENDER_ARCHIVE_NAME="$(sed -n 's/^archive=//p' build/blender.env)" GITHUB_OUTPUT= bash scripts/install_blender_4_5.sh
}

prep() {
  mkdir -p build
  STAGE=syntax
  python3 -m py_compile tools/*.py
  for f in scripts/*.sh tools/*.sh; do bash -n "$f"; done
  status "PREP: syntax OK, installing"
  STAGE=deps; bash tools/setup_env.sh
  STAGE=blender; GITHUB_OUTPUT="$PWD/build/blender.env" bash scripts/install_blender_4_5.sh
  STAGE=reference; python tools/analyze_reference.py --out build
  status "PREP: reference analysed"
  STAGE=audio; python tools/audio_sync.py --blueprint build/ref_blueprint.json --out build
  STAGE=facade; python tools/prepare_facade.py --out build
  curl -fsSL --retry 4 -o build/title.ttf https://raw.githubusercontent.com/google/fonts/main/ofl/anton/Anton-Regular.ttf ||
    cp /usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf build/title.ttf
  STAGE=build; "$BL" -b --factory-startup --python-exit-code 1 -P tools/build_scene.py -- --build build
  status "PREP: scene gate passed, smoke test running"
  STAGE=smoke; chunk --out build/smoke --smoke
  STAGE=calibrate; chunk --calibrate
  rm -rf build/calibration build/reference.mp4
  python tools/deliver.py summary --build build > /tmp/summary.txt
  status "PREP_OK, 16 chunks rendering" /tmp/summary.txt
}

render() {
  install_blender
  mkdir -p frames
  for attempt in 1 2 3; do
    left=$((310 - SECONDS / 60))
    [ "$left" -gt 5 ] || break
    timeout "$((left + 10))m" "$BL" -b build/devi_70mm_master.blend --python-exit-code 1 -P tools/render_chunk.py -- \
      --build build --out frames --part "$1" --deadline-min "$left" && return 0
  done
  return 1
}

assemble() {
  sudo rm -rf /usr/share/dotnet /usr/local/lib/android /opt/ghc
  STAGE=deps; bash tools/setup_env.sh
  mkdir -p frames
  STAGE=recover
  missing="$(python tools/deliver.py missing --build build --frames frames)"
  if [ -n "$missing" ]; then
    status "ASSEMBLE: recovering missing frames"
    install_blender
    begin=$SECONDS
    for attempt in 1 2 3; do
      left=$((215 - (SECONDS - begin) / 60))
      [ "$left" -gt 5 ] || break
      timeout "$((left + 10))m" "$BL" -b build/devi_70mm_master.blend --python-exit-code 1 -P tools/render_chunk.py -- \
        --build build --out frames --frames "$missing" --deadline-min "$left" || true
      missing="$(python tools/deliver.py missing --build build --frames frames)"
      [ -n "$missing" ] || break
    done
    if [ -n "$missing" ]; then echo "Frames still missing: $missing"; return 1; fi
  fi
  STAGE=encode; python tools/deliver.py encode --build build --frames frames --out out
  STAGE=qa; qa=passed
  python tools/qa_watcher.py --build build --frames frames --out out || qa=failed
  rm -rf frames
  STAGE=upload; python tools/deliver.py upload --out out | tee /tmp/links.txt
  { head -c 1500 out/qa_report.json 2>/dev/null || true; echo; cat /tmp/links.txt; } > /tmp/final.txt
  status "DELIVERED, QA $qa" /tmp/final.txt
  if [ "$qa" != passed ]; then trap - EXIT; exit 1; fi
}

"$@"
