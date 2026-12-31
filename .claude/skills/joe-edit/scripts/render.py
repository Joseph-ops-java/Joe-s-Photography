#!/usr/bin/env python3
"""render.py <edl.json> [--check] [--plan] [--draft] [--keep] : build a film from an edit decision list with ffmpeg.

  --check  validate the EDL and the sources, print the timeline, render nothing
  --plan   like --check but print the timeline as JSON (start/dur of every segment, for placing sfx and titles)
  --draft  fast half-size preview (lossy parts, quick encode); never deliver a draft
  --keep   keep the temp folder (it is removed otherwise)

This docstring is the EDL reference. Times are seconds. Unknown keys are an error ("why", "note", "section",
"stage", "id", "tags" and any key starting with "_" are free-form and ignored).

{ "out": "film/name.mp4",
  "format": "native"(default)|"wide"|"reel",   # native = aspect ratio + frame rate of the footage holding the most
                                               # seconds, 1080p-1440p. wide = 1920x1080, reel = 1080x1920 (9:16)
  "fps": 25 | "30000/1001",  "size": [w, h],   # overrides; fps is otherwise taken from the footage (capped at 60)
  "deliver": ["master", "instagram", "youtube"],   # default ["master"]; extra files are written as name.<preset>.mp4
  "look": "club"|"room"|"street"|"none",       # default look for every clip (default "club")
  "looks": { "club": {"strength": 0.4} },      # per-edit overrides merged over style.json looks
  "lufs": -14,                                 # static gain to this loudness; a limiter only if peaks need it
  "beat": 0.469 | {"period": 0.469, "offset": 0.12},   # beat grid on the timeline, used by "punch"
  "font": "/path/to/Bold.ttf",                 # default: fonts/BebasNeue-Regular.ttf shipped with the skill
  "sfx_dir": "/path/to/kit",                   # where sign-off looks for impact.wav (or env JOE_SFX)

  "music": {"src": "track.mp3", "start": 0,    # start = offset into the track
            "at": 0,                           # timeline time the music starts
            "gain": 1.0, "fade_in": 0, "fade_out": 0.6,
            "duck": 10,                        # dB the music drops under speech clips (0 = never)
            "sfx_duck": true,                  # music dips under sound effects (side-chained to the sfx bus)
            "mute": [[13.9, 14.0]],            # deliberate drop-outs (5 ms ramps)
            "filter_until": 6.0},              # muffled (low-passed) until this time, opens over 0.15 s

  "clips": [
    {"src": "a.mov", "in": 3.2, "out": 5.0,    # seconds in the source
     "speed": 1.0,                             # constant speed
     "ramp": [[0, 4], [1.0, 0.5], [2.0, 4]],   # or a speed ramp: [seconds after "in", speed]; "ease": true glides
     "reverse": false, "freeze": 0.8,          # play backwards; hold the last frame (seconds, or {"dur","flash"})
     "nat": 0.0,                               # natural-sound level 0..1 (0.25x-4x speed only; not with ramp/reverse)
     "a_lead": 0.0, "a_tail": 0.0,             # sound starts before / runs past the picture (J and L cuts)
     "duck": 10,                               # music duck under this clip in dB; default: 10 when nat >= 0.5
     "fit": "cover"|"pillar"|"fisheye",        # crop to fill (default), fit inside black, or square bulge insert
     "focus": 0.5, "focus_y": 0.5,             # 0..1 crop centre when the frame is cropped
     "look": "<override>",
     "face": [x0, y0, x1, y1],                 # face box, 0..1 of the SOURCE frame: exposes the clip for that face
     "scene": "bar",                           # clips sharing a label share one exposure (no pumping in one room)
     "denoise": "off"|"light"|"strong"|"hero", # default: by look, strong when the clip is noisy or lifted a lot
     "log": "slog3", "input_lut": "x.cube",    # camera log footage: built-in S-Log3/S-Gamut3.Cine, or your own LUT
     "fps_mode": "blend",                      # frame-blend an odd source rate instead of drop/duplicate
     "fx": "bw"|"flash"|"strobe"|"shake"|"invert"|"cctv" or a list,   # flash = white pop decaying over 0.12 s
     "punch": 0.12,                            # zoom pulse on every beat (needs "beat"), else once at the clip head
     "trans": "whip"|"whip-right"|"dissolve",  # transition INTO this clip from the one before (default: hard cut)
     "trans_dur": 0.2},
    {"black": 1.5}, {"bars": 0.4},             # black gap / colour-bars break
    {"black": 1.5, "signoff": "JOE SAW THIS"}, # sign-off card: white pop, text, impact sfx if a kit is found
    {"burst": [{"src": "a.mov", "in": 7.0}, {"src": "b.mov", "in": 2.1}], "frames": 3,
     "at": 14.8, "flash": true},               # N clips of exactly "frames" frames each; "at" = the hit the burst must
                                               # end on (the clip before is trimmed/extended to make it so);
                                               # "flash" puts the white pop on the clip after the burst
    {"split": [clipA, clipB, clipC], "dur": 1.5, "stagger": 0.0},    # vertical panels side by side on black
    {"grid": [a, b, c, d], "dur": 2.0, "stagger": 0.23} ],          # 2x2; cells appear "stagger" seconds apart
                                               # (split/grid cells take src, in, speed, look, focus, face, fx)

  "sfx": [ {"src": "sfx/whoosh.wav", "at": 14.5, "gain": 0.8} ],     # "at" = seconds on the final timeline
  "titles": [ {"text": "AFTRS", "start": 0, "end": 12, "pos": "left"|"right"|"center"|"sub",
               "anim": "fade"(default)|"pop"|"rise"|"stagger"|"wipe"|"lowerthird",
               "size": 1.0, "color": "#F2A03D", "sub": "second line (lowerthird only)"} ],
  "captions": {"words": {"a.mov": "a.words.json"},   # AssemblyAI word timings per source; captions are made for the
               "max_words": 3, "color": "#F2A03D",   # clips of that source with nat > 0, active word highlighted
               "size": 1.0, "y": 0.84} }

Rules the renderer enforces: every segment is a whole number of frames and boundaries follow the nominal timeline
(no drift against the music); sound is built on its own sample-accurate timeline; sources are converted to BT.709
before grading (BT.601, full range, HLG/PQ; S-Log only when the clip says so); LUT strength is the share of the LUT.
"""
import concurrent.futures as cf, json, math, os, re, shutil, struct, subprocess, sys, tempfile
from fractions import Fraction
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
STYLE = json.load(open(os.path.join(SKILL, "style.json")))
FONT_DEFAULTS = [os.path.join(SKILL, "fonts", "BebasNeue-Regular.ttf"),
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
SR = 48000
META = {"why", "note", "notes", "section", "stage", "id", "tags", "label"}
TOP_KEYS = {"out", "format", "fps", "size", "deliver", "look", "looks", "lufs", "beat", "font", "sfx_dir", "music",
            "clips", "sfx", "titles", "captions"}
CLIP_KEYS = {"src", "in", "out", "speed", "ramp", "ease", "reverse", "freeze", "nat", "a_lead", "a_tail", "duck", "fit",
             "focus", "focus_y", "look", "face", "scene", "denoise", "log", "input_lut", "fps_mode", "fx", "punch",
             "trans", "trans_dur"}
FX = {"bw", "flash", "strobe", "shake", "invert", "cctv"}
TRANS = {"whip": "slideleft", "whip-right": "slideright", "whip-up": "slideup", "whip-down": "slidedown",
         "dissolve": "fade"}
ANIMS = {"fade", "pop", "rise", "stagger", "wipe", "lowerthird"}
WARN = []


class EDLError(Exception):
    pass


def warn(msg):
    if msg not in WARN:
        WARN.append(msg)


def ff(args, what="ffmpeg", level="error"):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-v", level, "-y"] + args, capture_output=True)
    err = r.stderr.decode("utf-8", "replace")
    if r.returncode:
        raise EDLError(f"{what} failed:\n{err[-2500:]}")
    return err


def ff_raw(args, what="ffmpeg"):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error"] + args, capture_output=True)
    if r.returncode:
        raise EDLError(f"{what} failed:\n{r.stderr.decode('utf-8', 'replace')[-2500:]}")
    return r.stdout


# ---------------------------------------------------------------- probing
_PROBE = {}
COMMON_FPS = [Fraction(24000, 1001), Fraction(24), Fraction(25), Fraction(30000, 1001), Fraction(30), Fraction(48),
              Fraction(50), Fraction(60000, 1001), Fraction(60), Fraction(100), Fraction(120000, 1001), Fraction(120)]


def snap_fps(f):
    for c in COMMON_FPS:
        if abs(float(f) - float(c)) < 0.0006 * float(c):
            return c
    for c in COMMON_FPS:        # variable-rate phone clips average 29.8, 59.6 ...
        if abs(float(f) - float(c)) < 0.012 * float(c):
            return c
    return Fraction(f).limit_denominator(1001)


def probe(src):
    if src in _PROBE:
        return _PROBE[src]
    if not os.path.exists(src):
        raise EDLError(f"source not found: {src}")
    r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", src],
                       capture_output=True, text=True)
    try:
        j = json.loads(r.stdout)
    except ValueError:
        raise EDLError(f"cannot read {src}: {r.stderr.strip()[-300:]}")
    v = next((s for s in j.get("streams", []) if s.get("codec_type") == "video"
              and not s.get("disposition", {}).get("attached_pic")), None)
    p = {"audio": any(s.get("codec_type") == "audio" for s in j.get("streams", [])),
         "dur": float(j.get("format", {}).get("duration", 0) or 0), "video": bool(v)}
    if v:
        rot = 0
        for sd in v.get("side_data_list") or []:
            if "rotation" in sd:
                rot = int(float(sd["rotation"]))
        w, h = v["width"], v["height"]
        if abs(rot) % 180 == 90:
            w, h = h, w
        rf = Fraction(v.get("r_frame_rate", "0/1")) if not v.get("r_frame_rate", "0/0").endswith("/0") else Fraction(0)
        af = Fraction(v.get("avg_frame_rate", "0/1")) if not v.get("avg_frame_rate", "0/0").endswith("/0") else Fraction(0)
        f = rf if rf and (not af or abs(float(rf) - float(af)) < 0.02 * float(af)) else (af or rf or Fraction(25))
        pix = v.get("pix_fmt", "yuv420p")
        m = re.search(r"p(\d\d)(le|be)", pix)
        vd = float(v.get("duration", 0) or 0)
        p.update(w=w, h=h, fps=snap_fps(f), pix=pix, bits=int(m.group(1)) if m else 8,
                 cs=v.get("color_space", ""), trc=v.get("color_transfer", ""), prim=v.get("color_primaries", ""),
                 rng=v.get("color_range", ""), vdur=vd or p["dur"])
    _PROBE[src] = p
    return p


def in_matrix(p):
    cs = p["cs"]
    if cs in ("bt709",):
        return "bt709"
    if cs in ("bt470bg", "smpte170m", "bt601"):
        return "bt601"
    if cs in ("bt2020nc", "bt2020c", "bt2020"):
        return "bt2020"
    if cs == "smpte240m":
        return "smpte240m"
    if cs == "fcc":
        return "fcc"
    return "bt709" if min(p["w"], p["h"]) >= 720 else "bt601"      # untagged: HD is 709, SD is 601


def in_range(p):
    if p["rng"] in ("pc", "jpeg", "full") or p["pix"].startswith("yuvj"):
        return "pc"
    return "tv"


# ---------------------------------------------------------------- fonts and text
def ttf_info(path):
    """(family name, set of code points) from a TrueType/OpenType file; (None, None) if it cannot be read."""
    try:
        d = open(path, "rb").read()
        n = struct.unpack(">H", d[4:6])[0]
        tabs = {d[12 + 16 * i:16 + 16 * i]: struct.unpack(">II", d[20 + 16 * i:28 + 16 * i]) for i in range(n)}
        fam = None
        o = tabs[b"name"][0]
        cnt, so = struct.unpack(">HH", d[o + 2:o + 6])
        for i in range(cnt):
            pid, _e, _l, nid, ln, off = struct.unpack(">6H", d[o + 6 + 12 * i:o + 18 + 12 * i])
            if nid == 1:
                raw = d[o + so + off:o + so + off + ln]
                s = raw.decode("utf-16-be" if pid in (0, 3) else "latin-1", "ignore")
                if pid == 3 or fam is None:
                    fam = s
        cps = set()
        o = tabs[b"cmap"][0]
        for i in range(struct.unpack(">H", d[o + 2:o + 4])[0]):
            s = o + struct.unpack(">HHI", d[o + 4 + 8 * i:o + 12 + 8 * i])[2]
            f = struct.unpack(">H", d[s:s + 2])[0]
            if f == 4:
                x2 = struct.unpack(">H", d[s + 6:s + 8])[0]
                ends = struct.unpack(f">{x2 // 2}H", d[s + 14:s + 14 + x2])
                starts = struct.unpack(f">{x2 // 2}H", d[s + 16 + x2:s + 16 + 2 * x2])
                for a, b in zip(starts, ends):
                    if a <= b and a != 0xFFFF:
                        cps.update(range(a, min(b, 0xFFFE) + 1))
            elif f == 12:
                for g in range(struct.unpack(">I", d[s + 12:s + 16])[0]):
                    a, b, _ = struct.unpack(">III", d[s + 16 + 12 * g:s + 28 + 12 * g])
                    cps.update(range(a, b + 1))
        return fam, cps or None
    except Exception:
        return None, None


def rgb601(hexcol):
    """drawtext/libass paint with BT.601 coefficients on our BT.709 frames. Return the colour to ask for so the
    pixel that lands on screen is the colour that was meant."""
    c = hexcol.lstrip("#").replace("0x", "")
    rgb = np.array([int(c[i:i + 2], 16) for i in (0, 2, 4)], float) / 255

    def mat(kr, kb):
        kg = 1 - kr - kb
        return np.array([[kr, kg, kb], [-kr / (2 * (1 - kb)), -kg / (2 * (1 - kb)), 0.5],
                         [0.5, -kg / (2 * (1 - kr)), -kb / (2 * (1 - kr))]])
    out = np.linalg.inv(mat(0.299, 0.114)) @ (mat(0.2126, 0.0722) @ rgb)
    return "".join(f"{int(round(x * 255)):02X}" for x in np.clip(out, 0, 1))


# ---------------------------------------------------------------- built-in S-Log3 conversion
def slog3_cube(path, n=65):
    """S-Log3 / S-Gamut3.Cine code values -> Rec.709 display, from Sony's published formulas, with a soft shoulder.
    Derived from the maths, not checked against camera footage."""
    g = np.linspace(0, 1, n)
    b, gg, r = np.meshgrid(g, g, g, indexing="ij")          # .cube order: red changes fastest
    x = np.stack([r, gg, b], -1) * 1023
    lin = np.where(x >= 171.2102946929, 10 ** ((x - 420) / 261.5) * 0.19 - 0.01,
                   (x - 95) * 0.01125 / (171.2102946929 - 95))
    m = np.array([[1.6269474099, -0.3578513527, -0.2690960572], [-0.1785155272, 1.4179611020, -0.2394455748],
                  [-0.0444361150, -0.4455386999, 1.4899748149]])
    lin = np.clip(lin @ m.T, 0, None)
    knee = 0.6
    lin = np.where(lin > knee, knee + (1 - knee) * np.tanh((lin - knee) / (1 - knee) / 2.2) , lin)
    v = np.where(lin < 0.018, 4.5 * lin, 1.099 * np.power(np.maximum(lin, 1e-9), 0.45) - 0.099)
    with open(path, "w") as f:
        f.write(f"LUT_3D_SIZE {n}\n")
        for row in np.clip(v, 0, 1).reshape(-1, 3):
            f.write("%.6f %.6f %.6f\n" % tuple(row))


# ---------------------------------------------------------------- the render
class Render:
    def __init__(self, edl, edl_path, draft=False, keep=False):
        self.edl, self.draft, self.keep = edl, draft, keep
        self.base = os.path.dirname(os.path.abspath(edl_path))
        self.tmp = None
        self.looks = {k: dict(v) for k, v in STYLE["looks"].items()}
        for k, v in (edl.get("looks") or {}).items():
            self.looks.setdefault(k, {}).update(v)
        self._lut, self._meas, self._tw = {}, {}, {}

    # ------------------------------------------------------------ validation
    def path(self, p):
        """EDL paths: as given if they exist (relative to the working directory), else relative to the EDL file."""
        if os.path.isabs(p) or os.path.exists(p):
            return p
        q = os.path.join(self.base, p)
        return q if os.path.exists(q) else p

    def check_keys(self, d, allowed, where):
        bad = [k for k in d if k not in allowed and k not in META and not k.startswith("_")]
        if bad:
            raise EDLError(f"{where}: unknown key(s) {', '.join(sorted(bad))}. Allowed: {', '.join(sorted(allowed))}")

    def check_clip(self, c, where, sub=False):
        self.check_keys(c, CLIP_KEYS, where)
        if "src" not in c or "in" not in c:
            raise EDLError(f"{where}: needs \"src\" and \"in\"")
        c["src"] = self.path(c["src"])
        p = probe(c["src"])
        if not p["video"]:
            raise EDLError(f"{where}: {c['src']} has no video")
        if not sub and "out" not in c:
            raise EDLError(f"{where}: needs \"out\"")
        frame = 1 / float(p["fps"])
        if c["in"] < 0 or ("out" in c and c["out"] <= c["in"]):
            raise EDLError(f"{where}: in/out must satisfy 0 <= in < out (got {c['in']} .. {c.get('out')})")
        if "out" in c and c["out"] > p["vdur"] + frame:
            raise EDLError(f"{where}: out={c['out']} is past the end of {os.path.basename(c['src'])} ({p['vdur']:.2f}s)")
        if c["in"] >= p["vdur"]:
            raise EDLError(f"{where}: in={c['in']} is past the end of {os.path.basename(c['src'])} ({p['vdur']:.2f}s)")
        fx = c.get("fx") or []
        fx = [fx] if isinstance(fx, str) else fx
        for f in fx:
            if f not in FX:
                raise EDLError(f"{where}: unknown fx \"{f}\". Allowed: {', '.join(sorted(FX))}")
        c["fx"] = fx
        look = c.get("look")
        if look is not None and look not in self.looks:
            raise EDLError(f"{where}: unknown look \"{look}\". Allowed: {', '.join(self.looks)}")
        if c.get("fit", "cover") not in ("cover", "pillar", "fisheye"):
            raise EDLError(f"{where}: fit must be cover, pillar or fisheye")
        if c.get("trans") and c["trans"] not in TRANS:
            raise EDLError(f"{where}: unknown trans \"{c['trans']}\". Allowed: {', '.join(TRANS)}")
        if c.get("denoise", "light") not in ("off", "light", "strong", "hero"):
            raise EDLError(f"{where}: denoise must be off, light, strong or hero")
        if c.get("log") and c["log"] != "slog3":
            raise EDLError(f"{where}: only \"log\": \"slog3\" is built in; give other cameras an \"input_lut\"")
        if c.get("input_lut"):
            c["input_lut"] = self.path(c["input_lut"])
            if not os.path.exists(c["input_lut"]):
                raise EDLError(f"{where}: input_lut not found: {c['input_lut']}")
        if c.get("face") and (len(c["face"]) != 4 or not all(0 <= float(x) <= 1 for x in c["face"])
                              or c["face"][2] <= c["face"][0] or c["face"][3] <= c["face"][1]):
            raise EDLError(f"{where}: face must be [x0, y0, x1, y1] with 0..1 values of the source frame")
        sp = float(c.get("speed", 1))
        if sp <= 0:
            raise EDLError(f"{where}: speed must be above 0")
        if c.get("ramp"):
            r = c["ramp"]
            if "speed" in c:
                raise EDLError(f"{where}: give \"speed\" or \"ramp\", not both")
            if not all(len(x) == 2 and x[1] > 0 for x in r) or any(r[i + 1][0] <= r[i][0] for i in range(len(r) - 1)):
                raise EDLError(f"{where}: ramp must be [[seconds_after_in, speed], ...] with rising times")
        if c.get("reverse") and c.get("out", c["in"]) - c["in"] > 6:
            raise EDLError(f"{where}: reverse holds the whole clip in memory; keep it under 6 s")
        if p["trc"] in ("arib-std-b67", "smpte2084") and not self._has_zscale():
            raise EDLError(f"{where}: {os.path.basename(c['src'])} is HDR ({p['trc']}) and this ffmpeg has no zscale "
                           "filter to convert it; refusing to pass it off as Rec.709")

    _zs = None

    def _has_zscale(self):
        if Render._zs is None:
            r = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True)
            Render._zs = " zscale " in r.stdout and " tonemap " in r.stdout
        return Render._zs

    def validate(self):
        e = self.edl
        self.check_keys(e, TOP_KEYS, "EDL")
        if not e.get("clips"):
            raise EDLError("EDL has no clips")
        if "out" not in e:
            raise EDLError("EDL needs \"out\"")
        if e.get("format", "native") not in ("native", "wide", "reel"):
            raise EDLError("format must be native, wide or reel")
        if e.get("look", "club") not in self.looks:
            raise EDLError(f"unknown look \"{e['look']}\". Allowed: {', '.join(self.looks)}")
        for d in e.get("deliver", ["master"]):
            if d not in STYLE["delivery"]["presets"]:
                raise EDLError(f"unknown deliver preset \"{d}\". Allowed: {', '.join(STYLE['delivery']['presets'])}")
        for i, c in enumerate(e["clips"]):
            w = f"clips[{i}]"
            if "black" in c or "bars" in c:
                self.check_keys(c, {"black", "bars", "signoff"}, w)
                if float(c.get("black", c.get("bars"))) <= 0:
                    raise EDLError(f"{w}: duration must be above 0")
            elif "burst" in c:
                self.check_keys(c, {"burst", "frames", "at", "flash", "look"}, w)
                if not c["burst"]:
                    raise EDLError(f"{w}: burst is empty")
                for j, s in enumerate(c["burst"]):
                    self.check_clip(s, f"{w}.burst[{j}]", sub=True)
            elif "split" in c or "grid" in c:
                kind = "split" if "split" in c else "grid"
                self.check_keys(c, {kind, "dur", "stagger", "look"}, w)
                if "dur" not in c or c["dur"] <= 0:
                    raise EDLError(f"{w}: {kind} needs \"dur\"")
                if kind == "grid" and len(c["grid"]) != 4:
                    raise EDLError(f"{w}: grid takes exactly four clips")
                if kind == "split" and not 2 <= len(c["split"]) <= 4:
                    raise EDLError(f"{w}: split takes two to four clips")
                for j, s in enumerate(c[kind]):
                    self.check_clip(s, f"{w}.{kind}[{j}]", sub=True)
            else:
                self.check_clip(c, w)
        m = e.get("music")
        if m:
            self.check_keys(m, {"src", "start", "at", "gain", "fade_in", "fade_out", "duck", "sfx_duck", "mute",
                                "filter_until"}, "music")
            m["src"] = self.path(m["src"])
            if not probe(m["src"])["audio"]:
                raise EDLError(f"music: {m['src']} has no audio")
        for i, x in enumerate(e.get("sfx", [])):
            self.check_keys(x, {"src", "at", "gain"}, f"sfx[{i}]")
            x["src"] = self.path(x["src"])
            if not probe(x["src"])["audio"]:
                raise EDLError(f"sfx[{i}]: {x['src']} has no audio")
            if x["at"] < 0:
                raise EDLError(f"sfx[{i}]: \"at\" is before the start of the film")
        for i, t in enumerate(e.get("titles", [])):
            self.check_keys(t, {"text", "start", "end", "pos", "anim", "size", "color", "sub"}, f"titles[{i}]")
            if t.get("pos", "center") not in ("left", "right", "center", "sub"):
                raise EDLError(f"titles[{i}]: pos must be left, right, center or sub")
            if t.get("anim", "fade") not in ANIMS:
                raise EDLError(f"titles[{i}]: unknown anim \"{t['anim']}\". Allowed: {', '.join(sorted(ANIMS))}")
            if t["end"] <= t["start"]:
                raise EDLError(f"titles[{i}]: end must be after start")
        cap = e.get("captions")
        if cap:
            self.check_keys(cap, {"words", "max_words", "color", "size", "y"}, "captions")
            for s, wj in (cap.get("words") or {}).items():
                if not os.path.exists(self.path(wj)):
                    raise EDLError(f"captions: word file not found: {wj}")
        font = e.get("font") or next((f for f in FONT_DEFAULTS if os.path.exists(f)), None)
        if not font or not os.path.exists(font):
            raise EDLError(f"font not found: {font}")
        self.font_src = font

    # ------------------------------------------------------------ format and timeline
    def all_src_clips(self):
        for c in self.edl["clips"]:
            if "src" in c:
                yield c, c["out"] - c["in"]
            for k in ("burst", "split", "grid"):
                for s in c.get(k, []):
                    yield s, float(c.get("dur", 0.1))

    def choose_format(self):
        e = self.edl
        fmt = STYLE["delivery"][e.get("format", "native")]
        secs_fps, secs_dim = {}, {}
        for c, d in self.all_src_clips():
            p = probe(c["src"])
            f = p["fps"]
            while f > 60:
                f /= 2
            secs_fps[f] = secs_fps.get(f, 0) + d
            secs_dim[(p["w"], p["h"])] = secs_dim.get((p["w"], p["h"]), 0) + d
        if "fps" in e:
            fps = snap_fps(Fraction(str(e["fps"])))
        elif isinstance(fmt.get("fps"), (int, float)):
            fps = Fraction(fmt["fps"])
        elif secs_fps:
            fps = max(secs_fps, key=lambda k: (secs_fps[k], k))
        else:
            fps = Fraction(25)
        if "size" in e:
            w, h = e["size"]
        elif "size" in fmt:
            w, h = fmt["size"]
        elif secs_dim:
            land = sum(d for (a, b), d in secs_dim.items() if a >= b)
            port = sum(d for (a, b), d in secs_dim.items() if a < b)
            pool = {k: d for k, d in secs_dim.items() if (k[0] >= k[1]) == (land >= port)}
            sw, sh = max(pool, key=lambda k: (pool[k], k[0] * k[1]))
            short = min(max(min(sw, sh), fmt["min_height"]), fmt["max_height"])
            k = short / min(sw, sh)
            w, h = int(round(sw * k / 2)) * 2, int(round(sh * k / 2)) * 2
        else:
            w, h = 1920, 1080
        if self.draft:
            w, h = int(w / 4) * 2, int(h / 4) * 2
        self.w, self.h, self.fps = int(w), int(h), fps
        self.fpsf = float(fps)
        self.fps_s = f"{fps.numerator}/{fps.denominator}" if fps.denominator != 1 else str(fps.numerator)
        for c, d in self.all_src_clips():
            p = probe(c["src"])
            name = os.path.basename(c["src"])
            if c.get("fit") != "pillar" and min(p["w"], p["h"]) * 1.02 < min(self.w, self.h) and not self.draft:
                warn(f"upscaled: {name} is {p['w']}x{p['h']}, smaller than the {self.w}x{self.h} film")
            ratio = p["fps"] / fps
            if ratio.denominator != 1 and (1 / ratio).denominator != 1 and c.get("fps_mode") != "blend":
                warn(f"frame rate: {name} is {float(p['fps']):.3f} fps in a {self.fpsf:.3f} fps film; frames are "
                     "dropped/repeated unevenly (judder on movement). Set \"fps_mode\": \"blend\" on the clip, or cut "
                     "the film at that clip's rate")
            slow = min([float(c.get("speed", 1))] + [x[1] for x in c.get("ramp", [])])
            if float(p["fps"]) * slow < self.fpsf * 0.99 and c.get("fps_mode") != "blend":
                if slow < 1:
                    warn(f"slow motion: {name} at {slow}x gives {float(p['fps']) * slow:.1f} source frames per second in "
                         f"a {self.fpsf:.3f} fps film; frames repeat (stutter). Slow only 50/60 fps footage")
                elif ratio.denominator == 1 or (1 / ratio).denominator == 1:
                    warn(f"frame rate: {name} is {float(p['fps']):.3f} fps in a {self.fpsf:.3f} fps film; each frame is "
                         "shown more than once (no smoother than the source)")
            if p["trc"] in ("arib-std-b67", "smpte2084"):
                warn(f"HDR: {name} is {p['trc']}; converted to Rec.709"
                     + (" with a mobius tone map (untested on real PQ footage; check highlights)" if p["trc"] == "smpte2084" else ""))
            if c.get("log"):
                warn(f"log: {name} converted with the built-in S-Log3 curve (derived from Sony's formulas, not "
                     "checked against camera footage; compare a frame with Sony's own LUT)")

    def ramp_points(self, c):
        """Speed curve as [(t, speed)] over source seconds after "in", starting at 0."""
        if not c.get("ramp"):
            return [(0.0, float(c.get("speed", 1)))]
        r = [(float(t), float(s)) for t, s in c["ramp"]]
        if r[0][0] > 0:
            r.insert(0, (0.0, r[0][1]))
        return r

    def ramp_out(self, c, T):
        """Output time for source time T (seconds after in)."""
        r = self.ramp_points(c)
        o = 0.0
        for i, (t0, v0) in enumerate(r):
            t1, v1 = r[i + 1] if i + 1 < len(r) else (float("inf"), v0)
            if not c.get("ease"):
                v1 = v0
            a = min(T, t1) - t0
            if a <= 0:
                break
            if v1 == v0 or t1 == float("inf"):
                o += a / v0
            else:
                o += (t1 - t0) / (v1 - v0) * math.log((v0 + (v1 - v0) * a / (t1 - t0)) / v0)
        return o

    def ramp_expr(self, c):
        r = self.ramp_points(c)
        if len(r) == 1:
            return f"PTS/{r[0][1]}" if r[0][1] != 1 else "PTS"
        expr, o = None, []
        acc = 0.0
        for i, (t0, v0) in enumerate(r):
            o.append(acc)
            if i + 1 < len(r):
                acc = self.ramp_out(c, r[i + 1][0])
        for i in range(len(r) - 1, -1, -1):
            t0, v0 = r[i]
            if i + 1 < len(r) and c.get("ease") and r[i + 1][1] != v0:
                t1, v1 = r[i + 1]
                seg = f"{o[i]:.6f}+{(t1 - t0) / (v1 - v0):.6f}*log(({v0}+{(v1 - v0) / (t1 - t0):.6f}*(T-{t0}))/{v0})"
            else:
                seg = f"{o[i]:.6f}+(T-{t0})/{v0}"
            expr = seg if expr is None else f"if(lt(T,{r[i + 1][0]}),{seg},{expr})"
        return f"({expr})/TB"

    def clip_dur(self, c):
        fr = c.get("freeze", 0)
        fr = fr.get("dur", 0) if isinstance(fr, dict) else fr
        return self.ramp_out(c, c["out"] - c["in"]) + float(fr)

    def build_timeline(self):
        """Expand the EDL into segments with whole-frame lengths. Boundaries follow the nominal timeline, so
        rounding never accumulates against the music."""
        e, fps = self.edl, self.fpsf
        items = []
        for i, c in enumerate(e["clips"]):
            if "burst" in c:
                n = int(c.get("frames", 3))
                if n < 1:
                    raise EDLError(f"clips[{i}]: burst frames must be 1 or more")
                subs = []
                for s in c["burst"]:
                    s = dict(s)
                    s.setdefault("look", c.get("look", s.get("look")))
                    if s["look"] is None:
                        del s["look"]
                    s["out"] = s["in"] + n / fps * float(s.get("speed", 1))
                    if s["out"] > probe(s["src"])["vdur"] + 1 / fps:
                        raise EDLError(f"clips[{i}]: burst clip at in={s['in']} runs past the end of its source")
                    subs.append({"kind": "clip", "c": s, "d": n / fps, "nf": n, "idx": i, "burst": True})
                if "at" in c:
                    subs[0]["burst_at"] = float(c["at"])
                subs[-1]["flash_next"] = c.get("flash", True)
                items += subs
            elif "black" in c or "bars" in c:
                items.append({"kind": "black" if "black" in c else "bars", "c": c, "idx": i,
                              "d": float(c.get("black", c.get("bars")))})
            elif "split" in c or "grid" in c:
                items.append({"kind": "split" if "split" in c else "grid", "c": c, "d": float(c["dur"]), "idx": i})
            else:
                items.append({"kind": "clip", "c": c, "d": self.clip_dur(c), "idx": i})
        # a burst with "at" must END on the hit: move the cut before it
        t = 0.0
        for k, it in enumerate(items):
            if "burst_at" in it:
                nb = 1
                while k + nb < len(items) and items[k + nb].get("burst") and "burst_at" not in items[k + nb] \
                        and items[k + nb]["idx"] == it["idx"]:
                    nb += 1
                want = it["burst_at"] - sum(x["d"] for x in items[k:k + nb])
                delta = want - t
                if abs(delta) > 0.5 / fps:
                    prev = items[k - 1] if k else None
                    ok = False
                    if prev and prev["kind"] in ("black", "bars") and prev["d"] + delta > 1 / fps:
                        prev["d"] += delta
                        ok = True
                    elif prev and prev["kind"] == "clip" and not prev.get("burst") and not prev["c"].get("ramp"):
                        pc = dict(prev["c"])
                        new_out = pc["out"] + delta * float(pc.get("speed", 1))
                        if pc["in"] + 1 / fps < new_out <= probe(pc["src"])["vdur"]:
                            pc["out"] = new_out
                            prev["c"], prev["d"] = pc, self.clip_dur(pc)
                            ok = True
                    if ok:
                        warn(f"burst: clips[{prev['idx']}] {'extended' if delta > 0 else 'trimmed'} by {abs(delta):.3f}s "
                             f"so the burst ends on the hit at {it['burst_at']}s")
                        t += delta
                    else:
                        warn(f"burst at clips[{it['idx']}] ends at {t + sum(x['d'] for x in items[k:k + nb]):.3f}s, not on "
                             f"its hit at {it['burst_at']}s: change the clip before it by {delta:+.3f}s")
            t += it["d"]
        # frame quantise
        cur, t, adj = 0, 0.0, []
        for it in items:
            t += it["d"]
            if it.get("burst"):
                end = cur + it["nf"]
            else:
                end = max(cur + 1, int(round(t * fps)))
            it["f0"], it["nf"] = cur, end - cur
            if abs(it["nf"] / fps - it["d"]) > 0.5 / fps + 1e-9:
                adj.append(f"clips[{it['idx']}] {it['d']:.3f}s -> {it['nf'] / fps:.3f}s")
            cur = end
        if adj:
            warn("whole frames: " + "; ".join(adj[:6]) + (f" and {len(adj) - 6} more" if len(adj) > 6 else ""))
        for a, b in zip(items, items[1:]):
            if a.get("flash_next") and b["kind"] == "clip" and not b.get("burst") and "flash" not in b["c"].get("fx", []):
                b["c"] = dict(b["c"], fx=list(b["c"].get("fx", [])) + ["flash"])
        self.items, self.nframes = items, cur
        self.total = cur / fps
        # groups: runs of clips joined by a transition render as one part
        groups, k = [], 0
        while k < len(items):
            g = [items[k]]
            while k + 1 < len(items) and items[k + 1]["kind"] == "clip" and items[k + 1]["c"].get("trans") \
                    and g[-1]["kind"] == "clip":
                k += 1
                g.append(items[k])
            groups.append(g)
            k += 1
        if items[0]["kind"] == "clip" and items[0]["c"].get("trans"):
            warn("the first clip has a \"trans\" but nothing before it; ignored")
        self.groups = groups
        self.signoff_sfx()

    def signoff_sfx(self):
        """Sign-off cards get an impact from the kit when one is found."""
        edl = self.edl
        d = edl.get("sfx_dir") or os.environ.get("JOE_SFX", "")
        imp = os.path.join(d, "impact.wav") if d else ""
        for it in self.items:
            if it["kind"] == "black" and it["c"].get("signoff"):
                at = it["f0"] / self.fpsf
                if imp and os.path.exists(imp):
                    if not any(abs(x["at"] - at) < 0.2 for x in edl.get("sfx", [])):
                        edl.setdefault("sfx", []).append({"src": imp, "at": at, "gain": 0.6})
                else:
                    warn("sign-off has no impact sound: set \"sfx_dir\" (or $JOE_SFX) to a kit made by scripts/sfx.sh")

    def plan(self):
        out = []
        for it in self.items:
            c = it["c"]
            row = {"clip": it["idx"], "kind": it["kind"], "start": round(it["f0"] / self.fpsf, 4),
                   "dur": round(it["nf"] / self.fpsf, 4), "frames": it["nf"]}
            if it["kind"] == "clip":
                row.update(src=c["src"], **{"in": round(c["in"], 4), "out": round(c["out"], 4)})
                if it.get("burst"):
                    row["burst"] = True
            out.append(row)
        return {"out": self.edl["out"], "size": [self.w, self.h], "fps": self.fps_s, "total": round(self.total, 4),
                "frames": self.nframes, "segments": out, "warnings": WARN}

    # ------------------------------------------------------------ colour
    def lut_path(self, rel):
        """Copy a LUT from the licensed pack into the temp folder under a filter-safe name. Never into the repo."""
        if rel in self._lut:
            return self._lut[rel]
        env = STYLE["luts"]["dir_env"]
        root = os.environ.get(env, "")
        found = None
        if os.path.isabs(rel) and os.path.exists(rel):
            found = rel
        elif root:
            cands = [os.path.join(root, rel), os.path.join(os.path.dirname(root.rstrip("/")), rel)]
            if os.path.isdir(root):
                cands += [os.path.join(root, d, rel) for d in sorted(os.listdir(root))]
            found = next((x for x in cands if os.path.exists(x)), None)
        if not found:
            warn(f"LUT not found: \"{rel}\" (set ${env} to the LUT pack folder); that look is rendered WITHOUT its LUT")
            self._lut[rel] = None
            return None
        safe = os.path.join(self.tmp, f"lut{len(self._lut):02d}.cube")
        shutil.copyfile(found, safe)
        self._lut[rel] = safe
        return safe

    def head_filters(self, c, p):
        """Source -> BT.709 limited-range YUV (or RGB-domain log conversion). Returns (filters, matrix, range)."""
        f = []
        mtx, rng = in_matrix(p), in_range(p)
        if p["trc"] == "arib-std-b67":
            f.append("zscale=tin=arib-std-b67:pin=2020:min=2020_ncl:t=bt709:p=709:m=709:r=tv,format=yuv420p10le")
            mtx, rng = "bt709", "tv"
        elif p["trc"] == "smpte2084":
            f.append("zscale=tin=smpte2084:pin=2020:min=2020_ncl:t=linear:npl=203,format=gbrpf32le,zscale=p=709,"
                     "tonemap=tonemap=mobius:desat=0,zscale=t=bt709:m=709:r=tv,format=yuv420p10le")
            mtx, rng = "bt709", "tv"
        elif c.get("log") or c.get("input_lut"):
            if c.get("log"):
                cube = os.path.join(self.tmp, "slog3.cube")
                if not os.path.exists(cube):
                    slog3_cube(cube)
                # S-Log3 formulas are written for the stored code values: read the file as full range
                f.append(f"scale=in_color_matrix={mtx}:in_range=pc:out_range=pc,format=gbrp16le,lut3d='{cube}'")
            else:
                safe = os.path.join(self.tmp, f"in{abs(hash(c['input_lut'])) % 10 ** 8}.cube")
                if not os.path.exists(safe):
                    shutil.copyfile(c["input_lut"], safe)
                f.append(f"scale=in_color_matrix={mtx}:in_range={rng}:out_range=pc,format=gbrp16le,lut3d='{safe}'")
            f.append("scale=out_color_matrix=bt709:out_range=tv,format=yuv420p10le")
            mtx, rng = "bt709", "tv"
        return f, mtx, rng

    def sample(self, c):
        """Black point, face brightness and a noise estimate from five frames of the clip (BT.709 RGB)."""
        key = (c["src"], round(c["in"], 3), round(c["out"], 3), tuple(c.get("face") or ()), c.get("log"), c.get("input_lut"))
        if key in self._meas:
            return self._meas[key]
        p = probe(c["src"])
        head, mtx, rng = self.head_filters(c, p)
        span = max(c["out"] - c["in"], 0.04)
        sw = 480
        sh = int(round(sw * p["h"] / p["w"] / 2)) * 2
        vf = ",".join(head + [f"fps={5 / span:.5f}:start_time={span / 10:.4f}" if span > 0.25 else "null",
                              f"scale={sw}:{sh}:flags=area:in_color_matrix={mtx}:in_range={rng}", "format=rgb24"])
        raw = ff_raw(["-ss", f"{c['in']:.4f}", "-t", f"{span:.4f}", "-i", c["src"], "-vf", vf, "-frames:v", "5",
                      "-f", "rawvideo", "-"], "sampling " + os.path.basename(c["src"]))
        n = len(raw) // (sw * sh * 3)
        if not n:
            m = {"blk": 0.0, "fv": None, "noise": 0.0, "wht": 255.0}
        else:
            a = np.frombuffer(raw[:n * sw * sh * 3], np.uint8).reshape(n, sh, sw, 3).astype(np.float32)
            y = a @ np.array([0.2126, 0.7152, 0.0722], np.float32)
            fv = None
            if c.get("face"):
                x0, y0, x1, y1 = c["face"]
                box = a[:, int(y0 * sh):max(int(y1 * sh), int(y0 * sh) + 2), int(x0 * sw):max(int(x1 * sw), int(x0 * sw) + 2)]
                fv = float(np.median(box.max(-1)))
            # noise: residual against a 3x3 mean in the flattest 16x16 blocks
            yy = y[:, :sh // 16 * 16, :sw // 16 * 16]
            pad = np.pad(yy, ((0, 0), (1, 1), (1, 1)), mode="edge")
            blur = sum(pad[:, i:i + yy.shape[1], j:j + yy.shape[2]] for i in range(3) for j in range(3)) / 9
            res = (yy - blur).reshape(n, yy.shape[1] // 16, 16, yy.shape[2] // 16, 16).std(axis=(2, 4))
            m = {"blk": float(np.percentile(y, 0.5)), "wht": float(np.percentile(y, 99.5)), "fv": fv,
                 "noise": float(np.percentile(res, 10))}
        if not c.get("log") and not c.get("input_lut") and m["blk"] > 22 and m["wht"] < 185 and p["trc"] not in ("arib-std-b67", "smpte2084"):
            warn(f"flat picture: {os.path.basename(c['src'])} at {c['in']:.1f}s has black at {m['blk']:.0f} and white at "
                 f"{m['wht']:.0f} of 255. If it was shot in a log profile set \"log\": \"slog3\" or an \"input_lut\"")
        self._meas[key] = m
        return m

    def exposure(self, c, look):
        """(black point 0..0.12, gamma 0.62..1, noise) for a clip, shared across its "scene"."""
        g = self.looks.get(look, {})
        if not g:
            return 0.0, 1.0, 0.0
        m = self.sample(c)
        blk, fv = m["blk"], m["fv"]
        sc = c.get("scene")
        if sc is not None:
            mates = [self.sample(x) for x, _ in self.all_src_clips() if x.get("scene") == sc and "out" in x]
            if mates:
                blk = float(np.median([x["blk"] for x in mates]))
                fvs = [x["fv"] for x in mates if x["fv"] is not None]
                fv = float(np.median(fvs)) if fvs else None
        T = g.get("face_target", 115) / 255
        b, gam = 0.0, 1.0
        for _ in range(4):
            t0 = (10 / 255) ** (1 / gam)                    # black lands on 10/255 AFTER the gamma
            b = min(max((blk / 255 - t0) / (1 - t0), 0.0), 0.12) if blk > 10 else 0.0
            if fv is None:
                break
            x = (fv / 255 - b) / (1 - b)
            full = min(max(math.log(T) / math.log(x), 0.5), 1.0) if 0.004 < x < 1 else (0.5 if x <= 0.004 else 1.0)
            gam = 1 - 0.75 * (1 - full)
        return b, gam, m["noise"]

    def grade(self, c, look):
        """Filters from BT.709 YUV to graded BT.709 8-bit YUV."""
        g = self.looks.get(look, {})
        if not g:
            return ["format=yuv420p"], ""
        b, gam, noise = self.exposure(c, look)
        mode = c.get("denoise")
        noisy = noise > STYLE["grade"]["noisy_above"] or gam < 0.75
        if mode is None:
            mode = "strong" if noisy else "look"
        dn = {"off": None, "light": "hqdn3d=2:2:4:4", "strong": "hqdn3d=4:4:6:6", "hero": "nlmeans=s=4:p=5:r=9",
              "look": ("hqdn3d=" + g["denoise"]) if g.get("denoise") else None}[mode]
        f = [dn] if dn else []
        f.append("scale=in_color_matrix=bt709:in_range=tv,format=gbrp16le")
        if b > 0.002:
            f.append(f"colorlevels=rimin={b:.4f}:gimin={b:.4f}:bimin={b:.4f}")
        if gam < 0.995:
            e = f"pow(val/maxval,{gam:.3f})*maxval"
            f.append(f"lutrgb=r='{e}':g='{e}':b='{e}'")
        if g.get("curves"):
            f.append(f"curves=all='{g['curves']}'")
        lut = self.lut_path(g["lut"]) if g.get("lut") else None
        if lut and float(g.get("strength", 0)) > 0:
            # blend: first input * opacity + second * (1 - opacity); the LUT branch goes first so strength = LUT share
            f.append(f"split[ga][gb];[gb]lut3d='{lut}'[gc];[gc][ga]blend=all_mode=normal:all_opacity={g['strength']}")
        f.append("scale=out_color_matrix=bt709:out_range=tv:sws_dither=ed,format=yuv420p")
        sat = float(g.get("saturation", 1)) * min(1 / math.sqrt(gam), 1.25)
        if abs(sat - 1) > 0.004:
            f.append(f"hue=s={sat:.3f}")
        sh = float(g.get("sharpen", 0))
        if sh > 0 and not noisy and mode != "strong":
            f.append(f"unsharp=5:5:{sh}:5:5:0")
        if g.get("deband") or gam < 0.75:
            f.append("deband=1thr=0.02:2thr=0.02:3thr=0.02:range=16:blur=1")
        note = f"black {b * 255:.0f} gamma {gam:.2f}" + (" noisy" if noise > STYLE["grade"]["noisy_above"] else "")
        return f, note

    # ------------------------------------------------------------ per-clip video chain
    def clip_chain(self, c, nf, tw, th, lead=0, tail=0, default_look=None, t_on=0.0):
        """ffmpeg input args and a filter chain giving exactly lead+nf+tail graded frames of tw x th.
        t_on = timeline time of the clip's first frame (for beat-locked effects)."""
        p = probe(c["src"])
        fps, F = self.fpsf, self.fps_s
        look = c.get("look") or default_look or self.edl.get("look", "club")
        sp0 = self.ramp_points(c)[0][1]
        want_lead = lead / fps * sp0
        lead_src = min(want_lead, c["in"]) if not c.get("reverse") else 0.0
        miss = int(round((want_lead - lead_src) / sp0 * fps)) if lead else 0
        ss = c["in"] - lead_src
        span = (c["out"] - c["in"]) + lead_src + (tail / fps + 0.3) * max(x[1] for x in self.ramp_points(c)) + 0.2
        ins = ["-ss", f"{ss:.5f}", "-t", f"{span:.5f}", "-i", c["src"]]
        f = ["setpts=PTS-STARTPTS"]
        if c.get("reverse"):
            f += [f"trim=duration={c['out'] - c['in']:.5f}", "reverse", "setpts=PTS-STARTPTS"]
        expr = self.ramp_expr(c)
        if expr and expr != "PTS":
            f.append(f"setpts='{expr}'")
        if c.get("fps_mode") == "blend":
            f.append(f"framerate=fps={F}")
        f.append(f"fps={F}:start_time=0")
        tot = lead + nf + tail
        if miss > 0:
            f.append(f"tpad=start_mode=clone:start={miss}")
        f += ["tpad=stop_mode=clone:stop=-1", f"trim=end_frame={tot}", "setpts=PTS-STARTPTS"]
        head, mtx, rng = self.head_filters(c, p)
        f += head
        deep = "yuv420p10le" if (p["bits"] > 8 or head) else "yuv420p"
        fl = "flags=lanczos+accurate_rnd+full_chroma_int"
        conv = f"in_color_matrix={mtx}:in_range={rng}:out_color_matrix=bt709:out_range=tv"
        fit = c.get("fit", "cover")
        fx, fy = float(c.get("focus", 0.5)), float(c.get("focus_y", 0.5))
        if fit == "pillar":
            f.append(f"scale={tw}:{th}:force_original_aspect_ratio=decrease:force_divisible_by=2:{fl}:{conv},format={deep},"
                     f"pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2")
        elif fit == "fisheye":
            s = min(tw, th)
            f.append(f"crop='min(iw,ih)':'min(iw,ih)':(iw-ow)*{fx}:(ih-oh)*{fy},scale={s}:{s}:{fl}:{conv},format={deep},"
                     f"lenscorrection=k1=0.45:k2=0.25,pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2")
        else:
            f.append(f"scale={tw}:{th}:force_original_aspect_ratio=increase:{fl}:{conv},format={deep},"
                     f"crop={tw}:{th}:(iw-{tw})*{fx}:(ih-{th})*{fy}")
        gf, note = self.grade(c, look)
        f += gf
        t0 = lead / fps                                   # effect clock starts at the clip's own first frame
        for x in c.get("fx", []):
            if x == "bw":
                f.append("hue=s=0,eq=contrast=1.15")
            elif x == "flash":
                f.append(f"fade=t=in:st={t0:.4f}:d=0.12:color=white" + (f":enable='gte(t,{t0:.4f})'" if lead else ""))
            elif x == "strobe":
                f.append(f"eq=brightness='if(between(t,{t0:.4f},{t0 + 0.32:.4f})*lt(mod(n,4),2),0.6,0)':eval=frame")
            elif x == "invert":
                f.append(f"negate=enable='between(t,{t0:.4f},{t0 + 1.5 / fps:.4f})'")
            elif x == "shake":
                mx, my = int(tw * 0.025 / 2) * 2, int(th * 0.025 / 2) * 2
                f.append(f"scale={tw + 2 * mx}:{th + 2 * my}:flags=bicubic,crop={tw}:{th}:"
                         f"x='{mx}+{mx * 0.85:.1f}*exp(-9*max(t-{t0:.4f},0))*sin(70*t)':"
                         f"y='{my}+{my * 0.95:.1f}*exp(-9*max(t-{t0:.4f},0))*cos(55*t)',"
                         f"rgbashift=rh=-{max(tw // 240, 2)}:bh={max(tw // 240, 2)}:enable='between(t,{t0:.4f},{t0 + 0.25:.4f})'")
            elif x == "cctv":
                fs = max(th // 28, 12)
                tc = "23\\:41\\:07\\:00"
                f.append("hue=s=0,eq=contrast=1.25,noise=alls=18:allf=t,"
                         f"drawgrid=w=iw:h=4:t=1:c=black@0.25,"
                         f"drawtext=fontfile='{self.mono}':text='CAM 03':x=w*0.04:y=h*0.06:fontsize={fs}:fontcolor=white,"
                         f"drawtext=fontfile='{self.mono}':timecode='{tc}':rate={F}:x=w*0.04:y=h*0.90:fontsize={fs}:fontcolor=white,"
                         f"drawtext=fontfile='{self.mono}':text='REC':x=w*0.90:y=h*0.06:fontsize={fs}:fontcolor=white,"
                         f"drawbox=x=iw*0.868:y=ih*0.062:w={fs * 0.7:.0f}:h={fs * 0.7:.0f}:c=0x{rgb601('#E02020')}:t=fill:enable='lt(mod(t,1),0.5)'")
        if c.get("punch"):
            a = float(c["punch"])
            beat = self.edl.get("beat")
            if beat:
                per = float(beat["period"] if isinstance(beat, dict) else beat)
                off = float(beat.get("offset", 0)) if isinstance(beat, dict) else 0.0
                ph = (t_on - off) % per - t0
                z = f"(1+{a}*exp(-7*mod(t+{ph:.4f}+{per}*8,{per})))"
            else:
                z = f"(1+{a}*exp(-7*max(t-{t0:.4f},0)))"
            f.append(f"scale=w='2*trunc({tw}*{z}/2)':h='2*trunc({th}*{z}/2)':eval=frame:flags=bilinear,"
                     f"crop={tw}:{th}:(iw-{tw})/2:(ih-{th})/2")
        f.append("setsar=1,format=yuv420p")
        return ins, ",".join(f), note

    def part_args(self, path):
        if self.draft:
            v = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "16"]
        else:
            v = ["-c:v", "libx264", "-preset", "ultrafast", "-qp", "0"]
        return v + ["-pix_fmt", "yuv420p", "-r", self.fps_s, "-an", "-video_track_timescale", "90000", path]

    def render_group(self, gi, group):
        path = os.path.join(self.tmp, f"part{gi:04d}.mkv")
        W, H, F, fps = self.w, self.h, self.fps_s, self.fpsf
        it = group[0]
        nf = sum(x["nf"] for x in group)
        tb = f"settb={self.fps.denominator}/{self.fps.numerator},setpts=N"
        if it["kind"] in ("black", "bars"):
            src = (f"color=black:s={W}x{H}:r={F}" if it["kind"] == "black" else
                   f"smptebars=s={W}x{H}:r={F},scale=in_color_matrix=bt601:in_range=tv,format=gbrp,"
                   "scale=out_color_matrix=bt709:out_range=tv")
            vf = "format=yuv420p"
            if it["c"].get("signoff"):
                vf += ",fade=t=in:st=0:d=0.12:color=white"
            ff(["-f", "lavfi", "-i", src, "-vf", vf, "-frames:v", str(nf)] + self.part_args(path), f"clips[{it['idx']}]")
        elif it["kind"] in ("split", "grid"):
            c = it["c"]
            subs = c[it["kind"]]
            st = float(c.get("stagger", 0))
            ins, fc = [], []
            if it["kind"] == "grid":
                cw, ch = W // 2, H // 2
                cells = [(0, 0), (cw, 0), (0, ch), (cw, ch)]
            elif W >= H:                                   # vertical panels side by side
                ch = int(H * 0.89 / 2) * 2
                cw = min(int(ch * 9 / 16 / 2) * 2, int(W * 0.94 / len(subs) / 2) * 2)
                gap = (W - cw * len(subs)) / (len(subs) + 1)
                cells = [(int(gap + k * (cw + gap)), (H - ch) // 2) for k in range(len(subs))]
            else:                                          # 9:16 film: wide panels stacked
                cw = int(W * 0.94 / 2) * 2
                ch = min(int(cw * 9 / 16 / 2) * 2, int(H * 0.72 / len(subs) / 2) * 2)
                gap = (H * 0.76 - ch * len(subs)) / (len(subs) + 1)
                cells = [((W - cw) // 2, int(H * 0.12 + gap + k * (ch + gap))) for k in range(len(subs))]
            fc.append(f"color=black:s={W}x{H}:r={F},format=yuv420p,trim=end_frame={nf}[b0]")
            for k, s in enumerate(subs):
                s = dict(s)
                s["out"] = min(s["in"] + nf / fps * float(s.get("speed", 1)), probe(s["src"])["vdur"])
                i2, ch2, _ = self.clip_chain(s, nf, cw, ch, default_look=c.get("look"), t_on=it["f0"] / fps)
                ins += i2
                fc.append(f"[{k}:v]{ch2}[c{k}]")
                en = f":enable='gte(t,{k * st:.4f})'" if st > 0 and k else ""
                fc.append(f"[b{k}][c{k}]overlay={cells[k][0]}:{cells[k][1]}:eof_action=pass{en}[b{k + 1}]")
            fc.append(f"[b{len(subs)}]format=yuv420p[v]")
            ff(ins + ["-filter_complex", ";".join(fc), "-map", "[v]", "-frames:v", str(nf)] + self.part_args(path),
               f"clips[{it['idx']}]")
        elif len(group) == 1:
            ins, ch, note = self.clip_chain(it["c"], it["nf"], W, H, t_on=it["f0"] / fps)
            it["note"] = note
            ff(ins + ["-filter_complex", f"[0:v]{ch}[v]", "-map", "[v]", "-frames:v", str(nf)] + self.part_args(path),
               f"clips[{it['idx']}]")
        else:                                              # clips joined by transitions
            ins, fc, L = [], [], 0
            ks = []
            for j, x in enumerate(group):
                if j:
                    k = max(1, int(round(float(x["c"].get("trans_dur", 0.2)) * fps / 2)))
                    k = min(k, group[j - 1]["nf"] // 2, x["nf"] // 2) or 1
                    ks.append(k)
            for j, x in enumerate(group):
                lead = ks[j - 1] if j else 0
                tail = ks[j] if j < len(ks) else 0
                if x["c"].get("ramp") and lead:
                    raise EDLError(f"clips[{x['idx']}]: a clip with a ramp cannot take a \"trans\"; put the transition on a plain clip")
                i2, ch, note = self.clip_chain(x["c"], x["nf"], W, H, lead=lead, tail=tail, t_on=x["f0"] / fps)
                x["note"] = note
                ins += i2
                fc.append(f"[{j}:v]{ch},{tb}[g{j}]")
                if not j:
                    L, cur = x["nf"] + tail, "g0"
                else:
                    k = ks[j - 1]
                    kind = TRANS[x["c"]["trans"]]
                    off, d = (L - 2 * k) / fps, 2 * k / fps
                    blur = (f",gblur=sigma={max(W // 42, 8)}:sigmaV=0:enable='between(t,{off:.4f},{off + d:.4f})'"
                            if kind.startswith("slide") and kind[5] in "lr" else
                            f",gblur=sigma=0.1:sigmaV={max(H // 42, 8)}:enable='between(t,{off:.4f},{off + d:.4f})'"
                            if kind.startswith("slide") else "")
                    fc.append(f"[{cur}][g{j}]xfade=transition={kind}:duration={d:.5f}:offset={off:.5f}{blur},{tb}[x{j}]")
                    cur, L = f"x{j}", L + x["nf"] + tail
            fc.append(f"[{cur}]format=yuv420p[v]")
            ff(ins + ["-filter_complex", ";".join(fc), "-map", "[v]", "-frames:v", str(nf)] + self.part_args(path),
               f"clips[{group[0]['idx']}..{group[-1]['idx']}]")
        got = self.count_frames(path)
        if got != nf:
            raise EDLError(f"clips[{it['idx']}]: rendered {got} frames, planned {nf}")
        return path

    @staticmethod
    def count_frames(path):
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                            "stream=nb_read_packets", "-of", "csv=p=0", path], capture_output=True, text=True)
        return int(r.stdout.strip().strip(",") or 0)

    # ------------------------------------------------------------ sound
    def decode(self, src, ss=0.0, t=None, af=None):
        a = ["-ss", f"{max(ss, 0):.5f}"] + (["-t", f"{t:.5f}"] if t is not None else []) + ["-i", src, "-vn", "-map", "0:a:0"]
        if af:
            a += ["-af", af]
        raw = ff_raw(a + ["-ar", str(SR), "-ac", "2", "-f", "f32le", "-"], "decoding audio of " + os.path.basename(src))
        return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()

    def filt(self, x, af, extra_in=None):
        """Run a float stereo array through an ffmpeg audio filter; the length is kept."""
        a = os.path.join(self.tmp, f"a{id(x)}.f32")
        x.astype(np.float32).tofile(a)
        ins = ["-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", a]
        if extra_in is not None:
            b = a + ".b"
            extra_in.astype(np.float32).tofile(b)
            ins += ["-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", b]
            raw = ff_raw(ins + ["-filter_complex", af, "-map", "[o]", "-ar", str(SR), "-ac", "2", "-f", "f32le", "-"], "audio filter")
            os.remove(b)
        else:
            raw = ff_raw(ins + ["-af", af, "-ar", str(SR), "-ac", "2", "-f", "f32le", "-"], "audio filter")
        os.remove(a)
        y = np.frombuffer(raw, np.float32).reshape(-1, 2)
        out = np.zeros_like(x)
        n = min(len(x), len(y))
        out[:n] = y[:n]
        return out

    @staticmethod
    def place(bus, x, at):
        if at < 0:
            x, at = x[-at:], 0
        n = min(len(x), len(bus) - at)
        if n > 0:
            bus[at:at + n] += x[:n]

    @staticmethod
    def loudness(x_path_args):
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin"] + x_path_args + ["-vn", "-af", "ebur128=peak=true", "-f", "null", "-"],
                           capture_output=True)
        s = r.stderr.decode("utf-8", "replace")
        s = s[s.rfind("Summary:"):] if "Summary:" in s else ""
        i = re.search(r"I:\s+(-?[\d.]+|-inf) LUFS", s)
        p = re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", s)
        fl = lambda m: float(m.group(1)) if m and m.group(1) != "-inf" else -99.0
        return fl(i), fl(p)

    def build_audio(self):
        e, fps = self.edl, self.fpsf
        N = int(round(self.nframes * SR / fps))
        music, speech, amb, sfxb = (np.zeros((N, 2), np.float32) for _ in range(4))
        sgain = np.zeros(N, np.float32)
        m = e.get("music") or {}
        duck_db = np.zeros(N, np.float32)
        t_axis = None
        notes = []
        for it in self.items:
            c = it["c"]
            if it["kind"] != "clip" or float(c.get("nat", 0)) <= 0:
                continue
            nat = float(c["nat"])
            name = os.path.basename(c["src"])
            if not probe(c["src"])["audio"]:
                warn(f"nat: {name} has no sound; clips[{it['idx']}] is silent")
                continue
            if c.get("ramp") or c.get("reverse"):
                warn(f"nat: clips[{it['idx']}] has a ramp/reverse; its natural sound is left out")
                continue
            sp = float(c.get("speed", 1))
            if not 0.25 <= sp <= 4:
                warn(f"nat: clips[{it['idx']}] runs at {sp}x (outside 0.25x-4x); its natural sound is left out")
                continue
            lead, tail = float(c.get("a_lead", 0)), float(c.get("a_tail", 0))
            lead = min(lead, c["in"] / sp)
            tempo, s = [], sp
            while s > 2:
                tempo.append("atempo=2.0"); s /= 2
            while s < 0.5:
                tempo.append("atempo=0.5"); s *= 2
            if abs(s - 1) > 1e-6:
                tempo.append(f"atempo={s:.6f}")
            fr = c.get("freeze", 0)
            fr = fr.get("dur", 0) if isinstance(fr, dict) else fr
            moving = it["nf"] / fps - float(fr)
            x = self.decode(c["src"], c["in"] - lead * sp, (moving + lead + tail) * sp + 0.05, ",".join(tempo) or None)
            n = int(round((moving + lead + tail) * SR))
            x = x[:n]
            if len(x) < 64:
                continue
            fi = int((0.04 if lead else 0.008) * SR)
            fo = int((0.10 if tail else 0.008) * SR)
            fi, fo = min(fi, len(x) // 2), min(fo, len(x) // 2)
            x[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
            x[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
            at = int(round((it["f0"] / fps - lead) * SR))
            dk = c.get("duck", m.get("duck", STYLE["sound"]["duck_db"]) if nat >= 0.5 else 0)
            is_speech = nat >= 0.5
            if is_speech:
                self.place(speech, x, at)
                a0, a1 = max(at, 0), min(at + len(x), N)
                sgain[a0:a1] = np.maximum(sgain[a0:a1], nat)
            else:
                self.place(amb, x * nat, at)
            if dk and m:
                if t_axis is None:
                    t_axis = np.arange(N, dtype=np.float32) / SR
                a, b2, r = at / SR, (at + len(x)) / SR, 0.25
                env = np.clip(np.minimum((t_axis - (a - r)) / r, ((b2 + r) - t_axis) / r), 0, 1)
                duck_db = np.minimum(duck_db, -abs(float(dk)) * env)        # overlapping spans: deepest wins, never summed
        if sgain.any():
            chain = STYLE["sound"].get("speech_chain")
            if chain:
                speech = self.filt(speech, chain)
            k = int(0.008 * SR)
            sg = np.convolve(sgain, np.ones(k, np.float32) / k, "same")
            speech *= sg[:, None]
        if m:
            at = float(m.get("at", 0))
            need = self.total - at + 0.5
            x = self.decode(m["src"], float(m.get("start", 0)), need)
            if m.get("filter_until") and m["filter_until"] > at:
                lp = self.decode(m["src"], float(m.get("start", 0)), need, "lowpass=f=320,lowpass=f=320,volume=0.8")
                nmin = min(len(x), len(lp))
                x, lp = x[:nmin], lp[:nmin]
                tt = np.arange(nmin, dtype=np.float32) / SR + at
                mixv = np.clip((tt - float(m["filter_until"])) / 0.15 + 1, 0, 1)[:, None]
                x = lp * (1 - mixv) + x * mixv
            x *= float(m.get("gain", 1))
            fi = int(float(m.get("fade_in", 0)) * SR)
            if fi:
                x[:fi] *= np.linspace(0, 1, min(fi, len(x)), dtype=np.float32)[:fi, None]
            a0 = int(round(at * SR))
            self.place(music, x, a0)
            end = min(a0 + len(x), N)
            if end < N - int(0.1 * SR):
                warn(f"music ends at {end / SR:.2f}s; the film runs to {self.total:.2f}s")
            fo = min(int(float(m.get("fade_out", 0.6)) * SR), end)
            if fo > 0:
                music[end - fo:end] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
            for a, b2 in m.get("mute", []):
                i0, i1, r = int(a * SR), int(b2 * SR), int(0.005 * SR)
                g = np.ones(N, np.float32)
                g[max(i0, 0):min(i1, N)] = 0
                g = np.convolve(g, np.ones(r, np.float32) / r, "same")
                music *= g[:, None]
            if duck_db.any():
                music *= (10 ** (duck_db / 20))[:, None]
                notes.append(f"music ducked {-duck_db.min():.0f} dB under speech")
        for x in e.get("sfx", []):
            if x["at"] >= self.total:
                warn(f"sfx at {x['at']}s is after the end of the film ({self.total:.2f}s)")
                continue
            self.place(sfxb, self.decode(x["src"]) * float(x.get("gain", 1)), int(round(x["at"] * SR)))
        if m and m.get("sfx_duck", STYLE["sound"]["sfx_duck"]) and np.abs(sfxb).max() > 1e-4:
            music = self.filt(music, "[0:a][1:a]" + STYLE["sound"]["sfx_sidechain"] + "[o]", sfxb)
        mix = music + speech + amb + sfxb
        peak = float(np.abs(mix).max()) if N else 0.0
        target = float(e.get("lufs", STYLE["delivery"]["lufs"]))
        wav = os.path.join(self.tmp, "mix.f32")
        info = "silent"
        if peak > 1e-4:
            mix.tofile(wav)
            src = ["-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", wav]
            I, TP = self.loudness(src)
            if I > -69:
                G = target - I
                ceil = float(STYLE["sound"]["true_peak_db"])
                if TP + G <= ceil - 0.2:
                    mix *= 10 ** (G / 20)
                    info = f"gain {G:+.1f} dB, no limiter"
                else:
                    for _ in range(2):
                        lim = self.filt(mix, f"volume={G:.2f}dB,aresample=192000,alimiter=limit={ceil - 0.5:.1f}dB:level=disabled:"
                                             f"attack=3:release=60:latency=1,aresample={SR}")
                        lim.tofile(wav)
                        I2, _ = self.loudness(src)
                        if abs(target - I2) < 0.25 or I2 < -69:
                            break
                        G += target - I2
                    mix = lim
                    info = f"gain {G:+.1f} dB with limiter (peaks needed {TP + G - ceil + 0.5:.1f} dB of reduction)"
            else:
                info = "too quiet or short to measure; level untouched"
        mix.tofile(wav)
        self.audio_info = "; ".join([info] + notes)
        return wav

    # ------------------------------------------------------------ titles and captions
    def text_ratio(self, line):
        """Rendered width of a line divided by its font size (measured with drawtext itself)."""
        if line in self._tw:
            return self._tw[line]
        tf = os.path.join(self.tmp, f"m{len(self._tw)}.txt")
        open(tf, "w", encoding="utf-8").write(line)
        raw = ff_raw(["-f", "lavfi", "-i", "color=black:s=8192x160", "-vf",
                      f"drawtext=fontfile='{self.font}':textfile='{tf}':expansion=none:fontsize=64:fontcolor=white:x=16:y=40,format=gray",
                      "-frames:v", "1", "-f", "rawvideo", "-"], "measuring title")
        cols = np.where(np.frombuffer(raw, np.uint8).reshape(160, 8192).max(0) > 40)[0]
        r = ((cols[-1] - cols[0] + 1) / 64 if len(cols) else 0.0) + 0.04
        self._tw[line] = r
        return r

    def clean_text(self, s):
        if self.glyphs is None:
            return s
        out = "".join(ch for ch in s if ch in "\n" or ord(ch) in self.glyphs or ch == " ")
        if out != s:
            gone = sorted({ch for ch in s if ch not in out})
            warn(f"title text: dropped {' '.join(repr(g) for g in gone)} (the font has no such character)")
        return re.sub(r" {2,}", " ", out).strip()

    def build_titles(self):
        """drawtext filters and overlay inputs for all titles (+ the sign-off cards)."""
        e, w, h, fps = self.edl, self.w, self.h, self.fpsf
        titles = [dict(t) for t in e.get("titles", [])]
        for it in self.items:
            so = it["c"].get("signoff") if it["kind"] == "black" else None
            if so:
                titles.append({"text": so if isinstance(so, str) else "JOE SAW THIS", "pos": "center", "anim": "pop",
                               "start": it["f0"] / fps, "end": (it["f0"] + it["nf"]) / fps})
        col = STYLE["titles"]["main"]["color"]
        pos = {"left": ("w*0.025", "(h-th)/2", h / 14), "right": ("w*0.975-tw", "(h-th)/2", h / 14),
               "center": ("(w-tw)/2", "(h-th)/2", h / 9), "sub": ("(w-tw)/2", "h*0.80", max(w, h) / 36)}
        if h > w:   # 9:16: stack name/date in the safe middle band
            s9 = w / 5
            pos.update(left=("(w-tw)/2", "h*0.38", s9), right=("(w-tw)/2", f"h*0.38+{int(s9 * 0.95)}", s9),
                       center=("(w-tw)/2", "(h-th)/2", w / 7), sub=("(w-tw)/2", "h*0.70", w / 22))
        draws, overlays = [], []
        kin = [t for t in titles if t.get("anim") in ("stagger", "wipe", "lowerthird")]
        kin_ok = self.kinetic_available() if kin else False
        if kin and not kin_ok:
            warn("kinetic titles need Node + Playwright (scripts/titles.js); not found here, so they are drawn with the plain \"rise\" animation")
        for ti, t in enumerate(titles):
            p = t.get("pos", "center")
            text = self.clean_text(str(t["text"]))
            if not text:
                continue
            x, y, size = pos[p]
            size *= float(t.get("size", 1))
            colr = t.get("color") or ("#FFFFFF" if p == "sub" else col)
            s, en = float(t["start"]), min(float(t["end"]), self.total)
            if s >= self.total:
                warn(f"title \"{text[:20]}\" starts after the end of the film; left out")
                continue
            clash = any(o is not t and o.get("pos") in ("left", "right") and o.get("pos") != p
                        and o["start"] < t["end"] and t["start"] < o["end"] for o in titles)
            maxw = (0.455 if (p in ("left", "right") and clash and w >= h) else 0.90 if p in ("sub", "center") else 0.95) * w
            anim = t.get("anim", "fade")
            if anim in ("stagger", "wipe", "lowerthird"):
                if kin_ok:
                    size = min(size, maxw / max(self.text_ratio(text), 0.01))
                    overlays.append(self.kinetic(ti, t, text, p, size, colr, s, en))
                    continue
                anim = "rise"
            if p == "sub":
                lines, cur = [], ""
                for word in text.replace("\n", " \n ").split(" "):
                    if word == "\n":
                        lines.append(cur); cur = ""
                        continue
                    trial = (cur + " " + word).strip()
                    if cur and self.text_ratio(trial) * size > maxw:
                        lines.append(cur); cur = word
                    else:
                        cur = trial
                lines.append(cur)
                lines = [l for l in lines if l]
            else:
                lines = text.split("\n")
            widest = max(self.text_ratio(l) for l in lines)
            if widest * size > maxw:
                new = maxw / widest
                warn(f"title \"{text[:24]}\" shrunk from {size:.0f}px to {new:.0f}px to fit")
                size = new
            size = int(size)
            f = 0.18
            alpha = {"pop": "1", "fade": f"max(0,min(1,min((t-{s})/{f},({en}-t)/{f})))",
                     "rise": f"max(0,min(1,min((t-{s})/0.25,({en}-t)/{f})))"}[anim]
            dy = f"+{size * 0.45:.1f}*pow(1-min(1,(t-{s})/0.3),3)" if anim == "rise" else ""
            for n, line in enumerate(lines):
                tf = os.path.join(self.tmp, f"t{ti}_{n}.txt")
                open(tf, "w", encoding="utf-8").write(line)
                draws.append(f"drawtext=fontfile='{self.font}':textfile='{tf}':expansion=none:"
                             f"x={x.replace('tw', 'text_w')}:y={y.replace('th', 'text_h')}+{int(n * size * 1.18)}{dy}:"
                             f"fontsize={size}:fontcolor=0x{rgb601(colr)}:borderw={max(2, size // 28) if p == 'sub' else 2}:"
                             f"bordercolor=black@{0.8 if p == 'sub' else 0.35}:alpha='{alpha}':enable='between(t,{s},{en})'")
        return draws, overlays

    def kinetic_available(self):
        js = os.path.join(HERE, "titles.js")
        if not (os.path.exists(js) and shutil.which("node")):
            return False
        r = subprocess.run(["node", js, "--check"], capture_output=True, text=True)
        return r.returncode == 0

    def kinetic(self, ti, t, text, p, size, colr, s, en):
        d = os.path.join(self.tmp, f"kin{ti}")
        os.makedirs(d)
        spec = {"template": t["anim"], "text": text, "sub": t.get("sub", ""), "pos": p, "size": size, "color": colr,
                "font": self.font, "w": self.w, "h": self.h, "fps": self.fpsf, "out": d,
                "accent": STYLE["titles"]["main"]["color"]}
        sp = os.path.join(d, "spec.json")
        json.dump(spec, open(sp, "w"))
        r = subprocess.run(["node", os.path.join(HERE, "titles.js"), sp], capture_output=True, text=True)
        if r.returncode:
            raise EDLError("titles.js failed:\n" + r.stderr[-1500:])
        return {"dir": d, "start": s, "end": en}

    def build_captions(self):
        cap = self.edl.get("captions")
        if not cap or not cap.get("words"):
            return None
        sys.path.insert(0, HERE)
        import captions as cp
        words = {os.path.abspath(self.path(k)): json.load(open(self.path(v))) for k, v in cap["words"].items()}
        segs = []
        for it in self.items:
            c = it["c"]
            if it["kind"] == "clip" and float(c.get("nat", 0)) > 0 and not c.get("ramp") and not c.get("reverse") \
                    and os.path.abspath(c["src"]) in words:
                segs.append({"src": os.path.abspath(c["src"]), "in": c["in"], "out": c["out"], "speed": float(c.get("speed", 1)),
                             "start": it["f0"] / self.fpsf, "end": (it["f0"] + it["nf"]) / self.fpsf})
        y = float(cap.get("y", 0.84 if self.w >= self.h else 0.70))
        base = (self.h / 11.7 if self.w >= self.h else self.w / 11) * float(cap.get("size", 1))
        ass, n = cp.build_ass(words, segs, self.w, self.h, self.family or "Sans", base, y,
                              rgb601(cap.get("color", STYLE["titles"]["main"]["color"])), int(cap.get("max_words", 3)),
                              measure=lambda s: self.text_ratio(s))
        if not n:
            warn("captions: no spoken words fall inside clips with nat > 0; nothing drawn")
            return None
        path = os.path.join(self.tmp, "captions.ass")
        open(path, "w", encoding="utf-8").write(ass)
        self.cap_n = n
        return path

    # ------------------------------------------------------------ final encode
    def encode(self, cut, wav, preset_name, out, draws, overlays, ass):
        ps = dict(STYLE["delivery"]["presets"][preset_name])
        fmt = STYLE["delivery"][self.edl.get("format", "native")]
        fps = self.fpsf
        ins = ["-i", cut, "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", wav]
        fc, cur = [], "0:v"
        if draws:
            fc.append(f"[{cur}]{','.join(draws)}[vt]"); cur = "vt"
        for k, o in enumerate(overlays):
            ins += ["-framerate", self.fps_s, "-i", os.path.join(o["dir"], "%04d.png")]
            hold = max(o["end"] - o["start"], 0.2)
            fc.append(f"[{k + 2}:v]format=rgba,tpad=stop_mode=clone:stop_duration={hold:.3f},trim=duration={hold:.3f},"
                      f"fade=t=out:st={hold - 0.18:.3f}:d=0.18:alpha=1,scale=out_color_matrix=bt709:out_range=tv,format=yuva420p,"
                      f"setpts=PTS+{o['start']:.4f}/TB[k{k}]")
            fc.append(f"[{cur}][k{k}]overlay=eof_action=pass:enable='between(t,{o['start']:.4f},{o['end']:.4f})'[vo{k}]")
            cur = f"vo{k}"
        tail = []
        if ass:
            tail.append(f"subtitles='{ass}':fontsdir='{os.path.dirname(self.font)}'")
        ow, oh = self.w, self.h
        if ps.get("max_width") and self.w > ps["max_width"] and not self.draft:
            ow = ps["max_width"]
            oh = int(round(self.h * ow / self.w / 2)) * 2
            tail.append(f"scale={ow}:{oh}:flags=lanczos+accurate_rnd")
        tail.append("format=yuv420p")
        fc.append(f"[{cur}]{','.join(tail)}[v]")
        gop = max(1, int(round(fps * ps.get("gop_s", 5))))
        maxrate = ps.get("maxrate") or fmt.get("maxrate", "24M")
        if isinstance(maxrate, dict):
            maxrate = maxrate["hfr" if fps > 31 else "std"]
        v = ["-c:v", "libx264", "-preset", "veryfast" if self.draft else ps.get("preset", "slow"), "-profile:v", "high",
             "-crf", str(26 if self.draft else ps.get("crf", fmt.get("crf", 16))), "-maxrate", maxrate,
             "-bufsize", f"{int(maxrate.rstrip('M')) * 2}M", "-g", str(gop), "-keyint_min", str(max(1, gop // 2)),
             "-bf", str(ps.get("bframes", 3)), "-flags", "+cgop", "-pix_fmt", "yuv420p", "-r", self.fps_s]
        if ps.get("level"):
            v += ["-level", str(ps["level"]), "-refs", "4"]
        v += ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
              "-c:a", "aac", "-b:a", ps.get("audio", "256k"), "-ar", str(SR), "-ac", "2"]
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        ff(ins + ["-filter_complex", ";".join(fc), "-map", "[v]", "-map", "1:a", "-frames:v", str(self.nframes),
                  "-t", f"{self.total:.6f}", "-movflags", "+faststart"] + v + [out], f"final encode ({preset_name})")
        # verify what was written
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration,width,height",
                            "-of", "json", out], capture_output=True, text=True)
        st = {s["codec_type"]: s for s in json.loads(r.stdout)["streams"]}
        vd, ad = float(st["video"]["duration"]), float(st["audio"]["duration"])
        frame = 1 / fps
        if abs(vd - self.total) > frame + 1e-3:
            raise EDLError(f"{out}: picture is {vd:.3f}s, planned {self.total:.3f}s")
        if abs(ad - self.total) > frame + 0.045:
            raise EDLError(f"{out}: sound is {ad:.3f}s, planned {self.total:.3f}s")
        I, TP = self.loudness(["-i", out])
        return (f"{out}  {ow}x{oh} {self.fps_s} fps  {self.total:.2f}s  "
                + (f"{I:.1f} LUFS, true peak {TP:.1f} dBTP" if I > -69 else "silent"))

    # ------------------------------------------------------------ run
    def run(self, mode="render"):
        self.validate()
        self.choose_format()
        self.build_timeline()
        if mode == "plan":
            print(json.dumps(self.plan(), indent=1))
            return
        if mode == "check":
            pl = self.plan()
            print(f"{pl['out']}  {self.w}x{self.h} {self.fps_s} fps  {self.total:.2f}s  {len(self.items)} segments")
            for s in pl["segments"]:
                extra = f"{os.path.basename(s['src'])} {s['in']:.2f}-{s['out']:.2f}" if "src" in s else s["kind"]
                print(f"  {s['start']:8.3f}  {s['dur']:6.3f}s  {s['frames']:4d}f  clips[{s['clip']}] {extra}")
            for wmsg in WARN:
                print("warning: " + wmsg)
            return
        self.tmp = tempfile.mkdtemp(prefix="joe-edit-")
        try:
            self.font = os.path.join(self.tmp, "font" + os.path.splitext(self.font_src)[1].lower())
            shutil.copyfile(self.font_src, self.font)
            self.family, self.glyphs = ttf_info(self.font)
            mono = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
            self.mono = self.font
            if os.path.exists(mono):
                self.mono = os.path.join(self.tmp, "mono.ttf")
                shutil.copyfile(mono, self.mono)
            # measure first (scenes share exposure), then render parts in parallel
            todo = [c for c, _ in self.all_src_clips() if "out" in c]
            for it in self.items:
                if it["kind"] == "clip":
                    todo.append(it["c"])
            look0 = self.edl.get("look", "club")
            with cf.ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2)) as ex:
                list(ex.map(self.sample, [c for c in todo if self.looks.get(c.get("look") or look0)]))
            for g in self.looks.values():
                if g.get("lut"):
                    self.lut_path(g["lut"])
            with cf.ThreadPoolExecutor(max_workers=min(3, os.cpu_count() or 2)) as ex:
                parts = list(ex.map(lambda a: self.render_group(*a), enumerate(self.groups)))
            lst = os.path.join(self.tmp, "list.txt")
            open(lst, "w").write("".join(f"file '{p}'\n" for p in parts))
            cut = os.path.join(self.tmp, "cut.mkv")
            log = ff(["-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", cut], "joining parts", level="warning")
            if "Non-monotonic DTS" in log or "non monotonically" in log:
                raise EDLError("joining parts produced timestamp errors:\n" + log[-800:])
            if self.count_frames(cut) != self.nframes:
                raise EDLError(f"joined cut has {self.count_frames(cut)} frames, planned {self.nframes}")
            wav = self.build_audio()
            draws, overlays = self.build_titles()
            ass = self.build_captions()
            out = self.edl["out"]
            lines = []
            for ps in self.edl.get("deliver", ["master"]):
                o = out if ps == "master" else f"{os.path.splitext(out)[0]}.{ps}{os.path.splitext(out)[1] or '.mp4'}"
                lines.append(self.encode(cut, wav, ps, o, draws, overlays, ass))
            print(f"{out}  {self.total:.2f}s  {len(self.items)} clips" + ("  DRAFT" if self.draft else ""))
            for l in lines:
                print("  " + l)
            print(f"  sound: {self.audio_info}")
            if getattr(self, "cap_n", 0):
                print(f"  captions: {self.cap_n} phrases")
            notes = [f"clips[{it['idx']}] {it['note']}" for it in self.items if it.get("note") and "gamma 1.00" not in it["note"]]
            if notes:
                print("  exposure: " + "; ".join(notes[:12]) + (f" and {len(notes) - 12} more" if len(notes) > 12 else ""))
            for wmsg in WARN:
                print("warning: " + wmsg)
        finally:
            if self.keep:
                print("temp kept: " + self.tmp, file=sys.stderr)
            else:
                shutil.rmtree(self.tmp, ignore_errors=True)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    if len(args) != 1 or flags - {"--check", "--plan", "--draft", "--keep"}:
        sys.exit(__doc__.split("\n\n")[0])
    try:
        edl = json.load(open(args[0]))
    except (OSError, ValueError) as ex:
        sys.exit(f"cannot read EDL: {ex}")
    r = Render(edl, args[0], draft="--draft" in flags, keep="--keep" in flags)
    try:
        r.run("plan" if "--plan" in flags else "check" if "--check" in flags else "render")
    except EDLError as ex:
        sys.exit(f"render.py: {ex}")


if __name__ == "__main__":
    main()
