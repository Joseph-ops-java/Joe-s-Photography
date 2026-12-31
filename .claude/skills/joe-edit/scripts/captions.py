#!/usr/bin/env python3
"""captions.py <edl.json> <words.json> [src] > captions.ass : word-timed captions from AssemblyAI word timings.

Normally render.py calls this itself (EDL "captions": {"words": {"clip.mov": "clip.words.json"}}). Words are mapped
from source time to the timeline through each clip's in / speed, grouped into short phrases, and the word being
spoken is drawn in the title colour. Only clips with nat > 0 are captioned: no sound, no caption.

words.json, any of:
  {"words": [{"text": "hello", "start": 1200, "end": 1480}, ...]}   AssemblyAI transcript, times in milliseconds
  {"utterances": [{"words": [...]}, ...]}                           AssemblyAI with speaker_labels (flattened here)
  [{"text": "hello", "start": 1.2, "end": 1.48}, ...]               typed by hand, times in SECONDS of the source
Phrases: up to max_words words; a new phrase starts after a pause of more than 0.3 s, after . ! or ?, when the
speaker changes (a "speaker" on the words, as AssemblyAI gives with speaker_labels, or typed by hand:
{"text": "yeah", "start": 14.2, "end": 14.5, "speaker": "B"}), and at any word marked "break": true (use it in a
hand-typed file to force a new line, for example at an answer that follows without a pause).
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
                        "speaker": w.get("speaker"), "break": bool(w.get("break"))})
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


def phrases(words_by_src, segs, max_words=3, gap=0.3):
    """[(start, end, [(word, t0, t1)])] on the timeline. A phrase never runs across a pause longer than `gap`
    seconds, a change of speaker, the end of a sentence or a word marked "break"."""
    out = []
    for s in segs:
        cur, who = [], None
        for w in words_by_src.get(s["src"], []):
            mid = (w["start"] + w["end"]) / 2
            if not s["in"] <= mid < s["out"]:
                continue
            t0 = max(s["start"] + (w["start"] - s["in"]) / s["speed"], s["start"])
            t1 = min(s["start"] + (w["end"] - s["in"]) / s["speed"], s["end"])
            sp = w.get("speaker")
            if cur and (len(cur) >= max_words or t0 - cur[-1][2] > gap or re.search(r"[.!?]$", cur[-1][0])
                        or w.get("break") or sp != who):   # labelling only the reply is enough
                out.append(cur)
                cur = []
            who = sp
            cur.append((w["text"], t0, max(t1, t0 + 0.05)))
        if cur:
            out.append(cur)
    res = []
    for i, p in enumerate(out):
        end = p[-1][2] + 0.25
        seg_end = next((s["end"] for s in segs if s["start"] <= p[0][1] < s["end"]), end)
        end = min(end, seg_end)
        if i + 1 < len(out):
            end = min(end, out[i + 1][0][1])
        res.append((p[0][1], max(end, p[-1][1] + 0.05), p))
    return res


def ts(t):
    t = max(t, 0)
    return "%d:%02d:%05.2f" % (int(t // 3600), int(t % 3600 // 60), t % 60)


def build_ass(words_by_src, segs, w, h, family, size, y, hi_rgb, max_words=3, measure=None):
    """Return (ass text, number of phrases). hi_rgb = 'RRGGBB' highlight. y = baseline height as a share of the frame.
    Only the colour of the active word changes: scaling it makes the centred line jump sideways."""
    words_by_src = {k: load_words(v) for k, v in words_by_src.items()}
    ph = phrases(words_by_src, segs, max_words)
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
        fs = ""
        if measure:                                   # shrink a phrase that would not fit 90% of the width
            wd = measure(" ".join(texts)) * size
            if wd > 0.9 * w:
                fs = "{\\fs%d}" % int(size * 0.9 * w / wd)
        for k, (_, t0, t1) in enumerate(p):
            a = start if k == 0 else t0
            b = p[k + 1][1] if k + 1 < len(p) else end
            if b - a < 0.02:
                continue
            body = " ".join(("{\\c%s}%s{\\c&HFFFFFF&}" % (hi, t)) if j == k else t for j, t in enumerate(texts))
            lines.append(f"Dialogue: 0,{ts(a)},{ts(b)},Cap,,0,0,0,,{fs}{body}")
    return "\n".join(lines) + "\n", len(ph)


if __name__ == "__main__":
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print(__doc__)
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
            segs.append({"src": "x", "in": c["in"], "out": c["out"], "speed": sp, "start": t, "end": t + d})
        t += d
    ass, n = build_ass({"x": words}, segs, 1920, 1080, "Bebas Neue", 92, 0.84, "F2A03D")
    sys.stdout.write(ass)
    print(f"{n} phrases (standalone timing is nominal; render.py uses the exact frame timeline)", file=sys.stderr)
