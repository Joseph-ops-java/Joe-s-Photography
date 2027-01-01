#!/usr/bin/env python3
"""to_resolve.py <edl.json> <out.edl> — write the cut as a CMX3600 EDL for DaVinci Resolve.
In Resolve: import the source clips to the Media Pool, then File > Import > Timeline > Pre-Conform EDL.
Carries cuts, order and speed notes on one video track; grade, titles, SFX and reframing are redone in Resolve.

The timeline comes from `render.py --plan`, so it is the film's own: its frame rate (native rate when the edit
names none), whole-frame clip lengths, bursts as one event per shot, ramp and freeze clips at their length on
screen. What an EDL cannot say is written as a comment under the event: RAMP, FREEZE, REVERSE, and a SPLIT or
GRID (a black event with the cells' sources listed, to be rebuilt by hand). Every source must be readable here:
its frame rate and start timecode are needed for the source timecodes.

A speed line is written as M2 with the rate as five characters (`025.0`, `-50.0`). A freeze is its own numbered
event after the moving part. The file is NON-DROP FRAME: a source whose own timecode is drop-frame (written with
`;`) stops the export, because its timecodes would drift from the ones written here; build the timeline with
to_resolve_lua.py instead, which counts frames. Not imported into Resolve by the skill: untested there."""
import json, os, subprocess, sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))


def die(msg):
    sys.stderr.write(msg.rstrip() + "\n")
    sys.exit(1)


def load(edl_path, tool):
    """(edl, plan, fps) of an edit list, planned by render.py. Exits with one line when it does not validate."""
    try:
        edl = json.load(open(edl_path))
    except (OSError, ValueError) as ex:
        die(f"{tool}: cannot read {edl_path}: {ex}")
    r = subprocess.run([sys.executable, os.path.join(HERE, "render.py"), edl_path, "--plan"], capture_output=True, text=True)
    if r.returncode:
        die(f"{tool}: the edit list does not validate: " + (r.stderr or r.stdout).strip()[-600:])
    plan = json.loads(r.stdout)
    return edl, plan, float(Fraction(str(plan["fps"])))


_info = {}


def src_info(path, tool="to_resolve.py"):
    """(frame rate, start timecode) of a source; exits when it cannot be probed (a guess would write wrong timecodes)."""
    if path in _info:
        return _info[path]
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=r_frame_rate:stream_tags=timecode:format_tags=timecode", "-of", "json", path],
                       capture_output=True, text=True)
    try:
        j = json.loads(r.stdout or "{}")
        st = j["streams"][0]
        n, _, d = str(st["r_frame_rate"]).partition("/")
        fps = float(n) / float(d or 1)
        if fps <= 0:
            raise ValueError
    except (ValueError, KeyError, IndexError, ZeroDivisionError):
        die(f"{tool}: cannot read the frame rate of {path} (file missing or not a video): run this where the "
            "sources are")
    tcs = (st.get("tags") or {}).get("timecode") or (j.get("format", {}).get("tags") or {}).get("timecode") or "00:00:00:00"
    if ";" in tcs and tool == "to_resolve.py":
        die(f"{tool}: {os.path.basename(path)} carries drop-frame timecode ({tcs}); this EDL is non-drop-frame and its source "
            "times would drift. Use to_resolve_lua.py (it counts frames, not timecode)")
    _info[path] = (fps, tcs)
    return _info[path]


def frames(tc_, fps):
    try:
        h, m, s, f = [int(x) for x in tc_.replace(";", ":").split(":")]
    except ValueError:
        return 0
    return int(round(((h * 60 + m) * 60 + s) * round(fps))) + f


def tc(fr, fps):
    f = int(round(fps)); fr = int(round(fr))
    return "%02d:%02d:%02d:%02d" % (fr // (f * 3600), fr // (f * 60) % 60, fr // f % 60, fr % f)


def seg_clip(edl, s):
    """The EDL entry a plan segment came from (the burst entry itself for a burst shot)."""
    c = edl["clips"][s["clip"]]
    return c if isinstance(c, dict) else {}


def retime_notes(c, s):
    """Comments for what the event's timecodes cannot carry."""
    out = []
    if s.get("burst"):
        return out
    if c.get("ramp"):
        out.append("RAMP %s%s: %.3f s of source over %.3f s on screen, retime by hand" % (
            json.dumps(c["ramp"]), " eased" if c.get("ease") else "", s["out"] - s["in"], s["dur"]))
    fz = c.get("freeze")
    if fz:
        d = fz.get("dur", 0) if isinstance(fz, dict) else fz
        out.append("FREEZE: hold the last frame for %.3f s (inside this event's length)" % float(d))
    if c.get("reverse"):
        out.append("REVERSE: play this event backwards")
    return out


def main():
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print(__doc__)
        return
    if len(sys.argv) != 3:
        die("usage: to_resolve.py <edl.json> <out.edl>   (-h for help)")
    edl, plan, fps = load(sys.argv[1], "to_resolve.py")
    title = os.path.splitext(os.path.basename(str(plan.get("out") or edl.get("out") or "film")))[0]
    out = ["TITLE: " + title, "FCM: NON-DROP FRAME", ""]
    rec0, n = 3600 * round(fps), 0
    for s in plan["segments"]:
        n += 1
        r0, r1 = rec0 + round(s["start"] * fps), rec0 + round(s["start"] * fps) + s["frames"]
        c = seg_clip(edl, s)
        if s["kind"] != "clip" or "src" not in s:
            out.append("%03d  BL       V     C        %s %s %s %s" % (n, tc(0, fps), tc(s["frames"], fps), tc(r0, fps), tc(r1, fps)))
            if s["kind"] in ("split", "grid"):
                cells = [x for x in (c.get(s["kind"]) or []) if isinstance(x, dict)]
                out.append("* %s of %d cells, rebuild by hand: %s" % (s["kind"].upper(), len(cells), "; ".join(
                    "%s from %ss" % (os.path.basename(str(x.get("src", "?"))), x.get("in", 0)) for x in cells)))
            elif s["kind"] != "black":
                out.append("* " + s["kind"].upper())
            continue
        sfps, start = src_info(s["src"])
        base = frames(start, sfps)
        a, b = base + round(s["in"] * sfps), base + round(s["out"] * sfps)
        b = max(b, a + 1)
        fz = c.get("freeze") if not s.get("burst") else None
        fz = float(fz.get("dur", 0) if isinstance(fz, dict) else fz or 0)
        hold = min(round(fz * fps), s["frames"] - 1) if fz > 0 else 0
        r1 -= hold                                               # the moving part; the hold is its own event below
        out.append("%03d  AX       V     C        %s %s %s %s" % (n, tc(a, sfps), tc(b, sfps), tc(r0, fps), tc(r1, fps)))
        rate = (b - a) / ((s["frames"] - hold) / fps)            # source frames played per second of timeline
        if c.get("reverse") and not s.get("burst"):
            rate = -rate
        if abs(abs(rate) - sfps) > 0.02 * sfps or rate < 0:
            out.append("M2   AX       %05.1f                %s" % (rate, tc(a, sfps)))
        out.append("* FROM CLIP NAME: " + os.path.basename(s["src"]))
        for note in retime_notes(c, s):
            if not (hold and note.startswith("FREEZE")):
                out.append("* " + note)
        if hold:                                                  # CMX freeze frame: one source frame at speed 0
            last = a if c.get("reverse") else b - 1
            moving, n = n, n + 1                                  # an event number of its own
            out.append("%03d  AX       V     C        %s %s %s %s" % (n, tc(last, sfps), tc(last + 1, sfps), tc(r1, fps), tc(r1 + hold, fps)))
            out.append("M2   AX       000.0                %s" % tc(last, sfps))
            out.append("* FROM CLIP NAME: " + os.path.basename(s["src"]))
            out.append("* FREEZE FRAME for %.3f s (the end of event %03d)" % (hold / fps, moving))
    try:
        open(sys.argv[2], "w").write("\n".join(out) + "\n")
    except OSError as ex:
        die(f"to_resolve.py: cannot write {sys.argv[2]}: {ex}")
    print("%s: %d events at %s fps, %.3f s (ends %s)" % (sys.argv[2], n, plan["fps"], plan["total"],
                                                         tc(rec0 + plan["frames"], fps)))


if __name__ == "__main__":
    main()
