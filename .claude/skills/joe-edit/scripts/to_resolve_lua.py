#!/usr/bin/env python3
"""to_resolve_lua.py <edl.json> <out.lua> — write a script that rebuilds the cut inside DaVinci Resolve (free or Studio).
Joe saves it in Resolve's Scripts/Utility folder, sets FOOTAGE at the top, and runs it from Workspace > Scripts.
It imports the clips, builds the timeline cut by cut at the film's own times, applies the look's LUT if LUT_DIR is
set, and drops markers where titles and sound effects go.

The timeline comes from `render.py --plan` (the film's frame rate, whole-frame lengths, bursts shot by shot), so
markers sit at film time. Each cut is placed at its film time; a gap (black, bars, split, grid) stays empty with a
marker saying what belongs there. A clip with a speed, ramp, freeze or reverse is laid in at normal speed, cut to
the room it has, with a marker saying how to retime it. Not run inside Resolve by the skill: check the first
timeline it builds against the rendered film."""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from to_resolve import die, load, src_info, seg_clip, retime_notes          # noqa: E402

STYLE = json.load(open(os.path.join(HERE, "..", "style.json")))


def q(s):
    """A Lua double-quoted string: no raw line break or control character may reach the file."""
    out = []
    for ch in str(s):
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 32 or ord(ch) == 127:
            out.append("\\%03d" % ord(ch))
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def main():
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print(__doc__)
        return
    if len(sys.argv) != 3:
        die("usage: to_resolve_lua.py <edl.json> <out.lua>   (-h for help)")
    tool = "to_resolve_lua.py"
    edl, plan, fps = load(sys.argv[1], tool)
    name = os.path.splitext(os.path.basename(str(plan.get("out") or edl.get("out") or "film")))[0]
    looks = dict(STYLE.get("looks", {}))
    files, rows, marks = [], [], []
    for s in plan["segments"]:
        c = seg_clip(edl, s)
        t = s["start"]
        if s["kind"] != "clip" or "src" not in s:
            if s["kind"] in ("split", "grid"):
                cells = [x for x in (c.get(s["kind"]) or []) if isinstance(x, dict)]
                marks.append((t, "Yellow", s["kind"].upper(), "%.2fs %s of %d cells here: %s" % (
                    s["dur"], s["kind"], len(cells), "; ".join("%s from %ss" % (
                        os.path.basename(str(x.get("src", "?"))), x.get("in", 0)) for x in cells))))
            else:
                marks.append((t, "Yellow", "GAP", "%.2fs %s here" % (s["dur"], "colour bars" if s["kind"] == "bars" else s["kind"])))
            continue
        f = os.path.basename(s["src"])
        sfps, _ = src_info(s["src"], tool)
        if f not in files:
            files.append(f)
        own = c if not s.get("burst") else {}
        look = own.get("look", edl.get("look", "club"))
        look = looks.get(look, {}) if isinstance(look, str) else {}
        a = round(s["in"] * sfps)
        want = max(round(s["out"] * sfps) - a, 1)                  # source frames the film uses
        room = max(round(s["dur"] * sfps), 1)                     # source frames that fit the slot at normal speed
        rows.append("  {file=%s, a=%d, b=%d, rec=%d, lut=%s}," % (
            q(f), a, a + min(want, room) - 1, round(t * fps), q(look.get("lut", "") if isinstance(look, dict) else "")))
        notes = retime_notes(c, s)
        sp = (s["out"] - s["in"]) / s["dur"] if s["dur"] else 1
        if not notes and abs(sp - 1) > 0.02:
            notes = ["retime this clip to %d%% (source %.3f-%.3f s fills %.3f s)" % (round(sp * 100), s["in"], s["out"], s["dur"])]
        for note in notes:
            marks.append((t, "Purple", "SPEED", note))
    for x in edl.get("titles") or []:
        if isinstance(x, dict) and "start" in x and "end" in x:
            marks.append((float(x["start"]), "Cyan", "TITLE", "%s (%s) until %.1fs" % (
                x.get("text", ""), x.get("pos", "center"), float(x["end"]))))
    for x in edl.get("sfx") or []:
        if isinstance(x, dict) and "at" in x:
            marks.append((float(x["at"]), "Green", "SFX", os.path.basename(str(x.get("src", "?")))))
    marks.sort(key=lambda m: m[0])
    seen, uniq = set(), []
    for m in marks:                                               # Resolve holds one marker per frame
        fr = round(m[0] * fps)
        while fr in seen:
            fr += 1
        seen.add(fr)
        uniq.append((fr, m[1], m[2], m[3]))
    lua = ["-- " + name.replace("\n", " ").replace("\r", " ") + ": built by joe-edit. Run from Workspace > Scripts inside DaVinci Resolve.",
           'local FOOTAGE = "CHANGE ME"   -- folder on this computer that holds the clips, e.g. "/Users/joe/Movies/AFTRS"',
           'local LUT_DIR = ""            -- optional: the "Cinematic And Allround LUTs" folder',
           "local FPS = %s                -- the film's frame rate: set the project's timeline frame rate to this first" % ("%.3f" % fps).rstrip("0").rstrip("."),
           "local FILES = {" + ", ".join(q(f) for f in files) + "}",
           "local CUTS = {", *rows, "}",
           "local MARKS = {", *["  {f=%d, color=%s, name=%s, note=%s}," % (m[0], q(m[1]), q(m[2]), q(m[3])) for m in uniq], "}",
           """
local sep = package.config:sub(1, 1)
local project = resolve:GetProjectManager():GetCurrentProject()
if not project then print("Open a project first"); return end
local pool = project:GetMediaPool()
local paths = {}
for _, f in ipairs(FILES) do table.insert(paths, FOOTAGE .. sep .. f) end
local imported = pool:ImportMedia(paths)
if not imported or #imported == 0 then print("No clips found in " .. FOOTAGE .. " - set FOOTAGE at the top of this script"); return end
local byName = {}
for _, item in ipairs(imported) do byName[item:GetName()] = item end
local timeline = pool:CreateEmptyTimeline(%s .. " " .. os.date("%%H%%M%%S"))
if not timeline then print("Could not create the timeline"); return end
local tfps = tonumber(timeline:GetSetting("timelineFrameRate")) or FPS
if math.abs(tfps - FPS) > 0.01 then
  print("WARNING: this timeline runs at " .. tfps .. " fps, the film at " .. FPS .. " fps. Set the project frame rate to " .. FPS .. " before running, or cuts land on other frames.")
end
local scale = tfps / FPS
local start = timeline:GetStartFrame()
resolve:OpenPage("edit")
local built = 0
for i, c in ipairs(CUTS) do
  local item = byName[c.file]
  if item then
    local added = pool:AppendToTimeline({{mediaPoolItem = item, startFrame = c.a, endFrame = c.b, trackIndex = 1, recordFrame = start + math.floor(c.rec * scale + 0.5)}})
    if added and added[1] then built = built + 1 end
    if LUT_DIR ~= "" and c.lut ~= "" and added and added[1] then
      pcall(function() added[1]:SetLUT(1, LUT_DIR .. sep .. c.lut:gsub("/", sep)) end)
    end
  else
    print("Missing clip: " .. c.file)
  end
end
for _, m in ipairs(MARKS) do timeline:AddMarker(math.floor(m.f * scale + 0.5), m.color, m.name, m.note, 1) end
print("Built " .. built .. " of " .. #CUTS .. " cuts and " .. #MARKS .. " markers")
""" % q(name)]
    try:
        open(sys.argv[2], "w").write("\n".join(lua))
    except OSError as ex:
        die(f"{tool}: cannot write {sys.argv[2]}: {ex}")
    print("%s: %d cuts, %d markers at %s fps, %.3f s" % (sys.argv[2], len(rows), len(uniq), plan["fps"], plan["total"]))


if __name__ == "__main__":
    main()
