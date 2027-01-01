"""test_cuts.py — cuts.py on dark shots (part 9 of the self-test).

cuts.py finds two hard cuts between dark shots; selects.py --cuts stores them
"""
from common import *
from fixtures import *

PART = 9


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    # ---- 9. cuts.py on dark shots (ffmpeg's scene detector at 0.3 finds neither cut)
    src9 = ctx.fx.darkcut()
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
