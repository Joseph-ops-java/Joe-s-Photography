#!/usr/bin/env python3
"""snap.py <edl.json> <beats.json> [--tol 0.12] [--write out.json] [--cuts 3,7] [--grid beat|half|down|hits]
           [--selects selects.json] [--force]

Report how far every cut and sound effect of an edit sits from the music's beat grid, and move ONLY the cuts the
editor marked. It never refuses an edit and never moves a cut on its own: rules.md says a good moment is not bent
to a beat, and beat-locking is unproven for this style. Use it to see the offsets, then snap the cuts where the
picture has nothing to protect (a groove montage, a burst landing, a cut that is audibly late).

  <beats.json>   output of beats.py for the edit's music file (times in the track; the EDL's music "start" and
                 "at" are applied here, so run beats.py on the same file the EDL names)
  --tol S        a marked cut further than this from the grid is left alone and reported (default 0.12 s)
  --grid G       what unmarked rows are measured against, and the default for "snap": true (default: half).
                 "hits" measures every cut against the nearest ONSET beats.py heard (kick, snare or hat, with its
                 band and strength) instead of the grid, and against what random cut times would score on the
                 same track. It reports only: nothing is moved, and no rule is built on it yet
  --write FILE   write the snapped edit list (never overwrites the input unless you name it). Every plain clip
                 and gap is first given exactly the whole frames the renderer already gives it (same picture),
                 and the result is checked against render.py --plan
  --cuts i,j     also snap the cut INTO clips[i], clips[j] ... without editing the EDL
  --selects F    selects.json of the shoot: a clip that sits inside one of its moments may not be rolled past that
                 moment's in/out (the usable part of the take)
  --force        roll even when the frames it would uncover hold a cut or a flash (see below)

A ROLL ALWAYS UNCOVERS SOURCE FRAMES the editor did not choose: moving a cut later shows more of the outgoing
clip's tail, moving it earlier shows more of the incoming clip's head. So before a cut is moved:
  * limits: "in_min" / "out_max" on a clip (source seconds) are never crossed, nor a --selects moment's in/out,
    nor the ends of the source. Put them on any clip that sits next to a flash, a burned-in title, a camera bump;
  * picture: the uncovered frames are compared with the frame next to them. A jump (a cut or a flash inside the
    source, which finished exports are full of) stops the move: "cannot snap: the frames it would uncover ...".
A burned-in title fading up is too small a change to be seen this way: that is what the limits are for.
Every moved cut is listed afterwards with the clip's new in/out and the source frames now on screen that were not
before. LOOK AT THOSE FRAMES (render.py --draft, or ffmpeg -ss) before keeping the snapped edit.

Marking a cut: put "snap": true (or "beat" | "half" | "down" for downbeats only) on the INCOMING clip. The cut is
rolled: the outgoing clip's "out" and the incoming clip's "in" move by the same amount of timeline time, so every
other cut, title and sound effect stays where it was. The new cut time is the grid time rounded to a whole output
frame. Only plain clips can be rolled (src/in/out on both sides; no ramp, reverse, freeze, trans, burst, split or
black on either side): anything else is reported as "cannot snap" with the reason.

Sound effects are reported: "at" for a hit, and the END of the file for a riser or swell (they are placed at hit
time minus their length, so it is the end that must land). One that sat on a cut that was moved (within half a
frame) moves with it; no other sound is touched. Titles are not moved: check them against --plan afterwards.

Output: one row per cut (time, nearest grid point, offset in ms, on a downbeat or not, what was done), the median
offset before and after, and the share of cuts within 40 ms (one frame at 25 fps). Random cuts on a 120 bpm
half-beat grid have a median offset of about 60 ms; on Joe's four finished films and one trial track beats.py
grids sit within 35 ms of a detected onset for 47-95% of beats, so read offsets under about 40 ms as "on".
The sections.py drop sits within 8 ms of a beat of this grid on four of those five, and half a beat off on the
fifth (games-night: a drop on the off-beat, or a grid on it; beats.py --shift-half moves it once a listen says).

A cut inside one of the beats file's "unreliable" spans (where one tempo hands over to the next) is never moved.
When the beats file has "segments" (the tempo changes), each cut is measured against the grid of the stretch it
sits in. "down" is only as good as bar one: unless beats.py was run with --sections (downbeat_from "drop"), bar one
is a guess and snap.py says so before it moves anything onto it.
"""
import json, os, subprocess, sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))


def opt(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def main():
    valued = {"--tol", "--write", "--cuts", "--grid", "--selects"}
    import bisect
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return
    pos, a, k = [], sys.argv[1:], 0
    while k < len(a):
        if a[k] in valued:
            if k + 1 >= len(a):
                sys.exit(f"snap.py: {a[k]} needs a value")
            k += 2
            continue
        if a[k] == "--force":
            k += 1
            continue
        if a[k].startswith("--"):
            sys.exit(f"snap.py: unknown option {a[k]}\n" + __doc__.split("\n\n")[0])
        pos.append(a[k])
        k += 1
    if len(pos) != 2:
        sys.exit(__doc__.split("\n\n")[0])
    edl_path, beats_path = pos
    try:
        tol = float(opt("--tol", 0.12))
        if not 0 <= tol < 10:
            raise ValueError
    except ValueError:
        sys.exit("snap.py: --tol must be a number of seconds, e.g. 0.12")
    force = "--force" in sys.argv
    dgrid = opt("--grid", "half")
    if dgrid not in ("beat", "half", "down", "hits"):
        sys.exit("snap.py: --grid must be beat, half, down or hits")
    try:
        extra = {int(x) for x in (opt("--cuts", "") or "").split(",") if x.strip()}
    except ValueError:
        sys.exit("snap.py: --cuts takes clip numbers separated by commas, e.g. --cuts 3,7")
    try:
        edl = json.load(open(edl_path))
        b = json.load(open(beats_path))
        sel = json.load(open(opt("--selects"))) if opt("--selects") else None
    except (OSError, ValueError) as ex:
        sys.exit(f"snap.py: cannot read input: {ex}")
    if not isinstance(edl, dict) or not isinstance(edl.get("clips"), list) or not isinstance(b, dict):
        sys.exit("snap.py: the first file must be an edit list and the second a beats.py result")
    bad_cut = sorted(i for i in extra if not 1 <= i < len(edl["clips"]))
    if bad_cut:
        sys.exit(f"snap.py: --cuts {','.join(map(str, bad_cut))}: the edit has clips[1] to clips[{len(edl['clips']) - 1}] "
                 "to cut into")
    moments = (sel.get("moments") if isinstance(sel, dict) else sel) or []
    if not b.get("beats") or not b.get("beat_s"):
        sys.exit("snap.py: the beats file has no grid (run beats.py on the edit's music)")
    r = subprocess.run([sys.executable, os.path.join(HERE, "render.py"), edl_path, "--plan"], capture_output=True, text=True)
    if r.returncode:
        sys.exit("snap.py: the edit list does not validate:\n" + (r.stderr or r.stdout)[-1500:])
    plan = json.loads(r.stdout)
    fps = float(Fraction(plan["fps"]))
    segs = plan["segments"]
    m = edl.get("music") or {}
    shift = float(m.get("at", 0)) - float(m.get("start", 0))          # track time -> timeline time
    per, b0 = float(b["beat_s"]), float(b["beats"][0]) + shift
    d0 = (float(b["downbeats"][0]) + shift) if b.get("downbeats") else b0
    if float(b.get("confidence", 1)) < 0.45:
        print(f"warning: beats.py confidence is {b['confidence']} (below 0.45): this track has no steady grid here; "
              "do not snap to it")

    try:
        tsegs = [(float(g["start"]) + shift, float(g["end"]) + shift, float(g["beat_s"]), float(g["offset"]) + shift)
                 for g in b.get("segments") or []]
        nogrid = [(float(a_) + shift, float(e_) + shift) for a_, e_ in b.get("unreliable") or []]
        downs = sorted(float(v) + shift for v in b.get("downbeats") or [])
        onsets = sorted((float(h["t"]) + shift, str(h.get("band", "?")), float(h.get("strength", 0)))
                        for h in (b.get("onsets") or b.get("hits") or []) if isinstance(h, dict))
    except (KeyError, TypeError, ValueError):
        sys.exit("snap.py: the beats file's segments, downbeats or onsets are not in beats.py's form; run beats.py again")
    if len(tsegs) > 1:
        print(f"note: the tempo changes ({len(tsegs)} stretches: " + ", ".join(f"{60 / g[2]:.2f} bpm from {g[0]:.1f} s"
              for g in tsegs) + "); each cut is measured against the grid of its own stretch")

    for a_, e_ in nogrid:
        print(f"note: no beat grid between {a_:.1f} and {e_:.1f} s of the film (one tempo hands over to the next there): "
              "cuts inside it are measured but never moved")

    def seg(t):
        """(beat length, a beat time) of the grid under timeline time t."""
        if len(tsegs) < 2:
            return per, b0
        for a_, e_, p_, o_ in tsegs:
            if a_ <= t < e_:
                return p_, o_
        a_, e_, p_, o_ = tsegs[0] if t < tsegs[0][0] else tsegs[-1]
        return p_, o_

    def nearest(t, grid):
        p_, o_ = seg(t)
        if grid == "down":
            ref = min(downs, key=lambda d_: abs(d_ - t)) if downs else d0
            return ref + round((t - ref) / (4 * p_)) * 4 * p_
        step = p_ if grid == "beat" else p_ / 2
        return o_ + round((t - o_) / step) * step

    def is_down(g):
        if downs:
            return min(abs(g - d_) for d_ in downs) < 0.02
        return abs((g - d0) / (4 * per) - round((g - d0) / (4 * per))) * 4 * per < 0.02

    def near_hit(t):
        """(time, band, strength) of the onset nearest t."""
        k = bisect.bisect_left(onsets, (t,))
        return min(onsets[max(k - 1, 0):k + 1], key=lambda h: abs(h[0] - t))

    if dgrid == "hits" and not onsets:
        sys.exit("snap.py: --grid hits needs a beats file with \"onsets\" (run the current beats.py on the music)")
    want_down = dgrid == "down" or any(isinstance(c_, dict) and c_.get("snap") == "down" for c_ in edl["clips"])
    if want_down and b.get("downbeat_from") != "drop":
        print("warning: bar one in this beats file is a guess (downbeat_from: "
              f"{b.get('downbeat_from') or 'not given'}), so a cut snapped to \"down\" can land on beat 2, 3 or 4. "
              "Run beats.py <track> --sections s.json to anchor bar one to the drop, then snap again")

    clips = edl["clips"]

    def plain(i):
        c = clips[i]
        if "src" not in c or "out" not in c:
            return "not a plain clip"
        bad = [k_ for k_ in ("ramp", "reverse", "freeze", "trans") if c.get(k_)]
        return ("has " + "/".join(bad)) if bad else None

    base = os.path.dirname(os.path.abspath(edl_path))

    def spath(c):
        return c["src"] if os.path.exists(c["src"]) else os.path.join(base, c["src"])
    _dur = {}

    def photo(c):                                 # a photo has no source time: only its length on screen changes
        return str(c.get("src", "")).lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp"))

    def sdur(c):
        p = spath(c)
        if photo(c):
            return None
        if p not in _dur:
            o = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                               capture_output=True, text=True).stdout.strip()
            try:
                _dur[p] = float(o)
            except ValueError:
                _dur[p] = None
        return _dur[p]

    def limits(c):
        """(lowest "in", highest "out", why) this clip may be rolled to."""
        lo, hi, wl, wh = 0.0, sdur(c), "the start of the source", "the end of the source"
        for m_ in moments:
            try:
                same = os.path.basename(str(m_.get("src", ""))) == os.path.basename(c["src"])
                a_, b_ = float(m_["in"]), float(m_["out"])
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
            if same and a_ - 0.02 <= c["in"] and c["out"] <= b_ + 0.02:
                if a_ > lo:
                    lo, wl = a_, "the selects moment's in"
                if hi is None or b_ < hi:
                    hi, wh = b_, "the selects moment's out"
        try:
            if c.get("in_min") is not None and float(c["in_min"]) > lo:
                lo, wl = float(c["in_min"]), "its \"in_min\""
            if c.get("out_max") is not None and (hi is None or float(c["out_max"]) < hi):
                hi, wh = float(c["out_max"]), "its \"out_max\""
        except (TypeError, ValueError):
            sys.exit("snap.py: \"in_min\" and \"out_max\" must be numbers (source seconds)")
        return lo, hi, wl, wh

    def jump(c, a_, b_, edge):
        """Largest frame-to-frame change (0-255 mean absolute difference, 64x36 grey) across the source frames
        from a_ to b_ plus the kept frame next to them; None when the frames cannot be read."""
        import numpy as np
        if photo(c):
            return None
        f0 = max(a_ - (1.5 / fps if edge == "tail" else 0), 0)
        f1 = b_ + (1.5 / fps if edge == "head" else 0)
        r_ = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{f0:.4f}", "-t", f"{f1 - f0:.4f}", "-i", spath(c),
                             "-vf", "scale=64:36,format=gray", "-f", "rawvideo", "-"], capture_output=True)
        fr = np.frombuffer(r_.stdout, np.uint8)
        if r_.returncode or len(fr) < 2 * 64 * 36:
            return None
        fr = fr[:len(fr) // (64 * 36) * 64 * 36].reshape(-1, 64 * 36).astype(np.float32)
        return float(np.abs(np.diff(fr, axis=0)).mean(axis=1).max())

    # Whole frames first: give every plain clip and gap exactly the frames the renderer already gives it. The
    # picture does not change, and a rolled cut can no longer tip a later half-frame boundary the other way.
    per_clip = {}
    for s_ in segs:
        per_clip.setdefault(s_["clip"], []).append(s_)
    for i, ss in per_clip.items():
        c = clips[i]
        if len(ss) != 1:
            continue
        nfr = ss[0]["frames"]
        if "src" in c and "out" in c and not c.get("ramp") and not c.get("freeze"):
            new_out = round(c["in"] + nfr / fps * float(c.get("speed", 1)), 6)
            d_ = sdur(c)
            if d_ is not None and new_out > d_ + 1e-6 and new_out > c["out"]:
                continue                       # at the very end of the source: the renderer's count stands, leave it
            c["out"] = new_out
        else:
            for k_ in ("black", "bars"):
                if k_ in c:
                    c[k_] = round(nfr / fps, 6)
            if ("split" in c or "grid" in c) and "dur" in c:
                c["dur"] = round(nfr / fps, 6)
    rows, before, after, changed, moved, look, stuck, hit_rows = [], [], [], 0, [], [], [], []
    for n in range(1, len(segs)):
        s, pv = segs[n], segs[n - 1]
        t = s["start"]
        i, j = s["clip"], pv["clip"]
        c = clips[i]
        mark = c.get("snap") if isinstance(c, dict) else None
        if i in extra and not mark:
            mark = True
        inner = i == j                                           # a boundary inside a burst/split: one EDL entry
        grid = mark if isinstance(mark, str) else dgrid
        if grid not in ("beat", "half", "down") and not (grid == "hits" and not isinstance(mark, str)):
            sys.exit(f"snap.py: clips[{i}] \"snap\" must be true, \"beat\", \"half\" or \"down\"")
        hit = near_hit(t) if grid == "hits" else None
        g = hit[0] if hit else nearest(t, grid)
        off = t - g
        before.append(abs(off))
        act, new_off = "", off
        if hit:
            act = f"{hit[1]} onset, strength {hit[2]:.2f}" + ("; marked, but hits are reported only" if mark else "")
            hit_rows.append((abs(off), hit[1]))
        elif mark and not inner and any(a_ <= t < e_ for a_, e_ in nogrid):
            act = "left: no beat grid here (the tempo is changing)"
        elif mark and not inner:
            why = plain(i) or plain(j) or ("burst" if s.get("burst") or pv.get("burst") else None)
            tq = round(g * fps) / fps
            d = tq - t
            if why:
                act = f"cannot snap: {why}"
            elif abs(off) > tol:
                act = f"left: {abs(off) * 1000:.0f} ms is over --tol"
            elif abs(d) < 0.5 / fps:
                act = "already on the grid"
            else:
                pc, sp_p, sp_c = clips[j], float(clips[j].get("speed", 1)), float(c.get("speed", 1))
                d = round(d * fps) / fps                              # a whole number of frames
                n_out, n_in = pc["out"] + d * sp_p, c["in"] + d * sp_c
                if photo(c):                                          # a photo gives or takes the time at its end
                    n_in = c["in"]
                    if c["out"] - d - c["in"] < 1.5 / fps:
                        n_in = c["out"]                               # caught below as "no room"
                lo_c, _, why_lo, _ = limits(c)
                _, hi_p, _, why_hi = limits(pc)
                if n_in < lo_c - 1e-6:
                    act = f"cannot snap: the incoming clip would start at {n_in:.3f}, before {why_lo} ({lo_c:.3f})"
                elif n_in >= c["out"] - sp_c / fps:
                    act = "cannot snap: the incoming clip has no room"
                elif n_out <= pc["in"] + sp_p / fps:
                    act = "cannot snap: the outgoing clip has no room"
                elif hi_p is not None and n_out > hi_p + 1e-6:
                    act = f"cannot snap: the outgoing clip would end at {n_out:.3f}, past {why_hi} ({hi_p:.3f})"
                else:
                    # which source frames does this uncover, and is there a cut or flash in them?
                    if d > 0:
                        who, wc, ra, rb, edge = j, pc, pc["out"], n_out, "tail"
                    else:
                        who, wc, ra, rb, edge = i, c, n_in, c["in"], "head"
                    jmp = jump(wc, ra, rb, edge)
                    if jmp is not None and jmp > 22 and not force:
                        act = (f"cannot snap: the frames it would uncover (clips[{who}] {os.path.basename(wc['src'])} "
                               f"{ra:.3f}-{rb:.3f}) hold a cut or a flash (frame change {jmp:.0f} of 255); --force to roll anyway")
                    else:
                        old = (pc["in"], pc["out"], c["in"], c["out"])
                        pc["out"], c["in"] = round(n_out, 6), round(n_in, 6)
                        if photo(c):
                            c["out"] = round(c["out"] - d, 6)
                        c["_snapped"] = f"{d * 1000:+.0f} ms to {grid} grid"
                        new_off = tq - g
                        act = f"moved {d * 1000:+.0f} ms"
                        changed += 1
                        moved.append((t, d))
                        look.append(f"  cut at {t:.3f} -> {t + d:.3f}: clips[{j}] in/out {old[0]:g}/{old[1]:g} -> "
                                    f"{pc['in']:g}/{pc['out']:g}, clips[{i}] in/out {old[2]:g}/{old[3]:g} -> "
                                    f"{c['in']:g}/{c['out']:g}. New on screen: clips[{who}] "
                                    f"{os.path.basename(wc['src'])} {ra:.3f}-{rb:.3f} s"
                                    + ("" if jmp is None else f" (largest frame change {jmp:.0f} of 255)"))
            if act.startswith("cannot snap"):
                stuck.append(f"clips[{i}] at {t:.3f} s: {act[13:]}")
        after.append(abs(new_off))
        rows.append((t, i, g, off, is_down(nearest(t, 'beat')) and abs(t - nearest(t, 'beat')) < 0.04, grid, act))

    def med(v):
        v = sorted(v)
        return v[len(v) // 2] if v else 0.0

    if stuck:
        print(f"{len(stuck)} marked cut(s) cannot be snapped:")
        for x in stuck:
            print("  " + x)
    print(f"grid: {b['bpm']} bpm, beat {per:.4f} s, first beat on the timeline at {b0:.3f} s; film {plan['fps']} fps"
          + (f"; measured against {len(onsets)} onsets" if dgrid == "hits" else ""))
    print(f"{'cut at':>8}  {'into':>9}  {'grid':>8}  {'offset':>8}  on")
    for t, i, g, off, down, grid, act in rows:
        print(f"{t:8.3f}  clips[{i:>2}]  {g:8.3f}  {off * 1000:+6.0f}ms  {'DOWN' if down else grid:4s}  {act}")
    within = sum(1 for x in before if x <= 0.04)
    print(f"cuts: {len(rows)}; median offset {med(before) * 1000:.0f} ms, {within} within 40 ms"
          + (f"; after snapping {changed}: median {med(after) * 1000:.0f} ms, {sum(1 for x in after if x <= 0.04)} within 40 ms"
             if changed else ""))
    if hit_rows:
        lo_, hi_ = segs[0]["start"], segs[-1]["start"]
        probe = [lo_ + (hi_ - lo_) * (k_ + 0.5) / 2000 for k_ in range(2000)]
        chance = sorted(abs(near_hit(t_)[0] - t_) for t_ in probe)
        c40 = sum(1 for x in chance if x <= 0.04) / len(chance)
        by = {}
        for d_, band in hit_rows:
            by.setdefault(band, []).append(d_)
        print(f"hits: {len(hit_rows)} cuts, median {med([d_ for d_, _ in hit_rows]) * 1000:.0f} ms from the nearest onset, "
              f"{sum(1 for d_, _ in hit_rows if d_ <= 0.04)} within 40 ms; random times on this track: median "
              f"{chance[len(chance) // 2] * 1000:.0f} ms, {c40 * 100:.0f}% within 40 ms. Nearest onset by band: "
              + ", ".join(f"{k_} {len(v_)} (median {med(v_) * 1000:.0f} ms)" for k_, v_ in sorted(by.items())))
    print("note: the drop cut (and the impact on it) follows the drop time from sections.py, not this grid. The two "
          "are measured in different ways (grid_offset_ms in sections.json says how far apart): an offset of a frame "
          "on that row is expected. Leave the drop cut where sections.py puts it and do not mark it \"snap\"")
    if look:
        print("moved cuts: look at the frames each one newly shows before keeping the edit")
        for x in look:
            print(x)
    for x in edl.get("sfx") or []:
        if not isinstance(x, dict) or "src" not in x or "at" not in x:
            continue
        name = os.path.basename(x["src"]).lower()
        t, what = float(x["at"]), "at"
        if "riser" in name or "swell" in name:
            p = x["src"] if os.path.exists(x["src"]) else os.path.join(os.path.dirname(os.path.abspath(edl_path)), x["src"])
            dur = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                 capture_output=True, text=True).stdout.strip()
            if dur:
                t, what = t + float(dur), "end"
        tag = ""
        for t_old, d in moved:                                  # a sound that sat on a moved cut goes with it
            if abs(t - t_old) <= 0.5 / fps + 1e-6:
                x["at"] = round(float(x["at"]) + d, 4)
                t += d
                tag = f"  (moved {d * 1000:+.0f} ms with its cut)"
        g = nearest(t, "beat")
        cut = min((abs(t - (r_[0] + dict(moved).get(r_[0], 0))) for r_ in rows), default=9)
        print(f"sfx {os.path.basename(x['src']):16s} {what} {t:7.3f}  {1000 * (t - g):+5.0f} ms from a beat, "
              f"{cut * 1000:.0f} ms from the nearest cut{tag}")
    out = opt("--write")
    if out or changed:
        # prove it BEFORE writing: plan the new edit and compare every boundary with what was intended
        chk = os.path.join(base, f".snap-check-{os.getpid()}.json")
        json.dump(edl, open(chk, "w"), indent=1)
        r = subprocess.run([sys.executable, os.path.join(HERE, "render.py"), chk, "--plan"], capture_output=True, text=True)
        os.remove(chk)
        if r.returncode:
            msg = (r.stderr or r.stdout).strip().replace(chk, edl_path)[-400:]
            sys.exit("snap.py: the snapped edit does not validate, so nothing was written: " + msg)
        new = json.loads(r.stdout)["segments"]
        want = [s_["start"] + dict(moved).get(s_["start"], 0) for s_ in segs]
        bad = [(w_, n_["start"]) for w_, n_ in zip(want, new) if abs(w_ - n_["start"]) > 0.25 / fps]
        if bad or len(new) != len(segs):
            sys.exit("snap.py: these cuts did not land as planned (expected, got): "
                     + ", ".join(f"{w_:.3f}/{g_:.3f}" for w_, g_ in bad[:8]) + "; nothing was written")
        print(f"verified with render.py --plan: {changed} cut(s) moved, every other cut where it was, "
              f"length {plan['total']} s")
        if out:
            json.dump(edl, open(out, "w"), indent=1)
            print(f"wrote {out} (clip lengths rounded to whole frames)")
        else:
            print("nothing written: add --write <file> to keep the snapped edit")


if __name__ == "__main__":
    try:                                                 # "<script> -h | head": the reader left; no traceback
        code = main()
        sys.stdout.flush()
    except BrokenPipeError:
        import os as _os
        _os.dup2(_os.open(_os.devnull, _os.O_WRONLY), sys.stdout.fileno())
        code = 0
    sys.exit(code)
