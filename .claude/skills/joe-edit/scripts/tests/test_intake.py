"""test_intake.py — intake and selection (drive_fetch.sh, stt_audio.sh, probe.sh, flashes.py, selects.py, picture.py).

the camera's move is measured to a fraction of a pixel and a shaky take is marked, scored down and never ranked
first; a second where something moves and the room is loud outranks a sharper, still, silent one; a face turned away
is not a face, a dark frame is searched again brightened; a soft photo is flagged, not buried; a fifth of a list is
without faces; one unreadable file among the inputs does not stop selects.py or flashes.py and a rerun comes from
the cache; no moment is longer than --max-len; the same picture twice says "like"; two cards with the same file
name keep both names; a photo is known by what it is, not its name; HEIC and raw files are listed, not fatal;
drive_fetch.sh resumes a dropped transfer, refuses a second file under a taken name and reports a shoot as a table;
stt_audio.sh joins passages and maps a transcript back; probe.sh reads 10-bit levels on the 8-bit scale and looks
for cuts only when asked; flashes.py reads in chunks.

Nothing here has a real face or a real voice in it: the face and voice MODELS are exercised on real footage by
hand (see the package report), and here only the code round them (a stand-in detector) is tested.
"""
from common import *
from fixtures import *
from fixtures import _pipe, _SILENT, _X264

SEL = os.path.join(HERE, "selects.py")


def _clip(path, frames, audio=None, fps=FPS, size=(W, H)):
    """Grey frames (and a mono float track at 48 kHz, or silence) as a lossless clip."""
    if audio is None:
        return _pipe(["-s", f"{size[0]}x{size[1]}", "-r", str(fps)], frames, [*_SILENT, *_X264, path])
    raw = path + ".f32"
    np.asarray(audio, np.float32).tofile(raw)
    rc = _pipe(["-s", f"{size[0]}x{size[1]}", "-r", str(fps)], frames,
               ["-f", "f32le", "-ar", "48000", "-ac", "1", "-i", raw, *_X264, "-c:a", "pcm_s16le", "-ac", "2", path])
    os.remove(raw)
    return rc


def _texture(seed=5, sigma=0.03, size=(W, H)):
    rng = np.random.default_rng(seed)
    w, h = size
    fy, fx = np.fft.fftfreq(h)[:, None], np.fft.rfftfreq(w)[None, :]
    spec = np.fft.rfft2(rng.standard_normal((h, w))) * np.exp(-(fx ** 2 + fy ** 2) / (2 * sigma ** 2))
    base = np.fft.irfft2(spec, s=(h, w))
    return spec, 45 / base.std(), fx, fy


def _moved(tex, dx, dy, size=(W, H)):
    spec, gain, fx, fy = tex
    return np.clip(120 + gain * np.fft.irfft2(spec * np.exp(-2j * np.pi * (fx * dx + fy * dy)), s=(size[1], size[0])), 16, 235).astype(np.uint8)


def _selects(args, env, out):
    r = run([sys.executable, SEL, *args, "--out", out], text=True, env=env)
    try:
        j = json.load(open(os.path.join(out, "selects.json")))
    except (OSError, ValueError):
        j = None
    return r, j


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    d = os.path.join(work, "intake")
    os.makedirs(d, exist_ok=True)
    motion(ctx, d)
    sway_focus_ends(ctx, d)
    scoring(ctx, d)
    survive(ctx, d)
    photo_kinds(ctx, d)
    fetch(ctx, d)
    speech(ctx, d)
    probe_and_flashes(ctx, d)


# ---------------------------------------------------------------- 2.3 camera movement
def motion(ctx, d):
    work, env, check = ctx.work, ctx.env, ctx.check
    import picture as pic
    tex = _texture(size=(320, 180))
    a = _moved(tex, 0, 0, (320, 180)).astype(np.float32)
    worst, res = 0.0, 0.0
    for dx, dy in ((0.3, -0.2), (2.47, 1.1), (-7.6, 3.3)):
        b = _moved(tex, dx, dy, (320, 180)).astype(np.float32)
        gx, gy, pk = pic.phase_shift(a, b)
        worst = max(worst, abs(gx - dx), abs(gy - dy))
        res = max(res, pic.shift_residual(a, b, gx, gy))
    noise = np.random.default_rng(1).standard_normal((180, 320)) * 40 + 120
    check(worst < 0.15 and res < 0.1 and pic.phase_shift(a, noise)[2] < 0.1 and pic.shift_residual(a, a, 100, 0) is None,
          "picture: the move between two frames is read to a fraction of a pixel; what is left after undoing it is near zero; an unrelated frame gives a weak peak",
          f"worst error {worst:.3f} px, residual {res:.3f}, peak on noise {pic.phase_shift(a, noise)[2]:.3f}")
    kinds = list(SHAKE)
    r, j = _selects([ctx.fx.shake(k) for k in kinds] + ["--no-faces"], env, os.path.join(d, "shake"))
    if not j:
        check(False, "selects: the four shake clips are scored", (r.stderr or r.stdout)[-300:])
        return
    ms = {os.path.basename(m["src"]).split("-")[1][:-6]: m for m in sorted(j["moments"], key=lambda m: -(m["out"] - m["in"]))[::-1]}
    sh = {k: ms[k]["shake"] for k in kinds if k in ms}
    ok = (len(sh) == 4 and sh["locked"] is not None and sh["locked"] < 0.02 and 0.08 < sh["mild"] < 0.3
          and 0.4 < sh["rough"] < 0.9 and sh["violent"] > 1.5)
    check(ok, "selects: shake reads near the size of the synthetic shake (0, 0.15, 0.6 and 2.5% of the width a frame)",
          " ".join(f"{k} {sh.get(k)}" for k in kinds))
    fl = {k: "shaky" in ms[k]["flags"] for k in sh}
    check(fl == {"locked": False, "mild": False, "rough": True, "violent": True},
          "selects: only the rough and the violent clip are flagged shaky (threshold 0.3%)", str(fl))
    rank = {k: ms[k]["rank"] for k in sh}
    first = j["moments"][0]
    check("shaky" not in first["flags"] and rank["locked"] < rank["violent"] and rank["mild"] < rank["rough"] < rank["violent"],
          "selects: a shaky take is never ranked first; the locked-off clip ranks above the violent shake", str(rank))
    # a steady pan: 2 px a frame to the right at 50 fps on a 960 px frame = 10.4% of the width a second
    tex = _texture(seed=8)
    pan = os.path.join(d, "pan50.mov")
    _clip(pan, (_moved(tex, 2.0 * k, 0) for k in range(100)))
    r, j = _selects([pan, "--no-faces"], env, os.path.join(d, "pan"))
    m = j["moments"][0] if j and j["moments"] else {}
    check(bool(m) and m.get("pan") and abs(m["pan"][0] - 10.42) < 0.6 and abs(m["pan"][1]) < 0.3 and m["shake"] < 0.05
          and "shaky" not in m["flags"] and m.get("pan_in") and m.get("pan_out") and "take_in" in m,
          "selects: a steady pan is a pan, not shake: its speed and direction are stored for the moment and for its in and out",
          f"pan {m.get('pan')} % of the width a second (10.4 right), shake {m.get('shake')}")


# ---------------------------------------------------------------- a hand-held swing, a take out of focus, a clip's end
def sway_focus_ends(ctx, d):
    work, env, check = ctx.work, ctx.env, ctx.check
    import picture as pic
    # a slow swing of the camera: 3% of the width either way at 2 Hz (and 2% at 2.6 Hz up and down). From one frame
    # to the next the move hardly changes, so "shake" stays under its threshold; the swing of the speed does not
    tex = _texture(seed=14)
    n, amp = 130, 0.03 * W
    steady, sway = os.path.join(d, "hand_steady.mov"), os.path.join(d, "hand_sway.mov")
    _clip(steady, (_moved(tex, 0.02 * k, 0) for k in range(n)))
    _clip(sway, (_moved(tex, amp * np.sin(2 * np.pi * 2.0 * k / FPS), 0.02 * W * np.sin(2 * np.pi * 2.6 * k / FPS + 1)) for k in range(n)))
    r, j = _selects([steady, sway, "--no-faces"], env, os.path.join(d, "sway"))
    ms = {os.path.basename(m["src"]): m for m in (j or {}).get("moments", [])[::-1]}
    a, b = ms.get("hand_steady.mov"), ms.get("hand_sway.mov")
    check(bool(a and b) and "shaky" in b["flags"] and "shaky" not in a["flags"] and b["shake"] < 0.3 < 0.4 < b["sway"] and a["sway"] < 0.1
          and a["rank"] < b["rank"] and a["score"] > b["score"],
          "selects: a slow hand-held swing (2 Hz, 6% of the width) is marked shaky by its sway and ranks under the steady take (its \"shake\" alone read steady and it ranked first)",
          f"steady: shake {a['shake']} sway {a['sway']} rank {a['rank']} score {a['score']}; swing: shake {b['shake']} sway {b['sway']} rank {b['rank']} "
          f"score {b['score']} {b['flags']}" if a and b else (r.stderr or r.stdout)[-300:])
    # out of focus: the same take through a blur (sigma 3 px at 960). Among other clips it still read sharper than
    # the shoot's median; the width of its sharpest edges says it plainly
    fine = _texture(seed=21, sigma=0.02)
    edges = lambda dx, dy, size=(W, H): np.where(_moved(fine, dx, dy, size) > 120, 185, 60).astype(np.uint8)   # shapes with hard edges
    sharp, blur = os.path.join(d, "focus_sharp.mov"), os.path.join(d, "focus_blur.mov")
    _clip(sharp, (edges(0.3 * k, 0.1 * k) for k in range(n)))
    run(["ffmpeg", "-v", "error", "-y", "-i", sharp, "-vf", "gblur=sigma=3", "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", "-c:a", "copy", blur])
    others = [ctx.fx.shake("locked"), ctx.fx.shake("mild"), steady]
    r, j = _selects([sharp, blur, *others, "--no-faces"], env, os.path.join(d, "focus"))
    ms = {os.path.basename(m["src"]): m for m in (j or {}).get("moments", [])[::-1]}
    a, b = ms.get("focus_sharp.mov"), ms.get("focus_blur.mov")
    ya = pic.edge_width(edges(0, 0).astype(np.float32))
    check(bool(a and b) and "soft" in b["flags"] and "soft" not in a["flags"] and a["edge_px"] < 3.0 < b["edge_px"]
          and a["rank"] < b["rank"] and a["score"] - b["score"] > 0.3 and ya is not None and ya < 3.0
          and pic.edge_width(np.full((90, 160), 80, np.float32)) is None,
          "selects: a take out of focus is marked soft from the width of its sharpest edges and ranks under its sharp original by more than the \"like\" step",
          f"sharp: edges {a['edge_px']} px, score {a['score']}, rank {a['rank']}; blurred: edges {b['edge_px']} px, score {b['score']}, rank {b['rank']} {b['flags']}"
          if a and b else (r.stderr or r.stdout)[-300:])
    # a clip whose picture ends off the one-second grid, with sound that runs past it: no moment may end after the last frame
    odd = os.path.join(d, "odd_len.mov")
    tone = (0.2 * np.sin(2 * np.pi * 330 * np.arange(int(2.6 * 48000)) / 48000)).astype(np.float32)
    _clip(odd, (_moved(tex, 0.5 * k, 0) for k in range(87)), audio=tone)          # 1.74 s of picture under 2.6 s of sound
    r, j = _selects([odd, steady, "--no-faces"], env, os.path.join(d, "ends"))
    vd = {c["src"]: float(probe_stream(c["src"], "duration").get("duration") or 0) for c in (j or {}).get("clips", [])}
    late = [(os.path.basename(m["src"]), m["in"], m["out"], m["take_out"]) for m in (j or {}).get("moments", [])
            if max(m["out"], m["take_out"], m["peak"], m.get("face_t") or 0) > vd[m["src"]] - 1.0 / FPS + 1e-6 or m["out"] <= m["in"]]
    e = {"out": os.path.join(work, "intake_ends.mp4"), "look": "none", "fps": FPS, "size": [W, H],
         "clips": [{"src": m["src"], "in": m["in"], "out": m["out"]} for m in (j or {}).get("moments", [])]}
    ep = os.path.join(d, "ends.json")
    json.dump(e, open(ep, "w"))
    rc = run([sys.executable, R, ep, "--check"], text=True, env=env)
    check(bool(j) and len(j["moments"]) >= 2 and not late and rc.returncode == 0 and any(os.path.basename(m["src"]) == "odd_len.mov" for m in j["moments"]),
          "selects: no moment ends past its clip's last frame (\"out\", \"take_out\"), and an edit list made of every moment passes render.py --check",
          f"{len((j or {}).get('moments', []))} moments, picture lengths {[round(v, 2) for v in vd.values()]}, past the end: {late}; --check exit {rc.returncode} {rc.stderr[-160:]}")


# ---------------------------------------------------------------- 2.1, 2.2, 2.5, 2.11 what the score rewards
def scoring(ctx, d):
    work, env, check = ctx.work, ctx.env, ctx.check
    import picture as pic
    import selects as S
    box = [100, 100, 200, 220]
    front = pic.face_pose(box, [(125, 145), (175, 145), (150, 170), (130, 195), (170, 195)])
    prof = pic.face_pose(box, [(150, 145), (175, 145), (190, 170), (160, 195), (175, 195)])
    away = pic.face_pose(box, [(160, 145), (164, 146), (185, 170), (165, 195), (168, 195)])
    check(front["pose"] == "front" and prof["pose"] == "profile" and away["pose"] == "away",
          "picture: five landmarks say front, profile (nose 0.8 eye distances off) or away (eyes under 0.06 of the box height apart)",
          f"{front} {prof} {away}")
    items = [{"score": 10 - k, "face": k not in (7, 8, 9)} for k in range(10)]
    got, moved = S.ensure_share(items, 5, lambda x: not x["face"])
    check(moved == 1 and sum(1 for x in got[:5] if not x["face"]) == 1 and got[0]["score"] == 10 and len(got) == 10
          and [x["score"] for x in got[5:]] == sorted((x["score"] for x in got[5:]), reverse=True),
          "selects: a fifth of the top of a list is without a face when the rest has such items; the best stays first",
          f"top five {[x['score'] for x in got[:5]]}")

    # a stand-in detector: it "sees" a face only in a frame bright enough, as the real one does with a dark face
    class Stub(S.Faces):
        def __init__(self):
            self.sess, self.why, self.calls = object(), None, 0

        def find(self, rgb, thr=0.8, kps=False):
            self.calls += 1
            if float(rgb[300:340, 300:340].mean()) < 60:
                return []
            f = (0.9, 260.0, 250.0, 360.0, 380.0)
            return [f + ([(285, 300), (335, 300), (310, 325), (290, 350), (330, 350)],)] if kps else [f]
    dark = os.path.join(d, "darkface50.mov")
    fr = np.full((H, W), 24, np.uint8)
    fr[200:340, 420:540] = 36                                   # a "face" at a third of its exposure
    _clip(dark, [fr] * 50)
    stub = Stub()
    p, wins, _ = S.analyse(dark, 4.0, stub, False, False)
    mains = [w["main"] for w in wins if w["main"]]
    check(bool(mains) and all(m["lifted"] for m in mains) and stub.calls >= 2 * len(wins),
          "selects: in a dark frame (median luma under 60) faces are looked for again on a brightened copy, and that box is kept",
          f"{len(mains)} of {len(wins)} seconds with a face, all from the brightened copy" if mains else "no face returned")
    bright = os.path.join(d, "brightface50.mov")
    _clip(bright, [np.full((H, W), 150, np.uint8)] * 50)
    stub2 = Stub()
    p, wins2, _ = S.analyse(bright, 4.0, stub2, False, False)
    rows = stub2.calls
    check(rows > 0 and all(w["main"] and not w["main"]["lifted"] for w in wins2) and stub.calls > rows,
          "selects: a lit frame is searched once (no second pass, no second cost)", f"{rows} detector calls on the lit clip, {stub.calls} on the dark one")

    # action over sharpness: A is a sharp, still, silent wall; B is softer, a block crosses it and the room is loud
    rng = np.random.default_rng(3)
    texs = _texture(seed=4, sigma=0.06), _texture(seed=4, sigma=0.03)
    base_a, base_b = _moved(texs[0], 0, 0), _moved(texs[1], 0, 0)
    still = os.path.join(d, "still50.mov")
    _clip(still, [base_a] * 150)

    def crossing():
        for k in range(150):
            f = base_b.copy()
            x = 60 + 5 * k
            f[180:360, x:x + 90] = 200 if (k // 3) % 2 else 40
            yield f
    loud = 0.3 * rng.standard_normal(3 * 48000)
    act = os.path.join(d, "action50.mov")
    _clip(act, crossing(), audio=loud)
    r, j = _selects([still, act, ctx.fx.texture(), ctx.fx.counter(), "--no-faces"], env, os.path.join(d, "action"))
    by = {os.path.basename(m["src"]): m for m in (j["moments"][::-1] if j else [])}
    a_, b_ = by.get("still50.mov"), by.get("action50.mov")
    check(bool(a_ and b_) and a_["sharp"] > b_["sharp"] and b_["rank"] < a_["rank"] and b_["subject"] > 2 * max(a_["subject"] or 0, 0.01),
          "selects: a second where something moves and the room is loud outranks a sharper, still, silent one",
          f"action: rank {b_['rank']}, sharp {b_['sharp']}, subject {b_['subject']}; still: rank {a_['rank']}, sharp {a_['sharp']}, subject {a_['subject']}"
          if a_ and b_ else (r.stderr or r.stdout)[-300:])
    # the same picture twice, and no moment past --max-len
    twin = os.path.join(d, "still50b.mov")
    shutil.copyfile(still, twin)
    r, j = _selects([still, twin, act, "--no-faces", "--max-len", "2"], env, os.path.join(d, "twin"))
    ms = j["moments"] if j else []
    longest = max((m["out"] - m["in"] for m in ms), default=99)
    likes = [m for m in ms if m.get("like")]
    check(bool(ms) and longest <= 2.0 + 1e-6 and all(m["take_out"] - m["take_in"] >= m["out"] - m["in"] - 1e-6 for m in ms)
          and any(m["take_out"] - m["take_in"] > 2.5 for m in ms),
          "selects: no moment is longer than --max-len, and take_in/take_out give the whole usable stretch round it",
          f"longest moment {longest:.2f} s with --max-len 2; takes up to {max((m['take_out'] - m['take_in'] for m in ms), default=0):.2f} s")
    check(bool(likes) and all(m["like"] < m["rank"] for m in likes) and "like #" in r.stdout,
          "selects: a moment that shows nearly the same picture as a better one says \"like #n\" and steps back",
          f"{[(m['rank'], m['like']) for m in likes]}")
    # a sound that jumps: quiet hiss, then a burst in the 1-4 kHz band from 3.0 s
    n = 6 * 48000
    hiss = 0.002 * rng.standard_normal(n)
    t = np.arange(n) / 48000
    burst = 0.25 * np.sin(2 * np.pi * 2000 * t) * (1 + 0.5 * np.sin(2 * np.pi * 7 * t)) * (t >= 3.0) * (t < 4.5)
    cheer = os.path.join(d, "cheer50.mov")
    _clip(cheer, [base_b] * 300, audio=hiss + burst)
    r, j = _selects([cheer, "--no-faces"], env, os.path.join(d, "cheer"))
    rises = j.get("crowd_rises") if j else None
    check(bool(rises) and abs(rises[0]["t"] - 3.0) <= 0.75 and rises[0]["rise_db"] >= 6 and "strongest sound rises" in r.stdout
          and any("rise" in m["flags"] for m in j["moments"]) and j["quiet_passages"] == [] and "speech_candidates" in j,
          "selects: a jump of the 1-4 kHz band is listed (a cheer, a laugh) and flags its moment; quiet passages are only listed with --cuts",
          f"{rises}")


# ---------------------------------------------------------------- 2.4, 2.8 a real shoot: bad files, cache, names
def survive(ctx, d):
    work, env, check = ctx.work, ctx.env, ctx.check
    shoot = os.path.join(d, "shoot")
    for c in ("cardA", "cardB"):
        os.makedirs(os.path.join(shoot, c), exist_ok=True)
    a1, b1 = os.path.join(shoot, "cardA", "C0001.mov"), os.path.join(shoot, "cardB", "C0001.mov")
    shutil.copyfile(ctx.fx.shake("mild"), a1)
    shutil.copyfile(ctx.fx.counter(), b1)
    a2 = os.path.join(shoot, "cardA", "C0002.mp4")                 # a download cut short: the index is at the end
    whole = os.path.join(d, "whole.mp4")
    run(["ffmpeg", "-v", "error", "-y", "-i", ctx.fx.counter(), "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", whole])
    open(a2, "wb").write(open(whole, "rb").read()[:20000])
    os.makedirs(os.path.join(shoot, "phone"), exist_ok=True)
    vfr, rot = os.path.join(shoot, "phone", "vfr.mp4"), os.path.join(shoot, "phone", "rot.mov")
    shutil.copyfile(ctx.fx.sync_vfr(), vfr)
    shutil.copyfile(ctx.fx.sync_rotated(), rot)
    tone = os.path.join(shoot, "tone.wav")
    shutil.copyfile(ctx.fx.tone(), tone)
    envc = dict(env, JOE_CACHE=os.path.join(d, "cache"))
    out = os.path.join(d, "sel")
    t0 = time_now()
    r, j = _selects([a1, b1, a2, vfr, rot, tone, os.path.join(shoot, "missing.mp4"), "--no-faces"], envc, out)
    first = time_now() - t0
    bad = {os.path.basename(f["src"]): f["why"] for f in (j or {}).get("failed", [])}
    check(r.returncode == 0 and j is not None and len(j["clips"]) == 4 and set(bad) == {"C0002.mp4", "tone.wav", "missing.mp4"}
          and "sound file" in bad.get("tone.wav", "") and "not found" in bad.get("missing.mp4", "")
          and any("could NOT be read" in n for n in j["notes"]) and len(j["moments"]) >= 1,
          "selects: a cut-short download, a sound file and a missing file among seven inputs are named in \"failed\"; the other four are ranked and the exit code is 0",
          f"exit {r.returncode}; failed {bad}" if j else (r.stderr or r.stdout)[-300:])
    names = sorted(c["name"] for c in (j or {}).get("clips", []))
    cl = {c["name"]: c for c in (j or {}).get("clips", [])}
    check(os.path.join("cardA", "C0001.mov") in names and os.path.join("cardB", "C0001.mov") in names
          and "inventory" in r.stdout and os.path.join("cardB", "C0001.mov") in r.stdout
          and all(m["name"] in names for m in j["moments"]),
          "selects: two cards that both hold C0001 keep their folder in the name, in the list, on the moments and in the inventory", str(names))
    v_ = next((c for c in cl.values() if c["src"] == vfr), {})
    r_ = next((c for c in cl.values() if c["src"] == rot), {})
    check(v_.get("vfr") is True and cl[os.path.join("cardA", "C0001.mov")]["vfr"] is False and abs(r_.get("rotation", 0)) == 90
          and r_.get("size") == [540, 960] and v_.get("codec") == "h264" and v_.get("bits") == 8 and v_.get("audio")
          and "VFR" in r.stdout and "rot" in r.stdout,
          "selects: the inventory carries codec, bit depth, transfer, rotation, variable rate and sound per clip",
          f"vfr clip {v_.get('vfr')}, rotated clip {r_.get('rotation')} {r_.get('size')}")
    cached = [f for f in os.listdir(envc["JOE_CACHE"]) if f.startswith("selects-")] if os.path.isdir(envc["JOE_CACHE"]) else []
    t0 = time_now()
    r2, j2 = _selects([a1, b1, a2, vfr, rot, tone, "--no-faces"], envc, os.path.join(d, "sel2"))
    second = time_now() - t0
    same = j2 is not None and [(m["src"], m["in"], m["out"], m["score"]) for m in j2["moments"]] == [(m["src"], m["in"], m["out"], m["score"]) for m in j["moments"]]
    check(len(cached) == 4 and "4 of 4 clip(s) from the cache" in r2.stderr and same,
          "selects: each clip's analysis is kept as it finishes; a rerun takes the four good clips from the cache and gives the same list",
          f"{len(cached)} cache files; first run {first:.1f} s, rerun {second:.1f} s")
    r3, j3 = _selects([a2, tone, "--no-faces"], envc, os.path.join(d, "sel3"))
    check(r3.returncode == 1 and j3 is not None and j3["moments"] == [] and len(j3["failed"]) == 2,
          "selects: the exit code is 1 only when nothing at all could be read; selects.json still lists what failed", f"exit {r3.returncode}")
    r4 = run([sys.executable, SEL, a1, "--no-faces", "--fast", "--out", os.path.join(d, "sel4")], text=True, env=envc)
    check(r4.returncode == 0 and "camera movement was not measured" in r4.stdout and "2.3x" in open(SEL).read(),
          "selects: --fast says that shake was not measured, and its help quotes the measured speed-up", r4.stderr[-200:])
    # flashes.py: the same cut-short file beside the sync clip
    fj = os.path.join(d, "fl.json")
    r = run([sys.executable, os.path.join(HERE, "flashes.py"), a2, ctx.fx.sync(), "--json", fj], text=True, env=env)
    try:
        fl = json.load(open(fj))
    except (OSError, ValueError):
        fl = []
    r0 = run([sys.executable, os.path.join(HERE, "flashes.py"), a2, tone], text=True, env=env)
    check(r.returncode == 0 and len(fl) == 1 and abs(fl[0]["in"] - 2.0) < 0.011 and "skipped" in r.stderr and "C0002.mp4" in r.stderr
          and r0.returncode == 2,
          "flashes: an unreadable file is named and skipped, the flash in the other file is still found; exit 2 only when no file could be read",
          f"exit {r.returncode}, {len(fl)} run(s); nothing readable: exit {r0.returncode}")


def time_now():
    import time
    return time.time()


# ---------------------------------------------------------------- 2.2 (photos), 2.9 photo formats
def photo_kinds(ctx, d):
    work, env, check = ctx.work, ctx.env, ctx.check
    import selects as S
    land, port = ctx.fx.photos()
    pd = os.path.join(d, "ph")
    os.makedirs(pd, exist_ok=True)
    noext = os.path.join(pd, "IMG_0007")                            # a photo with no extension
    shutil.copyfile(land, noext)
    liar = os.path.join(pd, "clip.jpg")                             # a video called .jpg
    shutil.copyfile(ctx.fx.texture(), liar)
    kinds = [S.kind_of(x) for x in (land, noext, liar, ctx.fx.tone(), os.path.join(pd, "nope.jpg"))]
    check(kinds == ["photo", "photo", "video", "sound", "missing"],
          "selects: what a file is comes from its content (a photo without an extension, a video called .jpg, a sound file)", str(kinds))
    # three versions of one picture: as shot, a little soft, and with nothing left in it
    soft, mush = os.path.join(pd, "soft.png"), os.path.join(pd, "mush.png")
    run(["ffmpeg", "-v", "error", "-y", "-i", land, "-vf", "gblur=sigma=1.1", soft])
    run(["ffmpeg", "-v", "error", "-y", "-i", land, "-vf", "gblur=sigma=14", mush])
    sharp2 = os.path.join(pd, "sharp2.png")
    run(["ffmpeg", "-v", "error", "-y", "-i", land, "-vf", "hflip", sharp2])
    heic, raw, twin = os.path.join(pd, "IMG_1.HEIC"), os.path.join(pd, "DSC1.ARW"), os.path.join(pd, "sharp2.ARW")
    for f in (heic, raw, twin):
        open(f, "wb").write(b"\0\0\0\x18ftypheic" + b"not a real picture" * 50)
    # the same photo again under a name that sorts far away, and an empty file called .jpg
    dup_dir = os.path.join(d, "phdup")
    os.makedirs(dup_dir, exist_ok=True)
    far, empty = os.path.join(dup_dir, "zz copy of land.png"), os.path.join(dup_dir, "empty.jpg")
    shutil.copyfile(land, far)
    open(empty, "wb").close()
    r = run([sys.executable, SEL, land, sharp2, mush, port, far, empty, "--no-faces", "--out", os.path.join(d, "phdupsel")], text=True, env=env)
    try:
        dj = json.load(open(os.path.join(d, "phdupsel", "photos.json")))
    except (OSError, ValueError):
        dj = {"photos": [], "unreadable": []}
    dby = {os.path.basename(p["src"]): p for p in dj["photos"]}
    twins = [dby.get("land.png"), dby.get("zz copy of land.png")]
    check(r.returncode == 0 and all(twins) and sum("near-duplicate" in t["flags"] for t in twins) == 1
          and "near-duplicate" not in dby["sharp2.png"]["flags"] and [os.path.basename(u["src"]) for u in dj["unreadable"]] == ["empty.jpg"]
          and r.stderr.count("empty.jpg") == 1,
          "selects: the same photo under a name that sorts elsewhere is marked near-duplicate (only neighbours were compared); an empty .jpg is in \"unreadable\"",
          f"flags {[(k, v['flags']) for k, v in dby.items()]}; unreadable {dj['unreadable']}" if all(twins) else (r.stderr or r.stdout)[-300:])
    out = os.path.join(d, "phsel")
    r = run([sys.executable, SEL, land, sharp2, soft, mush, port, noext, heic, raw, twin, "--no-faces", "--out", out], text=True, env=env)
    try:
        pj = json.load(open(os.path.join(out, "photos.json")))
    except (OSError, ValueError):
        pj = {"photos": [], "unreadable": []}
    by = {os.path.basename(p["src"]): p for p in pj["photos"]}
    un = {os.path.basename(u["src"]): u["why"] for u in pj.get("unreadable", [])}
    try:
        import pillow_heif                                           # noqa: F401  (installed: the fake HEIC still cannot be read)
        heif_ok = True
    except ImportError:
        heif_ok = "pillow-heif" in un.get("IMG_1.HEIC", "")
    check(r.returncode == 0 and len(by) == 6 and set(un) == {"IMG_1.HEIC", "DSC1.ARW"} and heif_ok and "raw" in un.get("DSC1.ARW", "")
          and "sharp2.ARW" not in un and "JPEG of the same name" in r.stderr and "IMG_0007" in by,
          "selects: a HEIC and a raw file that cannot be read are listed as unreadable with the reason, a raw file beside its picture is left out, and the run goes on",
          f"ranked {sorted(by)}, unreadable {un}" if by else (r.stderr or r.stdout)[-300:])
    s_, m_, l_ = by.get("soft.png"), by.get("mush.png"), by.get("land.png")
    check(bool(s_ and m_ and l_) and "soft" in s_["flags"] and s_["sharp"] >= 0.4 and l_["score"] - s_["score"] <= 0.7
          and m_["sharp"] < 0.4 and s_["score"] - m_["score"] >= 0.9 and s_["rank"] < m_["rank"],
          "selects: a soft photo is flagged and loses little (it used to lose 1.5); only a frame with no edge left in it drops",
          f"sharp {l_['score']} (sharp {l_['sharp']}), soft {s_['score']} (sharp {s_['sharp']}), mush {m_['score']} (sharp {m_['sharp']})"
          if s_ and m_ and l_ else str(sorted(by)))
    r = run([sys.executable, SEL, heic, raw, "--out", os.path.join(d, "phsel2")], text=True, env=env)
    check(r.returncode == 1 and os.path.exists(os.path.join(d, "phsel2", "photos.json")) and "Traceback" not in r.stderr,
          "selects: photos that all fail give exit 1 and a photos.json that says so, not a crash", r.stderr[-200:])
    check(S.scale_of(1, 0.35) == "close" and S.scale_of(2, 0.2) == "medium" and S.scale_of(1, 0.08) == "wide" and S.scale_of(0, 0) == "no-face"
          and S.scale_of(None, 0) is None and all("scale" in p for p in pj["photos"]),
          "selects: every photo and moment carries a scale tag (close, medium, wide, no-face)")


# ---------------------------------------------------------------- 2.6 download
def fetch(ctx, d):
    work, env, check = ctx.work, ctx.env, ctx.check
    import http.server, re, threading, urllib.parse
    root = os.path.join(d, "srv")
    os.makedirs(root, exist_ok=True)
    rng = np.random.default_rng(9)
    data = {"dropA": rng.integers(0, 255, 900000, dtype=np.uint8).tobytes(), "fileB": rng.integers(0, 255, 300000, dtype=np.uint8).tobytes(),
            "clipC": open(ctx.fx.texture(), "rb").read()}
    data["cutD"] = data["clipC"][:len(data["clipC"]) // 3]
    seen = {}

    class Hd(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            i = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("id", [""])[0]
            if i == "private":
                b = b"<!DOCTYPE html><html><body>Sign in</body></html>"
                self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
                return
            if i not in data:
                self.send_error(404)
                return
            body, rg, a = data[i], self.headers.get("Range"), 0
            if rg:
                a = int(re.match(r"bytes=(\d+)-", rg).group(1))
                if a >= len(body):
                    self.send_response(416); self.send_header("Content-Length", "0"); self.end_headers()
                    return
                self.send_response(206); self.send_header("Content-Range", f"bytes {a}-{len(body) - 1}/{len(body)}")
            else:
                self.send_response(200)
            self.send_header("Content-Length", str(len(body) - a)); self.end_headers()
            seen[i] = seen.get(i, 0) + 1
            if i.startswith("drop") and seen[i] <= 2:               # the line drops twice, a third of the file each time
                self.wfile.write(body[a:a + len(body) // 3]); self.wfile.flush(); self.connection.close()
                return
            self.wfile.write(body[a:])
    try:
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hd)
    except OSError as ex:
        check(False, "drive_fetch: a local server for the test could be started", str(ex))
        return
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    e2 = dict(env, JOE_DRIVE_URL=f"http://127.0.0.1:{srv.server_address[1]}/download", JOE_FETCH_WAIT="0")
    D = os.path.join(HERE, "drive_fetch.sh")
    out = os.path.join(d, "dl", "C0001.MP4.bin")
    try:
        r = run(["bash", D, "dropA", out, str(len(data["dropA"]))], text=True, env=e2)
        got = open(out, "rb").read() if os.path.exists(out) else b""
        check(r.returncode == 0 and got == data["dropA"] and r.stderr.count("resuming") == 2 and not os.path.exists(out + ".part")
              and os.path.exists(out + ".id") and "dropA" not in open(out + ".id").read(),
              "drive_fetch: a transfer that drops twice is completed in one call, byte for byte; the part file is gone and the sidecar holds a fingerprint, not the ID",
              f"exit {r.returncode}, {len(got)} of {len(data['dropA'])} bytes, {r.stderr.count('resuming')} resumes")
        r = run(["bash", D, "fileB", out], text=True, env=e2)
        still = open(out, "rb").read() == data["dropA"]
        check(r.returncode == 3 and still and "DIFFERENT" in r.stderr and "fileB_C0001.MP4.bin" in r.stderr,
              "drive_fetch: a second, different file under a name that is taken is refused and the first file is untouched (it used to be appended to)",
              f"exit {r.returncode}; first file intact {still}")
        r1 = run(["bash", D, "dropA", out], text=True, env=e2)
        r2 = run(["bash", D, "private", os.path.join(d, "dl", "p.bin")], text=True, env=e2)
        r3 = run(["bash", D, "nothere", os.path.join(d, "dl", "n.bin")], text=True, env=e2)
        r4 = run(["bash", D, "cutD", os.path.join(d, "dl", "cut.mov")], text=True, env=e2)
        r5 = run(["bash", D, "clipC", os.path.join(d, "dl", "clip.mov")], text=True, env=e2)
        left = sorted(os.listdir(os.path.join(d, "dl")))
        check(r1.returncode == 0 and "already here" in r1.stdout and r2.returncode == 4 and "link-shared" in r2.stderr
              and r3.returncode == 4 and "HTTP" in r3.stderr and r4.returncode == 1 and "does not open as media" in r4.stderr
              and r5.returncode == 0 and "p.bin" not in left and "n.bin" not in left and "cut.mov" not in left and "cut.mov.part" in left,
              "drive_fetch: each failure has its own message and exit code (sign-in page 4, HTTP error 4, a clip that does not open 1); a finished file is not fetched twice",
              f"again {r1.returncode}, page {r2.returncode}, 404 {r3.returncode}, cut-short clip {r4.returncode}, clip {r5.returncode}; left {left}")
        man = os.path.join(d, "files.tsv")
        open(man, "w").write(f"# id\tname\tsize\ndropA\tcardA/C0001.bin\t{len(data['dropA'])}\nfileB\tcardB/C0001.bin\nprivate\tcardB/C0002.bin\nclipC\tcardA/C0003.mov\n")
        seen.clear()
        sd = os.path.join(d, "shootdl")
        r = run(["bash", D, "--manifest", man, "--dir", sd, "--jobs", "2"], text=True, env=e2)
        rows = {l.split()[-1]: l.split()[0] for l in r.stdout.splitlines() if l.split() and l.split()[0] in ("ok", "failed", "not-shared", "name-taken")}
        same = all(os.path.exists(os.path.join(sd, n)) and open(os.path.join(sd, n), "rb").read() == data[i]
                   for i, n in (("dropA", "cardA/C0001.bin"), ("fileB", "cardB/C0001.bin"), ("clipC", "cardA/C0003.mov")))
        check(r.returncode == 1 and rows == {"cardA/C0001.bin": "ok", "cardB/C0001.bin": "ok", "cardB/C0002.bin": "not-shared", "cardA/C0003.mov": "ok"} and same,
              "drive_fetch: a manifest fetches a shoot two at a time; one unshared file does not stop the rest and the table says ok / not-shared per file",
              f"exit {r.returncode}; {rows}")
        open(man, "w").write("fileB\tbig.bin\t900000000000000\n")
        seen.clear()
        r = run(["bash", D, "--manifest", man, "--dir", os.path.join(d, "shootdl2")], text=True, env=e2)
        check(r.returncode == 1 and "free" in r.stderr and not os.path.exists(os.path.join(d, "shootdl2", "big.bin")) and not seen.get("fileB"),
              "drive_fetch: a shoot larger than the free space is refused before anything is fetched", r.stderr[-160:])
    finally:
        srv.shutdown()


# ---------------------------------------------------------------- 2.7 speech
def speech(ctx, d):
    work, env, check = ctx.work, ctx.env, ctx.check
    import selects as S
    ST = os.path.join(HERE, "stt_audio.sh")
    model = os.path.join(os.path.dirname(HERE), "models", "silero_vad.onnx")
    notice = open(os.path.join(os.path.dirname(HERE), "models", "NOTICE.txt")).read()
    v = S.Speech()
    if v.sess is None:
        check(os.path.exists(model) and "silero_vad.onnx" in notice, "selects: the voice model is in models/ with its notice (onnxruntime is not installed: not run)", v.why or "")
    else:
        rng = np.random.default_rng(2)
        quiet = v.probs(np.zeros(32000, np.float32))
        tone = v.probs((0.3 * np.sin(2 * np.pi * 220 * np.arange(32000) / 16000)).astype(np.float32))
        check(os.path.exists(model) and "silero_vad.onnx" in notice and "MIT" in notice and len(quiet) == 62 and float(quiet.max()) < 0.3 and float(tone.mean()) < 0.5,
              "selects: the voice model loads (models/silero_vad.onnx, MIT, in the notice) and does not hear speech in silence or in a steady tone",
              f"silence {float(quiet.max()):.2f}, tone {float(tone.mean()):.2f}")
    # no sound: nothing to transcribe, and that is not an error
    na = os.path.join(d, "nosound.mp4")
    run(["ffmpeg", "-v", "error", "-y", "-i", ctx.fx.texture(), "-an", "-c:v", "copy", na])
    r = run(["bash", ST, na, os.path.join(d, "nosound.mp3")], text=True, env=env)
    r1 = run(["bash", ST, ctx.fx.sync(), os.path.join(d, "sync.mp3")], text=True, env=env)
    check(r.returncode == 0 and "no sound" in r.stdout and not os.path.exists(os.path.join(d, "nosound.mp3"))
          and r1.returncode == 0 and os.path.getsize(os.path.join(d, "sync.mp3")) > 1000 and "keyterms_prompt" in r1.stdout
          and "disfluencies" in r1.stdout and "language_code" in r1.stdout,
          "stt_audio: a clip without sound exits 0 and writes nothing; a clip with sound gives the mp3 and the transcript settings to use",
          (r.stdout + r.stderr)[-160:])
    # two passages of two clips, joined, and a transcript of the join mapped back to each clip's own time
    sync, cnt = ctx.fx.sync(), ctx.fx.counter()
    sel = os.path.join(d, "stt_selects.json")
    json.dump({"clips": [{"src": sync, "name": "cardA/sync50.mov", "dur": 5.0}, {"src": cnt, "name": "cardB/count50.mov", "dur": 2.4}],
               "speech_candidates": [{"src": sync, "in": 1.5, "out": 3.5, "prob": 0.9}, {"src": cnt, "in": 0.0, "out": 2.0, "prob": 0.8}]}, open(sel, "w"))
    mp3 = os.path.join(d, "join", "passages.mp3")
    r = run(["bash", ST, "--passages", sel, mp3], text=True, env=env)
    try:
        mp = json.load(open(os.path.join(d, "join", "passages.map.json")))
    except (OSError, ValueError):
        mp = []
    ok = (r.returncode == 0 and len(mp) == 2 and {m["src"] for m in mp} == {sync, cnt} and all(m["out"] > m["in"] for m in mp))
    if ok:
        bysrc = {m["src"]: m for m in mp}
        # the click of the sync clip sits at 2.0 s of its source: find it in the joined file through the map
        au = run(["ffmpeg", "-v", "error", "-i", mp3, "-f", "f32le", "-ar", "16000", "-ac", "1", "-"]).stdout
        x = np.abs(np.frombuffer(au, np.float32))
        at = float(np.argmax(x)) / 16000
        want = bysrc[sync]["at"] + 2.0 - bysrc[sync]["in"]
        total = sum(m["out"] - m["in"] + 0.6 for m in mp)
        ok = abs(at - want) < 0.08 and abs(len(x) / 16000 - total) < 0.3
        detail = f"click at {at:.3f} s of the join, the map says {want:.3f}; join {len(x) / 16000:.2f} s"
    else:
        detail = (r.stderr or r.stdout)[-200:]
    check(ok, "stt_audio: --passages joins the speech candidates into one mp3 and its map places a sound of the source where it is heard", detail)
    if mp:
        tr = os.path.join(d, "transcript.json")
        bysrc = {m["src"]: m for m in mp}
        ws = [{"text": "hello", "start": int((bysrc[sync]["at"] + 1.0) * 1000), "end": int((bysrc[sync]["at"] + 1.4) * 1000), "speaker": "A"},
              {"text": "there", "start": int((bysrc[cnt]["at"] + 0.5) * 1000), "end": int((bysrc[cnt]["at"] + 0.9) * 1000)}]
        json.dump({"words": ws, "audio_duration": 6}, open(tr, "w"))
        wd = os.path.join(d, "words")
        r = run(["bash", ST, "--map", os.path.join(d, "join", "passages.map.json"), tr, wd], text=True, env=env)
        try:
            w1 = json.load(open(os.path.join(wd, "cardA_sync50.words.json")))["words"]
            w2 = json.load(open(os.path.join(wd, "cardB_count50.words.json")))["words"]
            import captions
            loaded = captions.load_words({"words": w1}, 5.0)
        except (OSError, ValueError, KeyError) as ex:
            w1 = w2 = loaded = []
        check(r.returncode == 0 and len(w1) == 1 and len(w2) == 1 and abs(w1[0]["start"] - (bysrc[sync]["in"] + 1.0)) < 0.002
              and w1[0]["speaker"] == "A" and abs(w2[0]["start"] - (bysrc[cnt]["in"] + 0.5)) < 0.002 and '"captions"' in r.stdout
              and bool(loaded) and abs(loaded[0]["start"] - w1[0]["start"]) < 1e-6,
              "stt_audio: --map turns the transcript of the join into one word file a clip, in that clip's own seconds, as captions.py reads it",
              f"{w1} {w2}" if w1 else (r.stderr or r.stdout)[-200:])
    r = run(["bash", ST, "--passages", os.path.join(d, "shake", "selects.json"), os.path.join(d, "none.mp3")], text=True, env=env)
    check(r.returncode == 0 and "no speech candidates" in r.stdout and not os.path.exists(os.path.join(d, "none.mp3")),
          "stt_audio: a shoot with no speech candidates is not an error and writes no file", (r.stdout + r.stderr)[-160:])


# ---------------------------------------------------------------- 2.8 probe.sh, 2.4 flashes.py in chunks
def probe_and_flashes(ctx, d):
    work, env, check = ctx.work, ctx.env, ctx.check
    P = os.path.join(HERE, "probe.sh")
    dark = ctx.fx.darkcut()
    pd = os.path.join(d, "probe")
    r0 = run(["bash", P, dark, pd], text=True, env=env)
    r1 = run(["bash", P, dark, pd, "--cuts"], text=True, env=env)
    check(r0.returncode == 0 and "cuts not looked for" in r0.stdout and "cut_times" not in r0.stdout and "sheet:" in r0.stdout
          and "cuts=2" in r1.stdout and "cut_times" in r1.stdout,
          "probe: cuts are only looked for with --cuts (a camera file has none and the search reads every frame)",
          " ".join(l for l in r1.stdout.splitlines() if l.startswith("duration"))[:160])
    tex = ctx.fx.texture()
    ten = os.path.join(d, "ten.mov")
    run(["ffmpeg", "-v", "error", "-y", "-i", tex, "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p10le", "-c:a", "copy", ten])

    def luma(path):
        r = run(["bash", P, path, pd], text=True, env=env)
        m = re.search(r"luma=(\d+) sat=\d+ black_point=(\d+) white_point=(\d+)(.*)", r.stdout)
        return (int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)) if m else None
    l8, l10 = luma(tex), luma(ten)
    check(bool(l8 and l10) and max(abs(a - b) for a, b in zip(l8[:3], l10[:3])) <= 2 and "divided by 4" in l10[3] and l10[0] < 256,
          "probe: the levels of a 10-bit file are reported on the 8-bit scale (they used to read four times too high)", f"8-bit {l8[:3] if l8 else None}, 10-bit {l10[:3] if l10 else None}")
    # flashes.py: the same runs whether frames are read 7 or 1000 at a time, and a long clip is not held whole
    import flashes
    syn = ctx.fx.sync()
    keep = flashes.CHUNK
    try:
        a = flashes.scan(syn, 0.45)
        flashes.CHUNK = 7
        b = flashes.scan(syn, 0.45)
    finally:
        flashes.CHUNK = keep
    check(a[1] == b[1] and len(a[1]) == 1, "flashes: reading in chunks finds the same runs as reading in one piece", f"{len(a[1])} run(s)")
    long_ = os.path.join(d, "long.mp4")                            # 12,000 small frames: 173 MB if held whole
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=50:d=240", "-c:v", "libx264", "-preset", "ultrafast", "-g", "250", long_])
    # the peak is read from VmHWM, which starts afresh with the new program (ru_maxrss is inherited from this process)
    code = ("import re, sys; sys.argv = ['flashes.py', sys.argv[1]]; sys.path.insert(0, %r); import flashes; rc = flashes.main(); "
            "print('PEAKKB', re.search(r'VmHWM:\\s+(\\d+)', open('/proc/self/status').read()).group(1))" % HERE)
    if not os.path.exists("/proc/self/status"):
        check(True, "flashes: peak memory is not measured on this system (no /proc)")
        return
    r = run([sys.executable, "-c", code, long_], text=True, env=env)
    m = re.search(r"PEAKKB (\d+)", r.stdout)
    mb = int(m.group(1)) / 1024 if m else 9999
    check(mb < 90, "flashes: 12,000 frames are scanned in under 90 MB (held whole they are 173 MB before any arithmetic)", f"peak {mb:.0f} MB")
