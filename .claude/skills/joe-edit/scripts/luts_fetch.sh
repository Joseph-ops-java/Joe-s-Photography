#!/usr/bin/env bash
# luts_fetch.sh <driveFileId | pack.zip> [destDir] — fetch Joe's licensed LUT pack from his Drive and unpack it.
# Prints the line to export: JOE_LUTS=<dir>/All LUT Packs in one Download/Cinematic And Allround LUTs
# The file ID is NOT kept in this repo (public site, licensed pack): it is in Claude's memory note
# "reference_lut_pack_drive_location", or search Drive for "All LUT Packs in one Download.zip".
# Never copy the pack or any .cube file into the repo: a destination inside a git work tree is refused.
# A pack zip already on disk can be given in place of the ID. The pack is unpacked beside its final place and
# moved in whole, so a fetch that was interrupted never leaves half a pack that looks ready.
# Exit 1 when the pack cannot be fetched, has no .cube in it, or lacks a LUT that style.json's looks name.
set -euo pipefail
case "${1:-}" in -h|--help|"") sed -n '2,/^set /{/^set /d;s/^# \{0,1\}//;p}' "$0"; echo "usage: luts_fetch.sh <driveFileId | pack.zip> [destDir]"; [ -n "${1:-}" ] && exit 0 || exit 2;; esac
[ $# -ge 1 ] || { echo "usage: luts_fetch.sh <driveFileId | pack.zip> [destDir]" >&2; exit 2; }
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="${2:-${TMPDIR:-/tmp}/joe-luts}"
PACK="All LUT Packs in one Download"
ROOT="$DEST/$PACK/Cinematic And Allround LUTs"

# the pack is licensed and this repository is a public site: never unpack into a work tree (this one or any other)
up="$DEST"
while [ ! -d "$up" ] && [ "$up" != "/" ] && [ "$up" != "." ]; do up="$(dirname "$up")"; done
up="$(cd "$up" && pwd -P)"
top=""; d="$up"
while :; do
  if [ -e "$d/.git" ]; then top="$d"; break; fi
  [ "$d" = "/" ] && break
  d="$(dirname "$d")"
done
if [ -n "$top" ]; then
  echo "luts_fetch.sh: $DEST is inside the repository at $top. The LUT pack is licensed and must stay out of it" >&2
  echo "  (the site is public). Leave the folder out to use ${TMPDIR:-/tmp}/joe-luts, or give one outside the repository." >&2
  exit 1
fi

mkdir -p "$DEST"
if [ ! -d "$ROOT" ]; then
  ZIP="$DEST/luts.zip"; got=0
  if [ -f "$1" ]; then ZIP="$1"; else
    bash "$HERE/drive_fetch.sh" "$1" "$ZIP" >&2 || {
      echo "luts_fetch.sh: the LUT pack could not be downloaded. Check the ID in the memory note reference_lut_pack_drive_location (or search Drive for 'All LUT Packs in one Download.zip'), and that Joe shares the zip as 'Anyone with the link'." >&2
      echo "  Until then only a draft renders (with a warning, without the look); a full render stops." >&2
      exit 1; }
    got=1
  fi
  TMPU="$(mktemp -d "$DEST/.unpack.XXXXXX")"
  trap 'rm -rf "$TMPU"' EXIT
  python3 -I -c 'import sys,zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' "$ZIP" "$TMPU" 2>/dev/null || {
    echo "luts_fetch.sh: $ZIP is not a zip that can be unpacked (a broken download?). Fetch it again." >&2
    [ "$got" = 1 ] && rm -f "$ZIP"; exit 1; }
  [ "$got" = 1 ] && rm -f "$ZIP"
  [ -d "$TMPU/$PACK/Cinematic And Allround LUTs" ] || {
    echo "luts_fetch.sh: unpacked, but the expected folder is missing: $PACK/Cinematic And Allround LUTs. Nothing was kept." >&2; exit 1; }
  rm -rf "${DEST:?}/$PACK"
  mv "$TMPU/$PACK" "$DEST/$PACK"
fi
[ -d "$ROOT" ] || { echo "unpacked, but the expected folder is missing: $ROOT" >&2; exit 1; }
n=$(find "$DEST/$PACK" -iname '*.cube' | wc -l)
if [ "$n" -eq 0 ]; then
  echo "luts_fetch.sh: no .cube file under $DEST/$PACK: the pack folder is empty or half unpacked." >&2
  echo "  Remove that folder and run this again to fetch the pack afresh." >&2
  exit 1
fi
# every LUT a look in style.json names must be in the pack, found the way render.py looks for it
miss="$(python3 -I - "$HERE/../style.json" "$ROOT" <<'PY'
import json, os, sys
style, root = json.load(open(sys.argv[1])), sys.argv[2]
for name, look in sorted(style.get("looks", {}).items()):
    rel = look.get("lut") if isinstance(look, dict) else None
    if not rel:
        continue
    cands = [rel] if os.path.isabs(rel) else [os.path.join(root, rel), os.path.join(os.path.dirname(root), rel)] + \
        [os.path.join(root, d, rel) for d in sorted(os.listdir(root))]
    if not any(os.path.isfile(c) for c in cands):
        print(f"  look \"{name}\": {rel}")
PY
)"
if [ -n "$miss" ]; then
  echo "luts_fetch.sh: $n LUTs unpacked, but the pack lacks LUTs that style.json's looks name:" >&2
  echo "$miss" >&2
  echo "  A film rendered without them is not the look. Is this the right pack (All LUT Packs in one Download.zip), whole?" >&2
  exit 1
fi
echo "$n LUTs ready" >&2
echo "export JOE_LUTS=\"$ROOT\""
