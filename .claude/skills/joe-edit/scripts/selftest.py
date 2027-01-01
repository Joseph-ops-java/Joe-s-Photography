#!/usr/bin/env python3
"""selftest.py [--keep] [--part 16|17] — regression tests for render.py on synthetic footage (no LUT pack, no real clips needed).

  1. chain   five clips joined by four dissolves: every clip must show the source frames the edit list names
             (a frame-counter source; a chained transition once slipped each later clip by half a transition)
  2. sync    a flash frame with a click, played at 1x, 0.5x and 2x with its own sound: the click must sit on
             the flash (the time-stretch once made the sound lead by 50-170 ms)
  3. length  picture and sound of each test film are the same length
  4. grade   the look's texture keys act and stay inside the limits: grain still moves a flat area in the master,
             the vignette darkens the corners, halation brightens the surround of a light, nothing passes 250, and
             all three switch off through an edit's "looks" override (rendered without a LUT)
  5. plan    a burst, a black-frame strobe run and the sign-off card get exactly the frames the edit list names
  6. flashes flashes.py finds the one blown-out frame of the sync source
  7. review  review.py builds its page from that edit with and without --sections / --rules (rules_check.py --json)
  8. faces   a dark face in a bright room is lifted around the face only (a dark patch far from it rises less),
             and a face a few levels above a matte black does not come out darker than it went in
  9. cuts    cuts.py finds two hard cuts between dark shots; selects.py --cuts stores them
 10. rules   a slowed 2-6 s clip counts as the slow passage; a "hole:" black before the drop passes
 11. paths   a relative "out" and "sfx_dir" resolve beside the edit list from another working directory;
             misspelt look keys are refused; nat on a ramped clip warns at --check
 12. sound   "guide": true leaves the music out (qc.py --guide passes, plain qc.py fails on loudness);
             captions read an utterances-only transcript and a hand-typed word list
 13. fixes   a guide film with a spoken clip is levelled to -14 on its own and called a picture lock; a draft is
             written as <name>.draft.mp4 (checked on every draft above); a face already bright is not lifted to
             the target; caption phrases break at a pause, a new speaker and "break"; probe.sh --dense tiles
             show the frame at their label; cuts.py --plan matches a film to its edit list; title "y",
             "face": false, "subs_in_picture" and the mixed 50/60 fps advice pass --check
 14. photos  a still is a clip: hold, push, punch, a burst of stills and a portrait photo get the frames the edit
             names; the push moves by the planned sub-pixel step on EVERY frame (measured by phase correlation: a
             repeated frame or a whole-pixel stagger fails), the punch jumps on its frame, the portrait is shown
             whole and unstretched on a blurred fill; speed on a photo and move on video are refused;
             rules_check.py counts the punch; selects.py ranks the photos
 15. picture a dark face is lifted over grade.face_floor through a soft window (black, the same dark elsewhere and
             the window's edge are measured); the levels table has a row for every burst entry, split panel and
             grid cell and reads a face on a clip marked "face": false; picture.edge_scan finds a black bar and a
             corner wedge and passes a vignette, render.py warns of a bar and qc.py lists it; the pre-grade test
             scales the look for a matte black, says so at --check and obeys "pregrade"; a punch keeps the
             "subject" box and an asked amount that cuts it is warned about; a split panel keeps its photo's face
             and says when faces cannot fit; face tracks, photo series, same-person groups and the spread order
 16. finish  sound_qc.py finds a click, clipping, out-of-phase channels, an offset, a dead stop, a bass-only
             opening and a drop that does not jump, and passes a clean track; the end card pops after a loud ending
             and fades up after a quiet one, fades out, obeys "signoff_in"/"signoff_out" and shows a "signoff_clip"
             (image or video, its sound levelled); a hole is silent, the music is whole on the frame it ends and a
             hit just before that frame is kept; an offset in the music is removed; every delivery file has a
             keyframe on each cut, no B-frames and steady grain; "fps_mode": "flow" makes new frames, --check
             names the best slow-motion option and finds a file whose 50 fps is doubled frames
 17. docs    SKILL.md, rules.md and reference.md against the code: every edit-list key, move, fx, transition and
             title animation is in reference.md; every script and render.py flag is in SKILL.md; every reference
             section SKILL.md points to exists; the description still triggers and the file stays short; the
             numbers quoted are style.json's; the known limits are stated and no scratch path is written down
 18. faults  defects found by checking the finished films (a fake face detector stands in for the model): a face
             is looked for every 0.25 s however long the clip, the lift stays on a swaying face and levels reads it
             where it is; the local lift is a capped gain, held back where the surroundings would glow, halved and
             warned about on a box the detector never confirms; a whole picture brightened for a tiny face box is
             warned about; photo grain survives "pregrade"; half speed at 50 fps keeps the film's rate, flow at
             speed 1 and untestable flow are said; sound_qc.py finds clicks in loud music, short dead spots, flat
             tops, a dead channel, a short phase flip and (with --edl) a splice; qc.py warns on a letterbox of any
             depth; review.py leaves no temp folder and hides labels that do not fit; cuts.py --tile; a camera
             tag halves the pre-grade evidence; a photo move that cuts a "faces" box, a "subject" that does
             nothing and an end-card tag that is cut or never shown are all said; selects.py lists every photo

Run it after any change to a script: `python3 scripts/selftest.py`. Exit 0 = all passed. Takes three to four minutes.
--keep leaves the work folder (printed) for inspection. `--part 16`, `--part 17` or `--part 18` runs only that
section (17 takes seconds: run it after editing a document)."""
import json, os, re, shutil, subprocess, sys, tempfile
try:
    import numpy as np
except ImportError:
    sys.exit("selftest.py: needs numpy (python3 -m pip install numpy)")

HERE = os.path.dirname(os.path.abspath(__file__))
R = os.path.join(HERE, "render.py")
W, H, FPS, BAR = 960, 540, 50, 8


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, **kw)


def make_counter(path, n=120):
    """n frames at 50 fps; frame k is black with a white bar at x = 8k (so the bar's position is the frame number)."""
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest", "-c:v", "libx264",
                          "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", path],
                         stdin=subprocess.PIPE)
    for k in range(n):
        f = np.zeros((H, W), np.uint8)
        f[:, k * BAR:(k + 1) * BAR] = 255
        p.stdin.write(f.tobytes())
    p.stdin.close()
    p.wait()


def make_sync(path, at=2.0, dur=5.0):
    """Grey picture with one white frame at `at`, and a 2 ms click at the same instant."""
    n, k = int(dur * FPS), int(round(at * FPS))
    a = np.zeros(int(dur * 48000), np.float32)
    i = int(at * 48000)
    a[i:i + 96] = 0.8 * np.sin(2 * np.pi * 1000 * np.arange(96) / 48000)
    wav = path + ".f32"
    a.tofile(wav)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-f", "f32le", "-ar", "48000", "-ac", "1", "-i", wav, "-c:v", "libx264", "-preset",
                          "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", "-ac", "2", path],
                         stdin=subprocess.PIPE)
    for j in range(n):
        p.stdin.write(np.full((H, W), 235 if j == k else 60, np.uint8).tobytes())
    p.stdin.close()
    p.wait()
    os.remove(wav)


def make_texture(path, dur=1.0):
    """Mid-grey picture with a black block bottom left and a white block in the centre (a 'light')."""
    f = np.full((H, W), 90, np.uint8)
    f[H - 120:, :160] = 16
    f[H // 2 - 60:H // 2 + 60, W // 2 - 60:W // 2 + 60] = 235
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest", "-c:v", "libx264",
                          "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", path],
                         stdin=subprocess.PIPE)
    for _ in range(int(dur * FPS)):
        p.stdin.write(f.tobytes())
    p.stdin.close()
    p.wait()


def make_frames(path, frames):
    """A clip from a list of grey frames (H x W uint8, limited-range luma), with silent sound."""
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest", "-c:v", "libx264",
                          "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", path],
                         stdin=subprocess.PIPE)
    for f in frames:
        p.stdin.write(f.tobytes())
    p.stdin.close()
    p.wait()


def read_full(film, lo=5, hi=25):
    """Frames lo..hi of a film as full-range luma (0-255), averaged."""
    raw = run(["ffmpeg", "-v", "error", "-i", film, "-vf", "scale=in_range=tv:out_range=pc,format=gray", "-f", "rawvideo", "-"]).stdout
    h = len(raw) // (W * H)
    return np.frombuffer(raw[:h * W * H], np.uint8).reshape(h, H, W).astype(float)[lo:hi].mean(0) if h else None


LOG = {}                 # name -> what render.py printed
KEPT = []                # non-empty: leave the work folder


def render(edl, name, work, env, flags=("--draft",)):
    path = os.path.join(work, name + ".json")
    json.dump(edl, open(path, "w"))
    r = run([sys.executable, R, path, "--no-cache", *flags], text=True, env=env)
    if "--draft" in flags:                               # a draft is written as <name>.draft.mp4, never as "out"
        d = os.path.splitext(edl["out"])[0] + ".draft.mp4"
        if r.returncode or not os.path.exists(d) or os.path.exists(edl["out"]):
            return None, "no <name>.draft.mp4, or a draft under the deliverable's name: " + (r.stderr or r.stdout)[-500:]
        os.replace(d, edl["out"])
    if r.returncode or not os.path.exists(edl["out"]):
        return None, (r.stderr or r.stdout)[-600:]
    LOG[name] = r.stdout
    return path, ""


def lengths(film):
    out = {}
    for s in ("v:0", "a:0"):
        r = run(["ffprobe", "-v", "error", "-select_streams", s, "-show_entries", "stream=duration", "-of", "csv=p=0", film], text=True)
        out[s[0]] = float(r.stdout.strip().split("\n")[0] or 0)
    return out


def write_wav(path, x, sr=48000):
    """x: float array (n,) or (n, 2) in -1..1, written as 16-bit PCM."""
    import wave
    x = np.asarray(x, np.float32)
    if x.ndim == 1:
        x = np.stack([x, x], 1)
    w = wave.open(path, "wb")
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr)
    w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    w.close()


def test_music(dur=8.0, loud_from=3.0, loud_to=None, sr=48000, seed=3):
    """A stand-in track: a quiet 100 Hz hum, then a hit (80 ms of decaying noise over a 60 Hz note) every half
    second from loud_from to loud_to, and a half-second fade at the end."""
    rng = np.random.default_rng(seed)
    n = int(dur * sr)
    t = np.arange(n) / sr
    x = 0.04 * np.sin(2 * np.pi * 100 * t)
    loud_to = dur if loud_to is None else loud_to
    k = int(0.08 * sr)
    hit = rng.standard_normal(k) * np.exp(-np.arange(k) / (0.02 * sr)) * 0.45
    for b in np.arange(loud_from, loud_to - 0.1, 0.5):
        i = int(round(b * sr))
        x[i:i + k] += hit[:max(min(k, n - i), 0)]
        j = min(i + int(0.4 * sr), n)
        x[i:j] += 0.2 * np.sin(2 * np.pi * 60 * (t[i:j] - t[i])) * np.linspace(1, 0.3, j - i)
    f = int(0.5 * sr)
    x[-f:] *= np.linspace(1, 0, f)
    return x.astype(np.float32)


def read_audio(film, sr=48000):
    raw = run(["ffmpeg", "-v", "error", "-i", film, "-vn", "-f", "f32le", "-ar", str(sr), "-ac", "2", "-"]).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2)


def read_frames(film):
    raw = run(["ffmpeg", "-v", "error", "-i", film, "-vf", "scale=in_range=tv:out_range=pc,format=gray", "-f", "rawvideo", "-"]).stdout
    r = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", film], text=True)
    w, h = (int(v) for v in r.stdout.strip().split("\n")[0].split(",")[:2])
    return np.frombuffer(raw[:len(raw) // (w * h) * w * h], np.uint8).reshape(-1, h, w).astype(float)


def part16(work, env, check, cnt, tex):
    """Encode, slow motion, end card and sound checks."""
    SQ = os.path.join(HERE, "sound_qc.py")
    sr = 48000

    def sq(path, *more):
        r = run([sys.executable, SQ, path, *more], text=True, env=env)
        return r.returncode, {l_.split()[1]: l_ for l_ in r.stdout.split("\n") if l_[:4] in ("PASS", "WARN", "FAIL", "NOTE")}, r.stdout + r.stderr

    # (a) sound_qc.py on sound files with one known fault each
    good = test_music()
    cases = {"good": good}
    x = good.copy(); x[int(5.33 * sr)] += 0.6; cases["click"] = x
    cases["clip"] = np.clip(good * 6, -1, 1)
    cases["phase"] = np.stack([good, -good], 1)
    cases["dc"] = good + 0.02
    x = test_music(); x[-int(0.5 * sr):] = test_music(dur=8.5)[-int(1.0 * sr):-int(0.5 * sr)]; cases["dead"] = x
    cases["flat"] = test_music(loud_from=0.0)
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
    loud = os.path.join(work, "m_loud.wav"); write_wav(loud, test_music(dur=6.0, loud_from=0.0))
    quiet = os.path.join(work, "m_quiet.wav"); write_wav(quiet, test_music(dur=6.0, loud_from=0.0, loud_to=1.0))
    tag_png = os.path.join(work, "tag.png")
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x30C040:s=300x120", "-frames:v", "1", tag_png])
    tag_mov = os.path.join(work, "tag.mov")
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=0xC03030:s={W}x{H}:r={FPS}:d=0.6", "-f", "lavfi", "-i",
         "sine=f=1000:sample_rate=48000:d=0.6", "-af", "volume=18dB,alimiter=limit=0.99", "-ac", "2", "-c:v", "libx264", "-preset",
         "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", tag_mov])
    kit = os.path.join(work, "kit16"); os.makedirs(kit, exist_ok=True)
    imp = test_music(dur=0.5, loud_from=0.0)[:int(0.3 * sr)]
    write_wav(os.path.join(kit, "impact.wav"), imp)
    cards = {}
    for name, mus, extra in (("card_loud", loud, {}), ("card_quiet", quiet, {}), ("card_forced", quiet, {"signoff_in": "pop", "signoff_out": 0}),
                             ("card_png", quiet, {"signoff_clip": tag_png}), ("card_mov", loud, {"signoff_clip": {"src": tag_mov}})):
        edl = {"out": os.path.join(work, name + ".mp4"), "look": "none", "fps": FPS, "size": [W, H], "sfx_dir": kit,
               "music": {"src": mus}, "clips": [{"src": cnt, "in": 0.0, "out": 2.0},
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
        check(fl[c0].mean() > 150 and "white pop" in ll and "impact" in ll, "end card: after a loud ending it opens on the white pop",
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
               "music": {"src": mp, "mute": [[1.2, 1.5]], "fade_out": 0.3},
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


def part17(check):
    """The three documents against the code: a session that has never seen the skill works from them alone."""
    root = os.path.dirname(HERE)
    doc = {n: open(os.path.join(root, n), encoding="utf-8").read() for n in ("SKILL.md", "rules.md", "reference.md")}
    sys.path.insert(0, HERE)
    import render as rd
    style = json.load(open(os.path.join(root, "style.json")))
    music = ["src", "start", "at", "gain", "fade_in", "fade_out", "duck", "sfx_duck", "mute", "filter_until",
             "filter_hz", "tape_stop", "guide"]
    src = open(os.path.join(HERE, "render.py"), encoding="utf-8").read()
    gone = [k for k in music if f'"{k}"' not in src]
    keys = sorted(set(rd.TOP_KEYS) | set(rd.CLIP_KEYS) | set(rd.SUB_KEYS) | set(music) | set(rd.MOVES) | set(rd.FX)
                  | set(rd.TRANS) | set(rd.ANIMS)
                  | {"signoff", "signoff_in", "signoff_out", "signoff_clip", "burst", "frames", "flash", "split", "grid",
                     "dur", "stagger", "bleed", "black", "bars", "snap", "in_min", "out_max"})
    miss = [k for k in keys if f"`{k}`" not in doc["reference.md"] and f'"{k}"' not in doc["reference.md"]
            and not re.search(r"`[^`\n]*\b%s\b[^`\n]*`" % re.escape(k), doc["reference.md"])]
    check(not miss and not gone, "docs: reference.md names every edit-list key, move, fx, transition and title animation the renderer takes",
          f"{len(keys)} names" + (f"; missing {miss}" if miss else "") + (f"; not in render.py any more {gone}" if gone else ""))
    scripts = sorted(f for f in os.listdir(HERE) if f.endswith((".py", ".sh", ".js")))
    miss = [f for f in scripts if f not in doc["SKILL.md"]]
    flags = sorted(set(re.findall(r'"(--[a-z-]+)"', re.search(r"known = \{[^}]*\}", src).group(0))))
    mflag = [f for f in flags if f not in doc["SKILL.md"]]
    check(not miss and not mflag and len(flags) >= 7, "docs: SKILL.md names every script and every render.py flag",
          f"{len(scripts)} scripts, {len(flags)} flags" + (f"; missing {miss + mflag}" if miss or mflag else ""))
    cited = sorted({int(n) for n in re.findall(r"reference\.md (\d+)", doc["SKILL.md"])}
                   | {int(n) for a, b in re.findall(r"reference\.md (\d+) and (\d+)", doc["SKILL.md"]) for n in (a, b)})
    have = {int(n) for n in re.findall(r"^## (\d+)\. ", doc["reference.md"], re.M)}
    check(cited and set(cited) <= have, "docs: every reference.md section SKILL.md points to exists",
          f"cited {cited}, sections {sorted(have)}")
    head = doc["SKILL.md"].split("---")[1]
    words = len(doc["SKILL.md"].split())
    trig = ["edit", "reel", "recut", "photo film", "grade"]
    check(all(t in head.lower() for t in trig) and words <= 3700,
          "docs: SKILL.md's description triggers on edit, reel, recut, photo film and grade, and the file stays short",
          f"{words} words (limit 3700)")
    g = style["grade"]
    nums = [("face floor", f"floor of {g['face_floor']}", "SKILL.md"), ("face floor", f"`grade.face_floor`", "rules.md"),
            ("lift aim", f"under {g['face_floor_aim']}", "SKILL.md"), ("lift aim", f"under {g['face_floor_aim']} (`grade.face_floor_aim`)", "rules.md"),
            ("filter_hz", "default 900", "SKILL.md"), ("filter_hz", "default 900", "rules.md"), ("filter_hz", "| 900 |", "reference.md"),
            ("lufs", f"{style['delivery']['lufs']} LUFS", "SKILL.md")]
    nums += [("preset " + p, f"`{p}`", "reference.md") for p in style["delivery"]["presets"]]
    nums += [("look " + k, f"`{k}`", "reference.md") for k in style["looks"]]
    for lk in ("club", "room", "street"):
        v = style["looks"][lk]
        row = re.search(r"^\| `%s` \|[^|]*\|(.*)$" % lk, doc["reference.md"], re.M)
        got = [float(x) for x in re.findall(r"[0-9.]+", row.group(1))] if row else []
        want = [v["strength"], v["saturation"], v["face_target"], v["halation"]["threshold"], v["halation"]["opacity"], v["sharpen"]]
        if got != [float(x) for x in want]:
            nums.append((f"{lk} row {got} against style.json {want}", "\0", "reference.md"))
    for p, v in style["delivery"]["presets"].items():
        nums.append((f"{p} crf", f"crf {v['crf']}", "reference.md"))
    bad = [f"{w} ({t!r} not in {d})" for w, t, d in nums if t not in doc[d]]
    check(not bad and 'get("filter_hz", 900)' in src, "docs: the numbers quoted (face floor, lift aim, filter_hz, looks, presets) are style.json's and the code's",
          f"{len(nums)} checked" + ("; " + "; ".join(bad) if bad else ""))
    ph = doc["SKILL.md"].split("## Photo films")[1].split("\n## ")[0]
    check('"pregrade": true' in ph and "face lifts" in ph and "--sheet" in doc["SKILL.md"] and "--sheet" in open(os.path.join(HERE, "cuts.py")).read(),
          "docs: SKILL.md sends already-edited photos to \"pregrade\": true (not \"look\": \"none\", which stops the face lifts) and names cuts.py --sheet")
    leak = [n for n, t in doc.items() if re.search(r"/tmp/|drive\.google|scratchpad/", t)]
    check(not leak and "Known limits" in doc["SKILL.md"] and all(m in doc["SKILL.md"] for m in
          ("cannot be used", "link-shared", "stand-in", "graded exports", "watch or hear")),
          "docs: SKILL.md states its known limits, and no document holds a scratch path or a Drive address",
          f"leaks in {leak}" if leak else "")


FAKEDET = r'''
import json, sys
import numpy as np
sys.path.insert(0, sys.argv[1])
import render as Rm, faces, picture as pic
MODE = sys.argv[2]


class Fake:
    """Stands in for the face model: the dark head of the test clip in its bright room (the bottom quarter of the
    frame, where the black patch sits, is left out). MODE "blind" finds nothing."""
    ok, why = True, ""

    def all(self, rgb, thr=0.75):
        y = rgb.astype(np.float32).mean(-1)
        h, w = y.shape
        m = (y > 20) & (y < 110)
        m[int(0.75 * h):] = False
        if MODE == "blind" or m.sum() < 40:
            return []
        ys, xs = np.where(m)
        return [([xs.min() / w, ys.min() / h, (xs.max() + 1) / w, (ys.max() + 1) / h], 0.95)]

    def best(self, rgb, thr=0.75):
        f = self.all(rgb, thr)
        return f[0] if f else None


Rm.Render._det = (faces, Fake())
if MODE in ("tracks", "expo"):
    p = sys.argv[3]
    if MODE == "expo":
        Rm.STYLE["grade"]["halo_max"] = float(sys.argv[4])
        pic.SPOT["feather"] = float(sys.argv[5])
    r = Rm.Render(json.load(open(p)), p, no_luts=True)
    r.mode = "check"; r.validate(); r.choose_format(); r.build_timeline()
    c = r.edl["clips"][0]
    if MODE == "tracks":
        print(json.dumps(r.face_tracks(c)))
    else:
        info = r.exposure(c, "club")[4]
        print(json.dumps([{k: s_.get(k) for k in ("from", "to", "w", "held", "ring")} for s_ in info["spots"]]))
else:
    sys.argv = ["render.py"] + sys.argv[3:]
    Rm.main()
'''


def part18(work, env, check, cnt):
    """What the verifiers found: a face followed through a long clip, the halo limit, the checks that passed
    faults (sound, letterbox), slow-motion advice, and warnings that were missing."""
    sys.path.insert(0, HERE)
    import picture as pic
    sr = 48000
    plain = {"club": {"grain": 0, "vignette": 0, "halation": {"opacity": 0}, "denoise": "", "deband": False}}
    fake = os.path.join(work, "fakedet.py")
    open(fake, "w").write(FAKEDET)

    def fk(mode, *args):
        return run([sys.executable, fake, HERE, mode, *args], text=True, env=env)

    # (a) a face that sways through a 6 s clip: the detector looks every quarter second however long the clip is,
    # each sighting carries the time of its own frame, and the window is on the face on every frame of the film
    def head_x(t):
        return 480 + 200 * np.sin(2 * np.pi * t / 2.0)
    frs = []
    for k in range(6 * FPS + 4):
        f = np.full((H, W), 170, np.uint8)
        f[H - 120:, :160] = 16                              # a real black, so the head is not taken for the frame's black
        x0 = int(round(head_x(k / FPS))) - 60
        f[150:310, x0:x0 + 120] = 48
        frs.append(f)
    sway = os.path.join(work, "sway50.mov")
    make_frames(sway, frs)
    fb = [420 / W, 150 / H, 540 / W, 310 / H]
    ids = pic.sighting_frames(8.0, 50)
    check(len(ids) == 32 and max(np.diff(ids)) <= 13 and len(pic.sighting_frames(0.2, 50)) == 1 and len(pic.sighting_frames(0.5, 50)) == 3,
          "faces: the detector looks every quarter second however long the clip is (an 8 s hold: 32 looks, not 12)",
          f"{len(ids)} looks in 8 s, widest gap {max(np.diff(ids)) / 50:.2f} s")
    e_ = {"out": os.path.join(work, "sway.mp4"), "look": "club", "looks": plain, "fps": FPS, "size": [W, H], "pregrade": False,
          "clips": [{"src": sway, "in": 0, "out": 6.0, "face": fb, "faces": False}]}
    pth = os.path.join(work, "sway.json")
    json.dump(e_, open(pth, "w"))
    r = fk("tracks", pth)
    try:
        tr = json.loads(r.stdout.strip().split("\n")[-1])[0]
        err_s = max(abs((b[0] + b[2]) / 2 * W - head_x(t)) for t, b in zip(tr["t"], tr["box"]))
        err_t = max(abs((lambda b: (b[0] + b[2]) / 2 * W)(pic.track_box(tr, k / FPS)) - head_x(k / FPS)) for k in range(5, 295))
        check(len(tr["t"]) >= 23 and err_s < 6 and err_t < 12,
              "faces: each sighting sits on the face at its own time and the track between sightings stays on it",
              f"{len(tr['t'])} sightings in 6 s; off the face by {err_s:.1f} px at the sightings, {err_t:.1f} px at worst in between "
              "(the face is 120 px wide and moves 628 px a second at most)")
    except (ValueError, IndexError, KeyError) as ex:
        check(False, "faces: a face is followed through a 6 s clip", f"{type(ex).__name__}: {(r.stdout + r.stderr)[-300:]}")
    films = {}
    for nm, face in (("sway_on", fb), ("sway_off", False)):
        e2 = dict(e_, out=os.path.join(work, nm + ".mp4"), clips=[dict(e_["clips"][0], face=face)])
        p2 = os.path.join(work, nm + ".json")
        json.dump(e2, open(p2, "w"))
        r = fk("film", p2, "--no-cache", "--no-luts", "--draft")
        d_ = os.path.join(work, nm + ".draft.mp4")
        films[nm] = read_frames(d_) if os.path.exists(d_) else None
        LOG[nm] = r.stdout + r.stderr
    if films["sway_on"] is None or films["sway_off"] is None:
        check(False, "faces: the swaying-face film renders", LOG["sway_on"][-300:] + LOG["sway_off"][-300:])
    else:
        on, of = films["sway_on"], films["sway_off"]
        n = min(len(on), len(of))
        sy, sx = on.shape[1] / H, on.shape[2] / W
        gain = []
        for k in range(5, n - 5):
            cx = head_x(k / FPS) * sx
            a, b = int(cx - 40 * sx), int(cx + 40 * sx)
            gain.append(float(np.median(on[k, int(170 * sy):int(290 * sy), a:b]) - np.median(of[k, int(170 * sy):int(290 * sy), a:b])))
        gain = np.array(gain)
        check(np.median(gain) >= 8 and gain.min() >= 0.6 * np.median(gain),
              "faces: the lift is on the swaying face on every frame of a 6 s clip",
              f"face lifted by {np.median(gain):.0f} levels (median of {len(gain)} frames), {gain.min():.0f} on the worst frame")
        lv = fk("film", os.path.join(work, "sway_on.json"), os.path.join(work, "sway_on.draft.mp4"), "--levels").stdout
        row = next((l_ for l_ in lv.split("\n") if l_.strip().startswith("clips[0]")), "")
        m_ = re.search(r"(\d+\.\d+)s.*face (\d+)", row)
        if m_:
            k = int(round(float(m_.group(1)) * FPS))
            cx = head_x(k / FPS) * sx
            true = float(np.median(on[min(k, n - 1), int(170 * sy):int(290 * sy), int(cx - 40 * sx):int(cx + 40 * sx)]))
            check(abs(float(m_.group(2)) - true) <= 6, "levels: the face is read where it is on that frame, not in the clip's fixed box",
                  f"levels reads {m_.group(2)} at {m_.group(1)} s; the face there measures {true:.0f}, the room 170")
        else:
            check(False, "levels: a row with the face of the swaying clip", lv[-300:])
    # (b) the local lift: a gain with a ceiling, black and bright pinned; a glow round the face is held back;
    # a listed box the detector never sees gets half and is named
    v = np.linspace(0, 1, 1001)
    g_ = pic.spot_curve(v) / np.maximum(v, 1e-6)
    check(g_.max() <= pic.SPOT["gain"] + 1e-3 and g_.max() > 1.3 and abs(pic.spot_curve(np.array([0.015]))[0] - 0.015) < 1e-4
          and abs(pic.spot_curve(np.array([0.95]))[0] - 0.95) < 1e-4 and np.all(np.diff(pic.spot_curve(v)) >= -1e-6),
          "local lift: an exposure gain with a ceiling; black and highlights are not touched and the curve never folds",
          f"largest gain x{g_.max():.2f} (ceiling x{pic.SPOT['gain']:g})")
    dim = np.full((H, W), 170, np.uint8)
    dim[40:400, 60:460] = 48
    dim[H - 120:, :160] = 16
    srcD = os.path.join(work, "dim18.mov")
    make_frames(srcD, [dim] * 40)
    fbd = [200 / W, 150 / H, 320 / W, 330 / H]
    eD = {"out": os.path.join(work, "halo.mp4"), "look": "club", "looks": plain, "fps": FPS, "size": [W, H], "pregrade": False,
          "clips": [{"src": srcD, "in": 0, "out": 0.6, "face": False, "faces": [fbd]}]}
    pD = os.path.join(work, "halo.json")
    json.dump(eD, open(pD, "w"))
    try:
        free = json.loads(fk("expo", pD, "0", "2.5").stdout.strip().split("\n")[-1])[0]
        held = json.loads(fk("expo", pD, "2", "2.5").stdout.strip().split("\n")[-1])[0]
        check(free["ring"] > 3 and not free["held"] and held["held"] and held["ring"] <= 3 and held["w"] < free["w"],
              "local lift: where the surroundings of a face would glow, the lift is held back to grade.halo_max",
              f"with a wide soft window the surroundings rise {free['ring']} levels; limited to 2 they rise {held['ring']} "
              f"(strength {free['w']:.2f} -> {held['w']:.2f})")
    except (ValueError, IndexError, KeyError, TypeError) as ex:
        check(False, "local lift: the halo limit can be measured", type(ex).__name__)
    eU = dict(eD, out=os.path.join(work, "unseen.mp4"), clips=[{"src": srcD, "in": 0, "out": 0.6, "face": False, "faces": [fbd]}])
    pU = os.path.join(work, "unseen.json")
    json.dump(eU, open(pU, "w"))
    r = fk("blind", pU, "--no-cache", "--no-luts", "--draft")
    check("the detector never finds a face in the listed box" in r.stdout + r.stderr and "box not confirmed" in r.stdout + r.stderr,
          "faces: a listed box the detector never sees is named and lifted at half strength",
          next((l_[:160] for l_ in (r.stdout + r.stderr).split("\n") if "never finds" in l_), (r.stdout + r.stderr)[-200:]))
    # a tiny "face" box that brightens the whole photo is said
    ph = np.full((720, 1080), 70, np.uint8)
    ph[300:350, 500:540] = 40
    ph[560:, :200] = 16
    pth_ph = os.path.join(work, "tiny.png")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "1080x720", "-i", "-", "-frames:v", "1", pth_ph],
                   input=ph.tobytes())
    eT = {"out": os.path.join(work, "tiny.mp4"), "look": "club", "looks": plain, "fps": 25, "size": [1080, 720], "pregrade": False,
          "clips": [{"src": pth_ph, "in": 0, "out": 0.6, "keep": False, "face": [500 / 1080, 300 / 720, 540 / 1080, 350 / 720], "faces": False}]}
    pT, err = render(eT, "tiny", work, env, flags=("--no-luts", "--draft"))
    check(bool(pT) and "the whole picture is brightened" in LOG.get("tiny", ""),
          "exposure: a whole photo brightened for a tiny \"face\" box is said, with the way out (\"faces\" and \"face\": false)",
          next((l_[:170] for l_ in LOG.get("tiny", err).split("\n") if "whole picture" in l_), LOG.get("tiny", err)[-200:]))
    # (c) grain on a photo whose look is scaled down: still alive (a held photo must not freeze)
    flat = np.full((720, 1080), 110, np.uint8)
    flat[680:, :40] = 16
    pth_fl = os.path.join(work, "flat.png")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "1080x720", "-i", "-", "-frames:v", "1", pth_fl],
                   input=flat.tobytes())
    mv = {}
    for nm, pg in (("gr_full", False), ("gr_pre", True)):
        eG = {"out": os.path.join(work, nm + ".mp4"), "look": "club", "fps": 25, "size": [1080, 720], "pregrade": pg,
              "looks": {"club": {"vignette": 0, "halation": {"opacity": 0}, "denoise": "", "deband": False}},
              "clips": [{"src": pth_fl, "in": 0, "out": 0.6, "keep": False, "face": False, "faces": False}]}
        pG, err = render(eG, nm, work, env, flags=("--no-luts",))
        if pG:
            fr_ = read_frames(eG["out"])[:, 200:500, 300:800]
            mv[nm] = float(np.abs(np.diff(fr_, axis=0)).mean())
    check(len(mv) == 2 and mv["gr_pre"] > 0.6 * mv["gr_full"] > 0.05,
          "photos: grain keeps moving on a held photo whose look is scaled down (\"pregrade\": true)",
          f"frame-to-frame change on a flat area: {mv.get('gr_full', 0):.2f} at the full look, {mv.get('gr_pre', 0):.2f} with pregrade true")
    # (d) slow-motion advice: half speed of 50 fps footage in a 50 fps film is kept (not a 25 fps film); flow where it
    # does nothing, and flow that cannot be tested, are said
    def chk(name, clip):
        e = {"out": os.path.join(work, name + ".mp4"), "look": "none", "fps": FPS, "size": [W, H], "clips": [clip]}
        p_ = os.path.join(work, name + ".json")
        json.dump(e, open(p_, "w"))
        r_ = run([sys.executable, R, p_, "--check"], text=True, env=env)
        return r_.stdout + r_.stderr
    a_ = chk("adv_half", {"src": cnt, "in": 0.2, "out": 0.8, "speed": 0.5, "why": "slow: test"})
    check("Best here: keep it as it is" in a_ and "Best here: set the film" not in a_,
          "slow motion: half speed of 50 fps footage stays in a 50 fps film (each frame twice moves like a 25 fps film would)",
          next((l_[:200] for l_ in a_.split("\n") if "Best here" in l_), a_[-200:]))
    b_ = chk("adv_flow1", {"src": cnt, "in": 0.2, "out": 0.8, "fps_mode": "flow", "why": "test"})
    c_ = chk("adv_flow04", {"src": cnt, "in": 0.2, "out": 0.6, "speed": 0.4, "fps_mode": "flow", "why": "slow: test"})
    check("it does nothing here" in b_ and ("torn blocks" in c_ or "UNTESTED" in c_) and "interpolat" in c_ + b_ or "in-between" in c_,
          "slow motion: \"fps_mode\": \"flow\" at full speed is said to do nothing, and below half speed it is tested or called untested",
          (next((l_[:120] for l_ in b_.split("\n") if "nothing here" in l_), "") + " | "
           + next((l_[:160] for l_ in c_.split("\n") if "slow motion" in l_), c_[-160:])))
    # (e) sound_qc.py: the faults that passed
    SQ = os.path.join(HERE, "sound_qc.py")

    def sq(path, *more):
        r_ = run([sys.executable, SQ, path, *more], text=True, env=env)
        return r_.returncode, r_.stdout + r_.stderr
    rng = np.random.default_rng(5)
    t = np.arange(8 * sr) / sr
    base = (0.25 * np.sin(2 * np.pi * 110 * t) + 0.12 * np.sin(2 * np.pi * 440 * t + 1) + 0.03 * rng.standard_normal(len(t))).astype(np.float32)
    base[:sr // 2] *= np.linspace(0, 1, sr // 2); base[-sr // 2:] *= np.linspace(1, 0, sr // 2)
    st2 = np.stack([base, np.roll(base, 7)], 1)
    cases = {"loud_ok": st2.copy()}
    x = st2.copy(); x[int(4.2 * sr)] += 0.6; cases["loud_click"] = x
    x = st2.copy(); x[int(4.0 * sr):int(4.03 * sr)] = 0; cases["drop30"] = x
    cases["clip_att"] = np.clip(st2 * 5, -1, 1) * 0.6
    x = st2.copy(); x[:, 1] = 0; cases["one_side"] = x
    x = st2.copy(); x[int(3 * sr):int(3.4 * sr), 1] = -x[int(3 * sr):int(3.4 * sr), 0]; cases["flip04"] = x
    cases["anti"] = np.stack([base, -base], 1)
    x = st2.copy(); x[int(5 * sr):int(5.3 * sr)] = 0; cases["dc_gap"] = x + 0.01
    res = {}
    for k_, v_ in cases.items():
        p_ = os.path.join(work, f"sq18_{k_}.wav")
        write_wav(p_, v_)
        res[k_] = sq(p_)[1]

    def line(k_, name):
        return next((l_ for l_ in res[k_].split("\n") if l_[6:].startswith(name) and l_[:4] in ("PASS", "WARN", "FAIL", "NOTE")), "")

    def lines(k_, name):
        return [l_ for l_ in res[k_].split("\n") if l_[6:].startswith(name) and l_[:4] in ("PASS", "WARN", "FAIL", "NOTE")]
    ok_clean = line("loud_ok", "clicks").startswith("PASS") and line("loud_ok", "clipping").startswith("PASS") and not line("loud_ok", "flat-tops") \
        and not line("loud_ok", "channels") and line("loud_ok", "mono").startswith("PASS")
    check(ok_clean, "sound_qc: a clean loud track passes the new checks", res["loud_ok"][-300:] if not ok_clean else "")
    check("single-sample" in line("loud_click", "clicks") and line("loud_click", "clicks").startswith("WARN"),
          "sound_qc: a click inside loud sound is found", line("loud_click", "clicks")[:150])
    check("dead spot" in line("drop30", "clicks"), "sound_qc: a 30 ms dropout is found", line("drop30", "clicks")[:150])
    check(line("clip_att", "flat-tops").startswith("WARN") and line("clip_att", "clipping").startswith("PASS"),
          "sound_qc: a track clipped and then turned down is found by its flat tops", line("clip_att", "flat-tops")[:130])
    check(line("one_side", "channels").startswith("WARN"), "sound_qc: a dead channel is found", line("one_side", "channels")[:120])
    check(line("flip04", "mono").startswith("WARN"), "sound_qc: 0.4 s out of phase is found", line("flip04", "mono")[-140:])
    check(not line("anti", "ending").startswith("WARN") and line("anti", "mono").startswith("WARN"),
          "sound_qc: an out-of-phase file gets a mono warning and no false \"cut dead\" ending", line("anti", "ending")[:120])
    check("5.00-5.30" in line("dc_gap", "gaps"), "sound_qc: a silence is still found in a file with a constant offset", line("dc_gap", "gaps")[:140])
    # a film against its edit list: in step, and a splice in the sound is found
    mus = os.path.join(work, "mus18.wav")
    write_wav(mus, test_music(dur=6.0, loud_from=1.0))
    eM = {"out": os.path.join(work, "mix18.mp4"), "look": "none", "fps": FPS, "size": [W, H],
          "music": {"src": mus, "at": 0, "start": 0},
          "clips": [{"src": cnt, "in": 0.0, "out": 1.2, "why": "a"}, {"src": cnt, "in": 0.2, "out": 1.4, "why": "b"},
                    {"src": cnt, "in": 0.4, "out": 1.6, "why": "c"}, {"src": cnt, "in": 0.1, "out": 1.3, "why": "d"}]}
    pM, err = render(eM, "mix18", work, env)
    if not pM:
        check(False, "sound_qc: the mix test film renders", err)
    else:
        au = read_audio(eM["out"])
        wv = os.path.join(work, "mix18.wav"); write_wav(wv, au)
        sp = os.path.join(work, "mix18_splice.wav"); write_wav(sp, np.concatenate([au[:int(2.0 * sr)], au[int(2.137 * sr):]]))
        a_, b_ = sq(wv, "--edl", pM)[1], sq(sp, "--edl", pM)[1]
        la = next((l_ for l_ in a_.split("\n") if l_[6:].startswith("mix")), "")
        lb = next((l_ for l_ in b_.split("\n") if l_[6:].startswith("mix")), "")
        check(la.startswith("PASS") and lb.startswith("WARN") and "slips" in lb,
              "sound_qc: the film's sound is in step with its edit list, and 137 ms cut out of it is found", la[:90] + " | " + lb[:130])
        # the editor page leaves no temp folder, and a sliver of a section joins the one before it
        tdir = os.path.join(work, "rv_tmp"); os.makedirs(tdir, exist_ok=True)
        secs = os.path.join(work, "sec18.json")
        json.dump({"sections": [{"start": 0, "end": 2.0, "label": "intro"}, {"start": 2.0, "end": 4.75, "label": "groove"},
                                {"start": 4.75, "end": 4.8, "label": "outro"}], "drops": [2.0]}, open(secs, "w"))
        page = os.path.join(work, "rv18.html")
        r_ = run([sys.executable, os.path.join(HERE, "review.py"), pM, eM["out"], page, "--sections", secs], text=True, env=dict(env, TMPDIR=tdir))
        html_ = open(page).read() if os.path.exists(page) else ""
        check(bool(html_) and not os.listdir(tdir) and html_.count('data-k="g"') == 2 and "nofit" in html_,
              "review.py: nothing is left in the temp folder; a 50 ms section joins its neighbour and a label that does not fit is hidden",
              f"left behind: {os.listdir(tdir)}; sections drawn: {html_.count(chr(100) + 'ata-k=' + chr(34) + 'g' + chr(34))}; {r_.stderr[-150:]}")
        # a larger contact sheet on request
        sh_ = os.path.join(work, "sheet18.jpg")
        r_ = run([sys.executable, os.path.join(HERE, "cuts.py"), eM["out"], "--plan", pM, "--sheet", sh_, "--cols", "2", "--tile", "640"], text=True, env=env)
        pr = run(["ffprobe", "-v", "error", "-show_entries", "stream=width", "-of", "csv=p=0", sh_], text=True).stdout.strip()
        check(pr == "1280", "cuts.py --sheet: --tile sets the size of a tile (two 640 px tiles a row)", pr + r_.stderr[-150:])
    # (f) letterbox bars of any depth and level
    g = np.full((540, 960), 120, np.float32) + np.linspace(-30, 30, 960)[None, :]
    lb, mt, room = g.copy(), g.copy(), g.copy()
    lb[:100] = 0; lb[-100:] = 0
    mt[:60] = 17
    room[:, :300] = 6; room[:, 300:380] = np.linspace(6, 110, 80)[None, :]
    b1, b2, b3, b4 = pic.bar_scan(lb)[0], pic.bar_scan(mt)[0], pic.bar_scan(room)[0], pic.bar_scan(g)[0]
    check(sorted((x["side"], x["depth"]) for x in b1) == [("bottom", 100), ("top", 100)] and [(x["side"], x["depth"], x["level"]) for x in b2] == [("top", 60, 17)]
          and not b3 and not b4,
          "edges: a 100 px letterbox and a matte (level 17) bar are found; a dark side of a room and a clean frame are not",
          f"letterbox {[(x['side'], x['depth']) for x in b1]}, matte {[(x['side'], x['depth'], x['level']) for x in b2]}, room {b3}, clean {b4}")
    lbf = np.full((H, W), 120, np.uint8)
    lbf[:, ::40] = 180
    lbf[:100] = 16; lbf[-100:] = 16
    srcL = os.path.join(work, "lbox50.mov")
    make_frames(srcL, [lbf] * 60)
    eL = {"out": os.path.join(work, "lbox.mp4"), "look": "none", "fps": FPS, "size": [W, H], "clips": [{"src": srcL, "in": 0, "out": 1.1}]}
    pL, err = render(eL, "lbox", work, env, flags=())
    q_ = run([sys.executable, os.path.join(HERE, "qc.py"), eL["out"]], text=True).stdout if pL else err
    el = next((l_ for l_ in q_.split("\n") if l_[6:].startswith("edges")), "")
    check(el.startswith("WARN") and "letterboxed" in el and "100 px" in el, "qc.py: a film with 100 px letterbox bars gets a WARN, not a PASS", el[:170])
    # (g) warnings that were missing
    s1 = pic.pregrade_share({"frames": 3, "floor": 30.0, "wall": 0.0, "top": 244.0, "sat": 0.26, "spread": 200.0}, camera=True)
    s0 = pic.pregrade_share({"frames": 3, "floor": 30.0, "wall": 0.0, "top": 244.0, "sat": 0.26, "spread": 200.0}, encoded=True)
    check(s1[0] >= 0.6 and "guess" in s1[1] and s0[0] <= 0.4, "pre-grade: a lifted black in a file with the camera's own tags counts for half and is called a guess",
          f"camera file {s1[0] * 100:.0f}% of the look, an export {s0[0] * 100:.0f}%")
    rng = np.random.default_rng(9)
    im = np.kron(rng.integers(60, 200, (90, 135)).astype(np.uint8), np.ones((8, 8), np.uint8))       # 1080x720
    pth_im = os.path.join(work, "p18.png")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "1080x720", "-i", "-", "-frames:v", "1", pth_im],
                   input=im.tobytes())

    def chk2(name, edl):
        p_ = os.path.join(work, name + ".json")
        json.dump(dict(edl, out=os.path.join(work, name + ".mp4")), open(p_, "w"))
        r_ = run([sys.executable, R, p_, "--check"], text=True, env=env)
        return r_.stdout + r_.stderr
    a_ = chk2("fcut", {"look": "none", "fps": 25, "size": [1080, 720], "clips": [
        {"src": pth_im, "in": 0, "out": 1.5, "move": {"type": "push", "amount": 0.3},
         "faces": [[0.0, 0.0, 0.06, 0.08], [0.94, 0.92, 1.0, 1.0]]}]})
    check("cuts the \"faces\" box" in a_, "photos: a move that pushes a listed \"faces\" box out of frame is warned about",
          next((l_[:150] for l_ in a_.split("\n") if "faces\" box" in l_), a_[-200:]))
    a_ = chk2("subj_hold", {"look": "none", "fps": 25, "size": [1080, 720], "clips": [
        {"src": pth_im, "in": 0, "out": 1.0, "keep": False, "subject": [0.4, 0.4, 0.6, 0.9]}]})
    check("\"subject\" changes nothing here" in a_, "photos: a \"subject\" box on a photo held whole is said to change nothing",
          next((l_[:120] for l_ in a_.split("\n") if "subject" in l_), a_[-200:]))
    a_ = chk2("tag_long", {"look": "none", "fps": FPS, "size": [W, H], "clips": [
        {"src": cnt, "in": 0, "out": 1.0}, {"black": 1.0, "signoff": True, "signoff_clip": cnt}]})
    b_ = chk2("tag_lost", {"look": "none", "fps": FPS, "size": [W, H], "signoff_clip": cnt, "clips": [
        {"src": cnt, "in": 0, "out": 1.0}, {"black": 1.0}]})
    check("are cut off" in a_ and "no clip is a sign-off card" in b_,
          "end card: a tag longer than its card, and a film-level tag with no sign-off card, are both said",
          next((l_[:120] for l_ in a_.split("\n") if "cut off" in l_), a_[-150:]) + " | " + next((l_[:100] for l_ in b_.split("\n") if "sign-off card" in l_), b_[-150:]))
    # rules 1 and 7 agree on a slowed clip: 5 s of it is not the slow passage
    RC = os.path.join(HERE, "rules_check.py")
    eR = {"look": "none", "fps": 25, "size": [W, H], "clips":
          [{"src": cnt, "in": 0.1 * k, "out": 0.1 * k + 0.9, "why": "x"} for k in range(8)]
          + [{"src": cnt, "in": 0.0, "out": 2.4, "speed": 0.5, "why": "slow: the quiet beat"}, {"black": 2, "signoff": True}]}
    pR = os.path.join(work, "r18.json")
    json.dump(dict(eR, out=os.path.join(work, "r18.mp4")), open(pR, "w"))
    rr = run([sys.executable, RC, pR, "--json"], text=True, env=env)
    try:
        ck = {c_["id"]: c_ for c_ in json.loads(rr.stdout)["checks"]}
        check(ck["1.slow-passage"]["status"] != "PASS" and ck["7.slow-length"]["status"] == "FAIL" if "7.slow-length" in ck
              else ck["1.slow-passage"]["status"] != "PASS",
              "rules: a slowed clip of 4.8 s is not passed as the slow passage by rule 1 while rule 7 fails it",
              f"1.slow-passage {ck['1.slow-passage']['status']}")
        check("burned into a source export" in ck["5.titles"]["detail"], "rules: the title count says a burned-in title is not seen", "")
    except (OSError, ValueError, KeyError) as ex:
        check(False, "rules: rules_check.py --json on the slowed-clip edit", type(ex).__name__)
    # selects.py: every photo on a sheet and in the list, every face box kept, photos without a face named
    od = os.path.join(work, "sel18")
    r_ = run([sys.executable, os.path.join(HERE, "selects.py"), pth_im, pth_fl, pth_ph, "--out", od, "--top", "1"], text=True, env=env)
    try:
        pj = json.load(open(os.path.join(od, "photos.json")))
        n_list = sum(1 for l_ in r_.stdout.split("\n") if l_.startswith("  #"))
        check(n_list == 3 and all("face_boxes" in x for x in pj["photos"])
              and (not pj.get("faces_model") or any("no face found on" in n_ for n_ in pj["notes"])),
              "selects.py: every photo is listed and on a sheet whatever --top says; all face boxes are kept; photos with no face are named",
              f"{n_list} of 3 listed")
    except (OSError, ValueError, KeyError) as ex:
        check(False, "selects.py: photos.json for three photos", type(ex).__name__ + r_.stderr[-200:])


def need_ffmpeg(tool):
    """Stop with one plain line when ffmpeg or ffprobe is not installed."""
    import shutil
    miss = [x for x in ("ffmpeg", "ffprobe") if not shutil.which(x)]
    if miss:
        sys.exit(f"{tool}: {' and '.join(miss)} not found on PATH. Install ffmpeg (apt-get install ffmpeg, or "
                 "brew install ffmpeg); every script in this skill needs it")

def main():
    keep = "--keep" in sys.argv
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print(__doc__)
        return 0
    need_ffmpeg("selftest.py")
    work = tempfile.mkdtemp(prefix="joe-selftest-")
    if not keep:                                         # also after a crash or Ctrl-C; a failed run says where it is kept
        import atexit
        atexit.register(lambda: None if KEPT else shutil.rmtree(work, ignore_errors=True))
    env = dict(os.environ, JOE_CACHE=os.path.join(work, "cache"), TMPDIR=work)
    fails = []

    def check(ok, what, detail=""):
        print(("PASS  " if ok else "FAIL  ") + what + (("  " + detail) if detail else ""))
        if not ok:
            fails.append(what)

    if "--part" in sys.argv and sys.argv[sys.argv.index("--part") + 1:][:1] == ["17"]:     # the documents only: seconds
        part17(check)
        shutil.rmtree(work, ignore_errors=True)
        print("selftest (part 17 only): " + ("all passed" if not fails else f"{len(fails)} FAILED"))
        return 1 if fails else 0
    # ---- 1. chained transitions
    cnt = os.path.join(work, "count50.mov")
    make_counter(cnt)
    if "--part" in sys.argv and sys.argv[sys.argv.index("--part") + 1:][:1] == ["18"]:
        part18(work, env, check, cnt)
        if keep or fails:
            KEPT.append(1)
            print("work folder kept: " + work)
        print("selftest (part 18 only): " + ("all passed" if not fails else f"{len(fails)} FAILED"))
        return 1 if fails else 0
    if "--part" in sys.argv and sys.argv[sys.argv.index("--part") + 1:][:1] == ["16"]:     # only the newest part
        tex = os.path.join(work, "tex50.mov")
        make_texture(tex)
        part16(work, env, check, cnt, tex)
        if keep or fails:
            KEPT.append(1)
            print("work folder kept: " + work)
        print("selftest (part 16 only): " + ("all passed" if not fails else f"{len(fails)} FAILED"))
        return 1 if fails else 0
    clips = [{"src": cnt, "in": 0.2 + 0.4 * j, "out": 0.6 + 0.4 * j, **({"trans": "dissolve"} if j else {})} for j in range(5)]
    edl = {"out": os.path.join(work, "chain.mp4"), "look": "none", "fps": FPS, "size": [W, H], "clips": clips}
    path, err = render(edl, "chain", work, env)
    if not path:
        check(False, "chain: renders", err)
    else:
        raw = run(["ffmpeg", "-v", "error", "-i", edl["out"], "-vf", f"scale={W // 2}:8:flags=area,format=gray", "-f", "rawvideo", "-"]).stdout
        a = np.frombuffer(raw, np.uint8).reshape(-1, 8, W // 2).mean(1).astype(float)
        check(len(a) == 100, "chain: 100 frames out", f"got {len(a)}")
        bad = []
        for j in range(5):
            for f in range(j * 20 + 8, j * 20 + 13):               # frames clear of the dissolves on both sides
                if f >= len(a):
                    bad.append((f, None, None))
                    continue
                r = np.maximum(a[f] - 40, 0)
                got = round(((r * np.arange(W // 2)).sum() / max(r.sum(), 1e-9) * 2 - (BAR - 1) / 2) / BAR)
                want = 10 + f                                      # source frame = in * 50 + frames into the film
                if got != want:
                    bad.append((f, want, got))
        check(not bad, "chain: every clip shows the frames the edit names", "(output frame, expected source frame, got) "
              + str(bad[:6]) if bad else "")
        ln = lengths(edl["out"])
        check(abs(ln["v"] - ln["a"]) <= 0.5 / FPS + 0.022, "chain: picture and sound the same length", f"{ln['v']:.3f} / {ln['a']:.3f} s")

    # ---- 2. flash and click at 1x, 0.5x, 2x
    syn = os.path.join(work, "sync50.mov")
    make_sync(syn)
    spd = [(1, 1.5, 2.5), (0.5, 1.5, 2.5), (2, 1.0, 3.0)]
    edl = {"out": os.path.join(work, "sync.mp4"), "look": "none", "fps": FPS, "size": [W, H],
           "clips": [{"src": syn, "in": a_, "out": b_, "speed": s_, "nat": 1} for s_, a_, b_ in spd]}
    path, err = render(edl, "sync", work, env)
    if not path:
        check(False, "sync: renders", err)
    else:
        plan = json.loads(run([sys.executable, R, path, "--plan"], text=True, env=env).stdout)
        y = np.frombuffer(run(["ffmpeg", "-v", "error", "-i", edl["out"], "-vf", "scale=16:16,format=gray", "-f", "rawvideo", "-"]).stdout,
                          np.uint8).reshape(-1, 256).mean(1)
        au = np.frombuffer(run(["ffmpeg", "-v", "error", "-i", edl["out"], "-vn", "-ac", "1", "-ar", "48000", "-f", "f32le", "-"]).stdout, np.float32)
        for (s_, a_, b_), seg in zip(spd, plan["segments"]):
            f0, n = int(round(seg["start"] * FPS)), seg["frames"]
            fl = np.flatnonzero(y[f0:f0 + n] > 150)
            aa = np.abs(au[int(seg["start"] * 48000):int((seg["start"] + seg["dur"]) * 48000)])
            if not len(fl) or aa.max() < 0.01:
                check(False, f"sync {s_}x: flash and click present", f"flash frames {len(fl)}, click peak {aa.max() if len(aa) else 0:.3f}")
                continue
            want = (2.0 - a_) / s_
            tv, ta = fl[0] / FPS, float(np.argmax(aa > aa.max() * 0.5)) / 48000
            check(abs(tv - want) <= 0.5 / FPS + 1e-6, f"sync {s_}x: flash on its frame", f"{(tv - want) * 1000:+.0f} ms")
            lim = 0.015 if s_ == 1 else 0.030
            check(abs(ta - want) <= lim, f"sync {s_}x: click on the flash (limit {lim * 1000:.0f} ms)", f"{(ta - want) * 1000:+.1f} ms")
        ln = lengths(edl["out"])
        check(abs(ln["v"] - ln["a"]) <= 0.5 / FPS + 0.022, "sync: picture and sound the same length", f"{ln['v']:.3f} / {ln['a']:.3f} s")

    # ---- 4. grade texture. A full render, because the draft encode smooths the grain away; --no-luts so that no
    #         LUT pack is needed
    tex = os.path.join(work, "tex50.mov")
    make_texture(tex)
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

    # ---- 5. burst, strobe run and sign-off in the plan
    edl = {"out": os.path.join(work, "dev.mp4"), "look": "none", "fps": FPS, "size": [W, H], "clips": [
        {"src": cnt, "in": 0.0, "out": 0.4},
        {"burst": [{"src": cnt, "in": 0.5}, {"src": cnt, "in": 1.0}, {"src": cnt, "in": 1.5}], "frames": 4, "why": "burst: test"},
        {"src": cnt, "in": 0.6, "out": 0.76, "why": "strobe: picture"}, {"black": 0.06, "why": "strobe: black"},
        {"src": cnt, "in": 0.8, "out": 0.96, "why": "strobe: picture"}, {"black": 0.06, "why": "strobe: black"},
        {"src": cnt, "in": 1.0, "out": 2.0, "why": "after"},
        {"black": 1.0, "signoff": "JOE SAW THIS", "why": "endcard: sign-off"}]}
    dev = os.path.join(work, "dev.json")
    json.dump(edl, open(dev, "w"))
    r = run([sys.executable, R, dev, "--plan"], text=True, env=env)
    try:
        segs = json.loads(r.stdout)["segments"]
        fr_ = [s_["frames"] for s_ in segs]
        check(fr_ == [20, 4, 4, 4, 8, 3, 8, 3, 50, 50], "plan: burst, strobe and sign-off frames", str(fr_))
    except (ValueError, KeyError):
        check(False, "plan: burst, strobe and sign-off frames", (r.stderr or r.stdout)[-300:])
        segs = None

    # ---- 6. flashes.py
    fj = os.path.join(work, "flashes.json")
    r = run([sys.executable, os.path.join(HERE, "flashes.py"), syn, "--json", fj], text=True)
    try:
        fl = json.load(open(fj))
        check(r.returncode == 0 and len(fl) == 1 and abs(fl[0]["in"] - 2.0) < 0.011 and fl[0]["edl"]["look"] == "none",
              "flashes: the blown-out frame is found", f"{len(fl)} run(s)" + (f", first at {fl[0]['in']} s" if fl else ""))
    except (OSError, ValueError):
        check(False, "flashes: the blown-out frame is found", (r.stderr or r.stdout)[-300:])

    # ---- 7. review page with and without sections and rules
    path, err = render(edl, "dev", work, env)
    if not path:
        check(False, "review: test film renders", err)
    else:
        sec = os.path.join(work, "sec.json")
        json.dump({"sections": [{"start": 0, "end": 0.4, "label": "build", "energy": 0.4, "shot_s": [1, 2]},
                                {"start": 0.4, "end": 3.0, "label": "groove", "energy": 0.9, "shot_s": [0.5, 1.5]}],
                   "drops": [0.4]}, open(sec, "w"))
        rj = os.path.join(work, "rules.json")
        r = run([sys.executable, os.path.join(HERE, "rules_check.py"), dev, "--sections", sec, "--json"], text=True)
        open(rj, "w").write(r.stdout)
        check(r.returncode in (0, 1) and r.stdout.startswith("{"), "review: rules_check.py --json runs", (r.stderr or "")[-200:])
        full, plain = os.path.join(work, "full.html"), os.path.join(work, "plain.html")
        a = run([sys.executable, os.path.join(HERE, "review.py"), dev, edl["out"], full, "--sections", sec, "--rules", rj], text=True)
        b = run([sys.executable, os.path.join(HERE, "review.py"), dev, edl["out"], plain], text=True)
        hf = open(full, encoding="utf-8").read() if os.path.exists(full) else ""
        hp = open(plain, encoding="utf-8").read() if os.path.exists(plain) else ""
        check(a.returncode == 0 and 'id="tbr"' in hf and 'class="clip sg"' in hf and 'class="dp"' in hf and hf.count('data-k="c"') == 10,
              "review: page with --sections and --rules (10 cuts, song track, drop marker, rules tab)", (a.stderr or "")[-300:])
        check(b.returncode == 0 and 'id="tbr"' not in hp and 'class="clip sg"' not in hp and hp.count('data-k="c"') == 10,
              "review: page without them", (b.stderr or "")[-300:])

    # ---- 8. face exposure. No grain, vignette or halation, so the patches can be compared; --no-luts
    plain = {"club": {"grain": 0, "vignette": 0, "halation": {"opacity": 0}, "denoise": "", "deband": False}}
    full = lambda v: (v - 16) * 255 / 219                       # limited-range luma -> 0-255
    room = np.full((H, W), 170, np.uint8)                       # a lit room
    room[150:330, 200:320] = 60                                 # a dark face ...
    room[150:330, 760:880] = 60                                 # ... and a jacket just as dark, far from it
    room[H - 60:, :120] = 16
    face_box = [200 / W, 150 / H, 320 / W, 330 / H]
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
    dark = np.full((H, W), 40, np.uint8)                        # a matte export: black at 28 of 255 ...
    dark[150:330, 200:320] = 46                                 # ... and a face only 7 levels above it
    dark[40:140, 600:800] = 200
    src8b = os.path.join(work, "matte50.mov")
    make_frames(src8b, [dark] * 40)
    edl8b = {"out": os.path.join(work, "matte.mp4"), "look": "club", "looks": plain, "fps": FPS, "size": [W, H],
             "clips": [{"src": src8b, "in": 0, "out": 0.6, "face": face_box}]}
    path, err = render(edl8b, "matte", work, env, flags=("--no-luts",))
    y = read_full(edl8b["out"]) if path else None
    if y is None:
        check(False, "faces: matte clip renders", err)
    else:
        fa = y[200:280, 230:290].mean()
        check(fa >= full(46) - 2, "faces: a face close to black is not handed back darker", f"{full(46):.0f} -> {fa:.0f}")

    # ---- 9. cuts.py on dark shots (ffmpeg's scene detector at 0.3 finds neither cut)
    shots = []
    for k, (x0, lv) in enumerate(((100, 52), (420, 48), (700, 56))):
        for j in range(30):
            f = np.full((H, W), 34, np.uint8)
            f[120:420, x0:x0 + 220] = lv
            f[440:460, 8 * j:8 * j + 40] = 60                   # something always moves a little
            shots.append(f)
    src9 = os.path.join(work, "darkcut50.mov")
    make_frames(src9, shots)
    cj = os.path.join(work, "cuts.json")
    r = run([sys.executable, os.path.join(HERE, "cuts.py"), src9, "--json", cj], text=True)
    try:
        ct = json.load(open(cj))["cuts"]
        check(r.returncode == 0 and len(ct) == 2 and abs(ct[0] - 0.6) < 0.011 and abs(ct[1] - 1.2) < 0.011,
              "cuts: two hard cuts between dark shots are found", str(ct))
    except (OSError, ValueError, KeyError):
        check(False, "cuts: two hard cuts between dark shots are found", (r.stderr or r.stdout)[-300:])
    sd = os.path.join(work, "sel")
    r = run([sys.executable, os.path.join(HERE, "selects.py"), src9, "--cuts", "--no-faces", "--out", sd], text=True)
    try:
        sj = json.load(open(os.path.join(sd, "selects.json")))
        cs = sj["clips"][0].get("cuts", [])
        cross = [m for m in sj["moments"] if any(m["in"] + 0.021 < t < m["out"] - 0.021 for t in cs)]
        check(len(cs) == 2 and not cross and "cuts in" in r.stdout, "cuts: selects.py --cuts stores and prints them; no moment crosses one",
              f"cuts {cs}, {len(cross)} moment(s) crossing")
    except (OSError, ValueError, KeyError, IndexError):
        check(False, "cuts: selects.py --cuts stores and prints them; no moment crosses one", (r.stderr or r.stdout)[-300:])

    # ---- 10. rules_check: a slowed clip as the slow passage, and a pre-drop hole
    sub = os.path.join(work, "edl dir")
    os.makedirs(os.path.join(sub, "kit"), exist_ok=True)
    edl10 = {"out": "rules out.mp4", "look": "none", "fps": FPS, "size": [W, H], "sfx_dir": "kit", "clips": [
        {"src": cnt, "in": 0.0, "out": 1.2, "why": "setup"}, {"src": cnt, "in": 0.2, "out": 1.4, "why": "setup"},
        {"src": cnt, "in": 0.1, "out": 0.9, "why": "setup"}, {"black": 0.2, "why": "hole: silence before the drop"},
        {"src": cnt, "in": 0.0, "out": 1.0, "why": "drop image"}, {"src": cnt, "in": 0.5, "out": 1.4},
        {"src": cnt, "in": 0.3, "out": 1.1}, {"src": cnt, "in": 0.2, "out": 1.4, "speed": 0.5, "why": "slow: the quiet beat"},
        {"black": 1.0, "signoff": "JOE SAW THIS", "why": "endcard: sign-off"}]}
    p10 = os.path.join(sub, "edl ten.json")
    json.dump(edl10, open(p10, "w"))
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

    # ---- 12. guide track left out; caption word files
    tone = os.path.join(work, "tone.wav")
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=220:d=4", "-ar", "48000", "-ac", "2", tone])
    edl12 = {"out": os.path.join(work, "guide.mp4"), "look": "none", "fps": FPS, "size": [W, H],
             "music": {"src": tone, "guide": True}, "clips": [{"src": cnt, "in": 0, "out": 2}]}
    path, err = render(edl12, "guide", work, env)
    if not path:
        check(False, "sound: guide film renders", err)
    else:
        qc = os.path.join(HERE, "qc.py")
        a = run([sys.executable, qc, edl12["out"], "--draft", "--guide"], text=True)
        b = run([sys.executable, qc, edl12["out"], "--draft"], text=True)
        check(a.returncode == 0 and "guide track left out" in a.stdout and b.returncode == 1 and "FAIL  loudness" in b.stdout,
              "sound: \"guide\": true leaves the music out; qc.py --guide passes, plain qc.py fails", (a.stdout + b.stdout)[-300:])
    sys.path.insert(0, HERE)
    import captions as cp
    try:
        u = cp.load_words({"utterances": [{"words": [{"text": "hi", "start": 1200, "end": 1500}, {"text": "you", "start": 1600, "end": 1900}]}],
                           "audio_duration": 4})
        h_ = cp.load_words([{"text": "hi", "start": 1.2, "end": 1.5}])
        ok = len(u) == 2 and abs(u[0]["start"] - 1.2) < 1e-6 and abs(h_[0]["start"] - 1.2) < 1e-6
        try:
            cp.load_words({"text": "x"})
            ok = False
        except ValueError:
            pass
        check(ok, "captions: utterances-only and hand-typed word files are read; a file without words is refused")
    except (ValueError, KeyError, TypeError) as ex:
        check(False, "captions: utterances-only and hand-typed word files are read", str(ex))

    # ---- 13. round-2 fixes: picture lock sound, draft name, bright faces, phrases, sheet labels, plan check
    spk = os.path.join(work, "speech50.mov")
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=gray:s={W}x{H}:r={FPS}:d=2", "-f", "lavfi", "-i",
         "sine=f=300:d=2,volume=0.05", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le",
         "-ar", "48000", "-ac", "2", spk])
    edl13 = {"out": os.path.join(work, "lock.mp4"), "look": "none", "fps": FPS, "size": [W, H],
             "music": {"src": tone, "guide": True},
             "clips": [{"src": spk, "in": 0, "out": 1.6, "nat": 1}, {"src": cnt, "in": 0, "out": 2.4}]}
    path, err = render(edl13, "lock", work, env)
    if not path:
        check(False, "sound: picture lock with a spoken clip renders", err)
    else:
        a = run([sys.executable, os.path.join(HERE, "qc.py"), edl13["out"], "--draft", "--guide"], text=True)
        m = re.search(r"loudness\s+(-?[\d.]+) LUFS", a.stdout)
        check(a.returncode == 0 and m and abs(float(m.group(1)) + 14) <= 1.0 and "PICTURE LOCK" in a.stdout
              and "picture lock" in LOG.get("lock", "") and "music ducked" not in LOG.get("lock", ""),
              "sound: with the guide left out, speech is levelled on its own to -14 and the file is called a picture lock",
              (a.stdout[-400:] + " | " + LOG.get("lock", "")[:300]))
    lit = np.full((H, W), 40, np.uint8)
    lit[150:330, 200:320] = 120                                 # a face that is already bright in the source
    lit[H - 60:, :120] = 16
    src13 = os.path.join(work, "litface50.mov")
    make_frames(src13, [lit] * 40)
    edl13b = {"out": os.path.join(work, "litface.mp4"), "look": "club", "looks": plain, "fps": FPS, "size": [W, H],
              "clips": [{"src": src13, "in": 0, "out": 0.6, "face": face_box}]}
    path, err = render(edl13b, "litface", work, env, flags=("--no-luts",))
    y = read_full(edl13b["out"]) if path else None
    if y is None:
        check(False, "faces: bright-face clip renders", err)
    else:
        fa = y[200:280, 230:290].mean()
        check(abs(fa - full(120)) <= 8, "faces: a face already bright in the source is not pushed to the look's target",
              f"{full(120):.0f} -> {fa:.0f}")
    wl = [{"text": "one", "start": 0.1, "end": 0.3}, {"text": "two", "start": 0.3, "end": 0.5},
          {"text": "late", "start": 0.9, "end": 1.1}, {"text": "reply", "start": 1.1, "end": 1.3, "speaker": "B"},
          {"text": "new", "start": 1.3, "end": 1.5, "speaker": "B", "break": True}]
    ph = cp.phrases({"x": cp.load_words(wl)}, [{"src": "x", "in": 0, "out": 2, "speed": 1, "start": 0, "end": 2}], 3)
    got = [[x[0] for x in p_[2]] for p_ in ph]
    check(got == [["one", "two"], ["late"], ["reply"], ["new"]],
          "captions: a phrase breaks at a pause over 0.3 s, at a new speaker and at \"break\": true", str(got))
    pdir = os.path.join(work, "probe")
    r = run(["bash", os.path.join(HERE, "probe.sh"), cnt, pdir, "--dense", "5", "--from", "0.5", "--to", "1.5"], text=True)
    sheet = os.path.join(pdir, "count50-dense-0.5-1.5-01.jpg")
    raw = run(["ffmpeg", "-v", "error", "-i", sheet, "-vf", "format=gray", "-f", "rawvideo", "-"]).stdout if os.path.exists(sheet) else b""
    if len(raw) < 1920 * 180:
        check(False, "probe: --dense --from/--to writes a sheet", (r.stderr or r.stdout)[-300:])
    else:
        img = np.frombuffer(raw, np.uint8).reshape(-1, 1920).astype(float)
        bad = []
        for k in range(5):                                      # tile k must show source frame 25 + 10k (0.5 s + k / 5)
            row = np.maximum(img[120:170, k * 320:(k + 1) * 320].mean(0) - 60, 0)
            got = round(((row * np.arange(320)).sum() / max(row.sum(), 1e-9) * 3 - (BAR - 1) / 2) / BAR)
            if got != 25 + 10 * k:
                bad.append((k, 25 + 10 * k, got))
        check(not bad, "probe: each --dense tile is the frame at its labelled time", "(tile, expected frame, got) " + str(bad) if bad else "")
    edl13c = {"out": os.path.join(work, "plan.mp4"), "look": "none", "fps": FPS, "size": [W, H],
              "clips": [{"src": src9, "in": 0.1, "out": 0.5}, {"src": src9, "in": 0.7, "out": 1.1}, {"src": src9, "in": 1.3, "out": 1.7}]}
    path, err = render(edl13c, "plan", work, env)
    r = run([sys.executable, os.path.join(HERE, "cuts.py"), edl13c["out"], "--plan", path], text=True, env=env) if path else None
    check(bool(r) and r.returncode == 0 and "2 planned cuts, 2 seen" in r.stdout and "away from any planned cut: 0" in r.stdout,
          "cuts: --plan finds every planned cut in the film and reports nothing else", err or (r.stdout + r.stderr)[-300:])
    # one frame per planned shot: tile k of the sheet is the middle frame of shot k, the gap is black
    edl13s = {"out": os.path.join(work, "sheet.mp4"), "look": "none", "fps": FPS, "size": [W, H],
              "clips": [{"src": cnt, "in": 0.2, "out": 0.6}, {"src": cnt, "in": 1.0, "out": 1.2}, {"black": 0.2},
                        {"src": cnt, "in": 1.6, "out": 2.0}]}
    path, err = render(edl13s, "sheet", work, env)
    sj = os.path.join(work, "sheet13.jpg")
    r = run([sys.executable, os.path.join(HERE, "cuts.py"), edl13s["out"], "--plan", path, "--sheet", sj, "--cols", "4"], text=True, env=env) if path else None
    raw = run(["ffmpeg", "-v", "error", "-i", sj, "-vf", "format=gray", "-f", "rawvideo", "-"]).stdout if r and os.path.exists(sj) else b""
    if len(raw) != 1920 * 270:
        check(False, "cuts: --plan --sheet writes one tile per planned shot", err or ((r.stdout + r.stderr)[-300:] if r else "") or f"{len(raw)} bytes")
    else:
        img = np.frombuffer(raw, np.uint8).reshape(270, 1920).astype(float)
        want, bad = {0: 10 + 10, 1: 50 + 5, 3: 80 + 10}, []        # source frame = in * 50 + half the shot
        for k, w_ in want.items():
            row = np.maximum(img[150:250, k * 480:(k + 1) * 480].mean(0) - 60, 0)
            got = round(((row * np.arange(480)).sum() / max(row.sum(), 1e-9) * 2 - (BAR - 1) / 2) / BAR)
            if abs(got - w_) > 1:
                bad.append((k, w_, got))
        dark = float(img[100:260, 2 * 480 + 20:3 * 480 - 20].max())
        check(not bad and dark < 40 and "4 frames, one per planned shot" in r.stdout, "cuts: --plan --sheet writes one tile per planned shot, each the middle frame of its shot",
              f"(tile, expected frame, got) {bad}, gap tile max {dark:.0f}" if bad or dark >= 40 else "")
    r = run([sys.executable, os.path.join(HERE, "cuts.py"), edl13c["out"], "--sheet", sj], text=True, env=env)
    check(r.returncode != 0 and "--plan" in r.stderr, "cuts: --sheet without --plan is refused in one line", r.stderr[-150:])
    f60 = os.path.join(work, "sixty.mov")
    run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s={W}x{H}:r=60:d=3", "-c:v", "libx264", "-preset",
         "ultrafast", "-pix_fmt", "yuv420p", f60])
    pc = os.path.join(work, "keys13.json")
    json.dump({"out": "k.mp4", "look": "none", "titles": [{"text": "A", "start": 0, "end": 1, "pos": "left", "y": 0.14}],
               "captions": {"words": {spk: os.path.join(work, "w13.json")}},
               "clips": [{"src": f60, "in": 0, "out": 2.5, "face": False},
                         {"src": spk, "in": 0, "out": 1, "nat": 1, "subs_in_picture": True}, {"src": cnt, "in": 0, "out": 1}]},
              open(pc, "w"))
    json.dump([{"text": "hi", "start": 0.2, "end": 0.5}], open(os.path.join(work, "w13.json"), "w"))
    r = run([sys.executable, R, pc, "--check"], text=True, env=env)
    rc = run([sys.executable, os.path.join(HERE, "rules_check.py"), pc, "--json"], text=True, env=env)
    try:
        sub = {c_["id"]: c_ for c_ in json.loads(rc.stdout)["checks"]}["5.subtitles"]["status"]
    except (ValueError, KeyError):
        sub = "?"
    check(r.returncode == 0 and "mixed frame rates" in r.stdout and "\"fps\": 50" in r.stdout
          and "subs_in_picture" in r.stdout and sub == "PASS",
          "keys: title \"y\", \"face\": false and \"subs_in_picture\" are accepted; mixed 50/60 fps advice is printed",
          f"5.subtitles {sub} " + (r.stderr or r.stdout)[-300:])

    # ---- 14. photos
    rng = np.random.default_rng(7)
    tex = np.kron(rng.integers(40, 215, (135, 240)).astype(np.uint8), np.ones((8, 8), np.uint8))      # 1920x1080 texture
    land, port = os.path.join(work, "land.png"), os.path.join(work, "port.png")
    pt = np.full((1200, 800), 70, np.uint8)
    pt[500:700, 300:500] = 235                                                                     # a square, to see stretching
    for path_, im in ((land, tex), (port, pt)):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{im.shape[1]}x{im.shape[0]}",
                        "-i", "-", "-frames:v", "1", path_], input=im.tobytes())
    PF = 25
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

    # ---- 15. picture: local face lift, levels of every cell, edges, pre-grade, subject, panels, photo series
    sys.path.insert(0, HERE)
    import picture as pic
    # (a) a face at 37 of 255 in a dim room: lifted over the floor through a soft window; black, the far twin and the
    # room stay where they were, and the window has no edge (the change falls off by under 3 levels a pixel)
    dim = np.full((H, W), 170, np.uint8)                        # a lit room, so the whole frame is not lifted
    dim[40:480, 60:460] = 48                                    # a dark figure; the face box is its middle
    dim[40:480, 600:900] = 48                                   # a second one, with no face named
    dim[H - 50:, :50] = 16
    fb = [200 / W, 150 / H, 320 / W, 330 / H]
    srcA = os.path.join(work, "dim50.mov")
    make_frames(srcA, [dim] * 40)
    ys = {}
    for nm, face in (("lift_on", fb), ("lift_off", False)):
        e_ = {"out": os.path.join(work, nm + ".mp4"), "look": "club", "looks": plain, "fps": FPS, "size": [W, H], "pregrade": False,
              "clips": [{"src": srcA, "in": 0, "out": 0.6, "face": face, "faces": False}]}
        p_, err = render(e_, nm, work, env, flags=("--no-luts",))
        ys[nm] = read_full(e_["out"]) if p_ else None
    if ys["lift_on"] is None or ys["lift_off"] is None:
        check(False, "local lift: renders", err)
    else:
        on, of = ys["lift_on"], ys["lift_off"]
        floor = json.load(open(os.path.join(os.path.dirname(HERE), "style.json")))["grade"]["face_floor"]
        fa, fo = float(np.median(on[170:310, 215:305])), float(np.median(of[170:310, 215:305]))
        d = on - of
        twin = float(np.median(d[60:460, 620:880]))             # what the frame-wide exposure did to the same dark
        blk = float(on[H - 40:, :40].mean()), float(of[H - 40:, :40].mean())
        ring = d[50:470, 70:450]                                # inside the dark figure, face box included
        sm_ = ring[:420 // 10 * 10, :380 // 10 * 10].reshape(42, 10, 38, 10).mean((1, 3))    # 10 px blocks: 8-bit steps averaged out
        step = max(float(np.abs(np.diff(sm_, axis=0)).max()), float(np.abs(np.diff(sm_, axis=1)).max())) / 10
        corner = float(np.median(d[50:70, 70:90]))
        check(fa >= floor and fa > fo + 6, f"local lift: a dark face ends over the floor of {floor}", f"{fo:.0f} without, {fa:.0f} with")
        check(fa - fo > twin + 6 and abs(blk[0] - blk[1]) < 1.5 and blk[0] < 12 and corner < twin + 3,
              "local lift: black and the dark away from the face stay put",
              f"face +{fa - fo:.0f}, the same dark far away +{twin:.0f}, 150 px from the face +{corner:.0f}; black {blk[1]:.1f} -> {blk[0]:.1f}")
        check(step < 1.2, "local lift: the window has no edge (no halo line)",
              f"steepest fall of the lift across the dark around the face {step:.2f} levels a pixel (a lift of {fa - fo:.0f})")
        lv = run([sys.executable, R, os.path.join(work, "lift_off.json"), e_["out"], "--levels"], text=True, env=env).stdout
        check("clips[0]" in lv and "face" not in lv.split("clips[0]")[1].split("\n")[0], "levels: \"face\": false with \"faces\": false reads no face", lv[-200:])
    # (b) "face": false switches the exposure off and nothing else: a listed face is still read, and warned about
    e_ = {"out": os.path.join(work, "sil.mp4"), "look": "club", "looks": plain, "fps": FPS, "size": [W, H], "pregrade": False,
          "clips": [{"src": srcA, "in": 0, "out": 0.6, "face": False, "faces": [fb]},
                    {"burst": [{"src": srcA, "in": 0.1, "face": fb}, {"src": srcA, "in": 0.2}], "frames": 8},
                    {"split": [{"src": srcA, "in": 0, "face": fb}, {"src": srcA, "in": 0}], "dur": 0.4},
                    {"grid": [{"src": srcA, "in": 0}] * 4, "dur": 0.4}]}
    p_, err = render(e_, "sil", work, env, flags=("--no-luts",))
    if not p_:
        check(False, "levels: film with burst, split and grid renders", err)
    else:
        r = run([sys.executable, R, p_, e_["out"], "--levels"], text=True, env=env)
        lv = r.stdout + r.stderr
        rows = [l.split()[0] for l in lv.split("\n") if l.strip().startswith("clips[")]
        want = ["clips[0]", "clips[1].burst[0]", "clips[1].burst[1]", "clips[2].split[0]", "clips[2].split[1]"] + [f"clips[3].grid[{k}]" for k in range(4)]
        check(rows == want, "levels: one row per clip, burst entry, split panel and grid cell", str(rows))
        l0 = next((l for l in lv.split("\n") if l.strip().startswith("clips[0] ")), "")
        check("other faces" in l0 and any("clips[0]" in l and "listed in \"faces\"" in l for l in lv.split("\n") if l.startswith("warning")),
              "levels: a face on a clip marked \"face\": false is read and warned about, not lifted", l0.strip()[-80:])
        check(f"clips[{2}].split[0]" in lv and "face" in next(l for l in lv.split("\n") if l.strip().startswith("clips[2].split[0]")),
              "levels: the face of a split panel is read inside its panel", "")
    # (c) black bars and wedges
    g = np.full((540, 960), 120, np.float32) + np.linspace(-30, 30, 960)[None, :]
    bar, wedge, vig, dark = g.copy(), g.copy(), g.copy(), g.copy()
    bar[:, :14] = 2
    yy, xx = np.mgrid[0:540, 0:960]
    wedge[(xx < 30 - yy * 30 / 200)] = 3
    vig *= np.clip(1.15 - 1.3 * (((xx - 480) / 480) ** 2 + ((yy - 270) / 270) ** 2), 0, 1)
    dark[:, :200] = 4
    dark[:, 200:260] = np.linspace(4, 110, 60)[None, :]
    fb_, fw_ = pic.edge_scan(bar), pic.edge_scan(wedge)
    check(any(x["kind"] == "bar" and x["side"] == "left" for x in fb_) and any(x["kind"] == "wedge" for x in fw_)
          and not pic.edge_scan(g) and not pic.edge_scan(vig) and not pic.edge_scan(dark),
          "edges: a black bar and a corner wedge are found; a clean frame, a vignette and a dark side with a soft border pass",
          f"bar {[(x['kind'], x['side']) for x in fb_]}, wedge {[(x['kind'], x['side']) for x in fw_]}, clean {pic.edge_scan(g)}, "
          f"vignette {pic.edge_scan(vig)}, dark side {pic.edge_scan(dark)}")
    barf = np.full((H, W), 120, np.uint8)
    barf[:, :20] = 2
    srcB = os.path.join(work, "bar50.mov")
    make_frames(srcB, [barf] * 40)
    e_ = {"out": os.path.join(work, "bar.mp4"), "look": "none", "fps": FPS, "size": [W, H], "clips": [{"src": srcB, "in": 0, "out": 0.7}]}
    p_, err = render(e_, "bar", work, env, flags=())
    q_ = run([sys.executable, os.path.join(HERE, "qc.py"), e_["out"]], text=True).stdout if p_ else err
    check(bool(p_) and "warning: edges: clips[0]" in LOG.get("bar", "") + err and any(l.startswith("NOTE  edges") and "bar" in l for l in q_.split("\n")),
          "edges: render.py warns of a black bar in a clip and qc.py lists it with its times",
          (LOG.get("bar", "")[-200:] + " | " + "".join(l for l in q_.split("\n") if "edges" in l))[-300:])
    q_ = run([sys.executable, os.path.join(HERE, "qc.py"), os.path.join(work, "lift_on.mp4")], text=True).stdout
    check(any(l.startswith("PASS  edges") for l in q_.split("\n")), "edges: qc.py passes a film without bars", "".join(l for l in q_.split("\n") if "edges" in l))
    # (d) pre-grade: a matte black is measured and the look scaled down; a deep black is left alone; the override wins
    rgbm = np.repeat(np.clip(rng.normal(90, 40, (3, 90, 160, 1)), 0, 255), 3, axis=3)
    deep, matte = rgbm.copy(), rgbm * (229 / 255) + 26
    sd_, sm_ = pic.pregrade_share(pic.pregrade_stats(deep)), pic.pregrade_share(pic.pregrade_stats(matte))
    check(sd_[0] == 1.0 and sm_[0] <= pic.PREGRADE["keep_min"] + 0.01, "pre-grade: a black floor at 26 scales the look down, a deep black does not",
          f"deep {sd_}, matte {sm_}")
    outs = {}
    for nm, pg in (("pg_auto", None), ("pg_off", False), ("pg_half", 0.5)):
        e_ = {"out": os.path.join(work, nm + ".mp4"), "look": "club", "fps": FPS, "size": [W, H],
              "clips": [dict({"src": src8b, "in": 0, "out": 0.6, "face": False}, **({} if pg is None else {"pregrade": pg}))]}
        json.dump(e_, open(os.path.join(work, nm + ".json"), "w"))
        outs[nm] = run([sys.executable, R, os.path.join(work, nm + ".json"), "--check", "--no-luts"], text=True, env=env)
    t_ = {k: v.stdout + v.stderr for k, v in outs.items()}
    check("pre-grade:" in t_["pg_auto"] and "already graded" in t_["pg_auto"] and "already graded" not in t_["pg_off"]
          and "50%" in t_["pg_half"], "pre-grade: --check says what it decided; \"pregrade\": false and a share override it",
          " | ".join(next((l for l in t_[k].split("\n") if "pre-grade" in l), "-")[:110] for k in t_))
    # photos of one film that disagree: said at --check with the film-level answer; "pregrade": true gives one share
    pgs = []
    for nm, arr in (("pgdeep", deep[0]), ("pgmatte", matte[0])):
        pth_ = os.path.join(work, nm + ".png")
        run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "160x90", "-i", "-", "-vf", f"scale={W}:{H}:flags=neighbor", "-frames:v", "1", pth_],
            input=np.clip(arr, 0, 255).astype(np.uint8).tobytes())
        pgs.append(pth_)
    outs = {}
    for nm, pg in (("pgmix_auto", None), ("pgmix_true", True)):
        e_ = dict({"out": os.path.join(work, nm + ".mp4"), "look": "club", "size": [W, H],
                   "clips": [{"src": p_, "in": 0, "out": 1.0, "face": False} for p_ in pgs]}, **({} if pg is None else {"pregrade": pg}))
        json.dump(e_, open(os.path.join(work, nm + ".json"), "w"))
        v = run([sys.executable, R, os.path.join(work, nm + ".json"), "--check", "--no-luts"], text=True, env=env)
        outs[nm] = v.stdout + v.stderr
    check("the photos disagree: 1 of 2" in outs["pgmix_auto"] and "\"pregrade\": true on the film" in outs["pgmix_auto"]
          and "disagree" not in outs["pgmix_true"] and outs["pgmix_true"].count("already graded (35%)") == 2,
          "pre-grade: photos of one film that disagree are named at --check; \"pregrade\": true on the film gives every photo one share",
          " | ".join(next((l for l in outs[k].split("\n") if "disagree" in l or "set:" in l), "-")[:120] for k in outs))
    e_ = {"out": "x.mp4", "look": "club", "fps": FPS, "size": [W, H], "clips": [{"src": src8b, "in": 0, "out": 0.6, "pregrade": "yes"}]}
    json.dump(e_, open(os.path.join(work, "pg_bad.json"), "w"))
    r = run([sys.executable, R, os.path.join(work, "pg_bad.json"), "--check"], text=True, env=env)
    check(r.returncode != 0 and "pregrade" in r.stderr, "pre-grade: a wrong \"pregrade\" value is refused", r.stderr[-150:])
    # (e) a punch aims at the face and the subject together; an asked amount that cuts the subject is warned about
    subj = [0.70, 0.60, 0.95, 0.98]
    fcs = [0.10, 0.10, 0.30, 0.50]
    res = {}
    for nm, mv in (("sub_auto", {"type": "punch", "at": 0.3}), ("sub_big", {"type": "punch", "at": 0.3, "amount": 0.6})):
        e_ = {"out": "x.mp4", "look": "none", "fps": PF, "size": [W, H],
              "clips": [{"src": land, "in": 0, "out": 0.8, "face": fcs, "faces": False, "subject": subj, "move": mv}]}
        json.dump(e_, open(os.path.join(work, nm + ".json"), "w"))
        r = run([sys.executable, R, os.path.join(work, nm + ".json"), "--check"], text=True, env=env)
        res[nm] = r.stdout + r.stderr
    check('cuts the "subject" box' not in res["sub_auto"] and 'cuts the "subject" box' in res["sub_big"],
          "photos: a punch stays wide enough for the \"subject\" box; an asked amount that cuts it is warned about",
          next((l for l in res["sub_big"].split("\n") if "subject" in l), res["sub_big"][-200:])[:200])
    # (f) split panels: the panel slides to hold a photo's face whole; faces too far apart for the panel are said
    res = {}
    for nm, fcs_ in (("cell_fit", [[0.04, 0.3, 0.16, 0.6]]), ("cell_wide", [[0.04, 0.3, 0.16, 0.6], [0.80, 0.3, 0.92, 0.6]])):
        e_ = {"out": os.path.join(work, nm + ".mp4"), "look": "none", "fps": PF, "size": [W, H], "clips": [
            {"split": [{"src": land, "in": 0, "face": fcs_[0], "faces": fcs_[1:] or False}, {"src": land, "in": 0, "keep": False},
                       {"src": land, "in": 0, "keep": False}], "dur": 0.4, "bleed": True}]}
        json.dump(e_, open(os.path.join(work, nm + ".json"), "w"))
        r = run([sys.executable, R, os.path.join(work, nm + ".json"), "--check"], text=True, env=env)
        res[nm] = r.stdout + r.stderr
    check("warning: split:" not in res["cell_fit"] and "warning: split: clips[0].split[0]" in res["cell_wide"] and "With 2 panels" in res["cell_wide"],
          "split: a panel slides to keep its photo's face whole; faces that cannot fit are warned about with the alternative",
          next((l for l in res["cell_wide"].split("\n") if "split:" in l), res["cell_wide"][-200:])[:260])
    # (g) tracks, series and spread
    tr = pic.link_tracks([[([0.1 + 0.1 * k, 0.2, 0.2 + 0.1 * k, 0.4], 0.9)] for k in range(5)], [0.25 * k for k in range(5)])
    b_ = pic.track_box(tr[0], 0.375) if tr else None
    check(len(tr) == 1 and tr[0]["share"] == 1.0 and abs(b_[0] - 0.25) < 1e-6 and pic.match_track(tr, [0.1, 0.2, 0.2, 0.4]) is tr[0],
          "faces: detections of a moving face are joined into one track and read between sightings", str(b_))
    def pic_(col, shirt, fx):
        im = np.zeros((120, 180, 3), np.uint8) + np.array(col, np.uint8)
        x0 = int(fx * 180)
        im[4:20, x0 - 4:x0 + 28] = (25, 22, 20)
        im[20:50, x0:x0 + 24] = (150, 110, 90)
        im[55:120, x0 - 14:x0 + 38] = shirt
        return pic.photo_signature(im, [[x0 / 180, 20 / 120, (x0 + 24) / 180, 50 / 120]])
    sg_ = [pic_((40, 90, 90), (200, 30, 30), 0.3), pic_((41, 91, 90), (200, 30, 30), 0.31), pic_((120, 60, 20), (30, 30, 200), 0.6),
           pic_((20, 20, 60), (200, 30, 30), 0.7), pic_((90, 90, 90), (30, 200, 40), 0.2)]
    ser, ppl = pic.find_series(sg_)
    od, cl = pic.spread_order(list(range(5)), ser, ppl)
    check([0, 1] in [sorted(s_) for s_ in ser] and any({0, 1, 3} <= set(p_) for p_ in ppl) and cl == 0
          and all(not ({od[k], od[k + 1]} <= {0, 1, 3}) for k in range(4)),
          "photos: the same frame again and the same person (by clothes) are grouped, and the spread keeps them apart",
          f"series {ser}, people {ppl}, order {od}, clashes {cl}")

    # ---- 16. encode, slow motion, end card, sound checks
    part16(work, env, check, cnt, tex)

    # ---- 18. what the verifiers found
    part18(work, env, check, cnt)

    # ---- 17. the documents against the code
    part17(check)

    if keep or fails:
        KEPT.append(1)
        print("work folder kept: " + work)
    else:
        shutil.rmtree(work, ignore_errors=True)
    print("selftest: " + ("all passed" if not fails else f"{len(fails)} FAILED"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
