"""test_review.py — review.py's page (part 7 of the self-test).

review.py builds its page from that edit with and without --sections / --rules (rules_check.py --json)
"""
from common import *
from fixtures import *

PART = 7


def test(ctx):
    work, env, check = ctx.work, ctx.env, ctx.check
    edl, dev = ctx.fx.dev_edl()
    # ---- 7. review page with and without sections and rules
    path, err = render(edl, "dev", work, env)
    if not path:
        check(False, "review: test film renders", err)
    else:
        sec = os.path.join(work, "sec.json")
        json.dump({"sections": [{"start": 0, "end": 0.4, "label": "build", "energy": 0.4, "shot_s": [1, 2]},
                                {"start": 0.4, "end": 3.0, "label": "groove", "energy": 0.9, "shot_s": [0.5, 1.5]}],
                   "drops": [0.4]}, open(sec, "w"))
        rj = os.path.join(work, "rules.json")
        r = run([sys.executable, os.path.join(HERE, "rules_check.py"), dev, "--sections", sec, "--json"], text=True)
        open(rj, "w").write(r.stdout)
        check(r.returncode in (0, 1) and r.stdout.startswith("{"), "review: rules_check.py --json runs", (r.stderr or "")[-200:])
        full, plain = os.path.join(work, "full.html"), os.path.join(work, "plain.html")
        a = run([sys.executable, os.path.join(HERE, "review.py"), dev, edl["out"], full, "--sections", sec, "--rules", rj], text=True)
        b = run([sys.executable, os.path.join(HERE, "review.py"), dev, edl["out"], plain], text=True)
        hf = open(full, encoding="utf-8").read() if os.path.exists(full) else ""
        hp = open(plain, encoding="utf-8").read() if os.path.exists(plain) else ""
        check(a.returncode == 0 and 'id="tbr"' in hf and 'class="clip sg"' in hf and 'class="dp"' in hf and hf.count('data-k="c"') == 10,
              "review: page with --sections and --rules (10 cuts, song track, drop marker, rules tab)", (a.stderr or "")[-300:])
        check(b.returncode == 0 and 'id="tbr"' not in hp and 'class="clip sg"' not in hp and hp.count('data-k="c"') == 10,
              "review: page without them", (b.stderr or "")[-300:])
