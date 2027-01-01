"""test_fixes.py — round-2 fixes (part 13 of the self-test).

a guide film with a spoken clip is levelled to -14 on its own and called a picture lock; a draft is
written as <name>.draft.mp4 (checked on every draft above); a face already bright is not lifted to
the target; caption phrases break at a pause, a new speaker and "break"; probe.sh --dense tiles
show the frame at their label; cuts.py --plan matches a film to its edit list; title "y",
"face": false, "subs_in_picture" and the mixed 50/60 fps advice pass --check
"""
from common import *
from fixtures import *

PART = 13


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt = ctx.fx.counter()
    tone, src9 = ctx.fx.tone(), ctx.fx.darkcut()
    plain, full, face_box = PLAIN_LOOKS, full_range, FACE_BOX
    import captions as cp
    # ---- 13. round-2 fixes: picture lock sound, draft name, bright faces, phrases, sheet labels, plan check
    spk = os.path.join(work, "speech50.mov")
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=gray:s={W}x{H}:r={FPS}:d=2", "-f", "lavfi", "-i",
         "sine=f=300:d=2,volume=0.05", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le",
         "-ar", "48000", "-ac", "2", spk])
    edl13 = {"out": os.path.join(work, "lock.mp4"), "look": "none", "fps": FPS, "size": [W, H],
             "music": {"src": tone, "guide": True},
             "clips": [{"src": spk, "in": 0, "out": 1.6, "nat": 1}, {"src": cnt, "in": 0, "out": 2.4}]}
    path, err = render(edl13, "lock", work, env)
    if not path:
        check(False, "sound: picture lock with a spoken clip renders", err)
    else:
        a = run([sys.executable, os.path.join(HERE, "qc.py"), edl13["out"], "--draft", "--guide"], text=True)
        m = re.search(r"loudness\s+(-?[\d.]+) LUFS", a.stdout)
        check(a.returncode == 0 and m and abs(float(m.group(1)) + 14) <= 1.0 and "PICTURE LOCK" in a.stdout
              and "picture lock" in LOG.get("lock", "") and "music ducked" not in LOG.get("lock", ""),
              "sound: with the guide left out, speech is levelled on its own to -14 and the file is called a picture lock",
              (a.stdout[-400:] + " | " + LOG.get("lock", "")[:300]))
    lit = np.full((H, W), 40, np.uint8)
    lit[150:330, 200:320] = 120                                 # a face that is already bright in the source
    lit[H - 60:, :120] = 16
    src13 = os.path.join(work, "litface50.mov")
    make_frames(src13, [lit] * 40)
    edl13b = {"out": os.path.join(work, "litface.mp4"), "look": "club", "looks": plain, "fps": FPS, "size": [W, H],
              "clips": [{"src": src13, "in": 0, "out": 0.6, "face": face_box}]}
    path, err = render(edl13b, "litface", work, env, flags=("--no-luts",))
    y = read_full(edl13b["out"]) if path else None
    if y is None:
        check(False, "faces: bright-face clip renders", err)
    else:
        fa = y[200:280, 230:290].mean()
        check(abs(fa - full(120)) <= 8, "faces: a face already bright in the source is not pushed to the look's target",
              f"{full(120):.0f} -> {fa:.0f}")
    wl = [{"text": "one", "start": 0.1, "end": 0.3}, {"text": "two", "start": 0.3, "end": 0.5},
          {"text": "late", "start": 0.9, "end": 1.1}, {"text": "reply", "start": 1.1, "end": 1.3, "speaker": "B"},
          {"text": "new", "start": 1.3, "end": 1.5, "speaker": "B", "break": True}]
    ph = cp.phrases({"x": cp.load_words(wl)}, [{"src": "x", "in": 0, "out": 2, "speed": 1, "start": 0, "end": 2}], 3)
    got = [[x[0] for x in p_[2]] for p_ in ph]
    check(got == [["one", "two"], ["late"], ["reply"], ["new"]],
          "captions: a phrase breaks at a pause over 0.3 s, at a new speaker and at \"break\": true", str(got))
    pdir = os.path.join(work, "probe")
    r = run(["bash", os.path.join(HERE, "probe.sh"), cnt, pdir, "--dense", "5", "--from", "0.5", "--to", "1.5"], text=True)
    sheet = os.path.join(pdir, "count50-dense-0.5-1.5-01.jpg")
    raw = run(["ffmpeg", "-v", "error", "-i", sheet, "-vf", "format=gray", "-f", "rawvideo", "-"]).stdout if os.path.exists(sheet) else b""
    if len(raw) < 1920 * 180:
        check(False, "probe: --dense --from/--to writes a sheet", (r.stderr or r.stdout)[-300:])
    else:
        img = np.frombuffer(raw, np.uint8).reshape(-1, 1920).astype(float)
        bad = []
        for k in range(5):                                      # tile k must show source frame 25 + 10k (0.5 s + k / 5)
            row = np.maximum(img[120:170, k * 320:(k + 1) * 320].mean(0) - 60, 0)
            got = round(((row * np.arange(320)).sum() / max(row.sum(), 1e-9) * 3 - (BAR - 1) / 2) / BAR)
            if got != 25 + 10 * k:
                bad.append((k, 25 + 10 * k, got))
        check(not bad, "probe: each --dense tile is the frame at its labelled time", "(tile, expected frame, got) " + str(bad) if bad else "")
    edl13c = {"out": os.path.join(work, "plan.mp4"), "look": "none", "fps": FPS, "size": [W, H],
              "clips": [{"src": src9, "in": 0.1, "out": 0.5}, {"src": src9, "in": 0.7, "out": 1.1}, {"src": src9, "in": 1.3, "out": 1.7}]}
    path, err = render(edl13c, "plan", work, env)
    r = run([sys.executable, os.path.join(HERE, "cuts.py"), edl13c["out"], "--plan", path], text=True, env=env) if path else None
    check(bool(r) and r.returncode == 0 and "2 planned cuts, 2 seen" in r.stdout and "away from any planned cut: 0" in r.stdout,
          "cuts: --plan finds every planned cut in the film and reports nothing else", err or (r.stdout + r.stderr)[-300:])
    # one frame per planned shot: tile k of the sheet is the middle frame of shot k, the gap is black
    edl13s = {"out": os.path.join(work, "sheet.mp4"), "look": "none", "fps": FPS, "size": [W, H],
              "clips": [{"src": cnt, "in": 0.2, "out": 0.6}, {"src": cnt, "in": 1.0, "out": 1.2}, {"black": 0.2},
                        {"src": cnt, "in": 1.6, "out": 2.0}]}
    path, err = render(edl13s, "sheet", work, env)
    sj = os.path.join(work, "sheet13.jpg")
    r = run([sys.executable, os.path.join(HERE, "cuts.py"), edl13s["out"], "--plan", path, "--sheet", sj, "--cols", "4"], text=True, env=env) if path else None
    raw = run(["ffmpeg", "-v", "error", "-i", sj, "-vf", "format=gray", "-f", "rawvideo", "-"]).stdout if r and os.path.exists(sj) else b""
    if len(raw) != 1920 * 270:
        check(False, "cuts: --plan --sheet writes one tile per planned shot", err or ((r.stdout + r.stderr)[-300:] if r else "") or f"{len(raw)} bytes")
    else:
        img = np.frombuffer(raw, np.uint8).reshape(270, 1920).astype(float)
        want, bad = {0: 10 + 10, 1: 50 + 5, 3: 80 + 10}, []        # source frame = in * 50 + half the shot
        for k, w_ in want.items():
            row = np.maximum(img[150:250, k * 480:(k + 1) * 480].mean(0) - 60, 0)
            got = round(((row * np.arange(480)).sum() / max(row.sum(), 1e-9) * 2 - (BAR - 1) / 2) / BAR)
            if abs(got - w_) > 1:
                bad.append((k, w_, got))
        dark = float(img[100:260, 2 * 480 + 20:3 * 480 - 20].max())
        check(not bad and dark < 40 and "4 frames, one per planned shot" in r.stdout, "cuts: --plan --sheet writes one tile per planned shot, each the middle frame of its shot",
              f"(tile, expected frame, got) {bad}, gap tile max {dark:.0f}" if bad or dark >= 40 else "")
    r = run([sys.executable, os.path.join(HERE, "cuts.py"), edl13c["out"], "--sheet", sj], text=True, env=env)
    check(r.returncode != 0 and "--plan" in r.stderr, "cuts: --sheet without --plan is refused in one line", r.stderr[-150:])
    f60 = os.path.join(work, "sixty.mov")
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s={W}x{H}:r=60:d=3", "-c:v", "libx264", "-preset",
         "ultrafast", "-pix_fmt", "yuv420p", f60])
    pc = os.path.join(work, "keys13.json")
    json.dump({"out": "k.mp4", "look": "none", "titles": [{"text": "A", "start": 0, "end": 1, "pos": "left", "y": 0.14}],
               "captions": {"words": {spk: os.path.join(work, "w13.json")}},
               "clips": [{"src": f60, "in": 0, "out": 2.5, "face": False},
                         {"src": spk, "in": 0, "out": 1, "nat": 1, "subs_in_picture": True}, {"src": cnt, "in": 0, "out": 1}]},
              open(pc, "w"))
    json.dump([{"text": "hi", "start": 0.2, "end": 0.5}], open(os.path.join(work, "w13.json"), "w"))
    r = run([sys.executable, R, pc, "--check"], text=True, env=env)
    rc = run([sys.executable, os.path.join(HERE, "rules_check.py"), pc, "--json"], text=True, env=env)
    try:
        sub = {c_["id"]: c_ for c_ in json.loads(rc.stdout)["checks"]}["5.subtitles"]["status"]
    except (ValueError, KeyError):
        sub = "?"
    check(r.returncode == 0 and "mixed frame rates" in r.stdout and "\"fps\": 50" in r.stdout
          and "subs_in_picture" in r.stdout and sub == "PASS",
          "keys: title \"y\", \"face\": false and \"subs_in_picture\" are accepted; mixed 50/60 fps advice is printed",
          f"5.subtitles {sub} " + (r.stderr or r.stdout)[-300:])
