#!/usr/bin/env bash
# probe.sh <video> [outdir] — cuts, pacing, colour, loudness, contact sheet.
set -euo pipefail
f="$1"; out="${2:-./probe}"; n=$(basename "${f%.*}"); mkdir -p "$out"
d=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$f")
ffprobe -v error -show_entries stream=codec_type,codec_name,width,height,r_frame_rate -of compact "$f"
cuts=$(ffmpeg -hide_banner -i "$f" -vf "select='gt(scene,0.3)',showinfo" -an -f null - 2>&1 | grep -o 'pts_time:[0-9.]*' | cut -d: -f2 | tr '\n' ' ')
c=$(echo "$cuts" | wc -w)
echo "duration=${d}s cuts=$c avg_shot=$(awk "BEGIN{printf \"%.2f\", $d/($c+1)}")s"
echo "cut_times: $cuts"
ffmpeg -hide_banner -i "$f" -vf "fps=5,signalstats,metadata=print:file=-" -an -f null - 2>/dev/null |
  awk -F= '/YAVG/{y+=$2;n++} /SATAVG/{s+=$2} /YLOW=/{l+=$2} /YHIGH=/{h+=$2} END{if(n)printf "luma=%.0f sat=%.0f black_point=%.0f white_point=%.0f\n",y/n,s/n,l/n,h/n}'
ffmpeg -hide_banner -i "$f" -af ebur128 -vn -f null - 2>&1 | grep -E "^\s+(I:|LRA:)" | tr -s ' ' || echo "no audio"
step=$(awk "BEGIN{s=$d/20; print (s<0.5)?0.5:s}")
ffmpeg -v error -y -i "$f" -vf "fps=1/$step,scale=320:-1,tile=5x4" -frames:v 1 "$out/$n-sheet.jpg"
echo "sheet: $out/$n-sheet.jpg"
