#!/usr/bin/env python3
"""to_resolve_lua.py <edl.json> <out.lua> — write a script that rebuilds the cut inside DaVinci Resolve (free or Studio).
Joe saves it in Resolve's Scripts/Utility folder, sets FOOTAGE at the top, and runs it from Workspace > Scripts.
It imports the clips, builds the timeline cut by cut at the film's own times, applies the look's LUT if LUT_DIR is
set, and drops markers where titles, sound effects (with the part of the file each plays), the ambience bed, the
music's filter, mutes and tape stop, transitions, clip effects, insets and pack items (by name) go. It prints, and
writes as comments at the top of the script, what is NOT carried.

The timeline comes from `render.py --plan` (the film's frame rate, whole-frame lengths, bursts shot by shot), so
markers sit at film time. Each cut is placed at its film time; a gap (black, bars, split, grid) stays empty with a
marker saying what belongs there. A clip with a speed, ramp, freeze or reverse is laid in at normal speed, cut to
the room it has, with a marker saying how to retime it. A clip whose own sound is not in the film (`nat` 0 or
absent) is laid in as picture only (`mediaType = 1`), so its camera sound does not land on A1. The music goes on
audio track 1, each sound effect on audio track 2 (its "in"/"out" of the file kept) and the ambience bed on
track 3 at their film times, when the files are in FOOTAGE too (a pack sound has no file of its own: marker only); each
is tried inside `pcall`, and one that fails is printed and left as its marker. The last line printed is a BUILD
CHECK: how many clips sit on the frame the film has them on. Not run inside Resolve by the skill: untested there,
so check the first timeline it builds against the rendered film."""
import json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from to_resolve import die, load, src_info, seg_clip, retime_notes, extras, NOT_CARRIED          # noqa: E402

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
        try:
            nat = float(own.get("nat", 0) or 0)
        except (TypeError, ValueError):
            nat = 0.0
        rows.append("  {file=%s, a=%d, b=%d, rec=%d, lut=%s, pic=%s}," % (
            q(f), a, a + min(want, room) - 1, round(t * fps), q(look.get("lut", "") if isinstance(look, dict) else ""),
            "false" if nat > 0 else "true"))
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
    # sound effects (with their in/out), ambience, the music's devices, transitions, clip effects, insets, pack items
    marks += extras(edl, plan)
    # sound: music on A1, effects on A2, by frames of the file at the timeline rate (Resolve conforms audio to it)
    audio = []
    m_ = edl.get("music")
    if isinstance(m_, dict) and m_.get("src") and not m_.get("guide"):
        at, st = float(m_.get("at", 0) or 0), float(m_.get("start", 0) or 0)
        audio.append((os.path.basename(str(m_["src"])), round(st * fps), round((st + max(plan["total"] - at, 0)) * fps) - 1, round(at * fps), 1))
    for x in edl.get("sfx") or []:                                 # a pack sound has no file here: it stays a marker
        if isinstance(x, dict) and "at" in x and x.get("src"):
            a0 = round(float(x.get("in", 0) or 0) * fps)
            b0 = round(float(x["out"]) * fps) - 1 if "out" in x else -1
            if "in" in x and "out" not in x:                     # from "in" to the end of the file: its length is needed
                try:
                    import subprocess
                    d_ = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(x["src"])],
                                              capture_output=True, text=True).stdout.strip() or 0)
                    b0 = round(d_ * fps) - 1 if d_ > 0 else -1
                except (OSError, ValueError):
                    b0 = -1
            audio.append((os.path.basename(str(x["src"])), a0 if b0 >= 0 else 0, b0, round(float(x["at"]) * fps), 2))
    ab_ = edl.get("ambience")
    if isinstance(ab_, dict) and ab_.get("src"):                  # the venue bed on a track of its own
        a_in, a_at = float(ab_.get("in", 0) or 0), float(ab_.get("at", 0) or 0)
        a_out = float(ab_["out"]) if "out" in ab_ else a_in + max(plan["total"] - a_at, 0)
        audio.append((os.path.basename(str(ab_["src"])), round(a_in * fps), round(a_out * fps) - 1, round(a_at * fps), 3))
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
           "-- NOT carried by this script (redo in Resolve, or use the rendered film):",
           *["--   " + x_ for x_ in NOT_CARRIED],
           "-- sound: the music (track 1), effects (track 2) and the ambience bed (track 3). Put these files in FOOTAGE too, or they are skipped. b = -1 means the whole file; a and b are the part of the file the film plays",
           "local AUDIO = {", *["  {file=%s, a=%d, b=%d, rec=%d, track=%d}," % (q(a_[0]), a_[1], a_[2], a_[3], a_[4]) for a_ in audio], "}",
           "local MARKS = {", *["  {f=%d, color=%s, name=%s, note=%s}," % (m[0], q(m[1]), q(m[2]), q(m[3])) for m in uniq], "}",
           """
local sep = package.config:sub(1, 1)
local project = resolve:GetProjectManager():GetCurrentProject()
if not project then print("Open a project first"); return end
local pool = project:GetMediaPool()
local paths = {}
for _, f in ipairs(FILES) do table.insert(paths, FOOTAGE .. sep .. f) end
for _, a in ipairs(AUDIO) do table.insert(paths, FOOTAGE .. sep .. a.file) end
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
    local info = {mediaPoolItem = item, startFrame = c.a, endFrame = c.b, trackIndex = 1, recordFrame = start + math.floor(c.rec * scale + 0.5)}
    if c.pic then info.mediaType = 1 end   -- picture only: this clip's own sound is not in the film
    local added = pool:AppendToTimeline({info})
    if added and added[1] then built = built + 1 end
    if LUT_DIR ~= "" and c.lut ~= "" and added and added[1] then
      pcall(function() added[1]:SetLUT(1, LUT_DIR .. sep .. c.lut:gsub("/", sep)) end)
    end
  else
    print("Missing clip: " .. c.file)
  end
end
local sound = 0
for _, a in ipairs(AUDIO) do
  local item = byName[a.file]
  local ok, err = pcall(function()
    if not item then error("not in FOOTAGE") end
    while timeline:GetTrackCount("audio") < a.track do timeline:AddTrack("audio") end
    local info = {mediaPoolItem = item, mediaType = 2, trackIndex = a.track, recordFrame = start + math.floor(a.rec * scale + 0.5)}
    if a.b >= 0 then info.startFrame = math.floor(a.a * scale + 0.5); info.endFrame = math.floor(a.b * scale + 0.5) end
    local added = pool:AppendToTimeline({info})
    if not (added and added[1]) then error("Resolve did not place it") end
  end)
  if ok then sound = sound + 1 else print("Sound not placed: " .. a.file .. " (" .. tostring(err) .. "). Lay it in by hand at its marker.") end
end
for _, m in ipairs(MARKS) do timeline:AddMarker(math.floor(m.f * scale + 0.5), m.color, m.name, m.note, 1) end
print("Built " .. built .. " of " .. #CUTS .. " cuts, " .. sound .. " of " .. #AUDIO .. " sounds and " .. #MARKS .. " markers")
-- build check: is every clip on the frame the film has it on?
local okc, items = pcall(function() return timeline:GetItemListInTrack("video", 1) end)
local at, right = {}, 0
if okc and items then for _, it in ipairs(items) do at[it:GetStart()] = true end end
for _, c in ipairs(CUTS) do if at[start + math.floor(c.rec * scale + 0.5)] then right = right + 1 end end
print("BUILD CHECK: " .. right .. " of " .. #CUTS .. " clips start on their film frame" .. (right == #CUTS and "" or ". Compare the timeline with the rendered film before trusting it"))
""" % q(name)]
    try:
        open(sys.argv[2], "w").write("\n".join(lua))
    except OSError as ex:
        die(f"{tool}: cannot write {sys.argv[2]}: {ex}")
    print("%s: %d cuts, %d markers at %s fps, %.3f s" % (sys.argv[2], len(rows), len(uniq), plan["fps"], plan["total"]))
    kinds = {}
    for m in uniq:
        kinds[m[2]] = kinds.get(m[2], 0) + 1
    print("markers: " + ", ".join("%d %s" % (v, k) for k, v in sorted(kinds.items())) + "; %d sound(s) placed on audio tracks" % len(audio))
    print("NOT carried (nothing here was run inside Resolve):")
    for x_ in NOT_CARRIED:
        print("  - " + x_)


if __name__ == "__main__":
    try:                                                 # "<script> -h | head": the reader left; no traceback
        code = main()
        sys.stdout.flush()
    except BrokenPipeError:
        import os as _os
        _os.dup2(_os.open(_os.devnull, _os.O_WRONLY), sys.stdout.fileno())
        code = 0
    sys.exit(code)
