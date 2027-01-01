"""fixtures.py — the synthetic sources the tests share. Nothing here needs real footage or the LUT pack.

The make_* functions write one file each. `Fixtures` (reached as ctx.fx in a test) builds each shared source once,
on first use, inside the run's work folder, and hands back its path:

  counter()        count50.mov   960x540, 50 fps, 120 frames; frame k has a white bar at x = 8k
  sync()           sync50.mov    grey, one white frame at 2.0 s with a 2 ms click on it (.mov, constant rate)
  sync_m2ts()      the same as an .m2ts transport stream (its clock does not start at 0)
  sync_vfr()       the same with every third frame dropped and the timestamps kept (variable rate)
  sync_rotated()   the same with a 90 degree rotation tag (stored 960x540, shown 540x960)
  anamorphic()     1440x1080 with 4:3 pixels; a square that must come out square (shown 1920x1080)
  interlaced()     1080i25, top field first: a bar that moves every field
  rate_drop()      2 s at 30 fps, then 2 s at 15 fps, in one stream
  shake(kind)      "locked", "mild", "rough" or "violent": a texture moved by a known sub-pixel amount each frame;
                   shake_truth(kind) gives the moves (px) and SHAKE[kind] the frame-to-frame size as a share of width
  texture()        tex50.mov     grey with a black block and a white block (a light)
  matte()          matte50.mov   a matte export: black at 28 of 255, a face 7 levels above it
  darkcut()        darkcut50.mov three dark shots with two hard cuts
  tone()           tone.wav      4 s of 220 Hz
  photos()         (land.png 1920x1080 texture, port.png 800x1200 with a square)
  dev_edl()        (edit list, its path): burst, strobe run and sign-off
  rules_edl()      (folder, path): an edit list in a folder with a space, with relative "out" and "sfx_dir"

To add one: write `def name(self): return self._once("name", build)` where build() makes the file and returns what
the tests need, and add a line above."""
from common import *

def make_counter(path, n=120):
    """n frames at 50 fps; frame k is black with a white bar at x = 8k (so the bar's position is the frame number)."""
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest", "-c:v", "libx264",
                          "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", path],
                         stdin=subprocess.PIPE)
    for k in range(n):
        f = np.zeros((H, W), np.uint8)
        f[:, k * BAR:(k + 1) * BAR] = 255
        p.stdin.write(f.tobytes())
    p.stdin.close()
    p.wait()


def make_sync(path, at=2.0, dur=5.0):
    """Grey picture with one white frame at `at`, and a 2 ms click at the same instant."""
    n, k = int(dur * FPS), int(round(at * FPS))
    a = np.zeros(int(dur * 48000), np.float32)
    i = int(at * 48000)
    a[i:i + 96] = 0.8 * np.sin(2 * np.pi * 1000 * np.arange(96) / 48000)
    wav = path + ".f32"
    a.tofile(wav)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-f", "f32le", "-ar", "48000", "-ac", "1", "-i", wav, "-c:v", "libx264", "-preset",
                          "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", "-ac", "2", path],
                         stdin=subprocess.PIPE)
    for j in range(n):
        p.stdin.write(np.full((H, W), 235 if j == k else 60, np.uint8).tobytes())
    p.stdin.close()
    p.wait()
    os.remove(wav)


def make_texture(path, dur=1.0):
    """Mid-grey picture with a black block bottom left and a white block in the centre (a 'light')."""
    f = np.full((H, W), 90, np.uint8)
    f[H - 120:, :160] = 16
    f[H // 2 - 60:H // 2 + 60, W // 2 - 60:W // 2 + 60] = 235
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest", "-c:v", "libx264",
                          "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", path],
                         stdin=subprocess.PIPE)
    for _ in range(int(dur * FPS)):
        p.stdin.write(f.tobytes())
    p.stdin.close()
    p.wait()


def make_frames(path, frames):
    """A clip from a list of grey frames (H x W uint8, limited-range luma), with silent sound."""
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest", "-c:v", "libx264",
                          "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", path],
                         stdin=subprocess.PIPE)
    for f in frames:
        p.stdin.write(f.tobytes())
    p.stdin.close()
    p.wait()


def make_music(dur=8.0, loud_from=3.0, loud_to=None, sr=48000, seed=3):
    """A stand-in track: a quiet 100 Hz hum, then a hit (80 ms of decaying noise over a 60 Hz note) every half
    second from loud_from to loud_to, and a half-second fade at the end."""
    rng = np.random.default_rng(seed)
    n = int(dur * sr)
    t = np.arange(n) / sr
    x = 0.04 * np.sin(2 * np.pi * 100 * t)
    loud_to = dur if loud_to is None else loud_to
    k = int(0.08 * sr)
    hit = rng.standard_normal(k) * np.exp(-np.arange(k) / (0.02 * sr)) * 0.45
    for b in np.arange(loud_from, loud_to - 0.1, 0.5):
        i = int(round(b * sr))
        x[i:i + k] += hit[:max(min(k, n - i), 0)]
        j = min(i + int(0.4 * sr), n)
        x[i:j] += 0.2 * np.sin(2 * np.pi * 60 * (t[i:j] - t[i])) * np.linspace(1, 0.3, j - i)
    f = int(0.5 * sr)
    x[-f:] *= np.linspace(1, 0, f)
    return x.astype(np.float32)


# ---- constants several test files use
PLAIN_LOOKS = {"club": {"grain": 0, "vignette": 0, "halation": {"opacity": 0}, "denoise": "", "deband": False}}
FACE_BOX = [200 / W, 150 / H, 320 / W, 330 / H]
PHOTO_FPS = 25
SHAKE = {"locked": 0.0, "mild": 0.0015, "rough": 0.006, "violent": 0.025}    # RMS frame-to-frame move, share of width


def full_range(v):
    """Limited-range luma -> 0-255."""
    return (v - 16) * 255 / 219


def _pipe(args_in, frames, args_out):
    """Grey frames (uint8 arrays) into ffmpeg: args_in describe the raw input, args_out the rest of the command."""
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", *args_in, "-i", "-", *args_out],
                         stdin=subprocess.PIPE)
    for f in frames:
        p.stdin.write(f.tobytes())
    p.stdin.close()
    return p.wait()


_X264 = ["-c:v", "libx264", "-preset", "ultrafast", "-qp", "0", "-pix_fmt", "yuv420p"]
_SILENT = ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest", "-c:a", "pcm_s16le"]


def make_shake(path, share, n=100, seed=11):
    """A band-limited texture moved by a known sub-pixel amount each frame (a Fourier shift, so the move is exact).
    `share` is the RMS size of the frame-to-frame move as a share of the width; 0 is a locked-off shot.
    Returns the positions (n, 2) in pixels (x, y)."""
    rng = np.random.default_rng(seed)
    fy, fx = np.fft.fftfreq(H)[:, None], np.fft.rfftfreq(W)[None, :]
    spec = np.fft.rfft2(rng.standard_normal((H, W))) * np.exp(-(fx ** 2 + fy ** 2) / (2 * 0.03 ** 2))
    base = np.fft.irfft2(spec, s=(H, W))
    gain = 45 / base.std()
    pos = np.zeros((n, 2))
    if share > 0:
        for k in range(1, n):                                  # a walk that is pulled back to the middle
            pos[k] = 0.8 * pos[k - 1] + rng.standard_normal(2)
        step = np.sqrt((np.diff(pos, axis=0) ** 2).sum(1).mean())
        pos *= share * W / step
    frames = (np.clip(120 + gain * np.fft.irfft2(spec * np.exp(-2j * np.pi * (fx * dx + fy * dy)), s=(H, W)), 16, 235).astype(np.uint8)
              for dx, dy in pos)
    _pipe(["-s", f"{W}x{H}", "-r", str(FPS)], frames, [*_SILENT, *_X264, path])
    return pos


class Fixtures:
    def __init__(self, work):
        self.work = work
        self._made = {}

    def _once(self, name, build):
        if name not in self._made:
            self._made[name] = build()
        return self._made[name]

    def _p(self, name):
        return os.path.join(self.work, name)

    # ---- the sources the first tests were written on
    def counter(self):
        def build():
            make_counter(self._p("count50.mov"))
            return self._p("count50.mov")
        return self._once("counter", build)

    def sync(self):
        def build():
            make_sync(self._p("sync50.mov"))
            return self._p("sync50.mov")
        return self._once("sync", build)

    def texture(self):
        def build():
            make_texture(self._p("tex50.mov"))
            return self._p("tex50.mov")
        return self._once("texture", build)

    def matte(self):
        def build():
            dark = np.full((H, W), 40, np.uint8)                        # a matte export: black at 28 of 255 ...
            dark[150:330, 200:320] = 46                                 # ... and a face only 7 levels above it
            dark[40:140, 600:800] = 200
            make_frames(self._p("matte50.mov"), [dark] * 40)
            return self._p("matte50.mov")
        return self._once("matte", build)

    def darkcut(self):
        def build():
            shots = []
            for k, (x0, lv) in enumerate(((100, 52), (420, 48), (700, 56))):
                for j in range(30):
                    f = np.full((H, W), 34, np.uint8)
                    f[120:420, x0:x0 + 220] = lv
                    f[440:460, 8 * j:8 * j + 40] = 60                   # something always moves a little
                    shots.append(f)
            make_frames(self._p("darkcut50.mov"), shots)
            return self._p("darkcut50.mov")
        return self._once("darkcut", build)

    def tone(self):
        def build():
            run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=220:d=4", "-ar", "48000", "-ac", "2", self._p("tone.wav")])
            return self._p("tone.wav")
        return self._once("tone", build)

    def photos(self):
        def build():
            rng = np.random.default_rng(7)
            tex = np.kron(rng.integers(40, 215, (135, 240)).astype(np.uint8), np.ones((8, 8), np.uint8))      # 1920x1080 texture
            land, port = self._p("land.png"), self._p("port.png")
            pt = np.full((1200, 800), 70, np.uint8)
            pt[500:700, 300:500] = 235                                                                     # a square, to see stretching
            for path_, im in ((land, tex), (port, pt)):
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{im.shape[1]}x{im.shape[0]}",
                                "-i", "-", "-frames:v", "1", path_], input=im.tobytes())
            return land, port
        return self._once("photos", build)

    def dev_edl(self):
        def build():
            cnt = self.counter()
            edl = {"out": self._p("dev.mp4"), "look": "none", "fps": FPS, "size": [W, H], "clips": [
                {"src": cnt, "in": 0.0, "out": 0.4},
                {"burst": [{"src": cnt, "in": 0.5}, {"src": cnt, "in": 1.0}, {"src": cnt, "in": 1.5}], "frames": 4, "why": "burst: test"},
                {"src": cnt, "in": 0.6, "out": 0.76, "why": "strobe: picture"}, {"black": 0.06, "why": "strobe: black"},
                {"src": cnt, "in": 0.8, "out": 0.96, "why": "strobe: picture"}, {"black": 0.06, "why": "strobe: black"},
                {"src": cnt, "in": 1.0, "out": 2.0, "why": "after"},
                {"black": 1.0, "signoff": "JOE SAW THIS", "why": "endcard: sign-off"}]}
            json.dump(edl, open(self._p("dev.json"), "w"))
            return edl, self._p("dev.json")
        return self._once("dev_edl", build)

    def rules_edl(self):
        def build():
            cnt = self.counter()
            sub = self._p("edl dir")
            os.makedirs(os.path.join(sub, "kit"), exist_ok=True)
            edl10 = {"out": "rules out.mp4", "look": "none", "fps": FPS, "size": [W, H], "sfx_dir": "kit", "clips": [
                {"src": cnt, "in": 0.0, "out": 1.2, "why": "setup"}, {"src": cnt, "in": 0.2, "out": 1.4, "why": "setup"},
                {"src": cnt, "in": 0.1, "out": 0.9, "why": "setup"}, {"black": 0.2, "why": "hole: silence before the drop"},
                {"src": cnt, "in": 0.0, "out": 1.0, "why": "drop image"}, {"src": cnt, "in": 0.5, "out": 1.4},
                {"src": cnt, "in": 0.3, "out": 1.1}, {"src": cnt, "in": 0.2, "out": 1.4, "speed": 0.5, "why": "slow: the quiet beat"},
                {"black": 1.0, "signoff": "JOE SAW THIS", "why": "endcard: sign-off"}]}
            p10 = os.path.join(sub, "edl ten.json")
            json.dump(edl10, open(p10, "w"))
            return sub, p10
        return self._once("rules_edl", build)

    # ---- sources a camera or phone really hands over (each the flash-and-click clip unless it says otherwise)
    def sync_mov(self):
        return self.sync()

    def sync_m2ts(self):
        def build():
            out = self._p("sync50.m2ts")
            run(["ffmpeg", "-v", "error", "-y", "-i", self.sync(), *_X264, "-c:a", "ac3", "-b:a", "192k", "-f", "mpegts", out])
            return out
        return self._once("sync_m2ts", build)

    def sync_vfr(self):
        def build():                                            # frames 2, 5, 8 ... are dropped; the flash (frame 100) stays
            out = self._p("syncvfr.mp4")
            run(["ffmpeg", "-v", "error", "-y", "-i", self.sync(), "-vf", "select='not(eq(mod(n,3),2))'", "-fps_mode", "vfr",
                 *_X264, "-c:a", "aac", "-b:a", "192k", out])
            return out
        return self._once("sync_vfr", build)

    def sync_rotated(self):
        def build():
            out = self._p("syncrot50.mov")
            run(["ffmpeg", "-v", "error", "-y", "-display_rotation", "90", "-i", self.sync(), "-c", "copy", out])
            return out
        return self._once("sync_rotated", build)

    def anamorphic(self):
        def build():                                            # a square on screen is 300 stored pixels wide, 400 high
            out = self._p("anam25.mov")
            f = np.full((1080, 1440), 60, np.uint8)
            f[340:740, 570:870] = 235
            _pipe(["-s", "1440x1080", "-r", "25"], [f] * 50, [*_SILENT, "-vf", "setsar=4/3", *_X264, out])
            return out
        return self._once("anamorphic", build)

    def interlaced(self):
        def build():                                            # field k (50 a second) has its bar at x = 16k
            out = self._p("inter25.mov")

            def fields():
                for k in range(100):
                    f = np.full((1080, 1920), 40, np.uint8)
                    f[:, 16 * k:16 * k + 16] = 235
                    yield f
            _pipe(["-s", "1920x1080", "-r", "50"], fields(),
                  [*_SILENT, "-vf", "interlace=scan=tff:lowpass=off", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12",
                   "-pix_fmt", "yuv420p", "-flags", "+ildct+ilme", "-x264opts", "tff=1", out])
            return out
        return self._once("interlaced", build)

    def rate_drop(self):
        def build():                                            # counter frames: 60 at 30 fps, then every second one
            out = self._p("drop30-15.mp4")

            def frames():
                for k in range(120):
                    f = np.zeros((H, W), np.uint8)
                    f[:, k * BAR:(k + 1) * BAR] = 255
                    yield f
            _pipe(["-s", f"{W}x{H}", "-r", "30"], frames(),
                  ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest", "-vf", "select='if(lt(n,60),1,not(mod(n,2)))'",
                   "-fps_mode", "vfr", *_X264, "-c:a", "aac", out])
            return out
        return self._once("rate_drop", build)

    def shake(self, kind):
        def build():
            out = self._p(f"shake-{kind}50.mov")
            return out, make_shake(out, SHAKE[kind], seed=11 + list(SHAKE).index(kind))
        return self._once("shake-" + kind, build)[0]

    def shake_truth(self, kind):
        self.shake(kind)
        return self._made["shake-" + kind][1]
