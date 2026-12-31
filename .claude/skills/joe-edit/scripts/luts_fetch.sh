#!/usr/bin/env bash
# luts_fetch.sh <driveFileId> [destDir] — fetch Joe's licensed LUT pack from his Drive and unpack it.
# Prints the line to export: JOE_LUTS=<dir>/All LUT Packs in one Download/Cinematic And Allround LUTs
# The file ID is NOT kept in this repo (public site, licensed pack): it is in Claude's memory note
# "reference_lut_pack_drive_location", or search Drive for "All LUT Packs in one Download.zip".
# Never copy the pack or any .cube file into the repo.
set -euo pipefail
case "${1:-}" in -h|--help|"") sed -n '2,/^set /{/^set /d;s/^# \{0,1\}//;p}' "$0"; echo "usage: luts_fetch.sh <driveFileId> [destDir]"; [ -n "${1:-}" ] && exit 0 || exit 2;; esac
[ $# -ge 1 ] || { echo "usage: luts_fetch.sh <driveFileId> [destDir]" >&2; exit 2; }
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="${2:-${TMPDIR:-/tmp}/joe-luts}"
ROOT="$DEST/All LUT Packs in one Download/Cinematic And Allround LUTs"
mkdir -p "$DEST"
if [ ! -d "$ROOT" ]; then
  bash "$HERE/drive_fetch.sh" "$1" "$DEST/luts.zip" >&2 || {
    echo "luts_fetch.sh: the LUT pack could not be downloaded. Check the ID in the memory note reference_lut_pack_drive_location (or search Drive for 'All LUT Packs in one Download.zip'), and that Joe shares the zip as 'Anyone with the link'." >&2
    echo "  Until then only a draft renders (with a warning, without the look); a full render stops." >&2
    exit 1; }
  python3 -I -c 'import sys,zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' "$DEST/luts.zip" "$DEST"
  rm -f "$DEST/luts.zip"
fi
[ -d "$ROOT" ] || { echo "unpacked, but the expected folder is missing: $ROOT" >&2; exit 1; }
n=$(find "$DEST" -iname '*.cube' | wc -l)
echo "$n LUTs ready" >&2
echo "export JOE_LUTS=\"$ROOT\""
