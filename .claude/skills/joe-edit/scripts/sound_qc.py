#!/usr/bin/env python3
"""sound_qc.py <film.mp4|wav> [--edl edl.json] [--sections s.json] [--drop T] [--json out.json] : what a listener
would catch, measured, because nobody here can listen. One line per check: PASS / WARN / FAIL / NOTE; exit 1 on a
FAIL, 0 otherwise. Run it on every deliverable after qc.py (qc.py covers loudness, true peak, packet gaps, sync).

Reads the sound of the ENCODED file. With --edl it also knows where the cuts, the hole (music "mute"), the
effects and the spoken clips are, and rebuilds the mix's stems (music, speech, effects) with the renderer's own
code, so it can say whether an effect is heard over the music and how far a voice stands above it.
--sections (scripts/sections.py --json) gives the drop time; --drop T sets it by hand (timeline seconds).

  clipping   runs of 3 or more samples at full scale (FAIL), and the sample peak
  flat-tops  flat-topped peaks under full scale (clipped, then turned down: WARN), in the film and with --edl
             in the music file itself; the line is only printed when they are found
  channels   one side silent or more than 20 dB under the other (WARN)
  dc         a constant offset in either channel (over 0.3% of full scale: a thump at every start and stop)
  mono       what is lost when a phone or a club system sums left and right: fold-down loss in dB and the
             left/right correlation, overall, for the worst second and the worst quarter second
  start      the first 30 ms rise from silence (a file that starts at full level clicks)
  opening    sound above 500 Hz in the first 3 s (a phone speaker plays little below that): its level, and how
             far under the film's loudest 3 s it sits. A muffled or bass-only opening is silence on a phone
  clicks     isolated spikes of high-frequency energy 1-2 ms long with nothing before or after them (a drum hit
             rings on; an edit click does not). With --edl every sound edit point is tested too: the edges of
             the hole, where a spoken clip starts and stops, where an effect starts, the first and last sample.
             Also single samples that tower over the sound around them (a click inside loud music, found when
             it is 4 times its surroundings: a smaller one hides in the music and is not found) and dead spots
             of 2-80 ms with sound either side (a lost buffer)
  hole       (--edl, per "mute" span) is the gap really silent (its first 30 and last 45 ms are left out: the
             codec smears the sound either side into it); does a note start in the 80 ms before it
             (it would be heard as a chopped blip: the line says where to start the mute instead); and where
             the music's hit lands against the hole's end. The renderer ends a mute early when the hit starts
             just before the black ends: the line then says by how much. With "throw": true in the
             edit list the reverb tail in the hole is expected; the silence checked is what follows it
  mix        (--edl) the film's sound against the mix the edit list builds, second by second: a constant offset
             (over 12 ms = out of step) and places where it slips (sound cut out or repeated: a splice)
  gaps       silences of 80 ms or more inside the film: each one a hole from the edit list, or unplanned (WARN)
  drop       loudness of the 2 s after the drop against the 2 s before, full range and above 500 Hz. Under
             style.json's sound.drop_jump_db (6 dB, the figure render.py warns at) above 500 Hz it is a WARN: the
             drop barely jumps, or jumps in the bass only and will not land on a phone speaker. With --edl and a
             spoken clip in the setup, the music and effects are measured without the line
  setup      (--edl, music "filter") what the setup filter takes at 1.5-3 kHz, where consonants sit, against the
             unfiltered music: what a spoken line INSIDE the music file loses. NOTE only; "speech": true in
             the filter keeps that band
  effects    (--edl) each effect against the music under it, in the effect's own strongest band and above
             500 Hz: over -6 dB it is heard, under -15 dB it is masked (WARN: raise its gain or drop it). A hit
             (impact, subdrop, shutter) is judged over its first 0.15 s, a riser or swell over all of it. The line
             also says how much the effect adds above 400 Hz (what a phone plays)
  speech     (--edl, clips with "nat" of 0.5 or more) the voice against the music in the speech band
             (300-3400 Hz): 10 dB or more is clear, under 6 dB it fights the music (WARN). A line that is part
             of the music file itself cannot be separated: NOTE
  ending     how the film stops: the level of the last 60 ms against a second earlier. Still loud = cut dead
             (WARN, unless the edit asks for a loop with "fade_out": 0)

Limits, stated plainly: these are measurements, not ears. They do not judge whether the music suits the film,
whether an effect sounds cheap, or whether a word is understood. "clicks" finds spikes, and a very short real
sound (a rimshot, a vinyl crackle in the track) can look like one: the line gives times to check.
Needs ffmpeg and python3 with numpy."""
import json, os, shutil, subprocess, sys
try:
    import numpy as np
except ImportError:
    sys.exit("sound_qc.py: needs numpy (python3 -m pip install numpy)")

SR = 48000
HERE = os.path.dirname(os.path.abspath(__file__))
try:                                                       # the one figure render.py's drop warning uses too
    LEAST = float(json.load(open(os.path.join(os.path.dirname(HERE), "style.json"), encoding="utf-8"))["sound"].get("drop_jump_db", 6))
except (OSError, ValueError, KeyError, TypeError):
    LEAST = 6.0


def db(v):
    return 20 * np.log10(max(float(v), 1e-9))


def rms(a):
    return float(np.sqrt(np.mean(np.square(a, dtype=np.float64)))) if len(a) else 0.0


def decode(path):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-i", path, "-vn", "-f", "f32le", "-ar", str(SR),
                        "-ac", "2", "-"], capture_output=True)
    if r.returncode or not r.stdout:
        sys.exit(f"sound_qc.py: no sound could be read from {path}: {r.stderr.decode('utf-8', 'replace')[-200:].strip()}")
    return np.frombuffer(r.stdout, np.float32).reshape(-1, 2).copy()


def band(x, lo=None, hi=None):
    """x (mono or stereo) kept between lo and hi Hz: FFT mask with half-octave raised-cosine edges (no hard
    brick wall, so little ringing)."""
    n = len(x)
    if n < 16:
        return x.copy()
    X = np.fft.rfft(x, axis=0)
    f = np.fft.rfftfreq(n, 1 / SR)
    g = np.ones(len(f))
    with np.errstate(divide="ignore"):
        lf = np.log2(np.maximum(f, 1e-6))
    if lo:
        g *= np.clip((lf - np.log2(lo)) / 0.5 + 0.5, 0, 1)
    if hi:
        g *= np.clip((np.log2(hi) - lf) / 0.5 + 0.5, 0, 1)
    g = np.sin(g * np.pi / 2) ** 2
    return np.fft.irfft(X * (g[:, None] if x.ndim == 2 else g), n=n, axis=0).astype(np.float32)


def env(x, win, hop):
    """RMS envelope of mono x: windows of `win` samples every `hop`."""
    n = (len(x) - win) // hop + 1
    if n <= 0:
        return np.zeros(0)
    c = np.concatenate([[0.0], np.cumsum(np.square(x, dtype=np.float64))])
    i = np.arange(n) * hop
    return np.sqrt(np.maximum(c[i + win] - c[i], 0) / win)


def power(x):
    """Per-sample level of a stereo signal as the root of the mean channel power. Unlike the mono sum it does not
    vanish when the two channels are out of phase."""
    return np.sqrt(np.mean(np.square(x, dtype=np.float64), axis=1)) if x.ndim == 2 else np.abs(x)


def loud_ref(x, sec=3.0):
    """RMS of the loudest `sec` seconds (mean channel power, so an out-of-phase file still has a level)."""
    e = env(power(x), int(sec * SR), SR // 10)
    return float(e.max()) if len(e) else rms(x)


def impulses(ch, ratio=4.0, floor=0.08):
    """Single-sample clicks inside sound, also loud sound: samples whose second difference stands `ratio` times
    over the largest second difference in the 10 ms either side (the 1 ms around the sample left out). Music has
    fast edges, but they come in runs (a cymbal, a snare): one sample alone that towers over its own
    neighbourhood is a bad edit, a dropped buffer or a digital glitch. Returns [(time, times over)]."""
    d2 = np.abs(np.diff(ch.astype(np.float64), 2))
    if len(d2) < SR // 10:
        return []
    out = []
    idx = np.where(d2 > floor)[0]
    idx = idx[(idx > 600) & (idx < len(d2) - 600)]
    last = -10 ** 9
    for i in idx:
        if i - last < 96 or d2[i] < d2[i - 3:i + 4].max():
            continue
        around = max(d2[i - 480:i - 24].max(), d2[i + 24:i + 480].max())
        if d2[i] >= ratio * max(around, 1e-6):
            out.append(((i + 1) / SR, float(d2[i] / max(around, 1e-6))))
            last = i
    return out


def dropouts(x, min_ms=2.0, max_ms=80.0):
    """Short dead spots inside sound: every sample of both channels under -66 dBFS for 2-80 ms while the 20 ms
    before and after are above -40 dBFS (a lost buffer, a bad splice). Longer ones are "gaps". Returns [(t0, t1)]."""
    quiet = (np.abs(x).max(1) < 5e-4).astype(np.int8)
    d = np.diff(np.concatenate([[0], quiet, [0]]))
    s, e = np.where(d == 1)[0], np.where(d == -1)[0]
    w = int(0.02 * SR)
    out = []
    for a, b in zip(s, e):
        n = b - a
        if n < min_ms * SR / 1000 or n > max_ms * SR / 1000 or a < w or b > len(x) - w:
            continue
        if rms(x[a - w:a]) > 0.01 and rms(x[b:b + w]) > 0.01:
            out.append((a / SR, b / SR))
    return out


def flat_tops(x, run=4, least=0.2):
    """Clipping that was turned down afterwards: runs of `run` or more equal samples at a local extreme, away
    from silence. A clipped track that is then levelled to -14 LUFS never reaches full scale, but its tops are
    still flat. Returns (number of runs, the level most of them sit at, time of the first)."""
    n_runs, levels, first = 0, [], None
    for c in range(x.shape[1]):
        v = x[:, c]
        same = (np.abs(np.diff(v)) < 1e-6) & (np.abs(v[1:]) > least)
        d = np.diff(np.concatenate([[0], same.astype(np.int8), [0]]))
        s, e = np.where(d == 1)[0], np.where(d == -1)[0]
        keep = (e - s) >= run - 1
        n_runs += int(keep.sum())
        levels += [abs(float(v[i])) for i in s[keep][:2000]]
        if keep.any() and (first is None or s[keep][0] / SR < first):
            first = s[keep][0] / SR
    return n_runs, (float(np.median(levels)) if levels else 0.0), first


def spikes(m, thresh_db=22.0, floor=2e-4):
    """Isolated high-frequency spikes in mono m: 1 ms windows of the second difference whose energy stands
    thresh_db over the 30 ms before AND over the 4-30 ms after. Returns [(time, dB over, level)]."""
    d2 = np.diff(m, 2)
    hop = SR // 1000
    e = env(d2, hop, hop)
    if len(e) < 80:
        return []
    out = []
    le = 20 * np.log10(np.maximum(e, 1e-9))
    cand = np.where(e > floor)[0]
    cand = cand[(cand >= 31) & (cand < len(e) - 31)]
    if not len(cand):
        return []
    # a candidate must be the local maximum of +-3 ms
    for i in cand:
        if le[i] < le[i - 3:i + 4].max():
            continue
        pre = np.median(le[i - 31:i - 2])
        post = np.median(le[i + 4:i + 31])
        near = max(le[i - 2], le[i + 2])                   # a click is over in 2 ms; a hit is not
        over = le[i] - max(pre, post)
        if over >= thresh_db and le[i] - near >= 8:
            out.append(((i + 0.5) * hop / SR, float(over), float(le[i])))
    return out


def edge_click(m, t, side):
    """High-frequency energy in the 4 ms around an edit point against the loudest 4 ms of the music beside it
    (the 60 ms before a point where sound stops, the 60 ms after one where it starts). Over +6 dB = a click."""
    d2 = np.diff(m, 2)
    w = int(0.004 * SR)
    i = int(t * SR)
    a, b = max(i - w // 2, 0), min(i + w // 2, len(d2))
    if b - a < w // 2:
        return None
    here = rms(d2[a:b])
    lo, hi = (max(i - int(0.064 * SR), 0), max(i - w, 0)) if side == "stop" else (min(i + w, len(d2)), min(i + int(0.064 * SR), len(d2)))
    if hi - lo < w:
        return None
    e = env(d2[lo:hi], w, w // 2)
    ref = float(e.max()) if len(e) else 0.0
    if here < 3e-4:
        return -99.0
    return db(here) - db(max(ref, 1e-6))


def onsets(m, t0, t1):
    """Times in [t0, t1] where the level jumps 6 dB or more over the 30 ms before it (10 ms windows, 2.5 ms steps)."""
    a, b = max(int((t0 - 0.05) * SR), 0), min(int((t1 + 0.02) * SR), len(m))
    win, hop = int(0.010 * SR), int(0.0025 * SR)
    e = env(m[a:b], win, hop)
    if len(e) < 20:
        return []
    le = 20 * np.log10(np.maximum(e, 1e-7))
    out = []
    for i in range(12, len(e)):
        before = np.mean(le[i - 12:i - 3])
        if le[i] - before >= 6 and le[i] > -50 and le[i] >= le[max(i - 2, 0):i + 3].max():
            t = (a + i * hop) / SR + win / SR * 0.5 - 0.005
            if t0 <= t <= t1 and (not out or t - out[-1][0] > 0.02):
                out.append((t, float(le[i] - before)))
    return out


def silences(x, min_s=0.08, thr_db=-60.0):
    m = np.abs(x).max(1)
    hop = SR // 200
    n = len(m) // hop
    if not n:
        return []
    pk = m[:n * hop].reshape(n, hop).max(1)
    q = pk < 10 ** (thr_db / 20)
    out, i = [], 0
    while i < n:
        if q[i]:
            j = i
            while j < n and q[j]:
                j += 1
            if (j - i) * hop / SR >= min_s:
                out.append((i * hop / SR, j * hop / SR))
            i = j
        else:
            i += 1
    return out


def stems_from_edl(edl_path):
    """Timeline facts and the mix's stems, from the renderer's own code."""
    sys.path.insert(0, HERE)
    import render as R
    edl = json.load(open(edl_path))
    r = R.Render(edl, edl_path, draft=False, keep=False, cache=False)
    r.validate()
    r.choose_format()
    r.build_timeline()
    r.tmp = r.make_tmp()
    try:
        r.build_audio()
    finally:
        shutil.rmtree(r.tmp, ignore_errors=True)
    fps = r.fpsf
    info = {"total": r.total, "fps": fps, "cuts": [it["f0"] / fps for it in r.items][1:], "mute": [list(map(float, s)) for s in (edl.get("music") or {}).get("mute", [])],
            "music": edl.get("music") or {}, "sfx": [(os.path.basename(s), at, y) for s, at, y in r.stems["sfx_each"]],
            "speech": [], "nat": [], "card": None, "loop": float((edl.get("music") or {}).get("fade_out", 0.6)) == 0,
            "guide": bool((edl.get("music") or {}).get("guide")), "mute_eff": r.stems.get("mute_eff", []),
            "throw": r.stems.get("throw", [])}
    for it in r.items:
        c = it["c"]
        if it["kind"] == "clip" and float(c.get("nat", 0) or 0) > 0:
            a = it["f0"] / fps - float(c.get("a_lead", 0))
            b = (it["f0"] + it["nf"]) / fps + float(c.get("a_tail", 0))
            (info["speech"] if float(c["nat"]) >= 0.5 else info["nat"]).append((max(a, 0), min(b, r.total), it["idx"]))
        if it["kind"] == "black" and c.get("signoff"):
            info["card"] = it["f0"] / fps
        if it["kind"] == "clip" and str(c.get("why", "")).lower().startswith("endcard") and it is r.items[-1]:
            info["card"] = it["f0"] / fps
    g = 10 ** (float(r.stems.get("gain_db", 0.0)) / 20)
    st = {k: (v * g if isinstance(v, np.ndarray) and k != "music_src" else v) for k, v in r.stems.items() if k != "sfx_each"}
    info["sfx"] = [(n, at, y * g) for n, at, y in info["sfx"]]
    return info, st


def main():
    a = sys.argv[1:]
    if not a or "-h" in a or "--help" in a:
        print(__doc__)
        return 0
    if not shutil.which("ffmpeg"):
        sys.exit("sound_qc.py: ffmpeg not found on PATH")
    opt, pos, k = {}, [], 0
    while k < len(a):
        if a[k] in ("--edl", "--sections", "--drop", "--json"):
            if k + 1 >= len(a):
                sys.exit(__doc__.split("\n\n")[0])
            opt[a[k]] = a[k + 1]
            k += 2
        elif a[k].startswith("--"):
            sys.exit(f"sound_qc.py: unknown option {a[k]}\n" + __doc__.split("\n\n")[0])
        else:
            pos.append(a[k])
            k += 1
    if len(pos) != 1:
        sys.exit(__doc__.split("\n\n")[0])
    film = pos[0]
    if not os.path.exists(film):
        sys.exit(f"sound_qc.py: not found: {film}")
    x = decode(film)
    N = len(x)
    dur = N / SR
    m = x.mean(1)
    res, fails, data = [], 0, {"file": film, "dur": round(dur, 3)}

    def say(ok, name, text, **kv):
        nonlocal fails
        fails += ok is False
        tag = "PASS" if ok is True else "FAIL" if ok is False else ok          # ok may be "WARN" or "NOTE"
        res.append(f"{tag}  {name:9s} {text}")
        data.setdefault("checks", []).append(dict(check=name, result=tag, text=text, **kv))

    info, st = None, None
    if "--edl" in opt:
        try:
            info, st = stems_from_edl(opt["--edl"])
        except SystemExit:
            raise
        except Exception as ex:                             # the film is still checked without the edit list
            say("NOTE", "edit list", f"could not be read ({type(ex).__name__}: {ex}); checks that need it are skipped")
            info = None
    peak = float(np.abs(x).max()) if N else 0.0
    if peak < 1e-4:
        say("NOTE", "sound", "the file is silent: nothing to check (a picture lock cut to a guide track?)")
        print(f"{film}  {dur:.2f} s")
        print("\n".join(res))
        return 0
    loud = loud_ref(x)
    hi = band(x, lo=500)
    loud_hi = loud_ref(hi)

    # ---- clipping
    full = (np.abs(x) >= 0.999).any(1)
    runs, i = 0, 0
    idx = np.where(full)[0]
    if len(idx):
        brk = np.where(np.diff(idx) > 1)[0]
        starts = np.concatenate([[0], brk + 1])
        ends = np.concatenate([brk, [len(idx) - 1]])
        runs = int(((ends - starts + 1) >= 3).sum())
        first = idx[starts[np.argmax((ends - starts + 1) >= 3)]] / SR if runs else None
    say(runs == 0, "clipping", f"sample peak {db(peak):.1f} dBFS, " + (f"{runs} run(s) of 3+ samples at full scale, first at {first:.2f} s"
                                                                       if runs else "no run of samples at full scale"), runs=runs)
    # clipped, then turned down: flat tops under full scale, in the film or (with --edl) in the music file itself
    for what, sig in (("the film", x),) + ((("the music file", st["music_src"]),) if st and st.get("music_src") is not None else ()):
        ft_n, ft_lv, ft_t = flat_tops(sig)
        if ft_n >= 20:
            say("WARN", "flat-tops", f"{what} has {ft_n} flat-topped peaks (4 or more equal samples in a row) near {db(ft_lv):.1f} dBFS, "
                f"first at {ft_t:.2f} s: it was clipped before it was turned down, which sounds as distortion. Use a clean "
                "copy of the track", flat=ft_n)
    # ---- one channel dead or far down
    lv_l, lv_r = db(rms(x[:, 0])), db(rms(x[:, 1]))
    if abs(lv_l - lv_r) > 20:
        say("WARN", "channels", f"left {lv_l:.0f} dBFS, right {lv_r:.0f} dBFS: one side is {'silent' if min(lv_l, lv_r) < -80 else 'far down'}. "
            "On headphones the film plays in one ear: check the source track and the export", left=round(lv_l, 1), right=round(lv_r, 1))
    # ---- dc
    dc = x.mean(0)
    say(True if np.abs(dc).max() < 0.003 else "WARN", "dc", f"offset L {dc[0] * 100:+.2f}% R {dc[1] * 100:+.2f}% of full scale"
        + ("" if np.abs(dc).max() < 0.003 else ": a constant offset thumps at every start and stop; high-pass the source"))
    # ---- mono
    L, Rr = x[:, 0].astype(np.float64), x[:, 1].astype(np.float64)
    pw = np.sqrt((np.mean(L * L) + np.mean(Rr * Rr)) / 2)
    fold = db(rms((L + Rr) / 2)) - db(pw)
    corr = float(np.mean(L * Rr) / max(np.sqrt(np.mean(L * L) * np.mean(Rr * Rr)), 1e-12))
    w = SR
    worst, worst_t = 1.0, 0.0
    for s0 in range(0, N - w + 1, w // 2):
        l_, r_ = L[s0:s0 + w], Rr[s0:s0 + w]
        p = np.sqrt(np.mean(l_ * l_) * np.mean(r_ * r_))
        if p > (loud * 0.05) ** 2:
            c = float(np.mean(l_ * r_) / p)
            if c < worst:
                worst, worst_t = c, s0 / SR
    # a quarter second is enough to hear a hole on a mono speaker: the same test in 0.25 s windows
    w4 = SR // 4
    short, short_t = 1.0, 0.0
    for s0 in range(0, N - w4 + 1, w4 // 2):
        l_, r_ = L[s0:s0 + w4], Rr[s0:s0 + w4]
        p = np.sqrt(np.mean(l_ * l_) * np.mean(r_ * r_))
        if p > (loud * 0.1) ** 2:
            c = float(np.mean(l_ * r_) / p)
            if c < short:
                short, short_t = c, s0 / SR
    ok = True if fold > -4.5 and worst > -0.3 and short > -0.8 else "WARN"
    say(ok, "mono", f"summed to mono the film loses {-fold:.1f} dB (0 = identical channels, 3 = unrelated, more = out of phase); "
        f"left/right correlation {corr:+.2f}, worst second {worst:+.2f} at {worst_t:.1f} s, worst quarter second {short:+.2f} at {short_t:.2f} s"
        + ("" if ok is True else ": part of the sound cancels on a phone speaker or a mono club system"), fold_db=round(fold, 2), corr=round(corr, 3),
        worst_quarter=round(short, 2))
    # ---- start
    first_ms = float(np.abs(x[:48]).max())
    say(True if first_ms < max(0.02, 0.1 * peak) else "WARN", "start", f"first millisecond peaks at {db(first_ms):.0f} dBFS"
        + ("" if first_ms < max(0.02, 0.1 * peak) else ": the film starts at level, which clicks; it needs a short fade-in"))
    # ---- opening on a phone speaker
    n3 = min(int(3 * SR), N)
    op = rms(hi[:n3])
    rel = db(op) - db(loud_hi)
    full_rel = db(rms(x[:n3])) - db(loud)
    ok = True if db(op) > -45 and rel > -25 else "WARN"
    say(ok, "opening", f"first {n3 / SR:.0f} s above 500 Hz: {db(op):.0f} dBFS, {-rel:.0f} dB under the film's loudest 3 s in that band "
        f"(full range: {-full_rel:.0f} dB under)"
        + ("" if ok is True else ". On a phone speaker the opening is close to silent: raise \"filter_hz\", let venue sound or a "
           "spoken line carry it, or start the music unfiltered"), hi_dbfs=round(db(op), 1), rel_db=round(rel, 1))
    # ---- clicks
    sp = spikes(m)
    sp = [s for s in sp if s[2] > db(loud) - 45]
    # single samples that tower over loud sound too (the test above needs quiet either side), on each channel
    imp = sorted({round(t, 4): o for c_ in range(2) for t, o in impulses(x[:, c_])}.items())
    imp = [(t, o) for t, o in imp if not any(abs(t - s[0]) < 0.003 for s in sp)]
    drp = dropouts(x - x.mean(0))
    pts = []
    if info:
        for a_, b_ in info["mute"]:
            pts += [(a_, "stop", f"hole start {a_:.2f} s"), (b_, "start", f"hole end {b_:.2f} s")]
        for a_, b_, ci in info["speech"] + info["nat"]:
            pts += [(a_, "start", f"clips[{ci}] sound in {a_:.2f} s"), (b_, "stop", f"clips[{ci}] sound out {b_:.2f} s")]
    bad = []
    for t, side, label in pts:
        if 0.07 < t < dur - 0.07:
            v = edge_click(m, t, side)
            if v is not None and v > 6:
                bad.append(f"{label} (+{v:.0f} dB)")
    if bad or sp or imp or drp:
        txt = []
        if bad:
            txt.append("at edit points: " + ", ".join(bad[:6]))
        if imp:
            txt.append(f"{len(imp)} single-sample jump(s) inside the sound at " + ", ".join(f"{t:.3f} s (x{o:.0f} over its surroundings)"
                                                                                           for t, o in imp[:8]) + (" ..." if len(imp) > 8 else ""))
        if drp:
            txt.append(f"{len(drp)} dead spot(s) of 2-80 ms inside the sound at " + ", ".join(f"{a_:.3f} s ({(b_ - a_) * 1000:.0f} ms)"
                                                                                            for a_, b_ in drp[:8]) + (" ..." if len(drp) > 8 else ""))
        if sp:
            txt.append(f"{len(sp)} isolated spike(s) at " + ", ".join(f"{t:.3f} s (+{o:.0f} dB)" for t, o, _ in sp[:8])
                       + (" ..." if len(sp) > 8 else ""))
        say("WARN", "clicks", "; ".join(txt) + ". Listen at those times; a spike in the middle of a shot may be part of the track",
            spikes=[round(t, 4) for t, _, _ in sp], edges=bad, impulses=[t for t, _ in imp], dropouts=[[round(a_, 4), round(b_, 4)] for a_, b_ in drp])
    else:
        say(True, "clicks", f"no isolated high-frequency spike" + (f"; {len(pts)} sound edit point(s) clean" if pts else
                                                                   " (give --edl to test the edit points themselves)"))
    # ---- hole
    if info and info["mute"]:
        mu = st.get("music_unmuted") if st else None
        mm = mu.mean(1) if mu is not None else None
        for a_, b_ in info["mute"]:
            # the renderer ends a mute early when the music's own hit starts just before the hole's last frame
            b_e = next((be for aa, be in info.get("mute_eff", []) if abs(aa - a_) < 1e-6), b_)
            early = b_e < b_ - 0.001
            # the codec smears sound across its 43 ms block: the last of the music into the start of the silence and
            # a loud hit back into its end. Both are left out, so a hole under about 0.1 s cannot be judged
            i0, i1 = int((a_ + 0.03) * SR), int((b_e - 0.045) * SR)
            # "throw": true rings the last of the music on into the hole (the edit list asks for it): the silence
            # that must hold is then what is left after the tail, the last 60 ms or more before the drop
            thr_ = next((te for ta, te in info.get("throw", []) if abs(ta - a_) < 1e-6), None)
            if thr_ is not None:
                i0 = max(i0, int((thr_ + 0.01) * SR))
            inside = float(np.abs(x[i0:i1]).max()) if i1 > i0 else 0.0
            bits, ok = [f"{(b_e - a_) * 1000:.0f} ms of silence, " + ("nothing at all inside" if inside < 1e-6 else f"loudest sample inside {db(inside):.0f} dBFS")], True
            if thr_ is not None:
                bits[0] = (f"a reverb throw rings {1000 * (thr_ - a_):.0f} ms into the hole (\"throw\" in the edit list), then "
                           f"{max(b_e - thr_, 0) * 1000:.0f} ms before the drop" + (" with nothing in them" if inside < 1e-6 else f", loudest sample {db(inside):.0f} dBFS"))
            if early:
                bits.append(f"the renderer ended the mute {1000 * (b_ - b_e):.0f} ms before the black ends, so the music's hit is whole")
            if inside > 10 ** (-50 / 20):
                ok = "WARN"
                bits.append("NOT silent (an effect, a spoken clip or venue sound runs through it)")
            if mm is not None:
                on = [o for o in onsets(mm, a_ - 0.08, a_ - 0.006)]
                if on:
                    t_on = on[-1][0]
                    ok = "WARN"
                    bits.append(f"a note starts {1000 * (a_ - t_on):.0f} ms before the hole and is chopped (a blip): start the mute at "
                                f"{t_on - 0.012:.3f} s, just before that note, or leave it whole")
                else:
                    pre = db(rms(mm[max(int((a_ - 0.03) * SR), 0):int(a_ * SR)])) - db(loud)
                    bits.append(f"no new note in the 80 ms before it (music there {pre:+.0f} dB against the film's loudest)")
                on2 = [] if early else onsets(mm, b_ - 0.06, b_ + 0.06)
                if on2:
                    big = max(on2, key=lambda o: o[1])
                    off = (big[0] - b_) * 1000
                    if -45 <= off < -4:
                        ok = "WARN"
                        bits.append(f"the first hit of the music sits {-off:.0f} ms BEFORE the hole ends: its attack is muted. End the "
                                    f"mute at {big[0] - 0.006:.3f} s (and the black on that frame)")
                    else:
                        bits.append(f"the music's hit lands {off:+.0f} ms from the hole's end")
            say(ok, "hole", f"{a_:.2f}-{b_:.2f} s: " + "; ".join(bits), span=[a_, b_])
    # ---- the film's sound against the mix the edit list builds
    if info and st is not None and not info.get("guide"):
        parts = [st[k_] for k_ in ("music", "speech", "amb", "sfx") if isinstance(st.get(k_), np.ndarray)]
        ref = sum(p_[:min(len(q) for q in parts)] for p_ in parts).mean(1) if parts else None
        if ref is not None and len(ref) > SR:
            w1, lagmax = SR, int(0.25 * SR)
            lags, low = [], []
            for s0 in range(0, min(len(ref), N) - w1 - lagmax, w1):
                a_ = ref[s0:s0 + w1].astype(np.float64)
                if rms(a_) < 10 ** (-45 / 20):
                    continue
                b_ = m[max(s0 - lagmax, 0):s0 + w1 + lagmax].astype(np.float64)
                nfft = 1 << int(np.ceil(np.log2(len(a_) + len(b_))))
                cc = np.fft.irfft(np.fft.rfft(b_, nfft) * np.conj(np.fft.rfft(a_, nfft)), nfft)[:len(b_) - len(a_) + 1]
                k_ = int(np.argmax(cc))
                e_b = np.sqrt(max(float(np.sum(b_[k_:k_ + w1] ** 2)), 1e-12))
                c_ = float(cc[k_] / (np.sqrt(float(np.sum(a_ ** 2))) * e_b))
                lag = (k_ - min(s0, lagmax)) / SR * 1000
                (lags if c_ >= 0.5 else low).append((s0 / SR, lag, c_, s0))
            if lags:
                med_ = float(np.median([l_[1] for l_ in lags]))
                def at_lag(s0, lag_ms):                     # how well a window matches at a given lag
                    k0 = s0 + int(round(lag_ms * SR / 1000))
                    if k0 < 0 or k0 + w1 > N:
                        return 0.0
                    a_, b_ = ref[s0:s0 + w1].astype(np.float64), m[k0:k0 + w1].astype(np.float64)
                    return float(np.sum(a_ * b_) / max(np.sqrt(np.sum(a_ ** 2) * np.sum(b_ ** 2)), 1e-12))
                # a steady tone matches at many lags: a window only "slips" when it fits clearly worse where the rest sit
                off = [l_ for l_ in lags if abs(l_[1] - med_) > 4 and at_lag(l_[3], med_) < l_[2] - 0.15]
                ok = True if not off and abs(med_) <= 12 and len(low) <= max(1, len(lags) // 5) else "WARN"
                say(ok, "mix", f"the film's sound sits {med_:+.1f} ms from the mix the edit list builds, over {len(lags)} one-second "
                    "windows" + (f"; it slips at " + ", ".join(f"{t:.0f} s ({l_ - med_:+.0f} ms)" for t, l_, _, _ in off[:6])
                                 + ": sound was cut out or repeated there (a splice)" if off else "")
                    + (f"; {len(low)} window(s) do not match the mix at all (first at {low[0][0]:.0f} s)" if len(low) > max(1, len(lags) // 5) else "")
                    + ("" if abs(med_) <= 12 else ": the sound is out of step with the edit list by more than half a frame"),
                    offset_ms=round(med_, 1), slips=[[round(t, 1), round(l_ - med_, 1)] for t, l_, _, _ in off])
            else:
                say("WARN", "mix", "the film's sound does not match the mix the edit list builds anywhere: is this the film of this edit list?")
    # ---- gaps
    sil = [(s0, s1) for s0, s1 in silences(x - x.mean(0)) if s0 > 0.05 and s1 < dur - 0.05]    # an offset is not sound
    planned = info["mute"] if info else []
    unpl = [(s0, s1) for s0, s1 in sil if not any(s0 >= a_ - 0.03 and s1 <= b_ + 0.03 for a_, b_ in planned)]
    if info and info.get("guide"):
        say("NOTE", "gaps", f"{len(sil)} silence(s): guide track left out, a picture lock")
    elif unpl:
        say("WARN" if info else "NOTE", "gaps", f"{len(unpl)} silence(s) of 80 ms or more"
            + (" that no \"mute\" asks for" if info else "") + ": "
            + ", ".join(f"{s0:.2f}-{s1:.2f} s" for s0, s1 in unpl[:6]) + (" ..." if len(unpl) > 6 else "")
            + ("" if info else " (a hole before the drop is meant; give --edl to tell them apart)"), gaps=unpl)
    else:
        say(True, "gaps", "no silence inside the film" + (f" besides the {len(sil)} planned hole(s)" if sil else ""))
    # ---- drop
    drop, how = None, ""
    if "--drop" in opt:
        drop, how = float(opt["--drop"]), "given"
    if drop is None and "--sections" in opt and info and info["music"]:
        try:
            sj = json.load(open(opt["--sections"]))
            off = float(info["music"].get("at", 0)) - float(info["music"].get("start", 0))
            ds = [float(d) + off for d in sj.get("drops", []) if 0.5 < float(d) + off < dur - 0.5]
            if ds:
                drop, how = ds[0], "sections.py"
        except (OSError, ValueError):
            pass
    if drop is None and info and info["mute"]:
        drop, how = info["mute"][0][1], "end of the hole"
    if drop is None:
        e1 = env(power(x), SR, SR // 20)                   # the largest step up between one second and the next
        if len(e1) > 45:
            le = 20 * np.log10(np.maximum(e1, 1e-7))
            step = le[20:] - le[:-20]
            k_ = int(np.argmax(step))
            drop, how = (k_ + 20) / 20.0, "largest step up in level"
    if drop is not None and 0.6 < drop < dur - 0.6:
        def lv(sig, t0, t1):
            return db(rms(sig[max(int(t0 * SR), 0):min(int(t1 * SR), N)]))
        t0 = max(drop - 2.5, 0)
        sx, shi, bed = x, hi, ""
        # (--edl) a spoken line in the setup is levelled to be heard: what must jump is the music and effects under it
        if (info and st is not None and isinstance(st.get("music"), np.ndarray)
                and any(a_ < drop - 0.5 and b_ > t0 for a_, b_, _ in info["speech"])):
            sx = st["music"] + (st["sfx"] if isinstance(st.get("sfx"), np.ndarray) else 0)
            if sx.ndim == 1 and x.ndim == 2:
                sx = np.stack([sx, sx], 1)
            shi, bed = band(sx, lo=500), " (music and effects alone: a spoken clip fills the setup)"
        c_full = lv(sx, drop, drop + 2) - lv(sx, t0, drop - 0.5)
        c_hi = lv(shi, drop, drop + 2) - lv(shi, t0, drop - 0.5)
        setup = ("Hold the setup back: \"music\": {\"filter\": {\"until\": <drop>}} (or the older \"filter_until\"), venue "
                 "sound only, or a spoken line")
        sf0 = st.get("setup_filter") if st is not None else None
        if isinstance(sf0, dict) and abs(float(sf0.get("until", -9)) - drop) < 0.6:
            # the setup is filtered already: advising the filter again helps nobody
            setup = ("The setup is already filtered until this drop" + (
                ", with \"speech\": true: that band keeps 1.5-3 kHz so a spoken line stays whole, and the smaller jump is its "
                "stated price. Take \"speech\" out if no line is spoken there" if sf0.get("speech") else
                ": lower the filter's \"db\" or narrow its \"to_hz\" to hold the setup back further") + ", or start the drop on a louder bar")
        if c_hi < LEAST and c_full < 4:
            ok, tail = "WARN", f": the drop barely jumps (under {LEAST:g} dB above 500 Hz). " + setup
        elif c_hi < LEAST:                                 # a jump in the bass only: a phone speaker plays little under 500 Hz
            ok, tail = "WARN", (f": above 500 Hz, which is nearly all a phone speaker plays, the drop rises under {LEAST:g} dB: "
                                "it lands on headphones and hardly at all on a phone. " + setup)
        else:
            ok, tail = True, ""
        say(ok, "drop", f"at {drop:.2f} s ({how}): the 2 s after are {c_full:+.1f} dB against the 2 s before, {c_hi:+.1f} dB above 500 Hz"
            + bed + tail, full_db=round(c_full, 1), hi_db=round(c_hi, 1), at=drop, least_db=LEAST)
    else:
        say("NOTE", "drop", "no drop time known (give --sections or --drop T)")
    # ---- what the setup filter costs where consonants sit (a spoken line inside the music file pays it)
    sf = st.get("setup_filter") if st is not None else None
    if isinstance(sf, dict) and sf.get("consonant_db") is not None:
        a_ = float((info["music"] or {}).get("at", 0) or 0)
        b_ = float(sf["until"]) - float(sf.get("open_s", 0))
        seg = x[max(int(a_ * SR), 0):min(int(b_ * SR), N)]
        here = db(rms(band(seg, lo=1500, hi=3000))) if len(seg) > SR // 4 else None
        shape = (f"{sf['from_hz']:g}-{sf['to_hz']:g} Hz" if sf["kind"] == "band" else f"under {sf['to_hz']:g} Hz" if sf["kind"] == "lp"
                 else f"over {sf['from_hz']:g} Hz") + (f" at {sf['db']:+g} dB" if sf.get("db") else "")
        cost = float(sf["consonant_db"])
        spoken = any(a2 < b_ and b2 > a_ for a2, b2, _ in info["speech"])
        say("NOTE", "setup", f"the music is held to {shape} until {sf['until']:g} s ("
            + ("the speech-safe band, \"speech\": true" if sf.get("speech") else "the default band" if sf["kind"] == "band" and (sf.get("from_hz"), sf.get("to_hz"), sf.get("db")) == (250, 1500, -4)
               else "a band of your own" if sf["kind"] == "band" else "as asked")
            + f"). At 1.5-3 kHz, where consonants sit, the setup is {cost:+.1f} dB against the unfiltered music (from the mix the edit list builds)"
            + ("" if here is None else f"; the film measures {here:.0f} dBFS there")
            + ("" if sf.get("speech") or spoken or cost > -4 else ". If a spoken line is part of the music file, the line is thinned by "
               "that much: \"filter\": {\"until\": t, \"speech\": true} keeps the band the words need, and the drop then rises less")
            + ". Nobody has heard whether a word is understood", consonant_db=cost, speech=bool(sf.get("speech")),
            film_dbfs=None if here is None else round(here, 1))
    # ---- effects against the music
    if info and info["sfx"] and st is not None and st.get("music") is not None:
        mus = st["music"]
        edges = [(40, 120), (120, 350), (350, 1000), (1000, 3000), (3000, 9000)]
        for name, at, y in info["sfx"]:
            a0 = int(round(at * SR))
            n = min(len(y), N - a0)
            if n < 256:
                continue
            ym = y[:n].mean(1)
            e_ = env(ym, 480, 240)
            if not len(e_) or e_.max() <= 0:
                continue
            act = np.where(e_ > e_.max() * 10 ** (-20 / 20))[0]
            s0, s1 = act[0] * 240, min(act[-1] * 240 + 480, n)
            # a hit (half its peak within 0.15 s) is heard in its attack, not in its tail: it is judged over its
            # first 0.15 s, where it has to stand over the music. A riser or a swell is judged over all of it
            pk_ = np.abs(y[:n]).max(1)
            on_ = int(np.argmax(pk_ > 0.5 * pk_.max()))
            is_hit = on_ < int(0.15 * SR)
            if is_hit:
                s0, s1 = on_, min(on_ + int(0.15 * SR), n)
            seg_s, seg_m = y[s0:s1].mean(1), mus[a0 + s0:a0 + s1].mean(1)
            if len(seg_m) < len(seg_s):
                seg_s = seg_s[:len(seg_m)]
            if rms(seg_m) < 1e-5:
                say(True, "effects", f"{name} at {at:.2f} s: nothing under it, heard", sfx=name, at=at)
                continue
            tot_r = db(rms(seg_s)) - db(rms(seg_m))
            if tot_r < -40:                                 # 40 dB under everything else: no band saves it
                say("WARN", "effects", f"{name} at {at:.2f} s: {tot_r:.0f} dB against the music as a whole: masked, nobody hears it. "
                    "Raise its gain or cut it", sfx=name, at=at, best_db=round(tot_r, 1))
                continue
            best, bestb, hi_r = -99.0, None, -99.0
            for lo_, hi_ in edges:
                rs, rm = rms(band(seg_s, lo_, hi_)), rms(band(seg_m, lo_, hi_))
                if rs < rms(seg_s) * 0.1:
                    continue
                r_ = db(rs) - db(max(rm, 1e-7))
                if r_ > best:
                    best, bestb = r_, (lo_, hi_)
            hi_r = db(rms(band(seg_s, 500))) - db(max(rms(band(seg_m, 500)), 1e-7))
            m4 = band(seg_m, 400)
            adds = db(rms(band(seg_s, 400) + m4)) - db(max(rms(m4), 1e-7))     # what the effect adds where a phone plays
            ok = True if best >= -6 else ("WARN" if best < -15 else "NOTE")
            phone = ok is True and hi_r < -12               # heard on headphones, lost on a phone: not a plain PASS
            if phone:
                ok = "WARN" if is_hit else "NOTE"           # a hit is there to land the cut: on a phone this one does not
            say(ok, "effects", f"{name} at {at:.2f} s{' (a hit: its first 0.15 s)' if is_hit else ''}: {best:+.0f} dB against the music "
                f"in its strongest band ({bestb[0]}-{bestb[1]} Hz), {hi_r:+.0f} dB above 500 Hz; with it the sound above 400 Hz is "
                f"{adds:+.1f} dB"
                + (": masked, nobody hears it. Raise its gain or cut it" if ok == "WARN" else
                   ": under the music, felt more than heard" if ok == "NOTE" and not phone else "")
                + (": heard on headphones or a club system, masked on a phone speaker (it has little above 500 Hz: raise its gain, "
                   "pick a brighter effect, or accept it)" if phone else "")
                + (". A hit that is mostly bass adds nothing to the drop on a phone: scripts/packs.py kit picks an impact by the share "
                   "of its attack above 400 Hz" if phone and is_hit else ""), sfx=name, at=at, best_db=round(best, 1), hi_db=round(hi_r, 1),
                adds_db=round(adds, 1), hit=bool(is_hit))
    # ---- speech against the music
    if info and info["speech"] and st is not None:
        for a_, b_, ci in info["speech"]:
            i0, i1 = int(a_ * SR), int(b_ * SR)
            sp_ = band(st["speech"][i0:i1].mean(1), 300, 3400)
            mu_ = band((st["music"][i0:i1] + st["sfx"][i0:i1]).mean(1), 300, 3400) if st.get("music") is not None else np.zeros(1)
            e_s = env(sp_, 4800, 2400)
            if not len(e_s) or e_s.max() < 1e-5:
                say("WARN", "speech", f"clips[{ci}] {a_:.2f}-{b_:.2f} s: marked as speech (\"nat\" 0.5 or more) but nothing sounds in the speech band")
                continue
            act = e_s > e_s.max() * 0.25                   # while someone is talking, not in the pauses
            e_m = env(mu_, 4800, 2400)[:len(e_s)]
            if len(e_m) < len(e_s):
                e_m = np.pad(e_m, (0, len(e_s) - len(e_m)))
            s_l, m_l = float(np.sqrt(np.mean(e_s[act] ** 2))), float(np.sqrt(np.mean(e_m[act] ** 2)))
            if m_l < 1e-5:
                say(True, "speech", f"clips[{ci}] {a_:.2f}-{b_:.2f} s: voice at {db(s_l):.0f} dBFS, no music under it")
                continue
            d_ = db(s_l) - db(m_l)
            ok = True if d_ >= 10 else ("WARN" if d_ < 6 else "NOTE")
            say(ok, "speech", f"clips[{ci}] {a_:.2f}-{b_:.2f} s: the voice is {d_:+.0f} dB against the music in the speech band (300-3400 Hz)"
                + (": it fights the music. Duck deeper (\"duck\": 14 on the clip) or lower the music there" if ok == "WARN" else
                   ": readable, not clear; consider \"duck\": 13" if ok == "NOTE" else ""), clip=ci, snr_db=round(d_, 1))
    elif info and not info["speech"]:
        say("NOTE", "speech", "no clip is marked as speech (\"nat\" 0.5 or more). A line that is part of the music file itself "
            "cannot be separated from it: listen")
    # ---- ending
    tail = db(rms(x[max(N - int(0.07 * SR), 0):max(N - int(0.012 * SR), 1)]))
    before = db(rms(x[max(N - int(1.2 * SR), 0):max(N - int(0.7 * SR), 1)]))
    e2 = env(power(x), 2400, 1200)
    le2 = 20 * np.log10(np.maximum(e2, 1e-7))
    above = np.where(le2 > db(loud) - 12)[0]
    fade_s = dur - (above[-1] * 1200 + 2400) / SR if len(above) else dur
    if info and info["loop"]:
        say("NOTE", "ending", f"\"fade_out\": 0 (a loop): the film stops at {tail:.0f} dBFS on purpose")
    elif tail > db(loud) - 18 and tail > -40:
        say("WARN", "ending", f"cut dead: the last 60 ms are at {tail:.0f} dBFS ({before:.0f} a second earlier), only {db(loud) - tail:.0f} dB under "
            "the film's loudest passage. Give the music a \"fade_out\" (0.6 s or more), or end on the track's own ending", tail_dbfs=round(tail, 1))
    else:
        say(True, "ending", f"last 60 ms at {tail:.0f} dBFS ({before:.0f} a second earlier); the sound last stood within 12 dB of the "
            f"film's loudest passage {max(fade_s, 0):.2f} s before the end", tail_dbfs=round(tail, 1), fade_s=round(max(fade_s, 0), 2))
    print(f"{film}  {dur:.2f} s" + ("" if info else "  (no --edl: edit points, hole, effects and speech are not tested)"))
    print("\n".join(res))
    print("not checked: whether the music suits the film, how an effect sounds, whether a word is understood. Listen.")
    if "--json" in opt:
        json.dump(data, open(opt["--json"], "w"), indent=1, default=float)
    return 1 if fails else 0


if __name__ == "__main__":
    try:                                                 # "<script> -h | head": the reader left; no traceback
        code = main()
        sys.stdout.flush()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        code = 0
    sys.exit(code)
