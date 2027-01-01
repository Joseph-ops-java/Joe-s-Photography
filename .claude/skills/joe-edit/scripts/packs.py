#!/usr/bin/env python3
"""packs.py <command> — Joe's licensed asset packs (transitions, overlays, film textures, sound effects), used by
name: one member at a time is fetched out of a pack's zip by HTTP byte range and kept in a cache outside the
repository. The zip itself (1-8 GB) is never downloaded.

  packs.py index [pack ...]              read each pack's file list (a few small requests) into the cache
  packs.py find <pack> <words...>        members whose path holds every word: size, length (a sound's from its own
                                         header for the first 12 hits, else a guess marked "?"), cached or not
  packs.py get <pack> <member or words> [--height H] [--big]
                                         fetch one member into the cache (skipped when it is there); prints its path.
                                         A member over 200 MB is fetched only with --big (or JOE_PACK_BIG=1)
  packs.py probe <file | pack member>    a cached clip or sound, measured (see below); --json for one object
  packs.py kit [--drop T] [--bpm B] [--whip T] [--out dir] [--tries N]
                                         propose a sound kit from the "sfx" pack: one impact, one riser or sweep,
                                         one whoosh, one crowd or room bed, chosen by name and then by what was
                                         measured (--tries N candidates fetched per role, default 6); prints the
                                         "sfx" entries to paste into an edit list (--whip T: a whoosh under a whip)
  packs.py where                         the pack table and the cache folder in use

The pack table is the JSON file named by $JOE_PACKS, kept OUTSIDE the repository (the site is public; the packs
are licensed): {"<pack>": "<Drive file id of the zip>"} or {"<pack>": {"id": ...}}. An entry may instead give "url" (any address that
answers byte ranges) or "path" (a zip on disk). The usual pack names are transitions, overlays, textures, sfx.
Without $JOE_PACKS nothing here is an error: the commands say so and the renderer works as it did without packs.

The cache is $JOE_PACK_CACHE, or a folder named joe-packs beside the LUT pack ($JOE_LUTS), or joe-packs in the
temp folder. A cache inside a git work tree is refused. A fetch is checked against the zip's size and CRC, written
under a temporary name and moved into place, and picks up where an interrupted one stopped.

A member is named by its path inside the zip, or by words: "Film Burn 03" finds the one member whose path holds
both words. Clips come in 1080p and 4K folders: the renderer asks for the one that suits the film (--height H here).

probe on a picture: duration, size, frame rate, whether it has alpha, and what kind of plate it is:
  light-on-black (screen it), dark-on-white (multiply it), wipe (a black-and-white matte: the renderer multiplies
  it on, it does not show the next shot through it), grey (grain about mid-grey: its fine detail is added to the
  luma), green-key, alpha (its own transparency), opaque.
  For a transition it also gives the peak: the time of the brightest frame (of a matte: the darkest), `flashes`
  (the runs of frames that cover over 60% of the picture when screened), `edge` (how much of its light lies in
  the outer 8% of the frame, which a crop to another shape cuts off) and `marks` (words in its name that say it
  carries someone else's text or graphics: a poster, a slate, edge print, handwriting).
probe on a sound: length, where its peak is, how fast it arrives, its spectral centre, and hit / rise / whoosh / bed.

Nothing here was heard or watched in motion: the classes come from measurements and frames, not from ears or eyes.
"""
import io, json, math, os, re, subprocess, sys, tempfile, time, zipfile, zlib
import urllib.error, urllib.request

ENV_TABLE, ENV_CACHE = "JOE_PACKS", "JOE_PACK_CACHE"
DRIVE = "https://drive.usercontent.google.com/download?id={id}&export=download&confirm=t"
SKIP = re.compile(r"(^|/)(__MACOSX/|\.DS_Store$|\._)")
VIDEO = (".mp4", ".mov", ".m4v", ".webm", ".mkv")
IMAGE = (".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff")
AUDIO = (".wav", ".mp3", ".aif", ".aiff", ".flac", ".m4a", ".ogg")
RES_DIRS = ("1080p", "4k", "square", "story", "vertical")
TRIES = 5
BIG_MB = 200            # a member over this is fetched only when asked for by name with --big / JOE_PACK_BIG=1
# Words in a member's path that say the plate carries text or graphics that are not Joe's: (word, what it is)
MARKS = (("poster", "poster graphics and the pack maker's words"), ("35mm", "a slate or frame print (DIRECTOR / CAMERA / DATE)"),
         ("date", "a date or slate print"), ("director", "a slate print"), ("analog frames", "film edge print (stock names and numbers)"),
         ("doodle", "handwriting and doodles"), ("signs", "signs and symbols"), ("cinemarkers", "leader marks and numbers"),
         ("granular", "numbers and graphics"), ("brush", "brush marks and lettering"), ("chromatic rush", "neon handwriting"),
         ("cyber strokes", "scribbled handwriting"), ("vhs", "camcorder screen text (REC, AUTO, a clock)"),
         ("viewfinder", "viewfinder marks and text"), ("crt", "screen graphics"), ("graphic film details", "printed film marks"),
         ("ink", "ink marks and lettering"))
NOTED = []


class PackError(Exception):
    pass


def note_once(text):
    """One clear line, once a process, when a pack feature is asked for and cannot be had."""
    if text not in NOTED:
        NOTED.append(text)
        return True
    return False


def in_work_tree(path):
    """The top of the git work tree a path lies in (the path need not exist yet), or None."""
    d = os.path.abspath(path)
    while not os.path.isdir(d) and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    d = os.path.realpath(d)
    while True:
        if os.path.exists(os.path.join(d, ".git")):
            return d
        if os.path.dirname(d) == d:
            return None
        d = os.path.dirname(d)


def table():
    """The pack table {name: {"id" | "url" | "path": ...}}, or None when $JOE_PACKS is not set or not readable."""
    f = os.environ.get(ENV_TABLE, "")
    if not f:
        return None
    try:
        raw = json.load(open(f, encoding="utf-8"))
    except (OSError, ValueError) as ex:
        raise PackError(f"${ENV_TABLE} ({f}) cannot be read as JSON: {ex}")
    if not isinstance(raw, dict):
        raise PackError(f"${ENV_TABLE} ({f}) must be an object: {{\"<pack>\": {{\"id\": \"<Drive file id>\"}}}}")
    out = {}
    for k, v in raw.items():
        if k.startswith("_"):
            continue
        v = {"id": v} if isinstance(v, str) else v
        if not isinstance(v, dict) or not any(isinstance(v.get(x), str) and v[x] for x in ("id", "url", "path")):
            # one bad entry does not take the good packs down with it: it is left out and said once
            if note_once(f"bad table entry {k}"):
                print(f"packs: ${ENV_TABLE}: pack \"{k}\" needs \"id\" (a Drive file id, as text), \"url\" or \"path\": "
                      "this entry is left out, the other packs work", file=sys.stderr)
            continue
        if v.get("path") and not os.path.isabs(v["path"]):
            v = dict(v, path=os.path.join(os.path.dirname(os.path.abspath(f)), v["path"]))
        out[k] = v
    return out


def available():
    """True when a pack table is set. Never raises: a broken table reads as none (the commands say why)."""
    try:
        return bool(table())
    except PackError:
        return False


def cache_dir(make=True):
    """The cache folder. Refused inside a git work tree: licensed files never go near the public site."""
    d = os.environ.get(ENV_CACHE, "")
    if not d:
        luts = os.environ.get("JOE_LUTS", "").rstrip("/")
        d = os.path.join(os.path.dirname(luts), "joe-packs") if luts and os.path.isdir(luts) \
            else os.path.join(tempfile.gettempdir(), "joe-packs")
    d = os.path.abspath(d)
    top = in_work_tree(d)
    if top:
        raise PackError(f"the pack cache {d} is inside the repository at {top}. The packs are licensed and the site is "
                        f"public: set ${ENV_CACHE} to a folder outside it")
    if make:
        os.makedirs(d, exist_ok=True)
    return d


# ---------------------------------------------------------------- reading a zip by byte range
class Ranged(io.RawIOBase):
    """A remote (or local) file read by byte range, enough of a file object for zipfile to list a zip's directory.
    Every read is one request; a network error is tried again with a growing wait."""

    def __init__(self, spec):
        super().__init__()
        self.spec, self.pos, self.requests, self.bytes = spec, 0, 0, 0
        self.local = spec.get("path")
        self.url = spec.get("url") or (DRIVE.format(id=spec["id"]) if spec.get("id") else None)
        if self.local:
            if not os.path.isfile(self.local):
                raise PackError(f"pack file not found: {self.local}")
            self.size = os.path.getsize(self.local)
        else:
            self.size = self._total()

    def _open(self, a, b):
        q = urllib.request.Request(self.url, headers={"Range": f"bytes={a}-{b}", "User-Agent": "packs/1"})
        r = urllib.request.urlopen(q, timeout=120)
        if r.status != 206:                                # the whole file would follow: never take it
            r.close()
            raise PackError("the server does not answer byte ranges for this pack (is the file shared as "
                            "'Anyone with the link'?)")
        return r

    def _retry(self, fn):
        wait = 1.0
        for k in range(TRIES):
            try:
                return fn()
            except PackError:
                raise
            except (urllib.error.URLError, OSError, TimeoutError, ConnectionError) as ex:
                if isinstance(ex, urllib.error.HTTPError) and ex.code in (401, 403, 404):
                    raise PackError(f"the pack cannot be read (HTTP {ex.code}): is it shared as 'Anyone with the link'?")
                if k == TRIES - 1:
                    raise PackError(f"network error after {TRIES} tries: {ex}")
                time.sleep(wait)
                wait = min(wait * 2, 20)

    def _total(self):
        def go():
            r = self._open(0, 0)
            try:
                return int(r.headers.get("Content-Range", "").split("/")[1])
            except (IndexError, ValueError):
                raise PackError("the server gave no size for this pack")
            finally:
                r.read()
                r.close()
        self.requests += 1
        return self._retry(go)

    def fetch(self, a, b):
        """Bytes a..b inclusive."""
        if b < a:
            return b""
        self.requests += 1
        if self.local:
            with open(self.local, "rb") as f:
                f.seek(a)
                d = f.read(b - a + 1)
        else:
            def go():
                r = self._open(a, b)
                try:
                    return r.read()
                finally:
                    r.close()
            d = self._retry(go)
        if len(d) != b - a + 1:
            raise PackError(f"asked for {b - a + 1} bytes, got {len(d)}")
        self.bytes += len(d)
        return d

    def stream(self, a, b, out, chunk=1 << 20, fail_after=None):
        """Bytes a..b into the open file `out`, in pieces; a broken connection carries on from where it stopped.
        fail_after (tests): raise after that many bytes, as a dropped connection would."""
        got, wait, tries = 0, 1.0, 0
        while a + got <= b:
            try:
                self.requests += 1
                if self.local:
                    with open(self.local, "rb") as f:
                        f.seek(a + got)
                        left = b - a - got + 1
                        while left > 0:
                            d = f.read(min(chunk, left))
                            if not d:
                                raise PackError("the pack file ends early")
                            out.write(d)
                            got += len(d)
                            left -= len(d)
                            self.bytes += len(d)
                            if fail_after is not None and got >= fail_after:
                                raise ConnectionError("dropped (test)")
                else:
                    r = self._open(a + got, b)
                    try:
                        while True:
                            d = r.read(chunk)
                            if not d:
                                break
                            out.write(d)
                            got += len(d)
                            self.bytes += len(d)
                    finally:
                        r.close()
                    if a + got <= b:
                        raise ConnectionError("the connection closed early")
                tries, wait = 0, 1.0
            except PackError:
                raise
            except (urllib.error.URLError, OSError, TimeoutError, ConnectionError) as ex:
                out.flush()
                if fail_after is not None:
                    raise
                tries += 1
                if tries >= TRIES:
                    raise PackError(f"network error after {TRIES} tries: {ex}")
                time.sleep(wait)
                wait = min(wait * 2, 20)
        return got

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, o, w=0):
        self.pos = o if w == 0 else self.pos + o if w == 1 else self.size + o
        return self.pos

    def read(self, n=-1):
        if n < 0:
            n = self.size - self.pos
        if n == 0 or self.pos >= self.size:
            return b""
        d = self.fetch(self.pos, min(self.pos + n, self.size) - 1)
        self.pos += len(d)
        return d

    def readinto(self, b):
        d = self.read(len(b))
        b[:len(d)] = d
        return len(d)


def spec_of(pack):
    t = table()
    if not t:
        raise PackError(f"${ENV_TABLE} is not set: no pack table. Set it to the JSON file that names the packs "
                        "(kept outside the repository)")
    if pack not in t:
        raise PackError(f"no pack \"{pack}\" in ${ENV_TABLE} (it has: {', '.join(sorted(t))})")
    return t[pack]


def index_path(pack):
    return os.path.join(cache_dir(), re.sub(r"[^A-Za-z0-9._-]", "_", pack), "index.json")


def build_index(pack, quiet=False):
    """Read the zip's directory (a few requests at its end) and keep it: every member's size, CRC and place."""
    spec = spec_of(pack)
    raw = Ranged(spec)
    try:
        z = zipfile.ZipFile(io.BufferedReader(raw, 1 << 20))
    except zipfile.BadZipFile as ex:
        raise PackError(f"pack \"{pack}\" is not a zip that can be read: {ex}")
    mem = []
    for i in z.infolist():
        if i.is_dir() or SKIP.search(i.filename):
            continue
        if i.flag_bits & 1 or i.compress_type not in (0, 8):
            continue                                       # encrypted, or a method this reader does not undo
        mem.append({"name": i.filename, "size": i.file_size, "csize": i.compress_size, "crc": i.CRC,
                    "off": i.header_offset, "method": i.compress_type})
    mem.sort(key=lambda m: m["name"].lower())
    idx = {"pack": pack, "zip_size": raw.size, "made": time.strftime("%Y-%m-%d %H:%M"), "members": mem}
    f = index_path(pack)
    os.makedirs(os.path.dirname(f), exist_ok=True)
    tmp = f + f".{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as o:
        json.dump(idx, o)
    os.replace(tmp, f)
    if not quiet:
        print(f"{pack}: {len(mem)} members listed ({raw.requests} requests, {raw.bytes / 1e6:.1f} MB read of "
              f"{raw.size / 1e9:.2f} GB)")
    return idx


_IDX = {}


def index(pack, refresh=False):
    """The cached listing of one pack, built on first use."""
    if pack in _IDX and not refresh:
        return _IDX[pack]
    f = index_path(pack)
    idx = None
    if not refresh and os.path.isfile(f):
        try:
            idx = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            idx = None
    if idx is None:
        idx = build_index(pack, quiet=True)
    _IDX[pack] = idx
    return idx


def kind_of(name):
    e = os.path.splitext(name)[1].lower()
    return "video" if e in VIDEO else "image" if e in IMAGE else "audio" if e in AUDIO else "other"


def length_class(m):
    """A guess from the size alone (nothing is fetched): sounds as 48 kHz 24-bit stereo, pictures by megabytes."""
    k = kind_of(m["name"])
    if k == "audio":
        # the length is known only from the file's own header (m["brate"], read by wav_rate); without it the guess
        # of 48 kHz 24-bit stereo is twice too long for a 96 kHz file, so it is marked as a guess
        s = m["size"] / float(m.get("brate") or 288000.0)
        return (f"{s:.2f}s " if m.get("brate") else f"~{s:.1f}s? ") + ("short" if s < 1.5 else "medium" if s < 6 else "long" if s < 20 else "bed")
    if k == "video":
        mb = m["size"] / 1e6
        return "small" if mb < 3 else "medium" if mb < 25 else "large"
    return k


def wav_rate(pack, m, raw=None):
    """Bytes a second of a .wav member, read from its own header (the member's first kilobyte, one or two small
    requests) and kept in the index; None when it is no wav or cannot be read. 96 kHz 24-bit files are twice the
    48 kHz guess."""
    if m.get("brate") or not m["name"].lower().endswith(".wav"):
        return m.get("brate")
    try:
        raw = raw or Ranged(spec_of(pack))
        head = raw.fetch(m["off"], min(m["off"] + 29, raw.size - 1))
        if head[:4] != b"PK\x03\x04":
            return None
        start = m["off"] + 30 + int.from_bytes(head[26:28], "little") + int.from_bytes(head[28:30], "little")
        d = raw.fetch(start, min(start + min(m["csize"], 4096) - 1, raw.size - 1))
        if m["method"] == 8:
            d = zlib.decompressobj(-15).decompress(d, 4096)
        i = d.find(b"fmt ")
        if d[:4] != b"RIFF" or i < 0 or len(d) < i + 20:
            return None
        br = int.from_bytes(d[i + 16:i + 20], "little")
        if br <= 0:
            return None
        m["brate"] = br
        f = index_path(pack)
        tmp = f + f".{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as o:
            json.dump(_IDX.get(pack) or index(pack), o)
        os.replace(tmp, f)
        return br
    except (PackError, OSError, zlib.error, ValueError):
        return None


def marks(name):
    """What a member's path says it carries that is not Joe's (text, a trademark, handwriting), as a list of
    phrases; [] when its name says nothing. By name only: nobody read every plate."""
    low = " ".join(re.sub(r"[^a-z0-9]+", " ", name.lower()).split())
    out = []
    for w, what in MARKS:
        if re.search(r"(?<![a-z0-9])" + re.escape(w), low) and what not in out:
            out.append(what)
    return out


def lumw(fr, ped):
    """1 where a frame's lit part is white, less where it is coloured: its luma over its brightest channel."""
    import numpy as np
    c = np.clip((fr[..., :3] - ped) / np.maximum(1 - ped, 1e-3), 0, 1)
    return (c @ np.array([0.2126, 0.7152, 0.0722], np.float32)) / np.maximum(c.max(-1), 1e-3)


def words_of(text):
    return [w for w in re.split(r"[\s/]+", text.lower()) if w]


def res_of(name):
    """The resolution folder a member sits in ("1080p", "4k", ...), or None."""
    for part in name.lower().split("/")[:-1]:
        if part.strip() in RES_DIRS:
            return part.strip()
    return None


def find(pack, text, kinds=None):
    """Members whose path holds every word of `text` (a path with slashes counts as its words)."""
    ws = words_of(text)
    out = []
    for m in index(pack)["members"]:
        low = m["name"].lower()
        if all(w in low for w in ws) and (not kinds or kind_of(m["name"]) in kinds):
            out.append(m)
    return out


def norm_stem(name):
    """A member's name as it is compared: no folder, no extension, no "4K" / "1080p" mark, one case, single spaces."""
    st = os.path.splitext(os.path.basename(name))[0].lower()
    st = re.sub(r"(?<![a-z0-9])(4k|1080p|uhd)(?![a-z0-9])", " ", st)
    st = re.sub(r"[-=]*>", " > ", st)                       # "Brush X -->" and "4K Brush X->" are one clip, "Brush X" another
    return " ".join(re.sub(r"[^a-z0-9#+>]+", " ", st).split())


def resolve(pack, name, height=None, kinds=None):
    """The one member a name means. An exact path wins; else every word must be in the path, and a member whose
    own name is exactly those words wins over longer names. Of the copies of one clip in the resolution folders
    the one for the film is taken: 4K for a film over 1080 lines, else 1080p (the 4K copies are named "4K ...").
    Still more than one is an error that lists them."""
    mem = index(pack)["members"]
    c = [m for m in mem if m["name"] == name or m["name"].split("/", 1)[-1] == name]
    if len(c) == 1:
        return c[0]
    c = find(pack, name, kinds)
    c = [m for m in c if kind_of(m["name"]) != "other"] or c
    if not c:
        raise PackError(f"pack \"{pack}\" has no member matching \"{name}\" (try: packs.py find {pack} <words>)")
    ext = os.path.splitext(name)[1].lower()
    want_stem = norm_stem(name if ext in VIDEO + IMAGE + AUDIO else name + ".x")
    same = [m for m in c if norm_stem(m["name"]) == want_stem]
    c = same or c
    # the other resolution's copy of the same clip, even when its name is punctuated differently ("Brush X -->"
    # beside "4K Brush X->"): without this a film over 1080 lines silently took the 1080p file
    for m in list(c):
        for t in twins(pack, m):
            if t not in c and (not kinds or kind_of(t["name"]) in kinds):
                c.append(t)
    if len(c) > 1:                                         # the same clip in several resolution folders
        want = "4k" if height and height > 1080 else "1080p"
        flat = [m for m in c if res_of(m["name"]) in (None, "1080p", "4k")] or c
        c = [m for m in flat if res_of(m["name"]) == want] or [m for m in flat if res_of(m["name"]) in ("1080p", "4k")] or flat
    if len(c) > 1 and len({(os.path.dirname(m["name"]), norm_stem(m["name"])) for m in c}) == 1:
        c = [m for m in c if os.path.splitext(m["name"])[1].lower() == ext] or sorted(
            c, key=lambda m: (os.path.splitext(m["name"])[1].lower() != ".mp4", m["name"]))[:1]
    if len(c) > 1:
        raise PackError(f"\"{name}\" means {len(c)} members of pack \"{pack}\": " + "; ".join(m["name"] for m in c[:6])
                        + (" ..." if len(c) > 6 else "") + ". Add a word or give the whole path")
    return c[0]


def family_of(name):
    """(folder above the resolution folder, compared name): what the copies of one clip share."""
    parts = name.split("/")
    d = [p for p in parts[:-1] if p.strip().lower() not in RES_DIRS]
    return ("/".join(d).lower(), norm_stem(name))


def twins(pack, m):
    """The copies of member m in the other resolution folders (same family folder, same compared name)."""
    if res_of(m["name"]) is None:
        return []
    fam = family_of(m["name"])
    return [t for t in index(pack)["members"] if t is not m and t["name"] != m["name"] and res_of(t["name"]) is not None
            and kind_of(t["name"]) == kind_of(m["name"]) and family_of(t["name"]) == fam]


def local_path(pack, m):
    parts = [p for p in m["name"].split("/") if p not in ("", ".", "..")]
    return os.path.join(cache_dir(), re.sub(r"[^A-Za-z0-9._-]", "_", pack), "files", *parts)


def crc_file(path):
    c = 0
    with open(path, "rb") as f:
        while True:
            d = f.read(1 << 20)
            if not d:
                return c & 0xFFFFFFFF
            c = zlib.crc32(d, c)


def get(pack, name, height=None, kinds=None, quiet=True, _fail_after=None, big=None):
    """Fetch one member into the cache and return its path. Cached and whole: nothing is requested. The packed
    bytes go to <file>.z.part (an interrupted fetch carries on from its length), are unpacked to a temporary
    name, checked against the zip's size and CRC, and only then moved onto the name."""
    m = resolve(pack, name, height, kinds)
    dst = local_path(pack, m)
    if os.path.isfile(dst) and os.path.getsize(dst) == m["size"]:
        return dst
    top = in_work_tree(dst)
    if top:
        raise PackError(f"refusing to write a licensed pack file inside the repository at {top}")
    if big is None:
        big = os.environ.get("JOE_PACK_BIG", "") not in ("", "0")
    if m["size"] > BIG_MB * 1e6 and not big:
        small = [t for t in twins(pack, m) if t["size"] <= BIG_MB * 1e6]
        raise PackError(f"{m['name']} is {m['size'] / 1e6:.0f} MB (over {BIG_MB} MB): not fetched unasked. Fetch it on purpose with "
                        f"packs.py get {pack} \"{m['name'].split('/', 1)[-1]}\" --big (or JOE_PACK_BIG=1)"
                        + (f", or name the smaller copy: \"{small[0]['name'].split('/', 1)[-1]}\" ({small[0]['size'] / 1e6:.0f} MB)" if small else ""))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    raw = Ranged(spec_of(pack))
    if raw.size != index(pack).get("zip_size"):            # the zip was replaced: its directory is stale
        _IDX.pop(pack, None)
        m = resolve(pack, name, height, kinds) if index(pack, refresh=True) else m
    head = raw.fetch(m["off"], m["off"] + 29)
    if head[:4] != b"PK\x03\x04":
        raise PackError(f"{m['name']}: the zip has no file header where its directory says (rebuild with: packs.py index {pack})")
    start = m["off"] + 30 + int.from_bytes(head[26:28], "little") + int.from_bytes(head[28:30], "little")
    part = dst + ".z.part"
    have = os.path.getsize(part) if os.path.isfile(part) else 0
    if have > m["csize"]:
        have = 0
    with open(part, "ab" if have else "wb") as o:
        if have < m["csize"]:
            raw.stream(start + have, start + m["csize"] - 1, o, fail_after=_fail_after)
    tmp = dst + f".{os.getpid()}.tmp"
    crc, n = 0, 0
    try:
        with open(part, "rb") as i, open(tmp, "wb") as o:
            dz = zlib.decompressobj(-15) if m["method"] == 8 else None
            while True:
                d = i.read(1 << 20)
                if not d:
                    break
                d = dz.decompress(d) if dz else d
                crc = zlib.crc32(d, crc)
                n += len(d)
                o.write(d)
            if dz:
                d = dz.flush()
                crc = zlib.crc32(d, crc)
                n += len(d)
                o.write(d)
        if n != m["size"] or (crc & 0xFFFFFFFF) != m["crc"]:
            os.remove(part)                                # bad bytes are not kept to be resumed from
            raise PackError(f"{m['name']}: fetched {n} bytes (expected {m['size']}), CRC "
                            f"{'matches' if (crc & 0xFFFFFFFF) == m['crc'] else 'differs'}: thrown away, run it again")
        os.replace(tmp, dst)
        os.remove(part)
    except (zlib.error, OSError) as ex:
        if os.path.isfile(part) and isinstance(ex, zlib.error):
            os.remove(part)
        raise PackError(f"{m['name']}: could not be unpacked ({ex})")
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    if not quiet:
        print(f"fetched {m['name']} ({m['size'] / 1e6:.1f} MB, {raw.requests} requests)", file=sys.stderr)
    return dst


# ---------------------------------------------------------------- measuring what was fetched
def _run(cmd):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)


def ffprobe(path):
    r = _run(["ffprobe", "-v", "error", "-show_entries",
              "stream=codec_type,codec_name,width,height,pix_fmt,r_frame_rate,avg_frame_rate,nb_frames,duration,sample_rate,channels:"
              "format=duration", "-of", "json", path])
    try:
        return json.loads(r.stdout.decode("utf-8", "replace"))
    except ValueError:
        return {}


def _rate(s):
    try:
        a, b = (s or "0/1").split("/")
        return float(a) / float(b) if float(b) else 0.0
    except (ValueError, ZeroDivisionError):
        return 0.0


def probe_picture(path, n=48):
    """What kind of plate a clip or image is. Read on up to `n` frames spread over it, at 96x54."""
    import numpy as np
    info = ffprobe(path)
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    if not v:
        raise PackError(f"{path}: no picture in it")
    still = os.path.splitext(path)[1].lower() in IMAGE
    dur = 0.0 if still else float(v.get("duration") or info.get("format", {}).get("duration") or 0)
    fps = 0.0 if still else (_rate(v.get("avg_frame_rate")) or _rate(v.get("r_frame_rate")))
    pf = v.get("pix_fmt") or ""
    has_a = bool(re.match(r"(yuva|gbrap|rgba|bgra|argb|abgr|ya\d|pal8)", pf)) or pf in ("ya8", "ya16le", "ya16be")
    W, H = 96, 54
    # a short clip (a transition) is read frame by frame, so its peak is a frame of its own; a long one is sampled
    every = dur > 0 and fps > 0 and dur * fps <= 400
    step = "" if (every or dur <= 0) else f"fps={max(n / dur, 0.5):.4f},"
    r = _run(["ffmpeg", "-v", "error", "-nostdin", "-i", path, "-vf", f"{step}scale={W}:{H}:flags=area,format=rgba",
              "-fps_mode", "passthrough", "-frames:v", str(400 if every else n + 8), "-f", "rawvideo", "-"])
    fr = np.frombuffer(r.stdout[:len(r.stdout) // (W * H * 4) * W * H * 4], np.uint8).reshape(-1, H, W, 4).astype(np.float32) / 255
    if not len(fr):
        raise PackError(f"{path}: no frame could be read")
    y = fr[..., 0] * 0.2126 + fr[..., 1] * 0.7152 + fr[..., 2] * 0.0722
    a = fr[..., 3]
    mean = y.reshape(len(y), -1).mean(1)
    lo = np.percentile(y.reshape(len(y), -1), 5, axis=1)
    hi = np.percentile(y.reshape(len(y), -1), 95, axis=1)
    sat = (fr[..., :3].max(-1) - fr[..., :3].min(-1)).reshape(len(y), -1).mean(1)
    mid = ((y > 0.2) & (y < 0.8)).reshape(len(y), -1).mean(1)
    t = (np.arange(len(y)) + 0.5) * (1 / fps if every else dur / len(y)) if dur > 0 else np.zeros(len(y))
    uses_a = has_a and float(a.min()) < 0.98
    green = ((fr[..., 1] > 0.6) & (fr[..., 0] < 0.45) & (fr[..., 2] < 0.3)).reshape(len(y), -1).mean(1)
    out = {"file": path, "kind": "image" if still else "video", "duration": round(dur, 3), "width": int(v.get("width") or 0),
           "height": int(v.get("height") or 0), "fps": round(fps, 3), "pix_fmt": pf, "alpha": bool(uses_a),
           "mean": round(float(mean.mean()), 4), "black": round(float(np.percentile(y, 2)), 4),
           "white": round(float(np.percentile(y, 98)), 4), "colour": round(float(sat.mean()), 4),
           # the plate's own black, per channel: a screen takes it off first, so a plate whose black is a dark
           # red or a lifted grey does not wash the whole picture
           "black_rgb": [round(min(float(np.percentile(fr[..., c], 2)), 0.5), 4) for c in range(3)]}
    e0, e1 = float(mean[:max(len(mean) // 12, 1)].mean()), float(mean[-max(len(mean) // 12, 1):].mean())
    if uses_a:
        cov = a.reshape(len(a), -1).mean(1)
        plate, k = "alpha", int(np.argmax(cov))
        out["cover"] = round(float(cov.max()), 3)
        out["alpha_ends"] = [round(float(cov[0]), 3), round(float(cov[-1]), 3)]
    elif float(np.percentile(green, 75)) > 0.2:             # a green screen: the green is keyed out
        plate, k = "green-key", int(np.argmin(green))
    elif not still and float(np.median(mean)) < 0.15 and max(e0, e1) < 0.3:
        # its median frame is dark: light on black, whatever one frame does (white scrapes on black with one mostly
        # white frame were classed a matte and multiplied: the shot went black under them)
        plate, k = "light-on-black", int(np.argmax(mean))
    elif not still and ((e0 < 0.12 and e1 > 0.88) or (e0 > 0.88 and e1 < 0.12)) and float(mid.mean()) < 0.35:
        plate = "wipe"
        out["to"] = "white" if e1 > e0 else "black"
        k = int(np.argmin(np.abs(mean - 0.5)))
    elif not still and float(mid.mean()) < 0.12 and float(sat.mean()) < 0.05 and float(mean.max()) > 0.85 and float(mean.min()) < 0.6:
        plate = "wipe"                                     # a black-and-white matte that does not run end to end
        out["to"] = "white" if e1 > e0 else "black"
        k = int(np.argmin(mean))
    elif float(np.median(hi)) > 0.93 and float(np.median(mean)) > 0.6:
        plate, k = "dark-on-white", int(np.argmin(mean))
    elif float(np.percentile(lo, 25)) < 0.07 and float(np.median(mean)) < 0.45 and (still or min(e0, e1) < 0.2 or float(np.median(mean)) < 0.25):
        plate, k = "light-on-black", int(np.argmax(mean))
    elif 0.3 < float(mean.min()) and float(mean.max()) < 0.8 and float(np.median(hi - lo)) < 0.35 and float(sat.mean()) < 0.1:
        plate, k = "grey", int(np.argmax(np.abs(mean - np.median(mean))))
    else:
        plate, k = "opaque", int(np.argmax(mean))
    out["plate"] = plate
    # Screened, how much of the picture each frame covers (its brightest channel over the plate's own black):
    # a frame over 60% is a flash to the eye whatever the plate is called; `flashes` are the runs of such frames
    ped = np.array(out["black_rgb"], np.float32)
    lit = np.clip((fr[..., :3] - ped) / np.maximum(1 - ped, 1e-3), 0, 1).max(-1) * (a if uses_a else 1.0)
    cover = lit.reshape(len(y), -1).mean(1)
    out["cover_max"] = round(float(cover.max()), 3)
    out["cover_median"] = round(float(np.median(cover)), 3)
    # the light that lies over the WHOLE frame: the plate's 10th percentile on its median frame. Screened, that
    # much is added to the picture's blacks everywhere (a veil); a plate that stays at an edge or is thin has none
    out["veil"] = round(float(np.median(np.percentile((lit * lumw(fr, ped)).reshape(len(y), -1), 10, axis=1))), 4)
    runs, j = [], 0
    while j < len(cover):
        if cover[j] > 0.6:
            j1 = j
            while j1 + 1 < len(cover) and cover[j1 + 1] > 0.6:
                j1 += 1
            runs.append([round(float(t[j]), 3), round(float(t[j1]), 3), round(float(cover[j:j1 + 1].max()), 3)])
            j = j1 + 1
        else:
            j += 1
    out["flashes"] = runs[:24]
    # how much of what the plate draws lies in the outer 8% of the frame (left and right, then top and bottom): a crop
    # to another shape cuts that off. Frames, viewfinders, corner text and split masks live there; a leak does not care
    mark = (a if uses_a else (1 - y) if plate == "dark-on-white" else lit).mean(0)
    tot = float(mark.sum()) or 1e-9
    ex, ey = max(int(round(W * 0.08)), 1), max(int(round(H * 0.08)), 1)
    out["edge"] = [round(float(mark[:, :ex].sum() + mark[:, -ex:].sum()) / tot, 3), round(float(mark[:ey].sum() + mark[-ey:].sum()) / tot, 3)]
    out["marks"] = marks(path)
    if plate == "grey" and not still:                      # how strong its grain is: fine detail at full size, in levels of 255
        c = _run(["ffmpeg", "-v", "error", "-nostdin", "-i", path, "-vf", "crop=256:256,format=gray", "-frames:v", "4", "-f", "rawvideo", "-"])
        g = np.frombuffer(c.stdout[:len(c.stdout) // 65536 * 65536], np.uint8).reshape(-1, 256, 256).astype(np.float32)
        if len(g):
            m = sum(g[:, 1 + dy:255 + dy, 1 + dx:255 + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1)) / 9
            out["grain_levels"] = round(float((g[:, 1:255, 1:255] - m).std()), 2)
    if not still:
        lit = np.where(np.abs(mean - (e0 if plate != "wipe" else mean[0])) > 0.1 * max(float(np.abs(mean - e0).max()), 1e-6))[0]
        out["peak"] = round(float(t[k]), 3)
        out["peak_level"] = round(float(mean[k]), 3)
        out["ends"] = [round(e0, 3), round(e1, 3)]
        out["active"] = [round(float(t[lit[0]] - dur / len(y) / 2), 3), round(float(t[lit[-1]] + dur / len(y) / 2), 3)] if len(lit) else [0.0, round(dur, 3)]
    return out


def read_sound(path, sr=48000):
    import numpy as np
    r = _run(["ffmpeg", "-v", "error", "-nostdin", "-i", path, "-vn", "-ac", "2", "-ar", str(sr), "-f", "f32le", "-"])
    return np.frombuffer(r.stdout[:len(r.stdout) // 8 * 8], np.float32).reshape(-1, 2)


def probe_sound(path):
    """Length, peak time, arrival, spectral centre and a class, by the renderer's own rule for a hit (half the
    peak inside 0.15 s of the file's start)."""
    import numpy as np
    sr = 48000
    x = read_sound(path, sr)
    if len(x) < 64:
        raise PackError(f"{path}: no sound could be read")
    env = np.abs(x).max(1)
    pk = float(env.max())
    if pk <= 0:
        return {"file": path, "kind": "audio", "duration": round(len(x) / sr, 3), "class": "silent"}
    dur = len(x) / sr
    on = int(np.argmax(env > 0.5 * pk))
    first = int(np.argmax(env > 0.05 * pk))
    k = min(int(0.05 * sr), len(env))
    cs = np.concatenate([[0.0], np.cumsum(np.square(env, dtype=np.float64))])
    rms = np.sqrt((cs[k:] - cs[:-k]) / k)
    loud = int(np.argmax(rms)) + k // 2
    end = len(env) - int(np.argmax(env[::-1] > 0.05 * pk))
    w = min(int(0.5 * sr), len(x))
    a0 = max(min(loud - w // 2, len(x) - w), 0)
    seg = x[a0:a0 + w].mean(1) * np.hanning(w)
    sp = np.abs(np.fft.rfft(seg)) ** 2
    fq = np.fft.rfftfreq(w, 1 / sr)
    centre = float((sp * fq).sum() / max(sp.sum(), 1e-20))
    above = float(sp[fq >= 400].sum() / max(sp.sum(), 1e-20))
    wa = min(int(0.15 * sr), len(x) - on)                  # the attack: the 0.15 s the renderer levels a hit by
    att = 0.0
    if wa > 256:
        spa = np.abs(np.fft.rfft(x[on:on + wa].mean(1) * np.hanning(wa))) ** 2
        fa = np.fft.rfftfreq(wa, 1 / sr)
        att = float(spa[fa >= 400].sum() / max(spa.sum(), 1e-20))
    mono = x.mean(1)
    body = float(np.sqrt(np.mean(np.square(mono)))) or 1e-9
    crest = 20 * math.log10(pk / body)
    rel = loud / len(env)
    k1 = int(sr)                                           # a bed keeps going: its quietest second is near its loudest
    sec = np.sqrt((cs[k1:] - cs[:-k1]) / k1) if len(env) > 2 * k1 else np.zeros(1)
    steady = dur >= 8 and float(sec.min()) > 0.25 * float(sec.max()) and (end - first) / len(env) > 0.8
    if steady:
        cls = "bed"
    elif on < 0.15 * sr:
        cls = "hit"
    elif rel > 0.7:
        cls = "rise"
    elif dur <= 2.5 and 0.2 <= rel <= 0.8:
        cls = "whoosh"
    else:
        cls = "swell" if rel > 0.45 else "fall"
    return {"file": path, "kind": "audio", "duration": round(dur, 3), "peak": round(loud / sr, 3),
            "half_peak_at": round(on / sr, 3), "starts": round(first / sr, 3), "ends": round(end / sr, 3),
            "peak_db": round(20 * math.log10(pk), 1), "centre_hz": round(centre), "above_400": round(above, 3),
            "attack_above_400": round(att, 3), "crest_db": round(crest, 1), "class": cls}


def probe(path, fresh=False):
    """Measurements of a cached file, kept beside it as <file>.probe.json (when that folder can be written)."""
    side = path + ".probe.json"
    st = os.stat(path)
    if not fresh and os.path.isfile(side):
        try:
            d = json.load(open(side, encoding="utf-8"))
            if d.get("_size") == st.st_size and d.get("_v") == 9:
                return d
        except (OSError, ValueError):
            pass
    d = probe_sound(path) if kind_of(path) == "audio" else probe_picture(path)
    d["_size"], d["_v"] = st.st_size, 9
    try:
        if not in_work_tree(side):
            with open(side + ".tmp", "w", encoding="utf-8") as o:
                json.dump(d, o)
            os.replace(side + ".tmp", side)
    except OSError:
        pass
    return d


# ---------------------------------------------------------------- a sound kit for a film
ROLES = {
    # role: (name words any of, words never, classes wanted, seconds lo-hi, megabytes at most)
    "impact": (("impact", "hit", "boom", "slam"), ("reverse", "riser", "whoosh", "long"), ("hit",), (0.3, 6.0), 6.0),
    "riser": (("riser", "rise", "sweep", "build", "uplifter"), ("down", "impact", "fall"), ("rise", "swell"), (1.0, 8.0), 9.0),
    "whoosh": (("whoosh", "swish", "swipe", "slide"), ("long", "impact"), ("whoosh", "swell", "hit", "fall"), (0.2, 2.5), 4.0),
    "bed": (("crowd", "bar", "club", "party", "restaurant", "cafe", "pub", "room tone", "walla", "chatter", "people"),
            ("traffic", "rain", "forest", "scream", "applause", "cheer", "stadium", "children", "kids", "laugh"), ("bed",), (8.0, 600.0), 40.0),
}


def kit(drop=None, bpm=None, tries=6, pack="sfx", say=print):
    """Choose one sound per role from the pack: candidates by name (smallest first, `tries` of them fetched and
    measured for each role), then by measurement. impact: the fastest arrival with the most of its first 0.15 s
    above 400 Hz (what a phone plays). riser: peaks in its last fifth, nearest two bars long when bpm is given (else 2-4 s).
    whoosh: under 1.5 s with its peak near the middle. bed: the steadiest (lowest crest) crowd or room.
    Returns {role: {"name", "file", probe...}}. Chosen by numbers: nobody listened."""
    want_rise = (8 * 60.0 / bpm) if bpm else 3.0
    out = {}
    for role, (words, never, classes, (lo, hi), mb) in ROLES.items():
        cand = []
        for m in index(pack)["members"]:
            low = m["name"].lower()
            if kind_of(m["name"]) != "audio" or m["size"] > mb * 1e6:
                continue
            base = os.path.basename(low)
            if any(re.search(r"(?<![a-z])" + re.escape(w), low) for w in words) and not any(w in base for w in never):
                sec = m["size"] / 288000.0
                if lo * 0.5 <= sec <= hi * 2:
                    named = sum(w in base for w in words) * 2 + sum(w in low for w in words)
                    cand.append((-named, abs(sec - (want_rise if role == "riser" else 1.2 if role == "impact" else 0.7 if role == "whoosh" else 30)), m))
        cand.sort(key=lambda c: (c[0], c[1], c[2]["name"]))
        best = None
        for _, _, m in cand[:tries]:
            try:
                p = probe(get(pack, m["name"]))
            except PackError as ex:
                say(f"  {role}: {m['name']}: {ex}")
                continue
            if p.get("class") == "silent" or not lo <= p["duration"] <= hi:
                continue
            fit = p["class"] in classes
            if role == "impact":
                score = (fit, p.get("attack_above_400", 0) - p["half_peak_at"] * 2)
            elif role == "riser":
                score = (fit, p["peak"] / p["duration"] - abs(p["duration"] - want_rise) / max(want_rise, 1) * 0.5)
            elif role == "whoosh":
                score = (p["duration"] <= 1.5, -abs(p["peak"] / p["duration"] - 0.5))
            else:
                score = (fit, -p["crest_db"])
            if best is None or score > best[0]:
                best = (score, m, p)
        if best:
            out[role] = dict(best[2], name=best[1]["name"].split("/", 1)[-1], fits=bool(best[0][0]))
        else:
            say(f"  {role}: nothing suitable among {len(cand[:tries])} tried of {len(cand)} named candidates")
    return out


def kit_entries(k, drop, whip=None):
    """The "sfx" entries for a kit around a drop at `drop` seconds (and a whoosh under a whip at `whip`)."""
    ent = []
    if "riser" in k:
        ent.append({"pack": "sfx", "name": k["riser"]["name"], "hit": round(drop, 3), "gain": 0.7, "why": "riser: its peak lands on the drop"})
    if "impact" in k:
        ent.append({"pack": "sfx", "name": k["impact"]["name"], "hit": round(drop, 3), "gain": 0.7, "why": "impact on the drop"})
    if "whoosh" in k and whip is not None:
        ent.append({"pack": "sfx", "name": k["whoosh"]["name"], "hit": round(whip, 3), "gain": 0.6, "why": "whoosh under the whip"})
    return ent


# ---------------------------------------------------------------- command line
def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2
    cmd, args = argv[0], argv[1:]
    opt = {}
    for flag in ("--height", "--drop", "--bpm", "--out", "--tries", "--whip"):   # (--big and --json take no value)
        if flag in args:
            i = args.index(flag)
            if i + 1 >= len(args):
                print(f"packs.py: {flag} needs a value", file=sys.stderr)
                return 2
            opt[flag] = args[i + 1]
            del args[i:i + 2]
    as_json, big = "--json" in args, ("--big" in args) or None
    args = [a for a in args if a not in ("--json", "--big")]
    try:
        t = table()
        if cmd == "where":
            print(f"pack table (${ENV_TABLE}): " + (os.environ.get(ENV_TABLE) if t else "not set"))
            print("packs: " + (", ".join(sorted(t)) if t else "none"))
            print("cache: " + cache_dir(make=False))
            return 0
        if cmd == "probe" and args and os.path.isfile(args[0]):
            d = probe(args[0], fresh=True)
        elif not t:
            print(f"packs.py: ${ENV_TABLE} is not set, so there are no packs to {cmd}. The renderer works without them "
                  "(synthesised sound kit, its own flash and grain). To use the packs, point it at the JSON file "
                  "that names them (kept outside the repository)")
            return 0
        elif cmd == "index":
            for p in (args or sorted(t)):
                build_index(p)
            return 0
        elif cmd == "find":
            if len(args) < 1:
                print("usage: packs.py find <pack> <words...>", file=sys.stderr)
                return 2
            hits = find(args[0], " ".join(args[1:]))
            raw = None
            for m in [h for h in hits if kind_of(h["name"]) == "audio" and not h.get("brate")][:12]:
                try:                                       # a sound's real length, from its own header
                    raw = raw or Ranged(spec_of(args[0]))
                except PackError:
                    break
                wav_rate(args[0], m, raw)
            for m in hits:
                have = os.path.isfile(local_path(args[0], m))
                print(f"{m['size'] / 1e6:8.2f} MB  {length_class(m):16s} {'cached ' if have else '       '}{m['name']}")
            print(f"{len(hits)} member(s)", file=sys.stderr)
            return 0 if hits else 1
        elif cmd == "get":
            if len(args) < 2:
                print("usage: packs.py get <pack> <member or words> [--height H]", file=sys.stderr)
                return 2
            print(get(args[0], " ".join(args[1:]), int(opt["--height"]) if "--height" in opt else None, quiet=False, big=big))
            return 0
        elif cmd == "probe":
            if len(args) < 2:
                print("usage: packs.py probe <file> | <pack> <member or words>", file=sys.stderr)
                return 2
            d = probe(get(args[0], " ".join(args[1:]), int(opt["--height"]) if "--height" in opt else None, big=big))
        elif cmd == "kit":
            drop = float(opt["--drop"]) if "--drop" in opt else None
            k = kit(drop, float(opt["--bpm"]) if "--bpm" in opt else None, int(opt.get("--tries", 6)))
            if as_json:
                print(json.dumps(k, indent=1))
                return 0
            for role, p in k.items():
                print(f"{role:7s} {p['name']}\n        {p['duration']:.2f}s  class {p['class']}"
                      + ("" if p["fits"] else " (NOT the class wanted: the best of what was tried)")
                      + f"  peak at {p['peak']:.2f}s  half peak at {p['half_peak_at']:.3f}s  centre {p['centre_hz']} Hz  "
                      f"{p['above_400'] * 100:.0f}% above 400 Hz"
                      + (f" ({p.get('attack_above_400', 0) * 100:.0f}% in its attack)" if role == "impact" else ""))
            if "--out" in opt:
                top = in_work_tree(opt["--out"])
                if top:
                    raise PackError(f"refusing to write pack sounds inside the repository at {top}")
                os.makedirs(opt["--out"], exist_ok=True)
                import shutil
                for role, p in k.items():
                    shutil.copyfile(p["file"], os.path.join(opt["--out"], role + ".wav"))
                print(f"kit written to {opt['--out']} (impact.wav there serves \"sfx_dir\")")
            if "bed" in k:
                print(f'a bed is not placed for you: as "ambience": {{"src": "{k["bed"]["file"]}", "gain": 0.25}} it runs under the whole film')
            if drop is not None:
                print('"sfx": ' + json.dumps(kit_entries(k, drop, float(opt["--whip"]) if "--whip" in opt else None), indent=1))
            else:
                print("give --drop T (and --whip T) for the \"sfx\" entries to paste")
            print("Chosen by name and by measurement. Nobody has listened to any of it.")
            return 0
        else:
            print(f"packs.py: unknown command \"{cmd}\" (index, find, get, probe, kit, where)", file=sys.stderr)
            return 2
        if as_json:
            print(json.dumps(d, indent=1))
        else:
            for k_, v in d.items():
                if not k_.startswith("_"):
                    print(f"{k_:13s} {v}")
        return 0
    except PackError as ex:
        print(f"packs.py: {ex}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    try:                                                 # "packs.py -h | head": the reader left; no traceback
        code = main(sys.argv[1:])
        sys.stdout.flush()
    except BrokenPipeError:
        import os as _os
        _os.dup2(_os.open(_os.devnull, _os.O_WRONLY), sys.stdout.fileno())
        code = 0
    sys.exit(code)
