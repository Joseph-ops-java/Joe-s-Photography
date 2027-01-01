#!/usr/bin/env python3
"""cuts.py <video> [--json out.json] [--abs 4] [--rel 4] [--plan edl.json [--sheet out.jpg [--cols 6] [--tile 480]]] : find the cuts in an EDITED film (an export, a draft).

Camera files have no cuts: run this only on something already cut. It reads every frame at 96x54 in grey and
measures the change from each frame to the next. A frame change counts when it is over --abs levels (of 255) AND
over --rel times the median change of the 25 frames around it, so the threshold follows the footage: a hard cut
between two dark club shots (a change of 5-20 levels on a still background) is found, a fast pan is not.
ffmpeg's scene detector with a fixed threshold misses most cuts in dark footage, which is why this exists.

Changes closer than 0.13 s to each other are one event:
  cut     a single change: one shot ends, the next starts at that time
  flash   two or more changes in a row (a strobe, a white pop, inverted frames, a burst of 1-6 frame shots):
          listed with its start and end; both are shot boundaries
Printed: one line per event, then "cut_times:" with every boundary in seconds (the time of the first frame of
the new shot). --json writes {"fps", "dur", "cuts": [...], "flashes": [[start, end], ...]}.

--plan <edl.json> checks a film you rendered against its edit list instead of printing the raw list: it lists
only (1) planned cuts with no picture change within 2 frames, and (2) picture changes more than 2 frames from any
planned cut, with the clip they fall in. Read it like this: a planned cut "not seen" between two similar frames
of one take is normal (look at the two frames); a change inside a shot is a fast pan, a strobe, a flash or
repeated frames from a mixed frame rate, and only matters when you did not expect it. The raw cut count of a
rendered film never equals the plan's segment count: use this.

--plan <edl.json> --sheet <out.jpg> also writes a contact sheet with ONE frame per planned shot (every burst
entry, the split, the gaps and the end card included), each tile labelled with its start time and source. The
frame is the middle of the shot; for a photo punch it is taken after the last jump, for the sign-off late enough
for the card to be up. probe.sh's sheet has 20 evenly spaced frames and skips short shots: read this one before
delivery. --cols N sets the tiles per row (default 6), --tile W the width of a tile in pixels (default 480;
--tile 960 --cols 3 is large enough to judge faces and halos on).

Not found: dissolves and fades (no single frame changes enough), and a cut between two near-identical frames.
A strobe-lit dance floor gives flash events that are not edits. Check the times on probe.sh --dense sheets
when one matters. Other scripts import find_cuts() from here (selects.py --cuts, probe.sh).
"""
import json, os, subprocess, sys

W, H = 96, 54


def find_cuts(src, abs_th=4.0, rel_th=4.0):
    """-> {"fps", "dur", "cuts": [t, ...], "flashes": [[a, b], ...], "events": [(kind, a, b, strength)]}"""
    import numpy as np
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=r_frame_rate,avg_frame_rate:format=duration", "-of", "json", src],
                       capture_output=True, text=True)
    try:
        j = json.loads(r.stdout or "{}")
        st = j["streams"][0]
        num, den = (st.get("avg_frame_rate") or st["r_frame_rate"]).split("/")
        fps = float(num) / float(den) if float(den) else 0.0
        if not 1 <= fps <= 240:
            num, den = st["r_frame_rate"].split("/")
            fps = float(num) / float(den)
        dur = float(j.get("format", {}).get("duration") or 0)
    except (KeyError, IndexError, ValueError, ZeroDivisionError):
        raise RuntimeError(f"no readable video in {src}")
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", src, "-an", "-vf",
                          f"fps={fps:.6f},scale={W}:{H}:flags=area,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    n = len(raw) // (W * H)
    out = {"fps": round(fps, 4), "dur": round(dur, 3), "cuts": [], "flashes": [], "events": []}
    if n < 3:
        return out
    a = np.frombuffer(raw[:n * W * H], np.uint8).reshape(n, H, W).astype(np.float32)
    d = np.abs(np.diff(a, axis=0)).mean(axis=(1, 2))          # d[i]: change from frame i to frame i + 1
    hits = []
    for i in range(len(d)):
        med = float(np.median(d[max(0, i - 12):i + 13]))
        if d[i] > abs_th and d[i] > rel_th * med:
            hits.append(i)
    groups, cur = [], []
    for i in hits:
        if cur and (i - cur[-1]) / fps > 0.13:
            groups.append(cur)
            cur = []
        cur.append(i)
    if cur:
        groups.append(cur)
    out["_d"], out["_hits"] = d, hits
    for g in groups:
        t0, t1 = (g[0] + 1) / fps, (g[-1] + 1) / fps
        strength = float(max(d[i] for i in g))
        if len(g) == 1:
            out["cuts"].append(round(t0, 3))
            out["events"].append(("cut", round(t0, 3), round(t0, 3), round(strength, 1)))
        else:
            out["cuts"] += [round(t0, 3), round(t1, 3)]
            out["flashes"].append([round(t0, 3), round(t1, 3)])
            out["events"].append(("flash", round(t0, 3), round(t1, 3), round(strength, 1), len(g)))
    return out


def against_plan(film, edl_path):
    """Print the planned cuts the picture does not show and the picture changes the plan does not explain."""
    import numpy as np
    here = os.path.dirname(os.path.abspath(__file__))
    r = subprocess.run([sys.executable, os.path.join(here, "render.py"), edl_path, "--plan"], capture_output=True, text=True)
    try:
        plan = json.loads(r.stdout)
        clips = json.load(open(edl_path))["clips"]
    except (ValueError, KeyError, OSError):
        sys.exit("cuts.py: render.py --plan failed for " + edl_path + ":\n" + (r.stderr or r.stdout)[-600:])
    res = find_cuts(film)
    fps, d, hits = res["fps"], res.get("_d"), set(res.get("_hits", []))
    if d is None:
        sys.exit(f"cuts.py: {film} is too short to read")
    num, den = (plan["fps"].split("/") + ["1"])[:2]
    pf = float(num) / float(den)
    if abs(pf - fps) > 0.01 * pf or abs(plan["total"] - len(d) / fps) > 0.25:
        print(f"note: the film is {fps:g} fps and {(len(d) + 1) / fps:.2f} s, the plan {pf:g} fps and {plan['total']:.2f} s: "
              "is this the film of this edit list?")
    segs = plan["segments"]

    def what(sg):
        c = clips[sg["clip"]] if sg["clip"] < len(clips) else {}
        if "src" in sg:
            fx = c.get("fx") or []
            fx = [fx] if isinstance(fx, str) else fx
            return (f"clips[{sg['clip']}] {os.path.basename(sg['src'])} {sg['in']:.2f}-{sg['out']:.2f}"
                    + (" burst" if sg.get("burst") else "") + "".join(" fx " + x for x in fx))
        return f"clips[{sg['clip']}] {sg['kind']}" + (" sign-off (its pop is a change)" if c.get("signoff") else "")
    planned, missing = [], []
    for a_, b_ in zip(segs, segs[1:]):
        i = int(round(b_["start"] * fps)) - 1               # d[i]: change into the frame at b_["start"]
        planned.append(i)
        if a_["kind"] != "clip" and b_["kind"] != "clip" and a_["kind"] == b_["kind"]:
            continue                                        # black into black
        near = [k for k in range(i - 2, i + 3) if 0 <= k < len(d)]
        if any(k in hits for k in near):
            continue
        c = clips[b_["clip"]] if b_["clip"] < len(clips) else {}
        med = float(np.median(d[max(0, i - 12):i + 13]))
        peak = max((float(d[k]) for k in near), default=0.0)
        why = ("a " + (c["trans"] if isinstance(c["trans"], str) else "pack transition") + ": a transition is not a hard cut" if c.get("trans") else
               "a small change is there: two similar frames, look at them" if peak > 1.5 * med and peak > 1 else
               "NO change in the picture there: look at the frames either side")
        missing.append(f"  {b_['start']:8.3f}  {what(a_)} -> {what(b_)}: {why}")
    extra, last, meant = [], -99, 0
    for k in sorted(hits):
        if any(abs(k - i) <= 2 for i in planned) or k - last <= int(0.13 * fps):
            last = k if k - last <= int(0.13 * fps) else last
            continue
        last = k
        t = (k + 1) / fps
        sg = next((x for x in segs if x["start"] <= t < x["start"] + x["dur"]), segs[-1])
        c = clips[sg["clip"]] if sg["clip"] < len(clips) else {}
        fx = c.get("fx") or []
        punch = any(abs(t - j) <= 2.5 / fps for j in sg.get("jumps", []))      # a photo's punch: a jump the edit asked for
        if punch or sg.get("burst") or c.get("signoff") or (("flash" in fx or "strobe" in fx) and ("strobe" in fx or t - sg["start"] < 0.2)):
            meant += 1                                      # a burst, a white pop or a strobe the edit list asked for
            continue
        extra.append(f"  {t:8.3f}  inside {what(sg)}, {t - sg['start']:.2f} s in, change {d[k]:.0f} of 255")
    print(f"{film}: {len(planned)} planned cuts, {len(planned) - len(missing)} seen in the picture within 2 frames "
          "(or black into black)")
    print(f"planned cuts not seen: {len(missing)}" + ("" if missing else " (none)"))
    print("\n".join(missing) if missing else "", end="\n" if missing else "")
    print(f"picture changes away from any planned cut: {len(extra)}"
          + (f", plus {meant} inside a burst, a flash, a photo punch or the sign-off the edit list asks for" if meant else "") + (" (a fast pan, a strobe or flash in the shot, "
          "a sign-off pop, or repeated frames from a mixed frame rate; a problem only where you did not expect one)"
          if extra else " (none)"))
    print("\n".join(extra) if extra else "", end="\n" if extra else "")
    return 0


def plan_sheet(film, edl_path, out, cols=6, tile=480):
    """One frame per planned shot, labelled with start time and source, tiled into out."""
    import tempfile, shutil
    here = os.path.dirname(os.path.abspath(__file__))
    r = subprocess.run([sys.executable, os.path.join(here, "render.py"), edl_path, "--plan"], capture_output=True, text=True)
    try:
        plan = json.loads(r.stdout)
        clips = json.load(open(edl_path))["clips"]
    except (ValueError, KeyError, OSError):
        sys.exit("cuts.py: render.py --plan failed for " + edl_path + ":\n" + (r.stderr or r.stdout)[-600:])
    num, den = (plan["fps"].split("/") + ["1"])[:2]
    fps = float(num) / float(den)
    segs = plan["segments"]
    font = os.path.join(os.path.dirname(here), "fonts", "BebasNeue-Regular.ttf")
    tmp = tempfile.mkdtemp(prefix="joe-sheet-")
    times = []
    try:
        for i, sg in enumerate(segs):
            c = clips[sg["clip"]] if sg["clip"] < len(clips) else {}
            t = sg["start"] + sg["dur"] * 0.5
            jumps = [j for j in sg.get("jumps", []) if sg["start"] <= j < sg["start"] + sg["dur"]]
            if jumps:                                       # a photo punch: the framing after the last jump
                t = (max(jumps) + sg["start"] + sg["dur"]) / 2
            if c.get("signoff"):                            # the card fades up and out: read it where it stands
                t = sg["start"] + sg["dur"] * 0.6
            t = min(max(t, sg["start"]), sg["start"] + sg["dur"] - 1 / fps)
            t = (int(t * fps + 1e-6) + 0.5) / fps           # the middle of a frame, so the seek cannot land next door
            times.append(round(t, 4))
            lab = "%05.2f %s" % (sg["start"], os.path.basename(sg["src"])[:16] if "src" in sg else
                                 ("end card" if c.get("signoff") else sg["kind"]))
            lab = "".join(ch if ch.isalnum() or ch in " .-_" else " " for ch in lab)
            vf = f"scale={int(tile) // 2 * 2}:-2"
            if os.path.isfile(font):
                vf += (f",drawtext=fontfile='{font}':text='{lab}':x=6:y=6:fontsize={max(int(tile * 22 / 480), 12)}:fontcolor=white:"
                       "box=1:boxcolor=black@0.6:boxborderw=4")
            q = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.4f}", "-i", film, "-frames:v", "1", "-vf", vf,
                                os.path.join(tmp, "%04d.png" % i)], capture_output=True, text=True)
            if q.returncode or not os.path.isfile(os.path.join(tmp, "%04d.png" % i)):
                sys.exit(f"cuts.py: no frame at {t:.2f} s of {film} (is this the film of this edit list?): {q.stderr[-300:]}")
        rows = -(-len(segs) // cols)
        q = subprocess.run(["ffmpeg", "-v", "error", "-y", "-start_number", "0", "-i", os.path.join(tmp, "%04d.png"),
                            "-vf", f"tile={cols}x{rows}", "-frames:v", "1", "-q:v", "3", out], capture_output=True, text=True)
        if q.returncode:
            sys.exit("cuts.py: could not write the sheet: " + q.stderr[-300:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"sheet: {out}  {len(segs)} frames, one per planned shot ({cols} a row, left to right; times: "
          + " ".join(f"{t:.2f}" for t in times) + ")")
    return times


def need_ffmpeg(tool):
    """Stop with one plain line when ffmpeg or ffprobe is not installed."""
    import shutil
    miss = [x for x in ("ffmpeg", "ffprobe") if not shutil.which(x)]
    if miss:
        sys.exit(f"{tool}: {' and '.join(miss)} not found on PATH. Install ffmpeg (apt-get install ffmpeg, or "
                 "brew install ffmpeg); every script in this skill needs it")

def main():
    a = sys.argv[1:]
    if not a or any(x in ("-h", "--help") for x in a):
        print(__doc__)
        return 0 if a else 2

    def opt(name, default, cast=float):
        if name in a:
            k = a.index(name)
            v = cast(a[k + 1])
            del a[k:k + 2]
            return v
        return default
    try:
        jpath, ab, rel, plan = opt("--json", None, str), opt("--abs", 4.0), opt("--rel", 4.0), opt("--plan", None, str)
        sheet, cols, tile = opt("--sheet", None, str), opt("--cols", 6, int), opt("--tile", 480, int)
    except (IndexError, ValueError):
        sys.exit(__doc__.split("\n\n")[0])
    if len(a) != 1 or a[0].startswith("--"):
        sys.exit(__doc__.split("\n\n")[0])
    if not os.path.isfile(a[0]):
        sys.exit(f"cuts.py: file not found: {a[0]}")
    need_ffmpeg("cuts.py")
    if sheet and not plan:
        sys.exit("cuts.py: --sheet needs --plan <edl.json> (the shots come from the edit list)")
    if plan:
        try:
            rc = against_plan(a[0], plan)
            if sheet:
                plan_sheet(a[0], plan, sheet, max(1, cols), min(max(tile, 120), 1920))
            return rc
        except ImportError:
            sys.exit("cuts.py: needs numpy (pip install numpy)")
        except (RuntimeError, OSError) as e:
            sys.exit(f"cuts.py: {e}")
    try:
        r = find_cuts(a[0], ab, rel)
    except ImportError:
        sys.exit("cuts.py: needs numpy (pip install numpy)")
    except (RuntimeError, OSError) as e:
        sys.exit(f"cuts.py: {e}")
    for kind, t0, t1, s, *k in r["events"]:
        print(f"  {kind:5s} {t0:8.3f}" + (f" - {t1:.3f}" if kind == "flash" else " " * 10) + f"   change {s:.0f} of 255"
              + (f"   {k[0]} frame changes (cuts inside it are not listed one by one)" if k else ""))
    shots = len(r["cuts"]) + 1
    print(f"{len(r['events']) - len(r['flashes'])} cut(s), {len(r['flashes'])} flash event(s), {shots} stretch(es) "
          f"of picture, average {r['dur'] / shots:.2f} s. Dissolves and fades are not found.")
    print("cut_times: " + " ".join(f"{t:g}" for t in r["cuts"]))
    r.pop("_d", None), r.pop("_hits", None)
    if jpath:
        r.pop("events")
        json.dump(r, open(jpath, "w"), indent=1)
    return 0


if __name__ == "__main__":
    try:                                                 # "<script> -h | head": the reader left; no traceback
        code = main()
        sys.stdout.flush()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        code = 0
    sys.exit(code)
