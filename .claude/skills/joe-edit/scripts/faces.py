#!/usr/bin/env python3
"""faces.py <edl.json> [--write out.json] [--all] : find a "face" box for every clip of an edit that has none.

selects.json holds one box per ranked moment, read at its `face_t`; an edit list uses many clips it does not cover
(and on an already-cut source a box is only good until the next cut). This runs the same detector (YuNet,
models/yunet.onnx, needs onnxruntime) on three frames of every EDL clip without a "face" key (bursts are skipped:
too short to expose for), on the frame as shot and on a brightened copy, since club faces are dark.

One line per clip: the box to paste as "face": [x0, y0, x1, y1] (0..1 of the SOURCE frame), the face's median luma
and the frame's black, and a flag:
  face-dark        face under 40/255: needs the box (the renderer then exposes the clip for it)
  face-silhouette  face within 8 levels of the frame's black: no grade recovers it, use another take
  no face found    nothing the detector trusts: a back, a crowd, a wide. Look at the frame yourself
  small            under 12% of the frame's height: a background face, or the subject in a wide. NOT written
A silhouette or small box is printed but never added to the edit list: the detector is often wrong there (a box
in a dark corner, a passer-by behind dancing feet), and a wrong box exposes the whole clip for the wrong thing.
Look at the frame: paste the printed box if it is the person the shot is about, otherwise set "face": false on
the clip, which means "looked at, no face to expose for". That switches the exposure for a face off and nothing
else: such clips are still read here, and a face found in one is printed (never written), because a person in
silhouette that the shot is about would otherwise be invisible to every check. render.py's levels table reads
them too.

  --write FILE  write the edit list with the trusted boxes added (never overwrites the input unless you name it)
  --all         also re-check clips that already have a box, and report where the detector disagrees; and list
                every OTHER face of each clip's middle frame with its box and luma, ready for "faces": [[...]]
A ramped or reversed clip is looked at first on the frame the film shows at the clip's middle (through the ramp),
which is the frame render.py's levels table reads: the printed "at Ns" is that source time.
Exit 0 always when the edit list could be read; 2 on bad input or when the detector is unavailable.
"""
import json, os, subprocess, sys
try:
    import numpy as np
except ImportError:
    sys.exit("faces.py: needs numpy (python3 -m pip install numpy)")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
S = 640
MIN_H = 0.12      # a box shorter than this share of the frame height is not written: look yourself


class Detector:
    """YuNet through selects.py's wrapper. .why says what is missing when .ok is False."""

    def __init__(self):
        argv, sys.argv = sys.argv, [sys.argv[0]]
        try:
            import selects
            self.f = selects.Faces()
        finally:
            sys.argv = argv
        self.ok, self.why = self.f.sess is not None, self.f.why

    def all(self, rgb, thr=0.75):
        """rgb: (h, w, 3) uint8, any size. Every trusted face as [(box 0..1 of the frame, score)], largest first.
        Looks at the frame as it is and at a brightened copy; a face found in both is listed once."""
        h, w = rgb.shape[:2]
        k = S / max(w, h)
        cw, ch = max(2, int(round(w * k))), max(2, int(round(h * k)))
        yi = np.minimum((np.arange(ch) / k).astype(int), h - 1)
        xi = np.minimum((np.arange(cw) / k).astype(int), w - 1)
        small = rgb[yi][:, xi]
        ox, oy = (S - cw) // 2, (S - ch) // 2
        found = []
        for gam in (1.0, 0.5):
            pad = np.zeros((S, S, 3), np.uint8)
            img = small if gam == 1.0 else (255 * (small / 255.0) ** gam).astype(np.uint8)
            pad[oy:oy + ch, ox:ox + cw] = img
            for sc, x0, y0, x1, y1 in self.f.find(pad, thr):
                b = [(x0 - ox) / cw, (y0 - oy) / ch, (x1 - ox) / cw, (y1 - oy) / ch]
                b = [round(float(min(max(v, 0.0), 1.0)), 3) for v in b]
                if b[2] - b[0] > 0.02 and b[3] - b[1] > 0.02:
                    found.append((b, float(sc)))
        found.sort(key=lambda f: -(f[0][2] - f[0][0]) * (f[0][3] - f[0][1]) * f[1])
        out = []
        for b, sc in found:
            cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            if not any(o[0] <= cx <= o[2] and o[1] <= cy <= o[3] for o, _ in out):
                out.append((b, sc))
        return out

    def best(self, rgb, thr=0.75):
        """Largest trusted face as (box 0..1 of the frame, score) or None."""
        found = self.all(rgb, thr)
        return found[0] if found else None


STILL_EXT = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp")


def is_still(src):
    """A photo (one picture, no time): the scripts treat it as an endless clip at the film's frame rate."""
    return str(src).lower().endswith(STILL_EXT)


def frames(src, times, w=640):
    """RGB frames of a source at the given times, (h, w, 3) uint8, display orientation. A photo gives its one
    picture for every time asked (and is never seeked: ffmpeg returns nothing for -ss on a single image)."""
    out = []
    for t in times:
        seek = [] if is_still(src) else ["-ss", f"{max(t, 0):.3f}"]
        r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin"] + seek + ["-i", src, "-frames:v", "1",
                            "-vf", f"scale={w}:-2:flags=bilinear,format=rgb24", "-f", "rawvideo", "-"], capture_output=True)
        n = len(r.stdout) // (w * 3)
        if n >= 2:
            out.append(np.frombuffer(r.stdout[:n * w * 3], np.uint8).reshape(n, w, 3))
        if is_still(src):
            break
    return out


def measure(rgb, box):
    """(median luma inside the box, darkest 2% of the frame), 0-255."""
    y = rgb.astype(np.float32) @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    h, w = y.shape
    r0, r1 = int(box[1] * h), max(int(box[3] * h), int(box[1] * h) + 2)
    c0, c1 = int(box[0] * w), max(int(box[2] * w), int(box[0] * w) + 2)
    return float(np.median(y[r0:r1, c0:c1])), float(np.percentile(y, 2))


def shown_mid(c, t_in, t_out):
    """Source time of the frame in the MIDDLE OF THE CLIP AS THE FILM SHOWS IT, when that is not the middle of the
    source span: a ramped clip spends most of its screen time in its slow part, and a reversed one runs from its out
    point. That frame is the one render.py's levels table reads, so the box found here is the box it checks. None
    for a plain clip (the two middles are the same)."""
    if not isinstance(c, dict) or not (c.get("ramp") or c.get("reverse")):
        return None
    try:
        import render as R

        class _Ramp:                                       # the renderer's own ramp arithmetic, without a render
            ramp_points, ramp_out, ramp_src = R.Render.ramp_points, R.Render.ramp_out, R.Render.ramp_src
        cc = dict(c, **{"in": float(t_in), "out": float(t_out)})
        r = _Ramp()
        t = r.ramp_src(cc, r.ramp_out(cc, t_out - t_in) / 2)
        return t_out - t if c.get("reverse") else t_in + t
    except Exception:
        return None


def find(det, src, t_in, t_out, first=None):
    """Best face over three frames of [t_in, t_out): {"face", "t", "luma", "black", "flag"} or None. `first` = the
    source time to look at first in place of the span's middle (shown_mid)."""
    span = max(t_out - t_in, 0.04)
    ts = [t_in + span * k for k in (0.5, 0.15, 0.85)] if span > 0.3 and not is_still(src) else [t_in + span / 2]
    if first is not None and not is_still(src):
        ts[0] = first
    best = None
    for t, fr in zip(ts, frames(src, ts)):
        hit = det.best(fr)
        if hit and (best is None or hit[1] > best[1] + 0.05):
            luma, blk = measure(fr, hit[0])
            best = ({"face": hit[0], "t": round(t, 2), "luma": round(luma), "black": round(blk),
                     "flag": "face-silhouette" if luma < blk + 8 else "face-dark" if luma < 40 else "",
                     "small": hit[0][3] - hit[0][1] < MIN_H}, hit[1])
    return best[0] if best else None


def need_ffmpeg(tool):
    """Stop with one plain line when ffmpeg or ffprobe is not installed."""
    import shutil
    miss = [x for x in ("ffmpeg", "ffprobe") if not shutil.which(x)]
    if miss:
        sys.exit(f"faces.py: {' and '.join(miss)} not found on PATH. Install ffmpeg (apt-get install ffmpeg, or "
                 "brew install ffmpeg); every script in this skill needs it")

def main():
    a = sys.argv[1:]
    if "-h" in a or "--help" in a:
        print(__doc__)
        return
    need_ffmpeg("faces.py")
    out = a[a.index("--write") + 1] if "--write" in a and a.index("--write") + 1 < len(a) else None
    if "--write" in a and not out:
        sys.exit("faces.py: --write needs a file name")
    pos = [x for k, x in enumerate(a) if not x.startswith("--") and (k == 0 or a[k - 1] != "--write")]
    bad = [x for x in a if x.startswith("--") and x not in ("--write", "--all")]
    if len(pos) != 1 or bad:
        sys.stderr.write(__doc__.split("\n\n")[0] + "\n")
        sys.exit(2)
    try:
        edl = json.load(open(pos[0]))
        clips = edl["clips"]
    except (OSError, ValueError, KeyError, TypeError) as ex:
        sys.stderr.write(f"faces.py: cannot read the edit list: {ex}\n")
        sys.exit(2)
    det = Detector()
    if not det.ok:
        sys.stderr.write(f"faces.py: {det.why}. Read the boxes from stills instead: [x0, y0, x1, y1] as shares of "
                         "the source frame\n")
        sys.exit(2)
    base = os.path.dirname(os.path.abspath(pos[0]))

    def path(p):
        return p if os.path.isabs(p) or os.path.exists(p) else os.path.join(base, p)

    todo = []
    for i, c in enumerate(clips):
        if not isinstance(c, dict):
            continue
        if "src" in c and "in" in c and "out" in c:
            todo.append((f"clips[{i}]", c, float(c["in"]), float(c["out"])))
        for kind in ("split", "grid"):
            for j, s in enumerate(c.get(kind) or []):
                if isinstance(s, dict) and "src" in s and "in" in s:
                    todo.append((f"clips[{i}].{kind}[{j}]", s, float(s["in"]),
                                 float(s["in"]) + float(c.get("dur", 1)) * float(s.get("speed", 1))))
    added = n_dark = n_off = n_look = n_seen = 0
    for where, c, t0, t1 in todo:
        had = c.get("face")
        if had is False:                                    # looked at by the editor: no face to expose for. Still
            n_off += 1                                      # read, so a person in silhouette is not invisible
            src = path(c["src"])
            hit = find(det, src, t0, t1, shown_mid(c, t0, t1)) if os.path.exists(src) else None
            if hit and not hit["small"]:
                n_seen += 1
                print(f"{where} {os.path.basename(src)} {t0:.2f}-{t1:.2f}: marked \"face\": false, but a face is found at "
                      f"{json.dumps(hit['face'])}  luma {hit['luma']} black {hit['black']}"
                      + (f"  [{hit['flag']}]" if hit["flag"] else "") + "  NOT ADDED: \"face\": false only switches the "
                      "exposure for a face off. If the shot is about this person, give it the box")
            continue
        if had and "--all" not in a:
            continue
        src = path(c["src"])
        name = f"{where} {os.path.basename(src)} {t0:.2f}-{t1:.2f}"
        if not os.path.exists(src):
            print(f"{name}: source not found")
            continue
        mid_ = shown_mid(c, t0, t1)
        hit = find(det, src, t0, t1, mid_)
        if not hit:
            print(f"{name}: no face found" + (" (the clip has a box: check it by eye)" if had else ""))
            continue
        n_dark += bool(hit["flag"])
        line = (f"{name}: \"face\": {json.dumps(hit['face'])}  luma {hit['luma']} black {hit['black']} at {hit['t']}s"
                + (f"  [{hit['flag']}]" if hit["flag"] else ""))
        if had:
            cx, cy = (hit["face"][0] + hit["face"][2]) / 2, (hit["face"][1] + hit["face"][3]) / 2
            inside = had[0] <= cx <= had[2] and had[1] <= cy <= had[3]
            line += "  (agrees with the clip's box)" if inside else f"  (the clip's box {json.dumps(had)} is somewhere else)"
        elif hit["flag"] == "face-silhouette" or hit["small"]:
            n_look += 1
            line += ("  [small]" if hit["small"] else "") + "  NOT ADDED: look at the frame; paste it or set \"face\": false"
        else:
            c["face"] = hit["face"]
            added += 1
        print(line)
        if "--all" in a:                                    # every other face of the middle frame, to paste as "faces"
            tm = mid_ if mid_ is not None and not is_still(src) else t0 + max(t1 - t0, 0.04) / 2
            fr_ = frames(src, [tm])
            rest = []
            for b, sc in (det.all(fr_[0], 0.6) if fr_ else []):
                cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
                main_ = c.get("face") if isinstance(c.get("face"), list) else hit["face"]
                if main_[0] <= cx <= main_[2] and main_[1] <= cy <= main_[3]:
                    continue
                luma, blk = measure(fr_[0], b)
                rest.append(f"{json.dumps(b)} luma {round(luma)}" + (" [silhouette]" if luma < blk + 8 else " [dark]" if luma < 40 else "")
                            + (" [small]" if b[3] - b[1] < MIN_H else ""))
            if rest:
                print(f"    other faces at {tm:.2f}s, for \"faces\" if the shot is about them too (look first: the detector "
                      "is often wrong on small dark boxes): " + "; ".join(rest))
    print(f"{added} box(es) found for clips without one" + (f"; {n_dark} dark or silhouette face(s): read the flags" if n_dark else "")
          + (f"; {n_look} silhouette or small box(es) left out: look yourself" if n_look else "")
          + (f"; {n_off} clip(s) marked \"face\": false left as they are" + (f", {n_seen} of them with a face in "
             "the frame (listed above)" if n_seen else "") if n_off else ""))
    if out:
        json.dump(edl, open(out, "w"), indent=1)
        print(f"wrote {out}")
    elif added:
        print("nothing written: paste the boxes, or add --write <file>")


if __name__ == "__main__":
    try:                                                 # "<script> -h | head": the reader left; no traceback
        code = main()
        sys.stdout.flush()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        code = 0
    sys.exit(code)
