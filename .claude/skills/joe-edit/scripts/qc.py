#!/usr/bin/env python3
"""qc.py <film.mp4> [--lufs -14] [--tp -1] [--draft] [--guide] [--edl edl.json] [--json] : delivery checks on the ENCODED file, before Joe sees it.

One line per check, PASS / WARN / FAIL / NOTE, exit 1 on any FAIL. Checks what a file can show:
  loudness     integrated loudness within 0.5 LU of the target (ebur128)
  true peak    at or below the ceiling, measured on the encoded audio (AAC overshoots the mix it was made from)
  audio gaps   every audio packet starts where the one before ended (a gap or overlap is a click or a sync slip)
  sync frame   video starts at 0 and video and audio lengths agree within one frame + one audio packet
  picture      1080 px or more on the short side, square pixels, BT.709 tags, a common constant frame rate
  container    H.264 + AAC, moov atom at the front (plays while it downloads)
  black        black stretches listed with their times: expected only at the end card and deliberate gaps
  edges        black bars and wedges at the frame's edges and corners, read at full size on two frames a second:
               black at the edge with picture right beside it along a straight line (scripts/picture.py). Expected
               only on a pillar or fisheye insert and a split on black; anywhere else a move or a crop has left
               the picture. Bars along a whole side are found at any depth and any level (a letterbox, also a
               matte one): on a few frames a NOTE, on nearly every frame a WARN. Needs numpy; without it the
               line says so
  silence      stretches of 1 s or more with nothing to hear (under -60 dB), with their times
  flicker      the worst second for light/dark alternations of the whole picture (mean brightness swinging by a
               tenth of full scale and back), read on every frame. Over 3 a second is a WARN: that is the rate
               photosensitivity guidance warns about. A rough whole-frame measure, not a certified test; a strobe
               run or a burst between dark and bright shots is what trips it. Needs numpy
  colour flash runs of 1-3 frames that add 40 levels or more to the mean of a colour channel and return to the same
               picture: a saturated red frame on a dark shot, which `flicker` (brightness) does not see. One is a
               note, two or more a WARN with their times. Needs numpy
  freeze       (--edl) a picture that stands still for 0.2 s or more INSIDE a moving video shot: a source that
               did not decode, or repeated frames. Only video clips are read (render.py --plan says where they
               are): photos, freezes, blacks and the end card stand still on purpose. A WARN: look at the frames
NOT checked here (look at the contact sheet): faces readable at phone size, titles inside the safe area, captions
not clipped. What a listener would catch (clicks, the hole, mono, the drop, effects under the music, speech
against music, the ending) is measured by scripts/sound_qc.py <film> --edl <edl>: run it next.
--draft skips the resolution check (a draft is half size and never delivered).
--guide is for a film cut to a guide track and handed over without it ("guide": true in the edit list's "music").
Such a file is a PICTURE LOCK for Joe to add sound to, not a finished film, and the silence line says so. What
does sound (speech, effects) is judged on its own: within 1 LU of the target, measured with silence gated out;
a film with no sound at all gets a NOTE. Every other check stands.
Without --guide a silent or near-silent film FAILS the loudness check and silence is a NOTE to explain.
--json prints one JSON object instead of the lines, and nothing else on stdout (the exit code is the same):
{"film", "duration", "ok", "fails", "checks": [{"name", "status": "PASS|WARN|FAIL|NOTE", "text"}], "values":
{"width", "height", "fps", "lufs", "true_peak", "lra", "target_lufs", "ceiling", "silence", "black"}, "not_checked"}.
"values" holds the numbers the lines quote (times in seconds, spans as [start, end]); one that could not be measured
is left out.
"""
import json, re, subprocess, sys


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def need_ffmpeg(tool):
    """Stop with one plain line when ffmpeg or ffprobe is not installed."""
    import shutil
    miss = [x for x in ("ffmpeg", "ffprobe") if not shutil.which(x)]
    if miss:
        sys.exit(f"qc.py: {' and '.join(miss)} not found on PATH. Install ffmpeg (apt-get install ffmpeg, or "
                 "brew install ffmpeg); every script in this skill needs it")

def colour_flashes(f, fps, say, vals):
    """Frames whose COLOUR jumps and comes straight back: one to three frames that differ from the frame before
    them by 40 levels or more of ADDED light in the mean of a colour channel, while the frames on either side are the same picture
    (within 14). A saturated red frame on a dark shot moves the mean brightness by a few levels only, so `flicker`
    (luma) does not see it; two of them 0.1 s apart are a strobe. One is a note (the film's one flash); two or
    more are a WARN, with their times."""
    try:
        import numpy as np
    except ImportError:
        return
    raw = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-i", f, "-an", "-vf",
                          "scale=32:18,scale=in_range=tv:out_range=pc,format=rgb24", "-f", "rawvideo", "-"], capture_output=True).stdout
    n = len(raw) // 1728
    if n < 5:
        return
    m = np.frombuffer(raw[:n * 1728], np.uint8).reshape(n, 576, 3).astype(float).mean(1)
    d = lambda a, b: float(np.abs(m[a] - m[b]).max())
    up = lambda a, b: float((m[a] - m[b]).max())              # light ADDED in a channel: a black strobe insert only takes away
    hits, k = [], 1
    while k < n - 1:
        if up(k, k - 1) >= 40:
            for r in (1, 2, 3):                               # the run k .. k+r-1, back on the same picture at k+r
                if k + r < n and d(k + r, k - 1) < 14 and all(up(j, k - 1) >= 40 for j in range(k, k + r)):
                    hits.append((k, r))
                    k += r
                    break
        k += 1
    vals["colour_flashes"] = [round(a / fps, 3) for a, _ in hits]
    if not hits:
        say(True, "colour flash", "no run of 1-3 frames whose colour jumps and returns to the same picture")
        return
    txt = (f"{len(hits)} run(s) of 1-3 frames whose colour jumps by 40 levels or more and returns to the same picture, at "
           + ", ".join(f"{a / fps:.2f} s" + (f" ({r} frames)" if r > 1 else "") for a, r in hits[:12])
           + (f" and {len(hits) - 12} more" if len(hits) > 12 else ""))
    if len(hits) > 1:
        say("WARN", "colour flash", txt + ": each is a flash the light/dark test can miss (a saturated frame barely moves the "
            "mean brightness). A film has one flash (rule 3): if these are in the source, trim the clip to leave them out")
    else:
        say(None, "colour flash", txt + ": the film's one flash if the edit list asks for one; otherwise a stray frame in a source, look at it")


def flicker(f, fps, say, vals):
    """The worst second for whole-picture light/dark alternations. One alternation = mean brightness moving by a
    tenth of full scale or more and coming back (two opposite swings). Over 3 a second is a WARN."""
    try:
        import numpy as np
    except ImportError:
        say(None, "flicker", "not measured: needs numpy")
        return
    raw = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-i", f, "-an", "-vf",
                          "scale=32:18,scale=in_range=tv:out_range=pc,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
    y = np.frombuffer(raw[:len(raw) // 576 * 576], np.uint8).reshape(-1, 576).astype(float).mean(1)
    if len(y) < 3:
        say(None, "flicker", "too short to measure")
        return
    sw, ref, last = [], y[0], 0                               # swings: (frame, +1 / -1), each at least 25.5 levels from the last turn
    for k in range(1, len(y)):
        d = y[k] - ref
        if abs(d) >= 25.5:
            sg = 1 if d > 0 else -1
            if sg != last:
                sw.append(k)
                last = sg
            ref = y[k]
        elif (last > 0 and y[k] > ref) or (last < 0 and y[k] < ref):
            ref = y[k]
    worst, at = 0.0, None
    n = int(round(fps))
    for i, k in enumerate(sw):
        c = sum(1 for j in sw[i:] if j < k + n)
        if c / 2 > worst:
            worst, at = c / 2, k / fps
    vals["flicker_per_s"] = worst
    txt = (f"at most {worst:g} light/dark alternation(s) of the whole picture in any second" + (f" (from {at:.2f} s)" if at is not None else ""))
    if worst > 3:
        say("WARN", "flicker", txt + ": over 3 a second is the rate photosensitivity guidance warns about. Thin the strobe or the burst "
            "there, or tell Joe and let him decide. A rough whole-frame measure, not a certified test")
    else:
        say(True, "flicker", txt)


def freezes(f, edl_path, fps, say, vals):
    """A still picture inside a moving video shot. Spans come from render.py --plan; photos, freezes, blacks, bars
    and the end card are left out, and so is a frame either side of every cut."""
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    r = subprocess.run([sys.executable, os.path.join(here, "render.py"), edl_path, "--plan"], capture_output=True, text=True)
    try:
        plan = json.loads(r.stdout)
        clips = json.load(open(edl_path, encoding="utf-8"))["clips"]
    except (ValueError, KeyError, OSError):
        say(None, "freeze", "not checked: render.py --plan failed for " + edl_path)
        return
    spans = []
    for sg in plan["segments"]:
        c = clips[sg["clip"]] if sg["clip"] < len(clips) else {}
        if sg.get("kind") != "clip" or sg.get("still") or sg.get("burst") or c.get("freeze") or "src" not in sg:
            continue
        spans.append((sg["start"] + 1.5 / fps, sg["start"] + sg["dur"] - 1.5 / fps, sg["clip"]))
    if not spans:
        say(None, "freeze", "no moving video shot in the edit list (photos, blacks and freezes stand still on purpose)")
        return
    err = run(["ffmpeg", "-hide_banner", "-nostdin", "-i", f, "-an", "-vf", "freezedetect=n=0.001:d=0.2", "-f", "null", "-"]).stderr
    st = [float(x) for x in re.findall(r"freeze_start: (-?[\d.]+)", err)]
    en = [float(x) for x in re.findall(r"freeze_end: (-?[\d.]+)", err)]
    en += [spans[-1][1]] * (len(st) - len(en))
    hits = []
    for a_, b_ in zip(st, en):
        for s0, s1, ci in spans:
            lo, hi = max(a_, s0), min(b_, s1)
            if hi - lo >= 0.2:
                hits.append((round(lo, 2), round(hi, 2), ci))
    vals["freeze"] = [[a_, b_] for a_, b_, _ in hits]
    if hits:
        say("WARN", "freeze", "; ".join(f"{a_:.2f}-{b_:.2f} s in clips[{ci}]" for a_, b_, ci in hits[:6])
            + (f" and {len(hits) - 6} more" if len(hits) > 6 else "") + ": the picture stands still inside a video shot. A source "
            "that did not decode, repeated frames, or a truly locked-off shot: look at those frames")
    else:
        say(True, "freeze", f"no still picture inside the {len(spans)} moving video shot(s)")


def main():
    if any(x in ("-h", "--help") for x in sys.argv[1:]):
        print(__doc__)
        return 0
    need_ffmpeg("qc.py")
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    def opt(n, d):
        return sys.argv[sys.argv.index(n) + 1] if n in sys.argv else d
    vals = [sys.argv[sys.argv.index(n) + 1] for n in ("--lufs", "--tp", "--edl") if n in sys.argv and sys.argv.index(n) + 1 < len(sys.argv)]
    edl_path = sys.argv[sys.argv.index("--edl") + 1] if "--edl" in sys.argv and sys.argv.index("--edl") + 1 < len(sys.argv) else None
    a = [x for x in a if x not in vals]
    if len(a) != 1:
        sys.exit(__doc__.split("\n\n")[0])
    f, target, ceil = a[0], float(opt("--lufs", -14.0)), float(opt("--tp", -1.0))
    j = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", f]).stdout or "{}")
    v = next((s for s in j.get("streams", []) if s["codec_type"] == "video"), None)
    au = next((s for s in j.get("streams", []) if s["codec_type"] == "audio"), None)
    if not v:
        sys.exit(f"qc.py: no video in {f}")
    res, fails, checks, vals = [], 0, [], {"target_lufs": target, "ceiling": ceil}

    def say(ok, name, text):
        nonlocal fails
        fails += ok is False
        checks.append({"name": name, "status": "WARN" if ok == "WARN" else "PASS" if ok else "NOTE" if ok is None else "FAIL",
                       "text": text})
        res.append(f"{'WARN' if ok == 'WARN' else 'PASS' if ok else 'NOTE' if ok is None else 'FAIL'}  {name:11s} {text}")

    w, h = v["width"], v["height"]
    num, den = map(int, v["r_frame_rate"].split("/"))
    fps = num / den
    an, ad = map(int, (v.get("avg_frame_rate") or "0/1").split("/"))
    vfr = ad and abs(an / ad - fps) > 0.01 * fps
    common = any(abs(fps - c) < 0.01 for c in (23.976, 24, 25, 29.97, 30, 50, 59.94, 60))
    tags = (v.get("color_space"), v.get("color_transfer"), v.get("color_primaries"))
    vals.update(width=w, height=h, fps=round(fps, 3))
    okpic = (min(w, h) >= 1080 or "--draft" in sys.argv) and v.get("sample_aspect_ratio", "1:1") in ("1:1", "0:1") \
        and tags == ("bt709",) * 3 and common and not vfr and v.get("pix_fmt") == "yuv420p"
    say(okpic, "picture", f"{w}x{h} {fps:.3f} fps{' VARIABLE' if vfr else ''} {v.get('pix_fmt')} "
        f"tags {'/'.join(str(t) for t in tags)}")
    head = open(f, "rb").read(4 * 1024 * 1024)
    front = b"moov" in head and (b"mdat" not in head or head.index(b"moov") < head.index(b"mdat"))
    say(v["codec_name"] == "h264" and (not au or au["codec_name"] == "aac") and front, "container",
        f"{v['codec_name']} + {au['codec_name'] if au else 'no audio'}, moov {'at the front' if front else 'NOT at the front'}")
    vs = float(v.get("start_time", 0) or 0)
    vd = float(v.get("duration", 0) or j["format"].get("duration", 0))
    if not au:
        say(False, "audio", "no audio stream")
    else:
        r = run(["ffmpeg", "-hide_banner", "-nostdin", "-i", f, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"]).stderr
        tail = r[r.rfind("Summary:"):]
        I = float(re.search(r"I:\s+(-?[\d.]+) LUFS", tail).group(1))
        tp = float(re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", tail).group(1).replace("-inf", "-99"))
        lra = float(re.search(r"LRA:\s+(-?[\d.]+) LU", tail).group(1))
        sd = run(["ffmpeg", "-hide_banner", "-nostdin", "-i", f, "-vn", "-af", "silencedetect=noise=-60dB:d=1", "-f",
                  "null", "-"]).stderr
        st = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", sd)]
        en = [float(x) for x in re.findall(r"silence_end: (-?[\d.]+)", sd)] + [vd]
        sil = [(max(a_, 0), b_) for a_, b_ in zip(st, en) if b_ - max(a_, 0) >= 1]
        tot = sum(b_ - a_ for a_, b_ in sil)
        vals.update(lufs=I, true_peak=tp, lra=lra, silence=[[round(a_, 2), round(b_, 2)] for a_, b_ in sil])
        spans = ", ".join(f"{a_:.1f}-{b_:.1f}" for a_, b_ in sil[:6]) + (" ..." if len(sil) > 6 else "")
        if "--guide" in sys.argv:
            if I > -69:
                say(abs(I - target) <= 1.0, "loudness", f"{I:.1f} LUFS for what sounds (speech and effects; silence is "
                    f"gated out; target {target:g} +-1)")
            else:
                say(None, "loudness", "silent: nothing to level")
            say(None, "silence", f"{tot:.1f} s of {vd:.1f} s" + (f" ({spans})" if sil else "") + ": guide track left "
                "out. This is a PICTURE LOCK for Joe to add sound to, not a finished film: say so when you send it")
        else:
            if tot >= 1:
                say(None, "silence", f"{tot:.1f} s of {vd:.1f} s ({spans}): meant? A film cut to a guide track is "
                    "checked with --guide")
            say(abs(I - target) <= 0.5, "loudness", f"{I:.1f} LUFS (target {target:g} +-0.5), range {lra:.1f} LU"
                + (". Silent on purpose (guide track left out)? Run with --guide" if I < -40 else ""))
        say(tp <= ceil + 0.05, "true peak", f"{tp:.1f} dBTP (ceiling {ceil:g})")
        pk = run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "packet=pts_time,duration_time",
                  "-of", "csv=p=0", f]).stdout.split()
        pts = [tuple(float(x) for x in l.split(",")[:2]) for l in pk if l and l[0] in "-0123456789" and "N/A" not in l]
        gaps = [(round(p0 + d0, 4), round(p1 - p0 - d0, 4)) for (p0, d0), (p1, _) in zip(pts, pts[1:]) if abs(p1 - p0 - d0) > 0.001]
        say(not gaps, "audio gaps", f"{len(gaps)} of {len(pts)} packets not contiguous" + (f": first at {gaps[0][0]} s ({gaps[0][1] * 1000:+.0f} ms)" if gaps else ""))
        a_end = pts[-1][0] + pts[-1][1] if pts else 0
        a_start = max(pts[0][0], 0) if pts else 0
        slack = 1 / fps + 1024 / float(au.get("sample_rate", 48000)) + 0.005
        say(abs(vs) < 0.001 and abs(a_start) <= 0.03 and abs((vs + vd) - a_end) <= slack, "sync frame",
            f"video starts {vs:.3f} s, audio {a_start:.3f} s; video ends {vs + vd:.3f} s, audio {a_end:.3f} s")
    r = run(["ffmpeg", "-hide_banner", "-nostdin", "-i", f, "-an", "-vf", "scale=320:-2,blackdetect=d=0.03:pix_th=0.08",
             "-f", "null", "-"]).stderr
    bl = re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", r)
    vals["black"] = [[round(float(s_), 2), round(float(e_), 2)] for s_, e_ in bl]
    say(None, "black", ", ".join(f"{float(s):.2f}-{float(e):.2f}" for s, e in bl) if bl else "none")
    try:
        import os
        import numpy as np
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import picture as pic
        rate = 2.0 if vd <= 90 else 180.0 / vd
        p = subprocess.Popen(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-i", f, "-an", "-vf",
                              f"fps={rate:.4f},scale=in_range=tv:out_range=pc,format=gray", "-f", "rawvideo", "-"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        hits, k, bars, bands, lit = [], 0, {}, [], 0
        while True:
            buf = p.stdout.read(w * h)
            if len(buf) < w * h:
                break
            y_ = np.frombuffer(buf, np.uint8).reshape(h, w)
            found = pic.edge_scan(y_)
            full, bd = pic.bar_scan(y_)                    # bars of any depth, matte ones too
            if bd:
                lit += 1
                bands.append(bd)
            for b_ in full:
                bars.setdefault(b_["side"], []).append(b_)
                if not any(x["kind"] == "bar" and x["side"] == b_["side"] for x in found):
                    found.append(b_)
            if found:
                hits.append((k / rate, found))
            k += 1
        p.stdout.close()
        p.wait()
        # A letterboxed or pillarboxed film: the same bar, ending on a hard line, on a quarter of the frames with
        # picture or more, and on nearly all of them nothing but flat dark down to that depth (where the picture
        # beside the bar is dark the hard line cannot be seen, but the band is still there)
        whole = {}
        for s_, v_ in bars.items():
            d_ = int(np.median([b_["depth"] for b_ in v_]))
            same = [b_ for b_ in v_ if abs(b_["depth"] - d_) <= 3]
            if lit and len(same) >= max(0.25 * lit, 2) and sum(bd.get(s_, 0) >= d_ - 1 for bd in bands) >= 0.9 * lit:
                whole[s_] = (d_, int(np.median([b_["level"] for b_ in same])), len(same))
        if whole:
            say("WARN", "edges", "; ".join(f"a bar {d_} px deep (level {l_}) along the whole {s_} edge, on every frame with picture "
                                           f"(its hard edge shows on {n_} of {lit})" for s_, (d_, l_, n_) in whole.items())
                + f": the film is {'letterboxed' if set(whole) & {'top', 'bottom'} else 'pillarboxed'}. Joe's films fill their "
                "frame: the source carries the bars (crop it with \"focus\"/\"size\", or pick the clean original) or the "
                "film's \"size\" does not match the footage")
        elif not hits:
            say(True, "edges", f"no black bar or wedge at an edge or corner, at any depth ({k} frames read at full size)")
        else:
            runs = []                                      # frames in a row with the same kind of finding are one stretch
            for t, found in hits:
                key = tuple(sorted({(x["kind"], x["side"]) for x in found}))
                if runs and runs[-1][2] == key and t - runs[-1][1] <= 1.01 / rate:
                    runs[-1][1] = t
                else:
                    runs.append([t, t, key, found])
            say(None, "edges", "; ".join(f"{a_:.1f}" + (f"-{b_:.1f}" if b_ > a_ else "") + f" s {pic.edge_text(fd)}"
                                         for a_, b_, _, fd in runs[:6]) + (f" and {len(runs) - 6} more" if len(runs) > 6 else "")
                + ". Meant (a pillar or fisheye insert, a split on black)? Otherwise look at those frames")
    except ImportError:
        say(None, "edges", "not scanned: needs numpy (python3 -m pip install numpy)")
    flicker(f, fps, say, vals)
    colour_flashes(f, fps, say, vals)
    if edl_path:
        freezes(f, edl_path, fps, say, vals)
    left = ("faces at phone size, title safe area, caption clipping. Sound a listener would catch (clicks, the hole, "
            "mono, the drop, masked effects, speech against music): run sound_qc.py <film> --edl <edl>")
    if "--json" in sys.argv:
        print(json.dumps({"film": f, "duration": round(vd, 3), "ok": not fails, "fails": int(fails), "checks": checks,
                          "values": vals, "not_checked": left}, indent=1))
        sys.exit(1 if fails else 0)
    print(f"{f}  {vd:.2f} s")
    print("\n".join(res))
    print("not checked: " + left)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    try:                                                 # "<script> -h | head": the reader left; no traceback
        code = main()
        sys.stdout.flush()
    except BrokenPipeError:
        import os as _os
        _os.dup2(_os.open(_os.devnull, _os.O_WRONLY), sys.stdout.fileno())
        code = 0
    sys.exit(code)
