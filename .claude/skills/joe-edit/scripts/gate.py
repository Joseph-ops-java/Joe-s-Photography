#!/usr/bin/env python3
"""gate.py <edl.json> --sections s.json [--beats b.json] [--selects selects.json] [--out DIR] [--film FILM] [--final]
        [--weak "clips[N]: ..."]... [--label NAME]
The gate every cut passes before Joe sees it: one command runs the checks in order, writes DIR/gate.json and the
per-cut sheet, and prints a 15-line scorecard that says what BLOCKS and whether to revise or stop.

It runs:  1 render.py --check   2 rules_check.py   3 render.py --draft   4 cuts.py --plan   5 qc.py
          6 sound_qc.py         7 render.py --levels   8 sheet.py (DIR/cut-NN.jpg, one row per segment)
  --film FILM   gate this rendered film of the edit list instead of rendering a draft (step 3 is skipped)
  --final       gate the full render: the film is the edit list's "out" (or --film), and qc.py runs without --draft
  --out DIR     where gate.json, the logs and the sheet go (default: <edl name>.gate beside the edit list). Keep it
                in the scratchpad. The same DIR on the next run carries the count of ROUNDS on
  --weak TEXT   one weakness you wrote after reading the sheet, with its clip index; give three. Kept in gate.json
  --label NAME  a name for this version in gate.json ("main", "alt: other hook")

BLOCKING (the cut is not shown while one stands):
  a FAIL from rules_check.py, qc.py or sound_qc.py, or an error from render.py --check
  a repeat (rules_check 0.repeat)          a planned cut the picture does not show (cuts.py --plan)
  a face the edit list names under 50      milky blacks, clipped highlights, black at a frame edge (levels / edges)
  a "why" still starting DRAFT: (draft.py's placeholder: nobody chose that shot)
  two halves of one continuous take joined with nothing changed (a cut nobody can see)
  a face the detector finds under 40 that is at least half as TALL as the named face in the same frame (box
    height, not area: half the height is a quarter of the area), or larger than it in area
Faces, milky and clipped are read from the numbers of the levels table, whatever the look ("none" included; only
milky and clipped are left alone on "bw", "cctv" and "camcorder" clips, which lift or crush on purpose).
Warnings do not block; they are counted, and listed in gate.json. One of them: a clip that named fewer faces than
in the last run ("face" or "faces" taken off). Only named faces are lifted and held to the floor, so un-naming a
dim face passes the gate and leaves the person darker: the warning says which clip.

THE STOP RULE. After each round: read EVERY page of the sheet, write three weaknesses with their clip indexes
(--weak), revise the edit list, gate again. STOP and show Joe once when nothing blocks and the round changed no
clip, or after 3 rounds (then say what still blocks). A ROUND is a run in which a film was judged: a run stopped
by --check, by a failed render or by a DRAFT: why is not counted, and the draft and the --final gate count their
rounds apart. Running the gate again on an unchanged, clean edit list answers STOP at once without rendering. The
--final gate answers STOP in one run when nothing blocks and three weaknesses are given (--weak x3): the master of
a gated edit list has nothing left to revise. Then build ONE alternative that differs in one named choice (the hook,
the drop image or the track start), gate it into its own --out with --label, and keep the runner-up.

Exit 0 = nothing blocks, 1 = something blocks, 2 = the gate could not run. The gate measures faults; it cannot say
which hook or shot is better, and nothing here was watched in motion or heard."""
import hashlib, json, os, re, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
MAX_ROUNDS = 3
SAME_KEYS = ("speed", "reverse", "ramp", "look", "fx", "fit", "focus", "focus_y", "move", "punch", "flip", "scale", "inset")
try:
    FLOOR = float(json.load(open(os.path.join(os.path.dirname(HERE), "style.json"), encoding="utf-8"))["grade"].get("face_floor", 50))
except (OSError, ValueError, KeyError, TypeError):
    FLOOR = 50.0


def die(msg):
    print("gate.py: " + msg, file=sys.stderr)
    sys.exit(2)


def say(msg):
    print(msg, file=sys.stderr, flush=True)


def run(script, *args):
    t = time.time()
    r = subprocess.run([sys.executable, os.path.join(HERE, script), *args], capture_output=True, text=True)
    return r, round(time.time() - t, 1)


def clip_hashes(edl):
    return [hashlib.sha1(json.dumps({k: v for k, v in c.items() if k not in ("why", "note", "notes")}, sort_keys=True).encode()).hexdigest()[:12]
            if isinstance(c, dict) else "?" for c in edl.get("clips", [])]


def named_faces(edl):
    """[{"where", "src", "in", "out", "n"}] for every clip, burst entry and split or grid cell: n = the face boxes the
    edit list names there ("face" as a box counts one, each box in "faces" one). Kept in gate.json so the next
    run can say where a face was un-named."""
    out = []

    def one(c, where, why=""):
        if not isinstance(c, dict) or not isinstance(c.get("src"), str):
            return
        why = str(c.get("why") or "") + " " + why
        n = (1 if isinstance(c.get("face"), list) else 0) + (len(c["faces"]) if isinstance(c.get("faces"), list) else 0)
        try:
            t0 = float(c.get("in", 0))
            t1 = float(c.get("out", t0 + 0.08))
        except (TypeError, ValueError):
            return
        out.append({"where": where, "src": os.path.basename(c["src"]), "in": round(t0, 3), "out": round(t1, 3), "n": n,
                    **({"wrong": True} if re.search(r"box (was|is) wrong|wrong box", why, re.I) else {})})
    for i, c in enumerate(edl.get("clips") or []):
        if not isinstance(c, dict):
            continue
        one(c, f"clips[{i}]")
        for kind in ("burst", "split", "grid"):
            for j, e in enumerate(c.get(kind) or []):
                one(e, f"clips[{i}].{kind}[{j}]", str(c.get("why") or ""))
    return out


LONE_FACE = 0.33                                           # of the frame's height: a found face this tall with no named face


def lost_lifts(now, before):
    """Warning lines for clips that name fewer faces than the same moment did in the last run: the same file with
    an overlapping in/out (or the same in point, for a burst entry)."""
    out = []
    for c in now:
        old = [b for b in before or [] if b.get("src") == c["src"]
               and (abs(b["in"] - c["in"]) < 0.021 or (b["in"] < c["out"] - 0.02 and c["in"] < b["out"] - 0.02))]
        if not old:
            continue
        # the most boxes this moment ever named: the warning stays on every later run, not only the next one, until
        # the clip's why says the box was wrong
        was = max(max(b["n"], b.get("was", 0)) for b in old)
        if c.get("wrong"):
            continue
        c["was"] = max(was, c["n"])
        if was > c["n"]:
            out.append(f"faces: {c['where']} ({c['src']} {c['in']:g}-{c['out']:g}) named {was} face box(es) in an earlier run and "
                       f"names {c['n']} now. A face that is not named is not lifted and not held to the floor of {FLOOR:.0f}: the gate "
                       "passes and the person is darker than before. Keep the box if the shot is about that person (or use another "
                       "take); un-name it only when the box was wrong, and say so in the clip's why with the words \"box was wrong\": "
                       "this warning stays until then")
    return out


def level_blocks(rows, clips, have=()):
    """[(kind, clip index, text)] read from the NUMBERS of the levels table (render.py --levels --json "rows").
    render.py words its face and milky warnings only for a graded look, so a film with "look": "none" (or a bw
    clip) would pass on warning text alone. One block a kind and clip; `have` = the (kind, clip) pairs the warning
    text already blocked. Blocks: a named face (role face / faces) under the floor; a face the detector found under
    40 that is at least half as tall as the tallest named face of that frame (or larger than the biggest in
    area); darkest 1% over 20; brightest 1% over
    250 (the last two not on clips with fx bw, cctv or camcorder, which lift or crush on purpose)."""
    have, out = set(have), []
    area = lambda f: max(f["box"][2] - f["box"][0], 0) * max(f["box"][3] - f["box"][1], 0) if len(f.get("box") or []) == 4 else 0.0
    tall = lambda f: max(f["box"][3] - f["box"][1], 0) if len(f.get("box") or []) == 4 else 0.0
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    for row in rows:
        ci = row.get("clip")
        top = clips[ci] if isinstance(ci, int) and 0 <= ci < len(clips) and isinstance(clips[ci], dict) else {}
        fx = top.get("fx") or []
        fx = [fx] if isinstance(fx, str) else fx
        # a burst piece carries its own "face" / "faces" (render.py refuses them on the burst itself): read the entry's
        part, ent = row.get("part"), top
        if isinstance(part, str) and part[:1] == "b" and part[1:].isdigit() and isinstance(top.get("burst"), list) \
                and int(part[1:]) < len(top["burst"]) and isinstance(top["burst"][int(part[1:])], dict):
            ent = top["burst"][int(part[1:])]
        where = f"levels: {row.get('label') or 'clips[%s]' % ci} at {row.get('t')}s (look {row.get('look')})"

        def once(kind, text):
            if (kind, ci) not in have:
                have.add((kind, ci))
                out.append((kind, ci, text))
        named = [f for f in row.get("faces") or [] if f.get("role") in ("face", "faces") and num(f.get("luma"))]
        for f in named:
            if f["luma"] < FLOOR:
                once("face", f"{where}: a named face is {f['luma']:.0f} of 255, under the floor of {FLOOR:.0f}")
        big = max((area(f) for f in named), default=0.0)
        high = max((tall(f) for f in named), default=0.0)
        for f in row.get("faces") or []:
            # by HEIGHT: a face 0.59 of the named face's height is a second subject, and only 0.35 of its area
            if f.get("role") == "found" and num(f.get("luma")) and f["luma"] < 40 and big > 0 \
                    and (tall(f) >= 0.5 * high - 1e-6 or area(f) >= big) and top.get("faces") is not False \
                    and ent.get("faces") is not False:
                once("face", f"{where}: a face the detector finds at {json.dumps(f.get('src_box'))} of the source is {f['luma']:.0f} "
                             f"of 255 and {tall(f) / max(high, 1e-6):.2f} of the named face's height (half or more blocks): a second subject nobody can read. Add it to "
                             "\"faces\", use another take, or set \"faces\": false if it is not a person the shot is about")
            # no face named in the frame at all: a dark found face that is a third of the frame's height is the shot's
            # subject, and nothing else in the gate would hold it to anything
            elif f.get("role") == "found" and num(f.get("luma")) and f["luma"] < 40 and big <= 0 and tall(f) >= LONE_FACE \
                    and top.get("faces") is not False and top.get("face") is not False \
                    and ent.get("faces") is not False and ent.get("face") is not False:
                once("face", f"{where}: a face the detector finds at {json.dumps(f.get('src_box'))} of the source is {f['luma']:.0f} "
                             f"of 255 and {tall(f):.2f} of the frame's height, and the clip names no face: the shot's subject, and nobody can "
                             "read it. Name it with \"face\" (it is then lifted), use another take, or set \"face\": false if it is not a person")
        if not any(x in fx for x in ("bw", "cctv", "camcorder")):
            if num(row.get("p1")) and row["p1"] > 20:
                once("milky", f"{where}: darkest 1% is {row['p1']:.0f} of 255 (target 16 or lower): milky blacks")
            if num(row.get("p99")) and row["p99"] > 250:
                once("clipped", f"{where}: brightest 1% is {row['p99']:.0f} of 255 (ceiling 250): clipped highlights")
    return out


def verdict_of(nb, counted, rnd, unchanged_clean, final_judged, weak):
    """The stop rule. nb = what blocks; counted = this run is a round; rnd = its number; unchanged_clean = no clip
    changed since a last run that had nothing blocking; final_judged = this is the --final gate and a film was
    judged; weak = weaknesses given with --weak."""
    if nb and counted and rnd >= MAX_ROUNDS:
        return "STOP-BLOCKED"
    if nb:
        return "BLOCKED"
    if unchanged_clean or rnd >= MAX_ROUNDS:
        return "STOP"
    if final_judged and weak >= 3:
        return "STOP"                                      # the master of a gated edit list, its three weaknesses written:
    return "REVISE"                                        # nothing is left to revise, so no second identical run


def main(argv):
    if not argv or "-h" in argv or "--help" in argv:
        print(__doc__)
        return 0
    a, weak = list(argv), []

    def opt(n, d=None):
        if n in a:
            k = a.index(n)
            if k + 1 >= len(a):
                die(f"{n} needs a value")
            v = a[k + 1]
            del a[k:k + 2]
            return v
        return d
    while "--weak" in a:
        weak.append(opt("--weak"))
    sec, beats, selects, outdir, film, label = (opt(n) for n in ("--sections", "--beats", "--selects", "--out", "--film", "--label"))
    final = "--final" in a
    a = [x for x in a if x != "--final"]
    if len(a) != 1 or a[0].startswith("--"):
        die(__doc__.split("\n")[0] + " ...  (-h for the rest)")
    edl_path = a[0]
    try:
        edl = json.load(open(edl_path, encoding="utf-8"))
        clips = edl["clips"]
    except (OSError, ValueError, KeyError) as e:
        die(f"cannot read the edit list {edl_path}: {e}")
    if not sec:
        say("gate.py: no --sections: the song checks (shot bands, section cuts, the drop) will only warn. Run sections.py first")
    outdir = outdir or os.path.splitext(os.path.abspath(edl_path))[0] + ".gate"
    os.makedirs(outdir, exist_ok=True)
    gpath = os.path.join(outdir, "gate.json")
    prev = None
    if os.path.isfile(gpath):
        try:
            prev = json.load(open(gpath, encoding="utf-8"))
        except ValueError:
            prev = None
    history = list((prev or {}).get("history") or [])
    hashes = clip_hashes(edl)
    whole = hashlib.sha1(json.dumps(edl, sort_keys=True).encode()).hexdigest()[:16]
    last = history[-1] if history else None
    changed = None
    if last:
        old = last.get("clips") or []
        changed = [i for i in range(max(len(old), len(hashes))) if i >= len(old) or i >= len(hashes) or old[i] != hashes[i]]
    mode = "final" if final else "draft"
    run_no = len(history) + 1
    # a round is a run that judged a film; older gate.json files have no "counted": every run in them was a round
    rnd = 1 + sum(1 for h in history if h.get("mode", "draft") == mode and h.get("counted", True))
    # an unchanged, clean edit list: the stop rule is met, nothing to render
    if last and last.get("edl") == whole and not last.get("blocking") and last.get("mode") == mode and not film:
        prev["verdict"] = "STOP"
        prev["weaknesses"] = (prev.get("weaknesses") or []) + weak
        json.dump(prev, open(gpath, "w", encoding="utf-8"), indent=1)
        print(f"gate: {os.path.basename(edl_path)}  round {last.get('round', len(history))} stands: the edit list has not changed and nothing blocked")
        print("VERDICT: STOP. Show Joe once (review.py), then gate one alternative that differs in one named choice.")
        return 0
    steps, blocking, warns = {}, [], []
    named = named_faces(edl)
    warns += lost_lifts(named, (prev or {}).get("named_faces"))

    def block(kind, text, clip=None):
        blocking.append({"kind": kind, "clip": clip, "text": text[:300]})

    def clip_of(text):
        m = re.search(r"clips\[(\d+)\]", text)
        return int(m.group(1)) if m else None

    def same_take(line):
        """An unseen cut whose two sides are one source with the second starting where the first stops, played the
        same way: moving footage always shows "a small change" between two frames, so cuts.py cannot call it."""
        ix = [int(x) for x in re.findall(r"clips\[(\d+)\]", line)]
        if len(ix) != 2 or ix[1] != ix[0] + 1 or ix[1] >= len(clips):
            return False
        x, y = clips[ix[0]], clips[ix[1]]
        if not (isinstance(x, dict) and isinstance(y, dict) and x.get("src") and x.get("src") == y.get("src")):
            return False
        try:
            gap = abs(float(y.get("in", 0)) - float(x["out"]))
        except (KeyError, TypeError, ValueError):
            return False
        return gap <= 0.045 and all(x.get(k) == y.get(k) for k in SAME_KEYS) and not y.get("trans")
    # 1 check
    say("gate 1/8 render.py --check")
    r, dt = run("render.py", edl_path, "--check")
    ws = [l.strip() for l in (r.stdout + "\n" + r.stderr).splitlines() if l.strip().lower().startswith("warning")]
    steps["check"] = {"ok": r.returncode == 0, "warnings": len(ws), "s": dt}
    open(os.path.join(outdir, "check.txt"), "w").write(r.stdout + r.stderr)
    warns += ws
    if r.returncode:
        err = (r.stderr.strip().splitlines() or r.stdout.strip().splitlines() or ["?"])[-1]
        block("check", "render.py --check: " + err, clip_of(err))
    # 2 rules
    say("gate 2/8 rules_check.py")
    ra = [edl_path, "--json"] + (["--sections", sec] if sec else []) + (["--beats", beats] if beats else []) + (["--selects", selects] if selects else [])
    r, dt = run("rules_check.py", *ra)
    rules = None
    try:
        rules = json.loads(r.stdout)
        json.dump(rules, open(os.path.join(outdir, "rules.json"), "w"), indent=1)
        steps["rules"] = {"ok": not rules["counts"]["FAIL"], "result": rules["result"], **rules["counts"], "s": dt}
        for c in rules["checks"]:
            if c["status"] == "FAIL":
                offs = c.get("offenders") or [{}]
                block("repeat" if c["id"] == "0.repeat" else "rule", f"{c['id']} {c['title']}: {c['detail']}", offs[0].get("clip"))
            elif c["id"] == "0.draft":
                block("draft-why", c["detail"], (c.get("offenders") or [{}])[0].get("clip"))
            elif c["status"] == "WARN":
                warns.append(f"rules {c['id']}: {c['detail']}")
    except (ValueError, KeyError):
        steps["rules"] = {"ok": False, "s": dt}
        block("rule", "rules_check.py could not read the edit list: " + (r.stderr.strip() or r.stdout.strip())[-200:])
    # 3 the film
    guide = isinstance(edl.get("music"), dict) and bool(edl["music"].get("guide"))
    if steps["check"]["ok"] or film:
        if film:
            steps["render"] = {"ok": os.path.isfile(film), "film": film, "rendered": False}
        elif final:
            film = edl.get("out") if os.path.isabs(str(edl.get("out"))) else os.path.join(os.path.dirname(os.path.abspath(edl_path)), str(edl.get("out")))
            steps["render"] = {"ok": os.path.isfile(film), "film": film, "rendered": False}
        else:
            say("gate 3/8 render.py --draft (minutes on a long film: a cached redraft takes 20-40 s)")
            r, dt = run("render.py", edl_path, "--draft")
            open(os.path.join(outdir, "draft.txt"), "w").write(r.stdout + "\n--- stderr ---\n" + r.stderr)
            o = str(edl.get("out"))
            o = o if os.path.isabs(o) else os.path.join(os.path.dirname(os.path.abspath(edl_path)), o)
            film = os.path.splitext(o)[0] + ".draft.mp4"
            steps["render"] = {"ok": r.returncode == 0 and os.path.isfile(film), "film": film, "rendered": True, "s": dt}
            # "levels:" and "edges:" lines are left out here: step 7 reads the same film again and lists them once
            warns += [l.strip() for l in r.stdout.splitlines() if l.strip().lower().startswith("warning") and l.strip() not in warns
                      and not re.match(r"warning:\s*(levels|edges):", l.strip(), re.I)]
        if not steps["render"]["ok"]:
            block("render", "no film to gate: " + (f"{film} not found" if not steps["render"].get("rendered") else
                                                   (r.stderr.strip().splitlines() or ["the draft failed"])[-1]))
            film = None
    else:
        film = None
    sheet = None
    if film:
        # 4 cuts
        say("gate 4/8 cuts.py --plan")
        r, dt = run("cuts.py", film, "--plan", edl_path)
        open(os.path.join(outdir, "cuts.txt"), "w").write(r.stdout + r.stderr)
        m, m2 = re.search(r"planned cuts not seen: (\d+)", r.stdout), re.search(r"picture changes away from any planned cut: (\d+)", r.stdout)
        unseen = int(m.group(1)) if m else None
        lines = r.stdout.splitlines()
        miss = []
        if m and unseen:
            k = next(i for i, l in enumerate(lines) if l.startswith("planned cuts not seen"))
            miss = [l.strip() for l in lines[k + 1:k + 1 + unseen]]
        hard = [l for l in miss if "NO change in the picture" in l or same_take(l)]
        steps["cuts"] = {"ok": r.returncode == 0 and m is not None and not hard, "unseen": unseen, "unseen_hard": len(hard),
                         "unplanned_changes": int(m2.group(1)) if m2 else None, "s": dt}
        for l in hard:
            block("unseen-cut", "cuts.py: " + l + (": both sides are one continuous take of the same file, so nobody sees this cut. "
                                                   "Make it one clip or cut to another shot" if "NO change" not in l else ""),
                  clip_of(l.split("->")[-1]))
        warns += ["cuts: " + l for l in miss if l not in hard]
        if m is None:
            block("unseen-cut", "cuts.py --plan failed: " + (r.stderr.strip() or r.stdout.strip())[-200:])
        # 5 qc
        say("gate 5/8 qc.py")
        qa = [film, "--json", "--edl", edl_path] + ([] if final else ["--draft"]) + (["--guide"] if guide else [])
        r, dt = run("qc.py", *qa)
        try:
            qc = json.loads(r.stdout)
            json.dump(qc, open(os.path.join(outdir, "qc.json"), "w"), indent=1)
            steps["qc"] = {"ok": qc["ok"], "fails": qc["fails"], "lufs": qc["values"].get("lufs"), "true_peak": qc["values"].get("true_peak"), "s": dt}
            for c in qc["checks"]:
                if c["status"] == "FAIL":
                    block("qc", f"qc.py {c['name']}: {c['text']}")
                elif c["status"] == "WARN":
                    warns.append(f"qc {c['name']}: {c['text']}")
        except (ValueError, KeyError):
            steps["qc"] = {"ok": False, "s": dt}
            block("qc", "qc.py failed: " + (r.stderr.strip() or r.stdout.strip())[-200:])
        # 6 sound
        say("gate 6/8 sound_qc.py")
        sj = os.path.join(outdir, "sound.json")
        r, dt = run("sound_qc.py", film, "--edl", edl_path, *(["--sections", sec] if sec else []), "--json", sj)
        open(os.path.join(outdir, "sound.txt"), "w").write(r.stdout + r.stderr)
        sl = [l.strip() for l in r.stdout.splitlines()]
        sf, sw = [l for l in sl if l.startswith("FAIL")], [l for l in sl if l.startswith("WARN")]
        steps["sound"] = {"ok": r.returncode == 0, "fails": len(sf), "warns": len(sw), "s": dt}
        for l in sf:
            block("sound", "sound_qc.py " + l)
        if r.returncode and not sf:
            block("sound", "sound_qc.py failed: " + (r.stderr.strip() or r.stdout.strip())[-200:])
        warns += ["sound " + l for l in sw]
        # 7 levels
        say("gate 7/8 render.py --levels")
        r, dt = run("render.py", edl_path, film, "--levels", "--json")
        lv_path = None
        try:
            lv = json.loads(r.stdout)
            lv_path = os.path.join(outdir, "levels.json")
            json.dump(lv, open(lv_path, "w"), indent=1)
            n = {"face": 0, "milky": 0, "clipped": 0, "edges": 0}
            for w in lv.get("warnings") or []:
                found = "the detector finds" in w
                kind = ("edges" if w.startswith("edges:") else "milky" if "milky" in w else "clipped" if "clipped highlights" in w else
                        "face" if re.search(r"under the floor|under 40|silhouette", w) and not found else None)
                if kind:
                    n[kind] += 1
                    block(kind, w, clip_of(w))
                else:
                    warns.append(w)
            faces = [f["luma"] for row in lv.get("rows") or [] for f in row.get("faces") or []
                     if f.get("role") in ("face", "faces") and isinstance(f.get("luma"), (int, float))]
            found_n = 0
            for kind, ci, text in level_blocks(lv.get("rows") or [], clips, {(b["kind"], b["clip"]) for b in blocking}):
                n[kind] += 1
                found_n += "the detector finds" in text
                block(kind, text, ci)
            steps["levels"] = {"ok": not any(n.values()), **n, "face_found": found_n, "faces_read": len(faces), "darkest_face": min(faces) if faces else None, "s": dt}
        except ValueError:
            steps["levels"] = {"ok": False, "s": dt}
            block("levels", "render.py --levels failed: " + (r.stderr.strip() or r.stdout.strip())[-200:])
        # 8 sheet
        say("gate 8/8 sheet.py")
        sd = os.path.join(outdir, "sheet")
        r, dt = run("sheet.py", edl_path, film, sd, *(["--levels", lv_path] if lv_path else ["--no-levels"]))
        try:
            sheet = json.load(open(os.path.join(sd, "sheet.json")))
            steps["sheet"] = {"ok": r.returncode == 0 and sheet["segments"] == sheet["segments_with_tiles"], "segments": sheet["segments"],
                              "with_tiles": sheet["segments_with_tiles"], "pages": sheet["pages"], "s": dt}
        except (OSError, ValueError, KeyError):
            steps["sheet"] = {"ok": False, "s": dt}
        if not steps["sheet"]["ok"]:
            block("sheet", "sheet.py could not show every segment: " + (r.stderr.strip() or r.stdout.strip())[-200:])
    nb = len(blocking)
    # a round is counted when a film was judged: not when --check or the render stopped it, nor while DRAFT: whys stand
    judged = bool(film) and "levels" in steps
    not_counted = ("no film was judged" if not judged else
                   "the shots are still draft.py's placeholders" if any(b["kind"] == "draft-why" for b in blocking) else None)
    counted = not_counted is None
    verdict = verdict_of(nb, counted, rnd, changed == [] and bool(last) and not last.get("blocking"), final and judged, len(weak))
    history.append({"run": run_no, "round": rnd, "counted": counted, "edl": whole, "clips": hashes, "blocking": nb,
                    "warnings": len(warns), "mode": mode, "changed": changed, "verdict": verdict})
    gate = {"edl": os.path.abspath(edl_path), "label": label, "film": film, "mode": mode, "run": run_no, "round": rnd,
            "counted": counted, "not_counted_because": not_counted, "max_rounds": MAX_ROUNDS,
            "verdict": verdict, "blocking": blocking, "warnings": warns, "steps": steps, "changed_clips": changed,
            "weaknesses": weak, "named_faces": named, "sheet_pages": (sheet or {}).get("pages") or [], "history": history,
            "not_judged": "which hook, shot or cut is better; motion and sound were measured, not watched or heard"}
    json.dump(gate, open(gpath, "w", encoding="utf-8"), indent=1)
    # ---- the scorecard: 15 lines
    def st(k):
        s_ = steps.get(k)
        return "  -- " if s_ is None else "  ok " if s_["ok"] else "BLOCK"
    ru, cu, qc_, so, le, sh = (steps.get(k) or {} for k in ("rules", "cuts", "qc", "sound", "levels", "sheet"))
    kinds = {}
    for b in blocking:
        kinds[b["kind"]] = kinds.get(b["kind"], 0) + 1
    L = [f"gate: {os.path.basename(edl_path)}" + (f" [{label}]" if label else "") + f"  round {rnd} of {MAX_ROUNDS}" + ("" if counted else " (not counted)") + f"  ({mode}"
         + (f", {len(changed)} clip(s) changed since the last round" if changed is not None else "") + ")",
         f"{st('check')}  1 check    {steps['check']['warnings']} warning(s)",
         f"{st('rules')}  2 rules    " + (f"{ru.get('FAIL', '?')} FAIL, {ru.get('WARN', '?')} WARN, {ru.get('PASS', '?')} PASS" if ru else "not run"),
         f"{st('render')}  3 film     " + (str(steps['render'].get('film')) if steps.get('render') else "not rendered: fix the check first"),
         f"{st('cuts')}  4 cuts     " + (f"{cu.get('unseen_hard', '?')} planned cut(s) with no change in the picture, {cu.get('unplanned_changes', '?')} change(s) away from a cut" if cu else "not run"),
         f"{st('qc')}  5 qc       " + (f"{qc_.get('fails', '?')} fail(s), {qc_.get('lufs', '?')} LUFS, {qc_.get('true_peak', '?')} dBTP" if qc_ else "not run"),
         f"{st('sound')}  6 sound    " + (f"{so.get('fails', '?')} FAIL, {so.get('warns', '?')} WARN" if so else "not run"),
         f"{st('levels')}  7 levels   " + (f"faces blocking: {le.get('face', '?')} ({le.get('face', 0) - le.get('face_found', 0) if isinstance(le.get('face'), int) else '?'} named under 50, "
                                           f"{le.get('face_found', 0)} found under 40; darkest named face {le.get('darkest_face', '?')} of {le.get('faces_read', '?')} read), "
                                           f"milky {le.get('milky', '?')}, clipped {le.get('clipped', '?')}, edges {le.get('edges', '?')}" if le else "not run"),
         f"{st('sheet')}  8 sheet    " + (f"{sh.get('with_tiles', '?')} of {sh.get('segments', '?')} segments on {len(sh.get('pages') or [])} page(s): {os.path.join(outdir, 'sheet')}" if sh else "not run"),
         f"blocking: {nb}" + ("" if not nb else "  (" + ", ".join(f"{v} {k}" for k, v in sorted(kinds.items())) + ")"),
         *(["  " + (f"clips[{b['clip']}] " if b["clip"] is not None and f"clips[{b['clip']}]" not in b["text"] else "") + b["text"][:170] for b in blocking[:2]]
           + [""] * max(0, 2 - len(blocking[:2]))),
         f"warnings: {len(warns)} (gate.json lists them); weaknesses written: {len(weak)} of 3",
         {"BLOCKED": (f"VERDICT: BLOCKED. Fix what blocks, then gate again (round {rnd + 1} of {MAX_ROUNDS})." if counted else
                      f"VERDICT: BLOCKED. Fix what blocks, then gate again. This run is not a round ({not_counted}): the next is still round {rnd} of {MAX_ROUNDS}."),
          "STOP-BLOCKED": f"VERDICT: STOP after {MAX_ROUNDS} rounds with {nb} still blocking. Show Joe once and say plainly what still blocks.",
          "STOP": "VERDICT: STOP. Nothing blocks" + (" and the round changed no clip" if changed == [] and last and not last.get("blocking")
                                                       else f" after {MAX_ROUNDS} rounds" if rnd >= MAX_ROUNDS
                                                       else " on the master and the three weaknesses are written: say them to Joe")
                  + ". Show Joe once, then gate ONE alternative (other hook, drop image or track start).",
          "REVISE": "VERDICT: REVISE. Nothing blocks. Read EVERY sheet page, write three weaknesses with clip indexes (--weak), "
                    + ("and run this --final gate again with them: it then answers STOP (nothing is rendered again)." if final else
                       "revise, gate again; an unchanged edit list then answers STOP.")}[verdict],
         f"gate.json: {gpath}   (faults measured; nothing was watched in motion or heard)"]
    print("\n".join(L))
    return 1 if nb else 0


if __name__ == "__main__":
    try:                                                 # "<script> -h | head": the reader left; no traceback
        code = main(sys.argv[1:])
        sys.stdout.flush()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        code = 0
    sys.exit(code)
