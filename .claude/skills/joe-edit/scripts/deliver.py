#!/usr/bin/env python3
"""deliver.py <edl.json> <film.mp4> <outdir> [--sections sections.json] [--name slug] [--title T] [--date D]
              [--note N] [--role R] [--year Y] [--poster-at T] [--preview-at T] [--site DIR] : the delivery set
              for a finished film

Writes, into <outdir> (never into the site: Joe or Claude copies them when the film is approved):
  <slug>.mp4            the file the site page plays: the `site` preset of style.json (short side capped at 1080,
                        crf 22, capped at 6 Mbit/s). If `<film>.site.mp4` is beside the film (render.py made it from
                        `"deliver": ["master", "site"]`) it is copied; else it is encoded here from <film>
  <slug>-preview.mp4    6 s from the drop, 960 px on the long side, 30 fps at most: the hover preview
  <slug>.jpg            poster, 1600 px wide: the middle of the first shot after the drop (or --poster-at T)
  <slug>-cover-3x4.jpg  the same frame cropped 3:4, which is how a profile grid shows a cover. Centred on the
                        shot's face box when the edit list names one. LOOK at it: a crop can cut a head
  <slug>.post.txt       what goes with the post: title, length, music credit and licence as the edit list has them,
                        and what has not been checked
and PRINTS the line for the site's film list (window.FILMS in film.html) and where each file goes. It never
edits a site file.

The drop is the first drop of --sections moved onto the film's timeline (music.at - music.start); without
--sections it is the end of the first `black` hole, else a third of the way in. The master stays out of the
repository. A site file over 50 MB is a WARN and over 100 MB an error (the host rejects it).
A name already on the site. The site's film/ and web/film/ folders (--site DIR, default the repository this skill
sits in) are looked at first. When <slug>.mp4, <slug>-preview.mp4 or <slug>.jpg is already there, copying would
replace a published film: without --name the set is written as <slug>-recut (then -recut-2 ...) and a WARN says
so; with --name the name is kept and the WARN names each file that would be replaced. The copy line says for each
target whether it is new.
Not made here: a vertical or 4:5 feed version (that is a second render: `"format"` in the edit list, on request).
"""
import json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
STYLE = json.load(open(os.path.join(HERE, "..", "style.json")))


def die(m):
    sys.exit("deliver.py: " + m)


def ff(a):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y"] + a, capture_output=True, text=True)
    if r.returncode:
        die("ffmpeg failed: " + r.stderr.strip()[-400:])


def main():
    av = sys.argv[1:]
    if any(x in ("-h", "--help") for x in av):
        print(__doc__)
        return
    opts, pos, i = {}, [], 0
    names = ("--sections", "--name", "--title", "--date", "--note", "--role", "--year", "--poster-at", "--preview-at", "--site")
    while i < len(av):
        if av[i] in names:
            if i + 1 >= len(av):
                die(av[i] + " needs a value")
            opts[av[i]] = av[i + 1]; i += 2
        elif av[i].startswith("--"):
            die("unknown option " + av[i] + "   (-h for help)")
        else:
            pos.append(av[i]); i += 1
    if len(pos) != 3:
        die("usage: deliver.py <edl.json> <film.mp4> <outdir> [--sections s.json] [--name slug] [--title T]   (-h for help)")
    edl_path, film, outdir = pos
    try:
        edl = json.load(open(edl_path, encoding="utf-8"))
    except (OSError, ValueError) as ex:
        die("cannot read %s: %s" % (edl_path, ex))
    if not os.path.isfile(film):
        die("no film at " + film)
    pr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate:format=duration",
                         "-of", "json", film], capture_output=True, text=True)
    try:
        j = json.loads(pr.stdout)
        w, h = int(j["streams"][0]["width"]), int(j["streams"][0]["height"])
        n, _, d = j["streams"][0]["r_frame_rate"].partition("/")
        fps, dur = float(n) / float(d or 1), float(j["format"]["duration"])
    except (ValueError, KeyError, IndexError):
        die("cannot read " + film)
    stem = os.path.splitext(os.path.basename(film))[0]
    for suf in (".master", ".site", ".draft"):
        if stem.endswith(suf):
            if suf == ".draft":
                die("this is a draft render: deliver the finished film")
            stem = stem[:-len(suf)]
    title = opts.get("--title") or re.sub(r"[-_]+", " ", stem).strip()
    slug = opts.get("--name") or re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "film"
    # a film of that name already on the site: following the copy line would replace it
    site_root = opts.get("--site") or os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
    targets = lambda sl: [("film", sl + ".mp4"), ("film", sl + "-preview.mp4"), (os.path.join("web", "film"), sl + ".jpg")]
    taken = lambda sl: [os.path.join(d, f) for d, f in targets(sl) if os.path.exists(os.path.join(site_root, d, f))]
    clash, first = taken(slug), slug
    if clash and not opts.get("--name"):
        k = 1
        while taken(first + "-recut" + ("" if k == 1 else "-%d" % k)):
            k += 1
        slug = first + "-recut" + ("" if k == 1 else "-%d" % k)
    os.makedirs(outdir, exist_ok=True)
    P = lambda name: os.path.join(outdir, name)

    # where the drop is on the film
    m = edl.get("music") if isinstance(edl.get("music"), dict) else {}
    drop, how = None, ""
    if "--preview-at" in opts:
        drop, how = float(opts["--preview-at"]), "--preview-at"
    elif "--sections" in opts:
        try:
            sec = json.load(open(opts["--sections"], encoding="utf-8"))
            off = float(m.get("at", 0) or 0) - float(m.get("start", 0) or 0)
            ds = [float(x) + off for x in sec.get("drops") or [] if 0 <= float(x) + off < dur - 1]
            if ds:
                drop, how = ds[0], "the first drop of --sections"
        except (OSError, ValueError, TypeError):
            die("--sections must be the output of sections.py")
    if drop is None:
        t = 0.0
        pl = subprocess.run([sys.executable, os.path.join(HERE, "render.py"), edl_path, "--plan"], capture_output=True, text=True)
        try:
            for sg in json.loads(pl.stdout)["segments"]:
                if sg["kind"] == "black" and 0 < sg["start"] < dur * 0.6:
                    drop, how = sg["start"] + sg["dur"], "the end of the first black hole"
                    break
        except (ValueError, KeyError):
            pass
        if drop is None:
            drop, how = dur / 3, "a third of the way in (no --sections, no hole)"
    plen = min(6.0, dur)
    p0 = max(0.0, min(drop, dur - plen))

    # 1. the site file
    site = P(slug + ".mp4")
    beside = os.path.join(os.path.dirname(os.path.abspath(film)), stem + ".site.mp4")
    ps = STYLE["delivery"]["presets"]["site"]
    if os.path.isfile(beside) and os.path.abspath(beside) != os.path.abspath(film):
        shutil.copyfile(beside, site); made = "copied from " + os.path.basename(beside)
    elif film.endswith(".site.mp4"):
        shutil.copyfile(film, site); made = "copied"
    else:
        short = int(ps.get("max_short", 1080))
        vf = []
        if min(w, h) > short:
            vf = ["-vf", "scale=%s:flags=lanczos" % ("-2:%d" % short if w >= h else "%d:-2" % short)]
        mr = str(ps.get("maxrate", "6M"))
        ff(["-i", film] + vf + ["-c:v", "libx264", "-preset", str(ps.get("preset", "slow")), "-crf", str(ps.get("crf", 22)), "-maxrate", mr,
                                "-bufsize", "%dM" % (2 * int(re.sub(r"\D", "", mr) or 6)), "-bf", str(ps.get("bframes", 0)),
                                "-g", str(int(round(fps * float(ps.get("gop_s", 2))))), "-pix_fmt", "yuv420p",
                                "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
                                "-c:a", "aac", "-b:a", str(ps.get("audio", "192k")), "-movflags", "+faststart", site])
        made = "encoded from " + os.path.basename(film) + " (a second generation: for the cleanest file render with \"deliver\": [\"master\", \"site\"])"
    mb = os.path.getsize(site) / 1e6

    # 2. preview
    long_ = 960
    sc = "scale=%s:flags=lanczos" % ("%d:-2" % long_ if w >= h else "-2:%d" % long_)
    rate = fps / 2 if fps > 30.5 else fps
    ff(["-ss", "%.3f" % p0, "-i", film, "-t", "%.3f" % plen, "-vf", sc + ",fps=%g" % rate, "-c:v", "libx264", "-preset", "slow", "-crf", "27",
        "-maxrate", "900k", "-bufsize", "1800k", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", P(slug + "-preview.mp4")])

    # 3. poster and 3:4 cover: the middle of the first shot after the drop
    face = None
    if "--poster-at" in opts:
        pt = float(opts["--poster-at"])
    else:
        pt = min(dur - 0.1, drop + 0.5)
        pl = subprocess.run([sys.executable, os.path.join(HERE, "render.py"), edl_path, "--plan"], capture_output=True, text=True)
        try:
            for sg in json.loads(pl.stdout)["segments"]:
                if sg["kind"] == "clip" and not sg.get("burst") and sg["start"] >= drop - 0.5 / fps and sg["dur"] >= 0.4:
                    pt = sg["start"] + sg["dur"] / 2
                    c = edl["clips"][sg["clip"]]
                    fb = c.get("face") if isinstance(c.get("face"), list) else (c.get("faces") or [None])[0] if isinstance(c.get("faces"), list) else None
                    if isinstance(fb, list) and len(fb) == 4 and not (c.get("move") or c.get("punch") or c.get("crop")):
                        face = [float(v) for v in fb]
                    break
        except (ValueError, KeyError, IndexError, TypeError):
            pass
    ff(["-ss", "%.3f" % pt, "-i", film, "-frames:v", "1", "-vf", "scale=1600:-2:flags=lanczos", "-q:v", "3", P(slug + ".jpg")])
    cw = int(min(w, h * 3 / 4)) // 2 * 2
    ch = int(min(h, cw * 4 / 3)) // 2 * 2
    cx = (w - cw) / 2
    centred = "the middle of the frame"
    if face and w > cw:                                           # a face box is in source fractions; only a guide once the shot is reframed
        cx = max(0, min(w - cw, (face[0] + face[2]) / 2 * w - cw / 2)); centred = "the shot's face box"
    ff(["-ss", "%.3f" % pt, "-i", film, "-frames:v", "1", "-vf", "crop=%d:%d:%d:%d,scale=1080:-2:flags=lanczos" % (cw, ch, int(cx), (h - ch) // 2),
        "-q:v", "3", P(slug + "-cover-3x4.jpg")])

    # 4. the post text
    length = "%d:%02d" % (int(round(dur)) // 60, int(round(dur)) % 60)
    lic = m.get("licence") or m.get("_licence") or ""
    credit = m.get("credit") or m.get("_credit") or ""
    msrc = os.path.basename(str(m.get("src", ""))) if m else ""
    lines = [title, "", "%s · %s" % (length, opts.get("--role", "Shot + Edit")), ""]
    lines += ["Music: " + (credit or msrc or "none in the edit list")]
    lines += ["Licence: " + (lic or "NOT RECORDED. Do not post with a track Joe has no licence for: a muted or removed post is the usual result")] if m and not m.get("guide") else []
    lines += ["", "Upload: the instagram or youtube file from render.py (\"deliver\"), not the site file.",
              "Cover: %s-cover-3x4.jpg shows how the grid crops the poster frame (%.2f s, centred on %s). Look at it first." % (slug, pt, centred),
              "Not checked by any script: the caption wording, tags, the people who should be asked before they are posted."]
    open(P(slug + ".post.txt"), "w", encoding="utf-8").write("\n".join(lines) + "\n")

    # report
    js = lambda s_: json.dumps(str(s_), ensure_ascii=False)
    print("delivery set in %s" % outdir)
    print("  %-24s %.1f MB, %s" % (slug + ".mp4", mb, made))
    print("  %-24s %.2f MB, %.1f s from %.2f s (%s)" % (slug + "-preview.mp4", os.path.getsize(P(slug + "-preview.mp4")) / 1e6, plen, p0, how))
    print("  %-24s poster frame at %.2f s" % (slug + ".jpg", pt))
    print("  %-24s 3:4 crop centred on %s" % (slug + "-cover-3x4.jpg", centred))
    print("  %-24s post text" % (slug + ".post.txt"))
    if mb > 100:
        print("FAIL  the site file is %.0f MB: the host rejects a file over 100 MB. Raise crf in the site preset or shorten the film" % mb)
    elif mb > 50:
        print("WARN  the site file is %.0f MB: large for a repository. Consider a higher crf" % mb)
    if clash and slug != first:
        print("WARN  the site already has %s: copying a set named \"%s\" would replace a published film, so this set is named "
              "\"%s\". Give --name to choose another (or --name %s only if Joe wants the old film replaced)" % (", ".join(clash), first, slug, first))
    elif clash:
        print("WARN  the site already has %s: copying this set REPLACES that published film. Only with Joe's say-so; "
              "otherwise run again with another --name" % ", ".join(clash))
    print("\nFor the site, when Joe has approved the film (this tool does not touch the site):")
    print("  copy %s.mp4 and %s-preview.mp4 to film/, %s.jpg to web/film/, then add this line to window.FILMS in film.html:" % (slug, slug, slug))
    now = taken(slug)
    print("  on the site now: " + "; ".join("%s %s" % (os.path.join(d, f), "EXISTS (would be replaced)" if os.path.join(d, f) in now else "is new")
                                            for d, f in targets(slug)))
    print("  { title: %s, year: %s, date: %s, role: %s, length: %s,\n    note: %s,\n    poster: %s, preview: %s, video: %s }," % (
        js(title), js(opts.get("--year", "YEAR")), js(opts.get("--date", "DATE")), js(opts.get("--role", "Shot + Edit")), js(length),
        js(opts.get("--note", "ONE LINE ABOUT THE NIGHT")), js("web/film/%s.jpg" % slug), js("film/%s-preview.mp4" % slug), js("film/%s.mp4" % slug)))
    sys.exit(1 if mb > 100 else 0)


if __name__ == "__main__":
    main()
