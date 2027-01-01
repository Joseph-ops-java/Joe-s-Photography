"""test_repairs.py — the tool faults the final check and the cold editors found in round 2.

levels on a ramped clip reads the face where it is on that frame, and faces.py looks at the same frame; a
licence line that says the licence is missing stays a WARN; the end card's white pop is off when the film
has its flash or ends dark, and counted when asked for; the gate's found-face block is by height, a face
un-named between runs is warned about, --final stops in one run, and -h into a closed pipe leaves no
traceback; left and right titles stand 5% in and --check warns under it; deliver.py takes title and date
from the edit list and places the cover on the named face; the Resolve hand-offs carry sound effects,
ambience, transitions and pack items as named markers and say what is not carried; "out" may not be the
ambience or an inset's file, and a cut-short inset or ambience is caught at --check; the Changes tab
shows file names and per-field burst changes; the setup filter's "speech": true keeps the consonants
"""
from common import *
from fixtures import *

S = lambda n: os.path.join(HERE, n)

FAKE = r'''
import json, sys
import numpy as np
sys.path.insert(0, sys.argv[1])
import render as Rm, faces
MODE = sys.argv[2]


class Fake:
    """Stands in for the face model: the dark head of the test clip in its bright room (the bottom quarter, where
    the black patch sits, is left out)."""
    ok, why = True, ""

    def all(self, rgb, thr=0.75):
        y = rgb.astype(np.float32).mean(-1)
        h, w = y.shape
        m = (y > 20) & (y < 110)
        m[int(0.75 * h):] = False
        if m.sum() < 40:
            return []
        ys, xs = np.where(m)
        return [([xs.min() / w, ys.min() / h, (xs.max() + 1) / w, (ys.max() + 1) / h], 0.95)]

    def best(self, rgb, thr=0.75):
        f = self.all(rgb, thr)
        return f[0] if f else None


Rm.Render._det = (faces, Fake())
if MODE == "faces":
    faces.Detector = Fake
    sys.argv = ["faces.py"] + sys.argv[3:]
    faces.main()
else:
    sys.argv = ["render.py"] + sys.argv[3:]
    Rm.main()
'''


def _json(path, obj):
    json.dump(obj, open(path, "w"))
    return path


def _rules(edl_path, extra=()):
    r = run([sys.executable, S("rules_check.py"), edl_path, *extra, "--json"], text=True)
    try:
        return {c["id"]: c for c in json.loads(r.stdout).get("checks", []) if isinstance(c, dict)}
    except ValueError:
        return {}


def ramp_levels(ctx):
    """A3: a face that walks across a ramped clip. The levels table must read it where it is on the frame it reads
    (timeline time through the ramp to source time), and faces.py must look at that same frame."""
    work, env, check = ctx.work, ctx.env, ctx.check
    plain = {"club": {"grain": 0, "vignette": 0, "halation": {"opacity": 0}, "denoise": "", "deband": False}}
    fake = os.path.join(work, "rp_fake.py")
    open(fake, "w").write(FAKE)
    head_x = lambda t: 150 + 160 * t                          # the head's centre, px of the source, t in source seconds
    frs = []
    for k in range(int(4.2 * FPS)):
        f = np.full((H, W), 170, np.uint8)
        f[H - 120:, :160] = 16
        x0 = int(round(head_x(k / FPS))) - 60
        f[150:310, x0:x0 + 120] = 48
        frs.append(f)
    src = os.path.join(work, "rp_walk.mov")
    make_frames(src, frs)
    ramp = [[0, 4], [1.0, 0.5]]                              # 1 s at 4x, then 3 s at half speed: 6.25 s on screen
    t_mid = 1.0 + (6.25 / 2 - 0.25) * 0.5                    # the source time the film shows at its middle: 2.4375 s
    fb = [(head_x(2.0) - 60) / W, 150 / H, (head_x(2.0) + 60) / W, 310 / H]      # the box at the SOURCE middle (2.0 s)
    e = {"out": os.path.join(work, "rp_ramp.mp4"), "look": "club", "looks": plain, "fps": FPS, "size": [W, H], "pregrade": False,
         "clips": [{"src": src, "in": 0, "out": 4.0, "ramp": ramp, "face": fb, "faces": False, "why": "ramp: test"}]}
    p = _json(os.path.join(work, "rp_ramp.json"), e)
    r = run([sys.executable, fake, HERE, "film", p, "--no-cache", "--no-luts", "--draft"], text=True, env=env)
    film = os.path.join(work, "rp_ramp.draft.mp4")
    if not os.path.exists(film):
        check(False, "levels: the ramped test film renders", (r.stderr or r.stdout)[-300:])
        return
    lv = run([sys.executable, fake, HERE, "film", p, film, "--levels", "--json"], text=True, env=env)
    try:
        row = next(x for x in json.loads(lv.stdout)["rows"] if x["clip"] == 0)
        f_ = next(x for x in row["faces"] if x["role"] == "face")
    except (ValueError, KeyError, StopIteration):
        check(False, "levels: a row with the face of the ramped clip", (lv.stderr or lv.stdout)[-300:])
        return
    fr = read_frames(film)
    n = min(int(round(row["t"] * FPS)), len(fr) - 1)
    sy, sx = fr.shape[1] / H, fr.shape[2] / W
    # where the head really is on that film frame: the dark column block of the upper three quarters
    cols = np.where((fr[n, int(170 * sy):int(290 * sy)] < 120).mean(0) > 0.8)[0]
    true_x = float(cols.mean()) / sx if len(cols) else -1
    true_l = float(np.median(fr[n, int(170 * sy):int(290 * sy), int((true_x - 40) * sx):int((true_x + 40) * sx)])) if len(cols) else -1
    got_x = (f_["box"][0] + f_["box"][2]) / 2 * W
    check(abs(true_x - head_x(t_mid)) < 25 and abs(got_x - true_x) < 25 and abs(f_["luma"] - true_l) <= 8,
          "levels: on a ramped clip the face box is where the face is on the frame read (timeline time through the ramp), not where it stood at the in point",
          f"frame at {row['t']} s shows source {t_mid:.2f} s: head at {true_x:.0f} px reading {true_l:.0f}; levels puts the box at {got_x:.0f} px "
          f"and reads {f_['luma']} (at the in point the head is at {head_x(0):.0f} px, the room reads 170)")
    e2 = dict(e, clips=[{k: v for k, v in e["clips"][0].items() if k not in ("face", "faces")}])
    p2 = _json(os.path.join(work, "rp_ramp_nf.json"), e2)
    fa = run([sys.executable, fake, HERE, "faces", p2], text=True, env=env)
    m = re.search(r'"face": \[([\d., ]+)\].* at ([\d.]+)s', fa.stdout)
    bx = [float(v) for v in m.group(1).split(",")] if m else [0, 0, 0, 0]
    check(bool(m) and abs(float(m.group(2)) - t_mid) < 0.03 and abs((bx[0] + bx[2]) / 2 * W - head_x(t_mid)) < 25,
          "faces.py: a ramped clip is looked at on the frame the film shows at its middle, the frame the levels table reads",
          f"looked at {m.group(2) if m else '?'} s (source middle 2.00 s, shown middle {t_mid:.2f} s): {(fa.stdout or fa.stderr)[-160:].strip()}")


def rules_and_card(ctx):
    """A4 and T2: the licence line, and the end card's white pop."""
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt = ctx.fx.counter()
    lit = os.path.join(work, "rp_lit.mov")
    make_frames(lit, [np.full((H, W), 150, np.uint8)] * 130)
    loud = os.path.join(work, "rp_loud.wav")
    write_wav(loud, make_music(dur=6.0, loud_from=0.0))
    base = {"look": "none", "fps": FPS, "size": [W, H]}
    card = {"black": 1.0, "signoff": "JOE SAW THIS", "why": "endcard: test"}

    def edl(name, lic=None, last=lit, fx=None, card_in=None):
        m = {"src": loud}
        if lic is not None:
            m["_licence"] = lic
        c1 = {"src": lit, "in": 0.0, "out": 1.0, "why": "first"}
        if fx:
            c1["fx"] = fx
        cd = dict(card, **({"signoff_in": card_in} if card_in else {}))
        return _json(os.path.join(work, name + ".json"), dict(base, out=os.path.join(work, name + ".mp4"), music=m,
                                                              clips=[c1, {"src": last, "in": 0.0, "out": 1.0, "why": "last"}, cd]))
    st = {}
    for name, lic in (("missing", "Joe's recut of his own film; the licence of the song under it is not on file: ask Joe before a client use"),
                      ("unknown", "source unknown"), ("ask", "ask Joe"), ("own", "Joe's own track, made for this film"),
                      ("lib", "Library track, licence held by Joe for social use")):
        st[name] = _rules(edl("rp_lic_" + name, lic)).get("2.licence", {})
    check(all(st[k].get("status") == "WARN" for k in ("missing", "unknown", "ask")) and all(st[k].get("status") == "PASS" for k in ("own", "lib"))
          and "nobody has verified" in st["own"].get("detail", "") and "ask" in st["missing"].get("detail", "").lower(),
          "rules_check.py: a licence line that says the licence is not on file, unknown or to be asked about stays a WARN; a real one passes as 'present, not verified'",
          "; ".join(f"{k} {v.get('status')}" for k, v in st.items()) + f"; {st['missing'].get('detail', '')[:90]}")
    # the card's pop in rule 3
    fl = {k: _rules(edl("rp_pop_" + k, "own", fx=fx, card_in=ci)).get("3.flash", {})
          for k, fx, ci in (("both", "flash", "pop"), ("pop", None, "pop"), ("auto", None, None), ("autofl", "flash", None), ("fade", None, "fade"))}
    check(fl["both"].get("status") == "FAIL" and fl["both"].get("numbers", {}).get("flashes") == 2 and fl["pop"].get("status") == "PASS"
          and fl["pop"].get("numbers", {}).get("flashes") == 1 and fl["auto"].get("status") == "PASS" and "may open on a white pop" in fl["auto"].get("detail", "")
          and fl["autofl"].get("numbers", {}).get("flashes") == 1 and fl["fade"].get("numbers", {}).get("flashes") == 0,
          "rules_check.py: an end card asked to pop is counted as a flash (with the film's own flash: 2, FAIL); on auto it is named, not counted",
          "; ".join(f"{k}: {v.get('status')} {v.get('measured', {}).get('flashes')}" for k, v in fl.items()) + f"; {fl['both'].get('detail', '')[:110]}")
    # what the renderer chooses on "auto" after a loud ending
    notes = {}
    for k, last, fx in (("bright", lit, None), ("flash", lit, "flash"), ("dark", cnt, None)):
        r = run([sys.executable, R, edl("rp_card_" + k, "own", last=last, fx=fx), "--check"], text=True, env=env)
        notes[k] = next((l.strip() for l in (r.stdout + r.stderr).splitlines() if "end card at" in l), (r.stderr or r.stdout)[-200:])
    check("white pop with an impact" in notes["bright"] and "one flash" in notes["bright"]
          and "fades up from black" in notes["flash"] and "already has its one flash" in notes["flash"]
          and "fades up from black" in notes["dark"] and "last picture is dark" in notes["dark"],
          "end card: on \"auto\" a loud ending pops only when the film has no other flash and the last picture is not dark; otherwise it fades up",
          " | ".join(f"{k}: {v[-150:]}" for k, v in notes.items()))


def gate_fixes(ctx):
    """G2, the final verdict and the closed pipe."""
    work, env, check = ctx.work, ctx.env, ctx.check
    import importlib
    gate = importlib.import_module("gate")
    named = {"role": "face", "luma": 70, "box": [0.40, 0.20, 0.60, 0.52], "src_box": [0.4, 0.2, 0.6, 0.52]}            # 0.32 high
    tall = {"role": "found", "luma": 32, "box": [0.10, 0.30, 0.22, 0.49], "src_box": [0.1, 0.3, 0.22, 0.49]}           # 0.19 high: 0.59 of it, 0.36 of its area
    small = dict(tall, box=[0.10, 0.30, 0.18, 0.42])                                                                 # 0.12 high: 0.375
    rows = lambda f: [{"clip": 0, "label": "clips[0]", "t": 1.0, "look": "room", "p1": 8, "p99": 200, "faces": [named, f]}]
    b1, b2 = gate.level_blocks(rows(tall), [{}]), gate.level_blocks(rows(small), [{}])
    b3 = gate.level_blocks(rows(tall), [{"faces": False}])
    check(len(b1) == 1 and b1[0][0] == "face" and "height" in b1[0][2] and not b2 and not b3 and "TALL" in gate.__doc__,
          "gate.py: a found face under 40 blocks when it is half the named face's HEIGHT or more (0.59 of the height is 0.36 of the area), and the help says which measure",
          f"0.59 of the height: {len(b1)} block(s); 0.375: {len(b2)}; with \"faces\": false: {len(b3)}; {b1[0][2][-120:] if b1 else ''}")
    v = gate.verdict_of if hasattr(gate, "verdict_of") else (lambda *a: "?")
    check(v(0, True, 1, False, True, 3) == "STOP" and v(0, True, 1, False, True, 2) == "REVISE" and v(0, True, 1, False, False, 3) == "REVISE"
          and v(1, True, 1, False, True, 3) == "BLOCKED" and v(1, True, 3, False, True, 3) == "STOP-BLOCKED" and v(0, True, 1, True, False, 0) == "STOP",
          "gate.py: the --final gate answers STOP in one run when nothing blocks and three weaknesses are given; a draft round still asks for a revision",
          f"final with 3: {v(0, True, 1, False, True, 3)}; final with 2: {v(0, True, 1, False, True, 2)}; draft with 3: {v(0, True, 1, False, False, 3)}")
    # a face un-named between two runs (the runs stop at --check: the source is missing, nothing is rendered)
    gd = os.path.join(work, "rp_gate")
    e1 = {"out": os.path.join(work, "rp_g.mp4"), "look": "none", "clips": [
        {"src": os.path.join(work, "rp_no_such.mov"), "in": 1.0, "out": 2.0, "face": [0.4, 0.2, 0.6, 0.5], "faces": [[0.1, 0.3, 0.2, 0.5]], "why": "two people"},
        {"burst": [{"src": os.path.join(work, "rp_no_such.mov"), "in": 3.0, "face": [0.4, 0.2, 0.6, 0.5]}], "frames": 4, "why": "burst: test"}]}
    gp = _json(os.path.join(work, "rp_g.json"), e1)
    a = run([sys.executable, S("gate.py"), gp, "--out", gd], text=True, env=env)
    e2 = json.loads(json.dumps(e1))
    e2["clips"][0].pop("faces")
    e2["clips"][0]["in"] = 1.2
    e2["clips"][1]["burst"][0].pop("face")
    _json(gp, e2)
    b = run([sys.executable, S("gate.py"), gp, "--out", gd], text=True, env=env)
    try:
        gj = json.load(open(os.path.join(gd, "gate.json")))
    except (OSError, ValueError):
        gj = {}
    lost = [w for w in gj.get("warnings", []) if w.startswith("faces:") and "named" in w]
    check(len(lost) == 2 and "clips[0]" in lost[0] and "2 face box(es)" in lost[0] and "clips[1].burst[0]" in lost[1] and a.returncode == 1 and b.returncode == 1,
          "gate.py: a clip (or burst entry) that names fewer faces than in the last run is warned about: un-naming takes the lift away",
          f"{len(lost)} warning(s): {(lost[0] if lost else (b.stderr or b.stdout)[-200:])[:170]}")
    bad = []
    for f in ("gate.py", "render.py", "rules_check.py", "deliver.py", "sound_qc.py", "faces.py", "to_resolve.py"):
        rd, wr = os.pipe()
        os.close(rd)                                         # the reader has gone, as after "| head"
        p = subprocess.run([sys.executable, S(f), "-h"], stdout=wr, stderr=subprocess.PIPE, text=True)
        os.close(wr)
        if "BrokenPipe" in p.stderr or "Traceback" in p.stderr:
            bad.append(f)
    check(not bad, "gate.py, render.py and the other scripts: -h into a pipe whose reader has left ends without a traceback", f"traceback from {bad}" if bad else "7 scripts")


def title_inset(ctx):
    """G3: a left or right title stands 5% in from its edge, and --check warns when one sits closer."""
    work, env, check = ctx.work, ctx.env, ctx.check
    dark = os.path.join(work, "rp_dark.mov")
    make_frames(dark, [np.full((H, W), 40, np.uint8)] * 60)
    base = {"look": "none", "fps": FPS, "size": [W, H], "clips": [{"src": dark, "in": 0.0, "out": 1.0}]}
    edge = {}
    for k, extra in (("default", {}), ("tight", {"inset": 0.02})):
        e = dict(base, out=os.path.join(work, f"rp_ti_{k}.mp4"), titles=[
            dict({"text": "GAMES NIGHT", "start": 0, "end": 1.0, "pos": "left", "anim": "pop"}, **extra),
            dict({"text": "17.11", "start": 0, "end": 1.0, "pos": "right", "anim": "pop"}, **extra)])
        pth, err = render(e, f"rp_ti_{k}", work, env)
        ck = run([sys.executable, R, os.path.join(work, f"rp_ti_{k}.json"), "--check"], text=True, env=env)
        warn_ = [l.strip() for l in (ck.stdout + ck.stderr).splitlines() if "titles:" in l and "edge" in l]
        if not pth:
            check(False, f"titles: the {k} title film renders", err)
            return
        fr = read_frames(e["out"])[10]
        cols = np.where((fr > 110).any(0))[0]
        edge[k] = (cols.min() / fr.shape[1], 1 - (cols.max() + 1) / fr.shape[1], warn_)
    d, t = edge["default"], edge["tight"]
    check(0.045 <= d[0] <= 0.075 and 0.045 <= d[1] <= 0.075 and not d[2],
          "titles: a left and a right title stand 5% in from their frame edges by default, and --check says nothing",
          f"left edge at {d[0] * 100:.1f}%, right at {d[1] * 100:.1f}% of the width; {len(d[2])} warning(s)")
    check(t[0] < 0.04 and len(t[2]) == 2 and "title-safe is 5%" in t[2][0] and "from the left edge" in t[2][0] and "from the right edge" in t[2][1],
          "titles: \"inset\" moves them, and --check warns when a title sits under 5% from an edge",
          f"with \"inset\": 0.02 the left edge is at {t[0] * 100:.1f}%; {t[2][0][:150] if t[2] else 'no warning'}")
    e = dict(base, out=os.path.join(work, "rp_ti_top.mp4"), titles=[{"text": "TOP", "start": 0, "end": 1.0, "pos": "center", "y": 0.04, "anim": "pop"}])
    ck = run([sys.executable, R, _json(os.path.join(work, "rp_ti_top.json"), e), "--check"], text=True, env=env)
    check(any("titles:" in l and "from the top edge" in l for l in (ck.stdout + ck.stderr).splitlines()),
          "titles: a title moved to within 5% of the top is warned about too", (ck.stdout + ck.stderr)[-200:])


def deliver_set(ctx):
    """deliver.py: title and date from the edit list, the cover on the named face of a moved photo."""
    work, env, check = ctx.work, ctx.env, ctx.check
    dark = os.path.join(work, "rp_dark.mov")
    if not os.path.exists(dark):
        make_frames(dark, [np.full((H, W), 40, np.uint8)] * 60)
    im = np.full((1080, 1920), 40, np.uint8)
    im[324:648, 1344:1632] = 225                              # the "face": 0.70-0.85 of the width, 0.30-0.60 of the height
    photo = os.path.join(work, "rp_face.png")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "1920x1080", "-i", "-", "-frames:v", "1", photo], input=im.tobytes())
    e = {"out": os.path.join(work, "rp_trial_v3.mp4"), "look": "none", "fps": 25, "size": [W, H],
         "film": {"title": "Games Night", "date": "17.11", "year": "2026", "note": "pool, darts and a Jenga tower"},
         "clips": [{"src": dark, "in": 0.0, "out": 0.6, "why": "before"},
                   {"src": photo, "in": 0, "out": 1.6, "move": "push", "face": [0.70, 0.30, 0.85, 0.60], "why": "the drop image"}]}
    pth, err = render(e, "rp_trial_v3", work, env)
    if not pth:
        check(False, "deliver.py: the test film renders (the edit list carries a \"film\" block)", err)
        return
    dd = os.path.join(work, "rp_deliver")
    site = os.path.join(work, "rp_site")
    os.makedirs(site, exist_ok=True)
    a = run([sys.executable, S("deliver.py"), pth, e["out"], dd, "--preview-at", "0.6", "--site", site], text=True, env=env)
    names = sorted(os.listdir(dd)) if os.path.isdir(dd) else []
    check(a.returncode == 0 and "games-night.mp4" in names and 'title: "Games Night", year: "2026", date: "17.11"' in a.stdout
          and 'note: "pool, darts and a Jenga tower"' in a.stdout and "YEAR" not in a.stdout and "DATE" not in a.stdout,
          "deliver.py: the title, slug, date, year and note come from the edit list's \"film\" block, not from the file's name",
          f"{names[:3]} {a.stdout[a.stdout.find('{ title'):][:120] if '{ title' in a.stdout else (a.stderr or a.stdout)[-200:]}")
    cv = os.path.join(dd, "games-night-cover-3x4.jpg")
    if os.path.exists(cv):
        raw = run(["ffmpeg", "-v", "error", "-i", cv, "-vf", "scale=90:120,format=gray", "-f", "rawvideo", "-"]).stdout
        c = np.frombuffer(raw[:90 * 120], np.uint8).reshape(120, 90)
        cols = np.where((c > 150).mean(0) > 0.1)[0]
        mid = float(cols.mean()) / 90 if len(cols) else -1
        whole = len(cols) and cols.min() > 2 and cols.max() < 87
    else:
        mid, whole = -1, False
    check(0.3 < mid < 0.7 and whole and "named face" in a.stdout and "all inside the crop" in a.stdout,
          "deliver.py: the 3:4 cover is placed on the named face as it stands in the finished frame (a photo with a move used to get a blind centre crop, which cut it)",
          f"the face's middle is at {mid * 100:.0f}% of the cover's width, whole: {bool(whole)}; {next((l.strip() for l in a.stdout.splitlines() if 'cover-3x4' in l), '')[:150]}")
    e2 = {k: v for k, v in e.items() if k != "film"}
    e2["titles"] = [{"text": "GAMES NIGHT", "start": 0, "end": 1.0, "pos": "left", "anim": "pop"},
                    {"text": "17.11", "start": 0, "end": 1.0, "pos": "right", "anim": "pop"}]
    p2 = _json(os.path.join(work, "rp_trial_v3b.json"), e2)
    b = run([sys.executable, S("deliver.py"), p2, e["out"], dd + "2", "--preview-at", "0.6", "--site", site], text=True, env=env)
    check(b.returncode == 0 and 'title: "Games Night", year: "YEAR", date: "17.11"' in b.stdout and "placeholder for year, note" in b.stdout
          and "drawn title" in b.stdout and os.path.exists(os.path.join(dd + "2", "games-night.mp4")),
          "deliver.py: with no \"film\" block the title and date are the film's own left and right titles, and a year nobody gave is a placeholder with a WARN",
          (b.stdout[b.stdout.find("NOTE"):][:260] if "NOTE" in b.stdout else (b.stderr or b.stdout)[-200:]))
    bad = dict(e, film={"title": "Games Night", "when": "17.11"})
    r = run([sys.executable, R, _json(os.path.join(work, "rp_film_bad.json"), bad), "--check"], text=True, env=env)
    check(r.returncode != 0 and "film must be" in r.stderr, "render.py: an unknown field in \"film\" is refused with the fields it takes", r.stderr[-160:])


def resolve_and_paths(ctx):
    """The Resolve hand-offs carry the round's keys as named markers; "out" and --check know ambience.src and inset.src."""
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt, tone = ctx.fx.counter(), ctx.fx.tone()
    env2 = {k: v for k, v in env.items() if k not in ("JOE_PACKS", "JOE_PACK_CACHE")}       # pack keys by name only: no pack table
    trk = os.path.join(work, "rp_res_trk.wav")
    write_wav(trk, make_music(dur=8.0, loud_from=2.0))
    e = {"out": os.path.join(work, "rp_res.mp4"), "look": "none", "fps": FPS, "size": [W, H],
         "music": {"src": trk, "filter": {"until": 2.0, "speech": True}, "mute": [[1.8, 2.0]]},
         "ambience": {"src": tone, "in": 0.5, "gain": 0.2},
         "sfx": [{"src": tone, "at": 1.0, "in": 0.2, "out": 1.0, "fade_out": 0.1}, {"pack": "sfx", "name": "Risers Tension End", "hit": 2.0}],
         "overlays": [{"name": "Light Leaks Right Side", "at": 2.2, "dur": 1.0, "strength": 0.5}],
         "grain": {"name": "Grain Flat Grey"},
         "clips": [{"src": cnt, "in": 0.0, "out": 1.0, "why": "a"},
                   {"src": cnt, "in": 0.2, "out": 1.2, "trans": "whip", "why": "whip: b"},
                   {"src": cnt, "in": 0.4, "out": 1.4, "trans": {"pack": "transitions", "name": "Film Burn Orange Mid"}, "fx": "flash", "why": "c"}]}
    p = _json(os.path.join(work, "rp_res.json"), e)
    eo, lo = os.path.join(work, "rp_res.edl"), os.path.join(work, "rp_res.lua")
    a = run([sys.executable, S("to_resolve.py"), p, eo], text=True, env=env2)
    b = run([sys.executable, S("to_resolve_lua.py"), p, lo], text=True, env=env2)
    et = open(eo).read() if os.path.exists(eo) else ""
    want = ["* SFX at 01:00:01:00 (1.00 s): tone.wav; play the file from 0.2 s to 1.0 s", "pack sfx: Risers Tension End; its PEAK lands here",
            "* AMBIENCE at 01:00:00:00", "tone.wav from 0.5 s of the file", "* TRANSITION at 01:00:01:00 (1.00 s): whip into this clip",
            "pack transition \"Film Burn Orange Mid\"", "* PACK OVERLAY at", "\"Light Leaks Right Side\": strength 0.5", "* PACK GRAIN",
            "* MUSIC FILTER", "speech-safe band", "* MUSIC MUTE at", "* FX at", "* NOT CARRIED by this EDL"]
    miss = [w for w in want if w not in et]
    check(a.returncode == 0 and not miss and "NOT carried" in a.stdout and "1 AMBIENCE" in a.stdout and "2 SFX" in a.stdout
          and len(re.findall(r"^\d{3}  AX", et, re.M)) == 3,
          "to_resolve.py: sound effects (with in/out), ambience, the music's devices, transitions and pack items are comments with names under their events, and the output says what is not carried",
          f"missing {miss}" if miss else (a.stdout.splitlines()[1][:150] if len(a.stdout.splitlines()) > 1 else (a.stderr or "")[-200:]))
    lt = open(lo).read() if os.path.exists(lo) else ""
    want = ['name="SFX", note="tone.wav; play the file from 0.2 s to 1.0 s', 'name="AMBIENCE"', 'name="TRANSITION"', 'name="PACK OVERLAY"',
            'name="PACK GRAIN"', 'name="MUSIC FILTER"', "Risers Tension End", "-- NOT carried by this script",
            "{file=\"tone.wav\", a=%d, b=%d, rec=%d, track=2}" % (round(0.2 * FPS), round(1.0 * FPS) - 1, round(1.0 * FPS)), "track=3}"]
    miss = [w for w in want if w not in lt]
    check(b.returncode == 0 and not miss and "NOT carried" in b.stdout and lt.count("(") == lt.count(")") and lt.count("{") == lt.count("}"),
          "to_resolve_lua.py: the same items are markers with names, an effect's in/out is the part of the file laid in, the ambience gets a track, and what is not carried is said",
          f"missing {miss}" if miss else (b.stdout.splitlines()[1][:150] if len(b.stdout.splitlines()) > 1 else (b.stderr or "")[-200:]))
    # "out" may not be a file the edit reads: the ambience, an inset's clip
    base = {"look": "none", "fps": FPS, "size": [W, H]}
    amb = os.path.join(work, "rp_amb.mov")                 # a clip whose sound is the room's bed
    shutil.copyfile(ctx.fx.sync(), amb)
    ins = os.path.join(work, "rp_ins.mov")
    shutil.copyfile(cnt, ins)
    ra = run([sys.executable, R, _json(os.path.join(work, "rp_out_amb.json"), dict(base, out=amb, ambience={"src": amb}, clips=[{"src": cnt, "in": 0, "out": 1.0}])),
              "--check"], text=True, env=env)
    ri = run([sys.executable, R, _json(os.path.join(work, "rp_out_ins.json"), dict(base, out=ins, clips=[
        {"src": cnt, "in": 0, "out": 1.0, "inset": {"src": ins, "in": 0.2}}])), "--check"], text=True, env=env)
    check(ra.returncode != 0 and "the ambience" in ra.stderr and "write over" in ra.stderr and ri.returncode != 0 and "\"inset\"" in ri.stderr
          and "write over" in ri.stderr and os.path.getsize(amb) == os.path.getsize(ctx.fx.sync()),
          "render.py: an \"out\" that is the ambience file or an inset's clip is refused (the render would write over a file it reads)",
          f"{' '.join(ra.stderr.split())[-110:]} | {' '.join(ri.stderr.split())[-110:]}")
    # a cut-short inset clip and ambience are caught at --check, where the film reads past their data
    d = os.path.join(work, "rp_cut")
    os.makedirs(d, exist_ok=True)
    full, cut = os.path.join(d, "full.mp4"), os.path.join(d, "inset_cut.mp4")
    run(["ffmpeg", "-v", "error", "-y", "-i", cnt, "-an", "-c:v", "libx264", "-preset", "ultrafast", "-g", "10", "-movflags", "+faststart", full])
    data = open(full, "rb").read()
    open(cut, "wb").write(data[:int(len(data) * 0.4)])
    late = run([sys.executable, R, _json(os.path.join(d, "late.json"), dict(base, out=os.path.join(d, "o.mp4"), clips=[
        {"src": full, "in": 0.0, "out": 0.6, "inset": {"src": cut, "in": 1.6}}])), "--check"], text=True, env=env)
    early = run([sys.executable, R, _json(os.path.join(d, "early.json"), dict(base, out=os.path.join(d, "o.mp4"), clips=[
        {"src": full, "in": 0.0, "out": 0.4, "inset": {"src": cut, "in": 0.1}}])), "--check"], text=True, env=env)
    mp3, mcut = os.path.join(d, "amb.mp3"), os.path.join(d, "amb_cut.mp3")
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=330:duration=4", "-c:a", "libmp3lame", "-b:a", "128k", mp3])
    ok_mp3 = os.path.exists(mp3) and os.path.getsize(mp3) > 1000
    if ok_mp3:
        data = open(mp3, "rb").read()
        open(mcut, "wb").write(data[:int(len(data) * 0.4)])
        am = run([sys.executable, R, _json(os.path.join(d, "amb.json"), dict(base, out=os.path.join(d, "o.mp4"), ambience={"src": mcut},
                                                                             clips=[{"src": full, "in": 0.0, "out": 2.3}])), "--check"], text=True, env=env)
    check(late.returncode != 0 and "incomplete download" in late.stderr and "clips[0].inset" in late.stderr and early.returncode == 0
          and (not ok_mp3 or (am.returncode != 0 and "ambience:" in am.stderr and "incomplete download" in am.stderr)),
          "render.py --check: an inset clip or an ambience file cut short is caught where the film reads past its data (both rendered without a word before)",
          f"inset: exit {late.returncode} {' '.join(late.stderr.split())[:100]}; ambience: "
          + (f"exit {am.returncode} {' '.join(am.stderr.split())[:100]}" if ok_mp3 else "no mp3 encoder here, not tested"))


def changes_tab(ctx):
    """T1: the Changes tab of review.py."""
    work, env, check = ctx.work, ctx.env, ctx.check
    import importlib
    rv = importlib.import_module("review")
    if not hasattr(rv, "diff_lines"):
        check(False, "review.py: the Changes tab compares field by field (diff_lines)", "no such function")
        return
    a = {"out": "/jobs/a/work/deep/folder/name/that/is/long/Film-v2.mp4", "sfx_dir": "/jobs/a/kit", "lufs": -14,
         "music": {"src": "/jobs/a/work/deep/folder/track.mp3", "start": 5.9, "filter_until": 4.4}}
    b = {"out": "/jobs/b/work/another/deep/folder/name/long/Film-v2.mp4", "sfx_dir": "/jobs/b/kit", "lufs": -14,
         "music": {"src": "/jobs/b/other/track.mp3", "start": 5.97, "filter": {"until": 10.38}}}
    top = []
    for k in sorted(set(a) | set(b)):
        rv.diff_lines(k, a.get(k), b.get(k), top)
    check(len(top) == 3 and not any("/jobs" in x or "work/" in x for x in top) and any("music.start 5.9 to 5.97" in x for x in top)
          and any("music.filter" in x and "10.38" in x for x in top),
          "review.py: a path that differs only in its folder is not a change, and no folder is ever shown", f"{top}")
    o = {"burst": [{"src": "/x/a/one.jpg", "in": 0}, {"src": "/x/a/two.jpg", "in": 0}, {"src": "/x/a/three.jpg", "in": 0, "face": [0.1, 0.2, 0.3, 0.4]}],
         "frames": 4, "flash": None}
    n = {"burst": [{"src": "/y/b/one.jpg", "in": 0}, {"src": "/y/b/four.jpg", "in": 0}, {"src": "/y/b/three.jpg", "in": 0}], "frames": 4, "flash": True}
    ln = []
    for k in sorted(set(o) | set(n)):
        rv.diff_lines(k, o.get(k), n.get(k), ln)
    check(ln == ["burst[1]: four.jpg (was two.jpg)", "burst[2].face [0.1, 0.2, 0.3, 0.4] to nothing", "flash nothing to true"],
          "review.py: a changed burst is listed entry by entry and field by field, with file names", f"{ln}")
    ln = []
    rv.diff_lines("why_", "the same long sentence that runs well past forty characters and then ends in ONE", "the same long sentence that runs well past forty characters and then ends in TWO", ln)
    left, _, right = ln[0].partition(" to ")
    check(len(ln) == 1 and left.split(" ", 1)[1] != right and "ONE" in left and "TWO" in right,
          "review.py: two long values are shown around the place where they differ, never as the same cut-off text twice", ln[0])
    # and on a real page
    cnt = ctx.fx.counter()
    new = {"out": os.path.join(work, "rp_pg", "new", "page.mp4"), "look": "none", "fps": FPS, "size": [W, H], "sfx_dir": os.path.join(work, "rp_pg", "new"),
           "clips": [{"src": cnt, "in": 0.0, "out": 0.6, "why": "a"},
                     {"burst": [{"src": cnt, "in": 0.5}, {"src": cnt, "in": 1.1}], "frames": 4, "flash": True, "why": "burst: b"},
                     {"src": cnt, "in": 1.0, "out": 1.6, "why": "c"}]}
    old = json.loads(json.dumps(new))
    old.update(out=os.path.join(work, "rp_pg", "old", "page.mp4"), sfx_dir=os.path.join(work, "rp_pg", "old"))
    old["clips"][1]["burst"][1]["in"] = 1.0
    old["clips"][1].pop("flash")
    os.makedirs(os.path.join(work, "rp_pg", "new"), exist_ok=True)
    os.makedirs(os.path.join(work, "rp_pg", "old"), exist_ok=True)
    pth, err = render(new, "rp_page", work, env)
    if not pth:
        check(False, "review.py: the Changes test film renders", err)
        return
    html_ = os.path.join(work, "rp_page.html")
    r = run([sys.executable, S("review.py"), pth, new["out"], html_, "--prev", _json(os.path.join(work, "rp_page_old.json"), old)], text=True, env=env)
    page = open(html_, encoding="utf-8").read() if os.path.exists(html_) else ""
    pane = page[page.find('id="pnx"'):][:3000]
    pane = pane[:pane.find("</div></div>") if "</div></div>" in pane else len(pane)]
    check(r.returncode == 0 and "1 clip change, 0 other" in pane and "burst[1].in 1.0 to 1.1" in pane and "flash nothing to true" in pane
          and work not in pane and "rp_pg" not in pane,
          "review.py: the Changes tab of a page lists the burst's own changes and drops \"out\" and \"sfx_dir\" when only the folder moved",
          re.sub(r"<[^>]+>", " ", pane)[:240] or (r.stderr or "")[-200:])


def speech_filter(ctx):
    """The setup filter when the spoken line is part of the music file: "speech": true keeps the consonant band, the
    render's note says which band is in use, and sound_qc.py reports what the setup loses at 1.5-3 kHz."""
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt = ctx.fx.counter()
    sr = 48000
    rng = np.random.default_rng(12)
    x = rng.standard_normal(int(7.0 * sr)).astype(np.float32) * 0.08          # a flat spectrum: every band equally loud
    trk = os.path.join(work, "rp_noise.wav")
    write_wav(trk, x)
    sys.path.insert(0, HERE)
    import sound_qc as sq
    res = {}
    for k, filt in (("none", None), ("default", {"until": 4.0}), ("speech", {"until": 4.0, "speech": True})):
        m = {"src": trk, "lufs": None} if False else {"src": trk}
        if filt:
            m["filter"] = filt
        e = {"out": os.path.join(work, f"rp_sf_{k}.mp4"), "look": "none", "fps": FPS, "size": [W, H], "music": m,
             "clips": [{"src": cnt, "in": 0.0, "out": 2.0}, {"src": cnt, "in": 0.2, "out": 2.2}, {"src": cnt, "in": 0.0, "out": 2.0}]}
        pth, err = render(e, f"rp_sf_{k}", work, env)
        if not pth:
            check(False, f"sound: the {k} setup-filter film renders", err)
            return
        a = read_audio(e["out"])
        lv = lambda t0, t1: sq.db(sq.rms(sq.band(a[int(t0 * sr):int(t1 * sr)], lo=1500, hi=3000)))
        res[k] = {"rel": lv(0.5, 3.2) - lv(4.5, 6.0), "log": LOG[f"rp_sf_{k}"], "path": pth, "film": e["out"]}
    cost = {k: res[k]["rel"] - res["none"]["rel"] for k in ("default", "speech")}
    note = {k: next((l.strip() for l in res[k]["log"].splitlines() if "setup filter:" in l), "") for k in ("default", "speech")}
    check(cost["default"] < -7 and -4.5 < cost["speech"] < -1.5 and "the default band" in note["default"] and "250-1500 Hz" in note["default"]
          and "speech-safe band" in note["speech"] and "250-4000 Hz at -3 dB" in note["speech"] and "\"speech\": true" in note["default"],
          "sound: \"filter\": {\"until\": t, \"speech\": true} keeps the band the words need (250-4000 Hz at -3 dB), the default is unchanged, and the render's note says which is in use",
          f"1.5-3 kHz in the setup against no filter: default {cost['default']:+.1f} dB, speech {cost['speech']:+.1f} dB; {note['speech'][:110]}")
    said = {}
    for k in ("default", "speech"):
        r = run([sys.executable, S("sound_qc.py"), res[k]["film"], "--edl", res[k]["path"], "--drop", "4.0"], text=True, env=env)
        line = next((l.strip() for l in r.stdout.splitlines() if " setup " in l[:16] or l.strip().split()[1:2] == ["setup"]), "")
        m_ = re.search(r"setup is ([-+\d.]+) dB against the unfiltered music", line)
        said[k] = (float(m_.group(1)) if m_ else None, line)
    check(all(said[k][0] is not None and abs(said[k][0] - cost[k]) < 2.0 for k in said) and "\"speech\": true" in said["default"][1]
          and "speech-safe band" in said["speech"][1],
          "sound_qc.py: reports the 1.5-3 kHz level of the setup against the unfiltered music, so what a line inside the music file pays is visible",
          f"default {said['default'][0]} dB (measured on the films {cost['default']:+.1f}), speech {said['speech'][0]} dB ({cost['speech']:+.1f}); {said['speech'][1][:120]}")
    bad = {"out": os.path.join(work, "rp_sf_bad.mp4"), "look": "none", "music": {"src": trk, "filter": {"until": 4.0, "speech": "yes"}},
           "clips": [{"src": cnt, "in": 0.0, "out": 2.0}]}
    r = run([sys.executable, R, _json(os.path.join(work, "rp_sf_bad.json"), bad), "--check"], text=True, env=env)
    check(r.returncode != 0 and "speech must be true or false" in r.stderr, "render.py: \"speech\" in the music filter must be true or false", r.stderr[-140:])


def test(ctx):
    for part in (ramp_levels, rules_and_card, gate_fixes, title_inset, deliver_set, resolve_and_paths, changes_tab, speech_filter):
        try:
            part(ctx)
        except Exception as ex:                              # one part that stops must not hide the others
            import traceback
            tb = traceback.extract_tb(sys.exc_info()[2])
            ctx.check(False, f"repairs: {part.__name__} runs to its end", f"line {tb[-1].lineno}: {type(ex).__name__}: {str(ex)[:200]}")
