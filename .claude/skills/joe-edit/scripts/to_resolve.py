#!/usr/bin/env python3
"""to_resolve.py <edl.json> <out.edl> — write the cut as a CMX3600 EDL for DaVinci Resolve.
In Resolve: import the source clips to the Media Pool, then File > Import > Timeline > Pre-Conform EDL.
Carries cuts, order and speed notes on one video track; grade, titles, SFX and reframing are redone in Resolve."""
import json, os, subprocess, sys

def src_info(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=r_frame_rate:stream_tags=timecode:format_tags=timecode", "-of", "json", path],
                       capture_output=True, text=True)
    j = json.loads(r.stdout or "{}")
    st = (j.get("streams") or [{}])[0]
    n, d = (st.get("r_frame_rate") or "25/1").split("/")
    tc = (st.get("tags") or {}).get("timecode") or (j.get("format", {}).get("tags") or {}).get("timecode") or "00:00:00:00"
    return float(n) / float(d), tc

def frames(tc, fps):
    h, m, s, f = [int(x) for x in tc.replace(";", ":").split(":")]
    return int(round(((h * 60 + m) * 60 + s) * fps)) + f

def tc(fr, fps):
    f = int(round(fps)); fr = int(round(fr))
    return "%02d:%02d:%02d:%02d" % (fr // (f * 3600), fr // (f * 60) % 60, fr // f % 60, fr % f)

def main():
    edl = json.load(open(sys.argv[1])); fps = edl.get("fps", 25)
    out = ["TITLE: " + os.path.splitext(os.path.basename(edl["out"]))[0], "FCM: NON-DROP FRAME", ""]
    rec, cache = 3600 * fps, {}
    for i, c in enumerate(edl["clips"], 1):
        if "black" in c or "bars" in c:
            d = c.get("black", c.get("bars")) * fps
            out.append("%03d  BL       V     C        %s %s %s %s" % (i, tc(0, fps), tc(d, fps), tc(rec, fps), tc(rec + d, fps)))
            rec += d; continue
        sfps, start = cache.setdefault(c["src"], src_info(c["src"]))
        base = frames(start, sfps); sp = float(c.get("speed", 1))
        a, b = base + c["in"] * sfps, base + c["out"] * sfps
        d = (c["out"] - c["in"]) / sp * fps
        out.append("%03d  AX       V     C        %s %s %s %s" % (i, tc(a, sfps), tc(b, sfps), tc(rec, fps), tc(rec + d, fps)))
        if sp != 1:
            out.append("M2   AX       %05.1f                %s" % (sfps * sp, tc(a, sfps)))
        out.append("* FROM CLIP NAME: " + os.path.basename(c["src"]))
        rec += d
    open(sys.argv[2], "w").write("\n".join(out) + "\n")
    print(sys.argv[2], len(edl["clips"]), "events")

if __name__ == "__main__":
    main()
