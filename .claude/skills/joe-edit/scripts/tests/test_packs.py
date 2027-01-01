"""test_packs.py — the asset packs (packs.py and the renderer's pack keys) on stand-in packs.

A small zip built here stands for Joe's packs and is read from disk through the same byte-range code that reads
the real ones from Drive (no network): index / find / get / cache, a fetch that is interrupted and picked up,
the refusal to write in a work tree, each blend keeping black black, a transition whose peak frame is the first
frame after its cut with the film's length and sound unchanged, pack sounds placed by "hit" and levelled against
the music, the film without a pack table, and the rule caps
"""
import hashlib, zipfile
from common import *
from fixtures import *

ORDER = 600


def _ff(args):
    r = run(["ffmpeg", "-v", "error", "-y"] + args)
    if r.returncode:
        raise RuntimeError(r.stderr.decode("utf-8", "replace")[-400:])


def _video(path, graph, dur):
    _ff(["-f", "lavfi", "-i", graph, "-t", f"{dur}", "-r", "25", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast",
         "-crf", "12", path])


def build_pack(root):
    """The stand-in packs: one zip, four pack names in the table. Returns (table file, zip, {member: file})."""
    src = os.path.join(root, "src")
    T, O, X, S = "Stand In/Burns/", "Stand In/Overlays/", "Stand In/Frames/", "Stand In/SFX/"
    files = {}

    def add(member, maker):
        f = os.path.join(src, member)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        maker(f)
        files[member] = f
    # a burn: black, up to full orange at 0.6 s, black again at 1.0 s
    for res, size in (("1080p", "480x270"), ("4K", "640x360")):
        add(T + f"{res}/" + ("4K " if res == "4K" else "") + "Burn Orange.mp4",
            lambda f, size=size: _video(f, f"color=c=0xFF8000:s={size}:r=25,fade=t=in:st=0.2:d=0.4,fade=t=out:st=0.6:d=0.36", 1.0))
    # a leak that stays in the right third; one that crosses the whole frame
    add(O + "1080p/Leak Corner.mp4", lambda f: _video(
        f, "color=c=black:s=480x270:r=25,drawbox=x=340:y=0:w=140:h=270:c=0xFFD0A0:t=fill,fade=t=in:st=0:d=0.3,fade=t=out:st=1.6:d=0.4", 2.0))
    add(O + "1080p/Leak Full.mp4", lambda f: _video(f, "color=c=0xC0C0C0:s=480x270:r=25,fade=t=in:st=0:d=0.5,fade=t=out:st=1.5:d=0.5", 2.0))
    add(O + "1080p/Grain Grey.mp4", lambda f: _video(   # not flat: darker on the left, like the real plates
        f, "color=c=0x808080:s=480x270:r=25,geq=lum='108+60*X/W':cb=128:cr=128,noise=c0s=40:c0f=t+u", 1.0))
    # a film frame: white window, black border
    add(X + "1080p/Frame White.mp4", lambda f: _video(
        f, "color=c=black:s=480x270:r=25,drawbox=x=40:y=30:w=400:h=210:c=white:t=fill", 1.0))
    # a still with its own alpha: a black border, a clear window
    add(X + "1080p/Border Clear.png", lambda f: _ff(
        ["-f", "lavfi", "-i", "color=c=black:s=480x270,format=rgba,geq=r=0:g=0:b=0:a='255*(1-between(X,40,439)*between(Y,30,239))'",
         "-frames:v", "1", f]))
    sr = 48000
    t = np.arange(int(0.6 * sr)) / sr
    rng = np.random.default_rng(5)
    add(S + "Impacts/Impact Small.wav", lambda f: write_wav(f, 0.8 * rng.standard_normal(len(t)) * np.exp(-t * 14)))
    t2 = np.arange(int(2.0 * sr)) / sr
    add(S + "Risers/Riser Up.wav", lambda f: write_wav(f, 0.5 * np.sin(2 * np.pi * (300 + 900 * t2) * t2) * (t2 / 2.0) ** 2))
    t3 = np.arange(int(0.8 * sr)) / sr
    add(S + "Whooshes/Whoosh Mid.wav", lambda f: write_wav(f, 0.5 * rng.standard_normal(len(t3)) * np.sin(np.pi * t3 / 0.8) ** 2 * 0.5))
    t4 = np.arange(int(10 * sr))
    add(S + "Crowds and People/Crowd Bar.wav", lambda f: write_wav(f, 0.1 * rng.standard_normal(len(t4))))
    z = os.path.join(root, "stand-in.zip")
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("__MACOSX/._junk", b"x")
        for m, f in files.items():
            zf.write(f, m, zipfile.ZIP_DEFLATED if m.endswith(".wav") else zipfile.ZIP_STORED)
    tab = os.path.join(root, "packs.json")
    json.dump({k: {"path": z} for k in ("transitions", "overlays", "textures", "sfx")}, open(tab, "w"))
    return tab, z, files


def _md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    root = os.path.join(work, "packs")
    os.makedirs(root, exist_ok=True)
    tab, z, files = build_pack(root)
    cache = os.path.join(root, "cache")
    penv = dict(env, JOE_PACKS=tab, JOE_PACK_CACHE=cache)
    P = os.path.join(HERE, "packs.py")
    import packs as pk
    old = {k: os.environ.get(k) for k in ("JOE_PACKS", "JOE_PACK_CACHE")}
    os.environ.update(JOE_PACKS=tab, JOE_PACK_CACHE=cache)
    try:
        pk._IDX.clear()
        # ---- index, find, get, cache
        r = run([sys.executable, P, "index"], text=True, env=penv)
        idx = pk.index("transitions")
        names = [m["name"] for m in idx["members"]]
        check(r.returncode == 0 and len(names) == len(files) and not any("MACOSX" in n for n in names),
              "packs: index lists the zip's members by byte range, without the Mac junk", f"{len(names)} members; {r.stdout.strip()[:80]}")
        r = run([sys.executable, P, "find", "sfx", "riser"], text=True, env=penv)
        check(r.returncode == 0 and "Riser Up.wav" in r.stdout and "Impact" not in r.stdout, "packs: find matches every word of a name",
              r.stdout.strip()[:100])
        f1080 = pk.get("transitions", "Burn Orange", height=1080)
        f4k = pk.get("transitions", "Burn Orange", height=1440)
        check("1080p" in f1080 and "4K" in f4k and _md5(f1080) == _md5(files["Stand In/Burns/1080p/Burn Orange.mp4"]),
              "packs: get fetches one member whole (same bytes) and takes the 1080p or the 4K copy by the film's height",
              f"{os.path.basename(f1080)} / {os.path.basename(f4k)}")
        before = os.path.getmtime(f1080)
        raw = pk.Ranged(pk.spec_of("transitions"))
        n0 = raw.requests
        again = pk.get("transitions", "Burn Orange", height=1080)
        check(again == f1080 and os.path.getmtime(f1080) == before, "packs: a cached member is not fetched again")
        # ---- an interrupted fetch is picked up where it stopped, and the result is checked against the CRC
        m = pk.resolve("sfx", "Crowd Bar")
        dst = pk.local_path("sfx", m)
        try:
            pk.get("sfx", "Crowd Bar", _fail_after=2000)
            stopped = False
        except ConnectionError:
            stopped = True
        part = dst + ".z.part"
        have = os.path.getsize(part) if os.path.exists(part) else 0
        got = pk.get("sfx", "Crowd Bar")
        check(stopped and 0 < have < m["csize"] and not os.path.exists(part) and _md5(got) == _md5(files[m["name"]]),
              "packs: a fetch that breaks off leaves no file under the name and is picked up from where it stopped",
              f"{have} of {m['csize']} bytes kept, then completed and CRC-checked")
        bad = dst + ".z.part"
        os.remove(got)
        open(bad, "wb").write(b"\0" * m["csize"])              # a part file of the right length with the wrong bytes
        try:
            pk.get("sfx", "Crowd Bar")
            refused = False
        except pk.PackError as ex:
            refused = "thrown away" in str(ex) or "unpacked" in str(ex)
        check(refused and not os.path.exists(dst), "packs: bytes that fail the zip's CRC are thrown away, not installed")
        pk.get("sfx", "Crowd Bar")
        # ---- probe: what each plate is, where a transition peaks, what each sound is
        pb = pk.probe(f1080)
        pl, pf, pg = (pk.probe(pk.get(a, b)) for a, b in (("overlays", "Leak Corner"), ("textures", "Frame White"), ("overlays", "Grain Grey")))
        check(pb["plate"] == "light-on-black" and abs(pb["peak"] - 0.6) < 0.09 and pl["plate"] == "light-on-black"
              and pf["plate"] == "dark-on-white" and pg["plate"] == "grey" and not pb["alpha"],
              "packs: probe tells light-on-black, dark-on-white and grey plates apart and finds a transition's peak",
              f"burn {pb['plate']} peak {pb['peak']}s, leak {pl['plate']}, frame {pf['plate']}, grain {pg['plate']}")
        ps = {n: pk.probe(pk.get("sfx", n)) for n in ("Impact Small", "Riser Up", "Whoosh Mid", "Crowd Bar")}
        check([ps[n]["class"] for n in ps] == ["hit", "rise", "whoosh", "bed"] and ps["Riser Up"]["peak"] > 1.7,
              "packs: probe classes an impact, a riser, a whoosh and a bed from their measurements",
              ", ".join(f"{n}: {v['class']}" for n, v in ps.items()))
        k = pk.kit(drop=1.2, say=lambda *_: None)
        ent = pk.kit_entries(k, 1.2, whip=2.4)
        check(set(k) == {"impact", "riser", "whoosh", "bed"} and [e_["hit"] for e_ in ent] == [1.2, 1.2, 2.4]
              and "Impact" in k["impact"]["name"] and "Riser" in k["riser"]["name"],
              "packs: kit proposes an impact, a riser, a whoosh and a bed and writes the sfx entries for a drop",
              ", ".join(f"{r_}: {os.path.basename(v['name'])}" for r_, v in k.items()))
        # ---- a cache or a kit inside a work tree is refused
        repo = os.path.join(root, "repo")
        os.makedirs(os.path.join(repo, ".git"), exist_ok=True)
        r = run([sys.executable, P, "get", "sfx", "Impact Small"], text=True, env=dict(penv, JOE_PACK_CACHE=os.path.join(repo, "assets")))
        r2 = run([sys.executable, P, "kit", "--out", os.path.join(repo, "kit")], text=True, env=penv)
        check(r.returncode == 1 and "inside the repository" in r.stderr and not os.path.exists(os.path.join(repo, "assets"))
              and r2.returncode == 1 and not os.path.exists(os.path.join(repo, "kit")),
              "packs: a cache or a kit folder inside a git work tree is refused and nothing is written there", r.stderr.strip()[:90])
        r = run([sys.executable, P, "find", "sfx", "riser"], text=True, env={k_: v for k_, v in env.items() if k_ != "JOE_PACKS"})
        check(r.returncode == 0 and "is not set" in r.stdout, "packs: without a pack table the commands say so and are not an error",
              r.stdout.strip()[:80])
    finally:
        for k_, v in old.items():
            if v is None:
                os.environ.pop(k_, None)
            else:
                os.environ[k_] = v
        pk._IDX.clear()

    # ---- the renderer. A source whose left half is black, so "black stays black" can be read on it
    srcv = os.path.join(root, "half.mp4")
    _ff(["-f", "lavfi", "-i", f"testsrc2=s={W}x{H}:r={FPS},eq=contrast=0.5:brightness=0.05,drawbox=x=0:y=0:w={W // 2}:h={H}:c=black:t=fill",
         "-t", "4", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10", srcv])
    mus = os.path.join(root, "music.wav")
    write_wav(mus, make_music(6.0, loud_from=1.2))
    clips = [{"src": srcv, "in": 0.0, "out": 1.2, "face": False}, {"src": srcv, "in": 1.3, "out": 2.5, "face": False},
             {"src": srcv, "in": 2.6, "out": 3.8, "face": False}]
    base = {"out": os.path.join(work, "pk-base.mp4"), "look": "none", "fps": FPS, "size": [W, H], "clips": clips,
            "music": {"src": mus}}

    def with_packs(name, **kw):
        e = json.loads(json.dumps(base))
        e["out"] = os.path.join(work, name + ".mp4")
        for k_, v in kw.items():
            if k_.startswith("clip"):
                e["clips"][int(k_[4])].update(v)
            else:
                e[k_] = v
        return e
    p0, err0 = render(base, "pk-base", work, penv, flags=())
    ea = with_packs("pk-a", clip0={"overlay": {"name": "Leak Corner"}}, clip1={"trans": {"pack": "transitions", "name": "Burn Orange"}},
                    clip2={"texture": "Frame White"})
    pa, erra = render(ea, "pk-a", work, penv, flags=())
    if not p0 or not pa:
        check(False, "packs: a film with a pack overlay, transition and texture renders", err0 or erra)
        return
    fb, fa = read_frames(base["out"]), read_frames(ea["out"])
    la, lb = lengths(ea["out"]), lengths(base["out"])
    same_sound = hashlib.md5(read_audio(ea["out"]).tobytes()).hexdigest() == hashlib.md5(read_audio(base["out"]).tobytes()).hexdigest()
    check(len(fa) == len(fb) == 180 and la == lb and same_sound,
          "packs: pack picture layers change neither the film's length nor one sample of its sound",
          f"{len(fa)} frames, {la['v']:.2f}s, sound {'identical' if same_sound else 'DIFFERS'}")
    cut = 60                                                  # clips[1] starts on frame 60
    means = fa[30:90, :, :600].reshape(60, -1).mean(1) - fb[30:90, :, :600].reshape(60, -1).mean(1)      # beside the leak of clips[0]
    peak = 30 + int(np.argmax(means >= means.max() - 0.5))
    check(peak == cut and means.max() > 60 and means[0] < 1,
          "packs: a pack transition is laid over its cut with its brightest frame on the first frame after the cut",
          f"brightest added light on frame {peak} (cut at {cut}), +{means.max():.0f} levels there, +{means[0]:.1f} thirty frames before")
    g = 30                                                    # the middle of clips[0]: the corner leak at full
    p1a, p1b = np.percentile(fa[g], 1), np.percentile(fb[g], 1)
    left_same = np.abs(fa[g][:, :W // 2 - 8] - fb[g][:, :W // 2 - 8]).max()
    lit = fa[g][:, -100:].mean() - fb[g][:, -100:].mean()
    check(p1a <= p1b + 1 and left_same <= 2 and lit > 20,
          "packs: screen keeps black black (the darkest 1% does not move and the unlit half is untouched) and adds the light",
          f"darkest 1% {p1b:.0f} -> {p1a:.0f}, largest change in the unlit half {left_same:.0f}, lit edge +{lit:.0f}")
    g = 150                                                   # the middle of clips[2]: the frame texture
    inner = np.abs(fa[g][100:440, 200:760] - fb[g][100:440, 200:760]).mean()
    border = fa[g][:30].mean()
    check(np.percentile(fa[g], 1) <= np.percentile(fb[g], 1) + 1 and inner < 2.5 and border < 20 and fb[g][:30, W // 2 + 20:].mean() > 40,
          "packs: multiply keeps black black, leaves the picture alone under white and blackens it under the frame",
          f"picture inside the window differs by {inner:.1f} levels, border mean {border:.0f}")
    log = LOG.get("pk-a", "")
    check("pack transition: clips[1]" in log and "pack overlay" in log and "pack texture" in log and "darkest 1%" in log,
          "packs: the render says where each layer went and what the darkest 1% under it measured",
          next((l_.strip()[:150] for l_ in log.split("\n") if "darkest 1%" in l_), "no measurement line"))
    # ---- grain plate, a leak across the whole frame (capped), pack sounds by "hit"
    eb = with_packs("pk-b", grain={"name": "Grain Grey", "strength": 0.5}, overlays=[{"name": "Leak Full", "at": 0.1}],
                    sfx=[{"pack": "sfx", "name": "Riser Up", "hit": 1.2, "gain": 0.7}, {"pack": "sfx", "name": "Impact Small", "hit": 1.2}])
    pb_, errb = render(eb, "pk-b", work, penv, flags=())
    if not pb_:
        check(False, "packs: a film with a pack grain plate, a capped leak and pack sounds renders", errb)
        return
    fg, log = read_frames(eb["out"]), LOG.get("pk-b", "")
    worst = max(np.percentile(fg[n], 1) for n in range(5, 100, 5))
    check("LEFT OUT" in log and worst <= 1 and abs(fg[50].mean() - fb[50].mean()) < 1.0,
          "packs: a leak across the whole frame, which the black cap would turn under a quarter of its strength, is left out "
          "with a warning instead of being rendered as a veil",
          f"worst darkest 1% {worst:.0f}; " + next((l_.strip()[9:150] for l_ in log.split("\n") if "LEFT OUT" in l_), "NO warning"))
    g = 160                                                   # after the leak: grain alone
    hp = lambda y: (y[1:-1, 1:-1] - sum(y[1 + dy:y.shape[0] - 1 + dy, 1 + dx:y.shape[1] - 1 + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1)) / 9)
    ga, gb = hp(fg[g][:, W // 2 + 40:]).std(), hp(fb[g][:, W // 2 + 40:]).std()
    shift = fg[g].mean() - fb[g].mean()
    side = fg[g][:, -160:].mean() - fb[g][:, -160:].mean()      # where the plate is 25 levels over its own mean
    check(ga > gb + 0.3 and abs(shift) < 1.0 and abs(side) < 1.5 and np.percentile(fg[g], 1) <= np.percentile(fb[g], 1) + 1,
          "packs: a grey grain plate adds its fine detail only: the picture's brightness, its blacks and the side where "
          "the plate itself is brighter do not move",
          f"fine detail {gb:.2f} -> {ga:.2f} levels, mean {shift:+.2f}, bright side of the plate {side:+.2f}, darkest 1% {np.percentile(fb[g], 1):.0f} -> {np.percentile(fg[g], 1):.0f}")
    lev = [l_ for l_ in log.split("\n") if "effects set from the music" in l_]
    placed = [l_ for l_ in log.split("\n") if "lands on 1.200s" in l_]
    xa, xb = read_audio(eb["out"]), read_audio(base["out"])
    d = np.abs(xa[:len(xb)] - xb[:len(xa)]).max(1)
    first = int(np.argmax(d > 0.02)) / 48000 if (d > 0.02).any() else -1
    check(bool(lev) and "Riser Up.wav" in lev[0] and "Impact Small.wav" in lev[0] and len(placed) == 2 and 0 <= first < 1.2 and lengths(eb["out"]) == lb,
          "packs: pack sounds are found by name, placed so their peak lands on \"hit\", and levelled against the music like any effect",
          (lev[0].strip()[:160] if lev else "no levelling line") + f"; first heard at {first:.2f}s")
    # ---- a still with alpha as the film's texture, and a pack plate as the flash
    ec = with_packs("pk-c", texture={"name": "Border Clear"}, flash={"name": "Leak Full"}, clip1={"fx": "flash"})
    pc, errc = render(ec, "pk-c", work, penv, flags=())
    if not pc:
        check(False, "packs: a film with an alpha still as its texture and a pack flash renders", errc)
    else:
        fc, log = read_frames(ec["out"]), LOG.get("pk-c", "")
        mid, top = np.abs(fc[30][120:420, 200:760] - fb[30][120:420, 200:760]).mean(), fc[30][:40].mean()
        f0, f1 = fc[60][120:420, 500:760].mean() - fb[60][120:420, 500:760].mean(), fc[85][120:420, 500:760].mean() - fb[85][120:420, 500:760].mean()
        check(len(fc) == len(fb) and mid < 2.5 and top < 8 and fb[30][:40, W // 2 + 20:].mean() > 40 and "pack flash" in log
              and f0 > 40 and abs(f1) < 3,
              "packs: an alpha still covers the picture only where it is opaque, and a pack plate is the flash on a flash frame, "
              "gone again half a second later",
              f"window differs by {mid:.1f}, border mean {top:.0f}; flash frame +{f0:.0f} levels, 25 frames on {f1:+.1f}")
    # ---- a riser placed on a drop that has a hole before it ends where the hole begins
    eh = with_packs("pk-h", sfx=[{"pack": "sfx", "name": "Riser Up", "hit": 1.2}], music={"src": mus, "mute": [[1.0, 1.2]]})
    r = run([sys.executable, R, json_with(work, "pk-h", eh), "--check"], text=True, env=penv)
    line = next((l_ for l_ in (r.stdout + r.stderr).split("\n") if "Riser Up.wav" in l_ and "lands on" in l_), "")
    check(r.returncode == 0 and "lands on 1.000s" in line and "hole" in line,
          "packs: a riser whose \"hit\" is a drop with a hole before it is ended at the start of the hole", line.strip()[:170])
    # ---- without a pack table: the same edit list renders as the film without packs, with one note
    ed = json.loads(json.dumps(ea))
    ed["out"] = os.path.join(work, "pk-d.mp4")
    ed["grain"] = {"name": "Grain Grey"}
    ed["sfx"] = [{"pack": "sfx", "name": "Impact Small", "hit": 1.2}]
    nop = {k_: v for k_, v in env.items() if k_ not in ("JOE_PACKS", "JOE_PACK_CACHE")}
    pd, errd = render(ed, "pk-d", work, nop, flags=())
    if not pd:
        check(False, "packs: without $JOE_PACKS an edit list with pack keys still renders", errd)
    else:
        fd = read_frames(ed["out"])
        notes = [l_ for l_ in LOG.get("pk-d", "").split("\n") if "JOE_PACKS is not set" in l_]
        same = len(fd) == len(fb) and float(np.abs(fd - fb).max()) == 0.0
        snd = hashlib.md5(read_audio(ed["out"]).tobytes()).hexdigest() == hashlib.md5(read_audio(base["out"]).tobytes()).hexdigest()
        check(same and snd and len(notes) == 1,
              "packs: without $JOE_PACKS the film renders exactly as it does without the pack keys, with one note and no error",
              f"picture {'identical' if same else 'DIFFERS'}, sound {'identical' if snd else 'DIFFERS'}, {len(notes)} note(s)")
    bad = with_packs("pk-bad", clip1={"trans": {"pack": "transitions", "name": "No Such Burn"}})
    path = os.path.join(work, "pk-bad.json")
    json.dump(bad, open(path, "w"))
    r = run([sys.executable, R, path, "--check"], text=True, env=penv)
    r2 = run([sys.executable, R, json_with(work, "pk-bad2", with_packs("pk-bad2", clip0={"overlay": {"name": "Leak Corner", "blend": "wrong"}})),
              "--check"], text=True, env=penv)
    check(r.returncode != 0 and "no member matching" in (r.stderr + r.stdout) and r2.returncode != 0 and "blend must be" in (r2.stderr + r2.stdout),
          "packs: a name no member has, or a blend that does not exist, stops --check with the reason",
          (r.stderr or r.stdout).strip()[-110:])
    # ---- the rule caps: a pack transition is the film's one motion transition; overlays and textures are devices
    sec = os.path.join(work, "pk-sec.json")
    json.dump({"sections": [{"start": 0, "end": 1.2, "label": "build", "energy": 0.4, "shot_s": [1, 2]},
                            {"start": 1.2, "end": 20, "label": "groove", "energy": 0.9, "shot_s": [0.5, 1.5]}], "drops": [1.2]}, open(sec, "w"))
    two = with_packs("pk-two", clip1={"trans": "pack:Burn Orange", "overlay": {"name": "Leak Corner"}},
                     clip2={"trans": {"pack": "transitions", "name": "Burn Orange"}}, texture={"name": "Frame White"},
                     grain={"name": "Grain Grey"})
    r = run([sys.executable, os.path.join(HERE, "rules_check.py"), json_with(work, "pk-two", two), "--sections", sec, "--json"], text=True, cwd=work)
    one = with_packs("pk-one", clip1={"trans": "pack:Burn Orange"}, grain={"name": "Grain Grey"},
                     sfx=[{"pack": "sfx", "name": "Impact Small", "hit": 1.2, "gain": 0.7}])
    r1 = run([sys.executable, os.path.join(HERE, "rules_check.py"), json_with(work, "pk-one", one), "--sections", sec, "--json"], text=True, cwd=work)
    try:
        ck = {c_["id"]: c_ for c_ in json.loads(r.stdout)["checks"]}
        c1 = {c_["id"]: c_ for c_ in json.loads(r1.stdout)["checks"]}
        check(ck["3.whip"]["status"] == "FAIL" and ck["3.whip"]["numbers"]["whips"] == 2 and ck["6.texture"]["status"] == "FAIL"
              and sorted(ck["6.texture"]["numbers"]["kinds"]) == ["pack overlay: leak corner", "pack texture: frame white"]
              and c1["3.whip"]["status"] == "PASS" and c1["3.whip"]["numbers"]["whips"] == 1 and c1["6.texture"]["numbers"]["kinds"] == []
              and c1["3.sfx"]["numbers"]["sfx"] == 1,
              "rules: two pack transitions break the one-whip cap, a pack overlay plus a texture the one-device cap; one transition "
              "with a film-wide grain plate passes, and a pack sound placed by \"hit\" is counted",
              f"3.whip {ck['3.whip']['status']}, 6.texture {ck['6.texture']['status']} {ck['6.texture']['numbers']['kinds']}")
    except (ValueError, KeyError) as ex:
        check(False, "rules: pack transitions, overlays and textures are counted against the caps", f"{ex!r} " + (r.stderr or r.stdout)[-200:])


def json_with(work, name, edl):
    path = os.path.join(work, name + ".json")
    json.dump(edl, open(path, "w"))
    return path
