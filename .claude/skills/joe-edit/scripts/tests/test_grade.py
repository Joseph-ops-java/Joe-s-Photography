"""test_grade.py — the look's texture keys (part 4 of the self-test).

the look's texture keys act and stay inside the limits: grain still moves a flat area in the master,
the vignette darkens the corners, halation brightens the surround of a light, nothing passes 250, and
all three switch off through an edit's "looks" override (rendered without a LUT)
"""
from common import *
from fixtures import *

PART = 4


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    tex = ctx.fx.texture()
    # ---- 4. grade texture. A full render, because the draft encode smooths the grain away; --no-luts so that no
    #         LUT pack is needed
    off = {"club": {"grain": 0, "vignette": 0, "halation": {"opacity": 0}}}
    got = {}
    for name, looks in (("tex_on", {}), ("tex_off", off)):
        # "pregrade": false: the grey card has no black in it, which is also what a matte grade looks like (the
        # pre-grade test would scale grain and vignette down; it has its own tests further on)
        edl = {"out": os.path.join(work, name + ".mp4"), "look": "club", "looks": looks, "fps": FPS, "size": [W, H],
               "pregrade": False, "clips": [{"src": tex, "in": 0, "out": 0.6}]}
        path, err = render(edl, name, work, env, flags=("--no-luts",))
        if not path:
            check(False, f"grade: {name} renders", err)
            continue
        raw = run(["ffmpeg", "-v", "error", "-i", edl["out"], "-vf", "scale=in_range=tv:out_range=pc,format=gray", "-f", "rawvideo", "-"]).stdout
        got[name] = np.frombuffer(raw, np.uint8).reshape(-1, H, W).astype(float)[5:25]
    if len(got) == 2:
        on, of = got["tex_on"], got["tex_off"]
        hh, ww = on.shape[1:]
        flat = (slice(None), slice(hh // 2 - 40, hh // 2 + 40), slice(ww // 8, ww // 8 + 80))      # background, far from the light
        g_on, g_of = float(on[flat].std(0).mean()), float(of[flat].std(0).mean())
        check(g_on > g_of + 0.15, "grade: grain survives the master encode on a flat area, and switches off", f"frame-to-frame {g_on:.2f} against {g_of:.2f} levels")
        corner = (slice(None), slice(8, 48), slice(8, 88))
        v_on, v_of = float(on[corner].mean() / on[flat].mean()), float(of[corner].mean() / of[flat].mean())
        check(v_on < v_of - 0.02, "grade: the vignette darkens the corners, and switches off", f"corner/middle {v_on:.3f} against {v_of:.3f}")
        near = (slice(None), slice(hh // 2 - 20, hh // 2 + 20), slice(ww // 2 + 63, ww // 2 + 73))  # just outside the light
        h_on, h_of = float(on[near].mean()), float(of[near].mean())
        check(h_on > h_of + 2, "grade: halation glows around a light, and switches off", f"{h_on:.1f} against {h_of:.1f}")
        check(on.max() <= 250 and of.max() <= 250, "grade: nothing above 250", f"max {on.max():.0f} / {of.max():.0f}")
