#!/usr/bin/env python3
"""to_resolve_lua.py <edl.json> <out.lua> — write a script that rebuilds the cut inside DaVinci Resolve (free or Studio).
Joe saves it in Resolve's Scripts/Utility folder, sets FOOTAGE at the top, and runs it from Workspace > Scripts.
It imports the clips, builds the timeline cut by cut, applies the look's LUT if LUT_DIR is set, and drops
markers where titles and sound effects go. Gaps (black/bars) and speed changes are left as markers."""
import json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
STYLE = json.load(open(os.path.join(HERE, "..", "style.json")))

def fps_of(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=r_frame_rate", "-of", "csv=p=0", path], capture_output=True, text=True)
    n, d = r.stdout.strip().split("/")
    return float(n) / float(d)

def q(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'

def main():
    edl = json.load(open(sys.argv[1]))
    name = os.path.splitext(os.path.basename(edl["out"]))[0]
    files, rows, marks, t, cache = [], [], [], 0.0, {}
    for c in edl["clips"]:
        if "src" not in c:
            d = c.get("black", c.get("bars")); marks.append((t, "Yellow", "GAP", "%.2fs %s here" % (d, "black" if "black" in c else "colour bars")))
            continue
        f = os.path.basename(c["src"]); fps = cache.setdefault(c["src"], fps_of(c["src"]))
        if f not in files:
            files.append(f)
        look = STYLE["looks"].get(c.get("look", edl.get("look", "club")), {})
        rows.append("  {file=%s, a=%d, b=%d, lut=%s}," % (q(f), round(c["in"] * fps), round(c["out"] * fps) - 1, q(look.get("lut", ""))))
        sp = float(c.get("speed", 1))
        if sp != 1:
            marks.append((t, "Purple", "SPEED", "retime this clip to %d%%" % round(sp * 100)))
        t += (c["out"] - c["in"]) / sp
    for x in edl.get("titles", []):
        marks.append((x["start"], "Cyan", "TITLE", "%s (%s) until %.1fs" % (x["text"], x.get("pos", "center"), x["end"])))
    for x in edl.get("sfx", []):
        marks.append((x["at"], "Green", "SFX", os.path.basename(x["src"])))
    lua = ["-- " + name + ": built by joe-edit. Run from Workspace > Scripts inside DaVinci Resolve.",
           'local FOOTAGE = "CHANGE ME"   -- folder on this computer that holds the clips, e.g. "/Users/joe/Movies/AFTRS"',
           'local LUT_DIR = ""            -- optional: the "Cinematic And Allround LUTs" folder',
           "local FILES = {" + ", ".join(q(f) for f in files) + "}",
           "local CUTS = {", *rows, "}",
           "local MARKS = {", *["  {t=%.3f, color=%s, name=%s, note=%s}," % (m[0], q(m[1]), q(m[2]), q(m[3])) for m in marks], "}",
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
resolve:OpenPage("edit")
for i, c in ipairs(CUTS) do
  local item = byName[c.file]
  if item then
    local added = pool:AppendToTimeline({{mediaPoolItem = item, startFrame = c.a, endFrame = c.b}})
    if LUT_DIR ~= "" and c.lut ~= "" and added and added[1] then
      pcall(function() added[1]:SetLUT(1, LUT_DIR .. sep .. c.lut:gsub("/", sep)) end)
    end
  else
    print("Missing clip: " .. c.file)
  end
end
local fps = tonumber(timeline:GetSetting("timelineFrameRate")) or 25
for _, m in ipairs(MARKS) do timeline:AddMarker(math.floor(m.t * fps + 0.5), m.color, m.name, m.note, 1) end
print("Built " .. #CUTS .. " cuts and " .. #MARKS .. " markers")
""" % q(name)]
    open(sys.argv[2], "w").write("\n".join(lua))
    print(sys.argv[2], len(rows), "cuts", len(marks), "markers")

if __name__ == "__main__":
    main()
