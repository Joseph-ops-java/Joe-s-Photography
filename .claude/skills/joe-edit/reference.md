# Joe edit: reference

Look-up detail for `SKILL.md` (the workflow) and `rules.md` (the limits). Nothing here is a step: SKILL.md says
when to open which part. Three sources of truth, in this order when they differ: the code (`render.py -h` is the
full edit-list syntax and validates every key), `rules.md` for limits, this file for explanation.

Contents: 1 Edit list · 2 Recipes · 3 Looks and grade · 4 Delivery and frame rates · 5 Photo films · 6 Sound ·
7 Warnings · 8 Environment · 9 Recutting an export · 10 Resolve hand-off · 11 Untested · 12 Intake tools and
their files · 13 Music files

## 1. Edit list

One JSON file. Times are seconds. An unknown key is an error; `"why"`, `"note"`, `"notes"`, `"section"`,
`"stage"`, `"id"`, `"tags"`, `"label"` and any key starting with `_` are free text. Relative paths are looked up
in the working directory, then beside the edit list; a relative `"out"` is written beside the edit list.

### Top level

| Key | Default | Meaning |
|---|---|---|
| `out` | required | File to write (`.mp4`, `.mov`, `.m4v`). Scratch folder; `film/` only for approved films. |
| `format` | `"native"` | `native` = shape and frame rate of the footage holding the most seconds, 1080p-1440p. `wide` = 1920x1080. `reel` = 1080x1920. |
| `fps`, `size` | from footage | Overrides. `fps` 1-60, a number or `"30000/1001"`; `size` `[w, h]`, even. |
| `deliver` | `["master"]` | Any of `master`, `instagram`, `youtube`; extra files are `name.<preset>.mp4`. |
| `look` | `"club"` | Default look: `club`, `room`, `street`, `none`. |
| `looks` | style.json | Per-edit overrides of look keys (section 3). |
| `pregrade` | `"auto"` | Whole-film answer to "is the source already graded" (section 3). |
| `lufs` | -14 | Loudness target, one static gain; a limiter only if peaks need it. |
| `beat` | none | `0.469` or `{"period", "offset"}`: beat grid for a clip's `"punch"`. |
| `font` | shipped Bebas Neue | Title font file. |
| `sfx_dir` | env `JOE_SFX` | Kit folder where the sign-off finds `impact.wav`. |
| `signoff_clip` | none | Joe's tag file for every sign-off card (see "Gaps and cards"). |
| `music`, `clips`, `sfx`, `titles`, `captions` | | Below. |

### music

| Key | Default | Meaning |
|---|---|---|
| `src` | required | The track. |
| `start` / `at` | 0 / 0 | Offset into the track / timeline time it starts. `at - start` = drop on the timeline minus drop in the track. |
| `gain` | 1.0 | |
| `fade_in` / `fade_out` | 0.02 / 0.6 | Seconds. `fade_out: 0` = hard stop (a loop: ask Joe). The film always ends on a 10 ms fade. |
| `duck` | 10 | dB the music drops under speech clips (0 = never). |
| `sfx_duck` | true | 2.5 dB dip for about 0.1 s under the attack of a hit; never under a riser, whoosh or tail. |
| `mute` | none | `[[from, to]]` drop-outs (the hole). 5 ms down-ramp on the start, full level on the end. When the track's own hit starts up to 45 ms before the end, the mute ends just before the hit and the render says so. |
| `filter_until` | none | Music muffled (low-passed) until this time, opening over 0.15 s. |
| `filter_hz` | 900 | How muffled: cutoff in Hz, 200-4000. Under about 500 a phone speaker plays almost nothing, so the opening is silent on a phone; `sound_qc.py` `opening` measures it. |
| `tape_stop` | none | `{"at", "dur": 0.6, "resume"}`: slows to a stop, silent, optionally back in at `resume`. |
| `guide` | false | Timing guide only: left out of the file. Speech and effects stay, levelled alone to `lufs`. The result is a picture lock. |

### Video clip

`{"src", "in", "out"}` plus:

| Key | Default | Meaning |
|---|---|---|
| `speed` | 1.0 | Constant speed. Not with `ramp`. |
| `ramp`, `ease` | none | `[[seconds after in, speed], ...]`; `ease: true` glides. |
| `reverse`, `freeze` | off | Backwards (clip under 6 s); hold the last frame (seconds or `{"dur", "flash"}`). Joe's say-so. |
| `nat` | 0 | Natural sound 0..1. 0.5 or more = speech (cleaned, music ducks). Not on ramp/reverse; 0.25x-4x speed only. |
| `a_lead`, `a_tail` | 0 | Sound starts before / runs past the picture. |
| `duck` | 10 when `nat` >= 0.5 | Music duck under this clip, dB. |
| `subs_in_picture` | false | The source already shows subtitles for this line: no captions drawn, rule 5 stops asking. |
| `fit` | `"cover"` | `cover`, `pillar` (inside black), `fisheye`; photos also `blur`. |
| `focus`, `focus_y` | 0.5 | Crop centre 0..1 when the frame is cropped (9:16, panels). |
| `look` | film's | Per-clip look. |
| `face` | none | `[x0, y0, x1, y1]`, 0..1 of the SOURCE frame: the clip is exposed for it. `false` = looked at, nothing to expose for; faces are still found, read and warned about. |
| `faces` | detector | More boxes the shot is about; each gets its own local lift (also on a `"face": false` clip), and a photo move keeps them in frame. `false` = only `face`. `faces.py --all` prints candidates. |
| `pregrade` | `"auto"` | `"auto"`, `false` (camera original, full look), `true` (graded, smallest share) or a share 0..1. |
| `scene` | none | Clips with the same label share one exposure. Same room and light only. |
| `denoise` | by look | `off`, `light`, `strong`, `hero`. |
| `log`, `input_lut` | none | `"slog3"` or your own LUT file. HLG/PQ convert by themselves. |
| `fps_mode` | none | `"blend"` (frame-blend another rate: smoother, softer) or `"flow"` (optical-flow slow motion; plain slowed clip only). |
| `fx` | none | `bw`, `flash`, `strobe`, `shake`, `invert`, `cctv`, or a list. |
| `punch` | none | 0..1 zoom pulse on every beat (needs `beat`), else once at the head. Joe's say-so. |
| `trans`, `trans_dur` | hard cut, 0.2 | `whip`, `whip-right`, `whip-up`, `whip-down`, `dissolve` INTO this clip. |
| `snap`, `in_min`, `out_max` | | For `snap.py` only (section 2). |

### Photo clip

A still (`.jpg .png .webp .tif .bmp`) is a clip on screen for `out - in` seconds (`in` normally 0). No `speed`,
`ramp`, `reverse`, `freeze`, `nat`. It takes `face`, `faces`, `scene`, `look`, `fx`, `trans`, `punch`,
`pregrade`, `fit`, `focus`, and:

| Key | Default | Meaning |
|---|---|---|
| `move` | `"hold"` | A name or an object; section 5. |
| `subject` | none | Box or list of boxes: what the shot is about besides faces. Framing and moves hold it. |
| `keep` | found faces + `face` | What the framing may never crop; `false` = frame on the middle. |

### Gaps and cards

- `{"black": d}` gap; `{"bars": d}` colour bars. A gap takes only `black`/`bars`, the `signoff*` keys and free text.
- Hole: `{"black": d, "why": "hole: ..."}`, at most 0.3 s, ending on the drop frame, same span in `music.mute`.
- Sign-off: `{"black": d, "signoff": "JOE SAW THIS"}`, d 1-4 s, with optional
  - `signoff_in`: `"auto"` (default), `"pop"`, `"fade"`. Auto: white pop with an impact (if a kit is found) only
    when the second before the card is within 6 dB of the film's loudest 3 s; else a 0.5 s fade up from black,
    no impact. With no music it fades.
  - `signoff_out`: seconds 0-2, 0 = hold to the last frame. Default 0.4 or a quarter of the card if shorter; an
    asked value is capped at half the card.
  - `signoff_clip`: Joe's tag as a video or image, a path or `{"src", "in", "nat"}`. Shown whole on the black in
    place of the text (a video fitted to the frame, an image never enlarged); its sound sits 3 dB under the
    music's loudest second, times `nat` (default 1). A clip shorter than the card holds its last frame.

### burst, split, grid

- `{"burst": [{"src", "in"}, ...], "frames": 3, "at": t, "flash": false, "look"}`: each entry exactly `frames`
  frames. `at` = the hit the burst ends on (the clip before is trimmed or extended). `flash: true` puts a white
  pop on the next clip: the film's one flash.
- `{"split": [a, b, c], "dur", "stagger": 0, "bleed": false, "look"}`: two to four vertical panels on black;
  `bleed: true` fills edge to edge with hairline gutters.
- `{"grid": [a, b, c, d], "dur", "stagger"}`: exactly four cells; `stagger x 3` must be under `dur`.
- An entry takes `src`, `in`, `speed`, `look`, `focus`, `focus_y`, `face`, `faces`, `subject`, `keep`, `move`,
  `scene`, `fx`, `fps_mode` (not `flow`), `fit`, `denoise`, `log`, `input_lut`, `pregrade`. Other clip keys are
  ignored with a warning.

### sfx, titles, captions

- `sfx`: `[{"src", "at", "gain"}]`, `at` on the final timeline.
- `titles`: `[{"text", "start", "end", "pos": "left"|"right"|"center"|"sub", "y", "anim", "size", "color", "sub"}]`.
  `y` 0.04-0.96 (default mid-height; `sub` at 0.80). `anim`: `fade` (default), `pop`, `rise`, and `stagger`,
  `wipe`, `lowerthird` (need Node + Playwright; else drawn as `rise` with a warning). `color` `"#RRGGBB"`.
- `captions`: `{"words": {"<clip src>": "<word file>"}, "max_words": 3, "color", "size", "y": 0.84}`. Drawn only
  on clips of that source with `nat` above 0. Word-file shapes: `captions.py -h`.

## 2. Recipes

- **End card.** Joe's own card is a small tag (JOE in a coloured box, SAW THIS, a leader line) that the renderer
  cannot draw. In order of preference: his tag file as `"signoff_clip"`; a 1-4 s clip of the card cut from one
  of his exports (`"look": "none"`, `"nat": 0`, `"why": "endcard: ..."`); the plain text card, which is a
  stand-in (say so and ask for a clean clip of the tag). `--check` prints how the card arrives and why.
- **Flash.** A 0.04-0.12 s clip of blown-out source frames with `"look": "none"` (`flashes.py` prints it; look
  at runs marked BRIGHT, NOT BLOWN first). Only when it finds none: `"fx": "flash"`. A burst's `"flash": true`
  is also the one flash; do not add another on the drop image.
- **Strobe run.** `{"black": 0.06}` gaps (0.04-0.12 s) between 0.12-0.2 s clips, each `why` starting `strobe:`.
- **Lo-fi insert.** A real phone or CCTV clip with `"fit": "pillar"`. `"fx": "cctv"` is a stand-in with invented
  camera text: only on a shot that could pass for a fixed camera.
- **Title on a bright picture.** The renderer warns. Move it with `"y"` (0.12 = top, 0.88 = bottom) onto a dark
  part, off faces and lettering; do not enlarge it. With a bright spoken hold as the opening shot this is the
  fix: the title still starts in the first 3 s. The right-hand entry is the date or the place only.
- **Captions.** Only for spoken lines that carry a joke or the story, on clips with `"nat": 1`.
- **Beat snap.** Where a cut has nothing to protect and `snap.py <edl> b.json` shows it more than about 40 ms
  off, mark the incoming clip `"snap": true` (or `"beat"`, `"half"`, `"down"`) and run
  `snap.py <edl> b.json --write <new.json>`: only that cut rolls. A roll uncovers source frames nobody chose:
  bound it with `"in_min"` / `"out_max"` (source seconds) next to a flash, burned-in text or the end of a take,
  and look at the frames it lists. Never snap the drop cut. Ignore the grid when `confidence` is under 0.45 or
  `bpm` is null. Other flags: `--tol` (0.12 s), `--grid`, `--cuts i,j`, `--selects`, `--force`.
- **9:16.** Only on request: `"format": "reel"`, `"focus"` per clip from `selects.json`, check every shot.
- **Transcript by hand.** `[{"text": "hello", "start": 1.2, "end": 1.48}, ...]`, seconds of the source file.
  Phrases break at a pause over 0.3 s, after `. ! ?`, at a new `"speaker"`, or at `"break": true`.

## 3. Looks and grade

One grade, applied by the renderer. Chain per clip: BT.709 → denoise → black point (darkest 0.5% pulled toward
8/255, never raised) → face lift (mid-tones, black pinned, hue kept) → local face lift → LUT at `strength` →
halation → black trim and a soft ceiling at 245 → saturation → sharpen → grain → vignette (not on split or grid
cells). `"look": "none"` skips all of it.

The local face lift is an exposure gain of at most 1.6 (`grade.spot`) through a feathered oval, less where the
ring round the face would rise more than 8 levels (`grade.halo_max`): a face at 27 ends near 44 and is warned
about, since more lift fogged the face and lit the wall behind it. A listed box the detector never confirms on
video is lifted at half strength. To lift one small face without brightening the whole picture for it, list
its box in `"faces"` and set `"face": false`.

| Look | For | strength | saturation | face_target | halation thr / opacity | sharpen |
|---|---|---|---|---|---|---|
| `club` | dark venue, coloured practical light | 0.5 | 1.08 | 128 | 0.55 / 0.4 | 0 |
| `room` | lit interiors, pre-drinks | 0.5 | 1.05 | 120 | 0.8 / 0.2 | 0.35 |
| `street` | night exteriors | 0.5 | 1.0 | 132 | 0.7 / 0.28 | 0.35 |

All three: grain 4, vignette 0.2. Override keys in `"looks"`: `lut` (path relative to `JOE_LUTS`), `strength`,
`saturation`, `face_target`, `denoise`, `sharpen`, `deband`, `grain`, `vignette`, `halation` `{"threshold",
"opacity", "sigma", "tint"}`, `curves`, `for`. Limits are in `rules.md` rule 4. Never `club` on a lit room.

**The frame-wide face lift.** With a `"face"` box the clip is exposed so that face reaches the look's
`face_target`. A face at source luma 75 or more is only kept at its level; between 60 and 75 the target fades.
A wrong box (a background face, a dark corner) exposes the shot for the wrong thing: check them. In a `"scene"`
the lift comes from the median of the scene's boxes. A dark face in an already bright frame is lifted through a
soft window around the face and a quarter elsewhere. A dark face close to the frame's black gets the black
point eased instead (`BLACK EASED`: that shot goes milky, prefer another take). The lift is capped: it does not
make a silhouette readable.

**The local lift (every face).** After the frame-wide exposure, any face that would end under 60
(`grade.face_floor_aim`) is raised through a feathered oval on its box: shadows only (levels under 5 untouched,
nothing above 60% changed), black and the rest of the frame stay. It covers the clip's `face`, the boxes in
`faces`, and faces the detector finds on most of the clip that are not much smaller than the largest. On video
the oval follows the face (sightings every 0.25 s joined into a track). Small dark found faces on the frame's
black are not lifted (the detector is often wrong there) but are warned about: add the box to `faces` if the
shot is about them. Needs onnxruntime; without it only fixed boxes are used.

**The floor.** `levels` warns on a face under 50 (`grade.face_floor`), under 40, or within 8 levels of the
frame's black. Why 50: on the two films it was tuned on, the five faces judged too dark measured 40-44 and the
darkest unflagged face 53; glare on a phone at low brightness is worth about code 38. Not validated on a phone.

**Graded sources (`pregrade`).** The look assumes camera originals. Per source the black floor is measured
(darkest 0.5% of luma over a few frames): from a floor of 10 to 22 the share of the look (LUT strength,
saturation, halation, sharpen, grain, vignette) falls from 100% to 35%; a file written by an editor or encoder
starts 4 levels earlier. Black point, face lifts and the ceiling always act. Each decision prints as
`pre-grade:`. Only a lifted (matte) black can be measured: a grade with deep blacks reads as a camera original,
so set `"pregrade": true`. Photos of one shoot can get different shares: when neighbours then differ, set one
share for the film. Measured floors of Joe's four exports: 26, 16, 16, 9.

**Limits of taste.** LUT strength never above 0.7. Blacks near true black, not matte grey: lifted noisy
shadows turn to blocks on Instagram. Venue colour stays on skin. Grade camera originals: re-grading a finished
export stacks two grades (the renderer warns `flat picture` and scales the look down).

**Provisional.** Every LUT, strength and face target was tuned on Joe's finished exports. On the first raw
shoot follow `looks_provisional` in `style.json` (about 10 clips per scene type, with the look and with
`"look": "none"`) and tell Joe the grade is a first pass. Grain does not survive a draft encode.

## 4. Delivery and frame rates

| Preset | What | Settings (style.json `delivery.presets`) |
|---|---|---|
| `master` | Site and archive, default | crf 17, cap 60M, no B-frames, AAC 256k |
| `instagram` | Upload file | crf 18, cap 10M, short side capped at 1080 (16:9 stays 1920x1080), level 4.2, AAC 256k |
| `youtube` | Upload file | crf 16, cap 16M (24M above 30 fps), AAC 384k |

Every preset: x264 `slow`, a keyframe on the first frame of each shot (`key_on_cuts`), no B-frames, and
`ipratio=1.0` only when grain on the film's flat areas measures 1.5 code levels or more (`x264_grain`,
`grain_from`; the render prints `encode: grain ... measures N` only when it is). Preset keys: `preset`, `crf`, `maxrate`,
`gop_s`, `bframes`, `key_on_cuts`, `tune`, `x264`, `x264_grain`, `grain_from`, `max_short`, `level`, `audio`.
The measurements are in `delivery.encode_notes`. The YouTube preset deliberately departs from YouTube's
half-second keyframe and 2 B-frame guidance (both pulsed grain here). Neither upload preset has been tested on
a real upload. A draft is half size, quick encode, first deliverable only, `<name>.draft.mp4`.

**Mixed 50 and 60 fps footage.** Decide at `--check`. By default the film runs at the rate holding the most
seconds; at 60 every 50 fps shot repeats one frame in six. Cleaner: film `"fps": 50`, silent 60 fps clips at
`"speed": 0.8333` (every frame once, 17% slower, not slow motion), `out` = `in` + seconds on screen x 0.8333.
A spoken clip cannot be slowed: it drops frames or takes `"fps_mode": "blend"`.

**Slow motion.** `speed` 0.5-0.8 from 50/60 fps footage. In a 50/60 fps film, half speed shows each frame
twice. `--check` reads each slowed clip: whether the file's frame rate is real (pictures repeated, or 60 fps
already converted to 50: a heuristic), a test of optical flow on the clip itself (real frames rebuilt from
neighbours; limits 0.3% torn 16 px blocks overall, 1% on the worst frame, 1% in the face box), and
`Best here: ...`. Options: keep the doubled frames and say so in the `why` (the usual answer: a frame shown
twice at 50 fps moves exactly like that shot in a 25 fps film); or `"fps_mode": "flow"` only where it measured
clean (it failed on three of the first four real clips; at speed 1 or more it does nothing and is warned; a
clip it cannot test is called UNTESTED). Do not lower the film's `"fps"` for a slowed clip: tried on one
film, the slowed shot looked the same and every full-speed shot lost half its frames (largest step in a pan
1.5 times bigger; a 50 fps export that was once 60 fps then steps 2-3-2). Where Joe asks for another rate
anyway: a burst's `frames` halve, and every hole and clip length must be a whole number of the new frames.
The renderer rounds each segment to whole frames and prints `whole frames:` where it did; re-set the lengths
yourself so the drop stays on its frame. `rules_check.py` counts the clip as slow motion at either rate. A
sound that leads into a hole (a swell) ends on the hole's start, not on the hit.

## 5. Photo films

- **Selects.** `selects.py <photos...> --out dir` writes `photos.json` and `photos-NN.jpg` (20 a page, every
  photo up to 200): rank by sharpness on the face, faces, exposure. Each photo carries `face` (the main one)
  and `face_boxes` (every face found, with its luma: paste the others into `"faces"`). It names the photos
  with no face found: look at them, a back-lit profile is not seen as a face and gets no flag. Flags: `soft`, `black`, `blown`, `face-dark`, `face-silhouette`,
  `portrait`, `near-duplicate`. It prints `series` (the same frame taken again: a ready-made burst), `people`
  (P1, P2...: photos that seem to show the same person, judged by clothes colour under a face, so people
  dressed alike share a group: a hint) and a `spread`: a running order in which neighbours share neither.
- **Moves.** `hold` (default), `push`, `pull`, `pan`, `drift`, `rotate`, `punch`, or an object
  `{"type", "amount", "dir", "from", "to", "tight", "rotate", "ease", "at"}`. `from`/`to` take `"full"`,
  `"face"`, `"center"` or a box and make a path. Default amount: 3% a second + 2%, between 4% and 14%, lowered
  where it would cut a head. `punch` stands, then jumps in at `"at"` seconds (default half way, size 0.15): at
  most two per film, on the drop. Under 0.8 s, hold. Every move but `hold` crops: a photo whose subject
  reaches two opposite edges (a hood at the top, a bottle at the bottom) holds, and the punch goes to a
  neighbour. On a held photo in a frame of its own shape a `subject` box changes nothing (`--check` says so).
- **Framing.** Heads stay in frame with room above for a hat or hood (`keep` overrides). With a `subject` box,
  punch and push aim at faces and subject together and stay wide enough for both. `--check` prints each move
  (`push 1.00>1.08x ...`) and warns where a face, `faces`, `keep` or `subject` box is cut, headroom is lost, a pan has
  no room, or a framing is `upscaled`. Look at those stills.
- **Split and grid panels** are narrow. A photo panel slides to hold the most faces whole; a video panel
  centres on `face`/`faces`. When faces cannot fit, `--check` warns `split: ... 2 kept whole, 1 cut` and says
  whether fewer panels would hold them, with the boxes it counted as faces (check them on the photo: the
  detector can see one where there is none): swap the photo for one of a single person, or drop a panel. `focus`
  overrides and is named when it causes the cut. In a photo film give the split `"bleed": true`: the default
  black borders read as a template.
- **Portrait photo in a landscape film:** whole on a blurred fill (`"fit": "blur"`, default), `"pillar"`, or
  `"cover"` (cropped). Never stretched.
- **Stutter** = a `burst` of stills.
- Photo-only films run at 25 fps in the photos' shape (3:2 gives 2160x1440; `"fps": 30` among 30 fps material).
  "Native" is the shape most of the screen time has: in a film mostly of portrait photos a split turns into
  rows; set `"size"` to fix the frame. A 30 s photo film renders in about 3 minutes. Grain runs at full
  strength on photos whatever the pre-grade share, so a held photo is not a frozen picture.
  Photos Joe already edited carry his grade: `"pregrade": true` on the film, so every photo gets the same small
  share of the look and dark faces are still lifted. Left on `"auto"` only the photos with a lifted black are
  found (8 of 30 on one set) and `--check` says the photos disagree. `"look": "none"` skips the face lifts too.
- `to_resolve*` place a photo, not its move.

## 6. Sound

- **Effects kit** (`sfx.sh <dir>`): whoosh, whoosh_rev, impact, subdrop, riser (3.0 s), swell (1.5 s), shutter,
  tick; all peak-normalised to -3 dBFS. `riser.wav` at hit minus 3.0 s, `swell.wav` at hit minus 1.5 s;
  `impact.wav` or `subdrop.wav` on the drop; `whoosh.wav` under a whip. Prefer a real pack if Joe gives one.
- **What the renderer does by itself:** takes a constant offset out of the music (and says so), ends a mute
  just before the track's own hit, fades the first 30 ms and last 10 ms, limits only when the encoded peak
  would pass -1 dBTP.
- **`sound_qc.py`** reads the encoded file; with `--edl` it rebuilds the mix's parts (music, speech, effects)
  with the renderer's own code to compare them. Exit 1 on a FAIL. Checks: `clipping` (3+ samples at full scale: FAIL), `flat-tops` (clipped, then
  turned down: WARN; with `--edl` also in the music file), `dc` (offset over 0.3%), `channels` (one side over
  20 dB down), `mono` (fold-down loss, correlation, and the worst quarter second), `start`, `opening` (sound
  above 500 Hz in the first 3 s), `clicks` (single-sample clicks at 4 times their surroundings or more, also
  inside loud music; dead spots of 2-80 ms; with `--edl`, every sound edit point), `mix` (`--edl` only: the
  film's sound against the rebuilt mix second by second, so a splice or a slip of over 12 ms shows), `hole`
  (really silent; a note chopped in the 80 ms before it; where the hit lands), `gaps` (silences of 80 ms or
  more not in the edit list), `drop` (2 s after against 2 s before, full
  range and above 500 Hz: under 4 dB in both = WARN, bass only = NOTE), `effects` (each against the music:
  over -6 dB heard, under -15 dB masked: a NOTE, since the effect is then not heard on a phone), `speech` (voice against music at 300-3400 Hz: 10 dB clear, under
  6 dB WARN), `ending` (cut dead = WARN unless `fade_out: 0`). `--sections` gives the drop; `--drop T` sets it.
- **Tell Joe once:** his exports are louder than platforms play them (-8.7 to -12.8 LUFS) and three of four
  peak above 0 dBTP, which can distort on Instagram.

## 7. Warnings

Printed by `--check`, a draft and a render, after `note:` or `warning:` (the `levels` and `exposure` lines sit
in the render summary). Fix, or say in the report why it stays.

| Line starts | Means | Do |
|---|---|---|
| `exposure: ... face 34>53` | Face before and after the grade; `+local lift on N face(s) (41>60 found, 27>44 at full strength)`; `whole picture x1.32` = the frame-wide lift. | Read. |
| `exposure: ... the whole picture is brightened N%` | Done for a `face` box under 1.2% of the frame. | Box to `"faces"`, `"face": false`. |
| `faces: ... the detector never finds a face in the listed box` | The box may be a guess: lifted at half strength, standing still. | Look at the still; fix or drop the box. |
| `BLACK EASED` | A face sat on the frame's black; black stays raised on that shot. | Prefer another take. |
| `levels: ... darkest 1% is N` | Milky blacks (over 20). | Check `pregrade`, the look, the take. |
| `levels: ... brightest 1% is N` | Clipped (over 250). | Lower strength; `"look": "none"` only for a flash. |
| `levels: ... under the floor of 50` | Face dim on a phone. | Give `face`/`faces` boxes; another take. |
| `levels: ... under 40` / `a silhouette` | Too dark / no grade recovers it. Also for found faces and `"face": false` clips. | Another take, or accept and say so. |
| `edges:` | A black bar or wedge at the frame edge with picture beside it. | Look at the frame: a move or crop left the picture. |
| `split:` / `grid:` | A panel cannot hold its faces. | Swap the photo or drop a panel. |
| `photo:` / `upscaled:` | A move cuts a `subject`/`keep` box or loses headroom; a framing shows too few pixels. | Lower `amount`; pick a larger photo. |
| `pre-grade:` | The share of the look a graded source got. | Override with `pregrade` if wrong. |
| `flat picture:` | Black and white both far from the ends: log footage, or an export graded twice. | `"log"`, or accept on a recut and say so. |
| `mixed frame rates:` | 50 and 60 fps in one film. | Section 4. |
| `slow motion:` | Frames repeat, or a file's rate is not real; ends with `Best here:`. | Section 4. |
| `music ends at` | The track stops before the film does. | Longer track or earlier `start`. |
| `variable frame rate:` | A phone dropped frames (or the file joins two rates): read at its nominal rate, laid on the film's frames by time, held frames where pictures are missing. | Look at the shot. |
| `interlaced:` | Each frame is split into its two pictures (1080i25 becomes 50 pictures a second). | Look at a frame with movement for comb lines. |
| `frame rate: the footage reads as` | The footage's rate is not one films are played at. The film takes a whole multiple of it when there is one (15 to 30, 12.5 to 25, 20 to 60: every picture held equally), else the nearest. | `"fps"` to choose. |
| `length: the film runs` | Over 10 minutes. | Check in/out for a typing slip. |
| `kinetic titles need` / `title "...": the animated ... could not be made` | No browser for the animated title (or it hung): drawn plain. | Install Node + Playwright, or accept. |
| `title "...": the picture under it is bright` | | Move with `"y"`. |
| `nat:` / `captions:` | Sound or captions that will not be made, and why. | Fix the clip. |
| `end card at T s ...` | How the sign-off arrives and why. | `signoff_in` to override. |
| `end card: ... its last N s are cut off` / `"signoff_clip" is set on the film but no clip is a sign-off card` | The tag is longer than its card / never shown. | Lengthen the black; add `"signoff"`. |
| `"subject" changes nothing here` | The photo is held whole. | Nothing, or give it a move. |
| `sign-off has no impact sound` | No kit found. | Set `sfx_dir`. |
| `hole a-b s: the music's hit starts N ms before` | The mute was ended early to keep the hit whole. | Nothing; or move the hole. |
| `a constant offset of N% ... taken out` | The track carried an offset. | Nothing. |
| `encode: grain ... measures N` | The grain option set was used (printed only then; no line = the plain options). | Nothing. |
| `LUT not found` | `JOE_LUTS` unset or wrong; a full render stops. | `luts_fetch.sh`. `--no-luts` is never delivered. |
| `faces:` / `photo framing:` | The detector is unavailable: no tracking, no found faces, photos framed on centre. | Install onnxruntime or give boxes. |

**Errors** (one line after `render.py:`; `--check` stops on the same ones as the render, exit 1):

| Says | Means | Do |
|---|---|---|
| `would write over a file it reads` | `out`, its draft or a preset name is a source, the music or an effect. | Change `"out"`. |
| `This is what an incomplete download looks like` / `the file is incomplete` | A clip cannot be decoded where the edit uses it, or the music or an effect has no more sound before the film stops using it. The file still opens and states its full length. | Fetch it again; compare sizes. |
| `not enough disk space for this render` | The temp folder cannot hold the lossless parts (about 0.6 bytes a pixel a frame under a look with grain). Checked before the first clip and again, from the parts' real size, as they finish. | Free space or point `TMPDIR` elsewhere. |
| `the key "x" is written twice in one object` | JSON keeps only the last one silently. | Remove one. |
| `FAILED stopped by SIGTERM` (stderr) | The run was stopped: no ffmpeg is left, the temp folder is gone, an older film of that name is untouched. Exit 128 + the signal. | Run again; finished clips come from the cache. |

A render prints progress on stderr (stage lines, `clips 12/36`) and ends with `DONE <files>` or `FAILED
<reason>`; stdout is the report. The film is written as `<out>.part<ext>` and moved into place when whole.

`qc.py` and `sound_qc.py` print PASS / WARN / FAIL / NOTE lines of their own (exit 1 on a FAIL). For a program,
`qc.py <film> --json` prints the same as one JSON object (`ok`, `fails`, `checks` with name, status and text, and
`values`: the measured loudness, true peak, range, size, rate, silent and black stretches), and
`render.py <edl> <film> --levels --json` the levels table (`rows`, `warnings`, `notes`); nothing else is on stdout. `qc.py`
`WARN edges`: a black bar of any depth (matte too) along a whole side on most of the film, a letterbox; a bar
on a few frames is a NOTE. "Tasteful" for the end card means the automatic choice: no pop after a quiet ending.
`cuts.py --sheet` shows the card where it stands, not its fade.

## 8. Environment

`JOE_LUTS` (the LUT pack: its root or any folder inside), `JOE_CACHE` (clip cache, default
`<tmp>/joe-edit-cache`) and `JOE_CACHE_GB` (default 4), `JOE_SFX` (kit folder), `JOE_FACE_MODEL` (default
`models/yunet.onnx`), `JOE_VAD_MODEL` (default `models/silero_vad.onnx`), `JOE_PLAYWRIGHT` (module folder for
animated titles). Unchanged clips come from the
cache; `--no-cache` re-encodes all. `--keep` keeps the temp folder.

## 9. Recutting an export

When the only source is a finished film: `selects.py <film> --cuts --out dir` prints the cut list and lets no
moment cross a cut; take in/out points from that list. A cut can fall between two sheet tiles, so check a pick
with `probe.sh <film> <dir> --dense 10 --from S --to S`. Expect `flat picture`, matte blacks, `pre-grade:` at a
reduced share and faces near black (`BLACK EASED`, "under 40"): say so to Joe. Look for burned-in text on the
dense sheets: trim around it, never put a second title over it, and bound snapped cuts with `in_min`/`out_max`.
If the track already holds the speech, keep `"nat": 0` on those clips (no captions, no ducking) and do not put
`filter_until` across the line; rule 2's setup check then only WARNs. If the spoken clip already has subtitles
in the picture, set `"subs_in_picture": true` (with `"nat": 1` when the film has no other music under it).
Nothing detects burned-in subtitles: look. A burned-in title counts for rule 5 though no check sees it.

## 10. Resolve hand-off (only if he asks)

Joe's free DaVinci Resolve cannot be driven from outside. `to_resolve_lua.py <edl.json> <out.lua>` writes a
script he runs from Workspace > Scripts: it rebuilds the cut with LUTs, and markers for titles, sound effects,
splits, grids and retimes. `to_resolve.py <edl.json> <out.edl>` writes a plain CMX3600 EDL as a fallback. He
sets the project frame rate first. Neither is confirmed in his Resolve: ask how it went.

## 11. Untested on real material

The looks on raw footage; S-Log3, HLG/PQ; the speech clean-up, captions and ducking on a real spoken line; the
`sound_qc.py` speech check (no test film had a spoken clip); the Resolve hand-off; the sound kit by ear; the
`selects.py` ranking, quiet passages and same-person groups against an editor's picks; beat grids against
tapped beats; the local face lift on a face that moves (never watched in motion); the face floor on a phone;
`signoff_clip` with Joe's real tag (synthetic tags only); the `instagram` and `youtube` presets on a real
upload; the pre-grade thresholds against camera originals; the frame-rate heuristic at `--check`. Also only
ever run on synthetic or re-encoded clips: interlaced, variable-rate and transport-stream sources; the `shaky`
(shake, sway) and `soft` (`edge_px`) thresholds; speech candidates on raw camera sound; a real change of tempo
(`segments`, `unreliable`) on a real track; `drive_fetch.sh` against Drive itself; a disk that really fills.

Known blind spots of the checks: `sound_qc.py` does not find a click under 4 times its surroundings inside loud
music, nor a splice without `--edl`; the pre-grade measure cannot tell haze from a matte grade (a camera-tagged
file gets half the reduction and the line says it is a guess); `rules_check.py` sees no burned-in title; the
`people` groups go by clothes colour and miss the same person in other clothes or light, so check neighbours
on the sheet; `levels` reads a listed box that the detector never confirms where the box was drawn.

## 12. Intake tools and their files

- **`drive_fetch.sh <fileId> <out> [size]`** writes `<out>.part` until the file is whole, resumes a dropped
  transfer, and keeps `<out>.id` (a fingerprint, not the ID) so a second file with the same name is refused
  (exit 3) instead of appended. Exit 4 = not shared or wrong ID, 1 = anything else. A shoot:
  `--manifest files.tsv --dir <shoot> [--jobs 2]`, one `<fileId> TAB <name> [TAB <bytes>]` a line; it checks
  free space first, prints an ok / failed / not-shared table, and a rerun fetches only what is missing.
- **`selects.py`** `--jobs N` (workers, default half the cores), `--no-cache` (read every clip again; analyses
  are otherwise kept per clip in `$JOE_CACHE`), `--fast` (key frames only: camera movement is not measured, so
  nothing is marked `shaky`). Exit 1 only when nothing could be read. HEIC photos need `pillow-heif`
  (`python3 -m pip install pillow-heif`, optional); without it, and for raw files with no JPEG beside them,
  the photo is listed, not read.
- **`selects.json`**: `clips` (an inventory: `camera`, `fps`, `vfr`, `codec`, `bits`, `transfer`, `rotation`,
  `created`, `partial` = decodable only that far), `failed` (`src`, `why`), `moments`, `speech_candidates`
  (`src`, `in`, `out`, `prob`: a voice detector plus a voice-band test; unvalidated, sung vocals fire it),
  `crowd_rises` (the five strongest 1-4 kHz jumps: a cheer, or in an export the drop), `whips` (`t`, `dir`,
  `speed`: whip pans of 20% of the width a second or more; two that travel the same way make a whip cut),
  `quiet_passages` (`--cuts` only). A moment: `in`/`out` (never past the clip's last frame), `take_in`/
  `take_out` (the whole usable take round it), `subject` (movement with the camera's own taken out), `shake`
  (frame-to-frame jitter) and `sway` (a slow swing of the camera's speed), `edge_px` (width of the sharpest
  edges: about 2 in focus, over 3 not), `pan`, `pan_in`, `pan_out`, `face_in`, `face_out`, `scale` (`close`,
  `medium`, `wide`, `no-face`), `pose`, `like` (rank of a better moment with nearly the same picture).
  Flags: `shaky` (shake over 0.3% or sway over 0.4% of the width; never ranked first), `calm`, `soft` (under
  0.7 of the shoot's sharpness, or out of focus by `edge_px`), `rise`, `speech?`, `face-dark`,
  `face-silhouette`, `short`, `quiet`, `loud`. Thresholds come from synthetic footage and one swayed copy.
- **`photos.json`**: `photos` (with `scale`, `pose`, flags `away`, `profile`, `near-duplicate`: a neighbour
  in shooting order shows the same frame, or the same picture sits elsewhere under another name),
  `unreadable` (`src`, `why`; empty files included), `people`, `spread`.
- **`stt_audio.sh --passages <selects.json> <out.mp3>`** joins the speech candidates into one upload and
  writes the map beside it (`p.mp3` gives `p.map.json`); **`--map <p.map.json> <transcript.json> <dir>`**
  turns the transcript back into one `<name>.words.json` a clip, in that clip's seconds. When submitting:
  `keyterms_prompt` = the names and places from the concept, `disfluencies` false, `language_code` set.
- **`probe.sh`** looks for cuts only with `--cuts` (an edited film); 10-bit levels are printed on the 0-255
  scale. **`flashes.py`** prints `skipped <file>: <why>` for a file it cannot read and exits 2 only when none
  could be.
- **`luts_fetch.sh`** also takes a local `pack.zip`; it refuses a destination inside a git work tree.

## 13. Music files

- **`sections.json`**: `bpm` and `beats` are `beats.py`'s for the same file (on a tempo change, the longest
  stretch's, with a warning); `structure_bpm` is this script's own coarse reading, the one sections are counted
  in bars of (it can sit at 2/3 or 4/3 of `bpm`); `tempo_readings` lists the readings drops were searched
  under. `drop_details` per drop: `kind` (`bass-in`, `filter-open`, `pinned`, `found-when-trimmed`,
  `riser-end`, `unconfirmed`), `stable` (found within 50 ms again with the start of the file trimmed),
  `alternatives`, `lead_s`, `grid_offset_ms`, `rejected` (why it is not in `drops`). Warnings to act on:
  "not stable" (check the time before putting the hard image on it); "possible drop" (a `riser-end`: the highs
  climb and cut off while the bass plays on; if the kick plays through the build, that is the drop; at most
  two are listed); "the tempo changes". `--drop T` (repeatable) sets a drop by hand: the sections are cut
  there even where the music stays quiet, with a warning.
- **`beats.json`**: `candidates`, `margin` and `ambiguous` (true = another tempo fits nearly as well: check
  by ear, then `--bpm-hint N`); `downbeat_from` (`drop` when `--sections` anchored bar one, else the
  `kick_accent` guess); `max_drift_ms` (over about 25: the tempo is not steady); `segments` (only on a tempo
  change: one grid per stretch, found for a step of under 1% and for a change of 3-22% held for 24 s or more)
  and `unreliable` (`[[from, to]]`: where one tempo hands over to the next; there is no grid there);
  `onsets` and `hits` (`t`, `band` low/mid/high, `strength`). `--shift-half` moves the grid half a beat.
- **`snap.py`** uses the grid of the stretch under each cut, never moves a cut inside an `unreliable` span,
  warns on `"down"` when bar one is a guess, and with `--grid hits` only reports each cut's nearest onset.
- **`guide.py --bpm B --drop T [--len 40] [--half-time] --out dir`** writes `guide.wav` (a metronome with a
  drop: `"guide": true`, never delivered), computed `sections.json` and `beats.json`, and `sync.txt`.
  `beats.py` reads a fast guide back at half its tempo (174 as 87, `alt_bpm` lists 174).
