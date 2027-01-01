"""test_chain.py — chained transitions (part 1 of the self-test).

five clips joined by four dissolves: every clip must show the source frames the edit list names
(a frame-counter source; a chained transition once slipped each later clip by half a transition)
"""
from common import *
from fixtures import *

PART = 1


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt = ctx.fx.counter()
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
