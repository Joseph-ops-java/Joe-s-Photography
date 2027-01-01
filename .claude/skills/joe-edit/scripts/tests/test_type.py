"""test_type.py — type (captions.py, titles.js, fonts, titles and captions in render.py).

Run it alone with `python3 scripts/selftest.py --only type`.

  fonts      every shipped font is small, has a NOTICE entry, and the default title face is as heavy as his
  captions   (no render) a_lead / a_tail words, no one-word phrase, the half-second minimum, punctuation, wrap before
             shrink, the joe style's lines, confidence, "fix"
  joe        a rendered 1080p caption: line pitch, letter height, position, white, sentence case; kinetic still as before
  check      --check prints every caption with its time, marks unsure words, applies "fix", refuses a lost word
  glyphs     a character the face lacks is kept and the family that draws it is named; a deleted word is an error
  faces      "face" on a title and on the film; track / blur / outline and "exit" (when a browser is there)
  layout     overlapping text blocks are warned about; a reel's safe area moves text and says so
"""
from common import *
from fixtures import *

SKILL = os.path.dirname(HERE)
FONTS = os.path.join(SKILL, "fonts")


def _edl(work, name, e):
    p = os.path.join(work, name + ".json")
    json.dump(e, open(p, "w"))
    return p


def _check(work, env, name, e):
    return run([sys.executable, R, _edl(work, name, e), "--check"], text=True, env=env)


def _frame(film, t, w, h):
    """One frame as full-range RGB (h, w, 3) ints."""
    raw = run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", film, "-frames:v", "1", "-vf",
               f"scale={w}:{h}:flags=bicubic:in_range=tv:out_range=pc:out_color_matrix=bt709,format=rgb24", "-f", "rawvideo", "-"]).stdout
    return np.frombuffer(raw, np.uint8).reshape(h, w, 3).astype(int) if len(raw) == w * h * 3 else None


def _bands(mask, least=3):
    """Runs of rows that hold set pixels: [(first row, last row, first column, last column)]."""
    rows = np.where(mask.sum(1) > 1)[0]
    out, s, p = [], None, None
    for y in rows:
        if s is None:
            s = y
        elif y - p > 2:
            out.append((s, p)); s = y
        p = y
    if s is not None:
        out.append((s, p))
    res = []
    for a, b in out:
        if b - a + 1 >= least:
            cols = np.where(mask[a:b + 1].sum(0) > 0)[0]
            res.append((int(a), int(b), int(cols[0]), int(cols[-1])))
    return res


def fonts(ctx):
    check = ctx.check
    notice = open(os.path.join(FONTS, "NOTICE.txt"), encoding="utf-8").read()
    files = sorted(f for f in os.listdir(FONTS) if f.lower().endswith((".ttf", ".otf")))
    bad = [f for f in files if f not in notice or os.path.getsize(os.path.join(FONTS, f)) > 3_000_000]
    check(not bad and "Open Font License" in notice and len(files) >= 6,
          "fonts: every shipped font is under 3 MB and is named in fonts/NOTICE.txt under the Open Font License", str(bad or files))
    import render as rd
    conf = rd.Render.TYPE
    style = (rd.STYLE.get("type") or {})
    missing = [n for n, f in {**conf["faces"], **(style.get("faces") or {})}.items() if not os.path.isfile(os.path.join(FONTS, f["file"]))]
    check(not missing and os.path.isfile(os.path.join(FONTS, conf["fallback"])) and os.path.isfile(os.path.join(FONTS, conf["captions"]["font"])),
          "fonts: every face, the fallback and the caption font named in the type table are in fonts/", str(missing))
    fb = rd.ttf_info(os.path.join(FONTS, conf["fallback"]))[1] or set()
    check({0x416, 0x44F, 0x391, 0x3C9, 0xE9} <= fb, "fonts: the fallback font has Cyrillic and Greek", f"{len(fb)} characters")

    def stem(path):                                       # the stem of a capital I over its height, drawn by drawtext
        raw = run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=600x600", "-vf",
                   f"drawtext=fontfile='{path}':text='I':fontsize=400:fontcolor=white:x=200:y=100,format=gray",
                   "-frames:v", "1", "-f", "rawvideo", "-"]).stdout
        m = np.frombuffer(raw, np.uint8).reshape(600, 600) > 128
        ys, xs = np.where(m.any(1))[0], np.where(m.any(0))[0]
        return (xs[-1] - xs[0] + 1) / (ys[-1] - ys[0] + 1)
    new = stem(os.path.join(FONTS, conf["faces"][conf["face"]]["file"]))
    old = stem(os.path.join(FONTS, "BebasNeue-Regular.ttf"))
    check(0.24 <= new <= 0.30 and old < 0.18,
          "fonts: the default title face has a stem of 0.24-0.30 of its capital height (his measures 0.28; Bebas 0.15)",
          f"default {new:.3f}, Bebas {old:.3f}")


def captions_unit(ctx):
    check = ctx.check
    import captions as cp

    def W(text, t0=0.0, step=0.3, **kw):
        return [dict({"text": x, "start": round(t0 + i * step, 3), "end": round(t0 + i * step + 0.25, 3)}, **kw)
                for i, x in enumerate(text.split())]
    # the clip's picture starts at source 2.0; its sound starts 0.8 s earlier (a_lead), over the shot before
    ws = cp.load_words(W("listen up", 1.3) + W("this is it.", 2.1))
    plain = [{"src": "x", "in": 2.0, "out": 4.0, "speed": 1, "start": 5.0, "end": 7.0}]
    lead = [{"src": "x", "in": 1.2, "out": 4.0, "in0": 2.0, "out0": 4.0, "speed": 1, "start": 4.2, "end": 7.0}]
    a = " ".join(x[0] for p in cp.phrases({"x": ws}, plain) for x in p[2])
    b = cp.phrases({"x": ws}, lead)
    tb = " ".join(x[0] for p in b for x in p[2])
    check("listen" not in a and tb.startswith("listen up") and abs(b[0][0] - 4.3) < 0.01,
          "captions: words heard in a clip's a_lead are captioned, at the time they are heard", f"without: {a!r}; with: {tb!r} from {b[0][0]:.2f} s")
    two = [{"src": "x", "in": 0.0, "out": 2.0, "speed": 1, "start": 0.0, "end": 2.0},
           {"src": "x", "in": 1.2, "out": 4.0, "in0": 2.0, "out0": 4.0, "speed": 1, "start": 1.2, "end": 4.0}]
    n = sum(len(p[2]) for p in cp.phrases({"x": ws}, two))
    check(n == len(ws), "captions: a word inside one clip's picture and another's a_lead is captioned once", f"{n} of {len(ws)}")
    seg = [{"src": "x", "in": 0, "out": 30, "speed": 1, "start": 0, "end": 30}]
    got = [[x[0] for x in p[2]] for p in cp.phrases({"x": cp.load_words(W("one two three four. yes. five six seven"))}, seg, 3)]
    got2 = [[x[0] for x in p[2]] for p in cp.phrases({"x": cp.load_words(W("one two three"))}, seg, 2)]
    check(got == [["one", "two"], ["three", "four."], ["yes."], ["five", "six", "seven"]] and got2 == [["one", "two", "three"]],
          "captions: no phrase is one word long unless the sentence is", f"{got} {got2}")
    ph = cp.phrases({"x": cp.load_words([{"text": "go.", "start": 1.0, "end": 1.1}, {"text": "later", "start": 5.0, "end": 5.1}])},
                    [{"src": "x", "in": 0, "out": 1.2, "speed": 1, "start": 0, "end": 1.2},
                     {"src": "x", "in": 4.9, "out": 6, "speed": 1, "start": 1.2, "end": 2.3}], total=2.3)
    # three quick one-word sentences: the kinetic style shows each for 0.3 s (the joe style joins them), and a word
    # that starts 0.05 s before the clip's out is in no caption: both are listed so the render can warn
    quick = cp.load_words([{"text": "Yes.", "start": 0.1, "end": 0.3}, {"text": "No.", "start": 0.4, "end": 0.6},
                           {"text": "Go.", "start": 0.7, "end": 0.9}, {"text": "Bye", "start": 3.95, "end": 4.25}])
    qs = [{"src": "x", "in": 0, "out": 4.0, "speed": 1, "start": 0, "end": 4.0, "idx": 7}]
    kd = [round(b_ - a_, 2) for a_, b_, _ in cp.phrases({"x": quick}, qs)]
    jd = [round(b_ - a_, 2) for a_, b_, _, _ in cp.sentences({"x": quick}, qs)]
    lost = cp.cut_off({"x": quick}, qs)
    check(kd[:2] == [0.3, 0.3] and min(jd[:-1] or jd) >= 0.5 and [(t, i) for t, _, i in lost] == [("Bye", 7)],
          "captions: quick one-word sentences are 0.3 s each in the kinetic style and joined in the joe style; a word cut off by the clip's out is listed",
          f"kinetic {kd}, joe {jd}, cut off {lost}")
    check(abs((ph[0][1] - ph[0][0]) - 0.3) < 0.01 and ph[1][1] - ph[1][0] >= 0.5 - 1e-6,
          "captions: a caption stays up half a second, but never over the next one",
          f"{ph[0][1] - ph[0][0]:.2f} s before the next caption, {ph[1][1] - ph[1][0]:.2f} s alone")
    long_ = "SUPERCALIFRAGILISTIC EXPIALIDOCIOUS, NOW;"
    ass, _ = cp.build_ass({"x": W(long_.lower())}, seg, 960, 540, "Sans", 46, 0.84, "F2A03D", 3, measure=lambda s: len(s) * 0.5)
    ev = [l for l in ass.splitlines() if l.startswith("Dialogue")]
    check(all("\\N" in l and "\\fs" not in l for l in ev) and not any(re.search(r"[.,;](\{[^}]*\})?$", l) for l in ev),
          "captions (kinetic): a phrase too wide is set on two lines before it is shrunk, and a trailing . , ; is dropped", ev[0][-90:] if ev else "no events")
    ass, _ = cp.build_ass({"x": W("aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa b")}, seg, 960, 540, "Sans", 46, 0.84, "F2A03D", 3,
                          measure=lambda s: len(s) * 0.5)
    check("\\fs" in ass, "captions (kinetic): a line still too wide after the break is shrunk", "")
    # the joe style
    text = "But all of us have work tomorrow. That's crazy."
    words = W(text)
    caps = cp.sentences({"x": cp.load_words(words)}, seg)
    check(len(caps) == 1 and caps[0][2] == ["But all of us have work tomorrow.", "That's crazy."],
          "captions (joe): a short sentence that follows at once is the second line of the caption, in sentence case with its full stop",
          str([c[2] for c in caps]))
    words2 = W("But all of us have work tomorrow.") + W("That's crazy.", 5.0)
    caps2 = cp.sentences({"x": cp.load_words(words2)}, seg)
    check([c[2] for c in caps2] == [["But all of us have work tomorrow."], ["That's crazy."]],
          "captions (joe): after a pause the next sentence is its own caption", str([c[2] for c in caps2]))
    long2 = ("and this is a very long sentence that keeps on going, with a comma somewhere in it, and then goes on "
             "for a while longer than two lines can hold, okay")
    caps3 = cp.sentences({"x": cp.load_words(W(long2))}, seg)
    lines = [l for c in caps3 for l in c[2]]
    check(len(caps3) >= 2 and max(len(l) for l in lines) <= 42 and all(len(c[2]) <= 2 for c in caps3)
          and all(len(l.split()) > 1 for l in lines) and not lines[-1].endswith(",")
          and " ".join(lines).replace(",", "") == long2.replace(",", ""),
          "captions (joe): a long sentence becomes captions of at most two lines of about 38 characters, none of one word, no word lost",
          str([c[2] for c in caps3]))
    bal = cp.two_lines("Yeah I have work at six in the morning tomorrow bro".split(), 38)
    check(len(bal) == 2 and abs(len(bal[0]) - len(bal[1])) <= 8, "captions (joe): two lines are balanced", str(bal))
    narrow = cp.two_lines("short line here".split(), 38, fits=lambda l: len(l) <= 10)
    check(len(narrow) == 2, "captions (joe): a line the renderer measures as too wide is wrapped, whatever its character count", str(narrow))
    lw = cp.load_words({"words": [{"text": "tomorow", "start": 1200, "end": 1480, "confidence": 0.41},
                                  {"text": "bro.", "start": 1500, "end": 1800, "confidence": 0.97}]})
    check(lw[0]["confidence"] == 0.41 and abs(lw[0]["start"] - 1.2) < 1e-9, "captions: load_words keeps each word's confidence", str(lw[0]))
    fx, miss = cp.apply_fix(lw, {"Tomorow": "tomorrow", "nothing": "x", "bro": ""})
    check([w["text"] for w in fx] == ["tomorrow."] and miss == ["nothing"],
          "captions: \"fix\" replaces a word whatever its case, \"\" removes one (its full stop stays), an unused key is reported",
          f"{[w['text'] for w in fx]} unused {miss}")
    fx2, _ = cp.apply_fix(cp.load_words(W("over in out, okay")), {"over in out": "over and out"})
    check([w["text"] for w in fx2] == ["over and out,", "okay"], "captions: a \"fix\" key of several words replaces the run", str([w["text"] for w in fx2]))


def joe_render(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt = ctx.fx.counter()
    wf = os.path.join(work, "type_joe.words.json")
    text = "But all of us have work tomorrow. That's crazy."
    json.dump([{"text": x, "start": 0.3 + i * 0.1, "end": 0.38 + i * 0.1} for i, x in enumerate(text.split())], open(wf, "w"))
    base = {"look": "none", "fps": 25, "size": [1920, 1080], "captions": {"words": {cnt: wf}},
            "clips": [{"src": cnt, "in": 0.2, "out": 2.2, "nat": 1}]}
    e = dict(base, out=os.path.join(work, "type_joe.mp4"))
    path, err = render(e, "type_joe", work, env, flags=())
    fr = _frame(e["out"], 0.9, 1920, 1080) if path else None
    if fr is None:
        check(False, "captions (joe): the 1080p film with captions renders", err)
    else:
        white = (fr.min(2) > 200)
        white[:700] = False
        b = _bands(white, 20)
        coloured = int(((fr.max(2) - fr.min(2) > 70) & (fr.max(2) > 150))[700:1000].sum())
        ok = len(b) == 2
        pitch = b[1][0] - b[0][0] if ok else 0
        asc = b[0][1] - b[0][0] + 1 if ok else 0
        mid = (b[0][0] + b[1][1]) / 2 / 1080 if ok else 0
        cx = (b[0][2] + b[0][3]) / 2 if ok else 0
        wide = b[0][3] - b[0][2] + 1 if ok else 0
        check(ok and 76 <= pitch <= 83 and 42 <= asc <= 48 and 0.79 <= mid <= 0.82 and abs(cx - 960) <= 6 and 900 <= wide <= 980
              and coloured < 200,
              "captions (joe): by default two white centred lines 79 px apart at 1080p, letters 45 px tall, the block at 0.80-0.81 of "
              "the height, as measured in his film (803-847 and 882-940, 940 px wide)",
              f"bands {b}, pitch {pitch}, ascender {asc}, centre {mid:.3f}, x {cx:.0f}, width {wide}, coloured pixels {coloured}")
        check("2 phrases" not in LOG.get("type_joe", "") and "captions: 1 phrases" in LOG.get("type_joe", ""),
              "captions (joe): the render reports one caption for the two sentences", LOG.get("type_joe", "")[-200:])
    e2 = dict(base, out=os.path.join(work, "type_kin.mp4"), size=[W, H], fps=FPS, captions={"words": {cnt: wf}, "style": "kinetic"})
    path, err = render(e2, "type_kin", work, env)
    fr = _frame(e2["out"], 0.25, W, H) if path else None
    if fr is None:
        check(False, "captions (kinetic): the film renders", err)
    else:
        band = fr[int(H * 0.68):int(H * 0.9)]
        orange = int(((band[..., 0] > 180) & (band[..., 2] < 130) & (band[..., 0] - band[..., 2] > 80)).sum())
        white = int((band.min(2) > 200).sum())
        check(orange > 60 and white > 150, "captions (kinetic): \"style\": \"kinetic\" is the earlier look: capitals, the spoken word in the title colour",
              f"{orange} coloured and {white} white pixels in the caption band")


def check_output(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt = ctx.fx.counter()
    wf = os.path.join(work, "type_ck.words.json")
    json.dump({"words": [{"text": "Listen", "start": 300, "end": 500, "confidence": 0.98},
                         {"text": "up,", "start": 520, "end": 700, "confidence": 0.97},
                         {"text": "Vinsent.", "start": 720, "end": 1100, "confidence": 0.31},
                         {"text": "Over", "start": 1500, "end": 1700, "confidence": 0.99},
                         {"text": "and", "start": 1720, "end": 1800, "confidence": 0.99},
                         {"text": "out.", "start": 1820, "end": 2100, "confidence": 0.99}], "audio_duration": 4}, open(wf, "w"))
    base = {"out": os.path.join(work, "type_ck.mp4"), "look": "none", "fps": FPS, "size": [W, H],
            "clips": [{"src": cnt, "in": 1.4, "out": 2.4}, {"src": cnt, "in": 1.2, "out": 2.4, "nat": 1, "a_lead": 0.9}]}
    r = _check(work, env, "type_ck", dict(base, captions={"words": {cnt: wf}}))
    rows = [l for l in r.stdout.splitlines() if re.match(r"note: captions:\s+[\d.]+-\s*[\d.]+ s", l)]
    check(r.returncode == 0 and len(rows) == 2 and "Listen up, *Vinsent." in rows[0] and "unsure: Vinsent. 0.31" in rows[0]
          and "Over and out." in rows[1] and "will be burned in as they stand" in r.stdout
          and abs(float(re.search(r"captions:\s+([\d.]+)-", rows[0]).group(1)) - 0.1) < 0.03,
          "captions: --check prints every caption with its time (the a_lead line too) and marks the word the transcript was unsure of",
          "\n".join(rows) or (r.stderr or r.stdout)[-300:])
    r2 = _check(work, env, "type_ck2", dict(base, captions={"words": {cnt: wf}, "fix": {"vinsent": "Vincent", "nope": "x"}}))
    rows2 = [l for l in r2.stdout.splitlines() if re.match(r"note: captions:\s+[\d.]+-", l)]
    check(r2.returncode == 0 and rows2 and "Listen up, Vincent." in rows2[0] and "unsure" not in rows2[0]
          and "will be burned in as they stand" not in r2.stdout and "\"fix\" has \"nope\"" in r2.stdout,
          "captions: \"fix\" changes what is printed and burned in, clears the mark, and an unused key is warned about",
          (rows2[0] if rows2 else "") + " | " + r2.stdout[-200:])
    for name, cap, want in (("style", {"style": "loud"}, "unknown style"), ("fix", {"fix": ["a"]}, "\"fix\" must be"),
                            ("max_chars", {"max_chars": 4}, "max_chars must be")):
        r3 = _check(work, env, "type_bad_" + name, dict(base, captions=dict({"words": {cnt: wf}}, **cap)))
        check(r3.returncode != 0 and want in r3.stderr, f"captions: a bad \"{name}\" is refused at --check in one line", r3.stderr.strip()[-160:])


def glyphs(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt = ctx.fx.counter()
    base = {"out": os.path.join(work, "type_gl.mp4"), "look": "none", "fps": FPS, "size": [W, H], "clips": [{"src": cnt, "in": 0.2, "out": 1.0}]}
    e = dict(base, titles=[{"text": "ЖАРА", "start": 0, "end": 0.8}])
    r = _check(work, env, "type_gl", e)
    path, err = render(e, "type_gl", work, env)
    fr = _frame(e["out"], 0.4, W, H) if path else None
    ink = int(((fr[..., 0] > 180) & (fr[..., 2] < 140)).sum()) if fr is not None else 0
    check(r.returncode == 0 and "not in Passion One; drawn in Open Sans" in r.stdout and ink > 1500,
          "glyphs: a Cyrillic title is kept, drawn by the shipped fallback, and --check names the family that draws it",
          f"{ink} title pixels; " + (err or r.stdout[-200:]))
    odd = "\U0001FAE0"
    import render as rd
    fc = run(["fc-list", f":charset={ord(odd):x}", "file"], text=True).stdout if shutil.which("fc-list") else ""
    can = any(not re.search(r"emoji|sample|upper", l, re.I) for l in fc.splitlines())
    if can:
        print("NOTE  glyphs: this machine has a font for U+1FAE0, so the lost-word checks were not run")
        return
    r = _check(work, env, "type_gl2", dict(base, titles=[{"text": "NIGHT" + odd, "start": 0, "end": 0.8}]))
    check(r.returncode == 0 and "text: dropped" in r.stdout, "glyphs: a character no font has is dropped from inside a word, with a warning",
          (r.stderr or r.stdout)[-200:])
    r = _check(work, env, "type_gl3", dict(base, titles=[{"text": "NIGHT " + odd + odd, "start": 0, "end": 0.8}]))
    check(r.returncode != 0 and "no font here can draw" in r.stderr and "titles[0]" in r.stderr,
          "glyphs: a title that would lose a whole word is an error at --check", r.stderr.strip()[-200:])
    wf = os.path.join(work, "type_gl.words.json")
    json.dump([{"text": "yes", "start": 0.3, "end": 0.5}, {"text": odd, "start": 0.5, "end": 0.7}], open(wf, "w"))
    cap = dict(base, clips=[{"src": cnt, "in": 0.2, "out": 1.0, "nat": 1}], captions={"words": {cnt: wf}})
    r = _check(work, env, "type_gl4", cap)
    cap["captions"]["fix"] = {odd: ""}
    r2 = _check(work, env, "type_gl5", cap)
    check(r.returncode != 0 and "captions: no font here can draw" in r.stderr and r2.returncode == 0,
          "glyphs: a caption word no font can draw is an error at --check, until \"fix\" says what to show", r.stderr.strip()[-200:] + r2.stderr[-100:])


def faces(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt = ctx.fx.counter()
    base = {"look": "none", "fps": FPS, "size": [W, H], "clips": [{"src": cnt, "in": 0.2, "out": 1.6}]}
    widths = {}
    for face in (None, "bebas", "archivo"):
        t = {"text": "AFTRS", "start": 0, "end": 1.4, "pos": "left", "anim": "pop"}
        e = dict(base, out=os.path.join(work, f"type_face_{face}.mp4"), titles=[dict(t, **({"face": face} if face else {}))])
        path, err = render(e, f"type_face_{face}", work, env)
        fr = _frame(e["out"], 0.5, W, H) if path else None
        if fr is None:
            check(False, f"faces: a title in face {face} renders", err)
            return
        b = _bands(((fr[..., 0] > 180) & (fr[..., 2] < 140)), 10)
        widths[face] = (b[0][3] - b[0][2] + 1) / (b[0][1] - b[0][0] + 1) if b else 0
    check(3.0 <= widths[None] <= 3.9 and widths["bebas"] < widths[None] - 0.4 and widths["archivo"] > widths[None] + 0.8,
          "faces: the default title is his proportions (\"AFTRS\" 3.4 capital heights wide in his film); \"face\" picks another family",
          ", ".join(f"{k or 'default'} {v:.2f}" for k, v in widths.items()))
    e = dict(base, out=os.path.join(work, "type_face_top.mp4"), face="bebas", titles=[{"text": "AFTRS", "start": 0, "end": 1.4, "pos": "left", "anim": "pop"}])
    r = _check(work, env, "type_face_top", e)
    check(r.returncode == 0 and "is set in Bebas Neue" in r.stdout, "faces: a top-level \"face\" sets every title, and --check says which family", r.stdout[-200:])
    r = _check(work, env, "type_face_bad", dict(base, out=os.path.join(work, "x.mp4"), titles=[{"text": "A", "start": 0, "end": 1, "face": "comic"}]))
    check(r.returncode != 0 and "unknown face" in r.stderr and "passion" in r.stderr, "faces: an unknown face is refused with the list of faces", r.stderr.strip()[-200:])
    r = _check(work, env, "type_exit_bad", dict(base, out=os.path.join(work, "x.mp4"), titles=[{"text": "A", "start": 0, "end": 1, "exit": 1}]))
    check(r.returncode != 0 and "\"exit\" must be" in r.stderr, "faces: a bad \"exit\" is refused", r.stderr.strip()[-160:])
    ok = shutil.which("node") and run(["node", os.path.join(HERE, "titles.js"), "--check"], env=env).returncode == 0
    if not ok:
        print("NOTE  titles.js: no browser here, so track / blur / outline and \"exit\" were not drawn")
        return
    tl = [{"text": "TRACK", "start": 0, "end": 1.4, "anim": "track", "y": 0.2, "exit": True},
          {"text": "BLUR", "start": 0, "end": 1.4, "anim": "blur", "y": 0.5},
          {"text": "OUTLINE", "start": 0, "end": 1.4, "anim": "outline", "y": 0.8}]
    e = dict(base, out=os.path.join(work, "type_kin3.mp4"), titles=tl)
    path, err = render(e, "type_kin3", work, env)
    f_in, f_hold, f_out = (_frame(e["out"], t, W, H) for t in (0.16, 0.8, 1.24)) if path else (None, None, None)
    if f_in is None or f_hold is None or f_out is None:
        check(False, "titles.js: track, blur and outline render", err)
        return

    def ink(fr, y):
        band = fr[int(H * (y - 0.1)):int(H * (y + 0.1))]
        m = (band[..., 0] > 150) & (band[..., 2] < 150) & (band[..., 0] - band[..., 2] > 50)
        cols = np.where(m.sum(0) > 0)[0]
        return int(m.sum()), (int(cols[-1] - cols[0]) if len(cols) else 0)
    tr = [ink(f, 0.2) for f in (f_in, f_hold, f_out)]
    bl = [ink(f, 0.5) for f in (f_in, f_hold, f_out)]
    ol = [ink(f, 0.8) for f in (f_in, f_hold, f_out)]
    check(tr[1][0] > 300 and bl[1][0] > 300 and ol[1][0] > 300 and tr[0][1] > tr[1][1] + 6 and bl[0][0] < bl[1][0] * 0.8
          and ol[0][0] < ol[1][0] * 0.6,
          "titles.js: track starts widely spaced, blur starts soft, outline starts unfilled, and each lands as plain text",
          f"(pixels, width) in / hold / out: track {tr}, blur {bl}, outline {ol}")
    check(tr[2][1] > tr[1][1] + 6 and abs(bl[2][0] - bl[1][0]) < bl[1][0] * 0.5,
          "titles.js: \"exit\": true plays the move backwards at the end; a title without it only fades",
          f"track width hold {tr[1][1]} out {tr[2][1]}; blur pixels hold {bl[1][0]} out {bl[2][0]}")


def layout(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt = ctx.fx.counter()
    wf = os.path.join(work, "type_lay.words.json")
    json.dump([{"text": "hello", "start": 0.3, "end": 0.5}, {"text": "there", "start": 0.5, "end": 0.7}], open(wf, "w"))
    base = {"look": "none", "fps": FPS, "size": [W, H], "clips": [{"src": cnt, "in": 0.2, "out": 1.6, "nat": 1}]}
    e = dict(base, out=os.path.join(work, "type_lay.mp4"), captions={"words": {cnt: wf}},
             titles=[{"text": "LOW TITLE", "start": 0, "end": 1.2, "y": 0.8}, {"text": "HIGH", "start": 0, "end": 1.2, "pos": "left", "y": 0.2},
                     {"text": "DATE", "start": 0, "end": 1.2, "pos": "right", "y": 0.2}])
    r = _check(work, env, "type_lay", e)
    over = [l for l in r.stdout.splitlines() if "are on screen together" in l]
    check(len(over) == 1 and "LOW TITLE" in over[0] and "the caption \"hello there\"" in over[0],
          "layout: a title and a caption that share the same part of the frame at the same time are warned about; text that does not overlap is not",
          "\n".join(over) or r.stdout[-200:])
    e["titles"][0]["start"], e["titles"][0]["end"] = 1.3, 1.4
    r = _check(work, env, "type_lay2", e)
    check("are on screen together" not in r.stdout, "layout: the same boxes at different times are not an overlap", r.stdout[-200:])
    reel = {"out": os.path.join(work, "type_reel.mp4"), "look": "none", "fps": FPS, "format": "reel", "size": [270, 480],
            "clips": [{"src": cnt, "in": 0.2, "out": 1.6, "nat": 1}], "captions": {"words": {cnt: wf}, "y": 0.95},
            "titles": [{"text": "TOP", "start": 0, "end": 1.2, "y": 0.04, "anim": "pop"}]}
    r = _check(work, env, "type_reel", reel)
    moved = [l for l in r.stdout.splitlines() if l.startswith("warning: reel:")]
    path, err = render(reel, "type_reel", work, env)
    fr = _frame(reel["out"], 0.4, 270, 480) if path else None
    import render as rd
    safe = rd.STYLE["delivery"]["reel"]["safe"]
    if fr is None:
        check(False, "layout: the reel renders", err)
    else:
        tb = _bands(((fr[..., 0] > 170) & (fr[..., 2] < 150) & (fr[..., 0] - fr[..., 2] > 50))[:240], 6)
        cb = _bands((fr.min(2) > 190)[240:], 4)
        top = tb[0][0] if tb else -1
        foot = 240 + cb[-1][1] if cb else 999
        check(len(moved) == 2 and top >= 480 * safe["top"] - 2 and foot <= 480 * (1 - safe["bottom"]) + 2,
              "layout: in a reel a title and the captions outside the safe area are moved inside, and the render says so",
              f"title top at {top} (limit {480 * safe['top']:.0f}), caption foot at {foot} (limit {480 * (1 - safe['bottom']):.0f}); {len(moved)} warning(s)")
    wide = dict(reel, format="wide", size=[W, H], out=os.path.join(work, "type_wide.mp4"))
    r = _check(work, env, "type_wide", wide)
    check("warning: reel:" not in r.stdout, "layout: the safe area is applied to \"format\": \"reel\" only", r.stdout[-200:])


def test(ctx):
    for part in (fonts, captions_unit, joe_render, check_output, glyphs, faces, layout):
        part(ctx)
