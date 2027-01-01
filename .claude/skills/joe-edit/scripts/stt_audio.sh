#!/usr/bin/env bash
# stt_audio.sh <video> <out.mp3>                         the whole sound of one clip
# stt_audio.sh --passages <selects.json> <out.mp3>       only the speech candidates of a shoot, joined
# stt_audio.sh --map <p.map.json> <transcript.json> <dir>   the transcript of that join, back to one word file a clip
#
# Small mono speech track for the AssemblyAI upload (limit 4.5 MB, about 18 min at 32 kbit/s).
# A clip with no sound is not an error: it says so and exits 0 without writing a file.
#
# --passages reads "speech_candidates" from selects.py's selects.json (each with half a second either side) and
# joins them into one mp3 with 0.6 s of silence between, so a two-hour shoot is one upload of a few minutes. Beside
# it goes the map, named as the mp3 with .map.json for its extension (p.mp3 -> p.map.json): [{src, name, in, out, at}], "at" = where that passage starts in the joined file.
# The candidates are unvalidated (sung vocals fire them too): expect some passages with no speech.
# --map takes the transcript of the joined file (AssemblyAI JSON with "words", times in milliseconds) and writes,
# for every source clip that got words, <dir>/<name>.words.json with the times in that clip's own seconds: the
# word file "captions": {"words": {...}} takes. It prints the mapping to paste.
# When submitting the transcript: keyterms_prompt = the names and places from Joe's concept (names are what a
# transcriber gets wrong), disfluencies false, language_code set (en_uk / en_us ...; do not let it guess from music).
set -euo pipefail
usage(){ sed -n '2,/^set /{/^set /d;s/^# \{0,1\}//;p}' "$0"; }
case "${1:-}" in
  -h|--help) usage; exit 0 ;;
  "") usage; echo "usage: stt_audio.sh <video> <out.mp3> | --passages <selects.json> <out.mp3> | --map <p.map.json> <transcript.json> <dir>" >&2; exit 2 ;;
esac
hint='transcript call: keyterms_prompt = names from the concept, disfluencies false, language_code set'
check(){ local s; s=$(stat -c%s "$1" 2>/dev/null || stat -f%z "$1"); echo "$1 $s bytes"; [ "$s" -le 4500000 ] || { echo "over 4.5 MB: split with -ss/-t, or pass fewer passages" >&2; exit 1; }; }

if [ "$1" = "--passages" ]; then
  [ $# -eq 3 ] || { echo "usage: stt_audio.sh --passages <selects.json> <out.mp3>" >&2; exit 2; }
  [ -f "$2" ] || { echo "stt_audio.sh: not found: $2" >&2; exit 2; }
  mkdir -p "$(dirname "$3")"
  rc=0
  python3 - "$2" "$3" <<'PY' || rc=$?
import json, os, subprocess, sys
sel, out = sys.argv[1], sys.argv[2]
j = json.load(open(sel))
dur = {c["src"]: c.get("dur") or 0 for c in j.get("clips", [])}
name = {c["src"]: c.get("name") or os.path.basename(c["src"]) for c in j.get("clips", [])}
base = os.path.dirname(os.path.abspath(sel))
ps, at, cmd, parts = [], 0.0, ["ffmpeg", "-v", "error", "-nostdin", "-y"], []
for s in sorted(j.get("speech_candidates") or [], key=lambda s: (s["src"], s["in"])):
    src = s["src"] if os.path.exists(s["src"]) else os.path.join(base, s["src"])
    if not os.path.exists(src):
        print(f"stt_audio.sh: skipped {s['src']}: file not found", file=sys.stderr)
        continue
    a = max(0.0, s["in"] - 0.5)
    b = s["out"] + 0.5 if not dur.get(s["src"]) else min(dur[s["src"]], s["out"] + 0.5)
    if at + (b - a) > 17 * 60:
        print(f"stt_audio.sh: stopped at 17 min; {s['src']} {s['in']:g}-{s['out']:g} and later passages are left out", file=sys.stderr)
        break
    cmd += ["-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", src]
    parts.append(f"[{len(ps)}:a:0]aresample=16000,aformat=channel_layouts=mono,apad=pad_dur=0.6[a{len(ps)}]")
    ps.append({"src": s["src"], "name": name.get(s["src"], os.path.basename(s["src"])), "in": round(a, 3), "out": round(b, 3), "at": round(at, 3)})
    at += (b - a) + 0.6
if not ps:
    print("no speech candidates in " + sel + ": nothing to transcribe (selects.py found none, or was run without the voice model)")
    sys.exit(3)
cmd += ["-filter_complex", ";".join(parts) + ";" + "".join(f"[a{k}]" for k in range(len(ps))) + f"concat=n={len(ps)}:v=0:a=1[o]",
        "-map", "[o]", "-ac", "1", "-ar", "16000", "-b:a", "32k", out]
r = subprocess.run(cmd, capture_output=True, text=True)
if r.returncode:
    sys.exit("stt_audio.sh: ffmpeg could not join the passages: " + r.stderr.strip()[-300:])
mp = os.path.splitext(out)[0] + ".map.json"
json.dump(ps, open(mp, "w"), indent=1)
print(f"{len(ps)} passage(s), {at:.0f} s -> {out}; map {mp}")
PY
  [ "$rc" -eq 3 ] && exit 0
  [ "$rc" -eq 0 ] || exit "$rc"
  check "$3"; echo "$hint"; exit 0
fi

if [ "$1" = "--map" ]; then
  [ $# -eq 4 ] || { echo "usage: stt_audio.sh --map <p.map.json> <transcript.json> <dir>" >&2; exit 2; }
  for f in "$2" "$3"; do [ -f "$f" ] || { echo "stt_audio.sh: not found: $f" >&2; exit 2; }; done
  python3 - "$2" "$3" "$4" <<'PY'
import json, os, sys
mp, tr, out = json.load(open(sys.argv[1])), json.load(open(sys.argv[2])), sys.argv[3]
ws = tr.get("words") if isinstance(tr, dict) else tr
if not ws and isinstance(tr, dict):
    ws = [dict(w, speaker=w.get("speaker", u.get("speaker"))) for u in tr.get("utterances") or [] for w in u.get("words") or []]
if not ws:
    sys.exit("stt_audio.sh: no \"words\" in the transcript (ask for word timings: get_transcript with include_words)")
last = max(float(w["end"]) for w in ws)
total = max(p["at"] + p["out"] - p["in"] for p in mp)
k = 0.001 if last > total * 3 or all(float(w["start"]) == int(float(w["start"])) for w in ws) and last > 1000 else 1.0   # milliseconds?
per, lost = {}, 0
for w in ws:
    s, e = float(w["start"]) * k, float(w["end"]) * k
    mid = (s + e) / 2
    p = next((p for p in mp if p["at"] - 0.05 <= mid <= p["at"] + (p["out"] - p["in"]) + 0.05), None)
    if p is None:                                   # a word heard in the silence between two passages
        lost += 1
        continue
    d = {"text": w.get("text", ""), "start": round(s - p["at"] + p["in"], 3), "end": round(e - p["at"] + p["in"], 3)}
    if w.get("speaker") is not None:
        d["speaker"] = w["speaker"]
    per.setdefault((p["src"], p["name"]), []).append(d)
os.makedirs(out, exist_ok=True)
paste = {}
for (src, name), words in per.items():
    f = os.path.join(out, os.path.splitext(name.replace("/", "_").replace(os.sep, "_"))[0] + ".words.json")
    json.dump({"words": words, "unit": "seconds", "source": src}, open(f, "w"), indent=1)
    paste[src] = f
    print(f"{len(words):4d} word(s)  {name}  -> {f}")
if lost:
    print(f"{lost} word(s) fell between passages and were dropped")
print('paste into the edit list:  "captions": ' + json.dumps({"words": paste}))
PY
  exit $?
fi

[ $# -eq 2 ] || { echo "usage: stt_audio.sh <video> <out.mp3>" >&2; exit 2; }
[ -f "$1" ] || { echo "stt_audio.sh: not found: $1" >&2; exit 2; }
if [ -z "$(ffprobe -v error -select_streams a:0 -show_entries stream=codec_name -of csv=p=0 "$1" 2>/dev/null)" ]; then
  echo "no sound in $1: nothing to transcribe (no file written)"; exit 0
fi
mkdir -p "$(dirname "$2")"
ffmpeg -v error -nostdin -y -i "$1" -vn -ac 1 -ar 16000 -b:a 32k "$2"
check "$2"; echo "$hint"
