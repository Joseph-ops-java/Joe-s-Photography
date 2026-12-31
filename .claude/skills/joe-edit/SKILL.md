---
name: joe-edit
description: Turn Joe's raw shoot into a finished film without step-by-step direction — pull footage from Drive, find the best moments, research references, cut to music, grade, sound design, titles, and export in the original aspect ratio at 1080p-2K. Use when Joe says a shoot is uploaded, gives a concept, or asks to edit, recut, grade or export footage.
---

# Joe edit

Joe shoots nightlife and events, uploads to Drive, gives a concept. You deliver the finished film. Don't ask him
to direct each step: make the calls, show the result, then take notes.

`style.json` holds his measured style, the looks and the delivery presets. Scripts are in `scripts/`; run them
from the repo root and work in the scratchpad. Only films he approves go in `film/`.

> **Read `rules.md` before writing any edit list.** It holds the numeric limits (shot lengths per song section,
> effect caps, titles, textures, slow motion) and wins over this file where they differ. Joe's word beats both.

## What Joe provides

- A Drive folder for the shoot, shared as **Anyone with the link** (private files cannot be downloaded here).
- A concept: one or two lines on the night, the feeling, who matters. If it is missing, ask once, then proceed.
- Optional: a music track, reference links, the LUT pack (`JOE_LUTS`), an SFX pack.

## Tools

| Script | Use |
|---|---|
| `drive_fetch.sh <fileId> <out>` | Download a link-shared Drive file. Never pull video through the connector's download tool: it returns the bytes inline. |
| `luts_fetch.sh <fileId>` | Fetch and unpack the licensed LUT pack; prints the `export JOE_LUTS=...` line. The file ID is in memory, not in the repo. |
| `probe.sh <file> [dir] [--dense [fps]]` | One file: streams, duration, detected cuts (a lower bound in dark footage), luma, loudness, true peak, a 20-frame sheet. `--dense` adds timestamped sheets (2 frames a second, time on every frame): choose in/out points from those. |
| `selects.py <clips...> --out dir` | Rank every second of the shoot and print the best moments with face boxes. First pass over raw footage. |
| `stt_audio.sh <video> <mp3>` | Small speech track for the AssemblyAI upload. |
| `sections.py <track> --json s.json` | Song structure: sections with shot-length bands, and **drop times**. |
| `beats.py <track> [--start S --dur D] --json b.json` | **Tempo and beat grid** (`bpm`, `alt_bpm`, `confidence`, `beats`, `downbeats`, `edl_beat`). `bpm` null = no beat there. |
| `sfx.sh <dir>` | Synthesised sound kit: whoosh, whoosh_rev, impact (1.8 s), subdrop, riser (3.0 s), swell (1.5 s), shutter, tick. |
| `render.py <edl> [--check\|--plan\|--draft]` | The renderer. Its docstring (`render.py -h`) is the edit-list reference: read it before writing one. `render.py <edl> <film> --levels` re-reads black, highlight and face levels of a rendered film. |
| `faces.py <edl> [--write out.json]` | Finds a `"face"` box for every clip in the edit list that has none, and flags dark and silhouette faces. |
| `rules_check.py <edl> --sections s.json` | Tests the edit list against `rules.md`: PASS / WARN / FAIL per rule. |
| `snap.py <edl> <beats.json>` | Reports each cut's distance from the beat grid; moves only cuts marked `"snap": true`, never past `"in_min"`/`"out_max"` or into a cut or flash in the source. |
| `qc.py <film.mp4>` | Delivery checks on an encoded file: loudness, true peak, audio gaps, sync, tags. Run it on every deliverable (master and `.instagram.mp4`). |
| `review.py <edl> <film> <out.html> --stage "<name>"` | The page Joe watches in Claude Code. |
| `to_resolve_lua.py`, `to_resolve.py` | Resolve hand-off, only if he asks. |
| `selftest.py` | Regression tests for the renderer on synthetic footage (chained transitions, sound sync at 0.5x/2x). Run after changing `render.py`. |

`captions.py` and `titles.js` are called by the renderer; you do not run them.

## Steps

1. **Find and fetch.** Drive connector `search_files` for the folder and its videos, then `drive_fetch.sh` each.
   Fetch the LUT pack if `JOE_LUTS` is not set.
2. **Selects.** `selects.py <all clips> --out <dir>` (add `--fast` for hours of footage, then rerun without it on
   the clips that matter). Read its sheets and `selects.json`: 40 ranked moments with in/out, face count and size,
   `focus`, a `face` box and flags. The score finds candidates; it does not choose the film. Its weights are
   unvalidated, it cannot hear a joke or know who matters. So: read every sheet, keep what serves the concept,
   look again by hand (`probe.sh`) at any clip Joe's concept names that scored low. Drop `face-silhouette`
   moments; `face-dark` ones are usable only with the `face` box. Write the log down.
3. **Speech.** For clips with talking: `stt_audio.sh`, then AssemblyAI `create_upload_url` → its curl →
   `submit_transcript` (`speaker_labels: true`) → `get_transcript` with `include_words`. Save the word JSON: the
   renderer makes captions from it. Song lyrics come back as speech; keep only lines said on camera.
4. **References.** Look at 3-5 current high-performing videos of the same kind (web search, vidIQ outlier and
   trending tools). Take structure only: hook, length, where the peak sits. No copied footage, music or graphics.
5. **Music.** Joe's track, or one cleared for use (say which). Never rip a commercial song. If he gave none:
   ask once ("send the track, or the name of the sound you will add in the app"); meanwhile cut to a cleared
   guide, in this order: a track from a library he licenses, a generated track from a connected music tool
   (say it is generated), or the music of one of his own earlier films as a timing guide only, delivered muted.
   The track must cover the film: its length minus `"start"` at least the film's length, end card included
   (`--check` and `rules_check.py` warn "music ends at"). Run `sections.py`
   for sections and drops and `beats.py` for the tempo. The two disagree on tempo by design: `sections.py` reads
   coarsely (92.7 for a 139.1 bpm track here); `beats.py` was exact on synthetic tracks and its grid passes
   through the detected drops. Before quoting a bpm to Joe for trending audio, check `alt_bpm` (70 can read as
   140) and `confidence`: under about 0.45 there is no steady tempo in that stretch, so rerun per section with
   `--start/--dur`. For trending audio he adds in the app: cut to a cleared guide at the same bpm and drop time
   and deliver with it muted.
6. **Edit list.** Write the EDL from the log, following `rules.md` and the rules below. Give every clip a `"why"`.
   Paste `face` (and `focus` for 9:16) from `selects.json`, but only onto a clip that holds that moment's
   `face_t` in the same shot: a box is one face at one instant, and after a cut or a camera move it points at
   the wrong place. For every other face shot run `faces.py <edl> --write <new.json>`: it detects a box per clip
   (and per split/grid cell), measures the face and flags `face-dark` / `face-silhouette`; `--check` names the
   clips still without a box. `render.py <edl> --check` validates the list and prints the timeline; `--plan`
   gives the same as JSON for placing titles and sounds.
7. **Sound design.** See "Sound" below.
8. **Check the list.** `rules_check.py <edl> --sections s.json`: fix every FAIL or name the rule that gave way.
   `snap.py <edl> beats.json` to see where cuts sit against the beat (optional, see "Edit rules").
9. **Render.** `--draft` (half size, first deliverable only) for the Selects and Rough cut stages and for every
   timing change; a full render only for the Graded and Final stages. Never deliver a draft. Unchanged clips are
   reused from a cache between renders. Times for a 25 s, 26-segment 1080p50 film, measured here: first draft
   about 40 s, a draft with only sound or titles changed about 20 s, full render with master and
   instagram about 5 min (the two final encodes are 2 min each); a busy machine takes two to three times as long. The renderer prints the seconds per
   stage (measure, clips, join, sound, titles, encode, levels), so a slow stage is visible.
   Format is `"native"` by default: the footage's own aspect ratio and frame rate, 1080p minimum, 2K maximum.
   Make a 9:16 `"reel"` only when Joe asks. For Instagram add `"deliver": ["master", "instagram"]`: the preset
   caps the SHORT side at 1080, so a 16:9 film stays 1920x1080.
   **Mixed 50 and 60 fps footage:** the film runs at the rate of the footage holding the most seconds. A clip of
   the other rate has frames dropped or repeated (default: sharp, slight judder on pans); `"fps_mode": "blend"`
   smooths movement but softens the picture, so use it only on a pan that visibly judders; or conform it:
   `"speed": 0.8333` plays a 60 fps clip frame for frame in a 50 fps film (17% slower, sharp, not counted as
   slow motion). `--check` names the clips (`clips[i]`, `clips[i].burst[j]`, `clips[i].grid[j]`).
   **LUTs:** a full render stops when a look's LUT is not found (`--check` says which); fix `JOE_LUTS`, or pass
   `--no-luts` only to deliver ungraded on purpose.
10. **Check before showing.** `qc.py <film>` must pass (loudness within 0.5 LU of -14 LUFS, true peak at or
    under -1 dBTP on the encoded file, no audio gaps, video starts at 0). Then `probe.sh` the film and read its
    sheet at phone size: faces readable, titles inside the safe area, no clipped captions, no black frame that
    was not planned. Listen for speech over music. Read the renderer's `levels` table (per clip: darkest 1%,
    brightest 1%, face median, measured on the graded film) and its warnings: milky (darkest 1% above 20),
    clipped (brightest 1% above 250), face under 40, face silhouette, title on a bright background, flat
    picture, upscaled source, music ends early, slow motion. Fix what fails, then send the film and say what you
    chose and why.

## Edit rules (his style; numbers are in `rules.md`)

- **Hook.** Open on a person or a gag within the first second: the highest-ranked moment with a readable face
  that fits the concept. The setup (venue sound, a spoken line, or music under `filter_until`) runs 3-8 s; the
  full track and the first hard image land together on the first drop from `sections.py`.
- **Shape.** Arrival / pre-drinks → the room fills → peak → one quiet beat → black, then the "JOE SAW THIS"
  sign-off (`{"black": d, "signoff": "JOE SAW THIS"}`, always last). The quiet beat is the film's slow passage
  (rule 1): when the song has a breakdown inside the film it goes there; otherwise it is the last shot before
  the end card. In a film under 35 s it is ONE 2-6 s shot; longer films use a run of two or more. The checker
  leaves it out of the pace and band tests, so it does not have to be hidden in the middle.
- **Pace follows the song's sections**, not a fixed rhythm: shot lengths come from the `shot_s` band of each
  section. His holds (4-20 s on a real moment, at most two) are exempt. During a hold with no speech, keep the
  frame alive: it must contain movement, or pick a shorter take.
- **One burst per drop** (`{"burst": [...], "frames": n}`), placed after the drop image. A burst has no white
  pop of its own; `"flash": true` on it adds one to the next clip, and that is then the film's one flash (do
  not also put `"fx": "flash"` on the drop image).
- **Effects are capped per film** (rule 3): 1 flash, 1 strobe run, 1 whip, 2 speed ramps, all at the drop.
  `shake`, `punch`, `reverse`, `freeze`, `dissolve` only on Joe's say-so. Hard cuts otherwise.
- **One texture device per film** (rule 6): a B&W run, or lo-fi inserts (`"fx": "cctv"`, `"fit": "pillar"`),
  or one of his devices: `split`, `grid`, `{"bars": 0.3}`, `"fit": "fisheye"`.
- **Slow motion** only from 50/60 fps footage, `speed` 0.5-0.8, at most 2 clips. Never interpolate.
- **Text.** One title (name left, date right) in the first 3 s for at most 4 s. The right-hand entry is the
  date or the place, nothing else; a second line of copy is a second title and breaks rule 5. Titles carry a
  dark edge and shadow; the renderer still warns when one sits on a bright background: move it or pick a
  darker shot, do not enlarge it over a face. Captions only for spoken lines
  that carry a joke or the story, on clips with `"nat": 1`: set `"captions": {"words": {...}}`.
- **Beat.** Do not bend a good moment to a beat. Where a cut has nothing to protect (groove montage, a burst
  landing) and `snap.py` shows it more than about 40 ms off, mark the incoming clip `"snap": true` and run
  `snap.py <edl> beats.json --write <new.json>`; it rolls that cut onto the grid and leaves every other cut in
  place. A roll uncovers source frames you did not choose (the tail of the outgoing clip or the head of the
  incoming one): put `"in_min"` / `"out_max"` (source seconds) on clips that sit next to a flash, a burned-in
  title or the end of the usable take, or pass `--selects selects.json`; `snap.py` also refuses a roll into a
  cut or flash in the source. It lists the new in/out of every moved clip: look at those frames before keeping
  the edit. Ignore the grid when `confidence` is under 0.45 or `bpm` is null.
- **Length.** Social cuts 20-35 s. Keep the longer cut for the site.
- **9:16** only on request: `"format": "reel"`, `"focus"` per clip from `selects.json`, and check every shot.
- **Ask Joe before** ending without the black sign-off, adding a text hook, or looping the ending (`"music":
  {"fade_out": 0}` cuts the music on the last frame). These help replays on Reels but break rule 5, and the
  benefit is convention, not measured.

## Sound

- **Music** is the bed. One static gain to -14 LUFS (`"lufs"`): no leveller, so the drop keeps its jump and a
  quiet intro stays quiet. It starts on a 20 ms fade (`fade_in`) and ends on a 0.6 s fade (`fade_out`).
  `"start"` picks the place in the track; set `at` and `start` so the track's drop lands on the drop image.
- **Speech** is any clip with `"nat"` at 0.5 or more: it gets a clean-up chain and the music ducks 10 dB under
  it automatically. `nat` below 0.5 is ambience: no duck. Use `a_lead` / `a_tail` to let a line start before or
  run past its picture (J and L cuts). Not available on ramped or reversed clips.
- **Effects.** At most 4, only under the drop and the capped effects, gain 0.6-0.8 (the kit is normalised;
  lower is inaudible on a phone). `riser.wav` at hit minus 3.0 s, `swell.wav` at hit minus 1.5 s, so they end
  on the hit; `impact.wav` or `subdrop.wav` on the drop time; `whoosh.wav` under a whip. The music dips 2.5 dB
  for about a tenth of a second under the attack of a hit (impact, subdrop, shutter) and not at all under
  whooshes, risers or tails, so an effect on the drop adds to it (`"sfx_duck": false` in `"music"` turns even
  that off). Set `"sfx_dir"` to the kit so the sign-off gets its impact. Prefer a real pack if Joe gives
  one. The kit was built by measurement; nobody has listened to it, so listen.
- **Devices:** `"filter_until"` (muffled music until the drop), `"mute"` (a hole before a hit), `"tape_stop"`.
- **Tell Joe once:** his current exports are louder than platforms play them (-8.7 to -12.8 LUFS) and three of
  the four peak above 0 dBTP (up to +1.7) between samples, which can distort after Instagram re-encodes.

## Grade rules

- Looks: `club`, `room`, `street`, `none`, per clip via `"look"`. The engine's order: convert to BT.709 → denoise
  → black point → face lift (a mid-tone curve that keeps black and hue) → LUT at partial strength → black trim
  and a soft highlight ceiling at 245 → saturation → sharpen. `"strength"` is the LUT's share. After each render
  the `levels` table shows what came out, per clip.
- **Faces first.** Darker skin under red or purple light must read on a phone at half brightness. Give every
  face shot a `"face"` box (from `selects.json` or `faces.py`): the engine then exposes the clip for that face. Give shots in
  the same room and light the same `"scene"` so exposure does not pump between them. Check a still of every
  face shot; a face within 8 levels of the frame's black is a silhouette: use another take. The lift is capped
  (it will not make a silhouette readable); "face under 40" in the levels table means the take is too dark.
- LUT strength never above 0.7. Blacks near true black, not matte grey: lifted noisy shadows turn to blocks
  after Instagram re-compresses. Venue colour stays on skin; do not white-balance it out.
- **Grade camera originals.** Re-grading a finished export stacks two grades (the renderer warns "flat picture").
- Log or HDR footage: set `"log": "slog3"` or `"input_lut"` on the clip; HLG/PQ convert by themselves.
- **The looks are provisional.** They were tuned on Joe's finished exports, which already carry his matte grade;
  no raw shoot has been through them, and S-Log3/HLG are untested on camera files. On the first raw shoot,
  before trusting a look, follow `looks_provisional` in `style.json`: about 10 clips per scene type, with and
  without the look, comparing face brightness, black level and clipping. Tell Joe the grade is a first pass.
- `rules.md` rule 4 has a hand recipe with grain, halation and a vignette that the engine does not have. Where
  it and the engine look differ on a still, show Joe both once and record his choice in `style.json`.

## Showing the work inside Claude Code (Joe's preference)

Joe works in Claude Code and wants to watch the edit take shape there. Give every clip in the EDL a `"why"` (one
line on the choice), then `scripts/review.py <edl.json> <film.mp4> <out.html> --stage "<name>"` and send the page
with SendUserFile (`display: render`). It is laid out like a video editor, which is what he is used to: viewer,
inspector with the reason for the cut under the playhead, transport with timecode, and a timeline (titles, video
with thumbnails, audio waveform, SFX). Send one at each stage, not only at the end: **Selects** (what was kept
from the footage; send the `selects.py` sheets with it), **Rough cut**, **Graded cut**, **Final**. Say in a line
what changed since the last one.

## Showing the work in Resolve (only if he asks)

Joe uses the free version of DaVinci Resolve, which cannot be driven from outside the app. With each edit also send
`scripts/to_resolve_lua.py <edl.json> <out.lua>`: a script he runs from Workspace > Scripts that rebuilds the cut on a
timeline in front of him, with LUTs applied and markers where titles and sound effects go. `scripts/to_resolve.py`
writes a plain EDL as a fallback. Both take the timeline from `render.py --plan` (film frame rate, bursts, ramp and
freeze lengths); splits and grids become a gap with a marker, retimes a marker. He should set the project frame
rate to the film's before running the script. Neither has been confirmed in his Resolve yet: ask how the first
one went.

## Limits to state plainly

- The Four Editors transitions, titles, lower thirds and callouts are DaVinci Resolve templates (`.drfx`);
  they cannot run here. Titles and transitions in this pipeline are built in ffmpeg.
- The LUT and motion packs are licensed and this repo is a public site: never commit them.
- Nothing here posts to Instagram. Joe uploads the file himself. The `instagram` preset is untested on a real
  upload: ask him to post one test privately and say how it looks.
- Untested on real material: the looks on raw footage, S-Log3, HLG/PQ, the speech clean-up, captions and speech
  ducking on a real spoken line, the Resolve hand-off inside Resolve, the sound kit by ear, the `selects.py` ranking against an editor's picks, and beat grids against tapped beats.
