#!/usr/bin/env python3
"""review.py <edl.json> <film.mp4> <out.html> [--stage "Rough cut"] [--sections sections.json] [--rules rules.json] [--beats beats.json] [--prev old-edl.json] — one self-contained, view-only page laid out like a
video editor, for Joe to watch inside Claude Code: viewer, inspector (the reason for each cut, clip field "why") with a
cut list, transport, and a timeline with titles, video thumbnails, the music waveform and sound effects.

  --sections FILE  output of sections.py for the edit's music: adds a Song track under the ruler with the song's
                   sections and a marker on every drop (track times are moved to the timeline by music.at - music.start)
  --rules FILE     output of `rules_check.py <edl> --sections ... --json`: adds a Rules tab to the side panel (PASS /
                   WARN / FAIL per rule, each offending clip a button that jumps to it) and marks offending clips on
                   the timeline (red = FAIL, amber = WARN). Without --sections its own section list is drawn.
  --beats FILE     output of beats.py for the edit's music: beat ticks and bar-one marks on the ruler, a Click
                   button (off until pressed: a Web Audio tick on every beat while the film plays, higher on bar
                   one) and ONE question under the viewer, "are the clicks on the beat, is the DROP line on the
                   hit?". This is the hearing check nobody here can do. Each answer writes a line into the Notes
                   tab with the command it maps to: sections.py --drop T, beats.py --bpm-hint N or --shift-half
  --prev FILE      the edit list of the version Joe saw last: adds a Changes tab (clips added, removed, moved and
                   changed, each a button that jumps to it; music, sfx and title changes as lines)
All four are optional; the page is the same as before without them.

The Notes tab is a plain text box: "Note here" starts a line with the clip and timecode under the playhead
(`clips[14] 00:00:16:04 `), Joe types, then selects the text and pastes it to Claude. Copy (clipboard) and keeping
the text between visits (localStorage) are extras that some panels block; the box itself always works.
Touch: one tap on a clip selects it and, when the film is paused, moves the playhead to it; clips narrower than
16 px are picked within 8 px; under 720 px the transport buttons are 40 px or more.

Cut times come from `render.py <edl> --plan` (the renderer's own whole-frame timeline: bursts shot by shot, splits and
grids, ramps, freezes, clips trimmed for a burst "at"), so the markers sit on the frames the film was built with. If
the plan cannot be made (a source has moved), the times are worked out from the edit list and checked against the
picture, as described below, and a warning says so.

The timeline, cut list and first inspector are written as static HTML so the page still reads without JavaScript; the
script adds the playhead, scrubbing, zoom, selection and keyboard (Space, arrows, J/K/L). Cut points start from the EDL
and are then checked against the rendered film: each one is moved to the frame where the picture really changes when
that is within a couple of frames, so the markers match what the viewer shows."""
import array, atexit, base64, hashlib, html, json, math, os, re, shutil, subprocess, sys, tempfile

BUDGET = 10e6   # target page size in bytes; the proxy bitrate is chosen to fit
LOOKS = {"club": "#c9486c", "room": "#3d9d96", "street": "#c99a3e", "none": "#7b8494", "gap": "#3a3d44"}
ESC = html.escape

def ff(args, **kw):
    return subprocess.run(["ffmpeg", "-v", "error", "-y"] + args, check=True, **kw)

def b64(p):
    return base64.b64encode(open(p, "rb").read()).decode()

def probe_dur(path):
    pr = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                        capture_output=True, text=True)
    try:
        return float(pr.stdout.strip())
    except ValueError:
        return None

def look_col(k):
    return LOOKS.get(k) or "hsl(%d 50%% 58%%)" % (int(hashlib.md5(k.encode()).hexdigest()[:4], 16) % 360)

def scene_scores(path, nf, fps):
    """Per frame of the film: scene-change score (0..1) and whether the frame is plain black."""
    pr = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-an", "-vf",
                         "scale=160:-2,signalstats,select='gte(scene,0)',metadata=print:file=-", "-f", "null", "-"],
                        capture_output=True, text=True)
    sc, blk, cur = [0.0] * (nf + 2), [False] * (nf + 2), None
    for line in pr.stdout.splitlines():
        if line.startswith("frame:"):
            m = re.search(r"pts_time:([\d.]+)", line)
            cur = int(round(float(m.group(1)) * fps)) if m else None
        elif cur is not None and 0 <= cur <= nf:
            if "scene_score=" in line:
                sc[cur] = float(line.split("=")[1])
            elif "signalstats.YHIGH=" in line:
                blk[cur] = float(line.split("=")[1]) < 24
    return sc, blk

def cut_frames(clips, durs, nf, fps, film):
    """Start frame of every cut in the rendered film, and the per-frame black flags. render.py writes each part as
    whole frames, so a part whose in/out or speed is not frame-aligned lands up to a frame or two off its nominal
    time and the error accumulates; those boundaries are snapped to the real picture change nearby (exactly, where
    one side is a black gap; by the strongest scene change within 3 frames elsewhere). Frame-aligned parts are
    checked too: a part can still open on a frame of the shot before it, so the boundary moves to a clear picture
    change within 2 frames. Where several frames qualify (flashes), the shift most other cuts of this film needed
    decides. A boundary with no picture change near it stays where the EDL puts it."""
    def aligned(c, d):
        whole = lambda x: abs(x * fps - round(x * fps)) < 1e-3
        return whole(d) and ("src" not in c or (float(c.get("speed", 1)) == 1 and whole(c["in"]) and whole(c["out"])))
    need = [not aligned(c, d) for c, d in zip(clips, durs)]
    sc, blk = scene_scores(film, nf, fps)
    bounds, off, cum, check, moved = [0], 0.0, 0.0, [], 0
    for k in range(len(durs) - 1):
        cum += durs[k]
        pred = cum * fps + off
        b = b_edl = int(round(pred))
        r = 3 if need[k] else 2
        lo, hi = max(1, int(math.floor(pred - r))), min(nf - 1, int(math.ceil(pred + r)))
        b0, b1 = "black" in clips[k], "black" in clips[k + 1]
        edge = [f for f in range(lo, hi + 1) if blk[f] == b1 and blk[f - 1] == b0] if b0 != b1 else []
        near = sorted(sc[max(1, lo - 8):hi + 9]) or [0]
        floor = max(0.1, 5 * near[len(near) // 2])   # a cut stands well clear of the ordinary motion around it
        cand = [f for f in range(lo, hi + 1) if sc[f] >= floor]
        if edge:
            b = min(edge, key=lambda f: abs(f - pred))
        elif need[k] and cand:
            top = max(sc[f] for f in cand)
            b = min((f for f in cand if sc[f] >= top * 0.9), key=lambda f: abs(f - pred))
        elif cand and "src" in clips[k] and "src" in clips[k + 1]:
            check.append((k + 1, b, cand))
        if need[k] or edge:
            off = b - cum * fps
        moved += b != b_edl
        bounds.append(b)
    nominal = list(bounds)
    one = [c[0] - b for _, b, c in check if len(c) == 1]
    d = max(set(one), key=one.count) if one else 0
    usual = d if one.count(d) >= 3 and one.count(d) >= 0.6 * len(one) else None
    for i, b, cand in check:
        if len(cand) == 1:
            bounds[i] = cand[0]
        elif usual is not None and lo_hi(b + usual, cand):
            bounds[i] = b + usual
        elif b not in cand:
            top = max(sc[f] for f in cand)
            bounds[i] = min((f for f in cand if sc[f] >= top * 0.9), key=lambda f: abs(f - b))
    if nf > len(durs):
        for i in range(1, len(bounds)):
            bounds[i] = max(bounds[i - 1] + 1, min(bounds[i], nf - (len(bounds) - i)))
    return bounds, moved + sum(x != y for x, y in zip(bounds, nominal)), blk

def fr0(t, fps, nf):
    return max(0, min(nf - 1, int(round(t * fps))))

def lo_hi(f, cand):
    return min(cand) <= f <= max(cand)

def lanes(items, cap=3):
    """Give items whose drawn extents (x["a"]..x["b"], in frames) collide their own sub-row. Past `cap` rows an item
    is folded into the one it collides with in the last row, which then shows "+N" and lists it in the inspector."""
    ends, last = [], []
    for x in items:
        x["lane"], x["more"], x["ov"] = 0, [], False
    for x in sorted(items, key=lambda x: x["a"]):
        for i, e in enumerate(ends):
            if e <= x["a"]:
                break
        else:
            if len(ends) == cap:
                last[-1]["more"].append(x["txt"]); x["ov"] = True; x["lane"] = cap - 1
                continue
            i = len(ends); ends.append(0); last.append(None)
        ends[i] = x["b"]; last[i] = x; x["lane"] = i
    return max(1, len(ends))

def waveform(film, total):
    """Mirrored peak envelope as an SVG path (vector, so it stays sharp at any zoom)."""
    pr = subprocess.run(["ffmpeg", "-v", "error", "-i", film, "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                        capture_output=True)
    a = array.array("h"); a.frombytes(pr.stdout[:len(pr.stdout) // 2 * 2])
    if sys.byteorder == "big":
        a.byteswap()
    n = int(max(200, min(6000, total * 100)))
    if not len(a):
        return n, ""
    step = max(1, len(a) / n)
    pk = []
    for i in range(n):
        s = a[int(i * step):int((i + 1) * step) or 1]
        pk.append(max(max(s), -min(s)) if len(s) else 0)
    top = max(pk) or 1
    pk = [max(1, round(46 * (p / top) ** 0.75)) for p in pk]
    return n, "M0,50" + "".join("L%d,%d" % (i, 50 - p) for i, p in enumerate(pk)) + "L%d,50" % n + \
        "".join("L%d,%d" % (i, 50 + p) for i, p in reversed(list(enumerate(pk)))) + "Z"

SECT = {"intro": "#566072", "build": "#9a7a2c", "drop": "#c2453f", "groove": "#2f7d95", "breakdown": "#6a55a8", "outro": "#566072"}

def plan_segments(edl_path):
    """The renderer's own timeline (render.py --plan): [{clip, kind, start, dur, frames, src, in, out, burst}], or None."""
    r = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "render.py"), edl_path, "--plan"],
                       capture_output=True, text=True)
    try:
        p = json.loads(r.stdout)
        return p if p.get("segments") else None
    except ValueError:
        return None

def opt(args, name):
    if name not in args:
        return None
    i = args.index(name)
    if i + 1 >= len(args):
        sys.exit("review.py: %s needs a value" % name)
    v = args[i + 1]; del args[i:i + 2]
    return v

def load(path, what):
    try:
        return json.load(open(path))
    except (OSError, ValueError) as e:
        sys.exit("review.py: cannot read %s %s (%s)" % (what, path, e))

def need_ffmpeg(tool):
    """Stop with one plain line when ffmpeg or ffprobe is not installed."""
    import shutil
    miss = [x for x in ("ffmpeg", "ffprobe") if not shutil.which(x)]
    if miss:
        sys.exit(f"{tool}: {' and '.join(miss)} not found on PATH. Install ffmpeg (apt-get install ffmpeg, or "
                 "brew install ffmpeg); every script in this skill needs it")

def no_folders(v):
    """A value of an edit list with every file path cut to its file name (inside lists and objects too): what the
    Changes tab compares and shows."""
    if isinstance(v, dict):
        return {k: no_folders(x) for k, x in v.items()}
    if isinstance(v, list):
        return [no_folders(x) for x in v]
    if isinstance(v, float):                               # 2.1399999999999997 is 2.14: three decimals is a frame at any rate here
        return round(v, 3)
    if isinstance(v, str) and (re.match(r"(/|~|\.{1,2}[/\\]|[A-Za-z]:[/\\])", v) or re.search(r"[/\\][^/\\]+\.[A-Za-z0-9]{2,5}$", v)):
        return re.split(r"[/\\]", v.rstrip("/\\"))[-1] or v
    return v


def diff_lines(key, a, b, out):
    """Append to `out` one line for every field that differs between two values of an edit list: objects field by
    field, lists of the same length entry by entry (a burst: "burst[2].in 3.2 to 3.4"), paths as file names. A
    long value is shown around the place where the two differ, so both halves of a line never read the same."""
    a, b = no_folders(a), no_folders(b)
    if a == b or key.split(".")[-1].endswith("_dir"):           # a folder setting ("sfx_dir") is where, not what
        return
    if isinstance(a, dict) and isinstance(b, dict):
        for x in sorted(set(a) | set(b)):
            diff_lines("%s.%s" % (key, x), a.get(x), b.get(x), out)
        return
    if isinstance(a, list) and isinstance(b, list) and any(isinstance(x, (dict, list)) for x in a + b):
        if len(a) != len(b):
            out.append("%s: %d entries, was %d" % (key, len(b), len(a)))
            return
        for i, (x, y) in enumerate(zip(a, b)):
            if isinstance(x, dict) and isinstance(y, dict) and "src" in x and x.get("src") != y.get("src"):
                out.append("%s[%d]: %s (was %s)" % (key, i, y.get("src"), x.get("src")))
            else:
                diff_lines("%s[%d]" % (key, i), x, y, out)
        return
    ja, jb = json.dumps(a, ensure_ascii=False), json.dumps(b, ensure_ascii=False)
    if max(len(ja), len(jb)) > 40:
        k = next((i for i in range(min(len(ja), len(jb))) if ja[i] != jb[i]), min(len(ja), len(jb)))
        k0 = max(k - 10, 0)
        cut = lambda t: ("…" if k0 else "") + t[k0:k0 + 38] + ("…" if len(t) > k0 + 38 else "")
        ja, jb = cut(ja), cut(jb)
    out.append("%s %s to %s" % (key, "nothing" if a is None else ja, "nothing" if b is None else jb))


def main():
    args = sys.argv[1:]
    if any(a in ("-h", "--help") for a in args):
        print(__doc__); return
    need_ffmpeg("review.py")
    stage = opt(args, "--stage") or "Edit"
    sec_path, rules_path = opt(args, "--sections"), opt(args, "--rules")
    beats_path, prev_path = opt(args, "--beats"), opt(args, "--prev")
    if len(args) != 3 or any(a.startswith("--") for a in args):
        sys.exit(__doc__.split(" — ")[0])
    edl = load(args[0], "the edit list"); film, out = args[1], args[2]
    if not os.path.isfile(film):
        sys.exit("review.py: film not found: " + film)
    song = load(sec_path, "--sections") if sec_path else None
    rules = load(rules_path, "--rules") if rules_path else None
    beats_j = load(beats_path, "--beats") if beats_path else None
    prev_edl = load(prev_path, "--prev") if prev_path else None
    if prev_edl is not None and not isinstance(prev_edl.get("clips"), list):
        sys.exit("review.py: --prev must be an edit list (the version shown last)")
    if rules is not None and not isinstance(rules.get("checks"), list):
        sys.exit("review.py: --rules must be the output of rules_check.py --json")
    tmp = tempfile.mkdtemp(prefix="joe-review-")
    atexit.register(shutil.rmtree, tmp, ignore_errors=True)    # also on an error exit: nothing is left behind
    import signal                                              # ... and when told to stop: a signal skips atexit otherwise
    for sig in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, sig):
            signal.signal(getattr(signal, sig), lambda num, frame: sys.exit(128 + num))
    st = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                    "stream=r_frame_rate,width,height,nb_frames:format=duration", "-of", "json", film],
                                   capture_output=True, text=True).stdout)
    s0 = st["streams"][0]; fn, fd = (int(x) for x in s0["r_frame_rate"].split("/")); fps = fn / fd
    dur = float(st["format"]["duration"])
    try:
        nf = int(s0["nb_frames"])
    except (KeyError, ValueError):
        nf = int(round(dur * fps))
    base = round(fps); total = nf / fps
    def tc(f):
        s = f // base
        return "%02d:%02d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60, f % base)

    # proxy: short side 540 (360 for long films), bitrate capped so the whole page stays near BUDGET
    kbps = BUDGET * 0.72 * 8 / max(dur, 1) / 1000
    ak = 96 if kbps > 900 else 64
    vk = int(max(90, min(1400, kbps - ak)))
    short = min(540 if vk >= 420 else 360, int(s0["width"]) // 2 * 2, int(s0["height"]) // 2 * 2)
    half = vk < 200 and fps > 20
    vf = "scale='if(gt(iw,ih),-2,{0})':'if(gt(iw,ih),{0},-2)'".format(short)
    if half:
        vf += ",fps=%d/%d" % (fn, fd * 2)
    proxy = os.path.join(tmp, "p.mp4")
    ff(["-i", film, "-vf", vf, "-c:v", "libx264", "-preset", "fast", "-crf", "27", "-maxrate", "%dk" % vk,
        "-bufsize", "%dk" % (vk * 2), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "%dk" % ak, "-movflags", "+faststart", proxy])

    # One entry per segment of the film. From the renderer's plan when it can be made; else from the edit list.
    look0 = edl.get("look", "club")
    plan = plan_segments(args[0])
    moved, clips = 0, []
    if plan:
        subn = {}
        for sg in plan["segments"]:
            e = edl["clips"][sg["clip"]]
            c = {"_i": sg["clip"], "why": e.get("why", "")}
            if sg["kind"] == "clip":
                if sg.get("burst"):
                    j = subn.get(sg["clip"], 0); subn[sg["clip"]] = j + 1
                    b = e["burst"][j] if j < len(e["burst"]) else {}
                    c.update(b, look=b.get("look") or e.get("look") or look0, _dev="burst %d/%d" % (j + 1, len(e["burst"])))
                    c["why"] = e.get("why", "")
                else:
                    c.update(e)
                    c["_dev"] = ", ".join(x for x in ("speed ramp" if e.get("ramp") else "", "freeze" if e.get("freeze") else "",
                                                     "reverse" if e.get("reverse") else "", (e.get("trans") if isinstance(e.get("trans"), str) else "pack transition") if e.get("trans") else "") if x)
                c.update(src=sg["src"], **{"in": sg["in"], "out": sg["out"]})
            else:
                c["_gap"] = {"black": "black", "bars": "colour bars"}.get(sg["kind"], sg["kind"])
                if sg["kind"] == "black":
                    c["black"] = sg["dur"]
                if e.get("signoff"):
                    c["_gap"] = "end card"; c["why"] = c["why"] or "Sign-off: %s" % e["signoff"]
                if sg["kind"] in ("split", "grid"):
                    c["_cells"] = ", ".join(os.path.basename(x.get("src", "")) for x in e.get(sg["kind"], []))
            c["_f"] = int(round(sg["start"] * fps)); clips.append(c)
        starts = [min(c["_f"], max(nf - 1, 0)) for c in clips]
        pn = int(plan.get("frames") or 0)
        if abs(pn - nf) > 2:
            print("warning: the film has %d frames, the edit list plans %d: is this the film rendered from this edit list? "
                  "Markers follow the edit list" % (nf, pn), file=sys.stderr)
        blk = [False] * (nf + 2)
        for i, c in enumerate(clips):
            if c.get("_gap") in ("black", "end card"):
                for f in range(starts[i], min(nf, starts[i + 1] if i + 1 < len(clips) else nf)):
                    blk[f] = True
    else:
        print("warning: render.py --plan failed for this edit list (a source missing?): cut times are worked out from "
              "the edit list and may be a frame or two off", file=sys.stderr)
        for i, e in enumerate(edl["clips"]):
            if "burst" in e:
                for j, b in enumerate(e["burst"]):
                    n = int(e.get("frames", 3))
                    clips.append(dict(b, out=b["in"] + n / fps * float(b.get("speed", 1)), look=b.get("look") or e.get("look") or look0,
                                      why=e.get("why", ""), _i=i, _dev="burst %d/%d" % (j + 1, len(e["burst"]))))
            elif "split" in e or "grid" in e:
                clips.append({"black": float(e.get("dur", 0)), "_gap": "split" if "split" in e else "grid", "why": e.get("why", ""), "_i": i})
            else:
                clips.append(dict(e, _i=i))
        durs = [(c["out"] - c["in"]) / float(c.get("speed", 1)) if "src" in c else float(c.get("black", c.get("bars", 0))) for c in clips]
        starts, moved, blk = cut_frames(clips, durs, nf, fps, film)
    # one thumbnail per cut (its middle frame), all in a single pass over the proxy
    k = 0.5 if half else 1
    want = [int(min(max(0, nf * k - 2), (starts[i] + ((starts[i + 1] if i + 1 < len(clips) else nf) - starts[i]) / 2) * k)) for i in range(len(clips))]
    uniq = sorted(set(want))
    css = []
    try:
        ff(["-i", proxy, "-an", "-vf", "select='%s',scale=-2:96" % "+".join("eq(n,%d)" % f for f in uniq), "-vsync", "0", "-q:v", "7",
            os.path.join(tmp, "t%04d.jpg")])
        for i, f in enumerate(want):
            th = os.path.join(tmp, "t%04d.jpg" % (uniq.index(f) + 1))
            if os.path.exists(th):
                css.append(".c%d{background-image:url(data:image/jpeg;base64,%s)}" % (i, b64(th)))
    except subprocess.CalledProcessError:
        pass
    # Poster: the true first frame, so picture and timecode agree. Only when the film opens on black does the viewer
    # show the middle of the first real shot instead, and then it says so until the film is played or moved.
    poster, pf, pw = "", "", 0
    if blk[0]:
        pi = next((i for i, c in enumerate(clips) if "src" in c and not blk[min(nf - 1, int(want[i] / k))]), None)
        if pi is not None:
            pw = want[pi]; pf = "Preview frame from cut %d · the film opens on black" % (pi + 1)
    try:
        pj = os.path.join(tmp, "poster.jpg")
        ff(["-i", proxy, "-an", "-vf", "select='eq(n,%d)'" % pw, "-frames:v", "1", "-q:v", "6", pj])
        poster = ' poster="data:image/jpeg;base64,%s"' % b64(pj)
    except (subprocess.CalledProcessError, OSError):
        pf = ""
    names = {os.path.basename(c["src"]) for c in clips if "src" in c}
    cuts = []
    for i, c in enumerate(clips):
        f = starts[i]; n = (starts[i + 1] if i + 1 < len(clips) else nf) - f
        if "src" in c:
            kind = c.get("look") or look0; label = os.path.basename(c["src"]); gap = ""
            src = "%.2f–%.2fs" % (c["in"], c["out"])
        else:
            kind = "gap"; gap = c.get("_gap") or ("black" if "black" in c else "colour bars"); label = gap; src = c.get("_cells", "")
        fx = c.get("fx") or ""
        cuts.append({"n": i + 1, "f": f, "nf": max(n, 1), "kind": kind, "gap": gap, "col": look_col(kind), "label": label,
                     "src": src, "multi": len(names) > 1, "fx": ", ".join(fx) if isinstance(fx, list) else fx,
                     "speed": float(c.get("speed", 1)) if not isinstance(c.get("speed", 1), bool) else 1.0,
                     "dev": c.get("_dev", ""), "clip": c.get("_i", i), "why": c.get("why", ""), "rules": [], "bad": ""})

    # rules_check.py --json: what failed, and which cuts it names
    rtab = rpane = rchip = ""
    if rules is not None:
        by = {}
        for c in cuts:
            by.setdefault(c["clip"], []).append(c)
        order = {"FAIL": 0, "WARN": 1, "PASS": 2}
        checks = sorted((k for k in rules["checks"] if isinstance(k, dict)), key=lambda k: (order.get(k.get("status"), 3), str(k.get("id"))))
        cnt = {s_: sum(k.get("status") == s_ for k in checks) for s_ in order}
        res = "FAIL" if cnt["FAIL"] else "WARN" if cnt["WARN"] else "PASS"
        body, passed = [], []
        for k in checks:
            stt, name = k.get("status", "?"), "%s %s" % (k.get("id", ""), k.get("title", ""))
            if stt == "PASS":
                passed.append("<li>%s</li>" % ESC(name)); continue
            offs = []
            for o in k.get("offenders") or []:
                hit = by.get(o.get("clip"), [])
                near = [c for c in hit if abs(c["f"] / fps - float(o.get("t", c["f"] / fps))) < 0.5 / fps + 1e-6] or hit
                for c in (near if len(near) == 1 else hit):
                    c["rules"].append({"s": stt, "id": str(k.get("id", "")), "t": str(k.get("title", "")), "n": str(o.get("note", ""))})
                    if stt == "FAIL" or not c["bad"]:
                        c["bad"] = stt
                tf = near[0]["f"] if near else fr0(float(o.get("t", 0)), fps, nf)
                offs.append('<button class="ro" data-f="%d"><b>clips[%s]</b> %s%s</button>' % (
                    tf, ESC(str(o.get("clip", "?"))), tc(tf), ESC(" · " + str(o["note"]) if o.get("note") else "")))
            body.append('<div class="rc s%s"><div class="rt"><span class="rs">%s</span><b>%s</b></div><p>%s</p>%s</div>' % (
                stt, ESC(stt), ESC(name), ESC(str(k.get("detail", ""))), "".join(offs)))
        nc = "".join("<li>%s</li>" % ESC(str(x)) for x in rules.get("not_checked") or [])
        rpane = ('<div class="pane" id="pnr" role="tabpanel"><div class="rsum s%s"><span class="rs">%s</span> %d fail · %d warn · %d pass</div>%s'
                 '%s%s</div>') % (res, res, cnt["FAIL"], cnt["WARN"], cnt["PASS"],
                                  "".join(body) or '<p class="rok">Every check passed.</p>',
                                  "<details><summary>Passed (%d)</summary><ul>%s</ul></details>" % (len(passed), "".join(passed)) if passed else "",
                                  "<details><summary>Not checked by the script</summary><ul>%s</ul></details>" % nc if nc else "")
        rtab = '<button id="tbr" role="tab" aria-selected="false" aria-controls="pnr" class="s%s">Rules · %s</button>' % (
            res, "%d fail" % cnt["FAIL"] if cnt["FAIL"] else "%d warn" % cnt["WARN"] if cnt["WARN"] else "pass")
        rchip = '<span class="stage rr s%s" title="rules_check.py: %d fail, %d warn, %d pass">Rules %s</span>' % (res, cnt["FAIL"], cnt["WARN"], cnt["PASS"], res)

    # song sections and drops on the timeline
    sections, drops = [], []
    mm_ = edl.get("music") or {}
    src_sec = song if song is not None else ({"sections": rules.get("sections_on_timeline") or [], "drops": rules.get("drops") or []}
                                             if rules is not None else None)
    if src_sec:
        try:
            off = (float(mm_.get("at", 0)) - float(mm_.get("start", 0))) if song is not None else 0.0
            for x in src_sec.get("sections") or []:
                a, b = float(x["start"]) + off, float(x["end"]) + off
                if b <= 0 or a >= total or b <= a:
                    continue
                fa, fb = fr0(max(a, 0), fps, nf), min(nf, int(round(min(b, total) * fps)))
                if fb > fa:
                    band = x.get("shot_s")
                    sections.append({"f": fa, "nf": fb - fa, "label": str(x.get("label", "section")), "energy": x.get("energy"),
                                     "band": "%g–%g s a shot" % (band[0], band[1]) if isinstance(band, list) and len(band) == 2 else "",
                                     "txt": str(x.get("label", "section"))})
            # a sliver (under half a second, such as the last frames of the track) is no section to read: it joins
            # the section before it, so the ruler has no 2 px block with a label hanging out of it
            k_ = 1
            while k_ < len(sections):
                if sections[k_]["nf"] < 0.5 * fps and sections[k_]["f"] == sections[k_ - 1]["f"] + sections[k_ - 1]["nf"]:
                    sections[k_ - 1]["nf"] += sections.pop(k_)["nf"]
                else:
                    k_ += 1
            drops = sorted({fr0(float(d) + off, fps, nf) for d in src_sec.get("drops") or [] if 0 <= float(d) + off < total})
        except (KeyError, TypeError, ValueError):
            sys.exit("review.py: --sections must be the output of sections.py (sections with start, end, label; drops)")

    # beats.py: beat and bar-one times on the timeline, for the ruler marks and the Click
    beats, bars, bq, clk = [], [], "", ""
    if beats_j is not None:
        try:
            off_b = float(mm_.get("at", 0) or 0) - float(mm_.get("start", 0) or 0)
            beats = [round(float(t) + off_b, 4) for t in beats_j.get("beats") or [] if 0 <= float(t) + off_b < total]
            down = [round(float(t) + off_b, 4) for t in beats_j.get("downbeats") or [] if 0 <= float(t) + off_b < total]
        except (TypeError, ValueError):
            sys.exit("review.py: --beats must be the output of beats.py (beats, downbeats)")
        bars = [k for k, t in enumerate(beats) if any(abs(t - d) < 0.03 for d in down)]
        bpm_b = beats_j.get("bpm")
        bq = ('<div class="bq" id="bq"><span><b>Hearing check.</b> Press <u>Click</u> and play across the drop: are the clicks on the beat, and is the '
              'DROP line on the hit?</span><button data-a="ok">Yes, both</button><button data-a="half" title="The clicks fall between the beats">Between the beats</button>'
              '<button data-a="tempo" title="The clicks run at the wrong speed">Wrong speed</button><button data-a="drop" title="Park the playhead on the hit first">Drop is at the playhead</button></div>')
        clk = ('<button class="ib" id="clk" title="Click on every beat while playing (C): %s bpm from beats.py. Off until you press it" '
               'aria-label="Beat click" aria-pressed="false"><svg viewBox="0 0 16 16"><path d="M6 1h4l3 13H3zm1.2 2L5.4 12h5.2L8.8 3zM7.5 4h1v6h-1z"/></svg></button>'
               % ESC(str(bpm_b)))
    # --prev: what changed since the version shown last
    ctab = cpane = ""
    if prev_edl is not None:
        import difflib
        # file names only: a folder is not a change (the same job moved, or rendered into another folder), and a
        # scratch path has no place on a page Joe reads
        sig = lambda c: json.dumps(no_folders({k: v for k, v in c.items() if k not in ("why", "note", "notes")}), sort_keys=True) if isinstance(c, dict) else "?"
        ident = lambda c: (os.path.basename(str(c.get("src", ""))) + (" %s-%s" % (c.get("in"), c.get("out")) if "out" in c and "src" in c else "")) if "src" in c \
            else "burst x%d" % len(c["burst"]) if "burst" in c else "end card" if c.get("signoff") else next((k for k in ("black", "bars", "split", "grid") if k in c), "entry")
        old, new = prev_edl["clips"], edl["clips"]
        first_f = {}
        for c in cuts:
            first_f.setdefault(c["clip"], c["f"])
        btn = lambda i, text: '<button class="ro" data-f="%d"><b>clips[%d]</b> %s</button>' % (first_f.get(i, 0), i, ESC(text))
        out_, n_chg = [], 0
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [sig(c) for c in old], [sig(c) for c in new], autojunk=False).get_opcodes():
            if tag == "equal":
                for i, j in zip(range(i1, i2), range(j1, j2)):
                    if isinstance(old[i], dict) and isinstance(new[j], dict) and old[i].get("why") != new[j].get("why"):
                        wl = []
                        diff_lines("why", old[i].get("why"), new[j].get("why"), wl)      # the text round the difference
                        out_.append(btn(j, "why rewritten: " + (wl[0][4:] if wl else "")))
                        n_chg += 1
                continue
            pairs = min(i2 - i1, j2 - j1) if tag == "replace" else 0
            for k in range(pairs):
                o, n = no_folders(old[i1 + k]), no_folders(new[j1 + k])
                if not (isinstance(o, dict) and isinstance(n, dict)):
                    out_.append(btn(j1 + k, "changed")); n_chg += 1
                    continue
                if o.get("src") != n.get("src") or ("src" in o) != ("src" in n):
                    out_.append(btn(j1 + k, "swapped: %s (was %s)" % (ident(n), ident(o))))
                else:
                    lines_ = []
                    for x in sorted(set(o) | set(n)):
                        if x not in ("why", "note", "notes"):
                            diff_lines(x, o.get(x), n.get(x), lines_)
                    out_.append(btn(j1 + k, "changed: " + ", ".join(lines_[:6]) + (" and %d more" % (len(lines_) - 6) if len(lines_) > 6 else "")))
                n_chg += 1
            for j in range(j1 + pairs, j2):
                out_.append(btn(j, "new: " + ident(new[j]))); n_chg += 1
            for i in range(i1 + pairs, i2):
                out_.append('<p class="rgone">removed: %s (was clips[%d])</p>' % (ESC(ident(old[i])), i)); n_chg += 1
        top_ = []
        for k in sorted(set(prev_edl) | set(edl)):
            if k == "clips" or prev_edl.get(k) == edl.get(k):
                continue
            diff_lines(k, prev_edl.get(k), edl.get(k), top_)        # nothing when only a folder differs
        cpane = ('<div class="pane" id="pnx" role="tabpanel"><div class="rsum">Since the last version: %d clip change%s, %d other</div>%s%s</div>'
                 % (n_chg, "" if n_chg == 1 else "s", len(top_), "".join(out_) or '<p class="rok">No clip changed.</p>',
                    "".join('<p class="rgone">%s</p>' % ESC(x) for x in top_)))
        ctab = '<button id="tbx" role="tab" aria-selected="false" aria-controls="pnx">Changes · %d</button>' % (n_chg + len(top_))

    fr = lambda t: max(0, min(nf - 1, int(round(t * fps))))
    same = {}
    for x in edl.get("titles", []):
        same.setdefault((x["start"], x["end"]), []).append({"txt": x["text"], "pos": x.get("pos", "center")})
    titles = [{"f": fr(k[0]), "nf": max(1, min(nf, fr(k[1]) + (k[1] * fps >= nf)) - fr(k[0])), "parts": v,
               "txt": " · ".join(p["txt"] for p in v)} for k, v in sorted(same.items()) if k[0] * fps < nf]
    font = os.path.splitext(os.path.basename(edl.get("font", "")))[0]
    sfx = []
    edl_dir = os.path.dirname(os.path.abspath(args[0]))
    for x in edl.get("sfx", []):
        sp = x.get("src") or str(x.get("name", ""))    # like render.py: as given, else beside the edit list (a pack sound has a name)
        x = dict(x, src=sp, at=x.get("at", x.get("hit", 0)))      # a pack sound placed by "hit" is drawn at its hit
        if not os.path.isabs(sp) and not os.path.exists(sp) and os.path.exists(os.path.join(edl_dir, sp)):
            sp = os.path.join(edl_dir, sp)
        d = probe_dur(sp) if os.path.exists(sp) else None
        if x["at"] * fps < nf:
            sfx.append({"f": fr(x["at"]), "len": round(d or 0.5, 3), "nf": max(1, min(nf - fr(x["at"]), int(round((d or 0.5) * fps)))),
                        "txt": os.path.splitext(os.path.basename(x["src"]))[0], "file": os.path.basename(x["src"]),
                        "gain": x.get("gain", 1), "missing": d is None})
    # Lanes by drawn extent. Without JavaScript this is an estimate for a 600 px wide track; the script re-measures.
    fpp = nf / 600.0
    for x in titles:
        x["a"], x["b"] = x["f"], x["f"] + max(x["nf"], 3 * fpp)
    for x in sfx:
        lw = (6.6 * len(x["txt"]) + 14) * fpp
        x["rt"] = x["f"] + lw > nf and x["f"] - lw >= 0   # label would run off the end: hang it to the left instead
        x["a"], x["b"] = (x["f"] - lw, x["f"] + x["nf"]) if x["rt"] else (x["f"], x["f"] + max(x["nf"], lw) + 3 * fpp)
    tl, sl = lanes(titles), lanes(sfx)
    for x in titles + sfx:
        del x["a"], x["b"]
    m = edl.get("music")
    music = {"src": os.path.basename(m["src"]), "gain": m.get("gain", 1), "start": m.get("start", 0),
             "guide": bool(m.get("guide"))} if m else None
    guide = bool(music and music["guide"])
    wn, wpath = waveform(film, total)

    pc = lambda f: ("%.4f" % (f / nf * 100)).rstrip("0").rstrip(".")
    pos = lambda x: 'style="left:%s%%;width:%s%%;--l:%d"' % (pc(x["f"]), pc(x["nf"]), x.get("lane", 0))
    # titles and effects: keep an item on the very last frames inside the track, and mark the "+N" hosts
    pos2 = lambda x: 'style="left:min(%s%%,calc(100%% - 3px));width:%s%%;--l:%d"%s' % (
        pc(x["f"]), pc(x["nf"]), x["lane"], ' data-more="+%d"' % len(x["more"]) if x["more"] else "")
    cls = lambda x: (" ov" if x["ov"] else "") + (" rt" if x.get("rt") else "") + (" miss" if x.get("missing") else "")
    fpsl = ("%.2f" % fps).rstrip("0").rstrip(".")
    meta = "%sx%s · %s fps · %d cut%s · avg shot %.2fs" % (s0["width"], s0["height"], fpsl, len(cuts), "" if len(cuts) == 1 else "s", total / max(1, len(cuts)))
    chip = lambda c: '<span class="chip%s" style="background:%s">%s</span>' % (" g" if c["kind"] == "gap" else "", c["col"], ESC(c["gap"] or c["kind"]))
    badc = lambda c: " rf" if c["bad"] == "FAIL" else " rw" if c["bad"] == "WARN" else ""
    v1 = "".join('<div class="clip c%d%s" data-k="c" data-i="%d" %s title="%s"><span class="lb"><b>%d</b><s>%.2fs</s></span><i style="background:%s"></i></div>'
                 % (i, badc(c), i, pos(c), ESC("Cut %d · %.2fs · %s%s%s" % (c["n"], c["nf"] / fps, c["gap"] or c["kind"], " — " + c["why"] if c["why"] else "",
                                                                    " — rules: " + c["bad"] if c["bad"] else "")),
                    c["n"], c["nf"] / fps, c["col"]) for i, c in enumerate(cuts))
    sg = "".join('<div class="clip sg" tabindex="0" data-k="g" data-i="%d" %s title="%s"><span class="lb">%s</span></div>'
                 % (i, 'style="left:%s%%;width:%s%%;background:%s"' % (pc(x["f"]), pc(x["nf"]), SECT.get(x["label"], "#566072")),
                    ESC("Song section · %s%s" % (x["label"], " · " + x["band"] if x["band"] else "")), ESC(x["label"])) for i, x in enumerate(sections))
    dps = "".join('<div class="dp" style="left:%s%%" title="Drop at %s"></div>' % (pc(f), tc(f)) for f in drops)
    also = lambda x: " (also here: %s)" % ", ".join(x["more"]) if x["more"] else ""
    v2 = "".join('<div class="clip tx%s" tabindex="0" data-k="t" data-i="%d" %s title="%s"><span class="lb">%s</span></div>'
                 % (cls(x), i, pos2(x), ESC("Title · " + x["txt"] + also(x)), ESC(x["txt"])) for i, x in enumerate(titles))
    a2 = "".join('<div class="clip fx%s" tabindex="0" data-k="s" data-i="%d" %s title="%s"><span class="lb"%s>%s</span></div>'
                 % (cls(x), i, pos2(x), ESC("Sound effect · " + x["txt"] + also(x)), ' data-more="+%d"' % len(x["more"]) if x["more"] else "", ESC(x["txt"])) for i, x in enumerate(sfx))
    # a guide track is cut to but left out of the film: the waveform drawn is the film's own sound (speech, effects)
    a1name = ("Film sound without the guide track (%s is a timing guide, not in the film)" % music["src"] if guide
              else "Mix: the film's own sound (music %s, speech, effects)" % music["src"] if music else "Film audio")
    a1 = ('<div class="clip mu" tabindex="0" data-k="m" data-i="0" style="left:0;width:100%%" title="%s"><svg viewBox="0 0 %d 100" preserveAspectRatio="none" aria-hidden="true">'
          '<path d="%s"/></svg><span class="lb">%s</span></div>') % (ESC(a1name), wn, wpath, ESC(a1name))
    step = next(s for s in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600, 10 ** 9) if total / s <= 9)
    lab = lambda s: ("%d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60)) if total >= 3600 else "%d:%02d" % (s // 60, s % 60)
    ticks = "".join('<div class="tick" style="left:%s%%">%s</div>' % (pc(s * fps), lab(s)) for s in range(0, int(total), step))
    rmark = lambda c: '<span class="rm s%s" title="Rules: %s">%s</span>' % (c["bad"], ESC("; ".join(r["id"] + " " + r["t"] for r in c["rules"])), c["bad"]) if c["bad"] else ""
    rows = "".join('<button class="row" data-i="%d" style="--g:%s"><span class="th c%d"></span><span class="rh"><b>%d</b><span>%s</span><span>%.2fs</span>%s%s</span>'
                   '<span class="rw">%s</span></button>' % (i, c["col"], i, c["n"], tc(c["f"]), c["nf"] / fps, chip(c), rmark(c), ESC(c["why"] or "No note for this cut."))
                   for i, c in enumerate(cuts))
    kinds = []
    for c in cuts:
        if c["kind"] != "gap" and c["kind"] not in kinds:
            kinds.append(c["kind"])
    legend = "".join('<span><i class="sw" style="background:%s"></i>%s</span>' % (look_col(k), ESC(k)) for k in kinds[:6]) + \
        ('<span title="%s">+%d</span>' % (ESC(", ".join(kinds[6:])), len(kinds) - 6) if len(kinds) > 6 else "")
    heads = ('<div class="h hsg"><b>S</b><span>Song</span></div>' if sections or drops else "") + ('<div class="h hv2"><b>V2</b><span>Titles</span></div>' if titles else "") + '<div class="h hv1"><b>V1</b><span>Video</span></div>' + \
        '<div class="h ha1"><b>A1</b><span>%s</span></div>' % ("Mix" if music and not guide else "Mix (no guide)" if guide else "Audio") + ('<div class="h ha2"><b>A2</b><span>SFX</span></div>' if sfx else "")
    tracks = ('<div class="track tsg" id="sg">%s</div>' % sg if sections or drops else "") + ('<div class="track tv2" id="t1">%s</div>' % v2 if titles else "") + '<div class="track tv1" id="v1">%s</div>' % v1 + \
        '<div class="track ta1" id="a1">%s</div>' % a1 + ('<div class="track ta2" id="a2">%s</div>' % a2 if sfx else "")
    c0 = cuts[0]
    data = json.dumps({"cuts": cuts, "titles": titles, "sfx": sfx, "music": music, "font": font, "frames": nf, "fn": fn, "fd": fd,
                       "sections": sections, "drops": drops, "beats": beats, "bars": bars,
                       "moff": round(float(mm_.get("at", 0) or 0) - float(mm_.get("start", 0) or 0), 4) if isinstance(mm_, dict) else 0,
                       "bpm": (beats_j or {}).get("bpm")},
                      ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    name = ESC(os.path.splitext(os.path.basename(edl.get("out", film)))[0])
    sub = {"NAME": name, "STAGE": ESC(stage), "META": ESC(meta), "THUMBS": "".join(css), "LEGEND": legend, "HEADS": heads,
           "TRACKS": tracks, "DROPS": dps, "RTAB": rtab, "RPANE": rpane, "RCHIP": rchip, "CTAB": ctab, "CPANE": cpane, "BQ": bq, "CLK": clk,
           "BTS": "".join('<i class="bt%s" style="left:%s%%"></i>' % (" b1" if k in bars else "", pc(t * fps)) for k, t in enumerate(beats)), "TICKS": ticks, "ROWS": rows, "TL": str(tl), "SL": str(sl), "NCUTS": str(len(cuts)),
           "IT": "Cut 1 of %d" % len(cuts), "ICHIP": chip(c0), "IM": "%.2fs · %s" % (c0["nf"] / fps, tc(c0["f"])),
           "WHY": ESC(c0["why"] or "No note for this cut."), "DUR": tc(nf), "DATA": data, "POSTER": poster, "PF": '<div class="pf" id="pf">%s</div>' % ESC(pf) if pf else "", "SW": "clamp(250px,42vw,520px)" if int(s0["height"]) > int(s0["width"]) else "clamp(250px,32vw,380px)", "VIDEO": b64(proxy)}
    page = re.sub(r"__([A-Z]+)__", lambda mm: sub.get(mm.group(1), mm.group(0)), PAGE)
    open(out, "w", encoding="utf-8").write(page)
    size = os.path.getsize(out)
    print(out, "%.1f MB" % (size / 1e6), len(cuts), ("cut" if len(cuts) == 1 else "cuts") + (", %d cut points aligned to the rendered frames" % moved if moved else ""))
    if size > 15e6:
        print("warning: page is %.1f MB; over about 16 MB it cannot be published as an artifact" % (size / 1e6), file=sys.stderr)
    for x in sfx:
        if x["missing"]:
            print("warning: sound effect file not found, length guessed: " + x["file"], file=sys.stderr)

PAGE = r"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="dark"><title>__NAME__ — __STAGE__</title><style>
:root{color-scheme:dark;--bg:#111214;--panel:#1a1c20;--panel2:#23262b;--line:#30343b;--ink:#e6e7ea;--dim:#8d939e;--title:#7d68c4;--sfx:#3f8f4c;--mu:#1d3a37;--wave:#5cc0b4;--accent:#f2a03d;
 --tl:__TL__;--sl:__SL__;--hw:92px;--sw:__SW__;--lane:22px;--hv:clamp(40px,9vh,68px);--ha:clamp(26px,6vh,46px)}
*{box-sizing:border-box;scrollbar-width:thin;scrollbar-color:#3a3e46 transparent}[hidden]{display:none!important}
html{height:100%;overflow:auto;background:var(--bg)}
body{margin:0;height:100%;min-width:0;color:var(--ink);font:12px/1.4 ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;display:grid;grid-template-columns:minmax(0,1fr);grid-template-rows:30px minmax(150px,1fr) auto auto auto;user-select:none;-webkit-user-select:none}
button{font:inherit;color:var(--ink);background:none;border:0;padding:0;cursor:pointer}
:focus{outline:none}:focus-visible{outline:2px solid var(--accent);outline-offset:1px;z-index:9}
header{display:flex;align-items:center;gap:10px;padding:0 10px;background:var(--panel);border-bottom:1px solid var(--line);min-width:0;white-space:nowrap;overflow:hidden}
header b{font-size:13px;overflow:hidden;text-overflow:ellipsis;min-width:40px;flex:0 1 auto}
.stage{flex:none;background:var(--panel2);border:1px solid var(--line);padding:1px 9px;border-radius:99px}
.legend{display:flex;flex-wrap:wrap;gap:0 9px;height:29px;line-height:29px;overflow:hidden;color:var(--dim);margin-left:auto;flex:0 9999 auto;min-width:0}.legend span{white-space:nowrap}.sw{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:4px}
.kb{color:var(--dim);flex:none;border-left:1px solid var(--line);padding-left:10px}.kb u{text-decoration:none;color:var(--ink)}.kb .nf{color:var(--accent);display:none}
.nofocus .kb .nf{display:inline}.nofocus .kb .hf{display:none}html:not(.js) .kb,.nokb .kb{display:none}
.top{display:grid;grid-template-columns:minmax(0,1fr) var(--sw);min-height:0;min-width:0}
.viewer{position:relative;background:#000;min-height:0;min-width:0;overflow:hidden}
video,.still{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:block}.still{background-color:#000;background-position:center;background-size:contain;background-repeat:no-repeat;display:none}
.dead video{display:none}.dead .still{display:block}
.bp{position:absolute;left:50%;top:50%;width:64px;height:64px;margin:-32px;border-radius:50%;background:rgba(0,0,0,.55);border:1px solid rgba(255,255,255,.35);display:grid;place-items:center}
.bp svg{width:26px;height:26px;margin-left:3px}.played .bp,.dead .bp,html:not(.js) .bp{display:none}
.pf{position:absolute;left:8px;top:8px;max-width:calc(100% - 16px);background:rgba(20,21,24,.82);border:1px solid var(--line);border-radius:5px;padding:2px 8px;font-size:11px;color:var(--dim);pointer-events:none}.played .pf,.dead .pf,html:not(.js) .pf{display:none}
.msg{position:absolute;left:10px;right:10px;bottom:10px;background:rgba(20,21,24,.92);border:1px solid var(--line);border-radius:6px;padding:8px 10px;font-size:12px;text-align:center}
.side{display:grid;grid-template-rows:auto minmax(0,1fr) auto;background:var(--panel);border-left:1px solid var(--line);min-height:0;min-width:0}
.tabs{display:flex;border-bottom:1px solid var(--line)}.tabs button{padding:6px 12px;color:var(--dim);font-weight:600;font-size:11px;text-transform:uppercase;letter-spacing:.06em;border-bottom:2px solid transparent}
.tabs button[aria-selected=true]{color:var(--ink);border-bottom-color:var(--accent)}html:not(.js) .tabs{display:none}
.panes{overflow:auto;min-height:0}.pane{padding:10px}
.ih{display:flex;flex-wrap:wrap;align-items:center;gap:4px 8px;margin-bottom:8px}.ih b{font-size:15px}.ih .im{color:var(--dim);font-variant-numeric:tabular-nums}
.go{margin-left:auto;border:1px solid var(--line);background:var(--panel2);border-radius:5px;padding:1px 8px}.go.nq{margin-left:0}.go[hidden]+.nq{margin-left:auto}html:not(.js) .nq{display:none}
.nl{font-size:10px;text-transform:uppercase;letter-spacing:.07em;color:var(--dim);margin:0 0 4px}
.note{background:var(--panel2);border:1px solid var(--line);border-left:3px solid var(--accent);border-radius:5px;padding:8px 10px;font-size:13px;line-height:1.45;user-select:text;-webkit-user-select:text;margin-bottom:10px;overflow-wrap:anywhere}
.kv{display:grid;grid-template-columns:64px minmax(0,1fr);gap:3px 8px;font-variant-numeric:tabular-nums}.kv>span:nth-child(odd){color:var(--dim)}.kv>span{overflow-wrap:anywhere}
.chip{display:inline-block;padding:0 7px;border-radius:99px;color:#111;font-weight:600;font-size:11px}.chip.g{color:var(--ink)}
.status{padding:5px 10px;border-top:1px solid var(--line);color:var(--dim);font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#pnc{padding:0}.row{display:grid;grid-template-columns:auto minmax(0,1fr);gap:1px 9px;width:100%;text-align:left;padding:6px 10px 6px 7px;border-bottom:1px solid var(--line);border-left:3px solid var(--g)}
.row:hover{background:var(--panel2)}.row.cur{background:#2b2f36}.row:focus-visible{outline-offset:-2px}
.th{grid-row:1/3;width:44px;height:44px;border-radius:3px;background-color:#000;background-position:center;background-size:contain;background-repeat:no-repeat}
.rh{display:flex;align-items:center;gap:8px;color:var(--dim);font-variant-numeric:tabular-nums;white-space:nowrap;overflow:hidden}.rh b{color:var(--ink);min-width:16px}
.rw{color:var(--ink);overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}.row.cur .rw{-webkit-line-clamp:6}
.bar{display:grid;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);align-items:center;gap:8px;height:38px;padding:0 8px;background:var(--panel);border-top:1px solid var(--line);border-bottom:1px solid var(--line);min-width:0}
html:not(.js) .bar{display:none}.bar>div{display:flex;align-items:center;gap:3px;min-width:0}.br{justify-content:flex-end}
.ib{width:28px;height:26px;border-radius:5px;display:grid;place-items:center;flex:none}.ib:hover{background:var(--panel2)}.ib svg{width:16px;height:16px;fill:currentColor}
.ib.pl{width:36px;background:var(--panel2);border:1px solid var(--line)}.ib.on{color:var(--accent)}.ib .a,.ib.alt .b{display:block}.ib .b,.ib.alt .a{display:none}
.tc{font:600 15px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;letter-spacing:.02em;font-variant-numeric:tabular-nums;padding:2px 6px;border-radius:5px;flex:none}
button.tc:hover{background:var(--panel2)}input.tc{width:128px;background:#000;border:1px solid var(--accent);color:var(--ink)}
.sh{color:var(--accent);font-weight:700;font-variant-numeric:tabular-nums;white-space:nowrap}.dur{color:var(--dim);font:13px ui-monospace,Menlo,Consolas,monospace;margin-right:6px;white-space:nowrap}
.tl{display:grid;grid-template-columns:var(--hw) minmax(0,1fr);background:var(--bg);min-width:0}
.heads{border-right:1px solid var(--line);background:var(--panel)}
.h{display:flex;align-items:center;gap:6px;padding:0 8px;border-bottom:1px solid var(--line);color:var(--dim);white-space:nowrap;overflow:hidden}.h b{color:var(--ink);font-size:11px}
.zc{height:22px;display:flex;align-items:center;justify-content:center;gap:2px;border-bottom:1px solid var(--line)}
.zc button{height:18px;min-width:20px;padding:0 4px;border-radius:4px;color:var(--dim);font-weight:700;font-size:11px}.zc button:hover{background:var(--panel2);color:var(--ink)}html:not(.js) .zc button{display:none}
.hv2,.tv2{height:calc(var(--lane)*var(--tl) + 6px)}.ha2,.ta2{height:calc(var(--lane)*var(--sl) + 6px)}.hv1,.tv1{height:var(--hv)}.ha1,.ta1{height:var(--ha)}
.scroll{overflow-x:scroll;overflow-y:hidden;position:relative;min-width:0}.inner{position:relative;width:100%;min-width:100%;overflow:clip}
.ruler{position:relative;height:22px;border-bottom:1px solid var(--line);background:var(--panel) linear-gradient(90deg,#4a4f58 1px,transparent 1px) 0 100%/100% 5px repeat-x;cursor:ew-resize;touch-action:none}
.tick{position:absolute;top:0;bottom:0;border-left:1px solid #5a606a;padding-left:4px;color:var(--dim);font-size:10px;line-height:17px;font-variant-numeric:tabular-nums;white-space:nowrap;pointer-events:none}
.tick.fr{top:9px;border-left-color:#454a53;color:#6f7580;line-height:9px;font-size:9px}.tick.sec{color:var(--ink)}
.lp{position:absolute;top:0;height:4px;background:var(--accent);opacity:.85;pointer-events:none}
.track{position:relative;border-bottom:1px solid var(--line);touch-action:pan-x pan-y}
.clip{position:absolute;top:3px;bottom:3px;min-width:2px;border-radius:3px;overflow:clip;cursor:default;white-space:nowrap}
.clip.sel{outline:2px solid var(--accent);outline-offset:-2px;z-index:3}.clip:focus-visible{outline:2px solid #fff;outline-offset:-2px;z-index:4}
.lb{position:sticky;left:4px;display:inline-block;padding:0 5px;font-weight:600;font-size:11px;line-height:calc(var(--lane) - 4px);vertical-align:top}
.tv1 .clip{background-color:#000;background-size:auto 100%;background-position:center;background-repeat:repeat-x;border-right:1px solid #08090a;container-type:inline-size}
.tv1 .clip i{position:absolute;left:0;right:0;bottom:0;height:4px}.tv1 .clip.cur{outline:2px solid #fff;outline-offset:-2px;z-index:2}.tv1 .clip.sel{outline-color:var(--accent)}
.tv1 .lb{left:2px;padding:0;margin:2px;line-height:15px;font-size:10px}.tv1 .lb b{background:rgba(0,0,0,.66);padding:0 4px;border-radius:3px}.tv1 .lb s{text-decoration:none;font-weight:400;margin-left:3px;background:rgba(0,0,0,.66);padding:0 4px;border-radius:3px}
@container (max-width:15px){.lb{display:none}}@container (max-width:68px){.lb s{display:none}}
.tv2 .clip,.ta2 .clip{top:calc(3px + var(--l)*var(--lane));bottom:auto;height:calc(var(--lane) - 2px)}
.tx{background:var(--title);color:#fff;container-type:inline-size}.clip.ov{display:none}.fx .lb[data-more]:after{content:" " attr(data-more);opacity:.8}.tx[data-more]:after{content:attr(data-more);position:absolute;right:0;top:0;bottom:0;padding:0 5px;background:#55449a;font-weight:600;font-size:11px;line-height:calc(var(--lane) - 2px)}
.fx.rt .lb{position:absolute;left:auto;right:100%;top:0;border-radius:3px 0 0 3px}.fx.sel .lb{background:var(--accent);color:#111}.fx{background:var(--sfx);color:#fff;overflow:visible;border-left:2px solid #b6f0bf;border-radius:0 3px 3px 0}
.fx .lb{padding:0 5px 0 4px;background:var(--sfx);border-radius:0 3px 3px 0;left:0}.fx.miss{background:repeating-linear-gradient(45deg,#6b3b3b,#6b3b3b 4px,#4b2a2a 4px,#4b2a2a 8px)}.fx.miss .lb{background:#6b3b3b}
.mu{background:var(--mu);color:#bfe9e3}.mu svg{position:absolute;inset:0;width:100%;height:100%}.mu path{fill:var(--wave)}.mu .lb{position:sticky;background:rgba(18,40,38,.8);border-radius:3px;margin:2px 0;line-height:14px;font-size:10px}
.hsg,.tsg{height:24px}.sg{color:#fff;opacity:.92}.sg .lb{font-size:10px;line-height:18px;text-transform:uppercase;letter-spacing:.05em;white-space:nowrap}.sg{overflow:hidden}.sg .lb.nofit{visibility:hidden}
.dp{position:absolute;top:0;bottom:0;width:0;border-left:2px dashed #ff6b5e;z-index:5;pointer-events:none}.dp:before{content:"DROP";position:absolute;left:2px;top:30px;font-size:8px;font-weight:700;line-height:9px;color:#111;background:#ff6b5e;padding:0 3px;border-radius:0 2px 2px 0}
.tv1 .clip.rf:after,.tv1 .clip.rw:after{content:"";position:absolute;left:0;right:0;top:0;height:5px;background:#ff5a5f}.tv1 .clip.rw:after{background:#f5d547}
.rs,.rm{display:inline-block;padding:0 6px;border-radius:3px;font-weight:700;font-size:10px;color:#111;background:#6fcf7f;flex:none}.sFAIL .rs,.rm.sFAIL{background:#ff5a5f}.sWARN .rs,.rm.sWARN{background:#f5d547}
.stage.rr{font-weight:600}.stage.rr.sFAIL{border-color:#ff5a5f;color:#ff8f93}.stage.rr.sWARN{border-color:#f5d547;color:#f5d547}.stage.rr.sPASS{border-color:#6fcf7f;color:#6fcf7f}
.tabs button.sFAIL{color:#ff8f93}.tabs button.sWARN{color:#f5d547}
#pnr{user-select:text;-webkit-user-select:text}.rsum{font-size:13px;margin-bottom:10px}.rc{border:1px solid var(--line);border-left:3px solid #f5d547;border-radius:5px;background:var(--panel2);padding:7px 9px;margin-bottom:8px}.rc.sFAIL{border-left-color:#ff5a5f}
.rt{display:flex;gap:7px;align-items:baseline}.rt b{overflow-wrap:anywhere}.rc p{margin:4px 0 5px;color:var(--dim);overflow-wrap:anywhere}
.ro{display:block;width:100%;text-align:left;padding:3px 6px;margin-top:3px;border:1px solid var(--line);border-radius:4px;background:var(--panel);overflow-wrap:anywhere;font-variant-numeric:tabular-nums}.ro:hover{border-color:var(--accent)}html:not(.js) .ro{cursor:default}
#pnr details{margin-top:8px;color:var(--dim)}#pnr summary{cursor:pointer}#pnr ul{margin:4px 0;padding-left:18px}.rok{color:var(--dim)}
.bt{position:absolute;bottom:0;width:0;height:5px;border-left:1px solid #8d939e;pointer-events:none}.bt.b1{height:10px;border-left:2px solid #e6e7ea}
.bq{padding:5px 10px;background:var(--panel2);border-top:1px solid var(--line);display:flex;flex-wrap:wrap;align-items:center;gap:4px 8px;user-select:text;-webkit-user-select:text}.bq u{text-decoration:none;color:var(--accent);font-weight:700}.bq span{flex:1 1 260px;min-width:0}
.bq button{border:1px solid var(--line);background:var(--panel);border-radius:5px;padding:3px 9px;min-height:28px}.bq button:hover{border-color:var(--accent)}html:not(.js) .bq button{display:none}
#pnn{display:grid;grid-template-rows:auto minmax(120px,1fr) auto;gap:6px;height:100%}#nt{width:100%;min-height:120px;resize:vertical;background:#0b0c0e;color:var(--ink);border:1px solid var(--line);border-radius:5px;padding:8px;font:13px/1.45 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;user-select:text;-webkit-user-select:text}
.nb{display:flex;flex-wrap:wrap;gap:6px}.nb button{border:1px solid var(--line);background:var(--panel2);border-radius:5px;padding:4px 10px;min-height:32px}.nh{color:var(--dim);margin:0}
.rgone{margin:3px 0;padding:3px 6px;color:var(--dim);overflow-wrap:anywhere}#pnx{user-select:text;-webkit-user-select:text}
.ph{position:absolute;top:0;bottom:0;width:0;border-left:1px solid var(--accent);box-shadow:1px 0 0 var(--accent);z-index:6;pointer-events:none}
.ph:before{content:"";position:absolute;left:-7px;top:0;border:6px solid transparent;border-top:9px solid var(--accent)}.ph.snap{border-color:#fff;box-shadow:1px 0 0 #fff,0 0 6px 1px #fff}.ph.snap:before{border-top-color:#fff}
html:not(.js) .ph{display:none}
.tip{position:fixed;z-index:20;max-width:280px;background:#0b0c0e;border:1px solid var(--line);border-radius:5px;padding:5px 8px;white-space:pre-line;pointer-events:none;box-shadow:0 4px 14px rgba(0,0,0,.5)}
.toast{position:absolute;left:50%;top:10px;transform:translateX(-50%);max-width:90%;background:rgba(20,21,24,.94);border:1px solid var(--accent);border-radius:6px;padding:6px 10px;text-align:center}
html:not(.js) .top{grid-template-columns:minmax(0,1fr) var(--sw)}
@media(max-width:860px){.kb{display:none}}
@media(max-width:719px){.top{grid-template-columns:minmax(0,1fr);grid-template-rows:minmax(120px,1fr) clamp(104px,25vh,240px)}.side{border-left:0;border-top:1px solid var(--line)}
 body{grid-template-rows:30px minmax(240px,1fr) auto auto auto}.bar{height:48px}.ib{width:40px;height:40px}.ib.pl{width:48px}.ib svg{width:18px;height:18px}.bq button{min-height:40px}.nb button{min-height:40px}.status{display:none}.tabs button{padding:4px 10px}.pane{padding:8px 10px}.note{margin-bottom:8px;padding:6px 9px}
 html:not(.js) .top{grid-template-columns:minmax(0,1fr)}}
@media(max-width:560px){.legend,.dur{display:none}.bar{padding:0 6px;gap:4px}}
@media(max-width:499px){:root{--hw:44px}.bar{display:flex;justify-content:space-between}.h{padding:0;justify-content:center}.h span,#zf,#snap,#start,#end{display:none}.bar>div{gap:1px}.tc{font-size:14px;padding:2px 4px}}
@media(max-width:379px){#loop,#fs{display:none}}
</style><style>__THUMBS__</style></head><body>
<header><b title="__META__">__NAME__</b><span class="stage">__STAGE__</span>__RCHIP__<span class="legend" title="Colour grade of each shot (the strip under each clip)">Grade__LEGEND__</span>
<span class="kb"><span class="hf"><u>Space</u> play · <u>←→</u> frame · <u>↑↓</u> cut · <u>J K L</u> shuttle</span><span class="nf">Click the panel to use the keyboard</span></span></header>
<div class="top"><div class="viewer" id="vw"><video id="v" playsinline controls preload="auto"__POSTER__ src="data:video/mp4;base64,__VIDEO__"></video><div class="still" id="still"></div>
<button class="bp" id="bp" aria-label="Play" tabindex="-1"><svg viewBox="0 0 16 16" fill="#fff"><path d="M3 1.5v13l11-6.5z"/></svg></button>
__PF__<div class="msg" id="msg" hidden>The preview video is blocked in this panel. The timeline and notes still work; open the HTML file in a browser to watch it.</div><div class="toast" id="toast" hidden></div></div>
<aside class="side"><div class="tabs" role="tablist"><button id="tbi" role="tab" aria-selected="true" aria-controls="pni">Inspector</button><button id="tbc" role="tab" aria-selected="false" aria-controls="pnc">Cuts · __NCUTS__</button>__RTAB____CTAB__<button id="tbn" role="tab" aria-selected="false" aria-controls="pnn">Notes</button></div>
<div class="panes" id="panes"><div class="pane" id="pni" role="tabpanel"><div class="ih"><b id="it">__IT__</b><span id="ic">__ICHIP__</span><span class="im" id="im">__IM__</span><button class="go" id="gt" hidden title="Move the playhead here (or double-click the clip)">Go to</button><button class="go nq" id="nad2" title="Start a note for Claude at this clip and timecode">Note</button></div>
<p class="nl" id="nl">Why this cut</p><div class="note" id="why">__WHY__</div><div class="kv" id="kv"></div></div>
<div class="pane" id="pnc" role="tabpanel">__ROWS__</div>__RPANE____CPANE__<div class="pane" id="pnn" role="tabpanel"><p class="nh">Your notes for Claude. Press Note here, type, then select the text and paste it into the chat.</p>
<textarea id="nt" spellcheck="true" aria-label="Notes" placeholder="clips[14] 00:00:16:04 hold this one longer"></textarea><div class="nb"><button id="nadd">Note here</button><button id="ncopy">Copy all</button></div></div></div><div class="status" title="__META__">__META__</div></aside></div>
__BQ__<div class="bar"><div class="bl"><button class="tc" id="tcb" title="Timecode. Click to type a time: 1200 or 12:00 = 12 s 00 frames, 12.5s = seconds, +2s / -10 = relative">00:00:00:00</button><input class="tc" id="tci" hidden aria-label="Go to timecode" spellcheck="false" autocomplete="off"><span class="sh" id="sh"></span></div>
<div class="bc"><button class="ib" id="start" title="Go to start (Home)" aria-label="Go to start"><svg viewBox="0 0 16 16"><path d="M2 2h2v12H2zM14 2v12L5 8z"/></svg></button>
<button class="ib" id="prev" title="Previous cut (↑)" aria-label="Previous cut"><svg viewBox="0 0 16 16"><path d="M8 2v12L1 8zM15 2v12L8 8z"/></svg></button>
<button class="ib pl" id="play" title="Play / pause (Space, or L and K). J plays backwards" aria-label="Play or pause"><svg class="a" viewBox="0 0 16 16"><path d="M4 2v12l10-6z"/></svg><svg class="b" viewBox="0 0 16 16"><path d="M3 2h4v12H3zM9 2h4v12H9z"/></svg></button>
<button class="ib" id="next" title="Next cut (↓)" aria-label="Next cut"><svg viewBox="0 0 16 16"><path d="M1 2v12l7-6zM8 2v12l7-6z"/></svg></button>
<button class="ib" id="end" title="Go to end (End)" aria-label="Go to end"><svg viewBox="0 0 16 16"><path d="M12 2h2v12h-2zM2 2v12l9-6z"/></svg></button>
<button class="ib" id="loop" title="Loop the current shot (/)" aria-label="Loop the current shot" aria-pressed="false"><svg viewBox="0 0 16 16"><path d="M4 4h7V2l3 3-3 3V6H5v2H3V5a1 1 0 0 1 1-1zm8 8H5v2l-3-3 3-3v2h6V8h2v3a1 1 0 0 1-1 1z"/></svg></button></div>
<div class="br"><span class="dur" title="Film length">__DUR__</span>
__CLK__<button class="ib on" id="snap" title="Snap to cuts while scrubbing (N). Hold Shift to scrub freely" aria-label="Snapping" aria-pressed="true"><svg viewBox="0 0 16 16"><path d="M2 2h4v6a2 2 0 0 0 4 0V2h4v6A6 6 0 0 1 2 8zm1 1v2h2V3zm8 0v2h2V3z"/></svg></button>
<button class="ib" id="mute" title="Mute (M)" aria-label="Mute" aria-pressed="false"><svg class="a" viewBox="0 0 16 16"><path d="M2 6h3l4-3v10L5 10H2zM11 5a4 4 0 0 1 0 6v-1.4a2.6 2.6 0 0 0 0-3.2zM12.5 2.6a7 7 0 0 1 0 10.8l-.8-.9a5.8 5.8 0 0 0 0-9z"/></svg><svg class="b" viewBox="0 0 16 16"><path d="M2 6h3l4-3v10L5 10H2zM10.6 6l1.4 1.4L13.4 6l.9.9L12.9 8.3l1.4 1.4-.9.9L12 9.2l-1.4 1.4-.9-.9 1.4-1.4-1.4-1.4z"/></svg></button>
<button class="ib" id="fs" title="Full screen viewer (F)" aria-label="Full screen viewer"><svg viewBox="0 0 16 16"><path d="M2 2h5v2H4v3H2zm7 0h5v5h-2V4H9zM2 9h2v3h3v2H2zm10 0h2v5H9v-2h3z"/></svg></button></div></div>
<div class="tl"><div class="heads"><div class="zc"><button id="zo" title="Zoom out (-)" aria-label="Zoom timeline out">−</button><button id="zf" title="Fit the whole film (Shift+Z)" aria-label="Fit whole film">Fit</button><button id="zi" title="Zoom in (+). Ctrl/Alt + wheel zooms at the cursor" aria-label="Zoom timeline in">+</button></div>__HEADS__</div>
<div class="scroll" id="sc"><div class="inner" id="in"><div class="ruler" id="ru"><div id="tk">__TICKS__</div><div id="bts">__BTS__</div><div class="lp" id="lp" hidden></div></div>__TRACKS____DROPS__<div class="ph" id="ph"></div></div></div></div>
<div class="tip" id="tip" hidden></div>
<script>
(()=>{'use strict';
const D=__DATA__,$=i=>document.getElementById(i),R=document.documentElement;R.classList.add('js');
const v=$('v'),vw=$('vw'),sc=$('sc'),inner=$('in'),ru=$('ru'),ph=$('ph'),tcb=$('tcb'),tci=$('tci'),tip=$('tip'),C=D.cuts,N=C.length;
const FPS=D.fn/D.fd,NB=Math.round(FPS),NF=D.frames,TOTAL=NF/FPS;
const p2=n=>String(n).padStart(2,'0'),clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
const tc=f=>{const s=Math.floor(f/NB);return p2(Math.floor(s/3600))+':'+p2(Math.floor(s/60)%60)+':'+p2(s%60)+':'+p2(f%NB)};
const secs=n=>(n/FPS).toFixed(2)+'s',endF=i=>i+1<N?C[i+1].f:NF;
const at=f=>{let a=0,b=N-1;while(a<b){const m=(a+b+1)>>1;if(C[m].f<=f)a=m;else b=m-1}return a};
const vclips=[...document.querySelectorAll('#v1 .clip')],rows=[...document.querySelectorAll('#pnc .row')];
document.querySelectorAll('.clip[title]').forEach(e=>e.removeAttribute('title'));
v.controls=false;v.removeAttribute('controls');
let dead=false,vt=0,curF=-1,cur=-1,sel=null,drag=null,loop=false,loopI=0,rev=0,revT=0,raf=0,pps=0,snapOn=true,userScroll=0,expectSL=0,toastT=0;
const SN=[...new Set([...C.map(c=>c.f),...D.titles.map(x=>x.f),...D.titles.map(x=>x.f+x.nf),...D.sfx.map(x=>x.f),...D.drops,...D.sections.map(x=>x.f)])].filter(f=>f<NF).sort((a,b)=>a-b);
const now=()=>dead?vt:v.currentTime,frame=()=>clamp(Math.floor(now()*FPS+1e-3),0,NF-1);
const toast=s=>{const t=$('toast');t.textContent=s;t.hidden=false;clearTimeout(toastT);toastT=setTimeout(()=>t.hidden=true,5000)};

/* inspector */
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const item=el=>{const k=el.dataset.k,i=+el.dataset.i;return{k,i,o:k==='c'?C[i]:k==='t'?D.titles[i]:k==='s'?D.sfx[i]:k==='g'?D.sections[i]:D.music||{}}};
function inspect(){const {k,i,o}=sel?item(sel):{k:'c',i:cur,o:C[cur]};let head,chip='',im,nl,note,rows;
 if(k==='c'){head=(o.gap?'Gap':'Cut')+' '+o.n+' of '+N;chip='<span class="chip'+(o.gap?' g':'')+'" style="background:'+esc(o.col)+'">'+esc(o.gap||o.kind)+'</span>';im=secs(o.nf)+' · '+tc(o.f);
  nl='Why this cut';note=o.why||'No note for this cut.';
  rows=[['Starts',tc(o.f)],['Ends',tc(o.f+o.nf)],['Length',secs(o.nf)+' · '+o.nf+' frames'],!o.gap&&['Grade',o.kind],o.src&&['Used',(o.multi?o.label+'  ':'')+o.src],o.multi&&o.src&&['Source',o.label],o.fx&&['Effect',o.fx],o.dev&&['Device',o.dev],o.speed!==1&&['Speed',Math.round(o.speed*100)+'%'],['Edit list','clips['+o.clip+']'],...o.rules.map(r=>[r.s,r.id+' '+r.t+(r.n?': '+r.n:'')])]}
 else if(k==='g'){head='Song section';chip='<span class="chip g" style="background:'+esc(sel.style.backgroundColor||'#566072')+'">'+esc(o.label)+'</span>';im=secs(o.nf)+' · '+tc(o.f);nl='Shot length for this part of the song';note=o.band||'No band for this label.';
  const dr=D.drops.filter(f=>f>=o.f&&f<o.f+o.nf).map(tc),nc=C.filter(c=>c.f>=o.f&&c.f<o.f+o.nf).length;rows=[['Starts',tc(o.f)],['Ends',tc(o.f+o.nf)],['Length',secs(o.nf)],o.energy!=null&&['Energy',Math.round(o.energy*100)+'%'],['Cuts in it',String(nc)],dr.length&&['Drop',dr.join(', ')]]}
 else if(k==='t'){head='Title';im=secs(o.nf)+' · '+tc(o.f);nl='Text on screen';note=o.parts.map(p=>p.txt).join('\n');
  rows=[['In',tc(o.f)],['Out',tc(o.f+o.nf)],['Length',secs(o.nf)],['Position',o.parts.map(p=>p.txt+': '+p.pos).join(', ')],D.font&&['Font',D.font],o.more.length&&['Also here',o.more.join(', ')]]}
 else if(k==='s'){head='Sound effect';im=o.len.toFixed(2)+'s · '+tc(o.f);nl='Sound';note=o.txt+(o.missing?' (file not found when this page was made; length guessed)':'');
  rows=[['File',o.file],['Starts',tc(o.f)],['Length',o.len.toFixed(2)+'s'],['Gain',Math.round(o.gain*100)+'%'],o.more.length&&['Also here',o.more.join(', ')]]}
 else{const G=D.music&&D.music.guide;head=G?'Guide track (not in the film)':D.music?'Music':'Film audio';im=tc(NF);nl='Track';note=G?'Timing guide only: the cut follows '+o.src+', the film is delivered without it. What you hear and see on this track is speech and effects; the rest is silence until the real sound is added.':D.music?o.src:'Sound of the finished film';rows=D.music?[['Source',o.src],['Gain',Math.round(o.gain*100)+'%'],['From',(+o.start).toFixed(2)+'s into the track']]:[]}
 $('it').textContent=head;$('ic').innerHTML=chip;$('im').textContent=im;$('nl').textContent=nl;$('why').textContent=note;$('why').style.whiteSpace=k==='t'?'pre-line':'';
 $('kv').innerHTML=rows.filter(Boolean).map(r=>'<span>'+r[0]+'</span><span>'+esc(r[1])+'</span>').join('');
 $('gt').hidden=!sel||(k==='c'&&i===cur)||k==='m'}
if($('tbr'))document.querySelectorAll('#pnr .ro').forEach(b=>b.addEventListener('click',()=>{if(!v.paused||rev)pause();seek(+b.dataset.f);const e=vclips[at(+b.dataset.f)];if(e)setSel(e)}));
function setSel(el){if(sel===el)return;if(sel)sel.classList.remove('sel');sel=el;if(el)el.classList.add('sel');inspect()}
function rowView(){const r=rows[cur],p=$('panes');if(!r||$('pnc').hidden)return;const a=r.offsetTop-p.offsetTop,b=a+r.offsetHeight;if(a<p.scrollTop)p.scrollTop=a;else if(b>p.scrollTop+p.clientHeight)p.scrollTop=b-p.clientHeight}
function mark(){vclips.forEach((e,j)=>e.classList.toggle('cur',j===cur));rows.forEach((e,j)=>{e.classList.toggle('cur',j===cur);if(j===cur)e.setAttribute('aria-current','true');else e.removeAttribute('aria-current')});
 $('still').className='still c'+cur;if(!sel)inspect();else $('gt').hidden=(sel.dataset.k==='c'&&+sel.dataset.i===cur)||sel.dataset.k==='m';rowView()}
function render(){const f=frame();if(f!==curF){curF=f;ph.style.left=(f/NF*100)+'%';tcb.textContent=tc(f)}const i=at(f);if(i!==cur){cur=i;if(sel&&!dead&&!v.paused)setSel(null);mark()}}

/* moving the playhead */
function setSL(x){sc.scrollLeft=x;expectSL=sc.scrollLeft}
function reveal(page){const w=inner.offsetWidth,cw=sc.clientWidth;if(w<=cw+1)return;const x=curF/NF*w,sl=sc.scrollLeft;if(x<sl+6||x>sl+cw-24)setSL(page?x-24:x-cw*.3)}
function go(f,keep){vw.classList.add('played');f=clamp(Math.round(f),0,NF-1);vt=(f+.5)/FPS;if(!dead){try{v.currentTime=vt}catch(e){}}loopI=at(f);if(!keep)setSel(null);render();band()}
function seek(f,keep){go(f,keep);reveal()}
function stopRev(){if(rev){rev=0;clearInterval(revT);badge()}}
function badge(){$('sh').textContent=rev?'◀ '+rev+'×':(!v.paused&&v.playbackRate!==1?v.playbackRate+'×':'')}
function play(){if(dead){toast('The preview video is blocked in this panel.');return}stopRev();if(frame()>=NF-1||(loop&&frame()>=endF(loopI)-1))go(loop?C[loopI].f:0);
 const p=v.play();if(p)p.catch(()=>{v.muted=true;syncMute();toast('Sound is blocked until you click the panel, so this is playing muted. Press M to unmute.');return v.play()}).catch(()=>toast('This panel would not start playback. Click the picture once, then press Space.'))}
function pause(){stopRev();v.pause();v.playbackRate=1;badge()}
function toggle(){if(rev||!v.paused)pause();else{v.playbackRate=1;play()}}
function shuttle(d){if(d>0){const r=!v.paused&&!rev?Math.min(8,v.playbackRate*2):1;stopRev();v.playbackRate=r;if(v.paused)play();badge()}
 else{v.pause();const r=rev?Math.min(8,rev*2):1;clearInterval(revT);rev=r;badge();setSel(null);revT=setInterval(()=>{const f=curF-Math.max(1,Math.round(rev*.08*FPS)),li=loopI;if(loop)go(f<C[li].f?endF(li)-1:f);else if(f<=0){go(0);stopRev()}else go(f);reveal(1)},80)}}
function step(n){if(!v.paused||rev)pause();const f=clamp(curF+n,0,NF-1);if(sel&&sel.dataset.k==='c'&&+sel.dataset.i!==at(f))setSel(null);seek(f,true)}
function next(){const i=at(curF);seek(i+1<N?C[i+1].f:NF-1)}
function prev(){const i=at(curF),slack=v.paused?0:Math.round(.4*FPS);seek(curF-C[i].f>slack||i===0?C[i].f:C[i-1].f)}
function band(){const l=$('lp');l.hidden=!loop;if(loop){l.style.left=(C[loopI].f/NF*100)+'%';l.style.width=((endF(loopI)-C[loopI].f)/NF*100)+'%'}}
function tick(){raf=0;render();
 if(!v.paused&&!dead){if(loop&&(now()>=endF(loopI)/FPS-.03||curF<C[loopI].f)){v.currentTime=(C[loopI].f+.5)/FPS;render()}
  if(!drag&&performance.now()-userScroll>2500)reveal(1)}
 if(drag&&drag.mode==='scrub')edge();if(!v.paused||rev||(drag&&drag.mode==='scrub'))kick()}
function kick(){if(!raf)raf=requestAnimationFrame(tick)}
v.addEventListener('play',()=>{vw.classList.add('played');$('play').classList.add('alt');setSel(null);badge();kick()});
v.addEventListener('pause',()=>{$('play').classList.remove('alt');badge();render()});
v.addEventListener('ended',()=>{if(loop){go(C[loopI].f,true);play()}});
['seeked','timeupdate','loadedmetadata','ratechange'].forEach(n=>v.addEventListener(n,()=>{render();badge()}));

/* video that the host will not load from a data: address: retry as a blob, then fall back to stills */
let blobbed=false;
function recover(){if(dead)return;if(blobbed){dead=true;vw.classList.add('dead');$('msg').hidden=false;v.pause();cur=-1;render();return}blobbed=true;
 try{const s=v.getAttribute('src'),b=atob(s.slice(s.indexOf(',')+1)),u=new Uint8Array(b.length);for(let i=0;i<b.length;i++)u[i]=b.charCodeAt(i);v.src=URL.createObjectURL(new Blob([u],{type:'video/mp4'}));v.load()}catch(e){recover()}}
v.addEventListener('error',recover);if(v.error||v.networkState===3)recover();

/* zoom and ruler */
const fit=()=>sc.clientWidth/TOTAL;
function zoom(p,ax){const w0=inner.offsetWidth,cw=sc.clientWidth,f=fit(),px=curF/NF*w0-sc.scrollLeft;let frac;
 if(ax==null){if(px>=0&&px<=cw)ax=px;else ax=cw/2;frac=curF/NF}else frac=(sc.scrollLeft+ax)/w0;
 p=Math.min(p,Math.max(240,f*4));if(p<=f*1.02)p=0;pps=p;const w=p?Math.round(p*TOTAL):cw;inner.style.width=p?w+'px':'100%';setSL(frac*w-ax);ruler()}
const zoomBy=k=>zoom((pps||fit())*k);
function ruler(){const w=inner.offsetWidth,ppf=w/NF;const cand=[1,2,3,4,5,6,10,12,15,20,25,30].filter(x=>x<NB&&NB%x===0).concat([1,2,5,10,15,30,60,120,300,600,1800,3600].map(x=>x*NB));
 const st=cand.find(c=>c*ppf>=74)||cand[cand.length-1],minor=st===1?0:st%5===0?st/5:st%4===0?st/4:st%2===0?st/2:0,sub=st<NB,hr=NF/NB>=3600;let h='';
 for(let f=0;f<NF;f+=st){const s=Math.floor(f/NB),fr=sub&&f%NB,l=fr?fr+'f':hr?Math.floor(s/3600)+':'+p2(Math.floor(s/60)%60)+':'+p2(s%60):Math.floor(s/60)+':'+p2(s%60);
  if((NF-f)*ppf>30)h+='<div class="tick'+(fr?' fr':sub?' sec':'')+'" style="left:'+(f/NF*100)+'%">'+l+'</div>'}
 $('tk').innerHTML=h;ru.style.backgroundSize=(minor?minor*ppf:w)+'px 5px';relane();flips()}
/* titles and sound effects: sub-rows by what is actually drawn at fit zoom (an effect's label overflows its clip), "+N" past three rows */
let laneW=-1;
function relane(){const W=sc.clientWidth;if(W===laneW||!W)return;laneW=W;
 for(const [id,arr,cv,fx] of [['#t1',D.titles,'--tl',0],['#a2',D.sfx,'--sl',1]]){const els=[...document.querySelectorAll(id+' .clip')];if(!els.length)continue;
  els.forEach(e=>{e.classList.remove('ov','rt');e.removeAttribute('data-more');e.firstElementChild.removeAttribute('data-more')});
  const it=els.map(e=>{const o=arr[+e.dataset.i],x=o.f/NF*W,w=Math.max(3,o.nf/NF*W),lw=fx?e.firstElementChild.offsetWidth:0,rt=fx&&x+lw>W&&x-lw>=0;o.more=[];return{e,o,a:rt?x-lw:x,b:rt?x+w:x+Math.max(w,lw)+(fx?3:0)}}).sort((p,q)=>p.a-q.a);
  const ends=[],last=[];for(const t of it){let i=ends.findIndex(x=>x<=t.a);
   if(i<0){if(ends.length===3){const hst=last[2];hst.o.more.push(t.o.txt);hst.e.dataset.more=hst.e.firstElementChild.dataset.more='+'+hst.o.more.length;t.e.classList.add('ov');if(hst.o.more.length===1)ends[2]+=22;continue}i=ends.length}
   ends[i]=t.b;last[i]=t;t.e.style.setProperty('--l',i)}
  R.style.setProperty(cv,Math.max(1,ends.length))}}
function flips(){const W=inner.offsetWidth;document.querySelectorAll('#a2 .clip:not(.ov)').forEach(e=>{const x=D.sfx[+e.dataset.i].f/NF*W,lw=e.firstElementChild.offsetWidth;e.classList.toggle('rt',x+lw>W&&x-lw>=0)})}
function hdr(){R.classList.remove('nokb');const lg=document.querySelector('.legend'),nm=document.querySelector('header b'),z=lg.lastElementChild;if((z&&z.offsetTop>lg.firstElementChild.offsetTop)||nm.scrollWidth>nm.clientWidth)R.classList.add('nokb')}
new ResizeObserver(()=>{if(pps&&pps*TOTAL<=sc.clientWidth){pps=0;inner.style.width='100%'}ruler();hdr()}).observe(sc);
sc.addEventListener('scroll',()=>{if(Math.abs(sc.scrollLeft-expectSL)>2){userScroll=performance.now();expectSL=sc.scrollLeft}hideTip()});
sc.addEventListener('wheel',e=>{if(e.ctrlKey||e.altKey||e.metaKey){e.preventDefault();zoom((pps||fit())*Math.pow(1.002,-e.deltaY),e.clientX-sc.getBoundingClientRect().left)}
 else if(Math.abs(e.deltaY)>Math.abs(e.deltaX)&&inner.offsetWidth>sc.clientWidth+1&&!e.shiftKey){e.preventDefault();userScroll=performance.now();sc.scrollLeft+=e.deltaY}},{passive:false});

/* timeline pointer: the ruler and empty track space scrub, a click on a clip selects it, a drag from a clip scrubs */
function scrubTo(x,shift){const r=inner.getBoundingClientRect();let f=clamp(Math.round((x-r.left)/r.width*NF),0,NF-1),s=false;
 if(snapOn&&!shift){const ppf=r.width/NF;let a=0,b=SN.length;while(a<b){const m=(a+b)>>1;if(SN[m]<=f)a=m+1;else b=m}
  /* pull radius: 6 px, but never more than a sixth of the gap between the two snap points around the pointer (so at least two thirds of any stretch scrubs freely), and none where they are packed */
  const L=a?SN[a-1]:-1e9,U=a<SN.length?SN[a]:1e9,rad=Math.min(6,(U-L)*ppf/6),p=f-L<=U-f?L:U;if(rad>=1.5&&Math.abs(p-f)*ppf<=rad){f=p;s=true}}ph.classList.toggle('snap',s);go(f)}
function edge(){const r=sc.getBoundingClientRect();if(drag.x>r.right-24){setSL(sc.scrollLeft+14);scrubTo(drag.x,drag.shift)}else if(drag.x<r.left+24&&sc.scrollLeft>0){setSL(sc.scrollLeft-14);scrubTo(drag.x,drag.shift)}}
let lastPick=null,lastT=0;
/* one tap selects; when the film is paused the same tap also moves the playhead there (no double tap needed on a phone) */
function pick(el){const t=performance.now(),idle=(dead||v.paused)&&!rev;if(el.dataset.k!=='m'&&(idle||(el===lastPick&&t-lastT<420)))jump(el);else setSel(el);lastPick=el;lastT=t}
function jump(el){const {k,o}=item(el);if(k==='m')return;if(!v.paused||rev)pause();seek(o.f,true);setSel(el)}
/* a clip narrower than 16 px is picked within 8 px of its middle */
function nearClip(e){if(!e.target.closest('#v1'))return null;let best=null,bd=9;for(const c of vclips){const r=c.getBoundingClientRect();if(r.width>=16)continue;const d=Math.abs((r.left+r.right)/2-e.clientX);if(d<=8&&d<bd){bd=d;best=c}}return best}
const endDrag=()=>{drag=null;ph.classList.remove('snap')};
inner.addEventListener('pointerdown',e=>{if(e.button!==0)return;hideTip();const clip=nearClip(e)||e.target.closest('.clip'),touch=e.pointerType==='touch',onR=!!e.target.closest('#ru');
 if(clip&&!onR)drag={mode:'pend',x0:e.clientX,x:e.clientX,el:clip,touch};
 else if(onR||!touch){drag={mode:'scrub',x:e.clientX,shift:e.shiftKey};scrubTo(e.clientX,e.shiftKey);kick()}
 else drag={mode:'tap',x0:e.clientX,x:e.clientX,touch};
 if(!touch||onR){try{inner.setPointerCapture(e.pointerId)}catch(_){}}});
inner.addEventListener('pointermove',e=>{if(!drag)return;if(!drag.touch&&e.pointerType==='mouse'&&!(e.buttons&1)){endDrag();return}drag.x=e.clientX;drag.shift=e.shiftKey;
 if(drag.mode==='pend'&&!drag.touch&&Math.abs(e.clientX-drag.x0)>4){drag.mode='scrub';kick()}if(drag.mode==='scrub')scrubTo(e.clientX,e.shiftKey)});
inner.addEventListener('pointerup',e=>{if(!drag)return;const d=drag;endDrag();if(Math.abs(e.clientX-d.x0)<7){if(d.mode==='pend')pick(d.el);else if(d.mode==='tap'){scrubTo(e.clientX,false);ph.classList.remove('snap')}}});
inner.addEventListener('pointercancel',endDrag);inner.addEventListener('lostpointercapture',()=>{if(drag&&drag.mode==='scrub')endDrag()});
inner.addEventListener('contextmenu',e=>e.preventDefault());
inner.addEventListener('keydown',e=>{if(e.key==='Enter'&&e.target.classList.contains('clip')){e.preventDefault();pick(e.target)}});

/* tooltip on clips */
let tipEl=null,tipT=0;
function hideTip(){clearTimeout(tipT);tip.hidden=true;tipEl=null}
const also=o=>o.more.length?'\nAlso here: '+o.more.join(', '):'';
function tipText(el){const {k,o}=item(el);return k==='c'?(o.gap?'Gap ':'Cut ')+o.n+'  ·  '+tc(o.f)+'  ·  '+secs(o.nf)+'  ·  '+(o.gap||o.kind)+(o.why?'\n'+o.why:''):k==='t'?'Title: '+o.txt+'\n'+tc(o.f)+'  ·  '+secs(o.nf)+also(o):k==='s'?'SFX: '+o.txt+'\n'+tc(o.f)+'  ·  '+o.len.toFixed(2)+'s  ·  gain '+Math.round(o.gain*100)+'%'+also(o):k==='g'?'Song: '+o.label+'\n'+tc(o.f)+'  ·  '+secs(o.nf)+(o.band?'  ·  '+o.band:''):(D.music&&D.music.guide?'Guide track (not in the film): '+o.src:D.music?'Music: '+o.src+'\ngain '+Math.round(o.gain*100)+'%':'Film audio')}
inner.addEventListener('pointermove',e=>{const el=e.pointerType==='mouse'&&!drag?e.target.closest('.clip'):null;if(!el){hideTip();return}
 const put=()=>{tip.style.left=clamp(e.clientX+12,4,innerWidth-tip.offsetWidth-4)+'px';const y=e.clientY-tip.offsetHeight-12;tip.style.top=(y<4?e.clientY+18:y)+'px'};
 if(el!==tipEl){hideTip();tipEl=el;tipT=setTimeout(()=>{tip.textContent=tipText(el);tip.hidden=false;put()},220)}else if(!tip.hidden)put()});
inner.addEventListener('pointerleave',hideTip);

/* buttons */
const on=(id,fn)=>$(id).addEventListener('click',fn);
function syncMute(){$('mute').classList.toggle('alt',v.muted);$('mute').classList.toggle('on',v.muted);$('mute').setAttribute('aria-pressed',v.muted)}
function setLoop(){loop=!loop;loopI=at(curF);$('loop').classList.toggle('on',loop);$('loop').setAttribute('aria-pressed',loop);band()}
function setSnap(){snapOn=!snapOn;$('snap').classList.toggle('on',snapOn);$('snap').setAttribute('aria-pressed',snapOn)}
function full(){if(document.fullscreenElement)document.exitFullscreen();else if(vw.requestFullscreen)vw.requestFullscreen().catch(()=>toast('Full screen is not allowed in this panel.'))}
function tab(n){[['i',$('tbi'),$('pni')],['c',$('tbc'),$('pnc')],['r',$('tbr'),$('pnr')],['x',$('tbx'),$('pnx')],['n',$('tbn'),$('pnn')]].forEach(([k,b,p])=>{if(!b)return;b.setAttribute('aria-selected',k===n);p.hidden=k!==n});$('panes').scrollTop=0;rowView()}
on('play',toggle);on('bp',toggle);v.addEventListener('click',toggle);$('still').addEventListener('click',toggle);on('prev',prev);on('next',next);on('start',()=>seek(0));on('end',()=>seek(NF-1));
on('loop',setLoop);on('snap',setSnap);on('mute',()=>{v.muted=!v.muted;syncMute()});on('fs',full);if(!document.fullscreenEnabled)$('fs').hidden=true;
on('zi',()=>zoomBy(1.6));on('zo',()=>zoomBy(1/1.6));on('zf',()=>zoom(0));on('tbi',()=>tab('i'));on('tbc',()=>tab('c'));if($('tbr'))on('tbr',()=>tab('r'));if($('tbx')){on('tbx',()=>tab('x'));document.querySelectorAll('#pnx .ro').forEach(b=>b.addEventListener('click',()=>{if(!v.paused||rev)pause();seek(+b.dataset.f);const e=vclips[at(+b.dataset.f)];if(e)setSel(e)}))}
/* notes: a plain text box is the whole feature; clipboard and localStorage are extras a panel may block */
const nt=$('nt'),NK='joe-notes:'+document.title;
function noteLine(s){nt.value+=(nt.value&&!nt.value.endsWith('\n')?'\n':'')+s;try{localStorage.setItem(NK,nt.value)}catch(_){}}
try{const s=localStorage.getItem(NK);if(s)nt.value=s}catch(_){}
nt.addEventListener('input',()=>{try{localStorage.setItem(NK,nt.value)}catch(_){}});
const addNote=()=>{noteLine('clips['+C[cur].clip+'] '+tc(curF)+' ');tab('n');nt.focus();nt.setSelectionRange(nt.value.length,nt.value.length)};
on('tbn',()=>tab('n'));on('nadd',addNote);on('nad2',addNote);
on('ncopy',()=>{nt.focus();nt.select();const ok=()=>toast('Notes copied. Paste them into the chat.'),no=()=>toast('Copy is blocked here: the text is selected, copy it by hand.');
 if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(nt.value).then(ok,no);else{try{document.execCommand('copy')?ok():no()}catch(_){no()}}});
/* beats: a Web Audio click on every beat while the film plays (off until pressed), and the one question */
let clkOn=false,actx=null,clkNext=0;window.__clicks=[];
/* the clicks to schedule now: every beat inside the next 0.25 s of film time, as [beat time, audio-clock time, bar one?] */
function clkPlan(vnow,cnow,rate,from){const out=[];for(let k=0;k<D.beats.length;k++){const t=D.beats[k];if(t<from||t<vnow-0.005)continue;if(t>=vnow+0.25*rate)break;out.push([t,cnow+(t-vnow)/rate,D.bars.includes(k)])}return out}
window.__clkPlan=clkPlan;
function clkTick(){if(!clkOn||!actx||dead||v.paused||rev)return;const pl=clkPlan(v.currentTime,actx.currentTime,v.playbackRate||1,clkNext);
 for(const [t,w,b1] of pl){const o=actx.createOscillator(),g=actx.createGain();o.frequency.value=b1?1760:1175;g.gain.setValueAtTime(0.0001,w);g.gain.exponentialRampToValueAtTime(0.5,w+0.002);g.gain.exponentialRampToValueAtTime(0.0001,w+0.04);
  o.connect(g).connect(actx.destination);o.start(w);o.stop(w+0.05);clkNext=t+0.001;window.__clicks.push({t,when:w,bar:b1})}}
if($('clk')){on('clk',()=>{clkOn=!clkOn;$('clk').classList.toggle('on',clkOn);$('clk').setAttribute('aria-pressed',clkOn);
  if(clkOn){try{actx=actx||new (window.AudioContext||window.webkitAudioContext)();actx.resume()}catch(_){clkOn=false;toast('Sound is blocked in this panel: open the HTML file in a browser for the click.')}}clkNext=0});
 setInterval(clkTick,50);v.addEventListener('seeked',()=>{clkNext=0});v.addEventListener('play',()=>{clkNext=0});
 const trk=f=>((f+.5)/FPS-D.moff).toFixed(2);
 document.querySelectorAll('#bq button').forEach(b=>b.addEventListener('click',()=>{const a=b.dataset.a;
  noteLine('beat check at '+tc(curF)+': '+(a==='ok'?'clicks are on the beat and the drop line is on the hit (tempo '+D.bpm+' bpm confirmed by ear)':
   a==='half'?'clicks fall between the beats -> beats.py <track> --shift-half':
   a==='tempo'?'clicks run at the wrong speed (say: twice too fast, or too slow) -> beats.py <track> --bpm-hint N':
   'the drop is at the playhead -> sections.py <track> --drop '+trk(curF)+' (track time; film time '+((curF+.5)/FPS).toFixed(2)+' s)'));tab('n');toast('Written to Notes. Paste the notes to Claude.')}))}
on('gt',()=>{if(sel)jump(sel)});rows.forEach(r=>r.addEventListener('click',()=>{if(!v.paused||rev)pause();seek(C[+r.dataset.i].f)}));

/* type a timecode */
function parseTC(s){s=s.trim();const m=/^([+-])/.exec(s);if(m)s=s.slice(1).trim();let f;
 if(/^\d*\.?\d+\s*s$/i.test(s)||/^\d*\.\d+$/.test(s))f=Math.round(parseFloat(s)*FPS);
 else if(/^[\d:;]+$/.test(s)){const d=s.split(/[:;]/).map(x=>x.padStart(2,'0')).join('').padStart(8,'0').slice(-8);f=((+d.slice(0,2)*60+ +d.slice(2,4))*60+ +d.slice(4,6))*NB+ +d.slice(6,8)}else return null;
 return m?curF+(m[1]==='+'?f:-f):f}
function editTC(open,apply){if(open){tci.value=tcb.textContent;tcb.hidden=true;tci.hidden=false;tci.focus();tci.select()}
 else{if(tci.hidden)return;const f=apply?parseTC(tci.value):null;tci.hidden=true;tcb.hidden=false;if(apply&&document.activeElement===tci)tcb.focus();if(f!=null){if(!v.paused||rev)pause();seek(f)}else if(apply&&tci.value.trim())toast('Could not read that time. Try 12:00 (12 s), 1:05:10, or 12.5s.')}}
on('tcb',()=>editTC(true));tci.addEventListener('keydown',e=>{e.stopPropagation();if(e.key==='Enter'){e.preventDefault();editTC(false,true);tcb.focus()}else if(e.key==='Escape'){editTC(false,false);tcb.focus()}});tci.addEventListener('blur',()=>editTC(false,false));

/* keyboard: Space always plays, even with a button focused */
document.addEventListener('keydown',e=>{if(e.target===tci||e.target===nt||e.ctrlKey||e.metaKey||e.altKey)return;const k=e.key.length===1?e.key.toLowerCase():e.key,s=e.shiftKey;let h=true;
 if(e.repeat&&(e.code==='Space'||(k.length===1&&' kljmnf/'.includes(k)))){e.preventDefault();return}
 if(e.code==='Space'||k===' ')toggle();else if(k==='ArrowLeft'||k===',')step(s&&k!==','?-NB:-1);else if(k==='ArrowRight'||k==='.')step(s&&k!=='.'?NB:1);
 else if(k==='ArrowUp')prev();else if(k==='ArrowDown')next();else if(k==='Home')seek(0);else if(k==='End')seek(NF-1);
 else if(k==='k')pause();else if(k==='l')shuttle(1);else if(k==='j')shuttle(-1);
 else if(k==='+'||k==='=')zoomBy(1.6);else if(k==='-'||k==='_')zoomBy(1/1.6);else if(k==='z'&&s)zoom(0);
 else if(k==='n')setSnap();else if(k==='m'){v.muted=!v.muted;syncMute()}else if(k==='f')full();else if(k==='c'&&$('clk'))$('clk').click();else if(k==='/')setLoop();else if(k==='Escape')setSel(null);else h=false;
 if(h)e.preventDefault()});
const fz=()=>R.classList.toggle('nofocus',!document.hasFocus());addEventListener('focus',fz);addEventListener('blur',fz);fz();
document.addEventListener('pointerdown',()=>{if(!document.hasFocus())window.focus();setTimeout(fz,0)},true);

/* a section label that is wider than its section is hidden (its name stays in the tooltip and the side panel) */
function sgFit(){document.querySelectorAll('.clip.sg').forEach(el=>{const lb=el.querySelector('.lb');if(!lb)return;lb.classList.remove('nofit');lb.classList.toggle('nofit',lb.offsetWidth+6>el.clientWidth)})}
addEventListener('resize',sgFit);new ResizeObserver(sgFit).observe(inner);
tab('i');ruler();hdr();render();inspect();band();sgFit();
})();
</script></body></html>"""

if __name__ == "__main__":
    try:                                                 # "<script> -h | head": the reader left; no traceback
        code = main()
        sys.stdout.flush()
    except BrokenPipeError:
        import os as _os
        _os.dup2(_os.open(_os.devnull, _os.O_WRONLY), sys.stdout.fileno())
        code = 0
    sys.exit(code)
