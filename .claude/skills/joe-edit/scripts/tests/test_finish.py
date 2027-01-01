"""test_finish.py — encode, slow motion, end card and sound checks (part 16 of the self-test).

sound_qc.py finds a click, clipping, out-of-phase channels, an offset, a dead stop, a bass-only
opening and a drop that does not jump, and passes a clean track; the end card pops after a loud ending
and fades up after a quiet one, fades out, obeys "signoff_in"/"signoff_out" and shows a "signoff_clip"
(image or video, its sound levelled); a hole is silent, the music is whole on the frame it ends and a
hit just before that frame is kept; an offset in the music is removed; every delivery file has a
keyframe on each cut, no B-frames and steady grain; "fps_mode": "flow" makes new frames, --check
names the best slow-motion option and finds a file whose 50 fps is doubled frames
"""
from common import *
from fixtures import *

PART = 16


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt = ctx.fx.counter()
    """Encode, slow motion, end card and sound checks."""
    SQ = os.path.join(HERE, "sound_qc.py")
    sr = 48000

    def sq(path, *more):
        r = run([sys.executable, SQ, path, *more], text=True, env=env)
        return r.returncode, {l_.split()[1]: l_ for l_ in r.stdout.split("\n") if l_[:4] in ("PASS", "WARN", "FAIL", "NOTE")}, r.stdout + r.stderr

    # (a) sound_qc.py on sound files with one known fault each
    good = make_music()
    cases = {"good": good}
    x = good.copy(); x[int(5.33 * sr)] += 0.6; cases["click"] = x
    cases["clip"] = np.clip(good * 6, -1, 1)
    cases["phase"] = np.stack([good, -good], 1)
    cases["dc"] = good + 0.02
    x = make_music(); x[-int(0.5 * sr):] = make_music(dur=8.5)[-int(1.0 * sr):-int(0.5 * sr)]; cases["dead"] = x
    cases["flat"] = make_music(loud_from=0.0)
    out = {}
    for k_, v_ in cases.items():
        pth = os.path.join(work, f"sq_{k_}.wav")
        write_wav(pth, v_)
        out[k_] = sq(pth)
    g_ = out["good"][1]
    check(out["good"][0] == 0 and all(g_.get(k_, "").startswith("PASS") for k_ in ("clipping", "dc", "mono", "start", "clicks", "gaps", "drop", "ending")),
          "sound_qc: a clean track passes clipping, dc, mono, start, clicks, gaps, drop and ending",
          "; ".join(v_[:60] for k_, v_ in g_.items() if not v_.startswith("PASS")))
    check(g_.get("opening", "").startswith("WARN"), "sound_qc: an opening with nothing above 500 Hz is called silent on a phone", g_.get("opening", "")[:110])
    m_ = re.search(r"at ([\d.]+) s", out["click"][1].get("clicks", ""))
    check(out["click"][1].get("clicks", "").startswith("WARN") and m_ and abs(float(m_.group(1)) - 5.33) < 0.003,
          "sound_qc: one stray sample is found as a click, with its time", out["click"][1].get("clicks", "")[:110])
    check(out["clip"][0] == 1 and out["clip"][1].get("clipping", "").startswith("FAIL"), "sound_qc: clipped sound fails", out["clip"][1].get("clipping", "")[:90])
    check(out["phase"][1].get("mono", "").startswith("WARN"), "sound_qc: channels out of phase are flagged for mono", out["phase"][1].get("mono", "")[:100])
    check(out["dc"][1].get("dc", "").startswith("WARN"), "sound_qc: a constant offset is flagged", out["dc"][1].get("dc", "")[:80])
    check(out["dead"][1].get("ending", "").startswith("WARN"), "sound_qc: a film that stops at full level is called cut dead", out["dead"][1].get("ending", "")[:100])
    check(out["flat"][1].get("drop", "").startswith(("WARN", "NOTE")) and out["good"][1].get("drop", "").startswith("PASS"),
          "sound_qc: a drop that does not jump is told from one that does", out["flat"][1].get("drop", "")[:100])

    # (b) the end card: a pop after a loud ending, a fade after a quiet one, a fade-out, Joe's own tag as a clip
    loud = os.path.join(work, "m_loud.wav"); write_wav(loud, make_music(dur=6.0, loud_from=0.0))
    quiet = os.path.join(work, "m_quiet.wav"); write_wav(quiet, make_music(dur=6.0, loud_from=0.0, loud_to=1.0))
    tag_png = os.path.join(work, "tag.png")
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x30C040:s=300x120", "-frames:v", "1", tag_png])
    tag_mov = os.path.join(work, "tag.mov")
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0xC03030:s={W}x{H}:r={FPS}:d=0.6", "-f", "lavfi", "-i",
         "sine=f=1000:sample_rate=48000:d=0.6", "-af", "volume=18dB,alimiter=limit=0.99", "-ac", "2", "-c:v", "libx264", "-preset",
         "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", tag_mov])
    kit = os.path.join(work, "kit16"); os.makedirs(kit, exist_ok=True)
    imp = make_music(dur=0.5, loud_from=0.0)[:int(0.3 * sr)]
    write_wav(os.path.join(kit, "impact.wav"), imp)
    cards = {}
    lit_ = os.path.join(work, "card_lit.mov")             # "auto" pops only after a loud ending on a picture that is not dark
    make_frames(lit_, [np.full((H, W), 150, np.uint8)] * (2 * FPS + 10))
    for name, mus, extra in (("card_loud", loud, {}), ("card_quiet", quiet, {}), ("card_forced", quiet, {"signoff_in": "pop", "signoff_out": 0}),
                             ("card_png", quiet, {"signoff_clip": tag_png}), ("card_mov", loud, {"signoff_clip": {"src": tag_mov}})):
        edl = {"out": os.path.join(work, name + ".mp4"), "look": "none", "fps": FPS, "size": [W, H], "sfx_dir": kit,
               "music": {"src": mus}, "clips": [{"src": lit_ if name == "card_loud" else cnt, "in": 0.0, "out": 2.0},
                                                dict({"black": 1.0, "signoff": "JOE SAW THIS", "why": "endcard: test"}, **extra)]}
        pth, err = render(edl, name, work, env)
        if not pth:
            check(False, f"end card: {name} renders", err)
            continue
        cards[name] = (read_frames(edl["out"]), LOG[name], edl["out"])
    if len(cards) == 5:
        fl, ll = cards["card_loud"][:2]
        fq, lq = cards["card_quiet"][:2]
        ff_, lf = cards["card_forced"][:2]
        c0 = 2 * FPS
        check(fl[c0].mean() > 150 and "white pop" in ll and "impact" in ll, "end card: after a loud ending on a lit picture, in a film with no other flash, it opens on the white pop",
              f"first card frame {fl[c0].mean():.0f} of 255")
        check(fq[c0].mean() < 12 and fq[c0 + 3].max() < 120 and fq[c0 + FPS // 2 + 4].max() > 150 and "fades up from black" in lq,
              "end card: after a quiet ending it fades up from black (no white frame, text arrives over half a second)",
              f"first card frame {fq[c0].mean():.0f}, brightest pixel after 3 frames {fq[c0 + 3].max():.0f}, after {FPS // 2 + 4} frames {fq[c0 + FPS // 2 + 4].max():.0f}")
        aq_ = read_audio(cards["card_quiet"][2]); al_ = read_audio(cards["card_loud"][2])
        i0 = int(2.0 * sr)
        check(np.abs(aq_[i0:i0 + 4800]).max() < 0.25 * np.abs(al_[i0:i0 + 4800]).max(), "end card: the quiet card gets no impact sound",
              f"peak in its first 0.1 s {np.abs(aq_[i0:i0 + 4800]).max():.3f} against {np.abs(al_[i0:i0 + 4800]).max():.3f} on the loud card")
        check(fq[-1].max() < 40 and fl[-1].max() < 40 and fq[-FPS // 2].max() > 150, "end card: the text fades out before the last frame",
              f"brightest pixel on the last frame {fq[-1].max():.0f}, half a second earlier {fq[-FPS // 2].max():.0f}")
        check(ff_[c0].mean() > 150 and ff_[-1].max() > 150, "end card: \"signoff_in\": \"pop\" and \"signoff_out\": 0 override the measurement",
              f"first card frame {ff_[c0].mean():.0f}, brightest pixel on the last frame {ff_[-1].max():.0f}")
        fp_ = cards["card_png"][0]
        hh, ww = fp_.shape[1:]
        mid = fp_[c0 + 30]
        boxw = mid[hh // 2, :] > 60
        check(90 < mid[hh // 2, ww // 2] < 200 and mid[hh // 8, ww // 2] < 8 and abs(int(boxw.sum()) - 300 * ww // W) <= 6,
              "end card: \"signoff_clip\" shows Joe's own tag whole on black, at its own size, in place of the text",
              f"centre {mid[hh // 2, ww // 2]:.0f}, above it {mid[hh // 8, ww // 2]:.0f}, tag {int(boxw.sum())} px wide of {ww}")
        fm_, lm_, om_ = cards["card_mov"]
        am_ = read_audio(om_)
        card_rms = float(np.sqrt((am_[i0 + 2400:i0 + int(0.5 * sr)] ** 2).mean()))
        mus_rms = float(np.sqrt((am_[int(0.5 * sr):int(1.5 * sr)] ** 2).mean()))
        m_ = re.search(r"true peak (-?[\d.]+) dBTP", lm_)
        check(fm_[c0 + 20].mean() > 40 and "sign-off clip sound" in lm_ and 0.2 < card_rms / max(mus_rms, 1e-6) < 4 and m_ and float(m_.group(1)) <= -0.9,
              "end card: a tag clip exported at full level is levelled to the film (heard, not louder than the music, under the ceiling)",
              f"card sound {20 * np.log10(max(card_rms, 1e-6) / max(mus_rms, 1e-6)):+.1f} dB against the music, true peak {m_.group(1) if m_ else '?'}")

    # (c) the hole: silent inside, the music back at full level on the frame it ends, a hit just before that frame kept
    n = int(4 * sr)
    t = np.arange(n) / sr
    steady = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    hitm = steady.copy()
    k = int(0.06 * sr)
    i_hit = int(1.488 * sr)
    hitm[i_hit:i_hit + k] += (np.random.default_rng(5).standard_normal(k) * np.exp(-np.arange(k) / (0.015 * sr)) * 0.6).astype(np.float32)
    res = {}
    for name, xx in (("hole_steady", steady + 0.02), ("hole_hit", hitm)):
        mp = os.path.join(work, name + ".wav"); write_wav(mp, xx)
        edl = {"out": os.path.join(work, name + ".mp4"), "look": "none", "fps": FPS, "size": [W, H], "lufs": -20,
               "music": {"src": mp, "mute": [[1.2, 1.5]], "fade_out": 0.3, "sfx_level": False},   # the effect at the level written
               "sfx": [{"src": os.path.join(kit, "impact.wav"), "at": 2.5, "gain": 0.002}],
               "clips": [{"src": cnt, "in": 0.0, "out": 1.2}, {"black": 0.3, "why": "hole: test"}, {"src": cnt, "in": 0.0, "out": 2.0}]}
        pth, err = render(edl, name, work, env)
        if not pth:
            check(False, f"hole: {name} renders", err)
            continue
        res[name] = (read_audio(edl["out"]), LOG[name], pth, edl["out"])
    if len(res) == 2:
        a_, log_ = res["hole_steady"][:2]
        rm = lambda z: float(np.sqrt((z ** 2).mean()))
        inside = float(np.abs(a_[int(1.24 * sr):int(1.46 * sr)]).max())
        back = rm(a_[int(1.502 * sr):int(1.512 * sr)]) / rm(a_[int(1.6 * sr):int(1.7 * sr)])
        check(inside < 0.004 and back > 0.8, "hole: silent inside, and the music is at full level from the frame the hole ends",
              f"loudest sample inside {inside:.4f}; first 10 ms after it at {back * 100:.0f}% of the level that follows")
        check("constant offset" in log_ and abs(float(a_.mean())) < 0.002, "sound: a constant offset in the music is taken out and said",
              f"mean of the film's sound {float(a_.mean()):+.4f}")
        a2, log2 = res["hole_hit"][:2]
        pk_hit = float(np.abs(a2[int(1.485 * sr):int(1.5 * sr)]).max())
        pk_after = float(np.abs(a2[int(1.6 * sr):int(1.9 * sr)]).max())
        check("the hit is whole" in log2 and pk_hit > 1.3 * pk_after, "hole: a hit that starts 12 ms before the hole ends is not muted",
              f"peak in the 15 ms before the hole ends {pk_hit:.2f}, steady music after it {pk_after:.2f}")
        code, lines, raw_ = sq(res["hole_hit"][3], "--edl", res["hole_hit"][2])
        check(lines.get("hole", "").startswith(("PASS", "WARN")) and "1.20-1.50" in lines.get("hole", "") and lines.get("effects", "").startswith("WARN")
              and "masked" in lines.get("effects", ""),
              "sound_qc --edl: the hole is measured and an effect far under the music is called masked",
              (lines.get("hole", "")[:70] + " | " + lines.get("effects", "")[:90]) or raw_[-300:])

    # (e) the encode: a keyframe on every cut, no B-frames, and grain that does not step after a cut
    rng = np.random.default_rng(21)
    yy, xx = np.mgrid[0:H, 0:W]
    bases = [70 + 60 * xx / W, 150 - 60 * yy / H, 90 + 40 * ((xx // 96 + yy // 96) % 2)]
    grainy = []
    for k_, b_ in enumerate(bases):
        pth = os.path.join(work, f"grain{k_}.mov")
        make_frames(pth, [np.clip(b_ + rng.normal(0, 3.0, (H, W)), 16, 235).astype(np.uint8) for _ in range(40)])
        grainy.append(pth)
    edl = {"out": os.path.join(work, "enc.mp4"), "look": "none", "fps": FPS, "size": [W, H], "deliver": ["master", "instagram", "youtube"],
           "clips": [{"src": grainy[0], "in": 0.0, "out": 0.74}, {"src": grainy[1], "in": 0.0, "out": 0.14},
                     {"src": grainy[2], "in": 0.0, "out": 0.76}]}
    pth, err = render(edl, "enc", work, env, flags=())
    if not pth:
        check(False, "encode: the three delivery files render", err)
    else:
        cuts_ = [37, 44]
        res = {}
        for nm in ("", ".instagram", ".youtube"):
            f_ = edl["out"][:-4] + nm + ".mp4"
            r = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "frame=pict_type", "-of", "csv=p=0", f_], text=True)
            types = [t_.strip().strip(",") for t_ in r.stdout.split("\n") if t_.strip()]
            fr_ = read_frames(f_)
            c_ = fr_[:, 1:-1, 1:-1]
            m_ = sum(np.roll(np.roll(fr_, dy, 1), dx, 2) for dy in (-1, 0, 1) for dx in (-1, 0, 1))[:, 1:-1, 1:-1] / 9
            hfv = (c_ - m_).std((1, 2))
            res[nm or ".master"] = (types, hfv)
        ok = all(len(t_) > 44 and t_[37] == "I" and t_[44] == "I" and "B" not in t_ for t_, _ in res.values())
        check(ok, "encode: every delivery file has a keyframe on the first frame of each shot and no B-frames",
              "; ".join(f"{k_[1:]} cut frames {t_[37] if len(t_) > 44 else '?'}{t_[44] if len(t_) > 44 else '?'}, B-frames {t_.count('B')}" for k_, (t_, _) in res.items()))
        tm, hm = res[".master"]
        steps = [abs(hm[c_] / np.median(hm[c_ + 2:c_ + 7 if c_ == 37 else c_ + 14]) - 1) for c_ in cuts_]
        pfr = np.array([hm[k_] for k_ in range(50, len(hm) - 2) if tm[k_] == "P"])
        check(max(steps) < 0.06 and pfr.std() / pfr.mean() < 0.02,
              "encode: in the master, grain on the first frame of a shot is within 6% of the frames after it, and steady between cuts",
              f"step at the two cuts {steps[0] * 100:.1f}% and {steps[1] * 100:.1f}%; frame-to-frame spread {100 * pfr.std() / pfr.mean():.2f}%")
        tex16 = os.path.join(work, "tex16.mov")
        make_texture(tex16)
        m_ = re.search(r"grain on flat areas measures ([\d.]+) code levels: encoded with (\S+)", LOG["enc"])
        e2 = {"out": os.path.join(work, "enc_clean.mp4"), "look": "none", "fps": FPS, "size": [W, H], "clips": [{"src": tex16, "in": 0.0, "out": 0.4}]}
        p2, err2 = render(e2, "enc_clean", work, env, flags=())
        check(bool(m_) and 2.0 < float(m_.group(1)) < 3.6 and bool(p2) and "encode:" not in LOG.get("enc_clean", "encode:"),
              "encode: a grainy film is measured and takes the preset's grain options, a clean one does not",
              (f"{m_.group(1)} code levels, {m_.group(2)}" if m_ else "no encode note") + "; the clean test film has no such note")

    # (d) slow motion: doubled frames, optical-flow in-betweens, and a file whose 50 fps is not real
    rng = np.random.default_rng(11)
    bg = np.full((H, W), 70, np.uint8)
    sq_tex = rng.integers(110, 230, (10, 10)).astype(np.uint8).repeat(16, 0).repeat(16, 1)
    frs = []
    for k in range(60):
        f = bg.copy()
        x0 = 100 + 6 * k
        f[190:350, x0:x0 + 160] = sq_tex
        frs.append(f)
    mv = os.path.join(work, "move50.mov"); make_frames(mv, frs)
    dbl = os.path.join(work, "doubled50.mov"); make_frames(dbl, [frs[k // 2 * 2] for k in range(60)])
    outs = {}
    for name, extra in (("slow_plain", {}), ("slow_flow", {"fps_mode": "flow"})):
        edl = {"out": os.path.join(work, name + ".mp4"), "look": "none", "fps": FPS, "size": [W, H],
               "clips": [dict({"src": mv, "in": 0.2, "out": 0.7, "speed": 0.5, "why": "slow: test"}, **extra)]}
        pth, err = render(edl, name, work, env)
        if not pth:
            check(False, f"slow motion: {name} renders", err)
            continue
        fr_ = read_frames(edl["out"])
        d_ = np.abs(np.diff(fr_, axis=0)).mean((1, 2))
        r = run([sys.executable, R, pth, "--check"], text=True, env=env)
        outs[name] = (d_, r.stdout)
    if len(outs) == 2:
        dp, cp = outs["slow_plain"]
        df, cf_ = outs["slow_flow"]
        still_p, still_f = float((dp < 0.3 * dp.max()).mean()), float((df[2:-2] < 0.3 * df.max()).mean())
        check(still_p > 0.4 and still_f < 0.1, "slow motion: \"fps_mode\": \"flow\" gives a new picture on every frame where plain 0.5x shows each twice",
              f"frames equal to the one before: {still_p * 100:.0f}% plain, {still_f * 100:.0f}% with flow")
        check("torn blocks" in cp and ("Best here" in cp) and "torn blocks" in cf_
              and ("Best here: set the film" not in cp or "whole film" in cp), "slow motion: --check measures optical flow on the clip and says which option is best",
              next((l_[:150] for l_ in cp.split("\n") if "slow motion" in l_), cp[-200:]))
    edl = {"out": os.path.join(work, "slow_dbl.mp4"), "look": "none", "fps": FPS, "size": [W, H],
           "clips": [{"src": dbl, "in": 0.2, "out": 0.7, "speed": 0.5, "why": "slow: test"}]}
    pth = os.path.join(work, "slow_dbl.json"); json.dump(edl, open(pth, "w"))
    r = run([sys.executable, R, pth, "--check"], text=True, env=env)
    check("every picture twice" in r.stdout, "slow motion: a 50 fps file that holds 25 fps pictures is found out at --check",
          next((l_[:150] for l_ in r.stdout.split("\n") if "every picture twice" in l_), r.stdout[-200:]))
