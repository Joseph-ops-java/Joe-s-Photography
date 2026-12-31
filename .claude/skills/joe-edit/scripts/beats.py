#!/usr/bin/env python3
"""beats.py <audio-or-video> [--start S] [--dur D] [--json FILE] — tempo, beat grid, downbeats and strongest hits, as JSON.
(-h prints the options. Exit 2 with a one-line message when the file has no sound, under 2 s of it, or cannot be read.)
numpy only: band-weighted spectral-flux onsets, fractional-lag comb tempo with a prior around 120 bpm, then a
least-squares fit of period and phase to the onsets (the period is good to ~0.01 bpm, so a grid does not drift
over a film). Times are seconds in the track.

  bpm, beat_s      tempo and beat length; "alt_bpm" lists the half/double reading (70 can read as 140, 170 as 85:
                   the grid still lands on beats, pick the reading that suits the cut)
  beats, downbeats the grid; downbeats = the beat of each four that carries the most kick (a guess)
  confidence       comb strength of the tempo. Below about 0.45 the track has no steady tempo in this window
                   (an intro, a tempo change): run it per section with --start/--dur and do not quote the bpm.
                   0 with "bpm": null and a "note" when there are fewer than 8 onsets (a tone, a pad, silence);
                   capped at 0.2 when under 30% of the grid's beats have an onset on them (beats_on_onsets)
  hits             the 12 strongest onsets
  edl_beat         paste into the EDL as "beat" when the EDL's music "start" equals --start and music "at" is 0;
                   otherwise offset = (a beat time) - music.start + music.at

Checked on 92 synthetic 30 s patterns (click, four-on-the-floor, trap, afrobeats; 70-180 bpm): period exact to
0.01 bpm and first beat within 2 ms on all but the fastest (170-180 bpm four-on-the-floor reads at half tempo with
the grid on the off-beat). Not checked against human-tapped beats on real tracks.

This script owns tempo and the beat grid (snap.py and the EDL "beat" read it). Song structure and DROP times come
from sections.py, whose own bpm is coarse and can read at 2/3: on Joe's four films this grid passes within 10 ms of
the sections.py drop on two, 52 ms on one, and exactly half a beat off on the fourth (a drop on the off-beat)."""
import json, subprocess, sys
try:
    import numpy as np
except ImportError:
    sys.exit("beats.py: needs numpy (python3 -m pip install numpy)")

SR, HOP, WIN = 22050, 256, 1024
FPS = SR / HOP
LAT = (WIN / 2 + HOP / 2) / SR + 0.015          # flux[i] = frame i+1 minus frame i; rise is centred here (calibrated on clicks)

def onset_env(x):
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
    return flux / (flux.std() + 1e-9), low, d.sum(axis=1)

def interp(a, pos):
    pos = np.clip(pos, 0, len(a) - 1.001); i = pos.astype(int); fr = pos - i
    return a[i] * (1 - fr) + a[i + 1] * fr

def acorr(e):
    e = np.convolve(e, np.hanning(7) / np.hanning(7).sum(), "same")      # widen peaks so fractional lags read cleanly
    n = len(e); F = np.fft.rfft(e, 2 * n)
    ac = np.fft.irfft(F * np.conj(F))[:n]
    return ac / (ac[0] + 1e-9) * n / (n - np.arange(n)).clip(n // 4)

def tempo(flux, low, lo=60.0, hi=200.0):
    n = len(flux); bpms = np.arange(lo, hi, 0.05); per = 60 * FPS / bpms
    sc = np.zeros(len(bpms))
    for ac, wb in ((acorr(flux), 1.0), (acorr(low), 1.0)):               # full band + kick band (kick decides 2:3 ties)
        for k in (1, 2, 4, 8):                                           # duple comb: beat, 2 beats, bar, 2 bars
            sc += wb * (2.0 if k == 1 else 1.0) * interp(ac, np.minimum(k * per, n - 2)) * (k * per < n * 0.75)
    prior = np.exp(-0.5 * (np.log2(bpms / 120.0) / 0.7) ** 2)
    s = sc.clip(0) * prior; i = int(np.argmax(s))
    return float(bpms[i]), float(sc[i] / 10), bpms, s

def fit_grid(flux, bpm):
    per = 60 * FPS / bpm
    sm = np.convolve(flux, np.hanning(5) / np.hanning(5).sum(), "same")
    best = (-1, per, 0.0)
    for p in per * (1 + np.linspace(-0.012, 0.012, 97)):      # +-1.2% in 0.025% steps
        nb = int((len(sm) - 2) / p) - 1
        ph = np.arange(0, p, 0.25)
        v = interp(sm, ph[:, None] + p * np.arange(nb)[None, :]).sum(axis=1) / nb
        j = int(np.argmax(v))
        if v[j] > best[0]:
            best = (float(v[j]), p, float(ph[j]))
    _, p, ph = best
    pk = np.flatnonzero((sm[1:-1] > sm[:-2]) & (sm[1:-1] >= sm[2:]) & (sm[1:-1] > 0.5)) + 1
    for _ in range(2):                                        # snap grid to real onsets, least-squares period+phase
        if len(pk) < 8: break
        y0, y1, y2 = sm[pk - 1], sm[pk], sm[pk + 1]
        t = pk + 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2 - 1e-9)  # parabolic sub-frame peak
        k = np.round((t - ph) / p); r = t - (ph + k * p)
        m = np.abs(r) < 0.12 * p
        if m.sum() < 8: break
        A = np.vstack([k[m], np.ones(m.sum())]).T
        w = sm[pk][m]
        p, ph = np.linalg.lstsq(A * w[:, None], t[m] * w, rcond=None)[0]
        ph = ph % p
    return p, ph

def fail(msg):
    sys.stderr.write(f"beats.py: {msg}\n")
    sys.exit(2)


def need_ffmpeg(tool):
    """Stop with one plain line when ffmpeg or ffprobe is not installed."""
    import shutil
    miss = [x for x in ("ffmpeg", "ffprobe") if not shutil.which(x)]
    if miss:
        sys.exit(f"beats.py: {' and '.join(miss)} not found on PATH. Install ffmpeg (apt-get install ffmpeg, or "
                 "brew install ffmpeg); every script in this skill needs it")

def main():
    import argparse
    ap = argparse.ArgumentParser(
        prog="beats.py", description="Tempo, beat grid, downbeats and strongest hits of a track, as JSON.",
        epilog="Keys: bpm, beat_s, confidence (under about 0.45 = no steady tempo in this window), alt_bpm, beats, "
               "downbeats, hits, edl_beat. Times are seconds in the track. Exit 2 on unreadable input.")
    ap.add_argument("src", help="audio or video file")
    ap.add_argument("--start", type=float, default=0.0, metavar="S", help="start S seconds into the track (default 0)")
    ap.add_argument("--dur", type=float, default=None, metavar="D", help="analyse only D seconds (default: to the end)")
    ap.add_argument("--json", metavar="FILE", help="write the JSON to FILE and print a one-line summary instead")
    a = ap.parse_args()
    need_ffmpeg("beats.py")
    src, start, dur = a.src, a.start, a.dur
    if start < 0 or (dur is not None and dur <= 0):
        fail("--start must be 0 or more and --dur above 0")
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-ss", str(start)] + (["-t", str(dur)] if dur else []) + \
          ["-i", src, "-vn", "-map", "0:a:0", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True)
    except OSError as ex:
        fail(f"cannot run ffmpeg: {ex}")
    if r.returncode:
        full = r.stderr.decode("utf-8", "replace").strip()
        err = full.split("\n")[-1][:200]
        fail(f"cannot read sound from {src}" + (": it has no audio stream" if "matches no streams" in full else f": {err}"))
    x = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768
    secs = len(x) / SR
    if secs < 2.0:
        fail(f"only {secs:.2f} s of sound" + (f" from {start:g} s" if start else "") +
             ": a tempo needs at least 2 s (is --start past the end of the track?)")
    flux, low, raw = onset_env(x)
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
        res = {"bpm": None, "beat_s": None, "confidence": 0.0, "alt_bpm": [], "edl_beat": None, "beats": [],
               "downbeats": [], "hits": sorted(round(start + i / FPS + LAT, 3) for i in onsets[:12]),
               "note": ("silent" if quiet else "a steady sound with no onsets" if flat else
                        f"only {len(onsets)} onsets in {secs:.1f} s") +
                       ": no beat to find here (a tone, a pad, speech or silence). Cut by ear or by sections.py"}
    else:
        bpm0, conf, bpms, s = tempo(flux, low)
        p, ph = fit_grid(flux, bpm0)
        bpm = 60 * FPS / p
        nb = int((len(flux) - 1 - ph) / p) + 1
        pos = ph + p * np.arange(nb)
        beats = [round(start + q / FPS + LAT, 3) for q in pos]
        # share of beats with an onset within 70 ms: a steady hum or tone has a "tempo" by chance but no hits on it
        on = np.array(onsets, float)
        hit = float(np.mean([np.min(np.abs(on - q)) <= 0.07 * FPS for q in pos])) if len(pos) else 0.0
        if hit < 0.3:
            conf = min(conf, 0.2)
        lowb = np.array([low[max(int(q) - 2, 0):int(q) + 4].max() for q in pos])   # kick weight per beat
        bar = [float(lowb[o::4].mean()) for o in range(4) if len(lowb[o::4])]
        down = int(np.argmax(bar)) if bar else 0
        sm = flux
        pks = [i for i in range(1, len(sm) - 1) if sm[i] > sm[i - 1] and sm[i] >= sm[i + 1]]
        top = []
        for i in sorted(pks, key=lambda i: -sm[i]):               # strongest hits, at least 0.25s apart
            if all(abs(i - j) > FPS * 0.25 for j in top): top.append(i)
            if len(top) == 12: break
        alts = sorted({round(float(bpm * m), 1) for m in (0.5, 2.0) if 55 <= bpm * m <= 210})
        res = {"bpm": round(bpm, 2), "beat_s": round(p / FPS, 4), "confidence": round(conf, 2), "alt_bpm": alts,
               "beats_on_onsets": round(hit, 2),
               "edl_beat": {"period": round(p / FPS, 5), "offset": round(beats[0] - start, 4)} if beats else None,
               "beats": beats, "downbeats": beats[down::4],
               "hits": sorted(round(start + i / FPS + LAT, 3) for i in top)}
    if a.json:
        try:
            json.dump(res, open(a.json, "w"))
        except OSError as ex:
            fail(f"cannot write {a.json}: {ex}")
        print(f"{a.json}: " + (f"{res['bpm']} bpm (alt {res['alt_bpm']}), confidence {res['confidence']}, "
                               f"{len(res['beats'])} beats, first at {res['beats'][0]} s" if res["bpm"] else res["note"]))
    else:
        json.dump(res, sys.stdout)
        print()

if __name__ == "__main__":
    main()
