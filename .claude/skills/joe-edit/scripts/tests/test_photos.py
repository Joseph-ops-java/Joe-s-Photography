"""test_photos.py — photo films (part 14 of the self-test).

a still is a clip: hold, push, punch, a burst of stills and a portrait photo get the frames the edit
names; the push moves by the planned sub-pixel step on EVERY frame (measured by phase correlation: a
repeated frame or a whole-pixel stagger fails), the punch jumps on its frame, the portrait is shown
whole and unstretched on a blurred fill; speed on a photo and move on video are refused;
rules_check.py counts the punch; selects.py ranks the photos
"""
from common import *
from fixtures import *

PART = 14


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt = ctx.fx.counter()
    # ---- 14. photos
    land, port = ctx.fx.photos()
    PF = PHOTO_FPS
    edl14 = {"out": os.path.join(work, "photos.mp4"), "look": "none", "fps": PF, "size": [W, H], "clips": [
        {"src": land, "in": 0, "out": 0.4, "keep": False},
        {"src": land, "in": 0, "out": 1.0, "keep": False, "move": {"type": "push", "amount": 0.1, "ease": "linear"}},
        {"src": land, "in": 0, "out": 0.8, "keep": False, "move": {"type": "punch", "at": 0.4}},
        {"burst": [{"src": land, "in": 0, "keep": False}, {"src": port, "in": 0, "keep": False}], "frames": 2},
        {"src": port, "in": 0, "out": 0.4, "keep": False}]}
    path, err = render(edl14, "photos", work, env, flags=())
    if not path:
        check(False, "photos: a film of stills renders", err)
    else:
        pl = json.loads(run([sys.executable, R, path, "--plan"], text=True, env=env).stdout)
        sg = pl["segments"]
        check([x["frames"] for x in sg] == [10, 25, 20, 2, 2, 10] and all(x.get("still") for x in sg)
              and sg[2].get("jumps") == [1.8] and sg[5]["fit"] == "blur" and pl["fps"] == "25",
              "photos: stills get the frames the edit names; the plan names the move, the punch time and the blurred fill",
              str([(x["frames"], x.get("move")) for x in sg]))
        raw = run(["ffmpeg", "-v", "error", "-i", edl14["out"], "-vf", "scale=in_range=tv:out_range=pc,format=gray", "-f", "rawvideo", "-"]).stdout
        fr = np.frombuffer(raw[:len(raw) // (W * H) * W * H], np.uint8).reshape(-1, H, W).astype(np.float32)

        def shift_x(a, b):                                   # sub-pixel horizontal shift of b against a (phase correlation)
            win = np.outer(np.hanning(a.shape[0]), np.hanning(a.shape[1]))
            A, B = np.fft.rfft2((a - a.mean()) * win), np.fft.rfft2((b - b.mean()) * win)
            R_ = np.conj(A) * B
            R_ /= np.abs(R_) + 1e-6
            fy, fx = np.fft.fftfreq(a.shape[0])[:, None], np.fft.rfftfreq(a.shape[1])[None, :]
            c = np.fft.irfft2(R_ * np.exp(-(fx ** 2 + fy ** 2) / (2 * 0.12 ** 2)), s=a.shape)
            py, px = np.unravel_index(np.argmax(c), c.shape)
            l0, l1, l2 = (np.log(max(c[py, (px + d) % c.shape[1]], 1e-9)) for d in (-1, 0, 1))
            dx = px + 0.5 * (l0 - l2) / (l0 - 2 * l1 + l2 + 1e-12)
            return dx - c.shape[1] if dx > c.shape[1] / 2 else dx
        hold, push, punch = fr[0:10], fr[10:35], fr[35:55]
        check(float(np.abs(np.diff(hold, axis=0)).mean()) < 0.6, "photos: a hold does not move",
              f"mean frame change {float(np.abs(np.diff(hold, axis=0)).mean()):.2f} of 255")
        # a 10% push in 24 steps: every step enlarges by 1.1^(1/24); patches 300 px either side of centre part by
        # 600 * that each frame (about 2.39 px), the same on every step
        want = 600 * (1.1 ** (1 / 24) - 1)
        steps = [shift_x(push[k][142:398, 652:908], push[k + 1][142:398, 652:908])
                 - shift_x(push[k][142:398, 52:308], push[k + 1][142:398, 52:308]) for k in range(24)]
        worst = max(abs(x - want) for x in steps)
        check(worst < 0.1, "photos: the push moves by its planned sub-pixel step on every frame (no stagger, no repeated frame)",
              f"planned {want:.2f} px a frame between two patches, measured {min(steps):.2f}..{max(steps):.2f}, worst miss {worst:.3f} px")
        dj = np.abs(np.diff(punch, axis=0)).mean(axis=(1, 2))
        check(int(np.argmax(dj)) == 9 and dj[9] > 10 and np.delete(dj, 9).max() < 0.6,
              "photos: a punch jumps once, on its frame", f"largest change into frame {int(np.argmax(dj)) + 1} ({dj.max():.0f}), elsewhere {np.delete(dj, 9).max():.2f}")
        pf = fr[-5]
        ys, xs = np.nonzero(pf > 200)
        ww, hh = (xs.max() - xs.min() + 1, ys.max() - ys.min() + 1) if len(xs) else (0, 1)
        side = pf[:, :150]
        check(len(xs) > 0 and abs(ww / hh - 1) < 0.04 and abs(hh - 200 * H / 1200) < 3 and 20 < side.mean() < 70
              and abs(float(pf[:, W // 2 - 150:W // 2 + 150].mean()) - 70) < 40,
              "photos: a portrait photo is shown whole and unstretched on a dimmed, blurred fill",
              f"square {ww}x{hh} px (want {200 * H / 1200:.0f}), side fill {side.mean():.0f}")
        rc = run([sys.executable, os.path.join(HERE, "rules_check.py"), path, "--json"], text=True, env=env)
        try:
            pp = {c_["id"]: c_ for c_ in json.loads(rc.stdout)["checks"]}["3.photo-punch"]["numbers"]["punches"]
        except (ValueError, KeyError):
            pp = None
        bad1 = json.loads(json.dumps(edl14)); bad1["clips"][0]["speed"] = 0.5
        bad2 = {"out": "x.mp4", "look": "none", "clips": [{"src": cnt, "in": 0, "out": 1, "move": "push"}]}
        outs = []
        for nm, b_ in (("bad14a", bad1), ("bad14b", bad2)):
            json.dump(b_, open(os.path.join(work, nm + ".json"), "w"))
            r = run([sys.executable, R, os.path.join(work, nm + ".json"), "--check"], text=True, env=env)
            outs.append((r.returncode, (r.stderr + r.stdout)[-160:]))
        check(pp == 1 and outs[0][0] != 0 and "is a photo" in outs[0][1] and outs[1][0] != 0 and "for photos" in outs[1][1],
              "photos: rules_check.py counts the punch; speed on a photo and move on a video clip are refused", f"punches {pp} {outs}")
        sd = os.path.join(work, "psel")
        r = run([sys.executable, os.path.join(HERE, "selects.py"), land, port, "--no-faces", "--out", sd], text=True, env=env)
        try:
            ph = json.load(open(os.path.join(sd, "photos.json")))["photos"]
        except (OSError, ValueError, KeyError):
            ph = []
        check(r.returncode == 0 and len(ph) == 2 and ph[0]["src"] == land and "portrait" in ph[1]["flags"]
              and os.path.exists(os.path.join(sd, "photos-01.jpg")),
              "photos: selects.py ranks stills (the textured one first) and writes photos.json and a sheet", (r.stderr or r.stdout)[-200:])
        got = []
        for nm, bleed in (("split_black", False), ("split_bleed", True)):
            e_ = {"out": os.path.join(work, nm + ".mp4"), "look": "none", "fps": PF, "size": [W, H], "clips": [
                {"split": [{"src": land, "in": 0, "keep": False}] * 3, "dur": 0.4, **({"bleed": True} if bleed else {})}]}
            p_, err = render(e_, nm, work, env, flags=())
            f_ = read_full(e_["out"], 2, 8) if p_ else None
            got.append(None if f_ is None else (float(f_[:6].mean()), float(f_[:, :2].mean()), float(f_[:, -2:].mean()),
                                                int((f_[H // 2 - 20:H // 2 + 20].mean(0) < 12).sum())))
        check(None not in got and got[0][0] < 6 and got[0][1] < 6 and got[1][0] > 60 and got[1][1] > 60 and got[1][2] > 60 and 2 <= got[1][3] <= 16,
              "split: panels sit on black by default; \"bleed\": true fills the frame edge to edge with hairline gutters",
              f"(top rows, left 2 columns, right 2 columns, black columns at mid-height) on black {got[0]}, bleed {got[1]}")

        # a pan or a from/to path makes a canvas of another shape than the frame: the vignette must not black the corners
        for nm, mv in (("pan", {"type": "pan", "dir": "right", "amount": 0.08}), ("path", {"from": [0.1, 0.0, 0.9, 0.8], "to": [0.2, 0.1, 1.0, 0.9]})):
            e_ = {"out": os.path.join(work, "corner_" + nm + ".mp4"), "look": "room", "fps": PF, "size": [W, H], "clips": [
                {"src": land, "in": 0, "out": 0.4, "keep": False, "face": False, "move": mv}]}
            p_, err = render(e_, "corner_" + nm, work, env, flags=("--no-luts",))
            f_ = read_full(e_["out"], 2, 8) if p_ else None
            cs_ = None if f_ is None else [float(q.mean()) for q in (f_[:6, :6], f_[:6, -6:], f_[-6:, :6], f_[-6:, -6:])]
            mid = None if f_ is None else float(f_[H // 3:2 * H // 3, W // 3:2 * W // 3].mean())
            check(cs_ is not None and min(cs_) > 0.25 * mid, f"photos: a {nm} under a look with a vignette keeps picture in all four corners",
                  err or f"corners {[round(v) for v in cs_]}, middle {mid:.0f}")
