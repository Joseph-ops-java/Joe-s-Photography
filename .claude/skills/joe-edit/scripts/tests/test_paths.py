"""test_paths.py — paths and key checks from another working directory (part 11 of the self-test).

a relative "out" and "sfx_dir" resolve beside the edit list from another working directory;
misspelt look keys are refused; nat on a ramped clip warns at --check
"""
from common import *
from fixtures import *

PART = 11


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt = ctx.fx.counter()
    sub, p10 = ctx.fx.rules_edl()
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
