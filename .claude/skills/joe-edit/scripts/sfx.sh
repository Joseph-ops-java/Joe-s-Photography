#!/usr/bin/env bash
# sfx.sh <outdir> — synthesise a basic sound-design kit (whoosh, impact, riser, tick). Prefer a real SFX pack when Joe supplies one.
set -euo pipefail
o="$1"; mkdir -p "$o"; f="ffmpeg -v error -y -f lavfi"
$f -i "anoisesrc=c=pink:d=0.5:a=0.9" -af "bandpass=f=1400:w=1800,afade=t=in:d=0.32:curve=exp,afade=t=out:st=0.32:d=0.18,volume=4" "$o/whoosh.wav"
$f -i "sine=f=48:d=1.2" -f lavfi -i "anoisesrc=c=white:d=0.09:a=0.8" -filter_complex "[0:a]afade=t=out:d=1.2:curve=exp,volume=2.5[a];[1:a]lowpass=f=900,afade=t=out:d=0.09[b];[a][b]amix=inputs=2:duration=first:normalize=0" "$o/impact.wav"
$f -i "anoisesrc=c=pink:d=2:a=0.8" -f lavfi -i "aevalsrc='0.15*sin(2*PI*(180*t+220*t*t))':d=2" -filter_complex "[0:a]highpass=f=600[a];[a][1:a]amix=inputs=2:normalize=0,afade=t=in:d=2:curve=exp,afade=t=out:st=1.95:d=0.05,volume=2" "$o/riser.wav"
$f -i "sine=f=2200:d=0.03" -af "afade=t=out:d=0.03,volume=0.6" "$o/tick.wav"
ls "$o"
