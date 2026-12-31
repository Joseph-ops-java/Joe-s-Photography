#!/usr/bin/env python3
"""render.py <edl.json> — build a film from an edit decision list with ffmpeg.

EDL:
{ "out": "film/name.mp4", "format": "native"(default)|"wide"|"reel", "look": "club"|"room"|"street"|"none", "lufs": -14,
  "music": {"src": "track.mp3", "start": 0, "gain": 1.0},
  "clips": [ {"src": "a.mov", "in": 3.2, "out": 5.0,          # seconds in the source
              "speed": 1.0, "nat": 0.0,                        # nat = natural-sound level 0..1
              "fit": "cover"|"pillar", "look": "<override>", "fx": "bw"|"flash"|null,
              "focus": 0.5},                                   # 0..1 horizontal crop centre for 9:16
             {"black": 1.5}, {"bars": 0.4} ],                  # black gap / colour-bars break
  "sfx": [ {"src": "sfx/whoosh.wav", "at": 14.5, "gain": 0.8} ],   # "at" = seconds on the final timeline
  "titles": [ {"text": "AFTRS", "start": 0, "end": 12, "pos": "left"|"right"|"center"|"sub"} ],
  "font": "/path/to/Bold.ttf" }
"""
import json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
STYLE = json.load(open(os.path.join(HERE, "..", "style.json")))
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

def run(args):
    r = subprocess.run(["ffmpeg", "-v", "error", "-y"] + args, capture_output=True, text=True)
    if r.returncode:
        sys.exit("ffmpeg failed:\n" + r.stderr[-2000:])

def has_audio(src):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                        "stream=index", "-of", "csv=p=0", src], capture_output=True, text=True)
    return bool(r.stdout.strip())

def esc(t):
    return t.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\u2019").replace("%", "\\%")

def main():
    edl = json.load(open(sys.argv[1]))
    tmp = tempfile.mkdtemp(prefix="joe-edit-")
    fmt = STYLE["delivery"][edl.get("format", "native")]
    if "size" in fmt:
        w, h = edl.get("size", fmt["size"]); fps = edl.get("fps", fmt["fps"])
    else:   # native: follow the first real clip, clamped to 1080p-1440p
        first = next(c["src"] for c in edl["clips"] if "src" in c)
        pr = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                             "stream=width,height,r_frame_rate:stream_side_data=rotation", "-of", "json", first],
                            capture_output=True, text=True)
        st = json.loads(pr.stdout)["streams"][0]
        sw, sh = st["width"], st["height"]
        if abs(int((st.get("side_data_list") or [{}])[0].get("rotation", 0))) in (90, 270):
            sw, sh = sh, sw
        short = min(max(min(sw, sh), fmt["min_height"]), fmt["max_height"])
        k = short / min(sw, sh)
        w, h = edl.get("size", [int(round(sw * k / 2)) * 2, int(round(sh * k / 2)) * 2])
        n, dd = st["r_frame_rate"].split("/")
        fps = edl.get("fps", round(float(n) / float(dd), 3))
        fps = int(fps) if float(fps).is_integer() else fps
    lutdir = os.environ.get(STYLE["luts"]["dir_env"], "")

    def grade(name):
        k = STYLE["looks"].get(name or "none", {})
        if not k:
            return ""
        f = f",hqdn3d=2:1.5:3:3,curves=all='{k['curves']}'"
        lut = os.path.join(lutdir, k["lut"])
        if lutdir and os.path.exists(lut):
            safe = os.path.join(tmp, name + ".cube")
            if not os.path.exists(safe):
                open(safe, "w").write(open(lut).read())
            f += f",split[ga][gb];[gb]lut3d='{safe}'[gc];[ga][gc]blend=all_mode=normal:all_opacity={k['strength']}"
        else:
            print(f"warning: LUT for look '{name}' not found (set ${STYLE['luts']['dir_env']}); curves only", file=sys.stderr)
        return f + f",eq=saturation={k['saturation']},unsharp=5:5:0.5"

    mid = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "12", "-pix_fmt", "yuv420p", "-r", str(fps),
           "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2"]
    enc = ["-c:v", "libx264", "-preset", "slow", "-profile:v", "high", "-crf", str(fmt["crf"]),
           "-maxrate", fmt["maxrate"], "-bufsize", "24M", "-pix_fmt", "yuv420p", "-r", str(fps),
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
           "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2"]
    parts, total = [], 0.0
    for i, c in enumerate(edl["clips"]):
        p = os.path.join(tmp, f"{i:03d}.mp4")
        if "black" in c or "bars" in c:
            d = c.get("black", c.get("bars"))
            src = f"color=black:s={w}x{h}:r={fps}" if "black" in c else f"smptebars=s={w}x{h}:r={fps}"
            run(["-f", "lavfi", "-t", str(d), "-i", src, "-f", "lavfi", "-t", str(d),
                 "-i", "anullsrc=r=48000:cl=stereo", "-shortest"] + mid + [p])
        else:
            sp = float(c.get("speed", 1)); d = (c["out"] - c["in"]) / sp
            fit = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2"
                   if c.get("fit") == "pillar" else
                   f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}:(iw-{w})*{c.get('focus', 0.5)}:(ih-{h})/2")
            fx = {"bw": ",hue=s=0,eq=contrast=1.15", "flash": ",eq=brightness=0.35:saturation=1.4"}.get(c.get("fx"), "")
            vf = f"setpts=PTS/{sp},{fit},fps={fps},setsar=1{grade(c.get('look', edl.get('look', 'club')))}{fx}"
            nat = float(c.get("nat", 0))
            ins = ["-ss", str(c["in"]), "-t", str(c["out"] - c["in"]), "-i", c["src"]]
            if nat > 0 and has_audio(c["src"]) and 0.5 <= sp <= 2:
                run(ins + ["-filter_complex", f"[0:v]{vf}[v]", "-map", "[v]", "-map", "0:a",
                           "-af", f"atempo={sp},volume={nat}", "-t", str(d)] + mid + [p])
            else:
                run(ins + ["-f", "lavfi", "-t", str(d), "-i", "anullsrc=r=48000:cl=stereo",
                           "-filter_complex", f"[0:v]{vf}[v]", "-map", "[v]", "-map", "1:a", "-t", str(d)] + mid + [p])
        parts.append(p); total += d
    lst = os.path.join(tmp, "list.txt")
    open(lst, "w").write("".join(f"file '{p}'\n" for p in parts))
    cut = os.path.join(tmp, "cut.mp4")
    run(["-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", cut])

    font = edl.get("font", FONT); col = STYLE["titles"]["main"]["color"].replace("#", "0x")
    pos = {"left": ("w*0.025", "(h-text_h)/2", h // 14, col), "right": ("w*0.975-text_w", "(h-text_h)/2", h // 14, col),
           "center": ("(w-text_w)/2", "(h-text_h)/2", h // 9, col),
           "sub": ("(w-text_w)/2", "h*0.80", max(w, h) // 36, "white")}
    if h > w:   # 9:16: stack name/date in the safe middle band
        s9 = w // 5
        pos.update(left=("(w-text_w)/2", "h*0.38", s9, col), right=("(w-text_w)/2", f"h*0.38+{int(s9 * 0.95)}", s9, col),
                   center=("(w-text_w)/2", "(h-text_h)/2", w // 7, col))
    import textwrap
    draws = []
    for t in edl.get("titles", []):
        x, y, size, colr = pos[t.get("pos", "center")]
        lines = textwrap.wrap(t["text"], int(w / (size * 0.56))) if t.get("pos") == "sub" else [t["text"]]
        for n, line in enumerate(lines):
            draws.append("drawtext=fontfile='{}':text='{}':x={}:y={}+{}:fontsize={}:fontcolor={}:borderw=2:"
                         "bordercolor=black@0.35:alpha='max(0,min(1,min((t-{s})/0.18,({e}-t)/0.18)))':enable='between(t,{s},{e})'".format(
                             font, esc(line), x, y, int(n * size * 1.25), size, colr, s=t["start"], e=t["end"]))
    vf = ",".join(draws) or "null"
    lufs = edl.get("lufs", STYLE["delivery"]["lufs"])
    out = edl["out"]; os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    m = edl.get("music")
    ins, chains, labels = ["-i", cut], [], ["[0:a]"]
    if m:
        fade = max(total - 0.6, 0)
        ins += ["-ss", str(m.get("start", 0)), "-i", m["src"]]
        chains.append(f"[1:a]volume={m.get('gain', 1)},afade=t=out:st={fade}:d=0.6[m]"); labels.append("[m]")
    for x in edl.get("sfx", []):
        k = ins.count("-i")
        ins += ["-i", x["src"]]
        chains.append(f"[{k}:a]volume={x.get('gain', 1)},adelay={int(x['at'] * 1000)}:all=1[s{k}]"); labels.append(f"[s{k}]")
    silent = len(labels) == 1 and not any(float(c.get("nat", 0)) > 0 for c in edl["clips"])
    norm = "anull" if silent else f"loudnorm=I={lufs}:TP=-1:LRA=7"   # loudnorm fails on pure silence
    chains.append(f"{''.join(labels)}amix=inputs={len(labels)}:duration=first:normalize=0,{norm}[a]")
    run(ins + ["-filter_complex", f"[0:v]{vf}[v];" + ";".join(chains), "-map", "[v]", "-map", "[a]",
               "-t", str(total), "-movflags", "+faststart"] + enc + [out])
    print(f"{out}  {total:.2f}s  {len(parts)} clips")

if __name__ == "__main__":
    main()
