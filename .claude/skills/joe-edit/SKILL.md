---
name: joe-edit
description: Edit Joe's footage or photos into a finished film without step-by-step direction — pull the shoot from Drive, find the best moments, cut to music, grade, sound design, titles, export in the original aspect ratio at 1080p-2K. Use when Joe says a shoot is uploaded, gives a concept, or asks to edit his footage, make a reel or a film, make a photo film or slideshow from stills, recut an existing export, grade or colour footage, fix dark faces, add music or sound, or export for Instagram or YouTube.
---

# Joe edit

Joe shoots nightlife and events, uploads to Drive, gives a concept. You deliver the finished film. Don't ask him
to direct each step: make the calls, show the result, then take notes.

**Three documents.** This file is the workflow. `rules.md` holds the numeric limits (shot lengths per song
section, effect caps, grade, titles, slow motion): read it before writing any edit list; it wins over this file,
and Joe's word beats both. `reference.md` is look-up detail (every edit-list key, looks, presets, photo moves,
what each warning means): open the section a step names. `render.py -h` is the full edit-list syntax.

`style.json` holds his measured style, the looks and the delivery presets. Scripts are in `scripts/` (each
prints its usage with `-h`). Work in the scratchpad; only films he approves go in `film/`.

**Needs** ffmpeg + ffprobe and python3 with numpy. Optional: onnxruntime (face detection and tracking; without
it choose face boxes by eye) and Node + Playwright (animated titles; without it they are drawn plain, with a
warning).

**Delivery default:** the footage's own aspect ratio and frame rate, 1080p minimum, 2K (1440p) maximum. Never
vertical, never a forced frame rate, unless Joe asks.

## What Joe provides

- A Drive folder for the shoot, shared as **Anyone with the link** (private files cannot be downloaded here).
- A concept: one or two lines on the night, the feeling, who matters. If it is missing, ask once, then proceed.
- Optional: a music track, reference links, the LUT pack (`JOE_LUTS`), an SFX pack, his sign-off tag as a file.

## Tools

| Script | Use |
|---|---|
| `drive_fetch.sh <fileId> <out> [size]` | Download a link-shared Drive file (resumes; `--manifest` for a whole shoot: reference.md 12). Never pull video through the connector's download tool: it returns the bytes inline. |
| `luts_fetch.sh <fileId> [dir]` | Fetch and unpack the licensed LUT pack; prints the `export JOE_LUTS=...` line to run. Never write the file ID into a file. |
| `probe.sh <file> [dir] [--cuts] [--dense [fps]] [--from S --to S]` | One file: streams, duration, luma, loudness, true peak, a 20-frame sheet (`--cuts`: the cuts of an edited film). `--dense` adds sheets at 2 frames a second, each tile labelled with its time; `--dense 10 --from 9.5 --to 11.5` sheets the frames around a cut. |
| `selects.py <clips or photos...> --out dir [--cuts] [--fast] [--jobs N]` | First pass over a shoot: ranks every second and every photo, prints the best moments with face boxes and the speech candidates. `--cuts` only for an edited film. |
| `flashes.py <clips...>` | Finds overexposed frames (strobe, torch, pyro) for the film's one flash and prints the clip to paste. |
| `stt_audio.sh <video> <mp3>` | Small speech track for a transcription upload; `--passages` / `--map` send only the speech candidates (reference.md 12). |
| `sections.py <track> --json s.json [--drop T]` | Song structure: sections with shot-length bands, and **drop times** (`--drop` sets one by hand). |
| `beats.py <track> [--start S --dur D] [--sections s.json] [--bpm-hint N] --json b.json` | **Tempo and beat grid** (`bpm`, `alt_bpm`, `confidence`, `beats`). `bpm` null = no beat there. |
| `guide.py --bpm B --drop T --out dir` | A timing guide (wav, its sections and beats, `sync.txt`) when there is no track yet. |
| `sfx.sh <dir>` | Synthesised sound kit (whoosh, impact, subdrop, riser, swell, shutter, tick). |
| `faces.py <edl> [--write out.json] [--all]` | Finds a `"face"` box for every clip that has none and flags dark faces. Small and silhouette boxes are printed, not written. Clips marked `"face": false` are still read. |
| `render.py <edl> [--check\|--plan\|--draft]` | The renderer. Also `--no-luts`, `--no-cache`, `--keep`; `render.py <edl> <film> --levels [--json]` re-reads a rendered film. |
| `rules_check.py <edl> --sections s.json [--json]` | Tests the edit list against `rules.md`: PASS / WARN / FAIL per rule. |
| `snap.py <edl> <beats.json>` | Reports each cut's distance from the beat grid; moves only cuts marked `"snap": true`. |
| `review.py <edl> <film> <out.html> --stage "<name>" [--sections s.json] [--rules r.json]` | The editor view Joe watches in Claude Code. |
| `qc.py <film.mp4> [--guide] [--draft] [--json]` | Delivery checks on an encoded file: loudness, true peak, silence, audio gaps, sync, tags, black bars or wedges at the frame edges. |
| `sound_qc.py <film> [--edl edl] [--sections s.json] [--drop T]` | What a listener would catch, measured (clicks, the hole, clipping, mono, the drop's jump, masked effects, speech against music: reference.md 6). |
| `cuts.py <film> [--json f] [--plan edl [--sheet s.jpg]]` | Cut and flash times of an edited film (not camera files; no dissolves); `--plan <edl>` checks a rendered film against its edit list; `--sheet`: one frame per shot. |
| `to_resolve_lua.py`, `to_resolve.py` | Resolve hand-off, only if he asks (reference.md 10). |
| `selftest.py [--only name]` | Regression tests on synthetic footage (`scripts/tests/`). Run after changing any script. |

`captions.py`, `titles.js` and `picture.py` are called by the other scripts; you do not run them.

## Steps

Do them in this order. Each step names what it hands to the next.

1. **Fetch.** Drive connector `search_files` for the folder and its videos, then `drive_fetch.sh` each. If
   `JOE_LUTS` is not set: read the memory note `reference_lut_pack_drive_location`, run `luts_fetch.sh <that ID>`
   and run the `export` line it prints.
2. **Probe and selects.** `selects.py <all clips> --out <dir>` (add `--fast` for hours of footage, then rerun
   without it on the clips that matter). Read its sheets and `selects.json`: 40 ranked moments with in/out,
   faces, `focus`, a `face` box and flags. The score finds candidates (unvalidated weights); you choose.
   Keep what serves the concept, `probe.sh <clip> <dir> --dense` any clip the concept names that scored low,
   and check every `speech_candidates` passage (unvalidated; music vocals fire it): that is where a spoken line
   may sit. `face-silhouette` and `away` moments are texture, not heroes; `face-dark` ones need the `face` box;
   look at one `shaky` or `soft` take before trusting the flag. `flashes.py <all clips>` lists real flash
   frames. Write the log down. Keys and flags: reference.md 12.
   Photos: see "Photo films". An export as the only source: see "Recutting an export".
3. **Transcribe, if anyone speaks.** For a line or two, type the word file by hand (reference.md 2). For more,
   AssemblyAI (it spends credits: only with Joe's OK): `stt_audio.sh`, then `create_upload_url` → its curl →
   `submit_transcript` → `get_transcript` with `include_words`, and save the JSON. Song lyrics come back as
   speech; keep only lines said on camera.
4. **Music, sections, beats.** Joe's track, or one cleared for use (say which). Never rip a commercial song. If
   he gave none, ask once ("send the track, or the name of the sound you will add in the app") and meanwhile cut
   to a cleared guide: a track from a library he licenses, the music of one of his earlier films as a timing
   guide only, or `guide.py` at the bpm and drop time of the sound he adds in the app. A guide is left out
   of the file: `"guide": true` in `"music"`. **That file is a picture lock, not a finished film**; hand it
   over as such, saying it has no music and which guide it was cut to (bpm, drop time). A generated track
   spends credits: only with his OK. The track must cover the film, end card included. Then
   `sections.py <track> --json s.json` and `beats.py <track> --sections s.json --json b.json`. Quote bpm from
   `beats.py` only, after checking `alt_bpm` (70 can read as 140), `ambiguous` and `confidence` (under about
   0.45: no steady tempo there, rerun with `--start/--dur`). Act on every "not stable", "possible drop" and
   "tempo changes" warning before placing the drop image (reference.md 13). For structure, look at 3-5 current films of the same kind (web search): hook,
   length, where the peak sits. No copied footage, music or graphics.
5. **Edit list.** Write it from the log, following `rules.md` and "Edit rules" below; keys are in reference.md 1
   and `render.py -h`. Give every clip a `"why"`. Paste `face` (and `focus` for 9:16) from `selects.json` only
   onto a clip that holds that moment's `face_t` in the same shot; for every other face shot run
   `faces.py <edl> --write <new.json>`, look at the frames of the boxes it printed but did not write, and set
   `"face": false` on clips with no face to expose for. Add the sound design ("Sound" below).
6. **`render.py <edl> --check`.** Validates keys, sources (a download cut short stops here) and LUTs and prints the timeline, each photo's move,
   the `pre-grade:` decisions, how the end card arrives, and for each slowed clip the best option. Fix every
   error, read every warning (reference.md 7). `--plan` gives the timeline as JSON for placing titles and
   sounds. Mixed 50/60 fps footage and slow motion are decided here, before any full render (reference.md 4).
7. **`rules_check.py <edl> --sections s.json`.** Fix every FAIL or name the rule that gave way. Keep
   `--json > r.json` for the review page. Optional: `snap.py <edl> b.json` shows where cuts sit against the beat.
8. **Draft.** `render.py <edl> --draft` (half size, quick) writes `<name>.draft.mp4`, never the deliverable's
   name. Read the `exposure` line (`face 34>53` = face before and after the grade), the `levels` table (per
   clip, burst entry, split panel and grid cell: darkest 1%, brightest 1%, face median, other faces found) and
   every warning. The ones that matter most: milky (darkest 1% above 20), clipped (above 250), a face under the
   floor of 50, under 40 or a silhouette, `edges:`, `split:`, `BLACK EASED`, a title on a bright background,
   music ends early. Fix and redraft; unchanged clips come from a cache (`$JOE_CACHE`; reference.md 8), so a
   redraft takes 20-40 s. Grain does not survive the draft encode. Look at every face shot:
   `cuts.py <draft> --plan <edl> --sheet s.jpg --tile 960 --cols 3`.
9. **Review page.** `review.py <edl> <draft> <out.html> --stage "Rough cut" --sections s.json --rules r.json`
   and send it (see "Showing the work"). Take Joe's notes; repeat 5-9.
10. **Full render.** `render.py <edl>` (2-15 min; stderr ends `DONE` or `FAILED`). Never deliver a draft. Format is `"native"` unless
    Joe asks for a 9:16 `"reel"`. For Instagram add `"deliver": ["master", "instagram"]` (16:9 stays 1920x1080);
    `"youtube"` is the third preset (reference.md 4). The render stops when a look's LUT is missing: fix
    `JOE_LUTS`. `--no-luts` output is not the look and is never delivered.
11. **Delivery checks, in this order.**
    1. `qc.py <film>` on **every** deliverable (master, `.instagram.mp4`, `.youtube.mp4`): loudness within
       0.5 LU of -14 LUFS, true peak at or under -1 dBTP, no audio gaps, video starts at 0, no black bars at
       the edges (a letterbox is a WARN). `--guide` for a picture lock.
    2. `sound_qc.py <master> --edl <edl> --sections s.json`. A FAIL is not delivered. Fix every WARN or say in the report why it stays.
    3. `probe.sh <film> <dir>`, and `cuts.py <film> --plan <edl> --sheet <sheet.jpg>` for one frame of every
       shot. Read them at phone size: faces readable, titles inside the safe area,
       no clipped captions, no unplanned black frame.
    4. `cuts.py <film> --plan <edl>`: planned cuts the picture does not show, and picture changes away from
       any planned cut (a pan, a strobe).
12. **Deliver** the film and the editor view of the final (`review.py ... --stage "Final"` on the master). Say
    what you chose and why, what was measured, and that nothing was watched in motion or heard.

## Edit rules (his style; numbers are in `rules.md`)

- **Hook.** Open on a person or a gag within the first second: a top-ranked moment with a readable face that
  fits the concept. The setup (venue sound, a spoken line, or music under `filter_until`) runs 3-8 s; the
  full track and the first hard image land together on the first drop from `sections.py`.
- **Shape.** Arrival / pre-drinks → the room fills → peak → one quiet beat → black, then the "JOE SAW THIS"
  sign-off, always last. The quiet beat is the film's slow passage (rule 1): in the song's breakdown when the
  film has one, otherwise the last shot before the end card. Under 35 s it is ONE 2-6 s shot; longer films use
  a run of two or more. It may be one of the two slowed clips if that is 2-4 s on screen.
- **End card.** His own card is a small tag the renderer cannot draw. Use, in this order: his tag file
  (`"signoff_clip"`), a clip of the card cut from one of his exports, or the plain text card
  `{"black": d, "signoff": "JOE SAW THIS"}`, which is a stand-in: say so and ask for a clean clip of his tag.
  The card arrives the way the music ends (a white pop after a loud ending, a fade up after a quiet one) and
  always fades out; `"signoff_in"` / `"signoff_out"` override (reference.md 1 and 2).
- **Pace follows the song's sections**: shot lengths come from the `shot_s` band of each section. His holds
  (4-20 s on a real moment, at most two) are exempt; a hold with no speech must contain movement.
- **One burst per drop** (`{"burst": [...], "frames": n}`), after the drop image.
- **Effects are capped per film** (rule 3): 1 flash, 1 strobe run, 1 whip, 2 speed ramps, all at the drop.
  `shake`, `punch`, `reverse`, `freeze`, `dissolve` only on Joe's say-so. Hard cuts otherwise. Recipes for the
  flash and the strobe run: reference.md 2.
- **One texture device per film** (rule 6): a B&W run, or lo-fi inserts, or one of his devices: `split`,
  `grid`, `{"bars": 0.3}`, `"fit": "fisheye"`.
- **Slow motion** only from 50/60 fps footage, `speed` 0.5-0.8, at most 2 clips. Follow the `Best here:` line
  `--check` prints for each slowed clip. Half speed of 50 fps footage stays in a 50 fps film. Never lower the film's rate
  for one slowed clip, never frame-blend to slow; optical flow (`"fps_mode": "flow"`) only where it measured
  clean.
- **Text.** One title or none (name left, date or place right) in the first 3 s for at most 4 s. Captions only for
  spoken lines that carry a joke or the story, on clips with `"nat": 1`.
- **Beat.** Do not bend a good moment to a beat. Snap only cuts with nothing to protect, never the drop cut
  (reference.md 2).
- **Length.** Social cuts 20-35 s. Keep the longer cut for the site.
- **9:16** only on request: `"format": "reel"`, `"focus"` per clip, and check every shot.
- **Ask Joe before** ending without the sign-off, adding a text hook, or looping the ending (`"music":
  {"fade_out": 0}`): these break rule 5.

## Sound

- **Music** is the bed. One static gain to -14 LUFS (`"lufs"`): no leveller, so the drop keeps its jump and a
  quiet intro stays quiet. Set `at` and `start` so the track's drop lands on the drop image.
- **Speech** is any clip with `"nat"` at 0.5 or more: it is cleaned up and the music ducks 10 dB under it.
  `nat` below 0.5 is ambience: no duck. `a_lead` / `a_tail` let a line start before or run past its picture.
  No `nat` on ramped or reversed clips.
- **Effects.** At most 4, only under the drop and the capped effects, gain 0.6-0.8 (lower is inaudible on a
  phone). Risers and swells end on the hit; an impact or subdrop sits on the drop time (placement:
  reference.md 6). Set `"sfx_dir"` to the kit so a sign-off that pops gets its impact. Nobody has listened to
  the kit.
- **Devices:** `"filter_until"` (music muffled until the drop; `"filter_hz"` sets how muffled, default 900:
  under about 500 a phone speaker plays almost nothing), `"tape_stop"`, and one **hole** before the drop:
  `{"black": d, "why": "hole: ..."}` of at most 0.3 s ending on the drop frame, with the same span in
  `"music": {"mute": [[from, to]]}`.
- **`sound_qc.py` reports levels, not taste.** Its common findings are edit decisions: a drop that jumps only
  in the bass will not land on a phone speaker; an effect 15 dB under the music is masked (raise its gain or
  drop it).
- **Tell Joe once** how loud his own exports are (reference.md 6).

## Grade

One grade, applied by the renderer; nothing is graded by hand. Looks: `club`, `room`, `street`, `none`, per clip
via `"look"`. Detail and numbers: reference.md 3; limits: `rules.md` rule 4.

- **Faces first.** Darker skin under red or purple light must read on a phone at half brightness. Give every
  face shot a `"face"` box (from `selects.json` or `faces.py`): the clip is exposed for that face. A wrong box
  exposes the shot for the wrong thing, so check them. Shots in the same room and light share a `"scene"`.
- **Every face, not one.** A face that would still end under 60 gets a soft local lift, tracked through video:
  the clip's `"face"`, the boxes in `"faces"` (a group: `faces.py --all` prints them) and faces the detector
  finds. The lift is a gain of at most 1.6, less where the wall round the face would glow, so a face under
  about 35 stays under the floor: `levels` warns under 50, and a silhouette or "under 40" means another take.
  `"face": false` switches the frame-wide exposure off only: people are still read, and listed `"faces"` keep
  their lift. Use that pair when `exposure` warns of a whole picture brightened for a small face.
- **Graded sources.** The look assumes camera originals. Read the `pre-grade:` lines: a matte export gets a
  smaller share of the look. Override with `"pregrade"` (`false` = full look, `true` or a share) on a clip or
  the film. A grade with deep blacks cannot be detected: say `"pregrade": true`.
- LUT strength never above 0.7. Blacks near true black, not matte grey. Venue colour stays on skin; do not
  white-balance it out. Never `club` on a lit room (white walls glow orange).
- Log footage: `"log": "slog3"` or `"input_lut"` on the clip; HLG/PQ convert by themselves.
- **The looks are provisional** (tuned on his graded exports): on the first raw shoot follow
  `looks_provisional` in `style.json` and tell Joe the grade is a first pass.

## Photo films

A photo is a clip: `{"src": "a.jpg", "in": 0, "out": 1.5, "move": "push"}` shows it for `out - in` seconds.
Every step above applies; reference.md 5 has the moves, framing and panel rules.

- **Selects.** `selects.py <photos...> --out dir` ranks stills into `photos.json` and sheets (look at the
  photos it names as "no face found": a back-lit profile is one), then `faces.py`.
  Start the edit list from the `spread` it prints, so one person does not fill three shots in a row; its
  `people` groups go by clothes colour and are a hint: look first.
- **Moves** are slow (3-4% a second); under 0.8 s, hold. `punch` is the photo film's hit: at most two, on the
  drop. A punch always crops: a photo whose subject fills its frame holds instead. Give a `"subject"` box when
  the shot is about a thing as well as a face.
- **Check stills** wherever `--check` warns that a face, `keep` or `subject` box is cut, headroom is lost, a
  `split:` panel cannot hold its faces, or a framing is upscaled.
- Give a split `"bleed": true`. A portrait photo is shown whole on a blurred fill, never stretched.
- Photo-only films run at 25 fps in the photos' shape (3:2 gives 2160x1440). Photos Joe already edited carry
  his grade: set `"pregrade": true` on the film (one small share of the look for every photo; black point and
  face lifts still act). `"look": "none"` also switches the face lifts off: only when no face is dark.

## Recutting an export

When the only source is one of his finished films: `selects.py <film> --cuts --out dir`, take in/out points
from the cut list it prints, then follow reference.md 9 (matte blacks, faces near black, burned-in text and
subtitles: say what to expect to Joe).

## Showing the work inside Claude Code (Joe's preference)

Build the page with `review.py` (step 9) and send it with SendUserFile (`display: render`). It is laid out
like a video editor: viewer, the `"why"` of each cut, cut list, Rules tab and a timeline. The edit list and
the film must be the same edit. Send one at each stage: **Selects** (with the `selects.py` sheets), **Rough cut**, **Graded cut**,
**Final**, with a line on what changed since the last. Resolve only if he asks (reference.md 10).

## Known limits (say them plainly)

- **Nobody here can watch or hear.** Pictures are judged from stills, contact sheets and measured levels;
  sound from `qc.py` and `sound_qc.py`. Motion (a tracked face lift, a photo move, slow motion) and the mix
  have never been seen or heard: say so in every report, and ask Joe to watch on his phone.
- **Resolve packs cannot be used.** The Four Editors transitions, titles and motion packs are Resolve
  templates (`.drfx`); only the `.cube` LUTs run here. Titles and transitions are built in ffmpeg.
- **The grade was tuned on graded exports,** not camera originals: provisional until a raw shoot is checked.
  The face floor of 50 is not validated on a phone.
- **The end card is a stand-in** (plain text) until Joe supplies his tag as a clip or image.
- **Drive files must be link-shared;** private files cannot be fetched.
- **Nothing posts.** Joe uploads the file himself; the `instagram` and `youtube` presets are untested on a real
  upload: ask him to post one test privately and say how it looks.
- **Licensed packs** (LUTs, motion) and their location are never committed: this repo is a public site.
- The rest of what is untested on real material is listed in reference.md 11.
