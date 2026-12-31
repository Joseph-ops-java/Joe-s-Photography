# Editing rules

Read before writing an edit list. This file beats SKILL.md; Joe's instructions beat both. The rules come from five reference accounts (three editors), known mostly through machine-written descriptions: every number is a working limit, some of them ours. Take technique only, never anyone's footage, music, graphics or name.

Times are seconds on the final timeline. Keys are defined in the `scripts/render.py` docstring; `render.py <edl> --check` validates them and prints the timeline (`--plan` as JSON). Start the `"why"` of a counted device with `flash:`, `strobe:`, `burst:`, `whip:`, `ramp:`, `slow:`, `hold:`, `texture-bw:` or `texture-lofi:`; black gaps use `strobe:`, `hole:` or `endcard:`.

## 1. Cut to the song's sections

- Bands, seconds per shot (as `shot_band` in sections.py; this file wins): intro 1.5-3; build 1-2, no shot longer than the one before; groove 0.5-1.5, median 0.8-1.2; breakdown 2-6; outro 1.5-4.
- Drop: the drop image holds 0.5-1.5 s. One burst run per drop, at most 1.5 s, of 0.08-0.35 s shots (2-8 frames at 25 fps, 4-17 at 50), starting inside the `drop` section; otherwise that section uses the groove band. No bursts elsewhere.
- One slow passage: the longest breakdown, else one run of 2-6 s shots after the first groove. In a film under 35 s (before the end card) with no breakdown, a single 2-6 s shot is the slow passage; SKILL.md's shape puts it last, before the end card. The slow passage is not judged against the groove band. A slowed clip (rule 7) that is 2-6 s on screen counts as the slow passage when no ordinary shot does; one shorter than 2 s does not, and the checker says it was seen and left out.
- Rising pace: ignoring black gaps, holds, device clips and the slow passage, the median shot is shorter in the last third (before the end card) than in the first.
- Holds (Joe's style) are exempt: at most two, 4-20 s each, together under a third of the film.
- A cut within 3 frames of every section start, unless a hold or spoken line crosses it.
- Edit list: a burst is `{"burst": [...], "frames": n}` placed after the drop image, n = seconds times fps. It adds no flash unless it carries `"flash": true`, which counts as the film's one flash (rule 3).
- Beat-locking is unproven (one editor's measured clips aligned no better than chance): cut from `drops` and `sections`; `beats` is optional. Never bend a good moment to a beat. `scripts/snap.py <edl> <beats.json>` reports each cut's offset from the `scripts/beats.py` grid and moves only cuts marked `"snap": true`; mark a cut only where the picture has no moment to protect, bound the roll with `"in_min"` / `"out_max"` on the clips, and look at the frames it lists as newly shown.
- Check every edit list with `scripts/rules_check.py` (see "Checking an edit" at the end). It ends with a NOT CHECKED list: those points are checked by eye and ear.

## 2. Set up the drop

Open on venue sound, a spoken line or filtered music. The full track and the first hard image (a new clip, `nat` 0, not a device) land together on the first drop.

- The track reaches the end of the film (end card included): `music` length minus `start` plus `at` at least the film's length. Otherwise it stops dead under the sign-off.
- Limits: setup 3-8 s (12 s with a hold); a clip starts within 1 frame of the drop time; before it, nothing from rule 3 except one riser, one ramp ending on the drop and one hole (rule 3).
- Joe's cold open is this setup: keep it, with `"nat": 1` and captions.
- Edit list: `music.at` minus `music.start` = drop time on the timeline minus drop time in the track. Three setups, all rendered by `render.py`: muffled music (`"filter_until": <drop time>` low-passes the track and opens it over 0.15 s); venue sound only (`music.at` = the drop time, `music.start` = the drop's time in the track, setup clips with `"nat": 1`); a spoken line (`"nat": 1` and captions, the music ducks 10 dB under it). Loudness is one static gain, so a quiet setup stays quiet (measured: 21 dB below the drop). `filter_until` may end before the drop (for example before a spoken line that is part of the track); the checker then WARNs "not on a drop", and the opening is only a little quieter than the groove (2 dB measured).
- A guide track (a cleared track standing in for the sound Joe adds in the app) takes `"guide": true` in `music`: everything is timed to it, the film's sound leaves it out (speech and effects are levelled on their own to the target), and `qc.py --guide` checks the file. That file is a picture lock for Joe to add sound to, not a finished film: say so when you hand it over.

## 3. Fewer effects, placed harder

Hard cuts unless listed here. The caps are the limit; "90% hard cuts" describes the references and is not checked.

- Caps per film: 1 flash; 1 strobe run of up to 6 black inserts of 0.04-0.12 s, each against 0.12-0.2 s of picture; 1 whip; 2 speed ramps. Flash, strobe and whip fall from the drop time to 4 s after; a ramp may start 2 s before.
- Sound effects: only under those and the drop, at most 4, gain 0.6-0.8 (the `scripts/sfx.sh` kit is normalised to -3 dBFS; at 0.4-0.6 it measured 26-54 dB under the music), `at` within 3.1 s before to 0.5 s after. `riser.wav` (3.0 s) goes at hit minus 3.0 and `swell.wav` (1.5 s) at hit minus 1.5, so they end on the hit. The music dips 2.5 dB under the attack of a hit only (about 0.1 s), never under a whoosh, a riser or a tail: an effect on the drop must add to it.
- Edit list: flash = a 0.04-0.12 s clip of overexposed source (strobe, torch, pyro) with `"look": "none"`; `scripts/flashes.py <clips...>` lists such frames in the shoot and prints the clip to paste. Only when it finds none: `"fx": "flash"` (a 0.12 s white pop) or `"invert"`. Strobe = `{"black": d}` gaps of 0.04-0.12 s between clips of 0.12-0.2 s, each with a `why` starting `strobe:`; `"fx": "strobe"` (a 0.32 s brightness flicker on one clip, no black frames) counts as the run but is the weaker form. Whip = a cut inside an in-camera whip blur, directions matched, else `"trans": "whip"`. Ramp = `"ramp": [[t, speed], ...]` on one clip, with `"ease": true`; speeds below 1 pass rule 7's rate test.
- Hole: one black, silent gap of at most 0.3 s that ends on the drop frame. Edit list: `{"black": d, "why": "hole: ..."}` straight before the drop image, and the same span in `"music": {"mute": [[from, to]]}`. `rules_check.py` FAILs a second hole, one over 0.3 s or one that does not end on a drop, and WARNs when the music is not muted under it. Any other black gap in the film that is not a strobe insert or the end card is a WARN.
- `shake`, `punch`, `reverse`, `freeze` and `dissolve`: only on Joe's say-so. The sign-off's white pop is not counted.
- Photos: a still's `"move": "punch"` (it stands, then jumps in) is the photo film's hit: at most 2 jumps per film, each from a drop time to 4 s after (`rules_check.py` 3.photo-punch; the cap is ours). The slow moves (`push`, `pull`, `pan`, `drift`, `rotate`) are not effects and are not counted: keep them near 3-4% a second, and hold shots under about 0.8 s. A photo held still must not have a `why` starting `hold:` (that tag is rule 1's 4-20 s hold).

## 4. Club grade

Deep blacks, venue colour left on skin, fine grain, soft halation on lights, a light vignette; faces stay readable. The opposing hues (red against blue, purple or teal) are the venue's light: the grade keeps them, it does not create them.

There is one grade and `render.py` applies it; nothing is graded by hand. Per clip, in this order: denoise, black point (the darkest 0.5% pulled to 8 of 255, never raised), face lift (a mid-tone curve that keeps black and hue, sized so the clip's `"face"` box reaches the look's `face_target`; capped, it only brightens; in a `"scene"` it is sized from the median face of the scene's boxes; a face already at luma 75 or more in the source is only brought back to its source level, and between 60 and 75 the target fades), LUT at `strength`, halation (a warm glow screened over the lights), black trim and a soft highlight ceiling at 245, saturation, sharpen, grain, vignette.

- Two per-clip exceptions, both the renderer's own: a dark face in a frame that is already bright (a lit room) gets the lift through a soft window on its face box and a quarter of it elsewhere, so the room is not washed out (the box is fixed: check a still when the person moves); and a face that sits so close to the frame's black that the black point would take more than the lift returns keeps its source level (or 50, when it started brighter than that), by easing that clip's black point (the render warns `BLACK EASED`; the shot's black stays raised, so prefer another take).
- Keys, per look in `style.json` `looks` (override per edit with `"looks": {"club": {...}}`; a misspelt key or look name is an error, an override no clip uses a warning): `lut`, `strength`, `saturation`, `face_target`, `denoise`, `sharpen`, `deband`, `halation` `{"threshold", "opacity"}`, `grain`, `vignette`. Defaults: club halation 0.55 / 0.4, room 0.8 / 0.2, street 0.7 / 0.28; grain 4; vignette 0.2; black target 8 (`grade.black_target`).
- Limits: LUT strength at most 0.7; saturation at most 1.1; grain at most 6; vignette at most 0.314; halation opacity at most 0.5 (`rules_check.py` tests overrides against these). On the rendered film, `club` clips: darkest 1% of full-range luma (0-255) at or below 16; nothing at 250 or above; a face median of 40 or more. The renderer measures all three per clip after every render (the `levels` table) and warns above 20 (milky), above 250 (clipped), on a face under 40 and on a face within 8 levels of the frame's black (a silhouette: use another take). `render.py <edl> <film> --levels` repeats it on a finished file.
- Edit list: `"look": "club"`, or `room` / `street` per clip (never `club` on a lit room: its halation makes white walls glow orange). Give every face shot a `"face"` box (`scripts/faces.py <edl> --write <new.json>` finds them; it prints but does not write silhouette boxes and boxes under 12% of the frame height, which you check by eye) and set `"face": false` on a clip you have looked at that has no face to expose for and shots in one room and light the same `"scene"`. A different LUT goes in the edit's `"looks"` override as a path relative to `JOE_LUTS`; never copy a LUT into the repo. Grade originals, never an export.
- A flash clip of overexposed source takes `"look": "none"`: the ceiling and the vignette would dull it.
- Known limits (measured on 16 stills from Joe's exports, not on raw footage): 5 of 16 faces stay under 40 because they start at 9-28; a dark face in a bright room used to lift dark clothes with it (darkest 1% went to 54 on one still; with the lift around the face only, a matte export still measured 37 on such a shot, against 48 before: pick the take with light on the face); the vignette costs an off-centre face 3-4 levels; grain of 4 is about 0.4 levels after the master encode and is gone in a draft, so judge texture on a full render. Do not push past the limits with a stronger LUT.
- Not in the engine, on purpose: a fixed tone curve (it left matte blacks at 22-30 and did not lift a dark face) and a red/blue split-tone (2-3 levels, no visible change).

## 5. Titles nearly gone

- Limits: one title or none over picture: a `left` entry, optionally with a `right` entry sharing its times, counted as one. The right entry is the date or the place only (the references and Joe's own films put nothing else there); it starts in the first 3 s and lasts at most 4 s. A title may be moved up or down with `"y"` (its vertical centre, 0.04-0.96 of the frame height) to sit on a dark part of the picture. Captions or `sub` titles only where someone speaks (clips with `nat` above 0); a spoken clip whose source already has subtitles in the picture takes `"subs_in_picture": true` and gets none. No other text.
- End card: the last clip is `{"black": d, "signoff": "JOE SAW THIS"}`, d 1-4 s, or a 1-4 s clip of Joe's own sign-off card cut from one of his exports (`"look": "none"`, `"why"` starting `endcard:`), which is preferred when one is to hand: the plain text card does not look like his. A repeated film title gets its own `{"black"}` of 1-2 s just before, with a `center` title timed from `--plan`; both blacks together at most 4 s, or 10% of the film if smaller.

## 6. One texture device

- Limits, one or the other: one contiguous run of `"fx": "bw"` clips, 3-12 s, or at most 4 lo-fi inserts of at most 1.5 s. A lo-fi insert is a real phone, CCTV or camcorder clip shown with `"fit": "pillar"` (`rules_check.py` counts any pillar clip, and any clip whose `why` starts `texture-lofi:`). `"fx": "cctv"` is the stand-in when the shoot has none: it makes any clip black and white with noise and scan lines and burns in an invented "CAM 03", "REC" and a running clock. It counts as a lo-fi insert, its burned-in text is the one exception to rule 5, and because the camera text is made up, use it only on a shot that could pass for a fixed camera (high, wide, static). Joe's colour bars (`{"bars"}`), `split`, `grid` and `"fit": "fisheye"` each count as the one device. A whole film in black and white needs Joe's say-so.

## 7. Slow motion sparingly

- Limits: at most 2 clips (face or crowd moments) with `speed` below 1, ramp parts aside; `speed` 0.5-0.8; 1.5-4 s on screen; `"nat": 0`. One of them may be the film's slow passage (rule 1) if it is 2-4 s on screen.
- Rate test (ramp steps too): source fps times `speed` at least the timeline fps; `--check` warns "slow motion" when it fails. The film runs at the footage's frame rate by default, so half speed from 50/60 fps footage in a 50/60 fps film fails the strict test: each frame is shown twice and the shot moves like 25/30 fps footage (even, not a stutter). `rules_check.py` passes that with a WARN when the result is 24 frames a second or more: keep it if Joe accepts it (say so in the `why`), or set the film's `"fps"` to 25 or 30 so slowed clips play every frame once. Below 24 it is a FAIL.
- Never interpolate or frame-blend to slow. 25/30 fps footage plays at full speed.
- Not slow motion: a 60 fps clip conformed to a 50 fps film with `"speed": 0.8333` (every source frame shown once). With 50 and 60 fps footage in one film, run the film at 50 (`"fps": 50`) and conform the silent 60 fps clips this way; at 60 the 50 fps shots repeat a frame in every six. `"fps_mode": "blend"` on a clip of another frame rate is a frame-rate conversion, not a slow-down; it softens the picture, so use it only where dropped frames visibly judder.

## Evidence

Description only unless marked measured. Rule 1: five accounts; burst-and-hold measured on one. Rule 2: four. Rule 3: hard cuts five, flashes and whips three, strobing one; cuts and flashes measured on one (non-club). Rule 4: five; the one measured grade (non-club) was near-monochrome with one accent, not two hues. Rule 5: five. Rule 6: one. Rule 7: five; frame rates guessed.

## Order of work

SKILL.md "Steps" is the full sequence (fetch, selects, transcribe, music, edit list, checks, draft, review page, full render, delivery checks). The part these rules govern:

1. Track: Joe's, or one cleared for use; never rip or download a commercial song. For trending audio Joe adds in the app, ask for its bpm and drop time, cut to a cleared or synthesised guide matching both, and deliver without it (`"guide": true` in `music`).
2. Run `scripts/sections.py <track> --json sections.json` (`--plot` draws it as text; exit 2 = bad input). Use `sections` (start, end, label, energy, shot_s), `drops` and `warnings`; `bpm`, `bpm_candidates`, `beat_confidence`, `beats` and `drop_details` are background. Below `beat_confidence` 2.0 it gives no drops and no groove: cut by energy. The `drop` section is a window of about 2.5 s. A label can repeat with a different `energy`. Tempo can read at half, double or two-thirds (it read 92.7 for a 139.1 bpm track): never count bars from this `bpm`. For a bpm to quote to Joe or a beat grid, run `scripts/beats.py <track> --json beats.json` and check its `alt_bpm` and `confidence` (below about 0.45 = no steady tempo in that stretch).
3. Choose the hook; put the drop image on the first drop; fill each section inside its band; place the effects (`scripts/flashes.py` for the flash) and their sounds; title and end card.
4. Face boxes on every face shot (`scripts/faces.py`), a look per clip.
5. `render.py <edl> --check`, then `rules_check.py <edl> --sections sections.json`: fix each FAIL or name the rule that gave way.
6. Render a draft and read its `levels` table and warnings (rule 4); look at a still of every face shot.

## What the shoot must provide

50/60 fps on anything that might be slowed; a very wide pass at the decks; a face light; static 10 s room wides; whips in matching pairs; a strobe or torch into the lens; 10 s of clean venue sound and one line to camera.

## When to break a rule

Speech-led or daytime pieces relax rule 1: cut to the words. With no drop, use the strongest section change for rules 2 and 3. If footage cannot support a device, leave it out.

## Checking an edit

`python3 scripts/rules_check.py <edl.json> --sections sections.json` (add `--json` for a machine-readable result)

- It rebuilds the timeline and prints one line per check, grouped by rule: PASS, WARN or FAIL, the numbers, then each offending `clips[i]` with its timeline time. Exit 0 = no FAIL, 1 = at least one FAIL, 2 = unreadable input.
- FAIL: fix the clip, or tell Joe which rule gave way and why. WARN: it could not decide (no sections file, a missing source, an effect needing Joe's say-so); settle it by hand.
- Without `--sections` the per-section, section-start and drop checks only WARN. Always pass it for a film cut to music.
- Its limits are a table at the top of the script copied from this file; if they differ, this file wins.
- The NOT CHECKED list ending each report (pixels, sound, what is in a shot) is checked by eye and ear: the renderer's `levels` table covers black, ceiling and face brightness; the rest is the contact sheet, the face stills and listening.
- `--json` output also feeds the editor view: `review.py <edl> <film> <out.html> --sections sections.json --rules rules.json` shows the result in a Rules tab and marks the offending clips on the timeline.
