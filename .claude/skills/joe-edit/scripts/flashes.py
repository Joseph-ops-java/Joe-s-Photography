#!/usr/bin/env python3
"""flashes.py <clip> [<clip> ...] [--top 8] [--share 0.45] [--json FILE] : find genuinely overexposed frames in the
footage (a strobe, a torch or pyro into the lens) to use as the film's one flash (rules.md rule 3).

A flash cut from real blown-out frames reads as the room's own light; the synthetic white pop ("fx": "flash") is the
fallback when the shoot has none. Every frame of every clip is read at 160 px wide. A frame counts as blown when at
least --share of its pixels (default 0.45) are at 235/255 or above. A frame at least 60 levels brighter than the
half second around it with a mean above 150, but fewer white pixels than that, is listed after the blown runs as
"BRIGHT, NOT BLOWN": it may be an inverted or tinted frame (found in an export) or a coloured light, so look at it
before using it. Neighbouring frames form one run.

Prints, brightest first: file, in/out in source seconds (whole frames), the run's length, the share of blown pixels,
and the clip to paste into the edit list. A run longer than 0.12 s is cut to its brightest 0.12 s (rule 3: a flash
clip lasts 0.04-0.12 s). The pasted clip carries "look": "none" so the grade's highlight ceiling does not dull it,
and a "why" starting with "flash:" so rules_check.py counts it.

  --top N      runs to print per call (default 8)
  --share S    blown share of the frame that counts (default 0.45; lower it for a torch that fills less of the frame)
  --json FILE  also write the runs as JSON: [{src, in, out, frames, fps, share, mean, kind ("blown"|"bright"), edl}]

A file that cannot be read (a download cut short, a sound file) is named on stderr and skipped; the rest are still
scanned. Frames are read 1,000 at a time, so a 20-minute clip costs megabytes, not gigabytes.

Exit 0 when at least one file was read (also with nothing found: it then says to use "fx": "flash"), 2 on bad
options or when no file could be read.
Not checked here: that the frames look good. Look at them (probe.sh --dense, or ffmpeg -ss <in> -frames:v 1).
numpy + ffmpeg only.
"""
import json
import os
import subprocess
import sys

try:
    import numpy as np
except ImportError:
    sys.exit("flashes.py: needs numpy (python3 -m pip install numpy)")

W, H = 160, 90
CHUNK = 1000                 # frames read at a time


def probe_fps(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=avg_frame_rate,r_frame_rate",
                        "-of", "json", path], capture_output=True, text=True)
    try:
        st = json.loads(r.stdout)["streams"][0]
    except (ValueError, KeyError, IndexError):
        return None
    for k in ("avg_frame_rate", "r_frame_rate"):
        try:
            a, b = st[k].split("/")
            if float(b) > 0 and float(a) > 0:
                return float(a) / float(b)
        except (ValueError, KeyError):
            pass
    return None


def scan(path, share_min):
    fps = probe_fps(path)
    if not fps:
        return None, []
    # read 1,000 frames at a time and keep two numbers a frame: a 20-minute clip at 50 fps is 60,000 frames, which
    # held whole took 1.7 GB
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-nostdin", "-i", path, "-an", "-vf",
                          f"scale={W}:{H}:flags=area:out_range=pc,format=gray", "-f", "rawvideo", "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    means, shares = [], []
    while True:
        buf = p.stdout.read(CHUNK * W * H)
        k = len(buf) // (W * H)
        if k:
            a = np.frombuffer(buf[:k * W * H], np.uint8).reshape(k, -1)
            means.append(a.sum(1, dtype=np.int64) / float(W * H))      # not .mean(): that makes a float copy of the chunk
            shares.append((a >= 235).sum(1, dtype=np.int64) / float(W * H))
        if len(buf) < CHUNK * W * H:
            break
    p.stdout.close()
    p.wait()
    if not means:
        return fps, None                                   # a picture stream, and not one frame of it could be read
    mean, share = np.concatenate(means), np.concatenate(shares)
    n = len(mean)
    k = max(int(round(fps / 4)), 1)                        # the half second around a frame, as a running median
    pad = np.pad(mean, k, mode="edge")
    around = np.array([np.median(pad[i:i + 2 * k + 1]) for i in range(n)])
    blown = (share >= share_min) | ((mean - around >= 60) & (mean >= 150))
    runs, i = [], 0
    lim = max(int(round(0.12 * fps)), 1)                   # rule 3: a flash clip is at most 0.12 s
    while i < n:
        if not blown[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and blown[j + 1]:
            j += 1
        a0, a1 = i, j + 1
        if a1 - a0 > lim:                                  # keep the brightest window of the allowed length
            sums = np.convolve(mean[a0:a1], np.ones(lim), "valid")
            a0 += int(np.argmax(sums))
            a1 = a0 + lim
        runs.append({"src": path, "in": round(a0 / fps, 4), "out": round(a1 / fps, 4), "frames": a1 - a0, "fps": round(fps, 3),
                     "run_frames": j + 1 - i, "share": round(float(share[a0:a1].max()), 3), "mean": round(float(mean[a0:a1].max()), 1)})
        i = j + 1
    for r in runs:
        r["kind"] = "blown" if r["share"] >= share_min else "bright"
        r["edl"] = {"src": r["src"], "in": r["in"], "out": r["out"], "look": "none",
                    "why": "flash: overexposed source frames" if r["kind"] == "blown" else
                    "flash: bright source frames, not blown (look at the still first)"}
    return fps, runs


def need_ffmpeg(tool):
    """Stop with one plain line when ffmpeg or ffprobe is not installed."""
    import shutil
    miss = [x for x in ("ffmpeg", "ffprobe") if not shutil.which(x)]
    if miss:
        sys.exit(f"flashes.py: {' and '.join(miss)} not found on PATH. Install ffmpeg (apt-get install ffmpeg, or "
                 "brew install ffmpeg); every script in this skill needs it")

def main():
    args = sys.argv[1:]
    if not args or any(a in ("-h", "--help") for a in args):
        print(__doc__)
        return 0 if args else 2
    need_ffmpeg("flashes.py")
    top, share, out, files = 8, 0.45, None, []
    i = 0
    try:
        while i < len(args):
            if args[i] == "--top":
                top = int(args[i + 1]); i += 2
            elif args[i] == "--share":
                share = float(args[i + 1]); i += 2
            elif args[i] == "--json":
                out = args[i + 1]; i += 2
            elif args[i].startswith("--"):
                raise ValueError(f"unknown option {args[i]}")
            else:
                files.append(args[i]); i += 1
        if not files or top < 1 or not 0 < share <= 1:
            raise ValueError("give at least one clip; --top 1 or more; --share between 0 and 1")
    except (ValueError, IndexError) as e:
        print(f"flashes.py: {e}", file=sys.stderr)
        return 2
    runs, failed = [], []
    for f in files:                                        # one file that cannot be read is named and skipped
        why = None
        if not os.path.isfile(f):
            why = "file not found"
        else:
            fps, r = scan(f, share)
            if fps is None:
                why = "no video in it, or it cannot be read (a download cut short?)"
            elif r is None:
                why = "no frame could be decoded (a download cut short?)"
            else:
                runs += r
        if why:
            failed.append({"src": f, "why": why})
            print(f"flashes.py: skipped {f}: {why}", file=sys.stderr)
    if len(failed) == len(files):
        print("flashes.py: none of the files could be read", file=sys.stderr)
        return 2
    nfiles = len(files) - len(failed)
    runs.sort(key=lambda r: (r["kind"] != "blown", -r["share"], -r["mean"]))
    if out:
        json.dump(runs, open(out, "w"), indent=1)
    if failed:
        print(f"{len(failed)} file(s) could not be read and were skipped: " + ", ".join(os.path.basename(x["src"]) for x in failed))
    if not runs:
        print(f"no overexposed frames in {nfiles} file(s): use \"fx\": \"flash\" on the drop image instead "
              "(or lower --share for a light that fills less of the frame)")
        return 0
    nb = sum(r["kind"] == "blown" for r in runs)
    print(f"{nb} overexposed run(s) and {len(runs) - nb} bright-but-not-blown run(s) in {nfiles} file(s); "
          f"the first {min(top, len(runs))}, blown ones first:")
    for r in runs[:top]:
        cut = f" (cut from a run of {r['run_frames']})" if r["run_frames"] > r["frames"] else ""
        short = "  SHORTER THAN 0.04 s: extend by a frame or use fx flash" if r["out"] - r["in"] < 0.04 - 1e-6 else ""
        print(f"  {os.path.basename(r['src'])}  {r['in']:.3f}-{r['out']:.3f}s  {r['frames']} frame(s){cut}  "
              f"blown {r['share'] * 100:.0f}%  mean {r['mean']:.0f}{short}"
              + ("" if r["kind"] == "blown" else "  BRIGHT, NOT BLOWN: a sudden bright frame with few white pixels "
                 "(inverted or tinted frames, a coloured light). Look at a still before using it"))
        print("    " + json.dumps(r["edl"]))
    return 0


if __name__ == "__main__":
    try:                                                 # "<script> -h | head": the reader left; no traceback
        code = main()
        sys.stdout.flush()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        code = 0
    sys.exit(code)
