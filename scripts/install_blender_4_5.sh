#!/usr/bin/env bash
set -euo pipefail

INDEX_URL="https://download.blender.org/release/Blender4.5/"
ARCHIVE_NAME="$(python3 - <<'PY'
import re
import urllib.request

request = urllib.request.Request(
    "https://download.blender.org/release/Blender4.5/",
    headers={"User-Agent": "Devi70mm-BlenderInstaller/1.0"},
)
with urllib.request.urlopen(request, timeout=60) as response:
    html = response.read().decode("utf-8", errors="replace")
names = set(re.findall(r'href=["\'](blender-4\.5\.\d+-linux-x64\.tar\.xz)["\']', html, re.I))
if not names:
    raise SystemExit("No official Blender 4.5.x Linux x64 tarball found in release index.")
def version(name):
    match = re.search(r"blender-(\d+)\.(\d+)\.(\d+)-", name)
    return tuple(int(value) for value in match.groups()) if match else (0, 0, 0)
print(sorted(names, key=version)[-1])
PY
)"

ARCHIVE="/tmp/$ARCHIVE_NAME"
rm -rf /tmp/blender
mkdir -p /tmp/blender
echo "Installing official Blender archive: $ARCHIVE_NAME"
curl --fail --location --retry 5 --retry-all-errors \
  --connect-timeout 30 --max-time 1800 \
  "$INDEX_URL$ARCHIVE_NAME" -o "$ARCHIVE"
tar -xJf "$ARCHIVE" --strip-components=1 -C /tmp/blender
chmod +x /tmp/blender/blender
/tmp/blender/blender --version | head -n 2
/tmp/blender/blender --version | grep -Eq '^Blender 4\.5\.'
echo "BLENDER_INSTALL_OK=/tmp/blender/blender"
