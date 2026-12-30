#!/usr/bin/env bash
set -euo pipefail

INDEX_URL="https://download.blender.org/release/Blender4.5/"
ARCHIVE_NAME="$(python3 - <<'PY'
import re
import urllib.request

url = "https://download.blender.org/release/Blender4.5/"
request = urllib.request.Request(url, headers={"User-Agent": "Devi70mm-Installer/1.0"})
with urllib.request.urlopen(request, timeout=60) as response:
    page = response.read().decode("utf-8", errors="replace")
archives = set(
    re.findall(r'href=["\'](blender-4\.5\.\d+-linux-x64\.tar\.xz)["\']', page, re.IGNORECASE)
)
if not archives:
    raise SystemExit("No official Blender 4.5.x Linux x64 tarball found in the release index.")
def version(name):
    match = re.search(r"blender-(\d+)\.(\d+)\.(\d+)-", name)
    if match is None:
        return (0, 0, 0)
    return tuple(int(part) for part in match.groups())
print(sorted(archives, key=version)[-1])
PY
)"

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
  echo "BLENDER_LDD_MISSING: attempting Ubuntu runtime library installation."
  RUNTIME_PACKAGES=(
    libx11-6 libxxf86vm1 libxfixes3 libxi6 libxrender1 libxkbcommon0
    libsm6 libgl1 libegl1 libwayland-client0 libdecor-0-0 libdbus-1-3
    libfontconfig1 libfreetype6 libopenal1 libpulse0 libsndfile1
    libglu1-mesa libxcursor1 libxrandr2 libxinerama1 libx11-xcb1
    libxcb-xinerama0 libxcb-cursor0 libxcb-keysyms1 libxcb-randr0
    libxcb-icccm4 libxcb-image0 libxcb-render-util0 libxcb-xfixes0
    libxcb-xkb1 libxkbcommon-x11-0 libvulkan1 libgomp1
  )
  sudo apt-get update
  sudo apt-get install -y "${RUNTIME_PACKAGES[@]}"
fi
ldd /tmp/blender/blender | tee /tmp/blender-ldd.txt
if grep -q "not found" /tmp/blender-ldd.txt; then
  echo "Unresolved shared libraries remain for Blender:" >&2
  grep "not found" /tmp/blender-ldd.txt >&2
  exit 1
fi
echo "BLENDER_LDD_OK: no unresolved shared libraries."

BLENDER_VERSION="$(/tmp/blender/blender --version | head -n 1)"
echo "BLENDER_VERSION=$BLENDER_VERSION"
grep -Eq '^Blender 4\.5\.' <<< "$BLENDER_VERSION"
echo "BLENDER_INSTALL_OK=/tmp/blender/blender"
