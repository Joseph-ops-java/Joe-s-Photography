#!/usr/bin/env bash
# drive_fetch.sh <fileId> <out> — download a Drive file shared as "Anyone with the link" (any size, resumable).
# File IDs come from the Google Drive connector's search_files. Private files fail here: ask Joe to link-share the shoot folder.
set -euo pipefail
curl -fSL --retry 4 -C - -o "$2" "https://drive.usercontent.google.com/download?id=$1&export=download&confirm=t"
if head -c 200 "$2" | grep -qi '<html'; then echo "got an HTML page, not the file: not link-shared?" >&2; exit 1; fi
ls -la "$2"
