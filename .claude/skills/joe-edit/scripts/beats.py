#!/usr/bin/env python3
"""beats.py <audio-or-video> [--start S] [--dur D] [--json FILE] [--bpm-hint N] [--shift-half] [--sections s.json]
— tempo, beat grid, downbeats and onsets, as JSON.
(-h prints the options. Exit 2 with a one-line message when the file has no sound, under 2 s of it, or cannot be read.)
numpy only: band-weighted spectral-flux onsets, fractional-lag comb tempo with a prior around 120 bpm, a
least-squares fit of the period to the onsets, then the PHASE from a kick-weighted envelope (bass onsets count 15
times the rest), so the grid sits on the kick and not on an off-beat bass note or hat. Times are seconds in the track.

  bpm, beat_s      tempo and beat length; "alt_bpm" lists the half/double reading (70 can read as 140, 170 as 85:
                   the grid still lands on beats, pick the reading that suits the cut)
  candidates       the tempi the onsets support, strongest first: [{bpm, score}] with score 1.0 for the one chosen
  margin           how far the best tempo that is NOT a half or double of the chosen one falls behind it (0-1)
  ambiguous        true when margin is under 0.15: a 2:3 or 3:4 reading fits almost as well and this script cannot
                   tell which a listener would tap. Nothing is changed for you: check by ear, then --bpm-hint N
  beats, downbeats the grid; downbeats = every fourth beat
  downbeat_from    "drop": bar one is the beat on the nearest stable drop of --sections s.json (anchored);
                   "kick_accent": the beat of each four that carries the most kick (a guess, right on about half
                   of the test tracks)
  confidence       comb strength of the tempo. Below about 0.45 the track has no steady tempo in this window
                   (an intro, a tempo change): run it per section with --start/--dur and do not quote the bpm.
                   0 with "bpm": null and a "note" when there are fewer than 8 onsets (a tone, a pad, silence);
                   capped at 0.2 when under 30% of the grid's beats have an onset on them (beats_on_onsets)
  max_drift_ms     the furthest any 16-beat stretch of kicks sits from the one-tempo grid. Over about 25 the tempo
                   is not constant
  segments         only when the tempo changes: [{start, end, beat_s, offset}], one grid per stretch; "beats" then
                   follows them, snap.py uses the one under each cut, and max_drift_ms is what is left after it
                   Two kinds are found: a step of under 1% (a re-fit of one grid), and a change of 3-22% that
                   holds for 24 s or more ("tempo_change": true; read in 16 s windows, so its edge is known to
                   about 8 s). Shorter or slower changes are NOT followed: listen where max_drift_ms is high
  unreliable       [[from, to]] with a tempo change: the stretch where one tempo hands over to the next. There
                   are no beats there and snap.py moves no cut inside it
  hits             the 12 strongest onsets: [{t, band, strength}], band = low (kick, bass), mid (snare, clap,
                   voice) or high (hats), strength 0-1 against the strongest
  onsets           every onset, same form (snap.py --grid hits measures cuts against these)
  edl_beat         paste into the EDL as "beat" when the EDL's music "start" equals --start and music "at" is 0;
                   otherwise offset = (a beat time) - music.start + music.at. With "segments" it is the first one

  --bpm-hint N     take the tempo within 4% of N (when you know it, or "ambiguous" is true)
  --shift-half     move the grid half a beat (when a listen says it sits on the off-beat)
  --sections FILE  sections.py result for the same file and window: anchors bar one to its drops

Measured on the 11 synthetic tracks of tests/synth.py (house with an off-beat bass, with a kick click, techno, trap
140, afrobeats 100, drum and bass 174, swung garage, a kick-through build, a filter opening, a 3 s lead, a 0.8%
tempo step; `selftest.py --only music` prints the numbers): the tempo is right on 10 and reads 116 for the 174 drum
and bass (2:3, flagged "ambiguous"); where the tempo is right the grid sits within 10 ms of the true beat on all 10
(before the kick-weighted phase, 7 of them sat half a beat out); the tempo step is found within a bar. Bar one
from the kick accent alone is right on 8 of 10; with --sections it is right wherever sections.py found the drop.
Not checked against human-tapped beats on real tracks: nobody has heard these grids.

This script owns tempo and the beat grid (snap.py and the EDL "beat" read it). Song structure and DROP times come
from sections.py, which searches for drops under this tempo and under its own coarse one."""
import json, subprocess, sys
try:
    import numpy as np
except ImportError:
    sys.exit("beats.py: needs numpy (python3 -m pip install numpy)")

SR, HOP, WIN = 22050, 256, 1024
FPS = SR / HOP
LAT = (WIN / 2 + HOP / 2) / SR + 0.015          # flux[i] = frame i+1 minus frame i; rise is centred here (calibrated on clicks)
KICK_WEIGHT = 15.0                              # bass onsets against the rest when the grid's phase is placed
AMBIGUOUS = 0.15                                # margin under this = another tempo family fits nearly as well
DRIFT_MS = 25.0                                 # a 16-beat stretch this far off the one-tempo grid = look for a tempo change


def onset_env(x):
    """(flux, low, raw, kick, bands): the combined onset envelope, the normalised low band, the raw summed rise,
    the kick-weighted envelope the phase is read from, and the three normalised bands."""
    n = 1 + (len(x) - WIN) // HOP
    idx = np.arange(WIN)[None, :] + HOP * np.arange(n)[:, None]
    mag = np.abs(np.fft.rfft(x[idx] * np.hanning(WIN), axis=1))
    d = np.maximum(np.diff(np.log1p(100 * mag), axis=0), 0)
    f = np.fft.rfftfreq(WIN, 1 / SR)
    k = int(FPS * 0.5) | 1
    def band(m):                                             # each band normalised: kick/snare count as much as hats
        e = d[:, m].sum(axis=1); e = np.maximum(e - np.convolve(e, np.ones(k) / k, "same"), 0)
        return e / (e.std() + 1e-9)
    low, mid, high = band(f < 150), band((f >= 150) & (f < 2500)), band(f >= 2500)
    flux = 1.5 * low + mid + 0.7 * high
    raw = d.sum(axis=1)
    dl = np.maximum(np.diff(mag, axis=0), 0)                 # the rise in plain magnitude, for naming an onset's band
    lin = [dl[:, m].sum(axis=1) for m in (f < 150, (f >= 150) & (f < 2500), f >= 2500)]
    # The kick envelope is read the way sections.py reads it: a longer window (2048/512) and a nearly linear
    # spectrum. On the short compressed one above, an off-beat bass note that ends as the kick starts hides the
    # kick's rise and the grid lands half a beat out.
    W2, H2 = 2048, 512
    xx = x if len(x) >= W2 else np.concatenate([x, np.zeros(W2 - len(x), np.float32)])
    n2 = 1 + (len(xx) - W2) // H2
    m2 = np.abs(np.fft.rfft(xx[np.arange(W2)[None, :] + H2 * np.arange(n2)[:, None]] * np.hanning(W2), axis=1))
    l2 = np.log1p(200.0 * m2 / W2)
    d2 = np.maximum(np.diff(np.vstack([l2[:1], l2]), axis=0), 0)
    lowk = d2[:, np.fft.rfftfreq(W2, 1 / SR) < 200].sum(axis=1)
    k2 = int(SR / H2 * 0.75) | 1
    at = (np.arange(n - 1) - 1.5) / 2.0                      # this envelope's frame under each frame of the flux

    def tidy(e):
        e = np.maximum(e - np.convolve(e, np.ones(k2) / k2, "same"), 0)
        cap = np.percentile(e, 97)
        if cap > 0:
            e = np.minimum(e, cap)                           # so a few huge hits cannot place the grid alone
        e = np.interp(at, np.arange(len(e)), e)
        return e / (e.std() + 1e-9)
    return (flux / (flux.std() + 1e-9), low, raw, tidy(d2.sum(axis=1) + KICK_WEIGHT * lowk),
            {"low": low, "mid": mid, "high": high, "lin": lin, "kick": tidy(lowk) if lowk.max() > 1e-6 else np.zeros(n - 1)})


def interp(a, pos):
    pos = np.clip(pos, 0, len(a) - 1.001); i = pos.astype(int); fr = pos - i
    return a[i] * (1 - fr) + a[i + 1] * fr


def acorr(e):
    e = np.convolve(e, np.hanning(7) / np.hanning(7).sum(), "same")      # widen peaks so fractional lags read cleanly
    n = len(e); F = np.fft.rfft(e, 2 * n)
    ac = np.fft.irfft(F * np.conj(F))[:n]
    return ac / (ac[0] + 1e-9) * n / (n - np.arange(n)).clip(n // 4)


def tempo(flux, low, lo=60.0, hi=200.0, hint=None, flat=False):
    n = len(flux)
    if hint:
        lo, hi = hint * 0.96, hint * 1.04
    bpms = np.arange(lo, hi, 0.05); per = 60 * FPS / bpms
    sc = np.zeros(len(bpms))
    for ac, wb in ((acorr(flux), 1.0), (acorr(low), 1.0)):               # full band + kick band (kick decides 2:3 ties)
        for k in (1, 2, 4, 8):                                           # duple comb: beat, 2 beats, bar, 2 bars
            sc += wb * (2.0 if k == 1 else 1.0) * interp(ac, np.minimum(k * per, n - 2)) * (k * per < n * 0.75)
    prior = 1.0 if hint or flat else np.exp(-0.5 * (np.log2(bpms / 120.0) / 0.7) ** 2)
    s = sc.clip(0) * prior; i = int(np.argmax(s))
    return float(bpms[i]), float(sc[i] / 10), bpms, s


def tempo_candidates(bpms, s, best):
    """Local maxima of the tempo score, strongest first, and the margin to the best one of another family."""
    top = float(s.max()) or 1.0
    pk = [i for i in range(1, len(s) - 1) if s[i] >= s[i - 1] and s[i] > s[i + 1] and s[i] > 0.05 * top]
    pk.sort(key=lambda i: -s[i])
    out = []
    for i in pk:
        if all(abs(bpms[i] / c["bpm"] - 1) > 0.03 for c in out):
            out.append({"bpm": round(float(bpms[i]), 1), "score": round(float(s[i] / top), 2)})
        if len(out) == 5:
            break
    other = [c["score"] for c in out if all(abs(c["bpm"] / (best * m) - 1) > 0.03 for m in (1.0, 0.5, 2.0))]
    return out, round(1.0 - (max(other) if other else 0.0), 2)


def _peaks(sm, a, b, floor=0.5):
    pk = np.flatnonzero((sm[1:-1] > sm[:-2]) & (sm[1:-1] >= sm[2:]) & (sm[1:-1] > floor)) + 1
    return pk[(pk >= a) & (pk < b)]


def fit_grid(env, bpm, a=0, b=None, span=0.012, steps=97):
    """Period and phase (frames; the phase is the first beat at or after frame a... see below) of the comb that
    collects most of env over frames [a, b), then a least-squares fit of both to the env's peaks.
    Returns (period, phase) with phase = the position of one beat, reduced to [a, a + period)."""
    b = len(env) if b is None else min(b, len(env))
    per = 60 * FPS / bpm
    sm = np.convolve(env, np.hanning(5) / np.hanning(5).sum(), "same")
    best = (-1, per, float(a))
    for p in per * (1 + np.linspace(-span, span, steps)):
        nb = int((b - a - 2) / p) - 1
        if nb < 2:
            continue
        ph = a + np.arange(0, p, 0.25)
        v = interp(sm, ph[:, None] + p * np.arange(nb)[None, :]).sum(axis=1) / nb
        j = int(np.argmax(v))
        if v[j] > best[0]:
            best = (float(v[j]), p, float(ph[j]))
    _, p, ph = best
    pk = _peaks(sm, max(a, 1), min(b, len(sm) - 1))
    for _ in range(2):                                        # snap grid to real onsets, least-squares period+phase
        if len(pk) < 8: break
        y0, y1, y2 = sm[pk - 1], sm[pk], sm[pk + 1]
        t = pk + 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2 - 1e-9)  # parabolic sub-frame peak
        k = np.round((t - ph) / p); r = t - (ph + k * p)
        m = np.abs(r) < 0.12 * p
        if m.sum() < 8: break
        A = np.vstack([k[m], np.ones(m.sum())]).T
        w = sm[pk][m]
        p2, ph2 = np.linalg.lstsq(A * w[:, None], t[m] * w, rcond=None)[0]
        if not (abs(p2 / p - 1) < 0.02):
            break
        p, ph = float(p2), float(ph2)
    return p, a + (ph - a) % p


def kick_phase(kick, p, ph, a=0, b=None):
    """The phase (frames) at period p that collects the most kick-weighted onset energy over [a, b), refined to
    the kick peaks near it. The period is kept."""
    b = len(kick) if b is None else min(b, len(kick))
    sm = np.convolve(kick, np.hanning(5) / np.hanning(5).sum(), "same")
    nb = int((b - a - 2) / p) - 1
    if nb < 2 or sm[a:b].max() <= 0:
        return ph
    cand = a + np.arange(0, p, 0.25)
    v = interp(sm, cand[:, None] + p * np.arange(nb)[None, :]).sum(axis=1)
    ph = float(cand[int(np.argmax(v))])
    pk = _peaks(sm, max(a, 1), min(b, len(sm) - 1))
    if len(pk) >= 8:
        y0, y1, y2 = sm[pk - 1], sm[pk], sm[pk + 1]
        t = pk + 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2 - 1e-9)
        r = t - (ph + np.round((t - ph) / p) * p)
        m = np.abs(r) < 0.08 * p
        if m.sum() >= 6:
            w = sm[pk][m]
            ph += float((r[m] * w).sum() / w.sum())
    return a + (ph - a) % p


def drift(kick, p, ph, a=0, b=None, win=16, hop=4):
    """How far stretches of `win` beats of kicks sit from the grid (p, ph): [(centre frame, offset frames, local
    period)] for the stretches that hold kicks. The search starts mid-track and follows the offset outwards a
    quarter beat at a time, so a half-beat flip (a bar of off-beat bass) is not read as drift while a real tempo
    change is followed as far as it goes."""
    b = len(kick) if b is None else min(b, len(kick))
    sm = np.convolve(kick, np.hanning(5) / np.hanning(5).sum(), "same")
    k0 = int(np.ceil((a - ph) / p)); k1 = int((b - 2 - ph) / p)
    ks = list(range(k0, k1 - win + 1, hop))
    if not ks or sm[a:b].max() <= 0:
        return []

    def local(k, centre, width):
        s0 = ph + k * p
        best = (-1.0, p, centre)
        for q in p * (1 + np.linspace(-0.02, 0.02, 41)):
            # the offset is measured at the stretch's middle, so the period and the offset do not trade
            mid_off = centre + np.arange(-width, width + 0.25, 0.5)
            first = mid_off - (q - p) * (win - 1) / 2.0
            v = interp(sm, (s0 + first)[:, None] + q * np.arange(win)[None, :]).sum(axis=1) / win
            j = int(np.argmax(v))
            if v[j] > best[0]:
                best = (float(v[j]), q, float(mid_off[j]))
        return best

    sup_all = [local(k, 0.0, p / 2)[0] for k in ks]
    floor = 0.4 * float(np.median([v for v in sup_all if v > 0] or [0.0]))
    if floor <= 0:
        return []
    # start where the grid itself fits best (there the offset is near zero by construction), then follow
    near = [local(k, 0.0, p / 8) for k in ks]
    mid = max(range(len(ks)), key=lambda i: near[i][0] if sup_all[i] >= floor else -1.0)
    if sup_all[mid] < floor:
        return []
    rows = {}
    s_, q_, o_ = near[mid]
    rows[mid] = (ph + ks[mid] * p + p * (win - 1) / 2.0, o_, q_)
    for step in (1, -1):
        last, i = o_, mid + step
        while 0 <= i < len(ks):
            s2, q2, o2 = local(ks[i], last, p / 4)
            if s2 >= floor:
                rows[i] = (ph + ks[i] * p + p * (win - 1) / 2.0, o2, q2)
                last = o2
            i += step
    return [rows[i] for i in sorted(rows)]


def split_grid(kick, lowk, p, ph, depth=2, a=0, b=None):
    """([(start frame, end frame, period, phase)], worst drift in ms): one grid, or several when stretches of
    kicks drift over DRIFT_MS from it and grids split at the kink fit clearly better. None for the drift when the
    stretch has no bass onsets to measure."""
    b = len(kick) if b is None else min(b, len(kick))
    dr = drift(lowk, p, ph, a, b)
    if not dr:
        return [(a, b, p, ph)], None
    worst = max(abs(o) for _, o, _ in dr) / FPS * 1000
    if depth <= 0 or worst <= DRIFT_MS or len(dr) < 8 or (b - a) < 48 * p:
        return [(a, b, p, ph)], worst
    c = np.array([r[0] for r in dr]); o = np.array([r[1] for r in dr])
    best = None
    for i in range(3, len(dr) - 2):                            # two straight lines through the offsets
        res = 0.0
        for sl in (slice(0, i), slice(i, None)):
            A = np.vstack([c[sl], np.ones(len(c[sl]))]).T
            res += float(((A @ np.linalg.lstsq(A, o[sl], rcond=None)[0] - o[sl]) ** 2).sum())
        if best is None or res < best[0]:
            best = (res, i)
    if best is None:
        return [(a, b, p, ph)], worst
    cut = int(round(0.5 * (c[best[1] - 1] + c[best[1]])))
    if cut - a < 16 * p or b - cut < 16 * p:
        return [(a, b, p, ph)], worst
    parts, w2 = [], 0.0
    for s0, s1 in ((a, cut), (cut, b)):
        lp = float(np.median([r[2] for r in dr if s0 <= r[0] < s1] or [p]))
        q, qh = fit_grid(kick, 60 * FPS / lp, s0, s1, span=0.004, steps=33)
        qh = kick_phase(kick, q, qh, s0, s1)
        sub, w = split_grid(kick, lowk, q, qh, depth - 1, s0, s1)
        parts += sub; w2 = max(w2, w or 0.0)
    same = len(parts) == 2 and abs(parts[0][2] / parts[1][2] - 1) < 0.002
    if w2 > 0.6 * worst or same:                               # splitting did not help: one grid, and say how far it drifts
        return [(a, b, p, ph)], worst
    return parts, w2


CHANGE_WIN, CHANGE_HOP = 16.0, 4.0              # seconds: the windows a change of tempo is looked for in
CHANGE_MIN, CHANGE_MAX = 0.03, 0.22             # a stretch this far from the headline tempo is another tempo (not its 2:3)


def tempo_stretches(flux, low, bpm):
    """Stretches that run at ANOTHER tempo than bpm (a track that speeds up for its second drop, a mix of two
    songs): [(first frame, last frame, bpm there)], [] when the whole track holds one tempo. Each 16 s window is
    asked for its own best tempo between 0.8x and 1.25x of bpm, with no prior; three windows in a row (24 s) that
    agree on a tempo 3-22% away, and in which bpm itself collects under three quarters of what that tempo does, make
    a stretch. The edges are only known to a few seconds (see "unreliable")."""
    n, W, H = len(flux), int(CHANGE_WIN * FPS), int(CHANGE_HOP * FPS)
    if n < 3 * W:
        return []
    rows = []
    for a in range(0, n - W + 1, H):
        f, l = flux[a:a + W], low[a:a + W]
        if f.std() < 1e-6:
            rows.append((a, None))
            continue
        b, _, bpms, sc = tempo(f / (f.std() + 1e-9), l, lo=bpm * 0.8, hi=bpm * 1.25, flat=True)
        here = float(sc[int(np.argmin(np.abs(bpms - bpm)))])
        far = CHANGE_MIN <= abs(b / bpm - 1) <= CHANGE_MAX
        rows.append((a, b if far and sc.max() > 0 and here < 0.75 * float(sc.max()) else None))
    out, i = [], 0
    while i < len(rows):
        if rows[i][1] is None:
            i += 1
            continue
        j = i
        while j + 1 < len(rows) and rows[j + 1][1] is not None and abs(rows[j + 1][1] / rows[i][1] - 1) < 0.02:
            j += 1
        if j - i + 1 >= 3:
            a0, b0 = rows[i][0], rows[j][0] + W
            # a tail (or a head) shorter than a window cannot be judged on its own: it goes with its neighbour
            out.append((0 if a0 < W // 2 else a0, n if n - b0 < W else b0, float(np.median([r[1] for r in rows[i:j + 1]]))))
        i = j + 1
    return out


def fail(msg):
    sys.stderr.write(f"beats.py: {msg}\n")
    sys.exit(2)


def read_samples(src, start=0.0, dur=None):
    """(mono float samples at SR, None) or (None, why). The ONE way this script reads a file: sections.py reads the
    track through it too when it asks for the tempo, so both print the same bpm (on a near-tie between two tempi,
    samples that differ in the last bit tipped the two scripts to different answers)."""
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-ss", str(start)] + (["-t", str(dur)] if dur else []) + \
          ["-i", src, "-vn", "-map", "0:a:0", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True)
    except OSError as ex:
        return None, f"cannot run ffmpeg: {ex}"
    if r.returncode:
        full = r.stderr.decode("utf-8", "replace").strip()
        err = full.split("\n")[-1][:200]
        return None, f"cannot read sound from {src}" + (": it has no audio stream" if "matches no streams" in full else f": {err}")
    return np.frombuffer(r.stdout[:len(r.stdout) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768, None


def need_ffmpeg(tool):
    """Stop with one plain line when ffmpeg or ffprobe is not installed."""
    import shutil
    miss = [x for x in ("ffmpeg", "ffprobe") if not shutil.which(x)]
    if miss:
        sys.exit(f"beats.py: {' and '.join(miss)} not found on PATH. Install ffmpeg (apt-get install ffmpeg, or "
                 "brew install ffmpeg); every script in this skill needs it")


def _onset_list(flux, bands, start):
    """Every onset as {t, band, strength}: peaks of the combined envelope at least 80 ms apart."""
    pk = np.flatnonzero((flux[1:-1] > flux[:-2]) & (flux[1:-1] >= flux[2:]) & (flux[1:-1] > 1.0)) + 1
    keep = []
    for i in pk:
        if keep and i - keep[-1] <= FPS * 0.08:
            if flux[i] > flux[keep[-1]]:
                keep[-1] = int(i)
        else:
            keep.append(int(i))
    top = float(max((flux[i] for i in keep), default=1.0)) or 1.0
    out = []
    for i in keep:
        lo_, mi_, hi_ = (float(v[max(i - 2, 0):i + 3].sum()) for v in bands["lin"])
        # by how much plain magnitude rose in each band (the envelopes above are log-compressed: there a snare's
        # faint low end in a bass-less build looks like a kick). A kick or bass note is "low" even with a clap or
        # hat on top; otherwise whichever of the other two rose more
        band = "low" if lo_ >= 0.35 * (lo_ + mi_ + hi_) else "mid" if mi_ >= hi_ else "high"
        out.append({"t": round(start + i / FPS + LAT, 3), "band": band, "strength": round(float(flux[i]) / top, 2)})
    return out


def analyse(x, start=0.0, bpm_hint=None, shift_half=False, drops=None, light=False):
    """x: mono float samples at SR. Returns the result dict (see the top of this file). drops: stable drop times
    (seconds in the track) to anchor bar one to. light=True skips onsets and the tempo-change search (sections.py
    only needs the tempo)."""
    secs = len(x) / SR
    flux, low, raw, kick, bands = onset_env(x)
    # a tempo needs events: count distinct onsets (peaks of the flux well above its floor)
    pk = np.flatnonzero((flux[1:-1] > flux[:-2]) & (flux[1:-1] >= flux[2:]) & (flux[1:-1] > 1.5)) + 1
    onsets = []
    for i in pk:
        if not onsets or i - onsets[-1] > FPS * 0.08:
            onsets.append(int(i))
    quiet = float(np.sqrt(np.mean(x ** 2))) < 1e-4
    # the flux is normalised, so a steady tone's ripple looks like hits: a real onset raises the summed log
    # spectrum by hundreds (clicks, kicks: 400-1800), a 440 Hz sine by under 3
    flat = float(raw.max()) < 25
    if flat:
        onsets = []
    if quiet or flat or len(onsets) < 8:
        few = [{"t": round(start + i / FPS + LAT, 3), "band": "mid", "strength": 1.0} for i in onsets[:12]]
        return {"bpm": None, "beat_s": None, "confidence": 0.0, "alt_bpm": [], "candidates": [], "margin": 0.0,
                "ambiguous": False, "edl_beat": None, "beats": [], "downbeats": [], "downbeat_from": None,
                "max_drift_ms": None, "hits": few, "onsets": few,
                "note": ("silent" if quiet else "a steady sound with no onsets" if flat else
                         f"only {len(onsets)} onsets in {secs:.1f} s") +
                        ": no beat to find here (a tone, a pad, speech or silence). Cut by ear or by sections.py"}
    bpm0, conf, bpms, s = tempo(flux, low, hint=bpm_hint)
    if bpm_hint:
        cands, margin = [{"bpm": round(bpm0, 1), "score": 1.0}], 1.0
    else:
        cands, margin = tempo_candidates(bpms, s, bpm0)
    p, ph = fit_grid(flux, bpm0)
    ph = kick_phase(kick, p, ph)
    unsure = []
    if light:
        segs, worst = [(0, len(flux), p, ph)], None
    else:
        other = tempo_stretches(flux, low, 60 * FPS / p)
        if other:
            # a real change of tempo: one grid for each stretch, fitted on that stretch alone. Where one tempo
            # hands over to the next is known to a few seconds only (and a track usually slides there), so the
            # seconds round each join are listed as "unreliable"
            half_w, cuts_, n_ = int(CHANGE_WIN * FPS / 2), [], len(flux)
            spans, at = [], 0
            for a, b, t_ in other:
                a2, b2 = (0 if a == 0 else a + half_w), (n_ if b >= n_ else b - half_w)
                if a2 - at > 8 * p:
                    spans.append((at, a2, 60 * FPS / p))
                elif spans:
                    a2 = spans[-1][1]
                else:
                    a2 = 0
                spans.append((a2, b2, t_))
                at = b2
            if n_ - at > 8 * p:
                spans.append((at, n_, 60 * FPS / p))
            else:
                spans[-1] = (spans[-1][0], n_, spans[-1][2])
            segs, worst = [], None
            for a, b, t_ in spans:
                m_ = min(half_w // 2, (b - a) // 4)               # fit away from the joins
                fa, fb = (a if a == 0 else a + m_), (b if b == n_ else b - m_)
                q, qh = fit_grid(flux, t_, fa, fb)
                qh = kick_phase(kick, q, qh, fa, fb)
                sub, w = split_grid(kick, bands["kick"], q, qh, 1, fa, fb)
                sub[0] = (a,) + tuple(sub[0][1:])
                sub[-1] = tuple(sub[-1][:1]) + (b,) + tuple(sub[-1][2:])
                segs += [(s0, s1, q_, s0 + (h_ - s0) % q_) for s0, s1, q_, h_ in sub]
                worst = w if worst is None else max(worst, w or 0.0)
                if a:
                    unsure.append((max(a - half_w, 0), min(a + half_w, n_)))
        else:
            segs, worst = split_grid(kick, bands["kick"], p, ph)
    if len(segs) > 1:                                          # the headline tempo is the longest stretch's
        _, _, p, ph = max(segs, key=lambda g: g[1] - g[0])
    bpm = 60 * FPS / p
    lat = LAT
    half = 0.5 if shift_half else 0.0
    pos, seg_out = [], []
    for a, b, q, qh in segs:
        k0 = int(np.ceil((a - qh) / q - half - 1e-9))
        g = qh + q * (half + np.arange(k0, k0 + int((b - a) / q) + 2))
        g = g[(g >= a) & (g < b) & (g < len(flux) - 1)]
        pos += list(g)
        if len(segs) > 1 and len(g):
            seg_out.append({"start": round(start + a / FPS, 3), "end": round(start + b / FPS, 3),
                            "beat_s": round(q / FPS, 5), "offset": round(float(g[0]) / FPS + lat, 4)})
    pos = np.array(pos)
    beats = [round(start + q / FPS + lat, 3) for q in pos]
    # share of beats with an onset within 70 ms: a steady hum or tone has a "tempo" by chance but no hits on it
    on = np.array(onsets, float)
    hit = float(np.mean([np.min(np.abs(on - q)) <= 0.07 * FPS for q in pos])) if len(pos) else 0.0
    if hit < 0.3:
        conf = min(conf, 0.2)
    down, dfrom = 0, "kick_accent"
    lowb = np.array([low[max(int(q) - 2, 0):int(q) + 4].max() for q in pos])   # kick weight per beat
    bar = [float(lowb[o::4].mean()) for o in range(4) if len(lowb[o::4])]
    down = int(np.argmax(bar)) if bar else 0
    is_down = np.zeros(len(beats), bool)
    is_down[down::4] = True
    bt = np.array(beats)
    anchors = []
    for d in drops or []:
        if not len(bt):
            break
        k = int(np.argmin(np.abs(bt - d)))
        if abs(bt[k] - d) <= 0.25 * p / FPS:                   # a drop off the grid cannot say where bar one is
            anchors.append((float(d), k))
    if anchors:
        dfrom = "drop"
        for i in range(len(bt)):
            d, k = min(anchors, key=lambda a_: abs(a_[0] - bt[i]))
            is_down[i] = (i - k) % 4 == 0
    allon = [] if light else _onset_list(flux, bands, start)
    top = sorted(sorted(allon, key=lambda h: -h["strength"])[:40], key=lambda h: h["t"])
    strong = []
    for h in sorted(top, key=lambda h: -h["strength"]):        # strongest hits, at least 0.25 s apart
        if all(abs(h["t"] - g["t"]) > 0.25 for g in strong):
            strong.append(h)
        if len(strong) == 12:
            break
    alts = sorted({round(float(bpm * m), 1) for m in (0.5, 2.0) if 55 <= bpm * m <= 210})
    res = {"bpm": round(bpm, 2), "beat_s": round(p / FPS, 4), "confidence": round(conf, 2), "alt_bpm": alts,
           "candidates": cands, "margin": margin, "ambiguous": bool(margin < AMBIGUOUS),
           "beats_on_onsets": round(hit, 2),
           "edl_beat": {"period": round((segs[0][2] if len(segs) > 1 else p) / FPS, 5),
                        "offset": round(beats[0] - start, 4)} if beats else None,
           "beats": beats, "downbeats": [b_ for b_, f in zip(beats, is_down) if f], "downbeat_from": dfrom,
           "max_drift_ms": None if worst is None else round(worst, 1),
           "hits": sorted(strong, key=lambda h: h["t"]), "onsets": allon}
    if anchors:
        res["downbeat_anchors"] = [round(d, 3) for d, _ in anchors]
    if seg_out:
        res["segments"] = seg_out
    if unsure:
        res["unreliable"] = [[round(start + a / FPS, 2), round(start + b / FPS, 2)] for a, b in unsure]
        res["tempo_change"] = True
    if shift_half:
        res["shifted_half"] = True
    return res


def main():
    import argparse
    ap = argparse.ArgumentParser(
        prog="beats.py", description="Tempo, beat grid, downbeats and onsets of a track, as JSON.",
        epilog="Keys: bpm, beat_s, confidence (under about 0.45 = no steady tempo in this window), alt_bpm, candidates, "
               "margin, ambiguous, beats, downbeats, downbeat_from, max_drift_ms, segments (only on a tempo change), "
               "hits, onsets, edl_beat. Times are seconds in the track. Exit 2 on unreadable input.")
    ap.add_argument("src", help="audio or video file")
    ap.add_argument("--start", type=float, default=0.0, metavar="S", help="start S seconds into the track (default 0)")
    ap.add_argument("--dur", type=float, default=None, metavar="D", help="analyse only D seconds (default: to the end)")
    ap.add_argument("--json", metavar="FILE", help="write the JSON to FILE and print a one-line summary instead")
    ap.add_argument("--bpm-hint", type=float, default=None, metavar="N", help="take the tempo within 4%% of N")
    ap.add_argument("--shift-half", action="store_true", help="move the grid half a beat")
    ap.add_argument("--sections", metavar="FILE", help="sections.py result for the same file: bar one is anchored to its drops")
    a = ap.parse_args()
    need_ffmpeg("beats.py")
    src, start, dur = a.src, a.start, a.dur
    if start < 0 or (dur is not None and dur <= 0):
        fail("--start must be 0 or more and --dur above 0")
    if a.bpm_hint is not None and not 40 <= a.bpm_hint <= 240:
        fail("--bpm-hint must be a tempo between 40 and 240")
    drops = None
    if a.sections:
        try:
            sj = json.load(open(a.sections))
            det = sj.get("drop_details") or []
            drops = [float(d["raw_t"] if "raw_t" in d else d["t"]) for d in det
                     if not d.get("rejected") and d.get("stable", True)]
            if not det:
                drops = [float(v) for v in sj.get("drops") or []]
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as ex:
            fail(f"cannot read --sections {a.sections}: {ex}")
    x, why = read_samples(src, start, dur)
    if x is None:
        fail(why)
    secs = len(x) / SR
    if secs < 2.0:
        fail(f"only {secs:.2f} s of sound" + (f" from {start:g} s" if start else "") +
             ": a tempo needs at least 2 s (is --start past the end of the track?)")
    res = analyse(x, start, a.bpm_hint, a.shift_half, drops)
    if a.sections and res["bpm"] and res["downbeat_from"] != "drop":
        res["note"] = ("no stable drop of --sections sits on this grid (within a quarter of a beat): bar one is still "
                       "the kick-accent guess")
    if a.json:
        try:
            json.dump(res, open(a.json, "w"))
        except OSError as ex:
            fail(f"cannot write {a.json}: {ex}")
        if res["bpm"]:
            print(f"{a.json}: {res['bpm']} bpm (alt {res['alt_bpm']}), confidence {res['confidence']}, "
                  f"{len(res['beats'])} beats, first at {res['beats'][0]} s, bar one from {res['downbeat_from']}")
            if res["ambiguous"]:
                print("  warning: the tempo is ambiguous (margin %.2f): %s fit nearly as well. Check by ear; --bpm-hint N "
                      "sets it" % (res["margin"], ", ".join(str(c["bpm"]) for c in res["candidates"][1:4])))
            if res.get("segments"):
                print("  warning: the tempo changes: %d stretches (%s bpm). Each has its own grid and snap.py uses the one "
                      "under each cut, but a grid is only as good as its stretch is steady: check a beat near every cut "
                      "you snap" % (len(res["segments"]), ", ".join("%.2f" % (60 / g["beat_s"]) for g in res["segments"])))
                for a_, b_ in res.get("unreliable") or []:
                    print("  warning: no grid between %.1f and %.1f s (one tempo hands over to the next there): snap.py "
                          "moves no cut inside it" % (a_, b_))
            elif (res["max_drift_ms"] or 0) > DRIFT_MS:
                print("  warning: some stretches sit %.0f ms off this one-tempo grid (max_drift_ms): the tempo is not "
                      "steady, trust the grid only near where you check it" % res["max_drift_ms"])
            if res.get("note"):
                print("  note: " + res["note"])
        else:
            print(f"{a.json}: " + res["note"])
    else:
        json.dump(res, sys.stdout)
        print()

if __name__ == "__main__":
    main()
