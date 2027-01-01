"""common.py — what every test file shares: the paths, the test film's size and rate, and the helpers that run
render.py and read a film back. A test file starts with

    from common import *
    from fixtures import *

and defines `test(ctx)`; selftest.py finds it by its name (tests/test_<package>.py). See tests/test_core.py for the
shape of a check."""
import json, os, re, shutil, subprocess, sys, tempfile
import numpy as np

TESTS = os.path.dirname(os.path.abspath(__file__))
HERE = os.path.dirname(TESTS)                      # the scripts folder
R = os.path.join(HERE, "render.py")
W, H, FPS, BAR = 960, 540, 50, 8
if HERE not in sys.path:                           # so a test can `import render`, `import picture`, `import captions`
    sys.path.insert(0, HERE)

LOG = {}                 # name -> what render.py printed
KEPT = []                # non-empty: leave the work folder


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, **kw)


def read_full(film, lo=5, hi=25):
    """Frames lo..hi of a film as full-range luma (0-255), averaged."""
    raw = run(["ffmpeg", "-v", "error", "-i", film, "-vf", "scale=in_range=tv:out_range=pc,format=gray", "-f", "rawvideo", "-"]).stdout
    h = len(raw) // (W * H)
    return np.frombuffer(raw[:h * W * H], np.uint8).reshape(h, H, W).astype(float)[lo:hi].mean(0) if h else None


def render(edl, name, work, env, flags=("--draft",)):
    path = os.path.join(work, name + ".json")
    json.dump(edl, open(path, "w"))
    r = run([sys.executable, R, path, "--no-cache", *flags], text=True, env=env)
    if "--draft" in flags:                               # a draft is written as <name>.draft.mp4, never as "out"
        d = os.path.splitext(edl["out"])[0] + ".draft.mp4"
        if r.returncode or not os.path.exists(d) or os.path.exists(edl["out"]):
            return None, "no <name>.draft.mp4, or a draft under the deliverable's name: " + (r.stderr or r.stdout)[-500:]
        os.replace(d, edl["out"])
    if r.returncode or not os.path.exists(edl["out"]):
        return None, (r.stderr or r.stdout)[-600:]
    LOG[name] = r.stdout
    return path, ""


def lengths(film):
    out = {}
    for s in ("v:0", "a:0"):
        r = run(["ffprobe", "-v", "error", "-select_streams", s, "-show_entries", "stream=duration", "-of", "csv=p=0", film], text=True)
        out[s[0]] = float(r.stdout.strip().split("\n")[0] or 0)
    return out


def write_wav(path, x, sr=48000):
    """x: float array (n,) or (n, 2) in -1..1, written as 16-bit PCM."""
    import wave
    x = np.asarray(x, np.float32)
    if x.ndim == 1:
        x = np.stack([x, x], 1)
    w = wave.open(path, "wb")
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr)
    w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    w.close()


def read_audio(film, sr=48000):
    raw = run(["ffmpeg", "-v", "error", "-i", film, "-vn", "-f", "f32le", "-ar", str(sr), "-ac", "2", "-"]).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2)


def read_frames(film):
    raw = run(["ffmpeg", "-v", "error", "-i", film, "-vf", "scale=in_range=tv:out_range=pc,format=gray", "-f", "rawvideo", "-"]).stdout
    r = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", film], text=True)
    w, h = (int(v) for v in r.stdout.strip().split("\n")[0].split(",")[:2])
    return np.frombuffer(raw[:len(raw) // (w * h) * w * h], np.uint8).reshape(-1, h, w).astype(float)


def probe_stream(path, entries, stream="v:0"):
    """ffprobe's stream entries as a dict (with "side_data_list" when asked for), {} when the file cannot be read."""
    r = run(["ffprobe", "-v", "error", "-select_streams", stream, "-show_entries", "stream=" + entries, "-of", "json", path], text=True)
    try:
        return json.loads(r.stdout)["streams"][0]
    except (ValueError, KeyError, IndexError):
        return {}


class Ctx:
    """What selftest.py hands to every test(ctx):
      ctx.work   the run's temp folder (removed at the end unless --keep or a failure)
      ctx.env    the environment for child scripts (JOE_CACHE and TMPDIR inside ctx.work)
      ctx.check  check(ok, "what is tested", "detail shown beside it") — prints PASS/FAIL and counts
      ctx.fx     the shared synthetic sources (fixtures.Fixtures): each is built once, on first use"""

    def __init__(self, work, env, check, fx):
        self.work, self.env, self.check, self.fx = work, env, check, fx
