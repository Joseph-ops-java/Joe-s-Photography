"""test_motion.py — motion and look (clip chains, fx, ramps, cadence, transitions, grain, focus).

selftest.py finds this file by its name and runs test(ctx). Run it alone with
`python3 scripts/selftest.py --only motion`. What is proved here: the accumulated shutter on fast clips, whip and zoom
transitions and their handles, the flash and strobe that keep black, the grain plate and what an encode leaves of it,
letterbox, inset, the extra fx, fisheye-full, "stabilise" and the motion keys' errors.

How to add a check. Inside test(ctx), build what you need in ctx.work, run the script, and say what you found:

    cnt = ctx.fx.counter()                      # a shared synthetic source (tests/fixtures.py lists them all)
    edl = {"out": os.path.join(work, "motion_a.mp4"), "look": "none", "fps": FPS, "size": [W, H],
           "clips": [{"src": cnt, "in": 0.2, "out": 0.6}]}
    path, err = render(edl, "motion_a", work, env)            # a draft; flags=() for a full render, ("--no-luts",) ...
    check(bool(path), "motion: the film renders", err)          # check(ok, "what is tested", "detail shown beside it")
    r = run([sys.executable, R, path, "--check"], text=True, env=env)
    check("warning:" not in r.stdout, "motion: nothing is warned about", r.stdout[-200:])

Rules: one check() per thing proved, worded as the behaviour ("motion: a rotated clip comes out upright"), with the
measured number in the detail. Start every name with "motion: " or the script's name. Files go in ctx.work only (it is
under TMPDIR and removed at the end; --keep leaves it). Pass env=env to every script you run, so caches and temp
files stay inside ctx.work. A source several files need goes in tests/fixtures.py; helpers in tests/common.py.
Long sections can be split into functions called from test(ctx). An exception stops this file with one FAIL and
the other files still run, so a render that fails should be a check(False, ...) and an early return, not a crash.
"""
from common import *
from fixtures import *




def _src(path, vf, dur=3.0, fps=FPS):
    """A synthetic source: lavfi testsrc2 through `vf`, lossless."""
    if not os.path.exists(path):
        run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={W}x{H}:r={fps}:d={dur}", "-vf", vf + ",format=yuv420p",
             "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", path])
    return path


def _parts(edl, work, name):
    """Render every group of an edit list to its lossless part, in process: ([frames of each part], Render, warnings)."""
    import render as rd
    path = os.path.join(work, name + ".json")
    json.dump(edl, open(path, "w"))
    rd.WARN.clear()
    r = rd.Render(json.load(open(path)), path, cache=False, no_luts=True)
    r.mode = "render"
    r.validate(); r.choose_format(); r.build_timeline(); r.motion_plan()
    r.tmp = r.make_tmp()
    r.font = r.mono = rd.FONT_DEFAULTS[-1] if os.path.exists(rd.FONT_DEFAULTS[-1]) else rd.FONT_DEFAULTS[0]
    try:
        out = [read_frames(r.render_group(gi, g)) for gi, g in enumerate(r.groups)]
    finally:
        shutil.rmtree(r.tmp, ignore_errors=True)
    return out, r, list(rd.WARN)


def _edge(f, axis=1):
    return float(np.abs(np.diff(f, axis=axis)).mean())


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    import render as rd
    os.environ["TMPDIR"] = env.get("TMPDIR", os.environ.get("TMPDIR", "/tmp"))
    tempfile.tempdir = None
    pan = _src(os.path.join(work, "mo_pan.mov"), "scroll=h=0.008")                 # the whole picture slides 7.68 px a frame
    pan2 = _src(os.path.join(work, "mo_pan2.mov"), "hue=h=90,scroll=h=-0.003,negate")
    base = {"look": "none", "fps": FPS, "size": [W, H]}

    # ---- 5.1 accumulated shutter
    ramp = [[0, 1], [0.4, 4], [1.2, 1]]
    try:
        (full,), rf, _ = _parts(dict(base, out=os.path.join(work, "mo_a.mp4"), clips=[{"src": pan, "in": 0.2, "out": 1.8, "ramp": ramp}]), work, "mo_a")
        (sharp,), _, _ = _parts(dict(base, out=os.path.join(work, "mo_b.mp4"), shutter="sharp",
                                     clips=[{"src": pan, "in": 0.2, "out": 1.8, "ramp": ramp}]), work, "mo_b")
        same = [bool(np.array_equal(full[i], sharp[i])) for i in range(min(len(full), len(sharp)))]
        fast = [i for i in range(21, 29)]
        ratio = float(np.mean([_edge(full[i]) for i in fast]) / np.mean([_edge(sharp[i]) for i in fast]))
        check(len(full) == len(sharp) == 50, "motion: a ramp with the accumulated shutter has the same number of frames as without",
              f"{len(full)} and {len(sharp)} frames, planned 50")
        check(all(same[:19]) and all(same[31:]), "motion: the 1x stretches of a ramped clip are bit-identical with and without the shutter",
              f"identical frames: {sum(same[:19])} of 19 before the fast part, {sum(same[31:])} of {len(same[31:])} after it")
        check(ratio <= 0.8, "motion: the fast part of a ramp loses at least 20% of its edge energy (frames are averaged, not dropped)",
              f"edge energy {ratio:.2f} of the sharp render's over frames 21-28 (4x)")
        note = [n for n in rf.slow_notes if n.startswith("shutter:")]
        check(bool(note) and "average of up to 4 source frames" in note[0], "motion: --check says what the shutter does to a fast clip",
              (note or ["no note"])[0][:110])
    except Exception as ex:
        check(False, "motion: a ramp renders with the accumulated shutter", f"{type(ex).__name__}: {str(ex)[-300:]}")
    try:                                                    # 50 fps footage in a 25 fps film: pairs averaged
        e25 = dict(base, fps=25, out=os.path.join(work, "mo_c.mp4"), clips=[{"src": pan, "in": 0.2, "out": 1.0}])
        (f25,), _, _ = _parts(e25, work, "mo_c")
        (s25,), _, _ = _parts(dict(e25, shutter="sharp"), work, "mo_d")
        ratio = float(np.mean([_edge(x) for x in f25[2:18]]) / np.mean([_edge(x) for x in s25[2:18]]))
        check(len(f25) == len(s25) == 20 and ratio <= 0.8,
              "motion: 50 fps footage in a 25 fps film averages each pair of frames by default and drops one with \"shutter\": \"sharp\"",
              f"{len(f25)} frames, edge energy {ratio:.2f} of the sharp render's")
    except Exception as ex:
        check(False, "motion: 50 fps footage in a 25 fps film averages each pair of frames by default", f"{type(ex).__name__}: {str(ex)[-300:]}")
    # a cut inside the span: no averaging across it, unless the clip insists
    two = os.path.join(work, "mo_two.mov")
    run(["ffmpeg", "-v", "error", "-y", "-i", pan, "-i", pan2, "-filter_complex",
         "[0:v]trim=end_frame=50[a];[1:v]trim=end_frame=100[b];[a][b]concat=n=2:v=1:a=0", "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", two])
    try:
        e = dict(base, out=os.path.join(work, "mo_e.mp4"), clips=[{"src": two, "in": 0.2, "out": 2.6, "speed": 4}])
        _, r1, _ = _parts(e, work, "mo_e")
        k_auto = r1.shutter_k(r1.items[0]["c"])
        e["clips"][0]["shutter"] = "full"
        _, r2, _ = _parts(e, work, "mo_f")
        k_forced = r2.shutter_k(r2.items[0]["c"])
        said = [n for n in r1.slow_notes if "cut or flash at 1.00 s" in n]
        check(k_auto == 1 and k_forced == 4 and bool(said),
              "motion: a fast clip whose source cuts inside the span is not averaged (two shots would mix), and says so; \"shutter\": \"full\" on the clip overrides",
              f"frames averaged: {k_auto} by default, {k_forced} when forced; note: {(said or ['none'])[0][:90]}")
    except Exception as ex:
        check(False, "motion: a fast clip whose source cuts inside the span is not averaged", f"{type(ex).__name__}: {str(ex)[-300:]}")

    # footage with twice the film's frames: the note must say what happens to the normal-speed frames
    try:
        half = dict(base, fps=FPS // 2)
        _, r0, _ = _parts(dict(half, out=os.path.join(work, "mo_r0.mp4"), clips=[{"src": pan, "in": 0.2, "out": 1.0}]), work, "mo_r0")
        _, r3, _ = _parts(dict(half, out=os.path.join(work, "mo_r3.mp4"), clips=[{"src": pan, "in": 0.2, "out": 1.8, "ramp": [[0, 1], [0.4, 4], [1.2, 1]]}]), work, "mo_r3")
        n0 = [n for n in r0.slow_notes if n.startswith("shutter:")]
        n3 = [n for n in r3.slow_notes if n.startswith("shutter:")]
        check(bool(n0) and "average of 2 source frames" in n0[0] and "\"sharp\"" in n0[0] and bool(n3) and "untouched" not in n3[0]
              and "1x stretches are the average of 2" in n3[0] and not any("untouched" in n for n in n0),
              "motion: in a 25 fps film of 50 fps footage the shutter note says every frame is two source frames averaged, 1x included (it used to say 1x is untouched)",
              f"{(n0 or ['none'])[0][:120]} | {(n3 or ['none'])[0][-120:]}")
    except Exception as ex:
        check(False, "motion: the shutter note in a 25 fps film of 50 fps footage", f"{type(ex).__name__}: {str(ex)[-300:]}")

    # ---- 5.2 whip and zoom
    for trans, label in (("whip", "whip"), ("whip-up", "whip-up"), ("zoom", "zoom")):
        try:
            e = dict(base, out=os.path.join(work, f"mo_{label}.mp4"),
                     clips=[{"src": pan, "in": 0.5, "out": 1.1}, {"src": pan2, "in": 0.6, "out": 1.2, "trans": trans, "trans_dur": 0.2}])
            (fr,), r, warns = _parts(e, work, f"mo_{label}")
            ax = 0 if trans == "whip-up" else 1              # edges across the direction of travel
            sa, sb = float(np.mean([_edge(fr[i], ax) for i in (5, 10, 15)])), float(np.mean([_edge(fr[i], ax) for i in (45, 50, 55)]))
            ed = [_edge(fr[i], ax) / (sa if i < 30 else sb) for i in range(25, 35)]   # the 10 frames of the transition (cut at 30, k = 5)
            lo, hi = float(np.mean(fr[5:20])), float(np.mean(fr[40:55]))
            means = [float(x.mean()) for x in fr[25:35]]
            ok_n = len(fr) == 60
            if trans == "zoom":
                check(ok_n and min(ed) < 0.6 and ed[0] > 0.6 and ed[0] > 1.3 * min(ed) and min(means) > min(lo, hi) - 25,
                      "motion: a zoom transition starts sharp, softens as the picture rushes in and shows no dark frame",
                      f"{len(fr)} frames; edge energy against a sharp frame: " + " ".join(f"{x:.2f}" for x in ed))
            else:
                mid = float(np.mean(ed[3:7]))
                check(ok_n and mid <= 0.4 and ed[0] >= 1.3 * mid and ed[-1] >= 1.3 * mid and ed[0] > ed[2] and ed[-1] > ed[-3]
                      and min(means) > min(lo, hi) - 25,
                      f"motion: a {label}'s blur follows its eased travel: least at its two ends, most in the middle, no dark frame, frame count kept",
                      f"{len(fr)} frames; edge energy against a sharp frame: " + " ".join(f"{x:.2f}" for x in ed))
            if trans == "whip":
                nt = [n for n in r.slow_notes if n.startswith("transition:")]
                check(bool(nt) and "runs on to 1.20 s (0.10 s past its out)" in nt[0] and "starts at 0.50 s (0.10 s before its in)" in nt[0],
                      "motion: --check prints the source seconds each transition handle shows", (nt or ["no note"])[0][:200])
        except Exception as ex:
            check(False, f"motion: a {label} transition renders", f"{type(ex).__name__}: {str(ex)[-300:]}")
    # a handle that would cross a cut in the source: the chosen frame is held, nothing unchosen shows
    cutsrc = os.path.join(work, "mo_cut.mov")
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=white:s={W}x{H}:r={FPS}:d=1", "-i", pan, "-filter_complex",
         "[1:v]eq=brightness=-0.25[b];[0:v][b]concat=n=2:v=1:a=0", "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", cutsrc])
    try:
        dark = _src(os.path.join(work, "mo_dark.mov"), "eq=brightness=-0.25,scroll=h=0.002")
        e = dict(base, out=os.path.join(work, "mo_h.mp4"),
                 clips=[{"src": dark, "in": 0.5, "out": 1.1}, {"src": cutsrc, "in": 1.02, "out": 1.8, "trans": "whip"}])
        (fr,), r, warns = _parts(e, work, "mo_h")
        w_ = [x for x in warns if x.startswith("transition:")]
        body = float(np.mean(fr[40:55]))
        peak = max(float(x.mean()) for x in fr[22:38])
        check(bool(w_) and "cuts or flashes at 1.00 s" in w_[0] and bool(r.items[1].get("hold_lead")) and peak < body + 12,
              "motion: a transition handle that would cross a cut in the source is warned about and the first chosen frame is held (no unchosen frame shows)",
              f"brightest transition frame {peak:.0f} against the clip's own {body:.0f} (the shot before the cut is white, 235); warning: {(w_ or ['none'])[0][:80]}")
    except Exception as ex:
        check(False, "motion: a transition handle that would cross a cut in the source is held", f"{type(ex).__name__}: {str(ex)[-300:]}")

    # a burst on the drop followed by the film's one whip (or zoom): the short shared piece must join the rest
    for trans in ("whip", "zoom", "dissolve"):
        try:
            # at 1280 wide the whip's first sub-frame is already a few pixels over size (it was the shape of that
            # frame, not square pixels, that the join refused)
            e = dict(base, out=os.path.join(work, f"mo_b{trans}.mp4"), size=[1280, 720],
                     clips=[{"src": pan, "in": 0.5, "out": 0.9},
                            {"burst": [{"src": pan, "in": 1.0}, {"src": pan2, "in": 1.4}], "frames": 3},
                            {"src": pan2, "in": 0.6, "out": 1.2, "trans": trans}])
            parts, r, warns = _parts(e, work, f"mo_b{trans}")
            n = sum(len(x) for x in parts)
            check(n == r.nframes and n > 0, f"motion: a {trans} into the clip after a burst renders, frame count kept",
                  f"{n} frames rendered, {r.nframes} planned")
        except Exception as ex:
            check(False, f"motion: a {trans} into the clip after a burst renders", f"{type(ex).__name__}: {str(ex)[-300:]}")

    # a transition after a black gap is dropped, and said; a letterbox on an upright frame draws nothing, and says so;
    # a default inset stays inside the bars; levels read the faces of an inset of the clip itself inside the inset
    try:
        rd.WARN.clear()
        e = dict(base, out=os.path.join(work, "mo_gap.mp4"), size=[H, W], letterbox=2.39,
                 clips=[{"src": pan, "in": 0.2, "out": 0.6}, {"black": 0.2}, {"src": pan2, "in": 0.2, "out": 0.6, "trans": "whip"}])
        pth = os.path.join(work, "mo_gap.json")
        json.dump(e, open(pth, "w"))
        r = rd.Render(json.load(open(pth)), pth, cache=False, no_luts=True)
        r.mode = "check"
        r.validate(); r.choose_format(); r.build_timeline(); r.motion_plan()
        wl = list(rd.WARN)
        check(any("\"trans\": \"whip\" follows a black gap" in x and "clips[2]" in x for x in wl),
              "motion: a \"trans\" on the clip after a black gap is ignored with a warning, not silently", str([x[:90] for x in wl]))
        check(r.letterbox_bar() == 0 and any(x.startswith("letterbox:") and "taller than wide" in x for x in wl),
              "motion: a letterbox on an upright (9:16) frame draws no bars and warns at --check", str([x[:100] for x in wl if "letterbox" in x]))
        rd.WARN.clear()
        e = dict(base, out=os.path.join(work, "mo_lbi.mp4"), letterbox=2.39,
                 clips=[{"src": pan, "in": 0.2, "out": 0.6, "inset": {"src": pan2, "in": 0.3, "scale": 0.5}},
                        {"src": pan, "in": 0.8, "out": 1.2, "inset": {"src": pan2, "in": 0.3, "scale": 0.5, "at": [0.7, 0.9]}}])
        pth = os.path.join(work, "mo_lbi.json")
        json.dump(e, open(pth, "w"))
        r = rd.Render(json.load(open(pth)), pth, cache=False, no_luts=True)
        r.mode = "check"
        r.validate(); r.choose_format(); r.build_timeline(); r.motion_plan()
        bar = r.letterbox_bar()
        iw, ih, bd, cx, cy = r.inset_rect(r.items[0]["c"], W, H)
        check(bar > 0 and cy + ih / 2 + bd <= H - bar and cy - ih / 2 - bd >= bar and sum("runs under the letterbox bar" in x for x in rd.WARN) == 1,
              "motion: an inset at its default place sits wholly between the letterbox bars; one placed under a bar with \"at\" is warned about",
              f"bars {bar} px of {H}; inset {cy - ih / 2 - bd:.0f}-{cy + ih / 2 + bd:.0f}; warnings: {[x[:60] for x in rd.WARN if 'inset' in x]}")
        sq = _src(os.path.join(work, "mo_sq.mov"), "geq=lum='if(between(X,W*0.05,W*0.17)*between(Y,H*0.06,H*0.26),220,30)':cb=128:cr=128", dur=1.5)
        fb = [0.05, 0.06, 0.17, 0.26]
        e = dict(base, out=os.path.join(work, "mo_insf.mp4"), clips=[{"src": sq, "in": 0.2, "out": 1.0, "face": fb, "inset": {"src": "self", "pop": False}}])
        path, err = render(e, "mo_insf", work, env)
        rows = json.loads(run([sys.executable, R, path, e["out"], "--levels", "--json"], text=True, env=env).stdout)["rows"] if path else []
        f0 = next((f_ for f_ in (rows[0]["faces"] if rows else []) if f_["role"] == "face"), None)
        want = [0.19 + 0.62 * v for v in fb]
        check(f0 is not None and max(abs(a_ - b_) for a_, b_ in zip(f0["box"], want)) < 0.02 and f0["luma"] > 190,
              "motion: with an inset of the clip itself, the levels read its face inside the inset, not on the blurred copy behind it",
              f"face box {f0 and f0['box']} (inside the inset: {[round(v, 3) for v in want]}), luma {f0 and f0['luma']} {err[-200:]}")
    except Exception as ex:
        check(False, "motion: gap before a transition, upright letterbox, inset inside the bars, inset face levels", f"{type(ex).__name__}: {str(ex)[-400:]}")

    # ---- 5.3 flash and strobe
    tex = ctx.fx.texture()
    try:
        ef = dict(base, out=os.path.join(work, "mo_fl.mp4"), clips=[{"src": tex, "in": 0.1, "out": 0.7, "fx": ["flash"]}])
        (fl,), _, _ = _parts(ef, work, "mo_fl")
        (pl,), _, _ = _parts(dict(ef, clips=[{"src": tex, "in": 0.1, "out": 0.7}]), work, "mo_pl")
        p1f, p1p = float(np.percentile(fl[0], 1)), float(np.percentile(pl[0], 1))
        up = [float((fl[i] - pl[i]).mean()) for i in range(12)]
        check(abs(p1f - p1p) <= 10 and up[0] > 40 and up[0] > up[1] > up[2] > up[3] and up[8] < 0.1 * up[0],
              "motion: a flash blows the picture out and dies away, and the darkest 1% stays within 10 levels of where it was",
              f"darkest 1% {p1p:.0f} without, {p1f:.0f} on the flash frame; mean raised by " + " ".join(f"{x:.0f}" for x in up[:8]))
        counts, p1s = [], []
        for fps_ in (25, 50, "60000/1001"):
            es = dict(base, fps=fps_, out=os.path.join(work, "mo_st.mp4"), clips=[{"src": tex, "in": 0.1, "out": 0.9, "fx": ["strobe"]}])
            (st,), _, _ = _parts(es, work, "mo_st")
            (pn,), _, _ = _parts(dict(es, clips=[{"src": tex, "in": 0.1, "out": 0.9}]), work, "mo_sn")
            lit = [float((st[i] - pn[i]).mean()) > 8 for i in range(len(st))]
            counts.append(sum(1 for i, x in enumerate(lit) if x and (i == 0 or not lit[i - 1])))
            p1s.append(abs(float(np.percentile(st[0], 1)) - float(np.percentile(pn[0], 1))))
        check(counts == [2, 2, 2] and max(p1s) <= 10,
              "motion: a strobe gives the same number of pulses at 25, 50 and 59.94 fps and keeps black black",
              f"pulses {counts}; darkest 1% moved by {max(p1s):.0f} at most")
    except Exception as ex:
        check(False, "motion: flash and strobe render", f"{type(ex).__name__}: {str(ex)[-300:]}")

    # ---- 5.4 grain plate
    try:
        r = rd.Render.__new__(rd.Render)
        r.fps_s, r.edl = str(FPS), {}
        frag = r.grain_fragment(W, H, "0:v", "v", [(0, 10, 4.0), (10, 5, 0.0), (15, 10, 2.0)])
        flat = os.path.join(work, "mo_flat.mov")
        grad = "geq=lum='60+80*X/W+20*sin(Y/40)':cb=128:cr=128"
        run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=gray:s={W}x{H}:r={FPS}:d=0.5", "-vf", grad + ",format=yuv420p",
             "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", flat])
        rawf = lambda args: np.frombuffer(run(["ffmpeg", "-v", "error", "-i", flat] + args + ["-pix_fmt", "gray", "-f", "rawvideo", "-"]).stdout,
                                          np.uint8).reshape(-1, H, W).astype(np.float32)
        y0 = rawf(["-vf", "extractplanes=y"])
        yp = rawf(["-filter_complex", ";".join(frag) + ";[v]extractplanes=y[o]", "-map", "[o]"])
        yn = rawf(["-vf", "noise=c0s=4:c0f=t+u,extractplanes=y"])
        d = yp - y0
        s4, s0, s2, sn = float(d[:10].std()), float(np.abs(d[10:15]).max()), float(d[15:25].std()), float((yn - y0).std())
        check(abs(s4 / sn - 1) <= 0.15 and s0 == 0 and 0.4 * s4 < s2 < 0.7 * s4 and abs(float(d[:10].mean())) < 0.5,
              "motion: the grain plate puts in what per-pixel noise of the same value did, half of it for half the value, none where the look has none, and leaves brightness alone",
              f"grain 4: {s4:.2f} levels (per-pixel noise: {sn:.2f}); grain 2: {s2:.2f}; on the gap: {s0:.0f}; mean shift {float(d[:10].mean()):+.2f}")
        ps = rd.STYLE["delivery"]["presets"]["master"]
        enc = ["-c:v", "libx264", "-preset", "slow", "-crf", str(ps.get("crf", 17)), "-bf", "0", "-x264-params", "ipratio=1.0", "-pix_fmt", "yuv420p"]
        clip = os.path.join(work, "mo_gsrc.mov")
        run(["ffmpeg", "-v", "error", "-y", "-i", pan, "-t", "0.5", "-vf", "gblur=sigma=6,eq=contrast=0.6", "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", clip])

        def left(fc):
            a, b = os.path.join(work, "mo_g1.mov"), os.path.join(work, "mo_g2.mp4")
            run(["ffmpeg", "-v", "error", "-y", "-i", clip, "-filter_complex", fc, "-map", "[v]", "-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", a])
            run(["ffmpeg", "-v", "error", "-y", "-i", a] + enc + [b])
            c0, g, e_ = read_frames(clip), read_frames(a), read_frames(b)
            n = g - c0
            n -= n.mean((1, 2), keepdims=True)
            dd = e_ - c0
            dd -= dd.mean((1, 2), keepdims=True)
            return float((dd * n).sum() / (n * n).sum())
        new = left(";".join(r.grain_fragment(W, H, "0:v", "v", [(0, 25, 4.0)])))
        old = left("[0:v]noise=c0s=4:c0f=t+u[v]")
        check(new >= 2.5 * old and new >= 0.3,
              "motion: through the master's encoder settings the plate's grain survives at least 2.5 times better than per-pixel noise did",
              f"share of the grain found again in the encoded frames: plate {new * 100:.0f}%, per-pixel noise {old * 100:.0f}% (a blurred synthetic pan, 0.5 s)")
    except Exception as ex:
        check(False, "motion: the grain plate is built and measured", f"{type(ex).__name__}: {str(ex)[-300:]}")
    # in a real render: the note, and no grain on a black gap
    eg = {"out": os.path.join(work, "mo_grain.mp4"), "look": "club", "pregrade": False, "fps": FPS, "size": [W, H],
          "looks": {"club": {"vignette": 0, "halation": {"opacity": 0}}},
          "clips": [{"src": clip if os.path.exists(os.path.join(work, "mo_gsrc.mov")) else pan, "in": 0.0, "out": 0.48, "face": False}, {"black": 0.2}]}
    gp, err = render(eg, "mo_grain", work, env, flags=("--no-luts",))
    if gp:
        m = re.search(r"grain: ([\d.]+) code levels went on, (\d+)% of it is in the encoded film", LOG["mo_grain"])
        fr = read_frames(eg["out"])
        gap = float(fr[-5].std())
        check(bool(m) and float(m.group(1)) > 0.8 and int(m.group(2)) >= 25 and gap < 0.6,
              "motion: a render with a grainy look says how much grain went on and how much the encode left, and a black gap carries none",
              (m.group(0) if m else "no grain line in the report") + f"; spread of the black gap's pixels {gap:.2f}")
    else:
        check(False, "motion: a render with a grainy look says how much grain went on and how much the encode left", err)

    # ---- 5.5 inset, 5.6 letterbox, fisheye-full, fx, stabilise
    try:
        e = dict(base, out=os.path.join(work, "mo_in.mp4"), letterbox={"ratio": 2.39, "open_at": 0.4, "open_s": 0.2},
                 clips=[{"src": pan, "in": 0.2, "out": 0.8, "inset": {"src": pan2, "in": 0.3, "pop": False}},
                        {"src": pan, "in": 0.2, "out": 0.8, "inset": {"src": "self"}},
                        {"src": pan, "in": 0.2, "out": 0.5, "fit": "fisheye-full"},
                        {"src": pan, "in": 0.2, "out": 0.5, "fx": ["camcorder", "rgb"]},
                        {"src": pan, "in": 0.2, "out": 0.5, "fx": ["trails", "weave", "leak"]}])
        parts, r, _ = _parts(e, work, "mo_in")
        (plain,), _, _ = _parts(dict(base, out=os.path.join(work, "mo_in0.mp4"), clips=[{"src": pan, "in": 0.2, "out": 0.8}]), work, "mo_in0")
        a, b = parts[0], parts[1]
        x0, y0 = int(W * (0.74 - 0.19)), int(H * (0.70 - 0.19))
        box = np.abs(a[10] - plain[10])[y0 + 20:y0 + 150, x0 + 20:x0 + 300].mean()
        rest = np.abs(a[10] - plain[10])[:H // 3, :W // 3].max()
        check(len(a) == 30 and box > 20 and rest == 0, "motion: an inset of another clip sits in its corner and leaves the rest of the picture alone",
              f"{len(a)} frames; inside the inset the picture differs by {box:.0f} levels, top left by {rest:.0f}")
        check(len(b) == 30 and _edge(b[10][:60]) < 0.4 * _edge(plain[10][:60]) and abs(_edge(b[10][H // 2 - 60:H // 2 + 60, W // 2 - 150:W // 2 + 150]) / _edge(plain[10]) - 1) < 0.8,
              "motion: an inset of the clip itself shows it whole over a blurred copy of itself",
              f"edge energy of the surround {_edge(b[10][:60]) / _edge(plain[10][:60]):.2f} of the plain clip's")
        fe = parts[2][5]
        check(min(float(fe[:12, :12].mean()), float(fe[-12:, -12:].mean()), float(fe[:12, -12:].mean())) > 30 or
              min(float(plain[5][:12, :12].mean()), float(plain[5][-12:, -12:].mean())) <= 30,
              "motion: \"fit\": \"fisheye-full\" fills the frame (no black corners)", f"corner brightness {fe[:12, :12].mean():.0f}, {fe[-12:, -12:].mean():.0f}")
        dc, dl = float(np.abs(parts[3][5] - plain[5]).mean()), float(np.abs(parts[4][5] - plain[5]).mean())
        check(len(parts[3]) == 15 and len(parts[4]) == 15 and dc > 2 and dl > 2,
              "motion: the camcorder, rgb, trails, weave and leak effects render and change the picture",
              f"mean change {dc:.1f} levels (camcorder + rgb) and {dl:.1f} (trails + weave + leak)")
        f = []
        r.mono = "mono.ttf"
        r.clip_fx({"fx": ["cctv", "camcorder"], "in": 0, "out": 1}, f, W, H, 0, 0.0)
        check("timecode" not in ",".join(f) and ",".join(f).count("drawtext") == 2,
              "motion: the cctv effect draws no made-up clock and the camcorder no text at all", f"{','.join(f).count('drawtext')} text overlays, all on cctv")
        fc = []
        r.w, r.h = W, H
        lab = r.letterbox_over(fc, "v0")
        bh = int(round((H - W / 2.39) / 2 / 2)) * 2
        o = run(["ffmpeg", "-v", "error", "-i", pan, "-filter_complex", f"[0:v]settb=1/{FPS},setpts=N[v0];" + ";".join(fc), "-map", f"[{lab}]",
                 "-frames:v", "40", "-pix_fmt", "gray", "-f", "rawvideo", "-"]).stdout
        lb = np.frombuffer(o, np.uint8).reshape(-1, H, W)
        check(lb[5][:bh - 2].max() <= 17 and lb[5][H - bh + 2:].max() <= 17 and lb[5][bh + 4:H - bh - 4].mean() > 40 and lb[35][:bh - 2].mean() > 40,
              "motion: a letterbox draws black bars to the asked ratio and opens at \"open_at\"",
              f"bars of {bh} px: brightest bar pixel {lb[5][:bh - 2].max()} before, mean of that strip {lb[35][:bh - 2].mean():.0f} after it opens")
    except Exception as ex:
        check(False, "motion: inset, letterbox, fisheye-full and the extra effects render", f"{type(ex).__name__}: {str(ex)[-400:]}")
    try:
        res = {}
        for kind in ("rough", "locked"):
            src = ctx.fx.shake(kind)
            _, r, warns = _parts(dict(base, out=os.path.join(work, "mo_sb.mp4"), clips=[{"src": src, "in": 0.1, "out": 1.5, "stabilise": "light"}]),
                                 work, "mo_sb_" + kind)
            res[kind] = ([n for n in r.slow_notes if n.startswith("stabilise:")], [x for x in warns if x.startswith("stabilise:")])
        m = re.search(r"jitter ([\d.]+) px a frame before, ([\d.]+) after", (res["rough"][0] or [""])[0])
        check(bool(m) and float(m.group(2)) < 0.8 * float(m.group(1)) and not res["locked"][0] and bool(res["locked"][1]),
              "motion: \"stabilise\": \"light\" is kept where measured jitter falls and refused on a shot that is already steady",
              (m.group(0) if m else f"shaky: {res['rough']}"[:120]) + "; steady shot: " + (res["locked"][1] or ["no warning"])[0][:70])
    except Exception as ex:
        check(False, "motion: \"stabilise\": \"light\" is measured before it is kept", f"{type(ex).__name__}: {str(ex)[-400:]}")

    # ---- keys: wrong values are errors at --check, and the cadence choice is printed
    bad = {"shutter": dict(base, shutter="open", clips=[{"src": pan, "in": 0, "out": 1}]),
           "clip shutter": dict(base, clips=[{"src": pan, "in": 0, "out": 1, "shutter": 1}]),
           "stabilise": dict(base, clips=[{"src": pan, "in": 0, "out": 1, "stabilise": "strong"}]),
           "letterbox": dict(base, letterbox={"ratio": 9}, clips=[{"src": pan, "in": 0, "out": 1}]),
           "inset key": dict(base, clips=[{"src": pan, "in": 0, "out": 1, "inset": {"src": "self", "size": 2}}]),
           "inset in": dict(base, clips=[{"src": pan, "in": 0, "out": 1, "inset": {"src": pan2}}]),
           "focus track in a grid": dict(base, clips=[{"grid": [{"src": pan, "in": 0, "focus": "track"}] * 4, "dur": 1}])}
    got = {}
    for k, e in bad.items():
        pth = os.path.join(work, "mo_bad.json")
        json.dump(dict(e, out=os.path.join(work, "mo_bad.mp4")), open(pth, "w"))
        rr = run([sys.executable, R, pth, "--check"], text=True, env=env)
        got[k] = rr.returncode != 0 and "Traceback" not in rr.stderr and k.split()[0] in rr.stderr
    check(all(got.values()), "motion: a wrong value in shutter, stabilise, letterbox, inset or focus is an error at --check",
          ", ".join(k for k, v in got.items() if not v) or f"{len(got)} cases refused")
    pth = os.path.join(work, "mo_cad.json")
    json.dump({"out": os.path.join(work, "mo_cad.mp4"), "look": "none", "size": [W, H],
               "clips": [{"src": pan, "in": 0, "out": 1}, {"src": pan, "in": 1, "out": 1.5, "speed": 0.5}]}, open(pth, "w"))
    rr = run([sys.executable, R, pth, "--check"], text=True, env=env)
    check("note: cadence: 1 half-speed shot(s)" in rr.stdout and "\"fps\": 25" in rr.stdout and "average of two source frames" in rr.stdout,
          "motion: --check prints both ways to play half-speed shots in a 50 fps film (keep 50, or 25 with frames averaged)",
          next((l[:150] for l in rr.stdout.split("\n") if "cadence:" in l), rr.stderr[-150:] or "no cadence line"))
