#!/usr/bin/env bash
# luts_fetch.sh <driveFileId> [destDir] — fetch Joe's licensed LUT pack from his Drive and unpack it.
# Prints the line to export: JOE_LUTS=<dir>/All LUT Packs in one Download/Cinematic And Allround LUTs
# The file ID is NOT kept in this repo (public site, licensed pack): it is in Claude's memory note
# "lut-pack-drive-location", or search Drive for "All LUT Packs in one Download.zip".
# Never copy the pack or any .cube file into the repo.
set -euo pipefail
[ $# -ge 1 ] || { echo "usage: luts_fetch.sh <driveFileId> [destDir]" >&2; exit 2; }
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="${2:-${TMPDIR:-/tmp}/joe-luts}"
ROOT="$DEST/All LUT Packs in one Download/Cinematic And Allround LUTs"
mkdir -p "$DEST"
if [ ! -d "$ROOT" ]; then
  bash "$HERE/drive_fetch.sh" "$1" "$DEST/luts.zip" >&2
  python3 -I -c 'import sys,zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' "$DEST/luts.zip" "$DEST"
  rm -f "$DEST/luts.zip"
fi
[ -d "$ROOT" ] || { echo "unpacked, but the expected folder is missing: $ROOT" >&2; exit 1; }
n=$(find "$DEST" -iname '*.cube' | wc -l)
echo "$n LUTs ready" >&2
echo "export JOE_LUTS=\"$ROOT\""
