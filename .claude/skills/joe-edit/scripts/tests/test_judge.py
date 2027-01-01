"""test_judge.py — judgement loop and delivery (rules_check.py, qc.py, review.py, the Resolve hand-off, sheet, gate, draft).

Empty so far: selftest.py finds this file by its name and runs test(ctx). Run it alone with
`python3 scripts/selftest.py --only judge`.

How to add a check. Inside test(ctx), build what you need in ctx.work, run the script, and say what you found:

    cnt = ctx.fx.counter()                      # a shared synthetic source (tests/fixtures.py lists them all)
    edl = {"out": os.path.join(work, "judge_a.mp4"), "look": "none", "fps": FPS, "size": [W, H],
           "clips": [{"src": cnt, "in": 0.2, "out": 0.6}]}
    path, err = render(edl, "judge_a", work, env)            # a draft; flags=() for a full render, ("--no-luts",) ...
    check(bool(path), "judge: the film renders", err)          # check(ok, "what is tested", "detail shown beside it")
    r = run([sys.executable, R, path, "--check"], text=True, env=env)
    check("warning:" not in r.stdout, "judge: nothing is warned about", r.stdout[-200:])

Rules: one check() per thing proved, worded as the behaviour ("judge: a rotated clip comes out upright"), with the
measured number in the detail. Start every name with "judge: " or the script's name. Files go in ctx.work only (it is
under TMPDIR and removed at the end; --keep leaves it). Pass env=env to every script you run, so caches and temp
files stay inside ctx.work. A source several files need goes in tests/fixtures.py; helpers in tests/common.py.
Long sections can be split into functions called from test(ctx). An exception stops this file with one FAIL and
the other files still run, so a render that fails should be a check(False, ...) and an early return, not a crash.
"""
from common import *
from fixtures import *


S = lambda n: os.path.join(HERE, n)


def _song(work):
    """A 34 s stand-in track at 120 bpm with its hit at 6 s, and the sections and beats files a real run would write."""
    trk = os.path.join(work, "j_track.wav")
    write_wav(trk, make_music(dur=34.0, loud_from=6.0))
    sec = {"duration": 34.0, "bpm": 120.0, "downbeat_guess": 0.0, "beats": [round(k * 0.5, 3) for k in range(68)],
           "sections": [{"start": 0.0, "end": 6.0, "label": "build", "energy": 0.2, "shot_s": [1.0, 2.0]},
                        {"start": 6.0, "end": 8.0, "label": "drop", "energy": 1.0, "shot_s": [0.08, 0.35]},
                        {"start": 8.0, "end": 26.0, "label": "groove", "energy": 0.9, "shot_s": [0.5, 1.5]},
                        {"start": 26.0, "end": 34.0, "label": "outro", "energy": 0.4, "shot_s": [1.5, 4.0]}],
           "drops": [6.0], "drop_details": [{"t": 6.0, "raw_t": 6.0, "stable": True}],
           "shot_band": {"intro": [1.5, 3.0], "build": [1.0, 2.0], "drop": [0.08, 0.35], "groove": [0.5, 1.5], "breakdown": [2.0, 6.0],
                         "outro": [1.5, 4.0]}, "tempo_readings": [{"bpm": 120.0}], "warnings": []}
    bts = {"bpm": 120.0, "beat_s": 0.5, "confidence": 0.9, "ambiguous": False, "beats": sec["beats"],
           "downbeats": [round(k * 2.0, 3) for k in range(17)]}
    sp, bp = os.path.join(work, "j_sec.json"), os.path.join(work, "j_beats.json")
    json.dump(sec, open(sp, "w")); json.dump(bts, open(bp, "w"))
    return trk, sp, bp


def _photos(work, n=30):
    """n small photos, each its own texture, and the photos.json selects.py would write for them."""
    d = os.path.join(work, "j_photos")
    os.makedirs(d, exist_ok=True)
    rng = np.random.default_rng(5)
    items = []
    for k in range(n):
        im = np.kron(rng.integers(50 + k, 200, (20, 30)).astype(np.uint8), np.ones((16, 16), np.uint8))
        im[96:224, 176:304] = 120 + (k * 4) % 100                                  # a flat square where the "face" is
        path = os.path.join(d, "p%02d.png" % k)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "480x320", "-i", "-", "-frames:v", "1", path],
                       input=im.tobytes())
        wide = k % 5 == 4
        items.append({"src": path, "name": "p%02d.png" % k, "rank": k + 1, "score": round(2.0 - k * 0.04, 2), "pose": "front",
                      "orientation": "landscape", "size": [480, 320], "faces": 0 if wide else 1, "face": None if wide else [0.37, 0.3, 0.63, 0.7],
                      "face_h": 0 if wide else 0.4, "face_luma": 0 if wide else 90, "scale": "wide" if wide else "close",
                      "flags": ["calm"] if wide else [], "people": ["P%d" % (k % 6)]})
    pj = os.path.join(d, "photos.json")
    json.dump({"photos": items, "people": [], "spread": [x["name"] for x in items]}, open(pj, "w"))
    return pj


def _rules(edl_path, sp, bp=None, extra=()):
    r = run([sys.executable, S("rules_check.py"), edl_path, "--sections", sp, *(("--beats", bp) if bp else ()), *extra, "--json"], text=True)
    try:
        j = json.loads(r.stdout)
    except ValueError:
        return {}, r
    return {c["id"]: c for c in j.get("checks", []) if isinstance(c, dict)}, r


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt = ctx.fx.counter()
    trk, sp, bp = _song(work)
    pj = _photos(work)

    # ---- 7.5 draft.py: a first draft from sections + beats + selects has no FAIL, and says it is a draft
    dp = os.path.join(work, "j_draft.json")
    r = run([sys.executable, S("draft.py"), sp, bp, pj, "--track", trk, "--out", dp, "--len", "24", "--look", "none"], text=True, env=env)
    ok = r.returncode == 0 and os.path.exists(dp)
    check(ok, "draft.py: writes an edit list from sections, beats and photo selects", (r.stderr or r.stdout)[-300:])
    if not ok:
        return
    d = json.load(open(dp))
    brief = json.load(open(os.path.join(work, "brief.json"))) if os.path.exists(os.path.join(work, "brief.json")) else {}
    ck, rr = _rules(dp, sp, bp, ("--selects", pj))
    fails = [k for k, c in ck.items() if c["status"] == "FAIL"]
    check(ck and not fails, "draft.py: the draft has no rules FAIL", f"{fails} {(rr.stderr or '')[-200:]}")
    whys = [c.get("why", "") for c in d["clips"]]
    shots = [w for w in whys if not w.startswith(("hole:", "endcard:"))]
    check(shots and all(w.startswith("DRAFT:") or w.startswith("burst: DRAFT") or "DRAFT:" in w[:16] for w in shots)
          and ck.get("0.draft", {}).get("status") == "WARN",
          "draft.py: every shot's why starts DRAFT: and rules_check.py warns while any remain (0.draft)",
          f"{[w[:20] for w in shots if 'DRAFT:' not in w[:16]]} {ck.get('0.draft', {}).get('status')}")
    bur = [c for c in d["clips"] if "burst" in c]
    hole = [c for c in d["clips"] if "black" in c and str(c.get("why", "")).startswith("hole:")]
    check(brief.get("whole_beats") is True and len(bur) == 1 and bur[0]["frames"] == round(0.5 / 4 * 25) and len(hole) == 1
          and d["music"].get("mute") and "filter_until" not in d["music"]
          and abs(float((d["music"].get("filter") or {}).get("until", -1)) - brief.get("drop_on_timeline", -9)) < 0.03
          and (brief.get("drops") or [{}])[0].get("t") == brief.get("drop_on_timeline"),
          "draft.py: whole-beat slots when the tempo readings agree, burst frames = beat/4 x fps, one hole muted in the music, "
          "\"filter\": {\"until\": drop} (not the old \"filter_until\") and the brief's first drop is its drop_on_timeline",
          f"whole_beats {brief.get('whole_beats')}, burst frames {[b['frames'] for b in bur]}, holes {len(hole)}")
    dr = (brief.get("drops") or [{}])[0]
    check("ramp_candidate" in dr and "whip_pair" in dr and ck.get("1.end-bar", {}).get("status") == "PASS"
          and ck.get("1.slow-passage", {}).get("status") == "PASS",
          "draft.py: names a ramp candidate and a whip pair per drop (or says none), ends the picture on a bar line, holds one quiet shot",
          f"{list(dr)} end-bar {ck.get('1.end-bar', {}).get('status')} slow {ck.get('1.slow-passage', {}).get('status')}: {ck.get('1.slow-passage', {}).get('detail', '')[:120]}")
    amb = os.path.join(work, "j_beats_amb.json")
    json.dump(dict(json.load(open(bp)), ambiguous=True), open(amb, "w"))
    r2 = run([sys.executable, S("draft.py"), sp, amb, pj, "--track", trk, "--out", os.path.join(work, "amb", "d.json"), "--len", "24"], text=True, env=env) \
        if not os.makedirs(os.path.join(work, "amb"), exist_ok=True) else None
    b2 = json.load(open(os.path.join(work, "amb", "brief.json"))) if r2 and r2.returncode == 0 else {}
    check(b2.get("whole_beats") is False and any("do not agree" in n for n in b2.get("notes", [])),
          "draft.py: an unsure tempo gives slots in seconds and a note, not whole beats", (r2.stderr if r2 else "")[-200:])

    # ---- 7.1 rules_check.py: a repeated shot fails unless it is a callback; licence, hook, length, flicker, end bar
    clean = json.loads(json.dumps(d))
    for c in clean["clips"]:
        if "DRAFT:" in str(c.get("why", ""))[:16]:
            c["why"] = c["why"].replace("DRAFT: ", "chosen by hand, ", 1).replace("DRAFT:", "chosen by hand,", 1)
    clean["music"]["_licence"] = "test track made by the self-test"
    clean["music"].pop("fade_out", None)                       # with a fade the end need not sit on a bar line
    cp = os.path.join(work, "j_clean.json")
    json.dump(clean, open(cp, "w"))
    ck, _ = _rules(cp, sp, bp)
    check(ck.get("0.repeat", {}).get("status") == "PASS" and not ck["0.repeat"].get("offenders") and ck.get("0.draft", {}).get("status") in (None, "PASS")
          and ck.get("2.licence", {}).get("status") == "PASS" and ck.get("1.end-bar", {}).get("status") == "PASS",
          "rules_check.py: a clean edit list has 0 repeats, no DRAFT why, a recorded licence and a picture that ends on a bar line",
          str({k: ck.get(k, {}).get("status") for k in ("0.repeat", "0.draft", "2.licence", "1.end-bar")}))
    stills = [i for i, c in enumerate(clean["clips"]) if "src" in c]
    rep_ = json.loads(json.dumps(clean))
    rep_["clips"][stills[4]]["src"] = rep_["clips"][stills[2]]["src"]
    rp = os.path.join(work, "j_repeat.json")
    json.dump(rep_, open(rp, "w"))
    ck, _ = _rules(rp, sp, bp)
    hit = [o.get("clip") for o in ck.get("0.repeat", {}).get("offenders") or []]
    rep_["clips"][stills[4]]["why"] = "callback: the same photo again, on purpose"
    json.dump(rep_, open(rp, "w"))
    ck2, _ = _rules(rp, sp, bp)
    check(ck.get("0.repeat", {}).get("status") == "FAIL" and stills[4] in hit and ck2.get("0.repeat", {}).get("status") == "PASS",
          "rules_check.py: the same shot twice is a FAIL naming the clip, and passes when its why starts callback:",
          f"{ck.get('0.repeat', {}).get('status')} {hit} then {ck2.get('0.repeat', {}).get('status')}")
    bad = json.loads(json.dumps(clean))
    del bad["music"]["_licence"]
    bad["clips"][stills[0]]["face"] = False
    bad["clips"][stills[3]]["why"] = "ok"
    last = max(i for i in stills if "signoff" not in bad["clips"][i])
    bad["clips"][last]["out"] = round(bad["clips"][last]["out"] + 0.24, 3)
    bp_ = os.path.join(work, "j_bad.json")
    json.dump(bad, open(bp_, "w"))
    ck, _ = _rules(bp_, sp, bp)
    got = {k: ck.get(k, {}).get("status") for k in ("2.licence", "2.hook", "0.why", "1.end-bar")}
    check(all(v == "WARN" for v in got.values()),
          "rules_check.py: WARNs for no licence, an opening shot without a face, a two-letter why, and a picture ending 6 frames off the bar", str(got))
    fl = {"out": "f.mp4", "look": "none", "fps": FPS, "size": [W, H], "clips":
          [x for k in range(8) for x in ({"src": cnt, "in": 0.1 * k, "out": 0.1 * k + 0.08, "why": "strobe: picture %d" % k},
                                         {"black": 0.06, "why": "strobe: black"})] + [{"src": cnt, "in": 1.0, "out": 2.2, "why": "after the run"}]}
    fp = os.path.join(work, "j_flicker.json")
    json.dump(fl, open(fp, "w"))
    ck, _ = _rules(fp, sp)
    ck3, _ = _rules(cp, sp, bp)
    check(ck.get("3.flicker", {}).get("status") == "WARN" and ck3.get("3.flicker", {}).get("status") == "PASS",
          "rules_check.py: more than 3 light/dark alternations a second is a WARN (3.flicker); the clean film passes",
          f"{ck.get('3.flicker', {}).get('detail', '')[:140]}")
    long_ = json.loads(json.dumps(clean)); long_["_cut"] = "long"
    short = json.loads(json.dumps(clean))
    short["clips"] = short["clips"][:6] + short["clips"][-1:]
    lp, shp = os.path.join(work, "j_long.json"), os.path.join(work, "j_short.json")
    json.dump(long_, open(lp, "w")); json.dump(short, open(shp, "w"))
    a_, _ = _rules(shp, sp)
    short["_cut"] = "long"; json.dump(short, open(shp, "w"))
    b_, _ = _rules(shp, sp)
    check(a_.get("0.length", {}).get("status") == "WARN" and b_.get("0.length", {}).get("status") == "PASS",
          "rules_check.py: a cut outside 20-35 s warns unless the edit list says \"_cut\": \"long\"",
          f"{a_.get('0.length', {}).get('status')} {b_.get('0.length', {}).get('status')}")

    # ---- 7.4 / 7.3 gate.py and sheet.py on the draft, then on the edit list made one's own
    d["size"] = [480, 320]
    d["out"] = os.path.join(work, "j_film.mp4")
    gp = os.path.join(work, "j_gate.json")
    json.dump(d, open(gp, "w"))
    gd = os.path.join(work, "j_gate")
    g1 = run([sys.executable, S("gate.py"), gp, "--sections", sp, "--beats", bp, "--selects", pj, "--out", gd], text=True, env=env)
    gj = json.load(open(os.path.join(gd, "gate.json"))) if os.path.exists(os.path.join(gd, "gate.json")) else {}
    kinds = sorted({b.get("kind") for b in gj.get("blocking", [])})
    check(g1.returncode == 1 and gj.get("verdict") == "BLOCKED" and "draft-why" in kinds and len(gj.get("steps", {})) == 8 and gj.get("round") == 1,
          "gate.py: runs its 8 steps, writes gate.json and BLOCKS an edit list whose whys still say DRAFT:",
          f"exit {g1.returncode} {gj.get('verdict')} {kinds} {(g1.stderr or g1.stdout)[-300:]}")
    sj = json.load(open(os.path.join(gd, "sheet", "sheet.json"))) if os.path.exists(os.path.join(gd, "sheet", "sheet.json")) else {}
    pages = [f for f in os.listdir(os.path.join(gd, "sheet")) if f.startswith("cut-") and f.endswith(".jpg")] if sj else []
    nseg = len(json.loads(run([sys.executable, R, gp, "--plan"], text=True, env=env).stdout or '{"segments": []}')["segments"])
    check(sj and sj.get("segments") == nseg == sj.get("segments_with_tiles") and len(pages) == len(sj.get("pages", [])) >= 1
          and all(os.path.getsize(os.path.join(gd, "sheet", f)) > 5000 for f in pages),
          "sheet.py: every segment of the plan has its tiles on a per-cut page, with the levels beside it",
          f"{sj.get('segments_with_tiles')} of {nseg} on {len(pages)} page(s)")
    film = gj.get("film") or ""
    mine = json.loads(json.dumps(clean)); mine["size"] = [480, 320]; mine["out"] = d["out"]
    mine["music"]["fade_out"] = d["music"].get("fade_out", 1.6)
    x_, y_ = mine["clips"][stills[8]], mine["clips"][stills[9]]
    x_["src"], y_["src"] = y_["src"], x_["src"]                 # a real change to two shots, besides the rewritten whys
    json.dump(mine, open(gp, "w"))
    g2 = run([sys.executable, S("gate.py"), gp, "--sections", sp, "--beats", bp, "--selects", pj, "--out", gd,
              "--weak", "clips[2]: test weakness one", "--weak", "clips[5]: two", "--weak", "clips[9]: three"], text=True, env=env)
    gj2 = json.load(open(os.path.join(gd, "gate.json")))
    kinds2 = sorted({b.get("kind") for b in gj2.get("blocking", [])})
    # the run blocked by DRAFT: whys was not a round (nobody had chosen a shot yet): this second run is round 1
    first_counted = gj.get("counted") is True
    check(gj2.get("run") == 2 and gj2.get("round") == (2 if first_counted else 1) and gj2.get("counted") is True
          and (first_counted or "not counted" in g1.stdout) and "draft-why" not in kinds2 and len(gj2.get("weaknesses", [])) == 3
          and gj2.get("changed_clips") and gj2.get("verdict") in ("REVISE", "BLOCKED"),
          "gate.py: the second run counts the changed clips, keeps the three weaknesses and no longer blocks on DRAFT whys; the run the DRAFT whys blocked was not a round",
          f"round {gj2.get('round')} {gj2.get('verdict')} {kinds2} {[b.get('text', '')[:90] for b in gj2.get('blocking', [])][:3]}")
    g3 = run([sys.executable, S("gate.py"), gp, "--sections", sp, "--beats", bp, "--selects", pj, "--out", gd], text=True, env=env)
    gj3 = json.load(open(os.path.join(gd, "gate.json")))
    if gj2.get("verdict") == "REVISE":
        check(g3.returncode == 0 and gj3.get("verdict") == "STOP" and "STOP" in g3.stdout and gj3.get("round") == gj2.get("round"),
              "gate.py: an edit list gated clean and not changed since answers STOP without another round",
              f"{gj3.get('verdict')} round {gj3.get('round')} {g3.stdout[-200:]}")
    else:
        while gj3.get("round", 9) < 3:                           # on to the third judged round
            g3 = run([sys.executable, S("gate.py"), gp, "--sections", sp, "--beats", bp, "--selects", pj, "--out", gd], text=True, env=env)
            gj3 = json.load(open(os.path.join(gd, "gate.json")))
        check(gj3.get("round") == 3 and gj3.get("verdict") == "STOP-BLOCKED" and g3.returncode == 1,
              "gate.py: round 3 with something still blocking answers STOP-BLOCKED",
              f"{gj3.get('verdict')} round {gj3.get('round')}")

    # ---- 7.8 qc.py: flicker on every film, freeze only inside moving video shots
    draft_film = film if film and os.path.exists(film) else os.path.splitext(d["out"])[0] + ".draft.mp4"
    q = run([sys.executable, S("qc.py"), draft_film, "--draft", "--edl", gp, "--json"], text=True, env=env)
    try:
        qj = json.loads(q.stdout)
    except ValueError:
        qj = {}
    txt = json.dumps(qj)
    check("flicker_per_s" in txt and "freeze" in txt and not any("freeze" in json.dumps(x) and "WARN" in json.dumps(x) for x in (qj.get("checks") or [])),
          "qc.py --edl: a photo film gives no freeze hit (photos stand still on purpose) and a flicker figure", (q.stderr or q.stdout)[-300:])
    still = np.full((H, W), 90, np.uint8); still[100:300, 200:500] = 180
    frz = os.path.join(work, "j_frozen.mov")
    make_frames(frz, [still] * 60)
    fe = {"out": os.path.join(work, "j_frz.mp4"), "look": "none", "fps": FPS, "size": [W, H],
          "clips": [{"src": cnt, "in": 0.2, "out": 1.2, "why": "moving counter"}, {"src": frz, "in": 0.0, "out": 1.0, "why": "a source that froze"}]}
    fpth, err = render(fe, "j_frz", work, env)
    if fpth:
        q = run([sys.executable, S("qc.py"), fe["out"], "--draft", "--edl", fpth], text=True, env=env)
        ln = [l for l in q.stdout.splitlines() if "freeze" in l[:20]]
        check(ln and ln[0].startswith("WARN") and "clips[1]" in ln[0] and "clips[0]" not in ln[0],
              "qc.py --edl: a still picture inside a video shot is a WARN naming that clip only", (ln or [q.stdout[-200:]])[0][:200])
    else:
        check(False, "qc.py --edl: the frozen test film renders", err)
    blink = os.path.join(work, "j_blink.mov")
    make_frames(blink, [np.full((H, W), 200 if (k // 4) % 2 else 30, np.uint8) for k in range(100)])
    q = run([sys.executable, S("qc.py"), blink, "--draft"], text=True, env=env)
    ln = [l for l in q.stdout.splitlines() if "flicker" in l[:20]]
    check(ln and ln[0].startswith("WARN") and "photosensitivity" in ln[0],
          "qc.py: a picture alternating light and dark 6 times a second is a flicker WARN", (ln or [q.stdout[-200:]])[0][:160])

    # ---- 7.6 / 7.7 review.py: beats, click, the question, notes, changes
    page, plain = os.path.join(work, "j_rev.html"), os.path.join(work, "j_rev0.html")
    a = run([sys.executable, S("review.py"), gp, draft_film, page, "--sections", sp, "--beats", bp, "--prev", rp], text=True, env=env)
    b = run([sys.executable, S("review.py"), gp, draft_film, plain], text=True, env=env)
    hp = open(page, encoding="utf-8").read() if os.path.exists(page) else ""
    h0 = open(plain, encoding="utf-8").read() if os.path.exists(plain) else ""
    check(a.returncode == 0 and 'id="clk"' in hp and 'aria-pressed="false"' in hp.split('id="clk"')[1][:400] and 'class="bt b1"' in hp
          and 'id="bq"' in hp and 'id="tbx"' in hp and "callback" not in h0 and 'id="nt"' in hp and "<span>Mix</span>" in hp,
          "review.py --beats --prev: beat ticks, bar-one marks, a Click button that starts off, the question, a Changes tab, Notes, A1 named Mix",
          (a.stderr or "")[-300:])
    check(b.returncode == 0 and 'id="clk"' not in h0 and 'id="bq"' not in h0 and 'id="tbx"' not in h0 and 'id="nt"' in h0,
          "review.py: without --beats and --prev the page has no click, question or Changes tab, and still has Notes", (b.stderr or "")[-300:])
    npm = run(["npm", "root", "-g"], text=True).stdout.strip() if shutil.which("npm") and shutil.which("node") else ""
    nenv = dict(env, NODE_PATH=npm)
    if npm and run(["node", "-e", "require('playwright')"], env=nenv).returncode == 0:
        js = os.path.join(work, "j_rev.js")
        open(js, "w").write("""
const { chromium } = require('playwright');
(async () => {
  const b = await chromium.launch();
  const c = await b.newContext({viewport: {width: 390, height: 760}, hasTouch: true, isMobile: true});
  const p = await c.newPage(); const errs = []; p.on('pageerror', e => errs.push(String(e)));
  await p.goto('file://' + process.argv[2]); await p.waitForTimeout(500);
  const r = await p.evaluate(() => { const q = i => document.getElementById(i).getBoundingClientRect();
    return {plan: window.__clkPlan(1.0, 10.0, 1, 0), plan2: window.__clkPlan(1.0, 10.0, 2, 0),
            btn: ['play', 'prev', 'next', 'mute', 'clk'].map(i => [Math.round(q(i).width), Math.round(q(i).height)]), wide: document.documentElement.scrollWidth}; });
  const el = await p.$('#v1 .clip[data-i="4"]'); const bx = await el.boundingBox();
  r.f = await el.evaluate(e => +e.dataset.i);
  await p.touchscreen.tap(bx.x + bx.width / 2, bx.y + bx.height / 2); await p.waitForTimeout(150);
  r.it = await p.evaluate(() => [document.getElementById('it').textContent, document.querySelectorAll('.clip.sel').length, document.getElementById('tcb').textContent]);
  await p.click('#nad2'); await p.click('#bq button[data-a="half"]'); await p.click('#tbn');
  r.notes = await p.evaluate(() => document.getElementById('nt').value);
  r.errs = errs; console.log(JSON.stringify(r)); await b.close();
})();
""")
        pr = run(["node", js, page], text=True, env=nenv, timeout=120)
        try:
            pj_ = json.loads(pr.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            pj_ = {}
        plan = pj_.get("plan") or []
        check(len(plan) == 1 and abs(plan[0][0] - 1.0) < 1e-6 and abs(plan[0][1] - 10.0) < 1e-6 and plan[0][2] is False
              and [round(x[1], 3) for x in pj_.get("plan2") or []] == [10.0],
              "review.py: the click schedules each beat of the next quarter second at its own time on the audio clock (beat 1.0 s at film 1.0 s)",
              f"{plan} {pj_.get('plan2')} {pr.stderr[-200:]}")
        check(pj_.get("it", ["", 0, ""])[0].startswith("Cut 5 of") and pj_["it"][1] == 1 and pj_["it"][2] != "00:00:00:00"
              and all(w >= 40 and h >= 40 for w, h in pj_.get("btn", [[0, 0]])) and pj_.get("wide", 999) <= 390 and not pj_.get("errs"),
              "review.py: on a 390 px phone one tap on a clip selects it and moves the playhead; transport buttons are 40 px or more",
              f"{pj_.get('it')} {pj_.get('btn')} {pj_.get('errs')}")
        nt = pj_.get("notes", "")
        check(re.match(r"clips\[\d+\] \d\d:\d\d:\d\d:\d\d ", nt or "") and "beats.py <track> --shift-half" in nt,
              "review.py: Note starts a line with the clip and timecode; the hearing answer writes the command it maps to", nt[:160])
    else:
        check(True, "review.py: click schedule and touch checks skipped (no Node + Playwright here)")

    # ---- 7.11 Resolve hand-off
    re_ = {"out": os.path.join(work, "j_res.mp4"), "look": "none", "fps": FPS, "size": [W, H], "music": {"src": trk, "start": 1.0},
           "sfx": [{"src": ctx.fx.tone(), "at": 0.5}],
           "clips": [{"src": cnt, "in": 0.2, "out": 1.0, "why": "plain"}, {"src": cnt, "in": 0.2, "out": 0.7, "speed": 0.5, "why": "slowed"},
                     {"src": cnt, "in": 1.0, "out": 1.6, "freeze": 0.4, "why": "ends on a hold"}, {"src": cnt, "in": 1.2, "out": 2.0, "nat": 1, "why": "spoken"}]}
    rp2 = os.path.join(work, "j_res.json")
    json.dump(re_, open(rp2, "w"))
    eo, lo = os.path.join(work, "j_res.edl"), os.path.join(work, "j_res.lua")
    a = run([sys.executable, S("to_resolve.py"), rp2, eo], text=True, env=env)
    b = run([sys.executable, S("to_resolve_lua.py"), rp2, lo], text=True, env=env)
    et = open(eo).read() if os.path.exists(eo) else ""
    nums = re.findall(r"^(\d{3})  AX", et, re.M)
    check(a.returncode == 0 and "M2   AX       025.0 " in et and "M2   AX       000.0 " in et and nums == ["%03d" % k for k in range(1, 6)],
          "to_resolve.py: half speed is written 025.0, and the freeze is its own numbered event (5 events for 4 clips)", f"{nums} {(a.stderr or '')[-200:]}")
    lt = open(lo).read() if os.path.exists(lo) else ""
    check(b.returncode == 0 and lt.count("pic=true") == 3 and lt.count("pic=false") == 1 and "info.mediaType = 1" in lt and "mediaType = 2" in lt
          and 'file="j_track.wav"' in lt and "track=2" in lt and "BUILD CHECK" in lt and lt.count("pcall(") >= 3
          and lt.count("(") == lt.count(")") and lt.count("{") == lt.count("}"),
          "to_resolve_lua.py: picture only for clips without their own sound, music and effects on audio tracks inside pcall, a build check printed",
          (b.stderr or "")[-200:])
    dfs = os.path.join(work, "j_df.mov")
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30000/1001:d=1", "-timecode", "01:00:00;00", "-c:v", "libx264", "-preset", "ultrafast", dfs])
    de = {"out": os.path.join(work, "j_df.mp4"), "look": "none", "clips": [{"src": dfs, "in": 0.1, "out": 0.8, "why": "drop-frame source"}]}
    dj = os.path.join(work, "j_df.json")
    json.dump(de, open(dj, "w"))
    a = run([sys.executable, S("to_resolve.py"), dj, os.path.join(work, "j_df.edl")], text=True, env=env)
    check(a.returncode != 0 and "drop-frame" in a.stderr and not os.path.exists(os.path.join(work, "j_df.edl")),
          "to_resolve.py: a source with drop-frame timecode stops the export with one line", (a.stderr or a.stdout)[-200:])

    # ---- 7.9 the delivery set
    dd = os.path.join(work, "j_deliver")
    a = run([sys.executable, S("deliver.py"), gp, draft_film, dd, "--sections", sp], text=True, env=env)
    check(a.returncode != 0 and "draft" in a.stderr and not os.path.exists(dd), "deliver.py: refuses a draft render", (a.stderr or "")[-160:])
    fin = os.path.join(work, "Test Night.mp4")
    shutil.copyfile(draft_film, fin)
    before = set(os.listdir(os.path.dirname(HERE)))
    a = run([sys.executable, S("deliver.py"), gp, fin, dd, "--sections", sp, "--year", "2026"], text=True, env=env)
    names = sorted(os.listdir(dd)) if os.path.isdir(dd) else []
    want = ["test-night-cover-3x4.jpg", "test-night-preview.mp4", "test-night.jpg", "test-night.mp4", "test-night.post.txt"]
    pv = probe_stream(os.path.join(dd, "test-night-preview.mp4"), "width,height,duration") if names == want else {}
    cv = probe_stream(os.path.join(dd, "test-night-cover-3x4.jpg"), "width,height") if names == want else {}
    post = open(os.path.join(dd, "test-night.post.txt")).read() if names == want else ""
    check(a.returncode == 0 and names == want and 'preview: "film/test-night-preview.mp4", video: "film/test-night.mp4"' in a.stdout
          and 'poster: "web/film/test-night.jpg"' in a.stdout and "window.FILMS" in a.stdout and set(os.listdir(os.path.dirname(HERE))) == before,
          "deliver.py: writes the site file, preview, poster, cover and post text into its folder and prints the film-list line; the skill folder is untouched",
          f"{names} {(a.stderr or '')[-200:]}")
    check(pv and int(pv.get("width", 0)) == 960 and abs(float(pv.get("duration", 0)) - 6.0) < 0.15 and cv
          and abs(int(cv["width"]) * 4 - int(cv["height"]) * 3) <= 8 and "Licence: test track" in post and "6.0 s from 6.00 s (the first drop" in a.stdout,
          "deliver.py: the preview is 6 s from the drop at 960 px wide, the cover is 3:4, the post text carries the licence",
          f"{pv} {cv} {a.stdout[:300]}")
    repairs(ctx, clean, stills, sp, bp, pj, trk, d)


def repairs(ctx, clean, stills, sp, bp, pj, trk, d):
    """Round 2 repairs: what the gate and the rules missed, each reproduced here."""
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt = ctx.fx.counter()
    J = lambda o: json.loads(json.dumps(o))

    # ---- the new devices are counted: zoom with the whips, the look effects and a letterbox as texture devices
    dv = J(clean)
    dv["clips"][stills[3]]["trans"] = "zoom"; dv["clips"][stills[6]]["trans"] = "zoom"
    dv["clips"][stills[4]]["fx"] = "trails"; dv["clips"][stills[7]]["fx"] = ["rgb"]
    dv["letterbox"] = 2.39
    dvp = os.path.join(work, "j_devices.json")
    json.dump(dv, open(dvp, "w"))
    ck, _ = _rules(dvp, sp, bp)
    base_ck, _ = _rules(os.path.join(work, "j_clean.json"), sp, bp)
    det = ck.get("6.texture", {}).get("detail", "")
    check(ck.get("3.whip", {}).get("status") == "FAIL" and "2 whip" in ck["3.whip"].get("detail", "") and ck.get("6.texture", {}).get("status") == "FAIL"
          and all(k in det for k in ("trails", "rgb", "letterbox")) and base_ck.get("3.whip", {}).get("status") == "PASS"
          and base_ck.get("6.texture", {}).get("status") == "PASS",
          "rules_check.py: two zoom transitions break the one-whip cap, and trails + rgb + a letterbox are three texture devices (rule 6 FAIL)",
          f"3.whip {ck.get('3.whip', {}).get('status')}: {ck.get('3.whip', {}).get('detail', '')[:80]}; 6.texture {ck.get('6.texture', {}).get('status')}: {det[:120]}")

    # ---- "filter": {"until": t} is read as the old "filter_until" is
    old, new = J(clean), J(clean)
    fu = (old["music"].pop("filter", None) or {}).get("until", old["music"].get("filter_until"))      # draft.py writes "filter" now
    old["music"]["filter_until"] = fu
    new["music"].pop("filter_until", None)
    new["music"]["filter"] = {"until": fu}
    op, np_ = os.path.join(work, "j_fold.json"), os.path.join(work, "j_fnew.json")
    json.dump(old, open(op, "w")); json.dump(new, open(np_, "w"))
    a_, _ = _rules(op, sp, bp)
    b_, _ = _rules(np_, sp, bp)
    nos = run([sys.executable, S("rules_check.py"), np_, "--json"], text=True)
    try:
        src_ = json.loads(nos.stdout).get("drop_source") or nos.stdout
    except ValueError:
        src_ = nos.stdout
    check(fu is not None and a_.get("2.setup", {}).get("status") == b_.get("2.setup", {}).get("status")
          and "music filtered until" in b_.get("2.setup", {}).get("detail", "") and "no filter" not in b_.get("2.setup", {}).get("detail", "")
          and "music.filter.until" in str(src_),
          "rules_check.py: \"music\": {\"filter\": {\"until\": t}} counts as the setup filter and gives the drop, as \"filter_until\" does",
          f"old {a_.get('2.setup', {}).get('status')}, new {b_.get('2.setup', {}).get('status')}: {b_.get('2.setup', {}).get('detail', '')[:150]}")

    # ---- near-identical photos side by side: the draft avoids them, the rules warn
    shots = [os.path.basename(c["src"]) for c in d["clips"] if "src" in c]
    num = lambda n: int(re.sub(r"\D", "", n) or 0)
    close = [(a, b) for i, a in enumerate(shots) for b in shots[i + 1:i + 3] if abs(num(a) - num(b)) <= 2]
    check(not close, "draft.py: no two photos taken within two frames of each other land up to two slots apart",
          f"{len(shots)} shots; pairs too close: {close[:4]}")
    ph = json.load(open(pj))
    a_name, b_name = (os.path.basename(clean["clips"][stills[k]]["src"]) for k in (2, 3))
    for it in ph["photos"]:
        if it["name"] in (a_name, b_name):
            it["series"] = [a_name, b_name]
    pj2 = os.path.join(work, "j_series.json")
    json.dump(ph, open(pj2, "w"))
    ck, _ = _rules(os.path.join(work, "j_clean.json"), sp, bp, ("--selects", pj2))
    ck0, _ = _rules(os.path.join(work, "j_clean.json"), sp, bp, ("--selects", pj))
    check(ck.get("0.series", {}).get("status") == "WARN" and stills[3] in [o.get("clip") for o in ck["0.series"].get("offenders") or []]
          and ck0.get("0.series", {}).get("status") == "PASS",
          "rules_check.py: two photos of one series in neighbouring shots are a WARN naming the second (0.series)",
          f"{ck.get('0.series', {}).get('status')} {ck.get('0.series', {}).get('detail', '')[:120]}; without a series: {ck0.get('0.series', {}).get('status')}")

    # ---- draft.py stops when the selects' sources cannot be found
    lost = J(ph)
    for it in lost["photos"]:
        it["src"] = os.path.join("gone", it["name"])
    lp = os.path.join(work, "j_lost", "photos.json")
    os.makedirs(os.path.dirname(lp), exist_ok=True)
    json.dump(lost, open(lp, "w"))
    lo = os.path.join(work, "j_lost", "draft.json")
    r = run([sys.executable, S("draft.py"), sp, bp, lp, "--track", trk, "--out", lo, "--len", "24"], text=True, env=env)
    check(r.returncode == 2 and not os.path.exists(lo) and "cannot be found" in r.stderr and "gone" in r.stderr,
          "draft.py: sources that cannot be found stop the draft (exit 2) with the first one named, and no edit list is written",
          f"exit {r.returncode} {(r.stderr or r.stdout)[-200:]}")

    # ---- the gate blocks from the numbers: a dark named face and milky blacks under "look": "none", an invisible cut
    import gate as G
    rows = [{"clip": 0, "label": "clips[0]", "t": 1.0, "look": "none", "p1": 4, "p99": 200,
             "faces": [{"role": "face", "luma": 62, "box": [0.3, 0.2, 0.5, 0.6]},
                       {"role": "found", "luma": 24, "box": [0.6, 0.2, 0.78, 0.6], "src_box": [0.6, 0.2, 0.78, 0.6]},
                       {"role": "found", "luma": 20, "box": [0.9, 0.2, 0.95, 0.3], "src_box": [0.9, 0.2, 0.95, 0.3]}]},
            {"clip": 1, "label": "clips[1]", "t": 2.0, "look": "none", "p1": 30, "p99": 254, "faces": []}]
    lb = G.level_blocks(rows, [{}, {"fx": ["cctv"]}])
    check([(k, c) for k, c, _ in lb] == [("face", 0)] and "height" in lb[0][2],
          "gate.py: a face the detector finds under 40, at least half the size of the named face, blocks; a small one and a cctv clip's raised blacks do not",
          str([(k, c) for k, c, _ in lb]))
    dark, bar = os.path.join(work, "j_dark.mov"), os.path.join(work, "j_bar.mov")
    for path, vf in ((dark, f"color=0x222222:s={W}x{H}:r={FPS}:d=2"),
                     (bar, f"color=gray:s={W}x{H}:r={FPS}:d=2,geq=lum='if(lt(X,W/6),16,120+45*sin(X/7)*sin(Y/5))':cb=128:cr=128")):
        run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", vf, "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest",
             "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", path])
    # sheet.py beside a transition: the first and last tiles are taken inside the shot, not in the blur
    te = {"out": os.path.join(work, "j_tr.mp4"), "look": "none", "fps": FPS, "size": [W, H], "clips": [
        {"src": cnt, "in": 0.2, "out": 1.0, "face": False}, {"src": cnt, "in": 1.2, "out": 2.0, "face": False, "trans": "whip"},
        {"src": cnt, "in": 0.3, "out": 0.9, "face": False}]}
    tp, err = render(te, "j_tr", work, env)
    so = os.path.join(work, "j_tr_sheet")
    r_ = run([sys.executable, S("sheet.py"), tp or "", te["out"], so, "--no-levels"], text=True, env=env) if tp else None
    sj_ = json.load(open(os.path.join(so, "sheet.json"))) if r_ and os.path.exists(os.path.join(so, "sheet.json")) else {}
    fr_ = [x.get("frames") for x in sj_.get("rows", [])]
    half = int(round(0.2 * FPS / 2))
    n1, n2 = int(round(0.8 * FPS)), int(round(1.6 * FPS))
    check(len(fr_) == 3 and fr_[0][0] == 0 and fr_[0][2] == n1 - 1 - (half + 1) and fr_[1][0] == n1 + half + 1 and fr_[1][2] == n2 - 1
          and fr_[2][0] == n2,
          "sheet.py: beside a transition the first or last tile is taken just inside it (the shot, not the blur); hard cuts keep their first and last frame",
          f"tile frames {fr_} (cut at {n1} and {n2}, transition {half} frames each side) {err[-200:] if not tp else (r_.stderr[-200:] if r_ else '')}")

    # one moving take with a flicker on the frame where it is cut in two: "a small change" to cuts.py, as real footage gives
    flick = os.path.join(work, "j_flick.mov")
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
         f"testsrc2=s={W}x{H}:r={FPS}:d=2,scroll=h=0.004,eq=brightness='if(eq(n,35),0.05,0)':eval=frame,format=yuv420p",
         "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest", "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", "-c:a", "pcm_s16le", flick])
    ge = {"out": os.path.join(work, "j_num.mp4"), "look": "none", "fps": FPS, "size": [W, H], "clips": [
        {"src": dark, "in": 0.2, "out": 1.2, "face": [0.3, 0.2, 0.7, 0.8], "why": "a face too dark to read, on purpose"},
        {"src": bar, "in": 0.2, "out": 1.2, "face": [0.4, 0.2, 0.8, 0.8], "why": "a black bar down the left edge"},
        {"src": flick, "in": 0.2, "out": 0.7, "why": "first half of one take"},
        {"src": flick, "in": 0.7, "out": 1.2, "why": "second half of the same take"}]}
    gp2, gd2 = os.path.join(work, "j_num.json"), os.path.join(work, "j_num_gate")
    json.dump(ge, open(gp2, "w"))
    g = run([sys.executable, S("gate.py"), gp2, "--out", gd2], text=True, env=env)
    gj = json.load(open(os.path.join(gd2, "gate.json"))) if os.path.exists(os.path.join(gd2, "gate.json")) else {}
    bl = [(b.get("kind"), b.get("clip")) for b in gj.get("blocking", [])]
    check(("face", 0) in bl and ("milky", 0) in bl and ("face", 1) not in bl and gj.get("steps", {}).get("levels", {}).get("face") == 1
          and "faces blocking: 1 (1 named under 50, 0 found under 40" in g.stdout,
          "gate.py: with \"look\": \"none\" a named face at 34 and blacks at 34 block (read from the levels table, not from warning text); a face at 120 does not",
          f"{bl} {g.stdout[-300:] if not gj else ''}")
    check(("unseen-cut", 3) in bl and "one continuous take" in " ".join(b.get("text", "") for b in gj.get("blocking", []))
          and "a small change" in " ".join(b.get("text", "") for b in gj.get("blocking", [])),
          "gate.py: two halves of one continuous take joined with nothing changed block as a cut nobody sees",
          f"{[b for b in bl if b[0] == 'unseen-cut']} cuts: {gj.get('steps', {}).get('cuts')}")
    dtxt = open(os.path.join(gd2, "draft.txt")).read() if os.path.exists(os.path.join(gd2, "draft.txt")) else ""
    twice = [w for w in gj.get("warnings", []) if re.match(r"warning:\s*(levels|edges):", w)]
    per = {}
    for k, c in bl:
        per[(k, c)] = per.get((k, c), 0) + 1
    check(gj and not twice and max(per.values(), default=0) == 1,
          "gate.py: levels and edges lines of the draft render are not listed a second time, and no clip is blocked twice for one thing",
          f"draft render printed {len(re.findall(r'warning: (levels|edges):', dtxt))} such line(s); gate.json repeats {len(twice)}; most blocks for one clip and kind: {max(per.values(), default=0)}")
    # the stop rule: only a judged film is a round
    check(gj.get("round") == 1 and gj.get("counted") is True and gj.get("verdict") == "BLOCKED",
          "gate.py: a run that rendered and judged a film is round 1", f"round {gj.get('round')} counted {gj.get('counted')} {gj.get('verdict')}")
    miss = J(ge)
    miss["clips"][1]["src"] = os.path.join(work, "nosuch.mov")
    gp3, gd3 = os.path.join(work, "j_miss.json"), os.path.join(work, "j_miss_gate")
    json.dump(miss, open(gp3, "w"))
    outs = []
    for k in range(4):
        r = run([sys.executable, S("gate.py"), gp3, "--out", gd3] + (["--final"] if k == 3 else []), text=True, env=env)
        outs.append((r.stdout, json.load(open(os.path.join(gd3, "gate.json")))))
    check(all(j_.get("round") == 1 and j_.get("counted") is False and j_.get("verdict") == "BLOCKED" and "Show Joe" not in o
              and "round 1 of 3 (not counted)" in o for o, j_ in outs) and outs[-1][1].get("run") == 4,
          "gate.py: four runs stopped by a missing source are no round at all: still round 1, never STOP, never \"Show Joe\"",
          f"{[(j_.get('run'), j_.get('round'), j_.get('verdict')) for _, j_ in outs]} {outs[-1][0][-160:]}")
    g2 = run([sys.executable, S("gate.py"), gp2, "--out", gd2], text=True, env=env)
    g3 = run([sys.executable, S("gate.py"), gp2, "--out", gd2], text=True, env=env)
    gj3 = json.load(open(os.path.join(gd2, "gate.json")))
    g4 = run([sys.executable, S("gate.py"), gp2, "--out", gd2, "--final"], text=True, env=env)
    gj4 = json.load(open(os.path.join(gd2, "gate.json")))
    check(gj3.get("round") == 3 and gj3.get("verdict") == "STOP-BLOCKED" and "round 2 of 3" in g2.stdout
          and gj4.get("mode") == "final" and gj4.get("round") == 1 and gj4.get("verdict") == "BLOCKED",
          "gate.py: the third judged round with something blocking is STOP-BLOCKED, and the --final gate starts its own count at round 1",
          f"draft: round {gj3.get('round')} {gj3.get('verdict')}; final: round {gj4.get('round')} {gj4.get('verdict')}")

    # ---- deliver.py: a name already on the site is not written over
    fin = os.path.join(work, "Test Night.mp4")
    site = os.path.join(work, "j_site")
    os.makedirs(os.path.join(site, "film"), exist_ok=True)
    open(os.path.join(site, "film", "test-night.mp4"), "wb").write(b"the film already published")
    if os.path.exists(fin):
        gp = os.path.join(work, "j_gate.json")
        dd = os.path.join(work, "j_deliver2")
        a = run([sys.executable, S("deliver.py"), gp, fin, dd, "--sections", sp, "--site", site], text=True, env=env)
        names = sorted(os.listdir(dd)) if os.path.isdir(dd) else []
        b = run([sys.executable, S("deliver.py"), gp, fin, os.path.join(work, "j_deliver3"), "--sections", sp, "--site", site, "--name", "test-night"],
                text=True, env=env)
        c = run([sys.executable, S("deliver.py"), gp, fin, os.path.join(work, "j_deliver4"), "--sections", sp, "--site", os.path.join(work, "j_empty")],
                text=True, env=env)
        check("test-night-recut.mp4" in names and "test-night.mp4" not in names and "WARN  the site already has" in a.stdout
              and 'video: "film/test-night-recut.mp4"' in a.stdout and "REPLACES" in b.stdout and "EXISTS (would be replaced)" in b.stdout
              and "WARN  the site already has" not in c.stdout and "film/test-night.mp4 is new" in c.stdout
              and open(os.path.join(site, "film", "test-night.mp4"), "rb").read() == b"the film already published",
              "deliver.py: a set whose name is already on the site is written as <name>-recut with a WARN; --name keeps it and says what would be replaced",
              f"{names} | {[l for l in a.stdout.splitlines() if 'WARN' in l][:1]} | {[l for l in b.stdout.splitlines() if 'on the site now' in l][:1]}")
    else:
        check(False, "deliver.py: a set whose name is already on the site is written as <name>-recut", "the delivery test above left no film")
