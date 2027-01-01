#!/usr/bin/env python3
"""selects.py <clip or photo> [...] [--out DIR] [--top 40] [--fps 4] [--max-len 8] [--cuts] [--fast] [--no-faces]
              [--jobs N] [--no-cache]

First pass over a shoot: score every second of every clip and hand back the best moments, ranked, so the editor
judges 40 candidates instead of guessing from a sparse contact sheet. Writes DIR/selects.json and contact sheets
DIR/selects-01.jpg ... (12 moments a page, three frames each: start, best second, end; face box drawn in green).
numpy + ffmpeg; faces need onnxruntime and the YuNet model (models/yunet.onnx in the skill, or $JOE_FACE_MODEL).
Without either it still runs and says so: every "faces" field is then null and the ranking ignores faces.

ONE BAD FILE DOES NOT STOP THE RUN. A file that cannot be read (a download cut short, a sound file, a raw photo)
gets one warning line and an entry in "failed" (selects.json) or "unreadable" (photos.json); the exit code is 1 only
when nothing at all could be read. Each clip's analysis is kept in $JOE_CACHE (default <tmp>/joe-edit-cache) as soon
as that clip is done, keyed by the file, the options and this script's own code, so a rerun, or a run that was
interrupted, only costs the clips that are new (--no-cache reads every clip again). Clips are read by a pool of
half the machine's cores (--jobs N to set it); progress is printed as "scored 7/52, 3 min left".

What is a photo is decided by what the file IS (ffprobe), not by its name. PHOTOS among the inputs are ranked on
their own, into DIR/photos.json and sheets DIR/photos-01.jpg ... (20 a page, main face boxed): sharpness (edge
strength over contrast, read at up to 3000 px; on the main face when it is 8% of the frame height or more), faces
(count, size, brightness, which way they look) and exposure. Each entry: {rank, src, name, size, orientation,
score, sharp (1.0 = the set's median), luma, blown, faces, face, face_h, face_luma, focus, pose, scale, flags,
series, people, clip}. flags: soft (under 0.6 of the median: a FLAG, not a verdict; only under 0.4 does the score
drop), black, blown, face-dark, face-silhouette, away, profile, portrait, near-duplicate (a neighbour in the shooting
order shows the same frame and scores higher, or the very same picture sits elsewhere under another name; "series"
lists the run, which is a ready-made burst). "clip" is an
edit-list clip to paste. photos.json also holds "people" (P1, P2...: photos that seem to
show the same person, by clothes colour under a face: a hint, look first) and "spread" (a running order of the top
picks in which neighbours share neither a series nor a person). Same caveat: unvalidated.
Every photo is on a sheet and in the printed list (up to 200 photos; --top only sets how many the "spread" covers).
"face_boxes" lists every face found with its luma (largest first): the boxes after the first are what "faces"
takes in an edit list. A photo with no face found carries no face flag at all: a note names those photos, because
a back-lit profile is one of them. HEIC/HEIF photos are read through pillow-heif when it is installed (python3 -m
pip install pillow-heif), otherwise listed as unreadable; a camera raw file (.ARW .CR3 .NEF .DNG ...) is skipped
when its JPEG (same name) is among the inputs and listed as unreadable when it is not (raw decoding is untested).

  --top N      how many moments to keep (default 40). Every clip is owed a share of them: half of its share of
               the scored footage, and at least its best moment (so the list can run past N on a big shoot)
  --fps F      moments analysed per second (default 4; at each, three neighbouring frames are read so the camera's
               own movement can be measured; faces are looked for on about 2 a second)
  --max-len S  longest moment in seconds (default 8; no moment is longer). "take_in"/"take_out" give the whole
               usable stretch around it, for a hold extended by hand
  --cuts       the input is an edited film (an export being recut): find its cuts with scripts/cuts.py, split at
               them so no moment crosses one, print the cut list and store it per clip in selects.json ("cuts",
               "flashes"), and list the quiet passages. Camera files have none; without it a strobe cannot be
               mistaken for a cut. Dissolves and fades are not found: check a moment's first and last frames
  --fast       key frames only: about 2x quicker on camera files (measured 2.3x on long-GOP 4K), but as few as one
               frame per 1-2 s: sharpness and faces get coarse, and camera movement (pan, shake, whips) and the
               subject's movement are NOT measured, so a shaky take is not marked. Rerun without it on what matters
  --no-faces   skip face detection
  --jobs N     clips analysed at once (default: half the cores)
  --no-cache   do not read or write the per-clip cache

selects.json:
  clips    [{src, name (path under the inputs' common folder: two cards can both hold C0001.MP4), camera (its
           folder), dur, size, fps, vfr, codec, bits, transfer, rotation, audio, created, seconds_scored,
           rejected: {black, blown, soft, whip}, cuts, flashes (--cuts only; "rejected" then also counts "flash":
           stretches that lie inside a flash event)}], printed as an inventory sorted by time within each camera
  failed   [{src, why}]: inputs that could not be read
  moments  ranked best first; no time is past the clip's last frame, so "in"/"out" paste into an edit list as they
           are: {rank, src, name, in, out, peak (best second), take_in, take_out, score, sharp,
           motion (change between analysed frames, camera move included), subject (movement left once the camera's
           move is taken out; 1.0 = the shoot's median), shake and sway (% of the frame width, see below), edge_px
           (width of the sharpest edges at 640 px: about 2 in focus, over 3 out of focus), pan ([x, y] % of
           the width per second), pan_in, pan_out (the same at the moment's first and last second: cut between two
           shots that travel the same way), face_in, face_out (centre [x, y] of the main face there: where the eye
           is when the cut comes), audio_db, luma, scale ("close" face 30% of the height or more | "medium" 12% or
           more | "wide" | "no-face"), faces (most seen at once), face_h (largest face height, share of frame
           height), focus (x-centre of the main face, 0..1: paste as the clip's "focus" for a 9:16 crop), face
           (box [x0,y0,x1,y1] at face_t: paste as the clip's "face" so the renderer exposes for it), face_luma
           (median luma inside the box, 0-255), pose ("front" | "profile"), like (rank of a better moment that
           shows nearly the same picture: 0.3 was taken off this one's score), flags}
  flags    "face-dark" = face below 40/255 (rules.md rule 4: needs the "face" box, or another take);
           "face-silhouette" = face within 8 levels of the frame's black (a texture shot, not a hero shot);
           "shaky" = the camera jitters (see below); "calm" = steady and little moves in it for 3 s or more (a
           hold); "soft" = sharpness under 0.7 of the shoot's median (movement blurs: a flag, the second is only
           thrown out under 0.4), or no edge narrower than 3 px while the camera is not panning fast (out of
           focus: 0.5 to 1.0 off the score); "rise" = the sound jumps here (see crowd_rises); "quiet" / "loud" = sound in
           the bottom / top sixth of the shoot; "short" = under 1.5 s (not with --cuts: an export's shots are all
           short); "speech?" = inside a speech candidate; "quiet-passage" (--cuts) = inside a quiet passage
  speech_candidates  [{src, in, out, prob, voice_db}]: 2 s or more where a voice detector (Silero VAD, models/
           silero_vad.onnx) reads speech and the voice band (300-3000 Hz) stands 5 dB or more further above the
           bass than in the clip as a whole. UNVALIDATED: it also fires on sung vocals in the music, and nothing
           was measured on raw camera sound. Listen, or send them to the transcriber (stt_audio.sh --passages).
           The best second of each (eight at most) is kept as a moment whatever its score
  crowd_rises  the five strongest jumps of the 1-4 kHz band (6 dB or more within 0.5-3 s): a cheer, a laugh, a
           shout, or in an edited film the music's drop. [{src, t, rise_db}]
  whips    [{src, t, dir (degrees the picture travels: 0 right, 90 up; null when too blurred to measure), speed (%
           of the width per second)}]: the seconds thrown out as whip pans, kept because two whips that travel the
           same way are a ready-made whip cut. Pairs within 45 degrees are printed
  quiet_passages  (--cuts only) [{src, in, out, db_below_clip}]: 2 s or more where the sound sits 6 dB or more
           under the clip's own median level: where the music makes room for a spoken line. The best second of
           each is kept as a moment whatever its score

What it measures. At each analysed moment three neighbouring frames are read at 640 px: edge strength relative to
contrast (sharpness), luma percentiles, blown share, and between the neighbours the camera's own move, to a
fraction of a pixel (phase correlation at 320 px; pairs with nothing to lock on are skipped). From that, per second:
"pan" (the steady part), "shake" (the median change of the move from one frame to the next, as % of the width,
scaled to 50 frames a second: jitter), "sway" (how far the camera's speed swings round its own mean over the second
and its neighbours, % of the width a frame at 50 fps: the slow 1-3 Hz swing of a hand-held camera, which "shake"
hardly sees) and "subject" (what still differs once the camera's move is undone: people moving).
Per second also the 8 kHz RMS. A second is rejected when it is black (99th-percentile luma under 40), blown (a
fifth of the picture at 250+), very soft (sharpness under 0.4 of the shoot's median) or a whip (change in the top
2% and over 4x the median). The rest score
  0.4*sharpness (no credit beyond "sharp enough") + 0.5*subject movement + 0.3*sound + 0.3 on a sound rise
  + 1.2*face (presence x size) + 0.15 per extra face (up to three) - exposure penalty - 0.5 to 1.5 when shaky (and no credit for movement then)
(robust z-scores over the whole shoot). What that is meant to do: a second in which people move and the room is
loud outranks a sharper, stiller one, and A SHAKY MOMENT IS NEVER RANKED FIRST while a steady one exists. "shaky" is
shake over 0.3% or sway over 0.4% of the width: working thresholds from synthetic shake and one swayed copy, NOT
calibrated on camera originals (a pan that speeds up or stops inside one second can read as sway). A second is a
whip only when the camera travels 20% of the width a second or more. A face
turned away (eyes nearly on top of each other in the detector's landmarks) counts as no face; in frames with a
median luma under 60 faces are also looked for on a brightened copy. At least a fifth of the list shows no face
(rooms, hands, lights: texture), when the shoot has such seconds.
THE WEIGHTS ARE A STARTING POINT, NOT VALIDATED against an editor's picks: nothing here knows a laugh from a yawn.
The ranking finds candidates, it does not choose the film. Reactions, a joke and who matters to Joe are still read
from the frames and the transcript. Log/HDR footage is scored as recorded (flat), which is fine for ranking but not
for face_luma; a 10-bit clip with a flat picture and no transfer tag gets a printed hint that it may be log.
"""
import concurrent.futures as cf, hashlib, json, math, os, subprocess, sys, tempfile, time
try:
    import numpy as np
except ImportError:
    sys.exit("selects.py: needs numpy (python3 -m pip install numpy)")

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import picture as pic                                      # photo signatures, camera movement, face pose
S = 640                                   # analysis frames are SxS, the picture letterboxed inside
SHAKY = 0.3                               # % of the width: median frame-to-frame change of the camera's move (at 50 fps)
SWAY = 0.4                                # % of the width a frame (at 50 fps): how far the camera's speed swings round its own mean
SOFT_EW = 3.0                             # px at 640: no edge in the picture is narrower than this = out of focus
SOFT_PAN = 12.0                           # % of the width a second: above it a wide edge is the pan's blur, not focus
WHIP_MIN = 20.0                           # % of the width a second: a measured move slower than this is not a whip pan
LOCK = 0.10                               # phase-correlation peak under which a pair of frames has nothing to lock on
DARK = 60                                 # frame median luma under which faces are also looked for on a brightened copy
GAMMA_LUT = (255 * (np.arange(256) / 255.0) ** 0.5).astype(np.uint8)


def opt(name, default, cast=float):
    return cast(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


def _rate(v, key):
    try:
        num, den = (v.get(key) or "0/1").split("/")
        return (int(num) / int(den), f"{int(num)}/{int(den)}") if int(den) and int(num) else (0.0, "")
    except ValueError:
        return 0.0, ""


def probe(src):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", src],
                       capture_output=True, text=True)
    try:
        j = json.loads(r.stdout or "{}")
    except ValueError:
        j = {}
    vs = [s for s in j.get("streams") or [] if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")]
    if not vs:
        raise SystemExit(f"selects.py: no video in {src}")
    v = vs[0]
    w, h = v["width"], v["height"]
    rot = 0
    for sd in v.get("side_data_list") or []:
        if "rotation" in sd:
            rot = int(float(sd.get("rotation", 0)))
        if abs(int(float(sd.get("rotation", 0)))) % 180 == 90:
            w, h = h, w
    sar = v.get("sample_aspect_ratio", "1:1").split(":")
    try:                                 # only a really anamorphic pixel changes the shape: 1216:1215 is a square pixel
        ratio = int(sar[0]) / int(sar[1]) if len(sar) == 2 and int(sar[1]) else 1.0
    except ValueError:
        ratio = 1.0
    if ratio > 0 and abs(ratio - 1) > 0.02:
        w = int(round(w * ratio / 2)) * 2
    avg, avg_s = _rate(v, "avg_frame_rate")
    real, real_s = _rate(v, "r_frame_rate")
    fmt = j.get("format", {})
    au = next((s for s in j.get("streams") or [] if s.get("codec_type") == "audio"), None)
    pf = v.get("pix_fmt") or ""
    try:
        bits = int(v.get("bits_per_raw_sample") or 0)
    except ValueError:
        bits = 0
    if not bits:
        bits = next((b for b in (16, 14, 12, 10) if f"p{b}" in pf or f"{b}le" in pf or f"{b}be" in pf), 8)
    try:
        dur = float(fmt.get("duration") or v.get("duration") or 0)
    except ValueError:
        dur = 0.0
    try:                                 # the picture's own length: the sound often runs a few frames past it
        vdur = min(float(v.get("duration") or 0) or dur, dur or 1e9)
    except ValueError:
        vdur = dur
    return {"w": w, "h": h, "fps": round(avg or real, 3), "dur": dur, "vdur": vdur,
            "rate": avg_s or real_s or "25/1", "vfr": bool(avg and real and abs(avg - real) / real > 0.01),
            "codec": v.get("codec_name"), "bits": bits, "transfer": v.get("color_transfer"), "rotation": rot,
            "audio_codec": (f"{au.get('codec_name')} {au.get('channels', '?')}ch {au.get('sample_rate', '?')}" if au else None),
            "created": (fmt.get("tags") or {}).get("creation_time") or (v.get("tags") or {}).get("creation_time")}


# ------------------------------------------------------------------ faces (YuNet, 640x640 BGR 0-255)
class Faces:
    def __init__(self, off=None):
        self.why = None
        self.sess = None
        if off if off is not None else "--no-faces" in sys.argv:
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

    def find(self, rgb, thr=0.8, kps=False):
        """rgb: SxSx3 uint8. Returns [(score, x0, y0, x1, y1)] in pixels of the SxS frame, best first. With
        kps=True each entry gains a sixth item: the five landmarks [(x, y)] (right eye, left eye, nose, right
        mouth corner, left mouth corner), or None when the model has no landmark output."""
        x = rgb[:, :, ::-1].astype(np.float32).transpose(2, 0, 1)[None]
        out = dict(zip(self.names, self.sess.run(None, {self.inp: x})))
        cand = []
        for st in (8, 16, 32):
            sc = np.sqrt(np.clip(out[f"cls_{st}"].reshape(-1), 0, 1) * np.clip(out[f"obj_{st}"].reshape(-1), 0, 1))
            bb = out[f"bbox_{st}"].reshape(-1, 4)
            kp = out[f"kps_{st}"].reshape(-1, 10) if kps and f"kps_{st}" in out else None
            n = S // st
            for i in np.flatnonzero(sc > thr):
                r, c = divmod(int(i), n)
                cx, cy = (c + bb[i, 0]) * st, (r + bb[i, 1]) * st
                w, h = np.exp(bb[i, 2]) * st, np.exp(bb[i, 3]) * st
                f = (float(sc[i]), cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
                if kps:
                    f += ([(float((kp[i, 2 * q] + c) * st), float((kp[i, 2 * q + 1] + r) * st)) for q in range(5)]
                          if kp is not None else None,)
                cand.append(f)
        cand.sort(key=lambda f: -f[0])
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

    def look(self, pad, thr, dark):
        """Faces in a padded SxS frame, as shot and, when `dark`, also on a brightened copy (gamma 0.5): a face at
        a third of its exposure is missed as shot. A box from the brightened copy is kept only when its centre is
        in no box already found. Returns [(score, x0, y0, x1, y1, landmarks, lifted)]."""
        got = [f + (False,) for f in self.find(pad, thr, kps=True)]
        if dark:
            for f in self.find(GAMMA_LUT[pad], thr, kps=True):
                cx, cy = (f[1] + f[3]) / 2, (f[2] + f[4]) / 2
                if not any(g[1] <= cx <= g[3] and g[2] <= cy <= g[4] for g in got):
                    got.append(f + (True,))
        return got


class Speech:
    """Silero VAD (models/silero_vad.onnx, or $JOE_VAD_MODEL): the chance of speech in each 32 ms of 16 kHz sound."""

    def __init__(self):
        self.why, self.sess = None, None
        path = next((p for p in (os.environ.get("JOE_VAD_MODEL", ""), os.path.join(SKILL, "models", "silero_vad.onnx"))
                     if p and os.path.exists(p)), None)
        if not path:
            self.why = "voice model not found (models/silero_vad.onnx in the skill, or set $JOE_VAD_MODEL)"
            return
        try:
            import onnxruntime as ort
            so = ort.SessionOptions()
            so.intra_op_num_threads = 1
            so.log_severity_level = 3
            self.sess = ort.InferenceSession(path, so, providers=["CPUExecutionProvider"])
        except Exception as ex:
            self.why = f"voice detection unavailable ({type(ex).__name__}: {str(ex)[:80]})"

    def probs(self, a):
        """a: float32 mono at 16 kHz. Returns the speech probability of each 512-sample step."""
        st, ctx, out = np.zeros((2, 1, 128), np.float32), np.zeros(64, np.float32), []
        sr = np.array(16000, np.int64)
        for i in range(0, len(a) - 512 + 1, 512):
            p, st = self.sess.run(None, {"input": np.concatenate([ctx, a[i:i + 512]])[None], "state": st, "sr": sr})
            ctx = a[i + 512 - 64:i + 512]
            out.append(float(p[0, 0]))
        return np.array(out, np.float32)


def speech_runs(src, aud8, voice):
    """Speech candidates of one clip: [{in, out, prob, voice_db}] (see the docstring: unvalidated)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", src, "-vn", "-ac", "1", "-ar", "16000", "-af",
                          "highpass=f=250,lowpass=f=3500,dynaudnorm", "-f", "s16le", "-"], capture_output=True).stdout
    a = np.frombuffer(raw[:len(raw) // 2 * 2], np.int16).astype(np.float32) / 32768
    if len(a) < 16000 * 2:
        return []
    pr = voice.probs(a)
    n = int(len(pr) / 31.25)
    sec = np.array([pr[int(k * 31.25):int((k + 1) * 31.25)].mean() for k in range(n)])
    # the voice band against the bass, per second, from the sound as recorded
    m = min(n, len(aud8) // 8000)
    ratio = np.zeros(n, np.float32)
    f = np.fft.rfftfreq(8000, 1 / 8000)
    for k in range(m):
        sp = np.abs(np.fft.rfft(aud8[k * 8000:(k + 1) * 8000] * np.hanning(8000))) ** 2
        ratio[k] = 10 * np.log10((sp[(f >= 300) & (f <= 3000)].sum() + 1e-12) / (sp[f < 150].sum() + 1e-12))
    med = float(np.median(ratio[:m])) if m else 0.0
    mostly = float((sec > 0.5).mean()) > 0.5                    # a clip of talking has no music to stand out from
    runs, k = [], 0
    while k < n:
        if sec[k] > 0.5:
            j = k
            while j < n and sec[j] > 0.35:
                j += 1
            if j - k >= 2 and (mostly or float(ratio[k:j].mean()) >= med + 5):
                runs.append({"in": float(k), "out": float(j), "prob": round(float(sec[k:j].mean()), 2),
                             "voice_db": round(float(ratio[k:j].mean()) - med, 1)})
            k = j
        else:
            k += 1
    return runs


def sound_rises(aud8):
    """Jumps of the 1-4 kHz band: [{t, rise_db}], 6 dB or more against the quietest half second of the 0.5-3 s
    before. A cheer, a laugh or a shout in a camera file; the drop in an edited film."""
    hop = 2000                                                   # a quarter second at 8 kHz
    n = len(aud8) // hop
    if n < 8:
        return []
    f = np.fft.rfftfreq(hop, 1 / 8000)
    band = f >= 1000
    win = np.hanning(hop)
    L = np.array([10 * np.log10((np.abs(np.fft.rfft(aud8[k * hop:(k + 1) * hop] * win)[band]) ** 2).mean() / hop + 1e-12)
                  for k in range(n)])
    L = np.maximum(L, -70.0)                                     # digital silence is not a floor to jump 40 dB from
    L2 = np.convolve(L, [0.5, 0.5], "valid")                     # half-second level; L2[k] covers k*0.25 .. +0.5 s
    rise = np.zeros(len(L2))
    for k in range(4, len(L2)):
        rise[k] = L2[k] - L2[max(0, k - 12):k - 1].min()
    out = []
    for k in np.argsort(-rise):
        if rise[k] < 6 or L2[k] < -60 or len(out) >= 10:
            break
        if all(abs(k * 0.25 - o["t"]) >= 3 for o in out):
            out.append({"t": round(k * 0.25, 2), "rise_db": round(float(rise[k]), 1)})
    return sorted(out, key=lambda o: o["t"])


# ------------------------------------------------------------------ one clip
def analyse(src, fps, faces, fast, cuts, voice=None):
    p = probe(src)
    k = S / max(p["w"], p["h"])
    cw, ch = int(round(p["w"] * k / 2)) * 2, int(round(p["h"] * k / 2)) * 2
    ox, oy = (S - cw) // 2, (S - ch) // 2
    vf = f"scale={cw}:{ch}:flags=bilinear,pad={S}:{S}:{ox}:{oy},format=rgb24"
    rate = p["fps"] or 25.0
    times = None
    step = max(3, int(round(rate / fps)))          # every step-th frame is analysed, with the two frames after it
    if fast:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "packet=pts_time,flags", "-of", "csv=p=0", src], capture_output=True, text=True)
        times = sorted(float(l.split(",")[0]) for l in r.stdout.splitlines() if "K" in l and l[0].isdigit())
        cmd = ["ffmpeg", "-v", "error", "-nostdin", "-skip_frame", "nokey", "-i", src, "-an", "-vf", vf,
               "-fps_mode", "passthrough", "-f", "rawvideo", "-"]
    else:
        # fps= first: a variable-rate or rate-changing file becomes a steady one, so frame n sits at n / rate
        cmd = ["ffmpeg", "-v", "error", "-nostdin", "-i", src, "-an", "-vf",
               f"fps={p['rate']},select='lt(mod(n,{step}),3)'," + vf, "-fps_mode", "passthrough", "-f", "rawvideo", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    lum = np.array([0.2126, 0.7152, 0.0722], np.float32)
    every = 1 if fast else max(1, int(round(fps / 2)))
    rows, prev, i, j, trip = [], None, 0, 0, []
    nb = S * S * 3
    while True:
        buf = proc.stdout.read(nb)
        if len(buf) < nb:
            break
        fr = np.frombuffer(buf, np.uint8).reshape(S, S, 3)
        a = fr[oy:oy + ch, ox:ox + cw]
        y = a.astype(np.float32) @ lum
        ys = (y[0::2, 0::2] + y[1::2, 0::2] + y[0::2, 1::2] + y[1::2, 1::2]) / 4       # 2x2 mean tames sensor noise
        pos = 0 if fast else j % 3
        j += 1
        if pos:                                    # a neighbour of the analysed frame: only the camera's move is read
            if float(np.abs(ys - trip[-1]).mean()) < 1e-4:
                # the very same frame: in a variable-rate file the rate filter filled a gap (nothing to read); in a
                # steady one the camera is locked off and nothing moved
                rows[-1]["_mv"].append(None if p["vfr"] else (0.0, 0.0, 1.0, 0.0))
            else:
                dx, dy, pk = pic.phase_shift(trip[-1], ys)
                rows[-1]["_mv"].append((dx, dy, pk, pic.shift_residual(trip[-1], ys, dx, dy) if pk >= LOCK else None))
            trip.append(ys)
            continue
        g = np.abs(np.diff(ys, axis=1))[:-1] + np.abs(np.diff(ys, axis=0))[:, :-1]
        p2, p50, p99 = np.percentile(ys, [2, 50, 99])
        hh, ww = ys.shape
        tn = ys[:hh // 9 * 9, :ww // 16 * 16].reshape(9, hh // 9, 16, ww // 16).mean((1, 3))
        row = {"t": (times[i] if times and i < len(times) else i / fps) if fast else i * step / rate,
               "sharp": float(np.percentile(g, 95) / (p99 - p2 + 16)), "mean": float(ys.mean()), "p2": float(p2),
               "p99": float(p99), "blown": float((a.max(-1) >= 250).mean()),
               "motion": float(np.abs(ys - prev).mean()) if prev is not None else None,
               "ew": pic.edge_width(y),
               "faces": None, "away": 0, "_mv": [], "tn": [int(round(v)) for v in tn.reshape(-1)]}
        if faces.sess is not None and i % every == 0:
            fs = []
            for sc, x0, y0, x1, y1, pts, lifted in faces.look(fr, 0.8, p50 < DARK):
                bx = [(x0 - ox) / cw, (y0 - oy) / ch, (x1 - ox) / cw, (y1 - oy) / ch]
                if bx[2] <= 0 or bx[3] <= 0 or bx[0] >= 1 or bx[1] >= 1 or bx[3] - bx[1] < 0.06:
                    continue                                     # off the picture, or too small to matter on a phone
                pose = pic.face_pose([x0, y0, x1, y1], pts)["pose"] if pts else "front"
                if pose == "away":                               # the back of a head: not a face to rank or expose on
                    row["away"] += 1
                    continue
                bx = [float(min(max(v, 0), 1)) for v in bx]
                # the middle 70% of the box: skin, not hair or background
                mx, my = 0.15 * (bx[2] - bx[0]), 0.15 * (bx[3] - bx[1])
                r0, r1 = int((bx[1] + my) * ch), max(int((bx[3] - my) * ch), int((bx[1] + my) * ch) + 1)
                c0, c1 = int((bx[0] + mx) * cw), max(int((bx[2] - mx) * cw), int((bx[0] + mx) * cw) + 1)
                fs.append({"box": [round(v, 3) for v in bx], "score": round(sc, 2), "pose": pose, "lifted": bool(lifted),
                           "luma": float(np.median(y[r0:r1, c0:c1])) if y[r0:r1, c0:c1].size else 0.0})
            row["faces"] = fs
        rows.append(row)
        prev, trip = ys, [ys]
        i += 1
    proc.stdout.close()
    proc.wait()
    if not rows:
        return p, [], None
    if len(rows) > 1:
        rows[0]["motion"] = rows[1]["motion"]
    else:
        rows[0]["motion"] = 0.0
    wpx = max(cw // 2, 1)
    for r in rows:                                 # the camera's move at this moment, from its three frames
        mv = [m for m in r.pop("_mv")]
        good = [m for m in mv if m is not None and m[2] >= LOCK]
        r["pairs"], r["locked"] = len([m for m in mv if m is not None]), len(good)
        r["pan"] = [float(np.mean([m[0] for m in good])), float(np.mean([m[1] for m in good]))] if good else None
        res = [m[3] for m in good if m[3] is not None]
        r["resid"] = float(np.mean(res)) if res else None
        r["acc"] = (float(np.hypot(mv[1][0] - mv[0][0], mv[1][1] - mv[0][1])) if len(mv) == 2 and len(good) == 2 else None)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", src, "-vn", "-ac", "1", "-ar", "8000", "-f",
                          "s16le", "-"], capture_output=True).stdout
    aud = np.frombuffer(raw[:len(raw) // 2 * 2], np.int16).astype(np.float32) / 32768 if raw else None
    p["rises"] = sound_rises(aud) if aud is not None else []
    p["speech"] = None
    if aud is not None and voice is not None and voice.sess is not None:
        try:
            p["speech"] = speech_runs(src, aud, voice)
        except Exception as ex:                                  # the voice model is a help, never a reason to stop
            p["speech_why"] = f"{type(ex).__name__}: {str(ex)[:80]}"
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
    # the last time an edit can name: one frame before the end of the PICTURE (the sound often runs a little longer,
    # and render.py refuses an "out" past the last frame)
    end = max((p["vdur"] or p["dur"]) - 1.0 / rate, 0.0) if (p["vdur"] or p["dur"]) else None
    if end is not None and not fast and rows[-1]["t"] < 0.8 * p["dur"] - 1.0:
        end = rows[-1]["t"] + step / rate              # a file cut short: nothing past the last frame that decoded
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
        cut_end = bool(nxt) and e < len(rows) and shot[e] != s0
        if not cut_end:
            t1 = min(t1, t0 + 1.0)
        if end is not None and t1 > end:
            t1 = math.floor(end * 1000) / 1000
        if t1 < t0 + 0.02:                             # a last analysed frame on the file's very last frame: no second to score
            j = e
            continue
        seg = aud[int(t0 * 8000):int(t1 * 8000)] if aud is not None else None
        pans = [r["pan"] for r in rs if r["pan"]]
        accs = [r["acc"] for r in rs if r["acc"] is not None]
        ress = [r["resid"] for r in rs if r["resid"] is not None]
        npair = sum(r["pairs"] for r in rs)
        # sway: the camera's speed at each analysed moment of this second and the one either side, against their
        # own mean. A steady pan gives 0; a hand-held swing of 1-3 Hz (which "shake", a frame-to-frame change,
        # hardly sees) gives its speed
        near = [r["pan"] for n_, r in enumerate(rows[max(j - 1, 0):min(e + 1, len(rows))], max(j - 1, 0)) if r["pan"] and shot[n_] == s0]
        sway = None
        if len(near) >= 3:
            q_ = np.array(near, np.float32)
            sway = float(np.sqrt(((q_ - q_.mean(0)) ** 2).sum(1).mean())) / wpx * 100 * (rate / 50.0)
        elif wins and wins[-1]["shot"] == s0:             # a stub at the end of a take: too few readings of its own
            sway = wins[-1]["sway"]
        ews = [r["ew"] for r in rs if r.get("ew") is not None]
        wins.append({"t0": round(t0, 3), "t1": round(t1, 3), "shot": s0,
                     "sharp": float(np.mean([r["sharp"] for r in rs])), "motion": float(np.mean([r["motion"] for r in rs])),
                     "mean": float(np.mean([r["mean"] for r in rs])), "p2": float(np.mean([r["p2"] for r in rs])),
                     "p99": float(np.mean([r["p99"] for r in rs])), "blown": float(np.mean([r["blown"] for r in rs])),
                     "db": float(20 * np.log10(np.sqrt((seg ** 2).mean()) + 1e-5)) if seg is not None and len(seg) else None,
                     "nface": max((len(f) for f in fs), default=0) if fs else (None if faces.sess is None else 0),
                     "fshare": float(np.mean([len(f) > 0 for f in fs])) if fs else 0.0, "main": main,
                     "away": max(r["away"] for r in rs),
                     # % of the width per second; % of the width per frame step, as it would read at 50 frames a second
                     "pan": [round(float(np.mean([q[0] for q in pans])) * rate / wpx * 100, 2),
                             round(float(np.mean([q[1] for q in pans])) * rate / wpx * 100, 2)] if pans else None,
                     "shake": round(float(np.median(accs)) / wpx * 100 * (rate / 50.0) ** 2, 4) if accs else None,
                     "sway": round(sway, 4) if sway is not None else None,
                     "ew": round(float(np.median(ews)), 2) if ews else None,
                     "resid": float(np.mean(ress)) if ress else None,
                     "lock": round(sum(r["locked"] for r in rs) / npair, 2) if npair else None,
                     "tn": rs[len(rs) // 2]["tn"]})
        j = e
    if rows[-1]["t"] < 0.8 * p["dur"] - 1.0 and not fast:
        p["partial"] = round(rows[-1]["t"], 1)          # the file ends before its stated length: a cut-short copy
    p["lit"] = [round(float(np.median([r["p2"] for r in rows])), 1), round(float(np.median([r["p99"] for r in rows])), 1)]
    return p, wins, aud is not None


# ------------------------------------------------------------------ the per-clip cache and the worker pool
def cache_dir():
    return os.environ.get("JOE_CACHE") or os.path.join(tempfile.gettempdir(), "joe-edit-cache")


def code_stamp():
    """A hash of the code a clip's analysis depends on: an edit to any of it makes every cached analysis stale."""
    h = hashlib.sha1()
    for f in ("selects.py", "picture.py", "cuts.py"):
        try:
            h.update(open(os.path.join(HERE, f), "rb").read())
        except OSError:
            pass
    for m in ("yunet.onnx", "silero_vad.onnx"):
        q = os.path.join(SKILL, "models", m)
        h.update(f"{m}:{os.path.getsize(q) if os.path.exists(q) else 0}".encode())
    return h.hexdigest()


def cache_key(src, opts, stamp):
    st = os.stat(src)
    return hashlib.sha1(json.dumps([os.path.abspath(src), st.st_size, int(st.st_mtime), opts, stamp,
                                    os.environ.get("JOE_FACE_MODEL", ""), os.environ.get("JOE_VAD_MODEL", "")]).encode()).hexdigest()


_TOOLS = {}


def _work(job):
    """One clip, in a worker process: ("ok", p, wins, has_audio) or ("fail", why). Never raises."""
    src, fps, fast, cuts, nofaces, path = job
    try:
        if "faces" not in _TOOLS:
            _TOOLS["faces"], _TOOLS["voice"] = Faces(off=nofaces), Speech()
        p, wins, has_audio = analyse(src, fps, _TOOLS["faces"], fast, cuts, _TOOLS["voice"])
        if not wins:
            return "fail", "no frame could be decoded (a download cut short, or a damaged file)"
        res = ("ok", p, wins, bool(has_audio))
        if path:                                                 # kept as soon as this clip is done
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                tmp = f"{path}.{os.getpid()}.tmp"
                json.dump(res, open(tmp, "w"))
                os.replace(tmp, path)
            except OSError:
                pass
        return res
    except SystemExit as ex:
        return "fail", str(ex).replace("selects.py: ", "").replace(" in " + src, "").replace(" " + src, "") or "cannot be read"
    except Exception as ex:
        return "fail", f"{type(ex).__name__}: {str(ex)[:120]}"


def left(sec):
    return f"{sec:.0f} s" if sec < 90 else f"{sec / 60:.0f} min"


def analyse_all(srcs, fps, fast, cuts, nofaces, jobs, use_cache):
    """Every clip through _work, cached ones first. Returns {src: result}; prints the progress to stderr."""
    stamp = code_stamp() if use_cache else ""
    out, todo = {}, []
    for src in srcs:
        path = None
        if use_cache:
            try:
                path = os.path.join(cache_dir(), "selects-" + cache_key(src, [fps, fast, cuts, nofaces], stamp) + ".json")
                out[src] = tuple(json.load(open(path)))
                os.utime(path)
                continue
            except (OSError, ValueError):
                pass
        todo.append((src, fps, fast, cuts, nofaces, path))
    if len(out):
        print(f"selects.py: {len(out)} of {len(srcs)} clip(s) from the cache", file=sys.stderr)

    def size(j):
        try:
            return max(os.path.getsize(j[0]), 1)
        except OSError:
            return 1
    total, done, t0 = sum(size(j) for j in todo), 0, time.time()

    def report(j, res):
        nonlocal done
        done += size(j)
        out[j[0]] = res
        n = sum(1 for s in srcs if s in out)
        el = time.time() - t0
        eta = f", {left(el * (total - done) / done)} left" if done < total else ""
        what = f"{len(res[2])} windows" if res[0] == "ok" else "FAILED: " + res[1]
        print(f"scored {n}/{len(srcs)}{eta}  ({os.path.basename(j[0])}: {what})", file=sys.stderr)
    todo.sort(key=lambda j: -size(j))                            # the big ones first: the estimate settles sooner
    jobs = max(1, min(jobs, len(todo)))
    if jobs <= 1:
        for j in todo:
            report(j, _work(j))
    else:
        try:
            with cf.ProcessPoolExecutor(jobs) as ex:
                futs = {ex.submit(_work, j): j for j in todo}
                for f in cf.as_completed(futs):
                    try:
                        report(futs[f], f.result())
                    except Exception as e_:                      # a worker died (out of memory): the clip is named, the rest go on
                        report(futs[f], ("fail", f"the worker stopped ({type(e_).__name__})"))
        except Exception:
            for j in todo:                                       # no pool on this machine: one at a time
                if j[0] not in out:
                    report(j, _work(j))
    return out


def rz(v, rel=0.0, floor=0.0):
    """Robust z-scores. The spread is never taken as less than `rel` of the median or than `floor`: in a small
    or uniform shoot a 1% difference in sharpness is not two and a half sigmas."""
    v = np.asarray(v, float)
    med = np.median(v)
    return np.clip((v - med) / (max(1.4826 * np.median(np.abs(v - med)), rel * abs(med), floor) + 1e-6), -2.5, 2.5)


def names_of(paths):
    """Each path as it reads under the folder they all share (cardA/C0001.MP4, cardB/C0001.MP4), and that folder."""
    ab = [os.path.abspath(p) for p in paths]
    if not ab:
        return {}, ""
    try:
        root = os.path.commonpath([os.path.dirname(p) for p in ab])
    except ValueError:
        root = ""
    return {p: (os.path.relpath(a, root) if root else os.path.basename(a)) for p, a in zip(paths, ab)}, root


# ------------------------------------------------------------------ contact sheets
def thumb(src, t, tw=320, th=180):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-ss", f"{max(t, 0):.3f}", "-i", src, "-frames:v", "1",
                          "-vf", f"scale={tw}:{th}:force_original_aspect_ratio=decrease:flags=bilinear,"
                                 f"pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2,format=rgb24", "-f", "rawvideo", "-"],
                         capture_output=True).stdout
    if len(raw) != tw * th * 3:
        # past the last picture (the sound can run longer than the picture): step back rather than show black
        return thumb(src, t - 0.3, tw, th) if t > 0.05 else np.zeros((th, tw, 3), np.uint8)
    return np.frombuffer(raw, np.uint8).reshape(th, tw, 3).copy()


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
            txt = (f"#{m['rank']}  {m.get('name') or os.path.basename(m['src'])}  {m['in']:.1f}-{m['out']:.1f}s  score {m['score']:.1f}"
                   + (f"  {m['scale']}" if m.get("scale") else "")
                   + (f"  faces {m['faces']} luma {m['face_luma']:.0f}" if m.get("faces") else "")
                   + (f"  like #{m['like']}" if m.get("like") else "")
                   + ("  " + " ".join(m["flags"]).upper() if m["flags"] else ""))
            tf = os.path.join(tmp, f"t{k}.txt")
            open(tf, "w").write(txt[:118])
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
RAW_EXT = (".arw", ".srf", ".sr2", ".cr2", ".cr3", ".nef", ".nrw", ".dng", ".raf", ".rw2", ".orf", ".pef", ".srw")
HEIF_EXT = (".heic", ".heif", ".hif", ".avif")
HEIF_BRANDS = ("heic", "heix", "heim", "heis", "hevc", "hevx", "mif1", "msf1", "avif", "avis")
_KIND = {}


def kind_of(src):
    """What a file IS, whatever it is called: "photo", "heif" (a photo ffmpeg may show only one tile of), "raw" (a
    camera raw file), "video", "sound", "missing" or "unreadable". Read with ffprobe; the name only decides for raw
    files (they probe as TIFF) and for a HEIF file ffprobe cannot open."""
    src = str(src)
    if src in _KIND:
        return _KIND[src]
    ext = os.path.splitext(src)[1].lower()
    if not os.path.isfile(src):
        k = "missing"
    elif ext in RAW_EXT:
        k = "raw"
    else:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                            "format=format_name:format_tags=major_brand:stream=codec_type,codec_name,nb_frames:stream_disposition=attached_pic",
                            "-of", "json", src], capture_output=True, text=True)
        try:
            j = json.loads(r.stdout or "{}")
        except ValueError:
            j = {}
        fmt = j.get("format") or {}
        name = fmt.get("format_name") or ""
        st = j.get("streams") or []
        vid = [s for s in st if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")]
        if ext in HEIF_EXT or ((fmt.get("tags") or {}).get("major_brand") or "").strip().lower() in HEIF_BRANDS:
            k = "heif"
        elif not st:
            k = "unreadable"
        elif name == "image2" or name.endswith("_pipe"):
            k = "photo"
        elif vid:
            k = "video"
        else:
            k = "sound" if any(s.get("codec_type") == "audio" for s in st) else "unreadable"
    _KIND[src] = k
    return k


def is_photo(src):
    return kind_of(src) in ("photo", "heif", "raw")


def heif_rgb(src, long_side):
    """A HEIC/HEIF photo through pillow-heif, upright. None when pillow-heif is not installed or cannot read it."""
    try:
        import pillow_heif
        from PIL import Image, ImageOps
        pillow_heif.register_heif_opener()
        im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
        k = min(1.0, long_side / max(im.size))
        if k < 1:
            im = im.resize((max(int(round(im.size[0] * k / 2)) * 2, 2), max(int(round(im.size[1] * k / 2)) * 2, 2)), Image.BOX)
        return np.asarray(im, np.uint8)
    except Exception:
        return None


def why_unreadable(src):
    k = kind_of(src)
    if k == "raw":
        return "a camera raw file: not decoded here (untested). Export a JPEG, or pass the JPEG the camera wrote beside it"
    if k == "heif":
        return "a HEIC/HEIF photo: install pillow-heif to read it (python3 -m pip install pillow-heif), or export a JPEG"
    if k == "missing":
        return "file not found"
    return "cannot be decoded (a damaged or half-downloaded file?)"


def photo_rgb(src, long_side):
    """A photo as (h, w, 3) uint8 in display orientation, its long side scaled down to long_side (never up).
    None when it cannot be read (why_unreadable says why)."""
    k = kind_of(src)
    if k == "heif":
        return heif_rgb(src, long_side)
    if k != "photo":
        return None
    try:
        p = probe_photo(src)
    except SystemExit:
        return None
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


def ensure_share(items, n, plain, share=0.2):
    """At least `share` of the first n items are plain() (no face: a room, hands, a light), when the rest of the list
    has such items: the best of them replace the lowest-scored other items of the top n. Returns (items, moved)."""
    n = min(n, len(items))
    need = int(math.ceil(share * n - 1e-9)) - sum(1 for x in items[:n] if plain(x))
    up = [x for x in items[n:] if plain(x)][:max(need, 0)]
    if not up:
        return items, 0
    down = [x for x in reversed(items[:n]) if not plain(x)][:len(up)]
    ids = {id(x) for x in up + down}
    top = sorted([x for x in items[:n] if id(x) not in ids] + up, key=lambda x: -x["score"])
    rest = sorted([x for x in items[n:] if id(x) not in ids] + down, key=lambda x: -x["score"])
    return top + rest, len(up)


def scale_of(nfaces, face_h):
    """How much of the frame the main face takes: the three shot sizes an edit alternates, and "no-face"."""
    if nfaces is None:
        return None
    if not nfaces:
        return "no-face"
    return "close" if face_h >= 0.30 else "medium" if face_h >= 0.12 else "wide"


def photos(srcs, outdir, faces, top, names=None, skipped=()):
    """Rank still photos: sharpness (on the main face when there is one), faces and exposure. Writes
    DIR/photos.json and DIR/photos-01.jpg ...; prints the ranking. A photo that cannot be read is named and listed
    under "unreadable"; nothing here stops the run. Returns how many photos were ranked."""
    lum = np.array([0.2126, 0.7152, 0.0722], np.float32)
    names = names or {}
    rows, unreadable = [], [dict(s) for s in skipped]
    for src in srcs:
        big = photo_rgb(src, 3000)
        if big is None or big.ndim != 3 or min(big.shape[:2]) < 24:
            why = why_unreadable(src)
            print(f"selects.py: skipped {names.get(src, src)}: {why}", file=sys.stderr)
            unreadable.append({"src": src, "why": why})
            continue
        h, w = big.shape[:2]
        y = big.astype(np.float32) @ lum
        fs, poses, away = [], {}, []
        if faces.sess is not None:
            k = S / max(w, h)
            cw, ch = max(2, int(round(w * k))), max(2, int(round(h * k)))
            small = big[np.minimum((np.arange(ch) / k).astype(int), h - 1)][:, np.minimum((np.arange(cw) / k).astype(int), w - 1)]
            ox, oy = (S - cw) // 2, (S - ch) // 2
            for gam in (1.0, 0.5):                               # as shot, and brightened: night faces are dark
                pad = np.zeros((S, S, 3), np.uint8)
                pad[oy:oy + ch, ox:ox + cw] = small if gam == 1.0 else (255 * (small / 255.0) ** gam).astype(np.uint8)
                for sc, x0, y0, x1, y1, pts in faces.find(pad, 0.75, kps=True):
                    b = [min(max(v, 0.0), 1.0) for v in ((x0 - ox) / cw, (y0 - oy) / ch, (x1 - ox) / cw, (y1 - oy) / ch)]
                    cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
                    if b[2] - b[0] > 0.02 and b[3] - b[1] > 0.02 and not any(o[0] <= cx <= o[2] and o[1] <= cy <= o[3] for o in fs + away):
                        b = [round(float(v), 3) for v in b]
                        pose = pic.face_pose([x0, y0, x1, y1], pts) if pts else {"pose": "front"}
                        if pose["pose"] == "away":               # the back or far side of a head: not a face here
                            away.append(b)
                        else:
                            fs.append(b)
                            poses[tuple(b)] = pose["pose"]
            fs.sort(key=lambda b: -(b[2] - b[0]) * (b[3] - b[1]))
        main = fs[0] if fs else None
        fsharp = fluma = None
        if main:
            fy = y[int(main[1] * h):int(main[3] * h) + 1, int(main[0] * w):int(main[2] * w) + 1]
            fsharp, fluma = edge(fy), float(np.median(fy))
        tn = y[:h // 24 * 24, :w // 24 * 24].reshape(24, h // 24, 24, w // 24).mean((1, 3))     # 24x24 block means
        area = lambda b: (b[2] - b[0]) * (b[3] - b[1])
        rows.append({"src": src, "name": names.get(src, os.path.basename(src)), "pose": poses.get(tuple(main)) if main else None,
                     "_away": bool(away) and (not main or max(area(b) for b in away) > area(main)), "size": [w, h], "orientation": "portrait" if h > w * 1.1 else "landscape" if w > h * 1.1 else "square",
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
        json.dump({"photos": [], "people": [], "spread": {"order": [], "clashes_left": 0, "clashes_by_rank": 0}, "sheets": [],
                   "unreadable": unreadable, "notes": ["no photo could be read"], "faces_model": bool(faces.sess is not None)},
                  open(os.path.join(outdir, "photos.json"), "w"), indent=1)
        print(f"selects.py: none of the {len(unreadable)} photo(s) could be read", file=sys.stderr)
        return 0
    # a face shot is judged on its face: a sharp wall behind a soft face is a miss
    sh = np.array([r["sharp_face"] if r["sharp_face"] is not None and r["face_h"] >= 0.08 else r["sharp_all"] for r in rows])
    smed = max(float(np.median(sh)), 1e-6)
    zs = rz(sh, rel=0.15) if len(rows) > 2 else np.zeros(len(rows))
    for i, r in enumerate(rows):
        fh = r["face_h"] or 0.0
        face = (0.5 + 0.5 * min(1.0, fh / 0.30)) if r["face"] else 0.0
        face += 0.15 * (min(r["faces"] or 1, 3) - 1)             # a second and a third face: people together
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
        if r.pop("_away"):
            flags.append("away")
        if r["pose"] == "profile":
            flags.append("profile")
        if r["orientation"] == "portrait":
            flags.append("portrait")
        # "soft" is a flag: a soft frame of the right moment beats a sharp frame of nothing, and the six soft photos
        # an earlier edit used all sat at the bottom of the list under a 1.5 penalty. Only a frame under 0.4 of the
        # median (nothing in it holds an edge) loses score. Sharpness is a small, bounded part of the score (0.3 either
        # way): past "sharp enough" it earns nothing more, and a little softness costs little.
        r.update(sharp=round(float(sh[i] / smed), 2), score=round(float(0.3 * min(max(zs[i], -1.0), 1.0) + 1.2 * face + expo
                 - (1.0 if sh[i] < 0.4 * smed else 0) - (1.0 if "face-silhouette" in flags else 0)), 2), flags=flags,
                 scale=scale_of(r["faces"], fh))
    # near-duplicates: frames of one moment shot in a row. The best of a series is the pick; the series is a
    # ready-made stutter run (a burst of stills)
    series, sid = {}, 0
    for i, r in enumerate(rows):
        if i and r["size"] == rows[i - 1]["size"] and float((r["_tn"] * rows[i - 1]["_tn"]).mean()) > 0.60:
            series[i] = series.setdefault(i - 1, sid)
        else:
            sid += 1
            series[i] = sid
    # the same picture under another name (a copy, a second export of the same frame), wherever it sorts: every pair
    # is compared, with a much stricter test than for neighbours (the same thumbnail AND the same sharpness)
    for i, r in enumerate(rows):
        for k in range(i):
            if series[i] != series[k] and r["size"] == rows[k]["size"] and float((r["_tn"] * rows[k]["_tn"]).mean()) > 0.995 \
                    and abs(sh[i] / max(sh[k], 1e-9) - 1) < 0.1:
                old = series[i]
                for q in series:
                    if series[q] == old:
                        series[q] = series[k]
                break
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
    # a film is not only faces: a fifth of the picks show none (the room, hands, a light), when the set has them
    rows, lifted = ensure_share(rows, min(len(rows), max(top, 1)), lambda r: r["faces"] == 0)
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
            if im is None:
                continue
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
            open(tf, "w").write(f"#{r['rank']} {r['name']} {r['score']:.1f} sharp {r['sharp']:.1f}"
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
    if lifted:
        notes.append(f"{lifted} photo(s) with no face were lifted into the top {min(len(rows), max(top, 1))} so that a fifth of the "
                     "picks are not faces (the room, hands, a light: texture between the people). A silhouette or a "
                     "face turned away is a texture shot too, never the drop image.")
    if unreadable:
        notes.append(f"{len(unreadable)} file(s) could not be read and are not ranked: "
                     + "; ".join(f"{names.get(u['src'], os.path.basename(u['src']))} ({u['why'].split(':')[0]})" for u in unreadable[:12])
                     + (" ..." if len(unreadable) > 12 else ""))
    if len(rows) > len(keep):
        notes.append(f"only the top {len(keep)} of {len(rows)} photos are on the sheets; the rest are in photos.json.")
    if faces.sess is None:
        notes.insert(0, f"NO FACES: {faces.why}. Ranking uses sharpness and exposure only; pick faces by eye.")
    notes.append("\"people\" groups photos that seem to show the same person (same clothes colour under a face: a hint, "
                 "not recognition; people dressed alike fall into one group). \"spread\" is a running order of the picks "
                 "in which neighbours share neither a series nor a person where that can be avoided: start the edit "
                 "list from it, then move shots for the story.")
    json.dump({"photos": rows, "people": people, "spread": spread, "sheets": pages, "unreadable": unreadable, "notes": notes,
               "faces_model": bool(faces.sess is not None)},
              open(os.path.join(outdir, "photos.json"), "w"), indent=1)
    print(f"{len(rows)} photo(s) ranked -> {outdir}/photos.json")
    for r in keep:
        print(f"  #{r['rank']:<3d} {r['name'][-28:]:28s} score {r['score']:5.2f}  sharp {r['sharp']:.2f} luma {r['luma']:.0f}"
              + (f"  {r['scale']:6s} faces {r['faces']} h {r['face_h']:.2f} luma {r['face_luma']:.0f}" if r["faces"] else "  no face" if r["faces"] == 0 else "")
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
    return len(rows)


def need_ffmpeg(tool):
    """Stop with one plain line when ffmpeg or ffprobe is not installed."""
    import shutil
    miss = [x for x in ("ffmpeg", "ffprobe") if not shutil.which(x)]
    if miss:
        sys.exit(f"selects.py: {' and '.join(miss)} not found on PATH. Install ffmpeg (apt-get install ffmpeg, or "
                 "brew install ffmpeg); every script in this skill needs it")


def inventory(clips):
    """The shoot as a table: per camera (folder), in shooting order."""
    print("inventory (per camera, by time):")
    for c in sorted(clips, key=lambda c: (c["camera"], c.get("created") or "", c["name"])):
        print(f"  {c['name'][-34:]:34s} {c['dur']:7.1f}s {c['size'][0]}x{c['size'][1]} {c['fps']:g}fps{' VFR' if c.get('vfr') else ''} "
              f"{c.get('codec') or '?'} {c.get('bits') or 8}-bit {c.get('transfer') or 'no transfer tag'}"
              + (f" rot {c['rotation']}" if c.get("rotation") else "")
              + (f"  sound {c['audio']}" if c.get("audio") else "  NO SOUND")
              + (f"  {c['created'][:19]}" if c.get("created") else ""))


def main():
    if any(x in ("-h", "--help") for x in sys.argv[1:]):
        print(__doc__)
        return 0
    need_ffmpeg("selects.py")
    valued = {"--out", "--top", "--fps", "--max-len", "--jobs"}
    srcs, a = [], sys.argv[1:]
    k = 0
    while k < len(a):
        if a[k] in valued:
            k += 2
            continue
        if not a[k].startswith("--"):
            srcs.append(a[k])
        elif a[k] not in ("--cuts", "--fast", "--no-faces", "--no-cache"):
            sys.exit(f"selects.py: unknown option {a[k]}\n" + __doc__.split("\n\n")[0])
        k += 1
    if not srcs:
        sys.exit(__doc__.split("\n\n")[0])
    outdir = opt("--out", "./selects", str)
    top, fps, maxlen = opt("--top", 40, int), opt("--fps", 4.0), opt("--max-len", 8.0)
    jobs = opt("--jobs", max(1, (os.cpu_count() or 2) // 2), int)
    fast, cuts = "--fast" in sys.argv, "--cuts" in sys.argv
    os.makedirs(outdir, exist_ok=True)
    faces = Faces()
    notes, failed = [], []
    names, root = names_of(srcs)
    with cf.ThreadPoolExecutor(8) as ex:                  # what each input is, by its content
        kinds = dict(zip(srcs, ex.map(kind_of, srcs)))
    stills = [x for x in srcs if kinds[x] in ("photo", "heif", "raw")]
    nread, dead = 0, []
    if stills:                                           # photos are ranked on their own (photos.json, photos-NN.jpg)
        # a camera writes X.ARW beside X.JPG: the JPEG is the one to read
        have = {os.path.splitext(os.path.abspath(x))[0].lower() for x in stills if kinds[x] != "raw"}
        twins = [x for x in stills if kinds[x] == "raw" and os.path.splitext(os.path.abspath(x))[0].lower() in have]
        if twins:
            print(f"selects.py: {len(twins)} raw file(s) left out, the JPEG of the same name is read instead", file=sys.stderr)
        # a photo that is empty or not a picture at all belongs in the photo list's "unreadable" too
        dead = [x for x in srcs if kinds[x] == "unreadable" and os.path.splitext(x)[1].lower() in PHOTO_EXT + HEIF_EXT]
        for x in dead:
            print(f"selects.py: skipped {names[x]}: cannot be read", file=sys.stderr)
        nread += photos([x for x in stills if x not in twins], outdir, faces, top, names,
                        skipped=[{"src": x, "why": "cannot be read: empty, cut short or not a picture"} for x in dead])
    vids = []
    for x in srcs:
        if x in stills or x in dead:
            continue
        if kinds[x] == "video":
            vids.append(x)
        else:
            why = {"missing": "file not found", "sound": "a sound file: no picture to score"}.get(
                kinds[x], "cannot be read (a download cut short, or not a media file)")
            failed.append({"src": x, "why": why})
            print(f"selects.py: skipped {names[x]}: {why}", file=sys.stderr)
    if not vids:
        if failed and stills:                            # the photo list stands; say what was left out beside it
            print(f"selects.py: {len(failed)} other input(s) could not be read: " + ", ".join(names[f["src"]] for f in failed), file=sys.stderr)
        if failed:
            json.dump({"clips": [], "moments": [], "sheets": [], "failed": failed, "notes": [f"{len(failed)} input(s) could not be read"],
                       "quiet_passages": [], "speech_candidates": [], "crowd_rises": [], "whips": [],
                       "faces_model": bool(faces.sess is not None)}, open(os.path.join(outdir, "selects.json"), "w"), indent=1)
        if not nread:
            print("selects.py: nothing could be decoded", file=sys.stderr)
            return 1
        return 0
    if faces.sess is None:
        notes.append(f"NO FACES: {faces.why}. Ranking uses sharpness, motion and sound only; pick faces by eye.")
    res = analyse_all(vids, fps, fast, cuts, "--no-faces" in sys.argv, jobs, "--no-cache" not in sys.argv)
    clips, W, info = [], [], {}
    for src in vids:
        r = res[src]
        if r[0] != "ok":
            failed.append({"src": src, "why": r[1]})
            continue
        p, wins, has_audio = r[1], r[2], r[3]
        info[src] = p
        for w in wins:
            w["src"] = src
            w["inflash"] = any(a - 1e-3 <= w["t0"] and w["t1"] <= b + 1e-3 for a, b in p.get("flashes", []))
            w["rise"] = any(w["t0"] - 0.5 <= q["t"] <= w["t1"] + 1.0 for q in p.get("rises") or [])
        W += wins
        clips.append({"src": src, "name": names[src], "camera": os.path.dirname(names[src]) or ".", "dur": round(p["dur"], 2),
                      "size": [p["w"], p["h"]], "fps": p["fps"], "vfr": p.get("vfr", False), "codec": p.get("codec"),
                      "bits": p.get("bits"), "transfer": p.get("transfer"), "rotation": p.get("rotation", 0),
                      "audio": p.get("audio_codec") if has_audio else None, "created": p.get("created"),
                      "seconds_scored": len(wins)})
        if "partial" in p:
            clips[-1]["partial"] = p["partial"]
            notes.append(f"{names[src]} could only be read to {p['partial']:g} s of its stated {p['dur']:g} s: a copy or download cut short? Fetch it again.")
        if "cuts" in p:
            clips[-1].update(cuts=p["cuts"], flashes=p["flashes"])
    if failed:
        notes.insert(0, f"{len(failed)} input(s) could NOT be read and are not in this list: "
                     + "; ".join(f"{names[f['src']]} ({f['why']})" for f in failed[:12]) + (" ..." if len(failed) > 12 else "")
                     + ". Fetch them again (drive_fetch.sh resumes) and rerun: the clips already scored come from the cache.")
    if not W:
        json.dump({"clips": [], "moments": [], "sheets": [], "failed": failed, "notes": notes, "quiet_passages": [],
                   "speech_candidates": [], "crowd_rises": [], "whips": [], "faces_model": bool(faces.sess is not None)},
                  open(os.path.join(outdir, "selects.json"), "w"), indent=1)
        print("selects.py: nothing could be decoded", file=sys.stderr)
        return 0 if nread else 1
    sharp = np.array([w["sharp"] for w in W])
    mot = np.array([w["motion"] for w in W])
    dbs = np.array([w["db"] if w["db"] is not None else np.nan for w in W])
    # "soft" and the sharpness figure are relative to the shoot's LIT footage: a long black or flat clip must not
    # drag the median to zero (everything then reads as infinitely sharp)
    lit = np.array([w["p99"] >= 40 and w["mean"] >= 10 and w["sharp"] > 0 for w in W])
    smed = float(np.median(sharp[lit])) if lit.any() else float(np.median(sharp))
    smed = max(smed, 1e-6)
    mmed = float(np.median(mot))
    zs, zm = np.minimum(rz(sharp, rel=0.15), 1.0), np.clip(rz(mot, rel=0.25), -2, 1.5)
    # the subject's own movement (the camera's move taken out); where it could not be measured (--fast, a pair
    # with nothing to lock on) the plain frame change stands in
    res_ = np.array([w["resid"] if w.get("resid") is not None else np.nan for w in W])
    rmed = float(np.nanmedian(res_)) if np.isfinite(res_).any() else None
    zr = np.where(np.isnan(res_), zm, np.clip(rz(np.where(np.isnan(res_), rmed or 0, res_), rel=0.25), -1.5, 2)) if rmed is not None else zm
    za = np.where(np.isnan(dbs), 0, rz(np.where(np.isnan(dbs), np.nanmedian(dbs) if np.isfinite(dbs).any() else 0, dbs), floor=3.0))
    qlo, qhi = (np.nanpercentile(dbs, [100 / 6, 500 / 6]) if np.isfinite(dbs).any() else (None, None))
    whip = max(float(np.percentile(mot, 98)), 4 * mmed)
    for i, w in enumerate(W):
        rej = ("flash" if w.get("inflash") else "black" if w["p99"] < 40 or w["mean"] < 10 else "blown" if w["blown"] > 0.2 else
               "soft" if w["sharp"] < 0.4 * smed else "whip" if w["motion"] > whip and len(W) > 20 else None)
        fh = (w["main"]["box"][3] - w["main"]["box"][1]) if w["main"] else 0.0
        face = w["fshare"] * (0.5 + 0.5 * min(1.0, fh / 0.30)) if w["main"] else 0.0
        face += 0.15 * (min(w["nface"] or 1, 3) - 1)             # a second and a third face: people together
        if w["main"] and w["main"]["luma"] < w["p2"] + 8:        # a silhouette is texture, not a face to open on
            face = 0.0
        expo = -min(1.0, max(0.0, (28 - w["mean"]) / 28))
        # jitter (frame to frame) or sway (a swing of the camera's speed over the second): whichever is worse
        over = max((w.get("shake") or 0.0) / SHAKY, (w.get("sway") or 0.0) / SWAY)
        shaky = over > 1
        # shaky: 0.5 off at the threshold, 1.5 at three times it; and what "moves" in a shaking frame is mostly the
        # shake itself (blur, rolling shutter), so it earns no credit as the subject's movement
        pen = 0.5 + 0.5 * min(2.0, over - 1) if shaky else 0.0
        # out of focus, on an absolute reading: no edge under SOFT_EW px while the camera is not panning fast
        slow = not w.get("pan") or math.hypot(*w["pan"]) < SOFT_PAN
        blur = bool(w.get("ew") is not None and w["ew"] > SOFT_EW and slow)
        if blur:
            pen += 0.5 + 0.5 * min(1.0, (w["ew"] - SOFT_EW) / 2.0)
        w.update(rej=rej, fh=fh, shaky=shaky, soft=bool(w["sharp"] < 0.7 * smed or blur),
                 score=float(0.4 * zs[i] + 0.5 * (min(zr[i], 0.0) if shaky else zr[i]) + 0.3 * za[i] + (0.3 if w.get("rise") else 0) + 1.2 * face + expo - pen))
    # whip pans are thrown out as moments but kept as a list: two that travel the same way make a whip cut
    whips = []
    for w in W:
        if w["rej"] == "whip":
            pan = w.get("pan") if (w.get("lock") or 0) >= 0.5 else None
            if pan and math.hypot(*pan) < WHIP_MIN:              # a busy second, but the camera hardly travels: no whip
                w["rej"] = None
                continue
            whips.append({"src": w["src"], "t": w["t0"],
                          "dir": round(math.degrees(math.atan2(-pan[1], pan[0])) % 360) if pan else None,
                          "speed": round(math.hypot(*pan), 1) if pan else None})
    for c in clips:
        c["rejected"] = {r: sum(1 for w in W if w["src"] == c["src"] and w["rej"] == r)
                         for r in ("black", "blown", "soft", "whip") + (("flash",) if "cuts" in c else ())}
    # moments: best window first, grown to its neighbours in the same shot while they hold up
    order = sorted((n for n, w in enumerate(W) if not w["rej"]), key=lambda n: -W[n]["score"])
    used, moments = set(), []

    def grow(n):
        lo = hi = n
        seed = W[n]

        def ok(m):
            # a neighbour joins while it holds up against the SEED. (It also had to beat the shoot's median: that
            # cut real takes into one-second scraps, 32 of 40 moments "short" on a simulated shoot.)
            w = W[m]
            return (m not in used and w["src"] == seed["src"] and w["shot"] == seed["shot"] and not w["rej"]
                    and w["score"] >= seed["score"] - 1.2)
        grew = True
        while grew:
            grew = False
            cand = [m for m in (lo - 1, hi + 1) if 0 <= m < len(W) and ok(m)
                    and max(W[hi]["t1"], W[m]["t1"]) - min(W[lo]["t0"], W[m]["t0"]) <= maxlen + 1e-6]   # never past --max-len
            if cand:
                m = max(cand, key=lambda q: W[q]["score"])
                lo, hi, grew = min(lo, m), max(hi, m), True
        return lo, hi

    def take_of(n):
        """The whole usable stretch round window n: same clip and shot, nothing rejected between."""
        lo = hi = n
        while lo - 1 >= 0 and W[lo - 1]["src"] == W[n]["src"] and W[lo - 1]["shot"] == W[n]["shot"] and not W[lo - 1]["rej"]:
            lo -= 1
        while hi + 1 < len(W) and W[hi + 1]["src"] == W[n]["src"] and W[hi + 1]["shot"] == W[n]["shot"] and not W[hi + 1]["rej"]:
            hi += 1
        return W[lo]["t0"], W[hi]["t1"]

    # Passages where the sound drops well under the clip's own level for 2 s or more: in an edited film that is
    # where the music makes room for a spoken line or venue sound. Only asked of an edited film (--cuts): in a
    # camera file it is a lull, and the speech candidates below are the better lead.
    quiet = []
    for c in clips if cuts else []:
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
    speech = [dict(s, src=c["src"]) for c in clips for s in info[c["src"]].get("speech") or []]
    for s in speech:
        s["_n"] = [n for n, w in enumerate(W) if w["src"] == s["src"] and w["t0"] < s["out"] and w["t1"] > s["in"]]
    inspeech = {m for s in speech for m in s["_n"]}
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
    for q in quiet + sorted(speech, key=lambda s: -s["prob"])[:8]:   # the best second of each passage to listen to
        cand = [m for m in q["_n"] if not W[m]["rej"] and m not in used]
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
    if faces.sess is not None:                           # a fifth of the list without a face, when the shoot has such
        plain = sum(1 for n, _, _ in picks if not W[n]["main"])
        for n in order:
            if plain >= math.ceil(0.2 * len(picks) - 1e-9):
                break
            if n not in used and not W[n]["main"]:
                take(n)
                plain += 1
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
        shk = [w["shake"] for w in ws if w.get("shake") is not None]
        swy = [w["sway"] for w in ws if w.get("sway") is not None]
        rs_ = [w["resid"] for w in ws if w.get("resid") is not None]
        shake = float(np.median(shk)) if shk else None
        sway = float(np.median(swy)) if swy else None
        if seed["shaky"] or (shake is not None and shake > SHAKY) or (sway is not None and sway > SWAY):
            flags.append("shaky")
        elif shake is not None and rs_ and rmed and ws[-1]["t1"] - ws[0]["t0"] >= 3.0 and float(np.mean(rs_)) < 0.75 * rmed:
            flags.append("calm")
        if seed["soft"]:
            flags.append("soft")
        if any(w.get("rise") for w in ws):
            flags.append("rise")
        if seed["db"] is not None and qlo is not None:
            flags += ["quiet"] if seed["db"] <= qlo else ["loud"] if seed["db"] >= qhi else []
        if ws[-1]["t1"] - ws[0]["t0"] < 1.5 and not cuts:    # an export's shots are all short
            flags.append("short")
        if n in inspeech:
            flags.append("speech?")
        if n in inquiet:
            flags.append("quiet-passage")
        nf = [w["nface"] for w in ws if w["nface"] is not None]
        pans = [w["pan"] for w in ws if w.get("pan")]
        ti, to = take_of(n)
        face_c = lambda w: [round((w["main"]["box"][0] + w["main"]["box"][2]) / 2, 3),
                            round((w["main"]["box"][1] + w["main"]["box"][3]) / 2, 3)] if w["main"] else None
        fh = round(max((w["fh"] for w in ws), default=0.0), 3) if nf else None
        moments.append({
            "src": seed["src"], "name": names[seed["src"]], "in": ws[0]["t0"], "out": ws[-1]["t1"], "peak": seed["t0"],
            "take_in": ti, "take_out": to,
            "score": round(float(np.mean(sorted((w["score"] for w in ws), reverse=True)[:3])), 2),
            "sharp": round(float(np.mean([w["sharp"] for w in ws]) / smed), 2),
            "motion": round(float(np.mean([w["motion"] for w in ws]) / (mmed or 1)), 2),
            "subject": round(float(np.mean(rs_)) / rmed, 2) if rs_ and rmed else None,
            "shake": round(shake, 3) if shake is not None else None,
            "sway": round(sway, 3) if sway is not None else None,
            "edge_px": round(float(np.median([w["ew"] for w in ws if w.get("ew") is not None])), 2) if any(w.get("ew") is not None for w in ws) else None,
            "pan": [round(float(np.mean([q[0] for q in pans])), 1), round(float(np.mean([q[1] for q in pans])), 1)] if pans else None,
            "pan_in": ws[0].get("pan"), "pan_out": ws[-1].get("pan"), "face_in": face_c(ws[0]), "face_out": face_c(ws[-1]),
            "audio_db": round(seed["db"], 1) if seed["db"] is not None else None,
            "luma": round(float(np.mean([w["mean"] for w in ws])), 1),
            "scale": scale_of(max(nf) if nf else None, fh or 0.0),
            "faces": (max(nf) if nf else None), "face_h": fh,
            "focus": round((pk["box"][0] + pk["box"][2]) / 2, 3) if pk else None,
            "face": pk["box"] if pk else None, "face_t": pk["t"] if pk else None,
            "face_luma": round(pk["luma"], 1) if pk else None, "pose": pk.get("pose") if pk else None, "flags": flags,
            "_tn": np.array(seed["tn"], np.float32)})
    moments.sort(key=lambda m: -m["score"])
    # the same picture again (a second take, the other half of a long one): the weaker one steps back 0.3 and says so
    for m in moments:
        m["_tn"] = (m["_tn"] - m["_tn"].mean()) / (m["_tn"].std() + 1e-6)
    for i, m in enumerate(moments):
        for b in moments[:i]:
            if "_like" not in b and float((m["_tn"] * b["_tn"]).mean()) > 0.85:
                m["_like"] = b
                m["score"] = round(m["score"] - 0.3, 2)
                break
    moments.sort(key=lambda m: -m["score"])
    # a shaky take is never the list's first: the steadiest claim on the opening goes to a moment that holds still
    if moments and "shaky" in moments[0]["flags"]:
        k = next((i for i, m in enumerate(moments) if "shaky" not in m["flags"]), None)
        if k:
            moments.insert(0, moments.pop(k))
    for r, m in enumerate(moments, 1):
        m["rank"] = r
    for m in moments:
        m.pop("_tn")
        b = m.pop("_like", None)
        if b is not None:
            m["like"] = b["rank"]
    pages = sheets(moments, info, outdir) if moments else []
    notes.append("Weights are unvalidated: use the ranking to find candidates, then judge the frames and the transcript.")
    if any("shaky" in m["flags"] for m in moments):
        notes.append(f"\"shaky\" = the camera's move changes by more than {SHAKY}% of the width from frame to frame (median "
                     f"over the second), or its speed swings by more than {SWAY}% a frame (sway). The thresholds come from synthetic shake, not from camera originals: look at one "
                     "flagged take before trusting it. A shaky moment is scored down and never ranked first.")
    if fast:
        notes.append("--fast: camera movement was not measured, so no take is marked shaky and \"subject\" is empty. "
                     "Rerun without --fast on the clips that matter.")
    for q in quiet + speech:
        q.pop("_n")
    if quiet:
        notes.append("Quiet passages (the sound drops 6 dB or more under the clip's own level for 2 s or more: a "
                     "spoken line, venue sound or a pause in the music; listen to each): "
                     + "; ".join(f"{names[q['src']]} {q['in']:g}-{q['out']:g}" for q in quiet))
    voice_why = next((info[c["src"]].get("speech_why") for c in clips if info[c["src"]].get("speech_why")), None)
    if speech:
        notes.append("Speech candidates (UNVALIDATED: a voice detector plus a voice-band test; sung vocals in the music "
                     "fire it too, and nothing was measured on raw camera sound; listen, or transcribe them with "
                     "stt_audio.sh --passages): "
                     + "; ".join(f"{names[s['src']]} {s['in']:g}-{s['out']:g}" for s in speech[:20]) + (" ..." if len(speech) > 20 else ""))
    elif all(info[c["src"]].get("speech") is None for c in clips) and any(c["audio"] for c in clips):
        notes.append("Speech candidates were not looked for (" + (voice_why or Speech().why or "no voice model") + "): listen for spoken lines yourself.")
    rises = sorted(({"src": c["src"], "t": q["t"], "rise_db": q["rise_db"]} for c in clips for q in info[c["src"]].get("rises") or []),
                   key=lambda q: -q["rise_db"])[:5]
    res = {"clips": clips, "moments": moments, "sheets": pages, "failed": failed, "notes": notes, "quiet_passages": quiet,
           "speech_candidates": speech, "crowd_rises": rises, "whips": whips, "faces_model": bool(faces.sess is not None)}
    json.dump(res, open(os.path.join(outdir, "selects.json"), "w"), indent=1)
    print(f"{len(moments)} moments from {len(W)} scored seconds of {len(clips)} clip(s) -> {outdir}/selects.json")
    for m in moments:
        print(f"  #{m['rank']:<3d} {m['name'][-28:]:28s} {m['in']:8.2f}-{m['out']:<8.2f} score {m['score']:5.2f}"
              f"  sharp {m['sharp']:.2f} motion {m['motion']:.2f}"
              + (f" subject {m['subject']:.2f}" if m["subject"] is not None else "")
              + (f" shake {m['shake']:.2f}%" if m["shake"] is not None else "")
              + (f" sway {m['sway']:.2f}%" if m.get("sway") is not None else "")
              + (f"  {m['scale']:6s} faces {m['faces']} h {m['face_h']:.2f} luma {m['face_luma']:.0f} focus {m['focus']:.2f}" if m["faces"] else
                 "  no face" if m["faces"] == 0 else "")
              + (f"  like #{m['like']}" if m.get("like") else "")
              + ("  [" + ", ".join(m["flags"]) + "]" if m["flags"] else ""))
    inventory(clips)
    for c in clips:
        p = info[c["src"]]
        if (c.get("bits") or 8) >= 10 and (c.get("transfer") in (None, "unknown", "bt709")) and p.get("lit") and p["lit"][0] > 20 and p["lit"][1] < 215:
            print(f"hint: {c['name']} may be log footage ({c['bits']}-bit, no log or HDR transfer tag, a flat picture: black at "
                  f"{p['lit'][0]:.0f}, white at {p['lit'][1]:.0f}). If it is, give its clips \"log\": \"slog3\" or an \"input_lut\". "
                  "A guess from the levels: look at a frame.")
    for c in clips:
        if "cuts" in c:
            print(f"cuts in {c['name']} ({len(c['cuts'])}; no moment crosses one; flash events "
                  f"{', '.join(f'{a:g}-{b:g}' for a, b in c['flashes']) or 'none'}): " + " ".join(f"{t:g}" for t in c["cuts"]))
    if rises:
        print("strongest sound rises (1-4 kHz, 6 dB or more within 3 s: a cheer, a laugh, a shout; in an edited film the drop): "
              + "; ".join(f"{names[q['src']]} {q['t']:g}s +{q['rise_db']:g} dB" for q in rises))
    if whips:
        print(f"whip pans ({len(whips)}, not in the list above): "
              + "; ".join(f"{names[w['src']]} {w['t']:g}s " + (f"{w['dir']} deg {w['speed']:g}%/s" if w["dir"] is not None else "direction not measured")
                          for w in whips[:12]) + (" ..." if len(whips) > 12 else ""))
        known = [w for w in whips if w["dir"] is not None]
        pairs = [(a_, b_) for i, a_ in enumerate(known) for b_ in known[i + 1:]
                 if (a_["src"] != b_["src"] or abs(a_["t"] - b_["t"]) >= 2) and min(abs(a_["dir"] - b_["dir"]), 360 - abs(a_["dir"] - b_["dir"])) <= 45]
        for a_, b_ in pairs[:6]:
            print(f"  whip pair (travel within 45 degrees: cut from one into the other): {names[a_['src']]} {a_['t']:g}s ({a_['dir']} deg) "
                  f"-> {names[b_['src']]} {b_['t']:g}s ({b_['dir']} deg)")
    for p_ in pages:
        print("sheet: " + p_)
    for n_ in notes:
        print("note: " + n_)
    return 0


if __name__ == "__main__":
    try:                                                 # "<script> -h | head": the reader left; no traceback
        code = main()
        sys.stdout.flush()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        code = 0
    sys.exit(code)
