#!/usr/bin/env python3
"""draft.py <sections.json> <beats.json> <selects.json|photos.json> --track T --out edl.json [--len 28] [--fps F]
         [--look room] [--sfx-dir DIR]
A first-draft edit list from the song's structure, the beat grid and the ranked selects. It does the arithmetic a
session gets wrong by hand (where the drop lands, the hole and its mute, whole-beat shot lengths, burst frames, a
cut on every section start, the body ending on a bar line) and fills the slots by rank and role. It is a STARTING
POINT: nobody has looked at a builder-made film. Every "why" starts "DRAFT:": rules_check.py warns (0.draft) and
gate.py BLOCKS until each shot has been looked at on the sheet, kept or swapped, and given its real reason.

What it places, each time rounded to a frame once, from the drop's measured time (drop_details.raw_t):
  setup       whole bars before the first drop, 3-8 s, as near 6 s as the track allows; music.start follows
  hole        0.24-0.26 s of black ending on the drop frame, and the same span in music.mute
  filter      music.filter = {"until": the drop} (the band filter; add "speech": true by hand when a spoken line is
              part of the music file)
  drop image  2 beats, the biggest readable face left; a photo gets a punch on the second kick
  burst       2 beats of quarter-beat shots (frames = round(beat / 4 * fps)) straight after the drop image
  body        2 beats a shot, falling to 1.5 and 1 toward the end; a cut on every section start
  quiet beat  ONE 2-6 s shot, the calmest wide one, last before the end card; the body ends on a bar line
  end card    2 s black with the stand-in sign-off; the impact from --sfx-dir on the drop
Whole-beat slots are used only when sections.py and beats.py agree on the tempo (one entry in sections.json's
"tempo_readings", beats.py not "ambiguous", confidence 0.45 or more). Otherwise slots are the middle of each
section's shot band in seconds, and the printout says so: check the tempo first (beats.py --bpm-hint).

Roles come from the selects' own tags: "scale" (close, medium, wide, no-face), "calm", face size and brightness,
"pose", "shaky"/"soft". A face box is pasted only where the clip holds the moment's face_t.

It also NAMES, and does not place, the two kinetic devices the references lean on, so the session can decide:
  ramp candidate   per drop: the 50/60 fps moment with the most subject motion that is long enough, with the
                   clip to paste (rule 3: at most 2 ramps, at the drop)
  whip pair        per drop: the best REAL pair of camera whips in the footage (selects.json "whips": two
                   different takes whose directions agree within 45 degrees), outgoing and incoming clip to
                   paste. No pair in the footage = no whip: a faked one reads as a wipe
Written beside --out: brief.json (what was decided and what to check) and log.json (every slot: the pick, its
rank, why, and the next three candidates to swap in). Keep all three in the scratchpad, not in the repository.
A body shot avoids the people of the shots up to two slots either side of it, and a photo taken within two frames
of one of those (the same moment shot twice).
Exit 0 = a draft was written; 2 = it could not be built (no drop, under 3 s of lead, no usable pictures, or a
source named in the selects that cannot be found: run it from the folder selects.py was run in)."""
import json, math, os, sys

HOLD_BAD = {"face-silhouette", "black", "blown", "away"}
PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp")


def die(msg):
    print("draft.py: " + msg, file=sys.stderr)
    sys.exit(2)


def load(path, what):
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError) as e:
        die(f"cannot read {what} {path}: {e}")


def ang(v):
    return math.degrees(math.atan2(v[1], v[0])) % 360


def ang_diff(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)


def whip_pairs(sel):
    """Pairs of real whips from different takes whose directions agree within 45 degrees, fastest first."""
    ws = [w for w in sel.get("whips") or [] if isinstance(w, dict) and "src" in w and "dir" in w]
    out = []
    for i, a in enumerate(ws):
        for b in ws[i + 1:]:
            if a["src"] == b["src"] and abs(float(a["t"]) - float(b["t"])) < 2:
                continue
            d = ang_diff(float(a["dir"]), float(b["dir"]))
            if d <= 45:
                out.append({"out": a, "in": b, "angle_apart": round(d, 1),
                            "speed": round(min(float(a.get("speed", 0)), float(b.get("speed", 0))), 1)})
    return sorted(out, key=lambda p: -p["speed"])


def main(argv):
    if not argv or "-h" in argv or "--help" in argv:
        print(__doc__)
        return 0
    a = list(argv)

    def opt(n, d=None):
        if n in a:
            k = a.index(n)
            if k + 1 >= len(a):
                die(f"{n} needs a value")
            v = a[k + 1]
            del a[k:k + 2]
            return v
        return d
    track, out, look, sfx_dir = opt("--track"), opt("--out"), opt("--look"), opt("--sfx-dir")
    try:
        want, fps = float(opt("--len", 28)), opt("--fps")
        fps = float(fps) if fps else None
    except ValueError:
        die("--len and --fps take numbers")
    if len(a) != 3 or not track or not out or [x for x in a if x.startswith("--")]:
        die(__doc__.split("\n\n")[0].replace("\n", " "))
    S, B, P = load(a[0], "sections"), load(a[1], "beats"), load(a[2], "selects")
    selp = a[2]
    notes, log = [], []
    items = P.get("photos") or P.get("moments") or []
    photo = bool(P.get("photos"))
    if not items:
        die(f"{selp} holds no \"photos\" or \"moments\": run selects.py first")
    base = os.path.dirname(os.path.abspath(selp))

    def src_of(p):
        s = str(p["src"])                                     # selects.py writes paths as they were typed
        if os.path.isabs(s):
            return s
        for root in (os.getcwd(), base, os.path.dirname(base)):
            if os.path.exists(os.path.join(root, s)):
                return os.path.normpath(os.path.join(os.path.abspath(root), s))
        return os.path.normpath(os.path.join(base, s))
    lost = [str(p["src"]) for p in items if isinstance(p, dict) and p.get("src") and not os.path.exists(src_of(p))]
    if lost:
        die(f"{len(lost)} of {len(items)} sources in {selp} cannot be found, first: {lost[0]} (looked in {os.getcwd()}, {base} and "
            f"{os.path.dirname(base)}). selects.py writes paths as they were typed: run draft.py from the folder selects.py was run in")
    if fps is None:
        if photo:
            fps = 25.0
        else:
            votes = {}
            for c in P.get("clips") or []:
                f = float(c.get("fps") or 0)
                while f > 60:
                    f /= 2
                if f > 0:
                    votes[round(f, 3)] = votes.get(round(f, 3), 0) + float(c.get("dur") or 1)
            fps = max(votes, key=votes.get) if votes else 25.0
    fr = lambda t: round(t * fps) / fps
    # ---- the drop and the tempo
    drops = S.get("drops") or []
    if not drops:
        die("no drop in sections.json. Listen to what sections.py printed, then pin one: sections.py <track> --drop T")
    det = (S.get("drop_details") or [{}])[0]
    drop_tr = float(det.get("raw_t", drops[0]))
    if det.get("stable") is False:
        notes.append(f"the drop at {drop_tr:.2f} s is marked not stable by sections.py: confirm it (review.py --beats) before trusting this draft")
    beat = float(B.get("beat_s") or 0)
    for sg in B.get("segments") or []:                      # the grid under the drop when the tempo has stretches
        if float(sg.get("start", 0)) <= drop_tr < float(sg.get("end", 1e9)) and sg.get("beat_s"):
            beat = float(sg["beat_s"])
    readings = S.get("tempo_readings") or []
    agree = bool(beat) and len(readings) <= 1 and not B.get("ambiguous") and float(B.get("confidence") or 0) >= 0.45 \
        and not B.get("tempo_change")
    if not beat:
        bpm = float(S.get("bpm") or 0)
        if not bpm:
            die("no tempo: beats.json has no \"beat_s\" (bpm null) and sections.json no bpm. Cut this track by section, by hand")
        beat = 60.0 / bpm
    if not agree:
        notes.append("the two tempo readings do not agree (or beats.py is unsure): shots are set from the section bands in "
                     "seconds, NOT on whole beats. Settle the tempo (beats.py --bpm-hint, review.py --beats) and run draft.py again")
    bar = 4 * beat
    band = dict(S.get("shot_band") or {})
    for k_, v_ in (("intro", (1.5, 3.0)), ("build", (1.0, 2.0)), ("groove", (0.5, 1.5)), ("breakdown", (2.0, 6.0)), ("outro", (1.5, 4.0))):
        band.setdefault(k_, list(v_))
    band["drop"] = band["groove"]
    # ---- setup: whole bars before the drop, 3-8 s, nearest 6 s
    bars = [k for k in range(1, 17) if 3.0 <= k * bar <= 8.0 and k * bar <= drop_tr + 1e-6]
    if not bars:
        die(f"the track gives {drop_tr:.2f} s before its drop and no whole number of bars fits a 3-8 s setup. Use a "
            "venue-sound or spoken setup before the music (\"at\" above 0), by hand")
    edges = [float(x["start"]) for x in S["sections"]]

    def cost(k):                                              # a section start inside the setup needs a cut of its own:
        st = drop_tr - k * bar                                # prefer a setup that begins on one or holds none
        inside = [e - st for e in edges if 0.2 < e - st < k * bar - 0.2]
        return abs(k * bar - 6.0) + (10 if any(x < 1.0 or k * bar - x < 1.0 for x in inside) else 2 * len(inside))
    setup = min(bars, key=cost) * bar
    start, drop = drop_tr - setup, fr(setup)
    secs = [dict(s, start=float(s["start"]) - start, end=float(s["end"]) - start) for s in S["sections"] if float(s["end"]) - start > 0]
    dur_tr = float(S.get("duration") or secs[-1]["end"] + start)

    def lab_at(t):
        return next((x["label"] for x in secs if x["start"] - 0.02 <= t < x["end"] - 0.02), secs[-1]["label"])
    card = 2.0
    nb = max(2, round((want - card - setup) / bar))
    while nb > 2 and setup + nb * bar + card > dur_tr - start - 0.05:
        nb -= 1                                               # the track must cover the film, end card included
    end = setup + nb * bar                                    # the body ends on a bar line
    if setup + nb * bar + card > dur_tr - start - 0.05:
        notes.append(f"the track ends before the film does ({dur_tr - start:.1f} s of it from music.start): use a longer track or a shorter --len")
    grid = lambda k: setup + k * beat
    # ---- slots [t0, t1, role] in exact seconds; rounded to frames once, when the clips are written
    slots = []
    n_beats = round(setup / beat)
    cap = 99                                                  # video: no setup shot longer than the takes can fill
    if not P.get("photos"):
        ls = sorted((float(p.get("take_out", p.get("out", 0))) - float(p.get("take_in", p.get("in", 0))) for p in items), reverse=True)
        cap = max(1, int(ls[min(3, len(ls) - 1)] / beat + 0.02)) if ls else 1
    if agree:
        pat = []
        while sum(pat) < n_beats:
            lab = lab_at(sum(pat) * beat + 0.05)
            lo_, hi_ = band.get(lab, band["build"])
            mx, mn = max(1, min(int(hi_ * 1.1 / beat), cap)), max(1, math.ceil(lo_ * 0.9 / beat))
            L = min(mx, pat[-1] if pat else mx, n_beats - sum(pat))
            left = n_beats - sum(pat) - L
            if 0 < left < mn:
                L = max(mn, n_beats - sum(pat) - mn) if n_beats - sum(pat) - mn >= mn else n_beats - sum(pat)
            pat.append(int(max(L, 1)))
        pat.sort(reverse=True)                               # a build never gets a longer shot after a shorter one
        t = 0.0
        for i, L in enumerate(pat):
            slots.append([t, t + L * beat, "hook" if i == 0 else "setup"])
            t += L * beat
    else:
        n = max(2, round(setup / 1.6))
        for i in range(n):
            slots.append([setup * i / n, setup * (i + 1) / n, "hook" if i == 0 else "setup"])
    hole = 0.24 if fps <= 30 else 0.26
    hole = round(hole * fps) / fps
    slots[-1][1] = drop - hole
    lo_b = band.get(lab_at(slots[-1][0] + 0.05), band["build"])[0]
    if len(slots) >= 3 and slots[-1][1] - slots[-1][0] < lo_b * 0.9:      # the hole left the last setup shot too short:
        mid = (slots[-2][0] + slots[-1][1]) / 2                            # share the time with the shot before it
        slots[-2][1] = slots[-1][0] = mid
    slots.append([drop, grid(2), "drop"])
    slots.append([grid(2), grid(4), "burst"])
    body_end = round((end - setup) / beat)
    slow_beats = max(5, math.ceil(2.2 / beat))
    bounds = sorted({round((s["start"] - setup) / beat) for s in secs if setup + 4 * beat + 0.2 < s["start"] < end - 0.2})
    kb, i = 4.0, 0
    stop = body_end - slow_beats
    late = [b for b in bounds if b > stop - 2]                # a section that starts under the quiet beat: the quiet beat starts there
    if late:
        stop = late[0]
        if (body_end - stop) * beat > 6.0:
            stop = body_end - slow_beats
    while kb < stop - 1e-6:
        third = grid(kb) / end
        lab = lab_at(grid(kb) + 0.05)
        if not agree:
            lo_, hi_ = band.get(lab, band["groove"])
            L = (lo_ + hi_) / 2 / beat * (1.15 if third < 0.45 else 0.9 if third < 0.7 else 0.75)
        elif lab in ("groove", "drop"):
            L = 2 if third < 0.45 else (2 if i % 3 == 0 else 1.5) if third < 0.7 else (1.5 if i % 2 else 2)
            if third >= 0.8:
                L = 1.5 if i % 2 else 1
        else:
            lo_, hi_ = band.get(lab, band["groove"])
            L = max(1, min(int(hi_ / beat), round((lo_ + hi_) / 2 / beat)))
        nx = [b for b in bounds if kb < b < kb + L + 0.99]
        if nx:
            L = nx[0] - kb                                    # land a cut on the section start, no sliver before it
        if kb + L > stop - 0.99:
            L = stop - kb
        slots.append([grid(kb), grid(kb + L), "body"])
        kb += L
        i += 1
    slots.append([grid(kb), end, "slow"])
    if not 2.0 <= end - grid(kb) <= 6.0:
        notes.append(f"the quiet beat came out {end - grid(kb):.2f} s (rule 1 wants 2-6 s): adjust --len")
    # ---- pictures
    pool = [p for p in items if not (set(p.get("flags") or []) & {"black", "blown"}) and "near-duplicate" not in (p.get("flags") or [])
            and not p.get("like")]
    if not pool:
        die("no usable picture in the selects (all black, blown or duplicates)")
    used = set()
    span = lambda p: (float(p.get("take_in", p.get("in", 0))), float(p.get("take_out", p.get("out", 0))))
    length = lambda p: 1e9 if photo else span(p)[1] - span(p)[0]
    flags = lambda p: set(p.get("flags") or [])
    fh = lambda p: float(p.get("face_h") or 0)
    fl = lambda p: float(p.get("face_luma") or 0)
    score = lambda p: float(p.get("score") or 0)
    readable = lambda p: fh(p) >= 0.15 and fl(p) >= 35 and p.get("pose") in (None, "front") and not flags(p) & HOLD_BAD
    steady = lambda p: not flags(p) & {"shaky", "soft"}

    def overlaps(p):
        if photo:
            return any(src_of(p) == u[0] for u in used)
        a0, a1 = span(p)
        return any(src_of(p) == u[0] and min(a1, u[2]) - max(a0, u[1]) > 0 for u in used)

    def take(d, key, pred=lambda p: True, role=""):
        free = [p for p in pool if not overlaps(p) and length(p) >= d - 0.5 / fps]
        c = [p for p in free if pred(p) and steady(p)] or [p for p in free if pred(p)] or [p for p in free if steady(p)] or free
        if not c:
            return None, []
        c = sorted(c, key=key, reverse=True)
        p = c[0]
        used.add((src_of(p),) + (span(p) if not photo else (0, 0)))
        return p, [{"rank": q.get("rank"), "name": q.get("name") or os.path.basename(str(q["src"]))} for q in c[1:4]]

    def clip(p, d, why, move=None):
        c = {"src": src_of(p), "in": 0, "out": round(d, 4), "why": "DRAFT: " + why}
        if not photo:
            a0, a1 = span(p)
            peak = float(p.get("peak", (a0 + a1) / 2))
            s0 = max(a0, min(peak - d / 2, a1 - d))
            c["in"], c["out"] = round(s0, 3), round(s0 + d, 3)
            c["_take"] = (a0, a1)
            ft = p.get("face_t")
            if p.get("face") and ft is not None and c["in"] <= float(ft) <= c["out"]:
                c["face"] = p["face"]
        else:
            if move and d >= 0.8:
                c["move"] = move
            c["face"] = p["face"] if p.get("face") else False
        return c

    name = lambda p: p.get("name") or os.path.basename(str(p["src"]))
    series = [] if not photo else max((p.get("series") or [] for p in items), key=len, default=[])
    plan = []
    for t0, t1, role in slots:
        a_, b_ = fr(t0), fr(t1)
        if b_ - a_ >= 1.5 / fps:
            plan.append({"role": role, "start": a_, "end": b_, "dur": round(b_ - a_, 4), "section": lab_at(t0 + 0.05), "out": []})
    cut_at = lambda t: next((k for k, sl in enumerate(plan) if abs(sl["start"] - t) < 0.5 / fps), None)
    # section starts inside the setup get their cut (the slot that crosses one is split there)
    for e in edges:
        t = fr(e - start)
        for k, sl in enumerate(plan):
            if sl["role"] in ("hook", "setup") and sl["start"] + 0.45 < t < sl["end"] - 0.45:
                plan[k:k + 1] = [dict(sl, end=t, dur=round(t - sl["start"], 4), out=[]),
                                 dict(sl, role="setup", start=t, dur=round(sl["end"] - t, 4), out=[], section=lab_at(t + 0.05))]
                break
    state = {"people": None, "punches": 0}
    placed = {}                                              # slot number -> its picture, for the neighbour test below
    shot_no = {name(p): k for k, p in enumerate(sorted(items, key=name))}     # shooting order, by file name

    def crowded(p, k):
        """How much this picture repeats what the slots up to two either side already show: a person of theirs, or
        (photos) a frame taken within two of one of them, which is the same moment shot twice."""
        pen = 0.0
        for j, q in placed.items():
            if abs(j - k) > 2 or q is p:
                continue
            if set(p.get("people") or []) & set(q.get("people") or []):
                pen = max(pen, 0.6)
            if photo and (abs(shot_no.get(name(p), -99) - shot_no.get(name(q), 99)) <= 2
                          or (p.get("series") and name(q) in [os.path.basename(str(x)) for x in p["series"]])):
                pen = max(pen, 1.5)
        return pen

    def fill(sl, d, n_before):
        role = sl["role"]
        if role == "hook":
            p, alt = take(d, lambda p: score(p) + 0.01 * min(fl(p), 80), lambda p: readable(p) and p.get("scale") in ("close", "medium", None))
            why = "hook, rank %d, %s face %.0f" % (p.get("rank", 0), p.get("scale") or "?", fl(p)) if p else ""
            mv = "push"
        elif role == "drop":
            p, alt = take(d, lambda p: fh(p) * (1 + score(p)) + 0.005 * min(fl(p), 80), readable)
            why = "drop image, the biggest readable face left (rank %d, face %.0f%% of the frame high)" % (p.get("rank", 0), fh(p) * 100) if p else ""
            mv = None
        elif role == "slow":
            p, alt = take(d, lambda p: ("calm" in flags(p)) * 1.0 + (p.get("scale") in ("wide", "no-face")) * 0.6 + 0.2 * score(p) - fh(p))
            why = "quiet beat, the calmest wide frame (rank %d), last before the end card" % p.get("rank", 0) if p else ""
            mv = "pull"
        else:
            def key(p):
                k = score(p) - max(0.6 if state["people"] and p.get("people") and p.get("people") == state["people"] else 0,
                                   crowded(p, n_before))
                return k + (0.25 if sl["section"] in ("groove", "drop") and float(p.get("subject") or 0) > 1.2 else 0)
            p, alt = take(d, key)
            why = "%s, rank %d, %s" % (role, p.get("rank", 0), p.get("scale") or "?") if p else ""
            mv = "push" if n_before % 2 else "drift"
        if p is None:
            return None
        state["people"] = p.get("people")
        placed[n_before] = p
        c = clip(p, d, why, mv)
        if role == "drop" and photo and fh(p) < 0.5 and state["punches"] < 2:
            c["move"] = {"type": "punch", "at": round(fr(beat), 4)}      # jumps in on the second kick
            state["punches"] += 1
        if flags(p) & {"face-dark"}:
            c["why"] += "; face is dark in the source (%.0f): read its level after the draft" % fl(p)
        log.append({"role": role, "start": sl["start"], "dur": d, "section": sl["section"], "pick": name(p), "rank": p.get("rank"),
                    "flags": sorted(flags(p)), "scale": p.get("scale"), "alternatives": alt})
        return c

    # the scarce pictures first (the one long calm take, the big face), then in running order; the burst last, from what is left
    order = sorted(range(len(plan)), key=lambda k: ({"slow": 0, "drop": 1, "hook": 2}.get(plan[k]["role"], 3 if plan[k]["role"] != "burst" else 9), k))
    for n_, k in enumerate(order):
        sl = plan[k]
        if sl["role"] == "burst":
            n = max(2, round(beat / 4 * fps)) if agree else max(2, round(0.12 * fps))
            n = min(n, max(2, int(0.35 * fps)))
            cnt = max(3, int(sl["dur"] * fps / n + 0.01))
            subs, picks = [], []
            if photo:
                for s_ in series[:cnt]:
                    q = next((x for x in items if name(x) == os.path.basename(str(s_)) and not overlaps(x)), None)
                    if q:
                        used.add((src_of(q), 0, 0))
                        subs.append({"src": src_of(q), "in": 0})
                        picks.append(name(q))
            while len(subs) < cnt:
                q, _ = take(n / fps, (lambda p: float(p.get("subject") or 0) + 0.3 * score(p)) if not photo else score)
                if q is None:
                    break
                a0, a1 = span(q) if not photo else (0, 0)
                subs.append({"src": src_of(q), "in": 0 if photo else round(max(a0, min(float(q.get("peak", a0)), a1 - n / fps)), 3)})
                picks.append(name(q))
            if len(subs) >= 3:
                run = round(len(subs) * n / fps, 4)
                sl["out"].append({"burst": subs, "frames": n, "why": "DRAFT: burst of quarter-beat shots (%d frames each) after the drop image" % n})
                log.append({"role": "burst", "start": sl["start"], "dur": run, "picks": picks, "frames": n})
                rest = round(sl["dur"] - run, 4)
                if rest > 0.5 / fps:                          # whole frames rarely fill two beats: the shot after it starts early
                    sl["spare"] = rest
            else:
                for q_ in subs:
                    used.discard((q_["src"], 0, 0))
                notes.append("no burst: fewer than 3 pictures were left for it. The slot after the drop image is an ordinary shot")
                sl["role"] = "body"
                c = fill(sl, sl["dur"], k)
                if c:
                    sl["out"].append(c)
            continue
        c = fill(sl, sl["dur"], k)
        if c is None and sl["role"] in ("body", "setup", "hook") and sl["dur"] / 2 >= 0.4:   # no take that long: two shorter shots
            h = fr(sl["dur"] / 2)
            c1 = fill(sl, h, k)
            c2 = fill(dict(sl, role="setup" if sl["role"] == "hook" else sl["role"]), round(sl["dur"] - h, 4), k + 1)
            if c1 and c2:
                sl["out"] += [c1, c2]
                continue
            c = c1
            if c:
                c["out"] = round(c["in"] + sl["dur"], 4) if photo else c["out"]
        if c is not None:
            sl["out"].append(c)
    clips, t_done, ran_out = [], 0.0, None
    for k, sl in enumerate(plan):
        if not sl["out"] or (not photo and round(sum((c["out"] - c["in"]) if "src" in c else len(c["burst"]) * c["frames"] / fps
                                                   for c in sl["out"]), 3) < round(sl["dur"] - sl.get("spare", 0), 3) - 0.5 / fps):
            ran_out = sl["start"]
            break
        if sl["role"] == "drop" and sl["start"] - t_done > 0.5 / fps:
            clips.append({"black": round(sl["start"] - t_done, 4), "why": "hole: DRAFT silence before the drop"})
        if sl.get("spare"):                                   # whole frames left over by the burst: the drop image before it
            sp, done = sl["spare"], False                     # or the shot after it holds that much longer
            for c in ([clips[-1]] if clips and "src" in clips[-1] else []) + \
                    ([plan[k + 1]["out"][0]] if k + 1 < len(plan) and plan[k + 1]["out"] and "src" in plan[k + 1]["out"][0] else []):
                a0, a1 = c.get("_take", (0, 1e9))
                if photo or c["out"] + sp <= a1 + 1e-6:
                    c["out"] = round(c["out"] + sp, 4)
                elif c["in"] - sp >= a0 - 1e-6:
                    c["in"] = round(c["in"] - sp, 3)
                else:
                    continue
                done = True
                break
            if not done:
                notes.append(f"the burst at {sl['start']:.2f} s is {sp:.2f} s short of its two beats and no neighbour can hold longer: "
                             "the cuts after it sit that much early. Re-time them (render.py --plan)")
        clips += sl["out"]
        t_done = sl["end"]
    if ran_out is not None and ran_out < drop + 2 * beat:
        die("the selects cannot fill the setup and the drop image: too few takes long enough. Add footage or cut by hand")
    if ran_out is not None:
        notes.append(f"the pictures ran out at {ran_out:.2f} s: the film ends there (wanted {end:.2f} s). Shoot-long takes are "
                     "short here; lower --len or add footage")
        end = ran_out
    clips.append({"black": card, "signoff": "JOE SAW THIS", "why": "endcard: the stand-in text card (ask Joe for his tag as a clip)"})
    film_end = fr(t_done) + card
    # the setup filter in its full form (the band, held down, opening over the last beat): "filter_until" is the
    # older low-pass, which rarely lets the drop jump 6 dB above 500 Hz
    music = {"src": os.path.abspath(track), "start": round(start, 3), "at": 0, "filter": {"until": drop},
             "mute": [[round(drop - hole, 4), drop]]}
    if dur_tr - start > film_end + 0.2:
        music["fade_out"] = 1.6
    edl_out = os.path.splitext(os.path.abspath(out))[0] + ".mp4"
    edl = {"out": edl_out, "look": look or "room", "fps": fps if fps != int(fps) else int(fps), "music": music, "sfx": [], "clips": clips}
    if sfx_dir:
        edl["sfx_dir"] = os.path.abspath(sfx_dir)
        imp = os.path.join(os.path.abspath(sfx_dir), "impact.wav")
        if os.path.isfile(imp):
            edl["sfx"].append({"src": imp, "at": drop, "gain": 0.7})
    if not look:
        notes.append("\"look\" is set to room as a placeholder: choose it from the footage (club only for a dark venue)")
    # ---- the devices it names and does not place
    pairs = [] if photo else whip_pairs(P)
    rc = None
    if not photo:
        fast = {os.path.basename(str(c.get("src"))): float(c.get("fps") or 0) for c in P.get("clips") or []}
        cand = [p for p in items if fast.get(name(p), 0) >= 49 and length(p) >= 1.2 and steady(p)]
        if cand:
            p = max(cand, key=lambda p: float(p.get("subject") or 0) + 0.3 * score(p))
            a0, a1 = span(p)
            d_src = min(a1 - a0, 2.0)
            rc = {"name": name(p), "rank": p.get("rank"), "subject_motion": p.get("subject"), "source_fps": fast.get(name(p)),
                  "clip": {"src": src_of(p), "in": round(a0, 3), "out": round(a0 + d_src, 3), "ease": True,
                           "ramp": [[0, 2.0], [round(d_src * 0.6, 2), 0.5]],
                           "why": "ramp: DRAFT candidate, fast in and half speed out of the drop"},
                  "note": "place it at the drop in place of one body shot and re-time the cuts after it (render.py --plan); "
                          "rule 3 allows 2 ramps, rule 7 only 50/60 fps footage"}
    dlist = []
    for n_, d_ in enumerate(drops):
        # the first drop is the one the draft is built on: its measured time (drop_details.raw_t), so the brief's
        # "drops"[0]["t"] is "drop_on_timeline" (sections.json's rounded "drops" entry gave a second, different figure)
        t_ = drop if n_ == 0 else fr(float(d_) - start)
        if 0 < t_ < end:
            dlist.append({"t": t_, "track_t": round(drop_tr if n_ == 0 else float(d_), 3),
                          "ramp_candidate": rc if rc else ("photos cannot ramp: the punch on the drop image is the photo film's hit" if photo
                                                           else "none: no steady 50/60 fps moment of 1.2 s or more"),
                          "whip_pair": ({"out_clip": {"src": pairs[0]["out"]["src"], "ends_at": pairs[0]["out"]["t"], "dir": pairs[0]["out"]["dir"]},
                                         "in_clip": {"src": pairs[0]["in"]["src"], "starts_at": pairs[0]["in"]["t"], "dir": pairs[0]["in"]["dir"],
                                                     "trans": "whip"},
                                         "angle_apart": pairs[0]["angle_apart"], "speed": pairs[0]["speed"],
                                         "note": "cut out of the first take as its whip starts and into the second as its whip ends; "
                                                 "look at both on probe.sh --dense first. Rule 3: one whip a film, at the drop"}
                                        if pairs else "none: no two real whips in the footage travel the same way. Do not fake one")})
    brief = {"draft": edl_out, "fps": fps, "bpm": round(60 / beat, 2), "beat_s": round(beat, 4), "whole_beats": agree,
             "music_start": round(start, 3), "setup_s": round(setup, 3), "setup_bars": round(setup / bar),
             "drop_on_timeline": drop, "hole": [round(drop - hole, 4), drop], "body_end": fr(t_done), "film_end": round(film_end, 3),
             "sections_on_timeline": [{"label": s["label"], "start": round(max(s["start"], 0), 3), "end": round(min(s["end"], film_end), 3)}
                                      for s in secs if s["start"] < film_end],
             "drops": dlist, "shots": sum(1 for c in clips if "src" in c), "notes": notes,
             "check": ["every DRAFT pick on the sheet (gate.py): keep or swap it and write the real why",
                       "the hook and the drop image against the concept: rank does not know the joke or who matters",
                       "face boxes: faces.py <edl> for clips the draft left without one",
                       "the drop by ear: review.py --beats b.json (nobody here has heard the track)"],
             "honest_limit": "nobody has looked at a builder-made film; this is a starting point, not an edit"}
    for c in clips:
        c.pop("_take", None)
    try:
        json.dump(edl, open(out, "w", encoding="utf-8"), indent=1)
        d_ = os.path.dirname(os.path.abspath(out))
        json.dump(brief, open(os.path.join(d_, "brief.json"), "w", encoding="utf-8"), indent=1)
        json.dump({"slots": log, "notes": notes}, open(os.path.join(d_, "log.json"), "w", encoding="utf-8"), indent=1)
    except OSError as e:
        die(f"cannot write beside {out}: {e}")
    print(f"draft: {out}  {brief['shots']} shots, {film_end:.2f} s at {fps:g} fps ({'whole beats' if agree else 'SECONDS, not beats'}, "
          f"{brief['bpm']:g} bpm)")
    print(f"  setup {setup:.2f} s = {brief['setup_bars']} bars; music.start {start:.3f}; drop on frame {round(drop * fps)} ({drop:.2f} s); "
          f"hole {drop - hole:.2f}-{drop:.2f}; body ends {fr(t_done):.2f} s")
    for d_ in dlist:
        r_, w_ = d_["ramp_candidate"], d_["whip_pair"]
        print(f"  drop {d_['t']:.2f} s: ramp candidate: " + (f"{r_['name']} (rank {r_['rank']}, subject motion {r_['subject_motion']}, {r_['source_fps']:g} fps)"
                                                              if isinstance(r_, dict) else r_))
        print(f"  drop {d_['t']:.2f} s: whip pair: " + (f"{os.path.basename(w_['out_clip']['src'])} at {w_['out_clip']['ends_at']} s -> "
                                                        f"{os.path.basename(w_['in_clip']['src'])} at {w_['in_clip']['starts_at']} s "
                                                        f"({w_['angle_apart']} degrees apart, {w_['speed']}%/s)" if isinstance(w_, dict) else w_))
    for n_ in notes:
        print("  note: " + n_)
    print("  brief.json and log.json are beside it. A STARTING POINT: every why says DRAFT until you have looked and chosen.")
    return 0


if __name__ == "__main__":
    try:                                                 # "<script> -h | head": the reader left; no traceback
        code = main(sys.argv[1:])
        sys.stdout.flush()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        code = 0
    sys.exit(code)
