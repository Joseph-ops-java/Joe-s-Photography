# Joe edit: reference

Look-up detail for `SKILL.md` (the workflow) and `rules.md` (the limits). Nothing here is a step: SKILL.md says
when to open which part. Three sources of truth, in this order when they differ: the code (`render.py -h` is the
full edit-list syntax and validates every key), `rules.md` for limits, this file for explanation.

Contents: 1 Edit list · 2 Recipes · 3 Looks and grade · 4 Delivery and frame rates · 5 Photo films · 6 Sound ·
7 Warnings · 8 Environment · 9 Recutting an export · 10 Resolve hand-off · 11 Untested · 12 Intake tools and
their files · 13 Music files · 14 Judgement loop and delivery set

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
| `shutter` | `"full"` | `full`: a clip that runs 2x or more averages the source frames each film frame spans (section 15). `sharp`: frames are dropped, as before. Also a clip key. |
| `letterbox` | none | `2.39` or `{"ratio", "open_at", "open_s": 0.3}`: black bars over the whole film; with `open_at` they slide away at that second. Drawn after grain, before titles. |
| `deliver` | `["master"]` | Any of `master`, `instagram`, `youtube`; extra files are `name.<preset>.mp4`. |
| `look` | `"club"` | Default look: `club`, `room`, `street`, `none`. |
| `looks` | style.json | Per-edit overrides of look keys (section 3). |
| `pregrade` | `"auto"` | Whole-film answer to "is the source already graded" (section 3). |
| `lufs` | -14 | Loudness target, one static gain; a limiter only if peaks need it. |
| `beat` | none | `0.469` or `{"period", "offset"}`: beat grid for a clip's `"punch"`. |
| `face` | `passion` | Title family for the film: `passion`, `bebas`, `anton`, `archivo`, `opensans` (section 16). |
| `font` | none | A title font file of your own; used when no `face` is given. |
| `sfx_dir` | env `JOE_SFX` | Kit folder where the sign-off finds `impact.wav`. |
| `ambience` | none | `{"src", "in", "out", "gain": 0.25, "at": 0}`: one bed of venue sound under the film (a room recording). High-passed at 120 Hz, faded 0.25 s at both ends, silent in a hole (`music.mute`). |
| `signoff_clip` | none | Joe's tag file for every sign-off card (see "Gaps and cards"). |
| `music`, `clips`, `sfx`, `titles`, `captions` | | Below. |

### music

| Key | Default | Meaning |
|---|---|---|
| `src` | required | The track. |
| `start` / `at` | 0 / 0 | Offset into the track / timeline time it starts. `at - start` = drop on the timeline minus drop in the track. |
| `gain` | 1.0 | |
| `fade_in` / `fade_out` | 0.02 / 0.6 | Seconds. `fade_out: 0` = hard stop (a loop: ask Joe). The film always ends on a 10 ms fade. |
| `duck` | 10, deepening to 18 | dB the music drops under speech clips (0 = never). Left out, the duck deepens by itself until the line stands 12 dB over the music in 1-4 kHz; written, it is used as written. Released BY the next protected time (section 6). |
| `duck_mid` | 0 | dB taken off the music's speech band (300-4000 Hz) under speech, on top of `duck`: the bass keeps going. |
| `sfx_duck` | true | 2.5 dB dip for about 0.1 s under the attack of a hit; never under a riser, whoosh or tail. |
| `mute` | none | `[[from, to]]` drop-outs (the hole). 5 ms down-ramp on the start, full level on the end. When the track's own hit starts up to 45 ms before the end, the mute ends just before the hit and the render says so. |
| `filter` | none | The setup filter: `{"until": t, "type": "band", "from_hz": 250, "to_hz": 1500, "db": -4, "open_s"}`. `type` is `band`, `lp` (under `to_hz`) or `hp` (over `from_hz`); `db` holds the setup that much down; over the last `open_s` (one `beat`, else 0.4 s) before `until` the band and the level open, and from `until` the track is untouched. The render prints the drop's jump (section 6). |
| `filter_until` | none | Shorthand kept as it was: low-passed at `filter_hz` until this time, opening over 0.15 s. |
| `filter_hz` | 900 | How muffled: cutoff in Hz, 200-4000. Under about 500 a phone speaker plays almost nothing, so the opening is silent on a phone; `sound_qc.py` `opening` measures it. |
| `tape_stop` | none | `{"at", "dur": 0.6, "resume"}`: slows to a stop, silent, optionally back in at `resume`. |
| `tape_stop_lp` | false | With `tape_stop`: the top rolls off as the music slows (16 kHz down to 250 Hz). |
| `throw`, `tail` | false, the hole less 60 ms | Option, Joe's say-so: the last 0.3 s before each hole ring on into it through a reverb for `tail` seconds, gone 60 ms before the drop. Rule 3's hole is silent by default; `sound_qc.py` expects the tail when this is set. |
| `sfx_level` | true | false = effects play at file level times `gain`, as before 4.3 (section 6). |
| `licence`, `source`, `credit` | none | Text: what the track may be used for, where it came from, how to credit it. Not rendered; kept with the edit. |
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
| `duck` | 10 when `nat` >= 0.5 | Music duck under this clip, dB (see `music.duck`). |
| `duck_mid` | `music.duck_mid` | Extra dB off the music's 300-4000 Hz under this spoken clip. |
| `subs_in_picture` | false | The source already shows subtitles for this line: no captions drawn, rule 5 stops asking. |
| `fit` | `"cover"` | `cover`, `pillar` (inside black), `fisheye` (square bulge insert), `fisheye-full` (the bulge filling the frame); photos also `blur`. |
| `focus`, `focus_y` | 0.5 | Crop centre 0..1 when the frame is cropped (9:16, panels). |
| `look` | film's | Per-clip look. |
| `face` | none | `[x0, y0, x1, y1]`, 0..1 of the SOURCE frame: the clip is exposed for it. `false` = looked at, nothing to expose for; faces are still found, read and warned about. |
| `faces` | detector | More boxes the shot is about; each gets its own local lift (also on a `"face": false` clip), and a photo move keeps them in frame. `false` = only `face`. `faces.py --all` prints candidates. |
| `pregrade` | `"auto"` | `"auto"`, `false` (camera original, full look), `true` (graded, smallest share) or a share 0..1. |
| `scene` | none | Clips with the same label share one exposure. Same room and light only. |
| `denoise` | by look | `off`, `light`, `strong`, `hero`. |
| `log`, `input_lut` | none | `"slog3"` or your own LUT file. HLG/PQ convert by themselves. |
| `fps_mode` | none | `"blend"` (frame-blend another rate: smoother, softer) or `"flow"` (optical-flow slow motion; plain slowed clip only). |
| `fx` | none | `bw`, `flash`, `strobe`, `shake`, `invert`, `cctv`, `camcorder`, `trails`, `rgb`, `weave`, `leak`, or a list (section 15). |
| `stabilise` | none | `"light"`: a stabiliser pass, kept only when measured jitter falls by a fifth (section 15). |
| `inset` | none | A second picture on this clip (section 15). |
| `punch` | none | 0..1 zoom pulse on every beat (needs `beat`), else once at the head. Joe's say-so. |
| `trans`, `trans_dur` | hard cut, 0.2 | `whip`, `whip-right`, `whip-up`, `whip-down`, `zoom`, `dissolve` INTO this clip (section 15). |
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

- `sfx`: `[{"src", "at", "gain"}]`, `at` on the final timeline. Under music `gain` is a trim around 0.7 (0.35 to
  1.4 = 6 dB either way; outside that it is held and warned about), because the level is set from the music
  (section 6). Optional: `in`, `out` (seconds of the file to play), `fade_in`, `fade_out` (seconds), `pan` (-1
  left to 1 right, constant power), `reverse` (true = played backwards).
- `titles`: `[{"text", "start", "end", "pos": "left"|"right"|"center"|"sub", "y", "anim", "size", "color", "sub",
  "face", "exit"}]`. `y` 0.04-0.96 (default mid-height; `sub` at 0.80). `anim`: `fade` (default), `pop`, `rise`,
  and the animated `stagger`, `wipe`, `lowerthird`, `track`, `blur`, `outline` (need Node + Playwright; else drawn
  as `rise` with a warning). `exit`: true = an animated title leaves by its own move played backwards (default:
  it fades). `face`: this title's family. `color` `"#RRGGBB"`.
- `captions`: `{"words": {"<clip src>": "<word file>"}, "style": "joe"|"kinetic", "fix": {"heard": "meant"},
  "max_chars": 38, "max_words": 3, "color", "size", "y"}`. Drawn only on clips of that source with `nat` above 0
  (the words in the clip's `a_lead` / `a_tail` too). Section 16. Word-file shapes: `captions.py -h`.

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
halation → black trim and a soft ceiling at 245 → saturation → sharpen → vignette (not on split or grid
cells). Grain goes on once, over the joined film (section 15). `"look": "none"` skips all of it.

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
| `site` | The file the site page plays | crf 22, cap 6M, short side capped at 1080, AAC 192k (section 14) |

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
  tick; true peak at -3 dBFS, the same files on every run. `riser.wav` at hit minus 3.0 s, `swell.wav` at hit
  minus 1.5 s; `impact.wav` or `subdrop.wav` on the drop; `whoosh.wav` under a whip. The impact is built for a
  phone (sub at half, 160 Hz knock, 300-2200 Hz punch, 2.2-9 kHz crack: 7 dB of its first 0.15 s is above
  400 Hz, the first kit had 16); the sub drop carries 120-400 Hz harmonics. Rebuild a kit made before this.
  Prefer a real pack if Joe gives one.
- **Effect levels** are set from the music, not from `gain`: a hit (half its peak inside 0.15 s) sits 5.5 dB over
  the track above 400 Hz in its first 0.15 s, a riser, swell or whoosh 3 dB under it in its loudest half
  second; never more than 6 dB over a bed that is held back (filtered, ducked); no more sub than the track's
  loudest second; nothing under 35 Hz. The render lists each (`effects set from the music above 400 Hz: ...`).
  Numbers in style.json `sound` (`sfx_hit_db`, `sfx_rise_db`). With no music, `gain` is a plain multiplier.
  A short hit (a shutter, a tick: 90% of its energy inside 80 ms) is measured over that length of its own, 20 ms
  at least, and its peak is held to -4 dBFS (`sfx_short_peak_db`); the list says `short hit, over its own N ms`.
  Measured under a loud groove: shutter and tick peaks 0.94 of full scale before, 0.63 now.
- **Speech** (`nat` 0.5 or more): each clip is brought to one working level, cleaned (style.json
  `speech_chain`, compressor 8 dB under the line), and placed 3 LU under the music's loudness, whatever level it
  was recorded at; `nat` then trims (1 = as levelled). In a film that is mostly talk the talk is the body and
  lands at `lufs`. The render prints `speech: clip N +x dB, +y dB over music` and, for a line in the first 3 s,
  `hook z LU under the body`. A lift over 15 dB is warned about (noise comes up); 26 dB is the limit.
- **The duck** comes down over 0.25 s before a line and is back at full level BY the nearest protected time
  after it: the music's start, the end of a hole, the end of the setup filter, or the first frame of a clip
  without speech that follows the line (80 ms are enough). No duck where no music plays.
- **The drop's jump**: the render prints `drop at T s: +x dB above 500 Hz, +y dB full range` for the end of each
  hole (or of the setup filter when there is no hole) and warns under 6 dB above 500 Hz (`sound.drop_jump_db`;
  `sound_qc.py` uses the same figure). When a spoken clip fills the 2.5 s before the drop the jump is measured
  on the music and effects alone (`music and effects alone: clips[N] speaks in the setup`): the levelled line is
  louder above 500 Hz than any drop, and it stops there anyway. A band filter alone
  hardly moves it when the track's own mids carry the setup (AFTRS: 2.3 dB unfiltered, 3.6 with the band, 7.2
  with the band 4 dB down, which is the default of `"filter"`).
- **Venue sound** (`nat` under 0.5): clips that follow each other cross over 60 ms at equal power, are pulled
  within 9 dB of each other (the render says which), and lose everything under 120 Hz.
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
  range and above 500 Hz: under 6 dB above 500 Hz = WARN, which the gate counts, whether nothing jumps or only
  the bass; with `--edl` and a spoken line in the setup, measured on the music and effects), `effects` (each against the music:
  over -6 dB heard, under -15 dB masked: a NOTE, since the effect is then not heard on a phone; a hit is judged
  over its first 0.15 s, and the line says what the effect adds above 400 Hz), `speech` (voice against music at 300-3400 Hz: 10 dB clear, under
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
| `captions: N word(s) the transcript was unsure of` | Words under 0.6 confidence will be burned in as transcribed; each is marked `*` in the caption list. | Listen; `"fix"`. |
| `captions: "fix" has "..."` | That key matches no word. | Correct the key. |
| `captions: "<word>" starts at T s, inside clips[N], but most of it is said after the clip's out` | The word is not captioned. | Move the clip's `out` past the word, or cut before it. |
| `captions: N caption(s) stay up under 0.5 s` | Quick one-word sentences in the kinetic style, or a caption the next one cuts short. | `"style": "joe"` joins them; or leave them. |
| `drop at T s: under the spoken line (clips[N]) the music and effects rise only` | With the voice left out the music itself does not jump. | `"db": -6` in `"filter"`, or another passage. |
| `text: ... not in <face>; drawn in <family>` | The face lacks those characters; another font draws them. | Accept, or pick a face that has them. |
| `text: dropped ...` | No font on the machine has the character. | Change the text. |
| `text: A and B are on screen together ... and overlap` | Two text blocks share pixels at the same time. | Move one (`"y"`), or change its times. |
| `reel: ... moved` | Text sat where the app draws over a reel. | Nothing; or set `"y"` inside the safe area. |
| `end card at T s ...` | How the sign-off arrives and why. | `signoff_in` to override. |
| `end card: ... its last N s are cut off` / `"signoff_clip" is set on the film but no clip is a sign-off card` | The tag is longer than its card / never shown. | Lengthen the black; add `"signoff"`. |
| `"subject" changes nothing here` | The photo is held whole. | Nothing, or give it a move. |
| `sign-off has no impact sound` | No kit found. | Set `sfx_dir`. |
| `hole a-b s: the music's hit starts N ms before` | The mute was ended early to keep the hit whole. | Nothing; or move the hole. |
| `drop at T s: the sound above 500 Hz rises only` | The drop does not jump on a phone (under 6 dB). | `"filter": {"until": T}`; if already filtered, `"db": -6` or a quieter setup passage. |
| `speech: clips[N] is recorded low` / `very low` | The line needed over 15 dB (or over the 26 dB limit) of lift. | Listen for noise; another take; `nat` up to 4 if clean. |
| `speech: clips[N] stands only N dB over the music` | Under 12 dB in 1-4 kHz even with the duck. | A deeper `duck`, `duck_mid`, or move the line. |
| `speech: the opening line ... plays N LU under the body` | The hook is over 6 LU quieter than the film. | Raise its `nat`; lower the music's `gain`. |
| `loudness: the film lands at` | Five limiter passes could not reach `lufs` within 0.3 LU; the line names the second holding the peak. | Lower what sounds there, or `lufs`. |
| `sfx[N]: gain ... is outside` | Under music `gain` only trims 6 dB either way around 0.7. | Use 0.35-1.4, or `"sfx_level": false`. |
| `music.throw:` / `music.tail` / `music.tape_stop_lp` / `music.filter:` / `ambience:` | An option with nothing to act on, or a bed that ends early. | Fix the key it names. |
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
`filter_until` across the line (a `"filter"` band of 250-1500 Hz keeps a voice telephone-thin, not gone: nobody
has heard whether a given line survives it, so say so); rule 2's setup check then only WARNs. If the spoken clip already has subtitles
in the picture, set `"subs_in_picture": true` (with `"nat": 1` when the film has no other music under it).
Nothing detects burned-in subtitles: look. A burned-in title counts for rule 5 though no check sees it.

## 10. Resolve hand-off (only if he asks)

Joe's free DaVinci Resolve cannot be driven from outside. `to_resolve_lua.py <edl.json> <out.lua>` writes a
script he runs from Workspace > Scripts: it rebuilds the cut with LUTs, and markers for titles, sound effects,
splits, grids and retimes. `to_resolve.py <edl.json> <out.edl>` writes a plain CMX3600 EDL as a fallback. He
sets the project frame rate first. Neither is confirmed in his Resolve: ask how it went.

The script lays a clip whose own sound is not in the film (`nat` 0) as picture only, puts the music on audio
track 1 and each effect on audio track 2 when those files are in his FOOTAGE folder too (each attempt is
guarded: one that fails is printed and stays a marker), and ends with `BUILD CHECK: n of m clips start on
their film frame`. The EDL writes a speed as `M2 ... 025.0`, gives a freeze its own event number, and stops
on a source with drop-frame timecode (use the script there: it counts frames).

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

## 14. Judgement loop and delivery set

**`draft.py <sections.json> <beats.json> <selects.json | photos.json> --track T --out edl.json [--len 28]
[--fps F] [--look room] [--sfx-dir DIR]`** writes a first edit list on the song's grid, with `brief.json` and
`log.json` beside it.

- The drop is `drop_details[0]` of the sections file. Slots are whole beats only when `sections.py` and
  `beats.py` agree on one tempo (`confidence` 0.45 or more, not `ambiguous`, no `tempo_change`); otherwise
  they are seconds from the section bands and the brief says so.
- Setup: whole bars, 3-8 s, ending in a hole of about a quarter second with the same span in `music.mute`, and
  `filter_until` at the drop (the older low-pass; change it to `"filter": {"until": T}` if the drop warning asks). Drop image two beats, a burst of quarter-beat shots (`frames` =
  beat / 4 x fps), then two, one-and-a-half and one beat shots with a cut on every section start, one quiet
  2-6 s shot, the body ending on a bar line, a 2 s sign-off card, an impact on the drop when `--sfx-dir` has
  one.
- Picks go to the scarce roles first (quiet shot, drop image, hook), then by rank in running order; the burst
  takes what is left. A slot no take can fill is split in two. A photo loses rank when a pick up to two slots
  away shows the same person, and more when it is within two frames of it in shooting order or in its `series`
  (near-identical frames): it is then used only if nothing else fits.
- Sources named in the selects file that cannot be found stop it (exit 2, the first one named): run it where
  `selects.py` ran, or give absolute paths.
- `brief.json` names, per drop, a `ramp_candidate` (a steady 50/60 fps moment with a paste-ready clip) and a
  `whip_pair` (two `whips` of the selects file moving the same way). It places neither: "none" means do not
  fake one.
- Every `why` starts `DRAFT:`. It is arithmetic and a ranking, not a choice: nobody has looked at a film made
  this way. Swap shots, rewrite every why, then gate.

**`sheet.py <edl> <film> <outdir> [--levels levels.json | --no-levels] [--tile 480] [--rows 5]`** writes
`cut-NN.jpg` pages and `sheet.json` (each row's tile `frames` included). One row per shot: first, middle and
last frame (beside a transition the first or last tile is taken just inside it); a burst is one row of
small tiles; a black is a thin strip. The label gives the clip index, times, source, look, `p1` / `p99`,
`face N` (the darkest face the edit names) and `others N` (faces the detector found), and flags
`FACE UNDER 50`, `FACE UNDER 40`, `OTHER FACE UNDER 40`, `MILKY`, `CLIPPED`. Face boxes are drawn on the
middle frame: green at 50 or more, amber under 50, red under 40. Needs Pillow.

**`gate.py <edl> --sections s.json [--beats b.json] [--selects f] [--out DIR] [--film FILM] [--final]
[--weak TEXT]... [--label NAME]`** runs eight steps and writes `DIR/gate.json` with each step's own output
beside it (`check.txt`, `rules.json`, `cuts.txt`, `qc.json`, `sound.txt`, `levels.json`, `sheet/`).

| Verdict | Means | Exit |
|---|---|---|
| `BLOCKED` | something in the blocking list: fix it, gate again | 1 |
| `REVISE` | nothing blocks: read every sheet page, write three weaknesses (`--weak`), revise, gate again | 0 |
| `STOP` | nothing blocks and the round changed no clip, or round 3 is done: show Joe, then gate one alternative | 0 |
| `STOP-BLOCKED` | round 3 and something still blocks: show Joe and say what | 1 |

Blocking kinds in `gate.json`: `check`, `rule`, `repeat`, `draft-why`, `render`, `unseen-cut`, `qc`, `sound`,
`face`, `milky`, `clipped`, `edges`, `levels`, `sheet`. Everything else is listed under `warnings`.

- **Levels block on the numbers**, whatever the look (`"look": "none"`, B&W and `cctv` clips included for
  faces): a named face under 50; a face the detector found under 40 when it is at least half the size of the
  biggest named face (a co-subject; `"faces": false` on the clip says they are not subjects); darkest 1% over 20
  (`milky`) and brightest 1% over 250 (`clipped`), these two not on `bw`, `cctv` or `camcorder` clips.
- **`unseen-cut`** blocks on "NO change in the picture", and on any unseen cut whose two sides are one take
  (same source, the second starting where the first ends, same speed, look and framing keys, no `trans`): the
  small change two consecutive frames of moving footage show is not a cut.
- **Rounds.** `gate.json` has `run` (every call), `round`, `counted` and `not_counted_because`. A run is a
  round only when a film was judged: not when `--check` or the render failed, and not while a `DRAFT:` why
  blocks. The draft and `--final` count their own three. `STOP-BLOCKED` needs three counted rounds, so a typo
  never ends the loop and "Show Joe" is never printed without a film.
- An edit list gated clean and not changed since answers `STOP` without rendering. `--film` gates a file
  already rendered; `--final` gates the master at delivery limits. Levels lines the draft render printed are
  not listed a second time beside those of `--levels`.

**`rules_check.py`**: a `zoom` transition counts as the film's one whip (`3.whip`); `fisheye-full`,
`camcorder` (with lo-fi), a film-wide `letterbox` and the fx `trails`, `rgb`, `weave`, `leak` each count as a
texture device (`6.texture`, cap 1); the setup is read from `music.filter.until` as well as `filter_until`;
`0.series` WARNs when two photos up to two slots apart are near-identical (one `series` of the selects file, or
within two frames in shooting order with a person in common).

**`qc.py --edl <edl>`** adds `freeze`: a picture standing still for 0.2 s or more inside a moving video shot
(photos, freezes, blacks and the end card are left out; read blind, a photo film gives a hit on every photo).
`flicker` is always measured: the worst second for whole-picture light/dark alternations, WARN over 3. The
mono fold-down is measured by `sound_qc.py` (`mono`), not here.

**`review.py --beats b.json`** draws beat ticks and bar-one marks on the ruler, adds a Click button (off
until pressed; key C) and one question under the viewer. Each answer writes a line into Notes:

| Joe's answer | Line written | Do |
|---|---|---|
| Yes, both | tempo confirmed by ear | nothing |
| Between the beats | `beats.py <track> --shift-half` | rerun beats, re-snap |
| Wrong speed | `beats.py <track> --bpm-hint N` | ask which way, rerun with the hint |
| Drop is at the playhead | `sections.py <track> --drop T` (track time) | rerun sections, move the drop image |

`--prev <old edl>` adds a Changes tab (clips new, removed, swapped or changed, each a button that jumps
there). Notes is a plain text box; "Note" starts a line `clips[14] 00:00:16:04 `. Copy and keeping the text
between visits are extras a panel may block.

**`deliver.py <edl> <film> <outdir> [--sections s.json] [--name slug] [--title T] [--date D] [--note N]
[--role R] [--year Y] [--poster-at T] [--preview-at T]`** writes `<slug>.mp4` (the `site` preset: copied from
`<name>.site.mp4` when the render made one with `"deliver": ["master", "site"]`, else encoded from the film
given), `<slug>-preview.mp4` (6 s from the drop, 960 px long side), `<slug>.jpg` (poster), `<slug>-cover-3x4.jpg`
(the poster frame as a profile grid crops it: look at it) and `<slug>.post.txt`, then prints the line for the
site's film list and where each file goes, with `on the site now: <file> EXISTS (would be replaced)` or `is new`
for each. It never writes into the site. `--site DIR` names the site's folder (default: the repository the
skill sits in). When `film/<slug>.mp4`, its preview or `web/film/<slug>.jpg` is already there, the set is written
as `<slug>-recut` (then `-recut-2` ...) with a `WARN`; with `--name` the name is kept and the WARN says it
REPLACES a published film. Measured on a 25 s 1080p50 film:
master 26 MB, site file 14 MB (4.5 Mbit/s). A site file over 50 MB is a WARN, over 100 MB an error.

**Jobs.** Keep a job's edit list, sections, beats and reports outside the repository (the working folder, or a
folder Joe names): the repository is a public site, and edit lists written by `draft.py` and the gate carry
absolute folder paths. Nothing in the skill strips them.

**Not seen or heard:** a draft-built film in motion, the Click against a real track by ear, the review page
on Joe's phone, the delivery set on the site, either Resolve hand-off in Resolve.

## 15. Motion and look

Nothing here was watched in motion; every claim is a measurement on frames or a strip of stills that was read.

**Shutter.** A clip that runs at 2x or more of the film's rate (the fast part of a ramp, `speed` 2 and up, 50 fps
footage in a 25 fps film) is rendered at k times the film rate and each film frame is the average of the k source
frames it spans (k up to 8). Where the whole picture pans, each frame is also smeared along the measured pan to
close the gaps between the copies. When footage and film share a rate, frames at 1x are bit-identical to
`"shutter": "sharp"`. **A 25 fps film cut from 50 fps footage is the exception, and a default change:** every
normal-speed shot is then the average of two source frames (measured 8% softer than dropping frames, with a double
edge on a moving hand); `--check` says so per clip (`shutter: clips[N] ... is 50 fps footage in a 25 fps film`),
and `"shutter": "sharp"` on the film gives the old sharp frames. Neither finished film is affected (both run at
their footage's rate). Not applied when the
source cuts or flashes inside the span (two shots would mix; `--check` says so) unless the clip says `"shutter":
"full"`. Limit: something small crossing a still frame at 4x shows as 4 copies, not a streak.

**Transitions.** `whip*`: both shots travel together on an eased path, 12 sub-frames a frame, so blur follows speed:
none at the ends, widest in the middle, with a 2.5% swell. `zoom`: the old shot grows 4x and the new one arrives from
a quarter size, its edge pixels drawn outwards as streaks for the 2-3 frames it is smaller than the frame. `dissolve`: a plain mix. All run over `trans_dur` centred on the cut and read source
past the outgoing clip's `out` and before the incoming clip's `in`; `--check` prints those seconds
(`transition: ... handles`). If the source cuts or flashes inside a handle, the clip's own first or last frame is
held instead and a warning says so. A ramp on the incoming clip is still refused. One whip or zoom a film.

**Flash and strobe.** The flash is gain about the graded black plus bloom from the lights, decaying over 0.12 s: the
darkest 1% stays within 10 levels, lights clip to white. `freeze: {"flash": true}` uses the same. The strobe is 2
pulses at about 6 a second, set in seconds, so 25, 50 and 59.94 fps films get the same count.

**Grain.** The look's `grain` is put on once, over the joined film, as a plate of luma noise made at two thirds
of the frame, blurred and scaled up (`grade.grain_plate` in style.json: `scale`, `blur`, `preset_gain`). Grain 4
puts in 1.35 code levels, what the old per-pixel noise did; per clip it follows the clip's look and its `pregrade`
share; none on gaps and cards. The render prints `<preset>: grain: X code levels went on, Y% of it is in the encoded
film` and `Mean brightness +x levels against the picture without grain`: grain cannot go under black, so a dark
film can lift a little (measured on the two finished films: -0.10 and -0.02 levels, nothing to see). Measured on 1 s of 1080p50 club footage through the master encode: per-pixel noise 6% left, this plate 40%
(17 Mbit/s against 8.5). Under grain 1.5 little survives any of it (12%). Lossless parts carry no grain.

**Inset.** `"inset": {"src": "b.mp4", "in": 3.0}` puts a second clip at 38% size, bottom right, white border, landing
with a small pop. Keys: `src` (`"self"` = this clip whole over a blurred, darkened copy of itself, 62%), `in`,
`speed`, `scale` 0.15-0.8, `at` `[x, y]` centre 0-1, `border` px at 1080, `color`, `pop`, `look`, `focus`, `focus_y`,
`fit`. Video clips only, not with `trans`. The inset is silent.

**fx.** `camcorder`: soft picture over the whole frame, lifted blacks, no text (it does not change the shape: add `"fit": "pillar"` for a 4:3 picture between black sides; it counts as a lo-fi insert in rule 6). `cctv` no longer draws a clock (it was invented).
`trails` (light streaks behind movement), `rgb` (colour fringes), `weave` (interlace tear), `leak` (a warm light
drifting in from the left): off unless asked, one texture device a film.

**`"focus": "track"`.** A cover crop follows the clip's face (its `face` box through the detector), smoothed over
0.8 s. Without it, a clip whose face travels more than 35% of the frame's width in a narrow crop gets the warning
`focus: clips[N] ... the face travels`.

**`"stabilise": "light"`.** vidstab with small limits over the frames the clip reads. Jitter (the change in the
picture's shift from frame to frame) is measured before and after; the pass is kept when it falls by a fifth
(`note: stabilise: ... jitter a px a frame before, b after`), otherwise the clip is left alone with a warning. Under
strobe light or where nothing can be measured it is refused. Not on photos or reversed clips.

**Cadence.** A 50 or 60 fps film with half-speed shots gets `note: cadence:` at `--check` with both choices: keep the
rate (slowed shots show each frame twice), or `"fps": 25` (slow motion smooth, 1x shots averaged from two frames).

| Message | Meaning | Do |
|---|---|---|
| `transition: clips[N] ...: the whip would show ...` | A handle would cross a cut or flash in the source. | Nothing (the frame is held), or move the cut. |
| `stabilise: ... left as shot` | The pass did not help or could not be measured. | Drop the key. |
| `letterbox: the film is ... already as wide` | The bars would have no height. | Drop the key. |
| `letterbox: the film is ..., taller than wide` | A reel: 2.39:1 bars would leave a strip a quarter of the frame. No bars are drawn. | Take `letterbox` out of the reel. |
| `inset: the inset at [...] runs under the letterbox bar` | An `at` you wrote puts its border under a bar. | Move `at`, or leave it out (the default place stays between the bars). |
| `inset: at scale ... taller than the picture between the letterbox bars` | It cannot fit. | Lower `scale`. |
| `clips[N]: "trans": ... follows a black gap or card` | A transition needs a picture on both sides; it is a hard cut. | Drop `trans`, or move the gap. |
| `encode: <preset>: frame sizes cycle every N frames` | The encoded grain may pulse. | Look at the file; lower `grain`. |

## 16. Type

Nothing here was watched in motion. Sizes and positions were measured on frames of his films and of test
renders; `film/` holds four exports with his own type burned in.

**What his films measure (1920x1080).**

| | Title ("AFTRS", "28/11") | Subtitles (bus-station film) |
|---|---|---|
| Face | heavy condensed sans, capitals | humanist semibold, sentence case, full stops kept |
| Size | capital height 72-74 px (height / 14.7) | letters 45 px ascender to baseline (letter size 61 px, height / 17.6) |
| Width | "AFTRS" 3.40 capital heights; stem 0.28 of the capital height | 33 characters = 940 px on the longest line seen |
| Place | 2.5% from the left / right edge, mid-height | centred, block centre at 0.80-0.81 of the height, lines 79 px apart |
| Colour | orange (250, 176, 78); black over a white wall | white, soft dark shadow, no outline, no coloured word |

The AFTRS film also has small orange condensed captions in capitals at 0.94 of the height; that second style is
not built (use `"style": "kinetic"` with `"size"` and `"y"`, or `sub` titles).

**Faces.** His fonts are not known. These are open-licence look-alikes, chosen by measuring (fonts/NOTICE.txt):

| `face` | Family | "AFTRS" width / capital height | Stem of "I" / capital height |
|---|---|---|---|
| `passion` (default) | Passion One | 3.41 (his 3.40) | 0.27 (his 0.28) |
| `bebas` | Bebas Neue (the default before) | 2.62 | 0.16 |
| `anton` | Anton | 2.51 | 0.20 |
| `archivo` | Archivo Black | 5.17 | 0.32 |
| `opensans` | Open Sans ExtraBold (near the "BACK OUTSIDE II" card) | 4.25 | 0.27 |

A title takes its own `face`, else the film's `face`, else the film's `font` file, else `passion`. The default
changed from Bebas Neue: a title or sign-off text in an older edit list is now drawn heavier and about a third
wider; `"face": "bebas"` gives the old look. Drawn titles keep their dark edge and drop shadow (his have none;
he turns the title black over a light wall instead).

**Captions, `"style": "joe"` (default).** A sentence at a time, as transcribed (sentence case), white, in Open
Sans SemiBold at letter size = the frame's short side / 17.6, centred at `y` 0.80 (0.70 upright), lines 1.29
letter sizes apart. One line up to `max_chars` (38), else two balanced lines; a sentence too long for two lines
is cut into near-equal captions; a short sentence that follows within 0.3 s becomes the second line ("But all
of us have work tomorrow." over "That's crazy"). A trailing comma is dropped, a full stop kept. A line wider than
86% of the frame wraps, and is shrunk only if it still does not fit. `color` recolours the text; `size` scales it.
Side by side with his on the same frame: lines 45 px tall and 942 px wide against his 45 and 940, 80 px apart
against 79.

**`"style": "kinetic"`** is the look before: up to `max_words` (3) words in capitals in Bebas Neue (or the
film's `font`), the spoken word in `color`. A trailing `. , ;` is dropped; a phrase too wide is set on two lines
before it is shrunk.

**Both styles.** No caption is one word long unless the sentence is. Each stays up at least 0.5 s unless the
next one starts sooner: `joe` joins short sentences that follow at once, `kinetic` does not, so quick one-word
sentences can be up for 0.3 s there. `warning: captions: N caption(s) stay up under 0.5 s` names the first. Words
in a clip's `a_lead` / `a_tail` are captioned when they are heard; a word that starts inside the clip but is mostly
said after its out is left out, with `warning: captions: "<word>" starts at ... is not captioned`.

**Read before burning.** `--check` (and the render) lists every caption: `note: captions: 12.40- 14.10 s "But
all of us have work *tomorrow. / That's crazy"  unsure: tomorrow. 0.41`. `*` marks a word the transcript gave
under 0.6 confidence (hand-typed files carry none). Put a word right with `"fix": {"tomorow": "tomorrow"}`: the
key is the word as transcribed, any case, punctuation ignored; several words replace a run; `""` removes the
word. The list is what is burned in.

**Characters a face lacks.** Kept when any font can draw them: the shipped fallback (Open Sans SemiBold: Latin,
Cyrillic, Greek), then an installed font found through fontconfig (colour emoji fonts are left out). A plain
title sets that whole line in the other font; an animated title and captions only those letters. The warning
names the family. A character no font has is dropped with a warning; if that would remove a whole word, `--check`
stops with an error (`no font here can draw ...`).

**Animated titles.** `track` (letters come together from wide spacing), `blur` (comes into focus), `outline`
(drawn as an outline, then filled): one move of about half a second each, like `stagger`, `wipe`, `lowerthird`.
Rule 5 still allows one title.

**Overlap and the reel safe area.** Two text blocks on screen together whose boxes intersect are warned about
(a left and a right title, and two captions, are never compared with each other). For `"format": "reel"` only,
titles and captions are kept inside style.json `delivery.reel.safe` (top 12%, bottom 20%, sides 6% of the frame:
from published guides, not checked on a phone) and the render says what it moved.

**Not done or not proven:** his real fonts; his second (orange capitals) caption style; a per-word font
fallback in plain titles; the safe area on a phone; how any of it reads in motion.
