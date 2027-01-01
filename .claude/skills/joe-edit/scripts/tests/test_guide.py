"""test_guide.py — guide track; caption word files (part 12 of the self-test).

"guide": true leaves the music out (qc.py --guide passes, plain qc.py fails on loudness);
captions read an utterances-only transcript and a hand-typed word list
"""
from common import *
from fixtures import *

PART = 12


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    cnt = ctx.fx.counter()
    # ---- 12. guide track left out; caption word files
    tone = ctx.fx.tone()
    edl12 = {"out": os.path.join(work, "guide.mp4"), "look": "none", "fps": FPS, "size": [W, H],
             "music": {"src": tone, "guide": True}, "clips": [{"src": cnt, "in": 0, "out": 2}]}
    path, err = render(edl12, "guide", work, env)
    if not path:
        check(False, "sound: guide film renders", err)
    else:
        qc = os.path.join(HERE, "qc.py")
        a = run([sys.executable, qc, edl12["out"], "--draft", "--guide"], text=True)
        b = run([sys.executable, qc, edl12["out"], "--draft"], text=True)
        check(a.returncode == 0 and "guide track left out" in a.stdout and b.returncode == 1 and "FAIL  loudness" in b.stdout,
              "sound: \"guide\": true leaves the music out; qc.py --guide passes, plain qc.py fails", (a.stdout + b.stdout)[-300:])
    sys.path.insert(0, HERE)
    import captions as cp
    try:
        u = cp.load_words({"utterances": [{"words": [{"text": "hi", "start": 1200, "end": 1500}, {"text": "you", "start": 1600, "end": 1900}]}],
                           "audio_duration": 4})
        h_ = cp.load_words([{"text": "hi", "start": 1.2, "end": 1.5}])
        ok = len(u) == 2 and abs(u[0]["start"] - 1.2) < 1e-6 and abs(h_[0]["start"] - 1.2) < 1e-6
        try:
            cp.load_words({"text": "x"})
            ok = False
        except ValueError:
            pass
        check(ok, "captions: utterances-only and hand-typed word files are read; a file without words is refused")
    except (ValueError, KeyError, TypeError) as ex:
        check(False, "captions: utterances-only and hand-typed word files are read", str(ex))
