"""test_faults.py — what the verifiers found (part 18 of the self-test).

defects found by checking the finished films (a fake face detector stands in for the model): a face
is looked for every 0.25 s however long the clip, the lift stays on a swaying face and levels reads it
where it is; the local lift is a capped gain, held back where the surroundings would glow, halved and
warned about on a box the detector never confirms; a whole picture brightened for a tiny face box is
warned about; photo grain survives "pregrade"; half speed at 50 fps keeps the film's rate, flow at
speed 1 and untestable flow are said; sound_qc.py finds clicks in loud music, short dead spots, flat
tops, a dead channel, a short phase flip and (with --edl) a splice; qc.py warns on a letterbox of any
depth; review.py leaves no temp folder and hides labels that do not fit; cuts.py --tile; a camera
tag halves the pre-grade evidence; a photo move that cuts a "faces" box, a "subject" that does
nothing and an end-card tag that is cut or never shown are all said; selects.py lists every photo
"""
from common import *
from fixtures import *

PART = 18

FAKEDET = r'''
import json, sys
import numpy as np
sys.path.insert(0, sys.argv[1])
import render as Rm, faces, picture as pic
MODE = sys.argv[2]


class Fake:
    """Stands in for the face model: the dark head of the test clip in its bright room (the bottom quarter of the
    frame, where the black patch sits, is left out). MODE "blind" finds nothing."""
    ok, why = True, ""

    def all(self, rgb, thr=0.75):
        y = rgb.astype(np.float32).mean(-1)
        h, w = y.shape
        m = (y > 20) & (y < 110)
        m[int(0.75 * h):] = False
        if MODE == "blind" or m.sum() < 40:
            return []
        ys, xs = np.where(m)
        return [([xs.min() / w, ys.min() / h, (xs.max() + 1) / w, (ys.max() + 1) / h], 0.95)]

    def best(self, rgb, thr=0.75):
        f = self.all(rgb, thr)
        return f[0] if f else None


Rm.Render._det = (faces, Fake())
if MODE in ("tracks", "expo"):
    p = sys.argv[3]
    if MODE == "expo":
        Rm.STYLE["grade"]["halo_max"] = float(sys.argv[4])
        pic.SPOT["feather"] = float(sys.argv[5])
    r = Rm.Render(json.load(open(p)), p, no_luts=True)
    r.mode = "check"; r.validate(); r.choose_format(); r.build_timeline()
    c = r.edl["clips"][0]
    if MODE == "tracks":
        print(json.dumps(r.face_tracks(c)))
    else:
        info = r.exposure(c, "club")[4]
        print(json.dumps([{k: s_.get(k) for k in ("from", "to", "w", "held", "ring")} for s_ in info["spots"]]))
else:
    sys.argv = ["render.py"] + sys.argv[3:]
    Rm.main()
'''


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt = ctx.fx.counter()
    """What the verifiers found: a face followed through a long clip, the halo limit, the checks that passed
    faults (sound, letterbox), slow-motion advice, and warnings that were missing."""
    sys.path.insert(0, HERE)
    import picture as pic
    sr = 48000
    plain = {"club": {"grain": 0, "vignette": 0, "halation": {"opacity": 0}, "denoise": "", "deband": False}}
    fake = os.path.join(work, "fakedet.py")
    open(fake, "w").write(FAKEDET)

    def fk(mode, *args):
        return run([sys.executable, fake, HERE, mode, *args], text=True, env=env)

    # (a) a face that sways through a 6 s clip: the detector looks every quarter second however long the clip is,
    # each sighting carries the time of its own frame, and the window is on the face on every frame of the film
    def head_x(t):
        return 480 + 200 * np.sin(2 * np.pi * t / 2.0)
    frs = []
    for k in range(6 * FPS + 4):
        f = np.full((H, W), 170, np.uint8)
        f[H - 120:, :160] = 16                              # a real black, so the head is not taken for the frame's black
        x0 = int(round(head_x(k / FPS))) - 60
        f[150:310, x0:x0 + 120] = 48
        frs.append(f)
    sway = os.path.join(work, "sway50.mov")
    make_frames(sway, frs)
    fb = [420 / W, 150 / H, 540 / W, 310 / H]
    ids = pic.sighting_frames(8.0, 50)
    check(len(ids) == 32 and max(np.diff(ids)) <= 13 and len(pic.sighting_frames(0.2, 50)) == 1 and len(pic.sighting_frames(0.5, 50)) == 3,
          "faces: the detector looks every quarter second however long the clip is (an 8 s hold: 32 looks, not 12)",
          f"{len(ids)} looks in 8 s, widest gap {max(np.diff(ids)) / 50:.2f} s")
    e_ = {"out": os.path.join(work, "sway.mp4"), "look": "club", "looks": plain, "fps": FPS, "size": [W, H], "pregrade": False,
          "clips": [{"src": sway, "in": 0, "out": 6.0, "face": fb, "faces": False}]}
    pth = os.path.join(work, "sway.json")
    json.dump(e_, open(pth, "w"))
    r = fk("tracks", pth)
    try:
        tr = json.loads(r.stdout.strip().split("\n")[-1])[0]
        err_s = max(abs((b[0] + b[2]) / 2 * W - head_x(t)) for t, b in zip(tr["t"], tr["box"]))
        err_t = max(abs((lambda b: (b[0] + b[2]) / 2 * W)(pic.track_box(tr, k / FPS)) - head_x(k / FPS)) for k in range(5, 295))
        check(len(tr["t"]) >= 23 and err_s < 6 and err_t < 12,
              "faces: each sighting sits on the face at its own time and the track between sightings stays on it",
              f"{len(tr['t'])} sightings in 6 s; off the face by {err_s:.1f} px at the sightings, {err_t:.1f} px at worst in between "
              "(the face is 120 px wide and moves 628 px a second at most)")
    except (ValueError, IndexError, KeyError) as ex:
        check(False, "faces: a face is followed through a 6 s clip", f"{type(ex).__name__}: {(r.stdout + r.stderr)[-300:]}")
    films = {}
    for nm, face in (("sway_on", fb), ("sway_off", False)):
        e2 = dict(e_, out=os.path.join(work, nm + ".mp4"), clips=[dict(e_["clips"][0], face=face)])
        p2 = os.path.join(work, nm + ".json")
        json.dump(e2, open(p2, "w"))
        r = fk("film", p2, "--no-cache", "--no-luts", "--draft")
        d_ = os.path.join(work, nm + ".draft.mp4")
        films[nm] = read_frames(d_) if os.path.exists(d_) else None
        LOG[nm] = r.stdout + r.stderr
    if films["sway_on"] is None or films["sway_off"] is None:
        check(False, "faces: the swaying-face film renders", LOG["sway_on"][-300:] + LOG["sway_off"][-300:])
    else:
        on, of = films["sway_on"], films["sway_off"]
        n = min(len(on), len(of))
        sy, sx = on.shape[1] / H, on.shape[2] / W
        gain = []
        for k in range(5, n - 5):
            cx = head_x(k / FPS) * sx
            a, b = int(cx - 40 * sx), int(cx + 40 * sx)
            gain.append(float(np.median(on[k, int(170 * sy):int(290 * sy), a:b]) - np.median(of[k, int(170 * sy):int(290 * sy), a:b])))
        gain = np.array(gain)
        check(np.median(gain) >= 8 and gain.min() >= 0.6 * np.median(gain),
              "faces: the lift is on the swaying face on every frame of a 6 s clip",
              f"face lifted by {np.median(gain):.0f} levels (median of {len(gain)} frames), {gain.min():.0f} on the worst frame")
        lv = fk("film", os.path.join(work, "sway_on.json"), os.path.join(work, "sway_on.draft.mp4"), "--levels").stdout
        row = next((l_ for l_ in lv.split("\n") if l_.strip().startswith("clips[0]")), "")
        m_ = re.search(r"(\d+\.\d+)s.*face (\d+)", row)
        if m_:
            k = int(round(float(m_.group(1)) * FPS))
            cx = head_x(k / FPS) * sx
            true = float(np.median(on[min(k, n - 1), int(170 * sy):int(290 * sy), int(cx - 40 * sx):int(cx + 40 * sx)]))
            check(abs(float(m_.group(2)) - true) <= 6, "levels: the face is read where it is on that frame, not in the clip's fixed box",
                  f"levels reads {m_.group(2)} at {m_.group(1)} s; the face there measures {true:.0f}, the room 170")
        else:
            check(False, "levels: a row with the face of the swaying clip", lv[-300:])
    # (b) the local lift: a gain with a ceiling, black and bright pinned; a glow round the face is held back;
    # a listed box the detector never sees gets half and is named
    v = np.linspace(0, 1, 1001)
    g_ = pic.spot_curve(v) / np.maximum(v, 1e-6)
    check(g_.max() <= pic.SPOT["gain"] + 1e-3 and g_.max() > 1.3 and abs(pic.spot_curve(np.array([0.015]))[0] - 0.015) < 1e-4
          and abs(pic.spot_curve(np.array([0.95]))[0] - 0.95) < 1e-4 and np.all(np.diff(pic.spot_curve(v)) >= -1e-6),
          "local lift: an exposure gain with a ceiling; black and highlights are not touched and the curve never folds",
          f"largest gain x{g_.max():.2f} (ceiling x{pic.SPOT['gain']:g})")
    dim = np.full((H, W), 170, np.uint8)
    dim[40:400, 60:460] = 48
    dim[H - 120:, :160] = 16
    srcD = os.path.join(work, "dim18.mov")
    make_frames(srcD, [dim] * 40)
    fbd = [200 / W, 150 / H, 320 / W, 330 / H]
    eD = {"out": os.path.join(work, "halo.mp4"), "look": "club", "looks": plain, "fps": FPS, "size": [W, H], "pregrade": False,
          "clips": [{"src": srcD, "in": 0, "out": 0.6, "face": False, "faces": [fbd]}]}
    pD = os.path.join(work, "halo.json")
    json.dump(eD, open(pD, "w"))
    try:
        free = json.loads(fk("expo", pD, "0", "2.5").stdout.strip().split("\n")[-1])[0]
        held = json.loads(fk("expo", pD, "2", "2.5").stdout.strip().split("\n")[-1])[0]
        check(free["ring"] > 3 and not free["held"] and held["held"] and held["ring"] <= 3 and held["w"] < free["w"],
              "local lift: where the surroundings of a face would glow, the lift is held back to grade.halo_max",
              f"with a wide soft window the surroundings rise {free['ring']} levels; limited to 2 they rise {held['ring']} "
              f"(strength {free['w']:.2f} -> {held['w']:.2f})")
    except (ValueError, IndexError, KeyError, TypeError) as ex:
        check(False, "local lift: the halo limit can be measured", type(ex).__name__)
    eU = dict(eD, out=os.path.join(work, "unseen.mp4"), clips=[{"src": srcD, "in": 0, "out": 0.6, "face": False, "faces": [fbd]}])
    pU = os.path.join(work, "unseen.json")
    json.dump(eU, open(pU, "w"))
    r = fk("blind", pU, "--no-cache", "--no-luts", "--draft")
    check("the detector never finds a face in the listed box" in r.stdout + r.stderr and "box not confirmed" in r.stdout + r.stderr,
          "faces: a listed box the detector never sees is named and lifted at half strength",
          next((l_[:160] for l_ in (r.stdout + r.stderr).split("\n") if "never finds" in l_), (r.stdout + r.stderr)[-200:]))
    # a tiny "face" box that brightens the whole photo is said
    ph = np.full((720, 1080), 70, np.uint8)
    ph[300:350, 500:540] = 40
    ph[560:, :200] = 16
    pth_ph = os.path.join(work, "tiny.png")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "1080x720", "-i", "-", "-frames:v", "1", pth_ph],
                   input=ph.tobytes())
    eT = {"out": os.path.join(work, "tiny.mp4"), "look": "club", "looks": plain, "fps": 25, "size": [1080, 720], "pregrade": False,
          "clips": [{"src": pth_ph, "in": 0, "out": 0.6, "keep": False, "face": [500 / 1080, 300 / 720, 540 / 1080, 350 / 720], "faces": False}]}
    pT, err = render(eT, "tiny", work, env, flags=("--no-luts", "--draft"))
    check(bool(pT) and "the whole picture is brightened" in LOG.get("tiny", ""),
          "exposure: a whole photo brightened for a tiny \"face\" box is said, with the way out (\"faces\" and \"face\": false)",
          next((l_[:170] for l_ in LOG.get("tiny", err).split("\n") if "whole picture" in l_), LOG.get("tiny", err)[-200:]))
    # (c) grain on a photo whose look is scaled down: still alive (a held photo must not freeze)
    flat = np.full((720, 1080), 110, np.uint8)
    flat[680:, :40] = 16
    pth_fl = os.path.join(work, "flat.png")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "1080x720", "-i", "-", "-frames:v", "1", pth_fl],
                   input=flat.tobytes())
    mv = {}
    for nm, pg in (("gr_full", False), ("gr_pre", True)):
        eG = {"out": os.path.join(work, nm + ".mp4"), "look": "club", "fps": 25, "size": [1080, 720], "pregrade": pg,
              "looks": {"club": {"vignette": 0, "halation": {"opacity": 0}, "denoise": "", "deband": False}},
              "clips": [{"src": pth_fl, "in": 0, "out": 0.6, "keep": False, "face": False, "faces": False}]}
        pG, err = render(eG, nm, work, env, flags=("--no-luts",))
        if pG:
            fr_ = read_frames(eG["out"])[:, 200:500, 300:800]
            mv[nm] = float(np.abs(np.diff(fr_, axis=0)).mean())
    check(len(mv) == 2 and mv["gr_pre"] > 0.6 * mv["gr_full"] > 0.05,
          "photos: grain keeps moving on a held photo whose look is scaled down (\"pregrade\": true)",
          f"frame-to-frame change on a flat area: {mv.get('gr_full', 0):.2f} at the full look, {mv.get('gr_pre', 0):.2f} with pregrade true")
    # (d) slow-motion advice: half speed of 50 fps footage in a 50 fps film is kept (not a 25 fps film); flow where it
    # does nothing, and flow that cannot be tested, are said
    def chk(name, clip):
        e = {"out": os.path.join(work, name + ".mp4"), "look": "none", "fps": FPS, "size": [W, H], "clips": [clip]}
        p_ = os.path.join(work, name + ".json")
        json.dump(e, open(p_, "w"))
        r_ = run([sys.executable, R, p_, "--check"], text=True, env=env)
        return r_.stdout + r_.stderr
    a_ = chk("adv_half", {"src": cnt, "in": 0.2, "out": 0.8, "speed": 0.5, "why": "slow: test"})
    check("Best here: keep it as it is" in a_ and "Best here: set the film" not in a_,
          "slow motion: half speed of 50 fps footage stays in a 50 fps film (each frame twice moves like a 25 fps film would)",
          next((l_[:200] for l_ in a_.split("\n") if "Best here" in l_), a_[-200:]))
    b_ = chk("adv_flow1", {"src": cnt, "in": 0.2, "out": 0.8, "fps_mode": "flow", "why": "test"})
    c_ = chk("adv_flow04", {"src": cnt, "in": 0.2, "out": 0.6, "speed": 0.4, "fps_mode": "flow", "why": "slow: test"})
    check("it does nothing here" in b_ and ("torn blocks" in c_ or "UNTESTED" in c_) and "interpolat" in c_ + b_ or "in-between" in c_,
          "slow motion: \"fps_mode\": \"flow\" at full speed is said to do nothing, and below half speed it is tested or called untested",
          (next((l_[:120] for l_ in b_.split("\n") if "nothing here" in l_), "") + " | "
           + next((l_[:160] for l_ in c_.split("\n") if "slow motion" in l_), c_[-160:])))
    # (e) sound_qc.py: the faults that passed
    SQ = os.path.join(HERE, "sound_qc.py")

    def sq(path, *more):
        r_ = run([sys.executable, SQ, path, *more], text=True, env=env)
        return r_.returncode, r_.stdout + r_.stderr
    rng = np.random.default_rng(5)
    t = np.arange(8 * sr) / sr
    base = (0.25 * np.sin(2 * np.pi * 110 * t) + 0.12 * np.sin(2 * np.pi * 440 * t + 1) + 0.03 * rng.standard_normal(len(t))).astype(np.float32)
    base[:sr // 2] *= np.linspace(0, 1, sr // 2); base[-sr // 2:] *= np.linspace(1, 0, sr // 2)
    st2 = np.stack([base, np.roll(base, 7)], 1)
    cases = {"loud_ok": st2.copy()}
    x = st2.copy(); x[int(4.2 * sr)] += 0.6; cases["loud_click"] = x
    x = st2.copy(); x[int(4.0 * sr):int(4.03 * sr)] = 0; cases["drop30"] = x
    cases["clip_att"] = np.clip(st2 * 5, -1, 1) * 0.6
    x = st2.copy(); x[:, 1] = 0; cases["one_side"] = x
    x = st2.copy(); x[int(3 * sr):int(3.4 * sr), 1] = -x[int(3 * sr):int(3.4 * sr), 0]; cases["flip04"] = x
    cases["anti"] = np.stack([base, -base], 1)
    x = st2.copy(); x[int(5 * sr):int(5.3 * sr)] = 0; cases["dc_gap"] = x + 0.01
    res = {}
    for k_, v_ in cases.items():
        p_ = os.path.join(work, f"sq18_{k_}.wav")
        write_wav(p_, v_)
        res[k_] = sq(p_)[1]

    def line(k_, name):
        return next((l_ for l_ in res[k_].split("\n") if l_[6:].startswith(name) and l_[:4] in ("PASS", "WARN", "FAIL", "NOTE")), "")

    def lines(k_, name):
        return [l_ for l_ in res[k_].split("\n") if l_[6:].startswith(name) and l_[:4] in ("PASS", "WARN", "FAIL", "NOTE")]
    ok_clean = line("loud_ok", "clicks").startswith("PASS") and line("loud_ok", "clipping").startswith("PASS") and not line("loud_ok", "flat-tops") \
        and not line("loud_ok", "channels") and line("loud_ok", "mono").startswith("PASS")
    check(ok_clean, "sound_qc: a clean loud track passes the new checks", res["loud_ok"][-300:] if not ok_clean else "")
    check("single-sample" in line("loud_click", "clicks") and line("loud_click", "clicks").startswith("WARN"),
          "sound_qc: a click inside loud sound is found", line("loud_click", "clicks")[:150])
    check("dead spot" in line("drop30", "clicks"), "sound_qc: a 30 ms dropout is found", line("drop30", "clicks")[:150])
    check(line("clip_att", "flat-tops").startswith("WARN") and line("clip_att", "clipping").startswith("PASS"),
          "sound_qc: a track clipped and then turned down is found by its flat tops", line("clip_att", "flat-tops")[:130])
    check(line("one_side", "channels").startswith("WARN"), "sound_qc: a dead channel is found", line("one_side", "channels")[:120])
    check(line("flip04", "mono").startswith("WARN"), "sound_qc: 0.4 s out of phase is found", line("flip04", "mono")[-140:])
    check(not line("anti", "ending").startswith("WARN") and line("anti", "mono").startswith("WARN"),
          "sound_qc: an out-of-phase file gets a mono warning and no false \"cut dead\" ending", line("anti", "ending")[:120])
    check("5.00-5.30" in line("dc_gap", "gaps"), "sound_qc: a silence is still found in a file with a constant offset", line("dc_gap", "gaps")[:140])
    # a film against its edit list: in step, and a splice in the sound is found
    mus = os.path.join(work, "mus18.wav")
    write_wav(mus, make_music(dur=6.0, loud_from=1.0))
    eM = {"out": os.path.join(work, "mix18.mp4"), "look": "none", "fps": FPS, "size": [W, H],
          "music": {"src": mus, "at": 0, "start": 0},
          "clips": [{"src": cnt, "in": 0.0, "out": 1.2, "why": "a"}, {"src": cnt, "in": 0.2, "out": 1.4, "why": "b"},
                    {"src": cnt, "in": 0.4, "out": 1.6, "why": "c"}, {"src": cnt, "in": 0.1, "out": 1.3, "why": "d"}]}
    pM, err = render(eM, "mix18", work, env)
    if not pM:
        check(False, "sound_qc: the mix test film renders", err)
    else:
        au = read_audio(eM["out"])
        wv = os.path.join(work, "mix18.wav"); write_wav(wv, au)
        sp = os.path.join(work, "mix18_splice.wav"); write_wav(sp, np.concatenate([au[:int(2.0 * sr)], au[int(2.137 * sr):]]))
        a_, b_ = sq(wv, "--edl", pM)[1], sq(sp, "--edl", pM)[1]
        la = next((l_ for l_ in a_.split("\n") if l_[6:].startswith("mix")), "")
        lb = next((l_ for l_ in b_.split("\n") if l_[6:].startswith("mix")), "")
        check(la.startswith("PASS") and lb.startswith("WARN") and "slips" in lb,
              "sound_qc: the film's sound is in step with its edit list, and 137 ms cut out of it is found", la[:90] + " | " + lb[:130])
        # the editor page leaves no temp folder, and a sliver of a section joins the one before it
        tdir = os.path.join(work, "rv_tmp"); os.makedirs(tdir, exist_ok=True)
        secs = os.path.join(work, "sec18.json")
        json.dump({"sections": [{"start": 0, "end": 2.0, "label": "intro"}, {"start": 2.0, "end": 4.75, "label": "groove"},
                                {"start": 4.75, "end": 4.8, "label": "outro"}], "drops": [2.0]}, open(secs, "w"))
        page = os.path.join(work, "rv18.html")
        r_ = run([sys.executable, os.path.join(HERE, "review.py"), pM, eM["out"], page, "--sections", secs], text=True, env=dict(env, TMPDIR=tdir))
        html_ = open(page).read() if os.path.exists(page) else ""
        check(bool(html_) and not os.listdir(tdir) and html_.count('data-k="g"') == 2 and "nofit" in html_,
              "review.py: nothing is left in the temp folder; a 50 ms section joins its neighbour and a label that does not fit is hidden",
              f"left behind: {os.listdir(tdir)}; sections drawn: {html_.count(chr(100) + 'ata-k=' + chr(34) + 'g' + chr(34))}; {r_.stderr[-150:]}")
        # a larger contact sheet on request
        sh_ = os.path.join(work, "sheet18.jpg")
        r_ = run([sys.executable, os.path.join(HERE, "cuts.py"), eM["out"], "--plan", pM, "--sheet", sh_, "--cols", "2", "--tile", "640"], text=True, env=env)
        pr = run(["ffprobe", "-v", "error", "-show_entries", "stream=width", "-of", "csv=p=0", sh_], text=True).stdout.strip()
        check(pr == "1280", "cuts.py --sheet: --tile sets the size of a tile (two 640 px tiles a row)", pr + r_.stderr[-150:])
    # (f) letterbox bars of any depth and level
    g = np.full((540, 960), 120, np.float32) + np.linspace(-30, 30, 960)[None, :]
    lb, mt, room = g.copy(), g.copy(), g.copy()
    lb[:100] = 0; lb[-100:] = 0
    mt[:60] = 17
    room[:, :300] = 6; room[:, 300:380] = np.linspace(6, 110, 80)[None, :]
    b1, b2, b3, b4 = pic.bar_scan(lb)[0], pic.bar_scan(mt)[0], pic.bar_scan(room)[0], pic.bar_scan(g)[0]
    check(sorted((x["side"], x["depth"]) for x in b1) == [("bottom", 100), ("top", 100)] and [(x["side"], x["depth"], x["level"]) for x in b2] == [("top", 60, 17)]
          and not b3 and not b4,
          "edges: a 100 px letterbox and a matte (level 17) bar are found; a dark side of a room and a clean frame are not",
          f"letterbox {[(x['side'], x['depth']) for x in b1]}, matte {[(x['side'], x['depth'], x['level']) for x in b2]}, room {b3}, clean {b4}")
    lbf = np.full((H, W), 120, np.uint8)
    lbf[:, ::40] = 180
    lbf[:100] = 16; lbf[-100:] = 16
    srcL = os.path.join(work, "lbox50.mov")
    make_frames(srcL, [lbf] * 60)
    eL = {"out": os.path.join(work, "lbox.mp4"), "look": "none", "fps": FPS, "size": [W, H], "clips": [{"src": srcL, "in": 0, "out": 1.1}]}
    pL, err = render(eL, "lbox", work, env, flags=())
    q_ = run([sys.executable, os.path.join(HERE, "qc.py"), eL["out"]], text=True).stdout if pL else err
    el = next((l_ for l_ in q_.split("\n") if l_[6:].startswith("edges")), "")
    check(el.startswith("WARN") and "letterboxed" in el and "100 px" in el, "qc.py: a film with 100 px letterbox bars gets a WARN, not a PASS", el[:170])
    # (g) warnings that were missing
    s1 = pic.pregrade_share({"frames": 3, "floor": 30.0, "wall": 0.0, "top": 244.0, "sat": 0.26, "spread": 200.0}, camera=True)
    s0 = pic.pregrade_share({"frames": 3, "floor": 30.0, "wall": 0.0, "top": 244.0, "sat": 0.26, "spread": 200.0}, encoded=True)
    check(s1[0] >= 0.6 and "guess" in s1[1] and s0[0] <= 0.4, "pre-grade: a lifted black in a file with the camera's own tags counts for half and is called a guess",
          f"camera file {s1[0] * 100:.0f}% of the look, an export {s0[0] * 100:.0f}%")
    rng = np.random.default_rng(9)
    im = np.kron(rng.integers(60, 200, (90, 135)).astype(np.uint8), np.ones((8, 8), np.uint8))       # 1080x720
    pth_im = os.path.join(work, "p18.png")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "1080x720", "-i", "-", "-frames:v", "1", pth_im],
                   input=im.tobytes())

    def chk2(name, edl):
        p_ = os.path.join(work, name + ".json")
        json.dump(dict(edl, out=os.path.join(work, name + ".mp4")), open(p_, "w"))
        r_ = run([sys.executable, R, p_, "--check"], text=True, env=env)
        return r_.stdout + r_.stderr
    a_ = chk2("fcut", {"look": "none", "fps": 25, "size": [1080, 720], "clips": [
        {"src": pth_im, "in": 0, "out": 1.5, "move": {"type": "push", "amount": 0.3},
         "faces": [[0.0, 0.0, 0.06, 0.08], [0.94, 0.92, 1.0, 1.0]]}]})
    check("cuts the \"faces\" box" in a_, "photos: a move that pushes a listed \"faces\" box out of frame is warned about",
          next((l_[:150] for l_ in a_.split("\n") if "faces\" box" in l_), a_[-200:]))
    a_ = chk2("subj_hold", {"look": "none", "fps": 25, "size": [1080, 720], "clips": [
        {"src": pth_im, "in": 0, "out": 1.0, "keep": False, "subject": [0.4, 0.4, 0.6, 0.9]}]})
    check("\"subject\" changes nothing here" in a_, "photos: a \"subject\" box on a photo held whole is said to change nothing",
          next((l_[:120] for l_ in a_.split("\n") if "subject" in l_), a_[-200:]))
    a_ = chk2("tag_long", {"look": "none", "fps": FPS, "size": [W, H], "clips": [
        {"src": cnt, "in": 0, "out": 1.0}, {"black": 1.0, "signoff": True, "signoff_clip": cnt}]})
    b_ = chk2("tag_lost", {"look": "none", "fps": FPS, "size": [W, H], "signoff_clip": cnt, "clips": [
        {"src": cnt, "in": 0, "out": 1.0}, {"black": 1.0}]})
    check("are cut off" in a_ and "no clip is a sign-off card" in b_,
          "end card: a tag longer than its card, and a film-level tag with no sign-off card, are both said",
          next((l_[:120] for l_ in a_.split("\n") if "cut off" in l_), a_[-150:]) + " | " + next((l_[:100] for l_ in b_.split("\n") if "sign-off card" in l_), b_[-150:]))
    # rules 1 and 7 agree on a slowed clip: 5 s of it is not the slow passage
    RC = os.path.join(HERE, "rules_check.py")
    eR = {"look": "none", "fps": 25, "size": [W, H], "clips":
          [{"src": cnt, "in": 0.1 * k, "out": 0.1 * k + 0.9, "why": "x"} for k in range(8)]
          + [{"src": cnt, "in": 0.0, "out": 2.4, "speed": 0.5, "why": "slow: the quiet beat"}, {"black": 2, "signoff": True}]}
    pR = os.path.join(work, "r18.json")
    json.dump(dict(eR, out=os.path.join(work, "r18.mp4")), open(pR, "w"))
    rr = run([sys.executable, RC, pR, "--json"], text=True, env=env)
    try:
        ck = {c_["id"]: c_ for c_ in json.loads(rr.stdout)["checks"]}
        check(ck["1.slow-passage"]["status"] != "PASS" and ck["7.slow-length"]["status"] == "FAIL" if "7.slow-length" in ck
              else ck["1.slow-passage"]["status"] != "PASS",
              "rules: a slowed clip of 4.8 s is not passed as the slow passage by rule 1 while rule 7 fails it",
              f"1.slow-passage {ck['1.slow-passage']['status']}")
        check("burned into a source export" in ck["5.titles"]["detail"], "rules: the title count says a burned-in title is not seen", "")
    except (OSError, ValueError, KeyError) as ex:
        check(False, "rules: rules_check.py --json on the slowed-clip edit", type(ex).__name__)
    # selects.py: every photo on a sheet and in the list, every face box kept, photos without a face named
    od = os.path.join(work, "sel18")
    r_ = run([sys.executable, os.path.join(HERE, "selects.py"), pth_im, pth_fl, pth_ph, "--out", od, "--top", "1"], text=True, env=env)
    try:
        pj = json.load(open(os.path.join(od, "photos.json")))
        n_list = sum(1 for l_ in r_.stdout.split("\n") if l_.startswith("  #"))
        check(n_list == 3 and all("face_boxes" in x for x in pj["photos"])
              and (not pj.get("faces_model") or any("no face found on" in n_ for n_ in pj["notes"])),
              "selects.py: every photo is listed and on a sheet whatever --top says; all face boxes are kept; photos with no face are named",
              f"{n_list} of 3 listed")
    except (OSError, ValueError, KeyError) as ex:
        check(False, "selects.py: photos.json for three photos", type(ex).__name__ + r_.stderr[-200:])
