"""test_recapfix.py — faults the year-recap cut ran into.

The gate honours "face": false on a burst PIECE (render.py refuses the key on the burst itself, so the lone dark
face block could not be switched off); rules_check.py reads a hand-made picks file that carries "sel_rank";
render.py --check takes a photograph without "in" inside a split; qc.py finds single saturated frames that the
brightness flicker test misses.
"""
import importlib
from common import *
from fixtures import *

ORDER = 630
S = lambda n: os.path.join(HERE, n)


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    root = os.path.join(work, "recapfix")
    os.makedirs(root, exist_ok=True)

    # ---- gate: a burst piece's own "face": false
    gate = importlib.import_module("gate")
    lone = {"role": "found", "luma": 17, "box": [0.4, 0.29, 0.57, 0.64], "src_box": [0.4, 0.29, 0.57, 0.64]}
    rows = [{"clip": 0, "part": "b1", "label": "clips[0].burst[1]", "t": 1.0, "look": "club", "p1": 8, "p99": 180, "faces": [lone]}]
    burst = lambda e1: {"burst": [{"src": "a.mov", "in": 0}, dict({"src": "a.mov", "in": 1}, **e1)], "frames": 7}
    n = [len(gate.level_blocks(rows, [burst(e)])) for e in ({}, {"face": False}, {"faces": False})]
    check(n == [1, 0, 0], "gate.py: a dark found face in a burst piece blocks, and not when that piece says \"face\": false or \"faces\": false",
          f"blocks: no key {n[0]}, face false {n[1]}, faces false {n[2]}")

    # ---- rules_check: a picks file whose moments carry "sel_rank"
    sub, p10 = ctx.fx.rules_edl()
    cnt = ctx.fx.counter()
    sel = os.path.join(root, "picks.json")
    json.dump({"moments": [{"id": "a", "src": cnt, "in": 0.0, "out": 1.0, "sel_rank": 1},
                           {"id": "b", "src": cnt, "in": 5.0, "out": 6.0, "sel_rank": 2}, {"id": "c", "src": cnt, "in": 7, "out": 8}]}, open(sel, "w"))
    r = run([sys.executable, S("rules_check.py"), p10, "--selects", sel, "--json"], text=True, cwd=work)
    try:
        s0 = {c_["id"]: c_ for c_ in json.loads(r.stdout)["checks"]}["0.selects"]
        check(s0["status"] == "PASS" and s0["numbers"].get("top") == 2 and s0["numbers"].get("used") == 1,
              "rules: --selects reads a picks file ranked by \"sel_rank\" and reports the share", s0["status"] + ": " + s0["detail"][:140])
    except (ValueError, KeyError):
        check(False, "rules: --selects with sel_rank", (r.stderr or r.stdout)[-300:])

    # ---- render.py --check: a photograph in a split needs no "in"
    land, _ = ctx.fx.photos()
    p = os.path.join(root, "split.json")
    json.dump({"out": os.path.join(root, "split.mp4"), "look": "none", "fps": FPS, "size": [W, H],
               "clips": [{"split": [{"src": land}, {"src": land}, {"src": land}], "dur": 0.4, "bleed": True, "why": "three photo panels"}]}, open(p, "w"))
    r = run([sys.executable, R, p, "--check"], text=True, env=env)
    check(r.returncode == 0 and "needs \"src\" and \"in\"" not in (r.stderr + r.stdout),
          "render.py --check: a photograph inside a split is accepted without \"in\"", f"exit {r.returncode} {(r.stderr or r.stdout)[-200:]}")

    # ---- qc.py: two single red frames on a dark picture
    def film(name, red):
        path = os.path.join(root, name)
        vf = "drawbox=x=40:y=40:w=80:h=60:color=0x606060:t=fill" + (",drawbox=enable='eq(n,20)+eq(n,26)':color=red:t=fill" if red else "")
        run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x181818:s=320x180:r=25:d=2", "-f", "lavfi", "-i", "sine=f=220:d=2",
             "-vf", vf, "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", path])
        r_ = run([sys.executable, S("qc.py"), path, "--draft", "--json"], text=True, env=env)
        try:
            j = json.loads(r_.stdout)
            return j["values"].get("colour_flashes"), {c_["name"]: c_["status"] for c_ in j["checks"]}
        except ValueError:
            return None, {"error": (r_.stderr or r_.stdout)[-200:]}
    fr, sr = film("red.mp4", True)
    fc, sc = film("clean.mp4", False)
    check(fr == [0.8, 1.04] and sr.get("colour flash") == "WARN" and fc == [] and sc.get("colour flash") == "PASS",
          "qc.py: two single saturated red frames are found and warned about with their times (the brightness flicker test "
          f"answers {sr.get('flicker')} on the same film); a clean film has none", f"red {fr} {sr.get('colour flash')}; clean {fc} {sc.get('colour flash')}")
