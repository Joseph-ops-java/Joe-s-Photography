#!/usr/bin/env python3
"""captions.py <edl.json> <words.json> [src] > captions.ass : word-timed captions from AssemblyAI word timings.

Normally render.py calls this itself (EDL "captions": {"words": {"clip.mov": "clip.words.json"}}). Words are mapped
from source time to the timeline through each clip's in / speed, grouped into short phrases, and the word being
spoken is drawn in the title colour. Only clips with nat > 0 are captioned: no sound, no caption.

words.json: AssemblyAI transcript JSON ({"words": [{"text", "start", "end"}]}, times in milliseconds) or a bare list.
Times in seconds are accepted too (detected when the last word ends before 1000).
"""
import json, re, sys


def load_words(j):
    ws = j.get("words", []) if isinstance(j, dict) else j
    out = [{"text": str(w["text"]).strip(), "start": float(w["start"]), "end": float(w["end"])} for w in ws if str(w.get("text", "")).strip()]
    if out and out[-1]["end"] > 1000:           # milliseconds
        for w in out:
            w["start"] /= 1000
            w["end"] /= 1000
    return out


def phrases(words_by_src, segs, max_words=3, gap=0.6):
    """[(start, end, [(word, t0, t1)])] on the timeline."""
    out = []
    for s in segs:
        cur = []
        for w in words_by_src.get(s["src"], []):
            mid = (w["start"] + w["end"]) / 2
            if not s["in"] <= mid < s["out"]:
                continue
            t0 = max(s["start"] + (w["start"] - s["in"]) / s["speed"], s["start"])
            t1 = min(s["start"] + (w["end"] - s["in"]) / s["speed"], s["end"])
            if cur and (len(cur) >= max_words or t0 - cur[-1][2] > gap or re.search(r"[.!?]$", cur[-1][0])):
                out.append(cur)
                cur = []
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
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    import os
    edl = json.load(open(sys.argv[1]))
    src = os.path.abspath(sys.argv[3]) if len(sys.argv) > 3 else None
    words = json.load(open(sys.argv[2]))
    segs, t = [], 0.0
    for c in edl["clips"]:
        if "src" not in c:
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
