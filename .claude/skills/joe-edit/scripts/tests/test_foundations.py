"""test_foundations.py — the ground the other packages stand on: the test layout itself, the shared sources,
machine-readable output, and the checks that keep licensed and work files out of the repository.

layout    selftest.py finds tests/test_<name>.py by name; the numbered parts of the single-file self-test are all
          there; a file that cannot be loaded is one FAIL and the rest still run; the work folder sits under TMPDIR
          and is gone afterwards
sources   every source in tests/fixtures.py is what its line says (container, rate, rotation, pixel shape, field
          order, the known shake), with the flash still on its click
json      qc.py --json and render.py --levels --json print one JSON object that says what the text says
keys      a key listed in SOUND_KEYS / MOTION_KEYS / TEXT_KEYS is accepted where it is listed and nowhere else, and
          validate() calls the three helpers
safety    luts_fetch.sh stops on an empty pack, a pack without a LUT style.json names, a broken zip and a
          destination inside a repository; .gitignore and the Pages workflow refuse LUTs, archives and drafts
"""
from common import *
from fixtures import *

ORDER = 0            # first: if the layout or a shared source is wrong, say so before the films are rendered

SKILL = os.path.dirname(HERE)
REPO = os.path.abspath(os.path.join(SKILL, "..", "..", ".."))


def shift_xy(a, b):
    """Sub-pixel move of b against a (phase correlation on the whole frame): (dx, dy) in pixels."""
    A, B = np.fft.rfft2(a - a.mean()), np.fft.rfft2(b - b.mean())
    Rm = A * np.conj(B)                                      # peak at -shift; see the sign below
    c = np.fft.irfft2(Rm / np.maximum(np.abs(Rm), 1e-9), s=a.shape)
    iy, ix = np.unravel_index(np.argmax(c), c.shape)

    def sub(v, n):                                           # parabola through the peak and its neighbours
        l, m, r = v[(n - 1)], v[n], v[(n + 1) % len(v)]
        d = l - 2 * m + r
        return (l - r) / (2 * d) if abs(d) > 1e-12 else 0.0
    dx = ix + sub(c[iy], ix)
    dy = iy + sub(c[:, ix], iy)
    dx = dx - a.shape[1] if dx > a.shape[1] / 2 else dx
    dy = dy - a.shape[0] if dy > a.shape[0] / 2 else dy
    return -dx, -dy


def flash_and_click(path):
    """(time of the first bright frame, time of the click), both from the start of the file as ffmpeg decodes it."""
    p = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "frame=pts_time", "-of", "csv=p=0", path], text=True)
    ts = [float(x.split(",")[0]) for x in p.stdout.split() if x and x[0] in "-0123456789"]
    y = np.frombuffer(run(["ffmpeg", "-v", "error", "-i", path, "-vf", "scale=16:16,format=gray", "-fps_mode", "passthrough",
                           "-f", "rawvideo", "-"]).stdout, np.uint8).reshape(-1, 256).mean(1)
    au = np.frombuffer(run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", "48000", "-f", "f32le", "-"]).stdout, np.float32)
    a0 = float(probe_stream(path, "start_time", "a:0").get("start_time", 0) or 0)
    fl = np.flatnonzero(y > 150)
    if not len(fl) or not len(au) or len(ts) < len(y):
        return None, None
    return ts[fl[0]], a0 + float(np.argmax(np.abs(au) > np.abs(au).max() * 0.5)) / 48000


def test(ctx):
    layout(ctx)
    sources(ctx)
    machine_output(ctx)
    new_keys(ctx)
    safety(ctx)


def layout(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    ST = os.path.join(HERE, "selftest.py")
    r = run([sys.executable, ST, "--list"], text=True, env=env)
    rows = [l.split() for l in r.stdout.split("\n") if l.strip()]
    names = [x[0] for x in rows]
    parts = sorted(int(x[2]) for x in rows if len(x) > 2 and x[1] == "part" and x[2].isdigit())
    check(r.returncode == 0 and parts == [1, 2] + list(range(4, 19)) and names[0] == "foundations" and names[-1] == "docs",
          "layout: selftest.py --list finds a file for every numbered part of the single-file self-test (3 is in 2), the documents last",
          f"parts {parts}, first {names[:1]}, last {names[-1:]}")
    stubs = ("core", "intake", "music", "sound", "motion", "type", "judge")
    miss = [n for n in stubs if n not in names]
    bad = []
    for n in names:
        s_ = open(os.path.join(TESTS, f"test_{n}.py"), encoding="utf-8").read()
        if "\ndef test(ctx):" not in s_ or "from common import *" not in s_ or not s_.startswith('"""test_' + n + ".py"):
            bad.append(n)
    check(not miss and not bad, "layout: every package has a test file, and every test file has a header, the shared imports and test(ctx)",
          f"{len(names)} files" + (f"; no file for {miss}" if miss else "") + (f"; malformed {bad}" if bad else ""))
    # a file half way through an edit, a file that stops, and a good file: two FAILs, the good one still runs, exit 1
    td = os.path.join(work, "layout-tests")
    os.makedirs(td, exist_ok=True)
    for f_ in ("common.py", "fixtures.py"):
        shutil.copy(os.path.join(TESTS, f_), td)
    open(os.path.join(td, "test_a_broken.py"), "w").write("def test(ctx:\n    pass\n")
    open(os.path.join(td, "test_b_stops.py"), "w").write("def test(ctx):\n    ctx.check(True, 'b: before')\n    raise ValueError('stopped')\n")
    open(os.path.join(td, "test_c_good.py"), "w").write("PART = 7\n\n\ndef test(ctx):\n    ctx.check(os.path.isdir(ctx.work), 'c: runs')\nimport os\n")
    tmp = os.path.join(work, "layout-tmp")
    os.makedirs(tmp, exist_ok=True)
    code = ("import sys; sys.argv = ['selftest.py'] + sys.argv[2:]; sys.path.insert(0, %r); import selftest; "
            "selftest.TESTS = sys.argv.pop(1) if False else %r; selftest.BASELINE = 0; sys.exit(selftest.main())" % (HERE, td))
    r = run([sys.executable, "-c", code, "x"], text=True, env=dict(env, TMPDIR=tmp))
    o = r.stdout
    check(r.returncode == 1 and "FAIL  tests/test_a_broken.py loads" in o and "FAIL  tests/test_b_stops.py runs to its end  line 3: ValueError: stopped" in o
          and "PASS  c: runs" in o and o.strip().split("\n")[-1].startswith("selftest: 2 FAILED (5 checks in 2 files)"),
          "layout: a test file that cannot be loaded and one that stops are one FAIL each, and the other files still run",
          o[-400:].replace("\n", " | ") + r.stderr[-200:])
    kept = re.search(r"work folder kept: (\S+)", o)
    check(bool(kept) and os.path.dirname(kept.group(1)) == tmp and os.path.isdir(kept.group(1)),
          "layout: the work folder is made under TMPDIR, and a failed run keeps it and says where", kept.group(0) if kept else o[-200:].replace("\n", " | "))
    os.makedirs(os.path.join(work, "layout-tmp2"), exist_ok=True)
    r = run([sys.executable, "-c", code, "x", "--part", "7"], text=True, env=dict(env, TMPDIR=os.path.join(work, "layout-tmp2")))
    left = os.listdir(os.path.join(work, "layout-tmp2"))
    check(r.returncode == 0 and r.stdout.strip().endswith("selftest (part 7 only): all passed (1 checks in 1 files)") and not left,
          "layout: --part runs the one file, and a passing run leaves nothing in TMPDIR", r.stdout[-200:].replace("\n", " | ") + f" left {left}")
    r = run([sys.executable, "-c", code, "x", "--only", "nothere"], text=True, env=env)
    check(r.returncode != 0 and "no test file for --only nothere" in r.stderr and "c_good (7)" in r.stderr,
          "layout: an unknown --only name is refused with the names there are", r.stderr.strip()[-200:])


def sources(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    fx = ctx.fx
    # the flash-and-click clip in the four wrappers a shoot arrives in
    got = {}
    for nm, path in (("mov", fx.sync_mov()), ("m2ts", fx.sync_m2ts()), ("vfr", fx.sync_vfr()), ("rotated", fx.sync_rotated())):
        tv, ta = flash_and_click(path) if os.path.exists(path) else (None, None)
        got[nm] = (tv, ta, probe_stream(path, "start_time,r_frame_rate,avg_frame_rate,width,height,codec_name:stream_side_data=rotation"))
    ok = all(v[0] is not None and abs(v[0] - v[1]) <= 0.03 for v in got.values())
    check(ok, "sources: the flash is on its click in the .mov, .m2ts, variable-rate and rotated clips (within 30 ms)",
          "; ".join(f"{k} flash {v[0]:.3f} click {v[1]:.3f}" if v[0] is not None else f"{k} unreadable" for k, v in got.items()))
    m2 = got["m2ts"][2]
    fmt = run(["ffprobe", "-v", "error", "-show_entries", "format=format_name", "-of", "csv=p=0", fx.sync_m2ts()], text=True).stdout.strip()
    check(fmt == "mpegts" and float(m2.get("start_time", 0) or 0) > 0.5,
          "sources: the .m2ts clip is a transport stream whose clock does not start at 0", f"{fmt}, starts at {m2.get('start_time')} s")
    vf = got["vfr"][2]
    rn, rd_ = (int(x) for x in (vf.get("r_frame_rate") or "0/1").split("/"))
    an, ad = (int(x) for x in (vf.get("avg_frame_rate") or "0/1").split("/"))
    check(ad and rd_ and abs(an / ad - 100 / 3) < 0.5 and abs(rn / rd_ - an / ad) > 1,
          "sources: the variable-rate clip averages 33.3 fps while its header says another rate",
          f"r_frame_rate {vf.get('r_frame_rate')}, avg_frame_rate {vf.get('avg_frame_rate')}")
    rot = [s_.get("rotation") for s_ in got["rotated"][2].get("side_data_list", []) if "rotation" in s_]
    shown = probe_stream(ctx.fx.sync_rotated(), "width,height")
    raw = run(["ffmpeg", "-v", "error", "-i", fx.sync_rotated(), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"]).stdout
    check(bool(rot) and abs(abs(int(rot[0])) - 90) == 0 and (shown.get("width"), shown.get("height")) == (W, H) and len(raw) == W * H,
          "sources: the rotated clip is stored 960x540 with a 90 degree tag (ffmpeg shows it 540x960)", f"rotation {rot}, stored {shown.get('width')}x{shown.get('height')}")
    an_ = probe_stream(fx.anamorphic(), "width,height,sample_aspect_ratio,display_aspect_ratio")
    fr = np.frombuffer(run(["ffmpeg", "-v", "error", "-i", fx.anamorphic(), "-frames:v", "1", "-vf", "scale=iw*sar:ih,setsar=1,format=gray",
                            "-f", "rawvideo", "-"]).stdout, np.uint8)
    sq = None
    if len(fr) == 1920 * 1080:
        m_ = fr.reshape(1080, 1920) > 150
        sq = (int(m_.any(0).sum()), int(m_.any(1).sum()))
    check((an_.get("width"), an_.get("height"), an_.get("sample_aspect_ratio")) == (1440, 1080, "4:3") and sq is not None and abs(sq[0] - sq[1]) <= 4,
          "sources: the 1440x1080 clip has 4:3 pixels, and its square is square once shown at 1920x1080",
          f"{an_.get('width')}x{an_.get('height')} SAR {an_.get('sample_aspect_ratio')}, square {sq}")
    it = probe_stream(fx.interlaced(), "width,height,field_order,r_frame_rate")
    fd = np.frombuffer(run(["ffmpeg", "-v", "error", "-i", fx.interlaced(), "-vf", "separatefields,scale=480:8:flags=area,format=gray",
                            "-frames:v", "20", "-f", "rawvideo", "-"]).stdout, np.uint8)
    pos = []
    if len(fd) == 20 * 480 * 8:
        rows_ = np.maximum(fd.reshape(20, 8, 480).mean(1).astype(float) - 60, 0)
        pos = [float((r_ * np.arange(480)).sum() / max(r_.sum(), 1e-9) * 4) for r_ in rows_]
    step = np.diff(pos) if len(pos) == 20 else np.array([0.0])
    check((it.get("width"), it.get("height"), it.get("field_order"), it.get("r_frame_rate")) == (1920, 1080, "tt", "25/1")
          and len(pos) == 20 and abs(float(np.median(step)) - 16) <= 1 and float(step.min()) > 8,
          "sources: the 1080i25 clip is top field first and its bar moves on every field (16 px)",
          f"{it}, field steps {np.round(step[:6], 1).tolist()}")
    p = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "frame=pts_time", "-of", "csv=p=0", fx.rate_drop()], text=True)
    ts = np.array([float(x.split(",")[0]) for x in p.stdout.split() if x and x[0] in "-0123456789"])
    d_ = np.diff(ts)
    check(len(ts) == 90 and np.allclose(d_[:59], 1 / 30, atol=0.002) and np.allclose(d_[60:], 1 / 15, atol=0.002),
          "sources: the 30-then-15 fps clip has 60 frames a thirtieth apart, then 30 a fifteenth apart, in one stream",
          f"{len(ts)} frames, gaps {np.round(d_[[0, 58, 60, -1]], 4).tolist() if len(d_) > 61 else d_.tolist()}")
    res, worst = {}, 0.0
    for kind in SHAKE:
        fr_ = read_frames(fx.shake(kind))[:40]
        tr = fx.shake_truth(kind)[:40]
        mv = np.array([shift_xy(fr_[k], fr_[k + 1]) for k in range(len(fr_) - 1)]) if len(fr_) > 1 else np.zeros((1, 2))
        want = np.diff(tr, axis=0) if len(tr) == len(fr_) else np.zeros_like(mv)
        worst = max(worst, float(np.abs(mv - want).max()) if mv.shape == want.shape else 99.0)
        res[kind] = float(np.sqrt((mv ** 2).sum(1).mean()) / W)
    check(worst <= 0.15 and res["locked"] < 0.0001 and res["locked"] < res["mild"] < 0.003 < res["rough"] < res["violent"],
          "sources: the locked, mild, rough and violent shake clips move by the amounts they say (read back by phase correlation)",
          "RMS move per frame, share of width: " + ", ".join(f"{k} {v * 100:.2f}%" for k, v in res.items()) + f"; worst error {worst:.2f} px")


def machine_output(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt = ctx.fx.counter()
    edl = {"out": os.path.join(work, "found.mp4"), "look": "none", "fps": FPS, "size": [W, H],
           "clips": [{"src": cnt, "in": 0.2, "out": 1.0}, {"src": cnt, "in": 0.4, "out": 1.4},
                     {"burst": [{"src": cnt, "in": 0.5}, {"src": cnt, "in": 1.0}], "frames": 4}]}
    path, err = render(edl, "found", work, env)
    if not path:
        check(False, "json: the test film renders", err)
        return
    QC = os.path.join(HERE, "qc.py")
    t_ = run([sys.executable, QC, edl["out"], "--draft"], text=True, env=env)
    j_ = run([sys.executable, QC, edl["out"], "--draft", "--json"], text=True, env=env)
    try:
        d = json.loads(j_.stdout)
        lines = [l for l in t_.stdout.split("\n") if l[:4] in ("PASS", "WARN", "FAIL", "NOTE")]
        same = [f"{c['status']}  {c['name']:11s} {c['text']}" for c in d["checks"]] == lines
        check(same and len(lines) >= 6 and j_.returncode == t_.returncode == (0 if d["ok"] else 1)
              and d["fails"] == sum(l.startswith("FAIL") for l in lines)
              and (d["values"]["width"], d["values"]["height"]) == (W // 2, H // 2) and isinstance(d["values"].get("lufs"), float),
              "json: qc.py --json parses, and holds every line of the text report with the same verdicts and exit code",
              f"{len(d['checks'])} checks, {d['fails']} fail(s), exit {j_.returncode}/{t_.returncode}, values {sorted(d['values'])}")
    except (ValueError, KeyError, TypeError) as ex:
        check(False, "json: qc.py --json parses, and holds every line of the text report with the same verdicts and exit code",
              f"{type(ex).__name__}: {ex}; stdout starts {j_.stdout[:120]!r} {j_.stderr[-200:]}")
    t_ = run([sys.executable, R, path, edl["out"], "--levels"], text=True, env=env)
    j_ = run([sys.executable, R, path, edl["out"], "--levels", "--json"], text=True, env=env)
    try:
        d = json.loads(j_.stdout)
        labels = [l.split()[0] for l in t_.stdout.split("\n") if l.strip().startswith("clips[")]
        nums = [(int(l.split("darkest 1%")[1].split()[0]), int(l.split("brightest 1%")[1].split()[0]))
                for l in t_.stdout.split("\n") if l.strip().startswith("clips[")]
        check(j_.returncode == 0 and [r_["label"] for r_ in d["rows"]] == labels == ["clips[0]", "clips[1]", "clips[2].burst[0]", "clips[2].burst[1]"]
              and [(r_["p1"], r_["p99"]) for r_ in d["rows"]] == nums and isinstance(d["warnings"], list)
              and d["film"] == os.path.abspath(edl["out"]) and d["edl"] == os.path.abspath(path),
              "json: render.py --levels --json parses, with the rows and numbers of the text table",
              f"{len(d['rows'])} rows, {len(d['warnings'])} warning(s)")
    except (ValueError, KeyError, TypeError, IndexError) as ex:
        check(False, "json: render.py --levels --json parses, with the rows and numbers of the text table",
              f"{type(ex).__name__}: {ex}; stdout starts {j_.stdout[:120]!r} {j_.stderr[-200:]}")
    r = run([sys.executable, R, path, "--check", "--json"], text=True, env=env)
    check(r.returncode != 0 and "--json goes with --levels" in r.stderr, "json: render.py --json without --levels is refused in one line", r.stderr[-200:])


KEYS_PROBE = r'''
import json, sys
sys.path.insert(0, sys.argv[1])
import render as rd
edl = json.load(open(sys.argv[2]))
out = {}
def verdict(e):
    rd.WARN.clear()
    r = rd.Render(e, sys.argv[2], cache=False, no_luts=True)
    r.mode = "check"
    try:
        r.validate()
        return "ok", list(rd.WARN)
    except rd.EDLError as ex:
        return "refused: " + str(ex), []
def with_(place_key, table=None):
    e = json.loads(json.dumps(edl))
    place, key = place_key
    {"top": e, "clip": e["clips"][0], "sub": e["clips"][1]["burst"][0], "music": e["music"], "sfx": e["sfx"][0],
     "title": e["titles"][0], "card": e["clips"][2], "burst": e["clips"][1]}[place][key] = 1
    return e
out["before"] = {p: verdict(with_((p, "zz_new")))[0] for p in ("top", "clip", "music", "sfx", "title", "card", "burst")}
rd.SOUND_KEYS.update({"music": {"zz_new"}, "sfx": {"zz_new"}, "top": {"zz_new"}})
rd.MOTION_KEYS.update({"clip": {"zz_new"}, "card": {"zz_new"}, "burst": {"zz_new"}})
rd.TEXT_KEYS.update({"title": {"zz_new"}})
out["after"] = {p: verdict(with_((p, "zz_new")))[0] for p in ("top", "clip", "music", "sfx", "title", "card", "burst")}
out["other"] = verdict(with_(("music", "zz_other")))[0]
out["sub"] = verdict(with_(("sub", "zz_new")))[1]
rd.MOTION_KEYS["sub"] = {"zz_new"}
out["sub_listed"] = verdict(with_(("sub", "zz_new")))[1]
calls = []
for n in ("check_sound_keys", "check_motion_keys", "check_text_keys"):
    setattr(rd.Render, n, (lambda n_: lambda self: calls.append((n_, isinstance(self.edl.get("clips"), list))))(n))
verdict(edl)
out["calls"] = calls
def boom(self):
    raise rd.EDLError("music: \"zz_new\" must be a number")
rd.Render.check_sound_keys = boom
out["raise"] = verdict(edl)[0]
out["places"] = sorted(set(rd.KEY_PLACES))
print(json.dumps(out))
'''


def new_keys(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt, tone = ctx.fx.counter(), ctx.fx.tone()
    edl = {"out": os.path.join(work, "keys.mp4"), "look": "none", "fps": FPS, "size": [W, H],
           "music": {"src": tone}, "sfx": [{"src": tone, "at": 0.2}], "titles": [{"text": "A", "start": 0.1, "end": 0.5}],
           "clips": [{"src": cnt, "in": 0.2, "out": 1.0}, {"burst": [{"src": cnt, "in": 0.5}, {"src": cnt, "in": 1.0}], "frames": 4},
                     {"black": 0.5}]}
    pe, pp = os.path.join(work, "keys.json"), os.path.join(work, "keys_probe.py")
    json.dump(edl, open(pe, "w"))
    open(pp, "w").write(KEYS_PROBE)
    r = run([sys.executable, pp, HERE, pe], text=True, env=env)
    try:
        o = json.loads(r.stdout.strip().split("\n")[-1])
    except (ValueError, IndexError):
        check(False, "keys: the probe of render.py's key tables runs", (r.stderr or r.stdout)[-400:])
        return
    check(all(v.startswith("refused") and "zz_new" in v for v in o["before"].values()) and all(v == "ok" for v in o["after"].values())
          and o["other"].startswith("refused") and "zz_other" in o["other"] and "zz_new" in o["other"],
          "keys: a key listed in SOUND_KEYS, MOTION_KEYS or TEXT_KEYS is accepted in its place (and named among the allowed); others are still refused",
          f"before {sorted(set(v[:7] for v in o['before'].values()))}, after {o['after']}, other {o['other'][:60]}")
    check(any("zz_new ignored" in w_ for w_ in o["sub"]) and not any("zz_new" in w_ for w_ in o["sub_listed"]),
          "keys: a new clip key in a burst entry is said to be ignored unless it is also listed under \"sub\"", str(o["sub"])[:160])
    check(o["calls"] == [["check_sound_keys", True], ["check_motion_keys", True], ["check_text_keys", True]]
          and o["raise"] == 'refused: music: "zz_new" must be a number',
          "keys: validate() calls check_sound_keys, check_motion_keys and check_text_keys once each, and an EDLError from one is the answer",
          f"{o['calls']}, {o['raise']}")
    sys.path.insert(0, HERE)
    import render as rd
    tabs = {"SOUND_KEYS": rd.SOUND_KEYS, "MOTION_KEYS": rd.MOTION_KEYS, "TEXT_KEYS": rd.TEXT_KEYS}
    stray = [f"{n}[{p!r}]" for n, t in tabs.items() for p in t if p not in rd.KEY_PLACES]
    check(not stray, "keys: every place named in the three key tables is one render.py reads (KEY_PLACES)", ", ".join(stray))


def safety(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    LF = os.path.join(HERE, "luts_fetch.sh")
    PACK = "All LUT Packs in one Download"
    ROOT = PACK + "/Cinematic And Allround LUTs"
    style = json.load(open(os.path.join(SKILL, "style.json")))
    luts = sorted({v["lut"] for v in style["looks"].values() if isinstance(v, dict) and v.get("lut")})
    base = os.path.join(work, "lutsafe")
    os.makedirs(os.path.join(base, "empty", ROOT), exist_ok=True)
    r = run(["bash", LF, "no-such-id", os.path.join(base, "empty")], text=True, env=env)
    check(r.returncode == 1 and "no .cube file" in r.stderr and "export JOE_LUTS" not in r.stdout,
          "luts_fetch: an empty pack folder exits 1 and prints no JOE_LUTS line (it said \"0 LUTs ready\" and exited 0)",
          f"exit {r.returncode}: {r.stderr.strip()[:120]}")
    import zipfile
    for name, which in (("full", luts), ("short", luts[:1])):
        z = zipfile.ZipFile(os.path.join(base, name + ".zip"), "w")
        z.writestr(ROOT + "/Allround/stand-in.cube", "LUT_3D_SIZE 2\n")
        for l_ in which:
            z.writestr(PACK + "/" + l_, "LUT_3D_SIZE 2\n")
        z.close()
    open(os.path.join(base, "broken.zip"), "w").write("not a zip")
    res = {n: run(["bash", LF, os.path.join(base, n + ".zip"), os.path.join(base, "d-" + n)], text=True, env=env) for n in ("full", "short", "broken")}
    f_ = res["full"]
    want = f'export JOE_LUTS="{os.path.join(base, "d-full", ROOT)}"'
    check(f_.returncode == 0 and f_.stdout.strip() == want and os.listdir(os.path.join(base, "d-full")) == [PACK]
          and os.path.exists(os.path.join(base, "full.zip")),
          "luts_fetch: a pack zip on disk is unpacked beside its place and moved in whole; the zip given is left alone",
          f"exit {f_.returncode}, left {os.listdir(os.path.join(base, 'd-full')) if os.path.isdir(os.path.join(base, 'd-full')) else None} {f_.stderr.strip()[-160:]}")
    s_ = res["short"]
    check(len(luts) >= 2 and s_.returncode == 1 and all(l_ in s_.stderr for l_ in luts[1:]) and luts[0] not in s_.stderr and "export" not in s_.stdout,
          "luts_fetch: a pack without a LUT that style.json's looks name exits 1 and names the look and the file",
          f"exit {s_.returncode}: {' '.join(s_.stderr.split())[:200]}")
    b_ = res["broken"]
    check(b_.returncode == 1 and "not a zip" in b_.stderr and os.listdir(os.path.join(base, "d-broken")) == [],
          "luts_fetch: a broken zip exits 1 in one line and leaves nothing behind", f"exit {b_.returncode}: {b_.stderr.strip()[:160]}")
    tree = os.path.join(base, "a repo")
    os.makedirs(os.path.join(tree, ".git"), exist_ok=True)
    r = run(["bash", LF, os.path.join(base, "full.zip"), os.path.join(tree, "work", "luts")], text=True, env=env)
    check(r.returncode == 1 and "inside the repository" in r.stderr and not os.path.exists(os.path.join(tree, "work")),
          "luts_fetch: a destination inside a git work tree is refused and nothing is written there", f"exit {r.returncode}: {r.stderr.strip()[:140]}")
    inside = [os.path.join(d_, f_) for d_, _, fs in os.walk(SKILL) for f_ in fs if f_.lower().endswith((".cube", ".zip"))]
    check(not inside, "safety: no .cube or .zip file sits in the skill folder", ", ".join(inside[:4]))
    gi, wf = os.path.join(REPO, ".gitignore"), os.path.join(REPO, ".github", "workflows", "static.yml")
    if not (os.path.exists(gi) and os.path.exists(wf)):
        print("NOTE  safety: .gitignore and the Pages workflow are not beside this copy of the skill: not checked")
        return
    pats = ["*.cube", "*.zip", "*.draft.mp4", "*.part.mp4", "*.words.json", "*-review.html", "selects.json", "photos.json", "work/"]
    have = [l.strip() for l in open(gi, encoding="utf-8").read().split("\n")]
    miss = [p_ for p_ in pats if p_ not in have] + [p_ for p_ in ("selects-", "photos-") if not any(l.startswith(p_) and l.endswith(".jpg") for l in have)]
    g = run(["git", "-C", REPO, "ls-files", "-ci", "--exclude-standard"], text=True)
    hidden = g.stdout.split("\n")[:5] if g.returncode == 0 and g.stdout.strip() else []
    check(not miss and not hidden, ".gitignore: LUTs, archives, drafts, parts, transcripts, review pages, selects and work folders are ignored, and no tracked file is",
          (f"missing {miss} " if miss else "") + (f"tracked but ignored: {hidden}" if hidden else ""))
    w_ = open(wf, encoding="utf-8").read()
    step = "git ls-files '*.cube' '*.zip' '*.draft.mp4'"
    g = run(["git", "-C", REPO, "ls-files", "*.cube", "*.zip", "*.draft.mp4"], text=True)
    none = g.returncode != 0 or not g.stdout.strip()
    if step not in w_:
        # the deploy workflow is a site file: the guard step goes in only with Joe's say-so
        print("NOTE  workflow: the Pages deploy has no step that refuses a committed LUT, archive or draft (Joe's call to add)")
        check(none, "safety: no LUT, archive or draft render is tracked in the repository", g.stdout.strip()[:200])
        return
    check("exit 1" in w_ and w_.index("actions/checkout") < w_.index(step) < w_.index("actions/configure-pages") and none,
          "workflow: the Pages deploy stops, right after checkout, when a LUT, an archive or a draft is committed; none is today",
          g.stdout.strip()[:200])
