"""test_faces.py — face exposure (part 8 of the self-test).

a dark face in a bright room is lifted around the face only (a dark patch far from it rises less),
and a face a few levels above a matte black does not come out darker than it went in
"""
from common import *
from fixtures import *

PART = 8


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    # ---- 8. face exposure. No grain, vignette or halation, so the patches can be compared; --no-luts
    plain, full, face_box = PLAIN_LOOKS, full_range, FACE_BOX
    room = np.full((H, W), 170, np.uint8)                       # a lit room
    room[150:330, 200:320] = 60                                 # a dark face ...
    room[150:330, 760:880] = 60                                 # ... and a jacket just as dark, far from it
    room[H - 60:, :120] = 16
    src8 = os.path.join(work, "room50.mov")
    make_frames(src8, [room] * 40)
    edl8 = {"out": os.path.join(work, "room.mp4"), "look": "club", "looks": plain, "fps": FPS, "size": [W, H],
            "clips": [{"src": src8, "in": 0, "out": 0.6, "face": face_box}]}
    path, err = render(edl8, "room", work, env, flags=("--no-luts",))
    y = read_full(edl8["out"]) if path else None
    if y is None:
        check(False, "faces: lit-room clip renders", err)
    else:
        fa, ja, wall = y[200:280, 230:290].mean(), y[200:280, 790:850].mean(), y[40:100, 500:600].mean()
        check(fa > full(60) + 8, "faces: a dark face in a lit room is lifted", f"{full(60):.0f} -> {fa:.0f}")
        check(fa - ja > 6 and wall < full(170) + 12, "faces: the lift stays around the face (jacket and wall rise less)",
              f"face {fa:.0f}, jacket {ja:.0f} (both {full(60):.0f} in the source), wall {full(170):.0f} -> {wall:.0f}")
    src8b = ctx.fx.matte()                                  # a matte export: black at 28 of 255, a face 7 levels above it
    edl8b = {"out": os.path.join(work, "matte.mp4"), "look": "club", "looks": plain, "fps": FPS, "size": [W, H],
             "clips": [{"src": src8b, "in": 0, "out": 0.6, "face": face_box}]}
    path, err = render(edl8b, "matte", work, env, flags=("--no-luts",))
    y = read_full(edl8b["out"]) if path else None
    if y is None:
        check(False, "faces: matte clip renders", err)
    else:
        fa = y[200:280, 230:290].mean()
        check(fa >= full(46) - 2, "faces: a face close to black is not handed back darker", f"{full(46):.0f} -> {fa:.0f}")
