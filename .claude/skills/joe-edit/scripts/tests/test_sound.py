"""test_sound.py — sound (render.py's mix, sfx.sh, sound_qc.py).

Everything here is MEASURED, nothing is heard. The mix is built the way scripts/sound_qc.py builds it (the
renderer's own build_audio, no picture), from synthetic sources with known content:
  talk   a "spoken line": syllables of 300-3400 Hz noise at 4 a second with pauses, written at three recording
         levels (+8, 0 and -20 dB)
  room   steady wide-band noise with a 60 Hz hum (venue sound), at two levels
  track  fixtures.make_music: a quiet hum, then a hit every half second from 3 s (the "drop")
Run alone: `python3 scripts/selftest.py --only sound`.

  speech     lines recorded 28 dB apart play within 2 dB of each other; a line sits 2-4 LU under the target;
             a cold-open hook within 4 LU of the body; a very low line is lifted and warned about
  duck       the music is back at full level on the first frame after a line that runs up to the drop; no duck
             and no note where no music plays; the speech band can be ducked further ("duck_mid")
  effects    the kit is the same on every build, its true peaks at -3 dBFS, the impact within 10 dB of its total
             above 400 Hz; under music an impact adds over 5 dB above 400 Hz in its first 0.15 s; "gain" trims
             by 6 dB either way and no further; in/out, fades, pan and reverse do what they say
  filter     the setup is held to its band until "until", the track's own samples after it; the render prints
             the jump at the drop and warns when it is small
  venue      two venue clips cross without a hole, are matched in level, lose the hum; the ambience bed stops in
             the hole
  loudness   a peaky spoken film lands within 0.3 LU of its target
  options    reverb throw (and sound_qc.py expects it), tape-stop roll-off, licence fields, bad values refused
"""
from common import *
from fixtures import *

SR = 48000
SQC = os.path.join(HERE, "sound_qc.py")
BUILD = r'''
import sys, json, os, shutil
sys.path.insert(0, sys.argv[1])
import numpy as np, render as R
edl = R.load_edl(sys.argv[2])
r = R.Render(edl, sys.argv[2], draft=True, cache=False)
r.validate(); r.choose_format(); r.build_timeline(); r.tmp = r.make_tmp()
try:
    wav = r.build_audio()
    mix = np.fromfile(wav, np.float32).reshape(-1, 2)
    I, TP = r.loudness(["-f", "f32le", "-ar", "48000", "-ac", "2", "-i", wav])
finally:
    shutil.rmtree(r.tmp, ignore_errors=True)
g = 10 ** (float(r.stems.get("gain_db", 0.0)) / 20)
np.savez(sys.argv[3], mix=mix, **{k: r.stems[k] * g for k in ("music", "speech", "amb", "sfx")})
json.dump({"info": r.audio_info, "warn": R.WARN, "lufs": I, "tp": TP, "gain_db": float(r.stems.get("gain_db", 0.0)),
           "throw": r.stems.get("throw", []), "total": r.total}, open(sys.argv[3] + ".json", "w"))
'''


def db(x):
    return 10 * np.log10(max(float(np.mean(np.square(np.asarray(x, np.float64)))), 1e-14))


def band(x, lo=None, hi=None):
    X = np.fft.rfft(x, axis=0)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    keep = np.ones(len(f), bool)
    if lo:
        keep &= f >= lo
    if hi:
        keep &= f < hi
    return np.fft.irfft(X * (keep[:, None] if x.ndim == 2 else keep), len(x), axis=0)


def seg(x, a, b):
    return x[int(a * SR):int(b * SR)]


def talk(dur=6.0, seed=1):
    """Syllables of speech-band noise: 4 a second, 0.6 s pause every 2 s."""
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = band(rng.standard_normal(n), 300, 3400)
    env = np.clip(np.sin(2 * np.pi * 4 * t), 0, 1) ** 2 * ((t % 2.0) < 1.4)
    x = x * env
    return (x / np.abs(x).max() * 0.4).astype(np.float32)


def room(dur=6.0, seed=2, hum=0.2):
    rng = np.random.default_rng(seed)
    n = int(dur * SR)
    x = band(rng.standard_normal(n), 200, 6000)
    x = x / np.abs(x).max() * 0.3 + hum * np.sin(2 * np.pi * 60 * np.arange(n) / SR)
    return x.astype(np.float32)


def clip_file(path, x):
    """A small grey clip that carries the sound x."""
    wav = path + ".wav"
    write_wav(wav, x)
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=gray:s=320x180:r=25:d={len(x) / SR:.3f}", "-i", wav,
         "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", "-shortest", path])
    os.remove(wav)
    return path


class Mix:
    def __init__(self, work, env):
        self.work, self.env, self.n = work, env, 0

    def __call__(self, edl, name):
        """Build the sound of an edit list; returns (stems dict, facts dict) or (None, error text)."""
        edl = dict({"out": os.path.join(self.work, name + ".mp4"), "look": "none", "fps": 25, "size": [320, 180]}, **edl)
        p = os.path.join(self.work, name + ".json")
        json.dump(edl, open(p, "w"))
        out = os.path.join(self.work, name + ".npz")
        r = run([sys.executable, "-c", BUILD, HERE, p, out], text=True, env=self.env)
        if r.returncode or not os.path.exists(out):
            return None, (r.stderr or r.stdout)[-400:]
        z = np.load(out)
        return {k: z[k] for k in z.files}, dict(json.load(open(out + ".json")), edl=p)


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    d = os.path.join(work, "sound")
    os.makedirs(d, exist_ok=True)
    mix = Mix(d, env)
    base = talk()
    T = {k: clip_file(os.path.join(d, f"talk{k}.mov"), base * g) for k, g in (("p8", 2.5), ("0", 1.0), ("m20", 0.1))}
    still = clip_file(os.path.join(d, "still.mov"), np.zeros(int(8 * SR), np.float32))
    trk = os.path.join(d, "track.wav")
    write_wav(trk, make_music(12.0, loud_from=3.0))
    flat = os.path.join(d, "flat.wav")                     # a track with no drop at all: the same hits from the first second
    write_wav(flat, make_music(12.0, loud_from=0.0))
    cl = lambda src, a, b, **kw: dict({"src": src, "in": a, "out": b, "face": False}, **kw)

    # ---- 4.1 speech levelling
    lv, got = {}, {}
    for k in T:
        st, f = mix({"music": {"src": flat, "start": 0.5}, "clips": [cl(T[k], 0.0, 4.0, nat=1), cl(still, 0, 3)]}, "sp_" + k)
        if st is None:
            check(False, "sound: a spoken clip over music builds", f)
            return
        got[k] = f
        lv[k] = db(band(seg(st["speech"], 0.1, 1.3), 300, 4000))
    check(max(lv.values()) - min(lv.values()) <= 2.0,
          "sound: lines recorded at +8, 0 and -20 dB play within 2 dB of each other",
          "  ".join(f"{k} {v:.1f} dB" for k, v in lv.items()) + " (speech band, in the finished mix)")
    m_ = re.search(r"speech: clip 0 ([-+\d.]+) dB, ([-+\d.]+) dB over music", got["0"]["info"])
    check(bool(m_) and float(m_.group(2)) >= 11.5, "sound: the render prints each line's gain and how far it stands over the music (12 dB or more)",
          got["0"]["info"][-200:])
    check(any(re.search("recorded (very )?low", w_) for w_ in got["m20"]["warn"]) and not any("recorded" in w_ for w_ in got["0"]["warn"]),
          "sound: a line lifted more than 15 dB is warned about, a normal one is not", str(got["m20"]["warn"])[:200])
    # the line alone, as a listener's loudness: 2-4 LU under the film's target
    # (in a film where the music is the body: a film that is mostly talk has the talk AT its target)
    # and at a target the synthetic track reaches without the limiter, which takes 8 dB off its bare hits
    st, f = mix({"lufs": -24, "music": {"src": flat, "start": 0.5}, "clips": [cl(T["0"], 0.0, 2.6, nat=1), cl(still, 0, 8)]}, "sp_lu")
    sp_wav = os.path.join(d, "sp_only.wav")
    write_wav(sp_wav, st["speech"][:int(2.6 * SR)])
    r = run(["ffmpeg", "-hide_banner", "-nostdin", "-i", sp_wav, "-af", "ebur128", "-f", "null", "-"], text=True)
    m_ = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    under = f["lufs"] - float(m_[-1]) if m_ else 99
    check(2.0 <= under <= 4.0 and abs(f["lufs"] + 24) < 0.3 and "no limiter" in f["info"], "sound: a spoken line sits 2-4 LU under the film's loudness",
          f"line {float(m_[-1]) if m_ else 0:.1f} LUFS, film {f['lufs']:.1f}: {under:.1f} LU under")
    # cold open: the line before the music starts
    st, f = mix({"music": {"src": flat, "start": 0.5, "at": 4.0}, "clips": [cl(T["m20"], 0.0, 4.0, nat=1), cl(still, 0, 4)]}, "sp_cold")
    m_ = re.search(r"hook ([\d.]+) LU (under|over)", f["info"])
    check(bool(m_) and float(m_.group(1)) <= 4.0, "sound: a cold-open line recorded 20 dB low is within 4 LU of the body",
          f["info"][-160:])
    check("ducked" not in f["info"] and "no music under it" in f["info"], "sound: no duck and no duck note where no music plays under the line",
          f["info"][-200:])

    # ---- 4.2 the duck is released by the drop
    drop = {"music": {"src": trk, "start": 0.0}, "clips": [cl(T["0"], 0.0, 3.0, nat=1), cl(still, 0, 4)]}
    st, f = mix(drop, "duck_a")
    ref, _ = mix({"music": drop["music"], "clips": [cl(T["0"], 0.0, 3.0), cl(still, 0, 4)]}, "duck_ref")
    g1, g0 = db(seg(st["music"], 3.0, 3.1)) - f["gain_db"], db(seg(ref["music"], 3.0, 3.1)) - _["gain_db"]
    under_line = (db(seg(st["music"], 1.0, 2.0)) - f["gain_db"]) - (db(seg(ref["music"], 1.0, 2.0)) - _["gain_db"])
    check(abs(g1 - g0) <= 0.5 and under_line < -8, "sound: the music is at full level in the first 100 ms after a line that runs up to the drop",
          f"{g1 - g0:+.2f} dB against the build without the line; {under_line:.1f} dB under the line itself")
    stm, fm = mix({"music": dict(drop["music"], duck_mid=8), "clips": drop["clips"]}, "duck_mid")
    lo_d = db(band(seg(stm["music"], 1.0, 2.0), None, 200)) - db(band(seg(st["music"], 1.0, 2.0), None, 200)) - (fm["gain_db"] - f["gain_db"])
    mid_d = db(band(seg(stm["music"], 1.0, 2.0), 600, 3000)) - db(band(seg(st["music"], 1.0, 2.0), 600, 3000)) - (fm["gain_db"] - f["gain_db"])
    check(abs(lo_d) < 1.0 and -9.0 < mid_d < -6.5, "sound: \"duck_mid\" takes the speech band of the music down further and leaves the bass",
          f"600-3000 Hz {mid_d:+.1f} dB, under 200 Hz {lo_d:+.1f} dB")

    # ---- 4.3 the kit, and effects under music
    kits = [os.path.join(d, k) for k in ("kit1", "kit2")]
    rr = [run(["bash", os.path.join(HERE, "sfx.sh"), k], text=True, env=env) for k in kits]
    names = ("whoosh", "whoosh_rev", "impact", "subdrop", "riser", "swell", "shutter", "tick")
    if any(r_.returncode for r_ in rr) or not all(os.path.exists(os.path.join(kits[0], n + ".wav")) for n in names):
        check(False, "sfx.sh: the kit builds", rr[0].stderr[-300:])
        return
    same = all(open(os.path.join(kits[0], n + ".wav"), "rb").read() == open(os.path.join(kits[1], n + ".wav"), "rb").read() for n in names)
    check(same, "sfx.sh: two builds give the same eight files (every noise source is seeded)")
    tps = {}
    for n in names:
        r = run(["ffmpeg", "-hide_banner", "-nostdin", "-i", os.path.join(kits[0], n + ".wav"), "-af", "ebur128=peak=true", "-f", "null", "-"], text=True)
        tps[n] = float(re.findall(r"Peak:\s+(-?[\d.]+) dBFS", r.stderr)[-1])
    check(all(abs(v + 3) <= 0.3 for v in tps.values()), "sfx.sh: every file's true peak is at -3 dBFS",
          "  ".join(f"{k} {v:.1f}" for k, v in tps.items()))
    imp = read_audio(os.path.join(kits[0], "impact.wav"))
    a15 = imp[:int(0.15 * SR)]
    hi_all, hi_15 = db(band(imp, 400)) - db(imp), db(band(a15, 400)) - db(a15)
    check(hi_all >= -10 and hi_15 >= -10, "sfx.sh: the impact's energy above 400 Hz is within 10 dB of its total (a phone can play it)",
          f"whole file {hi_all:.1f} dB, first 0.15 s {hi_15:.1f} dB (the first kit: -16)")
    sub = read_audio(os.path.join(kits[0], "subdrop.wav"))
    check(db(band(sub, 120, 400)) - db(sub) >= -12, "sfx.sh: the sub drop carries harmonics at 120-400 Hz",
          f"{db(band(sub, 120, 400)) - db(sub):.1f} dB against its total")
    sw = read_audio(os.path.join(kits[0], "swell.wav")).astype(np.float64)
    corr = float(np.mean(sw[:, 0] * sw[:, 1]) / np.sqrt(np.mean(sw[:, 0] ** 2) * np.mean(sw[:, 1] ** 2)))
    check(corr > 0.3, "sfx.sh: the swell's two sides are related enough to survive a mono speaker (correlation over 0.3)", f"{corr:.2f}")
    impact = os.path.join(kits[0], "impact.wav")
    mus = {"src": flat, "start": 0.5, "gain": 0.25}
    two = [cl(still, 0, 3), cl(still, 3, 7)]
    none_, fn = mix({"music": dict(mus, sfx_duck=False), "clips": two}, "fx_none")
    adds = {}
    for g in (0.35, 0.7, 1.4, 5.0):
        st, f = mix({"music": dict(mus, sfx_duck=False), "clips": two, "sfx": [{"src": impact, "at": 3.0, "gain": g}]}, f"fx_{g}")
        tot = st["music"] + st["sfx"]
        adds[g] = (db(band(seg(tot, 3.0, 3.15), 400)) - f["gain_db"]) - (db(band(seg(none_["music"], 3.0, 3.15), 400)) - fn["gain_db"])
        got[g] = (db(band(seg(st["sfx"], 3.0, 3.15), 400)) - f["gain_db"], f)
    check(adds[0.7] > 5.0, "sound: under music an impact adds over 5 dB above 400 Hz in its first 0.15 s",
          f"+{adds[0.7]:.1f} dB against the build without it")
    lo_, mid_, hi_, top_ = (got[g][0] for g in (0.35, 0.7, 1.4, 5.0))
    check(abs((mid_ - lo_) - 6) < 0.7 and abs((hi_ - mid_) - 6) < 0.7 and abs(top_ - hi_) < 0.3
          and any("held at the limit" in w_ for w_ in got[5.0][1]["warn"]),
          "sound: an effect's \"gain\" trims its level by 6 dB either way around 0.7, and no further (with a warning)",
          f"0.35: {lo_ - mid_:+.1f} dB, 1.4: {hi_ - mid_:+.1f} dB, 5.0: {top_ - mid_:+.1f} dB")
    st, f = mix({"music": dict(mus, sfx_level=False), "clips": two, "sfx": [{"src": impact, "at": 3.0, "gain": 0.5}]}, "fx_plain")
    pk = float(np.abs(seg(st["sfx"], 3.0, 4.0)).max()) / 10 ** (f["gain_db"] / 20)
    check(abs(20 * np.log10(pk / (0.5 * float(np.abs(imp).max())))) < 0.2 and "effects set" not in f["info"],
          "sound: \"sfx_level\": false plays an effect at its file level times \"gain\", as before", f"peak {pk:.3f}")
    whoosh = os.path.join(kits[0], "whoosh.wav")
    st, f = mix({"clips": two, "sfx": [{"src": whoosh, "at": 1.0, "in": 0.2, "out": 0.7, "pan": -1, "fade_in": 0.1, "gain": 1},
                                       {"src": impact, "at": 4.0, "reverse": True, "gain": 1}]}, "fx_keys")
    s_ = st["sfx"]
    on = np.where(np.abs(s_).max(1) > 1e-4)[0]
    a_, b_ = seg(s_, 1.0, 1.5), seg(s_, 4.0, 5.8)
    ok = (abs(on[0] / SR - 1.0) < 0.02 and np.abs(seg(s_, 1.52, 3.9)).max() < 1e-4 and db(a_[:, 1]) < db(a_[:, 0]) - 40
          and db(a_[:480]) < db(a_[4800:9600]) - 12 and int(np.argmax(np.abs(b_).max(1))) > 0.8 * len(b_))
    check(ok, "sound: an effect's \"in\"/\"out\", \"fade_in\", \"pan\" and \"reverse\" do what they say",
          f"sounds {on[0] / SR:.2f}-{1.5:.2f} s; right {db(a_[:, 1]) - db(a_[:, 0]):.0f} dB under left; reversed peak at "
          f"{np.argmax(np.abs(b_).max(1)) / SR:.2f} s of 1.80")

    # ---- 4.4 the setup filter
    st, f = mix({"music": {"src": flat, "start": 0.5, "filter": {"until": 4.0, "db": 0}}, "clips": two}, "filt_band")
    ref, fr_ = mix({"music": {"src": flat, "start": 0.5}, "clips": two}, "filt_ref")
    k = 10 ** ((fr_["gain_db"] - f["gain_db"]) / 20)
    a_, b_ = seg(st["music"], 0.5, 3.0) * k, seg(ref["music"], 0.5, 3.0)
    cut_lo, cut_hi, keep = (db(band(a_, lo, hi)) - db(band(b_, lo, hi)) for lo, hi in ((None, 100), (4000, None), (400, 1000)))
    same = float(np.abs(seg(st["music"], 4.0, 6.0) * k - seg(ref["music"], 4.0, 6.0)).max())
    check(cut_lo < -20 and cut_hi < -20 and abs(keep) < 1.0 and same < 2e-4,
          "sound: \"filter\" keeps the setup at 250-1500 Hz until \"until\", and the track's own samples after it",
          f"under 100 Hz {cut_lo:.0f} dB, over 4 kHz {cut_hi:.0f} dB, 400-1000 Hz {keep:+.1f} dB; after: largest difference {same:.1e}")
    m_ = re.search(r"drop at 4 s: ([-+\d.]+) dB above 500 Hz", f["info"])
    check(bool(m_) and any("drop at 4 s" in w_ and "already filtered" in w_ for w_ in f["warn"]),
          "sound: the render prints the jump at the drop and warns when it is under 6 dB", f["info"][-150:])
    st2, f2 = mix({"music": {"src": flat, "start": 0.5, "filter": {"until": 4.0, "type": "lp", "to_hz": 300, "db": -6}}, "clips": two}, "filt_lp")
    m2 = re.search(r"drop at 4 s: ([-+\d.]+) dB above 500 Hz", f2["info"])
    check(bool(m2) and float(m2.group(1)) > 6 and not any("drop at" in w_ for w_ in f2["warn"]),
          "sound: a setup held well back (low-pass, 6 dB down) gives a drop that jumps, and no warning", f2["info"][-150:])
    st3, f3 = mix({"music": {"src": flat, "start": 0.5, "filter_until": 4.0}, "clips": two}, "filt_old")
    a3 = seg(st3["music"], 0.5, 3.0) * 10 ** ((fr_["gain_db"] - f3["gain_db"]) / 20)
    check(db(band(a3, None, 300)) - db(band(b_, None, 300)) > -4 and db(band(a3, 4000)) - db(band(b_, 4000)) < -20,
          "sound: \"filter_until\" alone is still the low-pass it was (bass kept, top gone)",
          f"under 300 Hz {db(band(a3, None, 300)) - db(band(b_, None, 300)):+.1f} dB, over 4 kHz {db(band(a3, 4000)) - db(band(b_, 4000)):.0f} dB")

    # a spoken line fills the setup: what must jump at the drop is the music under and after it, not the whole mix
    st, f = mix({"music": {"src": trk, "start": 0.0, "filter": {"until": 3.0}}, "clips": [cl(T["0"], 0.0, 3.0, nat=1), cl(still, 0, 4)]}, "drop_sp")
    if st is None:
        check(False, "sound: a spoken setup builds", f)
    else:
        m_ = re.search(r"drop at 3 s: ([-+\d.]+) dB above 500 Hz[^;]*music and effects alone", f["info"])
        whole = db(band(seg(st["mix"], 3.0, 5.0), 500)) - db(band(seg(st["mix"], 0.5, 2.5), 500))
        wv = os.path.join(d, "drop_sp.wav")
        write_wav(wv, st["mix"])
        r = run([sys.executable, SQC, wv, "--edl", f["edl"], "--drop", "3.0"], text=True, env=env)
        ln = next((l for l in r.stdout.split("\n") if l[6:].startswith("drop")), "")
        check(bool(m_) and float(m_.group(1)) > 6 and whole < 6 and not any(w_.startswith("drop at") for w_ in f["warn"])
              and ln.startswith("PASS") and "music and effects alone" in ln,
              "sound: with a spoken line in the setup the drop's jump is measured on the music and effects (render and sound_qc.py), and a music that jumps is not warned about",
              f"whole mix {whole:+.1f} dB above 500 Hz; {(m_.group(0) if m_ else f['info'][-160:])[:110]} | {ln[:110]}")
    # a jump in the bass only: one figure (style.json sound.drop_jump_db) in both scripts, and a WARN the gate counts
    rng_ = np.random.default_rng(9)
    n_ = int(8 * SR)
    t_ = np.arange(n_) / SR
    top_ = band(rng_.standard_normal(n_), 800, 6000) * 0.05
    bassy = (top_ + 0.5 * np.sin(2 * np.pi * 60 * t_) * (t_ >= 4.0)).astype(np.float32)
    bw = os.path.join(d, "bassy.wav")
    write_wav(bw, np.stack([bassy, bassy], 1))
    jp = os.path.join(d, "bassy.json.out")
    r = run([sys.executable, SQC, bw, "--drop", "4.0", "--json", jp], text=True, env=env)
    row = next((c for c in (json.load(open(jp)).get("checks", []) if os.path.exists(jp) else []) if c.get("check") == "drop"), {})
    least = json.load(open(os.path.join(os.path.dirname(HERE), "style.json")))["sound"]["drop_jump_db"]
    check(row.get("result") == "WARN" and row.get("full_db", 0) > 10 and abs(row.get("hi_db", 9)) < 2 and row.get("least_db") == least
          and "phone" in row.get("text", ""),
          "sound_qc.py: a drop that jumps in the bass only is a WARN, at the figure the render warns at (sound.drop_jump_db)",
          f"{row.get('result')} full {row.get('full_db')} dB, above 500 Hz {row.get('hi_db')} dB, limit {row.get('least_db')}")
    # short hits under loud music stay under full scale
    st, f = mix({"music": {"src": flat, "start": 0.5}, "clips": two,
                 "sfx": [{"src": os.path.join(kits[0], "shutter.wav"), "at": 2.0}, {"src": os.path.join(kits[0], "tick.wav"), "at": 3.5},
                         {"src": impact, "at": 5.0}]}, "fx_short")
    if st is None:
        check(False, "sound: short hits build", f)
    else:
        k_ = 10 ** (f["gain_db"] / 20)
        pk_s, pk_t = (float(np.abs(seg(st["sfx"], a_, a_ + 0.3)).max()) / k_ for a_ in (2.0, 3.5))
        own = db(band(seg(st["sfx"], 2.0, 2.03), 400)) - db(band(seg(st["music"], 2.0, 2.15), 400))
        check(pk_s <= 0.64 and pk_t <= 0.64 and f["info"].count("short hit") == 2 and "impact.wav at 5 s" in f["info"]
              and "short hit" not in f["info"].split("impact.wav at 5 s")[1][:40] and own > -6,
              "sound: a shutter and a tick under loud music are measured over their own length and held 4 dB under full scale; the impact is still a hit over 0.15 s",
              f"peaks {pk_s:.2f} and {pk_t:.2f} of full scale (were 0.94); the shutter's 30 ms sit {own:+.1f} dB against the music above 400 Hz (a track at full level: the cap decides)")

    # ---- 4.5 venue sound
    quiet, loud = clip_file(os.path.join(d, "room_q.mov"), room(seed=5) * 0.05), clip_file(os.path.join(d, "room_l.mov"), room(seed=6))
    st, f = mix({"clips": [cl(loud, 0.5, 2.5, nat=0.3), cl(loud, 3.0, 5.0, nat=0.3)]}, "venue_x")
    e_ = [db(seg(st["amb"], 2.0 - 0.005 + j * 0.01, 2.0 + 0.005 + j * 0.01)) for j in range(-3, 4)]
    body = db(seg(st["amb"], 0.5, 1.5))
    check(min(e_) > body - 3 and max(e_) < body + 3, "sound: two venue clips cross over the cut at equal power (no hole in the room tone)",
          f"10 ms windows across the cut {min(e_) - body:+.1f} to {max(e_) - body:+.1f} dB against the clip's own level")
    hum = db(band(seg(st["amb"], 0.5, 1.5), 50, 70)) - db(band(seg(st["amb"], 0.5, 1.5), 300, 3000))
    check(hum < -25, "sound: venue sound loses what is under 120 Hz (a 60 Hz hum)", f"hum {hum:.0f} dB against the room (in the source: about -5)")
    st, f = mix({"clips": [cl(loud, 0.5, 2.5, nat=0.3), cl(still, 0, 1), cl(quiet, 0.5, 2.5, nat=0.3), cl(still, 0, 1), cl(loud, 3, 5, nat=0.3)]}, "venue_m")
    gap = db(seg(st["amb"], 0.3, 1.8)) - db(seg(st["amb"], 3.3, 4.8))
    check(3 < gap <= 9.5 and "venue sound matched" in f["info"], "sound: venue clips recorded 26 dB apart are brought within 9 dB of each other",
          f"{gap:.1f} dB apart; {f['info'][-90:]}")
    bed = os.path.join(d, "bed.wav")
    write_wav(bed, room(12.0, seed=9, hum=0))
    st, f = mix({"ambience": {"src": bed, "in": 1.0, "gain": 0.3}, "music": {"src": trk, "start": 0, "mute": [[2.7, 3.0]]}, "clips": two}, "venue_bed")
    check(db(seg(st["amb"], 1.0, 2.0)) > -60 and float(np.abs(seg(st["amb"], 2.72, 2.98)).max()) < 1e-5 and db(seg(st["amb"], 4.0, 5.0)) > -60,
          "sound: the \"ambience\" bed plays under the film and stops in the hole",
          f"bed {db(seg(st['amb'], 1.0, 2.0)):.0f} dB, in the hole {float(np.abs(seg(st['amb'], 2.72, 2.98)).max()):.1e}")

    # ---- 4.6 the loudness loop
    peaky = talk(seed=4).copy()
    peaky[::SR // 2] = 0.9                                 # a click twice a second: peaks 25 dB over the line
    pk = clip_file(os.path.join(d, "peaky.mov"), peaky * 0.3)
    st, f = mix({"clips": [cl(pk, 0.0, 5.5, nat=1)]}, "loud")
    check("with limiter" in f["info"] and abs(f["lufs"] + 14) <= 0.3 and f["tp"] <= -0.9,
          "sound: a peaky spoken film that needs the limiter lands within 0.3 LU of its target",
          f"{f['lufs']:.2f} LUFS, true peak {f['tp']:.1f}; {f['info'][:110]}")

    # ---- 4.7 options
    hole = {"src": flat, "start": 0.5, "mute": [[3.7, 4.0]]}
    st, f = mix({"music": dict(hole, throw=True), "clips": two}, "throw")
    dry, _ = mix({"music": hole, "clips": two}, "throw_no")
    tail, last, plain = (float(np.abs(seg(st["music"], 3.72, 3.85)).max()), float(np.abs(seg(st["music"], 3.945, 3.975)).max()),
                         float(np.abs(seg(dry["music"], 3.72, 3.97)).max()))
    check(tail > 1e-3 and last < 1e-4 and plain < 1e-5 and f["throw"], "sound: \"throw\" rings the music into the hole and is gone 60 ms before the drop",
          f"tail peak {tail:.3f}, last 30 ms {last:.1e}; without it the hole holds {plain:.1e}")
    wv = os.path.join(d, "throw.wav")
    write_wav(wv, st["mix"])
    r = run([sys.executable, SQC, wv, "--edl", f["edl"]], text=True, env=env)
    ln = next((l for l in r.stdout.split("\n") if l[6:].startswith("hole")), "")
    check(ln.startswith("PASS") and "reverb throw" in ln, "sound_qc.py: a throw the edit list asks for is expected in the hole, not a fault", ln[:200] or r.stderr[-200:])
    st, f = mix({"music": mus, "clips": two, "sfx": [{"src": impact, "at": 3.0}]}, "qc_fx")
    wv = os.path.join(d, "qc_fx.wav")
    write_wav(wv, st["mix"])
    jp = os.path.join(d, "qc_fx.json.out")
    r = run([sys.executable, SQC, wv, "--edl", f["edl"], "--json", jp], text=True, env=env)
    rows = [c for c in (json.load(open(jp)).get("checks", []) if os.path.exists(jp) else []) if c.get("check") == "effects"]
    check(len(rows) == 1 and rows[0].get("hit") and rows[0]["result"] == "PASS" and rows[0]["adds_db"] > 5 and rows[0]["hi_db"] > -6,
          "sound_qc.py: a hit is judged over its first 0.15 s and the line says what it adds above 400 Hz",
          (rows[0]["text"] if rows else r.stdout[-200:] + r.stderr[-200:])[:220])
    hiss = os.path.join(d, "hiss.wav")                     # white noise: there is a top to lose
    write_wav(hiss, (np.random.default_rng(12).standard_normal(8 * SR) * 0.1).astype(np.float32))
    ts = {"src": hiss, "tape_stop": {"at": 3.0, "dur": 1.0}}
    a_, fa = mix({"music": ts, "clips": two}, "ts_plain")
    b_, fb = mix({"music": dict(ts, tape_stop_lp=True), "clips": two}, "ts_lp")
    kk = fa["gain_db"] - fb["gain_db"]
    top = db(band(seg(b_["music"], 3.3, 3.6), 6000)) + kk - db(band(seg(a_["music"], 3.3, 3.6), 6000))
    low = db(band(seg(b_["music"], 3.3, 3.6), None, 300)) + kk - db(band(seg(a_["music"], 3.3, 3.6), None, 300))
    check(top < -3 and abs(low) < 1, "sound: \"tape_stop_lp\" rolls the top off as the music slows (more than the slowing itself does)",
          f"over 6 kHz {top:.1f} dB, under 300 Hz {low:+.1f} dB, 0.3-0.6 s into the stop")

    def verdict(extra, name):
        e = {"out": os.path.join(d, name + ".mp4"), "look": "none", "fps": 25, "size": [320, 180], "music": {"src": flat},
             "clips": [cl(still, 0, 3)], "sfx": [{"src": impact, "at": 1.0, "gain": 0.7}]}
        for path_, v in extra.items():
            tgt = e
            keys = path_.split(".")
            for k_ in keys[:-1]:
                tgt = tgt[int(k_)] if k_.isdigit() else tgt[k_]
            tgt[keys[-1]] = v
        p = os.path.join(d, name + ".json")
        json.dump(e, open(p, "w"))
        r = run([sys.executable, R, p, "--check"], text=True, env=env)
        return r.returncode, (r.stdout + r.stderr)
    rc, out = verdict({"music.licence": "CC BY 4.0", "music.source": "a library", "music.credit": "Someone - Track",
                       "music.filter": {"until": 2.0, "type": "hp", "from_hz": 400}, "sfx.0.pan": 0.5, "ambience": {"src": bed}}, "keys_ok")
    check(rc == 0 and "unknown key" not in out, "sound: the new keys (licence, source, credit, filter, pan, ambience) pass --check", out[-200:])
    bad = {"filter type": {"music.filter": {"until": 2.0, "type": "notch"}}, "filter without until": {"music.filter": {"type": "lp"}},
           "pan": {"sfx.0.pan": 2}, "out before in": {"sfx.0.in": 1.0, "sfx.0.out": 0.5}, "throw": {"music.throw": "yes"},
           "credit": {"music.credit": 5}, "ambience": {"ambience": {"src": os.path.join(d, "nothing.wav")}}}
    res = {k_: verdict(v, "keys_bad") for k_, v in bad.items()}
    miss = [k_ for k_, (rc, out) in res.items() if rc == 0 or "Traceback" in out]
    check(not miss, "sound: a bad value in a new key is refused by name, before anything is rendered", f"{len(bad)} cases; not refused: {miss}")
