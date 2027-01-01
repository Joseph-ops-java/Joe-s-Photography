#!/usr/bin/env bash
# drive_fetch.sh <fileId> <out> [size]                         one file
# drive_fetch.sh --manifest files.tsv --dir <shoot> [--jobs 2]  a whole shoot
#
# Download Drive files shared as "Anyone with the link" (any size). File IDs come from the Google Drive connector's
# search_files. Private files fail here: ask Joe to link-share the shoot folder.
#
# One file. The bytes go to <out>.part and the file only gets its name once it is whole, so a half-downloaded clip
# is never mistaken for a clip. A transfer that drops, stalls (under 1 kB/s for 30 s) or times out is resumed where
# it stopped, up to 8 tries in one call; run the same command again to go on after that. [size] is the size in
# bytes from search_files: when given, the result must match it. A media file (.mp4 .mov .mxf .mts .m2ts .avi .mkv
# .mp3 .wav .m4a .aac) must also open with a duration, or it is not accepted.
#   <out>.id holds a fingerprint of the file ID (not the ID). Two cards both write C0001.MP4: a second, DIFFERENT
#   ID for a name that is already there is refused (it used to be appended to the first file), and the name to
#   use instead is printed: <first 8 characters of the ID>_<name>.
#   Exit: 0 downloaded or already there, 2 usage, 3 the name is taken by another file, 4 not shared / wrong ID
#   (Drive answered with an error or a sign-in page), 1 anything else (network, disk, a file that does not open).
#
# A shoot. files.tsv has one file a line: <fileId> TAB <name> [TAB <size in bytes>] ("#" lines are skipped; a name
# may hold a folder: cardA/C0001.MP4). Every file goes to <shoot>/<name>, --jobs at a time (default 2). Before
# anything is fetched the sizes are added up against the free space of <shoot>. One file failing does not stop the
# others; at the end a table says ok / failed / not-shared / name-taken per file, and the exit code is 0 only when
# all are ok. Run it again to fetch what is missing: finished files are skipped, parts are resumed.
set -uo pipefail
me="drive_fetch.sh"
usage(){ sed -n '2,/^set /{/^set /d;s/^# \{0,1\}//;p}' "$0"; }
case "${1:-}" in -h|--help) usage; exit 0;; "") usage; echo "usage: $me <fileId> <out> [size]  |  $me --manifest files.tsv --dir <shoot> [--jobs 2]" >&2; exit 2;; esac
base="${JOE_DRIVE_URL:-https://drive.usercontent.google.com/download}"
hint="Ask Joe to share the file (or its folder) as 'Anyone with the link', and take the ID from the Drive connector's search_files."
fsize(){ stat -c%s "$1" 2>/dev/null || stat -f%z "$1" 2>/dev/null || echo 0; }
tagof(){ if command -v sha256sum >/dev/null 2>&1; then printf '%s' "$1" | sha256sum | cut -c1-16; else printf '%s' "$1" | shasum -a 256 | cut -c1-16; fi; }
freekb(){ df -Pk "$1" 2>/dev/null | awk 'NR==2{print $4}'; }

one(){
  local id="$1" out="$2" want="${3:-}" part tag rc=0 n have url name
  case "$want" in ''|*[!0-9]*) [ -z "$want" ] || { echo "$me: size must be a whole number of bytes, got '$want'" >&2; return 2; };; esac
  mkdir -p "$(dirname "$out")" || return 1
  part="$out.part"; tag=$(tagof "$id"); name=$(basename "$out")
  url="$base?id=$id&export=download&confirm=t"
  local other="$(dirname "$out")/$(printf '%s' "$id" | cut -c1-8)_$name"
  if [ -f "$out.id" ] && [ "$(cat "$out.id" 2>/dev/null)" != "$tag" ] && { [ -e "$out" ] || [ -e "$part" ]; }; then
    echo "$me: $out already holds a DIFFERENT Drive file (two cards can both write $name). Nothing was changed." >&2
    echo "  Fetch this one under another name:  $me <fileId> \"$other\"" >&2
    return 3
  fi
  if [ -e "$out" ]; then
    if [ -f "$out.id" ] || { [ -n "$want" ] && [ "$(fsize "$out")" = "$want" ]; }; then
      if [ -n "$want" ] && [ "$(fsize "$out")" != "$want" ]; then
        echo "$me: $out is there but is $(fsize "$out") bytes, not the $want expected: remove it and fetch again." >&2; return 1
      fi
      printf '%s' "$tag" > "$out.id"; echo "already here: $out ($(fsize "$out") bytes)"; return 0
    fi
    echo "$me: $out exists and nothing says which Drive file it is. Nothing was changed." >&2
    echo "  Remove it to fetch again, or use another name:  $me <fileId> \"$other\"" >&2
    return 3
  fi
  printf '%s' "$tag" > "$out.id"
  for n in 1 2 3 4 5 6 7 8; do
    rc=0
    curl -fSL --connect-timeout 20 --speed-limit 1024 --speed-time 30 -C - -o "$part" "$url" 2>"$part.err" || rc=$?
    have=$(fsize "$part")
    if [ "$rc" -eq 22 ] && [ "$have" -gt 0 ] && curl -fsS --connect-timeout 20 -r 0-0 -o /dev/null "$url" 2>/dev/null; then
      rc=0                                   # the server refused to resume past the end: the part is already whole
    fi
    if [ "$rc" -eq 33 ]; then rm -f "$part"; rc=18; fi        # no resume on this server: start again
    case "$rc" in
      0) break ;;
      18|28|52|56) echo "$me: transfer interrupted (curl $rc) at $have bytes, try $n of 8; resuming" >&2; sleep "${JOE_FETCH_WAIT:-$((n < 5 ? n * 2 : 10))}" ;;
      *) break ;;
    esac
  done
  local err; err=$(tail -1 "$part.err" 2>/dev/null); rm -f "$part.err"
  if [ "$rc" -ne 0 ]; then
    case "$rc" in
      22) echo "$me: Drive refused the download (an HTTP error such as 404 or 403)." >&2
          echo "  The file ID is wrong, the file was deleted, it is not link-shared, or Drive's daily download quota for it is used up. $hint" >&2
          [ -s "$part" ] || rm -f "$part" "$out.id"; return 4 ;;
      6)  echo "$me: the host name could not be resolved: no network here, or the proxy does not allow Drive." >&2 ;;
      7)  echo "$me: could not connect to Drive: no network, or a firewall. Try again." >&2 ;;
      23) echo "$me: could not write $part: the disk is full or the folder is read-only ($(freekb "$(dirname "$out")") kB free)." >&2 ;;
      18|28|52|56) echo "$me: the transfer broke 8 times (last: curl $rc). $(fsize "$part") bytes are kept in $part: run the same command again to go on." >&2 ;;
      *)  echo "$me: curl failed with exit $rc${err:+ ($err)}." >&2 ;;
    esac
    [ -s "$part" ] || rm -f "$part" "$out.id"
    return 1
  fi
  if head -c 300 "$part" | grep -qi '<html\|<!doctype html'; then
    echo "$me: got a web page, not the file: it is not link-shared (or Drive wants a sign-in). $hint" >&2
    rm -f "$part" "$out.id"; return 4
  fi
  have=$(fsize "$part")
  if [ -n "$want" ] && [ "$have" != "$want" ]; then
    if [ "$have" -lt "$want" ]; then
      echo "$me: $have of $want bytes arrived; kept in $part. Run the same command again to go on." >&2
    else
      echo "$me: $have bytes arrived but the file is $want: not the same file. $part removed." >&2; rm -f "$part" "$out.id"
    fi
    return 1
  fi
  case "$(printf '%s' "$name" | tr 'A-Z' 'a-z')" in
    *.mp4|*.mov|*.mxf|*.mts|*.m2ts|*.avi|*.mkv|*.mp3|*.wav|*.m4a|*.aac)
      if command -v ffprobe >/dev/null 2>&1; then
        local d; d=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$part" 2>/dev/null | head -1)
        if ! awk "BEGIN{exit !(\"$d\" + 0 > 0)}"; then
          echo "$me: $name arrived ($have bytes) but does not open as media (no duration): cut short at the source, or the wrong size." >&2
          echo "  Kept as $part. Give the size from search_files as the third argument and run again, or have Joe upload it again." >&2
          return 1
        fi
        mv -f "$part" "$out" || return 1
        echo "ok: $out  $have bytes  ${d}s"; return 0
      fi ;;
  esac
  mv -f "$part" "$out" || return 1
  echo "ok: $out  $have bytes"
}

if [ "$1" != "--manifest" ] && [ "$1" != "--dir" ] && [ "$1" != "--jobs" ]; then
  [ $# -ge 2 ] && [ $# -le 3 ] || { echo "usage: $me <fileId> <out> [size]" >&2; exit 2; }
  one "$@"; exit $?
fi

man=""; dir=""; jobs=2
while [ $# -gt 0 ]; do
  case "$1" in
    --manifest) man="${2:-}"; shift ;;
    --dir) dir="${2:-}"; shift ;;
    --jobs) jobs="${2:-}"; shift ;;
    *) echo "$me: unknown argument $1" >&2; exit 2 ;;
  esac
  shift || true
done
[ -n "$man" ] && [ -n "$dir" ] || { echo "usage: $me --manifest files.tsv --dir <shoot> [--jobs 2]" >&2; exit 2; }
[ -f "$man" ] || { echo "$me: manifest not found: $man" >&2; exit 2; }
case "$jobs" in ''|*[!0-9]*|0) echo "$me: --jobs needs a number of 1 or more" >&2; exit 2;; esac
mkdir -p "$dir" || exit 1
tab=$(printf '\t')
rows=$(grep -v '^[[:space:]]*#' "$man" | grep -v '^[[:space:]]*$' | tr -d '\r')
[ -n "$rows" ] || { echo "$me: no file in $man (one a line: <fileId> TAB <name> [TAB <size>])" >&2; exit 2; }
bad=$(printf '%s\n' "$rows" | awk -F"$tab" 'NF < 2 || $1 == "" || $2 == "" || $2 ~ /^\// || $2 ~ /(^|\/)\.\.(\/|$)/ {print NR": "$0}')
[ -z "$bad" ] || { echo "$me: these lines of $man are not '<fileId> TAB <name> [TAB <size>]' with a name inside the shoot folder:" >&2; echo "$bad" >&2; exit 2; }
dup=$(printf '%s\n' "$rows" | awk -F"$tab" '{n[$2]++} END{for (k in n) if (n[k] > 1) print k}')
[ -z "$dup" ] || { echo "$me: the same name is listed more than once (two cards?). Give each its own name, for example cardA/<name> and cardB/<name>:" >&2; echo "$dup" >&2; exit 2; }
# what is still to come, against the free space
need=$(printf '%s\n' "$rows" | while IFS="$tab" read -r id name size; do
  [ -e "$dir/$name" ] && continue
  case "$size" in ''|*[!0-9]*) continue;; esac
  echo $((size - $(fsize "$dir/$name.part")))
done | awk '{s += $1} END{printf "%.0f", s / 1024}')
free=$(freekb "$dir")
if [ -n "$free" ] && [ "${need:-0}" -gt "$free" ]; then
  echo "$me: the shoot needs $(awk "BEGIN{printf \"%.1f\", $need / 1048576}") GB more and $dir has $(awk "BEGIN{printf \"%.1f\", $free / 1048576}") GB free. Nothing was fetched: make room, or fetch fewer files." >&2
  exit 1
fi
total=$(printf '%s\n' "$rows" | wc -l | tr -d ' ')
echo "$total file(s) -> $dir, $jobs at a time$([ "${need:-0}" -gt 0 ] && echo ", $(awk "BEGIN{printf \"%.1f\", $need / 1048576}") GB to come ($(awk "BEGIN{printf \"%.1f\", ${free:-0} / 1048576}") GB free)")"
st=$(mktemp -d "${TMPDIR:-/tmp}/drive_fetch.XXXXXX") || exit 1
trap 'rm -rf "$st"' EXIT
k=0; running=0
while IFS="$tab" read -r id name size; do
  k=$((k + 1))
  ( rc=0; bash "$0" "$id" "$dir/$name" ${size:+"$size"} >"$st/$k.out" 2>&1 || rc=$?; echo "$rc" >"$st/$k.rc" ) &
  running=$((running + 1))
  if [ "$running" -ge "$jobs" ]; then wait -n 2>/dev/null || wait; running=$((running - 1)); fi
done <<EOF
$rows
EOF
wait
k=0; fails=0
printf '%-12s %14s  %s\n' "status" "bytes" "file"
while IFS="$tab" read -r id name size; do
  k=$((k + 1)); rc=$(cat "$st/$k.rc" 2>/dev/null || echo 1)
  case "$rc" in 0) s="ok";; 4) s="not-shared";; 3) s="name-taken";; *) s="failed";; esac
  [ "$rc" = 0 ] || fails=$((fails + 1))
  printf '%-12s %14s  %s\n' "$s" "$(fsize "$dir/$name")" "$name"
  [ "$rc" = 0 ] || sed 's/^/             /' "$st/$k.out" | tail -3
done <<EOF
$rows
EOF
if [ "$fails" -gt 0 ]; then
  echo "$fails of $total file(s) are NOT here. Run the same command again for the failed ones (parts are resumed); not-shared ones need Joe to share them."
  exit 1
fi
echo "all $total file(s) are here"
