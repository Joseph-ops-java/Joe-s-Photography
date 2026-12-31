#!/usr/bin/env bash
# stt_audio.sh <video> <out.mp3> — small mono speech track for the AssemblyAI upload (limit 4.5 MB ≈ 18 min).
set -euo pipefail
ffmpeg -v error -y -i "$1" -vn -ac 1 -ar 16000 -b:a 32k "$2"
s=$(stat -c%s "$2"); echo "$2 $s bytes"; [ "$s" -le 4500000 ] || { echo "over 4.5 MB: split with -ss/-t" >&2; exit 1; }
