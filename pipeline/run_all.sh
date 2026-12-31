#!/usr/bin/env bash
# Usage: run_all.sh prep | shard <n> <full|preview> | assemble <full|preview> | all
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONUNBUFFERED=1
BL="$PWD/.blender/blender"
TARBALL=blender-4.5.10-linux-x64.tar.xz

system_deps() {
  local sudo=""
  [ "$(id -u)" -eq 0 ] || sudo=sudo
  $sudo apt-get update -qq
  $sudo apt-get install -y -qq ffmpeg libxi6 libxxf86vm1 libxfixes3 libxrender1 libxkbcommon0 libsm6 libgl1 >/dev/null
}

fetch_blender() {
  [ -s "$TARBALL" ] && xz -t "$TARBALL" && return 0
  curl -fL --retry 5 --retry-all-errors -o "$TARBALL.part" \
    "https://download.blender.org/release/Blender4.5/$TARBALL"
  mv "$TARBALL.part" "$TARBALL"
}

unpack_blender() {
  fetch_blender
  [ -x "$BL" ] && return 0
  mkdir -p .blender
  tar -xJf "$TARBALL" -C .blender --strip-components=1
}

render() {
  "$BL" -b --factory-startup --python-exit-code 1 -P pipeline/render_3d.py -- --build build "$@"
}

prep() {
  python3 -m pip install -q -r pipeline/requirements.txt
  python3 pipeline/prep.py build
  unpack_blender
  render --smoke
}

case "${1:?stage}" in
  prep)
    system_deps
    prep
    ;;
  shard)
    system_deps
    unpack_blender
    if [ "$3" = preview ]; then
      render --frames 1,120,195,294
      render --watermark 0,24
    else
      render --shard "$2"
      if [ "$2" = 0 ]; then render --watermark all; fi
    fi
    ;;
  assemble)
    system_deps
    python3 -m pip install -q -r pipeline/requirements.txt
    if [ "$2" = preview ]; then
      python3 pipeline/composite.py --preview
    else
      unpack_blender
      python3 pipeline/composite.py
    fi
    ;;
  all)  # Kaggle GPU: one Blender process per GPU, then composite
    system_deps
    prep
    gpus=$(nvidia-smi -L | wc -l)
    pids=()
    for ((g = 0; g < gpus; g++)); do
      CUDA_VISIBLE_DEVICES=$g render --shard "$g" --shards "$gpus" &
      pids+=($!)
    done
    for p in "${pids[@]}"; do wait "$p"; done
    render --watermark all
    python3 pipeline/composite.py
    ;;
  *)
    echo "unknown stage $1" >&2
    exit 2
    ;;
esac
