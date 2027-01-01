#!/usr/bin/env python3
"""sections.py <audio-or-video-file> [--json out.json] [--drop-bars N] [--drop T] [--plot]

Song-structure detector for the cut-to-the-song rule: shot length follows the
song's energy, section by section. numpy + ffmpeg only (beats.py beside it
supplies the tempo).

Prints JSON on stdout (and writes it to --json if given, printing a short
summary instead). --plot adds a text picture of loudness, bass, sections and
drops on stderr. --drop-bars N sets how many bars after a drop count as the
burst zone (default 2), never more than 2.5 s. --drop T sets a drop by hand at
T seconds (repeatable): it replaces anything found within a second of it and
the sections are cut there. Use it when a warning below says the drop is not
stable, is only a candidate, or was not found. Only the first audio stream of
the file is analysed. Every run prints the same 15 keys, also for silent or
very short files.

  duration        seconds of audio analysed
  bpm             the tempo, from beats.py: the same number it prints for this
                  file (null if none could be made; on a tempo change, the
                  longest stretch's, with a warning)
  structure_bpm   this script's own coarse reading, the one sections are
                  measured in bars of. It can sit at 2/3 or 4/3 of bpm.
  tempo_readings  [{bpm, from, beat_confidence}] the one or two readings drops
                  were searched under
  bpm_candidates  other tempi the onsets support (coarse). 2/3, 3/2, half and
                  double readings are common and this script cannot tell which
                  one a listener would tap.
  beat_confidence how much onset energy sits on the beat grid versus chance
                  (1.0 = chance, 2+ = a real steady pulse), the higher of the
                  readings. Below 2.0 no drop is reported and no section is
                  called groove; cut by sections and the energy table instead.
  beats           beats.py's grid, seconds. Optional help only: place cuts from
                  drops and sections, not from this grid.
  downbeat_guess  time of the first guessed bar-one beat (a guess)
  downbeat_from   "first_drop" or "low_band_accent", null with no beat grid
  energy          [{t, rms, low, flux}] every 0.5 s. rms and low (below 150 Hz)
                  are dBFS; flux is 0-1 relative to the track's busiest moments.
  sections        [{start, end, label, energy, shot_s}] label is one of
                  intro, build, drop, groove, breakdown, outro. energy is 0-1
                  loudness relative to the loudest sustained part. shot_s is
                  the shot-length band for that label.
  drops           [t, ...] where the bass / full track lands after a quieter
                  stretch. This is the measured onset of the first bass hit,
                  never a grid position: put the first hard image here.
  drop_details    per drop found or considered:
                    t, raw_t       the time (for a bass-in drop both are the
                                   measured onset; a filter-open drop's t is
                                   the beat at or just before it)
                    kind           bass-in | filter-open (a muffled stretch
                                   opens up) | pinned (--drop) |
                                   found-when-trimmed | riser-end | unconfirmed
                    found_under    the tempo readings it was found under
                    stable         true when the search, run again with the
                                   first 0.37 s and 0.81 s of the file cut
                                   off, puts it within 50 ms both times
                    alternatives   other times a reading or a trimmed run gave
                    grid_t, grid_offset_ms   the nearest beat and how far the
                                   drop sits from it
                    lead_s         seconds of audio before it
                    low/rms/high_jump_db, pulse, pickup_t (a short fill and a
                    hole came first; the drop is the landing after the hole)
                    rejected       null, or why it is NOT in "drops": no steady
                                   pulse; a riser-end candidate; seen in only
                                   one trimmed run
  shot_band       {label: [min_s, max_s]}, the bands of rules.md rule 1 (that
                  file wins if they differ). "drop" (0.08-0.35 s bursts) is a
                  window of at most 2.5 s after each drop in which one short
                  burst run may sit, not a stretch to fill with bursts; the
                  rest of that loud stretch is "groove".
  warnings        plain-language caveats for this file: read them. A drop that
                  is not stable, has under 3.5 s before it, sits off the beat
                  grid, or is only a candidate is named here.

How it works: STFT (2048/512 at 22050 Hz) gives per-frame loudness, low-band
(<150 Hz) and high-band (>2 kHz) energy and spectral flux. A drop is a place
where bass rises >= 8 dB against the previous two bars, that stretch was
mostly quiet, the bass lands near the track's top level, mostly stays there
for two bars (judged on a peak-hold envelope, so sparse half-time bass counts)
and the two bars after repeat by the beat or by the bar. "Two bars" needs a
tempo, and one tempo estimate is wrong on trap, drum and bass and afrobeats,
so the search runs under this script's own reading and under beats.py's, and
the results are merged (a drop within 1 s under both counts once). A drop that
neither run on the whole file finds but both trimmed runs put in the same
place is counted (two of three). Section boundaries are the drops plus peaks
of a two-bar before/after novelty curve on (loudness, bass), re-placed on the
linear envelope and snapped to the beat when the grid is trustworthy. A quiet
stretch whose highs rise into a loud one is split into a flat part and a
build. Labels come from level, brightness, pulse and position. Neighbours with
the same label stay separate when their loudness differs by 5 dB or more.
Stereo whose channels cancel in mono is analysed from the left channel.

Measured (tests/synth.py, 11 synthetic tracks with 20 known drops; the numbers
are printed by `selftest.py --only music`): 18 drops found, all within 19 ms
(median 9), none false on those ten tracks. The other two are the kick-through
build: the bass does not jump at its drop, so "drops" holds the two places the
kick came in (wrong) and the real drops appear only as riser-end candidates,
1 and 14 ms off, with a warning. On the music of Joe's four finished films
and one trial track the first drop kept its place (within 50 ms) in 297 of
299 runs with 0 to 33 s cut off the start; the same audio as 48 kHz stereo and
44.1 kHz mono gave the same drop time. Nobody has heard any of this: "right"
here means "where the synthetic drop was put" or "where the untrimmed file put
it".

Limits: where a build starts is only good to about a bar and is missed under
loud crowd noise. Sections are measured under one constant tempo. Labels are
level heuristics, not musical understanding: a drop that is only a melodic
change, with no change in bass, level or brightness, is not seen; music that is
already loud at the first frame has no drop; dialogue ducking the music reads
as a breakdown or build; a drop under 3.5 s into the file is found less surely
(analyse the untrimmed track and subtract the trim).

Exit codes: 0 ok, 2 bad input (missing file, no audio stream, decode failure,
a --drop outside the track).
"""
import json
import math
import subprocess
import sys

try:
    import numpy as np
except ImportError:
    sys.exit("sections.py: needs numpy (python3 -m pip install numpy)")

SR, HOP, WIN = 22050, 512, 2048
FPS = SR / HOP
LOW_HZ, HIGH_HZ = 150.0, 2000.0
LABELS = ("intro", "build", "drop", "groove", "breakdown", "outro")
SHOT_BAND = {
    "intro": [1.5, 3.0],
    "build": [1.0, 2.0],
    "drop": [0.08, 0.35],      # burst shots (2-8 frames at 24-25 fps), window after a drop only
    "groove": [0.5, 1.5],
    "breakdown": [2.0, 6.0],
    "outro": [1.5, 4.0],
}
SILENCE_DB = -60.0             # peak RMS below this = treat the file as silent
DROP_ZONE_MAX_S = 2.5         # the burst window after a drop never runs longer than this
CONF_MIN = 2.0                # beat_confidence below this = no steady pulse: no drops, no groove
HIGH_LREL_DB = -6.5           # peak-hold bass level (vs the track's top) a groove needs
MERGE_DB = 5.0                # same-label neighbours are merged only when their loudness is this close
DROP_JUMP_DB = 8.0             # bass jump needed to call a drop
KICK_WEIGHT = 15.0             # how much bass onsets outweigh the rest when placing the beat grid
RISER_MAX = 2                  # riser-end candidates kept per tempo reading (the strongest)
BUILD_RISE_DB = 6.0            # rise in the highs that makes a pre-drop stretch a build
BEAT_LATENCY = 0.015           # flux peaks ~15 ms before the hit it marks (measured on test kicks)
PULSE_MIN = 0.22               # autocorrelation pulse needed after a drop / in a groove
DROP_PULSE_MIN = 0.40          # ...and after a drop, counting bar-long repeats too (real drops read 0.8-0.95 here,
                               # the one false drop the second tempo reading let in on Joe's films read 0.29)
FILTER_ALONE_DB = 15.0         # a jump in the highs this big is a filter opening whatever the loudness does
LEAD_MIN_S = 3.5               # a drop with less audio than this before it is found unreliably
TRIMS_S = (0.37, 0.81)         # the start is cut by these and the search run again: a drop that moves is not stable
STABLE_S = 0.05                # ...moves by more than this


def die(msg, code=2):
    sys.stderr.write("sections.py: " + msg + "\n")
    sys.exit(code)


def decode(src):
    try:
        p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                            "stream=index", "-of", "csv=p=0", src], capture_output=True, text=True)
    except FileNotFoundError:
        die("ffprobe not found on PATH")
    if p.returncode != 0:
        die("cannot read %r: %s" % (src, (p.stderr.strip().splitlines() or ["unreadable file"])[-1]))
    if not p.stdout.strip():
        die("no audio stream in %r (nothing to analyse)" % src)
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-vn", "-map", "0:a:0", "-ac", "2",
                        "-ar", str(SR), "-f", "s16le", "-"], capture_output=True)
    if r.returncode != 0:
        die("ffmpeg could not decode audio from %r: %s"
            % (src, (r.stderr.decode("utf8", "replace").strip().splitlines() or ["?"])[-1]))
    raw = r.stdout[: len(r.stdout) // 4 * 4]
    st = np.frombuffer(raw, dtype=np.int16).astype(np.float32).reshape(-1, 2) / 32768.0
    if not len(st):
        return np.zeros(0, np.float32), None
    mix = 0.5 * (st[:, 0] + st[:, 1])
    left = st[:, 0]
    e_mix, e_left = float((mix * mix).mean()), float((left * left).mean())
    # channels out of phase cancel in a mono mix: analyse the left channel instead
    if e_left > 1e-9 and 10 * math.log10(max(e_mix, 1e-12) / e_left) < -12.0:
        return np.ascontiguousarray(left), ("left and right channels are out of phase (the mono mix "
                                            "nearly cancels): analysed the left channel only")
    return mix, None


def features(x):
    """Per-frame rms^2, low-band, high-band energy (linear) and spectral flux."""
    if len(x) < WIN:
        x = np.concatenate([x, np.zeros(WIN - len(x), np.float32)])
    n = 1 + (len(x) - WIN) // HOP
    win = np.hanning(WIN).astype(np.float32)
    freqs = np.fft.rfftfreq(WIN, 1.0 / SR)
    lo_bins, hi_bins = freqs < LOW_HZ, freqs >= HIGH_HZ
    norm = float((win ** 2).sum()) * WIN / 2.0       # so a full-scale sine reads about 0.5 power
    lf_bins = freqs < 200.0
    rms2, low, high, flux, lflux = (np.zeros(n) for _ in range(5))
    prev = None
    for a in range(0, n, 2000):
        b = min(n, a + 2000)
        idx = np.arange(WIN)[None, :] + HOP * np.arange(a, b)[:, None]
        mag = np.abs(np.fft.rfft(x[idx] * win, axis=1))
        p = mag ** 2
        rms2[a:b] = p.sum(axis=1) / norm
        low[a:b] = p[:, lo_bins].sum(axis=1) / norm
        high[a:b] = p[:, hi_bins].sum(axis=1) / norm
        lm = np.log1p(200.0 * mag / WIN)
        d = np.diff(np.vstack([prev if prev is not None else lm[:1], lm]), axis=0)
        d = np.maximum(d, 0)
        flux[a:b] = d.sum(axis=1)
        lflux[a:b] = d[:, lf_bins].sum(axis=1)
        prev = lm[-1:]
    return rms2, low, high, flux, lflux


def db(p):
    return 10.0 * np.log10(np.maximum(p, 1e-10))


def smooth(v, w):
    """Centred moving average, window w frames, edges use what is there."""
    w = int(max(1, round(w)))
    if w <= 1 or len(v) < 2:
        return v.astype(float).copy()
    c = np.concatenate([[0.0], np.cumsum(v, dtype=float)])
    i = np.arange(len(v))
    a = np.maximum(0, i - w // 2)
    b = np.minimum(len(v), i + (w - w // 2))
    return (c[b] - c[a]) / (b - a)


def win_mean(c, a, b):
    """Mean of the series whose cumsum-with-leading-zero is c over [a, b) (arrays ok)."""
    return (c[b] - c[a]) / np.maximum(1, b - a)


def onset_curve(flux, lflux):
    """The kick-weighted onset curve the grid is fitted to, or None when there is nothing to fit."""
    flux = flux + KICK_WEIGHT * lflux
    if flux.std() < 1e-9:
        return None
    f = flux - smooth(flux, FPS * 0.75)            # remove slow level changes
    f = np.maximum(f, 0)
    cap = np.percentile(f, 97)
    if cap <= 0:
        return None                                   # a handful of isolated clicks is not a pulse
    return np.minimum(f, cap)                         # so a few huge hits cannot fake a grid


def grid_conf(f, per, ph):
    """How much of the onset curve sits on the grid (per, ph) against chance (1.0 = chance)."""
    n = len(f)
    pos = np.round(ph + per * np.arange(int((n - 1 - ph) / per) + 1)).astype(int)
    pos = pos[pos < n]
    on = np.zeros(n, bool)
    for o in (-1, 0, 1):
        on[np.clip(pos + o, 0, n - 1)] = True
    tot = f.sum()
    return float((f[on].sum() / tot) / (on.mean() + 1e-9)) if tot > 0 else 0.0


def grid_at(flux, lflux, bpm):
    """(period, phase, confidence) of the grid at a tempo measured elsewhere (beats.py), on this script's own
    onset curve. None when the curve is flat."""
    f = onset_curve(flux, lflux)
    if f is None:
        return None
    n = len(f)
    best = None
    for per in np.linspace(0.995, 1.005, 21) * (60.0 * FPS / bpm):
        k = np.arange(int(n / per) + 1)
        ph = np.arange(0, per, 0.5)
        pos = ph[:, None] + per * k[None, :]
        sc = np.interp(pos.ravel(), np.arange(n), f, right=0.0).reshape(pos.shape).sum(axis=1) / max(1, len(k))
        j = int(np.argmax(sc))
        c = grid_conf(f, per, float(ph[j]))
        if best is None or c > best[2]:
            best = (float(per), float(ph[j]), c)
    return best


def tempo(flux, lflux):
    """Returns (period_frames, phase_frames, confidence, candidates) or (None, None, 0, []).
    Bass onsets are weighted up so the grid locks to the kick, not to off-beat hats."""
    n = len(flux)
    lo, hi = int(FPS * 60 / 180), int(math.ceil(FPS * 60 / 70))
    f = onset_curve(flux, lflux) if n >= 4 * hi else None
    if f is None:
        return None, None, 0.0, []
    z = f - f.mean()
    size = 1 << int(math.ceil(math.log2(2 * n)))
    spec = np.fft.rfft(z, size)
    ac = np.fft.irfft(spec * np.conj(spec))[: hi + 1]
    lags = np.arange(lo, hi + 1)
    # mild preference for 90-150 bpm so 70 vs 140 resolves the usual way
    prior = np.exp(-0.5 * (np.log2((60 * FPS / lags) / 122.0) / 0.6) ** 2)
    lag = int(lags[np.argmax(ac[lo:hi + 1] * prior)])
    # other tempi the onsets would also support (55-200 bpm), for the reader to judge
    cands = []
    c_lo, c_hi = int(FPS * 60 / 200), min(int(FPS * 60 / 55), n // 3)
    acw = np.fft.irfft(spec * np.conj(spec))[: c_hi + 2]
    acn = acw / (acw[0] + 1e-12)
    for l in sorted(range(c_lo, c_hi + 1), key=lambda l: -acn[l]):
        if acn[l] >= acn[l - 1] and acn[l] >= acn[l + 1] and acn[l] > 0.1:
            cands.append({"bpm": round(60 * FPS / l, 1), "strength": round(float(acn[l]), 2)})
        if len(cands) == 4:
            break
    best = (-1.0, float(lag), 0.0)
    for per in np.linspace(lag * 0.96, lag * 1.04, 161):
        k = np.arange(int(n / per) + 1)
        ph = np.arange(0, per, 0.5)
        pos = ph[:, None] + per * k[None, :]
        val = np.interp(pos.ravel(), np.arange(n), f, right=0.0).reshape(pos.shape)
        s = val.sum(axis=1) / max(1, len(k))
        j = int(np.argmax(s))
        if s[j] > best[0]:
            best = (float(s[j]), float(per), float(ph[j]))
    _, per, ph = best
    return per, ph, grid_conf(f, per, ph), cands


def pulse(flux_seg, bt=None):
    """0-1: strongest normalised autocorrelation of onsets at a beat-ish lag (70-180 bpm). With bt (frames per
    beat) the lags of two beats and of a bar count too: a swung or syncopated groove repeats by the bar, not by
    the beat."""
    lo, hi = int(FPS * 60 / 180), int(math.ceil(FPS * 60 / 70))
    if len(flux_seg) < 3 * hi:
        return None
    z = flux_seg - smooth(flux_seg, FPS * 0.75)
    z = z - z.mean()
    e = float((z * z).sum())
    if e <= 1e-12:
        return 0.0
    lags = set(range(lo, hi + 1))
    if bt:
        for m in (2.0, 4.0):
            c = m * bt
            if c * 1.03 < len(z) * 0.6:                 # the overlap must still hold most of a bar
                lags |= set(range(int(c * 0.97), int(math.ceil(c * 1.03)) + 1))
    # normalised by the overlap, so a long lag is not marked down for having fewer samples
    return float(max(float((z[:-l] * z[l:]).sum()) / e * len(z) / (len(z) - l) for l in lags if l < len(z)))


def peak_hold(v, bt):
    """Running maximum of v over +-1 beat."""
    pk = v.copy()
    for sh in range(1, int(round(bt)) + 1):
        pk[sh:] = np.maximum(pk[sh:], v[:-sh])
        pk[:-sh] = np.maximum(pk[:-sh], v[sh:])
    return pk


def t_of(frame):
    return (frame * HOP + WIN / 2.0) / SR


def find_drops(low, rms2, high, flux, bt, beats_t):
    """Drop candidates when one beat is bt frames long. beats_t: that reading's grid in seconds (a filter-open
    drop is put on its beat; a bass-in drop keeps its measured onset)."""
    n = len(low)
    bar = 4.0 * bt
    W = int(round(2 * bar))
    if n < int(1.0 * FPS) + int(bar) + 2:
        return []
    low_s, rms_s, high_s = smooth(low, bt), smooth(rms2, bt), smooth(high, bt)
    ref_low, ref_rms = np.percentile(db(low_s), 95), np.percentile(db(rms_s), 95)
    ldb = np.maximum(db(low_s), ref_low - 40.0)
    rdb = np.maximum(db(rms_s), db(rms_s).max() - 50.0)
    hdb = np.maximum(db(high_s), db(high_s).max() - 50.0)
    cl, cr, ch = (np.concatenate([[0.0], np.cumsum(v)]) for v in (ldb, rdb, hdb))
    t = np.arange(n)
    a = np.maximum(0, t - W)
    b = np.minimum(n, t + W)
    ok = (t - a >= int(1.5 * FPS)) & (b - t >= int(bar))
    jl = win_mean(cl, t, b) - win_mean(cl, a, t)
    jr = win_mean(cr, t, b) - win_mean(cr, a, t)
    jh = win_mean(ch, t, b) - win_mean(ch, a, t)
    # level and sustain after the drop are judged on a peak-hold envelope (+-1 beat) so sparse
    # bass (a kick every bar or two, half-time, long 808s with gaps) still counts as "there"
    eldb = np.maximum(db(peak_hold(low_s, bt)), ref_low - 40.0)
    ce = np.concatenate([[0.0], np.cumsum(eldb)])
    post_low = win_mean(ce, t, b)
    near = np.concatenate([[0.0], np.cumsum((eldb >= ref_low - 12.0).astype(float))])
    sustained = win_mean(near, t, b) >= 0.65        # 0.65 lets through music with bar-end stops
    top = post_low >= ref_low - 8.0
    # ...and the stretch before must really be quieter for most of its length, so music that
    # simply starts after half a second of leader is not called a drop
    quiet_l = np.concatenate([[0.0], np.cumsum((ldb <= ref_low - 6.0).astype(float))])
    quiet_h = np.concatenate([[0.0], np.cumsum((hdb <= np.percentile(hdb, 95) - 6.0).astype(float))])
    was_quiet_l = win_mean(quiet_l, a, t) >= 0.7
    was_quiet_h = win_mean(quiet_h, a, t) >= 0.7
    bass_in = ok & sustained & top & was_quiet_l & (jl >= DROP_JUMP_DB) & (jr >= -1.0)
    # a filter opening adds highs, not level: a limiter can hold the loudness flat, so a big enough jump in
    # the highs counts on its own
    filt = ok & sustained & top & was_quiet_h & (jh >= 10.0) & ((jr >= 3.0) | (jh >= FILTER_ALONE_DB)) & ~bass_in
    score = np.where(bass_in, jl, np.where(filt, jh * 0.6, -1.0))
    drops = []
    sep = int(round(2 * bar))
    order = np.argsort(-score)
    taken = np.zeros(n, bool)
    for i in order:
        if score[i] <= 0:
            break
        if taken[max(0, i - sep): i + sep].any():
            continue
        taken[i] = True
        pc = pulse(flux[i: min(n, i + W)], bt)
        if pc is not None and pc < DROP_PULSE_MIN:
            continue                                  # loud bass but no beat: not a drop
        kind = "bass-in" if bass_in[i] else "filter-open"
        # fine onset: first raw frame that reaches half the post-drop peak level
        src = low if kind == "bass-in" else high
        post = src[i: min(n, i + W)]
        thr = 0.5 * np.percentile(post, 90)
        s0, s1 = max(0, int(i - 1.5 * bt)), min(n, int(i + 1.5 * bt) + 1)
        if not (src[s0:s1] >= thr).any():
            # The two-bar jump peaks early when something low leads into the drop (a snare roll, a fill): the
            # landing is then later than this window, never earlier. Look on, up to a bar.
            s1 = min(n, int(i + bar + 1.5 * bt) + 1)
        hit = np.nonzero(src[s0:s1] >= thr)[0]
        # the frame whose window first *contains* the onset already rises; step back to it
        on = s0 + int(hit[0]) if len(hit) else i
        # A short pickup, then a hole of near-silence, then the full track: the landing after
        # the hole is the drop. Look one bar ahead for such a hole.
        pickup = None
        fine = db(smooth(rms2, 4))
        hole = fine < ref_rms - 25.0
        e1 = min(n - 1, on + int(bar))
        j, run_end = on, None
        while j < e1:
            if hole[j]:
                k = j
                while k < n and hole[k]:
                    k += 1
                if k - j >= int(0.15 * FPS) and n - k >= int(bar):
                    run_end = k
                j = k
            else:
                j += 1
        if run_end is not None:
            thr2 = 0.5 * np.percentile(src[run_end: min(n, run_end + W)], 90)
            hit2 = np.nonzero(src[run_end: min(n, run_end + int(2 * bt))] >= thr2)[0]
            if len(hit2):
                land = run_end + int(hit2[0])
                # sparse music (a kick every bar, half-time) has such holes in every bar; only
                # a one-off hole, with a solid bar of track after the landing, makes a pickup
                after = hole[land: min(n, land + int(bar))]
                gap, longest = 0, 0
                for hv in after:
                    gap = gap + 1 if hv else 0
                    longest = max(longest, gap)
                if longest < int(0.15 * FPS):
                    pickup = round(t_of(on), 3)
                    on = land
        raw_t = t_of(on)
        if raw_t < 1.0:
            continue
        snapped, tt = False, raw_t
        if len(beats_t):
            bs = bt / FPS
            if kind == "filter-open":
                # the first bright sound can only come at or after the filter opens (often an
                # off-beat hat), so take the beat at or just before it
                c = beats_t[(beats_t <= raw_t + 0.1 * bs) & (beats_t >= raw_t - 0.6 * bs)]
                if len(c):
                    tt, snapped = float(c[-1]), True
            # a bass-in drop keeps its measured onset, always: the grid is a fit over the whole track and
            # moving the drop onto it made the same audio give two answers 41 ms apart at two sample rates
        drops.append({"t": round(tt, 3), "raw_t": round(raw_t, 3), "kind": kind,
                      "low_jump_db": round(float(jl[i]), 1), "rms_jump_db": round(float(jr[i]), 1),
                      "high_jump_db": round(float(jh[i]), 1),
                      "pulse": None if pc is None else round(pc, 2), "snapped_to_beat": snapped,
                      "pickup_t": pickup, "rejected": None})
    drops.sort(key=lambda d: d["t"])
    return drops


def find_riser_ends(low, high, lflux, bt):
    """Places where the highs climb for two bars and then cut off while the bass plays on both sides: the end
    of a build the kick plays through. There the bass does not jump, so find_drops sees nothing (or sees the
    kick coming in at the START of the build). Returns [(seconds, cliff dB, rise dB)]. Candidates only: the
    shape was tested on one synthetic track and is not told apart from a crowd swell ending."""
    n = len(low)
    g, b2 = int(round(bt)), int(round(8 * bt))
    if g < 2 or n < 2 * b2 + 4 * g:
        return []
    hs = db(smooth(high, bt / 2.0))
    hs = np.maximum(hs, hs.max() - 50.0)
    c = np.concatenate([[0.0], np.cumsum(hs)])
    low_s = smooth(low, bt)
    ref_low = np.percentile(db(low_s), 95)
    ce = np.concatenate([[0.0], np.cumsum(np.maximum(db(peak_hold(low_s, bt)), ref_low - 40.0))])
    fine = db(smooth(high, 3))
    j = np.arange(b2 + g, n - b2)
    before = win_mean(c, j - g, j)
    cliff = before - win_mean(c, j + g // 2, j + g // 2 + g)
    start = win_mean(c, j - b2 - g, j - b2)
    mid = win_mean(c, j - b2 // 2 - g, j - b2 // 2)
    ok = ((cliff >= 6.0) & (before - start >= BUILD_RISE_DB) & (mid >= start + 1.5) & (mid <= before - 1.0)
          & (win_mean(ce, j, j + b2) >= ref_low - 8.0) & (win_mean(ce, j - b2, j) >= ref_low - 12.0))
    sc = np.where(ok, cliff, -1.0)
    taken = np.zeros(len(j), bool)
    out = []
    for k in np.argsort(-sc):
        if sc[k] <= 0:
            break
        if taken[max(0, k - b2): k + b2].any():
            continue
        taken[k] = True
        # where exactly: the first frame from which the highs stay under halfway between the level before and
        # the level after for a quarter beat, then the kick that lands nearest it
        half = 0.5 * (before[k] + (before[k] - cliff[k]))
        q = max(2, g // 4)
        f0 = int(j[k] - g)
        under = fine[f0: int(j[k] + 2 * g) + q] < half
        run = np.convolve(under.astype(float), np.ones(q), "valid") >= q
        f1 = f0 + (int(np.argmax(run)) if run.any() else g)
        a0, a1 = max(1, f1 - g // 3), min(n - 1, f1 + g // 3 + 1)
        hit = a0 + int(np.argmax(lflux[a0:a1]))
        out.append((round(t_of(hit) + BEAT_LATENCY, 3), round(float(cliff[k]), 1), round(float(before[k] - start[k]), 1)))
    # A build happens once or twice. Four or more such places are the groove's own pattern (a hat figure that
    # thins out every few bars reads the same way): none is kept unless its climb stands 10 dB clear of the rest.
    # Otherwise the two with the biggest cut-off.
    if len(out) >= RISER_MAX + 2:
        med = float(np.median([o[2] for o in out]))
        out = [o for o in out if o[2] >= med + 10.0]
    out = sorted(out, key=lambda o: -o[1])[:RISER_MAX]
    return sorted(out)


def merge_drops(found):
    """found: [(bpm of the reading, [drops])]. One list, a drop seen under two readings within 1 s counted once
    (the bass-in, bigger-jump one is kept; the other's time goes to "alternatives" when it differs)."""
    every = [dict(d, found_under=[bpm]) for bpm, ds in found for d in ds]
    every.sort(key=lambda d: (d["kind"] != "bass-in", -max(d["low_jump_db"], 0.6 * d["high_jump_db"])))
    out = []
    for d in every:
        m = [o for o in out if abs(o["raw_t"] - d["raw_t"]) < 1.0]
        if m:
            if d["found_under"][0] not in m[0]["found_under"]:
                m[0]["found_under"].append(d["found_under"][0])
            if abs(m[0]["raw_t"] - d["raw_t"]) > 0.015 and d["raw_t"] not in m[0]["alternatives"]:
                m[0]["alternatives"].append(d["raw_t"])
        else:
            out.append(dict(d, alternatives=[]))
    for d in out:
        d["found_under"].sort()
    out.sort(key=lambda d: d["raw_t"])
    return out


def energy_table(rms2, low, flux):
    """[{t, rms, low, flux}] every 0.5 s."""
    n = len(rms2)
    step = max(1, int(round(0.5 * FPS)))
    fl_ref = np.percentile(flux, 95) if flux.max() > 0 else 1.0
    rows = []
    for a in range(0, n, step):
        b = min(n, a + step)
        rows.append({"t": round(a * HOP / SR, 2),
                     "rms": round(float(db(rms2[a:b].mean())), 1),
                     "low": round(float(db(low[a:b].mean())), 1),
                     "flux": round(float(min(1.0, flux[a:b].mean() / (fl_ref + 1e-12))), 3)})
    return rows


def beats_module():
    """beats.py, which owns the tempo; None when it cannot be loaded (this script then uses its own)."""
    try:
        import os
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        import beats
        return beats
    except Exception:
        return None


def analyse(x, drop_bars=2, note=None, pins=(), check_stable=True, tempo_x=None):
    """The whole result for mono samples x at SR. pins: drop times set by hand (--drop). check_stable: run the
    drop search again with the start trimmed (TRIMS_S) and mark each drop stable or not."""
    out = analyse_once(x, drop_bars, note, pins, tempo_x=tempo_x)
    if not check_stable or out["duration"] < 5.0 + max(TRIMS_S):
        return out
    runs = []
    for tr in TRIMS_S:
        r = analyse_once(x[int(round(tr * SR)):], drop_bars, None, (), light=True)
        runs.append((tr, [round(d["raw_t"] + tr, 3) for d in r["drop_details"] if not d["rejected"]]))
    # two of three: a drop the file as given misses, but both trimmed runs put in the same place, is counted
    known = [d["raw_t"] for d in out["drop_details"] if not d["rejected"]] + list(pins)
    voted = [t for t in runs[0][1] if all(abs(t - k) >= 1.5 for k in known)
             and any(abs(t - u) <= STABLE_S for u in runs[1][1])]
    if voted:
        out = analyse_once(x, drop_bars, note, tuple(sorted(set(pins) | set(voted))), tempo_x=tempo_x)
        for d in out["drop_details"]:
            if d["kind"] == "pinned" and d["raw_t"] in voted:
                d["kind"], d["stable"] = "found-when-trimmed", False
                out["warnings"].append(
                    "the drop at %.2fs was not found in the file as given, but was found in the same place with "
                    "its first %.2f s and %.2f s cut off (2 of 3 runs), so it is counted. Check it (--plot)."
                    % (d["t"], TRIMS_S[0], TRIMS_S[1]))
    live = [d for d in out["drop_details"] if not d["rejected"] and d["kind"] not in ("pinned", "found-when-trimmed")]
    for d in live:
        d["stable"] = True
        for tr, ts in runs:
            near = [t for t in ts if abs(t - d["raw_t"]) < 1.5]
            t2 = min(near, key=lambda t: abs(t - d["raw_t"])) if near else None
            if t2 is not None and abs(t2 - d["raw_t"]) <= STABLE_S:
                continue
            d["stable"] = False
            if t2 is not None and t2 not in d["alternatives"]:
                d["alternatives"].append(t2)
            out["warnings"].append(
                "the drop at %.2fs is not stable: with the first %.2f s of the file cut off it %s. Look at it "
                "(--plot, the waveform) and set it with --drop T if it is wrong."
                % (d["t"], tr, ("moves to %.2fs" % t2) if t2 is not None else "is not found"))
    known = [d["raw_t"] for d in out["drop_details"]]
    for tr, ts in runs:
        for t in ts:
            if all(abs(t - k) >= 1.5 for k in known) and not any(abs(t - p_) < 1.5 for p_ in pins):
                known.append(t)
                out["drop_details"].append({
                    "t": t, "raw_t": t, "kind": "unconfirmed", "low_jump_db": None, "rms_jump_db": None,
                    "high_jump_db": None, "pulse": None, "snapped_to_beat": False, "pickup_t": None,
                    "rejected": "only found with the first %.2f s of the file cut off" % tr,
                    "found_under": [], "alternatives": [], "stable": False, "grid_t": None,
                    "grid_offset_ms": None, "lead_s": round(t, 2)})
                out["warnings"].append(
                    "a possible drop at %.2fs shows only when the first %.2f s of the file is cut off, so it is "
                    "left out of 'drops'. If that is the drop, set it with --drop %.2f." % (t, tr, t))
    out["drop_details"].sort(key=lambda d: d["raw_t"])
    return out


def analyse_once(x, drop_bars=2, note=None, pins=(), light=False, tempo_x=None):
    warnings = [note] if note else []
    dur = len(x) / SR
    out = {"duration": round(dur, 3), "bpm": None, "beat_confidence": 0.0, "beats": [],
           "bpm_candidates": [], "downbeat_guess": None, "downbeat_from": None, "energy": [], "sections": [], "drops": [], "drop_details": [],
           "shot_band": SHOT_BAND, "warnings": warnings, "structure_bpm": None, "tempo_readings": []}
    if len(x) == 0:
        warnings.append("audio stream is empty")
        return out
    rms2, low, high, flux, lflux = features(x)
    n = len(rms2)

    out["energy"] = energy_table(rms2, low, flux)

    def one(label, note):
        warnings.append(note)
        out["sections"] = [{"start": 0.0, "end": round(dur, 3), "label": label, "energy": 0.0,
                            "shot_s": SHOT_BAND[label]}]
        return out

    if db(rms2).max() < SILENCE_DB:
        return one("intro", "file is silent (peak RMS below %d dBFS): no beats, no drops; "
                            "cut by picture" % SILENCE_DB)

    # ---- tempo and beat grid: this script's own coarse reading, and beats.py's (which owns the tempo)
    per, ph, conf_own, cands = tempo(flux, lflux)
    bj, B = None, beats_module()
    if B is not None and dur >= 2.0:
        # tempo_x: the file as beats.py itself reads it, so "bpm" and "beats" here are exactly what it prints
        bj = B.analyse(np.ascontiguousarray(x if tempo_x is None else tempo_x, dtype=np.float32), light=light)
        if not bj.get("bpm"):
            bj = None
    readings = []
    if per is not None:
        readings.append({"bpm": round(60.0 * FPS / per, 1), "from": "sections.py", "per": per, "ph": ph, "conf": conf_own})
    if bj:
        g = grid_at(flux, lflux, bj["bpm"])
        if per is not None and abs((60.0 * FPS / bj["bpm"]) / per - 1.0) <= 0.015:
            readings[0]["from"] = "sections.py and beats.py"
            if g and g[2] > readings[0]["conf"]:             # the same tempo, fitted finer: its grid collects more
                readings[0]["conf"] = g[2]
        elif g:
            readings.append({"bpm": round(bj["bpm"], 1), "from": "beats.py", "per": g[0], "ph": g[1], "conf": g[2]})
    for r in readings:
        r["grid"] = np.array([t_of(r["ph"] + r["per"] * k) + BEAT_LATENCY
                              for k in range(int((n - 1 - r["ph"]) / r["per"]) + 1)])
        r["grid"] = r["grid"][r["grid"] <= dur]
    conf = max([r["conf"] for r in readings] or [0.0])      # the better-supported reading says whether there is a pulse
    if not readings:
        warnings.append("too short or too flat for a tempo estimate; beats left empty")
        bt = 0.5 * FPS
        beats_t = pub_t = np.array([])
        pub_s = 0.5
    else:
        own = readings[0]                                    # sections are measured in this reading's bars
        bt, beats_t = own["per"], own["grid"]
        out["structure_bpm"] = own["bpm"]
        out["tempo_readings"] = [{"bpm": r["bpm"], "from": r["from"], "beat_confidence": round(r["conf"], 2)}
                                 for r in readings]
        if bj:
            pub_t, pub_s = np.array(bj["beats"]), float(bj["beat_s"])
            out["bpm"] = round(float(bj["bpm"]), 1)
        else:
            pub_t, pub_s = beats_t, bt / FPS
            out["bpm"] = own["bpm"]
        out["beats"] = [round(float(v), 3) for v in pub_t]
        out["beat_confidence"] = round(conf, 2)
        out["bpm_candidates"] = cands
        if bj and bj.get("tempo_change"):
            warnings.append("the tempo changes: %s bpm (beats.py \"segments\"). \"bpm\" is the longest stretch's; between "
                            "%s there is no grid. Use beats.py's JSON, not \"beats\" here, to place cuts on the beat."
                            % (", then ".join("%.1f" % (60.0 / g["beat_s"]) for g in bj.get("segments") or []),
                               " and ".join("%.0f-%.0f s" % (a_, b_) for a_, b_ in bj.get("unreliable") or [])))
        if bj and bj.get("ambiguous"):
            warnings.append("the tempo is ambiguous: %s bpm fit nearly as well as %s (beats.py margin %.2f). Drops "
                            "are searched under every reading; check the tempo by ear before quoting it."
                            % (", ".join(str(c["bpm"]) for c in bj["candidates"][1:3]), out["bpm"], bj["margin"]))
        if conf < 1.5:
            warnings.append("beat_confidence %.2f is near chance: no steady pulse found (speech, "
                            "venue sound or several tempos). Do not cut to 'beats'; use sections "
                            "and the energy table." % conf)
    bar = 4.0 * bt
    if dur < 5.0:
        warnings.append("under 5 s of audio: too short for structure, treated as one section")

    low_s, rms_s = smooth(low, bt), smooth(rms2, bt)
    ldb_all, rdb_all = db(low_s), db(rms_s)
    ref_low, ref_rms = np.percentile(ldb_all, 95), np.percentile(rdb_all, 95)
    eldb_all = db(peak_hold(low_s, bt))          # peak-hold bass, so a sparse groove reads as loud
    hdb_all = db(smooth(high, bt))
    ref_high = np.percentile(hdb_all, 95)
    whole_pulse = pulse(flux)

    # ---- drops: searched under every tempo reading (a bar is the search's yardstick, and the two readings
    # differ on trap, drum and bass, afrobeats), then merged
    found = []
    if dur >= 5.0:
        for r in readings:
            found.append((r["bpm"], find_drops(low, rms2, high, flux, r["per"], r["grid"])))
        if not readings:
            found.append((None, find_drops(low, rms2, high, flux, bt, beats_t)))
    drops = merge_drops(found)
    risers = []
    if dur >= 5.0 and conf >= CONF_MIN:
        for r in readings:
            for t_r, cliff, rise in find_riser_ends(low, high, lflux, r["per"]):
                if all(abs(t_r - d["raw_t"]) > 4 * r["per"] / FPS for d in drops) \
                        and all(abs(t_r - q["raw_t"]) >= 1.0 for q in risers):
                    risers.append({"t": t_r, "raw_t": t_r, "kind": "riser-end", "low_jump_db": None,
                                   "rms_jump_db": None, "high_jump_db": -cliff, "pulse": None,
                                   "snapped_to_beat": False, "pickup_t": None,
                                   "rejected": "candidate only: the highs build and cut off here while the bass "
                                               "plays on; not counted as a drop without a look",
                                   "found_under": [r["bpm"]], "alternatives": []})
    for q in risers:
        warnings.append("possible drop at %.2fs: the highs climb for two bars and cut off there while the bass "
                        "keeps playing. If the kick plays through the build, THAT is the drop and any drop "
                        "listed in the bars before it is only where the kick came in. Not counted; check it "
                        "(--plot) and set it with --drop %.2f." % (q["t"], q["t"]))
    if drops and readings and conf < CONF_MIN:
        warnings.append("%d bass jump(s) ignored: beat_confidence %.2f says there is no steady "
                        "pulse, so they are probably speech, bumps or a build with no landing, not "
                        "a drop. They are kept in drop_details with 'rejected' set."
                        % (len(drops), conf))
        for d in drops:
            d["rejected"] = "no steady pulse"
    drops += risers
    for T in pins:                                           # a drop set by hand replaces what was found near it
        near = [d for d in drops if abs(d["raw_t"] - T) < 1.0]
        drops = [d for d in drops if d not in near]
        drops.append({"t": round(float(T), 3), "raw_t": round(float(T), 3), "kind": "pinned", "low_jump_db": None,
                      "rms_jump_db": None, "high_jump_db": None, "pulse": None, "snapped_to_beat": False,
                      "pickup_t": None, "rejected": None, "found_under": [],
                      "alternatives": [d["raw_t"] for d in near if abs(d["raw_t"] - T) > 0.015]})
    drops.sort(key=lambda d: d["raw_t"])
    for d in drops:
        d["stable"] = True if d["kind"] == "pinned" else None
        d["lead_s"] = round(d["raw_t"], 2)
        d["grid_t"] = d["grid_offset_ms"] = None
        if len(pub_t):
            k = int(np.argmin(np.abs(pub_t - d["raw_t"])))
            d["grid_t"] = round(float(pub_t[k]), 3)
            d["grid_offset_ms"] = round((d["raw_t"] - float(pub_t[k])) * 1000.0, 1)
    out["drop_details"] = drops
    drops = [d for d in drops if not d["rejected"]]
    for d in drops:
        if d["kind"] != "pinned" and d["raw_t"] < LEAD_MIN_S:
            warnings.append("the drop at %.2fs has only %.1f s of audio before it: under %.1f s the search has "
                            "too little quiet to compare with and the time is less sure. If the track was "
                            "trimmed, analyse the untrimmed file and subtract the trim."
                            % (d["t"], d["raw_t"], LEAD_MIN_S))
        if d["grid_offset_ms"] is not None and d["kind"] == "bass-in":
            off = abs(d["grid_offset_ms"]) / 1000.0 / pub_s
            if off > 0.2:
                warnings.append("the drop at %.2fs lands %.2f of a beat off the beat grid, so the "
                                "grid's phase or tempo is suspect here (bpm_candidates lists other "
                                "readings). Trust the drop time, not 'beats'." % (d["t"], off))
    out["drops"] = [d["t"] for d in drops]

    # ---- downbeat guess
    if len(pub_t):
        if drops:
            k = int(np.argmin(np.abs(pub_t - drops[0]["t"]))) % 4
            out["downbeat_from"] = "first_drop"
        else:
            lf = np.maximum(np.diff(db(low + 1e-9), prepend=db(low[:1] + 1e-9)), 0)
            fr = np.clip(np.round((pub_t * SR - WIN / 2.0) / HOP).astype(int), 0, n - 1)
            acc = np.array([max(lf[max(0, f - 1): f + 2].max(), 0) for f in fr])
            k = int(np.argmax([acc[p::4].mean() if len(acc[p::4]) else 0 for p in range(4)]))
            out["downbeat_from"] = "low_band_accent"
        out["downbeat_guess"] = round(float(pub_t[k]), 3) if k < len(pub_t) else None

    # ---- section boundaries from a before/after novelty curve
    ldb = np.maximum(ldb_all, ref_low - 30.0)
    rdb = np.maximum(rdb_all, ref_rms - 40.0)
    L = int(round(min(max(2 * bar, 2.0 * FPS), n / 4.0)))
    bounds = []
    if L >= int(1.0 * FPS) and dur >= 5.0:
        cl, cr = (np.concatenate([[0.0], np.cumsum(v)]) for v in (ldb, rdb))
        t = np.arange(n)
        a, b = np.maximum(0, t - L), np.minimum(n, t + L)
        nov = np.hypot(win_mean(cl, t, b) - win_mean(cl, a, t),
                       win_mean(cr, t, b) - win_mean(cr, a, t)) / 6.0
        nov[(t - a < L // 2) | (b - t < L // 2)] = 0.0
        half = int(round(bar))
        for i in np.argsort(-nov):
            if nov[i] < 1.0:
                break
            if all(abs(i - j) >= 2 * half for j in bounds):
                bounds.append(int(i))
    bt_s = bt / FPS
    cuts = []
    def refine(i):
        """Novelty is measured in dB, which drags a falling edge late and a rising edge early.
        Re-place the boundary where the linear envelope crosses halfway between the two sides."""
        g = int(round(bt))
        a0, a1, b0, b1 = max(0, i - L), max(1, i - g), min(n - 1, i + g), min(n, i + L)
        if a1 - a0 < g or b1 - b0 < g:
            return i
        best = None
        for env in (low_s, rms_s):
            pre, post = env[a0:a1].mean(), env[b0:b1].mean()
            change = abs(db(post) - db(pre))
            if best is None or change > best[0]:
                best = (change, env, pre, post)
        _, env, pre, post = best
        mid = 0.5 * (pre + post)
        s0, s1 = max(1, int(i - 1.5 * bt)), min(n, int(i + 1.5 * bt) + 1)
        seg = env[s0:s1]
        cross = np.nonzero((seg[:-1] - mid) * (seg[1:] - mid) <= 0)[0]
        if not len(cross):
            return i
        return s0 + int(cross[np.argmin(np.abs(cross + s0 - i))])

    for i in sorted(bounds):
        tt = t_of(refine(i))
        if any(abs(tt - d["t"]) <= 4 * bt_s for d in drops):
            continue                                   # the drop itself is the boundary
        if len(beats_t) and conf_own >= 1.5:
            tt = float(beats_t[int(np.argmin(np.abs(beats_t - tt)))])
        cuts.append(tt)
    cuts += [d["t"] for d in drops]
    min_len = max(1.0, 4 * bt_s)                       # sections at least a bar long
    edges = [0.0]
    drop_ts = set(d["t"] for d in drops)
    for c in sorted(set(cuts)):
        if c - edges[-1] < min_len or dur - c < min_len:
            if c in drop_ts and c > 0.5 and dur - c >= 1.0:
                if edges[-1] != 0.0 and edges[-1] not in drop_ts and c - edges[-1] < min_len:
                    edges[-1] = c                      # drop wins over a nearby soft boundary
                else:
                    edges.append(c)
            continue
        edges.append(c)
    edges.append(dur)

    # ---- label
    def fr(tt):
        return int(np.clip(round((tt * SR - WIN / 2.0) / HOP), 0, n))

    segs = []
    for s, e in zip(edges[:-1], edges[1:]):
        a, b = fr(s), max(fr(s) + 1, fr(e))
        b = min(b, n)
        a = min(a, b - 1)
        lrel = float(eldb_all[a:b].mean() - ref_low)
        rrel = float(rdb_all[a:b].mean() - ref_rms)
        seg_r = rdb[a:b]
        slope = float(np.polyfit(np.arange(len(seg_r)), seg_r, 1)[0] * len(seg_r)) if len(seg_r) > 8 else 0.0
        pc = pulse(flux[a:b])
        bass_share = float(db(low[a:b].sum() + 1e-12) - db(rms2[a:b].sum() + 1e-12))
        hrel = float(hdb_all[a:b].mean() - ref_high)
        segs.append({"start": s, "end": e, "lrel": lrel, "rrel": rrel, "hrel": hrel, "slope": slope,
                     "pulse": pc, "bass_share": bass_share})
    # a quiet stretch that ends in rising highs (riser, snare roll, crowd swell) before a loud
    # one is split into its flat part and a build
    hdb_s = db(smooth(high, bt))
    hdb_s = np.maximum(hdb_s, hdb_s.max() - 50.0)

    def hinge(a, b):
        """Best 'flat then straight rise' fit to the highs over frames [a, b). Returns
        (break_frame, rise_db) or None."""
        b = b - int(bt)                               # keep the next section's first hit out
        step = max(1, int(round(bt)))
        if b - a < 8 * step:
            return None
        y = hdb_s[a:b]
        m = len(y)
        best = None
        for k in range(0, m - 4 * step + 1, step):
            u = np.maximum(np.arange(m) - k, 0).astype(float)
            A = np.vstack([np.ones(m), u]).T
            coef, res = np.linalg.lstsq(A, y, rcond=None)[:2]
            sse = float(res[0]) if len(res) else float(((A @ coef - y) ** 2).sum())
            if best is None or sse < best[0]:
                best = (sse, k, float(coef[1] * (m - k)))
        return (a + best[1], best[2])

    pulsed = whole_pulse is None or whole_pulse >= PULSE_MIN or any(
        (g["pulse"] or 0) >= PULSE_MIN for g in segs)
    if pulsed and conf < CONF_MIN:
        pulsed = False                                # no steady beat grid: nothing is a groove
    if not pulsed:
        warnings.append("no section has a beat-like pulse: labels are by loudness only and no "
                        "section is called groove")
    for g in segs:
        has_pulse = g["pulse"] is None or g["pulse"] >= PULSE_MIN
        # loud, bassy, bright and pulsing. A muffled (filtered, next-room) stretch fails on
        # brightness and so reads as intro/breakdown, which is what rule 2 wants before a drop.
        g["high"] = bool(pulsed and has_pulse and g["lrel"] >= HIGH_LREL_DB and g["rrel"] >= -10.0
                         and (g["hrel"] >= -10.0 or g["start"] in drop_ts))
    split = []
    for i, g in enumerate(segs):
        if g["high"] or not (i + 1 < len(segs) and segs[i + 1]["high"]):
            split.append(g)
            continue
        h = hinge(fr(g["start"]), min(n, fr(g["end"])))
        if h is None or h[1] < BUILD_RISE_DB:
            # too short or too flat for the fit: fall back to the plain loudness trend, and
            # never call a stretch under two bars a build
            g["is_build"] = g["slope"] >= 4.0 and g["end"] - g["start"] >= 8 * bt_s
            split.append(g)
            continue
        tb = t_of(h[0])
        if len(beats_t):
            tb = float(beats_t[int(np.argmin(np.abs(beats_t - tb)))])
        if tb - g["start"] < min_len:
            g["is_build"] = True
            split.append(g)
        else:
            split.append(dict(g, end=tb))
            split.append(dict(g, start=tb, is_build=True))
    segs = split
    for i, g in enumerate(segs):
        before = any(h["high"] for h in segs[:i])
        after = any(h["high"] for h in segs[i + 1:])
        nxt_high = i + 1 < len(segs) and segs[i + 1]["high"]
        if g["high"]:
            g["label"] = "groove"
        elif g.get("is_build"):
            g["label"] = "build"
        elif not before and (after or i == 0):
            g["label"] = "intro"
        elif not after:
            g["label"] = "outro"
        else:
            g["label"] = "breakdown"
    if len(segs) > 1 and not any(g["high"] for g in segs):
        for g in segs[1:-1]:
            g["label"] = "breakdown"
        segs[-1]["label"] = "outro"

    # ---- first bars after each drop become "drop"
    final = []
    pin_ts = set(d["t"] for d in drops if d["kind"] == "pinned")
    for g in segs:
        if g["start"] in pin_ts and g["label"] != "groove":
            # a drop set by hand is a drop whatever the level says: the sections are cut there as asked, and said
            warnings.append("the drop set by hand at %.2fs sits where the music stays quiet (it reads as %s): the "
                            "sections are cut there as asked. Check the time." % (g["start"], g["label"]))
        if g["start"] in drop_ts and (g["label"] == "groove" or g["start"] in pin_ts):
            cut = g["start"] + min(drop_bars * 4 * bt_s, DROP_ZONE_MAX_S)
            if len(beats_t):
                cut = float(beats_t[int(np.argmin(np.abs(beats_t - cut)))])
            if g["end"] - cut >= bt_s:
                final.append(dict(g, end=cut, label="drop"))
                final.append(dict(g, start=cut))
            else:
                final.append(dict(g, label="drop"))
        else:
            final.append(g)
    merged = []
    for g in final:
        if (merged and merged[-1]["label"] == g["label"] and g["label"] != "drop"
                and abs(merged[-1]["rrel"] - g["rrel"]) < MERGE_DB):
            w0 = merged[-1]["end"] - merged[-1]["start"]
            w1 = g["end"] - g["start"]
            merged[-1]["rrel"] = (merged[-1]["rrel"] * w0 + g["rrel"] * w1) / (w0 + w1)
            merged[-1]["end"] = g["end"]
        else:
            merged.append(dict(g))
    out["sections"] = [{"start": round(g["start"], 3), "end": round(g["end"], 3), "label": g["label"],
                        "energy": round(float(min(1.0, 10 ** (g["rrel"] / 20.0))), 2),
                        "shot_s": SHOT_BAND[g["label"]]} for g in merged]
    if not drops:
        warnings.append("no drop found: nothing in the bass jumps %d dB after a quieter stretch. "
                        "Place the hard image by ear or on the loudest section start."
                        % DROP_JUMP_DB)
    return out


def text_plot(res, width=100):
    en = res["energy"]
    if not en:
        return ""
    dur = res["duration"] or 1.0
    cols = min(width, len(en))
    rows = []
    for key, floor in (("rms", -50.0), ("low", -60.0)):
        v = np.array([e[key] for e in en])
        top = v.max()
        bins = np.array_split(v, cols)
        chars = " .:-=+*#%@"
        line = "".join(chars[int(np.clip((b.max() - (top + floor)) / -floor, 0, 0.999) * len(chars))] for b in bins)
        rows.append("%-5s|%s| top %.1f dB" % (key, line, top))
    lab = [" "] * cols
    for s in res["sections"]:
        a = int(s["start"] / dur * cols)
        for i, ch in enumerate("|" + s["label"][:max(1, int((s["end"] - s["start"]) / dur * cols) - 1)]):
            if a + i < cols:
                lab[a + i] = ch
    rows.append("sect |" + "".join(lab) + "|")
    dr = [" "] * cols
    for d in res["drops"]:
        dr[min(cols - 1, int(d / dur * cols))] = "D"
    rows.append("drop |" + "".join(dr) + "|  %.1fs per column" % (dur / cols))
    return "\n".join(rows)


def need_ffmpeg(tool):
    """Stop with one plain line when ffmpeg or ffprobe is not installed."""
    import shutil
    miss = [x for x in ("ffmpeg", "ffprobe") if not shutil.which(x)]
    if miss:
        sys.exit(f"{tool}: {' and '.join(miss)} not found on PATH. Install ffmpeg (apt-get install ffmpeg, or "
                 "brew install ffmpeg); every script in this skill needs it")

def main(argv):
    args = argv[1:]
    if not args or args[0] in ("-h", "--help"):
        sys.stderr.write(__doc__)
        sys.exit(0 if args else 2)
    need_ffmpeg("sections.py")
    src, out_path, drop_bars, plot, pins = None, None, 2, False, []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--json":
            if i + 1 >= len(args):
                die("--json needs a path")
            out_path = args[i + 1]
            i += 1
        elif a == "--drop-bars":
            try:
                drop_bars = max(1, int(args[i + 1]))
            except (IndexError, ValueError):
                die("--drop-bars needs a whole number")
            i += 1
        elif a == "--drop":
            try:
                pins.append(float(args[i + 1]))
            except (IndexError, ValueError):
                die("--drop needs a time in seconds, e.g. --drop 14.8")
            i += 1
        elif a == "--plot":
            plot = True
        elif a.startswith("--"):
            die("unknown option %s" % a)
        elif src is None:
            src = a
        else:
            die("one input file only")
        i += 1
    if src is None:
        die("usage: sections.py <audio-or-video-file> [--json out.json] [--drop-bars N] [--drop T] [--plot]")
    x, note = decode(src)
    bad = [t for t in pins if not 0.0 < t < len(x) / SR - 1.0]
    if bad:
        die("--drop %g is outside the track (%.1f s; a drop needs at least a second after it)" % (bad[0], len(x) / SR))
    B = beats_module()
    tx = B.read_samples(src)[0] if B is not None and hasattr(B, "read_samples") else None
    if tx is not None and abs(len(tx) - len(x)) > SR // 10:       # not the same stretch of sound: keep this script's own
        tx = None
    res = analyse(x, drop_bars=drop_bars, note=note, pins=tuple(sorted(pins)), tempo_x=tx)
    text = json.dumps(res)
    if out_path:
        try:
            with open(out_path, "w") as f:
                f.write(text + "\n")
        except OSError as e:
            die("cannot write %s: %s" % (out_path, e.strerror or e))
    try:
        if out_path:                       # the file holds the full result (energy and beat arrays run to several
            secs = res.get("sections") or []          # KB on one line): print only what an editor reads
            tag = {d["t"]: (" (set by hand)" if d["kind"] == "pinned" else " (NOT STABLE)" if d.get("stable") is False
                            else "") for d in res.get("drop_details") or [] if not d.get("rejected")}
            print("%s: %.1f s, %s bpm, %d section(s), drops at %s" % (
                out_path, float(res.get("duration") or 0), res.get("bpm"), len(secs),
                ", ".join("%.2f%s" % (d, tag.get(d, "")) for d in (res.get("drops") or [])) or "none"))
            for x in secs:
                band = x.get("shot_s") or []
                print("  %7.2f - %7.2f  %-9s energy %s%s" % (
                    x["start"], x["end"], x["label"], x.get("energy", "?"),
                    ("  shots %g-%g s" % (band[0], band[1])) if len(band) == 2 else ""))
            for w in res.get("warnings") or []:
                print("  warning: " + str(w))
        else:
            print(text)
        sys.stdout.flush()
    except BrokenPipeError:
        pass
    if plot:
        sys.stderr.write(text_plot(res) + "\n")


if __name__ == "__main__":
    main(sys.argv)
