#!/usr/bin/env python3
"""picture.py : picture measurements shared by render.py, qc.py, faces.py and selects.py. Not run on its own.

  spot_gain / spot_cube   the local face lift: a shadows-only curve (levels above about 150 are left alone, so a
                          wall behind a head does not glow), read from luma so a face under red light is lifted too
  face_mask               the feathered windows that lift goes through (0 away from every face)
  link_tracks, track_box  faces followed through a clip from detections on a few frames
  edge_scan               black bars and wedges at the frame's edges and corners (black, with picture right beside)
  pregrade_stats, pregrade_share   does a source already carry a grade, and how much of the look it should get
  photo_signature, find_series, spread_order   near-duplicate photos and the same person in neighbouring shots
  phase_shift, shift_residual, face_pose       camera movement between two frames to a fraction of a pixel, what
                          still moves once the camera's move is taken out (the subject), and which way a face looks

Needs numpy only. Every number here is a working value with its reason beside it; none was tuned on camera
originals (none were to hand).
"""
import numpy as np

LUM = np.array([0.2126, 0.7152, 0.0722], np.float32)
# gain: the lift is an exposure gain (x1.6 at full weight), not a gamma: a gamma raises the darkest parts of a face
# most and flattens it to a fog (read on stills of three dark faces: the same faces kept their shape under a gain).
# 1.6 is the most a compressed 8-bit face takes before its blocking shows (a x2.2 lift drew the codec's blocks on a
# motion-blurred face); grow/feather: the oval ends 1.1 x 1.8 box radii out (it used to reach 2.6 and lit the wall)
SPOT = {"gamma": 0.7, "roll": (0.25, 0.60), "toe": (0.02, 0.08), "max": 1.0, "keep": 0.92, "grow": 1.1, "feather": 0.8,
        "gain": 1.6, "groll": (0.25, 0.9)}


# ---------------------------------------------------------------- local face lift
def _smooth(x, a, b):
    u = np.clip((x - a) / max(b - a, 1e-6), 0.0, 1.0)
    return u * u * (3 - 2 * u)


def spot_curve(v, P=SPOT):
    """Luma 0..1 -> lifted luma. A gamma on the shadows with a toe (black stays black) that fades out between
    roll[0] and roll[1], so mid-tones and lights are untouched. Rising everywhere (slope 0.46 or more)."""
    v = np.clip(v, 0.0, 1.0)
    if P.get("gain"):
        return v * (1 + (P["gain"] - 1) * _smooth(v, *P["toe"]) * (1 - _smooth(v, *P["groll"])))
    return v + _smooth(v, *P["toe"]) * (1 - _smooth(v, *P["roll"])) * (np.power(np.maximum(v, 1e-6), P["gamma"]) - v)


def spot_gain(rgb, weight=1.0, P=SPOT):
    """Per-pixel gain (..., 1) of the local lift at a window weight (array or number, 0..max). Hue is kept: all
    three channels take one gain, held back where the brightest channel would pass P["keep"] (a face under red
    light has a low luma and a high red channel: lifted by luma, but its red is not clipped)."""
    y = np.clip(rgb @ LUM, 0.0, 1.0)[..., None]
    mx = np.clip(rgb.max(-1, keepdims=True), 1e-6, 1.0)
    g = spot_curve(y, P) / np.maximum(y, 1e-6)
    g = np.where(y < 1e-5, 1.0, g)
    g = 1 + weight * (g - 1)
    return np.minimum(g, np.maximum(P["keep"] / mx, 1.0))


def spot_cube(path, weight=1.0, n=33, P=SPOT):
    """Write the lift at one weight as a .cube file (red changes fastest)."""
    g = np.linspace(0, 1, n, dtype=np.float32)
    b, gg, r = np.meshgrid(g, g, g, indexing="ij")
    rgb = np.stack([r, gg, b], -1).reshape(-1, 3)
    out = np.clip(rgb * spot_gain(rgb, weight, P), 0, 1)
    with open(path, "w") as f:
        f.write(f"LUT_3D_SIZE {n}\n" + "\n".join("%.5f %.5f %.5f" % tuple(x) for x in out.tolist()) + "\n")


def face_mask(h, w, spots, grow=None, feather=None):
    """(h, w) float32 window for the local lift. spots = [(box 0..1 of this frame, weight)]. Each face is an ellipse
    a little larger than its box at full weight, falling to 0 over `feather` face radii with no step (smoothstep),
    so there is no edge to see; where two windows meet the larger weight wins."""
    grow = SPOT["grow"] if grow is None else grow
    feather = SPOT["feather"] if feather is None else feather
    m = np.zeros((h, w), np.float32)
    if not spots:
        return m
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xx, yy = (xx + 0.5) / w, (yy + 0.5) / h
    for (x0, y0, x1, y1), wt in spots:
        if wt <= 0:
            continue
        rx, ry = max((x1 - x0) / 2 * grow, 1e-3), max((y1 - y0) / 2 * grow, 1e-3)
        d = np.sqrt(((xx - (x0 + x1) / 2) / rx) ** 2 + ((yy - (y0 + y1) / 2) / ry) ** 2)
        u = np.clip((1 + feather - d) / feather, 0.0, 1.0)
        m = np.maximum(m, float(wt) * u * u * (3 - 2 * u))
    return m


def ring_mask(h, w, box, inner=1.5, outer=2.5, others=()):
    """(h, w) bool: the surroundings of a face, between `inner` and `outer` box radii from its centre, without the
    other faces' own ovals. Where the local lift still acts there it shows as a glow on a plain wall."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xx, yy = (xx + 0.5) / w, (yy + 0.5) / h

    def dist(b):
        rx, ry = max((b[2] - b[0]) / 2, 1e-3), max((b[3] - b[1]) / 2, 1e-3)
        return np.sqrt(((xx - (b[0] + b[2]) / 2) / rx) ** 2 + ((yy - (b[1] + b[3]) / 2) / ry) ** 2)
    d = dist(box)
    m = (d >= inner) & (d <= outer)
    for o in others:
        m &= dist(o) > 1.3
    return m


def box_median(y, box):
    """Median of a (h, w) plane inside a 0..1 box (at least 2x2 samples)."""
    h, w = y.shape[-2:]
    r0, c0 = min(int(box[1] * h), h - 2), min(int(box[0] * w), w - 2)
    return float(np.median(y[..., r0:max(int(box[3] * h), r0 + 2), c0:max(int(box[2] * w), c0 + 2)]))


# ---------------------------------------------------------------- following faces through a clip
def link_tracks(dets, times):
    """dets[k] = [(box, score), ...] found on the frame at times[k]. Faces are joined frame to frame by the nearest
    centre (within 0.9 of the larger box side). Returns [{"t": [...], "box": [...], "share": found / frames}],
    longest first, then largest."""
    tracks = []
    for t, found in zip(times, dets):
        used = set()
        for b, _ in sorted(found, key=lambda f: -(f[0][2] - f[0][0]) * (f[0][3] - f[0][1])):
            cx, cy, s = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, max(b[2] - b[0], b[3] - b[1])
            best, bd = None, 0.9 * s
            for k, tr in enumerate(tracks):
                if k in used:
                    continue
                o = tr["box"][-1]
                d = float(np.hypot(cx - (o[0] + o[2]) / 2, cy - (o[1] + o[3]) / 2))
                if d < min(bd, 0.9 * max(s, o[2] - o[0], o[3] - o[1])):
                    best, bd = k, d
            if best is None:
                tracks.append({"t": [], "box": []})
                best = len(tracks) - 1
            used.add(best)
            tracks[best]["t"].append(round(float(t), 3))
            tracks[best]["box"].append([round(float(v), 4) for v in b])
    n = max(len(times), 1)
    for tr in tracks:
        tr["share"] = round(len(tr["t"]) / n, 3)
    tracks.sort(key=lambda tr: (-len(tr["t"]), -(tr["box"][0][2] - tr["box"][0][0]) * (tr["box"][0][3] - tr["box"][0][1])))
    return tracks


def track_box(tr, t):
    """The track's box at source time t: between sightings it moves on a smooth curve through them (a cubic with
    the slope of the neighbouring sightings: a straight line cut the corner wherever a swaying head turned back,
    a tenth of the sway at a quarter-second spacing), before the first and after the last it stays where it was
    seen."""
    ts, bs = tr["t"], tr["box"]
    if t <= ts[0]:
        return list(bs[0])
    if t >= ts[-1]:
        return list(bs[-1])
    k = int(np.searchsorted(ts, t, side="right"))
    h = max(ts[k] - ts[k - 1], 1e-6)
    f = (t - ts[k - 1]) / h
    out = []
    for j in range(4):
        p0, p1 = bs[k - 1][j], bs[k][j]
        m0 = (p1 - bs[k - 2][j]) / max(ts[k] - ts[k - 2], 1e-6) if k >= 2 else (p1 - p0) / h
        m1 = (bs[k + 1][j] - p0) / max(ts[k + 1] - ts[k - 1], 1e-6) if k + 1 < len(ts) else (p1 - p0) / h
        v = ((2 * f ** 3 - 3 * f ** 2 + 1) * p0 + (f ** 3 - 2 * f ** 2 + f) * h * m0
             + (-2 * f ** 3 + 3 * f ** 2) * p1 + (f ** 3 - f ** 2) * h * m1)
        lo, hi = min(p0, p1), max(p0, p1)
        out.append(float(min(max(v, lo - 0.25 * (hi - lo) - 0.01), hi + 0.25 * (hi - lo) + 0.01)))
    return out


def sighting_frames(span, fps, every=0.25, most=240):
    """Which frames of a clip the detector looks at, as frame numbers from the clip's first frame: one every
    `every` seconds however long the clip is (at least 3 on a clip over 0.3 s, one on a shorter one, at most
    `most`), each in the middle of its stretch. A fixed cap of 12 a clip once left an 8 s hold with a sighting
    every 0.67 s, and the window lost a moving face."""
    span = max(float(span), 0.04)
    n = int(min(max(round(span / every), 3 if span > 0.3 else 1), most))
    return sorted({int(round(span * (k + 0.5) / n * fps)) for k in range(n)})


def match_track(tracks, box):
    """The track that is the face in `box` (an editor's "face" box): the one whose centre lies in the box, or holds
    the box's centre, for the longest. None when the detector never saw that face. The track is read every 0.05 s
    between its sightings, not only on them: a box drawn on one frame of a moving face is met between two
    sightings as often as on one."""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    best, bn = None, 0
    for tr in tracks:
        ts = list(tr["t"])
        if len(ts) > 1:
            k = int(min(max((ts[-1] - ts[0]) / 0.05, 1), 400))
            ts = [ts[0] + (ts[-1] - ts[0]) * i / k for i in range(k + 1)]
        n = 0
        for t in ts:
            b = track_box(tr, t)
            tx, ty = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
            n += (box[0] <= tx <= box[2] and box[1] <= ty <= box[3]) or (b[0] <= cx <= b[2] and b[1] <= cy <= b[3])
        if n > bn:
            best, bn = tr, n
    return best


# ---------------------------------------------------------------- black bars and wedges at the frame edge
def edge_scan(y, black=12, step=18):
    """Black bars and wedges on a finished frame. y = (h, w) full-range luma at the film's own size.
    Something is reported only where the frame edge is black (at or under `black`) and the picture right beside
    it is not (2 px further in it is at least `step` brighter), and the black's boundary is a straight line to
    within a pixel: a constant depth along a quarter of a side or more is a "bar", a depth falling in a straight
    line away from a corner is a "wedge". A vignette, a dark room or a black jacket at the edge pass (no
    straight hard line). Returns [{"kind", "side", "from", "to" (0..1 along the side), "depth" (px), "px"}]."""
    y = np.asarray(y, np.float32)
    H, W = y.shape
    D = max(8, int(0.08 * min(H, W)))
    out = []
    views = {"top": y[:D + 3, :], "bottom": y[::-1][:D + 3, :], "left": y[:, :D + 3].T, "right": y[:, ::-1][:, :D + 3].T}
    for side, s in views.items():
        L = s.shape[1]
        dark = s <= black
        depth = np.cumprod(dark, axis=0).sum(axis=0).astype(np.int32)          # how far the black reaches in
        inner = s[np.minimum(depth + 1, D + 2), np.arange(L)]
        hit = (depth >= 1) & (depth <= D) & (inner >= black + step)
        # runs of hit, bridging gaps of up to 2 px
        idx = np.flatnonzero(hit)
        if not len(idx):
            continue
        cuts = np.flatnonzero(np.diff(idx) > 3)
        for a, b in zip(np.r_[idx[0], idx[cuts + 1]], np.r_[idx[cuts], idx[-1]]):
            n = b - a + 1
            d = depth[a:b + 1].astype(np.float32)
            ok = hit[a:b + 1]
            xs = np.arange(n, dtype=np.float32)
            if n >= 3:
                k, c = np.polyfit(xs[ok], d[ok], 1)
                rms = float(np.sqrt(np.mean((d[ok] - (k * xs[ok] + c)) ** 2)))
            else:
                k, c, rms = 0.0, float(d.mean()), 0.0
            corner = a <= 2 or b >= L - 3
            kind = None
            if n >= 0.25 * L and rms <= 1.0 and abs(k) * n <= 2.0:
                kind = "bar"
            elif corner and n >= max(0.02 * L, 16) and rms <= 1.2 and 2 <= d.max() <= n and abs(k) * n >= 1.5:
                # seen from its long side (the short side of the same wedge is a steep line and is skipped): the
                # deep end sits at the corner and the black thins to nothing at the other end
                deep_at_start = d[:max(n // 4, 1)].mean() > d[-max(n // 4, 1):].mean()
                thin = (k * (n - 1) + c) if deep_at_start else c
                if ((a <= 2 and deep_at_start) or (b >= L - 3 and not deep_at_start)) and thin <= 2.5:
                    kind = "wedge"
            if kind:
                out.append({"kind": kind, "side": side, "from": round(a / L, 3), "to": round((b + 1) / L, 3),
                            "depth": int(d.max()), "px": int(n)})
    return out


def bar_scan(y, dark=48, flat=10, step=14):
    """Letterbox and pillarbox bars of any depth, also a matte (lifted) one that edge_scan's black limit misses.
    y = (h, w) full-range luma. Returns (bars, bands).
    bands = {side: depth}: how far a flat dark band reaches in from each edge (every line flat: its 1st to 99th
    percentile within `flat` levels; dark: mean at or under `dark`; at the level of the edge line), up to 45% of
    the frame. A dark room gives bands too, so a band alone says nothing.
    bars = the bands of 2 px or more that end on a straight line with picture right behind it (the first line
    past the band is `step` brighter over half its length): [{"kind": "bar", "side", "from": 0, "to": 1, "depth",
    "px", "level"}]. A frame that is black all over gives neither."""
    y = np.asarray(y, np.float32)
    if np.percentile(y, 99) < 40:
        return [], {}
    out, bands = [], {}
    for side, s in (("top", y), ("bottom", y[::-1]), ("left", y.T), ("right", y.T[::-1])):
        D = int(0.45 * s.shape[0])
        band = s[:D + 1]
        lo, hi, mean = np.percentile(band, 1, axis=1), np.percentile(band, 99, axis=1), band.mean(axis=1)
        ok = (hi - lo <= flat) & (mean <= dark) & (np.abs(mean - mean[0]) <= 3)
        depth = int(np.cumprod(ok).sum())
        bands[side] = depth
        if depth < 2 or depth > D:
            continue
        if float((s[depth] >= mean[0] + step).mean()) >= 0.5 or float((s[min(depth + 1, s.shape[0] - 1)] >= mean[0] + step).mean()) >= 0.5:
            out.append({"kind": "bar", "side": side, "from": 0.0, "to": 1.0, "depth": depth, "px": int(s.shape[1]),
                        "level": round(float(mean[0]))})
    return out, bands


def edge_text(found):
    """One phrase for a list of edge_scan findings."""
    parts = []
    for f in found[:4]:
        if f["kind"] == "bar":
            parts.append(f"a black bar {f['depth']} px deep along {round((f['to'] - f['from']) * 100)}% of the {f['side']} edge")
        else:
            end = "start" if f["from"] < 0.5 else "end"
            corner = {("top", "start"): "top-left", ("top", "end"): "top-right", ("bottom", "start"): "bottom-left",
                      ("bottom", "end"): "bottom-right", ("left", "start"): "top-left", ("left", "end"): "bottom-left",
                      ("right", "start"): "top-right", ("right", "end"): "bottom-right"}[(f["side"], end)]
            parts.append(f"a black wedge in the {corner} corner ({f['px']} px along the {f['side']} edge, up to {f['depth']} px deep)")
    return "; ".join(parts) + (f" and {len(found) - 4} more" if len(found) > 4 else "")


# ---------------------------------------------------------------- does the source already carry a grade?
EDITOR_MARKS = (b"Lightroom", b"Camera Raw", b"crs:", b"Capture One", b"darktable", b"RawTherapee", b"Luminar",
                b"VSCO", b"Affinity Photo", b"DxO")
PREGRADE = {"floor_lo": 10.0, "floor_hi": 22.0, "encoded_shift": 4.0, "keep_min": 0.35, "wall": 2.0}


def pregrade_stats(rgb):
    """rgb = (n, h, w, 3) frames of one source, 0-255. What a grade leaves behind that a camera file does not:
      floor  the black the picture sits on: the darkest 0.5% of luma, median over the frames that are not black
             (a camera file in a dark room reaches 0-6; a matte grade parks black at 14-30)
      wall   how hard that floor is: darkest 0.5% minus darkest 0.05%. A lifted black is a wall (0-2 levels);
             a camera frame that simply has nothing dark in it (haze, a lit wall) tails off gradually
      top    the brightest 0.5%, highest over the frames (a ceiling under about 235 is a rolled-off white)
      sat    mean saturation, median over frames (reported only: it follows the room's light more than the grade)"""
    a = np.asarray(rgb, np.float32)
    if a.ndim == 3:
        a = a[None]
    y = a @ LUM
    use = [k for k in range(len(a)) if np.percentile(y[k], 99) > 40]           # not a black frame or a fade
    if not use:
        return {"frames": 0, "floor": 0.0, "wall": 0.0, "top": 0.0, "sat": 0.0, "spread": 0.0}
    p05 = np.array([np.percentile(y[k], 0.5) for k in use])
    p005 = np.array([np.percentile(y[k], 0.05) for k in use])
    p995 = np.array([np.percentile(y[k], 99.5) for k in use])
    sat = [float(np.mean((a[k].max(-1) - a[k].min(-1)) / np.maximum(a[k].max(-1), 1.0))) for k in use]
    return {"frames": len(use), "floor": round(float(np.median(p05)), 1), "wall": round(float(np.median(p05 - p005)), 1),
            "top": round(float(p995.max()), 1), "sat": round(float(np.median(sat)), 2),
            "spread": round(float(np.median(p995 - p05)), 1)}


def editor_mark(path, n=262144):
    """Name of a raw developer or editor written in a photo's metadata (first 256 kB), else None. A camera's own
    JPEG names the camera; these names mean the picture was developed by hand. Untested on Joe's own exports."""
    try:
        head = open(path, "rb").read(n)
    except OSError:
        return None
    if head[:2] == b"\xff\xd8":                            # a JPEG: only its metadata blocks, never the picture data
        meta, k = b"", 2                                   # (three letters turn up by chance in 256 kB of it)
        while k + 4 <= len(head) and head[k] == 0xFF and head[k + 1] != 0xDA:
            ln = int.from_bytes(head[k + 2:k + 4], "big")
            if 0xE1 <= head[k + 1] <= 0xEF:
                meta += head[k + 4:k + 2 + ln]
            k += 2 + max(ln, 2)
        head = meta
    else:
        head = head[:65536]
    for m in EDITOR_MARKS:
        if m in head:
            return m.decode().rstrip(":")
    return None


def pregrade_share(st, encoded=False, mark=None, P=PREGRADE, camera=False):
    """(share of the look to apply 0..1, reason). 1 = treat as a camera original.
    The share falls from 1 to keep_min as the black floor goes from floor_lo to floor_hi; a file written by an
    editor or encoder instead of a camera starts encoded_shift levels earlier; a single frame whose floor is not a
    hard wall counts for half (it may just have nothing dark in it). An editor named in a photo's metadata halves
    the share again. Conservative on purpose: a grade with deep blacks cannot be told from a camera file here."""
    if not st or not st.get("frames"):
        return 1.0, "nothing to measure"
    if st.get("spread", 255) < 25:                          # a flat card, fog, a fade: no tonal range to judge
        return 1.0, f"flat frame (spread {st['spread']:.0f}): nothing to judge"
    lo = P["floor_lo"] - (P["encoded_shift"] if encoded else 0.0)
    hi = P["floor_hi"] - (P["encoded_shift"] if encoded else 0.0)
    ev = min(max((st["floor"] - lo) / (hi - lo), 0.0), 1.0)
    soft = st["frames"] < 3 and st["wall"] > P["wall"]
    if soft:
        ev *= 0.5
    # A file that still carries the camera's own tags (make, model) was not written by an editor: a lifted black
    # in it is more likely haze, smoke or glare in the room than a grade. Pixels cannot tell the two apart, so
    # the evidence counts for half and the reason says it is a guess.
    cam_guess = bool(camera and not encoded and not mark and ev >= 0.15)
    if cam_guess:
        ev *= 0.5
    if ev < 0.15:                                          # a level or two over the line is not evidence
        ev = 0.0
    share = 1 - (1 - P["keep_min"]) * ev
    why = (f"black floor {st['floor']:.0f}" + (" (no hard edge: perhaps nothing dark in the frame)" if soft else "")
           + f", brightest {st['top']:.0f}, saturation {st['sat']:.2f}, {st['frames']} frame(s)"
           + (", written by an editor or encoder, not a camera" if encoded else "")
           + (", but the file carries a camera's own tags: haze or smoke in the room reads the same, so this is a guess and "
              "only half of the reduction is applied. Set \"pregrade\": false on it if it is a camera original, true if "
              "it is an export" if cam_guess else ""))
    if mark:
        share = max(P["keep_min"], share * 0.5)
        why += f", metadata names {mark}"
    return round(share, 2), why


# ---------------------------------------------------------------- near-duplicate photos, the same person again
def photo_signature(rgb, faces=()):
    """What makes two photos "the same picture again", without a face model: a 6x4 grid of mean colours (the
    composition), and per face the colour of the clothes under it (in one night nobody changes clothes).
    rgb = (h, w, 3) uint8; faces = [[x0, y0, x1, y1], ...] 0..1. Returns {"grid": (24, 3), "people": [{...}]}."""
    a = np.asarray(rgb, np.float32)
    h, w = a.shape[:2]
    gy, gx = 4, 6
    grid = a[:h // gy * gy, :w // gx * gx].reshape(gy, h // gy, gx, w // gx, 3).mean(axis=(1, 3)).reshape(-1, 3)
    people = []
    for b in faces:
        bw, bh = b[2] - b[0], b[3] - b[1]
        tx0, tx1 = max(b[0] - 0.5 * bw, 0), min(b[2] + 0.5 * bw, 1)          # the chest: 0.6 to 2.2 face heights down
        ty0, ty1 = min(b[3] + 0.6 * bh, 1), min(b[3] + 2.2 * bh, 1)
        hx0, hx1 = max(b[0] - 0.15 * bw, 0), min(b[2] + 0.15 * bw, 1)        # hat, hood or hair: just above the box
        hy0, hy1 = max(b[1] - 0.45 * bh, 0), max(b[1] - 0.05 * bh, 0)

        def mean(x0, y0, x1, y1):
            r0, r1, c0, c1 = int(y0 * h), int(y1 * h), int(x0 * w), int(x1 * w)
            if r1 - r0 < 2 or c1 - c0 < 2:
                return None
            return [round(float(v), 1) for v in np.median(a[r0:r1, c0:c1].reshape(-1, 3), axis=0)]
        people.append({"box": list(b), "torso": mean(tx0, ty0, tx1, ty1), "head": mean(hx0, hy0, hx1, hy1),
                       "skin": mean(b[0] + 0.25 * bw, b[1] + 0.3 * bh, b[2] - 0.25 * bw, b[3] - 0.2 * bh)})
    return {"grid": grid, "people": people}


def _chroma(c):
    """Colour without brightness (the same jacket in light and in shade): share of each channel, plus a soft
    brightness term."""
    c = np.asarray(c, np.float32)
    s = max(float(c.sum()), 1.0)
    return np.array([c[0] / s, c[1] / s, c[2] / s, min(float(c.mean()) / 255, 1.0) * 0.35], np.float32)


def same_person(p, q, thr=0.075):
    """Two faces in two photos look like the same person: clothes of the same colour, and (when both show) the
    same hat/hair and skin tone. Only a hint: two people in black hoodies are "the same" here."""
    if not p.get("torso") or not q.get("torso"):
        return False
    d = float(np.abs(_chroma(p["torso"]) - _chroma(q["torso"])).sum())
    if p.get("head") and q.get("head"):
        d = 0.6 * d + 0.4 * float(np.abs(_chroma(p["head"]) - _chroma(q["head"])).sum())
    if p.get("skin") and q.get("skin"):
        d += 0.3 * float(np.abs(_chroma(p["skin"]) - _chroma(q["skin"])).sum())
    return d < thr


def grid_distance(a, b):
    """Mean colour distance of two composition grids, 0-255 (under about 14 = the same frame taken again)."""
    return float(np.abs(a - b).mean())


def find_series(sigs, near=14.0):
    """sigs = [signature, ...] in shooting order. Returns (series, people):
      series  lists of indexes that are the same frame taken again (composition grids within `near`, each joined
              to the one before it or two before it: a series is shot in a row)
      people  lists of indexes that show the same person by the clothes test (a photo can be in several)"""
    n = len(sigs)
    parent = list(range(n))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for i in range(n):
        for j in range(max(0, i - 2), i):
            if grid_distance(sigs[i]["grid"], sigs[j]["grid"]) < near:
                parent[root(i)] = root(j)
    groups = {}
    for i in range(n):
        groups.setdefault(root(i), []).append(i)
    series = [g for g in groups.values() if len(g) > 1]
    # people: greedy clusters over every face of every photo
    clusters = []                                          # [{"ref": person, "photos": set}]
    for i, s in enumerate(sigs):
        for p in s["people"]:
            for c in clusters:
                if same_person(c["ref"], p):
                    c["photos"].add(i)
                    break
            else:
                clusters.append({"ref": p, "photos": {i}})
    people = [sorted(c["photos"]) for c in clusters if len(c["photos"]) > 1]
    return series, people


def spread_order(order, series, people):
    """Re-order `order` (indexes, best first) so that neighbours share neither a series nor a person where that
    can be avoided: at each step the best-ranked photo that does not clash with the one just placed.
    Returns (new order, number of neighbour clashes left)."""
    tag = {}
    for k, g in enumerate(series):
        for i in g:
            tag.setdefault(i, set()).add(("s", k))
    for k, g in enumerate(people):
        for i in g:
            tag.setdefault(i, set()).add(("p", k))
    left, out, clashes = list(order), [], 0
    while left:
        prev = tag.get(out[-1], set()) if out else set()
        pick = next((i for i in left if not (tag.get(i, set()) & prev)), None)
        if pick is None:
            pick = left[0]
            clashes += 1
        out.append(pick)
        left.remove(pick)
    return out, clashes


# ---------------------------------------------------------------- camera movement between two frames
_PHASE = {}


def _phase_tools(shape):
    """Window, frequency grids and low-pass for one frame size, built once."""
    t = _PHASE.get(shape)
    if t is None:
        h, w = shape
        fy, fx = np.fft.fftfreq(h)[:, None].astype(np.float32), np.fft.rfftfreq(w)[None, :].astype(np.float32)
        lp = np.exp(-(fx ** 2 + fy ** 2) / (2 * 0.12 ** 2)).astype(np.float32)
        ideal = float(np.fft.irfft2(lp, s=shape)[0, 0])                 # the peak two identical frames give
        t = _PHASE[shape] = (np.outer(np.hanning(h), np.hanning(w)).astype(np.float32), fx, fy, lp, max(ideal, 1e-9))
    return t


def phase_shift(a, b):
    """How far picture b is moved against picture a: (dx, dy, peak). dx > 0 = the content moved right, dy > 0 =
    down, in pixels of the arrays, to a fraction of a pixel (phase correlation, a parabola through the log of the
    peak and its neighbours). peak is 1.0 for two identical frames and falls toward 0 when there is nothing to
    lock on (a cut, a strobe, a flat wall): under about 0.1 the shift is not to be trusted.
    a, b: 2-D float arrays of one shape (grey). Shifts beyond half the frame wrap round."""
    a, b = np.asarray(a, np.float32), np.asarray(b, np.float32)
    win, fx, fy, lp, ideal = _phase_tools(a.shape)
    A, B = np.fft.rfft2((a - a.mean()) * win), np.fft.rfft2((b - b.mean()) * win)
    R = np.conj(A) * B
    R /= np.abs(R) + 1e-3
    c = np.fft.irfft2(R * lp, s=a.shape)
    h, w = c.shape
    py, px = np.unravel_index(int(np.argmax(c)), c.shape)
    pk = float(c[py, px])

    def sub(l0, l1, l2):
        l0, l1, l2 = (np.log(max(float(v), 1e-9)) for v in (l0, l1, l2))
        den = l0 - 2 * l1 + l2
        return 0.0 if abs(den) < 1e-9 else float(np.clip(0.5 * (l0 - l2) / den, -0.5, 0.5))
    dx = px + sub(c[py, (px - 1) % w], pk, c[py, (px + 1) % w])
    dy = py + sub(c[(py - 1) % h, px], pk, c[(py + 1) % h, px])
    return float(dx - w if dx > w / 2 else dx), float(dy - h if dy > h / 2 else dy), float(pk / ideal)


def shift_residual(a, b, dx, dy):
    """What still differs between a and b once a is moved by (dx, dy) onto b: the movement of what is IN the
    picture, with the camera's own move taken out. Both frames are brought to the same mean and contrast first (a
    strobe or an exposure step is not movement), the move is exact to a fraction of a pixel (a Fourier shift) and
    the edges the move wrapped round are left out. Returns the mean difference in units of the picture's own
    contrast (0 = nothing moved; about 1.1 = two unrelated pictures), or None when the move is over a quarter of
    the frame (too little overlap to say)."""
    a, b = np.asarray(a, np.float32), np.asarray(b, np.float32)
    h, w = a.shape
    if abs(dx) > w / 4 or abs(dy) > h / 4:
        return None
    _, fx, fy, _, _ = _phase_tools(a.shape)
    za, zb = (a - a.mean()) / (a.std() + 4.0), (b - b.mean()) / (b.std() + 4.0)
    moved = np.fft.irfft2(np.fft.rfft2(za) * np.exp(-2j * np.pi * (fx * dx + fy * dy)), s=a.shape)
    my, mx = int(abs(dy)) + 8, int(abs(dx)) + 8
    d = np.abs(moved - zb)[my:h - my, mx:w - mx]
    return float(d.mean()) if d.size else None


def face_pose(box, pts):
    """Which way a detected face looks, from the detector's five landmarks. box = [x0, y0, x1, y1]; pts = right eye,
    left eye, nose, right mouth corner, left mouth corner, each (x, y) in the box's units.
    Returns {"eye": distance between the eyes over the box height, "turn": how far the nose sits from the middle of
    the eyes, in eye distances (signed), "pose": "front" | "profile" | "away"}.
    away: the eyes sit nearly on top of each other (under 0.06 of the box height): the back or the far side of a
    head the detector still boxed. It is not a face to expose for or to rank on. profile: the nose is more than 0.8
    eye distances off the middle: a side-on face, which is a label only (a profile can be the shot)."""
    (rx, ry), (lx, ly), (nx, ny) = pts[0], pts[1], pts[2]
    bh = max(float(box[3] - box[1]), 1e-6)
    eye = float(np.hypot(lx - rx, ly - ry))
    turn = float((nx - (rx + lx) / 2) / (eye + 1e-6))
    ratio = eye / bh
    return {"eye": round(ratio, 3), "turn": round(float(np.clip(turn, -9, 9)), 2),
            "pose": "away" if ratio < 0.06 else "profile" if abs(turn) > 0.8 else "front"}


def edge_width(y, n=400, r=4):
    """How wide the picture's sharpest edges are, in pixels of the array: an absolute reading of focus that does
    not depend on what else was shot that night. At the n strongest gradients the luma is read along the gradient,
    r pixels either way; width = (the step's height there) / (its steepest slope). The lower quarter of those
    widths is returned: a picture in focus has SOME edges about 2 px wide at 640 px, a picture out of focus has
    none under 3. Movement blur widens edges too (a fast pan reads soft). None when the frame has no edge to read
    (black, a flat wall). y: 2-D float array (grey)."""
    y = np.asarray(y, np.float32)
    h, w = y.shape
    if h < 4 * r or w < 4 * r:
        return None
    gx, gy = np.zeros_like(y), np.zeros_like(y)
    gx[:, 1:-1] = (y[:, 2:] - y[:, :-2]) / 2
    gy[1:-1] = (y[2:] - y[:-2]) / 2
    g = np.hypot(gx, gy)
    g[:r], g[-r:], g[:, :r], g[:, -r:] = 0, 0, 0, 0
    n = min(n, g.size // 50)
    idx = np.argpartition(g.ravel(), -n)[-n:]
    yy, xx = np.unravel_index(idx, g.shape)
    gm = g[yy, xx]
    keep = gm >= 4.0
    if int(keep.sum()) < 20:
        return None
    yy, xx, gm = yy[keep], xx[keep], gm[keep]
    ts = np.arange(-r, r + 1, dtype=np.float32)[None, :]
    pa = np.clip(np.rint(yy[:, None] + ts * (gy[yy, xx] / gm)[:, None]).astype(int), 0, h - 1)
    pb = np.clip(np.rint(xx[:, None] + ts * (gx[yy, xx] / gm)[:, None]).astype(int), 0, w - 1)
    prof = y[pa, pb]
    return float(np.percentile((prof.max(1) - prof.min(1)) / gm, 25))

