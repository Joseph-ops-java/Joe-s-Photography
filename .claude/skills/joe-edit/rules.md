# Editing rules

Read before writing an edit list. This file beats SKILL.md; Joe's instructions beat both. The rules come from five reference accounts (three editors), known mostly through machine-written descriptions: every number is a working limit, some of them ours. Take technique only, never anyone's footage, music, graphics or name.

Times are seconds on the final timeline. Keys are defined in the `scripts/render.py` docstring; `render.py <edl> --check` validates them and prints the timeline (`--plan` as JSON). Start the `"why"` of a counted device with `flash:`, `strobe:`, `burst:`, `whip:`, `ramp:`, `slow:`, `hold:`, `texture-bw:` or `texture-lofi:`; black gaps use `strobe:` or `endcard:`.

## 1. Cut to the song's sections

- Bands, seconds per shot (as `shot_band` in sections.py; this file wins): intro 1.5-3; build 1-2, no shot longer than the one before; groove 0.5-1.5, median 0.8-1.2; breakdown 2-6; outro 1.5-4.
- Drop: the drop image holds 0.5-1.5 s. One burst run per drop, at most 1.5 s, of 0.08-0.35 s shots (2-8 frames at 25 fps, 4-17 at 50), starting inside the `drop` section; otherwise that section uses the groove band. No bursts elsewhere.
- One slow passage: the longest breakdown, else one run of 2-6 s shots after the first groove. In a film under 35 s (before the end card) with no breakdown, a single 2-6 s shot is the slow passage; SKILL.md's shape puts it last, before the end card. The slow passage is not judged against the groove band.
- Rising pace: ignoring black gaps, holds, device clips and the slow passage, the median shot is shorter in the last third (before the end card) than in the first.
- Holds (Joe's style) are exempt: at most two, 4-20 s each, together under a third of the film.
- A cut within 3 frames of every section start, unless a hold or spoken line crosses it.
- Edit list: a burst is `{"burst": [...], "frames": n}` placed after the drop image, n = seconds times fps. It adds no flash unless it carries `"flash": true`, which counts as the film's one flash (rule 3).
- Beat-locking is unproven (one editor's measured clips aligned no better than chance): cut from `drops` and `sections`; `beats` is optional. Never bend a good moment to a beat. `scripts/snap.py <edl> <beats.json>` reports each cut's offset from the `scripts/beats.py` grid and moves only cuts marked `"snap": true`; mark a cut only where the picture has no moment to protect, bound the roll with `"in_min"` / `"out_max"` on the clips, and look at the frames it lists as newly shown.
- Check every edit list with `scripts/rules_check.py` (see "Checking an edit" at the end); what it cannot check, check by hand.

## 2. Set up the drop

Open on venue sound, a spoken line or filtered music. The full track and the first hard image (a new clip, `nat` 0, not a device) land together on the first drop.

- The track reaches the end of the film (end card included): `music` length minus `start` plus `at` at least the film's length. Otherwise it stops dead under the sign-off.
- Limits: setup 3-8 s (12 s with a hold); a clip starts within 1 frame of the drop time; before it, nothing from rule 3 except one riser and one ramp ending on the drop.
- Joe's cold open is this setup: keep it, with `"nat": 1` and captions.
- Edit list: `music.at` minus `music.start` = drop time on the timeline minus drop time in the track. `"filter_until": <drop time>` muffles the music until the drop. Loudness is one static gain, so a quiet setup stays quiet (measured: 21 dB below the drop).

## 3. Fewer effects, placed harder

Hard cuts unless listed here. The caps are the limit; "90% hard cuts" describes the references and is not checked.

- Caps per film: 1 flash; 1 strobe run of up to 6 black inserts of 0.04-0.12 s, each against 0.12-0.2 s of picture; 1 whip; 2 speed ramps. Flash, strobe and whip fall from the drop time to 4 s after; a ramp may start 2 s before.
- Sound effects: only under those and the drop, at most 4, gain 0.6-0.8 (the `scripts/sfx.sh` kit is normalised to -3 dBFS; at 0.4-0.6 it measured 26-54 dB under the music), `at` within 3.1 s before to 0.5 s after. `riser.wav` (3.0 s) goes at hit minus 3.0 and `swell.wav` (1.5 s) at hit minus 1.5, so they end on the hit. The music dips 2.5 dB under the attack of a hit only (about 0.1 s), never under a whoosh, a riser or a tail: an effect on the drop must add to it.
- Edit list: flash = a 0.04-0.12 s clip of overexposed source (strobe, torch, pyro) with `"look": "none"`, else `"fx": "flash"` (a 0.12 s white pop) or `"invert"`. Strobe = `{"black": d}` gaps between short clips; `"fx": "strobe"` (a 0.32 s flicker) counts as the run. Whip = a cut inside an in-camera whip blur, directions matched, else `"trans": "whip"`. Ramp = `"ramp": [[t, speed], ...]` on one clip, with `"ease": true`; speeds below 1 pass rule 7's rate test.
- `shake`, `punch`, `reverse`, `freeze` and `dissolve`: only on Joe's say-so. The sign-off's white pop is not counted.

## 4. Club grade

Deep blacks, venue colour left on skin, fine grain, soft halation on lights, a light vignette; faces stay readable. The opposing hues (red against blue, purple or teal) are the venue's light: the grade keeps them, it does not create them.

- Limits, `club` clips, as targets on stills: darkest 1% of full-range luma (0-255) at or below 16; nothing at 250 or above (the renderer prints both per clip after every render and warns above 20 and 250; `render.py <edl> <film> --levels` repeats it); saturation at most 1.1; LUT strength at most 0.7. Venue colour is not white-balanced out (judgement).
- Edit list: `"look": "club"`, or `room`/`street` per clip; give every face shot a `"face"` box so the engine exposes for it (`scripts/faces.py <edl>` finds them; the levels table warns "face under 40" and "face silhouette"). A different LUT goes in the edit's `"looks"` override as a path relative to `JOE_LUTS`; never copy a LUT into the repo. Grade originals, never an export.
- The engine has the black point and a soft highlight ceiling at 245. Still needing engine support: grain, halation and vignette (the recipe below). Do not fake them with a stronger LUT.

### Grade recipe (not wired in)

style.json and render.py do not use this yet; until they do, the editor applies it by hand in place of the engine look: grade each source clip to an intermediate and use that in the edit list with `"look": "none"`.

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

- Keep the `scale=out_color_matrix=bt709` step and the encoder flags, or reds and magentas come out brighter.
- Measured on stills from Joe's exports (indicative): black floor 8 of 255; highlight ceiling 245; dim faces 35 to 40 and 37 to 43, a lit face 98 to 120; blacks near 15 go to 13, blacks lifted to 29-30 stay near 33.
- Face check before rendering, every face shot: export a still through the same `-vf` (`-ss <t> -frames:v 1`), view it at phone size and measure the face's median luma. Pass at 40 of 255 (our threshold). A face within 8 levels of the frame's black stays a silhouette: pick another take.

## 5. Titles nearly gone

- Limits: one title or none over picture: a `left` entry, optionally with a `right` entry sharing its times, counted as one. The right entry is the date or the place only (the references and Joe's own films put nothing else there); it starts in the first 3 s and lasts at most 4 s. Captions or `sub` titles only where someone speaks (clips with `nat` above 0). No other text.
- End card: the last clip is `{"black": d, "signoff": "JOE SAW THIS"}`, d 1-4 s. A repeated film title gets its own `{"black"}` of 1-2 s just before, with a `center` title timed from `--plan`; both blacks together at most 4 s, or 10% of the film if smaller.

## 6. One texture device

- Limits, one or the other: one contiguous run of `"fx": "bw"` clips, 3-12 s, or at most 4 lo-fi inserts of at most 1.5 s (real phone, CCTV or camcorder clips with `"fit": "pillar"`, or `"fx": "cctv"`). Joe's colour bars (`{"bars"}`), `split`, `grid` and `"fit": "fisheye"` each count as the one device. A whole film in black and white needs Joe's say-so.

## 7. Slow motion sparingly

- Limits: at most 2 clips (face or crowd moments) with `speed` below 1, ramp parts aside; `speed` 0.5-0.8; 1.5-4 s on screen; `"nat": 0`.
- Rate test (ramp steps too): source fps times `speed` at least the timeline fps; `--check` warns "slow motion" when it fails. On a 50/60 fps timeline 24 is enough if Joe accepts the shot moving at half the film's frame rate (say so in the `why`), or set `"fps": 25`.
- Never interpolate or frame-blend to slow. 25/30 fps footage plays at full speed.
- Not slow motion: a 60 fps clip conformed to a 50 fps film with `"speed": 0.8333` (every source frame shown once). `"fps_mode": "blend"` on a clip of another frame rate is a frame-rate conversion, not a slow-down; it softens the picture, so use it only where dropped frames visibly judder.

## Evidence

Description only unless marked measured. Rule 1: five accounts; burst-and-hold measured on one. Rule 2: four. Rule 3: hard cuts five, flashes and whips three, strobing one; cuts and flashes measured on one (non-club). Rule 4: five; the one measured grade (non-club) was near-monochrome with one accent, not two hues. Rule 5: five. Rule 6: one. Rule 7: five; frame rates guessed.

## Order of work

1. Track: Joe's, or one cleared for use; never rip or download a commercial song. For trending audio Joe adds in the app, ask for its bpm and drop time, cut to a cleared or synthesised guide matching both, and deliver with it muted.
2. Run `scripts/sections.py <track> --json sections.json` (`--plot` draws it as text; exit 2 = bad input). Use `sections` (start, end, label, energy, shot_s), `drops` and `warnings`; `bpm`, `bpm_candidates`, `beat_confidence`, `beats` and `drop_details` are background. Below `beat_confidence` 2.0 it gives no drops and no groove: cut by energy. The `drop` section is a window of about 2.5 s. A label can repeat with a different `energy`. Tempo can read at half, double or two-thirds (it read 92.7 for a 139.1 bpm track): never count bars from this `bpm`. For a bpm to quote to Joe or a beat grid, run `scripts/beats.py` and check its `alt_bpm` and `confidence` (below about 0.45 = no steady tempo in that stretch).
3. Choose the hook; put the drop image on the first drop; fill each section inside its band; place the effects and their sounds.
4. Check face stills, grade, then title and end card.
5. Run `render.py --check`; check every limit by hand against its timeline and sections.json; fix each failure or name the rule that gave way.

## What the shoot must provide

50/60 fps on anything that might be slowed; a very wide pass at the decks; a face light; static 10 s room wides; whips in matching pairs; a strobe or torch into the lens; 10 s of clean venue sound and one line to camera.

## When to break a rule

Speech-led or daytime pieces relax rule 1: cut to the words. With no drop, use the strongest section change for rules 2 and 3. If footage cannot support a device, leave it out.

## Checking an edit

This replaces "check by hand" in rule 1 and step 5 for everything an edit list shows.

`python3 scripts/rules_check.py <edl.json> --sections sections.json` (add `--json` for a machine-readable result)

- It rebuilds the timeline and prints one line per check, grouped by rule: PASS, WARN or FAIL, the numbers, then each offending `clips[i]` with its timeline time. Exit 0 = no FAIL, 1 = at least one FAIL, 2 = unreadable input.
- FAIL: fix the clip, or tell Joe which rule gave way and why. WARN: it could not decide (no sections file, a missing source, an effect needing Joe's say-so); settle it by hand.
- Without `--sections` the per-section, section-start and drop checks only WARN. Always pass it for a film cut to music.
- Its limits are a table at the top of the script copied from this file; if they differ, this file wins.
- The NOT CHECKED list ending each report (pixels, sound, what is in a shot) is still checked by hand, with the face stills of rule 4.
