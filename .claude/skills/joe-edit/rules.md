# Editing rules

Read before writing an edit list. This file beats SKILL.md; Joe's instructions beat both. The rules come from five reference accounts (three editors), known mostly through machine-written descriptions: every number is a working limit, and limits with no source there are ours. Take technique only, never anyone's footage, music, graphics or name.

Times are seconds on the final timeline. A clip lasts `(out - in) / speed`. Start the `"why"` of a counted device with `flash:`, `strobe:`, `burst:`, `whip:`, `ramp:`, `slow:`, `hold:`, `texture-bw:` or `texture-lofi:`; black gaps use `strobe:` or `endcard:`. A ramp's parts share an id (`ramp:1`).

## 1. Cut to the song's sections

Shot length follows the section, not an even pace.

- Bands, seconds per shot (as `shot_band` in sections.py; this file wins): intro 1.5-3; build 1-2, no shot longer than the one before; groove 0.5-1.5, median 0.8-1.2; breakdown 2-6; outro 1.5-4.
- Drop: the drop image holds 0.5-1.5 s. One burst run per drop, at most 1.5 s, of 0.08-0.35 s shots (2-8 frames at 25 fps, 4-17 at 50), starting inside the `drop` section; otherwise that section uses the groove band. No bursts elsewhere.
- One slow passage: the longest breakdown, or with none, one run of 2-6 s shots after the first groove.
- Rising pace: without black gaps, holds and device clips, median shot length in the last third (before the end card) is shorter than in the first.
- Holds (Joe's style) are exempt: at most two, 4-20 s each, together at most a third of the film.
- A cut within 3 frames of every section start, unless a hold or spoken line crosses it.
- Beat-locking is unproven (one editor's measured clips aligned no better than chance): cut from `drops` and `sections`, treat `beats` as optional, never bend a good moment to a beat.
- No checker exists (`scripts/rules_check.py` is not written): check by hand.

## 2. Set up the drop

Open on venue sound, a spoken line or filtered music. The full track and the first hard image (a new clip, `nat` 0, not a device) land together on the first drop.

- Limits: setup 3-8 s (12 s with a hold); a clip starts within 1 frame of the drop time; before it, nothing from rule 3 except one riser and one ramp ending on the drop.
- Joe's cold open is this setup: keep it, with `"nat": 1` and a `sub` title.
- Edit list: `music.start` = drop time in the track minus drop time on the timeline. For a filtered intro, pre-build the audio (venue sound or `lowpass` up to the drop) as `music.src`. Rely on the filter change and the picture, not quietness: render.py's one-pass loudnorm flattens level steps (measured: 26 dB became 0).
- Needs engine support: two-pass loudnorm or a switch, a music timeline offset, a timed filter, ducking under speech.

## 3. Fewer effects, placed harder

Every join is a hard cut; the engine has nothing else. The caps are the limit; "90% hard cuts" describes the references, not a check.

- Caps per film: 1 flash of 0.04-0.12 s; 1 strobe run of up to 6 black inserts of 0.04-0.12 s, each against 0.12-0.2 s of picture; 1 whip; 2 speed ramps. Flash, strobe and whip fall from the drop time to 4 s after; a ramp may start 2 s before.
- Sound effects: only under those and the drop, at most 4, gain 0.4-0.6, `at` from 2.5 s before to 0.5 s after the moment.
- Edit list: flash = overexposed source (strobe, torch, pyro) left ungraded, else `"fx": "flash"` (a brightness lift, not white). Strobe = `{"black": d}` between short clips. Ramp = one moment as 2-3 clips with stepped `speed` (1, 0.5, 1); steps below 1 pass rule 7's rate test. Whip = a cut inside an in-camera whip blur, directions matched.
- Needs engine support: true white frame, invert flash, synthetic whip, eased ramps, freeze frames, brightest-frame search.

## 4. Club grade

Deep blacks, venue colour left on skin, fine grain, soft halation on lights, a light vignette; faces stay readable. The opposing hues (red against blue, purple or teal) come from the venue's light: the grade keeps them, it does not create them.

- Limits, `club` clips, as targets on stills: darkest 1% of full-range luma (0-255) at or below 16; nothing at 250 or above; saturation at most 1.1; LUT strength at most 0.7. Venue colour is not white-balanced out (judgement).
- Edit list: a look by name only (`"look": "club"`; `room`/`street` per clip). A different LUT means a new style.json `looks` entry, path relative to `JOE_LUTS`; never copy a LUT into the repo. Grade originals, never an export.
- Needs engine support: the recipe below, a black point per look (lifted blacks need that, not more LUT), a per-edit LUT, split-toning, skin-sparing saturation.

### Grade recipe (not wired in)

style.json and render.py do not use this yet; until they do, the editor applies it by hand: grade each source clip to an intermediate and use that in the edit list with `"look": "none"` (titles then sit on top; flash clips stay ungraded).

`ffmpeg -i clip.mov -vf "<look>" -colorspace bt709 -color_primaries bt709 -color_trc bt709 -c:v libx264 -crf 12 -c:a copy clip.graded.mp4`

club:

```
hqdn3d=1.5:1.5:3:3,format=gbrp,curves=master='0/0.03 0.07/0.06 0.14/0.175 0.25/0.33 0.40/0.50 0.65/0.72 0.85/0.88 1/0.96':r='0/0 0.2/0.193 0.8/0.805 1/1':b='0/0.005 0.2/0.21 0.8/0.79 1/0.99',vibrance=intensity=0.15,split[m][h];[h]scale=iw/4:ih/4:flags=bilinear,curves=all='0/0 0.55/0 1/1',gblur=sigma=7,colorchannelmixer=rr=1.0:gg=0.45:bb=0.22[hs];[hs][m]scale2ref=flags=bilinear[hh][mm];[mm][hh]blend=all_mode=screen:all_opacity=0.4,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,noise=c0s=4:c0f=t+u,vignette=angle=PI/10
```

room (club washes a lit room orange):

```
hqdn3d=1.5:1.5:3:3,format=gbrp,curves=master='0/0.03 0.08/0.07 0.18/0.20 0.35/0.39 0.60/0.64 0.85/0.88 1/0.96',vibrance=intensity=0.10,split[m][h];[h]scale=iw/4:ih/4:flags=bilinear,curves=all='0/0 0.8/0 1/1',gblur=sigma=7,colorchannelmixer=rr=1.0:gg=0.45:bb=0.22[hs];[hs][m]scale2ref=flags=bilinear[hh][mm];[mm][hh]blend=all_mode=screen:all_opacity=0.2,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,noise=c0s=4:c0f=t+u,vignette=angle=PI/10
```

street:

```
hqdn3d=1.5:1.5:3:3,format=gbrp,curves=master='0/0.03 0.12/0.08 0.22/0.27 0.35/0.45 0.60/0.69 0.85/0.88 1/0.96':r='0/0 0.2/0.195 0.8/0.805 1/1':b='0/0.004 0.2/0.207 0.8/0.793 1/0.99',vibrance=intensity=0.10,split[m][h];[h]scale=iw/4:ih/4:flags=bilinear,curves=all='0/0 0.7/0 1/1',gblur=sigma=7,colorchannelmixer=rr=1.0:gg=0.45:bb=0.22[hs];[hs][m]scale2ref=flags=bilinear[hh][mm];[mm][hh]blend=all_mode=screen:all_opacity=0.28,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,noise=c0s=4:c0f=t+u,vignette=angle=PI/10
```

LUT variant of club (not default: blacks no deeper, highlights duller); `{LUT}` is a temp copy, named without spaces, quotes or colons, of `$JOE_LUTS/Neon/Neon 002 - Vibrant Crisp.cube`:

```
hqdn3d=1.5:1.5:3:3,format=gbrp,curves=all='0/0 0.14/0.16 0.25/0.30 0.6/0.64 1/1',split[ga][gb];[gb]lut3d='{LUT}'[gc];[ga][gc]blend=all_mode=normal:all_opacity=0.35,curves=all='0/0.03 0.5/0.5 1/0.96',split[m][h];[h]scale=iw/4:ih/4:flags=bilinear,curves=all='0/0 0.55/0 1/1',gblur=sigma=7,colorchannelmixer=rr=1.0:gg=0.45:bb=0.22[hs];[hs][m]scale2ref=flags=bilinear[hh][mm];[mm][hh]blend=all_mode=screen:all_opacity=0.4,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,noise=c0s=4:c0f=t+u,vignette=angle=PI/10
```

- Keep the `scale=out_color_matrix=bt709` step and the encoder flags, or reds and magentas come out brighter (render.py's grade has this fault). In a `-filter_complex`, prefix `[0:v]` and keep the labels unique per clip.
- Measured on stills from Joe's exports (indicative): black floor 8 of 255; highlight ceiling 245; dim faces 35 to 40 and 37 to 43, a lit face 98 to 120; blacks near 15 go to 13, blacks lifted to 29-30 stay near 33.
- Face check before rendering, every face shot: export a still through the same `-vf` (`-ss <t> -frames:v 1`), view it at phone size and measure the face's median luma. Pass at 40 of 255 (our threshold). A face within 8 levels of the frame's black stays a silhouette: pick another take.

## 5. Titles nearly gone

Subtitles only where someone speaks.

- Limits: one title or none over picture: a `left` entry, optionally with a `right` entry (date) sharing its times, counted as one; it starts in the first 3 s and lasts at most 4 s. `sub` titles only over clips with `nat` above 0. No other text.
- End card: the last clip is `{"black": d}`, d 1-4 s; the `JOE SAW THIS` title (`"pos": "center"`) starts at the total running time minus d and ends at the total. A repeated film title gets its own `{"black"}` of 1-2 s just before; both together at most 4 s, or 10% of the film if smaller.
- Needs engine support: per-title size, colour, tracking, pop-on without fade; word-by-word subtitles.

## 6. One texture device

- Limits, one or the other: one contiguous run of `"fx": "bw"` clips, 3-12 s, or at most 4 lo-fi inserts (real phone, CCTV or camcorder clips, `"fit": "pillar"`) of at most 1.5 s. Joe's colour-bars break (`{"bars"}`) and pillarboxed phone or fisheye inserts each count as the one device. A whole film in black and white needs Joe's say-so.
- Needs engine support: synthetic lo-fi, step-printing, stutter; split screens, grids and Joe's timecode overlay (each would be the device).

## 7. Slow motion sparingly

- Limits: at most 2 clips (face or crowd moments) with `speed` below 1, ramp parts aside; `speed` 0.5-0.8; 1.5-4 s on screen; `"nat": 0`.
- Rate test (ramp steps too), by `ffprobe`: source fps times `speed` at least the timeline fps. On a 50/60 fps timeline 24 is enough if Joe accepts the shot moving at half the film's frame rate (say so in the `why`), or set `"fps": 25` for the film.
- Never interpolate. 25/30 fps footage plays at full speed.
- Needs engine support: a source-rate check (render.py duplicates frames silently; measured 13 of 30 distinct at half speed on a 50 fps timeline).

## Evidence

Description only unless marked measured. Rule 1: five accounts; burst-and-hold measured on one. Rule 2: four. Rule 3: hard cuts five, flashes and whips three, strobing one; cuts and flashes measured on one, on non-club pieces. Rule 4: five; the one measured grade (non-club) was near-monochrome with one accent, not two hues. Rule 5: five; one film measured. Rule 6: one. Rule 7: five; frame rates guessed.

## Order of work

1. Track: Joe's, or one cleared for use; never rip or download a commercial song. For trending audio Joe adds in the app, ask him for its bpm and drop time, cut to a cleared or synthesised guide matching both, and deliver with it muted.
2. Run `scripts/sections.py <track> --json sections.json` (`--plot` draws it as text; exit 2 = bad input). Use `sections` (start, end, label, energy, shot_s), `drops` and `warnings`; `bpm`, `bpm_candidates`, `beat_confidence`, `beats` and `drop_details` are background. Below `beat_confidence` 2.0 there are no drops and no groove: cut by sections and energy. The `drop` section is a window of at most 2.5 s. A label can repeat with a different `energy`. Tempo can read at half or double: never count bars from `bpm`.
3. Choose the hook (a cold-open line or gag, or two contrasting shots); put the drop image on the first drop; fill each section inside its band; place the effects and their sounds.
4. Check face stills, grade, then title and end card.
5. Check every limit by hand against the edit list and sections.json; fix each failure or name the rule that gave way.

## What the shoot must provide

50/60 fps on anything that might be slowed; a very wide pass close to the decks; an on-camera face light; static 10 s room wides; whips shot in matching pairs; a strobe or torch into the lens for a real flash frame; 10 s of clean venue sound and one line to camera.

## When to break a rule

Speech-led or daytime pieces relax rule 1: cut to the words. With no drop, use the strongest section change for rules 2 and 3. If the footage cannot support a device, leave it out.
