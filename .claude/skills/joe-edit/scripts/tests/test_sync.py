"""test_sync.py — flash and click at 1x, 0.5x and 2x; picture and sound the same length (part 2 of the self-test).

a flash frame with a click, played at 1x, 0.5x and 2x with its own sound: the click must sit on
the flash (the time-stretch once made the sound lead by 50-170 ms)

picture and sound of each test film are the same length
"""
from common import *
from fixtures import *

PART = 2


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    syn = ctx.fx.sync()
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
