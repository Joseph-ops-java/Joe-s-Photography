"""test_rules.py — rules_check.py (part 10 of the self-test).

a slowed 2-6 s clip counts as the slow passage; a "hole:" black before the drop passes
"""
from common import *
from fixtures import *

PART = 10


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    # ---- 10. rules_check: a slowed clip as the slow passage, and a pre-drop hole
    sub, p10 = ctx.fx.rules_edl()
    edl10 = json.load(open(p10))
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
    # the film set to 25 fps so a half-speed 50 fps clip plays every frame once (render.py's "Best here"): still slow motion
    p10b = os.path.join(sub, "edl ten 25.json")
    json.dump(dict(edl10, fps=25), open(p10b, "w"))
    r = run([sys.executable, os.path.join(HERE, "rules_check.py"), p10b, "--sections", sec10, "--json"], text=True, cwd=work)
    try:
        sc = {c_["id"]: c_ for c_ in json.loads(r.stdout)["checks"]}["7.slow-count"]
        check(sc["numbers"].get("slowed") == 1, "rules: half speed of 50 fps footage in a 25 fps film is still counted as slow motion",
              sc["status"] + ": " + sc["detail"][:120])
    except (ValueError, KeyError):
        check(False, "rules: slowed clip in a 25 fps film", (r.stderr or r.stdout)[-300:])
