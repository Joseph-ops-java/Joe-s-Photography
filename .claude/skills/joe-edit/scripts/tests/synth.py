#!/usr/bin/env python3
"""synth.py [out-dir] [name ...] — synthetic music with known answers, for the music tests (numpy only).

Each track is built from drum and bass sounds at a known tempo, so the time of every beat, bar one, section and
drop is exact. `build(name)` returns (samples, truth); `write(name, folder)` writes <name>.wav (44.1 kHz mono) and
returns (path, truth). Run as a script it writes every track and its <name>.truth.json into out-dir.

truth: {"bpm", "first_beat", "drops": [s], "downbeats": [s], "sections": [{start, end, label, kind}], "note",
        "tempo_step": {"at": s, "bpm": b} or absent}

The tracks (TRACKS) are the regression set: one per failure the music audit found or feared.
  house_offbeat_sub  house, 124: the bass note sits on the off-beat, so a grid can lock half a beat out
  house_kick_click   house, 126: a kick with a bright click on it
  techno             128: four-on-the-floor, 16th hats
  trap               140: half-time, sparse 808, snare on three (two tempo readings)
  afro               100: syncopated kick, no kick on every beat
  dnb                174: two-step
  garage             132: two-step, swung 16ths
  buildkick          house, 126: the kick plays through the build, so the bass does not jump at the drop
  filter_open        house, 126: a muffled groove opens up at the drop
  lead3              house, 124: the drop comes 3.1 s into the file (a track trimmed tight)
  tempo_step         house, 124: the tempo steps up 0.8% after the first drop's eight bars
Beside them (EXTRA, tested by name):
  tempo_change       house, 100 then 112: the second drop runs 12% faster (one grid cannot hold both)
"""
import json, os, sys, wave
import numpy as np

SR = 44100


class _Kit:
    """The sounds. One seeded noise source per track, so a track is the same bytes on every run."""

    def __init__(self, seed):
        self.rng = np.random.default_rng(seed)

    @staticmethod
    def env(n, d):
        return np.exp(-np.arange(n) / SR * d)

    def kick(self, a=0.9, click=False):
        n = int(0.25 * SR); t = np.arange(n) / SR
        y = a * np.sin(2 * np.pi * np.cumsum(48 + 110 * np.exp(-t * 30)) / SR) * self.env(n, 13)
        if click:
            m = int(0.006 * SR)
            y[:m] += 0.5 * np.diff(self.rng.standard_normal(m + 1)) * np.exp(-np.arange(m) / SR * 900)
        return y

    def sub(self, dur, f=50, a=0.6):
        n = int(dur * SR)
        e = np.minimum(1, np.arange(n) / (0.005 * SR)) * np.minimum(1, (n - np.arange(n)) / (0.02 * SR))
        return a * np.sin(2 * np.pi * f * np.arange(n) / SR) * e

    def snare(self, a=0.5):
        n = int(0.18 * SR); t = np.arange(n) / SR
        return a * (0.7 * self.rng.standard_normal(n) * self.env(n, 22) + 0.5 * np.sin(2 * np.pi * 190 * t) * self.env(n, 30))

    def clap(self, a=0.45):
        n = int(0.14 * SR); nz = self.rng.standard_normal(n)
        return a * (nz - np.convolve(nz, np.ones(30) / 30, "same")) * self.env(n, 28)

    def hat(self, a=0.16):
        n = int(0.05 * SR)
        return a * np.diff(self.rng.standard_normal(n + 1)) * self.env(n, 110)

    def shaker(self, a=0.08):
        n = int(0.04 * SR)
        return a * np.diff(self.rng.standard_normal(n + 1)) * np.hanning(n)

    def chord(self, dur, a=0.10, root=220.0, bright=1.0):
        n = int(dur * SR); t = np.arange(n) / SR
        y = sum(np.sin(2 * np.pi * root * r * t + i) + bright * 0.3 * np.sin(2 * np.pi * root * r * 2 * t + i)
                for i, r in enumerate((1, 1.189, 1.498, 2.0)))
        return a * y / 4 * (0.85 + 0.15 * np.sin(2 * np.pi * 0.25 * t))

    def riser(self, dur, a=0.4):
        n = int(dur * SR)
        return a * np.diff(self.rng.standard_normal(n + 1)) * 0.5 * np.linspace(0.03, 1, n) ** 1.6


def _add(buf, s, at):
    a = int(round(at * SR))
    if 0 <= a < len(buf):
        e = min(len(buf), a + len(s))
        buf[a:e] += s[:e - a]


def _swing(pos, sw):
    """Move the odd 16ths (sw 0.5 = straight)."""
    s = pos * 4; i = int(np.floor(s + 1e-6))
    return (i - 1 + 2 * sw) / 4 if i % 2 == 1 and s - i < 1e-3 else pos


def _bar(style, sw, variant):
    """One bar as (position in beats, sound)."""
    K, S, C, H, B, SH = "kick", "snare", "clap", "hat", "sub", "shaker"
    if style == "house":
        ev = [(b, K) for b in range(4)] + [(b + .5, H) for b in range(4)] + [(1, C), (3, C)] + [(b + .5, B) for b in range(4)]
    elif style == "techno":
        ev = [(b, K) for b in range(4)] + [(b / 4, H) for b in range(16) if b % 4] + [(b + .5, B) for b in range(4)]
    elif style == "garage":
        ev = [(0, K), (1.75, K), (2.5, K), (1, S), (3, S)] + [(b / 4, H) for b in range(16) if b % 2] + [(0, B), (2.5, B)]
    elif style == "afro":
        ev = [(0, K), (1.5, K), (2, K), (3.5, K), (0.75, C), (1.5, C), (3, C)] + [(b / 4, SH) for b in range(16)] + [(0, B), (1.5, B), (2.75, B)]
    elif style == "trap":
        ev = [(0, K), (0, B), (2, S), (2.75, K), (2.75, B)] + [(b / 4, H) for b in range(16)]
        if variant % 2:
            ev += [(3.5 + i / 12, H) for i in range(6)] + [(1.5, K), (1.5, B)]
    elif style == "dnb":
        ev = [(0, K), (2.5, K), (1, S), (3, S)] + [(b / 2, H) for b in range(8)] + [(0, B), (2.5, B)]
    else:
        raise ValueError(style)
    return [(_swing(p, sw), s) for p, s in ev]


def _render_bar(kit, seg, t0, beat, style, sw, variant, parts, click):
    for p, s in _bar(style, sw, variant):
        if s in ("kick", "sub") and "low" not in parts:
            continue
        if s in ("snare", "clap") and "snare" not in parts:
            continue
        if s in ("hat", "shaker") and "hats" not in parts:
            continue
        t = t0 + p * beat
        if s == "sub":
            _add(seg, kit.sub(beat * 0.45), t)
        elif s == "kick":
            _add(seg, kit.kick(click=click), t)
        else:
            _add(seg, getattr(kit, s)(), t)


def _make(seed, bpm, style, plan, sw=0.5, lead=0.31, click=False, note=""):
    """plan: [(label, bars, kind[, tempo factor])]. kind is one of
       pad        chords only                       build      riser, hats and snare, no bass
       buildkick  as build, with kick and bass      full       the whole groove
       lpfull     the whole groove, low-passed      fade       chords fading out
    A section labelled "drop" is a true drop at its first sample."""
    kit = _Kit(seed)
    total = lead + sum(p[1] * 240.0 / (bpm * (p[3] if len(p) > 3 else 1.0)) for p in plan) + 0.4
    y = 0.002 * kit.rng.standard_normal(int(total * SR) + 1)
    truth = {"bpm": bpm, "first_beat": lead, "sections": [], "drops": [], "downbeats": [], "note": note}
    t0, bi, last = lead, 0, 1.0
    for p in plan:
        label, bars, kind = p[:3]
        fac = p[3] if len(p) > 3 else 1.0
        if fac != last:
            truth["tempo_step"] = {"at": round(t0, 4), "bpm": round(bpm * fac, 3)}
            last = fac
        beat = 60.0 / (bpm * fac); bar = 4 * beat
        d = bars * bar; n = int(d * SR) + int(0.4 * SR); seg = np.zeros(n)
        whole = int(np.ceil(bars - 1e-9))
        c = kit.chord(d, 0.09 if kind in ("full", "lpfull") else 0.11, bright=0.5 if kind == "pad" else 1.0)
        seg[:len(c)] += c
        if kind == "fade":
            seg[:int(d * SR)] *= np.linspace(1, 0.03, int(d * SR))
        if kind in ("build", "buildkick"):
            r = kit.riser(d); seg[:len(r)] += r
            for b in range(whole):
                _render_bar(kit, seg, b * bar, beat, style, sw, bi + b,
                            ("hats", "snare") + (("low",) if kind == "buildkick" else ()), click)
            for i in range(8):                                   # a snare roll over the last half bar
                _add(seg, kit.snare(0.3 + 0.03 * i), (bars - 1) * bar + i * beat / 4 + 2 * beat)
        if kind in ("full", "lpfull"):
            for b in range(whole):
                _render_bar(kit, seg, b * bar, beat, style, sw, bi + b, ("low", "snare", "hats"), click)
        if kind == "lpfull":                                     # a crude low-pass near 300 Hz
            k = int(SR / 600)
            seg = np.convolve(np.convolve(seg, np.ones(k) / k, "same"), np.ones(k) / k, "same") * 0.7
        a = int(round(t0 * SR)); e = min(len(y), a + n); y[a:e] += seg[:e - a]
        truth["sections"].append({"start": round(t0, 4), "end": round(t0 + d, 4), "label": label, "kind": kind})
        if label == "drop":
            truth["drops"].append(round(t0, 4))
        truth["downbeats"] += [round(t0 + b * bar, 4) for b in range(whole)]
        t0 += d; bi += whole
    y = np.tanh(1.6 * y) / np.tanh(1.6)                          # a soft limiter, like a mastered track
    y = 0.89 * y / np.abs(y).max()
    truth["duration"] = round(len(y) / SR, 3)
    return y.astype(np.float32), truth


def _std(intro=4, build=4):
    return [("intro", intro, "pad"), ("build", build, "build"), ("drop", 8, "full"), ("breakdown", 4, "pad"),
            ("build", 2, "build"), ("drop", 6, "full"), ("outro", 2, "fade")]


TRACKS = {
    "house_offbeat_sub": dict(seed=1, bpm=124, style="house", plan=_std(), note="bass note on the off-beat"),
    "house_kick_click": dict(seed=2, bpm=126, style="house", plan=_std(), click=True, note="kick with a click"),
    "techno": dict(seed=3, bpm=128, style="techno", plan=_std()),
    "trap": dict(seed=4, bpm=140, style="trap", plan=_std(), note="half-time: 70 and 140 both fit"),
    "afro": dict(seed=5, bpm=100, style="afro", plan=_std(), note="no kick on every beat"),
    "dnb": dict(seed=6, bpm=174, style="dnb", plan=_std(8, 8)),
    "garage": dict(seed=7, bpm=132, style="garage", sw=0.6, plan=_std(), note="swung two-step"),
    "buildkick": dict(seed=8, bpm=126, style="house",
                      plan=[("intro", 4, "pad"), ("build", 4, "buildkick"), ("drop", 8, "full"), ("breakdown", 4, "pad"),
                            ("build", 2, "buildkick"), ("drop", 6, "full"), ("outro", 2, "fade")],
                      note="the kick plays through the build: the bass does not jump at the drop"),
    "filter_open": dict(seed=9, bpm=126, style="house",
                        plan=[("intro", 8, "lpfull"), ("drop", 8, "full"), ("outro", 4, "fade")],
                        note="a low-passed groove opens at the drop"),
    "lead3": dict(seed=10, bpm=124, style="house", lead=0.2,
                  plan=[("intro", 1.5, "pad"), ("drop", 10, "full"), ("breakdown", 4, "pad"), ("drop", 6, "full"),
                        ("outro", 2, "fade")],
                  note="the first drop is 3.1 s into the file"),
    "tempo_step": dict(seed=11, bpm=124, style="house",
                       plan=[("intro", 4, "pad"), ("build", 4, "build"), ("drop", 8, "full"),
                             ("groove", 16, "full", 1.008), ("outro", 2, "fade", 1.008)],
                       note="the tempo steps up 0.8% eight bars after the drop"),
}

# Kept out of TRACKS (whose tests assume one tempo, or one small step): built and tested by name.
EXTRA = {
    "tempo_change": dict(seed=12, bpm=100, style="house",
                         plan=[("intro", 4, "pad"), ("drop", 16, "full"), ("breakdown", 4, "pad", 1.06),
                               ("build", 2, "build", 1.12), ("drop", 16, "full", 1.12), ("outro", 2, "fade", 1.12)],
                         note="a real change of tempo: 100 bpm, then 112 from the second drop"),
}


def build(name):
    return _make(**(TRACKS.get(name) or EXTRA[name]))


def write_wav(path, y, sr=SR):
    w = wave.open(path, "wb")
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
    w.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())
    w.close()


def write(name, folder):
    y, truth = build(name)
    path = os.path.join(folder, name + ".wav")
    write_wav(path, y)
    return path, truth


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        sys.exit(__doc__)
    os.makedirs(sys.argv[1], exist_ok=True)
    for nm in sys.argv[2:] or TRACKS:
        p, tr = write(nm, sys.argv[1])
        json.dump(tr, open(os.path.join(sys.argv[1], nm + ".truth.json"), "w"))
        print("%-18s %6.1f s  %g bpm  drops %s" % (nm, tr["duration"], tr["bpm"], tr["drops"]))
