#!/usr/bin/env python3
"""captions.py <edl.json> <words.json> [src] > captions.ass : captions from AssemblyAI word timings.

Normally render.py calls this itself (EDL "captions": {"words": {"clip.mov": "clip.words.json"}}). Words are mapped
from source time to the timeline through each clip's in / speed. Only clips with nat > 0 are captioned: no sound,
no caption. Words heard in a clip's "a_lead" / "a_tail" (the sound that starts before or runs past the picture) are
captioned too, at the time they are heard.

Two styles (render.py "captions": {"style": ...}):
  joe      (default) a sentence at a time in sentence case, white with a soft shadow, one or two centred lines of
           up to about 38 characters, balanced; a short sentence that follows at once shares the caption as its
           second line. Measured from the subtitles burned into his own films.
  kinetic  a few words at a time in capitals, the word being spoken in the title colour.

words.json, any of:
  {"words": [{"text": "hello", "start": 1200, "end": 1480, "confidence": 0.93}, ...]}   AssemblyAI, milliseconds
  {"utterances": [{"words": [...]}, ...]}                           AssemblyAI with speaker_labels (flattened here)
  [{"text": "hello", "start": 1.2, "end": 1.48}, ...]               typed by hand, times in SECONDS of the source
A new phrase or sentence starts after a pause (kinetic 0.3 s, joe 0.6 s), after . ! or ?, when the speaker changes
(a "speaker" on the words, as AssemblyAI gives with speaker_labels, or typed by hand:
{"text": "yeah", "start": 14.2, "end": 14.5, "speaker": "B"}), and at any word marked "break": true (use it in a
hand-typed file to force a new line, for example at an answer that follows without a pause).
No caption is one word long unless the sentence is. A caption stays up at least half a second unless the next
one starts sooner: the joe style joins short sentences that follow at once, the kinetic style shows fast speech
a phrase at a time as it is said, so quick one-word sentences can be up for 0.3 s. render.py warns about every
caption under half a second.
A word that starts inside a clip but lies mostly past its out is not captioned; cut_off() lists such words and
render.py warns about them.
"confidence" (0-1, AssemblyAI) is kept: render.py --check prints every caption and marks the words under 0.6.
Times are source-file time. The unit is read from the file (see load_words): keep hand-made files in seconds with
decimals. For one short line, type the list yourself from the waveform or by ear; no service is needed.
"""
import json, re, sys


def load_words(j, dur=None):
    """Word list with times in SECONDS. AssemblyAI gives whole milliseconds; a hand-made file may be in seconds.
    Read as milliseconds when the file says so (AssemblyAI's "audio_duration" is in seconds and the words run past
    it), when the words run past the clip (dur, seconds), when every time is a whole number, or when the last
    word ends after 1000. Words already loaded are passed through."""
    ws = j.get("words") if isinstance(j, dict) else j
    if isinstance(j, dict) and not ws:
        # speaker_labels transcripts can carry the words per utterance only
        ut = j.get("utterances")
        if isinstance(ut, list) and any(isinstance(u, dict) and u.get("words") for u in ut):
            ws = [dict(w, speaker=w.get("speaker", u.get("speaker"))) if isinstance(w, dict) else w
                  for u in ut if isinstance(u, dict) for w in (u.get("words") or [])]
        elif "words" not in j:
            raise ValueError("no \"words\" list and no \"utterances\" with words in the file (keys: "
                             + ", ".join(sorted(map(str, j))[:8]) + "). Expected {\"words\": [{\"text\", \"start\", "
                             "\"end\"}]} or a bare list of such words")
        else:
            ws = []
    if not isinstance(ws, list):
        raise ValueError("\"words\" must be a list of {\"text\", \"start\", \"end\"}")
    if ws and isinstance(ws[0], dict) and ws[0].get("_s"):
        return ws
    out = []
    for w in ws:
        if not isinstance(w, dict) or "start" not in w or "end" not in w:
            raise ValueError(f"a word without \"start\"/\"end\": {json.dumps(w)[:60]}")
        if str(w.get("text", "")).strip():
            out.append({"text": str(w["text"]).strip(), "start": float(w["start"]), "end": float(w["end"]), "_s": True,
                        "speaker": w.get("speaker"), "break": bool(w.get("break")),
                        "confidence": (float(w["confidence"]) if isinstance(w.get("confidence"), (int, float))
                                       and not isinstance(w.get("confidence"), bool) else None)})
    if out:
        last = max(w["end"] for w in out)
        limit = j.get("audio_duration") if isinstance(j, dict) else None
        limit = float(limit) if isinstance(limit, (int, float)) and limit else dur
        whole = all(float(w["start"]).is_integer() and float(w["end"]).is_integer() for w in out) and last >= 20
        if last > 1000 or (limit and last > limit * 1.5 + 1) or whole:
            for w in out:
                w["start"] /= 1000
                w["end"] /= 1000
    return out


MIN_S = 0.5              # a caption stays up at least this long
UNSURE = 0.6             # words the transcript is less sure of than this are marked at --check


def core(text):
    """A word without the punctuation around it, lower case: what a "fix" key is matched against."""
    return re.sub(r"^\W+|\W+$", "", str(text)).lower()


def apply_fix(words, fix):
    """Replace words by the edit list's "captions": {"fix": {"heard": "meant"}}. A key is matched against the
    word without its punctuation, any case; the punctuation stays. "" takes the word out. A key of several words
    ("over in out": "over and out") replaces that run: the first word carries the new text for the whole run's
    time. Returns (words, keys that matched nothing)."""
    if not fix:
        return words, []
    keys = {tuple(core(x) for x in k.split()): v for k, v in fix.items()}
    used, out, i = set(), [], 0
    longest = max(len(k) for k in keys)
    while i < len(words):
        for n in range(min(longest, len(words) - i), 0, -1):
            k = tuple(core(w["text"]) for w in words[i:i + n])
            if k in keys:
                used.add(k)
                new = str(keys[k]).strip()
                if new:
                    first, last = words[i], words[i + n - 1]
                    lead = re.match(r"^\W*", first["text"]).group(0) if not re.match(r"^\W", new) else ""
                    tail = re.search(r"\W*$", last["text"]).group(0) if not re.search(r"\W$", new) else ""
                    out.append(dict(first, text=lead + new + tail, end=last["end"], confidence=None, fixed=True))
                elif out and re.search(r"[.!?]\W*$", words[i + n - 1]["text"]) and not re.search(r"[.!?]\W*$", out[-1]["text"]):
                    out[-1] = dict(out[-1], text=out[-1]["text"].rstrip(",;") + re.search(r"[.!?]\W*$", words[i + n - 1]["text"]).group(0))
                i += n
                break
        else:
            out.append(words[i])
            i += 1
    return out, [" ".join(k) for k in keys if k not in used]


def assign(words_by_src, segs):
    """[(seg, [(text, t0, t1, confidence, word)])]: every word goes to one segment. A word inside a clip's own
    in/out ("in0"/"out0" when the segment was widened by a_lead / a_tail) belongs to that clip; only words no
    picture claims go to a neighbour's lead or tail."""
    taken, out = set(), []
    for rnd in (0, 1):
        for n, s in enumerate(segs):
            if rnd == 0:
                out.append((s, []))
            lo, hi = (s.get("in0", s["in"]), s.get("out0", s["out"])) if rnd == 0 else (s["in"], s["out"])
            for k, w in enumerate(words_by_src.get(s["src"], [])):
                mid = (w["start"] + w["end"]) / 2
                if (s["src"], k) in taken or not lo <= mid < hi:
                    continue
                taken.add((s["src"], k))
                t0 = max(s["start"] + (w["start"] - s["in"]) / s["speed"], s["start"])
                t1 = min(s["start"] + (w["end"] - s["in"]) / s["speed"], s["end"])
                out[n][1].append((w["text"], t0, max(t1, t0 + 0.05), w.get("confidence"), w))
    for _, ws in out:
        ws.sort(key=lambda x: x[1])
    return out


def runs_of(ws, gap):
    """Split one segment's words where a sentence ends, at a pause over `gap`, a new speaker or "break": true."""
    out, cur, who = [], [], None
    for x in ws:
        w = x[4]
        if cur and (x[1] - cur[-1][2] > gap or re.search(r"[.!?][\"')\]]*$", cur[-1][0]) or w.get("break") or w.get("speaker") != who):
            out.append(cur)
            cur = []
        who = w.get("speaker")                               # labelling only the reply is enough
        cur.append(x)
    if cur:
        out.append(cur)
    return out


def timed(groups, segs, total=None):
    """[(start, end, words)] for word groups in timeline order: up 0.25 s past the last word, at least MIN_S, never
    past the next caption's start, and past the end of its clip only to reach MIN_S."""
    groups = sorted(groups, key=lambda p: p[0][1])
    res = []
    for i, p in enumerate(groups):
        start = p[0][1]
        end = p[-1][2] + 0.25
        seg_end = next((s["end"] for s in segs if s["start"] <= start < s["end"]), end)
        end = max(min(end, seg_end), start + MIN_S)
        if total is not None:
            end = min(end, total)
        if i + 1 < len(groups):
            end = min(end, groups[i + 1][0][1])
        res.append((start, max(end, p[-1][1] + 0.05), p))
    return res


def phrases(words_by_src, segs, max_words=3, gap=0.3, total=None):
    """[(start, end, [(word, t0, t1, confidence, source word)])] on the timeline (the kinetic style). A phrase
    never runs across a pause longer than `gap` seconds, a change of speaker, the end of a sentence or a word
    marked "break". A run of words is cut into phrases of up to max_words; a last phrase of one word takes a word
    from the phrase before it (with max_words 2 it joins it), so only a one-word sentence stands alone."""
    out = []
    for s, ws in assign(words_by_src, segs):
        seg = []
        for run in runs_of(ws, gap):
            parts = [run[i:i + max_words] for i in range(0, len(run), max_words)]
            if max_words > 1 and len(parts) > 1 and len(parts[-1]) == 1:
                if len(parts[-2]) > 2:
                    parts[-1].insert(0, parts[-2].pop())
                else:
                    parts[-2].extend(parts.pop())
            seg.extend(parts)
        out.extend(seg)
    return timed(out, segs, total)


def cut_off(words_by_src, segs):
    """[(text, source second, clip index)]: words that start inside a captioned clip's sound (its in/out with a_lead
    and a_tail) but whose middle lies past its end, so no caption shows them."""
    got = {id(x[4]) for _, ws in assign(words_by_src, segs) for x in ws}
    out = []
    for s in segs:
        for w in words_by_src.get(s["src"], []):
            if id(w) not in got and s["in"] <= w["start"] < s["out"] and not any(o[0] is w for o in out):
                out.append((w, s))
    return [(w["text"], w["start"], s.get("idx")) for w, s in out]


def two_lines(words, max_chars, fits=None):
    """The words on one line when it is short enough, else on two balanced lines: the break that leaves the longer
    line shortest, after a comma when that costs at most four characters, never leaving a line of one word when
    another break avoids it. fits(line) -> bool is the renderer's measured-width test."""
    text = " ".join(words)
    ok = fits or (lambda l: True)
    if len(words) < 2 or (len(text) <= max_chars and ok(text)):
        return [text]
    best = None
    for k in range(1, len(words)):
        a, b = " ".join(words[:k]), " ".join(words[k:])
        cost = max(len(a), len(b)) - (4 if re.search(r"[,;:.!?]$", a) else 0) \
            + (6 if (k == 1 or k == len(words) - 1) and len(words) > 3 else 0)
        if best is None or cost < best[0]:
            best = (cost, [a, b])
    return best[1]


def sentences(words_by_src, segs, max_chars=38, gap=0.6, join_gap=0.3, total=None, fits=None):
    """The joe style: [(start, end, [line, ...], [(word, t0, t1, confidence, source word)])]. A sentence is a
    caption; one too long for two lines of max_chars is cut into the fewest near-equal parts (after a comma where
    one is near the middle); a sentence that follows within join_gap seconds and fits a line of its own becomes
    the second line of the caption before it, as in his films ("But all of us have work tomorrow." over
    "That's crazy"). A trailing comma or semicolon is dropped; a full stop is kept, as he keeps it."""
    groups = []
    for s, ws in assign(words_by_src, segs):
        prev = None
        for run in runs_of(ws, gap):
            n_chars = len(" ".join(x[0] for x in run))
            n = max(1, -(-n_chars // (2 * max_chars)))
            if n == 1:
                parts = [run]
            else:                                           # near-equal parts by characters, at word boundaries
                parts, cur, done = [], [], 0
                for j, x in enumerate(run):
                    cur.append(x)
                    done += len(x[0]) + 1
                    left = len(run) - j - 1
                    want = n_chars * (len(parts) + 1) / n
                    if len(parts) < n - 1 and left >= 2 and len(cur) >= 2 and \
                            (done >= want or (done >= want - 8 and re.search(r"[,;:]$", x[0]))):
                        parts.append(cur)
                        cur = []
                parts.append(cur)
            for part in parts:
                one = len(" ".join(x[0] for x in part)) <= max_chars
                if prev is not None and prev["one"] and one and not prev["joined"] and part is parts[0] \
                        and part[0][1] - prev["ws"][-1][2] <= join_gap and part[-1][2] - prev["ws"][0][1] <= 4.0 \
                        and part[0][4].get("speaker") == prev["ws"][-1][4].get("speaker") and not part[0][4].get("break"):
                    prev["split"] = len(prev["ws"])
                    prev["ws"] = prev["ws"] + part
                    prev["joined"] = True
                    continue
                prev = {"ws": part, "one": one and len(parts) == 1, "joined": False, "split": None}
                groups.append(prev)
    by_id = {id(g["ws"][0]): g for g in groups}
    res = []
    for start, end, p in timed([g["ws"] for g in groups], segs, total):
        g = by_id[id(p[0])]
        texts = [re.sub(r"[{}\\]", "", x[0]) for x in p]
        texts[-1] = re.sub(r"[,;]+$", "", texts[-1]) or texts[-1]
        if g["split"]:
            lines = [" ".join(texts[:g["split"]]), " ".join(texts[g["split"]:])]
        else:
            lines = two_lines(texts, max_chars, fits)
        res.append((start, end, lines, p))
    return res


def ts(t):
    t = max(t, 0)
    return "%d:%02d:%05.2f" % (int(t // 3600), int(t % 3600 // 60), t % 60)


def build_ass(words_by_src, segs, w, h, family, size, y, hi_rgb, max_words=3, measure=None, total=None, fix=None):
    """The kinetic style. Return (ass text, number of phrases). hi_rgb = 'RRGGBB' highlight. y = baseline height as
    a share of the frame. Only the colour of the active word changes: scaling it makes the centred line jump
    sideways. A trailing . , or ; is dropped; a phrase too wide for 90% of the frame is set on two lines, and only
    shrunk if a line is still too wide."""
    words_by_src = {k: apply_fix(load_words(v), fix)[0] for k, v in words_by_src.items()}
    ph = phrases(words_by_src, segs, max_words, total=total)
    hi = "&H%s%s%s&" % (hi_rgb[4:6], hi_rgb[2:4], hi_rgb[0:2])
    size = int(size)
    lines = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}", "WrapStyle: 2",
             "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
             "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
             "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
             f"Style: Cap,{family},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,1,0,1,"
             f"{max(2, round(size / 18))},{max(1, round(size / 46))},2,{int(w * 0.05)},{int(w * 0.05)},{int(h * (1 - y))},1",
             "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    for start, end, p in ph:
        texts = [re.sub(r"[{}\\]", "", x[0]).upper() for x in p]
        texts[-1] = re.sub(r"[.,;]+$", "", texts[-1]) or texts[-1]
        fs, brk = "", None
        if measure:                                   # too wide for 90% of the width: two lines first, then shrink
            wd = measure(" ".join(texts)) * size
            if wd > 0.9 * w and len(texts) > 1:
                brk = min(range(1, len(texts)), key=lambda k: max(len(" ".join(texts[:k])), len(" ".join(texts[k:]))))
                wd = max(measure(" ".join(texts[:brk])), measure(" ".join(texts[brk:]))) * size
            if wd > 0.9 * w:
                fs = "{\\fs%d}" % int(size * 0.9 * w / wd)
        for k, x in enumerate(p):
            a = start if k == 0 else x[1]
            b = p[k + 1][1] if k + 1 < len(p) else end
            if b - a < 0.02:
                continue
            parts = [("{\\c%s}%s{\\c&HFFFFFF&}" % (hi, t)) if j == k else t for j, t in enumerate(texts)]
            body = " ".join(parts) if brk is None else " ".join(parts[:brk]) + "\\N" + " ".join(parts[brk:])
            lines.append(f"Dialogue: 0,{ts(a)},{ts(b)},Cap,,0,0,0,,{fs}{body}")
    return "\n".join(lines) + "\n", len(ph)


def build_ass_joe(caps, w, h, family, em, y, rgb="FFFFFF", pitch=1.29, widths=None, maxw=None, ass_scale=1.362):
    """The joe style. caps = sentences(...). em = letter size in pixels (his: frame height / 17.6), y = the
    block's vertical centre as a share of the frame height (his: 0.80), pitch = line spacing in ems (his: 79 px at
    a 61 px letter size). Each line is placed on its own, so the spacing is his and not the font's. Under the
    white text sits a soft dark copy of it (no hard outline: his has none). widths(line) -> width in ems lets a
    line wider than maxw pixels be shrunk. ass_scale: libass sizes a font by its line height, not its em
    (Open Sans: 1.362). Returns (ass text, number of captions)."""
    col = "&H00%s%s%s" % (rgb[4:6], rgb[2:4], rgb[0:2])
    fsz = em * ass_scale
    out = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}", "WrapStyle: 2",
           "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
           "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
           "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
           f"Style: Cap,{family},{fsz:.1f},{col},{col},&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1",
           "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    soft = "\\1a&HFF&\\bord%.1f\\3c&H000000&\\3a&H78&\\blur%.1f" % (em * 0.045, em * 0.09)
    for start, end, lines, _ in caps:
        k = 1.0
        if widths and maxw:
            wd = max(widths(l) for l in lines) * em
            if wd > maxw:
                k = maxw / wd
        fs = "" if k == 1.0 else "\\fs%.1f" % (fsz * k)
        for n, line in enumerate(lines):
            cy = h * y + (n - (len(lines) - 1) / 2) * pitch * em * k
            pos = "\\pos(%.1f,%.1f)" % (w / 2, cy)
            out.append(f"Dialogue: 0,{ts(start)},{ts(end)},Cap,,0,0,0,,{{{pos}{fs}{soft}}}{line}")
            out.append(f"Dialogue: 1,{ts(start)},{ts(end)},Cap,,0,0,0,,{{{pos}{fs}}}{line}")
    return "\n".join(out) + "\n", len(caps)


if __name__ == "__main__":
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        try:
            print(__doc__)
            sys.stdout.flush()
        except BrokenPipeError:                          # "captions.py -h | head": the reader left; no traceback
            import os as _os
            _os.dup2(_os.open(_os.devnull, _os.O_WRONLY), sys.stdout.fileno())
        sys.exit(0)
    if len(sys.argv) < 3:
        sys.exit(__doc__.split("\n\n")[0])
    import os
    try:
        edl = json.load(open(sys.argv[1]))
        words = load_words(json.load(open(sys.argv[2])))
        clips = edl["clips"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as ex:
        sys.exit(f"captions.py: cannot read input: {ex}")
    src = os.path.abspath(sys.argv[3]) if len(sys.argv) > 3 else None
    segs, t = [], 0.0
    for c in clips:
        if "src" not in c or "out" not in c:
            t += float(c.get("black", c.get("bars", c.get("dur", 0))))
            continue
        sp = float(c.get("speed", 1))
        d = (c["out"] - c["in"]) / sp
        if float(c.get("nat", 0)) > 0 and (src is None or os.path.abspath(c["src"]) == src):
            lead, tail = float(c.get("a_lead", 0)), float(c.get("a_tail", 0))
            segs.append({"src": "x", "in": c["in"] - lead * sp, "out": c["out"] + tail * sp, "in0": c["in"], "out0": c["out"],
                         "speed": sp, "start": t - lead, "end": t + d + tail})
        t += d
    cap = edl.get("captions") if isinstance(edl.get("captions"), dict) else {}
    if cap.get("style", "joe") == "kinetic":
        ass, n = build_ass({"x": words}, segs, 1920, 1080, "Bebas Neue", 92, 0.84, "F2A03D", fix=cap.get("fix"))
    else:
        words, _ = apply_fix(words, cap.get("fix"))
        ass, n = build_ass_joe(sentences({"x": words}, segs, int(cap.get("max_chars", 38))), 1920, 1080,
                               "Open Sans SemiBold", 1080 / 17.6, 0.80)
    sys.stdout.write(ass)
    print(f"{n} captions (standalone timing is nominal; render.py uses the exact frame timeline)", file=sys.stderr)
