#!/usr/bin/env bash
# probe.sh <video-or-audio> [outdir] [--dense [fps]]
#   One file: streams, duration, cuts (scene changes), luma, loudness + true peak, and a 20-frame contact sheet.
#   --dense [fps]  also write timestamped sheets (default 2 frames a second, 30 frames a page, the time burned
#                  into every frame): what you choose in/out points from. Works on single-take camera clips.
#   Cuts are scene changes scoring over 0.3: a LOWER BOUND on dark club footage, where a hard cut between two
#   similar shots scores under that. Count cuts on the dense sheet when the number matters.
set -uo pipefail
usage(){ echo "usage: probe.sh <video-or-audio> [outdir] [--dense [fps]]" >&2; exit 2; }
f=""; out=""; dense=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dense) dense=2; if [ $# -gt 1 ] && [[ "$2" =~ ^[0-9]+([.][0-9]+)?$ ]]; then dense="$2"; shift; fi ;;
    -h|--help) usage ;;
    --*) echo "probe.sh: unknown option $1" >&2; usage ;;
    *) if [ -z "$f" ]; then f="$1"; elif [ -z "$out" ]; then out="$1"; else usage; fi ;;
  esac
  shift
done
[ -n "$f" ] || usage
[ -f "$f" ] || { echo "probe.sh: file not found: $f" >&2; exit 2; }
out="${out:-./probe}"; n=$(basename "${f%.*}"); mkdir -p "$out"
streams=$(ffprobe -v error -show_entries stream=codec_type,codec_name,width,height,r_frame_rate,pix_fmt,color_transfer,color_space -of compact "$f" 2>/dev/null || true)
[ -n "$streams" ] || { echo "probe.sh: ffprobe cannot read $f" >&2; exit 2; }
echo "$streams"
d=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$f" 2>/dev/null | head -1 || true)
case "$d" in ''|N/A) d=0 ;; esac
hasv=$(echo "$streams" | grep -c 'codec_type=video' || true)
hasa=$(echo "$streams" | grep -c 'codec_type=audio' || true)
if [ "$hasv" -gt 0 ]; then
  cuts=$(ffmpeg -hide_banner -nostdin -i "$f" -vf "select='gt(scene,0.3)',showinfo" -an -f null - 2>&1 | { grep -o 'pts_time:[0-9.]*' || true; } | cut -d: -f2 | tr '\n' ' ')
  c=$(echo "$cuts" | wc -w)
  echo "duration=${d}s cuts=$c avg_shot=$(awk "BEGIN{printf \"%.2f\", $d/($c+1)}")s$([ "$c" -eq 0 ] && echo ' (one take, or cuts too soft to detect)')"
  [ "$c" -gt 0 ] && echo "cut_times: $cuts"
  ffmpeg -hide_banner -nostdin -i "$f" -vf "fps=5,signalstats,metadata=print:file=-" -an -f null - 2>/dev/null |
    awk -F= '/YAVG/{y+=$2;n++} /SATAVG/{s+=$2} /YLOW=/{l+=$2} /YHIGH=/{h+=$2} END{if(n)printf "luma=%.0f sat=%.0f black_point=%.0f white_point=%.0f (limited-range Y: 16 = black, 235 = white)\n",y/n,s/n,l/n,h/n}'
else
  echo "duration=${d}s (no video stream: sound only)"
fi
if [ "$hasa" -gt 0 ]; then
  ffmpeg -hide_banner -nostdin -i "$f" -af ebur128=peak=true -vn -f null - 2>&1 | awk '/Summary:/{s=1} s&&/ I:/{i=$2" "$3} s&&/LRA:/{l=$2" "$3} s&&/Peak:/{p=$2" dBTP"} END{if(i)printf "loudness=%s range=%s true_peak=%s\n",i,l,p; else print "loudness: could not be measured (too short or silent)"}'
else
  echo "no audio"
fi
if [ "$hasv" -gt 0 ]; then
  step=$(awk "BEGIN{s=$d/20; print (s<0.05)?0.05:s}")
  if ffmpeg -v error -nostdin -y -i "$f" -vf "fps=1/$step,scale=320:-2,tile=5x4" -frames:v 1 "$out/$n-sheet.jpg" 2>/dev/null && [ -s "$out/$n-sheet.jpg" ]; then
    echo "sheet: $out/$n-sheet.jpg"
  else
    echo "sheet: could not be made (clip shorter than a frame?)"
  fi
  if [ -n "$dense" ]; then
    font=""
    for x in "$(dirname "$0")/../fonts/BebasNeue-Regular.ttf" /usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf; do
      [ -f "$x" ] && { font="$x"; break; }
    done
    fd=$(mktemp -d); cp "$font" "$fd/f.ttf" 2>/dev/null || true
    dt=""; [ -f "$fd/f.ttf" ] && dt=",drawtext=fontfile='$fd/f.ttf':text='%{pts\\:hms}':x=6:y=4:fontsize=22:fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=4"
    rm -f "$out/$n-dense-"*.jpg
    ffmpeg -v error -nostdin -y -i "$f" -vf "fps=$dense,scale=320:-2$dt,tile=6x5" -q:v 4 "$out/$n-dense-%02d.jpg" 2>/dev/null || true
    rm -rf "$fd"
    k=$(ls "$out/$n-dense-"*.jpg 2>/dev/null | wc -l)
    if [ "$k" -gt 0 ]; then
      echo "dense sheets ($dense frames a second, time on every frame, 30 a page): $k page(s) $out/$n-dense-01.jpg ..."
    else
      echo "dense sheets: could not be made"
    fi
  fi
fi
exit 0
