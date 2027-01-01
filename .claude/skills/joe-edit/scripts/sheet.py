#!/usr/bin/env python3
"""sheet.py <edl.json> <film.mp4> <outdir> [--levels levels.json | --no-levels] [--tile 480] [--rows 5]
The per-cut sheet: EVERY segment of the film on its own row, so no shot reaches Joe unseen.

  one row per segment   its first, middle and last frame (3 tiles of --tile px across; beside a transition the
                        first or last tile is taken just inside it, so the tile shows the shot, not the blur), so a move, a ramp or a
                        face leaving its box shows between the three
  a burst               on a row of its own, one tile per burst shot (6 across at half size)
  the label             clip index, start-end and length, look, darkest 1% / brightest 1%, the level of the darkest
                        face the edit list names ("face", "faces"), "others" = the darkest face the detector found
                        besides, and "FACE UNDER 50" / "FACE UNDER 40" / "OTHER FACE UNDER 40" / "MILKY" /
                        "CLIPPED" where the numbers say so
  the face box          drawn on the middle tile where the renderer measured the face: green = 50 or more,
                        amber = under 50, red = under 40 (luma 0-255, after the grade)

Pages hold --rows segments (default 5) and are written as <outdir>/cut-01.jpg, cut-02.jpg ...; read every page.
<outdir>/sheet.json lists each segment with its page, row and numbers ("tiles" is the count of frames drawn).

The segments come from `render.py <edl> --plan`, the levels from `render.py <edl> <film> --levels --json` (run
here unless --levels gives its saved output or --no-levels skips it: the labels then carry no numbers and no box
is drawn). The film must be the film of this edit list, draft or full. Needs ffmpeg and numpy.
Exit 0 when every segment has its tiles, 1 when one could not be read, 2 on a bad call."""
import json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = os.path.join(os.path.dirname(HERE), "fonts", "BebasNeue-Regular.ttf")
LABEL_H = 30
FLOOR, DARK, MILKY, CLIPPED = 50, 40, 20, 250


def die(msg, code=2):
    print("sheet.py: " + msg, file=sys.stderr)
    sys.exit(code)


def opt(args, name, default=None):
    if name in args:
        k = args.index(name)
        if k + 1 >= len(args):
            die(f"{name} needs a value")
        v = args[k + 1]
        del args[k:k + 2]
        return v
    return default


def plan_of(edl_path):
    r = subprocess.run([sys.executable, os.path.join(HERE, "render.py"), edl_path, "--plan"], capture_output=True, text=True)
    try:
        return json.loads(r.stdout)
    except ValueError:
        die("render.py --plan failed for " + edl_path + ":\n" + (r.stderr or r.stdout)[-600:])


def levels_of(edl_path, film):
    r = subprocess.run([sys.executable, os.path.join(HERE, "render.py"), edl_path, film, "--levels", "--json"],
                       capture_output=True, text=True)
    try:
        return json.loads(r.stdout)
    except ValueError:
        print("sheet.py: no levels (render.py --levels failed: " + (r.stderr or r.stdout).strip()[-200:] + "); the sheet has "
              "no numbers and no face boxes", file=sys.stderr)
        return None


def grab(film, frames, tw):
    """{frame number: HxWx3 uint8} for the frame numbers asked, read in passes of 100 (one decode of the film each)."""
    import numpy as np
    pr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,nb_frames",
                         "-of", "json", film], capture_output=True, text=True)
    try:
        st = json.loads(pr.stdout)["streams"][0]
        w, h = int(st["width"]), int(st["height"])
    except (ValueError, KeyError, IndexError):
        die(f"cannot read {film}")
    th = int(round(tw * h / w / 2)) * 2
    want, out = sorted(set(frames)), {}
    for k in range(0, len(want), 100):
        part = want[k:k + 100]
        sel = "+".join(f"eq(n\\,{n})" for n in part)
        p = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", film, "-an", "-vf",
                            f"select='{sel}',scale={tw}:{th}:flags=area", "-vsync", "0", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           capture_output=True)
        buf = np.frombuffer(p.stdout, np.uint8)
        got = len(buf) // (tw * th * 3)
        for n, fr in zip(part, buf[:got * tw * th * 3].reshape(got, th, tw, 3)):
            out[n] = fr
    return out, tw, th


def box_on(img, box, col, t=3):
    h, w = img.shape[:2]
    x0, y0, x1, y1 = (int(round(max(0.0, min(1.0, v)) * s)) for v, s in zip(box, (w, h, w, h)))
    x1, y1 = max(x1, x0 + 2), max(y1, y0 + 2)
    img[y0:y0 + t, x0:x1] = col
    img[max(y1 - t, 0):y1, x0:x1] = col
    img[y0:y1, x0:x0 + t] = col
    img[y0:y1, max(x1 - t, 0):x1] = col


def esc(s):
    return "".join(ch if ch.isalnum() or ch in " .-_[]>/+%#" else " " for ch in s)


def trans_half(clips, segs, sg, fps, nf, side):
    """Frames of this segment taken up by a transition at its start (side 0) or its end (side 1): one more than
    half the transition, 0 when there is none, never more than a third of the segment."""
    k = segs.index(sg)
    if side == 0:
        first = k == 0 or segs[k - 1]["clip"] != sg["clip"]
        c = clips[sg["clip"]] if first and sg["clip"] < len(clips) else {}
    else:
        nx = segs[k + 1] if k + 1 < len(segs) else None
        c = clips[nx["clip"]] if nx and nx["clip"] != sg["clip"] and nx["clip"] < len(clips) else {}
    if not isinstance(c, dict) or not c.get("trans"):
        return 0
    try:
        half = int(round(float(c.get("trans_dur", 0.2)) * fps / 2))
    except (TypeError, ValueError):
        half = int(round(0.1 * fps))
    return min(max(half, 1) + 1, nf // 3)


def main():
    args = sys.argv[1:]
    if not args or "-h" in args or "--help" in args:
        print(__doc__)
        return 0
    lev_path = opt(args, "--levels")
    try:
        tile, per = int(opt(args, "--tile", 480)), int(opt(args, "--rows", 5))
    except ValueError:
        die("--tile and --rows take whole numbers")
    no_lev = "--no-levels" in args
    args = [a for a in args if a != "--no-levels"]
    if len(args) != 3 or [a for a in args if a.startswith("--")] or tile < 120 or per < 1:
        die(__doc__.split("\n")[0])
    edl_path, film, outdir = args
    for p in (edl_path, film):
        if not os.path.isfile(p):
            die(f"no such file: {p}")
    try:
        import numpy as np
    except ImportError:
        die("needs numpy (python3 -m pip install numpy)")
    try:
        clips = json.load(open(edl_path, encoding="utf-8"))["clips"]
    except (OSError, ValueError, KeyError) as e:
        die(f"cannot read the edit list {edl_path}: {e}")
    plan = plan_of(edl_path)
    num, den = (str(plan["fps"]).split("/") + ["1"])[:2]
    fps = float(num) / float(den)
    segs = plan["segments"]
    lev = None
    if lev_path:
        try:
            lev = json.load(open(lev_path, encoding="utf-8"))
        except (OSError, ValueError) as e:
            die(f"cannot read --levels {lev_path}: {e}")
    elif not no_lev:
        lev = levels_of(edl_path, film)
    rows_by = {}
    for r in (lev or {}).get("rows", []):
        rows_by[str(r.get("label"))] = r
    # ---- the rows of the sheet: one per segment, a burst as one row
    rows, k, sub = [], 0, {}
    while k < len(segs):
        sg = segs[k]
        c = clips[sg["clip"]] if sg["clip"] < len(clips) else {}
        if sg.get("burst"):
            run = []
            while k < len(segs) and segs[k].get("burst") and segs[k]["clip"] == sg["clip"]:
                run.append(segs[k])
                k += 1
            rows.append({"kind": "burst", "segs": run, "clip": sg["clip"], "c": c})
            continue
        rows.append({"kind": sg["kind"], "segs": [sg], "clip": sg["clip"], "c": c})
        k += 1
    total_f = int(plan.get("frames") or round(plan["total"] * fps))
    want = []
    for r in rows:
        r["tiles"] = []
        for j, sg in enumerate(r["segs"]):
            f0 = int(round(sg["start"] * fps))
            nf = max(int(sg.get("frames") or round(sg["dur"] * fps)), 1)
            f1 = min(f0 + nf - 1, total_f - 1)
            label = f"clips[{sg['clip']}]" + (f".burst[{j}]" if r["kind"] == "burst" else "")
            lv = rows_by.get(label)
            mid = f0 + nf // 2
            if lv and lv.get("t") is not None and f0 <= int(float(lv["t"]) * fps + 1e-6) <= f1:
                mid = int(float(lv["t"]) * fps + 1e-6)          # the frame the levels were read on: the box belongs there
            if c_signoff(clips, sg):
                mid = f0 + int(nf * 0.6)
            mid = min(max(mid, f0), f1)
            # a transition into or out of the clip blurs its first or last frames: step just inside it, so the tile
            # shows the shot (render.py trans_ks: half of "trans_dur", 0.2 s, on each side of the cut)
            t_in, t_out = trans_half(clips, segs, sg, fps, nf, +0), trans_half(clips, segs, sg, fps, nf, +1)
            a0, a1 = min(f0 + t_in, mid), max(f1 - t_out, mid)
            fr = [mid] if r["kind"] == "burst" else [a0, mid, a1]
            r["tiles"].append({"frames": fr, "lv": lv, "label": label, "f0": f0, "f1": f1})
            want += fr
    got, tw, th = grab(film, want, tile)
    missing = sorted(set(want) - set(got))
    # ---- compose the pages
    os.makedirs(outdir, exist_ok=True)
    W = tw * 3
    bt = (tw // 2, int(round(th / 2 / 2)) * 2)                   # a burst tile: half size, 6 across
    pages, info = [], []

    def colour(l):
        return (230, 60, 50) if l < DARK else (240, 170, 40) if l < FLOOR else (70, 210, 110)

    def tile_img(n, lv, size=None):
        img = got[n].copy() if n in got else np.full((th, tw, 3), 40, np.uint8)
        if lv:
            for f in lv.get("faces") or []:
                if isinstance(f.get("box"), (list, tuple)) and len(f["box"]) == 4 and isinstance(f.get("luma"), (int, float)):
                    box_on(img, f["box"], colour(f["luma"]))
        if size:                                                 # half size by 2x2 mean
            img = img[:th // 2 * 2, :tw // 2 * 2].reshape(th // 2, 2, tw // 2, 2, 3).mean((1, 3)).astype(np.uint8)
            img = img[:size[1], :size[0]]
        return img

    for p0 in range(0, len(rows), per):
        chunk = rows[p0:p0 + per]
        strips, labels, y = [], [], 0
        for ri, r in enumerate(chunk):
            sg0, sgl = r["segs"][0], r["segs"][-1]
            start, end = sg0["start"], sgl["start"] + sgl["dur"]
            c = r["c"]
            lvs = [t["lv"] for t in r["tiles"] if t["lv"]]
            allf = [f for lv in lvs for f in (lv.get("faces") or []) if isinstance(f.get("luma"), (int, float))]
            faces = [f["luma"] for f in allf if f.get("role") in ("face", "faces")]     # the faces the edit list names
            other = [f["luma"] for f in allf if f.get("role") not in ("face", "faces")]  # faces the detector found
            face = min(faces) if faces else None
            p1 = max((lv["p1"] for lv in lvs if isinstance(lv.get("p1"), (int, float))), default=None)
            p99 = max((lv["p99"] for lv in lvs if isinstance(lv.get("p99"), (int, float))), default=None)
            look = next((lv.get("look") for lv in lvs if lv.get("look")), None)
            flags = []
            if face is not None and face < DARK:
                flags.append("FACE UNDER 40")
            elif face is not None and face < FLOOR:
                flags.append("FACE UNDER 50")
            if other and min(other) < DARK:
                flags.append("OTHER FACE UNDER 40")
            if p1 is not None and p1 > MILKY and r["kind"] not in ("black", "bars"):
                flags.append("MILKY")
            if p99 is not None and p99 > CLIPPED:
                flags.append("CLIPPED")
            what = ("burst x%d" % len(r["segs"]) if r["kind"] == "burst" else
                    "end card" if c.get("signoff") else r["kind"] if r["kind"] != "clip" else
                    os.path.basename(str(sg0.get("src", "")))[:22] + (" %.2f-%.2f" % (sg0["in"], sg0["out"]) if "in" in sg0 and "out" in sg0 and not sg0.get("still") else ""))
            text = "clips[%d]  %05.2f-%05.2f  %.2fs  %s" % (r["clip"], start, end, end - start, what)
            if look:
                text += "  look " + str(look)
            if p1 is not None and p99 is not None:
                text += "  p1 %d p99 %d" % (p1, p99)
            text += ("  face %d" % face if face is not None else "  no face box" if lvs else "")
            if other:
                text += "  others %d" % min(other)
            if flags:
                text += "  ! " + " ".join(flags)
            if r["kind"] == "burst":
                imgs = [tile_img(t["frames"][0], t["lv"], bt) for t in r["tiles"]]
                lines = [imgs[i:i + 6] for i in range(0, len(imgs), 6)]
                hh = bt[1] * len(lines)
                strip = np.full((hh, W, 3), 18, np.uint8)
                for li, line in enumerate(lines):
                    for xi, im in enumerate(line):
                        strip[li * bt[1]:li * bt[1] + im.shape[0], xi * bt[0]:xi * bt[0] + im.shape[1]] = im
            else:
                t = r["tiles"][0]
                strip = np.concatenate([tile_img(t["frames"][0], None), tile_img(t["frames"][1], t["lv"]),
                                        tile_img(t["frames"][2], None)], 1)
            if r["kind"] in ("black", "bars") and not c.get("signoff"):
                strip = strip[:max(th // 4, 40)]                 # a black gap needs no full row
            bar = np.full((LABEL_H, W, 3), 18, np.uint8)
            if flags:
                bar[:, :8] = (230, 60, 50)
            labels.append((y, text))
            strips += [bar, strip]
            y += LABEL_H + strip.shape[0]
            n_t = sum(len(t["frames"]) for t in r["tiles"])
            n_ok = sum(f in got for t in r["tiles"] for f in t["frames"])
            info.append({"clip": r["clip"], "kind": r["kind"], "start": round(start, 3), "dur": round(end - start, 3),
                         "page": len(pages) + 1, "row": ri + 1, "tiles": n_ok, "tiles_wanted": n_t, "look": look,
                         "p1": p1, "p99": p99, "face": face, "other_faces": min(other) if other else None, "flags": flags, "segments": len(r["segs"]),
                         "frames": [f for t in r["tiles"] for f in t["frames"]]})
        page = np.concatenate(strips, 0)
        if page.shape[0] % 2:
            page = np.concatenate([page, np.full((1, W, 3), 18, np.uint8)], 0)
        name = os.path.join(outdir, "cut-%02d.jpg" % (len(pages) + 1))
        vf = []
        for i, (yy, text) in enumerate(labels):
            tf = os.path.join(outdir, ".label-%d.txt" % i)
            with open(tf, "w", encoding="utf-8") as f:
                f.write(esc(text))
            if os.path.isfile(FONT):
                vf.append(f"drawtext=fontfile='{FONT}':textfile='{tf}':x=14:y={yy + 5}:fontsize={LABEL_H - 8}:fontcolor=white")
        q = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{page.shape[0]}",
                            "-i", "-", "-frames:v", "1", "-q:v", "3"] + (["-vf", ",".join(vf)] if vf else []) + [name],
                           input=page.tobytes(), capture_output=True)
        for i in range(len(labels)):
            try:
                os.remove(os.path.join(outdir, ".label-%d.txt" % i))
            except OSError:
                pass
        if q.returncode:
            die("could not write " + name + ": " + q.stderr.decode(errors="replace")[-300:], 1)
        pages.append(name)
    n_seg = sum(x["segments"] for x in info)
    seen = sum(x["segments"] for x in info if x["tiles"] == x["tiles_wanted"])
    json.dump({"film": film, "edl": edl_path, "fps": fps, "pages": pages, "segments": n_seg, "segments_with_tiles": seen,
               "rows": info, "levels": bool(lev)}, open(os.path.join(outdir, "sheet.json"), "w"), indent=1)
    flagged = [x for x in info if x["flags"]]
    print(f"sheet: {seen} of {n_seg} segments have their tiles, on {len(pages)} page(s) of up to {per} rows "
          f"(first, middle, last frame; a burst is one row): {' '.join(pages)}")
    for x in flagged:
        print(f"  clips[{x['clip']}] at {x['start']:.2f} s (page {x['page']} row {x['row']}): " + ", ".join(x["flags"]))
    if not lev:
        print("  no levels: labels carry no numbers and no face box is drawn")
    print("Read every page. Nothing here was watched in motion.")
    if missing:
        print(f"sheet.py: {len(missing)} frame(s) could not be read from {film} (is this the film of this edit list?)", file=sys.stderr)
        return 1
    return 0


def c_signoff(clips, sg):
    c = clips[sg["clip"]] if sg["clip"] < len(clips) else {}
    return bool(c.get("signoff"))


if __name__ == "__main__":
    try:                                                 # "<script> -h | head": the reader left; no traceback
        code = main()
        sys.stdout.flush()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        code = 0
    sys.exit(code)
