#!/usr/bin/env python3
"""guide.py --bpm B --drop T [--len 40] [--half-time] --out DIR — a timing guide to cut to when there is no track.

For a film whose sound Joe adds later in the app (trending audio) or has not chosen yet: give the sound's tempo
and the film second its drop should land on, and this writes into DIR

  guide.wav      a plain drum pattern at B bpm: quiet beats, a build, a short silence, then the full pattern from T.
                 It is a metronome with a drop, not music: never deliver it. In the edit list it goes in as
                 "music": {"src": ".../guide.wav", "guide": true}, which leaves it out of the master.
  sections.json  what sections.py would be asked for, but COMPUTED from B and T, not detected (exact by construction)
  beats.json     the same for beats.py: the grid, with bar one on the drop
  sync.txt       how to line the real sound up afterwards: bpm, which second of the guide is film 0:00, the drop's
                 film second and frame, and the silence before the drop as the cue to look for

  --bpm B        tempo of the sound the film will carry (40-240)
  --drop T       film second of the drop: at least 2 bars in, and 4 bars before the end
  --len L        length in seconds (default 40)
  --half-time    kick on one, snare on three (trap, drill, slow afro): the cut feels half as fast at the same bpm

The film is cut to the computed drop time, so it is as right as B and T are. Whether the real sound then sits on it
depends on how finely the app lets a sound be slid against the picture, which is not known here: sync.txt says so.
numpy only. Exit 2 on bad arguments."""
import json, os, sys, wave
try:
    import numpy as np
except ImportError:
    sys.exit("guide.py: needs numpy (python3 -m pip install numpy)")

SR = 48000
HOLE_S = 0.25                                    # the silence before the drop (rules.md: at most 0.3 s)


def die(msg):
    sys.stderr.write("guide.py: " + msg + "\n")
    sys.exit(2)


def _env(n, d):
    return np.exp(-np.arange(n) / SR * d)


def _kick(a=0.9):
    n = int(0.25 * SR); t = np.arange(n) / SR
    return a * np.sin(2 * np.pi * np.cumsum(48 + 110 * np.exp(-t * 30)) / SR) * _env(n, 13)


def _noise(rng, n):
    return np.diff(rng.standard_normal(n + 1))


def _hat(rng, a=0.14):
    n = int(0.05 * SR)
    return a * _noise(rng, n) * _env(n, 110)


def _snare(rng, a=0.45):
    n = int(0.18 * SR); t = np.arange(n) / SR
    return a * (0.7 * rng.standard_normal(n) * _env(n, 22) + 0.5 * np.sin(2 * np.pi * 190 * t) * _env(n, 30))


def _bass(dur, a=0.5):
    n = int(dur * SR)
    e = np.minimum(1, np.arange(n) / (0.005 * SR)) * np.minimum(1, (n - np.arange(n)) / (0.02 * SR))
    return a * np.sin(2 * np.pi * 55 * np.arange(n) / SR) * e


def _add(buf, s, at):
    a = int(round(at * SR))
    if 0 <= a < len(buf):
        e = min(len(buf), a + len(s))
        buf[a:e] += s[:e - a]


def plan(bpm, drop, length):
    """The guide's structure from the two numbers: (beat, first_beat, build_start, hole_start, outro_start)."""
    beat = 60.0 / bpm
    bar = 4 * beat
    first = drop - int(drop / beat) * beat                  # beats run back from the drop to the start
    bars_in = int((drop - first) / bar + 1e-6)
    build_bars = 4 if bars_in >= 8 else 2 if bars_in >= 4 else 1 if bars_in >= 2 else 0
    hole = min(HOLE_S, beat / 2)
    out_bars = 2
    n_after = int((length - drop) / bar + 1e-6)
    outro = drop + max(2, n_after - out_bars) * bar
    return beat, first, drop - build_bars * bar, drop - hole, min(outro, length)


def render(bpm, drop, length, half_time=False, seed=7):
    rng = np.random.default_rng(seed)
    beat, first, build, hole, outro = plan(bpm, drop, length)
    bar = 4 * beat
    y = 0.001 * rng.standard_normal(int(length * SR))
    k = 0
    while first + k * beat < drop - 1e-6:                   # before the drop: a quiet hat on every beat
        t = first + k * beat
        if t < hole - 0.05:
            _add(y, _hat(rng, 0.10), t)
            if t >= build - 1e-6:                           # the build: snare hits that get closer and louder
                prog = (t - build) / max(drop - build, 1e-6)
                for j in range(4 if prog > 0.75 else 2 if prog > 0.4 else 1):
                    tt = t + j * beat / (4 if prog > 0.75 else 2 if prog > 0.4 else 1)
                    if tt < hole - 0.05:
                        _add(y, _snare(rng, 0.12 + 0.2 * prog), tt)
        k += 1
    if drop - build > 0.5:                                  # a noise riser under the build
        n = int((hole - build) * SR)
        a = int(build * SR)
        y[a:a + n] += 0.25 * _noise(rng, n) * 0.5 * np.linspace(0.03, 1, n) ** 1.6
    a, b = int(hole * SR), int(drop * SR)
    y[a:b] = 0.0                                            # the hole: true silence, ending on the drop
    k = 0
    while drop + k * beat < length - 0.3:                   # from the drop: the full pattern
        t = drop + k * beat
        pos = k % 4
        loud = 1.0 if t < outro else max(0.0, 1.0 - (t - outro) / max(length - outro, 1e-6))
        if half_time:
            if pos == 0:
                _add(y, _kick() * loud, t); _add(y, _bass(beat * 1.5) * loud, t)
            if pos == 2:
                _add(y, _snare(rng) * loud, t)
            _add(y, _hat(rng) * loud, t); _add(y, _hat(rng, 0.09) * loud, t + beat / 2)
        else:
            _add(y, _kick() * loud, t)
            if pos in (1, 3):
                _add(y, _snare(rng, 0.3) * loud, t)
            _add(y, _hat(rng) * loud, t + beat / 2)
            if pos == 0:
                _add(y, _bass(beat * 0.9) * loud, t)
        k += 1
    y = np.tanh(1.4 * y) / np.tanh(1.4)
    return (0.7 * y / np.abs(y).max()).astype(np.float32)


def computed(bpm, drop, length, y, half_time=False):
    """(sections dict, beats dict) from the arithmetic, with the energy table read from the samples."""
    beat, first, build, hole, outro = plan(bpm, drop, length)
    bar = 4 * beat
    nb = int((length - first) / beat + 1e-6) + 1
    beats = [round(first + k * beat, 3) for k in range(nb) if first + k * beat <= length]
    kd = int(round((drop - first) / beat))
    downs = [b for k, b in enumerate(beats) if (k - kd) % 4 == 0]
    import sections as S
    m = np.interp(np.arange(0, len(y) * S.SR // SR) * (SR / S.SR), np.arange(len(y)), y).astype(np.float32)
    rms2, low, high, flux, lflux = S.features(m)
    zone = min(2 * bar, S.DROP_ZONE_MAX_S)
    zone = round(zone / beat) * beat
    cuts = [(0.0, build, "intro"), (build, drop, "build"), (drop, drop + zone, "drop"), (drop + zone, outro, "groove"),
            (outro, length, "outro")]
    lev = {"intro": 0.15, "build": 0.3, "drop": 1.0, "groove": 1.0, "outro": 0.4}
    secs = [{"start": round(a, 3), "end": round(b, 3), "label": lab, "energy": lev[lab], "shot_s": S.SHOT_BAND[lab]}
            for a, b, lab in cuts if b - a > 1e-6]
    note = ("computed by guide.py from --bpm %g and --drop %g, not detected: exact for the guide, and only as right "
            "for the real sound as those two numbers" % (bpm, drop))
    sj = {"duration": round(length, 3), "bpm": round(bpm, 1), "beat_confidence": 9.99, "beats": beats,
          "bpm_candidates": [], "downbeat_guess": downs[0] if downs else None, "downbeat_from": "first_drop",
          "energy": S.energy_table(rms2, low, flux), "sections": secs, "drops": [round(drop, 3)],
          "drop_details": [{"t": round(drop, 3), "raw_t": round(drop, 3), "kind": "computed", "low_jump_db": None,
                            "rms_jump_db": None, "high_jump_db": None, "pulse": None, "snapped_to_beat": True,
                            "pickup_t": None, "rejected": None, "found_under": [round(bpm, 1)], "alternatives": [],
                            "stable": True, "lead_s": round(drop, 2), "grid_t": round(drop, 3), "grid_offset_ms": 0.0}],
          "shot_band": S.SHOT_BAND, "warnings": [note], "structure_bpm": round(bpm, 1),
          "tempo_readings": [{"bpm": round(bpm, 1), "from": "guide.py", "beat_confidence": 9.99}],
          "computed": True, "hole": [round(hole, 3), round(drop, 3)]}
    alts = sorted({round(bpm * f, 1) for f in (0.5, 2.0) if 55 <= bpm * f <= 210})
    bj = {"bpm": round(bpm, 2), "beat_s": round(beat, 4), "confidence": 1.0, "alt_bpm": alts,
          "candidates": [{"bpm": round(bpm, 1), "score": 1.0}], "margin": 1.0, "ambiguous": False,
          "beats_on_onsets": 1.0, "edl_beat": {"period": round(beat, 5), "offset": round(first, 4)},
          "beats": beats, "downbeats": downs, "downbeat_from": "drop", "downbeat_anchors": [round(drop, 3)],
          "max_drift_ms": 0.0, "hits": [], "onsets": [], "computed": True, "note": note}
    return sj, bj


def sync_text(bpm, drop, length, half_time):
    beat, first, build, hole, outro = plan(bpm, drop, length)
    fr = "  ".join("%d at %g fps" % (round(drop * f), f) for f in (24, 25, 30, 50))
    return "\n".join([
        "guide.wav is a timing guide, not music. The film is cut to it and delivered without it.",
        "",
        "bpm:                 %g%s" % (bpm, " (half-time pattern: kick on one, snare on three)" if half_time else ""),
        "film 0:00:           second 0.000 of guide.wav (the guide starts with the film)",
        "drop, film second:   %.3f  (frame %s)" % (drop, fr),
        "first beat:          %.3f s, then every %.4f s; bar one falls on the drop" % (first, beat),
        "silence before drop: %.3f to %.3f s (%.0f ms). Nothing plays here in the guide." % (hole, drop, (drop - hole) * 1000),
        "",
        "Lining up the real sound:",
        "1. Find the second of the real sound where its drop lands (D). With the file, sections.py prints it;",
        "   in the app, it is where the waveform jumps.",
        "2. The sound must start at film second %.3f minus D. If that is negative, trim that much off the" % drop,
        "   front of the sound instead.",
        "3. The cue to look for: if the film has a black hole before the drop, the sound's drop belongs on the",
        "   first picture frame after it (film second %.3f). Slide the sound until they meet." % drop,
        "",
        "Not known here: how finely the app lets a sound be slid against the picture. One frame is %.0f ms at"
        % (1000 / 25.0),
        "25 fps; if the app only moves in coarser steps, the drop can land a frame or two off whatever is done",
        "here. Check on the phone after placing it, and if it is off, say which way and by how much.",
        ""])


def main(argv):
    a = argv[1:]
    if not a or a[0] in ("-h", "--help"):
        sys.stderr.write(__doc__ + "\n")
        sys.exit(0 if a else 2)
    opt = {"--bpm": None, "--drop": None, "--len": "40", "--out": None}
    half, i = False, 0
    while i < len(a):
        if a[i] == "--half-time":
            half = True
        elif a[i] in opt:
            if i + 1 >= len(a):
                die(a[i] + " needs a value")
            opt[a[i]] = a[i + 1]
            i += 1
        else:
            die("unknown argument %s (usage: guide.py --bpm B --drop T [--len 40] [--half-time] --out DIR)" % a[i])
        i += 1
    if opt["--bpm"] is None or opt["--drop"] is None or not opt["--out"]:
        die("--bpm, --drop and --out are all needed")
    try:
        bpm, drop, length = float(opt["--bpm"]), float(opt["--drop"]), float(opt["--len"])
    except ValueError:
        die("--bpm, --drop and --len take numbers")
    if not 40 <= bpm <= 240:
        die("--bpm must be between 40 and 240")
    bar = 240.0 / bpm
    if not 5 <= length <= 600:
        die("--len must be between 5 and 600 seconds")
    if drop < 2 * bar:
        die("--drop %g is under two bars (%.2f s) in: there is no room for a setup before it" % (drop, 2 * bar))
    if drop > length - 4 * bar:
        die("--drop %g leaves under four bars (%.2f s) before the end at --len %g" % (drop, 4 * bar, length))
    out = opt["--out"]
    try:
        os.makedirs(out, exist_ok=True)
        y = render(bpm, drop, length, half)
        w = wave.open(os.path.join(out, "guide.wav"), "wb")
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.stack([y, y], 1) * 32767).astype("<i2").tobytes())
        w.close()
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        sj, bj = computed(bpm, drop, length, y, half)
        json.dump(sj, open(os.path.join(out, "sections.json"), "w"))
        json.dump(bj, open(os.path.join(out, "beats.json"), "w"))
        open(os.path.join(out, "sync.txt"), "w").write(sync_text(bpm, drop, length, half))
    except OSError as ex:
        die("cannot write into %s: %s" % (out, ex.strerror or ex))
    print("%s: guide.wav (%g s, %g bpm, drop at %.3f s), sections.json and beats.json (computed), sync.txt"
          % (out, length, bpm, drop))
    print("  edit list: \"music\": {\"src\": \"%s\", \"guide\": true}" % os.path.join(out, "guide.wav"))


if __name__ == "__main__":
    main(sys.argv)
