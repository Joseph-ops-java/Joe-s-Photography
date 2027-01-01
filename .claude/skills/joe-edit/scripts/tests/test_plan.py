"""test_plan.py — burst, strobe run and sign-off in the plan (part 5 of the self-test).

a burst, a black-frame strobe run and the sign-off card get exactly the frames the edit list names
"""
from common import *
from fixtures import *

PART = 5


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    # ---- 5. burst, strobe run and sign-off in the plan
    edl, dev = ctx.fx.dev_edl()
    r = run([sys.executable, R, dev, "--plan"], text=True, env=env)
    try:
        segs = json.loads(r.stdout)["segments"]
        fr_ = [s_["frames"] for s_ in segs]
        check(fr_ == [20, 4, 4, 4, 8, 3, 8, 3, 50, 50], "plan: burst, strobe and sign-off frames", str(fr_))
    except (ValueError, KeyError):
        check(False, "plan: burst, strobe and sign-off frames", (r.stderr or r.stdout)[-300:])
        segs = None
