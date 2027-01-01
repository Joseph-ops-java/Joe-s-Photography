"""test_motion.py — motion and look (clip chains, fx, ramps, cadence, transitions, grain, focus).

Empty so far: selftest.py finds this file by its name and runs test(ctx). Run it alone with
`python3 scripts/selftest.py --only motion`.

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


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
