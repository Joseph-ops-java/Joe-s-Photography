"""test_music.py — music (sections.py, beats.py, snap.py, guide.py), on the synthetic tracks of tests/synth.py.

Every track there has a known tempo, beat, bar one and drop, so each check states a measured error. Two answers
are known to be wrong and are asserted AS wrong, with their number, so a change that fixes or worsens them shows:
  buildkick  the kick plays through the build: "drops" holds where the kick came in, and the true drop is only a
             "riser-end" candidate in drop_details
  dnb        174 bpm two-step reads as 116 (2:3); beats.py says "ambiguous" and --bpm-hint 174 puts it right
Run alone: `python3 scripts/selftest.py --only music`.
"""
from concurrent.futures import ThreadPoolExecutor

from common import *
from fixtures import *
import synth

SEC, BEA, SNAP, GUIDE = (os.path.join(HERE, f) for f in ("sections.py", "beats.py", "snap.py", "guide.py"))
KNOWN_BAD_DROPS = ("buildkick",)
KNOWN_BAD_TEMPO = ("dnb",)


def _json(cmd, env):
    r = run([sys.executable, *cmd], text=True, env=env)
    try:
        return json.loads(r.stdout), r
    except ValueError:
        return None, r


def _phase_ms(beats, truth):
    bt = 60.0 / truth["bpm"]
    end = (truth.get("tempo_step") or {"at": 1e9})["at"]
    b = np.array([v for v in beats if v < end])
    return float(np.median(((b - truth["first_beat"] + bt / 2) % bt) - bt / 2)) * 1000


def _drop_errs(found, truth):
    """(errors in ms of the true drops found within 1 s, how many were missed, the false ones)."""
    errs, miss = [], 0
    for d in truth["drops"]:
        c = [f for f in found if abs(f - d) < 1.0]
        if c:
            errs.append((min(c, key=lambda f: abs(f - d)) - d) * 1000)
        else:
            miss += 1
    return errs, miss, [f for f in found if all(abs(f - d) >= 1.0 for d in truth["drops"])]


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    mdir = os.path.join(work, "music")
    os.makedirs(mdir, exist_ok=True)

    # ---- the regression set: written once, analysed by both scripts
    a, _ = synth.build("trap")
    b, _ = synth.build("trap")
    check(np.array_equal(a, b), "synth: a track is the same samples on every build")
    T, S, B, bad = {}, {}, {}, []

    def one(name):
        path, truth = synth.write(name, mdir)
        s, rs = _json([SEC, path], env)
        bj, rb = _json([BEA, path], env)
        return name, truth, s, bj, (rs.stderr + rb.stderr)[-300:]
    with ThreadPoolExecutor(4) as ex:
        for name, truth, s, bj, err in ex.map(one, list(synth.TRACKS)):
            T[name], S[name], B[name] = truth, s, bj
            if s is None or bj is None:
                bad.append(f"{name}: {err}")
    check(not bad and len(T) >= 10, "music: sections.py and beats.py read all the synthetic tracks", "; ".join(bad) or f"{len(T)} tracks")
    if bad:
        return
    wav = {n: os.path.join(mdir, n + ".wav") for n in T}

    # ---- 3.1 / 3.2 drops
    errs, miss, false, rows = [], 0, 0, []
    for n in T:
        if n in KNOWN_BAD_DROPS:
            continue
        e, m, f = _drop_errs(S[n]["drops"], T[n])
        errs += e; miss += m; false += len(f)
        if m or f or any(abs(v) > 40 for v in e):
            rows.append(f"{n}: errors {[round(v) for v in e]} ms, {m} missed, false {f}")
    total = sum(len(T[n]["drops"]) for n in T if n not in KNOWN_BAD_DROPS)
    check(not rows and len(errs) == total, "sections: every drop of the synthetic set is found within 40 ms, none false",
          "; ".join(rows) or f"{len(errs)} of {total} drops, worst {max(abs(v) for v in errs):.0f} ms, median {np.median(np.abs(errs)):.0f} ms")
    s = S["buildkick"]
    e, m, f = _drop_errs(s["drops"], T["buildkick"])
    cand = [d["raw_t"] for d in s["drop_details"] if d["kind"] == "riser-end"]
    ce, cm, _ = _drop_errs(cand, T["buildkick"])
    check(m == 2 and len(f) == 2 and cm == 0 and max(abs(v) for v in ce) <= 50 and any("possible drop" in w for w in s["warnings"])
          and all(d["rejected"] for d in s["drop_details"] if d["kind"] == "riser-end"),
          "sections: KNOWN FAILURE a kick-through build: \"drops\" holds where the kick came in; the true drops are listed as riser-end candidates with a warning",
          f"drops {s['drops']} against true {T['buildkick']['drops']}; candidates off by {[round(v) for v in ce]} ms")
    s = S["trap"]
    rd = s.get("tempo_readings") or []
    under = sorted({u for d in s["drop_details"] if not d["rejected"] for u in d["found_under"]})
    check(len(rd) == 2 and min(r["beat_confidence"] for r in rd) < 2.0 <= s["beat_confidence"] and len(s["drops"]) == 2
          and abs(s["bpm"] / 140.0 - 1) < 0.01 and s["structure_bpm"] != s["bpm"],
          "sections: drops are searched under its own tempo reading and beats.py's; the trap drops its own reading lost are found, and bpm is beats.py's",
          f"readings {[(r['bpm'], r['beat_confidence']) for r in rd]}, found under {under}, bpm {s['bpm']}, structure_bpm {s['structure_bpm']}")
    d = (S["filter_open"]["drop_details"] or [{}])[0]
    check(d.get("kind") == "filter-open" and not d.get("rejected"), "sections: a filter opening with no jump in loudness is a drop",
          f"kind {d.get('kind')}, loudness jump {d.get('rms_jump_db')} dB, highs {d.get('high_jump_db')} dB")
    s = S["lead3"]
    check(any("of audio before it" in w for w in s["warnings"]) and not any("of audio before it" in w for w in S["techno"]["warnings"]),
          "sections: a drop with under 3.5 s before it carries a warning", f"lead {s['drop_details'][0].get('lead_s')} s")
    un = [(n, d["raw_t"]) for n in T for d in S[n]["drop_details"] if not d["rejected"] and d.get("stable") is not True]
    keys = all(k in d for n in T for d in S[n]["drop_details"] for k in ("stable", "alternatives", "found_under", "grid_t", "grid_offset_ms", "raw_t"))
    check(not un and keys, "sections: every drop of the set is the same with 0.37 and 0.81 s cut off the start (\"stable\": true)", str(un))
    bass = [d for n in T for d in S[n]["drop_details"] if d["kind"] == "bass-in" and not d["rejected"]]
    check(bass and all(d["t"] == d["raw_t"] for d in bass) and all(abs(d["grid_offset_ms"] - (d["raw_t"] - d["grid_t"]) * 1000) < 1 for d in bass),
          "sections: a bass-in drop's time is its measured onset, with the nearest beat beside it (grid_t, grid_offset_ms)",
          f"{len(bass)} drops")

    # the same audio in two formats, and trimmed
    src = wav["house_offbeat_sub"]
    f48, f44 = os.path.join(mdir, "fmt48s.wav"), os.path.join(mdir, "fmt44m.m4a")
    run(["ffmpeg", "-v", "error", "-y", "-i", src, "-ac", "2", "-ar", "48000", f48])
    run(["ffmpeg", "-v", "error", "-y", "-i", src, "-ac", "1", "-ar", "44100", "-c:a", "aac", "-b:a", "128k", f44])
    a48, _ = _json([SEC, f48], env)
    a44, _ = _json([SEC, f44], env)
    ok = bool(a48 and a44 and len(a48["drops"]) == len(a44["drops"]) == 2)
    dif = max(abs(x - y) for x, y in zip(a48["drops"], a44["drops"])) * 1000 if ok else -1
    check(ok and dif <= 15, "sections: 48 kHz stereo wav and 44.1 kHz mono aac of one track give drop times within 15 ms", f"{dif:.0f} ms apart")
    rows = []
    for n, cut in (("trap", 0.5), ("trap", 7.0), ("house_kick_click", 0.5), ("house_kick_click", 9.5), ("garage", 6.25)):
        p = os.path.join(mdir, f"trim_{n}_{cut}.wav")
        run(["ffmpeg", "-v", "error", "-y", "-ss", str(cut), "-i", wav[n], p])
        t, _ = _json([SEC, p], env)
        first = T[n]["drops"][0]
        got = [v + cut for v in (t or {}).get("drops", [])]
        near = [v for v in got if abs(v - first) <= 0.04]
        rows.append((n, cut, round((near[0] - first) * 1000) if near else None))
    check(all(r[2] is not None for r in rows), "sections: the first drop stays within 40 ms when 0.5 to 9.5 s is cut off the start of the file",
          ", ".join(f"{n} -{c} s: {'lost' if e is None else str(e) + ' ms'}" for n, c, e in rows))

    # --drop
    pin = T["buildkick"]["drops"][0]
    pj = os.path.join(mdir, "pin.json")
    r = run([sys.executable, SEC, wav["buildkick"], "--json", pj, "--drop", f"{pin:.3f}"], text=True, env=env)
    p = json.load(open(pj)) if os.path.exists(pj) else {}
    dd = [d for d in p.get("drop_details", []) if d["kind"] == "pinned"]
    r2 = run([sys.executable, SEC, wav["buildkick"], "--drop", "999"], text=True, env=env)
    check(round(pin, 3) in p.get("drops", []) and len(dd) == 1 and any(x["label"] == "drop" and abs(x["start"] - pin) < 0.002 for x in p["sections"])
          and "set by hand" in r.stdout and r2.returncode == 2 and "outside the track" in r2.stderr,
          "sections: --drop T sets a drop by hand (a drop section starts there); a time outside the track is refused",
          f"drops {p.get('drops')}; {r2.stderr.strip()[:80]}")

    # ---- 3.3 tempo, phase, ambiguity
    rows, ph = [], []
    for n in T:
        bj = B[n]
        ratio = bj["bpm"] / T[n]["bpm"] if bj["bpm"] else 0
        right = abs(ratio - 1) < 0.005 or ("tempo_step" in T[n] and abs(bj["bpm"] / T[n]["tempo_step"]["bpm"] - 1) < 0.005)
        if right != (n not in KNOWN_BAD_TEMPO):
            rows.append(f"{n}: {bj['bpm']} for {T[n]['bpm']}")
        if right:
            ph.append((n, _phase_ms(bj["beats"], T[n])))
    late = [(n, round(v)) for n, v in ph if abs(v) > 15]
    check(not rows and not late and len(ph) == len(T) - len(KNOWN_BAD_TEMPO),
          "beats: the tempo is right and the grid sits within 15 ms of the true beat on every track but the drum and bass one",
          "; ".join(rows) + str(late) if rows or late else f"{len(ph)} tracks, worst {max(abs(v) for _, v in ph):.0f} ms (house with an off-beat bass: {dict(ph)['house_offbeat_sub']:+.0f} ms)")
    bj = B["dnb"]
    check(abs(bj["bpm"] / 174.0 - 2 / 3) < 0.01 and bj["ambiguous"] is True and any(abs(c["bpm"] / 174.0 - 1) < 0.01 for c in bj["candidates"])
          and 0 <= bj["margin"] < 0.15 and B["techno"]["ambiguous"] is False,
          "beats: KNOWN FAILURE 174 bpm two-step reads at two thirds; it is flagged \"ambiguous\" with 174 among the candidates",
          f"bpm {bj['bpm']}, margin {bj['margin']}, candidates {[c['bpm'] for c in bj['candidates']]}")
    h, _ = _json([BEA, wav["dnb"], "--bpm-hint", "174"], env)
    hp = _phase_ms(h["beats"], T["dnb"]) if h and h.get("bpm") else 999
    check(bool(h) and abs(h["bpm"] / 174.0 - 1) < 0.005 and abs(hp) <= 15, "beats: --bpm-hint 174 puts that track on its tempo and its beat",
          f"bpm {h and h.get('bpm')}, grid {hp:+.0f} ms")
    h, _ = _json([BEA, wav["techno"], "--shift-half"], env)
    hp = _phase_ms(h["beats"], T["techno"]) if h else 0
    half = 30000.0 / T["techno"]["bpm"]
    check(bool(h) and abs(abs(hp) - half) <= 15 and h.get("shifted_half") is True, "beats: --shift-half moves the grid half a beat",
          f"grid {hp:+.0f} ms, half a beat is {half:.0f} ms")

    # tempo change
    bj, tr = B["tempo_step"], T["tempo_step"]
    sg = bj.get("segments") or []
    bar = 240.0 / tr["bpm"]
    late2 = [v for v in bj["beats"] if v > tr["tempo_step"]["at"] + 2 * bar]
    bt2 = 60.0 / tr["tempo_step"]["bpm"]
    ph2 = float(np.median([((v - tr["tempo_step"]["at"] + bt2 / 2) % bt2) - bt2 / 2 for v in late2])) * 1000 if late2 else 999
    others = [(n, B[n].get("max_drift_ms")) for n in T if n != "tempo_step" and n not in KNOWN_BAD_TEMPO
              and (B[n].get("segments") or (B[n].get("max_drift_ms") or 0) > 25)]
    check(len(sg) == 2 and abs(sg[1]["start"] - tr["tempo_step"]["at"]) <= bar and abs(60 / sg[1]["beat_s"] / tr["tempo_step"]["bpm"] - 1) < 0.002
          and abs(60 / sg[0]["beat_s"] / tr["bpm"] - 1) < 0.002 and abs(ph2) <= 15 and not others,
          "beats: a 0.8% tempo step is found within a bar and each side gets its own grid (\"segments\"); steady tracks get one grid and max_drift_ms",
          f"segments {[(g['start'], round(60 / g['beat_s'], 2)) for g in sg]}, true step at {tr['tempo_step']['at']:.2f} s to {tr['tempo_step']['bpm']}; "
          f"grid after the step {ph2:+.0f} ms; steady tracks drift at most {max(B[n]['max_drift_ms'] for n in T if n not in KNOWN_BAD_TEMPO):.0f} ms "
          f"(the wrong-tempo track: {B['dnb']['max_drift_ms']:.0f}); over 25: {others}")

    # bar one
    def down_share(bj_, truth):
        tdb = np.array(truth["downbeats"])
        db_ = [v for v in bj_["downbeats"] if truth["drops"][0] <= v < truth["sections"][-1]["start"]]
        return float(np.mean([np.min(np.abs(tdb - v)) < 0.06 for v in db_])) if db_ else 0.0
    n = "house_kick_click"
    sj = os.path.join(mdir, n + ".s.json")
    json.dump(S[n], open(sj, "w"))
    an, _ = _json([BEA, wav[n], "--sections", sj], env)
    g0, g1 = down_share(B[n], T[n]), down_share(an, T[n]) if an else 0
    guess = sum(down_share(B[k], T[k]) >= 0.9 for k in T if k not in KNOWN_BAD_TEMPO)
    check(B[n]["downbeat_from"] == "kick_accent" and bool(an) and an["downbeat_from"] == "drop" and g1 >= 0.9 and g0 < 0.5,
          "beats: --sections anchors bar one to the drop, where the kick-accent guess was on the wrong beat",
          f"downbeats on a true bar one: {g0 * 100:.0f}% guessed, {g1 * 100:.0f}% anchored; the guess alone is right on {guess} of {len(T) - len(KNOWN_BAD_TEMPO)} tracks")

    # ---- 3.6 onsets by band
    bj, tr = B["house_offbeat_sub"], T["house_offbeat_sub"]
    a0, a1 = tr["drops"][0], tr["sections"][3]["start"]
    bt = 60.0 / tr["bpm"]
    on = [h for h in bj["onsets"] if a0 <= h["t"] < a1]
    # beats one and three of the bar carry the kick alone (two and four add a clap, which may outweigh it)
    kick = [h for h in on if abs(((h["t"] - tr["first_beat"] + bt) % (2 * bt)) - bt) < 0.03]
    build = [h for h in bj["onsets"] if tr["sections"][1]["start"] + 0.1 <= h["t"] < tr["sections"][1]["end"] - 0.1]
    shape = all(set(h) == {"t", "band", "strength"} and h["band"] in ("low", "mid", "high") and 0 <= h["strength"] <= 1 for h in bj["onsets"] + bj["hits"])
    lows = sum(h["band"] == "low" for h in kick)
    blow = sum(h["band"] == "low" for h in build)
    check(shape and len(bj["hits"]) <= 12 and len(kick) >= 14 and lows >= 0.9 * len(kick) and len(build) >= 16 and blow == 0,
          "beats: every onset carries its band and strength; a house kick reads as low, the hats and snares of a build never do",
          f"{len(kick)} kicks alone, {lows} low; {len(build)} onsets in the build, {blow} low")

    _snap(ctx, mdir, wav, B, S, T)
    _change(ctx, mdir, wav)
    _guide(ctx, mdir)


def _change(ctx, mdir, wav):
    """A real change of tempo (100 then 112 bpm), a drop pinned in a quiet stretch, and riser-ends in a plain groove."""
    work, env, check = ctx.work, ctx.env, ctx.check
    path, tr = synth.write("tempo_change", mdir)
    sj, bj_p = os.path.join(mdir, "change.s.json"), os.path.join(mdir, "change.b.json")
    rs = run([sys.executable, SEC, path, "--json", sj], text=True, env=env)
    rb = run([sys.executable, BEA, path, "--sections", sj, "--json", bj_p], text=True, env=env)
    name = "beats: a 12% change of tempo gets a grid for each tempo (within 40 ms of every true beat of both drops) and the hand-over is listed as \"unreliable\""
    if not (os.path.exists(sj) and os.path.exists(bj_p)):
        check(False, name, (rs.stderr + rb.stderr)[-300:])
        return
    s, bj = json.load(open(sj)), json.load(open(bj_p))
    bt = np.array(bj["beats"])
    rows, worst = [], 0.0
    drops_ = [x for x in tr["sections"] if x["label"] == "drop"]
    for x, f in zip(drops_, (1.0, 1.12)):
        per = 60.0 / (tr["bpm"] * f)
        true = x["start"] + per * np.arange(int(round((x["end"] - x["start"]) / per)))
        e = np.array([np.min(np.abs(bt - v)) for v in true]) * 1000
        rows.append(f"{tr['bpm'] * f:g} bpm drop: worst {e.max():.0f} ms, {int((e > 40).sum())} of {len(e)} over 40")
        worst = max(worst, float(e.max()))
    sg, un = bj.get("segments") or [], bj.get("unreliable") or []
    tempi = sorted(round(60 / g["beat_s"], 1) for g in sg)
    check(worst <= 40 and len(sg) == 2 and abs(tempi[0] - 100) < 0.5 and abs(tempi[1] - 112) < 0.5 and len(un) == 1
          and drops_[0]["end"] - 8 <= un[0][0] < un[0][1] <= drops_[1]["start"] + 10 and "no grid between" in rb.stdout,
          name, "; ".join(rows) + f"; segments {tempi} bpm; unreliable {un} (the first drop ends at {drops_[0]['end']:.1f} s, the second starts at {drops_[1]['start']:.1f})")
    # the same file: one headline tempo in both scripts (they used to read 100 and 112)
    b2, _ = _json([BEA, path], env)
    check(s["bpm"] == round(bj["bpm"], 1) and b2 and s["bpm"] == round(b2["bpm"], 1) and any("the tempo changes" in w for w in s["warnings"]),
          "sections: \"bpm\" is the number beats.py prints for the same file, also where two tempi fit nearly as well; a tempo change is a warning",
          f"sections.py {s['bpm']}, beats.py {bj['bpm']} (margin {bj.get('margin')}, ambiguous {bj.get('ambiguous')})")
    # a steady groove with a hat figure is not a row of "possible drop" warnings; the real kick-through build keeps its two
    ris = [d for d in s["drop_details"] if d["kind"] == "riser-end"]
    bk, _ = _json([SEC, wav["buildkick"]], env)
    bris = [d["t"] for d in (bk or {}).get("drop_details", []) if d["kind"] == "riser-end"]
    check(not ris and not any("possible drop" in w for w in s["warnings"]) and 1 <= len(bris) <= 2,
          "sections: a plain groove gives no \"possible drop\" (riser-end) warnings; at most the two strongest are kept per track",
          f"tempo_change: {len(ris)} candidates (it gave 6); buildkick: {bris}")
    # a cut inside the hand-over is measured, never moved
    cnt = ctx.fx.counter()
    mid = 0.5 * (un[0][0] + un[0][1]) if un else 50.0
    e = {"out": os.path.join(work, "snap_nogrid.mp4"), "look": "none", "fps": FPS, "size": [W, H],
         "music": {"src": path, "start": round(mid - 1.0, 3), "at": 0},
         "clips": [{"src": cnt, "in": 0.0, "out": 1.0}, {"src": cnt, "in": 0.2, "out": 1.2, "snap": True}]}
    ep = os.path.join(mdir, "snap_nogrid.json")
    json.dump(e, open(ep, "w"))
    r = run([sys.executable, SNAP, ep, bj_p, "--tol", "0.5"], text=True, env=env)
    check("no beat grid here" in r.stdout and "never moved" in r.stdout,
          "snap: a marked cut inside an \"unreliable\" span is reported and left where it is", (r.stdout + r.stderr)[-200:].replace("\n", " | "))
    # --drop in a stretch that stays quiet: the sections are still cut there, with a warning
    pin = round(synth.build("techno")[1]["sections"][0]["start"] + 3.0, 3)
    pj, _ = _json([SEC, wav["techno"], "--drop", f"{pin}"], env)
    secs = [(x["label"], x["start"]) for x in (pj or {}).get("sections", [])]
    check(bool(pj) and pin in pj["drops"] and ("drop", pin) in secs and any("set by hand" in w and "quiet" in w for w in pj["warnings"]),
          "sections: --drop T in a stretch that stays quiet still cuts the sections at T (a drop section starts there) and says so",
          f"pin {pin}: sections {secs[:4]}")


def _snap(ctx, mdir, wav, B, S, T):
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt = ctx.fx.counter()
    bj = B["tempo_step"]
    bpath = os.path.join(mdir, "step.b.json")
    json.dump(bj, open(bpath, "w"))
    sg = bj.get("segments") or []
    if len(sg) != 2:
        check(False, "snap: a cut is measured against the grid of the tempo stretch it sits in", "no segments to test with")
        return

    def edl_at(beat_t, name, **clip1):
        e = {"out": os.path.join(work, name + ".mp4"), "look": "none", "fps": FPS, "size": [W, H],
             "music": {"src": wav["tempo_step"], "start": round(beat_t - 1.0, 4), "at": 0},
             "clips": [{"src": cnt, "in": 0.0, "out": 1.0}, dict({"src": cnt, "in": 0.2, "out": 1.2}, **clip1)]}
        p = os.path.join(mdir, name + ".json")
        json.dump(e, open(p, "w"))
        return p

    def offset(out):
        m = re.search(r"^\s*1\.000\s+clips\[ 1\]\s+\S+\s+([+-]\d+)ms", out, re.M)
        return int(m.group(1)) if m else None
    offs = []
    for k, g in enumerate(sg):
        inside = [v for v in bj["beats"] if g["start"] + 4 <= v <= g["end"] - 4]
        r = run([sys.executable, SNAP, edl_at(inside[len(inside) // 2], f"snap_seg{k}"), bpath, "--grid", "beat"], text=True, env=env)
        offs.append(offset(r.stdout))
        last = r.stdout
    # the same cut against ONE grid stretched over the whole track lands wrong in one of the two stretches
    flat = dict(bj)
    flat.pop("segments")
    fpath = os.path.join(mdir, "step.flat.json")
    json.dump(flat, open(fpath, "w"))
    r = run([sys.executable, SNAP, os.path.join(mdir, "snap_seg0.json"), fpath, "--grid", "beat"], text=True, env=env)
    check(all(o is not None and abs(o) <= 15 for o in offs) and "each cut is measured against the grid of its own stretch" in last
          and abs(offset(r.stdout) or 0) > 40,
          "snap: a cut is measured against the grid of the tempo stretch it sits in",
          f"a cut on a beat of each stretch reads {offs} ms; against one grid for the whole track the first reads {offset(r.stdout)} ms")

    # "down" without an anchored bar one warns; anchored does not
    n = "house_kick_click"
    guess, anch = os.path.join(mdir, "g.b.json"), os.path.join(mdir, "a.b.json")
    json.dump(B[n], open(guess, "w"))
    run([sys.executable, BEA, wav[n], "--sections", os.path.join(mdir, n + ".s.json"), "--json", anch], env=env)
    e = {"out": os.path.join(work, "snap_down.mp4"), "look": "none", "fps": FPS, "size": [W, H],
         "music": {"src": wav[n], "start": 20.0, "at": 0},
         "clips": [{"src": cnt, "in": 0.0, "out": 1.0}, {"src": cnt, "in": 0.2, "out": 1.2, "snap": "down"}]}
    ep = os.path.join(mdir, "snap_down.json")
    json.dump(e, open(ep, "w"))
    a = run([sys.executable, SNAP, ep, guess], text=True, env=env)
    b = run([sys.executable, SNAP, ep, anch], text=True, env=env)
    check("bar one in this beats file is a guess" in a.stdout and "is a guess" not in b.stdout and b.returncode == 0,
          "snap: \"snap\": \"down\" warns when bar one is a guess, and not when beats.py anchored it to a drop", (a.stdout + b.stderr)[:160])

    # --grid hits
    del e["clips"][1]["snap"]
    json.dump(e, open(ep, "w"))
    r = run([sys.executable, SNAP, ep, anch, "--grid", "hits"], text=True, env=env)
    m = re.search(r"hits: (\d+) cuts, median (\d+) ms from the nearest onset.*random times on this track: median (\d+) ms", r.stdout)
    old = dict(B[n], hits=[1.0, 2.0])
    old.pop("onsets")
    op = os.path.join(mdir, "old.b.json")
    json.dump(old, open(op, "w"))
    r2 = run([sys.executable, SNAP, ep, op, "--grid", "hits"], text=True, env=env)
    check(bool(m) and "onset, strength" in r.stdout and "nothing written" not in r.stdout and r2.returncode != 0 and "onsets" in r2.stderr,
          "snap: --grid hits reports each cut's distance to the nearest onset, with its band, beside what random cuts score; it moves nothing",
          (m.group(0) if m else r.stdout[-200:] + r.stderr[-200:]))


def _guide(ctx, mdir):
    work, env, check = ctx.work, ctx.env, ctx.check
    out = os.path.join(mdir, "guide")
    rows, ok = [], True
    for bpm, drop, extra in ((100.0, 12.0, ()), (140.0, 13.7, ("--half-time",))):
        d = out + str(int(bpm))
        r = run([sys.executable, GUIDE, "--bpm", str(bpm), "--drop", str(drop), "--len", "36", "--out", d, *extra], text=True, env=env)
        files = all(os.path.exists(os.path.join(d, f)) for f in ("guide.wav", "sections.json", "beats.json", "sync.txt"))
        if r.returncode or not files:
            check(False, "guide: guide.py writes guide.wav, sections.json, beats.json and sync.txt", (r.stderr or r.stdout)[-300:])
            return
        cs, cb = json.load(open(os.path.join(d, "sections.json"))), json.load(open(os.path.join(d, "beats.json")))
        ds, _ = _json([SEC, os.path.join(d, "guide.wav")], env)
        dbj, _ = _json([BEA, os.path.join(d, "guide.wav")], env)
        err = min((abs(v - drop) for v in ds["drops"]), default=9) * 1000
        fits = any(abs(dbj["bpm"] / (bpm * f) - 1) < 0.005 for f in (1.0, 0.5, 2.0)) if dbj.get("bpm") else False
        sync = open(os.path.join(d, "sync.txt")).read()
        hole = cs.get("hole") or [0, 0]
        x = read_audio(os.path.join(d, "guide.wav"))
        quiet = float(np.abs(x[int(hole[0] * 48000) + 48:int(hole[1] * 48000) - 48]).max())
        good = (cs["drops"] == [drop] and cs.get("computed") is True and set(ds) <= set(cs) and cb["downbeat_from"] == "drop"
                and drop in cb["downbeats"] and abs(cb["beat_s"] - 60 / bpm) < 1e-3 and err <= 40 and len(ds["drops"]) == 1 and fits
                and quiet < 1e-3 and 0.1 <= hole[1] - hole[0] <= 0.3
                and f"{drop:.3f}" in sync and f"{bpm:g}" in sync and "Not known here" in sync and "how finely the app" in sync
                and [x_["label"] for x_ in cs["sections"]][:3] != [] and any(x_["label"] == "drop" and x_["start"] == drop for x_ in cs["sections"]))
        ok = ok and good
        rows.append(f"{bpm:g} bpm drop {drop}: detected {ds['drops']} ({err:.0f} ms), beats.py {dbj.get('bpm')}, hole {hole} peak {quiet:.4f}")
    r = run([sys.executable, GUIDE, "--bpm", "100", "--drop", "2", "--out", out + "bad"], text=True, env=env)
    check(ok and r.returncode == 2 and "under two bars" in r.stderr and not os.path.exists(out + "bad"),
          "guide: guide.py writes a guide whose computed drop and tempo sections.py and beats.py read back (the drop within 40 ms; the tempo within 0.5%, or at its half or double), a silent hole before the drop, and a sync.txt that says what is not known; a drop too early is refused",
          "; ".join(rows))
    # the guide goes into an edit list as "guide": true and is left out of the film
    cnt = ctx.fx.counter()
    edl = {"out": os.path.join(work, "music_guide.mp4"), "look": "none", "fps": FPS, "size": [W, H],
           "music": {"src": os.path.join(out + "100", "guide.wav"), "guide": True},
           "clips": [{"src": cnt, "in": 0, "out": 2}]}
    path, err = render(edl, "music_guide", work, env)
    if not path:
        check(False, "guide: an edit list with guide.wav as \"guide\": true renders", err)
        return
    peak = float(np.abs(read_audio(edl["out"])).max())
    check(peak < 0.01, "guide: guide.wav in an edit list as \"guide\": true is left out of the film's sound", f"peak {peak:.4f}")
