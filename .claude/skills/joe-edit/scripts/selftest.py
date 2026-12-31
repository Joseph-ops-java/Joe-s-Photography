#!/usr/bin/env python3
"""selftest.py [--keep] — regression tests for render.py on synthetic footage (no LUT pack, no real clips needed).

  1. chain   five clips joined by four dissolves: every clip must show the source frames the edit list names
             (a frame-counter source; a chained transition once slipped each later clip by half a transition)
  2. sync    a flash frame with a click, played at 1x, 0.5x and 2x with its own sound: the click must sit on
             the flash (the time-stretch once made the sound lead by 50-170 ms)
  3. length  picture and sound of each test film are the same length

Run it after any change to render.py: `python3 scripts/selftest.py`. Exit 0 = all passed. Takes about a minute.
--keep leaves the work folder (printed) for inspection."""
import json, os, shutil, subprocess, sys, tempfile
import numpy as np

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


def render(edl, name, work, env):
    path = os.path.join(work, name + ".json")
    json.dump(edl, open(path, "w"))
    r = run([sys.executable, R, path, "--draft", "--no-cache"], text=True, env=env)
    if r.returncode or not os.path.exists(edl["out"]):
        return None, (r.stderr or r.stdout)[-600:]
    return path, ""


def lengths(film):
    out = {}
    for s in ("v:0", "a:0"):
        r = run(["ffprobe", "-v", "error", "-select_streams", s, "-show_entries", "stream=duration", "-of", "csv=p=0", film], text=True)
        out[s[0]] = float(r.stdout.strip().split("\n")[0] or 0)
    return out


def main():
    keep = "--keep" in sys.argv
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print(__doc__)
        return 0
    work = tempfile.mkdtemp(prefix="joe-selftest-")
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

    if keep or fails:
        print("work folder kept: " + work)
    else:
        shutil.rmtree(work, ignore_errors=True)
    print("selftest: " + ("all passed" if not fails else f"{len(fails)} FAILED"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
