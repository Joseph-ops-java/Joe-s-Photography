#!/usr/bin/env python3
"""selects.py <clip> [<clip> ...] [--out DIR] [--top 40] [--fps 4] [--max-len 8] [--cuts] [--fast] [--no-faces]

First pass over a shoot: score every second of every clip and hand back the best moments, ranked, so the editor
judges 40 candidates instead of guessing from a sparse contact sheet. Writes DIR/selects.json and contact sheets
DIR/selects-01.jpg ... (12 moments a page, three frames each: start, best second, end; face box drawn in green).
numpy + ffmpeg; faces need onnxruntime and the YuNet model (models/yunet.onnx in the skill, or $JOE_FACE_MODEL).
Without either it still runs and says so: every "faces" field is then null and the ranking ignores faces.

PHOTOS (.jpg .png .webp .tif .bmp) among the inputs are ranked on their own, into DIR/photos.json and sheets
DIR/photos-01.jpg ... (20 a page, main face boxed): sharpness (edge strength over contrast, read at up to 3000 px;
on the main face when it is 8% of the frame height or more), faces (count, size, brightness) and exposure. Each
entry: {rank, src, size, orientation, score, sharp (1.0 = the set's median), luma, blown, faces, face, face_h,
face_luma, focus, flags, series, people, clip}. flags: soft (under 0.6 of the median), black, blown, face-dark,
face-silhouette, portrait, near-duplicate (a neighbour in the shooting order shows the same frame and scores higher;
"series" lists the run, which is a ready-made burst). "clip" is an edit-list clip to paste. photos.json also holds "people" (P1, P2...: photos that seem to
show the same person, by clothes colour under a face: a hint, look first) and "spread" (a running order of the top
picks in which neighbours share neither a series nor a person). Same caveat: unvalidated.
Every photo is on a sheet and in the printed list (up to 200 photos; --top only sets how many the "spread" covers).
"face_boxes" lists every face found with its luma (largest first): the boxes after the first are what "faces"
takes in an edit list. A photo with no face found carries no face flag at all: a note names those photos, because
a back-lit profile is one of them.

  --top N      how many moments to keep (default 40). Every clip is owed a share of them: half of its share of
               the scored footage, and at least its best moment (so the list can run past N on a big shoot)
  --fps F      frames analysed per second (default 4; faces are looked for on about 2 of them)
  --max-len S  longest moment in seconds (default 8); a hold can be extended by hand from "in"/"out"
  --cuts       the input is an edited film (an export being recut): find its cuts with scripts/cuts.py, split at
               them so no moment crosses one, print the cut list and store it per clip in selects.json ("cuts",
               "flashes"). Camera files have none; without it a strobe cannot be mistaken for a cut. Dissolves and
               fades are not found: check a moment's first and last frames on the sheet
  --fast       key frames only (10-40x realtime, but as few as one frame per 1-2 s: sharpness and faces get coarse)
  --no-faces   skip face detection

selects.json:
  clips    [{src, dur, size, fps, seconds_scored, rejected: {black, blown, soft, whip}, cuts, flashes (--cuts only;
           "rejected" then also counts "flash": stretches that lie inside a flash event)}]
  moments  ranked best first: {rank, src, in, out, peak (best second), score, sharp, motion, audio_db, luma,
           faces (most seen at once), face_h (largest face height, share of frame height), focus (x-centre of
           the main face, 0..1: paste as the clip's "focus" for a 9:16 crop), face (box [x0,y0,x1,y1] at face_t:
           paste as the clip's "face" so the renderer exposes for it), face_luma (median luma inside the
           box, 0-255), flags}
  flags    "face-dark" = face below 40/255 (rules.md rule 4: needs the "face" box, or another take);
           "face-silhouette" = face within 8 levels of the frame's black (unusable); "quiet" / "loud" = sound in
           the bottom / top sixth of the shoot; "short" = under 1.5 s (not with --cuts: an export's shots are all
           short); "quiet-passage" = inside one of the quiet passages below
  quiet_passages  [{src, in, out, db_below_clip}]: 2 s or more where the sound sits 6 dB or more under the clip's
           own median level. In an edited film that is where the music makes room for a spoken line; in a camera
           file it is a lull. The script cannot tell speech from silence: listen. The best second of each is kept
           as a moment whatever its score

What it measures, per analysed frame at 640 px: edge strength relative to contrast (sharpness), change against
the frame before (motion), luma percentiles, blown share; per second: 8 kHz RMS. A second is rejected when it is
black (99th-percentile luma under 40), blown (a fifth of the picture at 250+), soft (sharpness under 0.7 of the
shoot's median) or a whip (motion in the top 2% and over 4x the median). The rest score
0.5*sharpness + 0.3*motion + 0.3*sound (robust z-scores over the whole shoot) + 1.2*face (presence x size), minus
an exposure penalty. THE WEIGHTS ARE A STARTING POINT, NOT VALIDATED against an editor's picks: the ranking finds
candidates, it does not choose the film. Reactions, a joke and who matters to Joe are still read from the frames
and the transcript. Log/HDR footage is scored as recorded (flat), which is fine for ranking but not for face_luma.
"""
import concurrent.futures as cf, json, os, subprocess, sys, tempfile
try:
    import numpy as np
except ImportError:
    sys.exit("selects.py: needs numpy (python3 -m pip install numpy)")

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import picture as pic                                      # photo signatures: the same person in neighbouring shots
S = 640                                   # analysis frames are SxS, the picture letterboxed inside


def opt(name, default, cast=float):
    return cast(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


def probe(src):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_streams", "-show_format", "-of",
                        "json", src], capture_output=True, text=True)
    j = json.loads(r.stdout or "{}")
    if not j.get("streams"):
        raise SystemExit(f"selects.py: no video in {src}")
    v = j["streams"][0]
    w, h = v["width"], v["height"]
    for sd in v.get("side_data_list") or []:
        if abs(int(float(sd.get("rotation", 0)))) % 180 == 90:
            w, h = h, w
    sar = v.get("sample_aspect_ratio", "1:1").split(":")
    try:                                 # only a really anamorphic pixel changes the shape: 1216:1215 is a square pixel
        ratio = int(sar[0]) / int(sar[1]) if len(sar) == 2 and int(sar[1]) else 1.0
    except ValueError:
        ratio = 1.0
    if ratio > 0 and abs(ratio - 1) > 0.02:
        w = int(round(w * ratio / 2)) * 2
    num, den = (v.get("avg_frame_rate") or "0/1").split("/")
    return {"w": w, "h": h, "fps": round(int(num) / max(int(den), 1), 3),
            "dur": float(j.get("format", {}).get("duration") or v.get("duration") or 0)}


# ------------------------------------------------------------------ faces (YuNet, 640x640 BGR 0-255)
class Faces:
    def __init__(self):
        self.why = None
        self.sess = None
        if "--no-faces" in sys.argv:
            self.why = "--no-faces"
            return
        path = next((p for p in (os.environ.get("JOE_FACE_MODEL", ""), os.path.join(SKILL, "models", "yunet.onnx"))
                     if p and os.path.exists(p)), None)
        if not path:
            self.why = "face model not found (models/yunet.onnx in the skill, or set $JOE_FACE_MODEL)"
            return
        try:
            import onnxruntime as ort
            so = ort.SessionOptions()
            so.intra_op_num_threads = 2
            so.log_severity_level = 3
            self.sess = ort.InferenceSession(path, so, providers=["CPUExecutionProvider"])
            self.inp = self.sess.get_inputs()[0].name
            self.names = [o.name for o in self.sess.get_outputs()]
        except Exception as ex:                                  # no onnxruntime, or a model it cannot read
            self.why = f"face detection unavailable ({type(ex).__name__}: {str(ex)[:80]})"

    def find(self, rgb, thr=0.8):
        """rgb: SxSx3 uint8. Returns [(score, x0, y0, x1, y1)] in pixels of the SxS frame, best first."""
        x = rgb[:, :, ::-1].astype(np.float32).transpose(2, 0, 1)[None]
        out = dict(zip(self.names, self.sess.run(None, {self.inp: x})))
        cand = []
        for st in (8, 16, 32):
            sc = np.sqrt(np.clip(out[f"cls_{st}"].reshape(-1), 0, 1) * np.clip(out[f"obj_{st}"].reshape(-1), 0, 1))
            bb = out[f"bbox_{st}"].reshape(-1, 4)
            n = S // st
            for i in np.flatnonzero(sc > thr):
                r, c = divmod(int(i), n)
                cx, cy = (c + bb[i, 0]) * st, (r + bb[i, 1]) * st
                w, h = np.exp(bb[i, 2]) * st, np.exp(bb[i, 3]) * st
                cand.append((float(sc[i]), cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))
        cand.sort(reverse=True)
        keep = []
        for f in cand:
            ok = True
            for k in keep:
                iw = min(f[3], k[3]) - max(f[1], k[1])
                ih = min(f[4], k[4]) - max(f[2], k[2])
                if iw > 0 and ih > 0:
                    inter = iw * ih
                    if inter / ((f[3] - f[1]) * (f[4] - f[2]) + (k[3] - k[1]) * (k[4] - k[2]) - inter) > 0.3:
                        ok = False
                        break
            if ok:
                keep.append(f)
        return keep


# ------------------------------------------------------------------ one clip
def analyse(src, fps, faces, fast, cuts):
    p = probe(src)
    k = S / max(p["w"], p["h"])
    cw, ch = int(round(p["w"] * k / 2)) * 2, int(round(p["h"] * k / 2)) * 2
    ox, oy = (S - cw) // 2, (S - ch) // 2
    vf = f"scale={cw}:{ch}:flags=bilinear,pad={S}:{S}:{ox}:{oy},format=rgb24"
    times = None
    if fast:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "packet=pts_time,flags", "-of", "csv=p=0", src], capture_output=True, text=True)
        times = sorted(float(l.split(",")[0]) for l in r.stdout.splitlines() if "K" in l and l[0].isdigit())
        cmd = ["ffmpeg", "-v", "error", "-nostdin", "-skip_frame", "nokey", "-i", src, "-an", "-vf", vf,
               "-fps_mode", "passthrough", "-f", "rawvideo", "-"]
    else:
        cmd = ["ffmpeg", "-v", "error", "-nostdin", "-i", src, "-an", "-vf", f"fps={fps}," + vf, "-f", "rawvideo", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    lum = np.array([0.2126, 0.7152, 0.0722], np.float32)
    every = 1 if fast else max(1, int(round(fps / 2)))
    rows, prev, i = [], None, 0
    nb = S * S * 3
    while True:
        buf = proc.stdout.read(nb)
        if len(buf) < nb:
            break
        fr = np.frombuffer(buf, np.uint8).reshape(S, S, 3)
        a = fr[oy:oy + ch, ox:ox + cw]
        y = a.astype(np.float32) @ lum
        ys = (y[0::2, 0::2] + y[1::2, 0::2] + y[0::2, 1::2] + y[1::2, 1::2]) / 4       # 2x2 mean tames sensor noise
        g = np.abs(np.diff(ys, axis=1))[:-1] + np.abs(np.diff(ys, axis=0))[:, :-1]
        p2, p50, p99 = np.percentile(ys, [2, 50, 99])
        # the fps filter hands out, for slot i, the last source frame before (i + 0.5) / fps
        row = {"t": times[i] if times and i < len(times) else max(0.0, (i + 0.5) / fps - 1 / max(p["fps"], fps)),
               "sharp": float(np.percentile(g, 95) / (p99 - p2 + 16)), "mean": float(ys.mean()), "p2": float(p2),
               "p99": float(p99), "blown": float((a.max(-1) >= 250).mean()),
               "motion": float(np.abs(ys - prev).mean()) if prev is not None else None,
               "faces": None}
        if faces.sess is not None and i % every == 0:
            fs = []
            for sc, x0, y0, x1, y1 in faces.find(fr):
                bx = [(x0 - ox) / cw, (y0 - oy) / ch, (x1 - ox) / cw, (y1 - oy) / ch]
                if bx[2] <= 0 or bx[3] <= 0 or bx[0] >= 1 or bx[1] >= 1 or bx[3] - bx[1] < 0.06:
                    continue                                     # off the picture, or too small to matter on a phone
                bx = [float(min(max(v, 0), 1)) for v in bx]
                # the middle 70% of the box: skin, not hair or background
                mx, my = 0.15 * (bx[2] - bx[0]), 0.15 * (bx[3] - bx[1])
                r0, r1 = int((bx[1] + my) * ch), max(int((bx[3] - my) * ch), int((bx[1] + my) * ch) + 1)
                c0, c1 = int((bx[0] + mx) * cw), max(int((bx[2] - mx) * cw), int((bx[0] + mx) * cw) + 1)
                fs.append({"box": [round(v, 3) for v in bx], "score": round(sc, 2),
                           "luma": float(np.median(y[r0:r1, c0:c1])) if y[r0:r1, c0:c1].size else 0.0})
            row["faces"] = fs
        rows.append(row)
        prev = ys
        i += 1
    proc.wait()
    if not rows:
        return p, [], None
    if len(rows) > 1:
        rows[0]["motion"] = rows[1]["motion"]
    else:
        rows[0]["motion"] = 0.0
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", src, "-vn", "-ac", "1", "-ar", "8000", "-f",
                          "s16le", "-"], capture_output=True).stdout
    aud = np.frombuffer(raw[:len(raw) // 2 * 2], np.int16).astype(np.float32) / 32768 if raw else None
    # shots: only when asked (an edited film). scripts/cuts.py reads every frame and uses a threshold relative to
    # the footage around it (ffmpeg's scene detector at a fixed 0.3 missed 15 of 33 boundaries in a dark club film);
    # at 4 frames a second a cut cannot be told from a fast pan.
    ct = []
    if cuts:
        sys.path.insert(0, HERE)
        from cuts import find_cuts
        cinfo = find_cuts(src)
        ct = cinfo["cuts"]
        p["cuts"], p["flashes"] = ct, cinfo["flashes"]
    shot = [sum(1 for c in ct if c <= r["t"] + 1e-3) for r in rows]
    # windows of about 1 s inside each shot
    wins = []
    j = 0
    while j < len(rows):
        t0, s0 = rows[j]["t"], shot[j]
        if s0 and (j == 0 or shot[j - 1] != s0):       # first window of a shot starts on the cut, not on the first
            t0 = min(t0, ct[s0 - 1])                    # analysed frame after it
        e = j
        while e < len(rows) and shot[e] == s0 and rows[e]["t"] < t0 + 1.0 - 1e-6:
            e += 1
        nxt = [c for c in ct if c > rows[e - 1]["t"]]
        t1 = (min(nxt[0], rows[e]["t"]) if nxt and shot[e] != s0 else rows[e]["t"]) if e < len(rows) else \
            max(p["dur"], rows[-1]["t"] + (1 / fps if not fast else 0.5))
        rs = rows[j:e]
        fs = [r["faces"] for r in rs if r["faces"] is not None]
        main = None
        for r in rs:                                   # the largest face of the window, with the frame it was on
            for f in r["faces"] or []:
                if main is None or f["box"][3] - f["box"][1] > main["box"][3] - main["box"][1]:
                    main = dict(f, t=r["t"])
        seg = aud[int(t0 * 8000):int(t1 * 8000)] if aud is not None else None
        cut_end = bool(nxt) and e < len(rows) and shot[e] != s0
        wins.append({"t0": round(t0, 3), "t1": round(t1 if cut_end else min(t1, t0 + 1.0), 3), "shot": s0,
                     "sharp": float(np.mean([r["sharp"] for r in rs])), "motion": float(np.mean([r["motion"] for r in rs])),
                     "mean": float(np.mean([r["mean"] for r in rs])), "p2": float(np.mean([r["p2"] for r in rs])),
                     "p99": float(np.mean([r["p99"] for r in rs])), "blown": float(np.mean([r["blown"] for r in rs])),
                     "db": float(20 * np.log10(np.sqrt((seg ** 2).mean()) + 1e-5)) if seg is not None and len(seg) else None,
                     "nface": max((len(f) for f in fs), default=0) if fs else (None if faces.sess is None else 0),
                     "fshare": float(np.mean([len(f) > 0 for f in fs])) if fs else 0.0, "main": main})
        j = e
    return p, wins, aud is not None


def rz(v):
    v = np.asarray(v, float)
    med = np.median(v)
    return np.clip((v - med) / (1.4826 * np.median(np.abs(v - med)) + 1e-6), -2.5, 2.5)


# ------------------------------------------------------------------ contact sheets
def thumb(src, t, tw=320, th=180):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{max(t, 0):.3f}", "-i", src, "-frames:v", "1",
                          "-vf", f"scale={tw}:{th}:force_original_aspect_ratio=decrease:flags=bilinear,"
                                 f"pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2,format=rgb24", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(th, tw, 3).copy() if len(raw) == tw * th * 3 else np.zeros((th, tw, 3), np.uint8)


def sheets(moments, clipinfo, outdir):
    tw, th, lab, per, cols = 320, 180, 26, 12, 2
    font = next((f for f in (os.path.join(SKILL, "fonts", "BebasNeue-Regular.ttf"),
                             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf") if os.path.exists(f)), None)
    jobs = [(m["src"], t) for m in moments
            for t in (m["in"] + 0.1 * (m["out"] - m["in"]),      # middle frame: the one the face box was read from
                      m["face_t"] if m.get("face_t") is not None else m["peak"] + 0.5 * min(1.0, m["out"] - m["peak"]),
                      m["out"] - 0.1 * (m["out"] - m["in"]))]
    with cf.ThreadPoolExecutor(4) as ex:
        ths = list(ex.map(lambda a: thumb(*a), jobs))
    paths = []
    for pg in range(0, len(moments), per):
        ms = moments[pg:pg + per]
        nr = (len(ms) + cols - 1) // cols
        page = np.full((nr * (th + lab), cols * 3 * tw, 3), 16, np.uint8)
        tmp = tempfile.mkdtemp(prefix="selects-")
        draws = []
        for k, m in enumerate(ms):
            r, c = divmod(k, cols)
            x, y = c * 3 * tw, r * (th + lab)
            for q in range(3):
                im = ths[(pg + k) * 3 + q]
                if q == 1 and m.get("face"):                     # face box on the peak frame
                    ci = clipinfo[m["src"]]
                    s = min(tw / ci["w"], th / ci["h"])
                    pw, ph = ci["w"] * s, ci["h"] * s
                    bx = m["face"]
                    x0, x1 = int((tw - pw) / 2 + bx[0] * pw), min(int((tw - pw) / 2 + bx[2] * pw), tw - 1)
                    y0, y1 = int((th - ph) / 2 + bx[1] * ph), min(int((th - ph) / 2 + bx[3] * ph), th - 1)
                    im[y0:y1 + 1, [x0, x1]] = (60, 255, 60)
                    im[[y0, y1], x0:x1 + 1] = (60, 255, 60)
                page[y + lab:y + lab + th, x + q * tw:x + (q + 1) * tw] = im
            page[y + lab:y + lab + th, x + 3 * tw - 2:x + 3 * tw] = 16
            txt = (f"#{m['rank']}  {os.path.basename(m['src'])}  {m['in']:.1f}-{m['out']:.1f}s  score {m['score']:.1f}"
                   + (f"  faces {m['faces']} h{m['face_h']:.2f} luma {m['face_luma']:.0f}" if m.get("faces") else "")
                   + ("  " + " ".join(m["flags"]).upper() if m["flags"] else ""))
            tf = os.path.join(tmp, f"t{k}.txt")
            open(tf, "w").write(txt)
            if font:
                draws.append(f"drawtext=fontfile='{font}':textfile='{tf}':expansion=none:x={x + 6}:y={y + 5}:fontsize=17:fontcolor=white")
        out = os.path.join(outdir, f"selects-{pg // per + 1:02d}.jpg")
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s",
                        f"{page.shape[1]}x{page.shape[0]}", "-i", "-", "-vf", ",".join(draws) or "null",
                        "-frames:v", "1", "-q:v", "3", out], input=page.tobytes(), check=True)
        for f in os.listdir(tmp):
            os.remove(os.path.join(tmp, f))
        os.rmdir(tmp)
        paths.append(out)
    return paths


# ------------------------------------------------------------------ photos
PHOTO_EXT = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp")


def is_photo(src):
    return str(src).lower().endswith(PHOTO_EXT)


def photo_rgb(src, long_side):
    """A photo as (h, w, 3) uint8 in display orientation, its long side scaled down to long_side (never up)."""
    p = probe_photo(src)
    k = min(1.0, long_side / max(p["w"], p["h"]))
    w, h = max(int(round(p["w"] * k / 2)) * 2, 2), max(int(round(p["h"] * k / 2)) * 2, 2)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", src, "-frames:v", "1", "-vf",
                          f"scale={w}:{h}:flags=area,format=rgb24", "-f", "rawvideo", "-"], capture_output=True).stdout
    if len(raw) < w * h * 3:
        return None
    return np.frombuffer(raw[:w * h * 3], np.uint8).reshape(h, w, 3)


def probe_photo(src):
    """Size of a photo as displayed (a camera's turn-me tag is on the frame, and ffmpeg applies it on decode)."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames", "-read_intervals", "%+#1",
                        "-of", "json", src], capture_output=True, text=True)
    try:
        f = json.loads(r.stdout or "{}")["frames"][0]
    except (ValueError, KeyError, IndexError):
        raise SystemExit(f"selects.py: cannot read {src}")
    w, h = f["width"], f["height"]
    for sd in f.get("side_data_list") or []:
        if abs(int(float(sd.get("rotation", 0)))) % 180 == 90:
            w, h = h, w
    return {"w": w, "h": h}


def edge(y):
    """Edge strength relative to contrast: the strongest 1% of a 4-neighbour Laplacian over the tonal range."""
    if y.shape[0] < 12 or y.shape[1] < 12:
        return 0.0
    lap = np.abs(4 * y[1:-1, 1:-1] - y[:-2, 1:-1] - y[2:, 1:-1] - y[1:-1, :-2] - y[1:-1, 2:])
    return float(np.percentile(lap, 99) / (np.percentile(y, 95) - np.percentile(y, 5) + 12))


def photos(srcs, outdir, faces, top):
    """Rank still photos: sharpness (on the main face when there is one), faces and exposure. Writes
    DIR/photos.json and DIR/photos-01.jpg ...; prints the ranking."""
    lum = np.array([0.2126, 0.7152, 0.0722], np.float32)
    rows = []
    for src in srcs:
        big = photo_rgb(src, 3000)
        if big is None:
            print(f"selects.py: cannot decode {src}", file=sys.stderr)
            continue
        h, w = big.shape[:2]
        y = big.astype(np.float32) @ lum
        fs = []
        if faces.sess is not None:
            k = S / max(w, h)
            cw, ch = max(2, int(round(w * k))), max(2, int(round(h * k)))
            small = big[np.minimum((np.arange(ch) / k).astype(int), h - 1)][:, np.minimum((np.arange(cw) / k).astype(int), w - 1)]
            ox, oy = (S - cw) // 2, (S - ch) // 2
            for gam in (1.0, 0.5):                               # as shot, and brightened: night faces are dark
                pad = np.zeros((S, S, 3), np.uint8)
                pad[oy:oy + ch, ox:ox + cw] = small if gam == 1.0 else (255 * (small / 255.0) ** gam).astype(np.uint8)
                for sc, x0, y0, x1, y1 in faces.find(pad, 0.75):
                    b = [min(max(v, 0.0), 1.0) for v in ((x0 - ox) / cw, (y0 - oy) / ch, (x1 - ox) / cw, (y1 - oy) / ch)]
                    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
                    if b[2] - b[0] > 0.02 and b[3] - b[1] > 0.02 and not any(o[0] <= cx <= o[2] and o[1] <= cy <= o[3] for o in fs):
                        fs.append([round(float(v), 3) for v in b])
            fs.sort(key=lambda b: -(b[2] - b[0]) * (b[3] - b[1]))
        main = fs[0] if fs else None
        fsharp = fluma = None
        if main:
            fy = y[int(main[1] * h):int(main[3] * h) + 1, int(main[0] * w):int(main[2] * w) + 1]
            fsharp, fluma = edge(fy), float(np.median(fy))
        tn = y[:h // 24 * 24, :w // 24 * 24].reshape(24, h // 24, 24, w // 24).mean((1, 3))     # 24x24 block means
        rows.append({"src": src, "size": [w, h], "orientation": "portrait" if h > w * 1.1 else "landscape" if w > h * 1.1 else "square",
                     "sharp_all": edge(y), "sharp_face": fsharp, "luma": float(y.mean()), "p2": float(np.percentile(y, 2)),
                     "p99": float(np.percentile(y, 99)), "blown": float((y >= 250).mean()), "faces": len(fs) if faces.sess is not None else None,
                     "face": main, "face_h": round(main[3] - main[1], 3) if main else (0.0 if faces.sess is not None else None),
                     "face_luma": fluma,
                     # every face found, largest first, each with its median luma: the boxes after the first are
                     # what an edit list's "faces" takes when the shot is about those people too
                     "face_boxes": [{"box": b, "luma": round(float(np.median(y[int(b[1] * h):int(b[3] * h) + 1, int(b[0] * w):int(b[2] * w) + 1])))}
                                    for b in fs[:8]],
                     "_tn": (tn - tn.mean()) / (tn.std() + 1e-6), "_all": fs,
                     "_sig": pic.photo_signature(big[::6, ::6], [b for b in fs if b[3] - b[1] >= 0.06][:6])})
    if not rows:
        sys.exit("selects.py: no photo could be decoded")
    # a face shot is judged on its face: a sharp wall behind a soft face is a miss
    sh = np.array([r["sharp_face"] if r["sharp_face"] is not None and r["face_h"] >= 0.08 else r["sharp_all"] for r in rows])
    smed = max(float(np.median(sh)), 1e-6)
    zs = rz(sh) if len(rows) > 2 else np.zeros(len(rows))
    for i, r in enumerate(rows):
        fh = r["face_h"] or 0.0
        face = (0.5 + 0.5 * min(1.0, fh / 0.30)) if r["face"] else 0.0
        expo = -min(1.0, max(0.0, (28 - r["luma"]) / 28)) - min(1.0, r["blown"] / 0.2)
        flags = []
        if r["p99"] < 40 or r["luma"] < 10:
            flags.append("black")
        if r["blown"] > 0.2:
            flags.append("blown")
        if sh[i] < 0.6 * smed:
            flags.append("soft")
        if r["face"] and r["face_luma"] < r["p2"] + 8:
            flags.append("face-silhouette")
        elif r["face"] and r["face_luma"] < 40:
            flags.append("face-dark")
        if r["orientation"] == "portrait":
            flags.append("portrait")
        r.update(sharp=round(float(sh[i] / smed), 2), score=round(float(0.6 * zs[i] + 1.2 * face + expo
                 - (1.5 if "soft" in flags else 0) - (1.0 if "face-silhouette" in flags else 0)), 2), flags=flags)
    # near-duplicates: frames of one moment shot in a row. The best of a series is the pick; the series is a
    # ready-made stutter run (a burst of stills)
    series, sid = {}, 0
    for i, r in enumerate(rows):
        if i and r["size"] == rows[i - 1]["size"] and float((r["_tn"] * rows[i - 1]["_tn"]).mean()) > 0.60:
            series[i] = series.setdefault(i - 1, sid)
        else:
            sid += 1
            series[i] = sid
    groups = {}
    for i, g in series.items():
        groups.setdefault(g, []).append(i)
    for g, ix in groups.items():
        if len(ix) > 1:
            best = max(ix, key=lambda i: rows[i]["score"])
            for i in ix:
                rows[i]["series"] = [os.path.basename(rows[j]["src"]) for j in ix]
                if i != best:
                    rows[i]["flags"].append("near-duplicate")
                    rows[i]["score"] = round(rows[i]["score"] - 0.6, 2)
    # the same person again: clothes of the same colour under a face (nobody changes clothes in one night). A hint,
    # not recognition: two people in black hoodies are one "person" here, so look before trusting it
    _, pgroups = pic.find_series([r["_sig"] for r in rows])
    pgroups.sort(key=lambda g: -len(g))
    for k, g in enumerate(pgroups, 1):
        for i in g:
            rows[i].setdefault("people", []).append(f"P{k}")
    people = [{"id": f"P{k}", "photos": [os.path.basename(rows[i]["src"]) for i in g]} for k, g in enumerate(pgroups, 1)]
    rows.sort(key=lambda r: -r["score"])
    # a running order for the picks in which neighbours share neither a series nor a person, best first where free
    nt = min(len(rows), max(top, 1))
    sg = {}
    for i, r in enumerate(rows[:nt]):
        for name in ([tuple(r["series"])] if r.get("series") else []):
            sg.setdefault(name, []).append(i)
    pg = {}
    for i, r in enumerate(rows[:nt]):
        for p_ in r.get("people", []):
            pg.setdefault(p_, []).append(i)
    order, clashes = pic.spread_order(list(range(nt)), list(sg.values()), list(pg.values()))
    base_clash = sum(1 for a_, b_ in zip(range(nt), range(1, nt)) if set(rows[a_].get("people", [])) & set(rows[b_].get("people", []))
                     or (rows[a_].get("series") and rows[a_].get("series") == rows[b_].get("series")))
    spread = {"order": [os.path.basename(rows[i]["src"]) for i in order], "clashes_left": clashes, "clashes_by_rank": base_clash}
    for k, r in enumerate(rows, 1):
        r["rank"] = k
        r["focus"] = round((r["face"][0] + r["face"][2]) / 2, 3) if r["face"] else None
        r["face_luma"] = round(r["face_luma"], 1) if r["face_luma"] is not None else None
        r["luma"], r["blown"] = round(r["luma"], 1), round(r["blown"], 4)
        clip = {"src": r["src"], "in": 0, "out": 1.0}
        if r["face"] and "face-silhouette" not in r["flags"] and r["face_h"] >= 0.12:
            clip["face"] = r["face"]
        r["clip"] = clip
        for k_ in ("_tn", "_all", "_sig", "sharp_all", "sharp_face", "p2", "p99"):
            r.pop(k_)
    # Every photo goes on a sheet and in the printed list (up to 200): a photo the ranking puts low may be the one
    # the story needs (a back-lit profile scores as "no face"), and a photo that is on no sheet is never seen.
    # --top only sets how many the suggested running order ("spread") covers.
    keep = rows if len(rows) <= 200 else rows[:max(top, 1)]
    # contact sheets: 20 a page, rank and name on each tile, the main face boxed
    tw, th, lab, per, cols = 384, 256, 24, 20, 5
    font = next((f for f in (os.path.join(SKILL, "fonts", "BebasNeue-Regular.ttf"),
                             "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf") if os.path.exists(f)), None)
    pages = []
    for pg in range(0, len(keep), per):
        ms = keep[pg:pg + per]
        nr = (len(ms) + cols - 1) // cols
        page = np.full((nr * (th + lab), cols * tw, 3), 16, np.uint8)
        tmp = tempfile.mkdtemp(prefix="selects-")
        draws = []
        for k, r in enumerate(ms):
            rr, cc = divmod(k, cols)
            x, yy = cc * tw, rr * (th + lab)
            im = photo_rgb(r["src"], 768)
            ih, iw = im.shape[:2]
            s_ = min(tw / iw, th / ih)
            nw, nh = max(int(iw * s_), 2), max(int(ih * s_), 2)
            sm = im[np.minimum((np.arange(nh) / s_).astype(int), ih - 1)][:, np.minimum((np.arange(nw) / s_).astype(int), iw - 1)].copy()
            if r["face"]:
                b = r["face"]
                x0, x1, y0, y1 = int(b[0] * nw), min(int(b[2] * nw), nw - 1), int(b[1] * nh), min(int(b[3] * nh), nh - 1)
                sm[y0:y1 + 1, [x0, x1]] = (60, 255, 60)
                sm[[y0, y1], x0:x1 + 1] = (60, 255, 60)
            oy_, ox_ = yy + lab + (th - nh) // 2, x + (tw - nw) // 2
            page[oy_:oy_ + nh, ox_:ox_ + nw] = sm
            tf = os.path.join(tmp, f"t{k}.txt")
            open(tf, "w").write(f"#{r['rank']} {os.path.basename(r['src'])} {r['score']:.1f} sharp {r['sharp']:.1f}"
                                + (f" faces {r['faces']}" if r["faces"] else "") + (" " + " ".join(r["flags"]).upper() if r["flags"] else ""))
            if font:
                draws.append(f"drawtext=fontfile='{font}':textfile='{tf}':expansion=none:x={x + 5}:y={yy + 4}:fontsize=16:fontcolor=white")
        out = os.path.join(outdir, f"photos-{pg // per + 1:02d}.jpg")
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s",
                        f"{page.shape[1]}x{page.shape[0]}", "-i", "-", "-vf", ",".join(draws) or "null",
                        "-frames:v", "1", "-q:v", "3", out], input=page.tobytes(), check=True)
        for f in os.listdir(tmp):
            os.remove(os.path.join(tmp, f))
        os.rmdir(tmp)
        pages.append(out)
    notes = ["Weights are unvalidated: the ranking finds candidates (sharp, a readable face, sound exposure); it does "
             "not know the joke, the look or who matters. Judge the sheets.",
             "\"clip\" is ready to paste into an edit list (set \"out\" to the seconds on screen, add a \"move\"); a "
             "\"series\" is a run of near-identical frames: use its best one, or all of them as a burst."]
    nof = [os.path.basename(r["src"]) for r in rows if r["faces"] == 0]
    if nof:
        notes.append(f"no face found on {len(nof)} photo(s): " + " ".join(nof[:12]) + (" ..." if len(nof) > 12 else "")
                     + ". The detector misses profiles, faces turned away and back-lit people, and such a photo carries no "
                     "face-dark or face-silhouette flag. Look at each on the sheet: if the shot is about a person, draw the "
                     "box yourself (\"face\": [x0, y0, x1, y1]) or choose another photo; a silhouette stays a silhouette.")
    if len(rows) > len(keep):
        notes.append(f"only the top {len(keep)} of {len(rows)} photos are on the sheets; the rest are in photos.json.")
    if faces.sess is None:
        notes.insert(0, f"NO FACES: {faces.why}. Ranking uses sharpness and exposure only; pick faces by eye.")
    notes.append("\"people\" groups photos that seem to show the same person (same clothes colour under a face: a hint, "
                 "not recognition; people dressed alike fall into one group). \"spread\" is a running order of the picks "
                 "in which neighbours share neither a series nor a person where that can be avoided: start the edit "
                 "list from it, then move shots for the story.")
    json.dump({"photos": rows, "people": people, "spread": spread, "sheets": pages, "notes": notes, "faces_model": bool(faces.sess is not None)},
              open(os.path.join(outdir, "photos.json"), "w"), indent=1)
    print(f"{len(rows)} photo(s) ranked -> {outdir}/photos.json")
    for r in keep:
        print(f"  #{r['rank']:<3d} {os.path.basename(r['src'])[:28]:28s} score {r['score']:5.2f}  sharp {r['sharp']:.2f} luma {r['luma']:.0f}"
              + (f"  faces {r['faces']} h {r['face_h']:.2f} luma {r['face_luma']:.0f}" if r["faces"] else "  no face" if r["faces"] == 0 else "")
              + ("  " + "+".join(r["people"]) if r.get("people") else "")
              + ("  [" + ", ".join(r["flags"]) + "]" if r["flags"] else ""))
    if people:
        print("same person, by clothes colour (a hint, not recognition; look before trusting it):")
        for p_ in people[:12]:
            print(f"  {p_['id']:4s} {len(p_['photos'])} photos: " + " ".join(p_["photos"][:14]) + (" ..." if len(p_["photos"]) > 14 else ""))
        print(f"suggested spread of the top {nt} (neighbours share no series and no person; {clashes} clash(es) left, "
              f"{base_clash} in rank order): " + " ".join(spread["order"]))
    for p_ in pages:
        print("sheet: " + p_)
    for n_ in notes:
        print("note: " + n_)


def need_ffmpeg(tool):
    """Stop with one plain line when ffmpeg or ffprobe is not installed."""
    import shutil
    miss = [x for x in ("ffmpeg", "ffprobe") if not shutil.which(x)]
    if miss:
        sys.exit(f"selects.py: {' and '.join(miss)} not found on PATH. Install ffmpeg (apt-get install ffmpeg, or "
                 "brew install ffmpeg); every script in this skill needs it")

def main():
    if any(x in ("-h", "--help") for x in sys.argv[1:]):
        print(__doc__)
        return 0
    need_ffmpeg("selects.py")
    valued = {"--out", "--top", "--fps", "--max-len"}
    srcs, a = [], sys.argv[1:]
    k = 0
    while k < len(a):
        if a[k] in valued:
            k += 2
            continue
        if not a[k].startswith("--"):
            srcs.append(a[k])
        elif a[k] not in ("--cuts", "--fast", "--no-faces"):
            sys.exit(f"selects.py: unknown option {a[k]}\n" + __doc__.split("\n\n")[0])
        k += 1
    if not srcs:
        sys.exit(__doc__.split("\n\n")[0])
    outdir = opt("--out", "./selects", str)
    top, fps, maxlen = opt("--top", 40, int), opt("--fps", 4.0), opt("--max-len", 8.0)
    os.makedirs(outdir, exist_ok=True)
    faces = Faces()
    notes = []
    stills = [x for x in srcs if is_photo(x)]
    if stills:                                           # photos are ranked on their own (photos.json, photos-NN.jpg)
        photos(stills, outdir, faces, top)
        srcs = [x for x in srcs if not is_photo(x)]
        if not srcs:
            return 0
    if faces.sess is None:
        notes.append(f"NO FACES: {faces.why}. Ranking uses sharpness, motion and sound only; pick faces by eye.")
    clips, W, info = [], [], {}
    for src in srcs:
        p, wins, has_audio = analyse(src, fps, faces, "--fast" in sys.argv, "--cuts" in sys.argv)
        info[src] = p
        for w in wins:
            w["src"] = src
            w["inflash"] = any(a - 1e-3 <= w["t0"] and w["t1"] <= b + 1e-3 for a, b in p.get("flashes", []))
        W += wins
        clips.append({"src": src, "dur": round(p["dur"], 2), "size": [p["w"], p["h"]], "fps": p["fps"],
                      "seconds_scored": len(wins), "audio": bool(has_audio)})
        if "cuts" in p:
            clips[-1].update(cuts=p["cuts"], flashes=p["flashes"])
        print(f"scored {os.path.basename(src)}: {len(wins)} windows", file=sys.stderr)
    if not W:
        sys.exit("selects.py: nothing could be decoded")
    sharp = np.array([w["sharp"] for w in W])
    mot = np.array([w["motion"] for w in W])
    dbs = np.array([w["db"] if w["db"] is not None else np.nan for w in W])
    # "soft" and the sharpness figure are relative to the shoot's LIT footage: a long black or flat clip must not
    # drag the median to zero (everything then reads as infinitely sharp)
    lit = np.array([w["p99"] >= 40 and w["mean"] >= 10 and w["sharp"] > 0 for w in W])
    smed = float(np.median(sharp[lit])) if lit.any() else float(np.median(sharp))
    smed = max(smed, 1e-6)
    mmed = float(np.median(mot))
    zs, zm = rz(sharp), np.clip(rz(mot), -2, 1.5)
    za = np.where(np.isnan(dbs), 0, rz(np.where(np.isnan(dbs), np.nanmedian(dbs) if np.isfinite(dbs).any() else 0, dbs)))
    qlo, qhi = (np.nanpercentile(dbs, [100 / 6, 500 / 6]) if np.isfinite(dbs).any() else (None, None))
    whip = max(float(np.percentile(mot, 98)), 4 * mmed)
    for i, w in enumerate(W):
        rej = ("flash" if w.get("inflash") else "black" if w["p99"] < 40 or w["mean"] < 10 else "blown" if w["blown"] > 0.2 else
               "soft" if w["sharp"] < 0.7 * smed else "whip" if w["motion"] > whip and len(W) > 20 else None)
        fh = (w["main"]["box"][3] - w["main"]["box"][1]) if w["main"] else 0.0
        face = w["fshare"] * (0.5 + 0.5 * min(1.0, fh / 0.30)) if w["main"] else 0.0
        expo = -min(1.0, max(0.0, (28 - w["mean"]) / 28))
        w.update(rej=rej, fh=fh, score=float(0.5 * zs[i] + 0.3 * zm[i] + 0.3 * za[i] + 1.2 * face + expo))
    for c in clips:
        c["rejected"] = {r: sum(1 for w in W if w["src"] == c["src"] and w["rej"] == r)
                         for r in ("black", "blown", "soft", "whip") + (("flash",) if "cuts" in c else ())}
    # moments: best window first, grown to its neighbours in the same shot while they hold up
    order = sorted((n for n, w in enumerate(W) if not w["rej"]), key=lambda n: -W[n]["score"])
    floor = float(np.median([W[n]["score"] for n in order])) if order else 0.0
    used, moments = set(), []

    def grow(n):
        lo = hi = n
        seed = W[n]

        def ok(m):
            w = W[m]
            return (m not in used and w["src"] == seed["src"] and w["shot"] == seed["shot"] and not w["rej"]
                    and w["score"] >= max(seed["score"] - 1.2, floor))
        grew = True
        while grew and W[hi]["t1"] - W[lo]["t0"] < maxlen - 0.5:
            grew = False
            cand = [m for m in (lo - 1, hi + 1) if 0 <= m < len(W) and ok(m)]
            if cand:
                m = max(cand, key=lambda q: W[q]["score"])
                lo, hi, grew = min(lo, m), max(hi, m), True
        return lo, hi

    # Passages where the sound drops well under the clip's own level for 2 s or more: in an edited film that is
    # where the music makes room for a spoken line or venue sound. Nothing here can tell speech from silence, so
    # they are listed for the editor to listen to, and the best second of each is kept as a moment.
    quiet = []
    for c in clips:
        ws = [n for n, w in enumerate(W) if w["src"] == c["src"] and w["db"] is not None]
        if len(ws) < 6:
            continue
        med = float(np.median([W[n]["db"] for n in ws]))
        run = []
        for n in ws + [None]:
            if n is not None and W[n]["db"] < med - 6 and (not run or W[n]["t0"] - W[run[-1]]["t1"] < 0.3):
                run.append(n)
                continue
            if run and W[run[-1]]["t1"] - W[run[0]]["t0"] >= 2.0:
                quiet.append({"src": c["src"], "in": round(W[run[0]]["t0"], 2), "out": round(W[run[-1]]["t1"], 2),
                              "db_below_clip": round(med - float(np.mean([W[m]["db"] for m in run])), 1), "_n": run})
            run = [n] if n is not None and W[n]["db"] < med - 6 else []
    inquiet = {m for q in quiet for m in q["_n"]}
    # every clip is owed a share of the list, half of its share of the scored footage and at least its best
    # moment: with two films of one night, the ranking alone gave one of them 5 of 40 places
    owed = {c["src"]: max(1, int(round(top * c["seconds_scored"] / max(len(W), 1) / 2))) for c in clips}
    got = {c["src"]: 0 for c in clips}
    picks = []

    def take(n):
        lo, hi = grow(n)
        used.update(range(lo, hi + 1))
        got[W[n]["src"]] += 1
        picks.append((n, lo, hi))
    for q in quiet:                                      # the best second of each quiet passage
        cand = [m for m in q["_n"] if not W[m]["rej"]]
        if cand:
            take(max(cand, key=lambda m: W[m]["score"]))
    for n in order:                                      # what each clip is owed
        if n not in used and got[W[n]["src"]] < owed[W[n]["src"]]:
            take(n)
    for n in order:                                      # then the best of what is left, up to `top`
        if len(picks) >= top:
            break
        if n not in used:
            take(n)
    for n, lo, hi in picks:
        seed = W[n]
        ws = W[lo:hi + 1]
        mains = [w["main"] for w in ws if w["main"]]
        pk = seed["main"] or (max(mains, key=lambda f: f["box"][3] - f["box"][1]) if mains else None)
        flags = []
        if pk:
            if pk["luma"] < seed["p2"] + 8:
                flags.append("face-silhouette")
            elif pk["luma"] < 40:
                flags.append("face-dark")
        if seed["db"] is not None and qlo is not None:
            flags += ["quiet"] if seed["db"] <= qlo else ["loud"] if seed["db"] >= qhi else []
        if ws[-1]["t1"] - ws[0]["t0"] < 1.5 and "--cuts" not in sys.argv:    # an export's shots are all short
            flags.append("short")
        if n in inquiet:
            flags.append("quiet-passage")
        nf = [w["nface"] for w in ws if w["nface"] is not None]
        moments.append({
            "src": seed["src"], "in": ws[0]["t0"], "out": ws[-1]["t1"], "peak": seed["t0"],
            "score": round(float(np.mean(sorted((w["score"] for w in ws), reverse=True)[:3])), 2),
            "sharp": round(float(np.mean([w["sharp"] for w in ws]) / smed), 2),
            "motion": round(float(np.mean([w["motion"] for w in ws]) / (mmed or 1)), 2),
            "audio_db": round(seed["db"], 1) if seed["db"] is not None else None,
            "luma": round(float(np.mean([w["mean"] for w in ws])), 1),
            "faces": (max(nf) if nf else None), "face_h": round(max((w["fh"] for w in ws), default=0.0), 3) if nf else None,
            "focus": round((pk["box"][0] + pk["box"][2]) / 2, 3) if pk else None,
            "face": pk["box"] if pk else None, "face_t": pk["t"] if pk else None,
            "face_luma": round(pk["luma"], 1) if pk else None, "flags": flags})
    moments.sort(key=lambda m: -m["score"])
    for r, m in enumerate(moments, 1):
        m["rank"] = r
    pages = sheets(moments, info, outdir) if moments else []
    notes.append("Weights are unvalidated: use the ranking to find candidates, then judge the frames and the transcript.")
    for q in quiet:
        q.pop("_n")
    if quiet:
        notes.append("Quiet passages (the sound drops 6 dB or more under the clip's own level for 2 s or more: a "
                     "spoken line, venue sound or a pause in the music; listen to each): "
                     + "; ".join(f"{os.path.basename(q['src'])} {q['in']:g}-{q['out']:g}" for q in quiet))
    res = {"clips": clips, "moments": moments, "sheets": pages, "notes": notes, "quiet_passages": quiet,
           "faces_model": bool(faces.sess is not None)}
    json.dump(res, open(os.path.join(outdir, "selects.json"), "w"), indent=1)
    print(f"{len(moments)} moments from {len(W)} scored seconds of {len(clips)} clip(s) -> {outdir}/selects.json")
    for m in moments:
        print(f"  #{m['rank']:<3d} {os.path.basename(m['src'])[:28]:28s} {m['in']:8.2f}-{m['out']:<8.2f} score {m['score']:5.2f}"
              f"  sharp {m['sharp']:.2f} motion {m['motion']:.2f}"
              + (f"  faces {m['faces']} h {m['face_h']:.2f} luma {m['face_luma']:.0f} focus {m['focus']:.2f}" if m["faces"] else
                 "  no face" if m["faces"] == 0 else "") + ("  [" + ", ".join(m["flags"]) + "]" if m["flags"] else ""))
    for c in clips:
        if "cuts" in c:
            print(f"cuts in {os.path.basename(c['src'])} ({len(c['cuts'])}; no moment crosses one; flash events "
                  f"{', '.join(f'{a:g}-{b:g}' for a, b in c['flashes']) or 'none'}): " + " ".join(f"{t:g}" for t in c["cuts"]))
    for p_ in pages:
        print("sheet: " + p_)
    for n_ in notes:
        print("note: " + n_)


if __name__ == "__main__":
    main()
