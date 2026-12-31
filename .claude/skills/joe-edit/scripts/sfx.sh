#!/usr/bin/env bash
# sfx.sh <outdir> : layered sound-design kit synthesised with ffmpeg only (no samples, nothing to license).
# Files: whoosh, whoosh_rev, impact, subdrop, riser (3.0 s), swell (1.5 s, reverse reverb), shutter, tick.
# Every file is 48 kHz stereo and peak-normalised to -3 dBFS, so one EDL gain range (0.6-0.8) fits all of them.
# riser and swell end dead on their last sample: place them at hit time minus their length.
# Built and judged by measurement (levels, spectra), not by ear. Prefer a real SFX pack when Joe supplies one.
set -euo pipefail
case "${1:-}" in -h|--help|"") sed -n '2,/^set /{/^set /d;s/^# \{0,1\}//;p}' "$0"; echo "usage: sfx.sh <outdir>"; [ -n "${1:-}" ] && exit 0 || exit 2;; esac
o="${1:?usage: sfx.sh <outdir>}"; mkdir -p "$o"; t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
ff(){ ffmpeg -v error -y "$@"; }
fin(){ # fin <in> <name>: to 48k stereo first (the mono upmix costs 3 dB), then peak-normalise to -3 dBFS
  ff -i "$1" -ar 48000 -ac 2 -c:a pcm_f32le "$t/st.wav"
  p=$(ffmpeg -hide_banner -i "$t/st.wav" -af volumedetect -f null - 2>&1 | awk '/max_volume/{print $5}')
  ff -i "$t/st.wav" -af "volume=$(awk "BEGIN{print -3-($p)}")dB" -c:a pcm_s16le "$o/$2.wav"; }
# convolution reverb: the impulse response is 1.8 s of decorrelated stereo noise with an exponential decay (a plate-like tail)
ff -f lavfi -i "anoisesrc=c=white:d=1.8:a=1:r=48000:seed=31" -f lavfi -i "anoisesrc=c=white:d=1.8:a=1:r=48000:seed=37" -filter_complex "[0:a][1:a]join=inputs=2:channel_layout=stereo,highpass=f=250,lowpass=f=7000,volume='exp(-4.2*t)':eval=frame,afade=t=in:d=0.004,afade=t=out:st=1.5:d=0.3,volume=0.02" "$t/ir.wav"
REV="aecho=0.8:0.7:37|61|89|127:0.45|0.35|0.28|0.2,aecho=0.9:0.6:173|251:0.3|0.2"     # dense-ish room tail from two echo banks

# WHOOSH 0.7 s: three noise bands whose envelopes peak one after another (reads as an upward sweep), flanged, panned L->R, short tail
ff -f lavfi -i "anoisesrc=c=pink:d=0.7:a=1:r=48000" -f lavfi -i "anoisesrc=c=white:d=0.7:a=0.5:r=48000:seed=7" -filter_complex "
[0:a]asplit=2[p1][p2];
[p1]bandpass=f=450:width_type=o:w=1.6,afade=t=in:d=0.22:curve=qsin,afade=t=out:st=0.22:d=0.30,volume=2.0[a];
[p2]bandpass=f=1700:width_type=o:w=1.6,afade=t=in:d=0.34:curve=exp,afade=t=out:st=0.34:d=0.26,volume=2.6[b];
[1:a]bandpass=f=6000:width_type=o:w=1.8,afade=t=in:d=0.43:curve=exp,afade=t=out:st=0.43:d=0.2,volume=2.2[c];
[a][b][c]amix=inputs=3:normalize=0,flanger=delay=1:depth=5:regen=45:width=70:speed=1.3,
aeval='val(0)*cos(PI/2*clip(t/0.6,0,1))|val(0)*sin(PI/2*clip(t/0.6,0,1))':c=stereo,apad=pad_dur=0.35,$REV,afade=t=out:st=0.85:d=0.2" "$t/whoosh.wav"
fin "$t/whoosh.wav" whoosh
ff -i "$o/whoosh.wav" -af "areverse" "$t/wr.wav"; fin "$t/wr.wav" whoosh_rev

# IMPACT 1.8 s (the file ends where the fade does: no silent tail to hold anything open): sub with a pitch drop (170->38 Hz), saturated mid body a phone speaker can reproduce, noise crack, low thud, stereo tail
ff -f lavfi -i "aevalsrc='sin(2*PI*(38*t+6*(1-exp(-22*t))))*exp(-3*t)':d=2.4:s=48000" \
   -f lavfi -i "aevalsrc='sin(2*PI*(110*t+9*(1-exp(-30*t))))*exp(-9*t)':d=2.4:s=48000" \
   -f lavfi -i "anoisesrc=c=white:d=2.4:a=1:r=48000:seed=3" -f lavfi -i "anoisesrc=c=pink:d=2.4:a=1:r=48000:seed=5" -i "$t/ir.wav" -filter_complex "
[0:a]volume=1.0[sub];
[1:a]volume=4,asoftclip=type=tanh,highpass=f=90,lowpass=f=2500,volume=0.55[body];
[2:a]highpass=f=1800,afade=t=out:d=0.07:curve=exp,volume=0.9[crack];
[3:a]lowpass=f=350,afade=t=out:d=0.35:curve=exp,volume=1.6[thud];
[body][crack][thud]amix=inputs=3:normalize=0,asplit[dry][w];
[w]aeval='val(0)|val(0)':c=stereo,apad=pad_dur=1.5[w2];[w2][4:a]afir=dry=1:wet=1:gtype=none,lowpass=f=4500,volume=0.35[wet];
[dry]aeval='val(0)|val(0)':c=stereo[d2];[sub]aeval='val(0)|val(0)':c=stereo[s2];
[d2][wet][s2]amix=inputs=3:normalize=0:duration=longest,afade=t=out:st=1.0:d=0.8,atrim=0:1.8" "$t/impact.wav"
fin "$t/impact.wav" impact

# SUB DROP 1.6 s: 90->30 Hz glide with a touch of 2nd/3rd harmonic so it is not silent on phones
ff -f lavfi -i "aevalsrc='(sin(2*PI*(30*t+24*(1-exp(-2.5*t))))+0.25*sin(4*PI*(30*t+24*(1-exp(-2.5*t))))+0.12*sin(6*PI*(30*t+24*(1-exp(-2.5*t)))))*exp(-1.6*t)':d=1.6:s=48000" \
   -af "afade=t=in:d=0.004,afade=t=out:st=1.2:d=0.4" "$t/subdrop.wav"
fin "$t/subdrop.wav" subdrop

# RISER 3 s: band layers entering low to high, an exponential 3-octave tone pair with accelerating tremolo, widened; ends dead on the hit
ff -f lavfi -i "anoisesrc=c=pink:d=3:a=1:r=48000:seed=11" -f lavfi -i "anoisesrc=c=white:d=3:a=0.6:r=48000:seed=13" \
   -f lavfi -i "aevalsrc='(0.5*sin(2*PI*220*3/log(8)*(exp(log(8)*t/3)-1))+0.35*sin(2*PI*331*3/log(8)*(exp(log(8)*t/3)-1)))*(0.6+0.4*sin(2*PI*(2*t+1.6*t*t)))':d=3:s=48000" -filter_complex "
[0:a]asplit=2[p1][p2];
[p1]bandpass=f=700:width_type=o:w=2,afade=t=in:d=1.6:curve=qsin,afade=t=out:st=1.8:d=1.2,volume=1.2[a];
[p2]bandpass=f=2500:width_type=o:w=2,afade=t=in:d=2.6:curve=exp,volume=2.2[b];
[1:a]highpass=f=6000,afade=t=in:d=3:curve=exp,volume=2.0[c];
[2:a]afade=t=in:d=3:curve=exp,volume=0.8[tone];
[a][b][c][tone]amix=inputs=4:normalize=0,flanger=delay=2:depth=4:regen=30:speed=0.4,
aeval='val(0)|val(0)':c=stereo,haas=side_gain=0.7:middle_source=mid,afade=t=in:d=3:curve=tri,afade=t=out:st=2.985:d=0.015" "$t/riser.wav"
fin "$t/riser.wav" riser

# SWELL 1.5 s: reverse-reverb suck-in (a bright hit drowned in echo, reversed); place it so it ends on the cut
ff -f lavfi -i "anoisesrc=c=white:d=0.15:a=1:r=48000:seed=17" -i "$t/ir.wav" -filter_complex "[0:a]bandpass=f=2500:width_type=o:w=3,afade=t=out:d=0.15:curve=exp,aeval='val(0)|val(0)':c=stereo,apad=pad_dur=1.35[h];[h][1:a]afir=dry=1:wet=1:gtype=none,atrim=0:1.5,afade=t=out:st=0.8:d=0.7,areverse,afade=t=out:st=1.488:d=0.012" "$t/swell.wav"
fin "$t/swell.wav" swell

# SHUTTER: two short mechanical clicks 70 ms apart (photographer's sign-off), and a lighter TICK for beat accents
ff -f lavfi -i "anoisesrc=c=white:d=0.25:a=1:r=48000:seed=19" -filter_complex "
[0:a]asplit=2[x][y];[x]atrim=0:0.018,bandpass=f=3200:width_type=o:w=1.5,afade=t=out:d=0.018:curve=exp[a];
[y]atrim=0:0.03,bandpass=f=1900:width_type=o:w=1.5,afade=t=out:d=0.03:curve=exp,adelay=70,volume=0.8[b];
[a][b]amix=inputs=2:normalize=0:duration=longest,apad=pad_dur=0.1,aecho=0.8:0.5:11|23:0.3|0.2" "$t/shutter.wav"
fin "$t/shutter.wav" shutter
ff -f lavfi -i "anoisesrc=c=white:d=0.012:a=1:r=48000:seed=23" -f lavfi -i "sine=f=4200:d=0.025:r=48000" -filter_complex "[0:a]highpass=f=5000,afade=t=out:d=0.012:curve=exp[n];[1:a]afade=t=out:d=0.025:curve=exp,volume=0.5[s];[n][s]amix=inputs=2:normalize=0:duration=longest" "$t/tick.wav"
fin "$t/tick.wav" tick
ls "$o"
