#!/usr/bin/env bash
# Pure 16-shard CPU Blender 4.5.18 LTS pipeline runner
# Usage: run_all.sh prep | shard <0..15> | assemble
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONUNBUFFERED=1

BLENDER_VER="4.5.18"
TARBALL="blender-${BLENDER_VER}-linux-x64.tar.xz"
BLENDER_URL="https://download.blender.org/release/Blender4.5/${TARBALL}"
BL="$PWD/.blender/blender"

apt_blender_libs() {
  local sudo=""
  [ "$(id -u)" -eq 0 ] || sudo=sudo
  $sudo apt-get update -qq
  $sudo apt-get install -y -qq --no-install-recommends \
    ffmpeg curl ca-certificates xz-utils \
    libxi6 libxxf86vm1 libxfixes3 libxrender1 libgl1 libegl1 \
    libx11-6 libxkbcommon0 libsm6 libice6 >/dev/null
}

ensure_deno() {
  export PATH="$HOME/.deno/bin:$PATH"
  if command -v deno >/dev/null 2>&1; then
    echo "[run_all] deno ready: $(deno --version | head -n1)"
    return 0
  fi
  echo "[run_all] installing deno..."
  curl -fsSL https://deno.land/install.sh | sh
  export PATH="$HOME/.deno/bin:$PATH"
  echo "[run_all] deno installed: $(deno --version | head -n1)"
}

fetch_blender() {
  if [ -s "$TARBALL" ] && xz -t "$TARBALL" >/dev/null 2>&1; then
    echo "[run_all] using cached $TARBALL"
    return 0
  fi
  echo "[run_all] downloading $BLENDER_URL..."
  rm -f "$TARBALL" "$TARBALL.part"
  curl -fL --retry 5 --retry-all-errors --retry-delay 5 -o "$TARBALL.part" "$BLENDER_URL"
  xz -t "$TARBALL.part"
  mv "$TARBALL.part" "$TARBALL"
}

unpack_blender() {
  fetch_blender
  if [ -x "$BL" ]; then
    return 0
  fi
  mkdir -p .blender
  tar -xJf "$TARBALL" -C .blender --strip-components=1
  "$BL" --version | head -n 2
}

run_blender() {
  "$BL" -b --factory-startup --python-exit-code 1 -P pipeline/render_3d.py -- --build build "$@"
}

case "${1:?stage required: prep | shard | assemble}" in
  prep)
    apt_blender_libs
    ensure_deno
    python3 -m pip install -q --upgrade pip
    python3 -m pip install -q -r pipeline/requirements.txt
    python3 pipeline/prep.py build
    unpack_blender
    run_blender --smoke
    ;;
  shard)
    SHARD="${2:?shard index 0..15 required}"
    apt_blender_libs
    unpack_blender
    run_blender --shard "$SHARD" --shards 16
    if [ "$SHARD" = "0" ]; then
      echo "[run_all] shard 0 rendering 48-frame 3D mr_vikky__07 watermark loop..."
      run_blender --watermark all
    fi
    ;;
  assemble)
    apt_blender_libs
    python3 -m pip install -q -r pipeline/requirements.txt
    unpack_blender
    BLENDER="$BL" python3 pipeline/composite.py --build build --out out
    ;;
  *)
    echo "Unknown stage: $1" >&2
    exit 2
    ;;
esac
