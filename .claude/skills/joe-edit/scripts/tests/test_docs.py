"""test_docs.py — the documents against the code (part 17 of the self-test).

SKILL.md, rules.md and reference.md against the code: every edit-list key, move, fx, transition and
title animation is in reference.md; every script and render.py flag is in SKILL.md; every reference
section SKILL.md points to exists; the description still triggers and the file stays short; the
numbers quoted are style.json's; the known limits are stated and no scratch path is written down
"""
from common import *
from fixtures import *

PART = 17
ORDER = 999            # last: it reads the documents against everything the other files test


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    """The three documents against the code: a session that has never seen the skill works from them alone."""
    root = os.path.dirname(HERE)
    doc = {n: open(os.path.join(root, n), encoding="utf-8").read() for n in ("SKILL.md", "rules.md", "reference.md")}
    sys.path.insert(0, HERE)
    import render as rd
    style = json.load(open(os.path.join(root, "style.json")))
    music = ["src", "start", "at", "gain", "fade_in", "fade_out", "duck", "sfx_duck", "mute", "filter_until",
             "filter_hz", "tape_stop", "guide"]
    src = open(os.path.join(HERE, "render.py"), encoding="utf-8").read()
    gone = [k for k in music if f'"{k}"' not in src]
    keys = sorted(set(rd.TOP_KEYS) | set(rd.CLIP_KEYS) | set(rd.SUB_KEYS) | set(music) | set(rd.MOVES) | set(rd.FX)
                  | set(rd.TRANS) | set(rd.ANIMS)
                  | set().union(*(rd.new_keys(p_) for p_ in rd.KEY_PLACES))      # keys the packages added (SOUND_KEYS ...)
                  | {"signoff", "signoff_in", "signoff_out", "signoff_clip", "burst", "frames", "flash", "split", "grid",
                     "dur", "stagger", "bleed", "black", "bars", "snap", "in_min", "out_max"})
    miss = [k for k in keys if f"`{k}`" not in doc["reference.md"] and f'"{k}"' not in doc["reference.md"]
            and not re.search(r"`[^`\n]*\b%s\b[^`\n]*`" % re.escape(k), doc["reference.md"])]
    check(not miss and not gone, "docs: reference.md names every edit-list key, move, fx, transition and title animation the renderer takes",
          f"{len(keys)} names" + (f"; missing {miss}" if miss else "") + (f"; not in render.py any more {gone}" if gone else ""))
    scripts = sorted(f for f in os.listdir(HERE) if f.endswith((".py", ".sh", ".js")))
    miss = [f for f in scripts if f not in doc["SKILL.md"]]
    flags = sorted(set(re.findall(r'"(--[a-z-]+)"', re.search(r"known = \{[^}]*\}", src).group(0))))
    mflag = [f for f in flags if f not in doc["SKILL.md"]]
    check(not miss and not mflag and len(flags) >= 7, "docs: SKILL.md names every script and every render.py flag",
          f"{len(scripts)} scripts, {len(flags)} flags" + (f"; missing {miss + mflag}" if miss or mflag else ""))
    cited = sorted({int(n) for n in re.findall(r"reference\.md (\d+)", doc["SKILL.md"])}
                   | {int(n) for a, b in re.findall(r"reference\.md (\d+) and (\d+)", doc["SKILL.md"]) for n in (a, b)})
    have = {int(n) for n in re.findall(r"^## (\d+)\. ", doc["reference.md"], re.M)}
    check(cited and set(cited) <= have, "docs: every reference.md section SKILL.md points to exists",
          f"cited {cited}, sections {sorted(have)}")
    head = doc["SKILL.md"].split("---")[1]
    words = len(doc["SKILL.md"].split())
    trig = ["edit", "reel", "recut", "photo film", "grade"]
    check(all(t in head.lower() for t in trig) and words <= 3700,
          "docs: SKILL.md's description triggers on edit, reel, recut, photo film and grade, and the file stays short",
          f"{words} words (limit 3700)")
    g = style["grade"]
    nums = [("face floor", f"floor of {g['face_floor']}", "SKILL.md"), ("face floor", f"`grade.face_floor`", "rules.md"),
            ("lift aim", f"under {g['face_floor_aim']}", "SKILL.md"), ("lift aim", f"under {g['face_floor_aim']} (`grade.face_floor_aim`)", "rules.md"),
            ("filter_hz", "default 900", "SKILL.md"), ("filter_hz", "default 900", "rules.md"), ("filter_hz", "| 900 |", "reference.md"),
            ("lufs", f"{style['delivery']['lufs']} LUFS", "SKILL.md")]
    nums += [("preset " + p, f"`{p}`", "reference.md") for p in style["delivery"]["presets"]]
    nums += [("look " + k, f"`{k}`", "reference.md") for k in style["looks"]]
    for lk in ("club", "room", "street"):
        v = style["looks"][lk]
        row = re.search(r"^\| `%s` \|[^|]*\|(.*)$" % lk, doc["reference.md"], re.M)
        got = [float(x) for x in re.findall(r"[0-9.]+", row.group(1))] if row else []
        want = [v["strength"], v["saturation"], v["face_target"], v["halation"]["threshold"], v["halation"]["opacity"], v["sharpen"]]
        if got != [float(x) for x in want]:
            nums.append((f"{lk} row {got} against style.json {want}", "\0", "reference.md"))
    for p, v in style["delivery"]["presets"].items():
        nums.append((f"{p} crf", f"crf {v['crf']}", "reference.md"))
    bad = [f"{w} ({t!r} not in {d})" for w, t, d in nums if t not in doc[d]]
    check(not bad and 'get("filter_hz", 900)' in src, "docs: the numbers quoted (face floor, lift aim, filter_hz, looks, presets) are style.json's and the code's",
          f"{len(nums)} checked" + ("; " + "; ".join(bad) if bad else ""))
    ph = doc["SKILL.md"].split("## Photo films")[1].split("\n## ")[0]
    check('"pregrade": true' in ph and "face lifts" in ph and "--sheet" in doc["SKILL.md"] and "--sheet" in open(os.path.join(HERE, "cuts.py")).read(),
          "docs: SKILL.md sends already-edited photos to \"pregrade\": true (not \"look\": \"none\", which stops the face lifts) and names cuts.py --sheet")
    leak = [n for n, t in doc.items() if re.search(r"/tmp/|drive\.google|scratchpad/", t)]
    check(not leak and "Known limits" in doc["SKILL.md"] and all(m in doc["SKILL.md"] for m in
          ("cannot be used", "link-shared", "stand-in", "graded exports", "watch or hear")),
          "docs: SKILL.md states its known limits, and no document holds a scratch path or a Drive address",
          f"leaks in {leak}" if leak else "")
