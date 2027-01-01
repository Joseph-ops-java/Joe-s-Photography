"""test_packfix.py — the pack repairs: where a transition's peak really lands, what is refused, what is capped.

Stand-in plates built here (no network): a transition whose file has a 1/25000 time base and one at 29.97 fps, in a
25 and a 50 fps film (the peak frame must be the first frame after the cut, measured in the encoded film); a plate
that starts lit (no fade may blank it); opaque plates, mattes and the Punch Hole family refused as transitions;
light-on-black scrapes with one white frame classed by their median frame; a multiplied plate that would black the
picture out left out; 16:9 frames on a 3:2 film; titles over a pack layer; names that carry someone else's text;
the black cap read on every frame; distinct plates counted as distinct devices; a long pack sound through a hole
and to the film's end; a bass-heavy bed under a filtered setup; short, invisible and uneven-rate transitions;
the copy taken, a member too big to fetch unasked, a wav's length from its header, a bad table entry
"""
import hashlib, wave, zipfile
from common import *
from fixtures import *

ORDER = 610
FW, FH = 720, 480                                      # a 3:2 film, like a photo film


def _ff(args):
    r = run(["ffmpeg", "-v", "error", "-y"] + args)
    if r.returncode:
        raise RuntimeError(r.stderr.decode("utf-8", "replace")[-400:])


def _video(path, graph, frames, rate="25", extra=()):
    _ff(["-f", "lavfi", "-i", graph, "-frames:v", str(frames), "-r", rate, "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset",
         "ultrafast", "-crf", "10", "-bf", "0", *extra, path])


def _wav(path, x, sr=48000, width=2):
    x = np.asarray(x, np.float64)
    x = np.stack([x, x], 1) if x.ndim == 1 else x
    w = wave.open(path, "wb")
    w.setnchannels(2); w.setsampwidth(width); w.setframerate(sr)
    if width == 3:
        v = (np.clip(x, -1, 1) * 8388607).astype("<i4")
        w.writeframes(v.view(np.uint8).reshape(-1, 4)[:, :3].tobytes())
    else:
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    w.close()


def build(root):
    src = os.path.join(root, "src")
    files = {}

    def add(member, maker):
        f = os.path.join(src, member)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        maker(f)
        files[member] = f
    B, O, X, S = "Fix/Burns/1080p/", "Fix/Overlays/1080p/", "Fix/Frames/1080p/", "Fix/SFX/"
    ramp = "color=black:s=480x270:r={r},geq=lum='if(eq(N,5),235,if(lt(N,2),16,16+6*N))':cb=128:cr=128"
    # lit from frame 2, brightest on frame 5 alone; the file's time base is 1/25000, as the 4K transitions' is
    add(B + "Peak Tb.mp4", lambda f: _video(f, ramp.format(r="25"), 12, "25", ("-video_track_timescale", "25000")))
    add(B + "Peak NTSC.mp4", lambda f: _video(f, ramp.format(r="30000/1001"), 12, "30000/1001"))
    add("Fix/Burns/4K/4K Peak Tb.mp4", lambda f: _video(f, "color=c=0x909090:s=640x360:r=25", 12))      # not the same plate
    add(B + "Start Lit.mp4", lambda f: _video(
        f, "color=black:s=480x270:r=25,drawbox=x=0:y=0:w=200:h=270:c=white:t=fill,fade=t=out:s=0:n=11", 12))
    add(B + "Opaque Veil.mp4", lambda f: _video(f, "color=c=0xC06020:s=480x270:r=25,eq=brightness='0.1*sin(n)':eval=frame", 20))
    add(B + "Double Flash.mp4", lambda f: _video(
        f, "color=black:s=480x270:r=25,geq=lum='if(eq(N,2)+eq(N,12),235,if(between(N,5,9),60,16))':cb=128:cr=128", 16))
    add("Fix/Burns/Punch Hole/1080p/Punch hole rings.mp4", lambda f: _video(
        f, "color=black:s=480x270:r=25,drawbox=x=200:y=100:w=80:h=70:c=white:t=4,fade=t=in:s=0:n=6,fade=t=out:s=6:n=6", 12))
    add(B + "Matte Wipe.mp4", lambda f: _video(f, "color=black:s=480x270:r=25,geq=lum='if(lt(X,W*N/11),235,16)':cb=128:cr=128", 12))
    add(B + "Thin Spark.mp4", lambda f: _video(
        f, "color=black:s=480x270:r=25,drawbox=x=230:y=130:w=12:h=12:c=0x404040:t=fill,fade=t=in:s=0:n=6,fade=t=out:s=6:n=6", 12))
    add(B + "Short Blip.mp4", lambda f: _video(
        f, "color=black:s=480x270:r=25,geq=lum='if(eq(N,1),200,16)*lt(X,160)+16*gte(X,160)':cb=128:cr=128", 3))
    # white scrapes on black; one frame of it is mostly white
    add(O + "Scrapes.mp4", lambda f: _video(
        f, "color=black:s=480x270:r=25,drawbox=x=60:y=0:w=3:h=270:c=white:t=fill,drawbox=x=300:y=0:w=2:h=270:c=white:t=fill,"
           "geq=lum='if(eq(N,9),235,lum(X,Y))':cb=128:cr=128", 40))
    # a viewfinder: a frame line 12 px in from every side of a 16:9 plate
    add(O + "Viewfinder Frame.mp4", lambda f: _video(
        f, "color=black:s=480x270:r=25,drawbox=x=12:y=12:w=456:h=246:c=0xF0F0F0:t=4", 50))
    add(O + "Poster Date.mp4", lambda f: _video(f, "color=black:s=480x270:r=25,drawbox=x=400:y=0:w=80:h=40:c=white:t=fill", 25))
    # a corner leak that fills the whole frame on ONE frame (frame 7 of 50)
    add(O + "Spike Leak.mp4", lambda f: _video(
        f, "color=black:s=480x270:r=25,drawbox=x=380:y=0:w=100:h=270:c=0xFFD0A0:t=fill,geq=lum='if(eq(N,7),200,lum(X,Y))':cb='cb(X,Y)':cr='cr(X,Y)'", 50))
    add(O + "Leak Mid.mp4", lambda f: _video(   # a veil of about 9 levels over the left 60% of the frame, black beside it
        f, "color=black:s=480x270:r=25,geq=lum='if(lt(X,W*0.6),24,16)':cb=128:cr=128", 50))
    add(X + "Dark Matte.mp4", lambda f: _video(   # white with a black block over the middle: multiplied, it blacks the shot out
        f, "color=white:s=480x270:r=25,drawbox=x=120:y=60:w=240:h=150:c=black:t=fill", 25))
    add(X + "Frame Wide.png", lambda f: _ff(
        ["-f", "lavfi", "-i", "color=c=black:s=480x270,format=rgba,geq=r=0:g=0:b=0:a='255*(1-between(X,16,463)*between(Y,16,253))'",
         "-frames:v", "1", f]))
    sr = 48000
    rng = np.random.default_rng(7)
    t = np.arange(int(12 * sr)) / sr
    add(S + "Atmos/Atmos Deep.wav", lambda f: _wav(f, 0.5 * np.sin(2 * np.pi * 60 * t) + 0.02 * rng.standard_normal(len(t))))
    t = np.arange(int(1.0 * sr)) / sr
    add(S + "Impacts/Boom Sub.wav", lambda f: _wav(f, 0.8 * np.sin(2 * np.pi * 50 * t) * np.exp(-t * 5)))
    t = np.arange(int(1.0 * 96000)) / 96000
    add(S + "Impacts/Hit Hires.wav", lambda f: _wav(f, 0.5 * rng.standard_normal(len(t)) * np.exp(-t * 12), 96000, 3))
    t = np.arange(int(10 * sr))
    add(S + "Crowds/Crowd Bar.wav", lambda f: _wav(f, 0.1 * rng.standard_normal(len(t))))
    z = os.path.join(root, "fix.zip")
    with zipfile.ZipFile(z, "w") as zf:
        for m, f in files.items():
            zf.write(f, m, zipfile.ZIP_DEFLATED if m.endswith(".wav") else zipfile.ZIP_STORED)
    tab = os.path.join(root, "packs.json")
    json.dump(dict({k: {"path": z} for k in ("transitions", "overlays", "textures", "sfx")}, broken=12345), open(tab, "w"))
    return tab, z, files


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    root = os.path.join(work, "packfix")
    os.makedirs(root, exist_ok=True)
    tab, z, files = build(root)
    penv = dict(env, JOE_PACKS=tab, JOE_PACK_CACHE=os.path.join(root, "cache"))
    P = os.path.join(HERE, "packs.py")

    # ---- packs.py: a bad table entry, a wav's real length, the other copy, a member too big to fetch unasked
    r = run([sys.executable, P, "find", "sfx", "Hit Hires"], text=True, env=penv)
    check(r.returncode == 0 and "1.00s" in r.stdout and "needs \"id\"" in r.stderr and "left out" in r.stderr,
          "packs: one malformed table entry is left out with a warning (the good packs still work), and find gives a 96 kHz "
          "24-bit wav its real length from its own header", r.stdout.strip()[:70] + " | " + r.stderr.strip()[:60])
    import packs as pk
    old = {k: os.environ.get(k) for k in ("JOE_PACKS", "JOE_PACK_CACHE")}
    os.environ.update(JOE_PACKS=tab, JOE_PACK_CACHE=penv["JOE_PACK_CACHE"])
    big = pk.BIG_MB
    try:
        pk._IDX.clear()
        pk.NOTED.append("bad table entry broken")
        m4 = pk.resolve("transitions", "Peak Tb", height=1440)
        tw = pk.twins("transitions", pk.resolve("transitions", "Peak Tb", height=1080))
        pk.BIG_MB = 0.001
        try:
            pk.get("overlays", "Spike Leak")
            refused = ""
        except pk.PackError as ex:
            refused = str(ex)
        got = pk.get("overlays", "Spike Leak", big=True)
        pk.BIG_MB = big
        check("4K" in m4["name"] and len(tw) == 1 and "--big" in refused and os.path.isfile(got),
              "packs: a member over the size limit is fetched only when asked for with --big, and the other resolution's copy of "
              "a clip is found", refused[:90])
        ps = pk.probe(pk.get("overlays", "Scrapes"))
        pm = pk.probe(pk.get("transitions", "Matte Wipe"))
        pv = pk.probe(pk.get("transitions", "Opaque Veil"))
        pd = pk.probe(pk.get("transitions", "Double Flash"))
        pp = pk.probe(pk.get("overlays", "Poster Date"))
        pk.get("transitions", "Peak Tb", height=1440)          # the 4K copy in the cache, so --check can compare the two
        check(ps["plate"] == "light-on-black" and pm["plate"] == "wipe" and pv["plate"] == "opaque" and len(pd["flashes"]) == 2
              and pp["marks"] and not ps["marks"],
              "packs: probe classes white scrapes on black by their median frame (one white frame does not make them a matte), "
              "counts the frames that cover the picture, and flags a name that carries someone else's text",
              f"scrapes {ps['plate']}, matte {pm['plate']}, veil {pv['plate']}, {len(pd['flashes'])} flashes, marks {pp['marks']}")
    finally:
        pk.BIG_MB = big
        for k_, v in old.items():
            if v is None:
                os.environ.pop(k_, None)
            else:
                os.environ[k_] = v
        pk._IDX.clear()

    # ---- the films: 3:2 at 25 fps, and 16:9 at 50 fps. Left half black, so black can be read
    src25, src50 = os.path.join(root, "a25.mp4"), os.path.join(root, "a50.mp4")
    for f_, size, rate in ((src25, f"{FW}x{FH}", 25), (src50, f"{W}x{H}", 50)):
        w_ = int(size.split("x")[0])
        _ff(["-f", "lavfi", "-i", f"testsrc2=s={size}:r={rate},eq=contrast=0.5:brightness=0.05,drawbox=x=0:y=0:w={w_ // 2}:h=ih:c=black:t=fill",
             "-t", "4", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10", f_])
    mus = os.path.join(root, "music.wav")
    write_wav(mus, make_music(6.0, loud_from=1.2))

    def film(name, fps=25, **kw):
        s_, size = (src25, [FW, FH]) if fps == 25 else (src50, [W, H])
        e = {"out": os.path.join(work, name + ".mp4"), "look": "none", "fps": fps, "size": size, "music": {"src": mus},
             "clips": [{"src": s_, "in": 0.0, "out": 1.2, "face": False}, {"src": s_, "in": 1.3, "out": 2.5, "face": False},
                       {"src": s_, "in": 2.6, "out": 3.8, "face": False}]}
        for k_, v in kw.items():
            if k_.startswith("clip"):
                e["clips"][int(k_[4])].update(v)
            else:
                e[k_] = v
        return e

    def chk(name, e, envv=penv):
        path = os.path.join(work, name + ".json")
        json.dump(e, open(path, "w"))
        r_ = run([sys.executable, R, path, "--check"], text=True, env=envv)
        return r_.returncode, r_.stdout + r_.stderr

    ok0, err = render(film("pf-base25"), "pf-base25", work, penv, flags=())
    ok1, err1 = render(film("pf-base50", fps=50), "pf-base50", work, penv, flags=())
    if not ok0 or not ok1:
        check(False, "packfix: the films without packs render", err or err1)
        return
    b25, b50 = read_frames(os.path.join(work, "pf-base25.mp4")), read_frames(os.path.join(work, "pf-base50.mp4"))

    # ---- P1: the peak frame is the first frame after the cut, whatever the time base and the two rates are
    got = []
    for name, plate, fps, base in (("pf-tb", "Peak Tb", 25, b25), ("pf-ntsc25", "Peak NTSC", 25, b25), ("pf-ntsc50", "Peak NTSC", 50, b50)):
        e = film(name, fps=fps, clip1={"trans": {"name": plate}})
        ok, err = render(e, name, work, penv, flags=())
        if not ok:
            got.append((name, None, err[-200:]))
            continue
        fr = read_frames(e["out"])
        cut = int(round(1.2 * fps))
        d = np.abs(fr[cut - 8:cut + 8] - base[cut - 8:cut + 8]).reshape(16, -1).mean(1)
        pk_f = cut - 8 + int(np.argmax(d))
        said = "= the first frame after the cut" in LOG.get(name, "")
        got.append((name, pk_f - cut, f"{d.max():.0f} levels{'' if said else ', NOT said by the render'}", said))
    check(all(g[1] == 0 and g[3] for g in got if g[1] is not None) and all(g[1] is not None for g in got),
          "packfix: a transition's peak frame is the first frame after the cut for a plate with a 1/25000 time base, and for a "
          "29.97 fps plate in a 25 and a 50 fps film; the render prints where it measured it",
          "; ".join(f"{g[0]}: peak {g[1]:+d} frame(s) from the cut, {g[2]}" if g[1] is not None else f"{g[0]}: {g[2]}" for g in got))

    # ---- P2 + P6 + P7: a plate that starts lit, 16:9 frames on a 3:2 film, a title over a pack layer
    e = film("pf-d", clip1={"trans": {"name": "Start Lit"}}, clip2={"overlay": {"name": "Viewfinder Frame", "fit": "stretch"}},
             clip0={"texture": {"name": "Frame Wide"}},
             titles=[{"text": "TITLE", "start": 0.2, "end": 1.0, "pos": "left"}])
    ok, err = render(e, "pf-d", work, penv, flags=())
    et = film("pf-t", titles=[{"text": "TITLE", "start": 0.2, "end": 1.0, "pos": "left"}])
    okt, errt = render(et, "pf-t", work, penv, flags=())
    if not ok or not okt:
        check(False, "packfix: a film with a lit-from-the-start transition, a stretched viewfinder and an alpha frame renders", err or errt)
    else:
        fd, ft, log = read_frames(e["out"]), read_frames(et["out"]), LOG.get("pf-d", "")
        cut = 30
        lit = fd[cut][:, :250].mean() - b25[cut][:, :250].mean()
        before = np.abs(fd[cut - 1] - b25[cut - 1])[60:-60, 60:250].mean()   # inside the alpha frame clips[0] wears
        check(lit > 150 and before < 1 and "peaks in its first frames" in log,
              "packfix: a transition that starts lit is not faded in (its light is on the first frame after the cut at full) and "
              "the render warns that it lies wholly on the incoming shot",
              f"first frame after the cut +{lit:.0f} levels in the plate's lit part, the frame before {before:.1f}")
        g = 75                                                # the middle of clips[2]: the viewfinder, drawn to the film's shape
        dv = fd[g] - b25[g]
        cols, rows_ = np.where(dv[FH // 2 - 40:FH // 2 + 40].mean(0) > 25)[0], np.where(dv[:, FW // 2 + 60:FW - 60].mean(1) > 25)[0]
        four = len(cols) and cols.min() < 40 and cols.max() > FW - 40 and len(rows_) and rows_.min() < 40 and rows_.max() > FH - 40
        ta = fd[15]                                           # clips[0]: the alpha frame, stretched by default; the title over it
        brd = (ta[:20].mean(), ta[-20:].mean(), ta[:, :20].mean(), ta[:, -20:].mean())
        tit = np.abs(ft[15] - b25[15]) > 60                   # where the title is, in the film without the frame
        kept = float((np.abs(fd[15] - ft[15])[tit] < 40).mean()) if tit.any() else 0.0
        check(four and max(brd) < 12 and "stretched" in log and tit.sum() > 500 and kept > 0.9,
              "packfix: a 16:9 viewfinder and a 16:9 alpha frame on a 3:2 film are drawn to the film's shape (all four sides in the "
              "picture, said in the note), and the film's title lies over the pack layer, not under it",
              f"frame line columns {cols.min() if len(cols) else '-'}..{cols.max() if len(cols) else '-'} of {FW}, rows "
              f"{rows_.min() if len(rows_) else '-'}..{rows_.max() if len(rows_) else '-'} of {FH}; border means "
              + "/".join(f"{v:.0f}" for v in brd) + f"; {kept * 100:.0f}% of the title's {int(tit.sum())} pixels unchanged")
    rc, out = chk("pf-crop", film("pf-crop", clip2={"overlay": {"name": "Viewfinder Frame"}}))
    check(rc == 0 and "cuts" in out and "\"fit\": \"stretch\"" in out,
          "packfix: --check warns when a plate with its drawing at the edges is cropped to another shape, and names \"fit\"",
          next((l_.strip()[:150] for l_ in out.split("\n") if "\"fit\"" in l_), "no warning"))

    # ---- P3 + P4: what is refused as a transition
    res = {n: chk("pf-r" + str(i), film("pf-r", clip1={"trans": {"name": n}})) for i, n in
           enumerate(("Opaque Veil", "Matte Wipe", "Punch hole rings"))}
    check(all(rc != 0 for rc, _ in res.values()) and "opaque plate" in res["Opaque Veil"][1] and "A/B wipe" in res["Matte Wipe"][1]
          and "Punch Hole family" in res["Punch hole rings"][1],
          "packfix: an opaque plate, a black-and-white matte and every Punch Hole member are refused as transitions, with the reason",
          res["Opaque Veil"][1].strip()[-140:])
    rc, out = chk("pf-first", film("pf-first", clip0={"trans": {"name": "Peak Tb"}}), {k_: v for k_, v in env.items() if k_ != "JOE_PACKS"})
    rc2, out2 = chk("pf-nine", film("pf-nine", overlays=[{"name": "Scrapes", "clip": 9}]), {k_: v for k_, v in env.items() if k_ != "JOE_PACKS"})
    rc3, out3 = chk("pf-none", film("pf-none", overlays=[{"name": "Scrapes"}]), {k_: v for k_, v in env.items() if k_ != "JOE_PACKS"})
    rc4, out4 = chk("pf-at", film("pf-at", clip1={"overlay": {"name": "Scrapes", "at": 6}}))
    rc5, out5 = chk("pf-hit", film("pf-hit", sfx=[{"pack": "sfx", "name": "Boom Sub", "hit": 99}]))
    check(rc and rc2 and rc3 and rc4 and rc5 and "no picture" in out and "not a clip" in out2 and "\"at\"" in out3
          and "past the end of its clip" in out4 and "past the end of the film" in out5,
          "packfix: a transition on the first clip, an overlay on a clip that does not exist or with neither \"at\" nor \"clip\" "
          "(all three without a pack table too), an \"at\" past its clip and a \"hit\" past the film are refused by --check",
          out5.strip()[-90:])

    # ---- P8 + P13 + P15: what --check says about a plate before any frame is rendered
    rc, out = chk("pf-say", film("pf-say", clip0={"overlay": {"name": "Poster Date"}}, clip1={"trans": {"name": "Short Blip"}},
                                 clip2={"overlay": {"name": "Poster Date", "say_so": True, "at": 0.1}}))
    rcn, outn = chk("pf-ntsc", film("pf-ntsc", clip1={"trans": {"name": "Peak NTSC"}}))
    rct, outt = chk("pf-twin", film("pf-twin", clip1={"trans": {"name": "Peak Tb"}}))
    marks = [l_ for l_ in out.split("\n") if "someone else's text" in l_]
    check(rc == 0 and len(marks) == 1 and "clips[0]" in marks[0] and re.search(r"comes to [1-3] film frame\(s\)", out)
          and "no whole multiple" in outn and "29.97 fps in a 25 fps film" in outn
          and "1080p copy" in outt and "is not the same plate" in outt,
          "packfix: --check warns about a name that carries someone else's text (silenced by \"say_so\": true), a transition of "
          "under 6 film frames, a plate rate the film's is no multiple of, and a 4K copy that is a different plate; the note "
          "names the copy taken, its size and rate",
          next((l_.strip()[:140] for l_ in outt.split("\n") if "pack transition:" in l_), "no note"))

    # ---- P5 + P9 + P14: scrapes are screened, a blacking-out matte is left out, the cap holds on every frame
    e = film("pf-e", clip0={"overlay": {"name": "Spike Leak"}}, clip1={"texture": {"name": "Dark Matte"}, "trans": {"name": "Thin Spark"}},
             clip2={"overlay": [{"name": "Scrapes", "in": 0.44}]})
    ok, err = render(e, "pf-e", work, penv, flags=())
    e2 = film("pf-e2", clip0={"overlay": {"name": "Leak Mid"}})
    ok2, err2 = render(e2, "pf-e2", work, penv, flags=())
    if not ok or not ok2:
        check(False, "packfix: a film with a spiking leak, a blacking-out matte, scrapes and a faint transition renders", err or err2)
    else:
        fe, log = read_frames(e["out"]), LOG.get("pf-e", "")
        worst = max(np.percentile(fe[n], 1) for n in range(0, 30))
        corner = fe[20][:, -100:].mean() - b25[20][:, -100:].mean()
        check(worst <= 64.5 and "strength lowered" in log and corner > 3,
              "packfix: the black cap is read on every frame of a layer: one full-frame frame among fifty cannot pass the limit of 64",
              f"worst darkest 1% on clips[0] {worst:.0f} (the spike is frame 7); corner light left +{corner:.0f}; "
              + next((l_.strip()[9:120] for l_ in log.split("\n") if "strength lowered" in l_), "NO warning"))
        mid = fe[45][FH // 4:3 * FH // 4, FW // 2 + 20:3 * FW // 4].mean() / max(b25[45][FH // 4:3 * FH // 4, FW // 2 + 20:3 * FW // 4].mean(), 1)
        sc = fe[75].mean() - b25[75].mean()
        check("Dark Matte.mp4 is LEFT OUT" in log and mid > 0.9 and sc > 0.3 and np.percentile(fe[75], 1) <= np.percentile(b25[75], 1) + 1,
              "packfix: a multiplied plate that would black out the middle of the picture is left out with a warning, and white "
              "scrapes on black are screened (the shot keeps its brightness and gains the scrapes)",
              f"middle of the picture under the matte keeps {mid * 100:.0f}%; scrapes add {sc:+.1f} levels")
        check("nobody will see it" in log,
              "packfix: a transition that changes under 10% of the picture by under 8 levels is warned about after the encode",
              next((l_.strip()[9:130] for l_ in log.split("\n") if "nobody will see it" in l_), "NO warning"))
        f2, log2 = read_frames(e2["out"]), LOG.get("pf-e2", "")
        lift = np.median([np.percentile(f2[n], 1) - np.percentile(b25[n], 1) for n in range(2, 28)])
        low = re.search(r"strength lowered from 1 to ([0-9]*\.?[0-9]+)", log2)
        check(bool(low) and 0.25 <= float(low.group(1)) < 1 and lift <= 4.5 and "LEFT OUT" not in log2,
              "packfix: a leak with a light veil is turned down, not out, and the darkest 1% then rises by no more than the cap of 4 "
              "on the median frame (measured in the encoded film)", f"strength {low.group(1) if low else '?'}, median lift {lift:+.1f}")

    # ---- P3 / P10: the rules count a covering transition as a flash, and every different plate as a device
    sec = os.path.join(work, "pf-sec.json")
    json.dump({"sections": [{"start": 0, "end": 1.2, "label": "build", "energy": 0.4, "shot_s": [1, 2]},
                            {"start": 1.2, "end": 20, "label": "groove", "energy": 0.9, "shot_s": [0.5, 1.5]}], "drops": [1.2]}, open(sec, "w"))

    def rules(name, e_):
        path = os.path.join(work, name + ".json")
        json.dump(e_, open(path, "w"))
        r_ = run([sys.executable, os.path.join(HERE, "rules_check.py"), path, "--sections", sec, "--json"], text=True, cwd=work, env=penv)
        try:
            return {c_["id"]: c_ for c_ in json.loads(r_.stdout)["checks"]}
        except ValueError:
            return {"err": r_.stderr[-200:]}
    ra = rules("pf-ra", film("pf-ra", clip1={"trans": {"name": "Double Flash", "blend": "screen"}}))
    rb = rules("pf-rb", film("pf-rb", clip1={"trans": {"name": "Peak Tb"}, "fx": "flash"}))
    rc_ = rules("pf-rc", film("pf-rc", clip0={"overlay": {"name": "Scrapes"}}, clip1={"overlay": {"name": "Viewfinder Frame"}}))
    rd = rules("pf-rd", film("pf-rd", clip0={"overlay": {"name": "Scrapes"}}, clip1={"overlay": {"name": "Scrapes"}}))
    try:
        check(ra["3.flash"]["status"] == "FAIL" and ra["3.flash"]["numbers"]["pack_flashes"] == 1
              and rb["3.flash"]["status"] == "FAIL" and rb["3.flash"]["numbers"]["flashes"] == 2
              and rc_["6.texture"]["status"] == "FAIL" and len(rc_["6.texture"]["numbers"]["kinds"]) == 2
              and rd["6.texture"]["status"] == "PASS" and len(rd["6.texture"]["numbers"]["kinds"]) == 1,
              "rules: a pack transition whose plate covers most of the picture is counted as a flash (twice inside a second fails by "
              "itself; beside an fx flash it is the second), and two different overlay plates are two devices while one plate on "
              "two clips is one",
              f"3.flash {ra['3.flash']['status']} / {rb['3.flash']['status']} ({rb['3.flash']['numbers']['flashes']} flashes), "
              f"6.texture {rc_['6.texture']['status']} {rc_['6.texture']['numbers']['kinds']} / {rd['6.texture']['status']}")
    except KeyError as ex:
        check(False, "rules: pack flashes and distinct plates are counted", f"{ex!r} {ra.get('err', '')}")

    # ---- P11 + P12 + P16: a long bass-heavy pack sound through a hole, under a filtered setup, to the film's end
    mus2 = os.path.join(root, "music2.wav")
    m2 = make_music(6.0, loud_from=1.2).astype(np.float64)         # a setup that can be heard, so a bed has something to sit under
    nz = np.random.default_rng(11).standard_normal(len(m2))
    m2 += np.where(np.arange(len(m2)) < int(1.2 * 48000), 0.03, 0.10) * nz
    m2[-24000:] *= np.linspace(1, 0, 24000)
    write_wav(mus2, m2.astype(np.float32))
    mm = {"src": mus2, "mute": [[1.0, 1.2]], "filter": {"until": 1.2}}
    es = film("pf-s", music=mm, sfx=[{"pack": "sfx", "name": "Atmos Deep", "at": 0.1}, {"pack": "sfx", "name": "Boom Sub", "hit": 1.2}])
    en = film("pf-sn", music=mm)
    rc, out = chk("pf-s", es)
    rca, outa = chk("pf-amb", film("pf-amb", ambience={"pack": "sfx", "name": "Crowd Bar", "gain": 0.05}))
    ok, err = render(es, "pf-s", work, penv, flags=())
    okn, errn = render(en, "pf-sn", work, penv, flags=())
    if not ok or not okn:
        check(False, "packfix: a film with a long pack atmosphere, a sub boom and a pack bed renders", err or errn)
    else:
        xs, xn, log = read_audio(es["out"]), read_audio(en["out"]), LOG.get("pf-s", "")

        def db(x):
            return 20 * np.log10(max(float(np.sqrt(np.mean(np.square(x.mean(1))))), 1e-7))
        hole = db(xs[int(1.03 * 48000):int(1.17 * 48000)])
        tail = db(xs[-int(0.06 * 48000):])
        # the setup against the two seconds after the drop, so the master gain of each film cancels
        setup_with = db(xs[int(0.3 * 48000):int(0.9 * 48000)]) - db(xs[int(1.7 * 48000):int(3.0 * 48000)])
        setup_without = db(xn[int(0.3 * 48000):int(0.9 * 48000)]) - db(xn[int(1.7 * 48000):int(3.0 * 48000)])
        check(hole < -60 and tail < -40 and "never played" in out and "faded out" in log and "silenced in the hole" in log,
              "packfix: a 12 s pack sound placed by \"at\" is silent in the hole, fades out before the film ends, and --check says "
              "how much of it is never played", f"hole {hole:.0f} dBFS, last 60 ms {tail:.0f} dBFS")
        check(setup_with < setup_without + 3 and "bass under 150 Hz held" in log and "mostly bass" in log
              and "without the effects" in log and rca == 0 and "ambience: Crowd Bar.wav from the pack" in outa,
              "packfix: a bass-heavy pack atmosphere is held to the music as it plays (a filtered setup does not get its bass), a "
              "sub boom on the drop is warned as mostly bass, the drop's jump is printed with and without the effects, and "
              "\"ambience\" takes a pack member by name",
              f"setup against the 1.3 s after the drop: {setup_without:.1f} dB without the pack sounds, {setup_with:.1f} dB with")
