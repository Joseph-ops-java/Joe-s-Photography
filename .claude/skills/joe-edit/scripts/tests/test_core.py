"""test_core.py — render core: source correctness and run safety (probe, rates, formats, caches, temp files, interrupted runs).

Run it alone with `python3 scripts/selftest.py --only core`. One function per item; each builds what it needs in
ctx.work, runs the script and says what it found:

  sources    non-square pixels, transport streams, interlaced and variable-rate clips come out right
  output     "out" can never be a file the edit reads; a failed encode leaves the old film alone
  sound      the mix is encoded and limited before the picture: one video encode however hot the mix
  check      what stops a render also stops --check (a cut-off download, a ramp with a transition)
  titles     no browser, or a browser that hangs: the title is still drawn
  lifecycle  SIGTERM leaves no process and no temp folder; dead folders are swept; progress lines
  disk       the parts are not copied into one file; a full disk is said before the first clip
  caches     measurements and LUT copies are found again; --no-cache reads none; the code version is in the key
  edges      a key written twice, out-of-range numbers and wrong types are one-line errors

How to add a check: check(ok, "core: what is tested", "the measured number"). Files go in ctx.work only; pass
env=env to every script so caches and temp files stay inside it. A render that fails is a check(False, ...) and an
early return from that function, not a crash.
"""
import glob, hashlib, inspect, signal, stat, time
from common import *
from fixtures import *

DRV = "import sys, json, os\nsys.path.insert(0, %r)\nimport render\n" % HERE


def _edl(work, name, edl):
    path = os.path.join(work, name + ".json")
    json.dump(edl, open(path, "w"))
    return path


def _r(path, env, *flags, **kw):
    return run([sys.executable, R, path, *flags], text=True, env=env, **kw)


def _drive(code, env, *argv):
    """Python that imports render.py and runs `code` (for what no command-line flag reaches)."""
    return run([sys.executable, "-c", DRV + code, *argv], text=True, env=env)


def _md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest()


def _audio_md5(path):
    return run(["ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0", "-c", "copy", "-f", "md5", "-"], text=True).stdout.strip()


def _click_ms(film):
    a = np.abs(read_audio(film)[:, 0])
    return float(np.argmax(a > 0.3 * a.max())) / 48 if len(a) and a.max() > 0 else -1.0


def _procs_with(token):
    """Command lines of running processes that mention `token`."""
    out = []
    for d in glob.glob("/proc/[0-9]*"):
        try:
            cmd = open(d + "/cmdline", "rb").read().replace(b"\0", b" ").decode("utf-8", "replace")
        except OSError:
            continue
        if token in cmd and int(os.path.basename(d)) != os.getpid():
            out.append(cmd[:160])
    return out


def _shim(work, name, body):
    """A folder to put first on PATH, holding one stand-in program."""
    d = os.path.join(work, "core_shim_" + name)
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, name)
    open(p, "w").write("#!/bin/sh\n" + body)
    os.chmod(p, os.stat(p).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return d


# ---------------------------------------------------------------- 1.1 - 1.4 sources
def sources(ctx):
    work, env, check, fx = ctx.work, ctx.env, ctx.check, ctx.fx
    # 1.1 pixels that are not square: 1440x1080 stored, 1920x1080 shown
    anam = fx.anamorphic()
    edl = {"out": os.path.join(work, "core_anam.mp4"), "look": "none", "clips": [{"src": anam, "in": 0.2, "out": 0.6}]}
    path, err = render(edl, "core_anam", work, env, flags=())
    if path:
        f = read_frames(edl["out"])
        ys, xs = np.where(f[len(f) // 2] > 150)
        sw, sh = int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)
        check(f.shape[1:] == (1080, 1920) and abs(sw - 400) <= 2 and abs(sh - 400) <= 2,
              "core: a 1440x1080 clip with 4:3 pixels renders 1920x1080 and its square stays square",
              f"film {f.shape[2]}x{f.shape[1]}, square {sw}x{sh} px (400x400 meant; unscaled pixels give 300 wide)")
    else:
        check(False, "core: a 1440x1080 clip with 4:3 pixels renders 1920x1080 and its square stays square", err)

    # 1.2 a transport stream: the flash on its frame, the click on the flash
    outs = {}
    for nm, src in (("mov", fx.sync_mov()), ("m2ts", fx.sync_m2ts())):
        e = {"out": os.path.join(work, f"core_ts_{nm}.mp4"), "look": "none", "fps": FPS, "size": [W, H],
             "clips": [{"src": src, "in": 1.7, "out": 2.3, "nat": 1}]}
        p_, err = render(e, f"core_ts_{nm}", work, env)
        if not p_:
            check(False, "core: an .m2ts clip shows the flash on its frame (no frozen picture)", err)
            return
        m = read_frames(e["out"]).mean((1, 2))
        outs[nm] = (int(m.argmax()), int((m > m.max() * 0.7).sum()), len(m), _click_ms(e["out"]), p_)
    a, b = outs["m2ts"], outs["mov"]
    check(a[0] == 15 and a[1] == 1 and a[2] == 30 and b[0] == 15,
          "core: an .m2ts clip shows the flash on its frame (no frozen picture)",
          f"flash on frame {a[0]} of {a[2]} ({a[1]} bright frame); the .mov copy: frame {b[0]}")
    check(abs(a[3] - b[3]) <= 1.0 and abs(a[3] - 300) < 12,
          "core: the sound of an .m2ts clip sits within 1 ms of where the .mov copy puts it",
          f"click at {a[3]:.2f} ms, .mov {b[3]:.2f} ms (the flash is at 300 ms)")
    pl = json.loads(_r(a[4], env, "--plan").stdout or "{}")
    remux = glob.glob(os.path.join(env["JOE_CACHE"], "remux-*.mov"))
    check(pl.get("segments", [{}])[0].get("src", "").endswith(".m2ts") and len(remux) == 1,
          "core: the transport stream is copied once into the cache and the edit list still names the original",
          f"plan src {os.path.basename(pl.get('segments', [{}])[0].get('src', '?'))}, {len(remux)} remux file(s)")

    # 1.3 interlaced: two pictures from every frame, no comb lines
    inter = fx.interlaced()
    edl = {"out": os.path.join(work, "core_inter.mp4"), "look": "none", "clips": [{"src": inter, "in": 0.4, "out": 0.8}]}
    path, err = render(edl, "core_inter", work, env, flags=())
    if path:
        f = read_frames(edl["out"])
        comb = float(np.mean([np.abs(y[1:] - y[:-1]).mean() for y in f]))
        raw = run(["ffmpeg", "-v", "error", "-i", inter, "-frames:v", "12", "-vf", "scale=in_range=tv:out_range=pc,format=gray",
                   "-f", "rawvideo", "-"]).stdout
        src = np.frombuffer(raw, np.uint8).reshape(-1, 1080, 1920).astype(float)
        comb0 = float(np.mean([np.abs(y[1:] - y[:-1]).mean() for y in src]))
        xs = [int(np.argmax(y.mean(0) > 120)) for y in f]
        steps = np.diff(xs)
        r = _r(path, env, "--check")
        fps = probe_stream(edl["out"], "r_frame_rate").get("r_frame_rate")
        check(comb < 1.0 and comb0 > 1.0 and fps == "50/1" and len(f) == 20 and (np.abs(steps - 16) <= 2).mean() > 0.9,
              "core: a 1080i25 clip is split into its 50 pictures a second, with no comb lines",
              f"line-to-line difference {comb:.2f} of 255 (the frames as stored: {comb0:.2f}); film at {fps}, the bar moves "
              f"{np.median(steps):.0f} px every frame ({len(f)} frames)")
        check(r.stdout.count("warning: interlaced:") == 1, "core: --check says once that a source is interlaced",
              r.stdout[r.stdout.find("warning: interlaced"):][:140])
    else:
        check(False, "core: a 1080i25 clip is split into its 50 pictures a second, with no comb lines", err)

    # 1.4 variable rate: the nominal rate votes, the film gets a rate players know
    drop, vfr = fx.rate_drop(), fx.sync_vfr()
    p_ = _edl(work, "core_drop", {"out": os.path.join(work, "core_drop.mp4"), "look": "none", "size": [W, H],
                                  "clips": [{"src": drop, "in": 0.2, "out": 3.2}]})
    pl = json.loads(_r(p_, env, "--plan").stdout or "{}")
    ck = _r(p_, env, "--check").stdout
    check(pl.get("fps") == "30" and "warning: variable frame rate: drop30-15.mp4" in ck,
          "core: a clip that is 30 fps then 15 fps gives a 30 fps film, and --check warns about the clip",
          f"film fps {pl.get('fps')} (the average is 22.7); " + ck[ck.find("warning: variable"):][:110])
    e = {"out": os.path.join(work, "core_vfr.mp4"), "look": "none", "size": [W, H],
         "clips": [{"src": vfr, "in": 1.7, "out": 2.3}]}
    p_, err = render(e, "core_vfr", work, env)
    if p_:
        m = read_frames(e["out"]).mean((1, 2))
        fps = probe_stream(e["out"], "r_frame_rate").get("r_frame_rate")
        check(fps == "50/1" and int(m.argmax()) == 15 and len(m) == 30,
              "core: a variable-rate clip is cut by time: the flash lands on its frame at the nominal rate",
              f"film at {fps} (average 33.4), flash on frame {int(m.argmax())} of {len(m)}")
    else:
        check(False, "core: a variable-rate clip is cut by time: the flash lands on its frame at the nominal rate", err)
    d = _drive("print(json.dumps([str(render.common_fps(x)) for x in (20.886, 33.4, 29.8, 59.6, 24.1)]))", env)
    check(d.stdout.strip() == '["24000/1001", "30", "30000/1001", "60000/1001", "24"]',
          "core: an odd measured rate is moved to the nearest rate films are played at", d.stdout.strip() + d.stderr[-200:])
    # a slow source (15, 12.5, 20 fps) goes to a rate that is a whole multiple of it: every picture held equally
    d = _drive("print(json.dumps([str(render.common_fps(x)) for x in (15, 12.5, 20, 14.985)]))", env)
    check(d.stdout.strip() == '["30", "25", "60", "30000/1001"]',
          "core: a 15, 12.5 or 20 fps source gets a film rate that is a whole multiple of it (30, 25, 60)", d.stdout.strip() + d.stderr[-200:])
    slow = os.path.join(work, "core_fps15.mov")
    run(["ffmpeg", "-v", "error", "-y", "-i", fx.counter(), "-an", "-vf", "fps=15", "-t", "1.6", "-c:v", "libx264", "-preset", "ultrafast",
         "-qp", "0", "-pix_fmt", "yuv420p", slow])
    e = {"out": os.path.join(work, "core_fps15.mp4"), "look": "none", "size": [W, H], "clips": [{"src": slow, "in": 0.0, "out": 1.6}]}
    p_, err = render(e, "core_fps15", work, env, flags=("--draft",))
    if p_:
        p_ = e["out"]
        fr = read_frames(p_)
        same = np.abs(np.diff(fr, axis=0)).mean((1, 2)) < 0.05          # True where a frame repeats the one before
        holds, n_ = [], 1
        for q in same:
            if q:
                n_ += 1
            else:
                holds.append(n_)
                n_ = 1
        fps = probe_stream(p_, "r_frame_rate").get("r_frame_rate")
        check(fps == "30/1" and len(holds) >= 20 and set(holds[1:]) == {2},
              "core: a 15 fps clip gives a 30 fps film with every picture held for exactly two frames (it was 23.976 with holds of 2, 1, 2, 1)",
              f"film at {fps}; frames each picture is held: {holds[:14]}")
    else:
        check(False, "core: a 15 fps clip gives a 30 fps film with every picture held for exactly two frames (it was 23.976 with holds of 2, 1, 2, 1)", err)


# ---------------------------------------------------------------- 1.5 output safety
def output(ctx):
    work, env, check, fx = ctx.work, ctx.env, ctx.check, ctx.fx
    cnt, tone = fx.counter(), fx.tone()
    d = os.path.join(work, "core_out")
    os.makedirs(d, exist_ok=True)
    src = os.path.join(d, "shoot.mp4")
    run(["ffmpeg", "-v", "error", "-y", "-i", cnt, "-t", "1", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", src])
    for n in ("film.draft.mp4", "film.instagram.mp4"):
        shutil.copyfile(src, os.path.join(d, n))
    before = _md5(src)
    cases = {
        "out is a source": {"out": src, "clips": [{"src": src, "in": 0, "out": 0.5}]},
        "the draft's name is a source": {"out": os.path.join(d, "film.mp4"), "clips": [{"src": os.path.join(d, "film.draft.mp4"), "in": 0, "out": 0.5}]},
        "a preset's name is the music": {"out": os.path.join(d, "film.mp4"), "music": {"src": os.path.join(d, "film.instagram.mp4")},
                                          "clips": [{"src": cnt, "in": 0, "out": 0.5}]},
        "out is an effect": {"out": os.path.join(d, "..", "core_out", "hit.mp4"), "sfx": [{"src": os.path.join(d, "hit.mp4"), "at": 0}],
                             "clips": [{"src": cnt, "in": 0, "out": 0.5}]},
    }
    shutil.copyfile(src, os.path.join(d, "hit.mp4"))
    got = {}
    for k, e in cases.items():
        e.update(look="none", fps=FPS, size=[W, H])
        r = _r(_edl(work, "core_out_case", e), env, "--check")
        got[k] = (r.returncode, "would write over a file it reads" in r.stderr)
    check(all(rc != 0 and said for rc, said in got.values()) and _md5(src) == before,
          "core: an \"out\" that is a source, or whose draft or preset name is one, is refused at --check",
          "; ".join(f"{k}: exit {v[0]}" + ("" if v[1] else " WITHOUT the message") for k, v in got.items()))
    # a failed encode leaves the film that was there
    out = os.path.join(d, "keepme.mp4")
    shutil.copyfile(src, out)
    old = _md5(out)
    real = shutil.which("ffmpeg")
    shim = _shim(work, "ffmpeg", f'case "$*" in *+faststart*) echo "shim: the disk went away" >&2; exit 1;; esac\nexec "{real}" "$@"\n')
    env2 = dict(env, PATH=shim + os.pathsep + env.get("PATH", os.environ["PATH"]))
    p_ = _edl(work, "core_out_fail", {"out": out, "look": "none", "fps": FPS, "size": [W, H], "clips": [{"src": cnt, "in": 0, "out": 0.5}]})
    r = _r(p_, env2, "--no-cache")
    left = [f for f in os.listdir(d) if ".part" in f]
    check(r.returncode != 0 and _md5(out) == old and not left and r.stderr.strip().split("\n")[-1].startswith("FAILED "),
          "core: an encode that fails leaves the earlier film untouched and no .part file",
          f"exit {r.returncode}, md5 {'same' if _md5(out) == old else 'CHANGED'}, left {left}, last line: {r.stderr.strip().split(chr(10))[-1][:80]}")
    r = _r(p_, env, "--no-cache")
    check(r.returncode == 0 and _md5(out) != old and not [f for f in os.listdir(d) if ".part" in f],
          "core: a finished encode replaces the film (written as .part first, then moved)",
          f"exit {r.returncode}, last line: {r.stderr.strip().split(chr(10))[-1][-60:]}")


# ---------------------------------------------------------------- 1.6 the sound is settled before the picture
def sound(ctx):
    work, env, check, fx = ctx.work, ctx.env, ctx.check, ctx.fx
    rng = np.random.default_rng(1)
    n = 48000 * 3
    t = np.arange(n) / 48000
    x = 0.25 * np.sign(np.sin(2 * np.pi * 55 * t)) + 0.02 * rng.standard_normal(n)
    for i in range(0, n, 12000):
        x[i:i + 400] += 0.75 * rng.standard_normal(400)
    hot = os.path.join(work, "core_hot.wav")
    write_wav(hot, np.clip(x, -1, 1))
    log = os.path.join(work, "core_encodes.log")
    real = shutil.which("ffmpeg")
    shim = _shim(work, "ffmpeg", f'case "$*" in *+faststart*) echo video >> "{log}";; esac\nexec "{real}" "$@"\n')
    env2 = dict(env, PATH=shim + os.pathsep + env.get("PATH", os.environ["PATH"]))
    out = os.path.join(work, "core_hot.mp4")
    p_ = _edl(work, "core_hot", {"out": out, "look": "none", "fps": FPS, "size": [W, H], "lufs": -6,
                                 "music": {"src": hot, "fade_in": 0, "fade_out": 0}, "clips": [{"src": fx.counter(), "in": 0, "out": 2}]})
    r = _r(p_, env2, "--no-cache", "--keep")
    kept = re.search(r"temp kept: (\S+)", r.stderr)
    n_enc = len(open(log).read().split()) if os.path.exists(log) else 0
    rounds = r.stdout.count("limiter added")
    tp = re.search(r"true peak (-?[\d.]+) dBTP", r.stdout)
    check(r.returncode == 0 and rounds >= 1 and n_enc == 1 and tp and float(tp.group(1)) <= -0.95,
          "core: a mix that peaks over the ceiling after AAC is limited before the picture is encoded (one video encode)",
          f"limiter added {rounds} time(s), {n_enc} video encode(s), true peak {tp.group(1) if tp else '?'} dBTP {r.stderr[-200:] if r.returncode else ''}")
    if kept and os.path.isdir(kept.group(1)):
        mix = glob.glob(os.path.join(kept.group(1), "mix-*.mp4"))
        a, b = _audio_md5(out), _audio_md5(mix[0]) if mix else "-"
        ln = lengths(out)
        check(bool(mix) and a == b and a.startswith("MD5=") and abs(ln["a"] - 2.0) < 0.05 and abs(ln["v"] - 2.0) < 0.021,
              "core: the film's sound is the pre-encoded mix, packet for packet, and still as long as the picture",
              f"{a} / {b}; sound {ln['a']:.3f}s, picture {ln['v']:.3f}s")
        shutil.rmtree(kept.group(1), ignore_errors=True)
    else:
        check(False, "core: the film's sound is the pre-encoded mix, packet for packet, and still as long as the picture", r.stderr[-300:])


# ---------------------------------------------------------------- 1.7, 1.8 --check says what the render would
def check_equals_render(ctx):
    work, env, check, fx = ctx.work, ctx.env, ctx.check, ctx.fx
    cnt = fx.counter()
    d = os.path.join(work, "core_cut")
    os.makedirs(d, exist_ok=True)
    full, tail = os.path.join(d, "full.mp4"), os.path.join(d, "tail.mp4")
    run(["ffmpeg", "-v", "error", "-y", "-i", cnt, "-an", "-c:v", "libx264", "-preset", "ultrafast", "-g", "10", "-movflags", "+faststart", full])
    run(["ffmpeg", "-v", "error", "-y", "-i", cnt, "-an", "-c:v", "libx264", "-preset", "ultrafast", "-g", "10", tail])
    cut, nomoov = os.path.join(d, "cut40.mp4"), os.path.join(d, "nomoov.mp4")
    for a, b in ((full, cut), (tail, nomoov)):
        data = open(a, "rb").read()
        open(b, "wb").write(data[:int(len(data) * 0.4)])
    base = {"look": "none", "fps": FPS, "size": [W, H]}
    late = _r(_edl(work, "core_cut_late", dict(base, out=os.path.join(d, "o.mp4"), clips=[{"src": cut, "in": 1.8, "out": 2.2}])), env, "--check")
    early = _r(_edl(work, "core_cut_early", dict(base, out=os.path.join(d, "o.mp4"), clips=[{"src": cut, "in": 0.1, "out": 0.5}])), env, "--check")
    whole = _r(_edl(work, "core_cut_whole", dict(base, out=os.path.join(d, "o.mp4"), clips=[{"src": full, "in": 1.8, "out": 2.2}])), env, "--check")
    check(late.returncode != 0 and "incomplete download" in late.stderr and "clips[0]" in late.stderr and "cut40.mp4" in late.stderr,
          "core: a download cut to 40% (index at the front, so it still opens) is caught at --check where the edit reads past the data",
          f"exit {late.returncode}: {' '.join(late.stderr.split())[:170]}")
    check(early.returncode == 0 and whole.returncode == 0,
          "core: the same file passes where the edit stays inside the data, and so does the whole file",
          f"exit {early.returncode} / {whole.returncode} {early.stderr[-150:]}{whole.stderr[-150:]}")
    # the music, cut short the same way: an mp3 keeps saying its full length, and the film ran silent from there
    mp3, mcut = os.path.join(d, "music.mp3"), os.path.join(d, "music_cut.mp3")
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=330:duration=4", "-c:a", "libmp3lame", "-b:a", "128k", mp3])
    if os.path.exists(mp3) and os.path.getsize(mp3) > 1000:
        data = open(mp3, "rb").read()
        open(mcut, "wb").write(data[:int(len(data) * 0.4)])
        said = probe_stream(mcut, "duration", "a:0").get("duration")
        mk = lambda name, m_, out_: _r(_edl(work, name, dict(base, out=os.path.join(d, "o.mp4"), music={"src": m_},
                                                             sfx=[{"src": mcut, "at": 0.0, "gain": 0.5}] if name.endswith("sfx") else [],
                                                             clips=[{"src": full, "in": 0.0, "out": out_}])), env, "--check")
        bad_, ok_, short_, sfx_ = mk("core_mus_cut", mcut, 2.3), mk("core_mus_ok", mp3, 2.3), mk("core_mus_short", mcut, 1.0), mk("core_mus_sfx", mp3, 2.3)
        check(bad_.returncode != 0 and "incomplete download" in bad_.stderr and "music:" in bad_.stderr and "music_cut.mp3" in bad_.stderr
              and sfx_.returncode != 0 and "sfx[0]" in sfx_.stderr,
              "core: music (or an effect) cut to 40% of its bytes is refused at --check where the film plays past its sound (it rendered silent, exit 0, no warning)",
              f"the cut mp3 says {said} s; exit {bad_.returncode}: {' '.join(bad_.stderr.split())[:150]}")
        check(ok_.returncode == 0 and short_.returncode == 0,
              "core: the whole track passes, and the cut one passes in a film that ends before its sound does",
              f"exit {ok_.returncode} / {short_.returncode} {ok_.stderr[-150:]}{short_.stderr[-150:]}")
    else:
        check(False, "core: music (or an effect) cut to 40% of its bytes is refused at --check where the film plays past its sound (it rendered silent, exit 0, no warning)",
              "this ffmpeg cannot write an mp3 (libmp3lame)")
    r = _r(_edl(work, "core_cut_moov", dict(base, out=os.path.join(d, "o.mp4"), clips=[{"src": nomoov, "in": 0.1, "out": 0.5}])), env, "--check")
    check(r.returncode != 0 and "incomplete download" in r.stderr and "Fetch it again" in r.stderr,
          "core: a file that ends before its index (\"moov atom not found\") is called an incomplete download too",
          f"exit {r.returncode}: {' '.join(r.stderr.split())[:170]}")
    # 1.8 the ramp-with-transition refusal, at --check
    e = dict(base, out=os.path.join(work, "core_ramp.mp4"), clips=[
        {"src": cnt, "in": 0.0, "out": 0.6}, {"src": cnt, "in": 0.8, "out": 1.6, "ramp": [[0, 1], [0.3, 2]], "trans": "whip"}])
    r = _r(_edl(work, "core_ramp", e), env, "--check")
    check(r.returncode != 0 and "clips[1]: a clip with a ramp cannot take a \"trans\"" in r.stderr,
          "core: a ramp on a clip that comes in by a transition is refused at --check, not minutes into the render",
          f"exit {r.returncode}: {r.stderr.strip()[:140]}")
    import render as rd
    allowed = ("rendered {got} frames",)               # depends on what ffmpeg wrote: cannot be known before the render
    static = []
    for name in ("render_group", "clip_chain", "clip_fx", "still_chain", "grade", "exposure", "build_audio", "build_titles",
                 "cell_clip", "cells_of", "focus_of", "filt", "stretch", "signoff_sfx"):
        fn = getattr(rd.Render, name, None)
        if fn is None:
            continue
        src = inspect.getsource(fn)
        for m in re.finditer(r"raise EDLError\(.*", src):
            if not any(a in m.group(0) for a in allowed):
                static.append(f"{name}: {m.group(0)[:70]}")
    check(not static, "core: no function that runs only in the render refuses an edit list for what it says (--check would miss it)",
          "; ".join(static) or "render_group, clip_chain, clip_fx, still_chain, grade, build_audio, build_titles: only the frame count is checked there")
    words = os.path.join(work, "core_bad.words.json")
    json.dump({"words": [{"text": "a"}]}, open(words, "w"))
    e = dict(base, out=os.path.join(work, "core_words.mp4"), captions={"words": {fx.sync(): words}},
             clips=[{"src": fx.sync(), "in": 1.0, "out": 2.0, "nat": 1}])
    r = _r(_edl(work, "core_words", e), env, "--check")
    check(r.returncode != 0 and "not a word-timing file" in r.stderr,
          "core: a word file the captions cannot read is refused at --check", f"exit {r.returncode}: {r.stderr.strip()[:140]}")


# ---------------------------------------------------------------- 1.9 kinetic titles without a working browser
def titles(ctx):
    work, env, check, fx = ctx.work, ctx.env, ctx.check, ctx.fx
    cnt = fx.counter()
    nob = os.path.join(work, "core_nobrowser")
    os.makedirs(nob, exist_ok=True)
    env2 = dict(env, PLAYWRIGHT_BROWSERS_PATH=nob)
    base = {"look": "none", "fps": FPS, "size": [W, H], "clips": [{"src": cnt, "in": 0.0, "out": 0.8}]}
    plain = dict(base, out=os.path.join(work, "core_kin0.mp4"))
    tit = dict(base, out=os.path.join(work, "core_kin1.mp4"), titles=[{"text": "JOE", "start": 0.0, "end": 0.8, "anim": "stagger"}])
    p0, err0 = render(plain, "core_kin0", work, env2)
    p1 = _edl(work, "core_kin1", tit)
    r = _r(p1, env2, "--draft", "--no-cache")
    ck = _r(p1, env2, "--check")
    d1 = os.path.join(work, "core_kin1.draft.mp4")
    if p0 and r.returncode == 0 and os.path.exists(d1):
        a, b = read_frames(plain["out"]), read_frames(d1)
        h, w = a.shape[1:]
        diff = float(np.abs(a[20:30, h // 3:2 * h // 3, w // 4:3 * w // 4] - b[20:30, h // 3:2 * h // 3, w // 4:3 * w // 4]).mean())
        check(diff > 2 and "kinetic titles need" in r.stdout and "kinetic titles need" in ck.stdout and ck.returncode == 0,
              "core: with no browser to draw it, an animated title is drawn plain, with a warning at --check and in the render",
              f"exit {r.returncode}; the title changes its part of the frame by {diff:.1f} levels on average")
    else:
        check(False, "core: with no browser to draw it, an animated title is drawn plain, with a warning at --check and in the render",
              (err0 or r.stderr)[-300:])
    tc = run(["node", os.path.join(HERE, "titles.js"), "--check"], text=True, env=env2) if shutil.which("node") else None
    if tc is not None:
        check(tc.returncode == 1 and ("Chromium" in tc.stderr or "playwright not found" in tc.stderr),
              "titles.js: --check fails when the browser is missing, and says which part is", tc.stderr.strip()[:140])
    # a browser that hangs: the call is given up, the title still drawn, nothing left running
    token = "core-hang-%d" % os.getpid()
    shim = _shim(work, "node", f'[ "$2" = "--check" ] && exit 0\nexec "{sys.executable}" -c "import time; time.sleep(90)" {token}\n')
    env3 = dict(env, PATH=shim + os.pathsep + env.get("PATH", os.environ["PATH"]))
    tit2 = dict(tit, out=os.path.join(work, "core_kin2.mp4"))
    p2 = _edl(work, "core_kin2", tit2)
    t0 = time.time()
    r = _drive("render.Render.KINETIC_TIMEOUT = 1\nsys.argv = ['render.py', sys.argv[1], '--draft', '--no-cache']\nrender.main()\n", env3, p2)
    took = time.time() - t0
    d2 = os.path.join(work, "core_kin2.draft.mp4")
    ok = r.returncode == 0 and os.path.exists(d2) and "could not be made" in r.stdout
    diff = 0.0
    if ok and p0:
        a, b = read_frames(plain["out"]), read_frames(d2)
        h, w = a.shape[1:]
        diff = float(np.abs(a[20:30, h // 3:2 * h // 3, w // 4:3 * w // 4] - b[20:30, h // 3:2 * h // 3, w // 4:3 * w // 4]).mean())
    time.sleep(0.2)
    left = _procs_with(token)
    check(ok and diff > 2 and took < 40 and not left,
          "core: a title browser that hangs is given up after its time limit, the title is drawn plain and no process is left",
          f"exit {r.returncode} in {took:.0f}s, title changes the frame by {diff:.1f}, {len(left)} process(es) left {r.stderr[-200:] if not ok else ''}")


# ---------------------------------------------------------------- 1.10 lifecycle and progress
def lifecycle(ctx):
    work, env, check, fx = ctx.work, ctx.env, ctx.check, ctx.fx
    cnt = fx.counter()
    tmp = env["TMPDIR"]
    mine = lambda: sorted(n for n in os.listdir(tmp) if n.startswith("joe-edit-") and n != "joe-edit-cache")
    # folders of dead renders are swept, a kept one and a live one are not
    dead = subprocess.Popen([sys.executable, "-c", "pass"])
    dead.wait()
    for name, pid in (("joe-edit-dead", dead.pid), ("joe-edit-kept", None), ("joe-edit-live", os.getpid())):
        os.makedirs(os.path.join(tmp, name), exist_ok=True)
        open(os.path.join(tmp, name, "part0000.mov"), "w").write("x")
        if pid:
            open(os.path.join(tmp, name, "owner.pid"), "w").write(str(pid))
    out = os.path.join(work, "core_life.mp4")
    p_ = _edl(work, "core_life", {"out": out, "look": "none", "fps": FPS, "size": [W, H],
                                  "clips": [{"src": cnt, "in": 0.1 * k, "out": 0.1 * k + 0.3} for k in range(4)]})
    r = _r(p_, env, "--draft", "--no-cache")
    now = mine()
    check(r.returncode == 0 and now == ["joe-edit-kept", "joe-edit-live"],
          "core: the temp folder of a render that died is removed by the next one; a kept folder and a running render's are not",
          f"left after the render: {now}")
    for n in ("joe-edit-kept", "joe-edit-live"):
        shutil.rmtree(os.path.join(tmp, n), ignore_errors=True)
    lines = r.stderr.strip().split("\n")
    check(any(re.search(r"clips 4/4", l) for l in lines) and any("measure done" in l for l in lines)
          and lines[-1] == "DONE " + os.path.splitext(out)[0] + ".draft.mp4" and "DONE" not in r.stdout,
          "core: a render prints each stage as it ends, the clip count, and DONE <file> as its last line (on stderr)",
          " | ".join(l.strip() for l in lines[-4:])[:200])
    bad = _r(_edl(work, "core_life_bad", {"out": out, "look": "none", "clips": [{"src": cnt, "in": 5.0, "out": 9.0}]}), env, "--draft")
    check(bad.returncode == 1 and bad.stderr.strip().split("\n")[-1].startswith("FAILED clips[0]: out=9.0 is past the end"),
          "core: a render that cannot start ends with FAILED <reason>", bad.stderr.strip().split("\n")[-1][:120])
    ck = _r(p_, env, "--check")
    check("DONE" not in ck.stderr and "FAILED" not in ck.stderr and ck.stderr == "",
          "core: --check prints no progress lines", ck.stderr[:100])
    # SIGTERM in the middle of a render
    big = os.path.join(work, "core_term.mp4")
    p_ = _edl(work, "core_term", {"out": big, "look": "none", "fps": FPS, "size": [1920, 1080],
                                  "clips": [{"src": cnt, "in": 0.02 * k, "out": 0.02 * k + 1.2} for k in range(40)]})
    errf = os.path.join(work, "core_term.err")
    with open(errf, "w") as ef:
        pr = subprocess.Popen([sys.executable, R, p_, "--no-cache"], stdout=subprocess.DEVNULL, stderr=ef, env=env)
        t0 = time.time()
        while time.time() - t0 < 30 and "measure done" not in open(errf).read() and pr.poll() is None:
            time.sleep(0.05)
        time.sleep(0.6)
        mid = mine()
        kids = _procs_with(os.path.join(tmp, "joe-edit-"))
        pr.send_signal(signal.SIGTERM)
        try:
            rc = pr.wait(timeout=30)
        except subprocess.TimeoutExpired:
            pr.kill()
            rc = "did not stop in 30 s"
    time.sleep(0.3)
    after, left = mine(), _procs_with(os.path.join(tmp, "joe-edit-"))
    last = open(errf).read().strip().split("\n")[-1]
    parts = glob.glob(os.path.join(work, "core_term*.mp4"))
    check(rc == 143 and mid and kids and not after and not left and not parts and last == "FAILED stopped by SIGTERM",
          "core: SIGTERM in the middle of a render ends its ffmpeg processes, removes its temp folder and writes no film",
          f"exit {rc}; while rendering: {len(mid)} temp folder, {len(kids)} ffmpeg; after: {len(after)} folder(s), {len(left)} process(es), "
          f"{len(parts)} film file(s); last line: {last[:60]}")
    # review.py told to stop: its temp folder goes too
    draft = os.path.splitext(out)[0] + ".draft.mp4"
    if os.path.exists(draft):
        pr = subprocess.Popen([sys.executable, os.path.join(HERE, "review.py"), os.path.join(work, "core_life.json"), draft,
                               os.path.join(work, "core_review.html"), "--stage", "test"], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, env=env)
        time.sleep(0.35)
        running = pr.poll() is None
        pr.send_signal(signal.SIGTERM)
        try:
            rc = pr.wait(timeout=20)
        except subprocess.TimeoutExpired:
            pr.kill()
            rc = "did not stop"
        time.sleep(0.2)
        left = [n for n in os.listdir(tmp) if n.startswith("joe-review-")]
        check(not left and rc in (0, 143), "review.py: SIGTERM removes its temp folder",
              f"exit {rc} ({'stopped while running' if running else 'had already finished'}), left {left}")


# ---------------------------------------------------------------- 1.11 disk
def disk(ctx):
    work, env, check, fx = ctx.work, ctx.env, ctx.check, ctx.fx
    cnt = fx.counter()
    out = os.path.join(work, "core_disk.mp4")
    e = {"out": out, "look": "none", "fps": FPS, "size": [W, H], "titles": [{"text": "A", "start": 0, "end": 0.5}],
         "clips": [{"src": cnt, "in": 0.0, "out": 0.5}, {"black": 0.1}, {"src": cnt, "in": 1.0, "out": 1.5},
                   {"burst": [{"src": cnt, "in": 0.5}, {"src": cnt, "in": 1.2}], "frames": 3}, {"src": cnt, "in": 0.3, "out": 0.9}]}
    p_ = _edl(work, "core_disk", e)
    r = _r(p_, env, "--no-cache", "--keep")
    kept = re.search(r"temp kept: (\S+)", r.stderr)
    if r.returncode == 0 and kept:
        k = kept.group(1)
        parts = sorted(glob.glob(os.path.join(k, "part*.mov")))
        psize = sum(os.path.getsize(f) for f in parts)
        total = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(k) for f in fs)
        lst = os.path.join(k, "list.txt")
        joined = os.path.join(work, "core_disk_joined.mov")
        run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", joined])
        md = lambda ins: run(["ffmpeg", "-v", "error", *ins, "-f", "md5", "-pix_fmt", "yuv420p", "-"], text=True).stdout.strip()
        a, b = md(["-f", "concat", "-safe", "0", "-i", lst]), md(["-i", joined])
        nf = len(read_frames(out))
        check(not os.path.exists(os.path.join(k, "cut.mov")) and total < psize * 1.3 + 2e6 and a == b and a.startswith("MD5=") and nf == 91,
              "core: the parts are read in place (no joined copy): the temp folder holds them once, and the picture decodes the same",
              f"parts {psize / 1e6:.2f} MB, whole temp folder {total / 1e6:.2f} MB (a joined copy made it about twice the parts); "
              f"decoded {a} both ways; {nf} frames")
        check(not os.path.exists(os.path.join(k, "owner.pid")), "core: a folder kept with --keep carries no owner mark (the sweep leaves it)",
              str(os.listdir(k))[:120])
        shutil.rmtree(k, ignore_errors=True)
    else:
        check(False, "core: the parts are read in place (no joined copy): the temp folder holds them once, and the picture decodes the same",
              r.stderr[-300:])
    # the estimate against real parts, under a look with grain (every real look has it): it must not come out low
    gsrc = os.path.join(work, "core_grain_src.mov")
    rng = np.random.default_rng(5)
    yy, xx = np.mgrid[0:H, 0:W]
    make_frames(gsrc, [np.clip(60 + 90 * ((xx // 64 + yy // 64 + k) % 2) + 40 * np.sin(xx / 37.0 + k / 5.0) + rng.normal(0, 2.0, (H, W)), 16, 235).astype(np.uint8)
                       for k in range(50)])
    ge = {"out": os.path.join(work, "core_grain.mp4"), "look": "club", "looks": {"club": {"grain": 4}}, "fps": FPS, "size": [1920, 1080],
          "clips": [{"src": gsrc, "in": 0.0, "out": 0.5}, {"src": gsrc, "in": 0.5, "out": 1.0}]}
    gp = _edl(work, "core_grain", ge)
    r = _r(gp, env, "--no-cache", "--keep", "--no-luts")
    kept = re.search(r"temp kept: (\S+)", r.stderr)
    d = _drive("e = render.load_edl(sys.argv[1]) if hasattr(render, 'load_edl') else json.load(open(sys.argv[1]))\n"
               "r = render.Render(e, sys.argv[1], no_luts=True)\nr.mode = 'plan'\nr.validate(); r.choose_format(); r.build_timeline()\n"
               "print(json.dumps([r.temp_need(), r.nframes * r.w * r.h * r.TEMP_BYTES]))", env, gp)
    if r.returncode == 0 and kept and d.stdout.strip().startswith("["):
        k = kept.group(1)
        psize = sum(os.path.getsize(f) for f in glob.glob(os.path.join(k, "part*.mov")))
        need, plain = json.loads(d.stdout.strip())
        check(psize <= need <= 3 * psize and plain < need,
              "core: under a look with grain the temp estimate covers the real size of the parts (the plain figure was 1.8x too low on graded footage)",
              f"parts {psize / 1e6:.1f} MB, estimate {need / 1e6:.1f} MB (the figure without grain: {plain / 1e6:.1f} MB)")
        shutil.rmtree(k, ignore_errors=True)
    else:
        check(False, "core: under a look with grain the temp estimate covers the real size of the parts (the plain figure was 1.8x too low on graded footage)",
              (r.stderr[-200:] + d.stderr[-300:]))
    # a part that comes out bigger than the table said stops the render as soon as it is known, not when the disk fills
    code = ("import collections\n"
            "U = collections.namedtuple('U', 'total used free')\n"
            "calls = []\n"
            "def usage(p):\n    calls.append(1)\n    return U(10 ** 12, 0, 10 ** 12 if len(calls) == 1 else 10 ** 5)\n"
            "render.shutil.disk_usage = usage\n"
            "sys.argv = ['render.py', sys.argv[1], '--no-cache', '--no-luts']\n"
            "render.main()\n")
    r = _drive(code, env, gp)
    check(r.returncode != 0 and "not enough disk space" in r.stderr and "its first" in r.stderr
          and not [n for n in os.listdir(env["TMPDIR"]) if n.startswith("joe-edit-") and n != "joe-edit-cache"],
          "core: the space left is checked again as parts finish, from their real size, and the render stops with the same message",
          f"exit {r.returncode}: {' '.join(r.stderr.split())[-220:]}")
    # a disk too small is said before the first clip is encoded
    code = ("import shutil, collections\n"
            "U = collections.namedtuple('U', 'total used free')\n"
            "render.shutil.disk_usage = lambda p: U(10 ** 9, 10 ** 9 - 5 * 10 ** 6, 5 * 10 ** 6)\n"
            "seen = []\n"
            "orig = render.Render.render_group\n"
            "render.Render.render_group = lambda self, *a: (seen.append(1), orig(self, *a))[1]\n"
            "sys.argv = ['render.py', sys.argv[1], '--no-cache']\n"
            "try:\n    render.main()\nfinally:\n    print('groups', len(seen))\n")
    big = _edl(work, "core_space", {"out": os.path.join(work, "core_space.mp4"), "look": "none", "fps": FPS, "size": [1920, 1080],
                                    "clips": [{"src": cnt, "in": 0.0, "out": 2.0}]})
    r = _drive(code, env, big)
    check(r.returncode != 0 and "not enough disk space" in r.stderr and "groups 0" in r.stdout
          and not [n for n in os.listdir(env["TMPDIR"]) if n.startswith("joe-edit-") and n != "joe-edit-cache"],
          "core: a disk too small for the parts stops the render before the first clip, with the sizes",
          f"exit {r.returncode}: {' '.join(r.stderr.split())[:170]}")
    d = _drive("r = render.Render({'out': 'x.mp4', 'clips': []}, 'x.json')\nr.nframes, r.w, r.h, r.draft = 360, 1920, 1080, False\n"
               "print(round(r.nframes * r.w * r.h * r.TEMP_BYTES / 1e6))", env)
    check(d.stdout.strip() == "231", "core: the estimate for 6 s of 1080p60 is the measured size of its parts (about 225 MB)",
          d.stdout.strip() + " MB " + d.stderr[-100:])
    # the cache trim never deletes what this run made or used
    cache = os.path.join(work, "core_prune_cache")
    env2 = dict(env, JOE_CACHE=cache, JOE_CACHE_GB="0.000001")
    p2 = _edl(work, "core_prune", dict(e, out=os.path.join(work, "core_prune.mp4")))
    a = _r(p2, env2, "--draft")
    b = _r(p2, env2, "--draft")
    hit = re.search(r"parts: (\d+) of (\d+) taken from the cache", b.stdout)
    check(a.returncode == 0 and b.returncode == 0 and hit and hit.group(1) == hit.group(2),
          "core: with the cache over its size limit, this run's own parts are kept (the next draft finds them all)",
          (hit.group(0) if hit else "no part came from the cache: " + b.stdout[-200:]) + " with a 1 kB limit")
    old = os.path.join(cache, "0" * 40 + ".mov")
    open(old, "wb").write(b"x" * 4096)
    os.utime(old, (1, 1))
    _r(p2, env2, "--draft")
    check(not os.path.exists(old), "core: a part no run has used for a long time is still trimmed", str(os.path.exists(old)))


# ---------------------------------------------------------------- 1.12 caches
def caches(ctx):
    work, env, check, fx = ctx.work, ctx.env, ctx.check, ctx.fx
    d = os.path.join(work, "core_cache")
    os.makedirs(d, exist_ok=True)
    src = os.path.join(d, "clip.mov")
    shutil.copyfile(fx.texture(), src)
    cube = os.path.join(d, "ident.cube")
    open(cube, "w").write("LUT_3D_SIZE 2\n" + "".join(f"{r_} {g_} {b_}\n" for b_ in (0, 1) for g_ in (0, 1) for r_ in (0, 1)))
    cache = os.path.join(d, "cache")
    env2 = dict(env, JOE_CACHE=cache)
    p_ = _edl(work, "core_cache", {"out": os.path.join(d, "o.mp4"), "look": "none", "fps": FPS, "size": [W, H],
                                   "clips": [{"src": src, "in": 0.1, "out": 0.7, "input_lut": cube}]})
    runs = []
    for step in ("first", "second", "touched", "no-cache"):
        if step == "touched":
            os.utime(src, (time.time() + 5, time.time() + 5))
        r = _r(p_, env2, "--draft", *(("--no-cache",) if step == "no-cache" else ()))
        m = re.search(r"clips \((\d+) encoded, (\d+) from cache\)", r.stdout)
        runs.append((step, r.returncode, m.group(1) if m else "?", m.group(2) if m else "?"))
    check([x[2:] for x in runs] == [("1", "0"), ("0", "1"), ("1", "0"), ("1", "0")] and all(x[1] == 0 for x in runs),
          "core: a clip with an \"input_lut\" comes from the cache on the second draft; touching the source, or --no-cache, encodes it again",
          "; ".join(f"{x[0]}: {x[2]} encoded, {x[3]} from cache" for x in runs))
    # measurements on disk: found again, not read with --no-cache, and keyed by the code that made them
    code = ("edl = {'out': sys.argv[2], 'look': 'club', 'fps': 50, 'size': [960, 540], 'clips': [{'src': sys.argv[1], 'in': 0.1, 'out': 0.7}]}\n"
            "def fresh(cache=True):\n"
            "    r = render.Render(json.loads(json.dumps(edl)), sys.argv[2] + '.json', cache=cache, no_luts=True)\n"
            "    r.mode = 'render'; r.validate(); r.choose_format(); r.build_timeline(); r.tmp = os.path.dirname(sys.argv[2])\n"
            "    return r, r.edl['clips'][0]\n"
            "r, c = fresh(); a = r.sample(c)\n"
            "files = sorted(f for f in os.listdir(os.environ['JOE_CACHE']) if f.startswith('meas-'))\n"
            "real = render.ff_raw\n"
            "calls = []\n"
            "render.ff_raw = lambda *x, **k: (calls.append(1), real(*x, **k))[1]\n"
            "r, c = fresh(); b = r.sample(c); n_hit = len(calls)\n"
            "r, c = fresh(cache=False); r.sample(c); n_nocache = len(calls) - n_hit\n"
            "name1 = os.path.basename(r.__class__.meas_file(fresh()[0], c, ('x', 0.1, 0.7, ())))\n"
            "render._CODE_VER[:] = ['another-version']\n"
            "r, c = fresh(); r.sample(c); n_ver = len(calls) - n_hit - n_nocache\n"
            "name2 = os.path.basename(r.meas_file(c, ('x', 0.1, 0.7, ())))\n"
            "print(json.dumps({'files': len(files), 'same': bool(a['blk'] == b['blk'] and a['noise'] == b['noise'] and (a['px'] == b['px']).all()),\n"
            "                  'hit': n_hit, 'nocache': n_nocache, 'ver': n_ver, 'names': name1 != name2, 'ver_len': len(render.code_ver())}))\n")
    env3 = dict(env, JOE_CACHE=os.path.join(d, "cache2"))
    os.makedirs(env3["JOE_CACHE"], exist_ok=True)
    r = _drive(code, env3, src, os.path.join(d, "m.mp4"))
    try:
        j = json.loads(r.stdout.strip().split("\n")[-1])
    except (ValueError, IndexError):
        j = {}
    check(j.get("files") == 1 and j.get("same") is True and j.get("hit") == 0 and j.get("nocache", 0) >= 1
          and j.get("ver", 0) >= 1 and j.get("names") is True,
          "core: a clip's measurement is kept as meas-<sha>.json and read back without decoding; --no-cache and a changed "
          "detector or picture code measure again",
          (json.dumps(j) if j else r.stderr[-300:]))
    d2 = _drive("import hashlib\nr = render.Render({'out': 'x.mp4', 'clips': []}, 'x.json')\nr.tmp = sys.argv[2]\n"
                "a = r.cube_copy(sys.argv[1], 'in')\nb = r.cube_copy(sys.argv[1], 'in')\n"
                "print(os.path.basename(a), a == b, hashlib.sha256(open(sys.argv[1], 'rb').read()).hexdigest()[:16] in a)", env, cube, d)
    check(d2.stdout.strip().endswith("True True") and d2.stdout.startswith("in"),
          "core: a LUT's copy in the temp folder is named by its content (the same name in every run)", d2.stdout.strip() + d2.stderr[-150:])


# ---------------------------------------------------------------- 1.13 validator edges
def edges(ctx):
    work, env, check, fx = ctx.work, ctx.env, ctx.check, ctx.fx
    cnt, tone = fx.counter(), fx.tone()
    dup = os.path.join(work, "core_dup.json")
    open(dup, "w").write('{"out": "%s", "look": "none", "clips": [{"src": "%s", "in": 0.2, "in": 0.9, "out": 1.4}]}'
                         % (os.path.join(work, "core_dup.mp4"), cnt))
    r = _r(dup, env, "--check")
    check(r.returncode != 0 and '"in" is written twice' in r.stderr and "0.2" in r.stderr and "0.9" in r.stderr,
          "core: a key written twice in one object is an error that names the key and both values", r.stderr.strip()[:170])
    base = {"out": os.path.join(work, "core_edge.mp4"), "look": "none", "fps": FPS, "size": [W, H]}
    clip = {"src": cnt, "in": 0.2, "out": 0.8}
    cases = {
        "speed 0.01": dict(base, clips=[dict(clip, speed=0.01)]),
        "speed 25": dict(base, clips=[dict(clip, speed=25)]),
        "ramp speed 40": dict(base, clips=[dict(clip, ramp=[[0, 1], [0.2, 40]])]),
        "freeze 61": dict(base, clips=[dict(clip, freeze=61)]),
        "freeze dur 61": dict(base, clips=[dict(clip, freeze={"dur": 61})]),
        "black 61": dict(base, clips=[clip, {"black": 61}]),
        "trans_dur 3": dict(base, clips=[clip, dict(clip, trans="whip", trans_dur=3)]),
        "music gain 9": dict(base, clips=[clip], music={"src": tone, "gain": 9}),
        "sfx gain 9": dict(base, clips=[clip], sfx=[{"src": tone, "at": 0, "gain": 9}]),
        "trans a list": dict(base, clips=[clip, dict(clip, trans=["whip"])]),
        "look a list": dict(base, clips=[dict(clip, look=["club"])]),
        "burst look a dict": dict(base, clips=[{"burst": [{"src": cnt, "in": 0.5}], "look": {"a": 1}}]),
        "split look a list": dict(base, clips=[{"split": [{"src": cnt, "in": 0.5}, {"src": cnt, "in": 0.6}], "dur": 1, "look": ["club"]}]),
        "anim a dict": dict(base, clips=[clip], titles=[{"text": "A", "start": 0, "end": 0.4, "anim": {"a": 1}}]),
        "deliver of lists": dict(base, clips=[clip], deliver=[["master"]]),
        "fx of lists": dict(base, clips=[dict(clip, fx=[["bw"]])]),
        "ramp a string": dict(base, clips=[dict(clip, ramp="fast")]),
        "freeze a string": dict(base, clips=[dict(clip, freeze="long")]),
        "freeze flash a number": dict(base, clips=[dict(clip, freeze={"dur": 0.3, "flash": 3})]),
        "scene a list": dict(base, clips=[dict(clip, scene=["bar"])]),
        "reverse a string": dict(base, clips=[dict(clip, reverse="yes")]),
    }
    bad = []
    for k, e in cases.items():
        r = _r(_edl(work, "core_edge", e), env, "--check")
        one = r.stderr.strip()
        if r.returncode == 0 or "Traceback" in one or "could not be read" in one or not one.startswith("render.py: ") or len(one.split("\n")) > 2:
            bad.append(f"{k}: exit {r.returncode} {one[:90]}")
    check(not bad, f"core: {len(cases)} out-of-range numbers and wrong types each stop --check with one line that names the key",
          "; ".join(bad) or "speed 0.05-20, freeze and black 60 s, trans_dur 2 s, gain 8; trans, look, anim, deliver, fx, ramp, freeze, scene, reverse")
    ok = dict(base, clips=[dict(clip, speed=0.05, scene="bar"), dict(clip, speed=20, out=2.2, freeze=60), {"black": 60},
                           dict(clip, trans_dur=2, scene=3)], music={"src": tone, "gain": 8})
    r = _r(_edl(work, "core_edge_ok", ok), env, "--check")
    check(r.returncode == 0, "core: the values at the limits themselves are accepted", r.stderr.strip()[:160])
    long_ = dict(base, clips=[clip] + [{"black": 60}] * 10 + [{"black": 2}])
    r = _r(_edl(work, "core_long", long_), env, "--check")
    short = _r(_edl(work, "core_short", dict(base, clips=[clip] + [{"black": 60}] * 9)), env, "--check")
    check(r.returncode == 0 and "warning: length:" in r.stdout and "warning: length:" not in short.stdout,
          "core: a film over 10 minutes is warned about (a 9-minute one is not)", r.stdout[r.stdout.find("warning: length"):][:120])
    huge = dict(base, clips=[clip, {"split": [{"src": cnt, "in": 0.5}, {"src": cnt, "in": 0.6}], "dur": 1e308}])
    r = _r(_edl(work, "core_huge", huge), env, "--check")
    check(r.returncode != 0 and "Traceback" not in r.stderr and r.stderr.startswith("render.py: "),
          "core: a number too large to count frames with is a one-line error, not a traceback", r.stderr.strip()[:140])


def test(ctx):
    for part in (sources, output, sound, check_equals_render, titles, lifecycle, disk, caches, edges):
        try:
            part(ctx)
        except Exception as ex:                                # one item's crash is one FAIL; the other items still run
            import traceback
            tb = traceback.extract_tb(ex.__traceback__)[-1]
            ctx.check(False, f"core: {part.__name__} runs to its end", f"line {tb.lineno}: {type(ex).__name__}: {ex}")
