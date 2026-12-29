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
BLENDER_VERSION="$(/tmp/blender/blender --version | head -n 1)"
echo "BLENDER_VERSION=$BLENDER_VERSION"
grep -Eq '^Blender 4\.5\.' <<< "$BLENDER_VERSION"
echo "BLENDER_INSTALL_OK=/tmp/blender/blender"
