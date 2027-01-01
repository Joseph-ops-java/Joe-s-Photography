"""test_picture.py — picture.py: lift, levels, edges, pre-grade, subject, panels, series (part 15 of the self-test).

a dark face is lifted over grade.face_floor through a soft window (black, the same dark elsewhere and
the window's edge are measured); the levels table has a row for every burst entry, split panel and
grid cell and reads a face on a clip marked "face": false; picture.edge_scan finds a black bar and a
corner wedge and passes a vignette, render.py warns of a bar and qc.py lists it; the pre-grade test
scales the look for a matte black, says so at --check and obeys "pregrade"; a punch keeps the
"subject" box and an asked amount that cuts it is warned about; a split panel keeps its photo's face
and says when faces cannot fit; face tracks, photo series, same-person groups and the spread order
"""
from common import *
from fixtures import *

PART = 15


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    plain, PF, src8b = PLAIN_LOOKS, PHOTO_FPS, ctx.fx.matte()
    land, port = ctx.fx.photos()
    rng = np.random.default_rng(7)                          # the generator the photo texture was drawn from,
    rng.integers(40, 215, (135, 240))                       # moved on past that draw
    # ---- 15. picture: local face lift, levels of every cell, edges, pre-grade, subject, panels, photo series
    sys.path.insert(0, HERE)
    import picture as pic
    # (a) a face at 37 of 255 in a dim room: lifted over the floor through a soft window; black, the far twin and the
    # room stay where they were, and the window has no edge (the change falls off by under 3 levels a pixel)
    dim = np.full((H, W), 170, np.uint8)                        # a lit room, so the whole frame is not lifted
    dim[40:480, 60:460] = 48                                    # a dark figure; the face box is its middle
    dim[40:480, 600:900] = 48                                   # a second one, with no face named
    dim[H - 50:, :50] = 16
    fb = [200 / W, 150 / H, 320 / W, 330 / H]
    srcA = os.path.join(work, "dim50.mov")
    make_frames(srcA, [dim] * 40)
    ys = {}
    for nm, face in (("lift_on", fb), ("lift_off", False)):
        e_ = {"out": os.path.join(work, nm + ".mp4"), "look": "club", "looks": plain, "fps": FPS, "size": [W, H], "pregrade": False,
              "clips": [{"src": srcA, "in": 0, "out": 0.6, "face": face, "faces": False}]}
        p_, err = render(e_, nm, work, env, flags=("--no-luts",))
        ys[nm] = read_full(e_["out"]) if p_ else None
    if ys["lift_on"] is None or ys["lift_off"] is None:
        check(False, "local lift: renders", err)
    else:
        on, of = ys["lift_on"], ys["lift_off"]
        floor = json.load(open(os.path.join(os.path.dirname(HERE), "style.json")))["grade"]["face_floor"]
        fa, fo = float(np.median(on[170:310, 215:305])), float(np.median(of[170:310, 215:305]))
        d = on - of
        twin = float(np.median(d[60:460, 620:880]))             # what the frame-wide exposure did to the same dark
        blk = float(on[H - 40:, :40].mean()), float(of[H - 40:, :40].mean())
        ring = d[50:470, 70:450]                                # inside the dark figure, face box included
        sm_ = ring[:420 // 10 * 10, :380 // 10 * 10].reshape(42, 10, 38, 10).mean((1, 3))    # 10 px blocks: 8-bit steps averaged out
        step = max(float(np.abs(np.diff(sm_, axis=0)).max()), float(np.abs(np.diff(sm_, axis=1)).max())) / 10
        corner = float(np.median(d[50:70, 70:90]))
        check(fa >= floor and fa > fo + 6, f"local lift: a dark face ends over the floor of {floor}", f"{fo:.0f} without, {fa:.0f} with")
        check(fa - fo > twin + 6 and abs(blk[0] - blk[1]) < 1.5 and blk[0] < 12 and corner < twin + 3,
              "local lift: black and the dark away from the face stay put",
              f"face +{fa - fo:.0f}, the same dark far away +{twin:.0f}, 150 px from the face +{corner:.0f}; black {blk[1]:.1f} -> {blk[0]:.1f}")
        check(step < 1.2, "local lift: the window has no edge (no halo line)",
              f"steepest fall of the lift across the dark around the face {step:.2f} levels a pixel (a lift of {fa - fo:.0f})")
        lv = run([sys.executable, R, os.path.join(work, "lift_off.json"), e_["out"], "--levels"], text=True, env=env).stdout
        check("clips[0]" in lv and "face" not in lv.split("clips[0]")[1].split("\n")[0], "levels: \"face\": false with \"faces\": false reads no face", lv[-200:])
    # (b) "face": false switches the exposure off and nothing else: a listed face is still read, and warned about
    e_ = {"out": os.path.join(work, "sil.mp4"), "look": "club", "looks": plain, "fps": FPS, "size": [W, H], "pregrade": False,
          "clips": [{"src": srcA, "in": 0, "out": 0.6, "face": False, "faces": [fb]},
                    {"burst": [{"src": srcA, "in": 0.1, "face": fb}, {"src": srcA, "in": 0.2}], "frames": 8},
                    {"split": [{"src": srcA, "in": 0, "face": fb}, {"src": srcA, "in": 0}], "dur": 0.4},
                    {"grid": [{"src": srcA, "in": 0}] * 4, "dur": 0.4}]}
    p_, err = render(e_, "sil", work, env, flags=("--no-luts",))
    if not p_:
        check(False, "levels: film with burst, split and grid renders", err)
    else:
        r = run([sys.executable, R, p_, e_["out"], "--levels"], text=True, env=env)
        lv = r.stdout + r.stderr
        rows = [l.split()[0] for l in lv.split("\n") if l.strip().startswith("clips[")]
        want = ["clips[0]", "clips[1].burst[0]", "clips[1].burst[1]", "clips[2].split[0]", "clips[2].split[1]"] + [f"clips[3].grid[{k}]" for k in range(4)]
        check(rows == want, "levels: one row per clip, burst entry, split panel and grid cell", str(rows))
        l0 = next((l for l in lv.split("\n") if l.strip().startswith("clips[0] ")), "")
        check("other faces" in l0 and any("clips[0]" in l and "listed in \"faces\"" in l for l in lv.split("\n") if l.startswith("warning")),
              "levels: a face on a clip marked \"face\": false is read and warned about, not lifted", l0.strip()[-80:])
        check(f"clips[{2}].split[0]" in lv and "face" in next(l for l in lv.split("\n") if l.strip().startswith("clips[2].split[0]")),
              "levels: the face of a split panel is read inside its panel", "")
    # (c) black bars and wedges
    g = np.full((540, 960), 120, np.float32) + np.linspace(-30, 30, 960)[None, :]
    bar, wedge, vig, dark = g.copy(), g.copy(), g.copy(), g.copy()
    bar[:, :14] = 2
    yy, xx = np.mgrid[0:540, 0:960]
    wedge[(xx < 30 - yy * 30 / 200)] = 3
    vig *= np.clip(1.15 - 1.3 * (((xx - 480) / 480) ** 2 + ((yy - 270) / 270) ** 2), 0, 1)
    dark[:, :200] = 4
    dark[:, 200:260] = np.linspace(4, 110, 60)[None, :]
    fb_, fw_ = pic.edge_scan(bar), pic.edge_scan(wedge)
    check(any(x["kind"] == "bar" and x["side"] == "left" for x in fb_) and any(x["kind"] == "wedge" for x in fw_)
          and not pic.edge_scan(g) and not pic.edge_scan(vig) and not pic.edge_scan(dark),
          "edges: a black bar and a corner wedge are found; a clean frame, a vignette and a dark side with a soft border pass",
          f"bar {[(x['kind'], x['side']) for x in fb_]}, wedge {[(x['kind'], x['side']) for x in fw_]}, clean {pic.edge_scan(g)}, "
          f"vignette {pic.edge_scan(vig)}, dark side {pic.edge_scan(dark)}")
    barf = np.full((H, W), 120, np.uint8)
    barf[:, :20] = 2
    srcB = os.path.join(work, "bar50.mov")
    make_frames(srcB, [barf] * 40)
    e_ = {"out": os.path.join(work, "bar.mp4"), "look": "none", "fps": FPS, "size": [W, H], "clips": [{"src": srcB, "in": 0, "out": 0.7}]}
    p_, err = render(e_, "bar", work, env, flags=())
    q_ = run([sys.executable, os.path.join(HERE, "qc.py"), e_["out"]], text=True).stdout if p_ else err
    check(bool(p_) and "warning: edges: clips[0]" in LOG.get("bar", "") + err and any(l.startswith("NOTE  edges") and "bar" in l for l in q_.split("\n")),
          "edges: render.py warns of a black bar in a clip and qc.py lists it with its times",
          (LOG.get("bar", "")[-200:] + " | " + "".join(l for l in q_.split("\n") if "edges" in l))[-300:])
    q_ = run([sys.executable, os.path.join(HERE, "qc.py"), os.path.join(work, "lift_on.mp4")], text=True).stdout
    check(any(l.startswith("PASS  edges") for l in q_.split("\n")), "edges: qc.py passes a film without bars", "".join(l for l in q_.split("\n") if "edges" in l))
    # (d) pre-grade: a matte black is measured and the look scaled down; a deep black is left alone; the override wins
    rgbm = np.repeat(np.clip(rng.normal(90, 40, (3, 90, 160, 1)), 0, 255), 3, axis=3)
    deep, matte = rgbm.copy(), rgbm * (229 / 255) + 26
    sd_, sm_ = pic.pregrade_share(pic.pregrade_stats(deep)), pic.pregrade_share(pic.pregrade_stats(matte))
    check(sd_[0] == 1.0 and sm_[0] <= pic.PREGRADE["keep_min"] + 0.01, "pre-grade: a black floor at 26 scales the look down, a deep black does not",
          f"deep {sd_}, matte {sm_}")
    outs = {}
    for nm, pg in (("pg_auto", None), ("pg_off", False), ("pg_half", 0.5)):
        e_ = {"out": os.path.join(work, nm + ".mp4"), "look": "club", "fps": FPS, "size": [W, H],
              "clips": [dict({"src": src8b, "in": 0, "out": 0.6, "face": False}, **({} if pg is None else {"pregrade": pg}))]}
        json.dump(e_, open(os.path.join(work, nm + ".json"), "w"))
        outs[nm] = run([sys.executable, R, os.path.join(work, nm + ".json"), "--check", "--no-luts"], text=True, env=env)
    t_ = {k: v.stdout + v.stderr for k, v in outs.items()}
    check("pre-grade:" in t_["pg_auto"] and "already graded" in t_["pg_auto"] and "already graded" not in t_["pg_off"]
          and "50%" in t_["pg_half"], "pre-grade: --check says what it decided; \"pregrade\": false and a share override it",
          " | ".join(next((l for l in t_[k].split("\n") if "pre-grade" in l), "-")[:110] for k in t_))
    # photos of one film that disagree: said at --check with the film-level answer; "pregrade": true gives one share
    pgs = []
    for nm, arr in (("pgdeep", deep[0]), ("pgmatte", matte[0])):
        pth_ = os.path.join(work, nm + ".png")
        run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "160x90", "-i", "-", "-vf", f"scale={W}:{H}:flags=neighbor", "-frames:v", "1", pth_],
            input=np.clip(arr, 0, 255).astype(np.uint8).tobytes())
        pgs.append(pth_)
    outs = {}
    for nm, pg in (("pgmix_auto", None), ("pgmix_true", True)):
        e_ = dict({"out": os.path.join(work, nm + ".mp4"), "look": "club", "size": [W, H],
                   "clips": [{"src": p_, "in": 0, "out": 1.0, "face": False} for p_ in pgs]}, **({} if pg is None else {"pregrade": pg}))
        json.dump(e_, open(os.path.join(work, nm + ".json"), "w"))
        v = run([sys.executable, R, os.path.join(work, nm + ".json"), "--check", "--no-luts"], text=True, env=env)
        outs[nm] = v.stdout + v.stderr
    check("the photos disagree: 1 of 2" in outs["pgmix_auto"] and "\"pregrade\": true on the film" in outs["pgmix_auto"]
          and "disagree" not in outs["pgmix_true"] and outs["pgmix_true"].count("already graded (35%)") == 2,
          "pre-grade: photos of one film that disagree are named at --check; \"pregrade\": true on the film gives every photo one share",
          " | ".join(next((l for l in outs[k].split("\n") if "disagree" in l or "set:" in l), "-")[:120] for k in outs))
    e_ = {"out": "x.mp4", "look": "club", "fps": FPS, "size": [W, H], "clips": [{"src": src8b, "in": 0, "out": 0.6, "pregrade": "yes"}]}
    json.dump(e_, open(os.path.join(work, "pg_bad.json"), "w"))
    r = run([sys.executable, R, os.path.join(work, "pg_bad.json"), "--check"], text=True, env=env)
    check(r.returncode != 0 and "pregrade" in r.stderr, "pre-grade: a wrong \"pregrade\" value is refused", r.stderr[-150:])
    # (e) a punch aims at the face and the subject together; an asked amount that cuts the subject is warned about
    subj = [0.70, 0.60, 0.95, 0.98]
    fcs = [0.10, 0.10, 0.30, 0.50]
    res = {}
    for nm, mv in (("sub_auto", {"type": "punch", "at": 0.3}), ("sub_big", {"type": "punch", "at": 0.3, "amount": 0.6})):
        e_ = {"out": "x.mp4", "look": "none", "fps": PF, "size": [W, H],
              "clips": [{"src": land, "in": 0, "out": 0.8, "face": fcs, "faces": False, "subject": subj, "move": mv}]}
        json.dump(e_, open(os.path.join(work, nm + ".json"), "w"))
        r = run([sys.executable, R, os.path.join(work, nm + ".json"), "--check"], text=True, env=env)
        res[nm] = r.stdout + r.stderr
    check('cuts the "subject" box' not in res["sub_auto"] and 'cuts the "subject" box' in res["sub_big"],
          "photos: a punch stays wide enough for the \"subject\" box; an asked amount that cuts it is warned about",
          next((l for l in res["sub_big"].split("\n") if "subject" in l), res["sub_big"][-200:])[:200])
    # (f) split panels: the panel slides to hold a photo's face whole; faces too far apart for the panel are said
    res = {}
    for nm, fcs_ in (("cell_fit", [[0.04, 0.3, 0.16, 0.6]]), ("cell_wide", [[0.04, 0.3, 0.16, 0.6], [0.80, 0.3, 0.92, 0.6]])):
        e_ = {"out": os.path.join(work, nm + ".mp4"), "look": "none", "fps": PF, "size": [W, H], "clips": [
            {"split": [{"src": land, "in": 0, "face": fcs_[0], "faces": fcs_[1:] or False}, {"src": land, "in": 0, "keep": False},
                       {"src": land, "in": 0, "keep": False}], "dur": 0.4, "bleed": True}]}
        json.dump(e_, open(os.path.join(work, nm + ".json"), "w"))
        r = run([sys.executable, R, os.path.join(work, nm + ".json"), "--check"], text=True, env=env)
        res[nm] = r.stdout + r.stderr
    check("warning: split:" not in res["cell_fit"] and "warning: split: clips[0].split[0]" in res["cell_wide"] and "With 2 panels" in res["cell_wide"],
          "split: a panel slides to keep its photo's face whole; faces that cannot fit are warned about with the alternative",
          next((l for l in res["cell_wide"].split("\n") if "split:" in l), res["cell_wide"][-200:])[:260])
    # (g) tracks, series and spread
    tr = pic.link_tracks([[([0.1 + 0.1 * k, 0.2, 0.2 + 0.1 * k, 0.4], 0.9)] for k in range(5)], [0.25 * k for k in range(5)])
    b_ = pic.track_box(tr[0], 0.375) if tr else None
    check(len(tr) == 1 and tr[0]["share"] == 1.0 and abs(b_[0] - 0.25) < 1e-6 and pic.match_track(tr, [0.1, 0.2, 0.2, 0.4]) is tr[0],
          "faces: detections of a moving face are joined into one track and read between sightings", str(b_))
    def pic_(col, shirt, fx):
        im = np.zeros((120, 180, 3), np.uint8) + np.array(col, np.uint8)
        x0 = int(fx * 180)
        im[4:20, x0 - 4:x0 + 28] = (25, 22, 20)
        im[20:50, x0:x0 + 24] = (150, 110, 90)
        im[55:120, x0 - 14:x0 + 38] = shirt
        return pic.photo_signature(im, [[x0 / 180, 20 / 120, (x0 + 24) / 180, 50 / 120]])
    sg_ = [pic_((40, 90, 90), (200, 30, 30), 0.3), pic_((41, 91, 90), (200, 30, 30), 0.31), pic_((120, 60, 20), (30, 30, 200), 0.6),
           pic_((20, 20, 60), (200, 30, 30), 0.7), pic_((90, 90, 90), (30, 200, 40), 0.2)]
    ser, ppl = pic.find_series(sg_)
    od, cl = pic.spread_order(list(range(5)), ser, ppl)
    check([0, 1] in [sorted(s_) for s_ in ser] and any({0, 1, 3} <= set(p_) for p_ in ppl) and cl == 0
          and all(not ({od[k], od[k + 1]} <= {0, 1, 3}) for k in range(4)),
          "photos: the same frame again and the same person (by clothes) are grouped, and the spread keeps them apart",
          f"series {ser}, people {ppl}, order {od}, clashes {cl}")
