#!/usr/bin/env python3
"""selftest.py [--keep] — regression tests for render.py on synthetic footage (no LUT pack, no real clips needed).

  1. chain   five clips joined by four dissolves: every clip must show the source frames the edit list names
             (a frame-counter source; a chained transition once slipped each later clip by half a transition)
  2. sync    a flash frame with a click, played at 1x, 0.5x and 2x with its own sound: the click must sit on
             the flash (the time-stretch once made the sound lead by 50-170 ms)
  3. length  picture and sound of each test film are the same length
  4. grade   the look's texture keys act and stay inside the limits: grain still moves a flat area in the master,
             the vignette darkens the corners, halation brightens the surround of a light, nothing passes 250, and
             all three switch off through an edit's "looks" override (rendered without a LUT)
  5. plan    a burst, a black-frame strobe run and the sign-off card get exactly the frames the edit list names
  6. flashes flashes.py finds the one blown-out frame of the sync source
  7. review  review.py builds its page from that edit with and without --sections / --rules (rules_check.py --json)
  8. faces   a dark face in a bright room is lifted around the face only (a dark patch far from it rises less),
             and a face a few levels above a matte black does not come out darker than it went in
  9. cuts    cuts.py finds two hard cuts between dark shots; selects.py --cuts stores them
 10. rules   a slowed 2-6 s clip counts as the slow passage; a "hole:" black before the drop passes
 11. paths   a relative "out" and "sfx_dir" resolve beside the edit list from another working directory;
             misspelt look keys are refused; nat on a ramped clip warns at --check
 12. sound   "guide": true leaves the music out (qc.py --guide passes, plain qc.py fails on loudness);
             captions read an utterances-only transcript and a hand-typed word list
 13. fixes   a guide film with a spoken clip is levelled to -14 on its own and called a picture lock; a draft is
             written as <name>.draft.mp4 (checked on every draft above); a face already bright is not lifted to
             the target; caption phrases break at a pause, a new speaker and "break"; probe.sh --dense tiles
             show the frame at their label; cuts.py --plan matches a film to its edit list; title "y",
             "face": false, "subs_in_picture" and the mixed 50/60 fps advice pass --check
 14. photos  a still is a clip: hold, push, punch, a burst of stills and a portrait photo get the frames the edit
             names; the push moves by the planned sub-pixel step on EVERY frame (measured by phase correlation: a
             repeated frame or a whole-pixel stagger fails), the punch jumps on its frame, the portrait is shown
             whole and unstretched on a blurred fill; speed on a photo and move on video are refused;
             rules_check.py counts the punch; selects.py ranks the photos

Run it after any change to a script: `python3 scripts/selftest.py`. Exit 0 = all passed. Takes under a minute.
--keep leaves the work folder (printed) for inspection."""
import json, os, re, shutil, subprocess, sys, tempfile
try:
    import numpy as np
except ImportError:
    sys.exit("selftest.py: needs numpy (python3 -m pip install numpy)")

HERE = os.path.dirname(os.path.abspath(__file__))
R = os.path.join(HERE, "render.py")
W, H, FPS, BAR = 960, 540, 50, 8


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, **kw)


def make_counter(path, n=120):
    """n frames at 50 fps; frame k is black with a white bar at x = 8k (so the bar's position is the frame number)."""
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest", "-c:v", "libx264",
                          "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", path],
                         stdin=subprocess.PIPE)
    for k in range(n):
        f = np.zeros((H, W), np.uint8)
        f[:, k * BAR:(k + 1) * BAR] = 255
        p.stdin.write(f.tobytes())
    p.stdin.close()
    p.wait()


def make_sync(path, at=2.0, dur=5.0):
    """Grey picture with one white frame at `at`, and a 2 ms click at the same instant."""
    n, k = int(dur * FPS), int(round(at * FPS))
    a = np.zeros(int(dur * 48000), np.float32)
    i = int(at * 48000)
    a[i:i + 96] = 0.8 * np.sin(2 * np.pi * 1000 * np.arange(96) / 48000)
    wav = path + ".f32"
    a.tofile(wav)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-f", "f32le", "-ar", "48000", "-ac", "1", "-i", wav, "-c:v", "libx264", "-preset",
                          "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", "-ac", "2", path],
                         stdin=subprocess.PIPE)
    for j in range(n):
        p.stdin.write(np.full((H, W), 235 if j == k else 60, np.uint8).tobytes())
    p.stdin.close()
    p.wait()
    os.remove(wav)


def make_texture(path, dur=1.0):
    """Mid-grey picture with a black block bottom left and a white block in the centre (a 'light')."""
    f = np.full((H, W), 90, np.uint8)
    f[H - 120:, :160] = 16
    f[H // 2 - 60:H // 2 + 60, W // 2 - 60:W // 2 + 60] = 235
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest", "-c:v", "libx264",
                          "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", path],
                         stdin=subprocess.PIPE)
    for _ in range(int(dur * FPS)):
        p.stdin.write(f.tobytes())
    p.stdin.close()
    p.wait()


def make_frames(path, frames):
    """A clip from a list of grey frames (H x W uint8, limited-range luma), with silent sound."""
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest", "-c:v", "libx264",
                          "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", path],
                         stdin=subprocess.PIPE)
    for f in frames:
        p.stdin.write(f.tobytes())
    p.stdin.close()
    p.wait()


def read_full(film, lo=5, hi=25):
    """Frames lo..hi of a film as full-range luma (0-255), averaged."""
    raw = run(["ffmpeg", "-v", "error", "-i", film, "-vf", "scale=in_range=tv:out_range=pc,format=gray", "-f", "rawvideo", "-"]).stdout
    h = len(raw) // (W * H)
    return np.frombuffer(raw[:h * W * H], np.uint8).reshape(h, H, W).astype(float)[lo:hi].mean(0) if h else None


LOG = {}                 # name -> what render.py printed
KEPT = []                # non-empty: leave the work folder


def render(edl, name, work, env, flags=("--draft",)):
    path = os.path.join(work, name + ".json")
    json.dump(edl, open(path, "w"))
    r = run([sys.executable, R, path, "--no-cache", *flags], text=True, env=env)
    if "--draft" in flags:                               # a draft is written as <name>.draft.mp4, never as "out"
        d = os.path.splitext(edl["out"])[0] + ".draft.mp4"
        if r.returncode or not os.path.exists(d) or os.path.exists(edl["out"]):
            return None, "no <name>.draft.mp4, or a draft under the deliverable's name: " + (r.stderr or r.stdout)[-500:]
        os.replace(d, edl["out"])
    if r.returncode or not os.path.exists(edl["out"]):
        return None, (r.stderr or r.stdout)[-600:]
    LOG[name] = r.stdout
    return path, ""


def lengths(film):
    out = {}
    for s in ("v:0", "a:0"):
        r = run(["ffprobe", "-v", "error", "-select_streams", s, "-show_entries", "stream=duration", "-of", "csv=p=0", film], text=True)
        out[s[0]] = float(r.stdout.strip().split("\n")[0] or 0)
    return out


def need_ffmpeg(tool):
    """Stop with one plain line when ffmpeg or ffprobe is not installed."""
    import shutil
    miss = [x for x in ("ffmpeg", "ffprobe") if not shutil.which(x)]
    if miss:
        sys.exit(f"{tool}: {' and '.join(miss)} not found on PATH. Install ffmpeg (apt-get install ffmpeg, or "
                 "brew install ffmpeg); every script in this skill needs it")

def main():
    keep = "--keep" in sys.argv
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print(__doc__)
        return 0
    need_ffmpeg("selftest.py")
    work = tempfile.mkdtemp(prefix="joe-selftest-")
    if not keep:                                         # also after a crash or Ctrl-C; a failed run says where it is kept
        import atexit
        atexit.register(lambda: None if KEPT else shutil.rmtree(work, ignore_errors=True))
    env = dict(os.environ, JOE_CACHE=os.path.join(work, "cache"), TMPDIR=work)
    fails = []

    def check(ok, what, detail=""):
        print(("PASS  " if ok else "FAIL  ") + what + (("  " + detail) if detail else ""))
        if not ok:
            fails.append(what)

    # ---- 1. chained transitions
    cnt = os.path.join(work, "count50.mov")
    make_counter(cnt)
    clips = [{"src": cnt, "in": 0.2 + 0.4 * j, "out": 0.6 + 0.4 * j, **({"trans": "dissolve"} if j else {})} for j in range(5)]
    edl = {"out": os.path.join(work, "chain.mp4"), "look": "none", "fps": FPS, "size": [W, H], "clips": clips}
    path, err = render(edl, "chain", work, env)
    if not path:
        check(False, "chain: renders", err)
    else:
        raw = run(["ffmpeg", "-v", "error", "-i", edl["out"], "-vf", f"scale={W // 2}:8:flags=area,format=gray", "-f", "rawvideo", "-"]).stdout
        a = np.frombuffer(raw, np.uint8).reshape(-1, 8, W // 2).mean(1).astype(float)
        check(len(a) == 100, "chain: 100 frames out", f"got {len(a)}")
        bad = []
        for j in range(5):
            for f in range(j * 20 + 8, j * 20 + 13):               # frames clear of the dissolves on both sides
                if f >= len(a):
                    bad.append((f, None, None))
                    continue
                r = np.maximum(a[f] - 40, 0)
                got = round(((r * np.arange(W // 2)).sum() / max(r.sum(), 1e-9) * 2 - (BAR - 1) / 2) / BAR)
                want = 10 + f                                      # source frame = in * 50 + frames into the film
                if got != want:
                    bad.append((f, want, got))
        check(not bad, "chain: every clip shows the frames the edit names", "(output frame, expected source frame, got) "
              + str(bad[:6]) if bad else "")
        ln = lengths(edl["out"])
        check(abs(ln["v"] - ln["a"]) <= 0.5 / FPS + 0.022, "chain: picture and sound the same length", f"{ln['v']:.3f} / {ln['a']:.3f} s")

    # ---- 2. flash and click at 1x, 0.5x, 2x
    syn = os.path.join(work, "sync50.mov")
    make_sync(syn)
    spd = [(1, 1.5, 2.5), (0.5, 1.5, 2.5), (2, 1.0, 3.0)]
    edl = {"out": os.path.join(work, "sync.mp4"), "look": "none", "fps": FPS, "size": [W, H],
           "clips": [{"src": syn, "in": a_, "out": b_, "speed": s_, "nat": 1} for s_, a_, b_ in spd]}
    path, err = render(edl, "sync", work, env)
    if not path:
        check(False, "sync: renders", err)
    else:
        plan = json.loads(run([sys.executable, R, path, "--plan"], text=True, env=env).stdout)
        y = np.frombuffer(run(["ffmpeg", "-v", "error", "-i", edl["out"], "-vf", "scale=16:16,format=gray", "-f", "rawvideo", "-"]).stdout,
                          np.uint8).reshape(-1, 256).mean(1)
        au = np.frombuffer(run(["ffmpeg", "-v", "error", "-i", edl["out"], "-vn", "-ac", "1", "-ar", "48000", "-f", "f32le", "-"]).stdout, np.float32)
        for (s_, a_, b_), seg in zip(spd, plan["segments"]):
            f0, n = int(round(seg["start"] * FPS)), seg["frames"]
            fl = np.flatnonzero(y[f0:f0 + n] > 150)
            aa = np.abs(au[int(seg["start"] * 48000):int((seg["start"] + seg["dur"]) * 48000)])
            if not len(fl) or aa.max() < 0.01:
                check(False, f"sync {s_}x: flash and click present", f"flash frames {len(fl)}, click peak {aa.max() if len(aa) else 0:.3f}")
                continue
            want = (2.0 - a_) / s_
            tv, ta = fl[0] / FPS, float(np.argmax(aa > aa.max() * 0.5)) / 48000
            check(abs(tv - want) <= 0.5 / FPS + 1e-6, f"sync {s_}x: flash on its frame", f"{(tv - want) * 1000:+.0f} ms")
            lim = 0.015 if s_ == 1 else 0.030
            check(abs(ta - want) <= lim, f"sync {s_}x: click on the flash (limit {lim * 1000:.0f} ms)", f"{(ta - want) * 1000:+.1f} ms")
        ln = lengths(edl["out"])
        check(abs(ln["v"] - ln["a"]) <= 0.5 / FPS + 0.022, "sync: picture and sound the same length", f"{ln['v']:.3f} / {ln['a']:.3f} s")

    # ---- 4. grade texture. A full render, because the draft encode smooths the grain away; --no-luts so that no
    #         LUT pack is needed
    tex = os.path.join(work, "tex50.mov")
    make_texture(tex)
    off = {"club": {"grain": 0, "vignette": 0, "halation": {"opacity": 0}}}
    got = {}
    for name, looks in (("tex_on", {}), ("tex_off", off)):
        edl = {"out": os.path.join(work, name + ".mp4"), "look": "club", "looks": looks, "fps": FPS, "size": [W, H],
               "clips": [{"src": tex, "in": 0, "out": 0.6}]}
        path, err = render(edl, name, work, env, flags=("--no-luts",))
        if not path:
            check(False, f"grade: {name} renders", err)
            continue
        raw = run(["ffmpeg", "-v", "error", "-i", edl["out"], "-vf", "scale=in_range=tv:out_range=pc,format=gray", "-f", "rawvideo", "-"]).stdout
        got[name] = np.frombuffer(raw, np.uint8).reshape(-1, H, W).astype(float)[5:25]
    if len(got) == 2:
        on, of = got["tex_on"], got["tex_off"]
        hh, ww = on.shape[1:]
        flat = (slice(None), slice(hh // 2 - 40, hh // 2 + 40), slice(ww // 8, ww // 8 + 80))      # background, far from the light
        g_on, g_of = float(on[flat].std(0).mean()), float(of[flat].std(0).mean())
        check(g_on > g_of + 0.15, "grade: grain survives the master encode on a flat area, and switches off", f"frame-to-frame {g_on:.2f} against {g_of:.2f} levels")
        corner = (slice(None), slice(8, 48), slice(8, 88))
        v_on, v_of = float(on[corner].mean() / on[flat].mean()), float(of[corner].mean() / of[flat].mean())
        check(v_on < v_of - 0.02, "grade: the vignette darkens the corners, and switches off", f"corner/middle {v_on:.3f} against {v_of:.3f}")
        near = (slice(None), slice(hh // 2 - 20, hh // 2 + 20), slice(ww // 2 + 63, ww // 2 + 73))  # just outside the light
        h_on, h_of = float(on[near].mean()), float(of[near].mean())
        check(h_on > h_of + 2, "grade: halation glows around a light, and switches off", f"{h_on:.1f} against {h_of:.1f}")
        check(on.max() <= 250 and of.max() <= 250, "grade: nothing above 250", f"max {on.max():.0f} / {of.max():.0f}")

    # ---- 5. burst, strobe run and sign-off in the plan
    edl = {"out": os.path.join(work, "dev.mp4"), "look": "none", "fps": FPS, "size": [W, H], "clips": [
        {"src": cnt, "in": 0.0, "out": 0.4},
        {"burst": [{"src": cnt, "in": 0.5}, {"src": cnt, "in": 1.0}, {"src": cnt, "in": 1.5}], "frames": 4, "why": "burst: test"},
        {"src": cnt, "in": 0.6, "out": 0.76, "why": "strobe: picture"}, {"black": 0.06, "why": "strobe: black"},
        {"src": cnt, "in": 0.8, "out": 0.96, "why": "strobe: picture"}, {"black": 0.06, "why": "strobe: black"},
        {"src": cnt, "in": 1.0, "out": 2.0, "why": "after"},
        {"black": 1.0, "signoff": "JOE SAW THIS", "why": "endcard: sign-off"}]}
    dev = os.path.join(work, "dev.json")
    json.dump(edl, open(dev, "w"))
    r = run([sys.executable, R, dev, "--plan"], text=True, env=env)
    try:
        segs = json.loads(r.stdout)["segments"]
        fr_ = [s_["frames"] for s_ in segs]
        check(fr_ == [20, 4, 4, 4, 8, 3, 8, 3, 50, 50], "plan: burst, strobe and sign-off frames", str(fr_))
    except (ValueError, KeyError):
        check(False, "plan: burst, strobe and sign-off frames", (r.stderr or r.stdout)[-300:])
        segs = None

    # ---- 6. flashes.py
    fj = os.path.join(work, "flashes.json")
    r = run([sys.executable, os.path.join(HERE, "flashes.py"), syn, "--json", fj], text=True)
    try:
        fl = json.load(open(fj))
        check(r.returncode == 0 and len(fl) == 1 and abs(fl[0]["in"] - 2.0) < 0.011 and fl[0]["edl"]["look"] == "none",
              "flashes: the blown-out frame is found", f"{len(fl)} run(s)" + (f", first at {fl[0]['in']} s" if fl else ""))
    except (OSError, ValueError):
        check(False, "flashes: the blown-out frame is found", (r.stderr or r.stdout)[-300:])

    # ---- 7. review page with and without sections and rules
    path, err = render(edl, "dev", work, env)
    if not path:
        check(False, "review: test film renders", err)
    else:
        sec = os.path.join(work, "sec.json")
        json.dump({"sections": [{"start": 0, "end": 0.4, "label": "build", "energy": 0.4, "shot_s": [1, 2]},
                                {"start": 0.4, "end": 3.0, "label": "groove", "energy": 0.9, "shot_s": [0.5, 1.5]}],
                   "drops": [0.4]}, open(sec, "w"))
        rj = os.path.join(work, "rules.json")
        r = run([sys.executable, os.path.join(HERE, "rules_check.py"), dev, "--sections", sec, "--json"], text=True)
        open(rj, "w").write(r.stdout)
        check(r.returncode in (0, 1) and r.stdout.startswith("{"), "review: rules_check.py --json runs", (r.stderr or "")[-200:])
        full, plain = os.path.join(work, "full.html"), os.path.join(work, "plain.html")
        a = run([sys.executable, os.path.join(HERE, "review.py"), dev, edl["out"], full, "--sections", sec, "--rules", rj], text=True)
        b = run([sys.executable, os.path.join(HERE, "review.py"), dev, edl["out"], plain], text=True)
        hf = open(full, encoding="utf-8").read() if os.path.exists(full) else ""
        hp = open(plain, encoding="utf-8").read() if os.path.exists(plain) else ""
        check(a.returncode == 0 and 'id="tbr"' in hf and 'class="clip sg"' in hf and 'class="dp"' in hf and hf.count('data-k="c"') == 10,
              "review: page with --sections and --rules (10 cuts, song track, drop marker, rules tab)", (a.stderr or "")[-300:])
        check(b.returncode == 0 and 'id="tbr"' not in hp and 'class="clip sg"' not in hp and hp.count('data-k="c"') == 10,
              "review: page without them", (b.stderr or "")[-300:])

    # ---- 8. face exposure. No grain, vignette or halation, so the patches can be compared; --no-luts
    plain = {"club": {"grain": 0, "vignette": 0, "halation": {"opacity": 0}, "denoise": "", "deband": False}}
    full = lambda v: (v - 16) * 255 / 219                       # limited-range luma -> 0-255
    room = np.full((H, W), 170, np.uint8)                       # a lit room
    room[150:330, 200:320] = 60                                 # a dark face ...
    room[150:330, 760:880] = 60                                 # ... and a jacket just as dark, far from it
    room[H - 60:, :120] = 16
    face_box = [200 / W, 150 / H, 320 / W, 330 / H]
    src8 = os.path.join(work, "room50.mov")
    make_frames(src8, [room] * 40)
    edl8 = {"out": os.path.join(work, "room.mp4"), "look": "club", "looks": plain, "fps": FPS, "size": [W, H],
            "clips": [{"src": src8, "in": 0, "out": 0.6, "face": face_box}]}
    path, err = render(edl8, "room", work, env, flags=("--no-luts",))
    y = read_full(edl8["out"]) if path else None
    if y is None:
        check(False, "faces: lit-room clip renders", err)
    else:
        fa, ja, wall = y[200:280, 230:290].mean(), y[200:280, 790:850].mean(), y[40:100, 500:600].mean()
        check(fa > full(60) + 8, "faces: a dark face in a lit room is lifted", f"{full(60):.0f} -> {fa:.0f}")
        check(fa - ja > 6 and wall < full(170) + 12, "faces: the lift stays around the face (jacket and wall rise less)",
              f"face {fa:.0f}, jacket {ja:.0f} (both {full(60):.0f} in the source), wall {full(170):.0f} -> {wall:.0f}")
    dark = np.full((H, W), 40, np.uint8)                        # a matte export: black at 28 of 255 ...
    dark[150:330, 200:320] = 46                                 # ... and a face only 7 levels above it
    dark[40:140, 600:800] = 200
    src8b = os.path.join(work, "matte50.mov")
    make_frames(src8b, [dark] * 40)
    edl8b = {"out": os.path.join(work, "matte.mp4"), "look": "club", "looks": plain, "fps": FPS, "size": [W, H],
             "clips": [{"src": src8b, "in": 0, "out": 0.6, "face": face_box}]}
    path, err = render(edl8b, "matte", work, env, flags=("--no-luts",))
    y = read_full(edl8b["out"]) if path else None
    if y is None:
        check(False, "faces: matte clip renders", err)
    else:
        fa = y[200:280, 230:290].mean()
        check(fa >= full(46) - 2, "faces: a face close to black is not handed back darker", f"{full(46):.0f} -> {fa:.0f}")

    # ---- 9. cuts.py on dark shots (ffmpeg's scene detector at 0.3 finds neither cut)
    shots = []
    for k, (x0, lv) in enumerate(((100, 52), (420, 48), (700, 56))):
        for j in range(30):
            f = np.full((H, W), 34, np.uint8)
            f[120:420, x0:x0 + 220] = lv
            f[440:460, 8 * j:8 * j + 40] = 60                   # something always moves a little
            shots.append(f)
    src9 = os.path.join(work, "darkcut50.mov")
    make_frames(src9, shots)
    cj = os.path.join(work, "cuts.json")
    r = run([sys.executable, os.path.join(HERE, "cuts.py"), src9, "--json", cj], text=True)
    try:
        ct = json.load(open(cj))["cuts"]
        check(r.returncode == 0 and len(ct) == 2 and abs(ct[0] - 0.6) < 0.011 and abs(ct[1] - 1.2) < 0.011,
              "cuts: two hard cuts between dark shots are found", str(ct))
    except (OSError, ValueError, KeyError):
        check(False, "cuts: two hard cuts between dark shots are found", (r.stderr or r.stdout)[-300:])
    sd = os.path.join(work, "sel")
    r = run([sys.executable, os.path.join(HERE, "selects.py"), src9, "--cuts", "--no-faces", "--out", sd], text=True)
    try:
        sj = json.load(open(os.path.join(sd, "selects.json")))
        cs = sj["clips"][0].get("cuts", [])
        cross = [m for m in sj["moments"] if any(m["in"] + 0.021 < t < m["out"] - 0.021 for t in cs)]
        check(len(cs) == 2 and not cross and "cuts in" in r.stdout, "cuts: selects.py --cuts stores and prints them; no moment crosses one",
              f"cuts {cs}, {len(cross)} moment(s) crossing")
    except (OSError, ValueError, KeyError, IndexError):
        check(False, "cuts: selects.py --cuts stores and prints them; no moment crosses one", (r.stderr or r.stdout)[-300:])

    # ---- 10. rules_check: a slowed clip as the slow passage, and a pre-drop hole
    sub = os.path.join(work, "edl dir")
    os.makedirs(os.path.join(sub, "kit"), exist_ok=True)
    edl10 = {"out": "rules out.mp4", "look": "none", "fps": FPS, "size": [W, H], "sfx_dir": "kit", "clips": [
        {"src": cnt, "in": 0.0, "out": 1.2, "why": "setup"}, {"src": cnt, "in": 0.2, "out": 1.4, "why": "setup"},
        {"src": cnt, "in": 0.1, "out": 0.9, "why": "setup"}, {"black": 0.2, "why": "hole: silence before the drop"},
        {"src": cnt, "in": 0.0, "out": 1.0, "why": "drop image"}, {"src": cnt, "in": 0.5, "out": 1.4},
        {"src": cnt, "in": 0.3, "out": 1.1}, {"src": cnt, "in": 0.2, "out": 1.4, "speed": 0.5, "why": "slow: the quiet beat"},
        {"black": 1.0, "signoff": "JOE SAW THIS", "why": "endcard: sign-off"}]}
    p10 = os.path.join(sub, "edl ten.json")
    json.dump(edl10, open(p10, "w"))
    sec10 = os.path.join(work, "sec10.json")
    json.dump({"sections": [{"start": 0, "end": 3.4, "label": "build", "energy": 0.4, "shot_s": [1, 2]},
                            {"start": 3.4, "end": 20, "label": "groove", "energy": 0.9, "shot_s": [0.5, 1.5]}],
               "drops": [3.4]}, open(sec10, "w"))
    r = run([sys.executable, os.path.join(HERE, "rules_check.py"), p10, "--sections", sec10, "--json"], text=True, cwd=work)
    try:
        ck = {c_["id"]: c_ for c_ in json.loads(r.stdout)["checks"]}
        sp, sb = ck["1.slow-passage"], ck["3.strobe"]
        check(sp["status"] == "PASS" and "slowed clip" in sp["detail"], "rules: a slowed 2-6 s clip is the slow passage",
              sp["status"] + ": " + sp["detail"][:120])
        check(sb["status"] == "PASS" and sb["numbers"].get("holes") == 1, "rules: a \"hole:\" black ending on the drop passes",
              sb["status"] + ": " + sb["detail"][:120] + " " + "; ".join(o.get("note", "") for o in sb["offenders"])[:200])
    except (ValueError, KeyError):
        check(False, "rules: slow passage and hole", (r.stderr or r.stdout)[-300:])

    # ---- 11. paths and key checks, run from a different working directory
    open(os.path.join(sub, "kit", "impact.wav"), "wb").write(
        run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=f=80:d=0.3", "-ar", "48000", "-ac", "2", "-f", "wav", "-"]).stdout)
    r = run([sys.executable, R, p10, "--plan"], text=True, env=env, cwd=work)
    try:
        pl = json.loads(r.stdout)
        check(os.path.normpath(pl["out"]) == os.path.join(sub, "rules out.mp4") and not any("impact" in w_ for w_ in pl["warnings"]),
              "paths: relative \"out\" and \"sfx_dir\" are found beside the edit list", pl["out"] + " " + str(pl["warnings"])[:200])
    except (ValueError, KeyError):
        check(False, "paths: relative \"out\" and \"sfx_dir\" are found beside the edit list", (r.stderr or r.stdout)[-300:])
    for nm, looks, want in (("typo key", {"club": {"strenght": 0.2}}, "strenght"), ("typo look", {"clubb": {"strength": 0.2}}, "clubb"),
                            ("typo halation", {"club": {"halation": {"opacty": 0}}}, "opacty")):
        pb = os.path.join(work, "bad.json")
        json.dump({"out": "bad.mp4", "looks": looks, "clips": [{"src": cnt, "in": 0, "out": 1}]}, open(pb, "w"))
        r = run([sys.executable, R, pb, "--check"], text=True, env=env)
        check(r.returncode != 0 and want in (r.stderr + r.stdout), f"keys: a look override with a {nm} is refused", (r.stderr or r.stdout)[-160:])
    pb = os.path.join(work, "natramp.json")
    json.dump({"out": "n.mp4", "look": "none", "clips": [{"src": cnt, "in": 0, "out": 2, "nat": 1, "ramp": [[0, 2], [0.5, 1]]},
                                                         {"burst": [{"src": cnt, "in": 0.2, "nat": 1, "out": 2}], "frames": 3}]}, open(pb, "w"))
    r = run([sys.executable, R, pb, "--check"], text=True, env=env)
    check(r.returncode == 0 and "natural sound is left out" in r.stdout and "nat, out ignored" in r.stdout,
          "keys: --check warns about nat on a ramp and unused keys in a burst entry", (r.stderr or r.stdout)[-300:])

    # ---- 12. guide track left out; caption word files
    tone = os.path.join(work, "tone.wav")
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=220:d=4", "-ar", "48000", "-ac", "2", tone])
    edl12 = {"out": os.path.join(work, "guide.mp4"), "look": "none", "fps": FPS, "size": [W, H],
             "music": {"src": tone, "guide": True}, "clips": [{"src": cnt, "in": 0, "out": 2}]}
    path, err = render(edl12, "guide", work, env)
    if not path:
        check(False, "sound: guide film renders", err)
    else:
        qc = os.path.join(HERE, "qc.py")
        a = run([sys.executable, qc, edl12["out"], "--draft", "--guide"], text=True)
        b = run([sys.executable, qc, edl12["out"], "--draft"], text=True)
        check(a.returncode == 0 and "guide track left out" in a.stdout and b.returncode == 1 and "FAIL  loudness" in b.stdout,
              "sound: \"guide\": true leaves the music out; qc.py --guide passes, plain qc.py fails", (a.stdout + b.stdout)[-300:])
    sys.path.insert(0, HERE)
    import captions as cp
    try:
        u = cp.load_words({"utterances": [{"words": [{"text": "hi", "start": 1200, "end": 1500}, {"text": "you", "start": 1600, "end": 1900}]}],
                           "audio_duration": 4})
        h_ = cp.load_words([{"text": "hi", "start": 1.2, "end": 1.5}])
        ok = len(u) == 2 and abs(u[0]["start"] - 1.2) < 1e-6 and abs(h_[0]["start"] - 1.2) < 1e-6
        try:
            cp.load_words({"text": "x"})
            ok = False
        except ValueError:
            pass
        check(ok, "captions: utterances-only and hand-typed word files are read; a file without words is refused")
    except (ValueError, KeyError, TypeError) as ex:
        check(False, "captions: utterances-only and hand-typed word files are read", str(ex))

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

    # ---- 14. photos
    rng = np.random.default_rng(7)
    tex = np.kron(rng.integers(40, 215, (135, 240)).astype(np.uint8), np.ones((8, 8), np.uint8))      # 1920x1080 texture
    land, port = os.path.join(work, "land.png"), os.path.join(work, "port.png")
    pt = np.full((1200, 800), 70, np.uint8)
    pt[500:700, 300:500] = 235                                                                     # a square, to see stretching
    for path_, im in ((land, tex), (port, pt)):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{im.shape[1]}x{im.shape[0]}",
                        "-i", "-", "-frames:v", "1", path_], input=im.tobytes())
    PF = 25
    edl14 = {"out": os.path.join(work, "photos.mp4"), "look": "none", "fps": PF, "size": [W, H], "clips": [
        {"src": land, "in": 0, "out": 0.4, "keep": False},
        {"src": land, "in": 0, "out": 1.0, "keep": False, "move": {"type": "push", "amount": 0.1, "ease": "linear"}},
        {"src": land, "in": 0, "out": 0.8, "keep": False, "move": {"type": "punch", "at": 0.4}},
        {"burst": [{"src": land, "in": 0, "keep": False}, {"src": port, "in": 0, "keep": False}], "frames": 2},
        {"src": port, "in": 0, "out": 0.4, "keep": False}]}
    path, err = render(edl14, "photos", work, env, flags=())
    if not path:
        check(False, "photos: a film of stills renders", err)
    else:
        pl = json.loads(run([sys.executable, R, path, "--plan"], text=True, env=env).stdout)
        sg = pl["segments"]
        check([x["frames"] for x in sg] == [10, 25, 20, 2, 2, 10] and all(x.get("still") for x in sg)
              and sg[2].get("jumps") == [1.8] and sg[5]["fit"] == "blur" and pl["fps"] == "25",
              "photos: stills get the frames the edit names; the plan names the move, the punch time and the blurred fill",
              str([(x["frames"], x.get("move")) for x in sg]))
        raw = run(["ffmpeg", "-v", "error", "-i", edl14["out"], "-vf", "scale=in_range=tv:out_range=pc,format=gray", "-f", "rawvideo", "-"]).stdout
        fr = np.frombuffer(raw[:len(raw) // (W * H) * W * H], np.uint8).reshape(-1, H, W).astype(np.float32)

        def shift_x(a, b):                                   # sub-pixel horizontal shift of b against a (phase correlation)
            win = np.outer(np.hanning(a.shape[0]), np.hanning(a.shape[1]))
            A, B = np.fft.rfft2((a - a.mean()) * win), np.fft.rfft2((b - b.mean()) * win)
            R_ = np.conj(A) * B
            R_ /= np.abs(R_) + 1e-6
            fy, fx = np.fft.fftfreq(a.shape[0])[:, None], np.fft.rfftfreq(a.shape[1])[None, :]
            c = np.fft.irfft2(R_ * np.exp(-(fx ** 2 + fy ** 2) / (2 * 0.12 ** 2)), s=a.shape)
            py, px = np.unravel_index(np.argmax(c), c.shape)
            l0, l1, l2 = (np.log(max(c[py, (px + d) % c.shape[1]], 1e-9)) for d in (-1, 0, 1))
            dx = px + 0.5 * (l0 - l2) / (l0 - 2 * l1 + l2 + 1e-12)
            return dx - c.shape[1] if dx > c.shape[1] / 2 else dx
        hold, push, punch = fr[0:10], fr[10:35], fr[35:55]
        check(float(np.abs(np.diff(hold, axis=0)).mean()) < 0.6, "photos: a hold does not move",
              f"mean frame change {float(np.abs(np.diff(hold, axis=0)).mean()):.2f} of 255")
        # a 10% push in 24 steps: every step enlarges by 1.1^(1/24); patches 300 px either side of centre part by
        # 600 * that each frame (about 2.39 px), the same on every step
        want = 600 * (1.1 ** (1 / 24) - 1)
        steps = [shift_x(push[k][142:398, 652:908], push[k + 1][142:398, 652:908])
                 - shift_x(push[k][142:398, 52:308], push[k + 1][142:398, 52:308]) for k in range(24)]
        worst = max(abs(x - want) for x in steps)
        check(worst < 0.1, "photos: the push moves by its planned sub-pixel step on every frame (no stagger, no repeated frame)",
              f"planned {want:.2f} px a frame between two patches, measured {min(steps):.2f}..{max(steps):.2f}, worst miss {worst:.3f} px")
        dj = np.abs(np.diff(punch, axis=0)).mean(axis=(1, 2))
        check(int(np.argmax(dj)) == 9 and dj[9] > 10 and np.delete(dj, 9).max() < 0.6,
              "photos: a punch jumps once, on its frame", f"largest change into frame {int(np.argmax(dj)) + 1} ({dj.max():.0f}), elsewhere {np.delete(dj, 9).max():.2f}")
        pf = fr[-5]
        ys, xs = np.nonzero(pf > 200)
        ww, hh = (xs.max() - xs.min() + 1, ys.max() - ys.min() + 1) if len(xs) else (0, 1)
        side = pf[:, :150]
        check(len(xs) > 0 and abs(ww / hh - 1) < 0.04 and abs(hh - 200 * H / 1200) < 3 and 20 < side.mean() < 70
              and abs(float(pf[:, W // 2 - 150:W // 2 + 150].mean()) - 70) < 40,
              "photos: a portrait photo is shown whole and unstretched on a dimmed, blurred fill",
              f"square {ww}x{hh} px (want {200 * H / 1200:.0f}), side fill {side.mean():.0f}")
        rc = run([sys.executable, os.path.join(HERE, "rules_check.py"), path, "--json"], text=True, env=env)
        try:
            pp = {c_["id"]: c_ for c_ in json.loads(rc.stdout)["checks"]}["3.photo-punch"]["numbers"]["punches"]
        except (ValueError, KeyError):
            pp = None
        bad1 = json.loads(json.dumps(edl14)); bad1["clips"][0]["speed"] = 0.5
        bad2 = {"out": "x.mp4", "look": "none", "clips": [{"src": cnt, "in": 0, "out": 1, "move": "push"}]}
        outs = []
        for nm, b_ in (("bad14a", bad1), ("bad14b", bad2)):
            json.dump(b_, open(os.path.join(work, nm + ".json"), "w"))
            r = run([sys.executable, R, os.path.join(work, nm + ".json"), "--check"], text=True, env=env)
            outs.append((r.returncode, (r.stderr + r.stdout)[-160:]))
        check(pp == 1 and outs[0][0] != 0 and "is a photo" in outs[0][1] and outs[1][0] != 0 and "for photos" in outs[1][1],
              "photos: rules_check.py counts the punch; speed on a photo and move on a video clip are refused", f"punches {pp} {outs}")
        sd = os.path.join(work, "psel")
        r = run([sys.executable, os.path.join(HERE, "selects.py"), land, port, "--no-faces", "--out", sd], text=True, env=env)
        try:
            ph = json.load(open(os.path.join(sd, "photos.json")))["photos"]
        except (OSError, ValueError, KeyError):
            ph = []
        check(r.returncode == 0 and len(ph) == 2 and ph[0]["src"] == land and "portrait" in ph[1]["flags"]
              and os.path.exists(os.path.join(sd, "photos-01.jpg")),
              "photos: selects.py ranks stills (the textured one first) and writes photos.json and a sheet", (r.stderr or r.stdout)[-200:])
        got = []
        for nm, bleed in (("split_black", False), ("split_bleed", True)):
            e_ = {"out": os.path.join(work, nm + ".mp4"), "look": "none", "fps": PF, "size": [W, H], "clips": [
                {"split": [{"src": land, "in": 0, "keep": False}] * 3, "dur": 0.4, **({"bleed": True} if bleed else {})}]}
            p_, err = render(e_, nm, work, env, flags=())
            f_ = read_full(e_["out"], 2, 8) if p_ else None
            got.append(None if f_ is None else (float(f_[:6].mean()), float(f_[:, :2].mean()), float(f_[:, -2:].mean()),
                                                int((f_[H // 2 - 20:H // 2 + 20].mean(0) < 12).sum())))
        check(None not in got and got[0][0] < 6 and got[0][1] < 6 and got[1][0] > 60 and got[1][1] > 60 and got[1][2] > 60 and 2 <= got[1][3] <= 16,
              "split: panels sit on black by default; \"bleed\": true fills the frame edge to edge with hairline gutters",
              f"(top rows, left 2 columns, right 2 columns, black columns at mid-height) on black {got[0]}, bleed {got[1]}")

        # a pan or a from/to path makes a canvas of another shape than the frame: the vignette must not black the corners
        for nm, mv in (("pan", {"type": "pan", "dir": "right", "amount": 0.08}), ("path", {"from": [0.1, 0.0, 0.9, 0.8], "to": [0.2, 0.1, 1.0, 0.9]})):
            e_ = {"out": os.path.join(work, "corner_" + nm + ".mp4"), "look": "room", "fps": PF, "size": [W, H], "clips": [
                {"src": land, "in": 0, "out": 0.4, "keep": False, "face": False, "move": mv}]}
            p_, err = render(e_, "corner_" + nm, work, env, flags=("--no-luts",))
            f_ = read_full(e_["out"], 2, 8) if p_ else None
            cs_ = None if f_ is None else [float(q.mean()) for q in (f_[:6, :6], f_[:6, -6:], f_[-6:, :6], f_[-6:, -6:])]
            mid = None if f_ is None else float(f_[H // 3:2 * H // 3, W // 3:2 * W // 3].mean())
            check(cs_ is not None and min(cs_) > 0.25 * mid, f"photos: a {nm} under a look with a vignette keeps picture in all four corners",
                  err or f"corners {[round(v) for v in cs_]}, middle {mid:.0f}")

    if keep or fails:
        KEPT.append(1)
        print("work folder kept: " + work)
    else:
        shutil.rmtree(work, ignore_errors=True)
    print("selftest: " + ("all passed" if not fails else f"{len(fails)} FAILED"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
