"""test_flashes.py — flashes.py (part 6 of the self-test).

flashes.py finds the one blown-out frame of the sync source
"""
from common import *
from fixtures import *

PART = 6


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    syn = ctx.fx.sync()
    # ---- 6. flashes.py
    fj = os.path.join(work, "flashes.json")
    r = run([sys.executable, os.path.join(HERE, "flashes.py"), syn, "--json", fj], text=True)
    try:
        fl = json.load(open(fj))
        check(r.returncode == 0 and len(fl) == 1 and abs(fl[0]["in"] - 2.0) < 0.011 and fl[0]["edl"]["look"] == "none",
              "flashes: the blown-out frame is found", f"{len(fl)} run(s)" + (f", first at {fl[0]['in']} s" if fl else ""))
    except (OSError, ValueError):
        check(False, "flashes: the blown-out frame is found", (r.stderr or r.stdout)[-300:])
