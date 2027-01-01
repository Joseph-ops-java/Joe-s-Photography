#!/usr/bin/env python3
"""rules_check.py <edl.json> [--sections sections.json] [--beats beats.json] [--selects selects.json] [--json]

Test an edit list against the editing rules in ../rules.md and say, rule by rule, PASS, WARN or FAIL with the
numbers, the offending clip indexes and their timeline times.

  --sections FILE  output of scripts/sections.py for the music track. Turns on the checks that need the song:
                   shot length per section, a cut on every section start and on every drop, where the effects
                   and the burst sit. Track times are moved to the timeline by music.at - music.start.
                   Without it the drop is taken from music.filter.until (or the older music.filter_until) if set,
                   else those checks say WARN.
  --beats FILE     output of scripts/beats.py: its bar lines ("downbeats") are used for the check that the film
                   ends on a bar line (1.end-bar). Without it the bars are counted from sections.json's beats.
  --selects FILE   selects.json or photos.json from scripts/selects.py: adds 0.selects, the share of screen time
                   that comes from its 20 top-ranked moments (a number to read, never a FAIL: the ranking is
                   unvalidated).
  --json           print one JSON object instead of text

Rule 0 is the edit itself, whatever the song: a shot used twice (FAIL unless its "why" starts "callback:"), a
"why" too short to be a reason, a length outside the social cut (unless the edit list says "_cut": "long"), a
first shot with no face box that is not marked "hook:", and any "why" still starting "DRAFT:" (draft.py's
placeholder: the shot has not been chosen by anyone yet).

Exit code: 0 = no FAIL (WARNs allowed), 1 = at least one FAIL, 2 = the input could not be read.

The edit-list keys are those of the render.py docstring. Unknown keys are ignored. The timeline is rebuilt the
way render.py builds it (speed, ramps, freeze, bursts and their "at", whole frames). Only ffprobe is run, to read
source frame rates; nothing is rendered. Standard library only.

What it cannot see is listed at the end of every report (NOT CHECKED): pixels, sound, and what is in a shot.
"""
import json
import math
import os
import subprocess
import sys
from fractions import Fraction

# ---------------------------------------------------------------------------------------------------------------
# LIMITS. rules.md (next to SKILL.md) is the source of truth: this table mirrors it. If the two differ, rules.md
# wins and this table is the bug. Lines marked "ours" are choices this checker needed that rules.md does not state.
# ---------------------------------------------------------------------------------------------------------------
LIMITS = {
    # rule 0: the edit itself (SKILL.md "Edit rules")
    "repeat_overlap": 0.5,            # two uses of one source overlapping over half the shorter one = the same shot
    "why_words_min": 3,
    "social_len": (20.0, 35.0),       # whole film; "_cut": "long" (the site cut) switches the check off
    "selects_top": 20,
    # photosensitivity: light/dark alternations a second across black inserts, strobe, flash and invert
    "flicker_max": 3,
    "strobe_fx_period": 0.16,         # render.py's fx strobe when the edit list sets no beat
    "end_bar_frames": 2,              # the picture ends within 2 frames of a bar line unless the music fades out
    # rule 1: cut to the song's sections (seconds per shot)
    "bands": {"intro": (1.5, 3.0), "build": (1.0, 2.0), "groove": (0.5, 1.5), "breakdown": (2.0, 6.0),
              "outro": (1.5, 4.0)},
    "groove_median": (0.8, 1.2),
    "band_tolerance": 0.15,           # ours: a shot may miss its band by 15% (plus half a frame) before it counts
    "band_warn_share": 0.25,          # ours: up to a quarter of a section's shots out of band = WARN, more = FAIL
    "drop_image": (0.5, 1.5),
    "burst_shot": (0.08, 0.35),
    "burst_run_max": 1.5,
    "drop_window": 2.5,               # length of the drop window when sections.json gives none
    "slow_passage_shot": (2.0, 6.0),
    "slow_passage_min_shots": 2,      # ours: "a run" = at least two such shots in a row
    "slow_single_under": 35.0,        # a film shorter than this (before the end card) needs only ONE 2-6 s quiet shot
    "holds_max": 2,
    "hold": (4.0, 20.0),
    "holds_share_max": 1 / 3,
    "section_cut_frames": 3,
    "drop_cut_frames": 1,             # rule 2: a clip starts within 1 frame of the drop
    "drop_cut_warn_frames": 2,        # ours: 2 frames off is a WARN, further is a FAIL
    # rule 2: set up the drop
    "setup": (3.0, 8.0),
    "setup_max_with_hold": 12.0,
    # rule 3: fewer effects, placed harder
    "flash_max": 1,
    "flash_clip": (0.04, 0.12),
    "strobe_runs_max": 1,
    "strobe_inserts_max": 6,
    "strobe_black": (0.04, 0.12),
    "hole_max": 0.3,                  # one black, silent gap of up to this length ending on a drop (why "hole:")
    "strobe_picture": (0.12, 0.2),
    "strobe_black_guess": 0.2,        # ours: an untagged black gap this short is taken as a strobe insert
    "strobe_gap_max": 0.5,            # ours: inserts further apart than this are separate runs
    "whip_max": 1,
    "ramp_max": 2,
    "fx_after_drop": 4.0,             # flash, strobe and whip: from the drop to 4 s after
    "ramp_before_drop": 2.0,          # a ramp may start 2 s before
    "sfx_max": 4,
    "sfx_gain": (0.6, 0.8),
    "sfx_window": (3.1, 0.5),         # seconds before / after the moment it sits under
    "say_so_fx": ("shake", "punch", "reverse", "freeze", "dissolve"),
    "photo_punch_max": 2,
    "hard_cut_share": 0.9,            # describes the references; reported, never a FAIL
    "burst_flash_default": False,     # render.py: a burst adds a white pop to the next clip only with "flash": true
    # rule 4: club grade (only what an edit list shows)
    "lut_strength_max": 0.7,
    "saturation_max": 1.1,
    "grain_max": 6,                   # fine grain: luma noise strength (style.json default 4)
    "vignette_max": 0.314,            # a light vignette: lens angle in radians (default 0.2)
    "halation_opacity_max": 0.5,      # soft halation (default 0.4 club, 0.2 room, 0.28 street)
    # rule 5: titles nearly gone
    "titles_max": 1,
    "title_start_max": 3.0,
    "title_len_max": 4.0,
    "signoff_text": "JOE SAW THIS",
    "signoff_black": (1.0, 4.0),
    "title_card_black": (1.0, 2.0),
    "end_blacks_max": 4.0,
    "end_blacks_share": 0.10,
    "sub_overlap_min": 0.5,           # ours: at least half of a subtitle must sit over a clip with nat above 0
    # rule 6: one texture device
    "texture_kinds_max": 1,
    "bw_run": (3.0, 12.0),
    "lofi_max": 4,
    "lofi_len_max": 1.5,
    # rule 7: slow motion sparingly
    "slow_max": 2,
    "slow_speed": (0.5, 0.8),
    "slow_len": (1.5, 4.0),
    "slow_min_fps_hfr_timeline": 24,  # on a 50/60 fps timeline 24 source frames a second pass if Joe accepts it
}
TEXTURE_FX = ("trails", "rgb", "weave", "leak")             # "camcorder" and "cctv" are lo-fi inserts


def filter_until(m):
    """Where the music's setup filter ends: "filter": {"until": t}, or the older "filter_until": t."""
    f = m.get("filter") if isinstance(m, dict) else None
    if isinstance(f, dict) and f.get("until") is not None:
        return f["until"]
    return m.get("filter_until") if isinstance(m, dict) else None


WHY_TAGS = ("flash", "strobe", "burst", "whip", "ramp", "slow", "hold", "texture-bw", "texture-lofi", "endcard", "hole")
NOT_CHECKED = [
    "grade on the pixels: black point, highlight ceiling, face brightness (rule 4: read the levels table render.py "
    "prints after every render, and look at the face stills)",
    "whether a flash clip is really overexposed source (scripts/flashes.py finds such frames), and whether whip "
    "directions match (rule 3)",
    "what the sound is: venue sound, speech or music, and whether the track is cleared (rule 2, order of work)",
    "what is in a shot: face or crowd in a slowed clip, a readable face, a spoken line without nat (rules 4, 5, 7)",
    "Joe's say-so for shake, punch, reverse, freeze, dissolve or a whole film in black and white",
]
ORDER = {"PASS": 0, "WARN": 1, "FAIL": 2}



LICENCE_DOUBT = ("not on file", "not on record", "no licence on file", "no license on file", "unlicensed", "unlicenced", "not licensed",
                 "not licenced", "not cleared", "uncleared", "unknown", "unclear", "unsure", "not sure", "not known",
                 "to be confirmed", "tbc", "tbd", "to check", "check with", "ask ", "ask:", "pending", "missing", "?",
                 "no licen", "not yet", "ripped", "rip from", "says it's fine", "says its fine", "should be fine")
LICENCE_EMPTY = ("none", "n/a", "na", "no", "nil", "-", "x", "nothing", "free", "fine", "ok", "yes")


def lic_doubt(text):
    """The words in a music licence line that say the licence is NOT settled ("not on file", "unknown", "ask Joe"),
    or None. "ask" counts only as a word of its own."""
    import re
    t = " " + str(text).lower().strip() + " "
    if t.strip(" .:;!") in LICENCE_EMPTY:                  # a line that names no source at all
        return t.strip() or "empty"
    for w in LICENCE_DOUBT:
        if w in t and (w != "ask " or re.search(r"\bask\b", t)):
            return w.strip() if w != "?" else "?"
    return None


class Bad(Exception):
    pass


def pack_plate(v):
    """The name a pack layer is counted under (rule 6: each different plate is one device): its "name", compared
    without case, folder, extension or resolution mark."""
    import re
    n = v.get("name", "") if isinstance(v, dict) else str(v)
    n = n[5:] if n.startswith("pack:") else n
    n = os.path.splitext(n.replace("\\", "/").split("/")[-1])[0] if re.search(r"\.[A-Za-z0-9]{2,4}$", n) else n.split("/")[-1]
    return " ".join(re.sub(r"(?<![a-z0-9])(4k|1080p)(?![a-z0-9])", " ", n.lower()).split()) or "?"


def pack_flash(v, height=None):
    """For a pack transition: (the runs of its frames that cover over 60% of the picture when screened, its name),
    read from the plate when the pack table is set and the member can be had; (None, name) when it cannot be looked at.
    A run is [from, to, cover] in seconds from the plate's peak, which the renderer puts on the cut."""
    try:
        import packs as pk
        if not pk.available():
            return None, pack_plate(v)
        d = v if isinstance(v, dict) else {"name": str(v)[5:] if str(v).startswith("pack:") else str(v)}
        p = pk.probe(pk.get(d.get("pack", "transitions"), d["name"], height=height, kinds=("video", "image")))
        if d.get("blend", "screen") not in ("screen", "add", "lighten") or p.get("plate") not in ("light-on-black", "opaque"):
            return [], pack_plate(v)
        return [[r_[0] - float(p.get("peak", 0)), r_[1] - float(p.get("peak", 0)), r_[2]] for r_ in (p.get("flashes") or [])], pack_plate(v)
    except Exception:                                       # no table, no network, no such member: not measured
        return None, pack_plate(v)


# ------------------------------------------------------------------------------------------------ small helpers
def num(v, where):
    try:
        if isinstance(v, bool):
            raise ValueError
        f = float(v)
        if math.isnan(f) or math.isinf(f):
            raise ValueError
        return f
    except (TypeError, ValueError):
        raise Bad(f"{where}: expected a number, got {v!r}")


def median(xs):
    xs = sorted(xs)
    n = len(xs)
    return None if not n else (xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2)


def as_list(v):
    return [] if v is None or v is False else ([v] if isinstance(v, str) else list(v))


def why_tag(c):
    w = c.get("why")
    if isinstance(w, str) and ":" in w:
        t = w.split(":", 1)[0].strip().lower()
        if t in WHY_TAGS:
            return t
    return None


_probe = {}


def is_photo(path):
    return str(path).lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp"))


def probe_fps(path):
    """Frame rate of the first video stream, or None when the file is missing or ffprobe cannot read it."""
    if path in _probe:
        return _probe[path]
    fps = None
    if is_photo(path):                                     # a photo has no frame rate: it runs at the film's
        _probe[path] = None
        return None
    if os.path.isfile(path):
        try:
            out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                  "stream=avg_frame_rate,r_frame_rate", "-of", "json", path],
                                 capture_output=True, text=True, timeout=30).stdout
            st = (json.loads(out).get("streams") or [{}])[0]
            for k in ("avg_frame_rate", "r_frame_rate"):
                a, _, b = str(st.get(k, "0/0")).partition("/")
                if float(a or 0) > 0 and float(b or 1) > 0:
                    fps = float(a) / float(b or 1)
                    break
        except (OSError, ValueError, subprocess.SubprocessError):
            fps = None
    _probe[path] = fps
    return fps


def ramp_points(c, where):
    if not c.get("ramp"):
        return [(0.0, num(c.get("speed", 1), where + ".speed"))]
    try:
        r = [(num(t, where + ".ramp"), num(s, where + ".ramp")) for t, s in c["ramp"]]
    except (TypeError, ValueError):
        raise Bad(f"{where}: ramp must be [[seconds_after_in, speed], ...]")
    if r[0][0] > 0:
        r.insert(0, (0.0, r[0][1]))
    return r


def ramp_out(c, T, where):
    """Output seconds for T source seconds after "in" (same arithmetic as render.py)."""
    r = ramp_points(c, where)
    if any(v <= 0 for _, v in r):
        raise Bad(f"{where}: speed must be above 0")
    o = 0.0
    for i, (t0, v0) in enumerate(r):
        t1, v1 = r[i + 1] if i + 1 < len(r) else (float("inf"), v0)
        if not c.get("ease"):
            v1 = v0
        a = min(T, t1) - t0
        if a <= 0:
            break
        if v1 == v0 or t1 == float("inf"):
            o += a / v0
        else:
            o += (t1 - t0) / (v1 - v0) * math.log((v0 + (v1 - v0) * a / (t1 - t0)) / v0)
    return o


def clip_dur(c, where):
    for k in ("in", "out"):
        if k not in c:
            raise Bad(f"{where}: needs \"{k}\"")
    a, b = num(c["in"], where + ".in"), num(c["out"], where + ".out")
    if b <= a:
        raise Bad(f"{where}: \"out\" ({b}) must be after \"in\" ({a})")
    fr = c.get("freeze", 0) or 0
    fr = fr.get("dur", 0) if isinstance(fr, dict) else fr
    return ramp_out(c, b - a, where) + num(fr, where + ".freeze")


# ------------------------------------------------------------------------------------------------ the checker
class Checker:
    def __init__(self, edl, edl_path, sections=None, sections_path=None, beats=None, selects=None):
        self.edl, self.base = edl, os.path.dirname(os.path.abspath(edl_path))
        self.sec_raw, self.sections_path = sections, sections_path
        self.beats_raw, self.selects_raw = beats, selects
        self.checks, self.notes = [], []
        self.hard_image = None

    # -- plumbing
    def path(self, p):
        if os.path.isabs(p) or os.path.exists(p):
            return p
        q = os.path.join(self.base, p)
        return q if os.path.exists(q) else p

    def add(self, cid, title, status, detail, numbers=None, offenders=None):
        self.checks.append({"id": cid, "rule": int(cid.split(".")[0]), "title": title, "status": status,
                            "detail": detail, "numbers": numbers or {}, "offenders": offenders or []})

    def off(self, s, note=""):
        return {"clip": s["idx"], "t": round(s["start"], 3), "dur": round(s["dur"], 3), "note": note}

    def lo(self, v, tol=0.0):
        return v * (1 - tol) - self.hf - 1e-9

    def hi(self, v, tol=0.0):
        return v * (1 + tol) + self.hf + 1e-9

    def inside(self, d, band, tol=0.0):
        return self.lo(band[0], tol) <= d <= self.hi(band[1], tol)

    # -- timeline
    def choose_fps(self):
        e = self.edl
        if "fps" in e:
            try:
                f = float(Fraction(str(e["fps"])))
                if f <= 0:
                    raise ValueError
                return f
            except (ValueError, ZeroDivisionError):
                raise Bad(f"\"fps\" must be a number or a fraction like 30000/1001, got {e['fps']!r}")
        secs = {}
        for c in e["clips"]:
            if not isinstance(c, dict):
                continue
            subs = [(c, None)] if "src" in c else []
            for k in ("burst", "split", "grid"):
                subs += [(s, 0.1) for s in as_list(c.get(k)) if isinstance(s, dict)]
            for s, d in subs:
                f = probe_fps(self.path(str(s.get("src", ""))))
                if f:
                    while f > 60:
                        f /= 2
                    try:
                        d = d if d is not None else float(s["out"]) - float(s["in"])
                    except (KeyError, TypeError, ValueError):
                        d = 0.1
                    secs[round(f, 3)] = secs.get(round(f, 3), 0) + d
        if secs:
            return max(secs, key=lambda k: (secs[k], k))
        photos = any(is_photo(str(s.get("src", ""))) for c in e["clips"] if isinstance(c, dict)
                     for s in ([c] if "src" in c else []) + [x for k in ("burst", "split", "grid") for x in as_list(c.get(k)) if isinstance(x, dict)])
        self.notes.append("frame rate: a film of photos only runs at 25 fps (as render.py does) unless the edit list sets \"fps\""
                          if photos else "frame rate: no \"fps\" in the edit list and no readable source; 25 fps assumed")
        return 25.0

    def build(self):
        e = self.edl
        if not isinstance(e, dict):
            raise Bad("the edit list must be a JSON object with a \"clips\" list")
        clips = e.get("clips")
        if not isinstance(clips, list) or not clips:
            raise Bad("the edit list has no clips")
        self.fps = fps = self.choose_fps()
        self.hf = 0.5 / fps
        items = []
        for i, c in enumerate(clips):
            w = f"clips[{i}]"
            if not isinstance(c, dict):
                raise Bad(f"{w}: expected an object, got {type(c).__name__}")
            if "burst" in c:
                n = int(num(c.get("frames", 3), w + ".frames"))
                subs = as_list(c["burst"])
                if n < 1 or not subs:
                    raise Bad(f"{w}: a burst needs at least one clip and \"frames\" of 1 or more")
                for j, s in enumerate(subs):
                    if not isinstance(s, dict):
                        raise Bad(f"{w}.burst[{j}]: expected an object")
                    it = {"kind": "clip", "c": s, "d": n / fps, "nf": n, "idx": i, "burst": True, "sub": j}
                    if j == 0 and "at" in c:
                        it["burst_at"] = num(c["at"], w + ".at")
                    items.append(it)
                items[-1]["flash_next"] = bool(c.get("flash", LIMITS["burst_flash_default"]))
            elif "black" in c or "bars" in c:
                k = "black" if "black" in c else "bars"
                d = num(c[k], f"{w}.{k}")
                if d <= 0:
                    raise Bad(f"{w}: duration must be above 0")
                items.append({"kind": k, "c": c, "d": d, "idx": i})
            elif "split" in c or "grid" in c:
                k = "split" if "split" in c else "grid"
                d = num(c.get("dur"), w + ".dur")
                if d <= 0:
                    raise Bad(f"{w}: duration must be above 0")
                items.append({"kind": k, "c": c, "d": d, "idx": i})
            elif "src" in c:
                items.append({"kind": "clip", "c": c, "d": clip_dur(c, w), "idx": i})
            elif "dur" in c:
                self.notes.append(f"{w}: unknown kind of entry (keys {', '.join(sorted(c))}); kept as a "
                                  f"{c['dur']} s segment and left out of the shot checks")
                items.append({"kind": "unknown", "c": c, "d": num(c["dur"], w + ".dur"), "idx": i})
            else:
                self.notes.append(f"{w}: unknown kind of entry (keys {', '.join(sorted(c))}); skipped")
        if not items:
            raise Bad("the edit list has no clips this checker can time")
        # a burst with "at" ends on its hit: the segment before it gives or takes the difference
        t = 0.0
        for k, it in enumerate(items):
            if "burst_at" in it:
                nb = 1
                while k + nb < len(items) and items[k + nb].get("burst") and items[k + nb]["idx"] == it["idx"]:
                    nb += 1
                delta = it["burst_at"] - sum(x["d"] for x in items[k:k + nb]) - t
                prev = items[k - 1] if k else None
                if abs(delta) > 0.5 / fps and prev and not prev.get("burst") and not prev["c"].get("ramp") \
                        and prev["d"] + delta > 1 / fps:
                    prev["d"] += delta
                    t += delta
                elif abs(delta) > 0.5 / fps:
                    self.notes.append(f"clips[{it['idx']}]: the burst does not end on its \"at\" "
                                      f"({it['burst_at']} s); it is off by {-delta:+.3f} s")
            t += it["d"]
        cur, t = 0, 0.0
        for n, it in enumerate(items):
            t += it["d"]
            end = cur + it["nf"] if it.get("burst") else max(cur + 1, int(round(t * fps)))
            it.update(n=n, start=cur / fps, dur=(end - cur) / fps, frames=end - cur)
            it["end"] = end / fps
            cur = end
        self.items, self.total = items, cur / fps
        self.cuts = [it["start"] for it in items[1:]]

    # -- roles
    def tag(self):
        L = LIMITS
        items = self.items
        for it in items:
            c = it["c"]
            it["tag"] = why_tag(c)
            it["fx"] = [str(x) for x in as_list(c.get("fx"))] if it["kind"] == "clip" else []
            it["roles"] = set()
            try:
                it["nat"] = float(c.get("nat", 0) or 0) if it["kind"] == "clip" else 0.0
            except (TypeError, ValueError):
                it["nat"] = 0.0
        # end card: the sign-off black, a black tagged endcard:, and a black straight before the sign-off
        for k, it in enumerate(items):
            if it["kind"] == "black" and (it["c"].get("signoff") or it["tag"] == "endcard"):
                it["roles"].add("endcard")
        if items and items[-1]["kind"] == "clip" and items[-1]["tag"] == "endcard":
            items[-1]["roles"].add("endcard")       # Joe's own sign-off card, cut from one of his exports
        for k, it in enumerate(items[:-1]):
            if it["kind"] == "black" and "endcard" in items[k + 1]["roles"] and it["tag"] != "strobe":
                it["roles"].add("endcard")
        k = len(items)
        while k and "endcard" in items[k - 1]["roles"]:
            k -= 1
        self.body_end = items[k]["start"] if k < len(items) else self.total
        for it in items[:k]:
            it["roles"].discard("endcard")      # an "endcard" black in the middle of the film is just a black gap
        # strobe inserts and runs
        for it in items:
            if it["kind"] == "black" and "endcard" not in it["roles"]:
                if it["tag"] == "hole":
                    it["roles"].add("hole")
                elif it["tag"] == "strobe" or it["dur"] <= L["strobe_black_guess"] + self.hf:
                    it["roles"].add("strobe")
                else:
                    it["roles"].add("gap")
        runs, cur = [], []
        for it in items:
            if "strobe" in it["roles"]:
                if cur and it["start"] - cur[-1]["end"] > L["strobe_gap_max"] + self.hf:
                    runs.append(cur)
                    cur = []
                cur.append(it)
        if cur:
            runs.append(cur)
        self.strobe_runs = [{"inserts": r, "start": r[0]["start"], "end": r[-1]["end"], "fx": False} for r in runs]
        for r in self.strobe_runs:
            for it in items[r["inserts"][0]["n"]:r["inserts"][-1]["n"]]:
                if it["kind"] == "clip":
                    it["roles"].add("strobe-picture")
        for it in items:
            if "strobe" in it["fx"]:
                it["roles"].add("fx-strobe")
                self.strobe_runs.append({"inserts": [], "start": it["start"], "end": it["end"], "fx": True, "seg": it})
        # clips
        for k, it in enumerate(items):
            if it["kind"] != "clip":
                continue
            c, r = it["c"], it["roles"]
            if "endcard" in r:                  # Joe's own sign-off card: not a shot, a device or a spoken line
                continue
            look = c.get("look")
            if it.get("burst"):
                r.add("burst")
            if "flash" in it["fx"] or "invert" in it["fx"] or it["tag"] == "flash":
                r.add("flash")
            elif not it.get("burst") and look == "none" and it["dur"] <= L["flash_clip"][1] + self.hf:
                r.add("flash")
            if k and items[k - 1].get("flash_next") and not it.get("burst"):
                r.add("flash")
                it["flash_from_burst"] = items[k - 1]["idx"]
            if it["tag"] == "hold":
                r.add("hold")
            if c.get("ramp"):
                r.add("ramp")
            else:
                try:
                    sp = float(c.get("speed", 1))
                    sf = self.src_fps(c)
                    # a 60 fps clip played frame for frame in a 50 fps film (speed 50/60) is a conform, not slow motion.
                    # Only above rule 7's slow range: half speed of 50 fps footage in a film set to 25 fps also shows
                    # every frame once, and that IS the slow motion rule 7 counts
                    conform = sf and sf > self.fps and abs(sp - self.fps / sf) < 0.002 and sp > LIMITS["slow_speed"][1] + 1e-9
                    if sp < 1 and not conform:
                        r.add("slow")
                except (TypeError, ValueError):
                    pass
            if str(c.get("trans", "")).startswith(("whip", "zoom", "pack:")) or isinstance(c.get("trans"), dict) or it["tag"] == "whip":
                r.add("whip")                               # a zoom transition is counted with the whips: one such move a film
                # (so is a transition from the asset packs, a film burn or a light wipe laid over the cut)
            for k_ in ("overlay", "texture"):               # a pack overlay or film texture on this clip: rule 6's device
                if c.get(k_):
                    r.add("pack-" + k_)
                    for one in (c[k_] if isinstance(c[k_], list) else [c[k_]]):      # each different plate is a device of its own
                        r.add(f"pack-{k_}:" + pack_plate(one))
            if "bw" in it["fx"] or it["tag"] == "texture-bw":
                r.add("bw")
            if c.get("fit") == "pillar" or "cctv" in it["fx"] or "camcorder" in it["fx"] or it["tag"] == "texture-lofi":
                r.add("lofi")
            if c.get("fit") in ("fisheye", "fisheye-full"):
                r.add("fisheye")
            if it["nat"] > 0:
                r.add("spoken")
            if not r & {"burst", "flash", "strobe-picture", "hold", "ramp", "slow", "lofi", "fisheye"} \
                    and (it["tag"] == "burst" or it["dur"] <= L["burst_shot"][1] + self.hf):
                r.add("burst")
            if not r & {"burst", "flash", "strobe-picture", "hold", "ramp", "slow", "lofi", "fisheye"}:
                r.add("shot")           # an ordinary shot: the ones the section bands and the pace are judged on
        self.shots = [it for it in items if "shot" in it["roles"]]
        # burst runs
        self.burst_runs, cur = [], []
        for it in items:
            if "burst" in it["roles"]:
                cur.append(it)
            elif cur:
                self.burst_runs.append(cur)
                cur = []
        if cur:
            self.burst_runs.append(cur)

    # -- the song on the timeline
    def map_sections(self):
        m = self.edl.get("music") if isinstance(self.edl.get("music"), dict) else {}
        self.sections, self.drops, self.drop_src = [], [], None
        if self.sec_raw is not None:
            s = self.sec_raw
            if not isinstance(s, dict) or not isinstance(s.get("sections"), list):
                raise Bad(f"{self.sections_path}: not a sections.py result (no \"sections\" list)")
            if not m:
                self.notes.append("sections: the edit list has no \"music\"; track time is taken as timeline time")
            self.offset = num(m.get("at", 0) or 0, "music.at") - num(m.get("start", 0) or 0, "music.start")
            for x in s["sections"]:
                try:
                    a, b, lab = float(x["start"]) + self.offset, float(x["end"]) + self.offset, str(x["label"])
                except (KeyError, TypeError, ValueError):
                    raise Bad(f"{self.sections_path}: a section needs start, end and label")
                a, b = max(a, 0.0), min(b, self.total)
                if b - a > self.hf:
                    self.sections.append({"start": a, "end": b, "label": lab, "edge": a > self.hf})
            try:
                self.drops = [float(d) + self.offset for d in (s.get("drops") or [])]
            except (TypeError, ValueError):
                raise Bad(f"{self.sections_path}: \"drops\" must be a list of numbers")
            self.drops = [d for d in self.drops if self.hf < d < self.body_end - self.hf]
            self.drop_src = "sections"
            for w in s.get("warnings") or []:
                self.notes.append(f"sections.py warning: {w}")
        elif filter_until(m) is not None:
            key = "music.filter.until" if isinstance(m.get("filter"), dict) and m["filter"].get("until") is not None else "music.filter_until"
            d = num(filter_until(m), key)
            if 0 < d < self.total:
                self.drops, self.drop_src = [d], key
        self.zones = []
        for d in self.drops:
            z = next((x for x in self.sections if x["label"] == "drop" and abs(x["start"] - d) < 0.2), None)
            self.zones.append((d, z["end"] if z else d + LIMITS["drop_window"]))

    def seg_at(self, t):
        for it in self.items:
            if it["start"] - 1e-9 <= t < it["end"] - 1e-9:
                return it
        return self.items[-1]

    def near_drop(self, t, before, after):
        return any(d - before - self.hf <= t <= d + after + self.hf for d in self.drops)

    def need_song(self, cid, title, what):
        self.add(cid, title, "WARN", f"not checked: {what} needs the song's sections. Run scripts/sections.py on "
                 "the track and pass --sections")

    # -- rule 0: the edit itself
    def uses(self):
        """Every use of a source: (where, index, path, in, out, why). Burst, split and grid entries count."""
        out = []
        for it in self.items:
            c, w = it["c"], str(it["c"].get("why") or "")
            if "endcard" in it["roles"]:
                continue
            if it["kind"] == "clip":
                src = c.get("src")
                if not isinstance(src, str):
                    continue
                parent = self.edl["clips"][it["idx"]]
                if it.get("burst"):
                    w = str(parent.get("why") or "")
                try:
                    a = float(c.get("in", 0) or 0)
                    b = float(c["out"]) if "out" in c else a + it["dur"] * abs(float(c.get("speed", 1) or 1))
                except (TypeError, ValueError):
                    continue
                out.append((it, os.path.normpath(self.path(src)), a, b, w,
                            f"clips[{it['idx']}]" + (f".burst[{it['sub']}]" if it.get("burst") else "")))
            elif it["kind"] in ("split", "grid"):
                for j, x in enumerate(as_list(c.get(it["kind"]))):
                    if isinstance(x, dict) and isinstance(x.get("src"), str):
                        try:
                            a = float(x.get("in", 0) or 0)
                        except (TypeError, ValueError):
                            a = 0.0
                        out.append((it, os.path.normpath(self.path(x["src"])), a, a + it["dur"], w,
                                    f"clips[{it['idx']}].{it['kind']}[{j}]"))
        return out

    def r0(self):
        L = LIMITS
        e = self.edl
        cb = lambda w: w.strip().lower().startswith("callback:")
        # repeat
        us, offs = self.uses(), []
        for i in range(len(us)):
            for j in range(i + 1, len(us)):
                x, y = us[i], us[j]
                if x[1] != y[1] or cb(x[4]) or cb(y[4]) or (x[0]["idx"] == y[0]["idx"] and x[0]["kind"] != "clip"):
                    continue
                if x[0]["idx"] == y[0]["idx"] and not x[0].get("burst"):
                    continue
                if is_photo(x[1]):
                    note = f"the same photo as {x[5]} ({os.path.basename(x[1])})"
                else:
                    ov, sh = min(x[3], y[3]) - max(x[2], y[2]), min(x[3] - x[2], y[3] - y[2])
                    if sh <= 0 or ov <= L["repeat_overlap"] * sh + 1e-9:
                        continue
                    note = (f"the same {ov:.2f} s of {os.path.basename(x[1])} as {x[5]} "
                            f"({x[2]:.2f}-{x[3]:.2f} against {y[2]:.2f}-{y[3]:.2f})")
                offs.append(self.off(y[0], note + "; a planned repeat starts its why \"callback:\""))
        seen, uniq = set(), []
        for o in offs:
            if (o["clip"], o["t"]) not in seen:
                seen.add((o["clip"], o["t"]))
                uniq.append(o)
        self.add("0.repeat", "No shot used twice", "FAIL" if uniq else "PASS",
                 f"{len(us)} uses of {len({u[1] for u in us})} source file(s); {len(uniq)} repeat(s)"
                 + ("" if not uniq else ": the viewer sees the same picture again"), {"repeats": len(uniq)}, uniq)
        # why
        top = {}
        for it in self.items:
            if it["kind"] in ("clip", "split", "grid") and "endcard" not in it["roles"]:
                top.setdefault(it["idx"], it)
        short = [it for i, it in sorted(top.items())
                 if len(str(e["clips"][i].get("why") or "").replace(":", " ").split()) < L["why_words_min"]]
        self.add("0.why", "Every cut has a reason", "WARN" if short else "PASS",
                 f"{len(top)} shots, {len(short)} with a \"why\" under {L['why_words_min']} words"
                 + ("" if not short else ": a shot nobody can give a reason for is the first to cut"),
                 {"short": len(short)}, [self.off(it, repr(str(e["clips"][it["idx"]].get("why") or ""))[:60]) for it in short[:12]])
        drafts = [it for i, it in sorted(top.items()) if str(e["clips"][i].get("why") or "").lstrip().upper().startswith("DRAFT:")]
        if drafts:
            self.add("0.draft", "No placeholder left from draft.py", "WARN",
                     f"{len(drafts)} of {len(top)} shots still carry a \"DRAFT:\" why: draft.py placed them by rank and "
                     "arithmetic, nobody chose them. Look at each on the sheet, keep or swap it, and write the reason",
                     {"drafts": len(drafts)}, [self.off(it) for it in drafts[:40]])
        # length
        long_cut = str(e.get("_cut", e.get("cut", ""))).lower() == "long"
        lo, hi = L["social_len"]
        ok = long_cut or lo - self.hf <= self.total <= hi + self.hf
        self.add("0.length", "Length of a social cut", "PASS" if ok else "WARN",
                 f"{self.total:.2f} s" + (" (marked \"_cut\": \"long\", the site cut: not held to the social length)" if long_cut
                                          else f"; social cuts run {lo:g}-{hi:g} s" + ("" if ok else
                                          ". Cut it down, or mark the site cut with \"_cut\": \"long\"")),
                 {"total": round(self.total, 3), "long": long_cut})
        # selects
        if self.selects_raw is not None:
            self.r0_selects()

    def r0_selects(self):
        L, S = LIMITS, self.selects_raw
        rows = (S.get("moments") or S.get("photos") or []) if isinstance(S, dict) else []
        # a hand-made picks file (a recap's selects.json) carries the tool's rank as "sel_rank": read it as the rank
        num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
        rows = [dict(m, rank=m["sel_rank"]) if isinstance(m, dict) and not num(m.get("rank")) and num(m.get("sel_rank")) else m
                for m in rows]
        ranked = sorted((m for m in rows if isinstance(m, dict) and isinstance(m.get("rank"), (int, float))), key=lambda m: m["rank"])
        topn = ranked[:L["selects_top"]]
        if not topn:
            self.add("0.selects", "Screen time from the top selects", "WARN", "the --selects file holds no ranked moments or photos (no entry of its \"moments\" or \"photos\" has a "
                     "numeric \"rank\" or \"sel_rank\"): the share of the best picks is not reported")
            return
        key = lambda p: os.path.basename(str(p)).lower()
        from_top = on = 0.0
        used = set()
        for it, src, a, b, _, _ in self.uses():
            if it["start"] >= self.body_end:
                continue
            on += it["dur"]
            for m in topn:
                if key(m.get("src", "")) != key(src):
                    continue
                if "in" not in m or is_photo(src) or min(b, float(m.get("take_out", m["out"]))) - max(a, float(m.get("take_in", m["in"]))) > 0:
                    from_top += it["dur"]
                    used.add(m["rank"])
                    break
        self.r0_series(rows)
        share = from_top / on if on else 0.0
        self.add("0.selects", "Screen time from the top selects", "PASS",
                 f"{share * 100:.0f}% of the picture ({from_top:.1f} of {on:.1f} s) comes from the {len(topn)} top-ranked "
                 f"moments; {len(used)} of them are used. A number to read, not a rule: the ranking is unvalidated",
                 {"share": round(share, 3), "used": len(used), "top": len(topn)})

    def r0_series(self, rows):
        """Photos only: two shots up to two slots apart that selects.py put in one "series" (near-identical frames),
        or that were taken within two frames of each other and show a person in common. The viewer reads the second
        as the first again. Bursts are left out: a series run as a burst is the device."""
        key = lambda p: os.path.basename(str(p)).lower()
        ph = sorted((m for m in rows if isinstance(m, dict) and is_photo(str(m.get("src", "")))), key=lambda m: key(m["src"]))
        if not ph:
            return
        no = {key(m["src"]): k for k, m in enumerate(ph)}
        info = {key(m["src"]): m for m in ph}
        seq = [(it, key(src)) for it, src, _, _, _, _ in self.uses()
               if it["kind"] == "clip" and not it.get("burst") and key(src) in info and it["start"] < self.body_end]
        offs = []
        for i, (x, a) in enumerate(seq):
            for y, b in seq[i + 1:i + 3]:
                if a == b:
                    continue
                ser = [key(q) for q in info[a].get("series") or []]
                near = abs(no[a] - no[b]) <= 2 and set(info[a].get("people") or []) & set(info[b].get("people") or [])
                if b in ser or near:
                    offs.append(self.off(y, f"{os.path.basename(str(info[b]['src']))} so soon after {os.path.basename(str(info[a]['src']))}: "
                                            + ("one series of near-identical frames" if b in ser else
                                               "taken within two frames of it with a person in common") + "; look at both"))
        self.add("0.series", "No near-identical photos side by side", "WARN" if offs else "PASS",
                 f"{len(offs)} pair(s) of photos up to two slots apart that look like one moment shot twice"
                 + ("" if not offs else ": keep the better one, or run them as a burst"), {"pairs": len(offs)}, offs)

    def bar_lines(self):
        """Bar-one times on the timeline, from beats.py's "downbeats" or every fourth beat of sections.json."""
        off = getattr(self, "offset", None)
        if off is None:
            m = self.edl.get("music") if isinstance(self.edl.get("music"), dict) else {}
            try:
                off = float(m.get("at", 0) or 0) - float(m.get("start", 0) or 0)
            except (TypeError, ValueError):
                off = 0.0
        try:
            if isinstance(self.beats_raw, dict) and self.beats_raw.get("downbeats"):
                return [float(t) + off for t in self.beats_raw["downbeats"]], "beats.py"
            s = self.sec_raw if isinstance(self.sec_raw, dict) else {}
            beats = [float(t) for t in s.get("beats") or []]
            if len(beats) >= 8:
                g = float(s.get("downbeat_guess", beats[0]))
                k0 = min(range(len(beats)), key=lambda k: abs(beats[k] - g))
                return [t + off for k, t in enumerate(beats) if (k - k0) % 4 == 0], "sections.py (a guess at bar one)"
        except (TypeError, ValueError):
            pass
        return [], None

    def r1_end_bar(self):
        L = LIMITS
        m = self.edl.get("music") if isinstance(self.edl.get("music"), dict) else {}
        bars, src = self.bar_lines()
        if not m or m.get("guide") or not bars:
            return
        try:
            fade = float(m.get("fade_out", 0) or 0)
        except (TypeError, ValueError):
            fade = 0.0
        t = self.body_end
        near = min(bars, key=lambda b: abs(b - t))
        fr = abs(near - t) * self.fps
        ok = fr <= L["end_bar_frames"] + 0.5 or fade > 0
        self.add("1.end-bar", "The picture ends on a bar line", "PASS" if ok else "WARN",
                 f"the last picture ends at {t:.2f} s, {fr:.0f} frame(s) from the bar line at {near:.2f} s ({src})"
                 + (f"; the music fades out over {fade:g} s" if fade > 0 else "")
                 + ("" if ok else f": the track is cut mid-bar under the end card. End the picture on {near:.2f} s or give the "
                    "music a \"fade_out\""), {"end": round(t, 3), "bar": round(near, 3), "frames": round(fr, 1)},
                 [] if ok else [self.off(self.seg_at(max(t - self.hf * 2, 0)), "last picture")])

    def r2_licence(self, m):
        if not m or not isinstance(m.get("src"), str) or m.get("guide"):
            return
        lic = m.get("licence", m.get("_licence"))
        # a line that says the licence is missing is not a licence: "not on file", "unknown", "ask Joe", "to be confirmed"
        doubt = lic_doubt(lic) if lic else None
        if doubt:
            self.add("2.licence", "The track is cleared", "WARN",
                     f"music \"licence\": {lic!r} says the licence is not settled (\"{doubt}\"): the line is there, the "
                     "clearance is not. Ask Joe where the track comes from before a client use or any publication", {"doubt": doubt})
            return
        self.add("2.licence", "The track is cleared", "PASS" if lic else "WARN",
                 f"music \"licence\": {lic!r} (the line is present; nobody has verified it)" if lic else "the music has no \"licence\" (or \"_licence\") line: write "
                 "where the track comes from and why it can be used (Joe's own, a library he licenses, cleared by the "
                 "client), or mark a timing guide \"guide\": true. Never a ripped commercial song", {})

    def pack_tr(self):
        """([(item, flash runs, plate name)] for the pack transitions whose plate covers over 60% of the picture,
        [names of those that could not be looked at]). Read once."""
        if getattr(self, "_pack_tr", None) is None:
            ptr, unread, seen = [], [], set()
            for s in self.items:
                t_ = s["c"].get("trans") if s["kind"] == "clip" else None
                if (isinstance(t_, dict) or (isinstance(t_, str) and t_.startswith("pack:"))) and id(s["c"]) not in seen:
                    seen.add(id(s["c"]))
                    fl, nm = pack_flash(t_)
                    if fl is None:
                        unread.append(nm)
                    elif fl:
                        ptr.append((s, fl, nm))
            self._pack_tr = (ptr, unread)
        return self._pack_tr

    def r3_flicker(self):
        """Light/dark alternations a second, counted from what the edit list asks for (the picture is not read:
        qc.py --edl measures the rendered film). One alternation = the picture going dark or bright and back."""
        L = LIMITS
        ev = []                                                 # (time, clip index): one change of light each
        for it in self.items:
            r = it["roles"]
            if it["kind"] == "black" and ("strobe" in r or "hole" in r) and it["dur"] <= 0.5:
                ev += [(it["start"], it), (it["end"], it)]
            elif it["kind"] == "clip":
                if "flash" in r:
                    a = it["start"]
                    ev += [(a, it), (min(a + 0.12, it["end"]), it)]
                if "invert" in it["fx"] and "flash" not in r:
                    ev += [(it["start"], it), (it["end"], it)]
                if "fx-strobe" in r:
                    per = L["strobe_fx_period"]
                    try:
                        b = self.edl.get("beat")
                        per = float(b["period"]) / 2 if isinstance(b, dict) and float(b.get("period", 0)) > 0 else per
                    except (TypeError, ValueError, KeyError):
                        pass
                    per = max(per, 2 / self.fps)
                    k = 0
                    while it["start"] + k * per / 2 < it["end"] - 1e-9:
                        ev.append((it["start"] + k * per / 2, it))
                        k += 1
        for it, fl, _nm in self.pack_tr()[0]:               # a pack transition's covering frames: light on, light off
            for a_, b_, _c in fl:
                ev += [(it["start"] + a_, it), (it["start"] + b_ + 1 / self.fps, it)]
        ev.sort(key=lambda x: x[0])
        worst, at, who = 0.0, None, None
        for i, (t, it) in enumerate(ev):
            n = sum(1 for u, _ in ev[i:] if u < t + 1.0 - 1e-9)
            if n / 2 > worst:
                worst, at, who = n / 2, t, it
        ok = worst <= L["flicker_max"] + 1e-9
        self.add("3.flicker", "Flicker a viewer can stand", "PASS" if ok else "WARN",
                 (f"at most {worst:g} light/dark alternation(s) in any one second" + (f" (from {at:.2f} s)" if at is not None else "")
                  if ev else "no black insert, strobe, flash or invert")
                 + ("" if ok else f": over {L['flicker_max']} a second is the level photosensitivity guidance warns about. "
                    "Use fewer inserts or space them out; measure the rendered film with qc.py --edl"),
                 {"worst_per_s": round(worst, 2)}, [] if ok else [self.off(who, "the busiest second starts here")])

    # -- rule 1
    def r1(self):
        L, tol = LIMITS, LIMITS["band_tolerance"]
        shots = self.shots
        ds = [s["dur"] for s in shots]
        union = (min(b[0] for b in L["bands"].values()), max(b[1] for b in L["bands"].values()))
        bad = [s for s in shots if not self.inside(s["dur"], union, tol)]
        hard = [s for s in bad if "spoken" not in s["roles"]]
        nums = {"shots": len(ds), "min": round(min(ds), 3) if ds else None,
                "median": round(median(ds), 3) if ds else None, "max": round(max(ds), 3) if ds else None,
                "under_0.5": sum(d < 0.5 for d in ds), "0.5_to_1.5": sum(0.5 <= d <= 1.5 for d in ds),
                "1.5_to_3": sum(1.5 < d <= 3 for d in ds), "3_to_6": sum(3 < d <= 6 for d in ds),
                "over_6": sum(d > 6 for d in ds)}
        if not ds:
            self.add("1.shots", "Shot lengths, whole film", "WARN", "no ordinary shots to measure", nums)
        else:
            head = (f"{len(ds)} ordinary shots: min {nums['min']} s, median {nums['median']} s, max {nums['max']} s; "
                    f"under 0.5 s: {nums['under_0.5']}, 0.5-1.5: {nums['0.5_to_1.5']}, 1.5-3: {nums['1.5_to_3']}, "
                    f"3-6: {nums['3_to_6']}, over 6: {nums['over_6']}")
            if bad:
                head += f". {len(bad)} outside every band ({union[0]}-{union[1]} s)"
            self.add("1.shots", "Shot lengths, whole film", "FAIL" if hard else "WARN" if bad else "PASS", head, nums,
                     [self.off(s, "longer than any band; tag the why \"hold:\" if it is a hold" if s["dur"] > union[1]
                               else "shorter than any band" + ("; has nat (speech), so WARN only"
                                                               if "spoken" in s["roles"] else "")) for s in bad])
        self.find_slow()
        self.r1_sections()
        self.r1_bursts()
        self.r1_slow_passage()
        self.r1_end_bar()
        # rising pace: the slow passage is the film's one deliberate rest, so it is not part of the trend
        third = self.body_end / 3
        fast = [s for s in shots if s["n"] not in self.slow_ids]
        a = [s["dur"] for s in fast if s["start"] + s["dur"] / 2 < third]
        b = [s["dur"] for s in fast if 2 * third <= s["start"] + s["dur"] / 2 < self.body_end]
        nums = {"first_third_median": median(a), "last_third_median": median(b), "first_n": len(a), "last_n": len(b),
                "slow_passage_shots_left_out": len(self.slow_ids)}
        if not a or not b:
            self.add("1.pace", "Pace rises toward the end", "WARN", f"not enough ordinary shots to compare "
                     f"(first third {len(a)}, last third {len(b)})", nums)
        else:
            ma, mb = median(a), median(b)
            st = "PASS" if mb < ma - 1e-9 else "FAIL"
            self.add("1.pace", "Pace rises toward the end", st,
                     f"median shot {ma:.2f} s in the first third (0-{third:.1f} s, {len(a)} shots), {mb:.2f} s in the "
                     f"last third ({2 * third:.1f}-{self.body_end:.1f} s, {len(b)} shots)"
                     + (f"; the {len(self.slow_ids)} slow-passage shot(s) are left out" if self.slow_ids else "")
                     + ("" if st == "PASS" else ": the end is not faster than the start"), nums)
        # holds
        holds = [s for s in self.items if "hold" in s["roles"]]
        tot = sum(s["dur"] for s in holds)
        offs = [self.off(s, f"a hold is {L['hold'][0]:g}-{L['hold'][1]:g} s") for s in holds
                if not self.inside(s["dur"], L["hold"])]
        st = "FAIL" if (len(holds) > L["holds_max"] or offs or tot > self.total * L["holds_share_max"]) else "PASS"
        self.add("1.holds", "Holds", st, f"{len(holds)} hold(s) (cap {L['holds_max']}), {tot:.2f} s together = "
                 f"{100 * tot / self.total:.0f}% of the film (must stay under a third)",
                 {"holds": len(holds), "seconds": round(tot, 3)},
                 offs or ([self.off(s) for s in holds] if st == "FAIL" else []))
        # cuts on section starts
        if self.sec_raw is None:
            self.need_song("1.section-cuts", "A cut on every section start", "this")
        else:
            offs, ok, exempt, skipped, prev = [], 0, 0, 0, None
            for x in self.sections:
                if x["edge"] and x["start"] < self.body_end - self.hf:
                    if prev and prev["label"] == "drop":
                        skipped += 1        # the end of the drop window is a time limit, not a change in the song
                    elif any(abs(x["start"] - d) < 0.2 for d in self.drops):
                        pass                # a drop: judged, more strictly, by 1.drop-cut
                    else:
                        d = min((abs(c - x["start"]) for c in self.cuts), default=9e9)
                        seg = self.seg_at(x["start"])
                        if d <= L["section_cut_frames"] / self.fps + 1e-6:
                            ok += 1
                        elif seg["roles"] & {"hold", "spoken"}:
                            exempt += 1
                        else:
                            offs.append({"clip": seg["idx"], "t": round(x["start"], 3), "dur": round(seg["dur"], 3),
                                         "note": f"{x['label']} starts at {x['start']:.2f} s inside this clip; nearest "
                                                 f"cut is {d * self.fps:.0f} frames away"})
                prev = x
            self.add("1.section-cuts", "A cut on every section start", "FAIL" if offs else "PASS",
                     f"{ok} section start(s) have a cut within {L['section_cut_frames']} frames, {len(offs)} do not, "
                     f"{exempt} crossed by a hold or a clip with nat" +
                     (f", {skipped} end of a drop window not counted" if skipped else ""),
                     {"ok": ok, "missed": len(offs), "exempt": exempt}, offs)
        # a cut on each drop
        if not self.drops:
            if self.sec_raw is None:
                self.need_song("1.drop-cut", "A cut lands on each drop", "this")
            else:
                self.add("1.drop-cut", "A cut lands on each drop", "WARN", "sections.json has no drop inside the film: "
                         "use the strongest section change for rules 2 and 3 and check those by hand")
        else:
            offs, worst = [], "PASS"
            for d in self.drops:
                near = min(self.items, key=lambda s: abs(s["start"] - d))
                fr = abs(near["start"] - d) * self.fps
                st = "PASS" if fr <= L["drop_cut_frames"] + 0.01 else \
                    "WARN" if fr <= L["drop_cut_warn_frames"] + 0.01 else "FAIL"
                worst = max(worst, st, key=ORDER.get)
                if st != "PASS":
                    offs.append({"clip": near["idx"], "t": round(near["start"], 3), "dur": round(near["dur"], 3),
                                 "note": f"drop at {d:.3f} s; nearest cut is {fr:.1f} frames away "
                                         f"({near['start'] - d:+.3f} s)"})
            self.add("1.drop-cut", "A cut lands on each drop", worst,
                     f"drop(s) at {', '.join(f'{d:.3f}' for d in self.drops)} s (from {self.drop_src}); limit "
                     f"{L['drop_cut_frames']} frame, WARN up to {L['drop_cut_warn_frames']}",
                     {"drops": [round(d, 3) for d in self.drops]}, offs)

    def r1_sections(self):
        L, tol = LIMITS, LIMITS["band_tolerance"]
        if self.sec_raw is None:
            self.need_song("1.bands", "Shot length per section", "this")
            return
        worst, offs, parts = "PASS", [], []
        # the drop image of each drop
        images = {}
        for d in self.drops:
            near = min(self.items, key=lambda s: abs(s["start"] - d))
            if abs(near["start"] - d) <= 3 / self.fps and "flash" in near["roles"] \
                    and near["dur"] <= L["flash_clip"][1] + self.hf and near["n"] + 1 < len(self.items):
                near = self.items[near["n"] + 1]
            if abs(near["start"] - d) <= 0.2 + self.hf:
                images[near["n"]] = d
        if self.drops and images:
            self.hard_image = self.items[min(images)]
        for n, d in images.items():
            s = self.items[n]
            if "shot" in s["roles"] and not self.inside(s["dur"], L["drop_image"], tol):
                worst = "FAIL"
                offs.append(self.off(s, f"drop image holds {L['drop_image'][0]}-{L['drop_image'][1]} s"))
        for x in self.sections:
            if x["start"] >= self.body_end - self.hf:
                continue
            lab = x["label"]
            band = L["bands"].get("groove" if lab == "drop" else lab)
            inside = [s for s in self.shots if x["start"] <= s["start"] + s["dur"] / 2 < x["end"]]
            if lab == "drop":
                inside = [s for s in inside if s["n"] not in images]
            n_slow = 0
            n_slow = sum(s["n"] in self.slow_ids for s in inside)   # the slow passage sits in the groove or after it
            inside = [s for s in inside if s["n"] not in self.slow_ids]   # when the song has no breakdown: 1.slow-passage judges it
            name = f"{lab} {x['start']:.1f}-{x['end']:.1f}"
            if n_slow:
                name += f" ({n_slow} slow-passage shot{'s' if n_slow > 1 else ''} not counted)"
            if band is None:
                parts.append(f"{name}: unknown label, not checked")
                worst = max(worst, "WARN", key=ORDER.get)
                continue
            if not inside:
                parts.append(f"{name}: no ordinary shots")
                continue
            bad = [s for s in inside if not self.inside(s["dur"], band, tol)]
            hard = [s for s in bad if "spoken" not in s["roles"]]
            st = "PASS" if not bad else ("FAIL" if len(hard) > L["band_warn_share"] * len(inside) else "WARN")
            med = median([s["dur"] for s in inside])
            txt = f"{name}: {len(inside)} shots, median {med:.2f} s, band {band[0]:g}-{band[1]:g}"
            if bad:
                txt += f", {len(bad)} out"
            for s in bad:
                offs.append(self.off(s, f"{lab} band {band[0]:g}-{band[1]:g} s"
                                     + ("; has nat (speech), so WARN only" if "spoken" in s["roles"] else "")))
            if lab == "groove" and len(inside) >= 3 and not self.inside(med, L["groove_median"], tol):
                st = "FAIL"
                txt += f", median outside {L['groove_median'][0]}-{L['groove_median'][1]}"
            if lab == "build":
                for p, q in zip(inside, inside[1:]):
                    if q["dur"] > p["dur"] + 1 / self.fps + 1e-9:
                        st = max(st, "FAIL" if "spoken" not in q["roles"] else "WARN", key=ORDER.get)
                        offs.append(self.off(q, f"build: longer than the shot before ({p['dur']:.2f} s)"))
            parts.append(txt + f" [{st}]")
            worst = max(worst, st, key=ORDER.get)
        self.add("1.bands", "Shot length per section", worst,
                 "; ".join(parts) + f". Tolerance {int(tol * 100)}% of the band; up to "
                 f"{int(L['band_warn_share'] * 100)}% of a section's shots out = WARN", {}, offs)

    def r1_bursts(self):
        L = LIMITS
        runs = self.burst_runs
        offs, st = [], "PASS"
        for r in runs:
            tot = r[-1]["end"] - r[0]["start"]
            if tot > L["burst_run_max"] + self.hf:
                st = "FAIL"
                offs.append(self.off(r[0], f"burst run of {len(r)} shots lasts {tot:.2f} s (max "
                                           f"{L['burst_run_max']} s)"))
            for s in r:
                if not self.inside(s["dur"], L["burst_shot"]):
                    st = "FAIL"
                    offs.append(self.off(s, f"burst shot must be {L['burst_shot'][0]}-{L['burst_shot'][1]} s"))
        detail = f"{len(runs)} burst run(s)" + ("" if not runs else " at " + ", ".join(
            f"{r[0]['start']:.2f} s ({len(r)} shot{'s' if len(r) > 1 else ''}, {r[-1]['end'] - r[0]['start']:.2f} s)"
            for r in runs))
        if runs and not self.drops:
            st = max(st, "WARN", key=ORDER.get)
            detail += ". No drop time known, so it cannot be checked that each starts in a drop window"
            if len(runs) > 1:
                detail += "; more than one run needs more than one drop"
        elif runs:
            used = {}
            for r in runs:
                z = next((k for k, (a, b) in enumerate(self.zones)
                          if a - self.hf <= r[0]["start"] <= b + self.hf), None)
                if z is None:
                    st = "FAIL"
                    offs.append(self.off(r[0], "burst outside a drop window (" + ", ".join(
                        f"{a:.2f}-{b:.2f}" for a, b in self.zones) + " s)"))
                else:
                    used[z] = used.get(z, 0) + 1
                    if used[z] > 1:
                        st = "FAIL"
                        offs.append(self.off(r[0], "second burst run on the same drop"))
            detail += f"; one run allowed per drop, {len(self.drops)} drop(s)"
        self.add("1.bursts", "Bursts only after a drop", st, detail, {"runs": len(runs)}, offs)

    def slow_runs(self, shots):
        """Runs of two or more ordinary 2-6 s shots that follow each other on the timeline (devices between them
        do not break a run, another ordinary shot does)."""
        band, runs, cur = LIMITS["slow_passage_shot"], [], []
        for s in shots:
            if self.inside(s["dur"], band):
                cur.append(s)
            else:
                runs.append(cur)
                cur = []
        runs.append(cur)
        return [r for r in runs if len(r) >= LIMITS["slow_passage_min_shots"]]

    def find_slow(self):
        """Decide what the film's slow passage is, before the bands and the pace are judged (both leave it out).
        Sets self.slow_ids (shot numbers) and self.slow_verdict = (status, detail, numbers, offenders)."""
        L = LIMITS
        band = L["slow_passage_shot"]
        short = self.body_end < L["slow_single_under"]
        self.slow_ids = set()

        def where(r):
            return f"{r[0]['start']:.2f}-{r[-1]['end']:.2f} s ({len(r)} shot{'s' if len(r) > 1 else ''})"

        def last_note(r):
            later = [s for s in self.shots if s["start"] >= r[-1]["end"] - 1e-9]
            return ("" if not later else f". SKILL.md's shape puts the quiet beat last, before the end card: "
                    f"{len(later)} ordinary shot(s) follow it here")

        def keep(r):
            self.slow_ids = {s["n"] for s in r}

        # A slowed clip (speed below 1) is not an ordinary shot, but 2-6 s of it on screen is a quiet beat all the
        # same: it stands in as the slow passage when no ordinary shot does.
        # Rule 7 caps a slowed clip at slow_len (4 s), so the stand-in is 2-4 s: one rule must not pass what the
        # other fails.
        slowed = [s for s in self.items if "slow" in s["roles"] and self.inside(s["dur"], (band[0], min(band[1], L["slow_len"][1])))
                  and s["start"] < self.body_end]

        def slowed_note(s):
            return (f"the slowed clip at {s['start']:.2f}-{s['end']:.2f} s (clips[{s['idx']}], "
                    f"{float(s['c'].get('speed', 1)):g}x, {s['dur']:.2f} s on screen) is the slow passage")

        if self.sec_raw is None:
            runs = self.slow_runs(self.shots)
            lone = [s for s in self.shots if self.inside(s["dur"], band)]
            if not runs and not lone and slowed:
                keep(slowed[-1:])
                self.slow_verdict = ("PASS", "no ordinary 2-6 s shot; " + slowed_note(slowed[-1])
                                     + ". Without --sections it cannot be placed against the song", {"runs": 0,
                                     "slowed": 1}, [])
                return
            if not runs and lone:
                self.slow_verdict = ("WARN", f"no run of two or more 2-6 s shots; {len(lone)} single shot(s) that "
                                     "long. One is enough inside a breakdown, or in a film under "
                                     f"{L['slow_single_under']:g} s: pass --sections to tell", {"runs": 0},
                                     [self.off(s) for s in lone])
            elif not runs:
                self.slow_verdict = ("FAIL", "no 2-6 s shot anywhere in the film", {"runs": 0}, [])
            elif len(runs) == 1:
                self.slow_verdict = ("PASS", f"one run of 2-6 s shots at {where(runs[0])}. Without --sections it "
                                     "cannot be told from an intro or outro", {"runs": 1}, [])
            else:
                self.slow_verdict = ("WARN", f"{len(runs)} runs of 2-6 s shots at " + ", ".join(where(r) for r in runs)
                                     + ". Intro and outro shots may be this long: pass --sections to tell them apart",
                                     {"runs": len(runs)}, [self.off(r[0]) for r in runs])
            return
        loud = [x for x in self.sections if x["label"] in ("groove", "drop") and x["start"] < self.body_end]
        brk = [x for x in self.sections if x["label"] == "breakdown" and x["start"] < self.body_end]
        first = min((x["start"] for x in loud), default=None)

        def in_secs(s, secs):
            m = s["start"] + s["dur"] / 2
            return any(x["start"] <= m < x["end"] for x in secs)
        gshots = [] if first is None else [s for s in self.shots if in_secs(s, loud)]
        if not brk and first is not None and not [s for s in gshots if self.inside(s["dur"], band)] \
                and not [s for s in slowed if in_secs(s, loud)]:
            # No breakdown and no quiet shot inside a loud section: the quiet beat may sit in ANY section from the
            # first groove to the end card (an outro under the last shots is where SKILL.md's shape puts it)
            gshots = [s for s in self.shots if s["start"] + s["dur"] / 2 >= first - self.hf and s["start"] < self.body_end]
            loud = [{"start": first - self.hf, "end": self.body_end}]
        gruns = self.slow_runs(gshots)
        if brk:
            big = max(brk, key=lambda x: x["end"] - x["start"])
            has = [s for s in self.shots if in_secs(s, [big]) and self.inside(s["dur"], band)]
            hold = [s for s in self.items if "hold" in s["roles"] and in_secs(s, [big])]
            st, det, offs = "PASS", f"the longest breakdown ({big['start']:.1f}-{big['end']:.1f} s) is the slow passage", []
            keep(has)
            sl = [s for s in slowed if in_secs(s, [big])]
            if not has and not hold and sl:
                keep(sl[-1:])
                det += "; " + slowed_note(sl[-1])
            elif not has and not hold:
                st, det = "FAIL", det + " but holds no 2-6 s shot (ordinary or slowed)"
            if gruns:
                st = "FAIL"
                det += f"; {len(gruns)} more slow run(s) in the groove at " + ", ".join(where(r) for r in gruns)
                offs = [self.off(r[0], "second slow passage") for r in gruns]
            self.slow_verdict = (st, det, {"breakdowns": len(brk), "groove_runs": len(gruns)}, offs)
        elif first is None:
            self.slow_verdict = ("WARN", "the song has no groove or breakdown section inside the film: cut by energy "
                                 "and judge the slow passage by hand", {}, [])
        elif len(gruns) == 1:
            keep(gruns[0])
            self.slow_verdict = ("PASS", "no breakdown in the song; one run of 2-6 s shots after the first groove at "
                                 f"{where(gruns[0])}" + last_note(gruns[0]), {"groove_runs": 1}, [])
        else:
            lone = [s for s in gshots if self.inside(s["dur"], band)]
            if not gruns and short and len(lone) == 1:
                keep(lone)
                self.slow_verdict = ("PASS", f"no breakdown in the song; one quiet 2-6 s shot at {where(lone)} (a film "
                                     f"under {L['slow_single_under']:g} s needs only one)" + last_note(lone),
                                     {"groove_runs": 0, "single": 1}, [])
            elif not gruns and short and len(lone) > 1:
                self.slow_verdict = ("FAIL", f"no breakdown in the song; {len(lone)} separate 2-6 s shots in the groove: "
                                     "keep one quiet beat (or put two together as one run)", {"groove_runs": 0},
                                     [self.off(s, "slow shot") for s in lone])
            elif not gruns and not lone and [s for s in slowed if in_secs(s, loud)]:
                sl = [s for s in slowed if in_secs(s, loud)]
                keep(sl[-1:])
                self.slow_verdict = ("PASS", "no breakdown in the song; " + slowed_note(sl[-1]) + last_note(sl[-1:]),
                                     {"groove_runs": 0, "single": 1, "slowed": 1}, [])
            else:
                seen = [s for s in self.items if "slow" in s["roles"] and s["start"] < self.body_end]
                self.slow_verdict = ("FAIL", "no breakdown in the song; " + (
                    ("and no 2-6 s shot (ordinary or slowed) after the first groove (one is enough in a film under "
                     f"{L['slow_single_under']:g} s)" if short else
                     "and no run of two or more 2-6 s shots after the first groove") if not gruns else
                    f"{len(gruns)} runs of 2-6 s shots in the groove at " + ", ".join(where(r) for r in gruns))
                    + ("" if gruns or not seen else "; slowed clip(s) seen but not counted (under 2 s or over 6 s on "
                       "screen, or outside the groove): " + ", ".join(f"clips[{s['idx']}] {s['dur']:.2f} s" for s in seen)),
                    {"groove_runs": len(gruns)}, [self.off(r[0], "slow run") for r in gruns])

    def r1_slow_passage(self):
        st, det, nums, offs = self.slow_verdict
        self.add("1.slow-passage", "Exactly one slow passage", st, det, nums, offs)

    # -- rule 2
    def src_fps(self, c):
        try:
            return probe_fps(self.path(str(c.get("src", ""))))
        except (TypeError, ValueError):
            return None

    def r2_track(self, m):
        """The track must reach the end of the film: a track that stops under the end card is heard as a mistake."""
        title = "The track covers the film"
        if not m or not isinstance(m.get("src"), str):
            return
        dur = None
        p = self.path(m["src"])
        if os.path.isfile(p):
            try:
                out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p],
                                     capture_output=True, text=True, timeout=30).stdout.strip()
                dur = float(out)
            except (OSError, ValueError, subprocess.SubprocessError):
                dur = None
        if dur is None and isinstance(self.sec_raw, dict):
            try:
                dur = float(self.sec_raw.get("duration"))
            except (TypeError, ValueError):
                dur = None
        if dur is None:
            self.add("2.track", title, "WARN", "the track's length could not be read (file not found here)")
            return
        end = num(m.get("at", 0) or 0, "music.at") + dur - num(m.get("start", 0) or 0, "music.start")
        nums = {"music_end": round(end, 3), "film_end": round(self.total, 3), "end_card_from": round(self.body_end, 3)}
        if end >= self.total - 0.1:
            self.add("2.track", title, "PASS", f"music runs to {min(end, self.total):.2f} s, the film to {self.total:.2f} s", nums)
        else:
            st = "FAIL" if end < self.body_end - 0.1 else "WARN"
            self.add("2.track", title, st, f"music ends at {end:.2f} s, {self.total - end:.2f} s before the film does "
                     f"({self.total:.2f} s; end card from {self.body_end:.2f} s)"
                     + (": picture runs on without the track" if st == "FAIL" else
                        ": it stops under the end card. Use a longer track, a lower \"start\", or a shorter card"), nums)

    def r2_hook(self):
        """The film opens on a person or a gag: a first shot with a face box, or one whose why says "hook:"."""
        it = self.items[0]
        c = self.edl["clips"][it["idx"]]
        why = str(c.get("why") or "").strip()
        face = isinstance(it["c"].get("face"), (list, tuple)) or bool(it["c"].get("faces"))
        hook = why.lower().startswith("hook:")
        ok = it["kind"] in ("clip", "split", "grid") and (face or hook)
        self.add("2.hook", "Opens on a person or a gag", "PASS" if ok else "WARN",
                 (f"clips[0] has {'a face box' if face else 'no face box'}" + (" and a \"hook:\" why" if hook else ""))
                 if it["kind"] == "clip" else f"the film opens on a {it['kind']}"
                 + ("" if ok else ". Open on a top-ranked moment with a readable face and give it the \"face\" box, or, when "
                    "the opening is a gag or a thing, start its why \"hook:\" and say what stops the thumb"),
                 {"face": bool(face), "hook": bool(hook)}, [] if ok else [self.off(it, why[:60])])

    def r2(self):
        L = LIMITS
        m = self.edl.get("music") if isinstance(self.edl.get("music"), dict) else {}
        self.r2_track(m)
        self.r2_licence(m)
        self.r2_hook()
        if not self.drops:
            if self.sec_raw is None:
                self.need_song("2.setup", "Setup before the drop", "this")
            else:
                self.add("2.setup", "Setup before the drop", "WARN", "no drop inside the film: check by hand against "
                         "the strongest section change")
            return
        d = self.drops[0]
        hold = any("hold" in s["roles"] and s["start"] < d for s in self.items)
        top = L["setup_max_with_hold"] if hold else L["setup"][1]
        st, offs, bits = "PASS", [], [f"first drop at {d:.2f} s; setup must be {L['setup'][0]:g}-{top:g} s"
                                      + (" (it has a hold)" if hold else "")]
        if not (L["setup"][0] - self.hf <= d <= top + self.hf):
            st = "FAIL"
            bits.append("too long" if d > top else "too short")
        # the first hard image
        img = self.hard_image
        if img is None:
            near = min(self.items, key=lambda s: abs(s["start"] - d))
            if "flash" in near["roles"] and near["dur"] <= L["flash_clip"][1] + self.hf \
                    and near["n"] + 1 < len(self.items):
                near = self.items[near["n"] + 1]
            img = near
        if abs(img["start"] - d) <= L["drop_cut_warn_frames"] / self.fps + 0.13:
            badimg = []
            if img["kind"] != "clip":
                badimg.append(f"a {img['kind']}, not a clip")
            elif img["roles"] & {"burst", "lofi", "fisheye", "strobe-picture", "slow", "ramp"}:
                badimg.append("a device (" + ", ".join(sorted(img["roles"] & {"burst", "lofi", "fisheye",
                                                                                 "strobe-picture", "slow", "ramp"})) + ")")
            if img["nat"] > 0:
                badimg.append(f"nat {img['nat']:g}, must be 0")
            if badimg:
                st = "FAIL"
                offs.append(self.off(img, "the image on the drop is " + "; ".join(badimg)))
        # what plays before the drop
        early = [x for x in self.sfx if x["at"] < d - 0.05]
        if len(early) > 1:
            st = "FAIL"
            bits.append(f"{len(early)} sound effects before the drop (one riser allowed)")
        ramps = [s for s in self.items if "ramp" in s["roles"] and s["start"] < d - self.hf]
        for s in ramps:
            if abs(s["end"] - d) > 2 / self.fps + 1e-6:
                st = "FAIL"
                offs.append(self.off(s, f"a ramp before the drop must end on it (ends {s['end']:.2f} s)"))
        if len(ramps) > 1:
            st = "FAIL"
            bits.append(f"{len(ramps)} ramps before the drop (one allowed)")
        # how the film opens
        fu = filter_until(m)
        opens = []
        if self.items[0]["nat"] > 0:
            opens.append("natural sound on the first clip")
        if fu is not None:
            opens.append(f"music filtered until {fu} s")
            try:
                if not any(abs(float(fu) - x) <= 0.1 for x in self.drops):
                    st = max(st, "WARN", key=ORDER.get)
                    bits.append(f"the music's filter ends at {fu} s, which is not on a drop")
            except (TypeError, ValueError):
                pass
        try:
            if float(m.get("at", 0) or 0) > self.hf:
                opens.append(f"music held back until {m['at']} s")
        except (TypeError, ValueError):
            pass
        lab0 = self.sections[0]["label"] if self.sections else None
        if not opens and lab0 in ("groove", "drop"):
            st = max(st, "WARN", key=ORDER.get)
            bits.append(f"the film opens on full music (track section at 0 s is \"{lab0}\", no nat on the first clip, "
                        "no filter): the drop has nothing to land against")
        elif not opens:
            bits.append("opens on the track's own quiet start" if lab0 else "no nat, filter or delayed music at the "
                        "start: check by ear that the opening is quieter than the drop")
        else:
            bits.append("opens on " + " and ".join(opens))
        self.add("2.setup", "Setup before the drop", st, "; ".join(bits), {"drop": round(d, 3)}, offs)

    # -- rule 3
    def r3(self):
        L = LIMITS
        items = self.items
        self.r3_flicker()
        flashes = [s for s in items if "flash" in s["roles"]]

        def fnote(s):
            if "flash_from_burst" in s:
                return f"white pop added by the burst at clips[{s['flash_from_burst']}] (it has \"flash\": true; drop that or the other flash)"
            return "fx " + "+".join(x for x in s["fx"] if x in ("flash", "invert")) if set(s["fx"]) & {"flash", "invert"} \
                else "flash clip"
        # the end card's white pop is a flash too: counted when the card asks for it ("signoff_in": "pop"). Left on
        # "auto" the renderer fades the card up whenever the film already has a flash, so auto never breaks the cap
        cards = [s for s in items if s["kind"] == "black" and s["c"].get("signoff")]
        pops = [s for s in cards if s["c"].get("signoff_in") == "pop"]
        maybe = [s for s in cards if s["c"].get("signoff_in", "auto") == "auto"] if not flashes and not self.edl.get("flash") else []
        # A pack transition whose plate covers over 60% of the picture is a flash to the eye, whatever its name: it
        # is counted, and one that does so more than once inside a second breaks the cap by itself. Read from the
        # plate (scripts/packs.py probe); without the pack table it cannot be looked at and is said so
        ptr, unread = self.pack_tr()
        many = [(s, fl, nm) for s, fl, nm in ptr if len(fl) > 1 and any(b[0] - a[1] < 1.0 for a, b in zip(fl, fl[1:]))]
        st = "FAIL" if len(flashes) + len(pops) + len(ptr) > L["flash_max"] or many else "PASS"
        offs = [self.off(s, fnote(s)) for s in flashes] if st == "FAIL" else []
        if st == "FAIL":
            offs += [self.off(s, f"pack transition \"{nm}\": its plate covers over 60% of the picture ({max(r_[2] for r_ in fl) * 100:.0f}%)"
                              + (f", {len(fl)} times" if len(fl) > 1 else "") + ": a flash") for s, fl, nm in ptr]
        if st == "FAIL":
            offs += [self.off(s, "the end card opens on a white pop (\"signoff_in\": \"pop\"): a flash; \"fade\" takes it off") for s in pops]
        for s in flashes:
            if not set(s["fx"]) & {"flash", "invert"} and "flash_from_burst" not in s:
                if not self.inside(s["dur"], L["flash_clip"]):
                    st = "FAIL"
                    offs.append(self.off(s, f"a flash clip is {L['flash_clip'][0]}-{L['flash_clip'][1]} s"))
                elif s["c"].get("look") != "none":
                    st = max(st, "WARN", key=ORDER.get)
                    offs.append(self.off(s, "a flash clip needs \"look\": \"none\""))
        self.add("3.flash", "Flashes", st, f"{len(flashes) + len(pops) + len(ptr)} flash(es) (cap {L['flash_max']})"
                 + ("" if not flashes else " at " + ", ".join(f"{s['start']:.2f} s" for s in flashes))
                 + ("" if not ptr else "; pack transition(s) that cover over 60% of the picture: "
                    + ", ".join(f"\"{nm}\" at {s['start']:.2f} s" + (f" ({len(fl)} bursts)" if len(fl) > 1 else "") for s, fl, nm in ptr)
                    + " (the plate as it is; the renderer's black cap may turn it down: read its warnings)")
                 + ("" if not unread else "; pack transition(s) not looked at (no pack table here): " + ", ".join(unread))
                 + ("" if not pops else f"{', and' if flashes else ':'} the end card's white pop at "
                    + ", ".join(f"{s['start']:.2f} s" for s in pops) + " (\"signoff_in\": \"pop\")")
                 + ("" if not maybe else "; the end card is on \"signoff_in\": \"auto\" and the film has no other flash, so it may "
                    "open on a white pop after a loud, bright ending: that pop is then the film's one flash (render.py --check says which)"),
                 {"flashes": len(flashes) + len(pops) + len(ptr), "card_pops": len(pops), "pack_flashes": len(ptr),
                  "pack_unread": len(unread)}, offs)
        # strobe
        runs = self.strobe_runs
        st, offs = ("FAIL" if len(runs) > L["strobe_runs_max"] else "PASS"), []
        for r in runs:
            ins = r["inserts"]
            if len(runs) > L["strobe_runs_max"]:
                offs.append(self.off(r["seg"] if r["fx"] else ins[0], "fx strobe" if r["fx"]
                                     else f"strobe run of {len(ins)} black insert(s)"))
            if len(ins) > L["strobe_inserts_max"]:
                st = "FAIL"
                offs.append(self.off(ins[0], f"{len(ins)} black inserts in the run (max {L['strobe_inserts_max']})"))
            for s in ins:
                if not self.inside(s["dur"], L["strobe_black"]):
                    st = "FAIL"
                    offs.append(self.off(s, f"black insert must be {L['strobe_black'][0]}-{L['strobe_black'][1]} s"))
            if ins:
                for s in items[ins[0]["n"]:ins[-1]["n"]]:
                    if "strobe-picture" in s["roles"] and not self.inside(s["dur"], L["strobe_picture"]):
                        st = "FAIL"
                        offs.append(self.off(s, f"picture between black inserts must be {L['strobe_picture'][0]}-"
                                                f"{L['strobe_picture'][1]} s"))
        gaps = [s for s in items if "gap" in s["roles"]]
        for s in gaps:
            st = max(st, "WARN", key=ORDER.get)
            offs.append(self.off(s, "black gap that is neither a strobe insert, a pre-drop hole (why \"hole:\", up to "
                                    f"{L['hole_max']:g} s, ending on the drop) nor the end card"))
        # the pre-drop hole: one black gap of up to 0.3 s that ends on a drop, with the music muted under it
        holes = [s for s in items if "hole" in s["roles"]]
        mutes = []
        m = self.edl.get("music") if isinstance(self.edl.get("music"), dict) else {}
        for mm in (m.get("mute") or []):
            try:
                mutes.append((float(mm[0]), float(mm[1])))
            except (TypeError, ValueError, IndexError):
                pass
        for k, s in enumerate(holes):
            if k:
                st = "FAIL"
                offs.append(self.off(s, "second hole: one per film"))
            if s["dur"] > L["hole_max"] + self.hf:
                st = "FAIL"
                offs.append(self.off(s, f"a hole is at most {L['hole_max']:g} s of black"))
            if self.drops and not any(abs(s["end"] - d) <= 2 / self.fps + 1e-6 for d in self.drops):
                st = "FAIL"
                offs.append(self.off(s, f"a hole must end on a drop (ends {s['end']:.2f} s; drops at "
                                        + ", ".join(f"{d:.2f}" for d in self.drops) + " s)"))
            elif not self.drops:
                st = max(st, "WARN", key=ORDER.get)
                offs.append(self.off(s, "hole: no drop known, so its place is not checked"))
            if m.get("src") and not any(a <= s["start"] + 0.06 and b >= s["end"] - 0.06 for a, b in mutes):
                st = max(st, "WARN", key=ORDER.get)
                offs.append(self.off(s, "the music plays through this hole: add \"mute\": "
                                        f"[[{s['start']:.2f}, {s['end'] - 0.01:.2f}]] to \"music\" for a silent one"))
        self.add("3.strobe", "Black-frame strobe runs", st,
                 f"{len(runs)} strobe run(s) (cap {L['strobe_runs_max']})" + ("" if not runs else ": " + ", ".join(
                     ("fx strobe" if r["fx"] else f"{len(r['inserts'])} black insert(s)") + f" at {r['start']:.2f} s"
                     for r in runs)) + (f"; {len(holes)} pre-drop hole(s)" if holes else "")
                 + (f"; {len(gaps)} other black gap(s)" if gaps else ""),
                 {"runs": len(runs), "inserts": sum(len(r["inserts"]) for r in runs), "other_black_gaps": len(gaps),
                  "holes": len(holes)},
                 offs)
        # whip
        whips = [s for s in items if "whip" in s["roles"]]
        self.add("3.whip", "Whip transitions", "FAIL" if len(whips) > L["whip_max"] else "PASS",
                 f"{len(whips)} whip(s) (cap {L['whip_max']}; a zoom transition counts as one)" + ("" if not whips else " at " + ", ".join(
                     f"{s['start']:.2f} s" for s in whips)), {"whips": len(whips)},
                 [self.off(s, "whip") for s in whips] if len(whips) > L["whip_max"] else [])
        # ramps
        ramps = [s for s in items if "ramp" in s["roles"]]
        st, offs = ("FAIL" if len(ramps) > L["ramp_max"] else "PASS"), []
        for s in ramps:
            sp = [v for _, v in ramp_points(s["c"], f"clips[{s['idx']}]")]
            note = f"ramp, speeds {min(sp):g}x to {max(sp):g}x"
            if not s["c"].get("ease"):
                st = max(st, "WARN", key=ORDER.get)
                offs.append(self.off(s, note + "; needs \"ease\": true"))
            elif len(ramps) > L["ramp_max"]:
                offs.append(self.off(s, note))
        self.add("3.ramps", "Speed ramps", st, f"{len(ramps)} ramp(s) (cap {L['ramp_max']})"
                 + ("" if not ramps else " at " + ", ".join(f"{s['start']:.2f} s" for s in ramps)),
                 {"ramps": len(ramps)}, offs)
        # placement
        placed = [(s, "flash", s["start"]) for s in flashes] + [(s, "whip", s["start"]) for s in whips] + \
                 [(r["seg"] if r["fx"] else r["inserts"][0], "strobe", r["start"]) for r in runs]
        if not placed and not ramps:
            self.add("3.placement", "Effects sit at the drop", "PASS", "no flash, strobe, whip or ramp to place")
        elif not self.drops:
            self.add("3.placement", "Effects sit at the drop", "WARN", f"{len(placed) + len(ramps)} effect(s) but no "
                     "drop time known (pass --sections): cannot check they fall from the drop to "
                     f"{L['fx_after_drop']:g} s after", {}, [self.off(s, k) for s, k, _ in placed]
                     + [self.off(s, "ramp") for s in ramps])
        else:
            offs = [self.off(s, f"{k} at {t:.2f} s is outside drop to drop+{L['fx_after_drop']:g} s")
                    for s, k, t in placed if not self.near_drop(t, 0, L["fx_after_drop"])]
            offs += [self.off(s, f"ramp starts outside drop-{L['ramp_before_drop']:g} s to drop+"
                                 f"{L['fx_after_drop']:g} s") for s in ramps
                     if not self.near_drop(s["start"], L["ramp_before_drop"], L["fx_after_drop"])]
            self.add("3.placement", "Effects sit at the drop", "FAIL" if offs else "PASS",
                     f"{len(placed) + len(ramps)} effect(s), {len(offs)} away from a drop (drops at "
                     + ", ".join(f"{d:.2f}" for d in self.drops) + " s)", {"misplaced": len(offs)}, offs)
        # say-so effects
        say = []
        for s in items:
            c = s["c"]
            if s["kind"] != "clip":
                continue
            got = [f for f in ("shake",) if f in s["fx"]] + [k for k in ("punch", "reverse", "freeze") if c.get(k)] \
                + (["dissolve"] if c.get("trans") == "dissolve" else [])
            if got:
                say.append(self.off(s, ", ".join(got)))
        self.add("3.say-so", "Effects that need Joe's say-so", "WARN" if say else "PASS",
                 f"{len(say)} clip(s) use shake, punch, reverse, freeze or dissolve" +
                 (": allowed only if Joe asked for them" if say else ""), {"clips": len(say)}, say)
        # photo punches: a jump in on a still is the photo film's hit, so it is capped and sits at a drop
        pun = []
        for s in items:
            mv = s["c"].get("move") if s["kind"] == "clip" else None
            mv = {"type": mv} if isinstance(mv, str) else mv
            if isinstance(mv, dict) and mv.get("type") == "punch":
                at = mv.get("at", s["dur"] / 2)
                for t in (at if isinstance(at, list) else [at]):
                    if isinstance(t, (int, float)) and 0 < t < s["dur"]:
                        pun.append((s, s["start"] + float(t)))
        if pun:
            offs = [self.off(s, f"punch at {t:.2f} s is outside drop to drop+{L['fx_after_drop']:g} s")
                    for s, t in pun if self.drops and not self.near_drop(t, 0, L["fx_after_drop"])]
            over = len(pun) > L["photo_punch_max"]
            st = "FAIL" if (offs or over) else ("WARN" if not self.drops else "PASS")
            self.add("3.photo-punch", "Photo punches", st,
                     f"{len(pun)} punch jump(s) on photos (cap {L['photo_punch_max']}), {len(offs)} away from a drop"
                     + ("" if self.drops else "; no drop time known (pass --sections)"),
                     {"punches": len(pun), "misplaced": len(offs)},
                     offs or ([self.off(s, f"punch at {t:.2f} s") for s, t in pun] if over else []))
        # sound effects
        anchors = [(d, "drop") for d in self.drops] + [(t, k) for _, k, t in placed] + \
                  [(s["start"], "ramp") for s in ramps] + [(s["end"], "ramp end") for s in ramps]
        signoff = [s["start"] for s in items if s["kind"] == "black" and s["c"].get("signoff")]
        sfx = [x for x in self.sfx if not any(abs(x["at"] - t) <= 0.2 for t in signoff)]
        st, offs = ("FAIL" if len(sfx) > L["sfx_max"] else "PASS"), []
        for x in sfx:
            seg = self.seg_at(x["at"])
            base = {"clip": seg["idx"], "t": round(x["at"], 3), "dur": None, "sfx": x["i"]}
            hit = [k for t, k in anchors if t - L["sfx_window"][0] - 1e-6 <= x["at"] <= t + L["sfx_window"][1] + 1e-6]
            if not hit:
                if self.drops:
                    st = "FAIL"
                    offs.append(dict(base, note=f"sfx[{x['i']}] {x['name']} at {x['at']:.2f} s is not under a flash, "
                                                "strobe, whip, ramp or drop"))
                else:
                    st = max(st, "WARN", key=ORDER.get)
                    offs.append(dict(base, note=f"sfx[{x['i']}] {x['name']} at {x['at']:.2f} s is under no effect; it "
                                                "may sit on the drop, which is unknown without --sections"))
            if x["gain"] is not None and not (L["sfx_gain"][0] - 1e-9 <= x["gain"] <= L["sfx_gain"][1] + 1e-9):
                st = "FAIL"
                offs.append(dict(base, note=f"sfx[{x['i']}] {x['name']} gain {x['gain']:g}, must be "
                                            f"{L['sfx_gain'][0]}-{L['sfx_gain'][1]}"))
        self.add("3.sfx", "Sound effects", st, f"{len(sfx)} sound effect(s) (cap {L['sfx_max']}); each must sit "
                 f"{L['sfx_window'][0]:g} s before to {L['sfx_window'][1]:g} s after a flash, strobe, whip, ramp or drop"
                 + (f"; {len(self.sfx) - len(sfx)} on the sign-off not counted" if len(sfx) != len(self.sfx) else ""),
                 {"sfx": len(sfx)}, offs)
        # hard cuts
        joins = len(items) - 1
        soft = 0
        for a, b in zip(items, items[1:]):
            if (b["kind"] == "clip" and (b["c"].get("trans") or set(b["fx"]) & {"flash", "invert", "strobe"}
                                         or "flash_from_burst" in b)) or "strobe" in a["roles"] | b["roles"] \
                    or {"gap", "hole"} & (a["roles"] | b["roles"]):
                soft += 1
        share = 1.0 if not joins else (joins - soft) / joins
        self.add("3.hard-cuts", "Share of hard cuts", "PASS" if share >= L["hard_cut_share"] - 1e-9 else "WARN",
                 f"{joins - soft} of {joins} joins are plain hard cuts = {100 * share:.0f}% (the references sit near "
                 f"{int(L['hard_cut_share'] * 100)}%; the caps above are the limit, this is a description)",
                 {"joins": joins, "hard": joins - soft, "share": round(share, 3)})

    # -- rule 4
    def r4(self):
        L = LIMITS
        looks = self.edl.get("looks") if isinstance(self.edl.get("looks"), dict) else {}
        bad = []
        repo_marks = (os.sep + ".claude" + os.sep, os.sep + "skills" + os.sep)
        for name, v in looks.items():
            if not isinstance(v, dict):
                continue
            try:
                if v.get("strength") is not None and float(v["strength"]) > L["lut_strength_max"] + 1e-9:
                    bad.append(f"looks.{name}.strength {v['strength']} is above {L['lut_strength_max']}")
                if v.get("saturation") is not None and float(v["saturation"]) > L["saturation_max"] + 1e-9:
                    bad.append(f"looks.{name}.saturation {v['saturation']} is above {L['saturation_max']}")
                for key, lim in (("grain", L["grain_max"]), ("vignette", L["vignette_max"])):
                    if v.get(key) is not None and float(v[key]) > lim + 1e-9:
                        bad.append(f"looks.{name}.{key} {v[key]} is above {lim}")
                hal = v.get("halation")
                if isinstance(hal, dict) and hal.get("opacity") is not None \
                        and float(hal["opacity"]) > L["halation_opacity_max"] + 1e-9:
                    bad.append(f"looks.{name}.halation.opacity {hal['opacity']} is above {L['halation_opacity_max']}")
            except (TypeError, ValueError):
                bad.append(f"looks.{name}: strength, saturation, grain, vignette and halation.opacity must be numbers")
            lut = v.get("lut")
            if isinstance(lut, str) and lut:
                real = os.path.realpath(os.path.join(self.base, lut))
                if os.path.isabs(lut) or lut.startswith(("~", "..")) or os.path.exists(os.path.join(self.base, lut)) \
                        or any(m in real for m in repo_marks):
                    bad.append(f"looks.{name}.lut must be a path relative to JOE_LUTS, not a file path "
                               "(a LUT is never copied into the repo)")
        nlook = sum(1 for s in self.items if s["kind"] == "clip" and s["c"].get("look"))
        self.add("4.grade", "Grade settings in the edit list", "FAIL" if bad else "PASS",
                 "; ".join(bad) if bad else f"default look \"{self.edl.get('look', 'club')}\", {nlook} clip(s) with "
                 f"their own look, {len(looks)} look override(s) within limits. Pixels are not checked here",
                 {"overrides": len(looks)})

    # -- rule 5
    def r5(self):
        L = LIMITS
        items = self.items
        cards = [s for s in items if "endcard" in s["roles"]]
        titles = []
        for i, t in enumerate(as_list(self.edl.get("titles")) if isinstance(self.edl.get("titles"), list) else []):
            if not isinstance(t, dict):
                continue
            try:
                titles.append({"i": i, "text": str(t.get("text", "")), "start": float(t["start"]),
                               "end": float(t["end"]), "pos": t.get("pos", "center")})
            except (KeyError, TypeError, ValueError):
                self.notes.append(f"titles[{i}]: needs numeric start and end; left out of the title checks")
        pic, card_titles = [], []
        for t in titles:
            if t["pos"] == "sub":
                continue
            if any(t["start"] >= s["start"] - self.hf and t["end"] <= s["end"] + self.hf for s in cards):
                card_titles.append(t)
            else:
                pic.append(t)
        groups = []
        for t in sorted(pic, key=lambda t: (t["start"], t["pos"] != "left")):
            g = next((g for g in groups if g[0]["pos"] == "left" and t["pos"] == "right" and len(g) == 1
                      and abs(g[0]["start"] - t["start"]) < 0.02 and abs(g[0]["end"] - t["end"]) < 0.02), None)
            if g:
                g.append(t)
            else:
                groups.append([t])
        st, offs = ("FAIL" if len(groups) > L["titles_max"] else "PASS"), []
        for g in groups:
            t = g[0]
            name = " + ".join(f"\"{x['text']}\" ({x['pos']})" for x in g)
            seg = self.seg_at(t["start"])
            base = {"clip": seg["idx"], "t": round(t["start"], 3), "dur": round(t["end"] - t["start"], 3),
                    "title": t["i"]}
            if len(groups) > L["titles_max"]:
                offs.append(dict(base, note=f"title {name}"))
            if t["start"] > L["title_start_max"] + 1e-6:
                st = "FAIL"
                offs.append(dict(base, note=f"title {name} starts at {t['start']:g} s (must start in the first "
                                            f"{L['title_start_max']:g} s)"))
            if t["end"] - t["start"] > L["title_len_max"] + 1e-6:
                st = "FAIL"
                offs.append(dict(base, note=f"title {name} is up for {t['end'] - t['start']:.2f} s (max "
                                            f"{L['title_len_max']:g} s)"))
            if t["pos"] not in ("left", "right"):
                st = max(st, "WARN", key=ORDER.get)
                offs.append(dict(base, note=f"title {name} over picture: the rule's title is a \"left\" entry"))
        self.add("5.titles", "Titles over picture", st, f"{len(groups)} title(s) over picture (cap {L['titles_max']}; a "
                 "left entry with a right entry on the same times counts as one). Only titles this edit list draws are counted: "
                 "a title burned into a source export (a recut of a finished film) is not seen here, and it counts "
                 "against the cap and the 4 s all the same: look at the contact sheet", {"titles": len(groups)}, offs)
        # end card
        last = items[-1]
        st, bits, offs = "PASS", [], []
        if last["kind"] == "clip" and last["tag"] == "endcard":
            if not self.inside(last["dur"], L["signoff_black"]):
                st = "FAIL"
                bits.append(f"the sign-off clip is {last['dur']:.2f} s (must be {L['signoff_black'][0]:g}-"
                            f"{L['signoff_black'][1]:g})")
            if str(last["c"].get("look", "")) != "none":
                st = max(st, "WARN", key=ORDER.get)
                bits.append("the sign-off clip should have \"look\": \"none\" (his card is already finished)")
            if not bits:
                bits.append(f"Joe's own sign-off card as a clip ({last['dur']:.2f} s, \"why\" starts endcard:). Not "
                            "read here: look at the last frames and see that the card is complete")
        elif not (last["kind"] == "black" and last["c"].get("signoff")):
            st = "FAIL"
            bits.append(f"the last clip is not {{\"black\": d, \"signoff\": \"{L['signoff_text']}\"}} (or a clip of "
                        "Joe's own sign-off card whose \"why\" starts endcard:)")
            offs.append(self.off(last, "last clip"))
        else:
            txt = str(last["c"]["signoff"])
            if txt.strip().upper() != L["signoff_text"]:
                st = "FAIL"
                bits.append(f"sign-off reads \"{txt}\", must be \"{L['signoff_text']}\"")
            if not self.inside(last["dur"], L["signoff_black"]):
                st = "FAIL"
                bits.append(f"sign-off black is {last['dur']:.2f} s (must be {L['signoff_black'][0]:g}-"
                            f"{L['signoff_black'][1]:g})")
            extra = [s for s in cards if s is not last]
            for s in extra:
                if not self.inside(s["dur"], L["title_card_black"]):
                    st = "FAIL"
                    offs.append(self.off(s, f"title black before the sign-off must be {L['title_card_black'][0]:g}-"
                                            f"{L['title_card_black'][1]:g} s"))
            tot = sum(s["dur"] for s in cards)
            cap = min(L["end_blacks_max"], L["end_blacks_share"] * self.total)
            if len(cards) > 1 and tot > cap + self.hf:
                st = "FAIL"
                bits.append(f"end blacks total {tot:.2f} s, above {cap:.2f} s (4 s or 10% of the film)")
            if len(extra) > 1:
                st = "FAIL"
                bits.append(f"{len(extra)} blacks before the sign-off (one title card allowed)")
            if extra and not card_titles:
                st = max(st, "WARN", key=ORDER.get)
                bits.append("a black sits before the sign-off but holds no center title")
            ptxt = {x["text"].strip().upper() for g in groups for x in g}
            for t in card_titles:
                if groups and t["text"].strip().upper() not in ptxt:
                    st = max(st, "WARN", key=ORDER.get)
                    bits.append(f"end-card title \"{t['text']}\" does not repeat the film's title")
            if not bits:
                bits.append(f"sign-off \"{txt}\" on {last['dur']:.2f} s of black"
                            + (f", after a {extra[0]['dur']:.2f} s title card" if extra else ""))
        self.add("5.endcard", "End card", st, "; ".join(bits), {"end_blacks": len(cards)}, offs)
        # subtitles
        subs = [t for t in titles if t["pos"] == "sub"]
        spoken = [s for s in items if "spoken" in s["roles"]]
        cap = self.edl.get("captions") if isinstance(self.edl.get("captions"), dict) else {}
        words = cap.get("words") if isinstance(cap.get("words"), dict) else {}
        wsrc = {os.path.basename(str(k)) for k in words}
        st, offs = "PASS", []
        for t in subs:
            ov = sum(max(0.0, min(t["end"], s["end"]) - max(t["start"], s["start"])) for s in spoken)
            if ov < L["sub_overlap_min"] * (t["end"] - t["start"]) - 1e-6:
                st = "FAIL"
                seg = self.seg_at(t["start"])
                offs.append({"clip": seg["idx"], "t": round(t["start"], 3), "dur": round(t["end"] - t["start"], 3),
                             "title": t["i"], "note": f"subtitle \"{t['text']}\" is not over a clip with nat above 0 "
                                                      "(nobody is speaking there)"})
        burned = [s for s in spoken if s["c"].get("subs_in_picture")]
        for s in spoken:
            if s["c"].get("subs_in_picture"):              # the export already carries its subtitles in the picture
                continue
            if s["nat"] >= 0.5 and os.path.basename(str(s["c"].get("src", ""))) not in wsrc \
                    and not any(t["start"] < s["end"] and t["end"] > s["start"] for t in subs):
                st = max(st, "WARN", key=ORDER.get)
                offs.append(self.off(s, f"nat {s['nat']:g} and no subtitle or captions: add them if someone speaks"))
        unused = [k for k in words if not any(os.path.basename(str(s["c"].get("src", ""))) == os.path.basename(str(k))
                                              for s in spoken)]
        if unused:
            st = max(st, "WARN", key=ORDER.get)
        self.add("5.subtitles", "Subtitles only where someone speaks", st,
                 f"{len(subs)} \"sub\" title(s), captions for {len(words)} source(s), {len(spoken)} clip(s) with nat "
                 "above 0" + (f", {len(burned)} of them with subtitles already in the picture (\"subs_in_picture\")"
                              if burned else "") + (f"; captions given for {', '.join(map(str, unused))} but no clip of it has nat above 0"
                              if unused else ""), {"subs": len(subs), "caption_sources": len(words),
                                                   "nat_clips": len(spoken)}, offs)

    # -- rule 6
    def r6(self):
        L = LIMITS
        items = self.items
        kinds = {}
        for s in items:
            for k in ("bw", "lofi", "fisheye"):
                if k in s["roles"]:
                    kinds.setdefault(k, []).append(s)
            for k in TEXTURE_FX:                           # the look effects: each is a device of its own
                if k in s["fx"]:
                    kinds.setdefault(k, []).append(s)
            if s["kind"] in ("bars", "split", "grid"):
                kinds.setdefault(s["kind"], []).append(s)
        lb = self.edl.get("letterbox")
        if lb and kinds.get("letterbox") is None and items:      # bars over the whole film are the film's one device too
            kinds["letterbox"] = [items[0]]
        # Layers from the asset packs: every overlay (a light leak, a viewfinder, scratches) is one kind of device,
        # every film texture or frame another, whether written on a clip or on the film. A film-wide "grain" plate
        # is the grade, not a device, and a pack "flash" is the film's one flash: neither is counted here
        # Each different plate is a device: six clips with six different overlays are six devices, one plate laid on
        # six clips is one
        for k, top in (("pack-overlay", self.edl.get("overlays")), ("pack-texture", self.edl.get("texture"))):
            names = {}
            for s in items:
                for r_ in s["roles"]:
                    if r_.startswith(k + ":"):
                        names.setdefault(r_.split(":", 1)[1], []).append(s)
            for one in (top if isinstance(top, list) else [top] if top else []):
                if items:
                    names.setdefault(pack_plate(one), []).append(items[0])
            for nm, v in names.items():
                kinds[f"{k.replace('pack-', 'pack ')}: {nm}"] = v
        st, offs, bits = "PASS", [], []
        if len(kinds) > L["texture_kinds_max"]:
            st = "FAIL"
            for k, v in kinds.items():
                offs.append(self.off(v[0], f"{k}: {len(v)} clip(s), first here" if k != "letterbox" else "letterbox over the film"))
        if "bw" in kinds:
            v = kinds["bw"]
            runs = 1 + sum(1 for a, b in zip(v, v[1:]) if b["n"] != a["n"] + 1)
            tot = sum(s["dur"] for s in v)
            bits.append(f"black and white: {runs} run(s), {tot:.2f} s")
            clips = [s for s in items if s["kind"] == "clip"]
            if len(v) == len(clips):
                st = max(st, "WARN", key=ORDER.get)
                bits.append("the whole film is black and white: needs Joe's say-so")
            else:
                if runs > 1:
                    st = "FAIL"
                    offs.append(self.off(v[0], f"black and white in {runs} separate runs (one run allowed)"))
                if not self.inside(tot, L["bw_run"]):
                    st = "FAIL"
                    offs.append(self.off(v[0], f"black-and-white block is {tot:.2f} s (must be {L['bw_run'][0]:g}-"
                                               f"{L['bw_run'][1]:g})"))
        if "lofi" in kinds:
            v = kinds["lofi"]
            bits.append(f"lo-fi: {len(v)} insert(s)")
            if len(v) > L["lofi_max"]:
                st = "FAIL"
                offs.append(self.off(v[L["lofi_max"]], f"{len(v)} lo-fi inserts (max {L['lofi_max']})"))
            for s in v:
                if s["dur"] > L["lofi_len_max"] + self.hf:
                    st = "FAIL"
                    offs.append(self.off(s, f"lo-fi insert longer than {L['lofi_len_max']} s"))
        for k in ("bars", "split", "grid", "fisheye") + TEXTURE_FX:
            if k in kinds:
                bits.append(f"{k}: {len(kinds[k])}")
        if "letterbox" in kinds:
            bits.append("letterbox over the film")
        for k in sorted(kinds):
            if k.startswith(("pack overlay: ", "pack texture: ")):
                bits.append(f"{k} ({len(kinds[k])} use(s))")
        self.add("6.texture", "One texture device", st,
                 f"{len(kinds)} kind(s) of texture device (cap {L['texture_kinds_max']})"
                 + (": " + "; ".join(bits) if bits else ""), {"kinds": sorted(kinds)}, offs)

    # -- rule 7
    def r7(self):
        L = LIMITS
        slow = [s for s in self.items if "slow" in s["roles"]]
        st, offs = ("FAIL" if len(slow) > L["slow_max"] else "PASS"), []
        for s in slow:
            sp = float(s["c"]["speed"])
            notes = []
            if len(slow) > L["slow_max"]:
                notes.append(f"slowed clip, {sp:g}x")
            if not (L["slow_speed"][0] - 1e-9 <= sp <= L["slow_speed"][1] + 1e-9):
                notes.append(f"speed {sp:g}x is outside {L['slow_speed'][0]}-{L['slow_speed'][1]}")
            if not self.inside(s["dur"], L["slow_len"]):
                notes.append(f"on screen {s['dur']:.2f} s, must be {L['slow_len'][0]:g}-{L['slow_len'][1]:g} s")
            if s["nat"] > 0:
                notes.append(f"nat {s['nat']:g}, must be 0")
            if notes:
                st = "FAIL"
                offs.append(self.off(s, "; ".join(notes)))
        self.add("7.slow-count", "Slowed clips", st, f"{len(slow)} clip(s) with speed below 1 (cap {L['slow_max']})"
                 + ("" if not slow else ": " + ", ".join(f"clips[{s['idx']}] {float(s['c']['speed']):g}x for "
                                                         f"{s['dur']:.2f} s" for s in slow)), {"slowed": len(slow)}, offs)
        # rate test, ramp steps and burst/panel clips too
        st, offs, tested = "PASS", [], 0
        todo = []
        for s in self.items:
            if s["kind"] == "clip":
                todo.append((s, s["c"], ""))
            elif s["kind"] in ("split", "grid"):
                todo += [(s, x, f" {s['kind']}[{j}]") for j, x in enumerate(as_list(s["c"].get(s["kind"])))
                         if isinstance(x, dict)]
        for s, c, sub in todo:
            try:
                lo = min(v for _, v in ramp_points(c, f"clips[{s['idx']}]"))
            except Bad:
                continue
            if c.get("fps_mode") == "blend" and lo < 1:
                st = "FAIL"
                offs.append(self.off(s, f"slowed{sub} with \"fps_mode\": \"blend\": never frame-blend to slow"))
            if c.get("fps_mode") == "flow" and lo < 1:
                st = max(st, "WARN", key=ORDER.get)
                offs.append(self.off(s, f"slowed{sub} with \"fps_mode\": \"flow\" (in-between frames made by optical flow): "
                                        "allowed only where render.py --check measured it clean on this clip (it warns when "
                                        "it is not). Look at the slowed frames of a draft before delivery: hands and "
                                        "anything crossing a face are where it tears"))
            if lo >= 1:
                continue
            tested += 1
            src = self.path(str(c.get("src", "")))
            f = probe_fps(src)
            what = ("ramp step" if c.get("ramp") else "speed") + f" {lo:g}x{sub}"
            if f is None:
                st = max(st, "WARN", key=ORDER.get)
                offs.append(self.off(s, f"{what}: could not read the frame rate of {c.get('src')} (file missing or "
                                        "unreadable), so the 50/60 fps test was not run"))
            elif f * lo >= self.fps - 0.01:
                continue
            elif self.fps >= 49 and f * lo >= L["slow_min_fps_hfr_timeline"] - 0.01:
                st = max(st, "WARN", key=ORDER.get)
                offs.append(self.off(s, f"{what} on {f:g} fps source = {f * lo:.1f} frames a second in a {self.fps:g} "
                                        "fps film: allowed only if Joe accepts it (say so in the why) or set "
                                        "\"fps\": 25"))
            else:
                st = "FAIL"
                offs.append(self.off(s, f"{what} on {f:g} fps source = {f * lo:.1f} frames a second in a {self.fps:g} "
                                        "fps film: frames would repeat. Slow only 50/60 fps footage"))
        self.add("7.slow-rate", "Slow motion only from 50/60 fps footage", st,
                 f"{tested} slowed clip(s) or ramp(s) tested: source fps times speed must reach the film's "
                 f"{self.fps:g} fps", {"tested": tested}, offs)

    # -- run
    def run(self):
        self.build()
        self.tag()
        self.map_sections()
        self.sfx = []
        for i, x in enumerate(as_list(self.edl.get("sfx")) if isinstance(self.edl.get("sfx"), list) else []):
            if isinstance(x, dict) and "at" not in x and "hit" in x:
                x = dict(x, at=x["hit"])                   # a pack sound placed by its peak ("hit"): that is where it is heard
            if not isinstance(x, dict) or "at" not in x:
                self.notes.append(f"sfx[{i}]: no \"at\"; left out")
                continue
            g = x.get("gain", 1)
            self.sfx.append({"i": i, "at": num(x["at"], f"sfx[{i}].at"), "gain": num(g, f"sfx[{i}].gain"),
                             "name": os.path.basename(str(x.get("src") or x.get("name", "?")))})
        self.r0()
        self.r1()
        self.r2()
        self.r3()
        self.r4()
        self.r5()
        self.r6()
        self.r7()
        self.checks.sort(key=lambda c: c["rule"])
        n = {k: sum(c["status"] == k for c in self.checks) for k in ORDER}
        return {
            "edl": self.edl_name, "sections": self.sections_path, "fps": round(self.fps, 3),
            "total": round(self.total, 3), "body_end": round(self.body_end, 3), "segments": len(self.items),
            "drops": [round(d, 3) for d in self.drops], "drop_source": self.drop_src,
            "music_offset": round(getattr(self, "offset", 0.0), 3),
            "result": "FAIL" if n["FAIL"] else "WARN" if n["WARN"] else "PASS", "counts": n,
            "checks": self.checks, "notes": self.notes, "not_checked": NOT_CHECKED,
            "timeline": [{"clip": s["idx"], "kind": s["kind"], "start": round(s["start"], 3),
                          "dur": round(s["dur"], 3), "roles": sorted(s["roles"])} for s in self.items],
            "sections_on_timeline": [{"start": round(x["start"], 3), "end": round(x["end"], 3), "label": x["label"]}
                                     for x in self.sections],
        }


def text_report(r):
    out = [f"rules_check: {r['edl']}",
           f"  {r['fps']:g} fps, {r['total']:.2f} s, {r['segments']} segments, end card from {r['body_end']:.2f} s"]
    if r["sections"]:
        out.append(f"  song: {r['sections']} (track time {r['music_offset']:+.2f} s on the timeline): " + ", ".join(
            f"{x['label']} {x['start']:.1f}-{x['end']:.1f}" for x in r["sections_on_timeline"]))
    out.append("  drops: " + (", ".join(f"{d:.3f} s" for d in r["drops"]) + f" (from {r['drop_source']})"
                              if r["drops"] else "none known" + ("" if r["sections"] else " (no --sections)")))
    out.append("")
    rule = None
    names = {0: "The edit itself", 1: "Cut to the song's sections", 2: "Set up the drop", 3: "Fewer effects, placed harder",
             4: "Club grade", 5: "Titles nearly gone", 6: "One texture device", 7: "Slow motion sparingly"}
    for c in r["checks"]:
        if c["rule"] != rule:
            rule = c["rule"]
            out.append(f"Rule {rule}. {names[rule]}")
        out.append(f"  [{c['status']}] {c['id']:<15} {c['title']}: {c['detail']}")
        for o in c["offenders"]:
            dur = "" if o.get("dur") is None else f" {o['dur']:.2f}s"
            out.append(f"           clips[{o['clip']}] @{o['t']:.2f}s{dur}  {o.get('note', '')}".rstrip())
    out.append("")
    for n in r["notes"]:
        out.append(f"note: {n}")
    out.append("NOT CHECKED (do these by hand):")
    out += [f"  - {x}" for x in r["not_checked"]]
    out.append("")
    n = r["counts"]
    out.append(f"RESULT: {r['result']}  ({n['FAIL']} FAIL, {n['WARN']} WARN, {n['PASS']} PASS)")
    fails = [c["id"] for c in r["checks"] if c["status"] == "FAIL"]
    if fails:
        out.append("  failed: " + ", ".join(fails))
    return "\n".join(out)


def load(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except OSError as e:
        raise Bad(f"cannot read {what} {path}: {e.strerror or e}")
    except (ValueError, UnicodeDecodeError) as e:
        raise Bad(f"{what} {path} is not valid JSON: {e}")


def main(argv):
    args, sec, as_json, k = [], None, False, 0
    extra = {"--beats": None, "--selects": None}
    while k < len(argv):
        a = argv[k]
        if a in ("-h", "--help"):
            print(__doc__.strip())
            return 0
        if a == "--json":
            as_json = True
        elif a == "--sections":
            k += 1
            if k >= len(argv):
                raise Bad("--sections needs a file")
            sec = argv[k]
        elif a.startswith("--sections="):
            sec = a.split("=", 1)[1]
        elif a in extra:
            k += 1
            if k >= len(argv):
                raise Bad(f"{a} needs a file")
            extra[a] = argv[k]
        elif a.startswith("-") and a != "-":
            raise Bad(f"unknown option {a}. Usage: rules_check.py <edl.json> [--sections sections.json] "
                      "[--beats beats.json] [--selects selects.json] [--json]")
        else:
            args.append(a)
        k += 1
    if len(args) != 1:
        raise Bad("usage: rules_check.py <edl.json> [--sections sections.json] [--beats beats.json] "
                  "[--selects selects.json] [--json]")
    ch = Checker(load(args[0], "edit list"), args[0], load(sec, "sections file") if sec else None, sec,
                 load(extra["--beats"], "beats file") if extra["--beats"] else None,
                 load(extra["--selects"], "selects file") if extra["--selects"] else None)
    ch.edl_name = args[0]
    r = ch.run()
    print(json.dumps(r, indent=1) if as_json else text_report(r))
    return 1 if r["counts"]["FAIL"] else 0


if __name__ == "__main__":
    try:
        code = main(sys.argv[1:])
        sys.stdout.flush()
        sys.exit(code)
    except Bad as e:
        print(f"rules_check: {e}", file=sys.stderr)
        sys.exit(2)
    except BrokenPipeError:
        try:
            sys.stdout.close()
        except OSError:
            pass
        sys.exit(1)
