"""test_repair3.py — the smaller tool faults of round 3.

The gate's found-face rule at exactly half the named face's height, a dark found face in a frame that names
none, and the un-naming warning on every later run until the why says the box was wrong; a licence line that
names no source; deliver.py refusing an unknown "film" field and not printing "all inside the crop" for a
poster frame nobody looked at; --check saying that an ambience bed is shorter than the film, with "out" too;
the Changes tab counting a rewritten why, showing its changed part and rounding numbers; the Resolve markers
carrying the filter's level and opening time and a transition's real length; sound_qc not advising a filter
the film already has, and warning about a hit that is mostly bass
"""
import importlib, wave
from common import *
from fixtures import *

ORDER = 620
S = lambda n: os.path.join(HERE, n)


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    root = os.path.join(work, "r3")
    os.makedirs(root, exist_ok=True)

    # ---- gate: the found-face rule
    gate = importlib.import_module("gate")
    named = {"role": "face", "luma": 70, "box": [0.1, 0.1, 0.3, 0.5], "src_box": [0.1, 0.1, 0.3, 0.5]}          # 0.4 high
    half = {"role": "found", "luma": 30, "box": [0.6, 0.1, 0.7, 0.3], "src_box": [0.6, 0.1, 0.7, 0.3]}          # 0.2 high: exactly half
    under = dict(half, box=[0.6, 0.1, 0.7, 0.29])
    lone = {"role": "found", "luma": 28, "box": [0.3, 0.2, 0.6, 0.7], "src_box": [0.3, 0.2, 0.6, 0.7]}          # half the frame's height
    small = dict(lone, box=[0.3, 0.2, 0.4, 0.4])
    row = lambda fs: [{"clip": 0, "label": "clips[0]", "t": 1.0, "look": "room", "p1": 8, "p99": 200, "faces": fs}]
    b = [gate.level_blocks(row(fs), [c]) for fs, c in (([named, half], {}), ([named, under], {}), ([lone], {}), ([small], {}),
                                                         ([lone], {"face": False}))]
    check([len(x) for x in b] == [1, 0, 1, 0, 0] and "names no face" in b[2][0][2],
          "gate.py: a found face under 40 at exactly half the named face's height blocks (it slipped through on float error), and "
          "a dark found face a third of the frame high blocks when the clip names no face (not with \"face\": false)",
          f"blocks: exactly half {len(b[0])}, just under {len(b[1])}, no named face {len(b[2])}, a small one {len(b[3])}, "
          f"\"face\": false {len(b[4])}")
    c2 = {"src": "/x/a.mp4", "in": 1.0, "out": 2.0, "face": [0.1, 0.1, 0.3, 0.5], "faces": [[0.5, 0.1, 0.7, 0.5]]}
    c1 = {k: v for k, v in c2.items() if k != "faces"}
    n2 = gate.named_faces({"clips": [c2]})
    gate.lost_lifts(n2, None)
    n1 = gate.named_faces({"clips": [c1]})
    w1 = gate.lost_lifts(n1, n2)                            # the run after the un-naming
    n1b = gate.named_faces({"clips": [c1]})
    w2 = gate.lost_lifts(n1b, n1)                           # and the run after that: still said
    n1c = gate.named_faces({"clips": [dict(c1, why="second face: box was wrong, it is a poster")]})
    w3 = gate.lost_lifts(n1c, n1b)
    check(len(w1) == 1 and len(w2) == 1 and not w3,
          "gate.py: the warning that a face was un-named stays on every later run, until the clip's why says the box was wrong",
          f"run after: {len(w1)}, the run after that: {len(w2)}, with \"box was wrong\" in the why: {len(w3)}")

    # ---- rules: a licence line that names no source
    rc = importlib.import_module("rules_check")
    bad = ["none", "n/a", "no licence", "not yet cleared", "Joe says it's fine", "copyright: Drake, ripped from YouTube"]
    good = ["Epidemic Sound, Joe's subscription", "Artlist licence 12345", "bought on Bandcamp, receipt in Drive"]
    check(all(rc.lic_doubt(x) for x in bad) and not any(rc.lic_doubt(x) for x in good),
          "rules: a music licence line that names no source (none, n/a, no licence, not yet cleared, ripped, \"says it's fine\") "
          "is a doubt, and a line that names one still passes",
          "; ".join(f"{x!r}: {rc.lic_doubt(x)}" for x in bad[:4]))

    # ---- a small film for the rest
    src = os.path.join(root, "a.mp4")
    r = run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={W}x{H}:r=50", "-t", "4", "-pix_fmt", "yuv420p",
             "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", src])
    mus = os.path.join(root, "music.wav")
    write_wav(mus, (0.12 * np.random.default_rng(5).standard_normal(int(5 * 48000))).astype(np.float32))      # one level: no jump
    boom = os.path.join(root, "boom.wav")
    t = np.arange(48000) / 48000
    write_wav(boom, (0.8 * np.sin(2 * np.pi * 50 * t) * np.exp(-t * 5)).astype(np.float32))
    bed = os.path.join(root, "bed.wav")
    write_wav(bed, (0.05 * np.random.default_rng(6).standard_normal(int(12 * 48000))).astype(np.float32))
    cut = os.path.join(root, "bed-cut.wav")                  # the 12 s bed cut off after half a second of sound
    open(cut, "wb").write(open(bed, "rb").read()[:44 + 48000 * 2 * 2 // 2])
    e = {"out": os.path.join(work, "r3-film.mp4"), "look": "none", "fps": 50, "size": [W, H],
         "music": {"src": mus, "filter": {"until": 1.5}, "licence": "test noise, made here"},
         "film": {"title": "Test Night", "date": "01.01", "year": "2027"},
         "sfx": [{"src": boom, "hit": 1.5}],
         "clips": [{"src": src, "in": 0.0, "out": 1.5, "face": [0.3, 0.2, 0.5, 0.6], "why": "opens on the pattern, held"},
                   {"src": src, "in": 1.6, "out": 2.74, "trans": "whip", "face": False, "why": "second shot"},
                   {"src": src, "in": 2.8, "out": 3.6, "face": False, "why": "third shot"}]}
    ok, err = render(e, "r3-film", work, env, flags=())
    if not ok:
        check(False, "repair3: the small film renders", err)
        return

    def chk(name, e_):
        path = os.path.join(work, name + ".json")
        json.dump(e_, open(path, "w"))
        r_ = run([sys.executable, R, path, "--check"], text=True, env=env)
        return r_.returncode, r_.stdout + r_.stderr

    # ---- --check: a bed shorter than the film
    rc1, o1 = chk("r3-amb1", dict(e, ambience={"src": cut}))
    rc2, o2 = chk("r3-amb2", dict(e, ambience={"src": bed, "in": 11.5}))
    rc3, o3 = chk("r3-amb3", dict(e, ambience={"src": bed, "in": 0, "out": 1.0}))
    rc4, o4 = chk("r3-amb4", dict(e, ambience={"src": bed}))
    said = lambda o: "before the film does" in o
    check(said(o1) and said(o2) and said(o3) and not said(o4) and rc4 == 0,
          "--check: an ambience bed that gives less sound than the film is long is said before any render: a cut-short WAV, an "
          "\"in\" near the file's end, and with \"out\" given too; a bed that covers the film is not",
          next((l_.strip()[:170] for l_ in o1.split("\n") if said(l_)), "no warning for the cut-short WAV"))

    # ---- deliver.py: the "film" block and the cover's claim
    ep = os.path.join(work, "r3-film.json")
    odd = os.path.join(work, "r3-odd.json")
    json.dump(dict(e, film={"title": "Test Night", "when": "01.01"}), open(odd, "w"))
    d0 = run([sys.executable, S("deliver.py"), odd, e["out"], os.path.join(work, "r3-del0")], text=True, env=env)
    d1 = run([sys.executable, S("deliver.py"), ep, e["out"], os.path.join(work, "r3-del1"), "--poster-at", "0.3"], text=True, env=env)
    txt = d1.stdout + d1.stderr
    check(d0.returncode != 0 and "unknown field(s) when" in (d0.stdout + d0.stderr)
          and d1.returncode == 0 and "all inside the crop" not in txt and ("NOT confirmed on the poster frame" in txt or "on the poster frame itself" in txt),
          "deliver.py: an unknown field in \"film\" stops it with the allowed list, and with --poster-at away from the frame the "
          "faces were read on it looks at the poster frame itself: no face found there is a WARN, never \"all inside the crop\"",
          (d0.stdout + d0.stderr).strip()[-110:] + " | " + next((l_.strip()[:130] for l_ in txt.split("\n") if "poster frame" in l_), txt.strip()[-200:]))

    # ---- review.py: the Changes tab
    rv = importlib.import_module("review")
    out = []
    rv.diff_lines("out", 2.1399999999999997, 1.64, out)
    prev = json.loads(json.dumps(e))
    prev["clips"][0]["why"] = "opens on the pattern, held long"
    prev["clips"][1]["out"] = 2.7399999999999998 + 0.2
    pp = os.path.join(work, "r3-prev.json")
    json.dump(prev, open(pp, "w"))
    page = os.path.join(work, "r3-review.html")
    rr = run([sys.executable, S("review.py"), ep, e["out"], page, "--prev", pp], text=True, env=env)
    html = open(page, encoding="utf-8").read() if os.path.exists(page) else ""
    check(out == ["out 2.14 to 1.64"] and "Changes · 2" in html and "2 clip changes, 0 other" in html and "why rewritten: " in html
          and "held long" in html and "2.94 to 2.74" in html,
          "review.py: the Changes tab counts a rewritten why as a clip change (the tab's number is the number of lines), shows the "
          "text round the difference, and rounds numbers to three decimals",
          f"{out}; " + ("; ".join(re.findall(r"Changes · \d+|\d+ clip changes?, \d+ other|why rewritten: [^<]{0,60}", html)) or rr.stderr[-200:]))

    # ---- to_resolve.py: what the markers say
    ed = os.path.join(work, "r3.edl")
    tr = run([sys.executable, S("to_resolve.py"), ep, ed], text=True, env=env)
    edl_txt = open(ed, encoding="utf-8").read() if os.path.exists(ed) else ""
    check("at -4 dB until 1.5 s, then opens over 0.4 s" in edl_txt and "whip into this clip over 0.2 s (the default)" in edl_txt,
          "to_resolve.py: the music-filter marker carries the filter's level and opening time, and a transition marker its length",
          next((l_.strip()[:150] for l_ in edl_txt.split("\n") if "MUSIC FILTER" in l_), tr.stderr[-200:]))

    # ---- sound_qc.py: the drop's advice when the setup is filtered already, and a sub boom as the hit
    e2 = dict(e, out=os.path.join(work, "r3-film2.mp4"), music=dict(e["music"], filter={"until": 1.5, "from_hz": 60, "to_hz": 14000, "db": 0}))
    ok2, err2 = render(e2, "r3-film2", work, env, flags=())      # a filter that holds nothing back: the drop cannot jump
    sq = run([sys.executable, S("sound_qc.py"), e2["out"], "--edl", os.path.join(work, "r3-film2.json"), "--drop", "1.5"], text=True, env=env)
    so = sq.stdout + sq.stderr
    drop = next((l_ for l_ in so.split("\n") if " drop " in l_ or "drop" in l_[:20]), "")
    fxl = next((l_ for l_ in so.split("\n") if "boom.wav" in l_), "")
    check(ok2 and "WARN" in drop[:8] and "already filtered" in drop and "{\"filter\": {\"until\": <drop>}}" not in drop
          and "WARN" in fxl[:8] and "mostly bass" in fxl,
          "sound_qc.py: a weak drop behind a setup that is filtered already is not told to add the filter, and a hit with nothing "
          "above 500 Hz is a WARN that names the kit", drop.strip()[-150:] + " | " + fxl.strip()[-150:])
