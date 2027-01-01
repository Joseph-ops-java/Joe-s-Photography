#!/usr/bin/env bash
# probe.sh <video-or-audio> [outdir] [--cuts] [--dense [fps]] [--from S] [--to S]
#   One file: streams, duration, luma, loudness + true peak, and a 20-frame contact sheet.
#   --cuts         also find the cuts (scene changes) with scripts/cuts.py. For an EDITED film only: a camera file
#                  has none, the search reads every frame (minutes on a long clip), and a strobe or a bump would be
#                  listed as a cut. Without it the duration line says the cuts were not looked for.
#   --dense [fps]  also write timestamped sheets (default 2 frames a second, 30 frames a page). The label on each
#                  tile is the source time of the very frame shown (the first frame at or after each step), so a
#                  tile can be used as an in/out point. A cut can still fall BETWEEN two tiles: on an edited film
#                  take in/out points from the cut list, and sheet the frames around a cut at 10 a second.
#   --from S --to S  sheet only that range of the file (seconds), for example --dense 10 --from 9.5 --to 11.5 to
#                  see every fifth frame around a cut. Implies --dense; the sheets get the range in their name.
#                  The other lines (cuts, loudness, 20-frame sheet) are skipped.
#   Luma, black point and white point are always on the 8-bit scale (16 = black, 235 = white): the levels of a
#   10-bit file are divided by 4 and of a 12-bit file by 16, so a log clip does not read as four times over white.
#   Cuts come from scripts/cuts.py (every frame, threshold relative to the footage around it): hard cuts and flash
#   events are found, dissolves and fades are not, and a burst of very short shots counts as one flash event. On a
#   camera original a "cut" is a strobe or a bump. Without python3 + numpy it falls back to ffmpeg's scene detector
#   at 0.3, a LOWER BOUND that misses most cuts in dark footage, and says so.
set -uo pipefail
usage(){ echo "usage: probe.sh <video-or-audio> [outdir] [--cuts] [--dense [fps]] [--from S] [--to S]" >&2; exit 2; }
help(){ sed -n '2,/^set /p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'; exit 0; }
command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1 || { echo "probe.sh: ffmpeg and ffprobe are needed on PATH (apt-get install ffmpeg)" >&2; exit 2; }
f=""; out=""; dense=""; from=""; to=""; wantcuts=""
isnum(){ [[ "$1" =~ ^[0-9]+([.][0-9]+)?$ ]]; }
while [ $# -gt 0 ]; do
  case "$1" in
    --cuts) wantcuts=1 ;;
    --dense) dense=2; if [ $# -gt 1 ] && [[ "$2" =~ ^[0-9]+([.][0-9]+)?$ ]]; then dense="$2"; shift; fi ;;
    --from) [ $# -gt 1 ] && isnum "$2" || { echo "probe.sh: --from needs seconds" >&2; usage; }; from="$2"; shift ;;
    --to) [ $# -gt 1 ] && isnum "$2" || { echo "probe.sh: --to needs seconds" >&2; usage; }; to="$2"; shift ;;
    -h|--help) help ;;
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
range=""
if [ -n "$from$to" ]; then
  range=1; dense="${dense:-2}"; from="${from:-0}"; to="${to:-$d}"
  awk "BEGIN{exit !($to > $from)}" || { echo "probe.sh: --to must be after --from" >&2; exit 2; }
  [ "$hasv" -gt 0 ] || { echo "probe.sh: --from/--to sheet the picture and $f has none" >&2; exit 2; }
fi
if [ -n "$range" ]; then
  :
elif [ "$hasv" -gt 0 ]; then
  # signalstats reports in the file's own bit depth: bring 10- and 12-bit levels to the 8-bit scale
  div=1
  case "$(echo "$streams" | grep 'codec_type=video' | head -1)" in *pix_fmt=*p10*|*pix_fmt=*10le*|*pix_fmt=*10be*) div=4 ;; *pix_fmt=*p12*|*pix_fmt=*12le*|*pix_fmt=*12be*) div=16 ;; esac
  how="cuts.py"
  if [ -z "$wantcuts" ]; then
    echo "duration=${d}s (cuts not looked for: add --cuts for an edited film)"
  elif cuts=$(python3 "$(dirname "$0")/cuts.py" "$f" 2>/dev/null | grep '^cut_times:'); then
    cuts="${cuts#cut_times:}"
  else
    how="ffmpeg scene detector, a lower bound: python3 + numpy missing"
    cuts=$(ffmpeg -hide_banner -nostdin -i "$f" -vf "select='gt(scene,0.3)',showinfo" -an -f null - 2>&1 | { grep -o 'pts_time:[0-9.]*' || true; } | cut -d: -f2 | tr '\n' ' ')
  fi
  if [ -n "$wantcuts" ]; then
  c=$(echo "$cuts" | wc -w)
  echo "duration=${d}s cuts=$c avg_shot=$(awk "BEGIN{printf \"%.2f\", $d/($c+1)}")s ($how; shot boundaries incl. flash starts and ends)$([ "$c" -eq 0 ] && echo ' (one take, or only dissolves)')"
  [ "$c" -gt 0 ] && echo "cut_times: $cuts"
  fi
  ffmpeg -hide_banner -nostdin -i "$f" -vf "fps=5,signalstats,metadata=print:file=-" -an -f null - 2>/dev/null |
    awk -F= -v k="$div" '/YAVG/{y+=$2;n++} /SATAVG/{s+=$2} /YLOW=/{l+=$2} /YHIGH=/{h+=$2} END{if(n)printf "luma=%.0f sat=%.0f black_point=%.0f white_point=%.0f (limited-range Y on the 8-bit scale: 16 = black, 235 = white%s)\n",y/n/k,s/n/k,l/n/k,h/n/k,(k>1?"; file levels divided by " k:"")}'
else
  echo "duration=${d}s (no video stream: sound only)"
fi
if [ -n "$range" ]; then
  :
elif [ "$hasa" -gt 0 ]; then
  ffmpeg -hide_banner -nostdin -i "$f" -af ebur128=peak=true -vn -f null - 2>&1 | awk '/Summary:/{s=1} s&&/ I:/{i=$2" "$3} s&&/LRA:/{l=$2" "$3} s&&/Peak:/{p=$2" dBTP"} END{if(i)printf "loudness=%s range=%s true_peak=%s\n",i,l,p; else print "loudness: could not be measured (too short or silent)"}'
else
  echo "no audio"
fi
if [ "$hasv" -gt 0 ]; then
  if [ -z "$range" ]; then
  step=$(awk "BEGIN{s=$d/20; print (s<0.05)?0.05:s}")
  if ffmpeg -v error -nostdin -y -i "$f" -vf "fps=1/$step,scale=320:-2,tile=5x4" -frames:v 1 "$out/$n-sheet.jpg" 2>/dev/null && [ -s "$out/$n-sheet.jpg" ]; then
    echo "sheet: $out/$n-sheet.jpg"
  else
    echo "sheet: could not be made (clip shorter than a frame?)"
  fi
  fi
  if [ -n "$dense" ]; then
    font=""
    for x in "$(dirname "$0")/../fonts/BebasNeue-Regular.ttf" /usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf; do
      [ -f "$x" ] && { font="$x"; break; }
    done
    fd=$(mktemp -d); cp "$font" "$fd/f.ttf" 2>/dev/null || true
    # Each tile is the first source frame at or after its step, and the label is that frame's own time. (The fps
    # filter rounds to the NEAREST frame slot and stamps the slot's time: its labels ran up to half a step early.)
    off="${from:-0}"; seek=(); tag="dense"
    if [ -n "$range" ]; then
      seek=(-ss "$from" -t "$(awk "BEGIN{print $to-$from}")"); tag="dense-${from}-${to}"
    fi
    dt=""; [ -f "$fd/f.ttf" ] && dt=",drawtext=fontfile='$fd/f.ttf':text='%{pts\\:hms\\:$off}':x=6:y=4:fontsize=22:fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=4"
    rm -f "$out/$n-$tag-"[0-9][0-9]*.jpg
    ffmpeg -v error -nostdin -y "${seek[@]}" -i "$f" -vf "select='isnan(prev_selected_t)+gt(floor(t*$dense+0.0001)\,floor(prev_selected_t*$dense+0.0001))',scale=320:-2$dt,tile=6x5" -vsync 0 -q:v 4 "$out/$n-$tag-%02d.jpg" 2>/dev/null || true
    rm -rf "$fd"
    k=$(ls "$out/$n-$tag-"[0-9][0-9]*.jpg 2>/dev/null | wc -l)
    if [ "$k" -gt 0 ]; then
      echo "dense sheets ($dense frames a second${range:+, $from-$to s}, each tile labelled with the time of the frame shown, 30 a page): $k page(s) $out/$n-$tag-01.jpg ..."
    else
      echo "dense sheets: could not be made"
    fi
  fi
fi
exit 0
