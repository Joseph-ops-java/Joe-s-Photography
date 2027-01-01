"""test_repair4.py — the recap repair: the music held back again before a later drop.

"music": {"hold": {"from": a, "until": b}} thins the build before a second drop to the setup band and gives the
track's own samples back on the drop; --check takes the key and refuses a span that cannot be rendered.
"""
import importlib
from common import *
from fixtures import *

ORDER = 640


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    root = os.path.join(work, "repair4")
    os.makedirs(root, exist_ok=True)
    rd = importlib.import_module("render")
    SR = rd.SR

    # ---- the filter itself, on noise: own samples before "from" and after "until", the band in between
    r = object.__new__(rd.Render)
    r.edl = {}
    rs = np.random.RandomState(4)
    x = (rs.standard_normal((SR * 8, 2)) * 0.1).astype(np.float32)
    y = r.hold_music(x, 1.0, {"from": 3.0, "until": 6.0, "db": 0, "open_s": 0.4})      # x starts at timeline second 1

    def lev(v, lo, hi):
        pw = np.abs(np.fft.rfft(v[:, 0].astype(np.float64))) ** 2
        fr = np.fft.rfftfreq(len(v), 1 / SR)
        return 10 * np.log10(max(float(pw[(fr >= lo) & (fr < hi)].sum()), 1e-20))
    seg = lambda v, a, b: v[int((a - 1.0) * SR):int((b - 1.0) * SR)]
    before = float(np.abs(seg(y, 1.0, 3.0) - seg(x, 1.0, 3.0)).max())
    after = float(np.abs(seg(y, 6.0, 9.0) - seg(x, 6.0, 9.0)).max())
    cut_lo, cut_hi, keep = (lev(seg(y, 3.5, 5.5), lo, hi) - lev(seg(x, 3.5, 5.5), lo, hi) for lo, hi in ((20, 100), (4000, 20000), (400, 1000)))
    check(before == 0 and after == 0 and cut_lo < -20 and cut_hi < -20 and abs(keep) < 1.0 and len(y) == len(x),
          "sound: \"hold\" keeps the build at 250-1500 Hz between \"from\" and \"until\" and leaves the track's own samples outside it",
          f"before {before:.1e}, after {after:.1e}; under 100 Hz {cut_lo:.0f} dB, over 4 kHz {cut_hi:.0f} dB, 400-1000 Hz {keep:+.1f} dB")
    close = lev(seg(y, 3.0, 3.1), 4000, 20000) - lev(seg(x, 3.0, 3.1), 4000, 20000)
    check(-12 < close < -0.5, "sound: a hold closes over its first quarter second, not on a step", f"first 0.1 s over 4 kHz {close:+.1f} dB")
    check(rd.Render.holds({"hold": [{"from": 1, "until": 2}, {"from": 3, "until": 2}, "x"]}) == [{"from": 1, "until": 2}]
          and rd.Render.holds({}) == [], "sound: only usable hold spans are read", "")

    # ---- --check: the key is taken, a span that ends before it starts is refused
    land, _ = ctx.fx.photos()
    trk = os.path.join(root, "tone.wav")
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "anoisesrc=d=8:c=pink:a=0.2", "-ac", "2", "-ar", str(SR), trk])

    def chk(hold, name):
        p = os.path.join(root, name + ".json")
        json.dump({"out": os.path.join(root, name + ".mp4"), "look": "none", "fps": FPS, "size": [W, H],
                   "music": {"src": trk, "hold": hold, "_licence": "test noise"},
                   "clips": [{"src": land, "in": 0, "out": 3.0, "why": "a still for the test"},
                             {"src": land, "in": 0, "out": 3.0, "why": "callback: the same still again"}]}, open(p, "w"))
        r_ = run([sys.executable, R, p, "--check"], text=True, env=env)
        return r_.returncode, r_.stderr + r_.stdout
    rc, out = chk({"from": 1.0, "until": 3.0}, "hold_ok")
    rc2, out2 = chk({"from": 3.0, "until": 3.2}, "hold_short")
    rc3, out3 = chk({"from": 1.0, "until": 3.0, "depth": 2}, "hold_key")
    check(rc == 0 and "unknown key" not in out and rc2 != 0 and "music.hold" in out2 and rc3 != 0 and "music.hold" in out3,
          "render.py --check: \"hold\" is accepted, and a span under 0.5 s or with an unknown option is refused by name",
          f"ok exit {rc}; short exit {rc2} {out2.strip()[-90:]}; key exit {rc3} {out3.strip()[-90:]}")
