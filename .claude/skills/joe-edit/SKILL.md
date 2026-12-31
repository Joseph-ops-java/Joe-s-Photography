---
name: joe-edit
description: Turn Joe's raw shoot into a finished film without step-by-step direction — pull footage from Drive, find the best moments, research references, cut to music, grade, sound design, titles, and export in the original aspect ratio at 1080p-2K. Use when Joe says a shoot is uploaded, gives a concept, or asks to edit, recut, grade or export footage.
---

# Joe edit

Joe shoots nightlife and events, uploads to Drive, gives a concept. You deliver the finished film. Don't ask him
to direct each step: make the calls, show the result, then take notes.

`style.json` holds his measured style, the looks and the delivery presets. Scripts are in `scripts/` (each
prints its usage with `-h`); work in the scratchpad. Only films he approves go in `film/`.
**Needs** ffmpeg + ffprobe and python3 with numpy. Optional: onnxruntime (face detection; without it choose faces
by eye) and Node + Playwright (animated titles; without it they are drawn plain, with a warning).

**Delivery default:** the footage's own aspect ratio and frame rate, 1080p minimum, 2K (1440p) maximum. Never
vertical, never a forced frame rate, unless Joe asks.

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
| `luts_fetch.sh <fileId>` | Fetch and unpack the licensed LUT pack; prints the `export JOE_LUTS=...` line to run. Never write the file ID into a file. |
| `probe.sh <file> [dir] [--dense [fps]] [--from S --to S]` | One file: streams, duration, cuts, luma, loudness, true peak, a 20-frame sheet. `--dense` adds sheets at 2 frames a second, each tile labelled with the time of the frame shown. `--dense 10 --from 9.5 --to 11.5` sheets the frames around a cut. |
| `cuts.py <film> [--json f] [--plan edl]` | Cut and flash times of an edited film, to the frame (not camera files; dissolves are not found; a burst is one flash event). `--plan <edl>` checks a rendered film against its edit list. |
| `selects.py <clips...> --out dir [--cuts]` | First pass over a shoot: ranks every second (and every photo), prints the best moments with face boxes and the quiet passages (where a line may be spoken). `--cuts` only for an edited film (see "Recutting an export"). |
| `stt_audio.sh <video> <mp3>` | Small speech track for the AssemblyAI upload. |
| `sections.py <track> --json s.json` | Song structure: sections with shot-length bands, and **drop times**. |
| `beats.py <track> [--start S --dur D] --json b.json` | **Tempo and beat grid** (`bpm`, `alt_bpm`, `confidence`, `beats`). `bpm` null = no beat there. |
| `flashes.py <clips...>` | Finds overexposed frames (strobe, torch, pyro) for the film's one flash and prints the clip to paste. Look at runs marked BRIGHT, NOT BLOWN first. |
| `sfx.sh <dir>` | Synthesised sound kit: whoosh, whoosh_rev, impact, subdrop, riser (3.0 s), swell (1.5 s), shutter, tick. |
| `render.py <edl> [--check\|--plan\|--draft]` | The renderer. `render.py -h` is the edit-list reference: read it before writing one. `render.py <edl> <film> --levels` re-reads the levels of a rendered film. |
| `faces.py <edl> [--write out.json]` | Finds a `"face"` box for every clip in the edit list that has none, and flags dark faces. Small and silhouette boxes are printed, not written: look, then paste the box or set `"face": false`. |
| `rules_check.py <edl> --sections s.json` | Tests the edit list against `rules.md`: PASS / WARN / FAIL per rule. |
| `snap.py <edl> <beats.json>` | Reports each cut's distance from the beat grid; moves only cuts marked `"snap": true`. |
| `qc.py <film.mp4> [--guide]` | Delivery checks on an encoded file: loudness, true peak, silence, audio gaps, sync, tags. Run it on every deliverable (master and `.instagram.mp4`). |
| `review.py <edl> <film> <out.html> --stage "<name>" [--sections s.json] [--rules r.json]` | The editor view Joe watches in Claude Code (`--rules`: output of `rules_check.py --json`). |
| `to_resolve_lua.py`, `to_resolve.py` | Resolve hand-off, only if he asks. |
| `selftest.py` | Regression tests on synthetic footage (about 45 s). Run after changing any script. |

`captions.py` and `titles.js` are called by the renderer; you do not run them.

## Steps

Do them in this order. Each step names what it hands to the next.

1. **Fetch.** Drive connector `search_files` for the folder and its videos, then `drive_fetch.sh` each. If
   `JOE_LUTS` is not set: read the memory note `reference_lut_pack_drive_location`, run `luts_fetch.sh <that ID>`
   and run the `export` line it prints.
2. **Probe and selects.** `selects.py <all clips> --out <dir>` (add `--fast` for hours of footage, then rerun
   without it on the clips that matter). Read its sheets and `selects.json`: 40 ranked moments with in/out,
   faces, `focus`, a `face` box and flags. The score finds candidates (unvalidated weights); you choose.
   Keep what serves the concept, `probe.sh <clip> <dir> --dense` any clip the concept names that scored low,
   and listen to every quiet passage it lists: that is where a spoken line sits. Drop `face-silhouette`
   moments; `face-dark` ones need the `face` box. `flashes.py <all clips>` lists real flash frames. Write
   the log down.
3. **Transcribe, if anyone speaks.** For a line or two, type the word file by hand (no service needed):
   `[{"text": "hello", "start": 1.2, "end": 1.48}, ...]`, times in seconds of the source file. For more,
   AssemblyAI (it spends credits: only with Joe's OK): `stt_audio.sh`, then `create_upload_url` → its curl →
   `submit_transcript` → `get_transcript` with `include_words`, and save the JSON. `captions.py -h` lists the
   shapes the renderer reads and how phrases break (a pause over 0.3 s, a new `"speaker"`, or `"break": true`
   on a word). Song lyrics come back as speech; keep only lines said on camera.
4. **Music, sections, beats.** Joe's track, or one cleared for use (say which). Never rip a commercial song. If
   he gave none, ask once ("send the track, or the name of the sound you will add in the app") and meanwhile cut
   to a cleared guide: a track from a library he licenses, or the music of one of his earlier films as a timing
   guide only (also for trending audio he adds in the app: match its bpm and drop time). A guide is left out
   of the file: set `"guide": true` in `"music"` (cut, checks and review page still use the track). Speech
   and effects stay, levelled on their own to -14 LUFS; the rest is silence. **That file is a picture lock,
   not a finished film**: the render and `qc.py --guide` say how many seconds are silent. If Joe cannot be
   asked, hand over the picture lock, and say first that it has no music and which guide it was cut to (bpm,
   drop time). A generated track spends credits: only with his OK. The track must cover the film, end card
   included. Then `sections.py <track> --json s.json` (sections, shot-length bands, drops) and
   `beats.py <track> --json b.json` (tempo). Quote bpm from `beats.py` only (`sections.py` reads tempo
   coarsely), after checking `alt_bpm` (70 can read as 140) and `confidence` (under about 0.45: no steady
   tempo there, rerun with `--start/--dur`).
   For structure, look at 3-5 current films of the same kind (web search): hook, length, where the peak sits.
   No copied footage, music or graphics.
5. **Edit list.** Write the EDL from the log, following `rules.md` and "Edit rules" below; `render.py -h` is the
   key reference. Give every clip a `"why"`. Paste `face` (and `focus` for 9:16) from `selects.json` only onto a
   clip that holds that moment's `face_t` in the same shot; for every other face shot run
   `faces.py <edl> --write <new.json>`, look at the frames of the boxes it printed but did not write, and set
   `"face": false` on clips with no face to expose for. Add the sound design ("Sound" below).
6. **`render.py <edl> --check`.** Validates keys, sources and LUTs and prints the timeline; fix every error,
   read every warning. `--plan` gives the timeline as JSON for placing titles and sounds.
7. **`rules_check.py <edl> --sections s.json`.** Fix every FAIL or name the rule that gave way. Keep
   `--json > r.json` for the review page. Optional: `snap.py <edl> b.json` shows where cuts sit against the beat.
8. **Draft.** `render.py <edl> --draft` (half size, quick) writes `<name>.draft.mp4`, never the deliverable's
   name. Read the `exposure` line (`face 34>53` = face before and after the grade), the `levels` table (per
   clip: darkest 1%, brightest 1%, face median) and every warning: milky (darkest 1% above 20), clipped
   (above 250), face under 40, silhouette, `BLACK EASED`, title on a bright background, flat picture,
   upscaled source, music ends early, slow motion. Fix and redraft; unchanged clips come from a cache
   (`$JOE_CACHE`), so a redraft takes 20-40 s. Grain does not survive the draft encode.
9. **Review page.** `review.py <edl> <draft> <out.html> --stage "Rough cut" --sections s.json --rules r.json`
   and send it (see "Showing the work"). Take Joe's notes; repeat 5-9.
10. **Full render.** `render.py <edl>`: 5-15 min for a 25 s 1080p50 film with master and instagram files.
    Never deliver a draft. Format is `"native"` unless Joe asks for a 9:16 `"reel"`. For Instagram add
    `"deliver": ["master", "instagram"]`: the preset caps the SHORT side at 1080, so a 16:9 film stays
    1920x1080. It stops when a look's LUT is missing: fix `JOE_LUTS`. `--no-luts` output is not the look and
    is never delivered.
    **Mixed 50 and 60 fps footage:** decide at `--check`, before any full render. By default the film runs at
    the rate holding the most seconds; at 60 every 50 fps shot repeats one frame in six. Cleaner: set the
    film's `"fps": 50` and give the silent 60 fps clips `"speed": 0.8333` (every frame shown once, 17% slower,
    not slow motion), with `out` = `in` + seconds on screen x 0.8333. A spoken clip cannot be slowed: it
    drops frames, or takes `"fps_mode": "blend"` (smoother, softer). `--check` prints this.
11. **`qc.py <film>`** on every deliverable (master and `.instagram.mp4`): loudness within 0.5 LU of -14 LUFS,
    true peak at or under -1 dBTP, no audio gaps, video starts at 0 (`--guide` for a picture lock: speech and
    effects are judged on their own and the silence is listed). Then `probe.sh` the film and read its sheet
    at phone size: faces readable, titles inside the safe area, no clipped captions, no unplanned black
    frame. Then `cuts.py <film> --plan <edl>`: it lists planned cuts the picture does not show and picture
    changes away from any planned cut (a pan, a strobe). Listen for speech over music.
12. **Deliver** the film and the editor view of the final (`review.py ... --stage "Final"` on the master), and
    say what you chose and why. A film cut to a guide is delivered as "picture lock, no music yet".

## Edit rules (his style; numbers are in `rules.md`)

- **Hook.** Open on a person or a gag within the first second: a top-ranked moment with a readable face that
  fits the concept. The setup (venue sound, a spoken line, or music under `filter_until`) runs 3-8 s; the
  full track and the first hard image land together on the first drop from `sections.py`.
- **Shape.** Arrival / pre-drinks → the room fills → peak → one quiet beat → black, then the "JOE SAW THIS"
  sign-off, always last. His own card is a small tag (JOE in a coloured box, SAW THIS, a leader line) that
  the renderer cannot draw: when one of his exports is to hand, end on a 1-4 s clip of that card on black
  (`"look": "none"`, `"nat": 0`, `"why": "endcard: ..."`). Otherwise use the plain text card
  `{"black": d, "signoff": "JOE SAW THIS"}`, say it is a stand-in and ask for a clean clip of his tag.
  The quiet beat is the film's slow passage
  (rule 1): when the song has a breakdown inside the film it goes there; otherwise it is the last shot before
  the end card. In a film under 35 s it is ONE 2-6 s shot; longer films use a run of two or more. It may be
  one of the two slowed clips (rule 7) if that is 2-6 s on screen. The checker leaves it out of the pace tests.
- **Pace follows the song's sections**: shot lengths come from the `shot_s` band of each section. His holds
  (4-20 s on a real moment, at most two) are exempt; a hold with no speech must contain movement.
- **One burst per drop** (`{"burst": [...], "frames": n}`), after the drop image. `"flash": true` on it puts
  a white pop on the next clip: that is then the film's one flash (no `"fx": "flash"` on the drop image too).
- **Effects are capped per film** (rule 3): 1 flash, 1 strobe run, 1 whip, 2 speed ramps, all at the drop. The
  flash is a 0.04-0.12 s clip of blown-out source frames with `"look": "none"` when `flashes.py` finds one,
  else `"fx": "flash"`. The strobe run is `{"black": 0.06}` gaps between 0.12-0.2 s clips.
  `shake`, `punch`, `reverse`, `freeze`, `dissolve` only on Joe's say-so. Hard cuts otherwise.
- **One texture device per film** (rule 6): a B&W run, or lo-fi inserts (real phone or CCTV clips with
  `"fit": "pillar"`; `"fx": "cctv"` is a stand-in with invented camera text, only for a shot that could pass
  for a fixed camera), or one of his devices: `split`, `grid`, `{"bars": 0.3}`, `"fit": "fisheye"`.
- **Slow motion** only from 50/60 fps footage, `speed` 0.5-0.8, at most 2 clips. Never interpolate. In a
  50/60 fps film, half speed shows each frame twice (WARN): say so in the `why`, or set `"fps"` to 25/30.
- **Text.** One title (name left, date right) in the first 3 s for at most 4 s. The right-hand entry is the
  date or the place only; a second line of copy is a second title (rule 5). The renderer warns when a title
  sits on a bright background: move it with `"y"` (0.12 = top, 0.88 = bottom) onto a dark part of the frame,
  off faces and lettering, and do not enlarge it. When the opening shot is a bright spoken hold, that is the
  fix: the title still starts in the first 3 s. Captions only for spoken lines that carry a joke or the
  story, on clips with `"nat": 1`: `"captions": {"words": {"<clip src>": "<word file>"}}`.
- **Beat.** Do not bend a good moment to a beat. Where a cut has nothing to protect (groove montage, a burst
  landing) and `snap.py` shows it more than about 40 ms off, mark the incoming clip `"snap": true` and run
  `snap.py <edl> beats.json --write <new.json>`: only that cut rolls onto the grid. A roll uncovers source
  frames you did not choose: bound it with `"in_min"` / `"out_max"` (source seconds) next to a flash, burned-in
  text or the end of a take, and look at the frames it lists. Never snap the drop cut (it follows
  `sections.py`). Ignore the grid when `confidence` is under 0.45 or `bpm` is null.
- **Length.** Social cuts 20-35 s. Keep the longer cut for the site.
- **9:16** only on request: `"format": "reel"`, `"focus"` per clip from `selects.json`, and check every shot.
- **Ask Joe before** ending without the sign-off, adding a text hook, or looping the ending (`"music":
  {"fade_out": 0}`): these break rule 5.

## Sound

- **Music** is the bed. One static gain to -14 LUFS (`"lufs"`): no leveller, so the drop keeps its jump and a
  quiet intro stays quiet. `"start"` picks the place in the track; set `at` and `start` so the track's drop lands on the drop image.
- **Speech** is any clip with `"nat"` at 0.5 or more: it is cleaned up and the music ducks 10 dB under it.
  `nat` below 0.5 is ambience: no duck. `a_lead` / `a_tail` let a line start before or run past its picture.
  No `nat` on ramped or reversed clips.
- **Effects.** At most 4, only under the drop and the capped effects, gain 0.6-0.8 (lower is inaudible on a
  phone). `riser.wav` at hit minus 3.0 s, `swell.wav` at hit minus 1.5 s, so they end on the hit;
  `impact.wav` or `subdrop.wav` on the drop time; `whoosh.wav` under a whip. The music dips 2.5 dB briefly
  under a hit (`"sfx_duck": false` turns it off). Set `"sfx_dir"` to the kit so the sign-off gets its
  impact. Prefer a real pack if Joe gives one. Nobody has listened to the kit: listen.
- **Devices:** `"filter_until"` (muffled music until the drop), `"tape_stop"`, and one **hole** before the
  drop: `{"black": d, "why": "hole: ..."}` of at most 0.3 s ending on the drop frame, with the same span in
  `"music": {"mute": [[from, to]]}` so it is silent too.
- **Tell Joe once:** his exports are louder than platforms play them (-8.7 to -12.8 LUFS) and three of four
  peak above 0 dBTP, which can distort on Instagram.

## Grade rules

- One grade, applied by the renderer; nothing is graded by hand. Looks: `club`, `room`, `street`, `none`, per
  clip via `"look"`. The chain is listed in `render.py -h`, its numbers are the look's keys in `style.json`,
  and `rules.md` rule 4 has the limits. After each render the `levels` table shows what came out, per clip.
- **Faces first.** Darker skin under red or purple light must read on a phone at half brightness. Give every
  face shot a `"face"` box (from `selects.json` or `faces.py`): the engine then exposes the clip for that face.
  A face already readable in the source (luma 75 or more) is not pushed to the look's target, only kept at
  its level; a wrong box (a background face, a dark corner) exposes the shot for the wrong thing, so check them.
  Give shots in the same room and light the same `"scene"` so exposure does not pump between them (the lift
  comes from the median of the scene's face boxes). A dark face in a lit room is lifted around the face only.
  Where a dark face sits close to the frame's black, the black point is eased instead and the render warns
  `BLACK EASED` (that shot goes milky: prefer another take). Check a still of every face shot. The lift is
  capped: it will not make a silhouette readable, and "face under 40" means the take is too dark. Use
  another take.
- LUT strength never above 0.7. Blacks near true black, not matte grey (lifted noisy shadows turn to blocks
  on Instagram). Venue colour stays on skin; do not white-balance it out. Never `club` on a
  lit room (white walls glow orange).
- **Grade camera originals.** Re-grading a finished export stacks two grades (the renderer warns "flat picture").
- Log or HDR footage: set `"log": "slog3"` or `"input_lut"` on the clip; HLG/PQ convert by themselves.
- **The looks are provisional**: tuned on Joe's finished exports, which already carry his matte grade. On the
  first raw shoot, before trusting a look, follow `looks_provisional` in `style.json` (about 10 clips per
  scene type, with and without the look), and tell Joe the grade is a first pass.

## Photo films

A photo is a clip: `{"src": "a.jpg", "in": 0, "out": 1.5, "move": "push"}` shows it for `out - in` seconds.
`render.py -h` ("PHOTOS") is the reference; every script above takes photo edits.

- **Selects.** `selects.py <photos...> --out dir` ranks stills (sharpness on the face, faces, exposure) into
  `photos.json` and `photos-NN.jpg`. Then `faces.py`.
- **Moves:** `hold` (default), `push`, `pull`, `pan`, `drift`, `rotate`, `punch` (jumps in at `"at"` seconds: at
  most two, on the drop), or `{"from": ..., "to": ...}` with boxes, `"full"` or `"face"`. Slow (3-4% a second);
  under 0.8 s, hold. Heads stay in frame (`"keep"` overrides). `--check` prints each move and warns where a face
  is cut or a framing is upscaled: look at those stills.
- **Portrait photo** in a landscape film: whole on a blurred fill (`"fit": "blur"`, the default), `"pillar"`, or
  `"cover"` (cropped). Never stretched.
- **Stutter** = a `burst` of stills; `split` and `grid` take stills. In a photo film give the split
  `"bleed": true` (panels edge to edge, hairline gutters): the default black borders are the only black
  framing in the body of such a film and read as a template.
- Photo-only films run at 25 fps in the photos' shape (3:2 gives 2160x1440). Photos Joe already edited carry
  his grade: `"look": "none"`.
- `to_resolve*` place a photo, not its move.

## Recutting an export

When the only source is one of his finished films: run `selects.py <film> --cuts --out dir` (it prints the cut
list and no moment crosses a cut) and take in/out points from that list; a cut can fall between two tiles of
a sheet, so check a pick with `probe.sh --dense 10 --from S --to S`. Expect
the "flat picture" warning, matte blacks and faces near black (`BLACK EASED`, "face under 40"): say so to Joe.
Look for burned-in text on the dense sheets: trim around it, never add a second title over it, and bound snapped
cuts with `in_min`/`out_max`. If the track already holds the speech, keep `"nat": 0` on those clips (no
captions, no ducking) and do not put `filter_until` across the line; rule 2's setup check then only WARNs.
If the spoken clip already has subtitles in the picture, set `"subs_in_picture": true` on it (with `"nat": 1`
when the film has no other music under it): no captions are drawn over them and rule 5 stops asking for any.

## Showing the work inside Claude Code (Joe's preference)

Build the page with `review.py` (step 9) and send it with SendUserFile (`display: render`). It is laid out
like a video editor: viewer, the `"why"` of the cut under the playhead, cut list, Rules tab, and a timeline
with song sections, drops, titles, thumbnails, waveform and SFX. The edit list and the film must be the same
edit. Send one at each stage: **Selects** (with the `selects.py` sheets), **Rough cut**, **Graded cut**,
**Final**, with a line on what changed since the last.

## Showing the work in Resolve (only if he asks)

Joe's free DaVinci Resolve cannot be driven from outside. `to_resolve_lua.py <edl.json> <out.lua>` writes a
script he runs from Workspace > Scripts: it rebuilds the cut with LUTs, and markers for titles, sound effects,
splits, grids and retimes. `to_resolve.py` writes a plain EDL as a fallback. He sets the project frame rate
first. Neither is confirmed in his Resolve: ask how it went.

## Limits to state plainly

- The Four Editors transitions and titles are Resolve templates (`.drfx`) and cannot run here; titles and
  transitions are built in ffmpeg.
- The LUT and motion packs are licensed and this repo is a public site: never commit them.
- Nothing here posts to Instagram. Joe uploads the file himself. The `instagram` preset is untested on a real
  upload: ask him to post one test privately and say how it looks.
- Untested on real material: the looks on raw footage, S-Log3, HLG/PQ, the speech clean-up, captions and
  ducking on a real spoken line, the Resolve hand-off, the sound kit by ear, the `selects.py` ranking and
  quiet passages against an editor's picks, beat grids against tapped beats, the local face lift on a face
  that moves. Nothing detects subtitles already in the picture: look, and set `subs_in_picture`.
