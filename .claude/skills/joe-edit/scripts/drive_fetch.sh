#!/usr/bin/env bash
# drive_fetch.sh <fileId> <out> — download a Drive file shared as "Anyone with the link" (any size, resumable).
# File IDs come from the Google Drive connector's search_files. Private files fail here: ask Joe to link-share the shoot folder.
set -euo pipefail
case "${1:-}" in -h|--help|"") sed -n '2,/^set /{/^set /d;s/^# \{0,1\}//;p}' "$0"; echo "usage: drive_fetch.sh <fileId> <out>"; [ -n "${1:-}" ] && exit 0 || exit 2;; esac
mkdir -p "$(dirname "$2")"
hint="Ask Joe to share the file (or its folder) as 'Anyone with the link', and take the ID from the Drive connector's search_files."
rc=0
curl -fSL --retry 4 -C - -o "$2" "https://drive.usercontent.google.com/download?id=$1&export=download&confirm=t" || rc=$?
if [ "$rc" -ne 0 ]; then
  echo "drive_fetch.sh: Drive refused the download (curl exit $rc; 22 = an HTTP error such as 404 or 403)." >&2
  echo "  The file ID is wrong, the file was deleted, or it is not link-shared. $hint" >&2
  echo "  A network error or a daily download quota looks the same: try once more before asking." >&2
  [ -s "$2" ] || rm -f "$2"
  exit 1
fi
if head -c 200 "$2" | grep -qi '<html'; then echo "drive_fetch.sh: got an HTML page, not the file: it is not link-shared. $hint" >&2; rm -f "$2"; exit 1; fi
ls -la "$2"
