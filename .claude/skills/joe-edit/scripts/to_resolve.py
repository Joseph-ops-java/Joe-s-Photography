#!/usr/bin/env python3
"""to_resolve.py <edl.json> <out.edl> — write the cut as a CMX3600 EDL for DaVinci Resolve.
In Resolve: import the source clips to the Media Pool, then File > Import > Timeline > Pre-Conform EDL.
Carries cuts, order and speed notes on one video track. Sound effects (with their in/out of the file), the ambience
bed, the music's filter, mutes and tape stop, transitions, clip effects, insets and every pack item (by name) are
written as `* NAME at <timecode>` comments under the event they fall in; the file ends with, and the tool prints,
what is NOT carried (grade, levels, captions, reframing, the plates themselves): that is redone in Resolve.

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


NOT_CARRIED = (
    "the grade (black point, face exposure and local face lifts, halation, vignette, film-wide grain): only the look's LUT "
    "goes over, in the Lua script",
    "sound levels: the music's static gain to the target loudness, ducking under speech, the speech clean-up, effect "
    "levels set from the music, fades and pans. Sounds are placed at their times at file level",
    "the setup filter's sweep, the hole's ramps and a tape stop as processing: each is a marker saying what to build",
    "pack transitions, overlays, textures, grain and flash plates as pictures: each is a marker with the plate's name, "
    "its blend and its times. Lay the plate in from the pack by hand",
    "captions, title fonts and title animation: a title is a marker with its text, place and times",
    "reframing: \"focus\", \"fit\", photo moves, punches, insets, letterbox, stabilising and the shutter",
    "the sign-off card: a gap with a marker")


def base(x):
    return os.path.basename(str(x))


def sound_name(x):
    """An effect's name: its file, or the pack sound it asks for by name."""
    if x.get("src"):
        return base(x["src"])
    return "pack %s: %s" % (x.get("pack", "sfx"), x.get("name", "?"))


def pack_name(v):
    """A pack item written as {"name": ...}, {"pack", "name"} or "pack:<name>" -> its name, else None."""
    if isinstance(v, dict) and v.get("name"):
        return str(v["name"])
    if isinstance(v, str) and v.startswith("pack:"):
        return v[5:]
    return None


def layer_note(v):
    bits = ["%s %s" % (k, json.dumps(v[k])) for k in ("blend", "strength", "at", "dur", "in", "loop", "fade", "clip", "peak") if k in v] \
        if isinstance(v, dict) else []
    return (": " + ", ".join(bits)) if bits else ""


def extras(edl, plan):
    """What an EDL comment or a Resolve marker can carry besides the cuts: [(seconds, colour, NAME, note)] for sound
    effects (with their in/out of the file), the ambience bed, the music's devices, transitions, clip effects and
    insets, and every pack item by name. Times are film times from the plan."""
    marks = []
    total = float(plan.get("total") or 0)
    first = {}
    for sg in plan["segments"]:
        first.setdefault(sg["clip"], sg)
    for i, x in enumerate(edl.get("sfx") or []):
        if not isinstance(x, dict):
            continue
        t = x.get("at", x.get("hit"))
        if t is None:
            continue
        bits = [sound_name(x)]
        if "at" not in x and "hit" in x:
            bits.append("its PEAK lands here (\"hit\"): slide the sound so its loudest point sits on this frame")
        if "in" in x or "out" in x:
            bits.append("play the file from %s s%s" % (x.get("in", 0), " to %s s" % x["out"] if "out" in x else ""))
        bits += ["%s %s" % (k.replace("_", " "), x[k]) for k in ("gain", "fade_in", "fade_out", "pan") if k in x]
        if x.get("reverse"):
            bits.append("played backwards")
        marks.append((float(t), "Green", "SFX", "; ".join(bits)))
    ab = edl.get("ambience")
    if isinstance(ab, dict) and ab.get("src"):
        marks.append((float(ab.get("at", 0) or 0), "Green", "AMBIENCE", "%s from %s s of the file%s, under the whole film%s, high-passed at 120 Hz" % (
            base(ab["src"]), ab.get("in", 0), " to %s s" % ab["out"] if "out" in ab else "", ", gain %s" % ab["gain"] if "gain" in ab else "")))
    m = edl.get("music") if isinstance(edl.get("music"), dict) else {}
    f = m.get("filter")
    if isinstance(f, dict) and "until" in f:
        try:                                               # the level and the opening time the renderer uses: style.json, the beat
            sd_ = json.load(open(os.path.join(HERE, "..", "style.json")))["sound"]
        except (OSError, ValueError, KeyError):
            sd_ = {}
        fs_ = dict(sd_.get("setup_filter") or {})
        if f.get("speech"):
            fs_.update({"db": -3, **(sd_.get("setup_filter_speech") or {})})
        bt_ = edl.get("beat")
        try:
            beat_ = float(bt_.get("period", 0) if isinstance(bt_, dict) else bt_ or 0)
        except (TypeError, ValueError):
            beat_ = 0.0
        f_db = f.get("db", fs_.get("db", 0))
        f_open = f.get("open_s", round(beat_, 3) if 0.2 <= beat_ <= 1.0 else fs_.get("open_s", 0.4))
        marks.append((float(m.get("at", 0) or 0), "Blue", "MUSIC FILTER", "the music is held to %s at %s dB until %s s, then opens over %s s%s" % (
            "%s-%s Hz" % (f.get("from_hz", 250), f.get("to_hz", 4000 if f.get("speech") else 1500)) if f.get("type", "band") == "band"
            else "under %s Hz" % f.get("to_hz", 900) if f.get("type") == "lp" else "over %s Hz" % f.get("from_hz", 250),
            "%+g" % float(f_db), f["until"], f_open, " (speech-safe band: a spoken line is in the music)" if f.get("speech") else "")))
    elif m.get("filter_until") is not None:
        marks.append((float(m.get("at", 0) or 0), "Blue", "MUSIC FILTER", "the music is low-passed at %s Hz until %s s" % (m.get("filter_hz", 900), m["filter_until"])))
    for a, b in m.get("mute") or []:
        marks.append((float(a), "Blue", "MUSIC MUTE", "silence the music from %s to %s s (the hole before the drop)" % (a, b)))
    ts = m.get("tape_stop")
    if isinstance(ts, dict) and "at" in ts:
        marks.append((float(ts["at"]), "Blue", "TAPE STOP", "the music slows to a stop over %s s%s" % (
            ts.get("dur", 0.6), ", back in at %s s" % ts["resume"] if "resume" in ts else "")))
    for i, c in enumerate(edl.get("clips") or []):
        sg = first.get(i)
        if not isinstance(c, dict) or sg is None:
            continue
        t = float(sg["start"])
        tr = c.get("trans")
        if tr:
            pn = pack_name(tr)
            marks.append((t, "Pink", "TRANSITION", ("pack transition \"%s\" over this cut%s" % (pn, layer_note(tr)) if pn else
                                                    "%s into this clip over %s s%s" % (tr, c.get("trans_dur", 0.2), "" if "trans_dur" in c else " (the default)"))))
        fx = c.get("fx")
        fx = [fx] if isinstance(fx, str) else list(fx or [])
        if fx:
            marks.append((t, "Purple", "FX", "+".join(str(v) for v in fx) + " on this clip"))
        if isinstance(c.get("inset"), dict):
            io = c["inset"]
            marks.append((t, "Purple", "INSET", "a small picture of %s on this clip%s" % (
                "the clip itself" if io.get("src", "self") == "self" else "%s from %s s" % (base(io["src"]), io.get("in", 0)),
                ", scale %s" % io["scale"] if "scale" in io else "")))
        for key in ("overlay", "texture"):
            pn = pack_name(c.get(key))
            if pn:
                marks.append((t, "Pink", "PACK " + key.upper(), "\"%s\" over this clip%s" % (pn, layer_note(c[key]))))
    for j, v in enumerate(edl.get("overlays") or []):
        pn = pack_name(v)
        if pn:
            t = float(v.get("at", 0) or 0)
            if "clip" in v and "at" not in v and first.get(v["clip"]):
                t = float(first[v["clip"]]["start"])
            marks.append((t, "Pink", "PACK OVERLAY", "\"%s\"%s" % (pn, layer_note(v))))
    for key in ("texture", "grain", "flash"):
        pn = pack_name(edl.get(key))
        if pn:
            marks.append((0.0, "Pink", "PACK " + key.upper(), "\"%s\" %s%s" % (
                pn, "on the film's flash frames" if key == "flash" else "over the whole film", layer_note(edl[key]))))
    return sorted((min(max(t, 0.0), total) if total else max(t, 0.0), col, nm, note) for t, col, nm, note in marks)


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
    ext = extras(edl, plan)
    segs = plan["segments"]
    for si, s in enumerate(segs):
        if n:                                                     # what belongs to the event just written: as comments
            for t_, _, nm_, note_ in [e_ for e_ in ext if segs[si - 1]["start"] <= e_[0] < s["start"]]:
                out.append("* %s at %s (%.2f s): %s" % (nm_, tc(rec0 + round(t_ * fps), fps), t_, note_))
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
    for t_, _, nm_, note_ in [e_ for e_ in ext if segs and e_[0] >= segs[-1]["start"]]:
        out.append("* %s at %s (%.2f s): %s" % (nm_, tc(rec0 + round(t_ * fps), fps), t_, note_))
    out += ["* NOT CARRIED by this EDL (redo in Resolve, or use the rendered film):"] + ["*   " + x for x in NOT_CARRIED]
    try:
        open(sys.argv[2], "w").write("\n".join(out) + "\n")
    except OSError as ex:
        die(f"to_resolve.py: cannot write {sys.argv[2]}: {ex}")
    print("%s: %d events at %s fps, %.3f s (ends %s)" % (sys.argv[2], n, plan["fps"], plan["total"],
                                                         tc(rec0 + plan["frames"], fps)))
    kinds = {}
    for e_ in ext:
        kinds[e_[2]] = kinds.get(e_[2], 0) + 1
    print("carried as comments under their events: " + (", ".join("%d %s" % (v, k) for k, v in sorted(kinds.items())) or "nothing besides the cuts"))
    print("NOT carried (an EDL holds cuts and comments only; nothing here was imported into Resolve):")
    for x in NOT_CARRIED:
        print("  - " + x)


if __name__ == "__main__":
    try:                                                 # "<script> -h | head": the reader left; no traceback
        code = main()
        sys.stdout.flush()
    except BrokenPipeError:
        import os as _os
        _os.dup2(_os.open(_os.devnull, _os.O_WRONLY), sys.stdout.fileno())
        code = 0
    sys.exit(code)
