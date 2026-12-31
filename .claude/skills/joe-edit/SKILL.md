---
name: joe-edit
description: Turn Joe's raw shoot into a finished film without step-by-step direction — pull footage from Drive, research references, cut to music, grade, sound design, titles, and export in the original aspect ratio at 1080p-2K. Use when Joe says a shoot is uploaded, gives a concept, or asks to edit, recut, grade or export footage.
---

# Joe edit

Joe shoots, uploads to Drive, gives a concept. You deliver the finished film. Don't ask him to direct each
step: make the calls, show the result, then take notes.

`style.json` holds his measured style and the grade recipes. Scripts are in `scripts/`; run them from the repo
root and work in the scratchpad. Only films he approves go in `film/`.

> **Read `rules.md` before writing any edit list.** Its rules override the edit, grade and title rules below where they differ.

## What Joe provides

- A Drive folder for the shoot, shared as **Anyone with the link** (private files cannot be downloaded here).
- A concept: one or two lines on the night, the feeling, who matters. If it is missing, ask once, then proceed.
- Optional: a music track, reference links, the LUT pack (`JOE_LUTS`), an SFX pack.

## Steps

1. **Find and fetch.** Google Drive connector `search_files` for the folder and its videos, then
   `scripts/drive_fetch.sh <fileId> <out>` for each. Never pull video through the connector's download tool:
   it returns the bytes inline.
2. **Log every clip.** `scripts/probe.sh` for a contact sheet; read each sheet and note the usable moments
   (faces, reactions, movement, a clear start and end). Transcribe anything with speech (step 3). Write the log down.
3. **Speech.** `scripts/stt_audio.sh`, then AssemblyAI: `create_upload_url` → its curl → `submit_transcript`
   (`speaker_labels: true`) → `get_transcript` with `include_words`. Song lyrics come back as speech; keep only lines said on camera.
4. **References.** Before cutting, look at 3-5 current high-performing videos of the same kind (web search,
   vidIQ outlier and trending tools). Take structure from them: hook, length, where the peak sits, caption style.
   Take nothing else: no copied footage, music or graphics.
5. **Music.** Use Joe's track if he gave one. Otherwise pick or generate one that is cleared for use and say
   which. Never rip a commercial song. If he plans to use trending audio, deliver a version cut to tempo with
   the music as a guide and tell him the bpm so the in-app sound lines up. `scripts/beats.py` gives bpm, beats and hits.
6. **Edit list.** Write the EDL (format in the `render.py` docstring) from the log, following the rules below.
7. **Sound design.** `scripts/sfx.sh <dir>` makes a basic kit (whoosh, impact, riser, tick); use a real pack if
   supplied. Place hits with `"sfx"`: riser into a burst, impact on the drop, whoosh on a fast move. Keep them
   under the music (gain 0.4-0.6). Three or four per 30s is plenty.
8. **Render** in the footage's own aspect ratio and frame rate (`"format": "native"`, the default: 1080p minimum,
   2K maximum, never upscaled past the source's real detail without saying so). Make a 9:16 `"reel"` only when Joe asks.
9. **Check before showing.** Probe the output, read its contact sheet: faces readable, titles inside the safe
   area, no clipped captions, loudness near -14 LUFS. Fix what fails, then send the film and say what you chose and why.

## Edit rules (his style, tightened)

- Cold open on a person or a gag within the first second. Title in by 3s, out by ~9s.
- Hold a real moment for 4-20s, then break it with a burst of 3-5 cuts inside ~0.3s on a music hit (`"fx": "flash"` on one).
- Shape: arrival / pre-drinks → the room fills → peak → one quiet beat → black, then the "JOE SAW THIS" sign-off.
- Subtitle only spoken lines that carry a joke or the story, with natural sound (`"nat": 1`) under them.
- One or two of his devices per film: split-screen phone clips, colour bars as a scene break (`{"bars": 0.3}`), B&W insert (`"fx": "bw"`), CCTV/timecode opener.
- Social cuts: 20-35s. Keep the longer cut for the site.
- Joe prefers the original aspect ratio. If he asks for 9:16, set `"focus"` (0-1) per clip and check every shot on a crop-guide sheet.
- When output fps differs from the source, put clip boundaries on output-frame multiples so picture and music stay in sync.

## Grade rules

- Looks: `club`, `room`, `street`, per clip via `"look"`. Order: denoise → lift mids → LUT at partial strength → saturation → light sharpen.
- Faces first: darker skin under red or purple light must stay readable on a phone at half brightness.
- LUT strength never above 0.7; at full strength these LUTs crush night footage.
- Blacks near true black, not matte grey: lifted noisy shadows turn to blocks after Instagram re-compresses.
- Grade camera originals. Re-grading a finished export stacks two grades.

## Showing the work inside Claude Code (Joe's preference)

Joe works in Claude Code and wants to watch the edit take shape there. Give every clip in the EDL a `"why"` (one
line on the choice), then `scripts/review.py <edl.json> <film.mp4> <out.html> --stage "<name>"` and send the page
with SendUserFile (`display: render`). It is laid out like a video editor, which is what he is used to: viewer, inspector with the reason for
the cut under the playhead, transport with timecode, and a timeline (titles, video with thumbnails, audio waveform, SFX). Send one at each stage, not only at the end: **Selects** (what was kept
from the footage), **Rough cut**, **Graded cut**, **Final**. Say in a line what changed since the last one.

## Showing the work in Resolve (only if he asks)

Joe uses the free version of DaVinci Resolve, which cannot be driven from outside the app. With each edit also send
`scripts/to_resolve_lua.py <edl.json> <out.lua>`: a script he runs from Workspace > Scripts that rebuilds the cut on a
timeline in front of him, with LUTs applied and markers where titles and sound effects go. `scripts/to_resolve.py`
writes a plain EDL as a fallback. Neither has been confirmed in his Resolve yet: ask how the first one went.

## Limits to state plainly

- The Four Editors transitions, titles, lower thirds and callouts are DaVinci Resolve templates (`.drfx`);
  they cannot run here. Titles and transitions in this pipeline are built in ffmpeg.
- The LUT and motion packs are licensed and this repo is a public site: never commit them.
- Nothing here posts to Instagram. Joe uploads the file himself.
