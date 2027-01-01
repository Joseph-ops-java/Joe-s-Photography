#!/usr/bin/env python3
"""selftest.py [--only name[,name]] [--part N] [--list] [--keep] — regression tests for the skill's scripts on synthetic
footage (no LUT pack, no real clips needed).

The tests live in scripts/tests/, one file per area: tests/test_<name>.py. This script finds every such file, runs
its `test(ctx)` and counts the PASS / FAIL lines. Nothing is listed here by hand: a new file is picked up by its name.

  selftest.py                  everything (three to four minutes). Exit 0 = all passed.
  selftest.py --list           the test files, in the order they run, with what each covers
  selftest.py --only docs      one file (tests/test_docs.py: the documents against the code, seconds)
  selftest.py --only core,sound    several
  selftest.py --part 16        the file whose PART is 16 (the numbers the single-file self-test used: 1-18)
  selftest.py --keep           leave the work folder (printed) for inspection; a failed run keeps it anyway

Run it after any change to a script, and `--only docs` after editing a document.

Adding a check: open the test file of your area (tests/test_core.py shows the shape), and inside `test(ctx)` call
`check(ok, "what is tested", "detail")`. Shared synthetic sources are in tests/fixtures.py (ctx.fx), the helpers that
render and read films back in tests/common.py. All temp files go in ctx.work, which sits under TMPDIR and is removed
at the end. A file that cannot be loaded, or that stops half way, is one FAIL and the other files still run."""
import glob, importlib, os, shutil, sys, tempfile, traceback
try:
    import numpy as np          # noqa: F401  (every test file needs it; say so once, here)
except ImportError:
    sys.exit("selftest.py: needs numpy (python3 -m pip install numpy)")

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.join(HERE, "tests")
BASELINE = 133           # checks in the single-file self-test this layout replaced: a full run must not run fewer


def need_ffmpeg(tool):
    """Stop with one plain line when ffmpeg or ffprobe is not installed."""
    miss = [x for x in ("ffmpeg", "ffprobe") if not shutil.which(x)]
    if miss:
        sys.exit(f"{tool}: {' and '.join(miss)} not found on PATH. Install ffmpeg (apt-get install ffmpeg, or "
                 "brew install ffmpeg); every script in this skill needs it")


def discover():
    """[(order, name, path)] for every tests/test_<name>.py, in running order: the files of the old numbered parts
    first (by PART), then the rest by name, then any with a higher ORDER (the documents, last)."""
    import re
    found = []
    for path in sorted(glob.glob(os.path.join(TESTS, "test_*.py"))):
        name = os.path.basename(path)[5:-3]
        head = open(path, encoding="utf-8").read()
        m = re.search(r"^ORDER = (\d+)", head, re.M) or re.search(r"^PART = (\d+)", head, re.M)
        part = re.search(r"^PART = (\d+)", head, re.M)
        found.append((int(m.group(1)) if m else 500, name, path, int(part.group(1)) if part else None, head))
    return sorted(found, key=lambda f: (f[0], f[1]))


def main():
    args = sys.argv[1:]
    if any(a in ("-h", "--help") for a in args):
        print(__doc__)
        return 0
    found = discover()
    if "--list" in args:
        for _, name, path, part, head in found:
            first = (head.split('"""')[1].strip().split("\n")[0] if '"""' in head else "")
            print(f"{name:<12} {'part ' + str(part) if part else '':<8} {first.split(' — ', 1)[-1]}")
        return 0
    only, label = None, ""
    for flag in ("--only", "--part"):
        if flag in args:
            val = args[args.index(flag) + 1:][:1]
            if not val:
                sys.exit(f"selftest.py: {flag} needs a value (selftest.py --list shows them)")
            want = val[0].split(",")
            only = [f for f in found if (f[1] in want if flag == "--only" else str(f[3]) in want)]
            miss = sorted(set(want) - {f[1] if flag == "--only" else str(f[3]) for f in only})
            if miss:
                sys.exit(f"selftest.py: no test file for {flag} {', '.join(miss)}. There are: "
                         + ", ".join(f[1] + (f" ({f[3]})" if f[3] else "") for f in found))
            label = f" (part {val[0]} only)" if flag == "--part" else f" (only {val[0]})"
    keep = "--keep" in args
    need_ffmpeg("selftest.py")
    sys.path.insert(0, TESTS)
    import common
    import fixtures
    work = tempfile.mkdtemp(prefix="joe-selftest-")
    if not keep:                                         # also after a crash or Ctrl-C; a failed run says where it is kept
        import atexit
        atexit.register(lambda: None if common.KEPT else shutil.rmtree(work, ignore_errors=True))
    env = dict(os.environ, JOE_CACHE=os.path.join(work, "cache"), TMPDIR=work)
    fails, count = [], [0]

    def check(ok, what, detail=""):
        count[0] += 1
        print(("PASS  " if ok else "FAIL  ") + what + (("  " + detail) if detail else ""), flush=True)
        if not ok:
            fails.append(what)

    ctx = common.Ctx(work, env, check, fixtures.Fixtures(work))
    ran = 0
    for _, name, path, part, _head in (only if only is not None else found):
        rel = "tests/" + os.path.basename(path)
        try:
            mod = importlib.import_module("test_" + name)
        except Exception:                                # a file someone is half way through editing: one FAIL, go on
            check(False, f"{rel} loads", traceback.format_exc(limit=-1).strip().split("\n")[-1])
            continue
        if not callable(getattr(mod, "test", None)):
            check(False, f"{rel} defines test(ctx)")
            continue
        ran += 1
        try:
            mod.test(ctx)
        except Exception:
            tb = traceback.extract_tb(sys.exc_info()[2])
            at = next((f"line {t.lineno}" for t in reversed(tb) if os.path.basename(t.filename) == os.path.basename(path)), "")
            check(False, f"{rel} runs to its end", f"{at}: {traceback.format_exc(limit=0).strip().split(chr(10))[-1]}")
    if only is None:
        check(count[0] >= BASELINE, f"selftest: at least the {BASELINE} checks of the single-file self-test ran", f"{count[0]} ran")
    if keep or fails:
        common.KEPT.append(1)
        print("work folder kept: " + work)
    else:
        shutil.rmtree(work, ignore_errors=True)
    print(f"selftest{label}: " + ("all passed" if not fails else f"{len(fails)} FAILED") + f" ({count[0]} checks in {ran} files)")
    return 1 if fails else 0


if __name__ == "__main__":
    try:                                                 # "<script> -h | head": the reader left; no traceback
        code = main()
        sys.stdout.flush()
    except BrokenPipeError:
        import os as _os
        _os.dup2(_os.open(_os.devnull, _os.O_WRONLY), sys.stdout.fileno())
        code = 0
    sys.exit(code)
