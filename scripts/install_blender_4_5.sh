#!/usr/bin/env bash
set -euo pipefail

INDEX_URL="https://download.blender.org/release/Blender4.5/"
# BLENDER_ARCHIVE_NAME pins every job of a run to the release chosen by the prep job.
ARCHIVE_NAME="${BLENDER_ARCHIVE_NAME:-}"
if [ -z "$ARCHIVE_NAME" ]; then
  PAGE="$(curl -fsSL --retry 5 --retry-all-errors -A Mozilla/5.0 "$INDEX_URL")"
  ARCHIVE_NAME="$(grep -oE 'blender-4\.5\.[0-9]+-linux-x64\.tar\.xz' <<< "$PAGE" | sort -uV | tail -n 1)"
fi

ARCHIVE="/tmp/$ARCHIVE_NAME"
rm -rf /tmp/blender
mkdir -p /tmp/blender
echo "BLENDER_ARCHIVE=$ARCHIVE_NAME"
curl --fail --location --retry 5 --retry-all-errors \
  --connect-timeout 30 --max-time 1800 \
  "$INDEX_URL$ARCHIVE_NAME" -o "$ARCHIVE"
tar -xJf "$ARCHIVE" --strip-components=1 -C /tmp/blender
chmod +x /tmp/blender/blender

if ldd /tmp/blender/blender | grep "not found"; then
  echo "BLENDER_LDD_MISSING: installing Ubuntu runtime libraries."
  sudo apt-get update -qq
  sudo apt-get install -y -qq libx11-6 libxxf86vm1 libxfixes3 libxi6 libxrender1 libxkbcommon0 \
    libsm6 libgl1 libegl1 libdbus-1-3 libfontconfig1 libfreetype6 libgomp1 libvulkan1
fi
if ldd /tmp/blender/blender | grep "not found"; then
  echo "Unresolved shared libraries remain for Blender" >&2
  exit 1
fi

VERSION_OUTPUT="$(/tmp/blender/blender --version)"
BLENDER_VERSION="$(grep -m1 '^Blender ' <<< "$VERSION_OUTPUT")"
echo "BLENDER_VERSION=$BLENDER_VERSION"
grep -Eq '^Blender 4\.5\.' <<< "$BLENDER_VERSION"
if [ -n "${GITHUB_OUTPUT:-}" ]; then echo "archive=$ARCHIVE_NAME" >> "$GITHUB_OUTPUT"; fi
