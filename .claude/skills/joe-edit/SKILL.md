---
name: joe-edit
description: Edit Joe's footage or photos into a finished film without step-by-step direction — pull the shoot from Drive, find the best moments, cut to music, grade, sound design, titles, export in the original aspect ratio at 1080p-2K. Use when Joe says a shoot is uploaded, gives a concept, or asks to edit his footage, make a reel or a film, make a photo film or slideshow from stills, recut an existing export, grade or colour footage, fix dark faces, add music or sound, or export for Instagram or YouTube.
---

# Joe edit

Joe shoots nightlife and events, uploads to Drive, gives a concept. You deliver the finished film.

**Run to a gated final.** Make the calls yourself and do not stop to ask. Stop only for: no concept; no track
after the guide fallback (step 4); a break of rule 5; spending credits. Ask once whether the job is for a
client (a client's film needs cleared music and their sign-off). Report each answer Joe gives, so it can be
remembered. Run long commands (selects, renders, the gate) in the background and poll them.

**Three documents.** This file is the workflow. `rules.md` holds the numeric limits (shot lengths per song
section, effect caps, grade, titles, slow motion): read it before writing any edit list; it wins over this file,
and Joe's word beats both. `reference.md` is look-up detail (every edit-list key, looks, presets, photo moves,
what each warning means): open the section a step names. `render.py -h` is the full edit-list syntax.

`style.json` holds his measured style, the looks and the delivery presets. Scripts are in `scripts/` (each
prints its usage with `-h`). Work in the scratchpad; only films he approves go in `film/`. Edit lists, sections
and reports stay out of the repository (a public site; they carry folder paths).

**Needs** ffmpeg + ffprobe and python3 with numpy. Optional: onnxruntime (face detection; without it choose
face boxes by eye), Node + Playwright (animated titles; without it they are drawn plain) and Pillow (sheet
labels).

**Delivery default:** the footage's own aspect ratio and frame rate, 1080p minimum, 2K (1440p) maximum. Never
vertical, never a forced frame rate, unless Joe asks.

## What Joe provides

- A Drive folder for the shoot, shared as **Anyone with the link**.
- A concept: one or two lines on the night, the feeling, who matters.
- Optional: a music track, reference links, the LUT pack (`JOE_LUTS`), an SFX pack, his sign-off tag as a file.

## Tools

| Script | Use |
|---|---|
| `drive_fetch.sh <fileId> <out> [size]` | Download a link-shared Drive file (`--manifest` for a whole shoot: reference.md 12). Never pull video through the connector's download tool. |
| `luts_fetch.sh <fileId> [dir]` | Fetch and unpack the licensed LUT pack; prints the `export JOE_LUTS=...` line to run. Never write the file ID into a file. |
| `probe.sh <file> [dir] [--cuts] [--dense [fps]] [--from S --to S]` | One file: streams, luma, loudness, a 20-frame sheet. `--dense 10 --from 9.5 --to 11.5` sheets the frames around a cut. |
| `selects.py <clips or photos...> --out dir [--cuts] [--fast] [--jobs N]` | First pass over a shoot: ranks every second and every photo, with face boxes and speech candidates. `--cuts` only for an edited film. |
| `flashes.py <clips...>` | Finds overexposed frames (strobe, torch, pyro) for the film's one flash and prints the clip to paste. |
| `stt_audio.sh <video> <mp3>` | Small speech track for a transcription upload; `--passages` / `--map` send only the speech candidates (reference.md 12). |
| `sections.py <track> --json s.json [--drop T]` | Song structure: sections with shot-length bands, and **drop times** (`--drop` sets one by hand). |
| `beats.py <track> [--start S --dur D] [--sections s.json] [--bpm-hint N] --json b.json` | **Tempo and beat grid** (`bpm`, `alt_bpm`, `confidence`, `beats`). `bpm` null = no beat there. |
| `guide.py --bpm B --drop T --out dir` | A timing guide (wav, its sections and beats, `sync.txt`) when there is no track yet. |
| `sfx.sh <dir>` | Synthesised sound kit (whoosh, impact, subdrop, riser, swell, shutter, tick). |
| `packs.py` | Asset packs by name (reference.md 17). |
| `faces.py <edl> [--write out.json] [--all]` | Finds a `"face"` box for every clip that has none and flags dark faces. Small and silhouette boxes are printed, not written. |
| `draft.py <s.json> <b.json> <selects.json> --track T --out edl.json` | A first draft on the song's grid, every `why` marked `DRAFT:`; names a ramp candidate and a whip pair per drop (reference.md 14). |
| `render.py <edl> [--check\|--plan\|--draft]` | The renderer. Also `--no-luts`, `--no-cache`, `--keep`; `render.py <edl> <film> --levels [--json]` re-reads a rendered film. |
| `rules_check.py <edl> --sections s.json [--beats b.json] [--selects f] [--json]` | Tests the edit list against `rules.md`: PASS / WARN / FAIL per rule. |
| `gate.py <edl> --sections s.json [--beats b.json] [--selects f] [--out dir] [--final] [--weak "..."]` | The judgement loop: every check below in one run, a scorecard, `gate.json` and the stop rule (step 8). |
| `sheet.py <edl> <film> <outdir>` | Per-cut sheet: first, middle and last frame of every shot with its levels and face boxes. The gate runs it. |
| `snap.py <edl> <beats.json>` | Reports each cut's distance from the beat grid; moves only cuts marked `"snap": true`. |
| `review.py <edl> <film> <out.html> --stage "<name>" [--sections s.json] [--rules r.json] [--beats b.json] [--prev old.json]` | The editor view Joe watches in Claude Code, with a Notes tab; `--beats` adds his hearing check, `--prev` a Changes tab. |
| `qc.py <film.mp4> [--guide] [--draft] [--edl edl] [--json]` | Delivery checks on an encoded file: loudness, true peak, silence, audio gaps, sync, tags, edges, flicker; `--edl`: a frozen video shot. |
| `deliver.py <edl> <film> <outdir> [--sections s.json] [--site dir]` | The delivery set: site file, 6 s preview, poster, 3:4 cover, post text; prints the site's film-list line. Never edits the site. |
| `sound_qc.py <film> [--edl edl] [--sections s.json] [--drop T]` | What a listener would catch, measured (clicks, the hole, mono, the drop's jump, masked effects: reference.md 6). |
| `cuts.py <film> [--json f] [--plan edl [--sheet s.jpg]]` | Cut and flash times of an edited film; `--plan <edl>` checks a film against its edit list; `--sheet`: one frame per shot. |
| `to_resolve_lua.py`, `to_resolve.py` | Resolve hand-off, only if he asks (reference.md 10). |
| `selftest.py [--only name]` | Regression tests (`scripts/tests/`). Run after changing any script. |

`captions.py`, `titles.js` and `picture.py` are called by the other scripts.

## Steps

In this order.

1. **Fetch.** Drive `search_files` for the folder's videos, then `drive_fetch.sh` each. If
   `JOE_LUTS` is not set: read the memory note `reference_lut_pack_drive_location`, run `luts_fetch.sh <that ID>`
   and run the `export` line it prints. Asset packs: `JOE_PACKS` names their id table (reference.md 17).
2. **Probe and selects.** `selects.py <all clips> --out <dir>` (`--fast` for hours of footage, then rerun
   without it on the clips kept). Read its sheets and `selects.json`: 40 ranked moments with in/out,
   faces, `focus`, a `face` box and flags. The score finds candidates (unvalidated weights); you choose.
   `probe.sh <clip> <dir> --dense` any clip the concept names that scored low, and check every
   `speech_candidates` passage (music vocals fire it). `face-silhouette` and `away` moments are texture, not
   heroes; `face-dark` ones need the `face` box. `flashes.py <all clips>` lists real flash frames. Write the
   log down. Keys and flags: reference.md 12. Photos: "Photo films". An export as the only source:
   "Recutting an export".
3. **Transcribe, if anyone speaks.** For a line or two, type the word file by hand (reference.md 2). For more,
   AssemblyAI (credits: only with Joe's OK): `stt_audio.sh`, then `create_upload_url` → its curl →
   `submit_transcript` → `get_transcript` with `include_words`. Keep only lines said on camera.
4. **Music, sections, beats.** Joe's track, or one cleared for use; record it as `"_licence"` in `"music"`.
   Never rip a commercial song. With no track, ask once and meanwhile take the first row that applies:

   | He has | Cut to | The file is |
   |---|---|---|
   | a track he licenses | that track | a finished film |
   | the name of a sound he adds in the app | `guide.py` at its bpm and drop time, `"guide": true` | a picture lock |
   | an earlier film whose music fits | that music as a timing guide, `"guide": true` | a picture lock |
   | nothing | stop and ask: the cut follows the song | none yet |

   A picture lock has no music: hand it over as such, naming the guide (bpm, drop time). A generated track
   spends credits: only with his OK. The track must cover the film, end card included. Then
   `sections.py <track> --json s.json` and `beats.py <track> --sections s.json --json b.json`. Quote bpm from
   `beats.py` only, after checking `alt_bpm` (70 can read as 140), `ambiguous` and `confidence` (under about
   0.45: no steady tempo there, rerun with `--start/--dur`). Act on every "not stable", "possible drop" and
   "tempo changes" warning before placing the drop image (reference.md 13). No copied footage, music or graphics.
5. **Edit list.** Start from `draft.py` (its `brief.json` lists what it could not decide), then make it
   yours from the log, following `rules.md` and "Edit rules" below; keys are in reference.md 1 and
   `render.py -h`. The draft places by rank: keep or swap every shot and rewrite each `"why"`
   in your own words (a `DRAFT:` why blocks the gate; no shot twice unless its why starts `callback:`).
   Paste `face` (and `focus` for 9:16) from `selects.json` only onto a clip that holds that moment's `face_t`
   in the same shot; for every other face shot run `faces.py <edl> --write <new.json>`, look at the boxes it
   printed but did not write, and set `"face": false` on clips with no face to expose for. Add the sound
   design ("Sound" below). Packs (reference.md 17) only on Joe's ask: one transition and one plate a
   film; read their warnings.
6. **`render.py <edl> --check`.** Validates keys, sources and LUTs and prints the timeline, each photo's move,
   the `pre-grade:` decisions, the captions, and for each slowed clip the best option. Fix every error, read every warning (reference.md 7). `--plan`: the timeline as JSON, for titles and sounds. Mixed 50/60 fps footage and slow motion are decided here, before any render (reference.md 4).
7. **`rules_check.py <edl> --sections s.json --beats b.json`.** Fix every FAIL or name the rule that gave way.
   `snap.py <edl> b.json`: cuts against the beat.
8. **Gate the draft.** `gate.py <edl> --sections s.json --beats b.json --selects <selects.json> --out <dir>`
   runs `--check`, the rules, `render.py --draft` (half size; writes `<name>.draft.mp4`; unchanged clips come
   from a cache, reference.md 8), `cuts.py --plan`, `qc.py`, `sound_qc.py`, the `levels` table and `sheet.py`,
   then prints a scorecard and a verdict. What blocks: a rule FAIL, a repeated shot, a `DRAFT:` why, a cut the
   picture does not show, a qc or sound FAIL, a named face under the floor of 50 (any look), a found face under
   40 half its height, milky (darkest 1% above 20), clipped (above 250), `edges:`. Then, every round:
   1. **Read every page** of `<dir>/sheet/cut-NN.jpg`: one row a shot (first, middle, last frame), its levels
      and the face boxes (green 50 or more, amber under 50, red under 40). A page not read is a cut not seen.
   2. **Write the three weakest things**, each with its clip index. Revise for them and for what blocks.
   3. Gate again with `--weak "clips[7]: ..."` three times.

   **Stop rule.** Stop when the gate says `STOP`: nothing blocks and the round changed no clip, or three rounds
   are done (`STOP-BLOCKED`: say plainly what still blocks). A run stopped by `--check` or a `DRAFT:`
   why is no round. Then cut ONE alternative that differs in one named
   choice (the hook, the drop image or the track start), gate it with `--label alt`, and carry on with the
   better of the two. Reading the warnings: reference.md 7. Grain does not survive the draft encode.
9. **Full render.** `render.py <edl>` (2-15 min; stderr ends `DONE` or `FAILED`). Never deliver a draft. Format
   is `"native"` unless Joe asks for a 9:16 `"reel"`. For Instagram add `"deliver": ["master", "instagram"]`;
   `"youtube"` and `"site"` are the other presets (reference.md 4). The render stops when a look's LUT is
   missing: fix `JOE_LUTS`. `--no-luts` output is never delivered.
10. **Gate the final.** `gate.py <edl> ... --final`: the same checks on the master, at delivery limits
    (loudness within 0.5 LU of -14 LUFS, true peak at or under -1 dBTP, no audio gaps, no black bars;
    `--guide` limits for a picture lock). Read the sheet again at phone size: faces readable, titles inside
    the safe area, no clipped captions, no unplanned black frame. Run `qc.py` on every other deliverable
    (`.instagram.mp4`, `.youtube.mp4`). A FAIL is not delivered; fix every WARN or say why it stays.
11. **Deliver.** `deliver.py <edl> <master> <dir> --sections s.json` (title, date: `"film"`) writes the site file, preview, poster, 3:4 cover (look at it) and post text, and prints the line for the site's film list: copy files into the
    site only when Joe approves the film. A name already on the site becomes `<name>-recut` (WARN). Send the Final page (below). Say what you chose and why, the three
    weaknesses that remain, what was measured, and that nothing was watched in motion or heard.

## Edit rules (his style; numbers are in `rules.md`)

- **Hook.** Open on a person or a gag within the first second: a top-ranked moment with a readable face. The
  setup (venue sound, a spoken line, or music under `"filter"`) runs 3-8 s; the full track and the first
  hard image land together on the first drop from `sections.py`.
- **Shape.** Arrival / pre-drinks → the room fills → peak → one quiet beat → black, then the "JOE SAW THIS"
  sign-off, always last. The quiet beat is the film's slow passage (rule 1): in the song's breakdown when the
  film has one, otherwise after the first groove. Under 35 s it is ONE 2-6 s shot.
- **End card.** Use, in this order: his tag file (`"signoff_clip"`), a clip of the card cut from one of his
  exports, or the plain text card `{"black": d, "signoff": "JOE SAW THIS"}`, a stand-in: say so and ask for
  his tag. The card arrives the way the music ends; a pop is the film's one flash (reference.md 1).
- **Pace follows the song's sections**: shot lengths come from the `shot_s` band of each section. His holds
  (4-20 s on a real moment, at most two) are exempt.
- **One burst per drop** (`{"burst": [...], "frames": n}`), after the drop image.
- **Effects are capped per film** (rule 3): 1 flash, 1 strobe run, 1 whip (or `zoom`), 2 speed ramps, all at the drop.
  `shake`, `punch`, `reverse`, `freeze`, `dissolve` only on Joe's say-so. Hard cuts otherwise. Flash and strobe
  recipes: reference.md 2.
- **One texture device per film** (rule 6): a B&W run, or lo-fi inserts, or one of his devices: `split`,
  `grid`, `{"bars": 0.3}`, `"fit": "fisheye"`. More, off unless asked: reference.md 15.
- **Slow motion** only from 50/60 fps footage, `speed` 0.5-0.8, at most 2 clips. Follow the `Best here:` line
  `--check` prints for each slowed clip. Never lower the film's rate for one slowed clip, never frame-blend;
  optical flow (`"fps_mode": "flow"`) only where it measured clean.
- **Text.** One title or none (name left, date or place right) in the first 3 s for at most 4 s. Captions only
  for spoken lines that carry a joke or the story (reference.md 16).
- **Beat.** Do not bend a good moment to a beat; never snap the drop cut (reference.md 2).
- **Length.** Social cuts 20-35 s; a longer site cut says `"_cut": "long"`.
- **9:16** only on request: `"format": "reel"`, `"focus"` per clip, and check every shot.
- **Ask Joe before** ending without the sign-off, adding a text hook, or looping the ending (`"music":
  {"fade_out": 0}`): these break rule 5.

## Sound

- **Music** is the bed. One static gain to -14 LUFS (`"lufs"`), no leveller: the drop keeps its jump. Set `at` and `start` so the track's drop lands on the drop image.
- **Speech** is any clip with `"nat"` at 0.5 or more: it is cleaned up, levelled 3 LU under the music, and the
  music ducks 10-18 dB under it. `nat` below 0.5 is ambience: no duck. `a_lead` / `a_tail` let a line start before or run past its picture.
  No `nat` on ramped or reversed clips.
- **Effects.** At most 4, only under the drop and the capped effects. Their level follows the music
  under them (`gain` trims it). Risers and swells end on the hit; an
  impact or subdrop sits on the drop time (reference.md 6). Set `"sfx_dir"` to the kit so a
  sign-off that pops gets its impact. Nobody has listened to the kit.
- **Devices:** `"filter": {"until": drop}` (setup thinned to 250-1500 Hz until the drop; `"speech": true` when
  the line is in the music file; `"filter_until"`: the older low-pass at `"filter_hz"`, default 900), `"tape_stop"`, and one **hole** before the drop:
  `{"black": d, "why": "hole: ..."}` of at most 0.3 s ending on the drop frame, with the same span in
  `"music": {"mute": [[from, to]]}`.
- **`sound_qc.py` reports levels, not taste:** a drop that rises under 6 dB above 500 Hz (WARN, as the render
  warns) will not land on a phone; an effect 15 dB under the music is masked.

## Grade

One grade, applied by the renderer; nothing is graded by hand. Looks: `club`, `room`, `street`, `none`, per clip
via `"look"`. Detail and numbers: reference.md 3; limits: `rules.md` rule 4.

- **Faces first.** Darker skin under red or purple light must read on a phone at half brightness. Give every
  face shot a `"face"` box (from `selects.json` or `faces.py`): the clip is exposed for that face. Shots in
  the same room and light share a `"scene"`.
- **Every face, not one.** A face that would still end under 60 gets a soft local lift, tracked through video:
  the clip's `"face"`, the boxes in `"faces"` (`faces.py --all` prints them) and faces the detector finds. The
  lift is capped, so a face under about 35 stays under the floor: `levels` warns under 50, and a silhouette
  or "under 40" means another take. `"face": false` switches the frame-wide exposure off only; listed
  `"faces"` keep their lift (reference.md 3).
- **Graded sources.** The look assumes camera originals. Read the `pre-grade:` lines: a matte export gets a
  smaller share of the look. Override with `"pregrade"` on a clip or the film; a grade with deep blacks
  cannot be detected: say `true`.
- LUT strength never above 0.7. Blacks near true black. Venue colour stays on skin. Never `club` on a lit room
  (white walls glow orange).
- Log footage: `"log": "slog3"` or `"input_lut"` on the clip; HLG/PQ convert by themselves.
- **The looks are provisional:** on the first raw shoot follow `looks_provisional` in `style.json` and tell Joe
  the grade is a first pass.

## Photo films

A photo is a clip: `{"src": "a.jpg", "in": 0, "out": 1.5, "move": "push"}` shows it for `out - in` seconds.
Every step above applies; reference.md 5 has the moves, framing and panel rules.

- **Selects.** `selects.py <photos...> --out dir` ranks stills into `photos.json` and sheets (look at its
  "no face found" photos), then `faces.py`. Start from the `spread` it prints, so one person does not fill
  three shots in a row; its `people` groups are a hint.
- **Moves** are slow (3-4% a second); under 0.8 s, hold. `punch` is the photo film's hit: at most two, on the
  drop. Give a `"subject"` box when the shot is about a thing as well as a face.
- **Check stills** wherever `--check` warns that a face, `keep` or `subject` box is cut, headroom is lost, a
  `split:` panel cannot hold its faces, or a framing is upscaled.
- Give a split `"bleed": true`. A portrait photo is shown whole on a blurred fill, never stretched.
- Photo-only films run at 25 fps in the photos' shape (3:2 gives 2160x1440). Photos Joe already edited carry
  his grade: set `"pregrade": true` on the film (black point and face lifts still act). `"look": "none"` also
  switches the face lifts off: only when no face is dark.

## Recutting an export

When the only source is one of his finished films: `selects.py <film> --cuts --out dir`, take in/out points
from the cut list it prints, then follow reference.md 9.

## Showing the work inside Claude Code (his preference)

Two pages, built with `review.py` and sent with SendUserFile (`display: render`): **Selects** (the
`selects.py` sheets and the plan, while the draft is gated) and **Final**
(`review.py <edl> <master> <out.html> --stage "Final" --sections s.json --rules <dir>/rules.json --beats b.json`,
plus `--prev <old edl>` after a round of notes). The page is laid out like a video editor (viewer, each cut's `"why"`,
cut list, Rules, Changes and Notes tabs, timeline). Joe types in Notes and pastes the text back;
the hearing check under the viewer (Click button, one question) is the only check of the beat grid and the
drop by ear: act on the line it writes (`sections.py --drop`, `beats.py --bpm-hint` or `--shift-half`).

## Known limits (say them plainly)

- **Nobody here can watch or hear.** Pictures are judged from stills, sheets and measured levels; sound from
  `qc.py` and `sound_qc.py`. Motion and the mix have never been seen or heard: say so in every report, and
  ask Joe to watch on his phone. The gate measures faults; it cannot tell a good film from a dull one.
- **Resolve templates** (`.drfx`) cannot be used; pack clips and sounds can (reference.md 17), unseen and
  unheard.
- **The grade was tuned on graded exports,** not camera originals. The face floor of 50 is not validated on a
  phone.
- **The end card is a stand-in** (plain text) until Joe supplies his tag as a clip or image.
- **Drive files must be link-shared;** private files cannot be fetched.
- **Nothing posts.** Joe uploads the file himself; the presets are untested on a real upload.
- **Licensed packs** and their location are never committed: the repo is public.
- The rest of what is untested on real material is listed in reference.md 11.
