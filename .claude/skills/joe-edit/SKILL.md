---
name: joe-edit
description: Cut, grade and export a film in Joe's style (nightlife / event recaps) with ffmpeg — beat-synced edit, speech-to-text subtitles, Drive B-roll lookup, Instagram Reel and wide exports. Use when asked to edit footage, make a recap or reel, grade clips, or re-export a film for social.
---

# Joe edit

Everything is driven by `style.json` (the measured style and the grade recipes) and three scripts in `scripts/`.
Run them from the repo root. Work in a scratch folder; only finished films go in `film/`.

## Steps

1. **Footage in.** Use files attached to the session or already in the repo. Find extra footage with the
   Google Drive connector (`search_files`, `mimeType contains 'video/'`). The connector returns file bytes
   inline, so it only suits small files; for camera originals ask Joe to attach them to the session.
2. **Look at it.** `scripts/probe.sh <clip> <outdir>` gives cuts, levels, loudness and a contact sheet. Read the sheet.
3. **Speech.** `scripts/stt_audio.sh <clip> out.mp3`, then AssemblyAI: `create_upload_url` → run its curl →
   `submit_transcript` (`speaker_labels: true`) → `get_transcript` with `include_words` for timings.
   Song lyrics come back as speech; keep only lines people actually say on camera.
4. **Music.** `scripts/beats.py <track>` gives bpm, the beat grid and the 12 strongest hits. Cuts land on beats; flash bursts land on hits.
5. **Write the EDL** (format is in the `render.py` docstring), following the rules below.
6. **Render.** `JOE_LUTS=<Cinematic And Allround LUTs folder> python3 scripts/render.py edl.json`.
   Render `"format": "reel"` (1080x1920, 30 fps) for Instagram/TikTok/Shorts and `"wide"` for the site. Without `JOE_LUTS` it falls back to curves only and says so.
7. **Check.** Probe the output, read its contact sheet, confirm faces are readable and titles sit in the safe area, then show Joe.

## Edit rules (his style, tightened)

- Cold open on a person or a gag within the first second. Title (event left, date right; stacked on 9:16) in by 3s, out by ~12s.
- Hold a real moment for 4-20s, then break it with a burst of 3-5 cuts inside ~0.3s on a music hit (`"fx": "flash"` on one of them).
- Shape: arrival / pre-drinks → the room fills → peak → one quiet beat → black, then the "JOE SAW THIS" sign-off.
- Subtitle only spoken lines that carry a joke or the story. Natural sound (`"nat": 1`) under those lines, music ducked by lowering `music.gain` for that stretch if needed.
- Keep his devices, one or two per film: split-screen phone clips, colour bars as a scene break (`{"bars": 0.3}`), B&W insert (`"fx": "bw"`), CCTV/timecode opener.
- Reels: 20-35s cuts hold best; keep the full version for the site.
- 9:16 from 16:9 footage crops hard: set `"focus"` (0-1) per clip so the face stays in frame.

## Grade rules

- Looks: `club`, `room`, `street` (per clip via `"look"`). Order is denoise → lift mids → LUT at partial strength → saturation → light sharpen.
- Faces first: darker skin under red or purple light must stay readable on a phone at half brightness. Lift mids before adding contrast.
- LUT strength never above 0.7. At full strength these LUTs crush night footage.
- Blacks near true black, not matte grey: lifted noisy shadows turn to blocks after Instagram re-compresses.
- Grade camera originals where possible. Re-grading an already graded export stacks two grades; drop strength to ~0.3.

## Not available in ffmpeg

The Four Editors transitions, titles, lower thirds and callouts are DaVinci Resolve Fusion templates (`.drfx`).
They only run inside Resolve, so this pipeline cannot apply them. The LUT pack (`.cube`) works here.
The LUTs are a licensed pack and this repo is a public site: never commit them.
