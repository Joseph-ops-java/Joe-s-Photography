#!/usr/bin/env python3
"""render.py <edl.json> [--check] [--plan] [--draft] [--keep] [--no-cache] [--no-luts] : build a film from an edit decision list with ffmpeg.

  --check  validate the EDL, the sources and the LUTs, print the timeline, render nothing
  --plan   like --check but print the timeline as JSON (start/dur of every segment, for placing sfx and titles)
  --draft  fast half-size preview (lossy parts, quick encode, first deliverable only), written as
           <name>.draft.mp4 so it never sits under the deliverable's name; never deliver a draft
  --keep   keep the temp folder (it is removed otherwise)
  --no-luts  render without the looks' LUTs, to look at a cut when the pack is not to hand: NOT the look and NOT
           a deliverable. A full render otherwise STOPS when a LUT is missing ($JOE_LUTS not set or wrong); a
           draft goes on with a warning
  render.py <edl.json> <film.mp4> --levels : read a rendered film back and print, per clip, burst entry, split
           panel and grid cell, the darkest 1%, the brightest 1% and the brightness of every face, and scan
           those frames for black bars and wedges at the edges (the same check every render ends with).
           With --json the same is printed as one JSON object and nothing else: {"film", "edl", "rows": [{"clip",
           "part", "label", "t", "look", "p1", "p99", "face", "faces", "edges"?}], "warnings": [...], "notes": [...]}
  --no-cache  re-encode every clip. By default a clip whose ffmpeg command and source files are unchanged since an
           earlier render is reused, so changing one cut, a title or the sound re-encodes only what changed.
           The cache is $JOE_CACHE (default <tmp>/joe-edit-cache), trimmed to $JOE_CACHE_GB (default 4).

This docstring is the EDL reference (the same keys are tabled, with what each warning means, in ../reference.md).
Times are seconds. Unknown keys are an error ("why", "note", "notes",
"section", "stage", "id", "tags", "label" and any key starting with "_" are free-form and ignored). Relative paths
("out", "src", "font", "sfx_dir", word files) are looked up in the working directory, then beside the edit list;
a relative "out" is always written beside the edit list.
Needs ffmpeg and ffprobe on PATH and python3 with numpy. Optional: Node + Playwright for the animated titles
("stagger", "wipe", "lowerthird", "track", "blur", "outline"; without it they are drawn as "rise" with a warning).

{ "out": "name.mp4",                           # work in a scratch folder; film/ is only for films Joe approved
  "format": "native"(default)|"wide"|"reel",   # native = aspect ratio + frame rate of the footage holding the most
                                               # seconds, 1080p-1440p. wide = 1920x1080, reel = 1080x1920 (9:16)
  "fps": 25 | "30000/1001",  "size": [w, h],   # overrides; fps is otherwise taken from the footage (capped at 60)
  "shutter": "full"|"sharp",                   # full (default): a clip that runs 2x or more (a ramp's fast part, or
                                               # 50 fps footage in a 25 fps film: then EVERY shot, 1x included) averages
                                               # the source frames each film frame spans, as an open shutter would;
                                               # sharp: frames are dropped
  "letterbox": 2.39 | {"ratio": 2.39, "open_at": 12.4, "open_s": 0.3},   # black bars; they slide away at open_at
  "deliver": ["master", "instagram", "youtube"],   # default ["master"]; extra files are written as name.<preset>.mp4
  "look": "club"|"room"|"street"|"none",       # default look for every clip (default "club")
  "looks": { "club": {"strength": 0.4} },      # per-edit overrides merged over style.json looks. Keys: lut (a path
                                               # relative to $JOE_LUTS), strength 0-1, saturation, face_target, denoise,
                                               # sharpen, deband, grain 0-6, vignette 0-1.2 (radians, 0 = off),
                                               # halation {"threshold": 0.55, "opacity": 0.4, "sigma": 7, "tint":
                                               # [r, g, b]} (opacity 0 = off), curves, for. A misspelt key or an
                                               # unknown look name is an error; an override no clip uses is a warning
  "lufs": -14,                                 # static gain to this loudness; a limiter only if peaks need it
  "beat": 0.469 | {"period": 0.469, "offset": 0.12},   # beat grid on the timeline, used by "punch"
  "face": "passion"|"bebas"|"anton"|"archivo"|"opensans",   # title family (default passion: measured against his
                                               # own titles; open-licence look-alikes, see reference.md "Type")
  "font": "/path/to/Bold.ttf",                 # or a title font file of your own (used when no "face" is given)
  "sfx_dir": "kit",                            # folder where the sign-off looks for impact.wav (or env JOE_SFX)

  "music": {"src": "track.mp3", "start": 0,    # start = offset into the track
            "at": 0,                           # timeline time the music starts
            "gain": 1.0, "fade_in": 0.02, "fade_out": 0.6,   # seconds; fade_out 0 = hard stop (the film itself
                                               # always ends on a 10 ms fade, so a cut on a bar line cannot click)
            "duck": 10,                        # dB the music drops under speech clips (0 = never). Left out: 10,
                                               # deepening to 18 until the line is 12 dB over the music in 1-4 kHz
            "duck_mid": 0,                     # extra dB off the music's 300-4000 Hz under speech (bass keeps going)
            "sfx_duck": true,                  # music dips 2.5 dB for about 0.1 s under the attack of a hit (impact,
                                               # subdrop, shutter): never under a tail, a riser or a whoosh
            "mute": [[13.9, 14.0]],            # deliberate drop-outs: 5 ms down-ramp centred on the start, the
                                               # music back at full level on the end. When the track's own hit
                                               # starts up to 45 ms before the end, the mute ends just before the
                                               # hit so its attack is whole (the render says so)
            "tape_stop": {"at": 20.0, "dur": 0.6, "resume": 21.5},   # music slows to a stop like a record being
                                               # held, stays silent, and (optional) comes back in at "resume"
            "filter": {"until": 6.0, "type": "band", "from_hz": 250, "to_hz": 1500, "db": -4, "open_s": 0.4},
                                               # the setup held back until the drop: "band", "lp" (under to_hz) or
                                               # "hp" (over from_hz), "db" down, opening over the last open_s
                                               # seconds (default: one "beat"); only "until" is needed
                                               # + "speech": true when a spoken line is PART OF THE MUSIC FILE (a
                                               # recut of an export): the band is then 250-4000 Hz at -3 dB, which
                                               # keeps the consonants (the default thins 1.5-3 kHz by about 20 dB)
            "hold": {"from": 25.4, "until": 31.9},   # the music held back AGAIN before a later drop (a build): the same
                                               # filter as "filter" (same options) from "from" (closing over
                                               # "close_s", default 0.25 s) until "until", where the track is its own
                                               # again. One object or a list. Not a hole: the music keeps playing
            "filter_until": 6.0,               # shorthand, as before: low-passed until this time, opens over 0.15 s
            "filter_hz": 900,                  # how muffled: cutoff in Hz (default 900; under about 500 a phone
                                               # speaker plays almost nothing)
            "tape_stop_lp": false,             # with tape_stop: the top rolls off as the music slows
            "throw": false, "tail": 0.2,       # option: the music rings on into each hole through a reverb for
                                               # "tail" seconds (default: the hole less 60 ms)
            "sfx_level": true,                 # false = effects at file level times "gain" (see "sfx")
            "licence": "", "source": "", "credit": "",   # text kept with the edit: what the track may be used for
            "guide": false},                   # true = timing guide only: the cut, the checks and the review page use
                                               # the track, the film's sound leaves it out. Speech, venue sound and
                                               # effects stay, levelled on their own to "lufs"; the rest is silence.
                                               # The file is a PICTURE LOCK for Joe to add sound to, not a finished
                                               # film (the render says how many seconds are silent). qc.py --guide

  "clips": [
    {"src": "a.mov", "in": 3.2, "out": 5.0,    # seconds in the source
     "speed": 1.0,                             # constant speed. Below (film fps / source fps) frames repeat, and
                                               # --check warns "slow motion" and says what is best ("Best here"):
                                               # 0.5 from 50 fps footage in a 50 fps film shows each frame twice,
                                               # which moves exactly like the same shot in a 25 fps film, so the
                                               # film keeps its rate. In-between frames are only made when the
                                               # clip asks for them ("fps_mode": "flow", below)
     "ramp": [[0, 4], [1.0, 0.5], [2.0, 4]],   # or a speed ramp: [seconds after "in", speed]; "ease": true glides
     "reverse": false, "freeze": 0.8,          # play backwards; hold the last frame (seconds, or {"dur","flash"})
     "nat": 0.0,                               # natural-sound level 0..1 (0.25x-4x speed only; not with ramp/reverse).
                                               # At other speeds the sound is stretched at the same pitch and its
                                               # onsets are kept on the picture
     "a_lead": 0.0, "a_tail": 0.0,             # sound starts before / runs past the picture (J and L cuts)
     "duck": 10,                               # music duck under this clip in dB; default: 10 when nat >= 0.5
     "duck_mid": 0,                            # extra dB off the music's 300-4000 Hz under this spoken clip
     "subs_in_picture": true,                  # the source already has subtitles burned in for this line (a finished
                                               # export): no captions are drawn on this clip, and rules_check.py
                                               # stops asking for them
     "fit": "cover"|"pillar"|"fisheye"|"fisheye-full",   # crop to fill (default), fit inside black, square bulge
                                               # insert, or the bulge filling the frame (centre 1.4x; not a real lens)
     "focus": 0.5 | "track",                   # "track": a cover crop follows the clip's face (needs room sideways)
     "shutter": "full"|"sharp",                # this clip only; see the top-level key
     "stabilise": "light",                     # a measured stabiliser pass; kept only if jitter falls by a fifth
     "inset": {"src": "b.mp4"|"self", "in": 3.0, "scale": 0.38, "at": [0.74, 0.70], "border": 4, "color": "#FFFFFF",
               "pop": true},                   # a second picture on this clip; "self" = the clip whole over its own blur
                                               # (photos: cover, pillar or "blur", see PHOTOS below)
     "focus": 0.5, "focus_y": 0.5,             # 0..1 crop centre when the frame is cropped
     "look": "<override>",
     "face": [x0, y0, x1, y1],                 # face box, 0..1 of the SOURCE frame: exposes the clip for that face
                                               # false = looked at, no face to expose for (faces.py and --check
                                               # stop asking). It switches the exposure off and nothing else:
                                               # faces in the shot are still found, read and warned about in
                                               # "levels", and boxes listed in "faces" still get their local
                                               # lift (that pair, "face": false + "faces": [box], lifts a small
                                               # face without brightening the whole picture for it). A face
                                               # already bright is not lifted further
     "faces": [[x0, y0, x1, y1], ...] | false, # more faces the shot is about (a group): each one that would
                                               # end under grade.face_floor_aim gets its own soft local lift
                                               # (an exposure gain of at most 1.6, held back where the wall
                                               # round the face would glow). A photo move keeps these boxes in
                                               # frame like the faces it finds. On video a box the detector
                                               # never confirms is lifted at half strength, and said.
                                               # Default: faces the detector finds on most of the clip that
                                               # are not much smaller than the largest (dark small ones on the
                                               # frame's black are reported, not lifted). false = only "face"
     "pregrade": "auto" | false | true | 0.5,  # is the source already graded? "auto" (default) measures its
                                               # black floor and scales the look down for a matte export (see
                                               # "Grade" below); false = camera original, full look; true =
                                               # graded, smallest share; a number = the share of the look.
                                               # Also a top-level key, for the whole film
     "scene": "bar",                           # clips sharing a label share one exposure (no pumping in one room)
     "denoise": "off"|"light"|"strong"|"hero", # default: by look, strong when the clip is noisy or lifted a lot
     "log": "slog3", "input_lut": "x.cube",    # camera log footage: built-in S-Log3/S-Gamut3.Cine, or your own LUT
     "fps_mode": "blend",                      # frame-blend an odd source rate (60 fps in a 50 fps film) instead of
                                               # dropping frames: smoother pans, softer picture. Or conform it:
                                               # "speed": 0.8333 plays 60 fps footage frame for frame at 50
                                               # "fps_mode": "flow": a slowed plain clip gets in-between frames made
                                               # by optical flow instead of showing each frame twice. Only where
                                               # --check measured it clean on this clip (it says "Best here: ...";
                                               # a clip it cannot test is called UNTESTED); no ramp, reverse, burst,
                                               # split or grid, and at speed 1 or more it does nothing (warned)
     "fx": "bw"|"flash"|"strobe"|"shake"|"invert"|"cctv"|"camcorder"|"trails"|"rgb"|"weave"|"leak" or a list,
                                               # flash = the lights blow out and die over 0.12 s, black stays black;
                                               # strobe = 2 pulses at 6 a second whatever the frame rate; camcorder =
                                               # soft, full frame, no text (add "fit": "pillar" for a 4:3 picture);
                                               # trails, rgb, weave, leak: one per film at most
     "punch": 0.12,                            # zoom pulse on every beat (needs "beat"), else once at the clip head
     "trans": "whip"|"whip-right"|"whip-up"|"whip-down"|"zoom"|"dissolve",   # transition INTO this clip from the
                                               # one before (default: hard cut); whip = eased travel with the blur
                                               # of an open shutter; zoom = push through one shot into the next.
                                               # Both read source past the chosen in/out (--check prints the seconds)
     "trans_dur": 0.2,
     "snap": true|"beat"|"half"|"down",        # ignored here: marks the cut INTO this clip for scripts/snap.py
     "in_min": 26.16, "out_max": 29.6},        # ignored here: source seconds snap.py may never roll this clip past
    # PHOTOS. A still image (.jpg .png .webp .tif .bmp) is a clip like any other: it is on screen for out - in
    # seconds ("in" is normally 0), at the film's frame rate. A film of photos only runs at 25 fps (Joe's Sony
    # video is 25/50, so photos and footage cut together unconverted; "fps": 30 if it must sit among 30 fps
    # material) in the photos' own shape (3:2 photos give 2160x1440). No speed, ramp, reverse, freeze or nat.
    {"src": "a.jpg", "in": 0, "out": 1.5,
     "move": "hold"(default)|"push"|"pull"|"pan"|"drift"|"rotate"|"punch",   # or an object:
     "move": {"type": "push",                  # push = slow move in, pull = the same backwards (ends on the full
                                               # frame), pan = sideways at a fixed size, drift = pan and push
                                               # together, rotate = a small roll with a push, punch = stand still,
                                               # then JUMP in on a beat, path = from one framing to another
              "amount": 0.08,                  # push/pull/pan/drift: how far in, 0.08 = 8% (default 3% a second +
                                               # 2%, between 4% and 14%; an unasked amount is lowered where it
                                               # would cut a head). rotate: degrees in all (1.6). punch: size of
                                               # each jump (0.15)
              "dir": "right"|"left"|"up"|"down",   # the way the camera travels (pan, drift); the roll's sense
              "from": "full"|"face"|"center"|[x0, y0, x1, y1],    # start and end framing: the whole photo as
              "to": "face",                    # framed, the main face ("tight": 3.0 = frame height in face
                                               # heights), the photo's middle, or a box in 0..1 of the photo (the
                                               # film-shaped frame around it). Giving either makes a "path"
              "rotate": [-1, 1],               # degrees at the start and end, on any move
              "ease": "auto"|"linear"|"inout"|"in"|"out",   # auto: linear under 2 s (the cut hides the start and
                                               # stop), eased in and out from 2 s
              "at": 0.48 | [0.48, 0.96]},      # punch: seconds after the photo comes on (default: half way)
     "subject": [x0, y0, x1, y1] | [[..], ..], # what the shot is about besides the faces (a bottle, a cue, a
                                               # sign): framing and moves hold faces AND subject, a punch or
                                               # push aims at the middle of both, and --check warns when an
                                               # asked "amount" or box cuts it. Works in burst/split/grid too
     "keep": [x0, y0, x1, y1] | false,         # what the framing may never crop. Default: every face the detector
                                               # finds (models/yunet.onnx, needs onnxruntime) with room for hair
                                               # and chin, plus the "face" box; false = frame on the middle
     "fit": "cover"|"pillar"|"blur"},          # cover = fill the frame (cropped around the heads; "focus" /
                                               # "focus_y" override). A portrait photo in a landscape film (or the
                                               # other way round) is shown WHOLE on a blurred, dimmed copy of
                                               # itself ("blur", the default there) or on black ("pillar"); it
                                               # is never stretched. "cover" crops it to fill instead
    # "face", "scene", "look", "fx", "trans" and "punch" (the zoom pulse) work on a photo as on video; a burst of
    # photos is the stutter run, and split and grid cells take photos (cropped around the heads, with "move").
    # --check prints every photo's move ("push 1.00>1.08x travel +2%,-0% inout") and warns when a framing cuts a
    # face, when a pan has no room, and "upscaled" when a framing shows fewer photo pixels than the film is wide.
    # --plan gives "still", "move", "fit", "frame_from"/"frame_to" (0..1 of the photo) and a punch's "jumps".
    # How it moves: the photo is cropped to what the move ever shows, scaled (lanczos) and graded once, then the
    # camera is a perspective warp (cubic) whose corners are worked out to 1/256 pixel on every frame, never
    # zoompan (which steps in whole pixels and jitters); grain and vignette go on after, per frame. The face
    # window of a local lift travels with the face.
    {"black": 1.5}, {"bars": 0.4},             # black gap / colour-bars break. A strobe run is black gaps of 2-6
                                               # frames between short clips; a flash is a 0.04-0.12 s clip of blown-out
                                               # source frames with "look": "none" (scripts/flashes.py finds them)
    {"black": 0.26, "why": "hole: before the drop"},   # a hole: black of up to 0.3 s ending on the drop frame; add
                                               # the same span to "music": {"mute": [[9.74, 9.99]]} to silence it
    {"black": 1.5, "signoff": "JOE SAW THIS",  # sign-off card. How it arrives follows the music: a white pop and
     "signoff_in": "auto"|"pop"|"fade",        # an impact (if a kit is found) only when the second before it is
     "signoff_out": 0.4,                       # within 6 dB of the film's loudest 3 s; after a quiet ending it
     "signoff_clip": "tag.mov"},               # fades up from black over 0.5 s, no impact. The pop is a white
                                               # FLASH: on "auto" it is also left off when the film already has
                                               # its one flash or the last picture is dark; "pop" forces it (and
                                               # rules_check.py counts it in rule 3), "fade" is off. It fades out over
                                               # "signoff_out" seconds (default 0.4 or a quarter of the card if
                                               # shorter; an asked value 0-2, at most half the card;
                                               # 0 = hold). "signoff_clip": Joe's own tag as a video or an image
                                               # (path, or {"src", "in", "nat"}), also a top-level key: shown whole
                                               # on the black in place of the text (a video is fitted to the frame,
                                               # an image keeps its size unless too big); its sound is levelled to
                                               # 3 dB under the music's loudest second times "nat" (default 1)
                                               # (plain text, a stand-in: Joe's own card is a small tag graphic.
                                               # When one of his exports is to hand, end instead on a clip of it:
                                               # {"src": export, "in": .., "out": .., "look": "none",
                                               #  "why": "endcard: his own sign-off"}, which rules_check.py accepts)
    {"burst": [{"src": "a.mov", "in": 7.0}, {"src": "b.mov", "in": 2.1}], "frames": 3,
     "at": 14.8, "flash": false, "look": "club"},   # "look" on a burst, split or grid = default look of its entries;              # N clips of exactly "frames" frames each; "at" = the hit the burst must
                                               # end on (the clip before is trimmed/extended to make it so);
                                               # "flash": true (default false) puts a white pop on the clip after
                                               # the burst: it is then the film's one flash (rules.md rule 3)
    {"split": [clipA, clipB, clipC], "dur": 1.5, "stagger": 0.0},    # vertical panels side by side on black
                                               # (borders and gutters); "bleed": true fills the frame edge to
                                               # edge instead, with hairline gutters only
    {"grid": [a, b, c, d], "dur": 2.0, "stagger": 0.23} ],          # 2x2; cells appear "stagger" seconds apart
                                               # (burst, split and grid entries take src, in, speed, look, focus,
                                               # focus_y, face, faces, subject, keep, move, scene, fx, fps_mode,
                                               # fit, denoise, log, input_lut, pregrade;
                                               # any other clip key there is ignored with a warning;
                                               # stagger * (cells - 1) must be under "dur")

  "sfx": [ {"src": "sfx/whoosh.wav", "at": 14.5, "gain": 0.8} ],     # "at" = seconds on the final timeline
                                               # Under music an effect's level is set from the music above 400 Hz
                                               # (a hit 5.5 dB over it, a riser or swell 3 dB under) and "gain"
                                               # trims it by up to 6 dB either way around 0.7. Optional: "in",
                                               # "out" (seconds of the file), "fade_in", "fade_out", "pan" (-1..1),
                                               # "reverse": true
  # Joe's asset packs by name (reference.md 17; $JOE_PACKS names the pack table, scripts/packs.py fetches one member
  # at a time into a cache outside the repository; without the table these keys are left out with one note):
  #   on a clip   "trans": {"pack": "transitions", "name": "Film Burn Orange Mid"} or "trans": "pack:<name>"
  #               "overlay": {"name": "Light Leaks Side", "strength": 0.6, "at": 0.2}, "texture": {"name": ...}
  #   top level   "overlays": [{"name", "at", "dur", "clip", "blend", "strength", "in", "loop", "fade", "cap"}],
  #               "texture": {...}, "grain": {"name": "Grain Flat Grey"}, "flash": {"name": ...}
  #               a transition also takes "peak" (seconds into the plate that land on the cut) and "dur"; a layer
  #               "fit": "stretch" | "crop" (a 16:9 plate on a film of another shape) and "say_so": true (a plate
  #               that carries someone else's text, used on Joe's word). Opaque plates, mattes and the Punch Hole
  #               family are refused as transitions; a layer the black cap would turn under 0.25 is left out
  #   in "sfx"    {"pack": "sfx", "name": "<words of its name>", "hit": 10.38}   ("hit" = where its peak lands;
  #               also on a plain {"src", "hit"}); "ambience": {"pack": "sfx", "name": "<a crowd or room bed>"}
  "ambience": {"src": "room.wav", "in": 0, "gain": 0.25, "at": 0},   # a bed of venue sound under the film;
                                               # high-passed at 120 Hz, silent in a hole
  "film": {"title": "Games Night", "date": "17.11", "year": "2026",   # what the film is called and when: nothing
           "note": "one line about the night", "role": "Shot + Edit", "slug": "games-night"},   # is drawn from it;
                                               # deliver.py names the delivery set and fills the site's film-list
                                               # line from it (all optional)
  "titles": [ {"text": "AFTRS", "start": 0, "end": 12, "pos": "left"|"right"|"center"|"sub",
               "inset": 0.05,                      # left / right: distance from that frame edge as a share of the
                                               # width (default 0.05, title-safe; --check warns under it)
               "y": 0.12,                          # optional: the title's vertical centre, 0.04-0.96 of the frame
                                               # height (default: mid-height; "sub" sits at 0.80). Use it to move a
                                               # title off a face or onto a dark part of the picture (sky, floor)
               "anim": "fade"(default)|"pop"|"rise"|"stagger"|"wipe"|"lowerthird"|"track"|"blur"|"outline",
               "exit": false,                      # true: an animated title leaves by its move played backwards
               "face": "anton",                    # this title's family
               "size": 1.0, "color": "#F2A03D",    # "#RRGGBB". Titles get a dark edge and a drop shadow; the
                                               # renderer warns when the picture under one is bright. "\\n" = new line
               "sub": "second line (lowerthird only)"} ],
  "captions": {"words": {"a.mov": "a.words.json"},   # AssemblyAI word timings per source; captions are made for the
                                               # clips of that source with nat > 0 (a_lead / a_tail words too)
               "style": "joe"(default)|"kinetic",  # joe: a sentence at a time, white, sentence case, one or two
                                               # lines (his subtitles, measured). kinetic: a few words in capitals,
                                               # the spoken one in "color"
               "fix": {"heard": "meant"},          # put a transcribed word right ("" leaves it out); --check prints
                                               # every caption with its time and marks the unsure words with *
               "max_chars": 38,                    # joe: characters a line.   "max_words": 3   kinetic: words a phrase
               "color": "#F2A03D", "size": 1.0, "y": 0.80} }   # y: joe = block centre (0.80), kinetic = foot (0.84)

Rules the renderer enforces: every segment is a whole number of frames and boundaries follow the nominal timeline
(no drift against the music); sound is built on its own sample-accurate timeline; sources are converted to BT.709
before grading (BT.601, full range, HLG/PQ; S-Log only when the clip says so); LUT strength is the share of the LUT.
Grade per clip (one grade; its numbers are the look's keys in style.json): denoise -> black point -> face lift
(mid-tones only, black pinned, hue kept; needs the clip's "face" box) -> local face lift -> LUT at "strength" ->
halation (a warm glow on lights) -> black trimmed back to grade.black_target (8/255) and highlights rolled off
under 245 -> saturation -> sharpen -> grain -> vignette (not on split or grid cells). "look": "none" skips all of it.
Local face lift: a face ("face", "faces", or found) that would still end under grade.face_floor_aim (60) is
raised towards it through a feathered oval on its box: an exposure gain of at most grade.spot.gain (1.6) on the
shadows and mid-tones (levels under 5 untouched, fading out towards the highlights), so the frame's black and
everything away from the face stay where they were. It is a limit on purpose: a face at 27 ends near 44, not
60, and "levels" then says it is under the floor (at 2.2 times the face fogged, the codec's blocks showed and
the wall behind it glowed). Where the ring round a face would rise by more than grade.halo_max (8 levels) the
lift is held back further ("held back, its surroundings would glow"). On video the oval follows the face: the
detector looks every 0.25 s of the clip however long it is, and the track between two looks is a smooth curve.
The exposure line says "+local lift on N face(s) (41>60 found, 27>44 at full strength, surroundings +5)"; it also
says ", whole picture x1.32" when the frame-wide lift for the "face" box brightens the whole picture by a fifth
or more, and warns when that is done for a box under 1.2% of the frame.
Already-graded sources: the look is made for camera originals. Per source the black floor is measured (darkest
0.5% of luma over a few frames): a camera file in a dark room reaches under 10, a matte export sits at 14-30.
From grade.pregrade.floor_lo (10) to floor_hi (22) the share of the look (LUT strength, saturation, halation,
sharpen, grain, vignette) falls from 100% to keep_min (35%); a file written by an editor or encoder instead of
a camera starts 4 levels earlier. Black point, face lifts and the ceiling always act. --check and the render
print each decision ("pre-grade: ..."); "pregrade" on the clip or the film overrides it. Only a lifted black
can be measured: a grade with deep blacks reads as a camera original, so say "pregrade": true for those.
Split and grid panels are narrow: a photo panel slides to hold the most faces whole and cuts none in half, a
video panel centres on the clip's "face"/"faces" unless "focus" is given; --check warns ("split: ...") when the
faces cannot fit, with how many panels would hold them.
Every render ends by reading the film back: "levels" lists, for each clip, burst entry (.bN), split panel (.sN)
and grid cell (.gN), darkest 1% / brightest 1% / face + other faces, and warns on milky blacks (over 20),
clipping (over 250), a face under grade.face_floor (50: dim on a phone), under 40 (too dark) or within 8 of the
frame's black (a silhouette), for listed and for found faces, also on clips marked "face": false. The same
frames are scanned at full size for black bars and wedges at edges and corners ("edges: ..."; qc.py scans the
whole film). The summary also prints the time each stage took.
Sound: a constant offset in the music file is taken out (and said); scripts/sound_qc.py <film> --edl <edl>
measures the finished mix the way a listener would catch faults (clicks, the hole, mono, the drop, masking).
Encode: every preset puts a keyframe on the first frame of each shot ("key_on_cuts", default true) and takes
"tune", "x264" (x264 options) and "x264_grain" (the same, used when grain on the film's flat areas measures
"grain_from" code levels or more) from
style.json delivery.presets; the measurements behind the settings are
in style.json delivery.encode_notes.
Sources: pixels that are not square (1440x1080 for 16:9) are shown at their real shape; a transport stream (.m2ts,
.mts, .ts) is copied once, unre-encoded, into the cache and read from there (its first picture is time 0); an
interlaced clip is split into its two pictures a frame ("interlaced: ...", the film runs at the field rate); a
variable-rate phone clip is read at its nominal rate and the film always gets a common rate ("variable frame
rate: ..."). A source at 15, 12.5 or 20 fps gets a film rate that is a whole multiple of it (30, 25, 60), so
every picture is held equally. --check decodes one frame of every source at the latest point the edit uses, and
the music and every effect as far as the film plays them: a download that stopped early fails there
("incomplete download"), not in the render (and not, for sound, as a film that runs silent).
Limits: "speed" and ramp speeds 0.05-20; "freeze" and {"black"} up to 60 s; "trans_dur" up to 2 s; gains up to 8;
a key written twice in one object is an error; a film over 10 minutes is warned about ("length: ...").
Run safety: "out" may not be a file the edit reads (nor may its .draft or preset names). Each film is written
as <name>.part<ext> and moved into place when it checks out, so a failed or stopped render leaves an earlier
film alone. The sound is encoded, and limited if AAC pushed its peak over the ceiling, before any picture.
SIGTERM, SIGHUP and Ctrl-C end every ffmpeg the render started and remove its temp folder; a folder left by a
render that was killed outright is removed by the next one. A render prints progress on stderr (each stage as
it ends, "clips 12/36") and its last line there is "DONE <files>" or "FAILED <reason>"; stdout is the report.
It stops before the first clip when the temp disk cannot hold the parts (about 0.31 bytes per pixel per frame,
0.6 under a look with grain), and again as parts finish when their real size says the rest will not fit.
Caches ($JOE_CACHE): parts, the copies of transport streams, and measurements (face tracks, pre-grade, photo
faces, per-clip levels as meas-<sha>.json). Their keys hold the source's size and time and the code that made
them; --no-cache reads none of them. The trim to $JOE_CACHE_GB never deletes what the current run used.
Slow motion: --check reads each slowed clip. It says when the file's frame rate is not real (pictures repeated
or dropped), tests optical flow on the clip itself (real frames rebuilt from their neighbours, torn 16 px
blocks counted) and names the best option: "fps_mode": "flow" where that is clean, else the film at 25/30 fps.
"""
import atexit, base64, concurrent.futures as cf, hashlib, json, math, os, re, shutil, signal, struct, subprocess, sys, tempfile, threading, time
from fractions import Fraction
try:
    import numpy as np
except ImportError:
    sys.exit("render.py: needs numpy (python3 -m pip install numpy)")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import picture as pic                                      # the local face lift, edge scan, pre-grade test
SKILL = os.path.dirname(HERE)
STYLE = json.load(open(os.path.join(SKILL, "style.json")))
pic.SPOT.update({k: v for k, v in (STYLE.get("grade", {}).get("spot") or {}).items() if k in pic.SPOT})
FONT_DEFAULTS = [os.path.join(SKILL, "fonts", "BebasNeue-Regular.ttf"),
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
SR = 48000
META = {"why", "note", "notes", "section", "stage", "id", "tags", "label", "snap", "in_min", "out_max"}
TOP_KEYS = {"out", "format", "fps", "size", "deliver", "look", "looks", "lufs", "beat", "font", "sfx_dir", "music",
            "clips", "sfx", "titles", "captions", "pregrade", "signoff_clip"}
CLIP_KEYS = {"src", "in", "out", "speed", "ramp", "ease", "reverse", "freeze", "nat", "a_lead", "a_tail", "duck", "fit",
             "focus", "focus_y", "look", "face", "scene", "denoise", "log", "input_lut", "fps_mode", "fx", "punch",
             "trans", "trans_dur", "subs_in_picture", "move", "keep", "faces", "subject", "pregrade"}
SUB_KEYS = {"src", "in", "speed", "look", "focus", "focus_y", "face", "scene", "fx", "fps_mode", "fit", "denoise", "log",
            "input_lut", "move", "keep", "faces", "subject", "pregrade"}                   # what a burst, split or grid entry uses
LOOK_KEYS = {"lut", "strength", "saturation", "face_target", "denoise", "sharpen", "deband", "grain", "vignette",
             "halation", "curves", "for"}
HALATION_KEYS = {"threshold", "opacity", "sigma", "tint"}
FX = {"bw", "flash", "strobe", "shake", "invert", "cctv", "camcorder", "trails", "rgb", "weave", "leak"}
TRANS = {"whip": "slideleft", "whip-right": "slideright", "whip-up": "slideup", "whip-down": "slidedown",
         "dissolve": "fade", "zoom": "zoom"}
ANIMS = {"fade", "pop", "rise", "stagger", "wipe", "lowerthird", "track", "blur", "outline"}
KINETIC = ("stagger", "wipe", "lowerthird", "track", "blur", "outline")   # drawn by titles.js in a browser
STILL_CODECS = {"mjpeg", "png", "webp", "tiff", "bmp", "jpeg2000", "jpegls"}
MOVES = ("hold", "push", "pull", "pan", "drift", "rotate", "punch", "path")
MOVE_KEYS = {"type", "amount", "dir", "from", "to", "tight", "rotate", "ease", "at"}
EASES = ("auto", "linear", "inout", "in", "out")
# New edit-list keys, by the package that reads them: sound, motion and look, type. A package lists the keys it adds
# in its own table below, under the place they may be written, and checks their values in its own helper
# (Render.check_sound_keys, check_motion_keys, check_text_keys). validate() is not edited for a new key.
# e.g. SOUND_KEYS = {"music": {"throw"}, "clip": {"duck_to"}}. A clip key that also works in a burst, split or grid
# entry is listed under "sub" as well. reference.md must name every key listed (tests/test_docs.py reads these).
KEY_PLACES = ("top", "clip", "sub", "card", "burst", "panel", "music", "sfx", "title", "captions", "look", "halation",
              "move", "signoff_clip")
SOUND_KEYS = {"top": {"ambience"},
              "music": {"filter", "hold", "throw", "tail", "duck_mid", "tape_stop_lp", "sfx_level", "licence", "source", "credit"},
              "clip": {"duck_mid"},
              "sfx": {"in", "out", "fade_in", "fade_out", "pan", "reverse"}}
MOTION_KEYS = {"top": {"shutter", "letterbox"},
               "clip": {"shutter", "stabilise", "inset"},
               "sub": {"shutter"}}
TEXT_KEYS = {"top": {"face", "film"},
             "title": {"face", "exit"},
             "captions": {"style", "fix", "max_chars"}}
PACK_KEYS = {"top": {"overlays", "texture", "grain", "flash"},       # Joe's asset packs by name: Render.pack_keys
             "clip": {"overlay", "texture"},
             "sfx": {"pack", "name", "hit"}}


def new_keys(place):
    """The keys the three packages have added for one place of the edit list (see KEY_PLACES)."""
    return set().union(*(set(t.get(place, ())) for t in (SOUND_KEYS, MOTION_KEYS, TEXT_KEYS, PACK_KEYS)))
PHOTO_FPS = 25            # a film made only of photos: his Sony video is 25/50 fps, so photos and video cut together
                          # without a rate conversion; a slow move steps far less than a pixel per frame either way
WARN = []
try:
    FFVER = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.split("\n")[0]
except OSError:
    FFVER = ""


class EDLError(Exception):
    pass


def warn(msg):
    if msg not in WARN:
        WARN.append(msg)


# ---------------------------------------------------------------- child processes
# Every ffmpeg, ffprobe and node this script starts goes through sp_run: it runs in a session of its own (so a
# Ctrl-C or a kill aimed at render.py cannot leave it half-stopped) and is on a list, so stop_children() can end
# all of them when the render is told to stop. Without that, a killed render left its encoders running.
_LIVE, _LIVE_LOCK, _STOP = set(), threading.Lock(), []
_REMUX = {}               # a source ffmpeg cannot seek in (a transport stream) -> its remuxed copy; see probe()


def media_args(cmd):
    """The command with every "-i <source>" pointing at the source's remuxed copy, where it has one."""
    if not _REMUX:
        return cmd
    return [(_REMUX.get(a, a) if k and cmd[k - 1] == "-i" else a) for k, a in enumerate(cmd)]


def _kill(p):
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except (OSError, AttributeError):
        try:
            p.kill()
        except OSError:
            pass


def stop_children():
    """End every child still running (and whatever it started)."""
    with _LIVE_LOCK:
        live = list(_LIVE)
    for p in live:
        _kill(p)


def sp_run(cmd, capture_output=False, timeout=None, **kw):
    """subprocess.run for this script's children: own session, on the list, killed (with its group) on a timeout
    or when the render stops. Raises subprocess.TimeoutExpired like subprocess.run."""
    if _STOP:
        raise EDLError(f"stopped ({_STOP[0]})")
    if capture_output:
        kw["stdout"] = kw["stderr"] = subprocess.PIPE
    data = kw.pop("input", None)
    if data is not None:
        kw["stdin"] = subprocess.PIPE
    cmd = media_args(list(cmd))
    p = subprocess.Popen(cmd, start_new_session=True, **kw)
    with _LIVE_LOCK:
        _LIVE.add(p)
    if _STOP:                                              # told to stop while this one was starting
        _kill(p)
    try:
        out, err = p.communicate(data, timeout=timeout)
    except BaseException:
        _kill(p)
        p.communicate()
        raise
    finally:
        with _LIVE_LOCK:
            _LIVE.discard(p)
    if _STOP:
        raise EDLError(f"stopped ({_STOP[0]})")
    return subprocess.CompletedProcess(cmd, p.returncode, out, err)


def ff(args, what="ffmpeg", level="error"):
    r = sp_run(["ffmpeg", "-hide_banner", "-nostdin", "-v", level, "-y"] + args, capture_output=True)
    err = r.stderr.decode("utf-8", "replace")
    if r.returncode:
        raise EDLError(f"{what} failed:\n{err[-2500:]}")
    return err


def ff_raw(args, what="ffmpeg"):
    r = sp_run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error"] + args, capture_output=True)
    if r.returncode:
        raise EDLError(f"{what} failed:\n{r.stderr.decode('utf-8', 'replace')[-2500:]}")
    return r.stdout


atexit.register(stop_children)


def cache_root():
    """Where measurements and remuxed sources are kept when the part cache is switched off too."""
    return os.environ.get("JOE_CACHE") or os.path.join(tempfile.gettempdir(), "joe-edit-cache")


_CODE_VER = []


def code_ver():
    """A short hash of the code and the model that produce cached measurements (faces.py, picture.py, the face
    model): in every measurement's cache key, so a changed detector or pre-grade test never reads old answers."""
    if not _CODE_VER:
        h = hashlib.sha256()
        mdir = os.path.join(SKILL, "models")
        models = sorted(os.path.join(mdir, f) for f in (os.listdir(mdir) if os.path.isdir(mdir) else []) if f.endswith(".onnx"))
        for f in [os.path.join(HERE, "faces.py"), os.path.join(HERE, "picture.py")] + models:
            try:
                h.update(open(f, "rb").read())
            except OSError:
                h.update(b"-")
        _CODE_VER.append(h.hexdigest()[:12])
    return _CODE_VER[0]


# ---------------------------------------------------------------- probing
_PROBE = {}
COMMON_FPS = [Fraction(24000, 1001), Fraction(24), Fraction(25), Fraction(30000, 1001), Fraction(30), Fraction(48),
              Fraction(50), Fraction(60000, 1001), Fraction(60), Fraction(100), Fraction(120000, 1001), Fraction(120)]


def snap_fps(f):
    for c in COMMON_FPS:
        if abs(float(f) - float(c)) < 0.0006 * float(c):
            return c
    for c in COMMON_FPS:        # variable-rate phone clips average 29.8, 59.6 ...
        if abs(float(f) - float(c)) < 0.012 * float(c):
            return c
    return Fraction(f).limit_denominator(1001)


def common_fps(f):
    """The rate a film made of f-fps footage runs at (players and platforms expect a common one). A common rate that
    is a whole multiple of f, up to 60, comes first: every picture is then held for the same number of frames (15
    -> 30, 12.5 -> 25, 20 -> 60; 15 at the nearest rate, 23.976, held pictures 2, 1, 2, 1 ...). Otherwise the
    nearest by ratio (20.886 -> 23.976)."""
    f = float(f)
    whole = [c for c in COMMON_FPS if 24 <= float(c) <= 60 and round(float(c) / f) >= 2
             and abs(float(c) / f - round(float(c) / f)) < 0.0005 * round(float(c) / f)]
    if whole:
        return whole[0]
    return min(COMMON_FPS, key=lambda c: (abs(math.log(f / float(c))), float(c)))


def ffprobe_json(src):
    r = sp_run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", src],
               capture_output=True, text=True)
    try:
        j = json.loads(r.stdout)
    except ValueError:
        j = None
    if not j or not j.get("streams"):
        err = r.stderr.strip()
        if "moov atom not found" in err or "Invalid data found" in err or "partial file" in err or "End of file" in err:
            raise EDLError(f"cannot read {src}: the file is incomplete (an incomplete download or copy: "
                           + ("it ends before its index, \"moov atom not found\"" if "moov" in err else err[-120:])
                           + f"; {os.path.getsize(src)} bytes on disk). Fetch it again")
        if j is None:
            raise EDLError(f"cannot read {src}: {err[-300:]}")
    return j


def remux_ts(src, v_start=0.0):
    """A transport stream (.m2ts, .mts, .ts) copied once, without re-encoding, into a .mov in the cache. Its clock
    does not start at 0 and a seek lands up to a whole group of pictures away, so cutting straight from it gave
    frozen or wrong frames; every later read uses the copy (media_args). v_start = the time stamp of the first
    picture: it becomes 0 in the copy, so "in": 2.0 is two seconds after the first frame and the sound (which
    starts a few ms before or after the picture in such a file) keeps its place against it. Returns the path."""
    st = os.stat(src)
    cdir = cache_root()
    os.makedirs(cdir, exist_ok=True)
    out = os.path.join(cdir, "remux-" + hashlib.sha256(
        f"{os.path.abspath(src)}|{st.st_size}|{st.st_mtime_ns}|2".encode()).hexdigest()[:32] + ".mov")
    if os.path.exists(out) and os.path.getsize(out) > 0:
        try:
            os.utime(out)
        except OSError:
            pass
        return out
    part = f"{out}.{os.getpid()}.part.mov"
    base = ["-fflags", "+genpts", "-copyts", "-i", src, "-map", "0:v:0", "-map", "0:a?", "-dn", "-sn", "-c:v", "copy"]
    tail = ["-output_ts_offset", f"{-float(v_start):.6f}", "-avoid_negative_ts", "disabled", "-video_track_timescale", "90000",
            "-f", "mov", part]
    err = ""
    for audio in (["-c:a", "copy"], ["-c:a", "pcm_s16le"]):   # sound a .mov cannot hold as it is becomes plain PCM
        r = sp_run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-y"] + base + audio + tail, capture_output=True)
        if r.returncode == 0 and os.path.exists(part) and os.path.getsize(part) > 0:
            os.replace(part, out)
            return out
        err = r.stderr.decode("utf-8", "replace")
    try:
        os.remove(part)
    except OSError:
        pass
    raise EDLError(f"cannot read {src}: the transport stream could not be copied into a seekable file "
                   f"(an incomplete download?):\n{err[-400:]}")


def probe(src):
    if src in _PROBE:
        return _PROBE[src]
    if not os.path.exists(src):
        raise EDLError(f"source not found: {src}")
    j = ffprobe_json(src)
    ts = "mpegts" in j.get("format", {}).get("format_name", "").split(",") and any(
        s.get("codec_type") == "video" for s in j.get("streams", []))
    if ts:                                                 # read the seekable copy; the tags are the original's
        tags0 = j.get("format", {}).get("tags")
        v0 = next(s for s in j["streams"] if s.get("codec_type") == "video")
        try:
            v_start = float(v0.get("start_time") or j.get("format", {}).get("start_time") or 0)
        except ValueError:
            v_start = 0.0
        _REMUX[src] = remux_ts(src, v_start)
        j = ffprobe_json(_REMUX[src])
        j.setdefault("format", {})["tags"] = tags0
    v = next((s for s in j.get("streams", []) if s.get("codec_type") == "video"
              and not s.get("disposition", {}).get("attached_pic")), None)
    p = {"audio": any(s.get("codec_type") == "audio" for s in j.get("streams", [])),
         "dur": float(j.get("format", {}).get("duration", 0) or 0), "video": bool(v)}
    # written by an editor or an encoder, not by a camera or a phone? (one input of the pre-grade test)
    tags = {str(k).lower(): str(x) for k, x in (j.get("format", {}).get("tags") or {}).items()}
    cam = any(k in tags for k in ("make", "model", "com.apple.quicktime.make", "com.android.version", "com.android.manufacturer")) \
        or tags.get("major_brand", "").strip().upper().startswith("XAVC")
    p["camera"] = bool(cam)
    p["encoded"] = bool(not cam and re.match(r"(lavf|handbrake|davinci|adobe|blackmagic|capcut|premiere|final cut|vegas)",
                                             tags.get("encoder", "").lower()))
    if ts:
        p["remux"] = _REMUX[src]
    if v:
        rot = 0
        for sd in v.get("side_data_list") or []:
            if "rotation" in sd:
                rot = int(float(sd["rotation"]))
        w, h = v["width"], v["height"]
        # pixels that are not square (HDV and some phone modes store 1440x1080 for a 16:9 picture): the picture is
        # as wide as the pixels say, not as the count of them
        sar = None
        m_ = re.fullmatch(r"(\d+):(\d+)", str(v.get("sample_aspect_ratio", "")))
        if m_ and int(m_.group(1)) > 0 and int(m_.group(2)) > 0 and int(m_.group(1)) != int(m_.group(2)):
            sar = Fraction(int(m_.group(1)), int(m_.group(2)))
            if 0.25 <= float(sar) <= 4 and abs(float(sar) - 1) > 0.005:
                p.update(sar=sar, stored=(w, h))
                w = int(round(w * float(sar) / 2)) * 2
        if abs(rot) % 180 == 90:
            w, h = h, w
        rf = Fraction(v.get("r_frame_rate", "0/1")) if not v.get("r_frame_rate", "0/0").endswith("/0") else Fraction(0)
        af = Fraction(v.get("avg_frame_rate", "0/1")) if not v.get("avg_frame_rate", "0/0").endswith("/0") else Fraction(0)
        f = rf if rf and (not af or abs(float(rf) - float(af)) < 0.02 * float(af)) else (af or rf or Fraction(25))
        still_ = v.get("codec_name") in STILL_CODECS
        # a nominal rate of twice the average is how ffprobe reports field-coded video (50 "frames" for 25): not variable
        double = bool(rf and af and abs(float(rf) / float(af) - 2) < 0.04)
        if rf and af and abs(float(rf) - float(af)) > 0.02 * float(af) and not still_ and not double:
            # variable rate (a phone drops frames in the dark): the average is no rate at all (22.7, 33.4). The
            # rate the camera was set to is the nominal one, when that is a real rate; else the nearest above
            nom = snap_fps(rf) if snap_fps(rf) in COMMON_FPS else None
            f = nom or next((c for c in COMMON_FPS if float(c) >= float(af) * 0.98), COMMON_FPS[-1])
            p.update(vfr=True, avg_fps=float(af))
        if v.get("field_order") in ("tt", "bb", "tb", "bt") and not still_:
            # interlaced: each frame holds two pictures taken 1/50 (1/60) s apart. Both are kept, each as a frame
            p.update(interlaced=v["field_order"], frame_fps=snap_fps(f))
            f = snap_fps(f) * 2
        pix = v.get("pix_fmt", "yuv420p")
        m = re.search(r"p(\d\d)(le|be)", pix)
        vd = float(v.get("duration", 0) or 0)
        p.update(w=w, h=h, fps=snap_fps(f), pix=pix, bits=int(m.group(1)) if m else 8,
                 cs=v.get("color_space", ""), trc=v.get("color_transfer", ""), prim=v.get("color_primaries", ""),
                 rng=v.get("color_range", ""), vdur=vd or p["dur"])
        fmt_name = j.get("format", {}).get("format_name", "")
        if v.get("codec_name") in STILL_CODECS and (fmt_name == "image2" or fmt_name.endswith("_pipe")):
            # a photo: one picture, shown for as long as the clip says, at the film's frame rate. A camera's
            # "turn me" tag (EXIF orientation) is on the frame, not the stream: ffmpeg turns the picture when it
            # decodes, so the size read here must be the turned one
            rr = sp_run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames", "-read_intervals",
                                 "%+#1", "-of", "json", src], capture_output=True, text=True)
            try:
                for fr_ in json.loads(rr.stdout or "{}").get("frames", [])[:1]:
                    for sd in fr_.get("side_data_list") or []:
                        if "rotation" in sd and abs(int(float(sd["rotation"]))) % 180 == 90 and not rot:
                            p["w"], p["h"] = h, w
            except ValueError:
                pass
            p.update(still=True, vdur=float("inf"), audio=False)
    _PROBE[src] = p
    return p


def in_matrix(p):
    cs = p["cs"]
    if cs in ("bt709",):
        return "bt709"
    if cs in ("bt470bg", "smpte170m", "bt601"):
        return "bt601"
    if cs in ("bt2020nc", "bt2020c", "bt2020"):
        return "bt2020"
    if cs == "smpte240m":
        return "smpte240m"
    if cs == "fcc":
        return "fcc"
    return "bt709" if min(p["w"], p["h"]) >= 720 else "bt601"      # untagged: HD is 709, SD is 601


def in_range(p):
    if p["rng"] in ("pc", "jpeg", "full") or p["pix"].startswith("yuvj"):
        return "pc"
    return "tv"


# ---------------------------------------------------------------- fonts and text
def ttf_info(path):
    """(family name, set of code points) from a TrueType/OpenType file; (None, None) if it cannot be read."""
    try:
        d = open(path, "rb").read()
        n = struct.unpack(">H", d[4:6])[0]
        tabs = {d[12 + 16 * i:16 + 16 * i]: struct.unpack(">II", d[20 + 16 * i:28 + 16 * i]) for i in range(n)}
        fam = None
        o = tabs[b"name"][0]
        cnt, so = struct.unpack(">HH", d[o + 2:o + 6])
        for i in range(cnt):
            pid, _e, _l, nid, ln, off = struct.unpack(">6H", d[o + 6 + 12 * i:o + 18 + 12 * i])
            if nid == 1:
                raw = d[o + so + off:o + so + off + ln]
                s = raw.decode("utf-16-be" if pid in (0, 3) else "latin-1", "ignore")
                if pid == 3 or fam is None:
                    fam = s
        cps = set()
        o = tabs[b"cmap"][0]
        for i in range(struct.unpack(">H", d[o + 2:o + 4])[0]):
            s = o + struct.unpack(">HHI", d[o + 4 + 8 * i:o + 12 + 8 * i])[2]
            f = struct.unpack(">H", d[s:s + 2])[0]
            if f == 4:
                x2 = struct.unpack(">H", d[s + 6:s + 8])[0]
                ends = struct.unpack(f">{x2 // 2}H", d[s + 14:s + 14 + x2])
                starts = struct.unpack(f">{x2 // 2}H", d[s + 16 + x2:s + 16 + 2 * x2])
                for a, b in zip(starts, ends):
                    if a <= b and a != 0xFFFF:
                        cps.update(range(a, min(b, 0xFFFE) + 1))
            elif f == 12:
                for g in range(struct.unpack(">I", d[s + 12:s + 16])[0]):
                    a, b, _ = struct.unpack(">III", d[s + 16 + 12 * g:s + 28 + 12 * g])
                    cps.update(range(a, b + 1))
        return fam, cps or None
    except Exception:
        return None, None


def rgb601(hexcol):
    """drawtext/libass paint with BT.601 coefficients on our BT.709 frames. Return the colour to ask for so the
    pixel that lands on screen is the colour that was meant."""
    c = hexcol.lstrip("#").replace("0x", "")
    rgb = np.array([int(c[i:i + 2], 16) for i in (0, 2, 4)], float) / 255

    def mat(kr, kb):
        kg = 1 - kr - kb
        return np.array([[kr, kg, kb], [-kr / (2 * (1 - kb)), -kg / (2 * (1 - kb)), 0.5],
                         [0.5, -kg / (2 * (1 - kr)), -kb / (2 * (1 - kr))]])
    out = np.linalg.inv(mat(0.299, 0.114)) @ (mat(0.2126, 0.0722) @ rgb)
    return "".join(f"{int(round(x * 255)):02X}" for x in np.clip(out, 0, 1))


# ---------------------------------------------------------------- built-in S-Log3 conversion
def slog3_cube(path, n=65):
    """S-Log3 / S-Gamut3.Cine code values -> Rec.709 display, from Sony's published formulas, with a soft shoulder.
    Derived from the maths, not checked against camera footage."""
    g = np.linspace(0, 1, n)
    b, gg, r = np.meshgrid(g, g, g, indexing="ij")          # .cube order: red changes fastest
    x = np.stack([r, gg, b], -1) * 1023
    lin = np.where(x >= 171.2102946929, 10 ** ((x - 420) / 261.5) * 0.19 - 0.01,
                   (x - 95) * 0.01125 / (171.2102946929 - 95))
    m = np.array([[1.6269474099, -0.3578513527, -0.2690960572], [-0.1785155272, 1.4179611020, -0.2394455748],
                  [-0.0444361150, -0.4455386999, 1.4899748149]])
    lin = np.clip(lin @ m.T, 0, None)
    knee = 0.6
    lin = np.where(lin > knee, knee + (1 - knee) * np.tanh((lin - knee) / (1 - knee) / 2.2) , lin)
    v = np.where(lin < 0.018, 4.5 * lin, 1.099 * np.power(np.maximum(lin, 1e-9), 0.45) - 0.099)
    with open(path, "w") as f:
        f.write(f"LUT_3D_SIZE {n}\n")
        for row in np.clip(v, 0, 1).reshape(-1, 3):
            f.write("%.6f %.6f %.6f\n" % tuple(row))


# ---------------------------------------------------------------- the render
class Render:
    def __init__(self, edl, edl_path, draft=False, keep=False, cache=True, no_luts=False):
        self.edl, self.draft, self.keep, self.no_luts = edl, draft, keep, no_luts
        self.cache, self.cache_hits = None, 0
        if cache:
            self.cache = cache_root()
        self.base = os.path.dirname(os.path.abspath(edl_path))
        self.tmp = None
        self.looks = {k: dict(v) for k, v in STYLE["looks"].items()}
        lk = edl.get("looks") or {}
        for k, v in (lk.items() if isinstance(lk, dict) else []):
            if isinstance(v, dict):                        # anything else is reported by validate()
                self.looks.setdefault(k, {}).update(v)
        self._lut, self._meas, self._tw, self._flat, self._stretch, self._cube = {}, {}, {}, {}, {}, {}
        self._sfaces, self._sgeo, self.photo_note = {}, {}, None
        self._tracks, self._pg, self._left = {}, {}, set()
        self._inset_said = set()
        self._used, self._aac, self.progress = set(), {}, None     # cache files of this run; encoded mixes; a say(text) hook

    # ------------------------------------------------------------ validation
    def path(self, p):
        """EDL paths: as given if they exist (relative to the working directory), else relative to the EDL file."""
        if os.path.isabs(p) or os.path.exists(p):
            return p
        q = os.path.join(self.base, p)
        return q if os.path.exists(q) else p

    def check_keys(self, d, allowed, where, place=None):
        allowed = set(allowed) | (new_keys(place) if place else set())
        bad = [k for k in d if k not in allowed and k not in META and not k.startswith("_")]
        if bad:
            raise EDLError(f"{where}: unknown key(s) {', '.join(sorted(bad))}. Allowed: {', '.join(sorted(allowed))}")

    @staticmethod
    def num(d, key, where, lo=None, hi=None, above=None, need=False, default=None):
        """A number from the EDL, or an EDLError that names the key. Strings and booleans are not numbers."""
        if key not in d:
            if need:
                raise EDLError(f"{where}: needs \"{key}\" (a number)")
            return default
        v = d[key]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or abs(v) == float("inf"):
            raise EDLError(f"{where}: \"{key}\" must be a number, got {json.dumps(v)[:40]}")
        if (lo is not None and v < lo) or (hi is not None and v > hi) or (above is not None and v <= above):
            rng = (f"above {above}" if above is not None else f"at least {lo}" if hi is None else
                   f"at most {hi}" if lo is None else f"between {lo} and {hi}")
            raise EDLError(f"{where}: \"{key}\" must be {rng} (got {v})")
        return v

    def check_signoff_clip(self, v, where):
        """Joe's own sign-off tag: a path, or {"src", "in", "nat"}."""
        if v is None or v is False:
            return
        if isinstance(v, str):
            v = {"src": v}
        if not isinstance(v, dict) or not isinstance(v.get("src"), str):
            raise EDLError(f"{where}: signoff_clip must be a file path or {{\"src\": path, \"in\": seconds, \"nat\": 0..1}}")
        self.check_keys(v, {"src", "in", "nat"}, where + ".signoff_clip", "signoff_clip")
        self.num(v, "in", where + ".signoff_clip", lo=0)
        self.num(v, "nat", where + ".signoff_clip", lo=0, hi=1)
        src = self.path(v["src"])
        if not os.path.exists(src):
            raise EDLError(f"{where}: signoff_clip not found: {v['src']}")
        if not probe(src)["video"]:
            raise EDLError(f"{where}: signoff_clip {v['src']} has no picture (a video or an image is needed)")

    @staticmethod
    def check_pregrade(d, where):
        v = d.get("pregrade")
        if v is None or isinstance(v, bool) or v == "auto":
            return
        if not isinstance(v, (int, float)) or not 0 <= v <= 1:
            raise EDLError(f"{where}: pregrade must be \"auto\" (measure the source), false (a camera original: the full "
                           "look), true (already graded: the smallest share of the look) or a number 0..1 (the share of "
                           "the look to apply)")

    @staticmethod
    def colour(d, where):
        v = d.get("color")
        if v is not None and not (isinstance(v, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", v)):
            raise EDLError(f"{where}: \"color\" must be \"#RRGGBB\" (six hex digits), got {json.dumps(v)[:40]}")

    def check_clip(self, c, where, sub=False):
        if not isinstance(c, dict):
            raise EDLError(f"{where}: must be an object like {{\"src\": ..., \"in\": ...}}")
        self.check_keys(c, CLIP_KEYS, where, "clip")
        if sub:
            unused = sorted(k for k in c if k in CLIP_KEYS | new_keys("clip") and k not in SUB_KEYS | new_keys("sub"))
            if unused:
                warn(f"{where}: {', '.join(unused)} ignored: an entry of a burst, split or grid takes only "
                     f"{', '.join(sorted(SUB_KEYS | new_keys('sub')))} (its length comes from \"frames\" or \"dur\", it has no sound "
                     "and no transition)")
        if sub and "in" not in c and isinstance(c.get("src"), str) \
                and c["src"].lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp")):
            c["in"] = 0                                    # a photograph in a split or grid has no in-point to give
        if "src" not in c or "in" not in c:
            raise EDLError(f"{where}: needs \"src\" and \"in\"")
        if not isinstance(c["src"], str):
            raise EDLError(f"{where}: \"src\" must be a file path")
        c["src"] = self.path(c["src"])
        p = probe(c["src"])
        if not p["video"]:
            raise EDLError(f"{where}: {c['src']} has no video")
        if not sub and "out" not in c:
            raise EDLError(f"{where}: needs \"out\"" + (" (a photo is shown for out minus in seconds: \"in\": 0, "
                                                       "\"out\": 1.5)" if p.get("still") else ""))
        still = bool(p.get("still"))
        if still:
            bad = [k for k in ("speed", "ramp", "reverse", "freeze", "a_lead", "a_tail", "fps_mode", "log") if c.get(k)]
            if bad:
                raise EDLError(f"{where}: {os.path.basename(c['src'])} is a photo: {', '.join(bad)} does not apply. It is "
                               "shown for out minus in seconds; movement comes from \"move\"")
            if float(c.get("nat", 0) or 0) > 0:
                raise EDLError(f"{where}: {os.path.basename(c['src'])} is a photo and has no sound: remove \"nat\"")
        elif c.get("move") is not None or c.get("keep") is not None:
            raise EDLError(f"{where}: \"move\" and \"keep\" are for photos; {os.path.basename(c['src'])} is video")
        self.check_move(c, where)
        self.num(c, "in", where, need=True)
        self.num(c, "out", where, need=not sub)
        frame = 1 / float(p["fps"])
        if still and c.get("fit") in ("fisheye", "fisheye-full"):
            raise EDLError(f"{where}: fit fisheye is for video clips; a photo takes cover, pillar or blur")
        if not still and c.get("fit") == "blur":
            raise EDLError(f"{where}: fit blur (the picture whole on a blurred copy of itself) is for photos; a video "
                           "clip takes cover, pillar or fisheye")
        if c["in"] < 0 or ("out" in c and c["out"] <= c["in"]):
            raise EDLError(f"{where}: in/out must satisfy 0 <= in < out (got {c['in']} .. {c.get('out')})")
        if "out" in c and c["out"] > p["vdur"] + frame:
            raise EDLError(f"{where}: out={c['out']} is past the end of {os.path.basename(c['src'])} ({p['vdur']:.2f}s)")
        if c["in"] > p["vdur"] - frame * 0.999:
            raise EDLError(f"{where}: in={c['in']} leaves no frame before the end of {os.path.basename(c['src'])} "
                           f"({p['vdur']:.2f}s; its last frame starts at {p['vdur'] - frame:.3f}s)")
        fx = c.get("fx") or []
        fx = [fx] if isinstance(fx, str) else fx
        if not isinstance(fx, list):
            raise EDLError(f"{where}: fx must be a name or a list of names")
        for f in fx:
            if not isinstance(f, str) or f not in FX:
                raise EDLError(f"{where}: unknown fx \"{f}\". Allowed: {', '.join(sorted(FX))}")
        c["fx"] = fx
        look = c.get("look")
        if look is not None and (not isinstance(look, str) or look not in self.looks):
            raise EDLError(f"{where}: unknown look \"{look}\". Allowed: {', '.join(self.looks)}")
        if c.get("fit", "cover") not in ("cover", "pillar", "fisheye", "fisheye-full", "blur"):
            raise EDLError(f"{where}: fit must be cover, pillar, fisheye, fisheye-full or (photos) blur")
        if c.get("trans") and (not isinstance(c["trans"], str) or c["trans"] not in TRANS):
            raise EDLError(f"{where}: unknown trans {json.dumps(c['trans'])[:40]}. Allowed: {', '.join(TRANS)}")
        self.num(c, "trans_dur", where, above=0, hi=2)
        if c.get("scene") is not None and (isinstance(c["scene"], bool) or not isinstance(c["scene"], (str, int, float))):
            raise EDLError(f"{where}: scene must be a label such as \"bar\" (clips with the same label share one "
                           f"exposure), got {json.dumps(c['scene'])[:40]}")
        if c.get("reverse") is not None and not isinstance(c["reverse"], bool):
            raise EDLError(f"{where}: reverse must be true or false")
        if c.get("denoise", "light") not in ("off", "light", "strong", "hero"):
            raise EDLError(f"{where}: denoise must be off, light, strong or hero")
        if c.get("fps_mode") not in (None, "blend", "flow"):
            raise EDLError(f"{where}: fps_mode can only be \"blend\" or \"flow\"")
        if c.get("fps_mode") == "flow" and (c.get("ramp") or c.get("reverse") or sub):
            raise EDLError(f"{where}: \"fps_mode\": \"flow\" (in-between frames for slow motion) works on a plain clip with a "
                           "constant \"speed\" below 1: not with a ramp or reverse, not in a burst, split or grid")
        if c.get("log") and c["log"] != "slog3":
            raise EDLError(f"{where}: only \"log\": \"slog3\" is built in; give other cameras an \"input_lut\"")
        if c.get("input_lut"):
            c["input_lut"] = self.path(str(c["input_lut"]))
            if not os.path.isfile(c["input_lut"]):
                raise EDLError(f"{where}: input_lut not found: {c['input_lut']}")
        fb = c.get("face")
        if fb is not None and fb is not False and (not isinstance(fb, list) or len(fb) != 4
                               or not all(isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x <= 1 for x in fb)
                               or fb[2] <= fb[0] or fb[3] <= fb[1]):
            raise EDLError(f"{where}: face must be [x0, y0, x1, y1] with 0..1 values of the source frame, or false "
                           "(looked at: no face to expose for)")
        if not isinstance(c.get("subs_in_picture", False), bool):
            raise EDLError(f"{where}: subs_in_picture must be true or false")

        def boxes_ok(v):
            one = lambda b: (isinstance(b, list) and len(b) == 4 and all(
                isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= x <= 1 for x in b) and b[2] > b[0] and b[3] > b[1])
            return one(v) or (isinstance(v, list) and v and all(one(b) for b in v))
        fs = c.get("faces")
        if fs is not None and fs is not False and not (isinstance(fs, list) and (not fs or boxes_ok(fs)) and (not fs or isinstance(fs[0], list))):
            raise EDLError(f"{where}: faces must be a list of boxes [[x0, y0, x1, y1], ...] with 0..1 values of the source "
                           "frame (more faces to keep readable), or false (lift no face but the \"face\" box)")
        if c.get("subject") is not None and not boxes_ok(c["subject"]):
            raise EDLError(f"{where}: subject must be a box [x0, y0, x1, y1] with 0..1 values of the source frame, or a "
                           "list of such boxes (what the shot is about besides the faces: a bottle, a hand, a sign)")
        self.check_pregrade(c, where)
        self.num(c, "speed", where, lo=0.05, hi=20)
        self.num(c, "nat", where, lo=0, hi=4)
        self.num(c, "a_lead", where, lo=0)
        self.num(c, "a_tail", where, lo=0)
        self.num(c, "duck", where)
        if c.get("focus") == "track":
            if still or sub:
                raise EDLError(f"{where}: \"focus\": \"track\" (the crop follows the clip's face) is for a video clip of its own, "
                               "not a photo or an entry of a burst, split or grid")
        else:
            self.num(c, "focus", where, lo=0, hi=1)
        self.num(c, "focus_y", where, lo=0, hi=1)
        self.num(c, "punch", where, lo=0, hi=1)
        fr = c.get("freeze")
        if isinstance(fr, dict):
            if set(fr) - {"dur", "flash"} or not isinstance(fr.get("flash", False), bool):
                raise EDLError(f"{where}: freeze takes {{\"dur\": seconds, \"flash\": true}}")
            self.num(fr, "dur", where + ".freeze", lo=0, hi=60, need=True)
        elif fr is not None:
            self.num(c, "freeze", where, lo=0, hi=60)
        if c.get("ramp") is not None:
            r = c["ramp"]
            if "speed" in c:
                raise EDLError(f"{where}: give \"speed\" or \"ramp\", not both")
            ok = isinstance(r, list) and len(r) >= 1 and all(
                isinstance(x, list) and len(x) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                                                            and v == v and abs(v) != float("inf") for v in x)
                and x[1] > 0 and x[0] >= 0 for x in r)
            if not ok or any(r[i + 1][0] <= r[i][0] for i in range(len(r) - 1)):
                raise EDLError(f"{where}: ramp must be [[seconds_after_in, speed], ...] with rising times and speeds above 0")
            if any(not 0.05 <= x[1] <= 20 for x in r):
                raise EDLError(f"{where}: ramp speeds must be between 0.05 and 20 (got {json.dumps([x[1] for x in r])[:60]})")
        if not sub and float(c.get("nat", 0) or 0) > 0:        # said again when the sound is built; --check must say it too
            sp = float(c.get("speed", 1))
            if not p["audio"]:
                warn(f"nat: {os.path.basename(c['src'])} has no sound; {where} is silent")
            elif c.get("ramp") or c.get("reverse"):
                warn(f"nat: {where} has a ramp/reverse; its natural sound is left out")
            elif not 0.25 <= sp <= 4:
                warn(f"nat: {where} runs at {sp}x (outside 0.25x-4x); its natural sound is left out")
        if c.get("reverse") and c.get("out", c["in"]) - c["in"] > 6:
            raise EDLError(f"{where}: reverse holds the whole clip in memory; keep it under 6 s")
        if p["trc"] in ("arib-std-b67", "smpte2084") and not self._has_zscale():
            raise EDLError(f"{where}: {os.path.basename(c['src'])} is HDR ({p['trc']}) and this ffmpeg has no zscale "
                           "filter to convert it; refusing to pass it off as Rec.709")

    _zs = None

    def _has_zscale(self):
        if Render._zs is None:
            r = sp_run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True)
            Render._zs = " zscale " in r.stdout and " tonemap " in r.stdout
        return Render._zs

    def find_lut(self, rel):
        """Where a look's LUT is in the licensed pack ($JOE_LUTS: the pack root or any folder inside it), or None."""
        root = os.environ.get(STYLE["luts"]["dir_env"], "")
        if os.path.isabs(rel):
            return rel if os.path.isfile(rel) else None
        if not root or not os.path.isdir(root):
            return None
        cands = [os.path.join(root, rel), os.path.join(os.path.dirname(root.rstrip("/")), rel)]
        cands += [os.path.join(root, d, rel) for d in sorted(os.listdir(root))]
        return next((x for x in cands if os.path.isfile(x)), None)

    def used_looks(self):
        look0 = self.edl.get("look", "club")
        used = set()
        for c in self.edl["clips"]:
            if "src" in c:
                used.add(c.get("look") or look0)
            for k in ("burst", "split", "grid"):
                for s_ in c.get(k, []):
                    used.add(s_.get("look") or c.get("look") or look0)
        return used

    def validate(self):
        e = self.edl
        self.pack_keys()                                   # hook (packs): pack layers and sounds, before the checks
        self.check_keys(e, TOP_KEYS, "EDL", "top")
        self.check_pregrade(e, "EDL")
        if not isinstance(e.get("clips"), list) or not e["clips"]:
            raise EDLError("EDL has no clips (\"clips\" must be a list)")
        out = e.get("out")
        if not isinstance(out, str) or not out:
            raise EDLError("EDL needs \"out\": the file to write, e.g. \"film/name.mp4\"")
        if not os.path.isabs(out):                         # like every other path: beside the edit list, not the shell
            out = e["out"] = os.path.normpath(os.path.join(self.base, out))
        if os.path.isdir(out):
            raise EDLError(f"\"out\" is a folder ({out}); give a file name such as {os.path.join(out, 'film.mp4')}")
        if os.path.splitext(out)[1].lower() not in (".mp4", ".mov", ".m4v"):
            raise EDLError(f"\"out\" must end in .mp4, .mov or .m4v (got {os.path.basename(out)})")
        if e.get("format", "native") not in ("native", "wide", "reel"):
            raise EDLError("format must be native, wide or reel")
        if not isinstance(e.get("looks", {}), dict) or not all(isinstance(v, dict) for v in e.get("looks", {}).values()):
            raise EDLError("looks must be {\"<look>\": {\"strength\": 0.4, ...}}")
        for name, g in (e.get("looks") or {}).items():
            if name not in STYLE["looks"]:
                raise EDLError(f"looks: unknown look \"{name}\". Allowed: {', '.join(STYLE['looks'])}")
            self.check_keys(g, LOOK_KEYS, f"looks.{name}", "look")
            if isinstance(g.get("halation"), dict):
                self.check_keys(g["halation"], HALATION_KEYS, f"looks.{name}.halation", "halation")
        for name, g in self.looks.items():
            if g:
                self.num(g, "strength", f"looks.{name}", lo=0, hi=1)
                self.num(g, "saturation", f"looks.{name}", lo=0, hi=3)
                self.num(g, "face_target", f"looks.{name}", lo=1, hi=255)
                self.num(g, "sharpen", f"looks.{name}", lo=0, hi=3)
                self.num(g, "grain", f"looks.{name}", lo=0, hi=6)
                self.num(g, "vignette", f"looks.{name}", lo=0, hi=1.2)
                if g.get("halation") is not None:
                    if not isinstance(g["halation"], dict):
                        raise EDLError(f"looks.{name}.halation must be {{\"threshold\": 0.55, \"opacity\": 0.4}} (opacity 0 = off)")
                    self.num(g["halation"], "opacity", f"looks.{name}.halation", lo=0, hi=1)
                    self.num(g["halation"], "threshold", f"looks.{name}.halation", lo=0.05, hi=0.95)
        if not isinstance(e.get("look", "club"), str) or e.get("look", "club") not in self.looks:
            raise EDLError(f"unknown look \"{e['look']}\". Allowed: {', '.join(self.looks)}")
        if "fps" in e:
            try:
                if isinstance(e["fps"], bool):
                    raise ValueError
                f = Fraction(str(e["fps"]))
            except (ValueError, ZeroDivisionError):
                raise EDLError(f"fps must be a number or a fraction such as \"30000/1001\" (got {json.dumps(e['fps'])})")
            if not 1 <= f <= 60:
                raise EDLError(f"fps must be between 1 and 60 (got {e['fps']})")
        if "size" in e:
            sz = e["size"]
            if not (isinstance(sz, list) and len(sz) == 2 and all(isinstance(v, int) and not isinstance(v, bool) for v in sz)
                    and all(16 <= v <= 8192 and v % 2 == 0 for v in sz)):
                raise EDLError(f"size must be [width, height] in even whole pixels, 16 to 8192 (got {json.dumps(sz)})")
        self.num(e, "lufs", "EDL", lo=-40, hi=-5)
        bt = e.get("beat")
        if isinstance(bt, dict):
            if set(bt) - {"period", "offset"}:
                raise EDLError("beat must be a period in seconds or {\"period\": s, \"offset\": s}")
            self.num(bt, "period", "beat", above=0, need=True)
            self.num(bt, "offset", "beat")
        elif bt is not None:
            self.num(e, "beat", "EDL", above=0)
        dl = e.get("deliver", ["master"])
        if not isinstance(dl, list) or not dl:
            raise EDLError("deliver must be a list such as [\"master\", \"instagram\"]")
        for d in dl:
            if not isinstance(d, str) or d not in STYLE["delivery"]["presets"]:
                raise EDLError(f"unknown deliver preset {json.dumps(d)[:40]}. Allowed: {', '.join(STYLE['delivery']['presets'])}")
        for i, c in enumerate(e["clips"]):
            w = f"clips[{i}]"
            if not isinstance(c, dict):
                raise EDLError(f"{w}: must be an object")
            if "black" in c or "bars" in c:
                self.check_keys(c, {"black", "bars", "signoff", "signoff_in", "signoff_out", "signoff_clip"}, w, "card")
                self.num(c, "black" if "black" in c else "bars", w, above=0, hi=60, need=True)
                if c.get("signoff") is not None and not isinstance(c["signoff"], (str, bool)):
                    raise EDLError(f"{w}: signoff must be the text to show")
                if any(k in c for k in ("signoff_in", "signoff_out", "signoff_clip")) and not c.get("signoff"):
                    raise EDLError(f"{w}: \"signoff_in\", \"signoff_out\" and \"signoff_clip\" belong to a sign-off card: "
                                   "add \"signoff\": \"JOE SAW THIS\"")
                if c.get("signoff_in", "auto") not in ("auto", "pop", "fade"):
                    raise EDLError(f"{w}: signoff_in must be \"auto\", \"pop\" or \"fade\"")
                self.num(c, "signoff_out", w, lo=0, hi=2)
                if c.get("signoff"):
                    self.check_signoff_clip(c.get("signoff_clip", e.get("signoff_clip")), w)
            elif "burst" in c:
                self.check_keys(c, {"burst", "frames", "at", "flash", "look"}, w, "burst")
                if not isinstance(c["burst"], list) or not c["burst"]:
                    raise EDLError(f"{w}: burst must be a list of clips")
                fr = c.get("frames", 3)
                if isinstance(fr, bool) or not isinstance(fr, int) or fr < 1:
                    raise EDLError(f"{w}: burst \"frames\" must be a whole number, 1 or more")
                self.num(c, "at", w, lo=0)
                if not isinstance(c.get("flash", False), bool):
                    raise EDLError(f"{w}: burst \"flash\" must be true or false")
                if c.get("look") is not None and (not isinstance(c["look"], str) or c["look"] not in self.looks):
                    raise EDLError(f"{w}: unknown look {json.dumps(c['look'])[:40]}. Allowed: {', '.join(self.looks)}")
                for j, s in enumerate(c["burst"]):
                    self.check_clip(s, f"{w}.burst[{j}]", sub=True)
            elif "split" in c or "grid" in c:
                kind = "split" if "split" in c else "grid"
                self.check_keys(c, {kind, "dur", "stagger", "look"} | ({"bleed"} if kind == "split" else set()), w, "panel")
                if not isinstance(c.get("bleed", False), bool):
                    raise EDLError(f"{w}: split \"bleed\" must be true or false")
                if not isinstance(c[kind], list):
                    raise EDLError(f"{w}: {kind} must be a list of clips")
                self.num(c, "dur", w, above=0, need=True)
                st = self.num(c, "stagger", w, lo=0, default=0)
                if kind == "grid" and len(c["grid"]) != 4:
                    raise EDLError(f"{w}: grid takes exactly four clips")
                if kind == "split" and not 2 <= len(c["split"]) <= 4:
                    raise EDLError(f"{w}: split takes two to four clips")
                if c.get("look") is not None and (not isinstance(c["look"], str) or c["look"] not in self.looks):
                    raise EDLError(f"{w}: unknown look {json.dumps(c['look'])[:40]}. Allowed: {', '.join(self.looks)}")
                n = len(c[kind])
                if st * (n - 1) >= c["dur"]:
                    raise EDLError(f"{w}: with \"stagger\": {st} the last of {n} cells would appear at {st * (n - 1):.2f}s, "
                                   f"after the {kind} ends ({c['dur']}s). Lower the stagger or lengthen \"dur\"")
                if st and st * (n - 1) > c["dur"] * 0.6:
                    warn(f"{w}: the last cell appears at {st * (n - 1):.2f}s of a {c['dur']}s {kind}: all {n} cells are "
                         f"on screen together for only {c['dur'] - st * (n - 1):.2f}s")
                for j, s in enumerate(c[kind]):
                    self.check_clip(s, f"{w}.{kind}[{j}]", sub=True)
            else:
                self.check_clip(c, w)
        m = e.get("music")
        if m is not None:
            if not isinstance(m, dict):
                raise EDLError("music must be an object: {\"src\": \"track.mp3\", ...}")
            self.check_keys(m, {"src", "start", "at", "gain", "fade_in", "fade_out", "duck", "sfx_duck", "mute",
                                "filter_until", "filter_hz", "tape_stop", "guide"}, "music", "music")
            if not isinstance(m.get("src"), str):
                raise EDLError("music: needs \"src\" (the track file)")
            for k_ in ("start", "fade_in", "fade_out"):
                self.num(m, k_, "music", lo=0)
            self.num(m, "gain", "music", lo=0, hi=8)
            for k_ in ("at", "duck", "filter_until"):
                self.num(m, k_, "music")
            self.num(m, "filter_hz", "music", lo=200, hi=4000)
            if not isinstance(m.get("sfx_duck", True), bool):
                raise EDLError("music: sfx_duck must be true or false")
            if not isinstance(m.get("guide", False), bool):
                raise EDLError("music: guide must be true or false")
            if m.get("guide"):
                warn("music.guide: the track is a timing guide and is LEFT OUT of the film's sound (speech, venue sound "
                     "and effects stay, levelled on their own to the film's \"lufs\"). The result is a picture lock, "
                     "not a finished film. Check the file with qc.py --guide")
            mu = m.get("mute", [])
            if not isinstance(mu, list) or not all(
                    isinstance(x, list) and len(x) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in x)
                    and x[0] < x[1] for x in mu):
                raise EDLError("music: mute must be a list of [from, to] pairs in seconds, e.g. [[13.9, 14.0]]")
            ts = m.get("tape_stop")
            if ts is not None:
                if not isinstance(ts, dict) or set(ts) - {"at", "dur", "resume"}:
                    raise EDLError("music: tape_stop must be {\"at\": t, \"dur\": 0.6, \"resume\": t2} with resume after the stop")
                self.num(ts, "at", "music.tape_stop", lo=0, need=True)
                self.num(ts, "dur", "music.tape_stop", above=0)
                self.num(ts, "resume", "music.tape_stop")
                if ts.get("resume", ts["at"] + 1e9) < ts["at"] + ts.get("dur", 0.6):
                    raise EDLError("music: tape_stop must be {\"at\": t, \"dur\": 0.6, \"resume\": t2} with resume after the stop")
            m["src"] = self.path(m["src"])
            pm = probe(m["src"])
            if not pm["audio"]:
                raise EDLError(f"music: {m['src']} has no audio")
            if float(m.get("start", 0)) >= pm["dur"] > 0:
                raise EDLError(f"music: start={m['start']} is past the end of the track ({pm['dur']:.2f}s)")
        if not isinstance(e.get("sfx", []), list):
            raise EDLError("sfx must be a list")
        for i, x in enumerate(e.get("sfx", [])):
            if not isinstance(x, dict):
                raise EDLError(f"sfx[{i}]: must be an object")
            self.check_keys(x, {"src", "at", "gain"}, f"sfx[{i}]", "sfx")
            if not isinstance(x.get("src"), str):
                raise EDLError(f"sfx[{i}]: needs \"src\" (the sound file)")
            self.num(x, "at", f"sfx[{i}]", need=True)
            self.num(x, "gain", f"sfx[{i}]", lo=0, hi=8)
            x["src"] = self.path(x["src"])
            if not probe(x["src"])["audio"]:
                raise EDLError(f"sfx[{i}]: {x['src']} has no audio")
            if x["at"] < 0:
                raise EDLError(f"sfx[{i}]: \"at\" is before the start of the film")
        if not isinstance(e.get("titles", []), list):
            raise EDLError("titles must be a list")
        for i, t in enumerate(e.get("titles", [])):
            w = f"titles[{i}]"
            if not isinstance(t, dict):
                raise EDLError(f"{w}: must be an object")
            self.check_keys(t, {"text", "start", "end", "pos", "y", "anim", "size", "color", "sub", "inset"}, w, "title")
            self.num(t, "y", w, lo=0.04, hi=0.96)
            self.num(t, "inset", w, lo=0, hi=0.3)
            if not isinstance(t.get("text"), (str, int, float)) or isinstance(t.get("text"), bool) or not str(t["text"]).strip():
                raise EDLError(f"{w}: needs \"text\"")
            if t.get("pos", "center") not in ("left", "right", "center", "sub"):
                raise EDLError(f"{w}: pos must be left, right, center or sub")
            if not isinstance(t.get("anim", "fade"), str) or t.get("anim", "fade") not in ANIMS:
                raise EDLError(f"{w}: unknown anim {json.dumps(t['anim'])[:40]}. Allowed: {', '.join(sorted(ANIMS))}")
            self.num(t, "start", w, lo=0, need=True)
            self.num(t, "end", w, need=True)
            self.num(t, "size", w, above=0, hi=6)
            self.colour(t, w)
            if t.get("sub") is not None and not isinstance(t["sub"], str):
                raise EDLError(f"{w}: sub must be text")
            if t["end"] <= t["start"]:
                raise EDLError(f"{w}: end must be after start")
        cap = e.get("captions")
        if cap:
            if not isinstance(cap, dict):
                raise EDLError("captions must be an object: {\"words\": {\"clip.mov\": \"clip.words.json\"}}")
            self.check_keys(cap, {"words", "max_words", "color", "size", "y"}, "captions", "captions")
            if not isinstance(cap.get("words") or {}, dict):
                raise EDLError("captions: words must be {\"<source file>\": \"<word timings json>\"}")
            mw = cap.get("max_words", 3)
            if isinstance(mw, bool) or not isinstance(mw, int) or mw < 1:
                raise EDLError("captions: max_words must be a whole number, 1 or more")
            self.num(cap, "size", "captions", above=0, hi=6)
            self.num(cap, "y", "captions", lo=0, hi=1)
            self.colour(cap, "captions")
            srcs = {os.path.abspath(c["src"]) for c in e["clips"] if "src" in c}
            for s, wj in (cap.get("words") or {}).items():
                if not isinstance(wj, str) or not os.path.isfile(self.path(wj)):
                    raise EDLError(f"captions: word file not found: {wj}")
                if os.path.abspath(self.path(s)) not in srcs:
                    warn(f"captions: no clip uses \"{s}\"; its words are never drawn (the key must be a clip's \"src\")")
                try:
                    wjson = json.load(open(self.path(wj)))
                except ValueError as ex:
                    raise EDLError(f"captions: {wj} is not JSON ({ex})")
                sys.path.insert(0, HERE)
                import captions as cp
                try:
                    if not cp.load_words(wjson):
                        warn(f"captions: {wj} holds no words; nothing will be drawn for \"{s}\"")
                except (KeyError, TypeError, ValueError, AttributeError) as ex:
                    raise EDLError(f"captions: {wj} is not a word-timing file ({ex}). See captions.py -h for the "
                                   "three shapes it reads")
                if not any("src" in c and os.path.abspath(c["src"]) == os.path.abspath(self.path(s))
                           and float(c.get("nat", 0) or 0) > 0 and not c.get("ramp") and not c.get("reverse")
                           for c in e["clips"]) and os.path.abspath(self.path(s)) in srcs:
                    warn(f"captions: no clip of \"{s}\" has nat above 0 (and no ramp or reverse), so it gets no "
                         "captions: captions follow the clip's own sound")
                burned = [f"clips[{i}]" for i, c in enumerate(e["clips"]) if isinstance(c, dict) and c.get("subs_in_picture")
                          and "src" in c and os.path.abspath(c["src"]) == os.path.abspath(self.path(s))]
                if burned:
                    warn(f"captions: {', '.join(burned)} has \"subs_in_picture\": true, so no captions are drawn on it "
                         "(they would sit on top of the subtitles already in the picture)")
        if e.get("font") is not None and not isinstance(e["font"], str):
            raise EDLError("font must be a path to a .ttf or .otf file")
        if e.get("sfx_dir") is not None:
            if not isinstance(e["sfx_dir"], str):
                raise EDLError("sfx_dir must be a folder path")
            e["sfx_dir"] = self.path(e["sfx_dir"])
            if not os.path.isdir(e["sfx_dir"]):
                warn(f"sfx_dir is not a folder: {e['sfx_dir']} (looked in the working directory and beside the edit list)")
        for name in sorted(set(e.get("looks") or {}) - self.used_looks()):
            warn(f"looks.{name}: no clip uses the look \"{name}\", so this override changes nothing")
        font = (self.path(e["font"]) if e.get("font") else None) or next((f for f in FONT_DEFAULTS if os.path.exists(f)), None)
        if not font or not os.path.isfile(str(font)):
            raise EDLError(f"font not found: {font}")
        if open(font, "rb").read(4) not in (b"\x00\x01\x00\x00", b"OTTO", b"true", b"ttcf"):
            raise EDLError(f"font: {font} is not a TrueType/OpenType font file")
        self.font_src = font
        # every LUT the edit uses must be there: a film rendered without its look is not the film
        self.missing_luts = []
        for name in sorted(self.used_looks()):
            g = self.looks.get(name) or {}
            if g.get("lut") and float(g.get("strength", 0)) > 0 and not self.no_luts and not self.find_lut(g["lut"]):
                self.missing_luts.append(name)
                env = STYLE["luts"]["dir_env"]
                cur = os.environ.get(env)
                warn(f"LUT not found for look \"{name}\": \"{g['lut']}\". ${env} is "
                     + (f"\"{cur}\"" + ("" if os.path.isdir(cur) else ", which is not a folder") if cur else "not set")
                     + ": point it at the LUT pack (scripts/luts_fetch.sh). A full render stops here; --no-luts renders "
                       "without the LUTs, which is not the look and not a deliverable")
        if self.no_luts:
            warn("--no-luts: every look is rendered WITHOUT its LUT (black point, face exposure and saturation only); "
                 "not a deliverable")
        self.check_out_paths()
        # the three packages' own keys, after everything above has been read (so the edit list's shape is known)
        self.check_sound_keys()
        self.check_motion_keys()
        self.check_text_keys()

    def out_names(self):
        """Every file a render of this edit list may write: the film, its draft, one per delivery preset, and the
        unfinished copy of each (<name>.part<ext>) while it is being encoded."""
        out = self.edl["out"]
        stem, ext = os.path.splitext(out)
        ext = ext or ".mp4"
        names = [out, f"{stem}.draft{ext}"] + [f"{stem}.{ps}{ext}" for ps in STYLE["delivery"]["presets"] if ps != "master"]
        return names + [f"{os.path.splitext(n)[0]}.part{ext}" for n in names]

    def check_out_paths(self):
        """Refuse an "out" that is (or whose draft or preset file is) one of the files the edit reads: the encode
        would write over a source while reading it, and the source would be gone."""
        e = self.edl
        reads = []
        for c, _, w_ in self.src_clips_where():
            reads.append((c["src"], w_ + " \"src\""))
            if c.get("input_lut"):
                reads.append((c["input_lut"], w_ + " \"input_lut\""))
        if isinstance(e.get("music"), dict):
            reads.append((e["music"]["src"], "the music"))
        reads += [(x["src"], f"sfx[{i}]") for i, x in enumerate(e.get("sfx", []))]
        if isinstance(e.get("ambience"), dict) and isinstance(e["ambience"].get("src"), str):
            reads.append((self.path(e["ambience"]["src"]), "the ambience"))
        for i, c in enumerate(e["clips"]):                 # a second picture on a clip: another file the render reads
            io = c.get("inset") if isinstance(c, dict) else None
            if isinstance(io, dict) and isinstance(io.get("src"), str) and io["src"] != "self":
                reads.append((self.path(io["src"]), f"clips[{i}] \"inset\""))
        for k_, v_ in ((e.get("captions") or {}).get("words") or {}).items():
            reads += [(self.path(v_), "a captions word file"), (self.path(k_), "a captions source")]
        reads.append((self.font_src, "the font"))
        tags = [e.get("signoff_clip")] + [c.get("signoff_clip") for c in e["clips"] if isinstance(c, dict)]
        for t_ in tags:
            t_ = t_.get("src") if isinstance(t_, dict) else t_
            if isinstance(t_, str):
                reads.append((self.path(t_), "the sign-off clip"))
        real = {}
        for path_, what in reads:
            real.setdefault(os.path.realpath(path_), what)
        for n in self.out_names():
            hit = real.get(os.path.realpath(n))
            if hit:
                is_out = os.path.realpath(n) == os.path.realpath(e["out"])
                raise EDLError(f"\"out\" ({e['out']}) " + ("is" if is_out else f"would also write {os.path.basename(n)}, which is")
                               + f" {hit} of this edit: the render would write over a file it reads. Give the film "
                               "another name")

    # Each helper below belongs to one package. It is called once at the end of validate(): self.edl is the edit
    # list, already checked for shape and for the keys that existed before. List a new key in the package's table
    # beside TOP_KEYS (so it is accepted where it is written), then check its value here: raise EDLError for a
    # value that cannot be rendered (name the item and the key, as self.num does), warn() for one that can be
    # rendered but is probably a mistake.
    def check_sound_keys(self):
        """Sound: keys listed in SOUND_KEYS."""
        e = self.edl
        m = e.get("music") if isinstance(e.get("music"), dict) else None
        if m:
            f = m.get("filter")
            if f is not None:
                shape = ("music: filter must be {\"until\": t} with optional \"type\" (\"band\", \"lp\" or \"hp\"), "
                         "\"from_hz\", \"to_hz\", \"open_s\", \"db\" and \"speech\"")
                if not isinstance(f, dict) or set(f) - {"type", "from_hz", "to_hz", "until", "open_s", "db", "speech"}:
                    raise EDLError(shape)
                if not isinstance(f.get("speech", False), bool):
                    raise EDLError("music.filter: speech must be true or false (true = a spoken line is part of the music "
                                   "file itself, so the setup keeps the band the words need)")
                if f.get("speech") and f.get("type", "band") != "band":
                    raise EDLError("music.filter: \"speech\": true belongs to the band filter (leave \"type\" out)")
                if f.get("type", "band") not in ("band", "lp", "hp"):
                    raise EDLError(shape + f" (got type {json.dumps(f.get('type'))[:30]})")
                self.num(f, "until", "music.filter", need=True)
                lo = self.num(f, "from_hz", "music.filter", lo=20, hi=8000)
                hi = self.num(f, "to_hz", "music.filter", lo=100, hi=20000)
                self.num(f, "open_s", "music.filter", lo=0, hi=10)
                self.num(f, "db", "music.filter", lo=-24, hi=0)
                if f.get("type", "band") == "band" and (lo or 250) >= (hi or (4000 if f.get("speech") else 1500)):
                    raise EDLError("music.filter: from_hz must be under to_hz (the band the setup keeps)")
                if f["until"] <= float(m.get("at", 0)):
                    warn(f"music.filter: \"until\" ({f['until']}) is not after the music starts; nothing is filtered")
                if m.get("filter_until") is not None:
                    warn("music: both \"filter\" and \"filter_until\" are set; \"filter\" is used")
            for i_, h in enumerate(self.holds(m, strict=True)):
                wh = "music.hold" + (f"[{i_}]" if isinstance(m.get("hold"), list) else "")
                shape = (wh + ": must be {\"from\": a, \"until\": b} with optional \"type\" (\"band\", \"lp\" or \"hp\"), "
                         "\"from_hz\", \"to_hz\", \"open_s\", \"close_s\" and \"db\"")
                if not isinstance(h, dict) or set(h) - {"type", "from_hz", "to_hz", "from", "until", "open_s", "close_s", "db"}:
                    raise EDLError(shape)
                if h.get("type", "band") not in ("band", "lp", "hp"):
                    raise EDLError(shape + f" (got type {json.dumps(h.get('type'))[:30]})")
                a_ = self.num(h, "from", wh, need=True, lo=0)
                b_ = self.num(h, "until", wh, need=True)
                lo = self.num(h, "from_hz", wh, lo=20, hi=8000)
                hi = self.num(h, "to_hz", wh, lo=100, hi=20000)
                self.num(h, "open_s", wh, lo=0, hi=10)
                self.num(h, "close_s", wh, lo=0, hi=5)
                self.num(h, "db", wh, lo=-24, hi=0)
                if b_ - a_ < 0.5:
                    raise EDLError(f"{wh}: \"until\" ({b_:g}) must be at least 0.5 s after \"from\" ({a_:g})")
                if h.get("type", "band") == "band" and (lo or 250) >= (hi or 1500):
                    raise EDLError(f"{wh}: from_hz must be under to_hz (the band the build keeps)")
                fu_ = (f or {}).get("until", m.get("filter_until")) if isinstance(f, dict) or f is None else None
                if fu_ is not None and a_ < float(fu_):
                    warn(f"{wh}: \"from\" ({a_:g}) is before the setup filter ends ({float(fu_):g}); the setup filter already holds that part")
                if b_ - a_ > 16:
                    warn(f"{wh}: the music is held back for {b_ - a_:.1f} s; a build is a few bars, and a film filtered that long sounds thin")
            for k_ in ("throw", "tape_stop_lp", "sfx_level"):
                if not isinstance(m.get(k_, False), bool):
                    raise EDLError(f"music: {k_} must be true or false")
            self.num(m, "tail", "music", above=0, hi=3)
            self.num(m, "duck_mid", "music", lo=0, hi=24)
            if m.get("throw") and not m.get("mute"):
                warn("music.throw: there is no \"mute\" span (a hole) to throw the reverb into; nothing is added")
            if m.get("tail") is not None and not m.get("throw"):
                warn("music.tail is only read with \"throw\": true")
            if m.get("tape_stop_lp") and not m.get("tape_stop"):
                warn("music.tape_stop_lp is only read with a \"tape_stop\"")
            for k_ in ("licence", "source", "credit"):
                if k_ in m and not isinstance(m[k_], str):
                    raise EDLError(f"music: {k_} must be text (where the track comes from and what it may be used for)")
        for i, c in enumerate(e.get("clips", [])):
            if isinstance(c, dict) and "duck_mid" in c:
                self.num(c, "duck_mid", f"clips[{i}]", lo=0, hi=24)
                if float(c.get("nat", 0) or 0) < 0.5:
                    warn(f"clips[{i}]: duck_mid is only read on a spoken clip (\"nat\" 0.5 or more)")
        nom = float(STYLE["sound"].get("sfx_gain_nominal", 0.7))
        for i, x in enumerate(e.get("sfx", [])):
            w = f"sfx[{i}]"
            s_in = self.num(x, "in", w, lo=0, default=0)
            self.num(x, "out", w, above=s_in)
            self.num(x, "fade_in", w, lo=0)
            self.num(x, "fade_out", w, lo=0)
            self.num(x, "pan", w, lo=-1, hi=1)
            if not isinstance(x.get("reverse", False), bool):
                raise EDLError(f"{w}: reverse must be true or false")
            d = probe(x["src"])["dur"]
            if d and s_in >= d:
                raise EDLError(f"{w}: in={s_in} is past the end of the sound ({d:.2f}s)")
            if m and m.get("sfx_level", STYLE["sound"].get("sfx_level", True)) and "gain" in x \
                    and not nom / 2.01 <= float(x["gain"]) <= nom * 2.01:
                warn(f"{w}: gain {x['gain']:g} is outside {nom / 2:g}-{nom * 2:g}. Under music an effect's level is set from the "
                     f"music and \"gain\" only trims it by up to 6 dB either way around {nom:g}; this one is held at the limit")
        ab = e.get("ambience")
        if ab is not None:
            if not isinstance(ab, dict) or not isinstance(ab.get("src"), str) or set(ab) - {"src", "in", "out", "gain", "at"} - META:
                raise EDLError("ambience must be {\"src\": \"room.wav\"} with optional \"in\", \"out\", \"gain\" and \"at\" "
                               "(a bed of venue sound under the whole film)")
            a_in = self.num(ab, "in", "ambience", lo=0, default=0)
            self.num(ab, "out", "ambience", above=a_in)
            self.num(ab, "gain", "ambience", lo=0, hi=4)
            self.num(ab, "at", "ambience", lo=0)
            ab["src"] = self.path(ab["src"])
            if not os.path.exists(ab["src"]):
                raise EDLError(f"ambience: {ab['src']} not found")
            pa = probe(ab["src"])
            if not pa["audio"]:
                raise EDLError(f"ambience: {ab['src']} has no audio")
            if a_in >= pa["dur"] > 0:
                raise EDLError(f"ambience: in={a_in} is past the end of the sound ({pa['dur']:.2f}s)")

    def check_motion_keys(self):
        """Motion and look: keys listed in MOTION_KEYS."""
        e = self.edl
        if e.get("shutter", "full") not in ("full", "sharp"):
            raise EDLError("shutter must be \"full\" (fast clips average the source frames inside each film frame: the "
                           "default) or \"sharp\" (they drop frames, as a short shutter would)")
        lb = e.get("letterbox")
        if lb is not None:
            if isinstance(lb, (int, float)) and not isinstance(lb, bool):
                lb = e["letterbox"] = {"ratio": lb}
            if not isinstance(lb, dict) or set(lb) - {"ratio", "open_at", "open_s"}:
                raise EDLError("letterbox takes {\"ratio\": 2.39, \"open_at\": seconds, \"open_s\": 0.4} (or the ratio alone)")
            self.num(lb, "ratio", "letterbox", lo=1.0, hi=4.0, need=True)
            self.num(lb, "open_at", "letterbox", lo=0)
            self.num(lb, "open_s", "letterbox", lo=0, hi=5)

        def one(c, where):
            if not isinstance(c, dict) or "src" not in c:
                return
            if c.get("shutter") not in (None, "full", "sharp"):
                raise EDLError(f"{where}: shutter must be \"full\" or \"sharp\"")
            if c.get("stabilise") not in (None, False, "light"):
                raise EDLError(f"{where}: stabilise can only be \"light\" (a small two-pass correction of hand shake)")
            if c.get("stabilise") and (probe(c["src"]).get("still") or c.get("reverse")):
                raise EDLError(f"{where}: \"stabilise\" is for a video clip played forwards")
            ins = c.get("inset")
            if ins is not None:
                if not isinstance(ins, dict) or set(ins) - {"src", "in", "speed", "scale", "border", "color", "at", "pop", "look", "focus", "focus_y", "fit"} - META:
                    raise EDLError(f"{where}: inset takes {{\"src\": file or \"self\", \"in\", \"speed\", \"scale\": 0.38, \"border\": 4, "
                                   "\"color\": \"#FFFFFF\", \"at\": [x, y], \"pop\": true, \"look\", \"focus\", \"focus_y\"}}")
                if ins.get("src", "self") != "self":
                    if not isinstance(ins["src"], str):
                        raise EDLError(f"{where}.inset: \"src\" must be a file path or \"self\"")
                    ins["src"] = self.path(ins["src"])
                    pi = probe(ins["src"])
                    if not pi["video"]:
                        raise EDLError(f"{where}.inset: {ins['src']} has no video")
                    if "in" not in ins and not pi.get("still"):
                        raise EDLError(f"{where}.inset: needs \"in\" (seconds in {os.path.basename(ins['src'])})")
                self.num(ins, "in", f"{where}.inset", lo=0)
                self.num(ins, "speed", f"{where}.inset", lo=0.05, hi=20)
                self.num(ins, "scale", f"{where}.inset", lo=0.15, hi=0.8)
                self.num(ins, "border", f"{where}.inset", lo=0, hi=40)
                if "color" in ins:
                    self.colour(ins, f"{where}.inset")
                at = ins.get("at")
                if at is not None and not (isinstance(at, list) and len(at) == 2 and all(
                        isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 for v in at)):
                    raise EDLError(f"{where}.inset: at must be [x, y], the inset's centre in 0..1 of the frame")
                if not isinstance(ins.get("pop", False), bool):
                    raise EDLError(f"{where}.inset: pop must be true or false")
                if ins.get("look") is not None and ins["look"] not in self.looks:
                    raise EDLError(f"{where}.inset: unknown look \"{ins['look']}\"")
                if probe(c["src"]).get("still") or c.get("trans"):
                    raise EDLError(f"{where}: \"inset\" goes on a plain video clip (not a photo, not a clip with \"trans\")")
        for i, c in enumerate(e.get("clips", [])):
            if not isinstance(c, dict):
                continue
            one(c, f"clips[{i}]")
            for kind in ("burst", "split", "grid"):
                for k, s_ in enumerate(c.get(kind) or []):
                    one(s_, f"clips[{i}].{kind}[{k}]")

    def motion_plan(self):
        """Called by run() once the timeline stands (--check and the render): what the transitions' handles show, and
        what the accumulated shutter does. Sets hold_lead / hold_tail on a clip whose handle would cross a cut."""
        if getattr(self, "mode", None) not in ("check", "render"):
            return
        notes = self.slow_notes
        fps = self.fpsf
        self.letterbox_bar()                               # its warnings, at --check as well
        for it in self.items:
            if it["kind"] == "clip" and not it.get("burst") and isinstance(it["c"].get("inset"), dict):
                self.inset_rect(it["c"], self.w, self.h)
        for g in self.groups:
            if len(g) < 2:
                continue
            ks = self.trans_ks(g)
            for j in range(1, len(g)):
                A, B, k = g[j - 1], g[j], ks[j - 1]
                ca, cb = A["c"], B["c"]
                said = []
                for side, x, c in (("tail", A, ca), ("lead", B, cb)):
                    p = probe(c["src"])
                    if p.get("still") or c.get("reverse"):
                        continue
                    name = os.path.basename(c["src"])
                    sp = self.ramp_points(c)[-1 if side == "tail" else 0][1]
                    h = k / fps * sp
                    if side == "tail":
                        a_, b_ = c["out"], c["out"] + h
                        t = self.cut_between(c["src"], a_ - 1.5 / float(p["fps"]), b_)
                        short = b_ > p["vdur"] + 0.5 / fps
                    else:
                        a_, b_ = c["in"] - h, c["in"]
                        t = self.cut_between(c["src"], a_, b_ + 1.5 / float(p["fps"]))
                        short = a_ < -0.5 / fps
                    if t is not None:
                        x["hold_" + side] = True
                        warn(f"transition: clips[{x['idx']}] {name}: the {cb['trans']} would show {h:.2f} s "
                             + ("past its \"out\"" if side == "tail" else "before its \"in\"")
                             + f" ({a_:.2f}-{b_:.2f} s), and the source cuts or flashes at {t:.2f} s there: a shot the edit did not "
                             f"choose. Its {'last' if side == 'tail' else 'first'} chosen frame is held through the transition instead. "
                             + (f"Set \"out\" to {t - h:.2f} or earlier" if side == "tail" else f"Set \"in\" to {t + h:.2f} or later")
                             + " to keep the picture moving")
                    elif short:
                        said.append(f"clips[{x['idx']}] {name} has no more source {'after its out' if side == 'tail' else 'before its in'}: "
                                    f"its {'last' if side == 'tail' else 'first'} frame is held")
                    else:
                        said.append(f"clips[{x['idx']}] {name} " + (f"runs on to {b_:.2f} s ({h:.2f} s past its out)" if side == "tail"
                                                                      else f"starts at {a_:.2f} s ({h:.2f} s before its in)"))
                if said:
                    notes.append(f"transition: {cb['trans']} into clips[{B['idx']}] over {2 * k} frames uses source outside the "
                                 "chosen in/out (handles): " + "; ".join(said))
        for it in self.items:                              # a face that walks out of a narrow crop
            c = it["c"]
            if it["kind"] != "clip" or it.get("burst") or "src" not in c or probe(c["src"]).get("still") \
                    or not isinstance(c.get("face"), list) or c.get("focus") is not None or c.get("fit", "cover") != "cover":
                continue
            p = probe(c["src"])
            sw = p["w"] * max(self.w / p["w"], self.h / p["h"])
            times = self.frame_times(c, 0, it["nf"], 0)
            if sw < self.w * 1.25 or not times or it["nf"] < fps:
                continue
            tr = [f_ for f_ in self.clip_faces(c) if f_.get("track") and f_["role"] == "face"]
            if tr:
                cx = [(lambda b: (b[0] + b[2]) / 2)(self.face_at(tr[0], t)) for t in times[::max(int(fps / 5), 1)]]
                if (max(cx) - min(cx)) * sw > 0.35 * self.w:
                    warn(f"focus: clips[{it['idx']}] {os.path.basename(c['src'])}: the face travels {(max(cx) - min(cx)) * sw / self.w * 100:.0f}% "
                         f"of the frame's width during the clip and the crop stands still (the film shows {self.w / sw * 100:.0f}% of "
                         "the picture's width): it walks towards or out of the edge. \"focus\": \"track\" makes the crop follow it")
        half, full = [], 0.0
        for it in self.items:
            c = it["c"]
            subs = [c] if it["kind"] == "clip" else list(c.get(it["kind"]) or []) if it["kind"] in ("split", "grid") else []
            for s_ in subs:
                if "src" not in s_ or probe(s_["src"]).get("still"):
                    continue
                if it["kind"] == "clip" and not it.get("burst"):
                    self.shutter_k(s_, say=lambda text, i=it["idx"], n_=os.path.basename(s_["src"]): notes.append(f"shutter: clips[{i}] {n_} {text}"))
                pf = float(probe(s_["src"])["fps"])
                if not s_.get("ramp") and abs(pf - fps) < 0.01 and abs(float(s_.get("speed", 1)) - 0.5) < 0.01:
                    half.append(it)
                elif not s_.get("ramp") and abs(pf - fps) < 0.01 and float(s_.get("speed", 1)) == 1:
                    full += it["nf"] / fps
        if half and fps > 47 and "fps" not in self.edl:
            hs = sum(x["nf"] for x in half) / fps
            lo = f"{fps / 2:g}"
            notes.append(
                f"cadence: {len(half)} half-speed shot(s) ({hs:.1f} s) in a {fps:g} fps film, two ways to play them. "
                f"(a) As it is, film at {fps:g}: the slowed shots show each frame twice (they move like {lo} fps footage), "
                f"the {full:.1f} s of full-speed footage keeps every frame. "
                f"(b) \"fps\": {lo}: the slowed shots show every frame once and the whole film has one cadence; each frame of "
                f"the full-speed shots is then the average of two source frames (open shutter: movement blurs instead of "
                f"stepping; \"shutter\": \"sharp\" drops every second frame instead). (a) suits a film that is mostly full "
                f"speed, (b) one that is mostly slowed; render a draft of each before choosing")


    def check_text_keys(self):
        """Type (titles and captions): keys listed in TEXT_KEYS."""
        e = self.edl
        self._fcopy, self._fmeta, self._fcq, self._capplan = {}, {}, {}, None
        faces = self.type_conf()["faces"]

        def face(d, where):
            if "face" not in d:
                return
            v = d["face"]
            if not isinstance(v, str) or v not in faces:
                raise EDLError(f"{where}: unknown face {json.dumps(v)[:40]}. Allowed: {', '.join(sorted(faces))} "
                               "(or give a font file with the top-level \"font\")")
            if not os.path.isfile(self.face_src(v)):
                raise EDLError(f"{where}: the font for face \"{v}\" is missing from the skill ({self.face_src(v)})")
        face(e, "face")
        fm = e.get("film")                                 # what the film is called and when: read by deliver.py only
        if fm is not None:
            keys = {"title", "date", "year", "note", "role", "slug"}
            if not isinstance(fm, dict) or set(fm) - keys - META or not all(isinstance(v, str) and v.strip() for k, v in fm.items() if k in keys):
                raise EDLError("film must be {\"title\": \"Games Night\", \"date\": \"17.11\", \"year\": \"2026\"} with optional "
                               "\"note\" (one line about the night), \"role\" and \"slug\" (the file name on the site), each a "
                               "text: deliver.py names the delivery set and fills the site's film-list line from it")
            if "slug" in fm and not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", fm["slug"]):
                raise EDLError("film: \"slug\" is the file name on the site: lower-case letters, digits and hyphens (\"games-night\")")
        if e.get("face") and e.get("font"):
            warn("face: both \"face\" and \"font\" are given; titles are set in the face, and \"font\" is only used by "
                 "kinetic captions")
        for i, t in enumerate(e.get("titles") or []):
            face(t, f"titles[{i}]")
            if "exit" in t and not isinstance(t["exit"], bool):
                raise EDLError(f"titles[{i}]: \"exit\" must be true or false")
            if t.get("exit") and t.get("anim") not in KINETIC:
                warn(f"titles[{i}]: \"exit\" only works with the animated titles ({', '.join(KINETIC)}); this one fades out")
        cap = e.get("captions")
        if isinstance(cap, dict):
            if cap.get("style", "joe") not in ("joe", "kinetic") or not isinstance(cap.get("style", "joe"), str):
                raise EDLError(f"captions: unknown style {json.dumps(cap.get('style'))[:40]}. Allowed: joe (default: his "
                               "subtitle look, a sentence at a time), kinetic (a few words in capitals, the spoken one coloured)")
            fix = cap.get("fix", {})
            if not isinstance(fix, dict) or any(not isinstance(v, str) or not str(k).strip() for k, v in fix.items()):
                raise EDLError("captions: \"fix\" must be {\"<word as transcribed>\": \"<what to show>\"} (\"\" leaves the word out)")
            mc = cap.get("max_chars", 38)
            if isinstance(mc, bool) or not isinstance(mc, int) or not 12 <= mc <= 80:
                raise EDLError("captions: max_chars must be a whole number from 12 to 80 (default 38)")
            if cap.get("style", "joe") == "joe" and "max_words" in cap:
                warn("captions: \"max_words\" belongs to the kinetic style; the joe style sets a sentence at a time "
                     "(\"max_chars\" sets its line length)")
            if cap.get("style") == "kinetic" and "max_chars" in cap:
                warn("captions: \"max_chars\" belongs to the joe style; the kinetic style takes \"max_words\"")

    # ------------------------------------------------------------ format and timeline
    def all_src_clips(self):
        for c in self.edl["clips"]:
            if "src" in c:
                yield c, c["out"] - c["in"]
            for k in ("burst", "split", "grid"):
                for s in c.get(k, []):
                    yield s, float(c.get("dur", 0.1))

    def src_clips_where(self):
        """(clip, seconds, "clips[i]" or "clips[i].burst[j]") for every entry that reads a source."""
        for i, c in enumerate(self.edl["clips"]):
            if "src" in c:
                yield c, c["out"] - c["in"], f"clips[{i}]"
            for k in ("burst", "split", "grid"):
                for j, s in enumerate(c.get(k, [])):
                    yield s, float(c.get("dur", 0.1)), f"clips[{i}].{k}[{j}]"

    def choose_format(self):
        e = self.edl
        fmt = STYLE["delivery"][e.get("format", "native")]
        secs_fps, secs_dim, vid_dim = {}, {}, {}
        for c, d in self.all_src_clips():
            p = probe(c["src"])
            f = p["fps"]
            while f > 60:
                f /= 2
            if not p.get("still"):
                secs_fps[f] = secs_fps.get(f, 0) + d
            secs_dim[(p["w"], p["h"])] = secs_dim.get((p["w"], p["h"]), 0) + d
            if not p.get("still"):
                vid_dim[(p["w"], p["h"])] = vid_dim.get((p["w"], p["h"]), 0) + d
        secs_dim = vid_dim or secs_dim                  # with any video in the edit, the video sets the film's shape
        if "fps" in e:
            fps = snap_fps(Fraction(str(e["fps"])))
        elif isinstance(fmt.get("fps"), (int, float)):
            fps = Fraction(fmt["fps"])
        elif secs_fps:
            fps = max(secs_fps, key=lambda k: (secs_fps[k], k))
            if fps not in COMMON_FPS:                      # 20.886, 33.4: no player or platform expects such a rate
                near = common_fps(fps)
                k_ = float(near) / float(fps)
                warn(f"frame rate: the footage reads as {float(fps):.3f} fps, which is not a rate films are played at; "
                     f"the film runs at {float(near):g} fps"
                     + (f" (every picture held for {round(k_)} frames)" if abs(k_ - round(k_)) < 0.01 else
                        " (the nearest: pictures are held for an uneven number of frames)")
                     + ". Set \"fps\" to choose another")
                fps = near
        else:
            fps = Fraction(PHOTO_FPS)
            if any(probe(c["src"]).get("still") for c, _ in self.all_src_clips()):
                self.photo_note = (f"photo film: no video in the edit, so it runs at {PHOTO_FPS} fps (the rate of Joe's "
                                   "Sony video, so photos and footage cut together unconverted). Set \"fps\": 30 only "
                                   "if the film will sit among 30 fps material")
        if "size" in e:
            w, h = e["size"]
        elif "size" in fmt:
            w, h = fmt["size"]
        elif secs_dim:
            land = sum(d for (a, b), d in secs_dim.items() if a >= b)
            port = sum(d for (a, b), d in secs_dim.items() if a < b)
            pool = {k: d for k, d in secs_dim.items() if (k[0] >= k[1]) == (land >= port)}
            sw, sh = max(pool, key=lambda k: (pool[k], k[0] * k[1]))
            short = min(max(min(sw, sh), fmt["min_height"]), fmt["max_height"])
            k = short / min(sw, sh)
            w, h = int(round(sw * k / 2)) * 2, int(round(sh * k / 2)) * 2
        else:
            w, h = 1920, 1080
        if self.draft:
            w, h = int(w / 4) * 2, int(h / 4) * 2
        self.w, self.h, self.fps = int(w), int(h), fps
        self.fpsf = float(fps)
        self.fps_s = f"{fps.numerator}/{fps.denominator}" if fps.denominator != 1 else str(fps.numerator)
        notes = {}
        self.slow_notes = []

        def note(kind, name, text, where):
            notes.setdefault((kind, name, text), []).append(where)

        for c, d, where in self.src_clips_where():
            p = probe(c["src"])
            name = os.path.basename(c["src"])
            if p.get("still"):                             # framing, resolution and frame rate are the move's business
                continue
            if p.get("vfr"):
                note("variable frame rate", name,
                     f"averages {p['avg_fps']:.1f} pictures a second against a nominal {float(p['fps']):g} (a phone drops "
                     "frames in low light, or the file joins two rates). It is read as "
                     f"{float(p['fps']):g} fps and laid onto the film's frames by time: where pictures are missing one "
                     "is held for two frames or more (a stutter on movement; no setting puts back what was not "
                     "recorded). Sound stays in step. Look at the shot before building on it", where)
            if p.get("interlaced"):
                note("interlaced", name,
                     f"is interlaced ({float(p['frame_fps']):g} frames of two fields, {p['interlaced']}): each frame is split "
                     f"into its two pictures (bwdif), so it is read as {float(p['fps']):g} pictures a second, each with "
                     "half the vertical detail. Not checked on camera footage: look at a frame with movement for "
                     "comb lines", where)
            if c.get("fit") != "pillar" and min(p["w"], p["h"]) * 1.02 < min(self.w, self.h) and not self.draft:
                warn(f"upscaled: {name} is {p['w']}x{p['h']}, smaller than the {self.w}x{self.h} film")
            ratio = p["fps"] / fps
            slow = min([float(c.get("speed", 1))] + [x[1] for x in c.get("ramp", [])])
            eff = float(ratio) * float(c.get("speed", 1)) if not c.get("ramp") else None
            conformed = eff is not None and abs(eff - round(eff)) < 0.002 and round(eff) >= 1
            if ratio.denominator != 1 and (1 / ratio).denominator != 1 and c.get("fps_mode") != "blend" and not conformed:
                fix = ""
                if 1 < float(ratio) <= 1.34 and not c.get("ramp") and "speed" not in c:
                    fix = (f", or conform it: \"speed\": {float(1 / ratio):.4f} shows every frame once, "
                           f"{(1 - float(1 / ratio)) * 100:.0f}% slower (silent shots only)")
                note("frame rate", name,
                     f"is {float(p['fps']):.3f} fps in a {self.fpsf:.3f} fps film: frames are dropped/repeated unevenly "
                     "(slight judder on pans, sharp frames). \"fps_mode\": \"blend\" on those entries smooths movement "
                     f"but softens the picture{fix}", where)
            if slow < 1 and not c.get("ramp") and getattr(self, "mode", None) in ("check", "render"):
                cad = self.cadence(c)                      # is the high frame rate real?
                if cad and cad["kind"] != "real":
                    what = {"doubled": f"holds about {cad['real_fps']:.0f} different pictures a second (every picture twice): it is "
                                       f"not real {float(p['fps']):g} fps footage, and slowed to {slow}x each picture stands for "
                                       f"{float(p['fps']) / cad['real_fps'] / slow:.0f} frames (a stutter). Slow only footage shot "
                                       "at 50/60 fps or more",
                            "repeats": f"repeats some pictures (about {cad['real_fps']:.0f} different ones a second): footage of a "
                                       "lower frame rate inside this file; slowed, the repeats show as a judder",
                            "dropped": f"has a bigger step every {cad['period']} frames: it looks like {cad['real_fps']:.0f} fps "
                                       f"footage cut down to {float(p['fps']):g} (one frame in {cad['period'] + 1} missing). Slowed, "
                                       "that jump shows; the camera original would not have it"}[cad["kind"]]
                    warn(f"slow motion: {where} {name} {c['in']:.2f}-{c['out']:.2f} s {what}")
            if c.get("fps_mode") == "flow" and not c.get("ramp") and float(c.get("speed", 1)) >= 1:
                warn(f"slow motion: {where} has \"fps_mode\": \"flow\" at speed {float(c.get('speed', 1)):g}: in-between "
                     "frames are only made for a constant speed below 1, so it does nothing here. Take it off")
            if float(p["fps"]) * slow < self.fpsf * 0.99 and c.get("fps_mode") != "blend":
                shown = self.fpsf / max(float(p["fps"]) * slow, 1e-6)   # film frames per source frame
                even = abs(shown - round(shown)) < 0.01                 # every picture stands for the same time
                if slow < 1 and (float(p["fps"]) * slow >= 23.9 or c.get("fps_mode") == "flow"):
                    ft = None
                    if not c.get("ramp") and getattr(self, "mode", None) in ("check", "render") and "burst" not in where \
                            and "split" not in where and "grid" not in where:
                        ft = self.flow_test(c)
                    nums = (f"torn blocks {ft['torn']:.2f}%, worst frame {ft['worst']:.1f}%"
                            + (f", in the face box {ft['face']:.1f}%" if ft["face"] else "")
                            + f", {ft['gain_db']:+.1f} dB closer to the real frames than repeating them") if ft else ""
                    lower = f"{float(p['fps']) * slow:.0f}"
                    if c.get("fps_mode") == "flow":
                        if ft and ft["clean"]:
                            self.slow_notes.append(f"slow motion: {where} at {slow}x is rendered with optical-flow in-between frames, "
                                                   f"which measure clean on this clip ({nums}; limits 0.3% / 1% / 1%). Still look "
                                                   "at hands and faces in the rendered shot")
                        else:
                            made = self.fpsf / max(float(p["fps"]) * slow, 1e-6)
                            warn(f"slow motion: {where} asks for optical-flow in-between frames (\"fps_mode\": \"flow\") but "
                                 + (f"they do NOT measure clean on this clip ({nums}; limits 0.3% / 1% / 1%): hands and edges "
                                    "will tear" if ft else "the test could not be run on this clip, so they are UNTESTED")
                                 + (f". At {slow}x the interpolator has to make {made - 1:.1f} pictures for every real one "
                                    f"({float(p['fps']) * slow:.0f} real pictures a second), more than the test covers"
                                    if float(p["fps"]) * slow < 23.9 else "")
                                 + ". Take \"fps_mode\" off: "
                                 + (f"the shot then shows each frame {round(shown)} times, evenly, and the rest of the film "
                                    "keeps its frame rate" if even and float(p["fps"]) * slow >= 23.9 else
                                    "slow only to 0.5x of 50/60 fps footage, where every frame is shown twice, evenly"))
                    else:
                        if ft and ft["clean"]:
                            adv = (f"Best here: \"fps_mode\": \"flow\" on this clip. Optical-flow in-between frames measure clean on it "
                                   f"({nums}), so it plays smooth at {self.fpsf:g} fps. Or set the film's \"fps\" to {lower}")
                        elif even:
                            # Measured on a 50 fps film with one half-speed shot: each frame shown twice at 50 fps is
                            # on screen exactly as long as each frame shown once at 25 fps, so the slowed shot looks
                            # the same either way, while at 25 fps every full-speed shot loses half its frames (a pan
                            # stepped 10-21 px a frame instead of 4-14).
                            adv = (f"Best here: keep it as it is, in a film at the footage's {self.fpsf:g} fps. Each frame of this "
                                   f"shot is shown {round(shown)} times, evenly, which looks exactly like the same shot in a "
                                   f"{lower} fps film; a {lower} fps film would change nothing in this shot and take every "
                                   "second frame out of all the full-speed shots (measured: worse judder on every pan). "
                                   + (f"Optical flow is NOT clean on this clip ({nums}; limits 0.3% / 1% / 1%): do not "
                                      "interpolate it. " if ft else "")
                                   + "Say in the \"why\" that the shot moves like "
                                   f"{lower} fps footage. Only a film made mostly of slowed shots is better at \"fps\": {lower}")
                        elif ft:
                            adv = (f"Best here: change \"speed\" so every frame is shown a whole number of times (0.5 of 50/60 fps "
                                   f"footage); at {slow}x the frames repeat unevenly (a judder). Optical flow is NOT clean on this "
                                   f"clip ({nums}; limits 0.3% / 1% / 1%): do not interpolate it. A film at \"fps\": {lower} also "
                                   "plays this shot evenly, but it is for the whole film: every full-speed shot then loses "
                                   "frames. Weigh it against this one shot and tell Joe the film is not at the footage's rate")
                        else:
                            adv = ("Keep it if Joe accepts that (say so in the \"why\"), or set the film's \"fps\" to "
                                   f"{lower} so slowed clips play every frame once (that costs every full-speed shot frames)")
                        note("slow motion", name,
                             f"at {slow}x gives {float(p['fps']) * slow:.1f} source frames per second in a {self.fpsf:.3f} fps "
                             "film: every frame is shown more than once, so the shot moves like "
                             f"{float(p['fps']) * slow:.0f} fps footage ("
                             + ("even, not a stutter, but less smooth than the rest" if even else "and unevenly: a judder") + "). "
                             + adv, where)
                elif slow < 1:
                    note("slow motion", name,
                         f"at {slow}x gives {float(p['fps']) * slow:.1f} source frames per second in a {self.fpsf:.3f} fps "
                         "film; frames repeat (stutter). Slow only 50/60 fps footage", where)
                elif ratio.denominator == 1 or (1 / ratio).denominator == 1:
                    note("frame rate", name, f"is {float(p['fps']):.3f} fps in a {self.fpsf:.3f} fps film; each frame is "
                         "shown more than once (no smoother than the source)", where)
            if p["trc"] in ("arib-std-b67", "smpte2084"):
                warn(f"HDR: {name} is {'HLG' if p['trc'] == 'arib-std-b67' else 'PQ'}; converted to Rec.709 (HDR white -> SDR "
                     "white, brighter highlights rolled off). Tuned on a test chart, not on camera footage: check a frame"
                     + ("" if p["trc"] == "arib-std-b67" else "; PQ is untested"))
            if c.get("log"):
                warn(f"log: {name} converted with the built-in S-Log3 curve (derived from Sony's formulas, not "
                     "checked against camera footage; compare a frame with Sony's own LUT)")
        for (kind, name, text), wh in notes.items():
            warn(f"{kind}: {name} {text}. In: {', '.join(wh[:10])}" + (f" and {len(wh) - 10} more" if len(wh) > 10 else ""))
        # Two close rates in one film (50 and 60, 25 and 30): at the higher rate the slower footage repeats a frame
        # every few frames, and no clip setting fixes that. Running the film at the LOWER rate lets the faster
        # footage be conformed (every frame shown once), so say which way round is clean.
        rates = sorted(secs_fps)
        if len(rates) == 2 and 1 < float(rates[1] / rates[0]) <= 1.34 and (rates[1] / rates[0]).denominator != 1:
            lo_r, hi_r = rates
            k = float(lo_r / hi_r)
            lo_s = f"{float(lo_r):g}"
            talk = [w_ for c, d, w_ in self.src_clips_where() if probe(c["src"])["fps"] == hi_r and float(c.get("nat", 0) or 0) > 0
                    and not probe(c["src"]).get("still")]
            todo = [w_ for c, d, w_ in self.src_clips_where() if probe(c["src"])["fps"] == hi_r and "speed" not in c
                    and not probe(c["src"]).get("still")
                    and not c.get("ramp") and c.get("fps_mode") != "blend" and float(c.get("nat", 0) or 0) <= 0]
            if fps == hi_r:
                warn(f"mixed frame rates: {secs_fps[hi_r]:.1f} s of {float(hi_r):g} fps and {secs_fps[lo_r]:.1f} s of {lo_s} fps "
                     f"footage, film at {float(hi_r):g}: every {lo_s} fps shot repeats one frame in {round(1 / (1 - k))} "
                     f"(judder), and no clip setting removes it. Cleaner: set the film's \"fps\": {lo_s} and give the silent "
                     f"{float(hi_r):g} fps clips \"speed\": {k:.4f}. They then show every frame once, {(1 - k) * 100:.0f}% "
                     f"slower, and use less source: set each one's \"out\" to in + (seconds on screen x {k:.4f}), or the "
                     f"film gets longer. A clip with \"nat\" (speech) cannot be slowed: it keeps dropping frames, or takes "
                     "\"fps_mode\": \"blend\". Decide before the full render")
            elif fps == lo_r and todo:
                warn(f"mixed frame rates: film at {lo_s} fps; {len(todo)} silent {float(hi_r):g} fps clip(s) drop one frame in "
                     f"{round(1 / (1 - k)) + 1} ({', '.join(todo[:8])}{' ...' if len(todo) > 8 else ''}). \"speed\": {k:.4f} on "
                     f"them shows every frame once, {(1 - k) * 100:.0f}% slower; set \"out\" to in + (seconds on screen x "
                     f"{k:.4f}) to keep their length" + (f". Spoken clips ({', '.join(talk[:4])}) cannot be slowed" if talk else ""))

    def cadence(self, c):
        """What the pictures in this stretch of the source really do, whatever the file's frame rate says: read
        from the change between neighbouring frames (160x90, at most 3 s). Returns {"kind": "real" | "doubled" |
        "repeats" | "dropped", "real_fps", "period"} or None when it cannot tell (too short, nothing moves).
        doubled = every picture twice (25 fps footage in a 50 fps file); repeats = some pictures twice (25 or 50 in
        60); dropped = a bigger step every `period` frames (60 fps footage cut down to 50: a frame is missing)."""
        key = ("cad", c["src"], round(c["in"], 3), round(c["out"], 3))
        if key in self._meas:
            return self._meas[key]
        p, out = probe(c["src"]), None
        try:
            raw = ff_raw(["-ss", f"{c['in']:.4f}", "-t", f"{min(c['out'] - c['in'], 3.0):.4f}", "-i", c["src"], "-an", "-vf",
                          self.pre(p) + "scale=160:90,format=gray", "-f", "rawvideo", "-"])
            a = np.frombuffer(raw, np.uint8).reshape(-1, 90, 160).astype(np.float32)
        except (EDLError, ValueError):
            a = np.zeros((0, 90, 160), np.float32)
        if len(a) >= 12:
            d = np.abs(np.diff(a, axis=0)).mean((1, 2))
            mov = d[d > 0.02]
            if len(mov) >= 6 and float(np.median(mov)) > 0.25:  # something moves
                med = float(np.median(mov))
                dup = float((d < max(0.12 * med, 0.02)).mean())
                out = {"kind": "real", "real_fps": float(p["fps"]), "period": 0}
                if dup >= 0.4:
                    out = {"kind": "doubled", "real_fps": float(p["fps"]) * (1 - dup), "period": 2}
                elif dup >= 0.1:
                    out = {"kind": "repeats", "real_fps": float(p["fps"]) * (1 - dup), "period": 0}
                else:
                    best = (1.0, 0)
                    for per in (5, 6, 4, 3):
                        for ph in range(per):
                            pk = d[ph::per]
                            if len(pk) < 3:
                                continue
                            rest = np.delete(d, np.arange(ph, len(d), per))
                            loc = np.array([np.median(d[max(k - per + 1, 0):k + per]) for k in range(ph, len(d), per)])
                            if float((pk > 1.25 * loc).mean()) >= 0.7:
                                r_ = float(np.median(pk) / max(np.median(rest), 1e-6))
                                if r_ > best[0]:
                                    best = (r_, per)
                    if best[0] >= 1.3:
                        out = {"kind": "dropped", "real_fps": float(p["fps"]) * (best[1] + 1) / best[1], "period": best[1]}
        self._meas[key] = out
        return out

    def flow_test(self, c):
        """Would optical-flow in-between frames ("fps_mode": "flow") be clean on this clip? Measured, not guessed:
        every other source frame is taken away, the interpolator rebuilds it from its neighbours, and the result is
        compared with the real frame (960 px wide, at most 2 s from the middle of the clip). That is a harder job
        than the render asks for (the gap is two frames, not one), so a pass here is safe. A block of 16x16 counts as
        TORN when the interpolated frame is clearly further from the truth there than a plain 50/50 blend of the
        neighbours (blend only ghosts; flow that loses track tears and warps, which is what shows on hands and
        faces). Clean = under 0.3% of blocks torn overall, under 1% in the worst frame, under 1% inside the face
        boxes. Thresholds from four clips of real club footage read by eye: 0.07% / 0.3% (clean, a held drink),
        0.13% / 1.2% (a sleeve tears), 0.63% / 2.0% and 0.89% / 3.4% (hands break up over faces).
        Returns {"clean", "torn", "worst", "face", "gain_db"} or None when it could not be run. Cached."""
        p = probe(c["src"])
        st = os.stat(c["src"])
        boxes = [b for b in ([c["face"]] if isinstance(c.get("face"), (list, tuple)) else []) + list(c.get("faces") or [])]
        key = hashlib.sha256(json.dumps(["flow1", os.path.abspath(c["src"]), st.st_size, st.st_mtime_ns, round(c["in"], 3),
                                         round(c["out"], 3), boxes, FFVER]).encode()).hexdigest()[:32]
        cfile = os.path.join(self.cache, f"flow-{key}.json") if self.cache else None
        if cfile and os.path.exists(cfile):
            try:
                return json.load(open(cfile))
            except (OSError, ValueError):
                pass
        span = min(c["out"] - c["in"], 2.0)
        ss = c["in"] + (c["out"] - c["in"] - span) / 2
        w = 960 if p["w"] >= p["h"] else 540
        h = int(round(w * p["h"] / p["w"] / 2)) * 2
        fs = float(p["fps"])
        base = ["-ss", f"{ss:.4f}", "-t", f"{span:.4f}", "-i", c["src"], "-an", "-vf"]
        tail = ["-f", "rawvideo", "-"]
        try:
            truth = np.frombuffer(ff_raw(base + [self.pre(p) + f"scale={w}:{h}:flags=bicubic,format=gray"] + tail), np.uint8)
            got = np.frombuffer(ff_raw(base + [self.pre(p) + f"scale={w}:{h}:flags=bicubic,select='not(mod(n\\,2))',setpts=N/{fs / 2:.5f}/TB,"
                                               f"minterpolate=fps={fs:.5f}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1:scd=fdiff,"
                                               "format=gray"] + tail), np.uint8)
        except EDLError:
            return None
        truth = truth[:len(truth) // (w * h) * w * h].reshape(-1, h, w).astype(np.float32)
        got = got[:len(got) // (w * h) * w * h].reshape(-1, h, w).astype(np.float32)
        n = min(len(truth), len(got))
        odd = list(range(1, n - 1, 2))
        if len(odd) < 4:
            return None
        b = 16
        hb, wb = h // b, w // b

        def blocks(e):
            return e[:hb * b, :wb * b].reshape(hb, b, wb, b).mean((1, 3))
        torn, mse_f, mse_r = [], [], []
        for k in odd:
            ef = blocks((got[k] - truth[k]) ** 2)
            eb = blocks(((truth[k - 1] + truth[k + 1]) / 2 - truth[k]) ** 2)
            torn.append(ef > eb * 1.5 + 20)
            mse_f.append(float(ef.mean()))
            mse_r.append(float(((truth[k - 1] - truth[k]) ** 2).mean()))
        torn = np.array(torn)
        face = 0.0
        for bx in boxes:
            cx, cy, bw_, bh_ = (bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2, (bx[2] - bx[0]) * 1.3, (bx[3] - bx[1]) * 1.3
            x0, x1 = int(max(cx - bw_ / 2, 0) * wb), max(int(min(cx + bw_ / 2, 1) * wb), 1)
            y0, y1 = int(max(cy - bh_ / 2, 0) * hb), max(int(min(cy + bh_ / 2, 1) * hb), 1)
            if x1 > x0 and y1 > y0:
                face = max(face, float(torn[:, y0:y1, x0:x1].mean()) * 100)
        ps = lambda m_: 10 * math.log10(255 ** 2 / max(m_, 1e-6))
        out = {"torn": round(float(torn.mean()) * 100, 3), "worst": round(float(torn.mean((1, 2)).max()) * 100, 2),
               "face": round(face, 2), "gain_db": round(ps(float(np.mean(mse_f))) - ps(float(np.mean(mse_r))), 1),
               "frames": len(odd)}
        out["clean"] = bool(out["torn"] <= 0.3 and out["worst"] <= 1.0 and out["face"] <= 1.0)
        if cfile:
            try:
                os.makedirs(self.cache, exist_ok=True)
                json.dump(out, open(cfile, "w"))
            except OSError:
                pass
        return out

    def ramp_points(self, c):
        """Speed curve as [(t, speed)] over source seconds after "in", starting at 0."""
        if not c.get("ramp"):
            return [(0.0, float(c.get("speed", 1)))]
        r = [(float(t), float(s)) for t, s in c["ramp"]]
        if r[0][0] > 0:
            r.insert(0, (0.0, r[0][1]))
        return r

    def ramp_out(self, c, T):
        """Output time for source time T (seconds after in)."""
        r = self.ramp_points(c)
        o = 0.0
        for i, (t0, v0) in enumerate(r):
            t1, v1 = r[i + 1] if i + 1 < len(r) else (float("inf"), v0)
            if not c.get("ease"):
                v1 = v0
            a = min(T, t1) - t0
            if a <= 0:
                break
            if v1 == v0 or t1 == float("inf"):
                o += a / v0
            else:
                o += (t1 - t0) / (v1 - v0) * math.log((v0 + (v1 - v0) * a / (t1 - t0)) / v0)
        return o

    def ramp_src(self, c, o):
        """Source time (seconds after in) shown at output second o of the clip: ramp_out the other way round.
        ramp_out rises with T, so the answer is found by halving."""
        lo, hi = 0.0, max(float(c.get("out", c["in"])) - float(c["in"]), 0.0)
        if o <= 0:
            return 0.0
        if self.ramp_out(c, hi) <= o:
            return hi
        for _ in range(40):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if self.ramp_out(c, mid) < o else (lo, mid)
        return (lo + hi) / 2

    def src_time(self, c, o):
        """Source time (absolute seconds) of the frame shown o seconds into a clip's own stretch of the film:
        through its speed or ramp, and from the out point backwards when it is reversed. A photo is always its in."""
        if probe(c["src"]).get("still"):
            return float(c["in"])
        t = self.ramp_src(c, o)
        return float(c["out"]) - t if c.get("reverse") else float(c["in"]) + t

    def ramp_expr(self, c, snap=None):
        """The setpts expression of the clip's speed or ramp. snap = (film fps, source fps) when the frames are
        to be averaged afterwards (the accumulated shutter): in a stretch at a constant speed that shows every source
        frame at least once, each frame is put exactly on a film frame, so such a stretch comes out untouched."""
        r = self.ramp_points(c)
        if len(r) == 1:
            return f"PTS/{r[0][1]}" if r[0][1] != 1 else "PTS"
        expr, o = None, []
        acc = 0.0
        for i, (t0, v0) in enumerate(r):
            o.append(acc)
            if i + 1 < len(r):
                acc = self.ramp_out(c, r[i + 1][0])
        for i in range(len(r) - 1, -1, -1):
            t0, v0 = r[i]
            if i + 1 < len(r) and c.get("ease") and r[i + 1][1] != v0:
                t1, v1 = r[i + 1]
                seg = f"{o[i]:.6f}+{(t1 - t0) / (v1 - v0):.6f}*log(({v0}+{(v1 - v0) / (t1 - t0):.6f}*(T-{t0}))/{v0})"
            else:
                seg = f"{o[i]:.6f}+(T-{t0})/{v0}"
                if snap and v0 * snap[1] / snap[0] <= 1.001:
                    seg = f"round(({seg})*{snap[0]:.6f})/{snap[0]:.6f}"
            expr = seg if expr is None else f"if(lt(T,{r[i + 1][0]}),{seg},{expr})"
        return f"({expr})/TB"

    def clip_dur(self, c):
        fr = c.get("freeze", 0)
        fr = fr.get("dur", 0) if isinstance(fr, dict) else fr
        return self.ramp_out(c, c["out"] - c["in"]) + float(fr)

    def build_timeline(self):
        """Expand the EDL into segments with whole-frame lengths. Boundaries follow the nominal timeline, so
        rounding never accumulates against the music."""
        e, fps = self.edl, self.fpsf
        items = []
        for i, c in enumerate(e["clips"]):
            if "burst" in c:
                n = int(c.get("frames", 3))
                if n < 1:
                    raise EDLError(f"clips[{i}]: burst frames must be 1 or more")
                subs = []
                for s in c["burst"]:
                    s = dict(s)
                    s.setdefault("look", c.get("look", s.get("look")))
                    if s["look"] is None:
                        del s["look"]
                    s["out"] = s["in"] + n / fps * float(s.get("speed", 1))
                    if s["out"] > probe(s["src"])["vdur"] + 1 / fps:
                        raise EDLError(f"clips[{i}]: burst clip at in={s['in']} runs past the end of its source")
                    subs.append({"kind": "clip", "c": s, "d": n / fps, "nf": n, "idx": i, "burst": True})
                if "at" in c:
                    subs[0]["burst_at"] = float(c["at"])
                subs[-1]["flash_next"] = bool(c.get("flash", False))
                items += subs
            elif "black" in c or "bars" in c:
                items.append({"kind": "black" if "black" in c else "bars", "c": c, "idx": i,
                              "d": float(c.get("black", c.get("bars")))})
            elif "split" in c or "grid" in c:
                items.append({"kind": "split" if "split" in c else "grid", "c": c, "d": float(c["dur"]), "idx": i})
            else:
                items.append({"kind": "clip", "c": c, "d": self.clip_dur(c), "idx": i})
        # a burst with "at" must END on the hit: move the cut before it
        t = 0.0
        for k, it in enumerate(items):
            if "burst_at" in it:
                nb = 1
                while k + nb < len(items) and items[k + nb].get("burst") and "burst_at" not in items[k + nb] \
                        and items[k + nb]["idx"] == it["idx"]:
                    nb += 1
                want = it["burst_at"] - sum(x["d"] for x in items[k:k + nb])
                delta = want - t
                if abs(delta) > 0.5 / fps:
                    prev = items[k - 1] if k else None
                    ok = False
                    if prev and prev["kind"] in ("black", "bars") and prev["d"] + delta > 1 / fps:
                        prev["d"] += delta
                        ok = True
                    elif prev and prev["kind"] == "clip" and not prev.get("burst") and not prev["c"].get("ramp"):
                        pc = dict(prev["c"])
                        new_out = pc["out"] + delta * float(pc.get("speed", 1))
                        if pc["in"] + 1 / fps < new_out <= probe(pc["src"])["vdur"]:
                            pc["out"] = new_out
                            prev["c"], prev["d"] = pc, self.clip_dur(pc)
                            ok = True
                    if ok:
                        warn(f"burst: clips[{prev['idx']}] {'extended' if delta > 0 else 'trimmed'} by {abs(delta):.3f}s "
                             f"so the burst ends on the hit at {it['burst_at']}s")
                        t += delta
                    else:
                        warn(f"burst at clips[{it['idx']}] ends at {t + sum(x['d'] for x in items[k:k + nb]):.3f}s, not on "
                             f"its hit at {it['burst_at']}s: change the clip before it by {delta:+.3f}s")
            t += it["d"]
        # frame quantise
        cur, t, adj = 0, 0.0, []
        for it in items:
            t += it["d"]
            if it.get("burst"):
                end = cur + it["nf"]
            else:
                end = max(cur + 1, int(round(t * fps)))
            it["f0"], it["nf"] = cur, end - cur
            if abs(it["nf"] / fps - it["d"]) > 0.5 / fps + 1e-9:
                adj.append(f"clips[{it['idx']}] {it['d']:.3f}s -> {it['nf'] / fps:.3f}s")
            cur = end
        if adj:
            warn("whole frames: " + "; ".join(adj[:6]) + (f" and {len(adj) - 6} more" if len(adj) > 6 else ""))
        for a, b in zip(items, items[1:]):
            if a.get("flash_next") and b["kind"] == "clip" and not b.get("burst") and "flash" not in b["c"].get("fx", []):
                b["c"] = dict(b["c"], fx=list(b["c"].get("fx", [])) + ["flash"])
        self.items, self.nframes = items, cur
        self.total = cur / fps
        # groups: runs of clips joined by a transition render as one part
        groups, k = [], 0
        while k < len(items):
            g = [items[k]]
            while k + 1 < len(items) and items[k + 1]["kind"] == "clip" and items[k + 1]["c"].get("trans") \
                    and g[-1]["kind"] == "clip":
                k += 1
                g.append(items[k])
            groups.append(g)
            k += 1
        if items[0]["kind"] == "clip" and items[0]["c"].get("trans"):
            warn("the first clip has a \"trans\" but nothing before it; ignored")
        for a, b in zip(items, items[1:]):                 # a transition needs a picture on both sides
            if b["kind"] == "clip" and b["c"].get("trans") and a["kind"] != "clip":
                what = {"black": "a black gap or card", "bars": "colour bars", "split": "a split", "grid": "a grid"}.get(a["kind"], a["kind"])
                warn(f"clips[{b['idx']}]: \"trans\": \"{b['c']['trans']}\" follows {what} (clips[{a['idx']}]), which a transition "
                     "cannot start from; ignored: it is a hard cut")
        for g in groups:                                   # said here, so --check says it and not only the render
            for x in g[1:]:
                if x["c"].get("ramp"):
                    raise EDLError(f"clips[{x['idx']}]: a clip with a ramp cannot take a \"trans\"; put the transition on a plain clip")
        if self.total > 600:
            warn(f"length: the film runs {self.total:.0f} s ({self.total / 60:.1f} min), over 10 minutes. This renderer is built "
                 "for films of seconds to a few minutes: check the in/out times (a typing slip such as 1500 for "
                 "15.00 looks like this), and expect a long render and a large temp folder")
        self.groups = groups
        self.signoff_plan()
        self.signoff_sfx()
        m = e.get("music")
        if m:
            left = probe(m["src"])["dur"] - float(m.get("start", 0))
            end = float(m.get("at", 0)) + left
            if end < self.total - 0.1:
                warn(f"music ends at {end:.2f}s; the film runs to {self.total:.2f}s ({self.total - end:.2f}s without music, "
                     f"the fade_out is applied at {end:.2f}s). Use a longer track, start earlier in it, or shorten the film")

    def music_level(self):
        """The music as the film plays it, mono at 8 kHz from timeline 0 (mutes, a tape stop and the muffled
        opening applied roughly): enough to tell a loud passage from a quiet one. None without music."""
        if hasattr(self, "_mlev"):
            return self._mlev
        m, sr, out = self.edl.get("music") or {}, 8000, None
        if m and os.path.exists(m["src"]):
            at = float(m.get("at", 0))
            r = sp_run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-ss", f"{float(m.get('start', 0)):.4f}", "-t",
                                f"{max(self.total - at, 0.1):.4f}", "-i", m["src"], "-vn", "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                               capture_output=True)
            x = np.frombuffer(r.stdout, np.float32)
            n = int(self.total * sr)
            out = np.zeros(n, np.float32)
            a0 = int(round(at * sr))
            if a0 < n and len(x):
                k0 = max(-a0, 0)
                seg = x[k0:k0 + n - max(a0, 0)]
                out[max(a0, 0):max(a0, 0) + len(seg)] = seg
            for a, b in m.get("mute", []):
                out[max(int(a * sr), 0):max(int(b * sr), 0)] = 0
            ts = m.get("tape_stop")
            if ts:
                out[int(float(ts["at"]) * sr):int(float(ts["resume"]) * sr) if "resume" in ts else n] = 0
            fu = (m.get("filter") or {}).get("until", m.get("filter_until")) if isinstance(m.get("filter", {}), dict) else None
            if fu:
                out[:max(int(float(fu) * sr), 0)] *= 0.25
        self._mlev = out
        return out

    def film_flash(self):
        """What the film already uses as its one flash (rule 3), in words, or "": a flash or invert fx, a burst with
        "flash": true, a flash clip (blown-out source under "look": "none" for 0.12 s or less, or a why starting
        "flash:") or a pack flash plate. The end card's pop would be a second one."""
        if self.edl.get("flash"):
            return "a pack flash"
        hf = 0.5 / self.fpsf
        for it in self.items:
            c = it["c"]
            if it["kind"] != "clip":
                continue
            w = f"clips[{it['idx']}]"
            fx = c.get("fx", [])
            if set([fx] if isinstance(fx, str) else fx) & {"flash", "invert"}:
                return f"fx on {w}"
            if it.get("flash_next"):
                return f"the burst at {w}"
            if not it.get("burst") and (str(c.get("why", "")).strip().lower().startswith("flash:")
                                        or (c.get("look") == "none" and it["nf"] / self.fpsf <= 0.12 + hf)):
                return f"the flash clip {w}"
        return ""

    def dark_before(self, it):
        """Mean full-range luma (0-255) of the source frame the last picture before a card ends on: None when that
        is not a plain video clip or photo (a split, a gap, a burst) or cannot be read; a black gap reads 0."""
        k = self.items.index(it)
        if not k:
            return None
        pv = self.items[k - 1]
        if pv["kind"] == "black":
            return 0.0
        c = pv["c"]
        if pv["kind"] != "clip" or "src" not in c:
            return None
        try:
            p = probe(c["src"])
            t = float(c["in"]) if p.get("still") or "out" not in c else self.src_time(c, max(pv["nf"] - 1, 0) / self.fpsf)
            vf = "scale=64:36:flags=area:in_range=" + in_range(p) + ":out_range=pc,format=gray"
            raw = subprocess.run(["ffmpeg", "-v", "error", "-nostdin"] + ([] if p.get("still") else ["-ss", f"{max(t - 0.02, 0):.4f}"])
                                 + ["-i", c["src"], "-an", "-vf", vf, "-frames:v", "1", "-f", "rawvideo", "-"],
                                 capture_output=True).stdout
            return float(np.frombuffer(raw[:64 * 36], np.uint8).mean()) if len(raw) >= 64 * 36 else None
        except (EDLError, OSError, KeyError, ValueError, TypeError):
            return None

    def signoff_plan(self):
        """How each sign-off card opens. A white pop and an impact belong to a loud ending; after a quiet one they
        are a slap, so the card then fades up from black. "auto" measures the music: the last second before the
        card against the loudest three seconds of the film (within 6 dB = loud)."""
        self.card_notes = []
        if self.edl.get("signoff_clip") and not any(it["kind"] == "black" and it["c"].get("signoff") for it in self.items):
            warn("\"signoff_clip\" is set on the film but no clip is a sign-off card, so the tag is never shown. End the "
                 "film on {\"black\": 2, \"signoff\": true}")
        for it in self.items:
            c = it["c"]
            if it["kind"] != "black" or not c.get("signoff"):
                continue
            t0, d = it["f0"] / self.fpsf, it["nf"] / self.fpsf
            mode, why = c.get("signoff_in", "auto"), "asked for"
            if mode == "auto":
                lev = self.music_level()
                if lev is None or not len(lev) or float(np.abs(lev).max()) < 1e-4:
                    mode, why = "fade", "no music to measure"
                else:
                    sr = 8000
                    pre = lev[max(int((t0 - 1.0) * sr), 0):int(t0 * sr)]
                    win = 3 * sr
                    cs = np.concatenate([[0.0], np.cumsum(lev.astype(np.float64) ** 2)])
                    loud = math.sqrt(max((cs[win:] - cs[:-win]).max() / win, 1e-12)) if len(lev) > win else float(np.sqrt(np.mean(lev ** 2)))
                    here = math.sqrt(float(np.mean(pre.astype(np.float64) ** 2))) if len(pre) else 0.0
                    rel = 20 * math.log10(max(here, 1e-9) / max(loud, 1e-9))
                    mode = "pop" if rel >= -6 else "fade"
                    why = (f"the second before it is {'at' if rel > -0.5 else f'{-rel:.0f} dB under'} the film's loudest passage"
                           + (", a loud ending" if mode == "pop" else ", a quiet ending"))
                    if mode == "pop":
                        # the pop is a white flash. It counts against rule 3's one flash, and after a dark last
                        # picture it is a slap in the face: left on "auto" the card then fades up instead
                        fl, dk = self.film_flash(), self.dark_before(it)
                        lim = float((STYLE.get("endcard") or {}).get("pop_dark_below", 60))
                        if fl:
                            mode, why = "fade", why + f", but the film already has its one flash ({fl}; rule 3)"
                        elif dk is not None and dk < lim:
                            mode, why = "fade", why + (f", but the last picture is dark (mean {dk:.0f} of 255 in the source, "
                                                       f"under {lim:.0f}): a white frame straight off it is a slap")
                        else:
                            why += ", and the pop is the film's one flash (rule 3)"
            fo = c.get("signoff_out")
            fo = min(0.4, d / 4) if fo is None else min(float(fo), d / 2)
            tag = c.get("signoff_clip", self.edl.get("signoff_clip"))
            if tag:
                tag = dict({"src": tag} if isinstance(tag, str) else tag)
                tag["src"] = self.path(tag["src"])
                p = probe(tag["src"])
                tag.setdefault("in", 0.0)
                tag["nat"] = float(tag.get("nat", 1.0)) if p["audio"] else 0.0
                tag["still"] = bool(p.get("still"))
                if not tag["still"] and p["vdur"] - float(tag["in"]) > d + 0.05:
                    warn(f"clips[{it['idx']}]: the sign-off clip runs {p['vdur'] - float(tag['in']):.2f} s and the card is {d:.2f} s: "
                         f"its last {p['vdur'] - float(tag['in']) - d:.2f} s are cut off"
                         + (f" (and the card fades out over its last {fo:.2f} s)" if fo > 0 else "")
                         + f". Make the card {{\"black\": {math.ceil((p['vdur'] - float(tag['in'])) * 10) / 10:g}}} to show it whole, "
                         "or give the tag an \"in\"")
                if not tag["still"] and p["vdur"] - float(tag["in"]) < d - 0.02:
                    self.card_notes.append(f"clips[{it['idx']}] sign-off clip is {p['vdur'] - float(tag['in']):.2f} s, the card {d:.2f} s: "
                                           "its last frame is held")
                if tag["still"] and p["w"] < 0.15 * self.w:
                    warn(f"clips[{it['idx']}]: the sign-off image is {p['w']} px wide in a {self.w} px film (it is never "
                         "enlarged): it will sit small. Supply a larger file")
            it["so"] = {"mode": mode, "fade_in": 0.5 if mode == "fade" else 0.0, "fade_out": fo, "clip": tag or None}
            self.card_notes.append(f"clips[{it['idx']}] end card at {t0:.2f} s "
                                   + ("opens on a white pop with an impact" if mode == "pop" else "fades up from black over 0.5 s, no pop, no impact")
                                   + f" ({why}); " + (f"fades out over the last {fo:.2f} s" if fo > 0 else "holds to the last frame")
                                   + (f"; shows {os.path.basename(tag['src'])} instead of the text"
                                      + (f", its sound at {tag['nat']:g}" if tag["nat"] > 0 else "") if tag else "")
                                   + ". \"signoff_in\": \"pop\" | \"fade\" overrides")

    def signoff_sfx(self):
        """Sign-off cards that open on a pop get an impact from the kit when one is found."""
        edl = self.edl
        d = edl.get("sfx_dir") or os.environ.get("JOE_SFX", "")
        imp = os.path.join(d, "impact.wav") if d else ""
        for it in self.items:
            if it["kind"] == "black" and it["c"].get("signoff"):
                so = it.get("so") or {}
                if so.get("mode") != "pop" or (so.get("clip") and so["clip"]["nat"] > 0):
                    continue                               # a quiet card, or a tag with its own sound: no impact
                at = it["f0"] / self.fpsf
                if imp and os.path.exists(imp):
                    if not any(abs(x["at"] - at) < 0.2 for x in edl.get("sfx", [])):
                        edl.setdefault("sfx", []).append({"src": imp, "at": at, "gain": 0.6})
                else:
                    warn("sign-off has no impact sound: set \"sfx_dir\" (or $JOE_SFX) to a kit made by scripts/sfx.sh")

    def plan(self):
        out = []
        for it in self.items:
            c = it["c"]
            row = {"clip": it["idx"], "kind": it["kind"], "start": round(it["f0"] / self.fpsf, 4),
                   "dur": round(it["nf"] / self.fpsf, 4), "frames": it["nf"]}
            if it["kind"] == "clip":
                row.update(src=c["src"], **{"in": round(c["in"], 4), "out": round(c["out"], 4)})
                if it.get("burst"):
                    row["burst"] = True
                if probe(c["src"]).get("still"):
                    g_ = self.still_geo(c, self.w, self.h, nf=it["nf"])
                    row.update(still=True, move=g_["desc"], fit=g_["fit"],
                               frame_from=self.still_box(g_, 0), frame_to=self.still_box(g_, g_["n"] - 1))
                    if len(g_["segs"]) > 1:                # a punch: the times the picture jumps, for cuts.py
                        row["jumps"] = [round((it["f0"] + sg_[0]) / self.fpsf, 4) for sg_ in g_["segs"][1:]]
            out.append(row)
        return {"out": self.edl["out"], "size": [self.w, self.h], "fps": self.fps_s, "total": round(self.total, 4),
                "frames": self.nframes, "segments": out, "warnings": WARN}

    # ------------------------------------------------------------ colour
    def lut_path(self, rel):
        """Copy a LUT from the licensed pack into the temp folder under a filter-safe name. Never into the repo."""
        if rel in self._lut:
            return self._lut[rel]
        found = None if self.no_luts else self.find_lut(rel)
        if not found:
            self._lut[rel] = None
            return None
        safe = self.cube_copy(found, "lut")
        self._lut[rel] = safe
        return safe

    def cube_copy(self, found, prefix):
        """A LUT copied into the temp folder under a name made from its content: the same LUT has the same name in
        every run, so a part that uses it is found in the cache again (a name from Python's hash() changed with
        every process, and such a clip was re-encoded on every draft)."""
        data = open(found, "rb").read()
        safe = os.path.join(self.tmp, f"{prefix}{hashlib.sha256(data).hexdigest()[:16]}.cube")
        if not os.path.exists(safe):
            tmp = f"{safe}.{threading.get_ident()}"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, safe)
        return safe

    @staticmethod
    def pre(p, cfr=False):
        """Filters that must run before anything counts or times the source's frames, as a prefix ("" or "x,"):
        an interlaced source is split into its two pictures per frame (so its rate is the field rate, as probe()
        reports it); with cfr, a variable-rate source is laid on its nominal rate so frame numbers mean times."""
        f = []
        if p.get("interlaced"):
            f.append("bwdif=mode=send_field:parity=auto:deint=all")
        if cfr and p.get("vfr"):
            f.append(f"fps={p['fps'].numerator}/{p['fps'].denominator}")
        return "".join(x + "," for x in f)

    def head_filters(self, c, p):
        """Source -> BT.709 limited-range YUV (or RGB-domain log conversion). Returns (filters, matrix, range)."""
        f = []
        mtx, rng = in_matrix(p), in_range(p)
        if p.get("sar"):                                   # non-square pixels: to the shape the picture is shown in
            f.append(f"scale={p['w']}:{p['h']}:flags=lanczos,setsar=1")
        if p["trc"] in ("arib-std-b67", "smpte2084"):
            # HDR reference white (203 nits = 75% HLG signal, BT.2408) becomes SDR white. Up to ~80% of SDR range the
            # picture is untouched (mid grey and skin come back exactly on an HLG chart); brighter light rolls off
            # (mobius) instead of clipping. hable was tried and rejected: it darkens the mids by a stop.
            f.append(f"zscale=tin={p['trc']}:pin=2020:min=2020_ncl:t=linear:npl=203,format=gbrpf32le,zscale=p=709,"
                     "tonemap=tonemap=mobius:param=0.6:desat=0,zscale=t=bt709:m=709:r=tv,format=yuv420p10le")
            mtx, rng = "bt709", "tv"
        elif c.get("log") or c.get("input_lut"):
            if c.get("log"):
                cube = os.path.join(self.tmp, "slog3.cube")
                if not os.path.exists(cube):
                    slog3_cube(cube)
                # S-Log3 formulas are written for the stored code values: read the file as full range
                f.append(f"scale=in_color_matrix={mtx}:in_range=pc:out_range=pc,format=gbrp16le,lut3d='{cube}'")
            else:
                safe = self.cube_copy(c["input_lut"], "in")
                f.append(f"scale=in_color_matrix={mtx}:in_range={rng}:out_range=pc,format=gbrp16le,lut3d='{safe}'")
            f.append("scale=out_color_matrix=bt709:out_range=tv,format=yuv420p10le")
            mtx, rng = "bt709", "tv"
        return f, mtx, rng

    def sample(self, c):
        """Black point, face brightness and a noise estimate from five frames of the clip (BT.709 RGB)."""
        key = (c["src"], round(c["in"], 3), round(c["out"], 3), tuple(c.get("face") or ()), c.get("log"), c.get("input_lut"))
        if probe(c["src"]).get("still"):                   # the same photo measures the same however long it is shown
            key = (c["src"], 0, 0) + key[3:]
        if key in self._meas:
            return self._meas[key]
        p = probe(c["src"])
        disk = self.meas_file(c, key) if self.cache else None
        m = self.meas_load(disk) if disk else None
        if m is not None:
            if not c.get("log") and not c.get("input_lut") and m["blk"] > 22 and m["wht"] < 185 and p["trc"] not in ("arib-std-b67", "smpte2084"):
                self._flat.setdefault(c["src"], {})[key] = (c["in"], m["blk"], m["wht"])
            self._meas[key] = m
            return m
        head, mtx, rng = self.head_filters(c, p)
        span = max(c["out"] - c["in"], 0.04)
        sw = 480
        sh = int(round(sw * p["h"] / p["w"] / 2)) * 2
        # five frames picked by number at 10, 30, 50, 70 and 90% of the clip (an fps filter gave four, each a tenth
        # of the clip late, so a followed face was read beside its box)
        fs_ = float(p["fps"]) if not p.get("still") else 25.0
        pick = sorted({int(round(span * (0.1 + 0.2 * k_) * fs_)) for k_ in range(5)}) if span > 0.25 else list(range(5))
        vf = self.pre(p, cfr=True) + ",".join(["select='" + "+".join(f"eq(n,{i_})" for i_ in pick) + "'"] + head +
                      [f"scale={sw}:{sh}:flags=area:in_color_matrix={mtx}:in_range={rng}", "format=rgb24"])
        if p.get("still"):                                 # one picture; ffmpeg returns nothing for -ss on an image
            vf = ",".join(head + [f"scale={sw}:{sh}:flags=area:in_color_matrix={mtx}:in_range={rng}", "format=rgb24"])
            raw = ff_raw(["-i", c["src"], "-vf", vf, "-frames:v", "1", "-f", "rawvideo", "-"],
                         "sampling " + os.path.basename(c["src"]))
        else:
            raw = ff_raw(["-ss", f"{c['in']:.4f}", "-t", f"{span + 2 / fs_:.4f}", "-i", c["src"], "-an", "-vf", vf,
                          "-vsync", "0", "-frames:v", "5", "-f", "rawvideo", "-"], "sampling " + os.path.basename(c["src"]))
        n = len(raw) // (sw * sh * 3)
        if not n:
            m = {"blk": 0.0, "fv": None, "fy": None, "noise": 0.0, "wht": 255.0}
        else:
            a = np.frombuffer(raw[:n * sw * sh * 3], np.uint8).reshape(n, sh, sw, 3).astype(np.float32)
            y = a @ np.array([0.2126, 0.7152, 0.0722], np.float32)
            fv = fy = None
            # source time of each sampled frame
            times = [c["in"]] * n if p.get("still") else [c["in"] + pick[k_] / fs_ for k_ in range(n)]
            if c.get("face"):
                prim = next((f_ for f_ in self.clip_faces(c) if f_["role"] == "face"), None)
                per, bx = [], []
                for k_ in range(n):                        # the box follows the face when the detector saw it move
                    x0, y0, x1, y1 = self.face_at(prim, times[k_]) if prim else c["face"]
                    r0, c0 = min(int(y0 * sh), sh - 2), min(int(x0 * sw), sw - 2)
                    bx.append((r0, max(int(y1 * sh), r0 + 2), c0, max(int(x1 * sw), c0 + 2)))
                    per.append(float(np.median(a[k_, bx[-1][0]:bx[-1][1], bx[-1][2]:bx[-1][3]].max(-1))))
                per = np.array(per)
                # per frame, then the upper quartile: when the face drifts out of the box for part of the clip the
                # box reads darker background, and the median over all frames would over-brighten the shot
                k = int(np.argsort(per)[min(n - 1, int(round(0.75 * (n - 1))))])
                fv, fy = float(per[k]), float(np.median(y[k, bx[k][0]:bx[k][1], bx[k][2]:bx[k][3]]))
            # noise: residual against a 3x3 mean in the flattest 16x16 blocks
            yy = y[:, :sh // 16 * 16, :sw // 16 * 16]
            pad = np.pad(yy, ((0, 0), (1, 1), (1, 1)), mode="edge")
            blur = sum(pad[:, i:i + yy.shape[1], j:j + yy.shape[2]] for i in range(3) for j in range(3)) / 9
            res = (yy - blur).reshape(n, yy.shape[1] // 16, 16, yy.shape[2] // 16, 16).std(axis=(2, 4))
            m = {"blk": float(np.percentile(y, 0.5)), "wht": float(np.percentile(y, 99.5)), "fv": fv, "fy": fy,
                 "noise": float(np.percentile(res, 10)), "px": a[:, ::2, ::2].astype(np.uint8), "times": times}
        if not c.get("log") and not c.get("input_lut") and m["blk"] > 22 and m["wht"] < 185 and p["trc"] not in ("arib-std-b67", "smpte2084"):
            self._flat.setdefault(c["src"], {})[key] = (c["in"], m["blk"], m["wht"])
        self._meas[key] = m
        if disk and n:
            self.meas_save(disk, m)
        return m

    def meas_file(self, c, key):
        """Where sample() keeps this clip's measurement between runs (meas-<sha>.json in the cache), or None. The
        name covers the source file (path, size, time), the span, the face box and the faces followed in it, the
        log conversion, ffmpeg and the measuring code: touch any of them and it is measured again."""
        try:
            st = os.stat(c["src"])
            lut = hashlib.sha256(open(c["input_lut"], "rb").read()).hexdigest() if c.get("input_lut") else None
            tr = hashlib.sha256(json.dumps(self.face_tracks(c), sort_keys=True).encode()).hexdigest() if c.get("face") else None
            p = probe(c["src"])
            sig = json.dumps(["m1", os.path.abspath(c["src"]), st.st_size, st.st_mtime_ns, list(key[1:4]), c.get("log"), lut, tr,
                              str(p.get("sar")), p.get("interlaced"), bool(p.get("vfr")), FFVER, code_ver()], default=str)
            return os.path.join(self.cache, "meas-" + hashlib.sha256(sig.encode()).hexdigest()[:32] + ".json")
        except (OSError, TypeError, ValueError):
            return None

    def meas_load(self, disk):
        try:
            j = json.load(open(disk))
            j["px"] = np.frombuffer(base64.b64decode(j.pop("px_b64")), np.uint8).reshape(j.pop("px_shape")).copy()
            os.utime(disk)
            self._used.add(disk)
            return j
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def meas_save(self, disk, m):
        try:
            j = {k: v for k, v in m.items() if k != "px"}
            j.update(px_shape=list(m["px"].shape), px_b64=base64.b64encode(np.ascontiguousarray(m["px"]).tobytes()).decode())
            tmp = f"{disk}.{os.getpid()}.{threading.get_ident()}"
            with open(tmp, "w") as f:
                json.dump(j, f)
            os.replace(tmp, disk)
            self._used.add(disk)
        except (OSError, TypeError, ValueError, KeyError):
            pass

    TOE = (0.02, 0.12)        # the face lift leaves levels under 5/255 alone and is at full strength from 31/255
    KNEE, CEIL = 0.80, 245 / 255      # highlights above 204 roll off towards 245 (rules.md rule 4: nothing at 250)

    @staticmethod
    def lift(v, gam):
        """The face exposure: a gamma on the mid-tones with a fixed toe, so black stays black (a plain gamma of 0.68
        takes a shadow at 20/255 to 45: milky). v = brightest channel, 0..1."""
        v = np.clip(v, 0.0, 1.0)
        u = np.clip((v - Render.TOE[0]) / (Render.TOE[1] - Render.TOE[0]), 0, 1)
        return v + u * u * (3 - 2 * u) * (np.power(np.maximum(v, 1e-6), gam) - v)

    def lift_cube(self, gam, n=49):
        """3D LUT for the lift: every pixel is scaled by lift(max channel) / max channel, which keeps its hue and
        saturation (a per-channel curve would wash coloured club light towards white)."""
        path = os.path.join(self.tmp, f"lift{int(round(gam * 1000)):04d}.cube")
        if not os.path.exists(path):
            g = np.linspace(0, 1, n)
            b, gg, r = np.meshgrid(g, g, g, indexing="ij")          # .cube order: red changes fastest
            rgb = np.stack([r, gg, b], -1).reshape(-1, 3)
            v = rgb.max(1)
            out = np.clip(rgb * (self.lift(v, gam) / np.maximum(v, 1e-6))[:, None], 0, 1)
            tmp = f"{path}.{threading.get_ident()}"
            with open(tmp, "w") as f:
                f.write(f"LUT_3D_SIZE {n}\n" + "\n".join("%.5f %.5f %.5f" % tuple(x) for x in out.tolist()) + "\n")
            os.replace(tmp, path)
        return path

    def cube_table(self, path):
        """A .cube file as an (N, N, N, 3) array indexed [blue][green][red]; None if it cannot be read."""
        if path not in self._cube:
            tab = None
            try:
                rows = [l.split() for l in open(path, encoding="utf-8", errors="ignore") if l[:1] in "0123456789-."]
                arr = np.array([r[:3] for r in rows if len(r) >= 3], np.float32)
                n = int(round(len(arr) ** (1 / 3)))
                if n >= 2 and n ** 3 == len(arr):
                    tab = arr.reshape(n, n, n, 3)
            except (OSError, ValueError):
                pass
            self._cube[path] = tab
        return self._cube[path]

    @staticmethod
    def apply_cube(tab, rgb):
        n = tab.shape[0]
        x = np.clip(rgb, 0, 1) * (n - 1)
        i = np.minimum(x.astype(np.int32), n - 2)
        f = x - i
        r, g, b = i[..., 0], i[..., 1], i[..., 2]
        fr, fg, fb = f[..., 0:1], f[..., 1:2], f[..., 2:3]
        c = lambda db, dg, dr: tab[b + db, g + dg, r + dr]
        lo = (c(0, 0, 0) * (1 - fr) + c(0, 0, 1) * fr) * (1 - fg) + (c(0, 1, 0) * (1 - fr) + c(0, 1, 1) * fr) * fg
        hi = (c(1, 0, 0) * (1 - fr) + c(1, 0, 1) * fr) * (1 - fg) + (c(1, 1, 0) * (1 - fr) + c(1, 1, 1) * fr) * fg
        return lo * (1 - fb) + hi * fb

    LOCAL_OUT = 0.25          # share of the face lift applied far from the face when the lift is local

    @staticmethod
    def face_window(h, w, box):
        """Weights (h, w) for a local face lift: 1 on the face box, falling smoothly to LOCAL_OUT away from it."""
        x0, y0, x1, y1 = box
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        xx, yy = (xx + 0.5) / w, (yy + 0.5) / h
        sx, sy = 0.9 * (x1 - x0) + 0.06, 0.9 * (y1 - y0) + 0.06
        gw = np.exp(-0.5 * (((xx - (x0 + x1) / 2) / sx) ** 2 + ((yy - (y0 + y1) / 2) / sy) ** 2))
        return Render.LOCAL_OUT + (1 - Render.LOCAL_OUT) * gw

    # ------------------------------------------------------------ the faces of a clip
    _det, _det_lock = None, threading.Lock()

    def detector(self):
        """(faces module, detector), or None when onnxruntime or the model is missing (said once)."""
        with Render._det_lock:
            if Render._det is None:
                try:
                    import faces as fc
                    Render._det = (fc, fc.Detector())
                except Exception as ex:                    # never stop a render for the detector
                    Render._det = (None, None)
                    warn(f"faces: the detector could not start ({type(ex).__name__}); faces are not followed or found")
        fc, det = Render._det
        if det is None:
            return None
        if not det.ok:
            warn(f"faces: {det.why}, so faces are not followed through a clip, extra faces are not found and "
                 "\"face\": false clips are not looked at (the clip's own \"face\" box still works, as a fixed box)")
            return None
        return fc, det

    TRACK_EVERY = 0.25        # seconds of source between two looks for faces in a video clip

    def face_tracks(self, c):
        """Faces followed through a clip: [{"t": [source s], "box": [[x0, y0, x1, y1]], "share": 0..1}]. The detector
        looks at a frame every quarter second (at least 3 frames; one for a burst entry) and sightings are joined
        by position. A photo gives its faces as one sighting each. Kept on disk beside the part cache."""
        p = probe(c["src"])
        if p.get("still"):
            return [{"t": [0.0], "box": [list(b_)], "share": 1.0} for b_ in self.still_faces(c["src"])]
        t0 = float(c["in"])
        t1 = float(c.get("out", t0 + 0.08))
        key = (c["src"], round(t0, 3), round(t1, 3))
        if key in self._tracks:
            return self._tracks[key]
        disk, cdir = None, self.cache or cache_root()
        try:
            st = os.stat(c["src"])
            os.makedirs(cdir, exist_ok=True)
            disk = os.path.join(cdir, "tracks-" + hashlib.sha256(
                f"{os.path.abspath(c['src'])}|{st.st_size}|{st.st_mtime_ns}|{key[1]}|{key[2]}|4|{code_ver()}".encode()).hexdigest()[:32] + ".json")
            if self.cache and os.path.exists(disk):        # --no-cache: found again, not read
                self._tracks[key] = json.load(open(disk))
                self._used.add(disk)
                return self._tracks[key]
        except (OSError, ValueError):
            disk = None
        tracks = []
        d = self.detector()
        if d:
            try:
                span = max(t1 - t0, 0.04)
                # a sighting every quarter second however long the clip is (a cap of 12 a clip used to leave an 8 s
                # hold with one every 0.67 s: the window lost a moving face); 240 = a minute
                # frames are picked by number, so each sighting carries the time of the frame it was made on (an
                # fps filter hands back the LAST frame of each interval: every sighting was then half an interval
                # late, and the window trailed a moving face by an eighth of a second)
                fs_ = float(p["fps"])
                idx = pic.sighting_frames(span, fs_, self.TRACK_EVERY)
                times = [t0 + i_ / fs_ for i_ in idx]
                sw = 640
                sh = int(round(sw * p["h"] / p["w"] / 2)) * 2
                raw = ff_raw(["-ss", f"{t0:.4f}", "-t", f"{span + 2 / fs_:.4f}", "-i", c["src"], "-an", "-vf",
                              self.pre(p, cfr=True) + "select='" + "+".join(f"eq(n,{i_})" for i_ in idx)
                              + f"',scale={sw}:{sh}:flags=bilinear,format=rgb24",
                              "-vsync", "0", "-f", "rawvideo", "-"], "finding faces in " + os.path.basename(c["src"]))
                k = len(raw) // (sw * sh * 3)
                fr = np.frombuffer(raw[:k * sw * sh * 3], np.uint8).reshape(k, sh, sw, 3)
                tracks = pic.link_tracks([d[1].all(f_) for f_ in fr], times[:k])
            except Exception as ex:
                warn(f"faces: could not follow faces in {os.path.basename(c['src'])} ({type(ex).__name__}); fixed boxes are used")
                disk = None
        else:
            disk = None
        if disk:
            try:
                json.dump(tracks, open(disk, "w"))
            except OSError:
                pass
        self._tracks[key] = tracks
        return tracks

    def clip_faces(self, c):
        """Every face of a clip: [{"role", "box", "track"}]. role "face" = the clip's own box (the clip is exposed for
        it), "faces" = more boxes the editor listed, "found" = seen by the detector on most of the clip and not
        much smaller than the largest face (a far smaller one is a passer-by or a poster). "track" follows the
        face through a video clip when the detector saw it; without one the box stands still."""
        tracks = self.face_tracks(c)
        still = bool(probe(c["src"]).get("still"))
        out, used = [], []
        given = ([("face", c["face"])] if isinstance(c.get("face"), list) else []) + \
                [("faces", b_) for b_ in (c.get("faces") or [])]
        for role, box in given:
            tr = pic.match_track(tracks, box)
            if tr is not None:
                used.append(id(tr))
            out.append({"role": role, "box": list(box), "track": None if still else tr})
        rest = [tr for tr in tracks if id(tr) not in used and (still or tr["share"] >= 0.6)]
        hs = [f_["box"][3] - f_["box"][1] for f_ in out] + [tr["box"][0][3] - tr["box"][0][1] for tr in rest]
        for tr in rest:
            box = [float(np.median([b_[k] for b_ in tr["box"]])) for k in range(4)]
            if box[3] - box[1] >= max(0.35 * max(hs), 0.05):
                out.append({"role": "found", "box": box, "track": None if still else tr})
        return out

    @staticmethod
    def face_at(f, t):
        """Where a face from clip_faces is at source time t."""
        return pic.track_box(f["track"], t) if f.get("track") else list(f["box"])

    def frame_times(self, c, lead, nf, tail):
        """Source time of every output frame of a video clip at a constant speed; None when the clip is a photo or
        is ramped, reversed or frozen (windows then stand still at the clip's middle)."""
        if probe(c["src"]).get("still") or c.get("ramp") or c.get("reverse") or c.get("freeze"):
            return None
        sp = float(c.get("speed", 1))
        return [c["in"] + (i - lead) / self.fpsf * sp for i in range(lead + nf + tail)]

    def mask_source(self, masks):
        """A window (or one per frame) as a filter source ffmpeg can read: binary PPMs written without any image
        library, named after their content (so the part cache sees a change)."""
        m8 = [np.clip(m_ * 255 + 0.5, 0, 255).astype(np.uint8) for m_ in masks]
        if all(np.array_equal(m8[0], x) for x in m8[1:]):
            m8 = m8[:1]
        hh, ww = m8[0].shape
        key = hashlib.sha256(b"".join(x.tobytes() for x in m8) + f"{ww}x{hh}".encode()).hexdigest()[:14]
        names = [os.path.join(self.tmp, f"win{key}.ppm")] if len(m8) == 1 else \
                [os.path.join(self.tmp, f"win{key}_{k:04d}.ppm") for k in range(len(m8))]
        for path, x in zip(names, m8):
            if not os.path.exists(path):
                tmp = f"{path}.{threading.get_ident()}"
                with open(tmp, "wb") as f:
                    f.write(b"P6\n%d %d\n255\n" % (ww, hh) + np.repeat(x[:, :, None], 3, axis=2).tobytes())
                os.replace(tmp, path)
        if len(m8) == 1:
            return f"movie='{names[0]}'"
        return (f"movie='{os.path.join(self.tmp, f'win{key}_%04d.ppm')}':f=image2,"
                f"settb=expr={self.fps.denominator}/{self.fps.numerator},setpts=N")

    def spot_cube(self):
        path = os.path.join(self.tmp, "spot.cube")
        if not os.path.exists(path):
            tmp = f"{path}.{threading.get_ident()}"
            pic.spot_cube(tmp, pic.SPOT["max"])
            os.replace(tmp, path)
        return path

    # ------------------------------------------------------------ a source that already carries a grade
    def pregrade(self, c):
        """(share of the look this clip gets 0..1, reason, measured?). The clip's "pregrade" wins over the film's;
        "auto" (the default) measures the source: see picture.pregrade_share."""
        v = c.get("pregrade", self.edl.get("pregrade", "auto"))
        keep_min = float(STYLE["grade"].get("pregrade", {}).get("keep_min", pic.PREGRADE["keep_min"]))
        if v is False:
            return 1.0, "set: camera original", False
        if v is True:
            return keep_min, "set: already graded", False
        if isinstance(v, (int, float)):
            return float(v), "set", False
        src = c["src"]
        if src in self._pg:
            return self._pg[src]
        p = probe(src)
        if c.get("log") or c.get("input_lut") or p["trc"] in ("arib-std-b67", "smpte2084"):
            self._pg[src] = (1.0, "log or HDR source: a camera file", False)
            return self._pg[src]
        # up to 12 frames from the middles of this source's clips in the edit (one for a photo)
        ts = [0.0] if p.get("still") else sorted({round((x["in"] + x.get("out", x["in"] + 0.08)) / 2, 2)
                                                  for x, _ in self.all_src_clips() if x["src"] == src})
        if len(ts) > 12:
            ts = [ts[int(round(k * (len(ts) - 1) / 11))] for k in range(12)]
        if not p.get("still") and len(ts) < 6:              # few clips: add frames spread over the spans they use
            spans = [(x["in"], x.get("out", x["in"] + 0.08)) for x, _ in self.all_src_clips() if x["src"] == src]
            ts = sorted(set(ts) | {round(a_ + (b_ - a_) * f_, 2) for a_, b_ in spans for f_ in (0.2, 0.8)})[:12]
        st, disk = None, None
        cdir = self.cache or cache_root()
        try:
            s_ = os.stat(src)
            os.makedirs(cdir, exist_ok=True)
            disk = os.path.join(cdir, "pregrade-" + hashlib.sha256(
                f"{os.path.abspath(src)}|{s_.st_size}|{s_.st_mtime_ns}|{ts}|2|{code_ver()}".encode()).hexdigest()[:32] + ".json")
            if self.cache and os.path.exists(disk):
                st = json.load(open(disk))
                self._used.add(disk)
        except (OSError, ValueError):
            disk = None
        if st is None:
            sw = 320
            sh = int(round(sw * p["h"] / p["w"] / 2)) * 2
            fr = []
            for t in ts:
                seek = [] if p.get("still") else ["-ss", f"{t:.3f}"]
                try:
                    raw = ff_raw(seek + ["-i", src, "-frames:v", "1", "-vf",
                                         f"scale={sw}:{sh}:flags=area:in_color_matrix={in_matrix(p)}:in_range={in_range(p)},format=rgb24",
                                         "-f", "rawvideo", "-"], "measuring " + os.path.basename(src))
                except EDLError:
                    raw = b""
                if len(raw) >= sw * sh * 3:
                    fr.append(np.frombuffer(raw[:sw * sh * 3], np.uint8).reshape(sh, sw, 3))
            st = pic.pregrade_stats(np.stack(fr)) if fr else {"frames": 0}
            st["mark"] = pic.editor_mark(src) if p.get("still") else None
            if disk:
                try:
                    json.dump(st, open(disk, "w"))
                except OSError:
                    pass
        P = dict(pic.PREGRADE, **{k: v_ for k, v_ in STYLE["grade"].get("pregrade", {}).items() if k in pic.PREGRADE})
        share, why = pic.pregrade_share(st, encoded=bool(p.get("encoded")), mark=st.get("mark"), P=P, camera=bool(p.get("camera")))
        self._pg[src] = (share, why, True)
        self._pgst = getattr(self, "_pgst", {})
        self._pgst[src] = st
        return self._pg[src]

    def pregrade_report(self):
        """One line per decision, said once: which sources read as already graded and what share of the look they
        get. Photos are counted together."""
        look0 = self.edl.get("look", "club")
        rows = {}
        for c, _, w_ in self.src_clips_where():
            if not self.looks.get(c.get("look") or look0):
                continue
            share, why, measured = self.pregrade(c)
            rows.setdefault(c["src"], (share, why, measured, w_))
        out = []
        low = [(s_, r) for s_, r in rows.items() if r[0] < 0.995 and r[2]]
        stills = [(s_, r) for s_, r in low if probe(s_).get("still")]
        n_st = sum(1 for s_ in rows if probe(s_).get("still"))
        for s_, r in low:
            if probe(s_).get("still") and len(stills) > 3:
                continue
            out.append(f"pre-grade: {os.path.basename(s_)} reads as already graded ({r[1]}): the look goes on at "
                       f"{r[0] * 100:.0f}% (LUT, saturation, halation, sharpening, vignette, and on video grain; black point "
                       "and face lift in full)")
        if len(stills) > 3:
            out.append(f"pre-grade: {len(stills)} of {n_st} photos read as already graded (black floor "
                       f"{min(self._pgst[s_]['floor'] for s_, _ in stills):.0f}-"
                       f"{max(self._pgst[s_]['floor'] for s_, _ in stills):.0f} where a camera JPEG in a dark room sits under 10): "
                       "the look goes on at " + ", ".join(f"{os.path.basename(s_)} {r[0] * 100:.0f}%" for s_, r in stills[:10])
                       + (f" and {len(stills) - 10} more" if len(stills) > 10 else ""))
        if stills and len(stills) < n_st and all(probe(s_).get("still") for s_ in rows):
            out.append(f"pre-grade: the photos disagree: {len(stills)} of {n_st} read as graded and get less of the look, "
                       f"the other {n_st - len(stills)} get all of it. Photos edited in one batch carry one grade whatever "
                       "their black floor: if these are such a batch, set \"pregrade\": true on the film so every photo "
                       "gets the same share (black point and face lifts still act; \"look\": \"none\" would switch the "
                       "face lifts off too)")
        if out:
            out.append("pre-grade: only a lifted (matte) black can be measured. A grade with deep blacks reads as a "
                       "camera original: say so with \"pregrade\": true (or a share 0-1) on the clip or the film; "
                       "\"pregrade\": false gives the full look")
        sets = sorted({f"{w_} {r[1]} ({r[0] * 100:.0f}%)" for s_, r in rows.items() if not r[2] and r[0] < 0.995 for w_ in [r[3]]})
        if sets:
            out.append("pre-grade: " + "; ".join(sets[:6]) + (f" and {len(sets) - 6} more" if len(sets) > 6 else ""))
        return out

    def look_for(self, c, look):
        """The look's numbers for this clip: as in style.json (and the edit's "looks"), with the look's own colour
        and texture scaled down when the source already carries a grade. Black point, face lift and the highlight
        ceiling are exposure, not look: they stay."""
        g = self.looks.get(look, {})
        if not g:
            return g
        k = self.pregrade(c)[0]
        if k >= 0.995:
            return g
        g = dict(g)
        g["strength"] = round(float(g.get("strength", 0)) * k, 4)
        g["saturation"] = round(1 + (float(g.get("saturation", 1)) - 1) * k, 4)
        g["sharpen"] = round(float(g.get("sharpen", 0)) * k, 3)
        # a photo has no moving grain of its own, whatever its grade: it keeps the look's grain in full, or a held
        # photo is a frozen frame among moving ones (measured: frame-to-frame change 0.01 against 0.11-0.20)
        if not probe(c["src"]).get("still"):
            g["grain"] = round(float(g.get("grain") or 0) * k, 2)
        g["vignette"] = round(float(g.get("vignette") or 0) * k, 4)
        if isinstance(g.get("halation"), dict):
            g["halation"] = dict(g["halation"], opacity=round(float(g["halation"].get("opacity", 0)) * k, 4))
        return g

    def exposure(self, c, look):
        """(black point 0..0.16, lift gamma 0.625..1, noise, black trim after the LUT 0..0.12, info) for a clip.
        The lift is shared across a "scene"; both black points are the clip's own. info: "local" = the clip's face
        box when the lift is applied around the face only (a dark face in a frame that is already bright: a
        whole-frame lift would wash the room out); "spots" = faces that get the local shadow lift because the
        whole-frame grade leaves them under grade.face_floor_aim (each with its window weight and the luma
        before and after); "held" = the black point and trim were eased so the face does not come out darker
        than it went in (a face only a few levels above the frame's black, which the local lift could not help)."""
        g = self.look_for(c, look)
        info = {"local": None, "held": None, "face": None, "spots": [], "left": []}
        if not g:
            return 0.0, 1.0, 0.0, 0.0, info
        m = self.sample(c)
        blk, fv, fy = m["blk"], m["fv"], m["fy"]
        sc = c.get("scene")
        mates = [m]
        if sc is not None:
            mates = [self.sample(x) for x, _ in self.all_src_clips() if x.get("scene") == sc and "out" in x] or [m]
            faces = [x for x in mates if x["fv"] is not None]
            fv = float(np.median([x["fv"] for x in faces])) if faces else None
            fy = float(np.median([x["fy"] for x in faces])) if faces else None
        T, sat0 = g.get("face_target", 115) / 255, float(g.get("saturation", 1))
        G = STYLE["grade"]
        bt = float(G.get("black_target", 10))

        def black(k):                                      # the clip's darkest 0.5% lands on black_target, never lifted
            return min(max((k - bt) / 245, 0.0), 0.16)

        # the face is measured with its scene's shared black, so every mate gets the same lift
        bs = black(float(np.median([x["blk"] for x in mates])))

        def face_after(gam):                               # brightest face channel after black point, lift and the
            v = max((fv / 255 - bs) / (1 - bs), 1e-4)      # saturation step that follows
            yl = max((min(fy, fv) / 255 - bs) / (1 - bs), 1e-4)
            v2 = float(self.lift(v, gam))
            yl2 = yl * v2 / v
            return yl2 + sat0 * (v2 - yl2)

        gam = 1.0
        if fv is not None:
            # A face that is already readable in the source is not pushed to the look's target: the lift then only
            # gives back what the black point takes. Reaching for the target from a face at 77 washed out a night
            # street shot (lift 0.63, haze over the sky). Full aim at or below lift_full_below, none from
            # lift_none_above (source face luma, 0-255).
            lo_f, hi_f = float(G.get("lift_full_below", 60)), float(G.get("lift_none_above", 75))
            wt = min(max((hi_f - fy) / max(hi_f - lo_f, 1), 0.0), 1.0)
            src_face = (min(fy, fv) + sat0 * (fv - min(fy, fv))) / 255
            T = min(T, wt * T + (1 - wt) * src_face)

        def solve(aim):
            lo, hi = 0.5, 1.0
            for _ in range(18):
                mid = (lo + hi) / 2
                lo, hi = (lo, mid) if face_after(mid) < aim else (mid, hi)
            return (lo + hi) / 2
        if fv is not None and face_after(1.0) < T:         # only ever brightens
            gam = 1 - 0.75 * (1 - solve(T))                # the reach for the target is applied at 75%: range 0.625-1
            back = min(src_face, T)                        # giving back what the black point took is applied in full
            if face_after(gam) < back:
                gam = max(solve(back), 0.625)
        b = black(blk)
        # what the black point, the lift and the LUT leave as this clip's black: trimmed back to 10/255 afterwards
        b2 = 0.0
        px = m.get("px")
        if px is not None and px.size:
            lum = np.array([0.2126, 0.7152, 0.0722], np.float32)
            p0 = px.astype(np.float32) / 255                       # (frames, h, w, 3), the source frame
            nfr, ph, pw, _ = p0.shape
            times = (m.get("times") or [c["in"]] * nfr)[:nfr]
            faces = self.clip_faces(c)
            if c.get("face") is False:                     # no face to expose the clip for; the faces the editor
                faces = [f_ for f_ in faces if f_["role"] == "faces"]      # listed still get their own local lift
            prim = next((f_ for f_ in faces if f_["role"] == "face"), None)

            def boxes_of(f_):                              # the face in each sampled frame (it moves)
                return [self.face_at(f_, t) for t in times]

            def med(yl_, bxs, tr=0.0):                     # its median luma in each sampled frame, 0-255
                return np.array([pic.box_median(np.clip((yl_[k] - tr) / (1 - tr), 0, 1), bxs[k]) for k in range(nfr)]) * 255
            pb = boxes_of(prim) if prim else None
            lut = self.lut_path(g["lut"]) if g.get("lut") and float(g.get("strength", 0)) > 0 else None
            tab = self.cube_table(lut) if lut else None
            # a dark face in a frame that is already bright: lift around the face, not the whole room
            if pb is not None and gam < 0.995:
                y0 = np.clip((p0 @ lum - b) / (1 - b), 0, 1)
                ymed, yface = float(np.median(y0)) * 255, float(np.median(med(y0, pb)))
                if ymed > 90 and ymed > yface + 15:
                    info["local"] = prim
            wmask = np.stack([self.face_window(ph, pw, bx) for bx in pb])[..., None] if info["local"] else None
            smask, SMAX = None, pic.SPOT["max"]

            def sim(bk):                                   # luma after black point, lifts and LUT; the trim it asks for
                x = np.clip((p0 - bk) / (1 - bk), 0, 1)
                if gam < 0.995:
                    v = x.max(-1, keepdims=True)
                    gain = self.lift(v, gam) / np.maximum(v, 1e-6)
                    x = x * (gain if wmask is None else 1 + wmask * (gain - 1))
                if smask is not None:                      # exactly what maskedmerge does with the spot cube
                    x = np.clip(x * (1 + smask * (pic.spot_gain(x, SMAX) - 1)), 0, 1)
                if tab is not None:
                    st = float(g["strength"])
                    x = self.apply_cube(tab, x) * st + x * (1 - st)
                yl_ = x @ lum
                return yl_, min(max((float(np.percentile(yl_, 0.5)) * 255 - bt) / 245, 0.0), 0.12)

            yl, b2 = sim(b)
            # what black point, frame-wide lift and LUT did to the picture as a whole (mean luma against the source)
            info["wide"] = round(float(np.clip((yl - b2) / (1 - b2), 0, 1).mean()) / max(float((p0 @ lum).mean()), 1e-4), 3)
            if prim and gam < 0.995 and info["wide"] >= 1.25:
                fb_ = prim["box"]
                area = (fb_[2] - fb_[0]) * (fb_[3] - fb_[1])
                if area < 0.012:
                    info["wide_small"] = round(area * 100, 1)
            # every face the whole-frame grade leaves under the floor gets a local shadow lift through a feathered
            # window: weights are solved face by face on the sampled frames, through the LUT and the trim
            aim = float(G.get("face_floor_aim", 0))
            if faces and aim > 0:
                src_y = p0 @ lum
                p1s = float(np.percentile(src_y, 1)) * 255
                cand = []
                for f_ in faces:
                    bxs = boxes_of(f_)
                    f_["src"] = round(float(np.median(med(src_y, bxs))))
                    hp = (prim["box"][3] - prim["box"][1]) if prim else 1.0
                    if f_["role"] == "found" and (c.get("faces") is False or (
                            f_["src"] < p1s + 8 and f_["box"][3] - f_["box"][1] < 0.5 * hp)):
                        # a face nobody listed that sits on the frame's black and is small beside the clip's own
                        # face: the detector is often wrong there, and a wrong window is a grey patch. Reported, not
                        # lifted (one at least half the size of the clip's face is taken as a person in the shot)
                        if c.get("faces") is not False:
                            info["left"].append({"box": [round(v, 3) for v in f_["box"]], "src": f_["src"]})
                        continue
                    cand.append((f_, bxs))
                wts = [0.0] * len(cand)
                # a listed box on video that the detector never confirms: the window cannot follow anyone, and if
                # the box is a guess it lifts a patch of wall. Half strength, and said
                seen_any = bool(self.face_tracks(c)) or Render._det not in (None, (None, None))
                unseen = [f_["role"] in ("face", "faces") and not f_.get("track") and not probe(c["src"]).get("still")
                          and seen_any and c.get("out", c["in"]) - c["in"] > 0.3 for f_, _ in cand]

                def build():
                    return np.stack([pic.face_mask(ph, pw, [(bxs[k], w_ / SMAX) for (_, bxs), w_ in zip(cand, wts) if w_ > 0])
                                     for k in range(nfr)])[..., None]
                for j, (f_, bxs) in enumerate(cand):
                    now = float(np.median(med(yl, bxs, b2)))
                    f_["graded"] = round(now)
                    if now >= aim - 0.5:
                        continue
                    top = SMAX * (0.5 if unseen[j] else 1.0)
                    lo, hi = 0.0, top
                    for _ in range(7):
                        wts[j] = (lo + hi) / 2
                        smask = build()
                        ym, bm = sim(b)
                        lo, hi = (wts[j], hi) if float(np.median(med(ym, bxs, bm))) < aim else (lo, wts[j])
                    wts[j] = round(hi, 3)
                    if unseen[j]:
                        info.setdefault("unseen", []).append([round(v, 3) for v in f_["box"]])
                yl0, b20 = yl, b2

                def ring_rise(j, y_now, b_now):             # how far the face's surroundings rise with it, 0-255
                    bxs = cand[j][1]
                    out = []
                    for k in range(nfr):
                        rm = pic.ring_mask(ph, pw, bxs[k], others=[o[1][k] for i_, o in enumerate(cand) if i_ != j])
                        if rm.sum() >= 12:
                            out.append(float(np.median(np.clip((y_now[k][rm] - b_now) / (1 - b_now), 0, 1))
                                             - np.median(np.clip((yl0[k][rm] - b20) / (1 - b20), 0, 1))) * 255)
                    return float(np.median(out)) if out else 0.0
                hmax = float(G.get("halo_max", 0))
                held = [False] * len(cand)
                if any(wts) and hmax > 0:
                    # the lift is held back where it would raise the surroundings of the face by more than
                    # grade.halo_max levels: a face lifted out of a wall as dark as itself takes the wall with it,
                    # and that glow is worse than a dim face (measured: a wall at 16 went to 35 around a head)
                    for j in range(len(cand)):
                        if wts[j] <= 0:
                            continue
                        smask = build()
                        ym, bm = sim(b)
                        if ring_rise(j, ym, bm) <= hmax:
                            continue
                        lo, hi = 0.0, wts[j]
                        for _ in range(6):
                            wts[j] = (lo + hi) / 2
                            smask = build()
                            ym, bm = sim(b)
                            lo, hi = (wts[j], hi) if ring_rise(j, ym, bm) <= hmax else (lo, wts[j])
                        wts[j] = round(lo, 3)
                        held[j] = True
                if any(wts):
                    smask = build()
                    yl, b2 = sim(b)
                    for j, ((f_, bxs), w_) in enumerate(zip(cand, wts)):
                        if w_ > 0 or held[j]:
                            info["spots"].append({"face": f_, "w": w_, "from": f_["graded"], "held": held[j],
                                                  "to": round(float(np.median(med(yl, bxs, b2)))),
                                                  "ring": round(ring_rise(j, yl, b2))})
                else:
                    smask = None
            if pb is not None:
                info["face"] = [round(float(np.median(med(p0 @ lum, pb)))), round(float(np.median(med(yl, pb, b2))))]
            if pb is not None and (b > 0.002 or b2 > 0.002):
                # never hand a face back darker than it came in: when it sits so close to the frame's black that
                # the black point takes more from it than the lifts return, ease the black point and the trim
                before = med(p0 @ lum, pb)
                # judged on the brighter half of the sampled frames: in the darker ones the face may have left the
                # box, and the box then reads background
                sel = before >= np.median(before)
                # a face that stays comfortably readable (face_keep) may lose a few levels to the black point:
                # easing the black for it would trade a clean black for nothing the viewer can see
                floor = np.minimum(before - 1.0, float(G.get("face_keep", 50)))
                if (med(yl, pb, b2)[sel] < floor[sel]).any():
                    lo, hi = 0.0, 1.0
                    for _ in range(9):
                        mid = (lo + hi) / 2
                        ym, bm = sim(mid * b)
                        lo, hi = (mid, hi) if (med(ym, pb, mid * bm)[sel] >= floor[sel]).all() else (lo, mid)
                    yl, bm = sim(lo * b)
                    b, b2 = lo * b, lo * bm
                    info["face"][1] = round(float(np.median(med(yl, pb, b2))))
                    info["held"] = {"face": round(float(np.median(before[sel]))), "black": round(float(np.percentile(yl, 0.5)) * 255 - b2 * 255)}
        return b, gam, m["noise"], b2, info

    def grade(self, c, look, tw=1920, th=1080, vig=True, canvas_box=None, pix="yuv420p", span=None):
        """Filters from BT.709 YUV to graded BT.709 8-bit YUV. tw x th = the frame being graded (the halation blur
        is sized from it); vig=False for split/grid cells, which would each get their own dark corners. span =
        (lead, frames, tail) of a video clip, so the face windows can follow the faces frame by frame."""
        g = self.look_for(c, look)
        if not g:
            return [f"format={pix}"], ""
        b, gam, noise, b2, info = self.exposure(c, look)
        mode = c.get("denoise")
        noisy = noise > STYLE["grade"]["noisy_above"] or gam < 0.75
        if mode is None:
            mode = "strong" if noisy else "look"
        dn = {"off": None, "light": "hqdn3d=2:2:4:4", "strong": "hqdn3d=4:4:6:6", "hero": "nlmeans=s=4:p=5:r=9",
              "look": ("hqdn3d=" + g["denoise"]) if g.get("denoise") else None}[mode]
        f = [dn] if dn else []
        f.append("scale=in_color_matrix=bt709:in_range=tv,format=gbrp16le")
        if b > 0.002:
            f.append(f"colorlevels=rimin={b:.4f}:gimin={b:.4f}:bimin={b:.4f}")
        # where a face is in the frame being graded, on every frame of it: a photo is graded on its canvas before
        # the move (the windows travel with the picture); in a video clip the windows follow the tracked faces
        times = self.frame_times(c, *span) if span and canvas_box is None else None
        mid = [(c["in"] + c.get("out", c["in"])) / 2]
        mw, mh = max(tw // 8, 16), max(th // 8, 16)

        def place(f_, t):
            box = self.face_at(f_, t)
            return canvas_box(box) if canvas_box is not None else self.out_box(c, box, tw=tw, th=th, cell=not vig)
        moving = times is not None and any(f_.get("track") for f_ in [info["local"]] + [s_["face"] for s_ in info["spots"]] if f_)
        ts = times if moving else mid
        local = None
        if gam < 0.995 and info["local"]:
            local = [place(info["local"], t) for t in ts]
            if any(o is None for o in local):
                local = None
        if gam < 0.995 and local:
            # the lift through a soft window on the face
            src_ = self.mask_source([self.face_window(mh, mw, o) for o in local])
            f.append(f"split[la][lb];[lb]lut3d='{self.lift_cube(gam)}'[lc];{src_},"
                     f"scale={tw}:{th}:flags=bicubic,format=gbrp16le[lm];[la][lc][lm]maskedmerge")
        elif gam < 0.995:
            f.append(f"lut3d='{self.lift_cube(gam)}'")
        nspot = 0
        if info["spots"]:
            SMAX = pic.SPOT["max"]
            per = [[(o, s_["w"] / SMAX) for s_ in info["spots"] for o in [place(s_["face"], t)] if o] for t in ts]
            nspot = max(len(x) for x in per)
            if nspot:
                src_ = self.mask_source([pic.face_mask(mh, mw, x) for x in per])
                f.append(f"split[sa][sb];[sb]lut3d='{self.spot_cube()}'[sc];{src_},"
                         f"scale={tw}:{th}:flags=bicubic,format=gbrp16le[sm];[sa][sc][sm]maskedmerge")
        if g.get("curves"):
            f.append(f"curves=all='{g['curves']}'")
        lut = self.lut_path(g["lut"]) if g.get("lut") else None
        if lut and float(g.get("strength", 0)) > 0:
            # blend: first input * opacity + second * (1 - opacity); the LUT branch goes first so strength = LUT share
            f.append(f"split[ga][gb];[gb]lut3d='{lut}'[gc];[gc][ga]blend=all_mode=normal:all_opacity={g['strength']}")
        hal = g.get("halation") or {}
        if float(hal.get("opacity", 0)) > 0:
            # soft warm glow around lights: what is brighter than the threshold (per channel), blurred at quarter
            # size, tinted and screened back. Before the ceiling, so it cannot push anything past 245
            qw, qh = max(tw // 8 * 2, 16), max(th // 8 * 2, 16)
            tr, tg, tb_ = hal.get("tint", [1.0, 0.45, 0.22])
            thr = min(max(float(hal.get("threshold", 0.55)), 0.05), 0.95)
            f.append(f"split[hm][hh];[hh]scale={qw}:{qh}:flags=bilinear,curves=all='0/0 {thr:.3f}/0 1/1',"
                     f"gblur=sigma={float(hal.get('sigma', 7)) * th / 1080:.2f},"
                     f"colorchannelmixer=rr={tr}:gg={tg}:bb={tb_},scale={tw}:{th}:flags=bilinear[hs];"
                     f"[hm][hs]blend=all_mode=screen:all_opacity={float(hal['opacity']):.3f}")
        # last in RGB: trim the black the lift and the LUT left back to the black target, and roll highlights off under 245
        kn, ce = self.KNEE, self.CEIL
        x = f"clip((val/maxval-{b2:.4f})/{1 - b2:.4f},0,1)"
        e = f"maxval*if(gt({x},{kn}),{kn}+{ce - kn:.4f}*tanh(({x}-{kn})/{ce - kn:.4f}),{x})"
        f.append(f"lutrgb=r='{e}':g='{e}':b='{e}'")
        f.append(f"scale=out_color_matrix=bt709:out_range=tv:sws_dither=ed,format={pix}")
        sat = float(g.get("saturation", 1))
        if abs(sat - 1) > 0.004:
            f.append(f"hue=s={sat:.3f}")
        sh = float(g.get("sharpen", 0))
        if sh > 0.01 and not noisy and mode != "strong":
            f.append(f"unsharp=5:5:{sh}:5:5:0")
        if g.get("deband") or gam < 0.75:
            f.append("deband=1thr=0.02:2thr=0.02:3thr=0.02:range=16:blur=1")
        # grain is not put on here any more: per-pixel noise on each clip did not survive the delivery encode (a fifth
        # of it was left in the master). It goes on once, over the joined film, as a coarser plate: grain_over()
        vg = float(g.get("vignette") or 0)
        if vg > 0.001 and vig:
            f.append(f"vignette=angle={vg:.4f}")
        note = (f"black {b * 255:.0f} lift {gam:.2f}" + (" around the face only (bright frame)" if gam < 0.995 and local else "")
                + (f", whole picture x{info['wide']:.2f}" if info.get("wide", 1) >= 1.2 else "")
                + (f" trim {b2 * 255:.0f}" if b2 > 0.002 else "")
                + (f" face {info['face'][0]}>{info['face'][1]}" if info.get("face") else "")
                + (" noisy" if noise > STYLE["grade"]["noisy_above"] else ""))
        if nspot:
            note += (f" +local lift on {len(info['spots'])} face(s) (" + ", ".join(
                f"{s_['from']}>{s_['to']}" + ("" if s_["face"]["role"] != "found" else " found")
                + (" at full strength" if s_["w"] >= pic.SPOT["max"] - 0.01 else "")
                + (" held back, its surroundings would glow" if s_.get("held") else "")
                + (" box not confirmed by the detector" if [round(v, 3) for v in s_["face"]["box"]] in info.get("unseen", []) else "")
                + (f", surroundings +{s_['ring']}" if s_.get("ring", 0) >= 4 else "") for s_ in info["spots"]) + ")"
                + (", windows follow the faces" if moving else ""))
        for bx in info.get("unseen", []):
            warn(f"faces: {os.path.basename(c['src'])} {c['in']:.2f}-{c.get('out', c['in']):.2f} s: the detector never finds a face "
                 f"in the listed box {json.dumps(bx)}, so its local lift stands still and is applied at half strength. If "
                 "the box is a guess it lifts a patch of wall, and if the person moves the window stays behind: look at a "
                 "still of the start and the end of the clip, or take the box out")
        if info.get("wide_small"):
            warn(f"exposure: {os.path.basename(c['src'])}: the whole picture is brightened {round((info['wide'] - 1) * 100)}% for a "
                 f"\"face\" box that is {info['wide_small']}% of the frame. If the shot is not about that face alone, move the box "
                 "to \"faces\" and set \"face\": false: the face then gets the local lift only and the picture stays as it is")
        for l_ in info["left"]:                            # said by the levels check, with what it measured
            self._left.add((c["src"], tuple(l_["box"])))
        if info["held"]:
            note += (f" BLACK EASED to keep the face at its source level ({info['held']['face']}): the face sits close "
                     f"to the frame's black, so this shot's black stays near {info['held']['black']}. Prefer a take with "
                     "light on the face")
        return f, note

    # ------------------------------------------------------------ photos
    def check_move(self, c, where):
        """Validate a photo's "move" and "keep" (shape only: the framing is worked out in still_geo)."""
        def box_ok(b):
            return (isinstance(b, list) and len(b) == 4 and all(isinstance(x, (int, float)) and not isinstance(x, bool)
                    and 0 <= x <= 1 for x in b) and b[2] > b[0] and b[3] > b[1])
        k = c.get("keep")
        if k is not None and k is not False and not box_ok(k):
            raise EDLError(f"{where}: keep must be [x0, y0, x1, y1] with 0..1 values of the photo (what the framing "
                           "may never crop), or false (frame on the centre, ignore faces)")
        mv = c.get("move")
        if mv is None:
            return
        if isinstance(mv, str):
            mv = {"type": mv}
        if not isinstance(mv, dict):
            raise EDLError(f"{where}: move must be one of {', '.join(MOVES[:-1])} or an object such as "
                           "{\"type\": \"push\", \"amount\": 0.08, \"to\": \"face\"}")
        self.check_keys(mv, MOVE_KEYS, where + ".move", "move")
        ty = mv.get("type", "path" if ("from" in mv or "to" in mv) else "hold")
        if ty not in MOVES:
            raise EDLError(f"{where}: unknown move \"{ty}\". Allowed: {', '.join(MOVES)}")
        self.num(mv, "amount", where + ".move", above=0, hi=45 if ty == "rotate" else 3)
        self.num(mv, "tight", where + ".move", lo=1.2, hi=12)
        if mv.get("ease", "auto") not in EASES:
            raise EDLError(f"{where}: move ease must be one of {', '.join(EASES)}")
        if mv.get("dir", "right") not in ("left", "right", "up", "down"):
            raise EDLError(f"{where}: move dir must be left, right, up or down (the way the camera travels)")
        for k_ in ("from", "to"):
            v = mv.get(k_)
            if v is not None and v not in ("full", "face", "center") and not box_ok(v):
                raise EDLError(f"{where}: move \"{k_}\" must be \"full\", \"face\", \"center\" or a box [x0, y0, x1, y1] "
                               "with 0..1 values of the photo")
        r = mv.get("rotate")
        if r is not None and not (isinstance(r, list) and len(r) == 2 and all(
                isinstance(x, (int, float)) and not isinstance(x, bool) and -45 <= x <= 45 for x in r)):
            raise EDLError(f"{where}: move rotate must be [start, end] in degrees, each between -45 and 45")
        at = mv.get("at")
        if at is not None:
            at = at if isinstance(at, list) else [at]
            if ty != "punch":
                raise EDLError(f"{where}: move \"at\" is the time of a punch; it has no meaning on \"{ty}\"")
            if not at or len(at) > 4 or not all(isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0 for x in at) \
                    or any(b <= a for a, b in zip(at, at[1:])):
                raise EDLError(f"{where}: move at must be seconds after the photo comes on (one, or up to four rising)")

    def still_faces(self, src):
        """Face boxes of a photo, 0..1 of the picture as displayed, largest first. [] when it has none or when the
        detector is not installed (said once). Kept in the part cache: detection runs once per photo."""
        if src in self._sfaces:
            return self._sfaces[src]
        st = os.stat(src)
        disk = None
        cdir = self.cache or cache_root()
        try:
            os.makedirs(cdir, exist_ok=True)
            disk = os.path.join(cdir, "faces-" + hashlib.sha256(
                f"{os.path.abspath(src)}|{st.st_size}|{st.st_mtime_ns}|2|{code_ver()}".encode()).hexdigest()[:32] + ".json")
            if self.cache and os.path.exists(disk):
                self._used.add(disk)
                self._sfaces[src] = json.load(open(disk))
                return self._sfaces[src]
        except (OSError, ValueError):
            disk = None
        boxes = []
        try:
            d = self.detector()
            if not d:
                warn("photo framing: without the face detector photos are framed on their centre or on the clip's "
                     "\"face\" box (set \"keep\" or \"focus\" by eye where a head is cut)")
                disk = None
            else:
                fr = d[0].frames(src, [0], w=960)
                boxes = [b for b, _ in d[1].all(fr[0])] if fr else []
        except Exception as ex:                             # framing falls back to the centre; never stop a render
            warn(f"photo framing: face detection failed ({type(ex).__name__}); photos are framed on their centre")
            disk = None
        if disk:
            try:
                json.dump(boxes, open(disk, "w"))
            except OSError:
                pass
        self._sfaces[src] = boxes
        return boxes

    @staticmethod
    def still_at(g, i):
        """The camera on frame i of a photo clip: (cx, cy, half width, angle in degrees), stage pixels."""
        for n0, n1, a, b, ease in g["segs"]:
            if i <= n1 or (n0, n1) == g["segs"][-1][:2]:
                P = min(max((i - n0) / max(n1 - n0, 1), 0.0), 1.0)
                E = {"linear": P, "inout": P * P * (3 - 2 * P), "in": P * P, "out": 1 - (1 - P) ** 2}[ease]
                return (a[0] + (b[0] - a[0]) * E, a[1] + (b[1] - a[1]) * E, a[2] * (b[2] / a[2]) ** E, a[3] + (b[3] - a[3]) * E)

    def still_box(self, g, i, stage=False):
        """What frame i shows: [x0, y0, x1, y1] as 0..1 of the photo (or stage pixels), turning ignored."""
        cx, cy, hw, _ = self.still_at(g, i)
        hh = hw / g["A"]
        if stage:
            return [cx - hw, cy - hh, cx + hw, cy + hh]
        p = probe(g["src"])
        return [round((cx - hw - g["ox"]) / p["w"], 4), round((cy - hh - g["oy"]) / p["h"], 4),
                round((cx + hw - g["ox"]) / p["w"], 4), round((cy + hh - g["oy"]) / p["h"], 4)]

    def still_geo(self, c, tw, th, cell=False, nf=None):
        """Where the camera is on every frame of a photo clip. The "stage" is the picture the camera looks at, in
        photo pixels: the photo itself ("cover"), or the photo whole on a film-shaped backdrop ("pillar", "blur").
        A framing is (centre x, centre y, half width, angle); its height follows the film's shape. Framings keep
        the "keep" box (heads, with room above them) inside the frame wherever that is possible."""
        p = probe(c["src"])
        fps = self.fpsf
        n = int(nf or max(1, round((c["out"] - c["in"]) * fps)))
        key = (c["src"], json.dumps([c.get(k) for k in ("move", "keep", "face", "faces", "fit", "focus", "focus_y", "subject")]), n, tw, th, cell)
        if key in self._sgeo:
            return self._sgeo[key]
        pw, ph, A = float(p["w"]), float(p["h"]), tw / th
        name = os.path.basename(c["src"])
        turned = (ph > pw * 1.1 and tw > th) or (pw > ph * 1.1 and th > tw)
        fit = c.get("fit") or ("blur" if turned and not cell else "cover")
        if fit == "cover":
            SW, SH, ox, oy = pw, ph, 0.0, 0.0
        else:
            SW, SH = (ph * A, ph) if pw / ph < A else (pw, pw / A)
            ox, oy = (SW - pw) / 2, (SH - ph) / 2
        hwF = min(SW / 2, SH * A / 2)

        def st(b):                                         # a box of the photo -> stage pixels
            return [b[0] * pw + ox, b[1] * ph + oy, b[2] * pw + ox, b[3] * ph + oy]
        det = self.still_faces(c["src"]) if c.get("keep") is not False else []
        main = c["face"] if isinstance(c.get("face"), list) else (det[0] if det else None)
        subj = c.get("subject") or []                      # what the shot is about besides the faces
        subj = [subj] if subj and not isinstance(subj[0], list) else subj
        HEAD = 0.8                                         # room kept above a face box, in face heights: hair, a hat or
        keep = None                                        # a hood (0.55 cut hoods and beanies at the frame top)
        heads = []
        if isinstance(c.get("keep"), list):
            keep = c["keep"]
        elif c.get("keep") is None:
            listed = [list(b) for b in (c.get("faces") or [])]     # faces the editor listed: the shot is about them too
            fb = list(det) + ([c["face"]] if isinstance(c.get("face"), list) else []) + listed
            if fb:
                big = max(b[3] - b[1] for b in fb)
                for b in fb:
                    w_, h_ = b[2] - b[0], b[3] - b[1]
                    if h_ >= 0.35 * big or b in listed:    # a far smaller face is a passer-by or a poster
                        heads.append([max(b[0] - 0.3 * w_, 0), max(b[1] - HEAD * h_, 0), min(b[2] + 0.3 * w_, 1), min(b[3] + 0.3 * h_, 1)])
                keep = [min(h[0] for h in heads), min(h[1] for h in heads), max(h[2] for h in heads), max(h[3] for h in heads)]
        if subj and c.get("keep") is not False:            # the subject joins what the framing may never crop
            ub = subj + ([keep] if keep else [])
            keep = [min(b[0] for b in ub), min(b[1] for b in ub), max(b[2] for b in ub), max(b[3] for b in ub)]
        keep = st(keep) if keep else None
        hard = None                                        # the faces themselves, without the room around them
        fb_ = (list(det) + ([c["face"]] if isinstance(c.get("face"), list) else [])
               + [list(b) for b in (c.get("faces") or [])]) if c.get("keep") is None else []
        if fb_:
            big_ = max(b[3] - b[1] for b in fb_)
            fb_ = [b for b in fb_ if b[3] - b[1] >= 0.35 * big_ or b in [list(x) for x in (c.get("faces") or [])]]
            hard = st([min(b[0] for b in fb_), min(b[1] for b in fb_), max(b[2] for b in fb_), max(b[3] for b in fb_)])
        elif keep and not subj:
            hard = keep
        must = None                                        # what the editor named: an explicit "keep" and the "subject"
        named = ([c["keep"]] if isinstance(c.get("keep"), list) else []) + list(subj) \
            + ([list(b) for b in (c.get("faces") or [])] if c.get("keep") is None else [])
        if named:
            must = st([min(b[0] for b in named), min(b[1] for b in named), max(b[2] for b in named), max(b[3] for b in named)])
        mainc = None
        if main:
            m_ = st(main)
            mainc = ((m_[0] + m_[2]) / 2, (m_[1] + m_[3]) / 2)
        if subj and keep:                                  # a move aims at everything the shot is about, not at one face
            mainc = ((keep[0] + keep[2]) / 2, (keep[1] + keep[3]) / 2)

        def clamp(F):
            cx, cy, hw, ang = F
            a = math.radians(ang)
            hw = min(hw, hwF)
            for _ in range(2):
                hh = hw / A
                ex, ey = hw * abs(math.cos(a)) + hh * abs(math.sin(a)), hw * abs(math.sin(a)) + hh * abs(math.cos(a))
                k_ = min(1.0, (SW / 2) / ex, (SH / 2) / ey)
                hw *= k_
            hh = hw / A
            ex, ey = hw * abs(math.cos(a)) + hh * abs(math.sin(a)), hw * abs(math.sin(a)) + hh * abs(math.cos(a))
            return (min(max(cx, ex), SW - ex), min(max(cy, ey), SH - ey), hw, ang)

        def keepfit(F, box=None):
            box = box or keep
            if not box:
                return clamp(F)
            cx, cy, hw, ang = F
            hh = hw / A
            kx0, ky0, kx1, ky1 = box
            cx = (kx0 + kx1) / 2 if kx1 - kx0 > 2 * hw else min(max(cx, kx1 - hw), kx0 + hw)
            cy = (ky0 + ky1) / 2 if ky1 - ky0 > 2 * hh else min(max(cy, ky1 - hh), ky0 + hh)
            return clamp((cx, cy, hw, ang))

        def crops(F):                                      # does this framing cut into a face?
            if not hard:
                return False
            x0, y0, x1, y1 = F[0] - F[2], F[1] - F[2] / A, F[0] + F[2], F[1] + F[2] / A
            return hard[0] < x0 - 1 or hard[1] < y0 - 1 or hard[2] > x1 + 1 or hard[3] > y1 + 1

        fbs = [st(b) for b in fb_]                         # each face on its own
        mbox = st(main) if main else None

        def count(F):                                      # (faces whole, faces cut by the frame edge)
            x0, y0, x1, y1 = F[0] - F[2], F[1] - F[2] / A, F[0] + F[2], F[1] + F[2] / A
            whole = [b for b in fbs if b[0] >= x0 - 1 and b[2] <= x1 + 1 and b[1] >= y0 - 1 and b[3] <= y1 + 1]
            cut = [b for b in fbs if b not in whole and b[2] > x0 + 1 and b[0] < x1 - 1 and b[3] > y0 + 1 and b[1] < y1 - 1]
            return whole, cut

        def best(F):
            """When the faces do not all fit: slide the frame to where it holds the most face whole and cuts none
            in half (a face left out reads as a crop; a face cut at the edge reads as a mistake)."""
            if not fbs or not crops(F):
                return F
            hw, hh = F[2], F[2] / A
            xs = {F[0]} | {b[0] - 0.12 * (b[2] - b[0]) + hw for b in fbs} | {b[2] + 0.12 * (b[2] - b[0]) - hw for b in fbs}
            ys = {F[1]} | {b[1] - 0.5 * (b[3] - b[1]) + hh for b in fbs} | {b[3] + 0.2 * (b[3] - b[1]) - hh for b in fbs}
            top = None
            for cx in xs:
                for cy in ys:
                    Fc = clamp((cx, cy, hw, 0.0))
                    whole, cut = count(Fc)
                    ar = lambda b: (b[2] - b[0]) * (b[3] - b[1])
                    sc_ = sum(ar(b) * (1.5 if b == mbox else 1.0) for b in whole) - 2 * sum(ar(b) for b in cut)
                    key_ = (round(sc_, 1), -abs(Fc[0] - F[0]) - abs(Fc[1] - F[1]))
                    if top is None or key_ > top[0]:
                        top = (key_, Fc)
            return top[1]
        cellfit = None
        auto_base = best(keepfit((SW / 2, SH / 2, hwF, 0.0)))
        if fit == "cover" and ("focus" in c or "focus_y" in c):
            hhF = hwF / A
            base = clamp((hwF + (SW - 2 * hwF) * float(c.get("focus", 0.5)), hhF + (SH - 2 * hhF) * float(c.get("focus_y", 0.5)), hwF, 0.0))
        else:
            base = auto_base
        if fbs:
            whole, cut = count(base)
            ax = "x" if SW - 2 * hwF > SH - 2 * hwF / A else "y"
            span = (max(b[2] for b in fbs) - min(b[0] for b in fbs)) / SW if ax == "x" else (max(b[3] for b in fbs) - min(b[1] for b in fbs)) / SH
            cellfit = {"n": len(fbs), "whole": len(whole), "cut": len(cut), "axis": ax, "span": span,
                       "show": 2 * hwF / SW if ax == "x" else 2 * hwF / A / SH, "focus_better": None,
                       "boxes": [[round((b[0] - ox) / pw, 3), round((b[1] - oy) / ph, 3), round((b[2] - ox) / pw, 3),
                                  round((b[3] - oy) / ph, 3)] for b in fbs]}
            if base != auto_base:
                w2, c2 = count(auto_base)
                if (len(c2), -len(w2)) < (len(cut), -len(whole)):
                    cellfit["focus_better"] = (len(w2), len(c2), (auto_base[0] - hwF) / max(SW - 2 * hwF, 1e-9) if ax == "x"
                                               else (auto_base[1] - hwF / A) / max(SH - 2 * hwF / A, 1e-9))

        def zoom(F, z, toward=None, fitk=True):
            cx, cy, hw, ang = F
            if toward:
                cx, cy = toward[0] + (cx - toward[0]) / z, toward[1] + (cy - toward[1]) / z
            F2 = (cx, cy, hw / z, ang)
            return keepfit(F2) if fitk else clamp(F2)

        mv = c.get("move") or "hold"
        mv = {"type": mv} if isinstance(mv, str) else dict(mv)
        ty = mv.get("type", "path" if ("from" in mv or "to" in mv) else "hold")
        dur = n / fps
        auto = "amount" not in mv
        amt = float(mv.get("amount", {"rotate": 1.6, "punch": 0.15}.get(ty, min(max(0.03 * dur + 0.02, 0.04), 0.14))))
        notes = []

        def framing(spec):
            if spec in (None, "full"):
                return base
            if spec == "center":
                return clamp((SW / 2, SH / 2, hwF, 0.0))
            if spec == "face":
                if not main:
                    notes.append("no face found for \"face\": framed on the centre (give the clip a \"face\" box)")
                    return zoom(base, 1.25, fitk=False)
                m_ = st(main)
                fh = (m_[3] - m_[1]) * float(mv.get("tight", 3.0))
                head = [m_[0] - 0.3 * (m_[2] - m_[0]), m_[1] - 0.55 * (m_[3] - m_[1]), m_[2] + 0.3 * (m_[2] - m_[0]), m_[3] + 0.3 * (m_[3] - m_[1])]
                return keepfit((mainc[0], mainc[1] + 0.12 * (m_[3] - m_[1]), max(fh * A / 2, (head[2] - head[0]) / 2), 0.0), head)
            b = st(spec)
            return clamp(((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, max((b[2] - b[0]) / 2, (b[3] - b[1]) * A / 2), 0.0))

        def limited(z):                                    # an unasked amount never pushes a head out of frame
            if auto and keep:
                zf = min(2 * base[2] / max(keep[2] - keep[0], 1), 2 * base[2] / A / max(keep[3] - keep[1], 1))
                return max(min(z, zf), 1.03)
            return z
        dx, dy = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}[mv.get("dir", "right")]
        toward = None if mv.get("to") == "center" else mainc
        ks = None                                          # [(frame, framing)] for a punch
        if ty == "hold":
            F0 = F1 = base
        elif ty in ("push", "pull"):
            z = limited(1 + amt)
            F0, F1 = framing(mv.get("from")), None
            F1 = framing(mv["to"]) if isinstance(mv.get("to"), list) else zoom(F0, z, toward)
            if ty == "pull":
                F0, F1 = F1, F0
        elif ty in ("pan", "drift"):
            z1 = limited(1 + amt)
            z0 = z1 if ty == "pan" else 1 + (z1 - 1) * 0.4
            hw0, hw1 = base[2] / z0, base[2] / z1
            # room to travel: what the tighter framing leaves free, each way from where the photo is framed
            tx, ty_ = (SW - 2 * hw0) * abs(dx), (SH - 2 * hw0 / A) * abs(dy)
            if ty == "drift":
                tx, ty_ = min(tx, 2 * (base[2] - hw0) + 1e-9), min(ty_, 2 * (base[2] - hw0) / A + 1e-9)
            F0 = keepfit((base[0] - dx * tx / 2, base[1] - dy * ty_ / 2, hw0, 0.0))
            F1 = keepfit((base[0] + dx * tx / 2, base[1] + dy * ty_ / 2, hw1, 0.0))
            if ty == "pan" and abs(F1[0] - F0[0]) + abs(F1[1] - F0[1]) < 0.004 * SW:
                notes.append("has no room to pan that way without cutting a head, so it does not move: raise "
                             "\"amount\", pan the other axis, or set \"keep\": false")
            if ty == "drift" and toward:
                F1 = keepfit((F1[0] + (toward[0] - base[0]) * (1 - 1 / z1), F1[1] + (toward[1] - base[1]) * (1 - 1 / z1), hw1, 0.0))
        elif ty == "rotate":
            s_ = -1 if mv.get("dir") in ("left", "up") else 1
            F0 = keepfit((base[0], base[1], base[2] / 1.03, -s_ * amt / 2))
            F1 = keepfit((base[0], base[1], base[2] / 1.07, s_ * amt / 2))
        elif ty == "punch":
            at = mv.get("at", dur / 2)
            at = at if isinstance(at, list) else [at]
            ks, F = [(0, framing(mv.get("from")))], framing(mv.get("from"))
            for j, t_ in enumerate(at):
                k_ = int(round(t_ * fps))
                if not 0 < k_ < n:
                    notes.append(f"punch at {t_}s falls outside the {dur:.2f}s the photo is on screen: left out")
                    continue
                # an unasked size is shared out so that all the jumps together keep the heads and the subject in
                F = framing(mv["to"]) if isinstance(mv.get("to"), list) and j == len(at) - 1 else \
                    zoom(F, max(limited((1 + amt) ** len(at)) ** (1 / len(at)), 1.0) if auto else 1 + amt, toward)
                ks.append((k_, F))
            F0, F1 = ks[0][1], ks[-1][1]
        else:                                              # "path": explicit start and end
            F0, F1 = framing(mv.get("from")), framing(mv.get("to"))
        if mv.get("rotate") and ty != "punch":
            F0, F1 = clamp(F0[:3] + (float(mv["rotate"][0]),)), clamp(F1[:3] + (float(mv["rotate"][1]),))
        ease = mv.get("ease", "auto")
        if ease == "auto":                                 # a short shot is cut into and out of while it moves; a
            ease = "linear" if dur < 2.0 else "inout"      # long one settles
        if ks:
            segs = [(k0, k1 - 1 if j + 1 < len(ks) else n - 1, F, F, "linear")
                    for j, ((k0, F), k1) in enumerate(zip(ks, [k for k, _ in ks[1:]] + [n]))]
        else:
            segs = [(0, n - 1, F0, F1, ease)]
        z0, z1 = hwF / F0[2], hwF / F1[2]
        if ty == "hold":
            desc = "hold"
        else:
            desc = f"{ty} {z0:.2f}>{z1:.2f}x"
            if abs(F1[0] - F0[0]) > 0.004 * SW or abs(F1[1] - F0[1]) > 0.004 * SH:
                desc += f" travel {(F1[0] - F0[0]) / (2 * F0[2]) * 100:+.0f}%,{(F1[1] - F0[1]) / (2 * F0[2] / A) * 100:+.0f}%"
            if F0[3] or F1[3]:
                desc += f" turn {F0[3]:+.1f}>{F1[3]:+.1f} deg"
            if ty == "punch":
                desc += " at " + ",".join(f"{k / fps:.2f}s" for k, _ in ks[1:])
            if not ks:
                desc += f" {ease}"
        if fit != "cover":
            desc += f" [{fit}]"
        where = f"{name}" + (f" ({ty})" if ty != "hold" else "")
        if turned and not cell and "fit" not in c:
            notes.append(f"is {'portrait' if ph > pw else 'landscape'} in a {'landscape' if tw > th else 'portrait'} film: "
                         "shown whole on a blurred copy of itself (\"fit\": \"blur\"). \"pillar\" puts it on black, "
                         "\"cover\" crops it to fill the frame")
        if any(crops(F) for F in (F0, F1)) or (ks and any(crops(F) for _, F in ks)):
            notes.append("the framing cuts into a face (the faces do not all fit): look at a still, then lower "
                         "\"amount\", give \"from\"/\"to\" boxes, or set \"keep\" to the part that matters")
        allF = [F0, F1] + [F for _, F in (ks or [])]
        Ft = min(allF, key=lambda F: F[2])                 # the tightest framing of the move
        if must:
            x0_, y0_, x1_, y1_ = Ft[0] - Ft[2], Ft[1] - Ft[2] / A, Ft[0] + Ft[2], Ft[1] + Ft[2] / A
            iw = max(min(must[2], x1_) - max(must[0], x0_), 0) * max(min(must[3], y1_) - max(must[1], y0_), 0)
            out_ = 1 - iw / max((must[2] - must[0]) * (must[3] - must[1]), 1e-9)
            if out_ > 0.06:
                what = " and ".join(([chr(34) + "keep" + chr(34)] if isinstance(c.get("keep"), list) else []) + ([chr(34) + "subject" + chr(34)] if subj else [])
                                    + ([chr(34) + "faces" + chr(34)] if c.get("faces") and c.get("keep") is None else []))
                kb = keep or must
                zfit = min(2 * base[2] / max(kb[2] - kb[0], 1), 2 * base[2] / A / max(kb[3] - kb[1], 1))
                notes.append(f"the tightest framing cuts the {what} box ({out_ * 100:.0f}% of it is out of frame): "
                             + (f"an \"amount\" of {max(zfit - 1, 0):.2f} or less keeps it whole" if zfit > 1.005 and ty not in ("path", "hold")
                                else "it does not fit this frame shape whole: use \"fit\": \"blur\" or a smaller box"))
        if heads and not any(crops(F) for F in allF) and ty != "hold":
            top = min(st(h_)[1] + HEAD * (st(h_)[3] - st(h_)[1]) / (1 + HEAD + 0.3) for h_ in heads)   # top of the highest face box
            fh_ = max((st(h_)[3] - st(h_)[1]) / (1 + HEAD + 0.3) for h_ in heads)
            room, room0 = (top - (Ft[1] - Ft[2] / A)) / fh_, (top - (base[1] - base[2] / A)) / fh_
            if room < 0.4 and room0 > room + 0.1:
                notes.append(f"the tightest framing leaves {max(room, 0):.1f} face heights above the highest face (the photo has "
                             f"{room0:.1f}): a hat, a hood or hair may be cut. Lower \"amount\" or set \"keep\"")
        tight = Ft[2]
        if 2 * tight * 1.02 < tw and not self.draft and not cell:
            notes.append(f"upscaled: the tightest framing shows {2 * tight:.0f} photo pixels across a {tw}-pixel frame "
                         "(soft). Use the full-resolution photo or a wider framing")
        for t_ in notes:
            warn(f"photo: {where} {t_}" if not t_.startswith("upscaled") else f"{t_[:10]}{where}: {t_[10:]}")
        g = {"src": c["src"], "fit": fit, "SW": SW, "SH": SH, "ox": ox, "oy": oy, "A": A, "n": n, "segs": segs,
             "desc": desc, "type": ty, "moving": any(a != b for _, _, a, b, _ in segs) or len(segs) > 1,
             "turns": any(a[3] or b[3] for _, _, a, b, _ in segs), "keep": keep, "main": main, "cellfit": cellfit}
        self._sgeo[key] = g
        return g

    _on0 = None

    def warp_first(self):
        """The number ffmpeg's perspective filter gives its first frame in "on" (1 in ffmpeg 6; measured, not
        assumed, because a move that starts a frame early also ends a frame early and a punch lands off the beat)."""
        if Render._on0 is None:
            r = sp_run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                                "testsrc2=s=64x48:r=25,trim=end_frame=6", "-vf",
                                "perspective=x0='if(lt(on,3),0,20)':x2='if(lt(on,3),0,20)':eval=frame,signalstats,"
                                "metadata=print:key=lavfi.signalstats.YAVG:file=-", "-f", "null", "-"],
                               capture_output=True, text=True)
            v = re.findall(r"YAVG=([\d.]+)", r.stdout)
            same = next((i for i, x in enumerate(v) if x != v[0]), None) if v else None
            Render._on0 = 3 - same if same in (2, 3) else 1
        return Render._on0

    def still_chain(self, c, nf, tw, th, lead, tail, look, vig):
        """ffmpeg input args and filters for a photo: lead+nf+tail graded frames of tw x th.
        The photo is decoded, cropped to what the move ever shows, scaled (lanczos) to a canvas and graded ONCE; the
        canvas is then repeated and the camera is a `perspective` warp with cubic sampling, whose corners are
        positions to 1/256 pixel worked out for every frame, so a slow move never steps by whole pixels (zoompan
        does, and jitters). The canvas is at least as large as the film frame at the tightest framing, so the warp
        only ever enlarges and the last lanczos scale only ever reduces: no stair-steps, no shimmer."""
        p = probe(c["src"])
        g = self.still_geo(c, tw, th, cell=not vig, nf=nf)
        A, SW, SH = g["A"], g["SW"], g["SH"]
        tot = lead + nf + tail
        fr = [self.still_at(g, i) for i in range(nf)]
        ext = []
        for cx, cy, hw, ang in fr:
            a, hh = math.radians(ang), hw / A
            ex, ey = hw * abs(math.cos(a)) + hh * abs(math.sin(a)), hw * abs(math.sin(a)) + hh * abs(math.cos(a))
            ext.append((cx - ex, cy - ey, cx + ex, cy + ey))
        tight = min(f_[2] for f_ in fr)
        fl = "flags=lanczos+accurate_rnd+full_chroma_int"
        mtx, rng = in_matrix(p), in_range(p)
        conv = f"in_color_matrix={mtx}:in_range={rng}:out_color_matrix=bt709:out_range=tv"
        f = []
        if g["fit"] == "cover":
            pad_ = 0 if not g["moving"] else 4
            bx0 = max(int(math.floor(min(e[0] for e in ext) - pad_)) // 2 * 2, 0)
            by0 = max(int(math.floor(min(e[1] for e in ext) - pad_)) // 2 * 2, 0)
            bx1 = min(-(-int(math.ceil(max(e[2] for e in ext) + pad_)) // 2) * 2, int(SW) // 2 * 2)
            by1 = min(-(-int(math.ceil(max(e[3] for e in ext) + pad_)) // 2) * 2, int(SH) // 2 * 2)
            if not g["moving"]:                            # a hold: one whole-pixel crop, one lanczos scale
                bx0, by0 = int(round(ext[0][0] / 2)) * 2, int(round(ext[0][1] / 2)) * 2
                bw, bh = min(int(round(2 * tight / 2)) * 2, int(SW) // 2 * 2 - bx0), min(int(round(2 * tight / A / 2)) * 2, int(SH) // 2 * 2 - by0)
                cw, ch = tw, th
            else:
                bw, bh = bx1 - bx0, by1 - by0
                k = min(1.0, tw / (2 * tight))             # photo pixels are never enlarged before the warp
                cw, ch = max(int(round(bw * k / 2)) * 2, 16), max(int(round(bh * k / 2)) * 2, 16)
            f.append(f"crop={bw}:{bh}:{bx0}:{by0}:exact=1,scale={cw}:{ch}:{fl}:{conv},format=yuv444p")
        else:
            bx0 = by0 = 0
            bw, bh = SW, SH
            zmax = min(SW / (2 * tight), max(SW / tw, 1.0))    # as large as the tightest framing needs, never above the photo
            cw, ch = int(round(tw * zmax / 2)) * 2, int(round(th * zmax / 2)) * 2
            fw, fh = min(int(round(p["w"] * cw / SW / 2)) * 2, cw), min(int(round(p["h"] * ch / SH / 2)) * 2, ch)
            if g["fit"] == "pillar":
                f.append(f"scale={fw}:{fh}:{fl}:{conv},format=yuv444p,pad={cw}:{ch}:(ow-iw)/2:(oh-ih)/2:color=black")
            else:                                          # the photo whole, on a soft dimmed copy of itself
                qw, qh = max(cw // 16 * 2, 16), max(ch // 16 * 2, 16)
                f.append(f"split[sa][sb];[sb]scale={qw}:{qh}:force_original_aspect_ratio=increase:flags=bilinear:{conv},"
                         f"crop={qw}:{qh},format=yuv444p,gblur=sigma={qh * 0.07:.2f},lutyuv=y='16+(val-16)*0.5',"
                         f"scale={cw}:{ch}:flags=bicubic[sc];[sa]scale={fw}:{fh}:{fl}:{conv},format=yuv444p[sd];"
                         f"[sc][sd]overlay=(W-w)/2:(H-h)/2:format=yuv444,format=yuv444p")
        kx, ky = cw / bw, ch / bh

        def canvas_box(b):                                 # a box of the photo -> 0..1 of the canvas (for the face window)
            o = [(b[0] * p["w"] + g["ox"] - bx0) / bw, (b[1] * p["h"] + g["oy"] - by0) / bh,
                 (b[2] * p["w"] + g["ox"] - bx0) / bw, (b[3] * p["h"] + g["oy"] - by0) / bh]
            o = [min(max(v, 0.0), 1.0) for v in o]
            return o if o[2] - o[0] > 0.01 and o[3] - o[1] > 0.01 else None
        gf, note = self.grade(c, look, cw, ch, vig, canvas_box=canvas_box, pix="yuv444p")
        cut = next((i for i, x in enumerate(gf) if x.startswith(("unsharp=", "deband=", "noise=", "vignette="))), len(gf))
        f += gf[:cut]                                      # the colour is the same on every frame: done once
        F = self.fps_s
        f += [f"loop=loop=-1:size=1:start=0,trim=end_frame={tot}",
              f"settb=expr={self.fps.denominator}/{self.fps.numerator},setpts=N,fps={F}"]
        if g["moving"]:
            on0 = self.warp_first()

            def seg_expr(seg, sx, sy, axis):
                n0, n1, a, b, ease = seg
                def const(F_):
                    an, hh = math.radians(F_[3]), F_[2] / A
                    X = F_[0] + sx * F_[2] * math.cos(an) - sy * hh * math.sin(an)
                    Y = F_[1] + sx * F_[2] * math.sin(an) + sy * hh * math.cos(an)
                    return (X - bx0) * kx if axis == "x" else (Y - by0) * ky
                if a == b:
                    return f"{const(a):.4f}"
                P = f"clip((on-{on0 + lead + n0})/{max(n1 - n0, 1)},0,1)"
                E = {"linear": P, "inout": f"({P}*{P}*(3-2*{P}))", "in": f"({P}*{P})", "out": f"(1-(1-{P})*(1-{P}))"}[ease]
                hw = f"{a[2]:.5f}" if abs(b[2] - a[2]) < 1e-7 else f"({a[2]:.5f}*exp({math.log(b[2] / a[2]):.9f}*{E}))"
                cc, dd = (a[0], b[0] - a[0]) if axis == "x" else (a[1], b[1] - a[1])
                ctr = f"{cc:.5f}" if abs(dd) < 1e-7 else f"({cc:.5f}+{dd:.5f}*{E})"
                if not (a[3] or b[3]):
                    v = f"({ctr}+{(sx if axis == 'x' else sy / A):.9f}*{hw})"
                else:
                    an = (f"{math.radians(a[3]):.9f}" if a[3] == b[3] else
                          f"({math.radians(a[3]):.9f}+{math.radians(b[3] - a[3]):.9f}*{E})")
                    v = (f"({ctr}+{sx}*{hw}*cos({an})-{sy / A:.9f}*{hw}*sin({an}))" if axis == "x" else
                         f"({ctr}+{sx}*{hw}*sin({an})+{sy / A:.9f}*{hw}*cos({an}))")
                off, k_ = (bx0, kx) if axis == "x" else (by0, ky)
                return f"({v}-{off})*{k_:.9f}"

            def expr(sx, sy, axis):
                out = None
                for j in range(len(g["segs"]) - 1, -1, -1):
                    e_ = seg_expr(g["segs"][j], sx, sy, axis)
                    out = e_ if out is None else f"if(lt(on,{on0 + lead + g['segs'][j + 1][0]}),{e_},{out})"
                return out
            cs = [("x0", -1, -1, "x"), ("y0", -1, -1, "y"), ("x1", 1, -1, "x"), ("y1", 1, -1, "y"),
                  ("x2", -1, 1, "x"), ("y2", -1, 1, "y"), ("x3", 1, 1, "x"), ("y3", 1, 1, "y")]
            f.append("perspective=" + ":".join(f"{nm}='{expr(sx, sy, ax)}'" for nm, sx, sy, ax in cs)
                     + ":interpolation=cubic:sense=source:eval=frame")
        if (cw, ch) != (tw, th):
            f.append(f"scale={tw}:{th}:flags=lanczos+accurate_rnd+full_chroma_int")
        f.append("setsar=1")                               # a move's canvas has another shape than the frame; without this
        f += gf[cut:]                                      # the vignette reads the odd pixel shape and blacks the corners
        ins = ["-i", c["src"]]
        return ins, f, note

    # ------------------------------------------------------------ per-clip video chain
    def src_cuts(self, src):
        """Cuts and flashes inside a source, as cuts.py finds them (an already edited export has them; a camera file
        has none): {"cuts": [t], "flashes": [[a, b]]}. Read once per file and kept in the cache."""
        key = ("cuts", src)
        if key in self._meas:
            return self._meas[key]
        out, cfile = None, None
        try:
            st = os.stat(src)
            h = hashlib.sha256(json.dumps(["cuts1", os.path.abspath(src), st.st_size, st.st_mtime_ns]).encode()).hexdigest()[:32]
            cfile = os.path.join(self.cache, f"cuts-{h}.json") if self.cache else None
            if cfile and os.path.exists(cfile):
                out = json.load(open(cfile))
        except (OSError, ValueError):
            out = None
        if out is None:
            try:
                import cuts as cuts_mod
                r = cuts_mod.find_cuts(_REMUX.get(src, src))
                out = {"cuts": [float(t) for t in r["cuts"]], "flashes": [[float(a), float(b)] for a, b in r["flashes"]]}
            except Exception:                              # no numpy-readable video, ffmpeg failed: not known
                out = {"cuts": [], "flashes": [], "unread": True}
            if cfile and not out.get("unread"):
                try:
                    os.makedirs(self.cache, exist_ok=True)
                    json.dump(out, open(cfile, "w"))
                except OSError:
                    pass
        self._meas[key] = out
        return out

    def cut_between(self, src, a, b):
        """The first cut or flash boundary of the source strictly inside a..b seconds, or None."""
        if b <= a:
            return None
        k = self.src_cuts(src)
        eps = 0.5 / float(probe(src)["fps"])
        ts = sorted(t for t in list(k["cuts"]) + [x for fl in k["flashes"] for x in fl] if a + eps < t < b - eps)
        return ts[0] if ts else None

    @staticmethod
    def global_shifts(a):
        """Shift of the whole picture from each frame to the next (phase correlation, to a fraction of a pixel):
        array (n-1, 3) of dx, dy and the strength of the match (0..1)."""
        n, sh, sw = a.shape
        win = np.outer(np.hanning(sh), np.hanning(sw)).astype(np.float32)
        ft = np.fft.rfft2((a - a.mean((1, 2), keepdims=True)) * win)
        out = np.zeros((max(n - 1, 0), 3), np.float32)
        for i in range(1, n):
            x = ft[i] * np.conj(ft[i - 1])
            r = np.fft.irfft2(x / np.maximum(np.abs(x), 1e-6), s=(sh, sw))
            iy, ix = np.unravel_index(int(np.argmax(r)), r.shape)
            pk = float(r[iy, ix])

            def sub(m1, c0, p1):                           # the top of a parabola through three neighbours
                d = m1 - 2 * c0 + p1
                return 0.0 if abs(d) < 1e-9 else float(np.clip(0.5 * (m1 - p1) / d, -0.5, 0.5))
            fy_ = iy + sub(r[iy - 1, ix], pk, r[(iy + 1) % sh, ix])
            fx_ = ix + sub(r[iy, ix - 1], pk, r[iy, (ix + 1) % sw])
            out[i - 1] = (fx_ - sw if fx_ > sw / 2 else fx_, fy_ - sh if fy_ > sh / 2 else fy_, pk)
        return out

    def stabilise(self, c, ins, p):
        """"stabilise": "light": a vidstab pass over exactly the frames the clip reads, then a test of what it did.
        Jitter = how much the picture's shift changes from one frame to the next (RMS, in source pixels), before
        and after. Kept only when it falls by a fifth or more; otherwise the clip is left alone, with a warning.
        Returns the filter, or None. Not tested under strobe light: there the shift cannot be measured and the
        pass is rejected rather than trusted."""
        key = ("stab", c["src"], tuple(ins))
        if key in self._meas:
            return self._meas[key]
        out, name = None, os.path.basename(c["src"])
        try:
            trf = os.path.join(self.tmp, "stab-" + hashlib.sha256(json.dumps(ins).encode()).hexdigest()[:16] + ".trf")
            pre = self.pre(p)
            ff(ins + ["-an", "-vf", pre + f"vidstabdetect=shakiness=5:accuracy=12:stepsize=6:mincontrast=0.2:result='{trf}'",
                      "-f", "null", "-"], f"stabilise {name}")
            tf = f"vidstabtransform=input='{trf}':smoothing=8:maxshift={max(p['w'] // 40, 8)}:maxangle=0.02:optzoom=1:interpol=bicubic"
            sw, sh = 480, max(int(round(480 * p["h"] / p["w"] / 2)) * 2, 2)

            def jit(vf):
                raw = ff_raw(ins + ["-an", "-vf", pre + vf + f"scale={sw}:{sh}:flags=bilinear,format=gray", "-f", "rawvideo", "-"])
                a = np.frombuffer(raw[:len(raw) // (sw * sh) * sw * sh], np.uint8).reshape(-1, sh, sw).astype(np.float32)[:600]
                g = self.global_shifts(a)
                if len(g) < 6 or float((g[:, 2] > 0.05).mean()) < 0.7:
                    return None
                d = np.diff(g[:, :2], axis=0)
                return float(np.sqrt((d ** 2).sum(1).mean())) * p["w"] / sw
            j0, j1 = jit(""), jit(tf + ",")
            if j0 is None or j1 is None:
                warn(f"stabilise: {name} {c['in']:.2f}-{c['out']:.2f} s: the picture's movement cannot be measured here (strobe "
                     "light, a crowd, nothing to hold on to), so the stabiliser is not trusted and the clip is left as shot")
            elif j0 < 0.3 or j1 > 0.8 * j0:
                warn(f"stabilise: {name} {c['in']:.2f}-{c['out']:.2f} s: jitter {j0:.2f} px a frame before, {j1:.2f} after: "
                     + ("the shot is steady already" if j0 < 0.3 else "the stabiliser does not help") + ", so the clip is left as shot")
            else:
                out = tf
                self.slow_notes.append(f"stabilise: {name} {c['in']:.2f}-{c['out']:.2f} s: jitter {j0:.2f} px a frame before, "
                                       f"{j1:.2f} after (light correction, the frame is enlarged a little to hide the edges)")
        except (EDLError, ValueError, OSError) as ex:
            warn(f"stabilise: {name}: could not be run ({str(ex)[:80]}); the clip is left as shot")
        self._meas[key] = out
        return out

    def focus_track(self, c, tw, th, lead, nf, tail, p):
        """"focus": "track": the x of the crop on every frame, as an expression of the frame number, so a wide shot
        cropped to a tall frame keeps its person. The face's centre along the clip (its "face" box followed by the
        detector) is smoothed over 0.8 s and read 5 times a second; the crop glides between those points. None
        when there is nothing to follow (no track, or the crop has no room sideways)."""
        times = self.frame_times(c, lead, nf, tail)
        faces = [f_ for f_ in self.clip_faces(c) if f_.get("track") and f_["role"] in ("face", "faces")] or \
                [f_ for f_ in self.clip_faces(c) if f_.get("track")]
        k = max(tw / p["w"], th / p["h"])
        sw = p["w"] * k
        if not times or not faces or sw <= tw + 2:
            return None
        f0 = faces[0]
        cx = np.array([(lambda b: (b[0] + b[2]) / 2)(self.face_at(f0, t)) for t in times])
        w = max(int(0.8 * self.fpsf) | 1, 3)
        cx = np.convolve(np.pad(cx, w // 2, mode="edge"), np.ones(w) / w, "valid")
        x = np.clip(cx * sw - tw / 2, 0, sw - tw)
        step = max(int(round(self.fpsf / 5)), 1)
        ks = list(range(0, len(x), step))
        if ks[-1] != len(x) - 1:
            ks.append(len(x) - 1)
        expr = f"{x[ks[-1]]:.1f}"
        for a, b in reversed(list(zip(ks, ks[1:]))):
            expr = f"if(lt(n,{b}),{x[a]:.1f}+{(x[b] - x[a]) / (b - a):.3f}*(n-{a}),{expr})"
        self.track_travel = getattr(self, "track_travel", {})
        self.track_travel[id(c)] = float(x.max() - x.min()) / tw
        return expr

    def pan_fill(self, c, ins, p, lead_src=0.0):
        """Filters for the accumulated shutter on a camera move. Averaging a few sharp frames of a fast pan gives a
        row of copies, not a smear. So, where the clip runs fast, the shift of the whole picture from each source
        frame to the next is measured (phase correlation at 320 px) and the frame is blurred along it by a third
        of that shift, before the frames are averaged: the copies close up into one streak. Only the camera's own
        move is filled; something crossing a still frame keeps its steps. Returns [] when nothing moves enough."""
        try:
            sw, sh = 320, max(int(round(320 * p["h"] / p["w"] / 2)) * 2, 2)
            raw = ff_raw(ins + ["-an", "-vf", self.pre(p) + f"scale={sw}:{sh}:flags=bilinear,format=gray", "-f", "rawvideo", "-"])
            a = np.frombuffer(raw[:len(raw) // (sw * sh) * sw * sh], np.uint8).reshape(-1, sh, sw).astype(np.float32)
        except (EDLError, ValueError):
            return []
        if len(a) < 3 or len(a) > 3000:
            return []
        fs, F, pts, out = float(p["fps"]), self.fpsf, self.ramp_points(c), []
        win = np.outer(np.hanning(sh), np.hanning(sw)).astype(np.float32)
        ft = np.fft.rfft2((a - a.mean((1, 2), keepdims=True)) * win)

        def speed_at(t):
            v = pts[0][1]
            for i, (t0, v0) in enumerate(pts):
                if t >= t0:
                    v = v0
                    if c.get("ease") and i + 1 < len(pts) and t < pts[i + 1][0]:
                        v = v0 + (pts[i + 1][1] - v0) * (t - t0) / (pts[i + 1][0] - t0)
            return v
        for i in range(1, len(a)):
            if speed_at(i / fs - lead_src) * fs / F < 1.5:
                continue
            x = ft[i] * np.conj(ft[i - 1])
            r = np.fft.irfft2(x / np.maximum(np.abs(x), 1e-6), s=(sh, sw))
            iy, ix = np.unravel_index(int(np.argmax(r)), r.shape)
            if r[iy, ix] < 0.06:                           # no single shift explains the change: a cut, a strobe, a crowd
                continue
            dy, dx = (iy - sh if iy > sh // 2 else iy), (ix - sw if ix > sw // 2 else ix)
            gx, gy = abs(dx) * p["w"] / sw * 0.33, abs(dy) * p["h"] / sh * 0.33
            if max(gx, gy) * min(self.w / p["w"], 1.0) >= 2.0:
                out.append(f"gblur=sigma={max(gx, 0.1):.1f}:sigmaV={max(gy, 0.1):.1f}:enable='eq(n,{i})'")
        return out

    def shutter_k(self, c, say=None):
        """How many source frames make one film frame of this clip (1 = the plain chain). More than 1 when the clip
        runs fast enough that source frames would otherwise be thrown away: top speed x source rate / film rate
        of 2 or more (a speed or ramp of 2x and up; 50 fps footage in a 25 fps film). The second case means EVERY
        normal-speed shot of a 25 fps film cut from 50 fps footage is the average of two frames: the motion blur
        of a 25 fps camera, measured 8% softer than dropping frames, with a double edge on fast movement. Off with
        "shutter": "sharp" on the film or the clip, on photos, with "fps_mode", and when the source has a cut
        inside the span (the average would mix two shots) unless the clip itself says "shutter": "full".
        say(text) gets the reason."""
        say = say or (lambda text: None)
        p = probe(c["src"])
        own = c.get("shutter")
        if p.get("still") or c.get("fps_mode") or (own or self.edl.get("shutter", "full")) == "sharp":
            return 1
        top = max(x[1] for x in self.ramp_points(c))
        ratio = top * float(p["fps"]) / self.fpsf
        if ratio < 1.99:
            return 1
        k = min(int(math.ceil(ratio - 0.01)), 8)
        if own != "full" and "out" in c and getattr(self, "mode", None) in ("check", "render"):
            t = self.cut_between(c["src"], c["in"], c["out"])
            if t is not None:
                say(f"the source has a cut or flash at {t:.2f} s inside this span, so its fast frames are not averaged "
                    "(two shots would mix): they are dropped as before. \"shutter\": \"full\" on the clip averages anyway")
                return 1
        k1 = min(int(math.ceil(float(p["fps"]) / self.fpsf - 0.01)), 8) if float(p["fps"]) / self.fpsf >= 1.99 else 1
        if top < 1.99:                                     # normal speed: it is the footage's rate alone that does it
            say(f"is {float(p['fps']):g} fps footage in a {self.fpsf:g} fps film: each film frame is the average of {k} source "
                f"frames (the blur a {self.fpsf:g} fps camera gives; softer than dropping frames, with a double edge on fast "
                "movement). \"shutter\": \"sharp\" on the film or the clip shows every " + ("second" if k == 2 else f"{k}th")
                + " frame instead, sharp")
        else:
            say(f"runs up to {top:g}x" + (f" from {float(p['fps']):g} fps footage" if abs(float(p["fps"]) - self.fpsf) > 0.01 else "")
                + f": each film frame is the average of up to {k} source frames (open shutter), so the fast part blurs "
                "instead of stepping; "
                + ("1x stretches are untouched" if k1 == 1 else
                   f"its 1x stretches are the average of {k1} source frames too (the footage has that many for each film frame)")
                + ". \"shutter\": \"sharp\" turns it off")
        return k

    def clip_chain(self, c, nf, tw, th, lead=0, tail=0, default_look=None, t_on=0.0, vig=True, hold=(False, False), base=0):
        """ffmpeg input args and a filter chain giving exactly lead+nf+tail graded frames of tw x th.
        t_on = timeline time of the clip's first frame (for beat-locked effects). lead and tail are the handles a
        transition uses (source before "in", after "out"); hold = (lead, tail): True where the handle would show
        something the edit did not choose (the source cuts there), so the clip's first or last frame is held.
        base = the number of this clip's first ffmpeg input (an "inset" brings a second one)."""
        p = probe(c["src"])
        fps, F = self.fpsf, self.fps_s
        look = c.get("look") or default_look or self.edl.get("look", "club")
        if p.get("still"):
            ins, f, note = self.still_chain(c, nf, tw, th, lead, tail, look, vig)
            self.clip_fx(c, f, tw, th, lead, t_on)
            f.append("setsar=1,format=yuv420p")
            return ins, ",".join(f), note
        sp0 = self.ramp_points(c)[0][1]
        want_lead = lead / fps * sp0
        lead_src = min(want_lead, c["in"]) if not c.get("reverse") and not hold[0] else 0.0
        miss = int(round((want_lead - lead_src) / sp0 * fps)) if lead else 0
        ss = c["in"] - lead_src
        span = (c["out"] - c["in"]) + lead_src + (tail / fps + 0.3) * max(x[1] for x in self.ramp_points(c)) + 0.2
        ins = ["-ss", f"{ss:.5f}", "-t", f"{span:.5f}", "-i", c["src"]]
        # no PTS-STARTPTS here: after -ss the first frame sits a fraction of a frame past "in", and fps (round=near)
        # puts it on the nearest output frame, so picture is within half a frame of the sound, not up to one early
        f = [x for x in self.pre(p).split(",") if x]       # an interlaced source: two pictures from every frame, first
        if c.get("stabilise") == "light":
            tf = self.stabilise(c, ins, p)
            if tf:
                f.append(tf)
        fr = c.get("freeze", 0)
        fr_flash = isinstance(fr, dict) and fr.get("flash", False)
        fr = float(fr.get("dur", 0) if isinstance(fr, dict) else fr)
        if c.get("reverse"):
            f += ["setpts=PTS-STARTPTS", f"trim=duration={c['out'] - c['in']:.5f}", "reverse", "setpts=PTS-STARTPTS"]
        elif fr > 0:
            f.append(f"trim=end={c['out'] - c['in'] + lead_src:.5f}")       # the hold is the frame at "out", not later
        kk = self.shutter_k(c)
        if kk > 1:
            f += self.pan_fill(c, ins, p, lead_src)
        expr = self.ramp_expr(c, snap=(fps, float(p["fps"])) if kk > 1 else None)
        if expr and expr != "PTS":
            f.append(f"setpts='{expr}'")
        if c.get("fps_mode") == "blend":
            f.append(f"framerate=fps={F}")
        if kk > 1:
            # accumulated shutter: where the clip runs fast, each film frame is the average of every source frame
            # that falls inside it (up to 8), which is what a camera's open shutter would have recorded. The
            # frames are laid out at kk times the film rate, averaged in groups of kk and counted back down;
            # the last fps= is needed, or the clip would come out kk times too slow
            f += [f"fps={self.fps.numerator * kk}/{self.fps.denominator}:start_time=0", f"tmix=frames={kk}",
                  f"select='eq(mod(n,{kk}),{kk - 1})'", f"setpts=N/({F})/TB", f"fps={F}"]
        else:
            f.append(f"fps={F}:start_time=0")
        sp_c = float(c.get("speed", 1))
        if c.get("fps_mode") == "flow" and sp_c < 1 and float(p["fps"]) * sp_c < fps * 0.99:
            # slow motion with made-up in-between frames: the source is interpolated to (film fps / speed) BEFORE it
            # is slowed, so every film frame is a different picture. Motion-compensated, both directions, with
            # scene-change detection so it never morphs across a cut in the source
            k_set = next(i for i, x in enumerate(f) if x.startswith("setpts='"))
            f.insert(k_set, f"minterpolate=fps={fps / sp_c:.4f}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1:scd=fdiff")
        tot = lead + nf + tail
        if miss > 0:
            f.append(f"tpad=start_mode=clone:start={miss}")
        if hold[1] and tail:
            f.append(f"trim=end_frame={lead + nf}")        # the tail handle is the last chosen frame, held
        f += ["tpad=stop_mode=clone:stop=-1", f"trim=end_frame={tot}", "setpts=PTS-STARTPTS"]
        head, mtx, rng = self.head_filters(c, p)
        f += head
        deep = "yuv420p10le" if (p["bits"] > 8 or head) else "yuv420p"
        fl = "flags=lanczos+accurate_rnd+full_chroma_int"
        conv = f"in_color_matrix={mtx}:in_range={rng}:out_color_matrix=bt709:out_range=tv"
        fit = c.get("fit", "cover")
        fx, fy = self.focus_of(c, tw, th, cell=not vig)
        if fit == "pillar":
            f.append(f"scale={tw}:{th}:force_original_aspect_ratio=decrease:force_divisible_by=2:{fl}:{conv},format={deep},"
                     f"pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2")
        elif fit == "fisheye":
            s = min(tw, th)
            f.append(f"crop='min(iw,ih)':'min(iw,ih)':(iw-ow)*{fx}:(ih-oh)*{fy},scale={s}:{s}:{fl}:{conv},format={deep},"
                     f"lenscorrection=k1=0.45:k2=0.25:i=bilinear,pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2")
        elif fit == "fisheye-full":
            # the bulge over the whole frame: bent, then enlarged until the curved black corners are outside it
            f.append(f"scale={tw}:{th}:force_original_aspect_ratio=increase:{fl}:{conv},format={deep},"
                     f"crop={tw}:{th}:(iw-{tw})*{fx}:(ih-{th})*{fy},lenscorrection=k1=0.28:k2=0.12:i=bilinear,"
                     f"scale={int(tw * 1.42 / 2) * 2}:{int(th * 1.42 / 2) * 2}:flags=bicubic,crop={tw}:{th}")
        else:
            tx = self.focus_track(c, tw, th, lead, nf, tail, p) if c.get("focus") == "track" else None
            if tx:                                         # whole-pixel steps need 4:4:4 (4:2:0 can only crop on even columns)
                d444 = "yuv444p10le" if deep.endswith("10le") else "yuv444p"
                f.append(f"scale={tw}:{th}:force_original_aspect_ratio=increase:{fl}:{conv},format={d444},"
                         f"crop={tw}:{th}:x='{tx}':y=(ih-{th})*{fy}:exact=1,format={deep}")
            else:
                f.append(f"scale={tw}:{th}:force_original_aspect_ratio=increase:{fl}:{conv},format={deep},"
                         f"crop={tw}:{th}:(iw-{tw})*{fx}:(ih-{th})*{fy}")
        gf, note = self.grade(c, look, tw, th, vig, span=(lead, nf, tail))
        f += gf
        io = c.get("inset")
        if io and vig:
            # a second, small picture on this one: another clip, or ("src": "self") the clip itself, whole, over a
            # blurred and darkened copy of itself. Drawn after the grade and before the effects
            own = io.get("src", "self") == "self"
            iw, ih, bd, cx, cy = self.inset_rect(c, tw, th)
            sub = {"src": c["src"] if own else io["src"], "in": float(io.get("in", c["in"] if own else 0.0)),
                   "speed": float(io.get("speed", c.get("speed", 1) if own and not c.get("ramp") else 1))}
            for key in ("look", "focus", "focus_y", "fit"):
                if key in io:
                    sub[key] = io[key]
            if own:
                sub.update({key: c[key] for key in ("face", "faces", "pregrade", "log", "input_lut", "scene", "look") if key in c and key not in sub})
            ps = probe(sub["src"])
            tot_i = lead + nf + tail
            sub["out"] = min(sub["in"] + tot_i / fps * sub["speed"], ps["vdur"]) if not ps.get("still") else sub["in"] + tot_i / fps
            i2, ch2, _ = self.clip_chain(sub, tot_i, iw, ih, default_look=look, t_on=t_on, vig=False)
            n_in = sum(1 for a_ in ins if a_ == "-i")
            ins += i2
            col = rgb601(io.get("color", "#FFFFFF"))
            pw_, ph_ = iw + 2 * bd, ih + 2 * bd
            pop = ""
            if io.get("pop", True):                        # it lands: 80% of its size on the first frame, full size 0.1 s later
                z = f"(1-0.2*exp(-max(t-{lead / fps:.4f},0)*40))"
                pop = f",scale=w='2*trunc({pw_}*{z}/2)':h='2*trunc({ph_}*{z}/2)':eval=frame:flags=bilinear"
            if own:
                f.append(f"gblur=sigma={th / 30:.1f},eq=brightness=-0.10:saturation=0.9")
            f.append(f"null[ibg];[{base + n_in}:v]{ch2},pad={pw_}:{ph_}:{bd}:{bd}:color=0x{col}{pop}[iin];"
                     f"[ibg][iin]overlay=x='{cx:.1f}-w/2':y='{cy:.1f}-h/2':eval=frame:eof_action=repeat")
        self.clip_fx(c, f, tw, th, lead, t_on)
        f.append("setsar=1,format=yuv420p")
        return ins, ",".join(f), note

    FLASH = {"gain": 2.5, "decay": 0.035, "glow": 0.9, "glow_from": 120, "white": 0.7, "strobe": 0.75,
             "strobe_period": 0.16, "strobe_gate": 0.32}

    def flash_lines(self, tw, th, e, enable):
        """A flash as light, not as a white card: the picture is multiplied up about the graded black (so black stays
        black and the shot blows out the way an overexposed frame does), its lights bloom (what is over `glow_from`,
        blurred at quarter size, screened back) and colour washes towards white. e = an expression for the
        strength, 0..1, on each frame (T = seconds, N = frame number); enable = when the filter runs at all."""
        k = self.FLASH
        bk = 16 + float(STYLE["grade"].get("black_target", 8)) * 219 / 255
        qw, qh = max(tw // 8 * 2, 16), max(th // 8 * 2, 16)
        # the gain comes in over the first 48 levels above black: what sits just over black (the darkest 1% of a
        # graded frame is at 8-16) stays there, so the flash has a floor to stand on
        y1 = f"clip({bk:.1f}+(A-{bk:.1f})*(1+{k['gain']}*({e})*clip((A-{bk:.1f})/48,0,1)),0,235)"
        return (f"split[fla][flb];[flb]lutyuv=y='clip((val-{k['glow_from']})*2,0,255)':u=128:v=128,scale={qw}:{qh}:flags=bilinear,"
                f"gblur=sigma={max(th / 1080 * 9, 2):.1f},scale={tw}:{th}:flags=bilinear[flg];"
                f"[fla][flg]blend=c0_expr='min(255-(255-{y1})*(255-clip(B*{k['glow']}*({e}),0,255))/255,235)':"
                f"c1_expr='128+(A-128)*(1-{k['white']}*({e}))':c2_expr='128+(A-128)*(1-{k['white']}*({e}))':"
                f"shortest=1:enable='{enable}'")

    def strobe_plan(self):
        """(frames per pulse, frames lit, pulses) of "fx": "strobe". The period is in seconds (the beat halved until it
        is 0.2 s or less; 0.16 s without a beat) and only then rounded to whole frames, and the number of pulses
        comes from the 0.32 s gate in seconds: the same count at 25, 50 and 59.94 fps (it used to be every fourth
        frame, so twice as fast at 50 as at 25)."""
        k, beat = self.FLASH, self.edl.get("beat")
        per = float(beat["period"] if isinstance(beat, dict) else beat) if beat else k["strobe_period"]
        while per > 0.2:
            per /= 2
        pf = max(2, int(round(per * self.fpsf)))
        return pf, max(1, pf // 2), max(2, int(round(k["strobe_gate"] / per)))

    def clip_fx(self, c, f, tw, th, lead, t_on):
        """Append the clip's "fx" and "punch" filters to f (on the graded frame, at film size)."""
        fps, F = self.fpsf, self.fps_s
        t0 = lead / fps                                   # effect clock starts at the clip's own first frame
        fr = c.get("freeze", 0)
        fr_flash = isinstance(fr, dict) and fr.get("flash", False)
        fr = float(fr.get("dur", 0) if isinstance(fr, dict) else fr)
        dec, span = self.FLASH["decay"], self.FLASH["decay"] * 6
        if fr > 0 and fr_flash:
            tf = t0 + self.ramp_out(c, c["out"] - c["in"])
            f.append(self.flash_lines(tw, th, f"exp(-max(T-{tf:.4f},0)/{dec})", f"between(t,{tf - 0.5 / fps:.4f},{tf + span:.4f})"))
        for x in c.get("fx", []):
            if x == "bw":
                f.append("hue=s=0,eq=contrast=1.15")
            elif x == "flash" and getattr(self, "_pack_flash", False):
                pass                                       # the flash is a pack plate, laid on in encode() (pack_plan)
            elif x == "flash":
                f.append(self.flash_lines(tw, th, f"exp(-max(T-{t0:.4f},0)/{dec})", f"between(t,{t0 - 0.5 / fps:.4f},{t0 + span:.4f})"))
            elif x == "strobe":
                pf, on, pulses = self.strobe_plan()
                f.append(self.flash_lines(tw, th, str(self.FLASH["strobe"]),
                                          f"between(n,{lead},{lead + pulses * pf - 1})*lt(mod(n-{lead},{pf}),{on})"))
            elif x == "invert":
                f.append(f"negate=enable='between(t,{t0:.4f},{t0 + 1.5 / fps:.4f})'")
            elif x == "shake":
                mx, my = int(tw * 0.025 / 2) * 2, int(th * 0.025 / 2) * 2
                f.append(f"scale={tw + 2 * mx}:{th + 2 * my}:flags=bicubic,crop={tw}:{th}:"
                         f"x='{mx}+{mx * 0.85:.1f}*exp(-9*max(t-{t0:.4f},0))*sin(70*t)':"
                         f"y='{my}+{my * 0.95:.1f}*exp(-9*max(t-{t0:.4f},0))*cos(55*t)',"
                         f"rgbashift=rh=-{max(tw // 240, 2)}:bh={max(tw // 240, 2)}:enable='between(t,{t0:.4f},{t0 + 0.25:.4f})'")
            elif x == "cctv":                              # no clock: a made-up time of day is a false statement in the picture
                fs = max(th // 28, 12)
                f.append("hue=s=0,eq=contrast=1.25,noise=alls=18:allf=t,"
                         f"drawgrid=w=iw:h=4:t=1:c=black@0.25,"
                         f"drawtext=fontfile='{self.mono}':text='CAM 03':x=w*0.04:y=h*0.06:fontsize={fs}:fontcolor=white,"
                         f"drawtext=fontfile='{self.mono}':text='REC':x=w*0.90:y=h*0.06:fontsize={fs}:fontcolor=white,"
                         f"drawbox=x=iw*0.868:y=ih*0.062:w={fs * 0.7:.0f}:h={fs * 0.7:.0f}:c=0x{rgb601('#E02020')}:t=fill:enable='lt(mod(t,1),0.5)'")
            elif x == "camcorder":
                # a consumer tape camera: a third of the detail, colour smeared sideways, raised black, tape noise
                # and the two fields of a frame taken at different moments (combing on movement). No text at all
                lw, lh = max(int(tw / 2.6 / 2) * 2, 16), max(int(th / 2.6 / 2) * 2, 16)
                sh = max(tw // 320, 2)
                f.append(f"scale={lw}:{lh}:flags=bilinear,scale={tw}:{th}:flags=bicubic,chromashift=cbh={sh}:crh=-{sh},"
                         "eq=saturation=1.18:contrast=0.93:brightness=0.015,noise=alls=7:allf=t,"
                         "tblend=all_expr='if(mod(floor(Y/2),2),A,B)',unsharp=5:5:0.6:5:5:0")
            elif x == "trails":                            # lights leave a tail: bright pixels fade out slowly
                f.append("lagfun=decay=0.93:planes=1")
            elif x == "rgb":                               # the colour channels pulled apart sideways, for the whole clip
                sh = max(tw // 200, 2)
                f.append(f"rgbashift=rh=-{sh}:bh={sh}")
            elif x == "weave":                             # two moments in one frame: odd lines from the frame before
                f.append("tblend=all_expr='if(mod(Y,2),A,B)'")
            elif x == "leak":                              # a warm light leak drifting in from one side
                qw, qh = max(tw // 16 * 2, 16), max(th // 16 * 2, 16)
                g_ = lambda amp, wd: f"'{amp}*exp(-pow((X/W-0.05-0.25*sin(T*0.9))/{wd},2))'"
                f.append(f"scale=in_color_matrix=bt709:in_range=tv,format=gbrp,split[lka][lkb];[lkb]scale={qw}:{qh}:flags=bilinear,"
                         f"geq=r={g_(255, 0.32)}:g={g_(120, 0.26)}:b={g_(30, 0.2)},scale={tw}:{th}:flags=bilinear[lkc];"
                         f"[lka][lkc]blend=all_mode=screen:all_opacity=0.4:shortest=1,"
                         f"scale=out_color_matrix=bt709:out_range=tv,format=yuv420p")
        if c.get("punch"):
            a = float(c["punch"])
            beat = self.edl.get("beat")
            if beat:
                per = float(beat["period"] if isinstance(beat, dict) else beat)
                off = float(beat.get("offset", 0)) if isinstance(beat, dict) else 0.0
                ph = (t_on - off) % per - t0
                z = f"(1+{a}*exp(-7*mod(t+{ph:.4f}+{per}*8,{per})))"
            else:
                z = f"(1+{a}*exp(-7*max(t-{t0:.4f},0)))"
            f.append(f"scale=w='2*trunc({tw}*{z}/2)':h='2*trunc({th}*{z}/2)':eval=frame:flags=bilinear,"
                     f"crop={tw}:{th}:(iw-{tw})/2:(ih-{th})/2")

    def part_args(self, path):
        if self.draft:
            v = ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "16"]
        else:
            v = ["-c:v", "libx264", "-preset", "ultrafast", "-qp", "0"]
        # the track timescale must hold one frame exactly (1001 ticks at 59.94), or the join drifts off the frame grid
        ts = self.fps.numerator if self.fps.denominator != 1 else 90000
        return v + ["-pix_fmt", "yuv420p", "-r", self.fps_s, "-an", "-video_track_timescale", str(ts), path]

    def part(self, path, args, what):
        """Encode one part, or take it from the cache when the same command was run on the same files before.
        The key covers every ffmpeg argument (so the grade, the look, the format and the draft flag), the size and
        modification time of every input and the content of the temp files it reads (LUT copies, fonts)."""
        full = args + self.part_args(path)
        hit = None
        if self.cache:
            h = hashlib.sha256(FFVER.encode())
            for k, a in enumerate(full[:-1]):
                a = str(a)
                h.update(a.replace(self.tmp, "$TMP").encode() + b"\0")
                for f in sorted(set(re.findall(re.escape(self.tmp) + r"/[\w.\-]+", a))):
                    if os.path.isfile(f):
                        h.update(hashlib.sha256(open(f, "rb").read()).digest())
                if k and full[k - 1] == "-i" and os.path.isfile(a) and not a.startswith(self.tmp):
                    st = os.stat(a)
                    h.update(f"{os.path.abspath(a)}|{st.st_size}|{st.st_mtime_ns}".encode())
            hit = os.path.join(self.cache, h.hexdigest()[:40] + ".mov")
            if os.path.exists(hit):
                try:
                    try:
                        os.link(hit, path)
                    except OSError:
                        shutil.copyfile(hit, path)
                    os.utime(hit)
                    self._used.add(hit)
                    self.cache_hits += 1
                    return
                except OSError:
                    pass
        ff(full, what)
        if hit:
            try:
                tmpc = f"{hit}.{os.getpid()}.{threading.get_ident()}"
                try:
                    os.link(path, tmpc)
                except OSError:
                    shutil.copyfile(path, tmpc)
                os.replace(tmpc, hit)
                self._used.add(hit)
            except OSError:
                pass

    def prune_cache(self):
        """Trim the cache to $JOE_CACHE_GB, oldest first. Nothing this run made or used is deleted (a long film's
        own parts used to be pruned while it was still being edited, so the next draft re-encoded them), and
        neither is a copy of a transport stream this edit reads."""
        try:
            lim = float(os.environ.get("JOE_CACHE_GB", 4)) * 1e9
            keep = set(self._used) | set(_REMUX.values())
            fs = []
            for f in os.listdir(self.cache):
                f = os.path.join(self.cache, f)
                try:
                    if os.path.isfile(f):
                        fs.append((os.stat(f).st_mtime, f))
                except OSError:
                    pass
            tot = 0
            for _, f in sorted(fs, reverse=True):
                try:
                    tot += os.path.getsize(f)
                    if tot > lim and f not in keep:
                        os.remove(f)
                except OSError:
                    pass
        except (OSError, ValueError):
            pass

    def trans_ks(self, group):
        """Half-lengths in frames of the transitions of a group of clips: "trans_dur" (0.2 s) halved, never more
        than half of either clip."""
        ks = []
        for j, x in enumerate(group):
            if j:
                k = max(1, int(round(float(x["c"].get("trans_dur", 0.2)) * self.fpsf / 2)))
                ks.append(min(k, group[j - 1]["nf"] // 2, x["nf"] // 2) or 1)
        return ks

    WHIP_SUB = 12             # sub-frames averaged into each frame of a whip or zoom (the blur is real travel)
    WHIP_OVER = 0.025         # the picture swells by this much at the middle of a whip and is back at 1 at both ends
    ZOOM = 4.0                # a zoom transition travels this far in all: the old shot 1 > 2x, the new one 0.5 > 1x

    def trans_lines(self, trans, a, b, out, k, W, H):
        """Filter-graph lines turning the two shared pieces [a] (end of the outgoing clip) and [b] (start of the
        incoming one), 2k frames each, into the 2k frames of the transition, named [out].
        whip: the two pictures side by side (or one above the other) and a window that travels from one to the
        other on a sine ease. The window is moved WHIP_SUB times per frame and those positions averaged, so the
        blur is as long as the travel in that frame: none at the ends, a third of the frame at the middle.
        zoom: one eased zoom through both shots (the old one grows to 2x, the new one arrives from half size,
        its edge pixels drawn outwards as streaks: a mirror put a second, reversed row of people at the frame
        edges), averaged the same way, which gives the radial blur.
        dissolve: a plain cross-fade."""
        F, n8, tb = self.fps, self.WHIP_SUB, f"settb={self.fps.denominator}/{self.fps.numerator},setpts=N"
        kind = TRANS[trans]
        if kind == "fade":
            return [f"[{a}][{b}]xfade=transition=fade:duration={2 * k / self.fpsf:.5f}:offset=0,{tb},setsar=1[{out}]"]
        up = f"tpad=stop_mode=clone:stop=1,fps={F.numerator * n8}/{F.denominator}"
        down = (f"tmix=frames={n8},select='eq(mod(n,{n8}),{n8 - 1})',setpts=N/({self.fps_s})/TB,fps={self.fps_s},"
                f"trim=end_frame={2 * k},{tb}")
        p = f"min((n+0.5)/{2 * k * n8},1)"                  # 0..1 through the transition, at the middle of each sub-frame
        e = f"((1-cos(PI*{p}))/2)"
        if kind == "zoom":
            z = f"pow({self.ZOOM},{e})"
            half = k * n8
            zs = lambda zz: (f"scale=w='2*trunc({W}*({zz})/2)':h='2*trunc({H}*({zz})/2)':eval=frame:flags=bilinear,"
                             f"crop={W}:{H}:(iw-{W})/2:(ih-{H})/2:exact=1")
            mw, mh = W // 4 * 2, H // 4 * 2
            return [f"[{a}]format=yuv444p,{up},{zs(f'min({z},{self.ZOOM ** 0.5 * 1.02:.4f})')}[{out}za]",
                    f"[{b}]format=yuv444p,pad={W + 2 * mw}:{H + 2 * mh}:{mw}:{mh},fillborders=left={mw}:right={mw}:top={mh}:bottom={mh}:mode=smear,"
                    f"{up},{zs(f'clip({z}/{self.ZOOM}*{(W + 2 * mw) / W:.5f},1,{(W + 2 * mw) / W:.5f})')}[{out}zb]",
                    f"[{out}za][{out}zb]overlay=enable='gte(n,{half})':format=yuv444,{down},setsar=1,format=yuv420p[{out}]"]
        horiz = kind in ("slideleft", "slideright")
        fwd = kind in ("slideleft", "slideup")              # the new picture arrives from the right / from below
        first, second = (a, b) if fwd else (b, a)
        pos = e if fwd else f"(1-{e})"
        xy = (f"x='floor({W}*{pos})':y=0" if horiz else f"x=0:y='floor({H}*{pos})'")
        zz = f"(1+{self.WHIP_OVER}*sin(PI*{p}))"
        # the sub-frames of one frame sit up to a few dozen pixels apart at the middle: each frame is also blurred
        # along the travel by 0.6 of that gap, so the smear is continuous and not a row of copies
        ease = lambda q: (1 - math.cos(math.pi * q)) / 2
        fill = []
        for i in range(2 * k):
            gap = (W if horiz else H) * (ease((i + 1) / (2 * k)) - ease(i / (2 * k))) / n8
            if gap * 0.6 >= 0.7:
                fill.append((f"gblur=sigma={gap * 0.6:.2f}:sigmaV=0" if horiz else f"gblur=sigma=0.1:sigmaV={gap * 0.6:.2f}")
                            + f":enable='eq(n,{i})'")
        return [f"[{first}]format=yuv444p[{out}wa]", f"[{second}]format=yuv444p[{out}wb]",
                f"[{out}wa][{out}wb]{'hstack' if horiz else 'vstack'},{up},crop={W}:{H}:{xy}:exact=1,"
                f"scale=w='2*trunc({W}*{zz}/2)':h='2*trunc({H}*{zz}/2)':eval=frame:flags=bilinear,"
                f"crop={W}:{H}:(iw-{W})/2:(ih-{H})/2:exact=1,{down}" + "".join("," + x for x in fill) + f",setsar=1,format=yuv420p[{out}]"]

    def render_group(self, gi, group):
        path = os.path.join(self.tmp, f"part{gi:04d}.mov")
        W, H, F, fps = self.w, self.h, self.fps_s, self.fpsf
        it = group[0]
        nf = sum(x["nf"] for x in group)
        tb = f"settb={self.fps.denominator}/{self.fps.numerator},setpts=N"
        if it["kind"] in ("black", "bars"):
            src = (f"color=black:s={W}x{H}:r={F}" if it["kind"] == "black" else
                   f"smptebars=s={W}x{H}:r={F},scale=in_color_matrix=bt601:in_range=tv,format=gbrp,"
                   "scale=out_color_matrix=bt709:out_range=tv")
            vf = "format=yuv420p"
            so = it.get("so")
            dsec = nf / fps
            if so and so["clip"]:
                # Joe's own tag: whole, centred on black, never cropped; a video is scaled to fit, an image only down
                tg = so["clip"]
                ins = ["-f", "lavfi", "-i", src]
                ins += (["-loop", "1", "-framerate", F, "-t", f"{dsec + 0.5:.3f}", "-i", tg["src"]] if tg["still"] else
                        ["-ss", f"{float(tg['in']):.4f}", "-t", f"{dsec + 0.5:.3f}", "-i", tg["src"]])
                pq = probe(tg["src"])
                dk = 0.5 if self.draft else 1.0             # a draft is half size: so is the tag
                sc = (f"scale='min({W},iw*{dk})':'min({H},ih*{dk})':force_original_aspect_ratio=decrease:flags=lanczos" if tg["still"] else
                      f"scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos")
                conv = "" if tg["still"] else f"scale=in_color_matrix={in_matrix(pq)}:in_range={in_range(pq)}:out_color_matrix=bt709:out_range=tv,"
                fd = (f"fade=t=in:st=0:d={so['fade_in']:.3f}," if so["mode"] == "fade" else "")
                fc = (f"[1:v]{conv}{sc},fps={F},tpad=stop_mode=clone:stop_duration={dsec + 1:.3f},format=yuva444p,setsar=1[t];"
                      f"[0:v][t]overlay=(W-w)/2:(H-h)/2:format=auto:shortest=0,{fd}format=yuv420p"
                      + (",fade=t=in:st=0:d=0.12:color=white" if so["mode"] == "pop" else "")
                      + (f",fade=t=out:st={dsec - so['fade_out']:.4f}:d={so['fade_out']:.4f}" if so["fade_out"] > 0 else "") + "[v]")
                self.part(path, ins + ["-filter_complex", fc, "-map", "[v]", "-frames:v", str(nf)], f"clips[{it['idx']}] sign-off clip")
            else:
                if so and so["mode"] == "pop":
                    vf += ",fade=t=in:st=0:d=0.12:color=white"
                self.part(path, ["-f", "lavfi", "-i", src, "-vf", vf, "-frames:v", str(nf)],
                          f"clips[{it['idx']}]")
        elif it["kind"] in ("split", "grid"):
            c = it["c"]
            subs = c[it["kind"]]
            st = float(c.get("stagger", 0))
            ins, fc = [], []
            cw, ch, cells = self.cells_of(c, it["kind"])
            fc.append(f"color=black:s={W}x{H}:r={F},format=yuv420p,trim=end_frame={nf}[b0]")
            for k, s in enumerate(subs):
                s = self.cell_clip(c, s, nf)
                i2, ch2, _ = self.clip_chain(s, nf, cw, ch, default_look=c.get("look"), t_on=it["f0"] / fps, vig=False)
                ins += i2
                fc.append(f"[{k}:v]{ch2}[c{k}]")
                en = f":enable='gte(t,{k * st:.4f})'" if st > 0 and k else ""
                fc.append(f"[b{k}][c{k}]overlay={cells[k][0]}:{cells[k][1]}:eof_action=pass{en}[b{k + 1}]")
            fc.append(f"[b{len(subs)}]format=yuv420p[v]")
            self.part(path, ins + ["-filter_complex", ";".join(fc), "-map", "[v]", "-frames:v", str(nf)],
                      f"clips[{it['idx']}]")
        elif len(group) == 1:
            ins, ch, note = self.clip_chain(it["c"], it["nf"], W, H, t_on=it["f0"] / fps)
            it["note"] = note
            self.part(path, ins + ["-filter_complex", f"[0:v]{ch}[v]", "-map", "[v]", "-frames:v", str(nf)],
                      f"clips[{it['idx']}]")
        else:                                              # clips joined by transitions
            # Each clip is rendered with handles (k frames before its in, k after its out) and cut into up to three
            # pieces: the 2k frames it shares with the clip before, its body, the 2k it shares with the clip after.
            # A transition is built from the two shared pieces and the pieces are joined end to end.
            ins, fc, order = [], [], []
            ks, n = self.trans_ks(group), len(group)
            for j, x in enumerate(group):
                lead = ks[j - 1] if j else 0
                tail = ks[j] if j < n - 1 else 0
                n_in = sum(1 for a_ in ins if a_ == "-i")
                i2, ch, note = self.clip_chain(x["c"], x["nf"], W, H, lead=lead, tail=tail, t_on=x["f0"] / fps,
                                               hold=(bool(x.get("hold_lead")), bool(x.get("hold_tail"))), base=n_in)
                x["note"] = note
                ins += i2
                tot = lead + x["nf"] + tail
                a0, b0 = 2 * lead, tot - 2 * tail
                pieces = ([("h", 0, a0)] if j else []) + ([("b", a0, b0)] if b0 > a0 else []) + ([("t", b0, tot)] if j < n - 1 else [])
                fc.append(f"[{n_in}:v]{ch},{tb}" + (f",split={len(pieces)}" if len(pieces) > 1 else "")
                          + "".join(f"[s{j}{nm}]" for nm, _, _ in pieces))
                for nm, fa, fb in pieces:
                    fc.append(f"[s{j}{nm}]trim=start_frame={fa}:end_frame={fb},{tb},setsar=1[p{j}{nm}]")
                if j:
                    fc += self.trans_lines(x["c"]["trans"], f"p{j - 1}t", f"p{j}h", f"x{j}", ks[j - 1], W, H)
                    order.append(f"x{j}")
                if b0 > a0:
                    order.append(f"p{j}b")
            fc.append("".join(f"[{o}]" for o in order) + f"concat=n={len(order)}:v=1:a=0,{tb},format=yuv420p[v]")
            self.part(path, ins + ["-filter_complex", ";".join(fc), "-map", "[v]", "-frames:v", str(nf)],
                      f"clips[{group[0]['idx']}..{group[-1]['idx']}]")
        got = self.count_frames(path)
        if got != nf:
            raise EDLError(f"clips[{it['idx']}]: rendered {got} frames, planned {nf}")
        return path

    @staticmethod
    def cut_in(cut):
        """ffmpeg input arguments for the joined picture: a file path, or the arguments themselves (the list of
        parts read through the concat demuxer: the parts are never copied into one file)."""
        return list(cut) if isinstance(cut, (list, tuple)) else ["-i", cut]

    def cut_seek(self, cut, t):
        """Input arguments that start reading the joined picture at film time t. With the parts read in place, the
        part that holds t is opened on its own (a seek through the list decodes every part before it)."""
        if isinstance(cut, str):
            return ["-ss", f"{t:.3f}", "-i", cut]
        n = min(max(int(t * self.fpsf + 1e-6), 0), self.nframes - 1)
        for f0, nf, path in getattr(self, "_parts", []):
            if f0 <= n < f0 + nf:
                return ["-ss", f"{(n - f0) / self.fpsf:.4f}", "-i", path]
        return ["-ss", f"{t:.3f}"] + list(cut)

    @staticmethod
    def count_frames(path):
        """Frames in a file, or in the joined picture given as input arguments (see cut_in)."""
        ins = Render.cut_in(path)
        r = sp_run(["ffprobe", "-v", "error"] + ins[:-2] + ["-select_streams", "v:0", "-count_packets", "-show_entries",
                    "stream=nb_read_packets", "-of", "csv=p=0", ins[-1]], capture_output=True, text=True)
        return int(r.stdout.strip().split("\n")[0].strip(",") or 0)

    # ------------------------------------------------------------ sound
    def decode(self, src, ss=0.0, t=None, af=None):
        a = ["-ss", f"{max(ss, 0):.5f}"] + (["-t", f"{t:.5f}"] if t is not None else []) + ["-i", src, "-vn", "-map", "0:a:0"]
        if af:
            a += ["-af", af]
        raw = ff_raw(a + ["-ar", str(SR), "-ac", "2", "-f", "f32le", "-"], "decoding audio of " + os.path.basename(src))
        return np.frombuffer(raw, np.float32).reshape(-1, 2).copy()

    _rb = None

    def stretch(self, sp):
        """(audio filter, lag in seconds) for playing sound at speed sp with picture and sound onsets together.
        rubberband keeps the pitch and its lag is constant per speed (measured here on a click, then removed);
        without it the sample rate is changed instead (the pitch follows the speed, onsets exact)."""
        key = round(sp, 6)
        if key in self._stretch:
            return self._stretch[key]
        if Render._rb is None:
            r = sp_run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True)
            Render._rb = " rubberband " in r.stdout
        res = (f"aresample={SR},asetrate={SR * sp:.3f},aresample={SR}", 0.0)
        if Render._rb:
            af = f"aresample={SR},rubberband=tempo={sp:.6f}:transients=crisp:detector=percussive:window=short"
            lags = []
            for t0 in (0.60, 0.83):                        # a 2 ms click at t0*sp must come out at t0
                raw = sp_run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                                      f"aevalsrc='0.8*sin(2*PI*1000*t)*between(t,{t0 * sp:.5f},{t0 * sp + 0.002:.5f})':"
                                      f"d={1.6 * sp:.4f}:s={SR}", "-af", af, "-ar", str(SR), "-ac", "1", "-f", "f32le", "-"],
                                     capture_output=True).stdout
                a = np.abs(np.frombuffer(raw, np.float32))
                if len(a) and a.max() > 0.01:
                    lags.append(float(np.argmax(a > a.max() * 0.5)) / SR - t0)
            if lags:
                res = (af, float(np.mean(lags)))
            else:
                warn("rubberband could not be measured; slowed/sped natural sound is repitched instead")
        elif abs(sp - 1) > 0.02:
            warn(f"nat: no rubberband filter in this ffmpeg; sound at {sp}x follows the speed in pitch")
        self._stretch[key] = res
        return res

    def filt(self, x, af, extra_in=None):
        """Run a float stereo array through an ffmpeg audio filter; the length is kept."""
        a = os.path.join(self.tmp, f"a{id(x)}.f32")
        x.astype(np.float32).tofile(a)
        ins = ["-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", a]
        if extra_in is not None:
            b = a + ".b"
            extra_in.astype(np.float32).tofile(b)
            ins += ["-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", b]
            raw = ff_raw(ins + ["-filter_complex", af, "-map", "[o]", "-ar", str(SR), "-ac", "2", "-f", "f32le", "-"], "audio filter")
            os.remove(b)
        else:
            raw = ff_raw(ins + ["-af", af, "-ar", str(SR), "-ac", "2", "-f", "f32le", "-"], "audio filter")
        os.remove(a)
        y = np.frombuffer(raw, np.float32).reshape(-1, 2)
        out = np.zeros_like(x)
        n = min(len(x), len(y))
        out[:n] = y[:n]
        return out

    @staticmethod
    def place(bus, x, at):
        if at < 0:
            x, at = x[-at:], 0
        n = min(len(x), len(bus) - at)
        if n > 0:
            bus[at:at + n] += x[:n]

    @staticmethod
    def loudness(x_path_args):
        r = sp_run(["ffmpeg", "-hide_banner", "-nostdin"] + x_path_args + ["-vn", "-af", "ebur128=peak=true", "-f", "null", "-"],
                           capture_output=True)
        s = r.stderr.decode("utf-8", "replace")
        s = s[s.rfind("Summary:"):] if "Summary:" in s else ""
        i = re.search(r"I:\s+(-?[\d.]+|-inf) LUFS", s)
        p = re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", s)
        fl = lambda m: float(m.group(1)) if m and m.group(1) != "-inf" else -99.0
        return fl(i), fl(p)

    @staticmethod
    def dc_block(x, limit=0.001):
        """Take a constant offset out of a decoded source (some encoders and generators leave one: 0.5% of full
        scale measured on one track). It is inaudible while it lasts and a thump wherever the sound starts, stops
        or is muted. Everything under 5 Hz goes, with a soft edge up to 20 Hz; a clean source is returned untouched.
        Returns (x, offset found as a share of full scale)."""
        if len(x) < 4096:
            return x, 0.0
        off = float(np.abs(x.mean(0)).max())
        if off < limit:
            return x, 0.0
        X = np.fft.rfft(x, axis=0)
        f = np.fft.rfftfreq(len(x), 1 / SR)
        g = np.clip((f - 5) / 15, 0, 1)
        g = np.sin(g * np.pi / 2) ** 2
        return np.fft.irfft(X * g[:, None], n=len(x), axis=0).astype(np.float32), off

    @staticmethod
    def hit_before(mono, t, back=0.045):
        """Where a note that starts in the `back` seconds before t begins (its level jumps 6 dB or more over the
        30 ms before it), or None. Used to end a mute just before the music's hit instead of on top of it."""
        a, b = max(int((t - back - 0.05) * SR), 0), min(int((t + 0.012) * SR), len(mono))
        win, hop = int(0.010 * SR), int(0.0025 * SR)
        n = (b - a - win) // hop + 1
        if n < 16:
            return None
        c = np.concatenate([[0.0], np.cumsum(np.square(mono[a:b], dtype=np.float64))])
        i = np.arange(n) * hop
        le = 10 * np.log10(np.maximum((c[i + win] - c[i]) / win, 1e-14))
        best = None
        for k in range(12, n):
            before = float(np.mean(le[k - 12:k - 3]))
            if le[k] - before >= 6 and le[k] > -50:
                j = k
                while j > 1 and le[j - 1] > before + 3:
                    j -= 1
                ts = (a + j * hop + win) / SR              # the first window that holds the rise ends here
                if t - back <= ts < t - 0.003 and (best is None or le[k] - before > best[1]):
                    best = (ts - 0.0025, le[k] - before)
        return best[0] if best else None

    # ---- sound: measuring and shaping helpers (numpy only)
    @staticmethod
    def band(x, lo=None, hi=None):
        """x (mono or stereo) kept between lo and hi Hz: an FFT mask with half-octave raised-cosine edges (no brick
        wall, so little ringing). The same filter scripts/sound_qc.py measures with."""
        n = len(x)
        if n < 16:
            return np.array(x, np.float32)
        X = np.fft.rfft(x, axis=0)
        f = np.fft.rfftfreq(n, 1 / SR)
        g = np.ones(len(f))
        with np.errstate(divide="ignore"):
            lf = np.log2(np.maximum(f, 1e-6))
        if lo:
            g *= np.clip((lf - math.log2(lo)) / 0.5 + 0.5, 0, 1)
        if hi:
            g *= np.clip((math.log2(hi) - lf) / 0.5 + 0.5, 0, 1)
        g = np.sin(g * np.pi / 2) ** 2
        return np.fft.irfft(X * (g[:, None] if np.ndim(x) == 2 else g), n=n, axis=0).astype(np.float32)

    @staticmethod
    def lev(x):
        """Level in dB of a mono or stereo array: the root of the mean power (a full-scale sine reads -3)."""
        return 10 * math.log10(max(float(np.mean(np.square(x, dtype=np.float64))), 1e-14)) if len(x) else -140.0

    @staticmethod
    def active_lev(x, win=0.1):
        """Level in dB while something sounds: the mean power of the 100 ms windows within 15 dB of the loud ones
        (the 90th percentile), so the pauses of a spoken line and the room between two words do not pull it down."""
        k = max(int(win * SR), 1)
        p = np.square(x, dtype=np.float64)
        p = p.mean(1) if p.ndim == 2 else p
        n = len(p) // k
        if n < 2:
            return Render.lev(x)
        w = p[:n * k].reshape(n, k).mean(1)
        w = w[w > 1e-9]
        if not len(w):
            return -140.0
        top = np.percentile(w, 90)
        return 10 * math.log10(max(float(w[w >= top * 10 ** -1.5].mean()), 1e-14))

    @staticmethod
    def loudest(x, sec):
        """Level in dB of the loudest `sec` seconds of a mono or stereo array."""
        p = np.square(x, dtype=np.float64)
        p = p.mean(1) if p.ndim == 2 else p
        k = min(int(sec * SR), len(p))
        if k < 1:
            return -140.0
        cs = np.concatenate([[0.0], np.cumsum(p)])
        return 10 * math.log10(max(float((cs[k:] - cs[:-k]).max()) / k, 1e-14))

    @staticmethod
    def band_db(x, lo, hi):
        """Level in dB of a mono or stereo array between lo and hi Hz (its mean power there). For differences only."""
        v = np.asarray(x, np.float64)
        v = v.mean(1) if v.ndim == 2 else v
        if len(v) < 64:
            return -140.0
        pw = np.abs(np.fft.rfft(v)) ** 2
        fr = np.fft.rfftfreq(len(v), 1 / SR)
        return 10 * math.log10(max(float(pw[(fr >= lo) & (fr < hi)].sum()) / len(v) ** 2, 1e-20))

    @staticmethod
    def holds(m, strict=False):
        """The "hold" spans of the music as a list of objects (one object or a list in the edit list). strict: as written,
        for the check; otherwise only the usable ones."""
        h = (m or {}).get("hold")
        hs = [] if h is None else h if isinstance(h, list) else [h]
        if strict:
            return hs
        return [x for x in hs if isinstance(x, dict) and isinstance(x.get("from"), (int, float)) and isinstance(x.get("until"), (int, float))
                and x["until"] > x["from"]]

    def hold_spec(self, h):
        """One hold as sweep_filter's (type, from_hz, to_hz, until, open_s, db): the setup filter's defaults."""
        sd = STYLE["sound"].get("setup_filter", {})
        kind = h.get("type", sd.get("type", "band"))
        bt = self.edl.get("beat")
        beat = float(bt.get("period", 0) if isinstance(bt, dict) else bt or 0)
        open_s = float(h.get("open_s", beat if 0.2 <= beat <= 1.0 else sd.get("open_s", 0.4)))
        lo = float(h.get("from_hz", sd.get("from_hz", 250))) if kind in ("band", "hp") else None
        hi = float(h.get("to_hz", 900 if kind == "lp" else sd.get("to_hz", 1500))) if kind in ("band", "lp") else None
        return kind, lo, hi, float(h["until"]), open_s, float(h.get("db", sd.get("db", 0)))

    def hold_music(self, x, at, h):
        """The music held back again over one "hold" span: x (stereo, first sample at timeline second `at`) is the
        track's own up to "from", crosses onto the filtered sound over close_s, stays in the band and opens into
        "until" exactly as the setup filter does; from "until" on the samples are untouched."""
        a, spec = float(h["from"]), self.hold_spec(h)
        na = int(round((a - at) * SR))
        if na >= len(x) or spec[3] <= max(a, at):
            return x
        na = max(na, 0)
        pre = min(int(0.1 * SR), na)                       # a run-in, so the filter does not start on a step
        y = self.sweep_filter(x[na - pre:], at + (na - pre) / SR, spec)[pre:]
        n_end = min(int(round((spec[3] - at) * SR)), len(x)) - na
        r = max(min(int(float(h.get("close_s", 0.25)) * SR), n_end // 2), 1)
        w = np.linspace(0, 1, r, dtype=np.float32)[:, None]
        res = x.copy()
        res[na:] = y
        res[na:na + r] = x[na:na + r] * (1 - w) + y[:r] * w
        return res

    def filter_spec(self):
        """The setup filter of the music as (type, from_hz, to_hz, until, open_s, db), or None. "filter" is the full
        form; "filter_until" alone is the old low-pass (at "filter_hz", opening over 0.15 s) and stays as it was."""
        m = self.edl.get("music") or {}
        f = m.get("filter")
        if not isinstance(f, dict):
            return None
        sd = STYLE["sound"].get("setup_filter", {})
        if f.get("speech"):                                # the line is in the music file: the band the words need
            sd = dict(sd, **{"from_hz": 250, "to_hz": 4000, "db": -3, **STYLE["sound"].get("setup_filter_speech", {})})
        kind = f.get("type", sd.get("type", "band"))
        bt = self.edl.get("beat")
        beat = float(bt.get("period", 0) if isinstance(bt, dict) else bt or 0)
        open_s = float(f.get("open_s", beat if 0.2 <= beat <= 1.0 else sd.get("open_s", 0.4)))
        lo = float(f.get("from_hz", sd.get("from_hz", 250))) if kind in ("band", "hp") else None
        hi = float(f.get("to_hz", m.get("filter_hz", 900) if kind == "lp" else sd.get("to_hz", 1500))) if kind in ("band", "lp") else None
        return kind, lo, hi, float(f["until"]), open_s, float(f.get("db", sd.get("db", 0)))

    def sweep_filter(self, x, at, spec):
        """The music held back for the setup: x (stereo, its first sample at timeline second `at`) is kept between
        from_hz and to_hz until `until`, and over the last open_s seconds before it the band opens (in octaves, both
        edges at once) to the whole range. From `until` on the samples are the track's own, untouched. A short-time
        Fourier mask (43 ms windows, 11 ms steps, half-octave edges)."""
        kind, lo0, hi0, until, open_s, level = spec
        n_end = min(int(round((until - at) * SR)), len(x))
        if n_end < 64:
            return x
        nfft, hop = 2048, 512
        win = np.sqrt(np.hanning(nfft + 1)[:nfft]).astype(np.float32)
        pad = nfft
        nfr = (n_end + 2 * pad - nfft) // hop + 2
        src = np.zeros((pad + (nfr - 1) * hop + nfft, 2), np.float32)
        take = min(len(x), len(src) - pad)
        src[pad:pad + take] = x[:take]
        out = np.zeros_like(src)
        norm = np.zeros(len(src), np.float32)
        with np.errstate(divide="ignore"):
            lf = np.log2(np.maximum(np.fft.rfftfreq(nfft, 1 / SR), 1e-6))
        idx = np.arange(nfft)
        for k0 in range(0, nfr, 256):
            ks = np.arange(k0, min(k0 + 256, nfr))
            t = at + (ks * hop + nfft / 2 - pad) / SR
            u = np.clip((t - (until - open_s)) / max(open_s, 1e-6), 0, 1) if open_s > 0 else (t >= until).astype(float)
            g = np.ones((len(ks), len(lf)))
            if lo0:
                lo = lo0 * (15.0 / lo0) ** u
                g *= np.clip((lf[None, :] - np.log2(lo)[:, None]) / 0.5 + 0.5, 0, 1)
            if hi0:
                hi = hi0 * (30000.0 / hi0) ** u
                g *= np.clip((np.log2(hi)[:, None] - lf[None, :]) / 0.5 + 0.5, 0, 1)
            g = (np.sin(g * np.pi / 2) ** 2 * (10 ** (level * (1 - u) / 20))[:, None]).astype(np.float32)
            fr = src[ks[:, None] * hop + idx[None, :]] * win[None, :, None]          # frames x nfft x 2
            y = np.fft.irfft(np.fft.rfft(fr, axis=1) * g[:, :, None], n=nfft, axis=1).astype(np.float32) * win[None, :, None]
            for j, k in enumerate(ks):
                out[k * hop:k * hop + nfft] += y[j]
                norm[k * hop:k * hop + nfft] += win * win
        out /= np.maximum(norm, 1e-6)[:, None]
        res = x.copy()
        res[:n_end] = out[pad:pad + n_end]
        r = min(int(0.005 * SR), n_end)                    # 5 ms from the filtered sound onto the track's own, ending on `until`
        w = np.linspace(0, 1, r, dtype=np.float32)[:, None]
        res[n_end - r:n_end] = res[n_end - r:n_end] * (1 - w) + x[n_end - r:n_end] * w
        return res

    @staticmethod
    def reverb_ir(rt, seed=31):
        """A plate-like impulse response: decorrelated stereo noise (250 Hz to 7 kHz) that decays 60 dB in rt seconds."""
        n = max(int(rt * SR), 256)
        rs = np.random.RandomState(seed)
        ir = rs.standard_normal((n, 2)).astype(np.float32) * np.exp(-6.91 * np.arange(n) / n)[:, None].astype(np.float32)
        ir = Render.band(ir, 250, 7000)
        return ir / max(float(np.sqrt(np.sum(np.square(ir, dtype=np.float64)) / 2)), 1e-9)

    def level_speech(self, lines, music, target_pre, notes):
        """Every spoken clip at the same loudness, whatever its recording level, and each one clear of the music.
        lines: dicts with x (stereo), at (sample), idx, nat, duck (dB or None = the default), mid (dB). Per line:
        bring its speech band (300-4000 Hz, while someone talks) to one working level, run the clean-up chain there
        (so the compressor sits 8 dB under the line whatever the camera recorded), then place it target_pre LUFS
        (3 LU under the music; with no music, all lines alike). The lift is capped (a whisper lifted 25 dB is
        mostly noise). The duck is deepened, up to a limit, until the line stands 12 dB over the music in
        1-4 kHz. Fills each line's gain_db, over_db, duck and returns nothing."""
        sd = STYLE["sound"]
        ref, cap, loud_at = -20.0, float(sd.get("speech_max_gain_db", 26)), float(sd.get("speech_warn_gain_db", 15))
        chain = sd.get("speech_chain") or ""
        want, d_max = float(sd.get("speech_over_music_db", 12)), float(sd.get("duck_max_db", 18))
        N = len(music)
        for ln in lines:
            x = ln["x"]
            l0 = self.active_lev(self.band(x, 300, 4000))
            ln.update(gain_db=0.0, over_db=None, quiet=l0 < -75)
            if ln["quiet"]:                                # nothing in the speech band: leave it as recorded
                x = x * ln["nat"]
            else:
                g1 = ref - l0
                y = x * 10 ** (g1 / 20)
                if chain:
                    y = self.filt(y, chain.replace("{thr}", f"{10 ** ((ref - 8) / 20):.4f}"))
                big = len(y) >= int(0.8 * SR)
                l1 = -99.0
                if big:                                    # the loudness a listener gets, when the line is long enough to measure
                    f = os.path.join(self.tmp, f"sp{ln['idx']}.f32")
                    y.astype(np.float32).tofile(f)
                    l1 = self.loudness(["-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", f])[0]
                    os.remove(f)
                if l1 < -69:
                    l1 = self.active_lev(self.band(y, 300, 4000)) + 1.0
                g2 = (target_pre if target_pre is not None else ref) - l1
                if g1 + g2 > cap + 0.05:
                    warn(f"speech: clips[{ln['idx']}] is recorded very low: it needs {g1 + g2:+.0f} dB to sit with the film and is "
                         f"lifted {cap:.0f} dB only (its noise comes up with it), so it plays {g1 + g2 - cap:.0f} dB under the "
                         "other lines. Check the recording, or raise its \"nat\" (up to 4) if it is clean")
                    g2 = cap - g1
                elif g1 + g2 > loud_at:
                    warn(f"speech: clips[{ln['idx']}] is recorded low and is lifted {g1 + g2:.0f} dB to sit with the other lines: its "
                         "noise (room, wind, handling) comes up by as much. Listen to it")
                ln["gain_db"] = g1 + g2 + 20 * math.log10(max(ln["nat"], 1e-3))
                x = y * (10 ** (g2 / 20) * ln["nat"])
            ln["x"] = x
            a0, a1 = max(ln["at"], 0), min(ln["at"] + len(x), N)
            mus = music[a0:a1]
            ln["has_music"] = a1 - a0 > 64 and self.lev(mus) > -70
            dk = ln["duck"]
            auto = dk is None
            dk = float(sd["duck_db"]) if auto else abs(float(dk))
            if ln["has_music"] and not ln["quiet"]:
                s_mid = self.active_lev(self.band(x[a0 - ln["at"]:a1 - ln["at"]], 1000, 4000))
                m_mid = self.lev(self.band(mus, 1000, 4000))
                need = want - (s_mid - m_mid) - ln["mid"]
                if auto and dk and need > dk:
                    dk = min(need, max(d_max, dk))
                ln["over_db"] = s_mid - m_mid + dk + ln["mid"]
            elif not ln["has_music"]:
                dk = 0.0
            ln["duck"] = dk

    def duck_env(self, lines, N, protect):
        """The music's gain in dB under the spoken clips, and the same shape for the extra cut in the speech band.
        Down over 0.25 s before a line; back up over 0.25 s after it, unless a protected time (the music's start,
        the end of a hole, the end of the setup filter, the first frame of a silent clip that follows the line)
        comes first: the music is back at full level BY that time (80 ms are enough), because a drop that starts
        ducked is no drop."""
        t = np.arange(N, dtype=np.float32) / SR
        full, mid = np.zeros(N, np.float32), np.zeros(N, np.float32)
        r = 0.25
        for ln in lines:
            if not (ln["duck"] or ln["mid"]) or not ln["has_music"]:
                continue
            a, b = ln["at"] / SR, (ln["at"] + len(ln["x"])) / SR
            ps = [p for p in protect + ln["protect"] if b - 0.05 <= p <= b + r]
            up1 = min(ps) if ps else b + r
            up0 = b if up1 - b >= 0.08 else up1 - 0.08
            ps = [p for p in protect if a - r <= p <= a + 0.05]       # a hole ends just before the line: down after it, fast
            dn0 = a - r
            if ps:
                dn0 = max(ps)
            dn1 = max(a, dn0 + 0.03)
            env = np.clip(np.minimum((t - dn0) / max(dn1 - dn0, 1e-4), (up1 - t) / max(up1 - up0, 1e-4)), 0, 1)
            if ln["duck"]:
                full = np.minimum(full, -ln["duck"] * env)       # overlapping spans: the deepest wins, never summed
            if ln["mid"]:
                mid = np.minimum(mid, -ln["mid"] * env)
        return full, mid

    def level_effect(self, y, x, a0, track, music, refs):
        """One effect's gain in dB, set from the music it plays over, and whether it is a hit. A hit (half its peak
        within 0.15 s) is measured over its first 0.15 s and set `sfx_hit_db` over the track above 400 Hz (what a
        phone speaker plays); a riser, swell or whoosh over its loudest half second, `sfx_rise_db` under. A SHORT
        hit (a shutter, a tick: 90% of those 0.15 s of energy inside 80 ms) is measured over that length of its
        own, 20 ms at least, and never lifted past `sfx_short_peak_db` (-4 dBFS): averaged over 0.15 s a 30 ms
        click reads 7 dB low and was pushed to full scale. The edit
        list's "gain" trims that by up to 6 dB either way around 0.7. Over a bed that is held back (filtered,
        ducked, fading) the effect stays within 6 dB of what is actually playing. Returns (gain dB, hit, text)."""
        sd = STYLE["sound"]
        env = np.abs(y).max(1)
        pk = float(env.max())
        on = int(np.argmax(env > 0.5 * pk))
        hit = on < int(0.15 * SR)
        if hit and len(y) > 2 * SR:
            # a long sound that starts at full level and keeps going (an atmosphere, a crowd cut in mid-roar) is not a
            # hit: a hit has spent half its energy a second after its attack
            ce_ = np.cumsum(np.square(env, dtype=np.float64))
            if ce_[min(on + SR, len(ce_) - 1)] - ce_[on] < 0.5 * ce_[-1]:
                hit = False
        short = False
        if hit:
            w0, w1 = on, min(on + int(0.15 * SR), len(y))
            ce = np.cumsum(np.square(env[w0:w1], dtype=np.float64))
            own = int(np.argmax(ce >= 0.9 * ce[-1])) + 1 if len(ce) and ce[-1] > 0 else w1 - w0
            if own < int(0.08 * SR):
                short = True
                w1 = min(w0 + max(own, int(0.02 * SR)), len(y))
        else:
            k = min(int(0.5 * SR), len(y))
            cs = np.concatenate([[0.0], np.cumsum(np.square(env, dtype=np.float64))])
            w0 = int(np.argmax(cs[k:] - cs[:-k]))
            w1 = w0 + k
        seg = y[w0:w1]
        nom = float(sd.get("sfx_gain_nominal", 0.7))
        g_in = float(x.get("gain", nom))
        trim = float(np.clip(20 * math.log10(max(g_in, 1e-3) / nom), -6, 6))
        t0, t1 = max(a0 + w0, 0), min(a0 + (w0 + int(0.15 * SR) if short else w1), len(track))   # the music: never under 0.15 s of it
        trk = track[t0:t1] if t1 - t0 > 256 else track[:0]
        e_full, e_hi = self.lev(seg), self.lev(self.band(seg, 400))
        over = float(sd.get("sfx_hit_db", 5.5) if hit else sd.get("sfx_rise_db", -3))
        gone = not len(trk) or self.lev(trk) < refs["full"] - 20       # the track is silent or nearly gone here:
        t_full = refs["full"] - 6 if gone else self.lev(trk)           # the film's own level, less 6
        t_hi = refs["hi"] - 6 if gone else self.lev(self.band(trk, 400))
        g = t_hi + over - e_hi
        why = (f"short hit, over its own {(w1 - w0) * 1000 // SR} ms" if short else "hit") if hit else "rise"
        low = e_hi < e_full - 10
        if low:
            # mostly bass (a sub drop, a boom): chasing the little it has above 400 Hz would only make it boom, so
            # it is held to the track's whole level in that window plus a little
            g_full = t_full + float(sd.get("sfx_bass_over_db", 2)) - e_full
            if g_full < g:
                g = g_full
                why += ", mostly bass: set by its whole level"
        g += trim
        bed = music[t0:t1] if t1 - t0 > 256 else music[:0]
        if len(trk) and not low and self.lev(bed) > -50:   # a bed that is held back (filtered, ducked, fading out)
            b_hi = self.lev(self.band(bed, 400))
            if b_hi < self.lev(self.band(trk, 400)) - 3 and e_hi + g > b_hi + 6:
                g = b_hi + 6 - e_hi
                why += ", held to 6 dB over a held-back bed"
        top = float(sd.get("sfx_short_peak_db", -4.0)) if short else 0.0
        if pk > 0 and 20 * math.log10(pk) + g > top:        # never past full scale on its own; a short hit stays under it
            g = top - 20 * math.log10(pk)
            why += f", held to {top:g} dBFS peak" if short else ", at full scale"
        return g, hit, why

    def level_sustain(self, y, a0, g, why, music, drops):
        """A sound that is not a hit (a riser, a swell, an atmosphere) is held under what is playing for its whole
        length, not only in its loudest half second. Above 400 Hz (what a phone plays), half second by half second:
        a sound of 5 s or more (a bed) stays `sfx_rise_db` under the music as it plays there; a shorter one at most
        6 dB over it. And in the 2 s before a drop it stays `drop_jump_db` + 2 under the music's level in the 2 s after
        it, so the sound that builds the drop cannot take the drop's jump away. Returns (gain dB, text)."""
        sd = STYLE["sound"]
        N, n = len(music), len(y)
        if n < SR // 2:
            return g, why
        y_hi, m_hi = self.band(y, 400), self.band(music[max(a0, 0):min(a0 + n, N)], 400)
        k, over = SR // 2, (float(sd.get("sfx_rise_db", -3)) if n >= 5 * SR else 6.0)
        worst = 0.0
        for i in range(0, min(n, len(m_hi)) - k + 1, k):
            b_ = self.lev(m_hi[i:i + k])
            if b_ > -55:                                   # where the music plays at all (a hole is not a reference)
                worst = max(worst, self.lev(y_hi[i:i + k]) + g - (b_ + over))
        if worst > 0.5:
            g -= worst
            why += f", held {worst:.0f} dB more to stay " + (f"{-over:g} dB under" if over < 0 else f"within {over:g} dB of") + " the music as it plays"
        jump = float(sd.get("drop_jump_db", 6)) + 2
        for d in drops:
            i0, i1 = int((d - 2.5) * SR) - a0, int((d - 0.1) * SR) - a0
            j0, j1 = int(d * SR), min(int((d + 2) * SR), N)
            if i1 - max(i0, 0) < SR // 4 or i0 >= n or j1 - j0 < SR // 2:
                continue
            pre = self.lev(y_hi[max(i0, 0):min(i1, n)]) + g
            post = self.lev(self.band(music[j0:j1], 400))
            if post > -55 and pre > post - jump:
                g -= pre - (post - jump)
                why += f", held {pre - (post - jump):.0f} dB more so the drop at {d:g} s keeps its jump"
        return g, why

    def level_bass(self, y, a0, why, music):
        """No more bass from a sustained sound than the music plays above 400 Hz where it sounds: its part under
        150 Hz is turned down until, in every half second, it is 6 dB under the music as it plays there (a
        filtered setup has no bass of its own, and a deep atmosphere under it was +49 dB in the 40-120 Hz band)."""
        N, n = len(music), len(y)
        if n < SR // 2:
            return y, why
        low, m_hi = self.band(y, None, 150), self.band(music[max(a0, 0):min(a0 + n, N)], 400)
        k, worst = SR // 2, 0.0
        for i in range(0, min(n, len(m_hi)) - k + 1, k):
            b_ = self.lev(m_hi[i:i + k])
            if b_ > -55:
                worst = max(worst, self.lev(low[i:i + k]) - (b_ - 6.0))
        if worst > 0.5:
            y = y - low * (1 - 10 ** (-worst / 20))
            why += f", its bass under 150 Hz held {worst:.0f} dB, to 6 dB under the music's level there"
        return y, why

    def build_audio(self):
        e, fps = self.edl, self.fpsf
        N = int(round(self.nframes * SR / fps))
        music, speech, amb, sfxb = (np.zeros((N, 2), np.float32) for _ in range(4))
        self.stems = {"sfx_each": []}                      # kept for scripts/sound_qc.py (masking, speech over music)
        m = e.get("music") or {}
        sd = STYLE["sound"]
        notes = []
        lines, beds = [], []
        clips = [it for it in self.items]
        for n_it, it in enumerate(self.items):
            c = it["c"]
            if it["kind"] != "clip" or float(c.get("nat", 0)) <= 0:
                continue
            nat = float(c["nat"])
            name = os.path.basename(c["src"])
            if not probe(c["src"])["audio"]:
                warn(f"nat: {name} has no sound; clips[{it['idx']}] is silent")
                continue
            if c.get("ramp") or c.get("reverse"):
                warn(f"nat: clips[{it['idx']}] has a ramp/reverse; its natural sound is left out")
                continue
            sp = float(c.get("speed", 1))
            if not 0.25 <= sp <= 4:
                warn(f"nat: clips[{it['idx']}] runs at {sp}x (outside 0.25x-4x); its natural sound is left out")
                continue
            lead, tail = float(c.get("a_lead", 0)), float(c.get("a_tail", 0))
            is_speech = nat >= 0.5

            def venue(j):                                  # is the neighbour venue sound too (and cut straight onto this clip)?
                if not 0 <= j < len(clips) or clips[j]["kind"] != "clip":
                    return False
                d = clips[j]["c"]
                return (0 < float(d.get("nat", 0) or 0) < 0.5 and not d.get("ramp") and not d.get("reverse")
                        and 0.25 <= float(d.get("speed", 1)) <= 4 and probe(d["src"])["audio"])
            # two venue-sound clips in a row: each runs 30 ms past the cut and they cross over 60 ms at equal power
            # (an 8 ms fade either side of the cut is a hole in the room tone, heard as a tick on every cut)
            x_in = not is_speech and not lead and venue(n_it - 1) and not float(clips[n_it - 1]["c"].get("a_tail", 0))
            x_out = not is_speech and not tail and venue(n_it + 1) and not float(clips[n_it + 1]["c"].get("a_lead", 0))
            h = float(sd.get("venue_xfade_ms", 60)) / 2000
            if x_in:
                lead = h
            if x_out:
                tail = h
            lead = min(lead, c["in"] / sp)
            fr = c.get("freeze", 0)
            fr = fr.get("dur", 0) if isinstance(fr, dict) else fr
            moving = it["nf"] / fps - float(fr)
            n = int(round((moving + lead + tail) * SR))
            if abs(sp - 1) < 1e-6:
                x = self.decode(c["src"], c["in"] - lead, moving + lead + tail + 0.05)
            else:
                # a time-stretcher moves onsets (atempo: 10-170 ms early, and not by a constant). Decode with a
                # pre-roll, measure this stretcher's own lag on a click at this speed, and cut the head to match
                af, lag = self.stretch(sp)
                src0 = c["in"] - lead * sp
                pre = min(0.25, src0 / sp)
                x = self.decode(c["src"], src0 - pre * sp, (moving + lead + tail + pre + 0.3) * sp, af)
                k0 = int(round((pre + lag) * SR))
                x = x[k0:] if k0 >= 0 else np.concatenate([np.zeros((-k0, 2), np.float32), x])
            x = x[:n]
            if len(x) < 64:
                continue
            fi = int((2 * h if x_in else 0.04 if lead else 0.008) * SR)
            fo = int((2 * h if x_out else 0.10 if tail else 0.008) * SR)
            fi, fo = min(fi, len(x) // 2), min(fo, len(x) // 2)
            if x_in:
                x[:fi] *= np.sin(np.linspace(0, np.pi / 2, fi, dtype=np.float32))[:, None]
            else:
                x[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None]
            if x_out:
                x[-fo:] *= np.cos(np.linspace(0, np.pi / 2, fo, dtype=np.float32))[:, None]
            else:
                x[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
            at = int(round((it["f0"] / fps - lead) * SR))
            if is_speech:
                nxt = clips[n_it + 1] if n_it + 1 < len(clips) else None
                quiet_next = nxt is not None and not tail and not (nxt["kind"] == "clip" and float(nxt["c"].get("nat", 0) or 0) >= 0.5)
                lines.append(dict(x=x, at=at, idx=it["idx"], nat=nat, duck=c.get("duck", m.get("duck")),
                                  mid=abs(float(c.get("duck_mid", m.get("duck_mid", 0)) or 0)),
                                  protect=[(it["f0"] + it["nf"]) / fps] if quiet_next else []))
            else:
                beds.append(dict(x=x * nat, at=at, idx=it["idx"]))
        # venue sound: clips within 9 dB of each other (one shot by the speaker stack does not jump out of the rest)
        if len(beds) >= 2:
            lv = [self.lev(b["x"]) for b in beds]
            live = [v for v in lv if v > -70]
            if len(live) >= 2:
                med, half = float(np.median(live)), float(sd.get("venue_match_db", 9)) / 2
                moved = []
                for b, v in zip(beds, lv):
                    d = float(np.clip(v, med - half, med + half)) - v if v > -70 else 0.0
                    if abs(d) > 0.05:
                        b["x"] = b["x"] * 10 ** (d / 20)
                        moved.append(f"clips[{b['idx']}] {d:+.1f} dB")
                if moved:
                    notes.append("venue sound matched within %g dB: %s" % (2 * half, ", ".join(moved)))
        hp = float(sd.get("venue_highpass_hz", 120))       # wind, handling and the PA's sub rumble: not part of the room
        for b in beds:
            self.place(amb, b["x"], b["at"])
        if beds and hp > 0:
            amb = self.band(amb, lo=hp)
        ab = e.get("ambience")
        abed = None
        if ab:
            a_in, a_at = float(ab.get("in", 0)), float(ab.get("at", 0))
            y = self.decode(ab["src"], a_in, float(ab["out"]) - a_in if "out" in ab else max(self.total - a_at, 0.1))
            y, _ = self.dc_block(y)
            y = y[:max(N - int(round(a_at * SR)), 0)] * float(ab.get("gain", sd.get("ambience_gain", 0.25)))
            f_ = min(int(0.25 * SR), len(y) // 2)
            if f_:
                y[:f_] *= np.linspace(0, 1, f_, dtype=np.float32)[:, None]
                y[-f_:] *= np.linspace(1, 0, f_, dtype=np.float32)[:, None]
            abed = np.zeros((N, 2), np.float32)
            self.place(abed, self.band(y, lo=hp) if hp > 0 and len(y) > 64 else y, int(round(a_at * SR)))
            if len(y) < (self.total - a_at - 0.5) * SR and self.mode != "render":     # a render has said it in its check
                warn(f"ambience: {os.path.basename(ab['src'])} ends {self.total - a_at - len(y) / SR:.1f} s before the film does")
        track = None                                       # the music as the track has it (gain and fades only)
        mute_eff = []
        hole_g, holes = None, []                           # the holes' gain (0 inside, 5 ms ramps): effects that run into one take it too
        if m:
            at = float(m.get("at", 0))
            need = self.total - at + 0.5
            x = self.decode(m["src"], float(m.get("start", 0)), need)
            self.stems["music_src"] = x.copy()             # as the file has it: sound_qc.py looks for flat tops in it
            x, dc_off = self.dc_block(x)
            if dc_off:
                notes.append(f"a constant offset of {dc_off * 100:.2f}% of full scale taken out of the music")
            xt = x
            spec = self.filter_spec()
            if spec and spec[3] > at:
                x = self.sweep_filter(x, at, spec)
                # what the filter costs where consonants sit (1.5-3 kHz), against the track as the file has it, over
                # the held part of the setup (before the band opens): a spoken line inside the music file pays this
                fq = m.get("filter") or {}
                n1 = min(int(round((spec[3] - spec[4] - at) * SR)), len(x), len(xt))
                cost = self.band_db(x[:n1], 1500, 3000) - self.band_db(xt[:n1], 1500, 3000) if n1 > SR // 4 else None
                own = [k_ for k_ in ("from_hz", "to_hz", "db") if k_ in fq]
                which = ("the speech-safe band (\"speech\": true: a spoken line is in the music file)" if fq.get("speech") else
                         "the default band") + (", with your own " + ", ".join(own) if own else "") if spec[0] == "band" else f"type {spec[0]}"
                self.stems["setup_filter"] = {"kind": spec[0], "from_hz": spec[1], "to_hz": spec[2], "db": spec[5], "until": spec[3],
                                              "open_s": spec[4], "speech": bool(fq.get("speech")),
                                              "consonant_db": None if cost is None else round(cost, 1)}
                notes.append("setup filter: %s%s until %g s, opening over %.2f s; %s" % (
                    f"{spec[1]:g}-{spec[2]:g} Hz" if spec[0] == "band" else f"under {spec[2]:g} Hz" if spec[0] == "lp" else f"over {spec[1]:g} Hz",
                    f" at {spec[5]:+g} dB" if spec[5] else "", spec[3], spec[4], which)
                    + ("" if cost is None else f". At 1.5-3 kHz, where consonants sit, the setup is {cost:+.1f} dB against the unfiltered track"
                       + ("" if fq.get("speech") or cost > -4 else ": if a spoken line is part of the music file it is thinned by that "
                          "much; \"filter\": {\"until\": t, \"speech\": true} keeps the band the words need (the drop then jumps less)")))
            elif m.get("filter_until") and m["filter_until"] > at:
                lp = self.decode(m["src"], float(m.get("start", 0)), need, "lowpass=f=%d,lowpass=f=%d,volume=0.8" % (int(m.get("filter_hz", 900)), int(m.get("filter_hz", 900))))
                lp, _ = self.dc_block(lp)
                nmin = min(len(x), len(lp))
                x, lp, xt = x[:nmin], lp[:nmin], xt[:nmin]
                tt = np.arange(nmin, dtype=np.float32) / SR + at
                mixv = np.clip((tt - float(m["filter_until"])) / 0.15 + 1, 0, 1)[:, None]
                x = lp * (1 - mixv) + x * mixv
            for h in self.holds(m):
                if float(h["until"]) > at:
                    nx = len(x)
                    x = self.hold_music(x, at, h)[:nx]
                    hs = self.hold_spec(h)
                    i0h, i1h = max(int(round((float(h["from"]) + 0.3 - at) * SR)), 0), max(int(round((hs[3] - hs[4] - at) * SR)), 0)
                    costh = self.band_db(x[i0h:i1h], 1500, 3000) - self.band_db(xt[i0h:i1h], 1500, 3000) if i1h - i0h > SR // 4 and len(xt) >= i1h else None
                    notes.append("hold: the music held to %s%s from %g to %g s, opening over %.2f s" % (
                        f"{hs[1]:g}-{hs[2]:g} Hz" if hs[0] == "band" else f"under {hs[2]:g} Hz" if hs[0] == "lp" else f"over {hs[1]:g} Hz",
                        f" at {hs[5]:+g} dB" if hs[5] else "", float(h["from"]), hs[3], hs[4])
                        + ("" if costh is None else f"; at 1.5-3 kHz it is {costh:+.1f} dB against the unfiltered track"))
            a0 = int(round(at * SR))
            end = max(min(a0 + len(x), N), 0)                  # fade out where the music stops: film end or track end
            fo = min(int(float(m.get("fade_out", 0.6)) * SR), max(end - max(a0, 0), 0))

            def lay(src_, bus):
                src_ = src_ * float(m.get("gain", 1))
                fi = int(float(m.get("fade_in", 0.02)) * SR)
                if fi:
                    src_[:fi] *= np.linspace(0, 1, min(fi, len(src_)), dtype=np.float32)[:fi, None]
                self.place(bus, src_, a0)
                if fo > 0:
                    bus[end - fo:end] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None]
            lay(x, music)
            if e.get("sfx"):                               # the effects are levelled against the track as it is, not
                if xt is x:                                # against a setup that is filtered, muted or ducked
                    track = music.copy()
                else:
                    track = np.zeros((N, 2), np.float32)
                    lay(xt, track)
            ts = m.get("tape_stop")
            if ts and 0 <= ts["at"] < self.total:
                i0, n = int(ts["at"] * SR), max(int(float(ts.get("dur", 0.6)) * SR), 64)
                u = np.arange(n, dtype=np.float64) / n
                pos = i0 + n * (u - u * u / 2)                     # playback speed falls 1 -> 0 in a straight line
                k = np.minimum(pos.astype(np.int64), N - 2)
                fr = (pos - k).astype(np.float32)[:, None]
                seg = music[k] * (1 - fr) + music[k + 1] * fr
                if m.get("tape_stop_lp"):
                    # a slowing record loses its top as it loses speed: a one-pole low-pass whose cutoff falls with
                    # the speed (16 kHz at full speed to 250 Hz at rest)
                    al = 1 - np.exp(-2 * np.pi * (250 + 15750 * (1 - u) ** 2) / SR)
                    z = np.zeros(2)
                    s64 = seg.astype(np.float64)
                    for j in range(n):
                        z += al[j] * (s64[j] - z)
                        s64[j] = z
                    seg = s64.astype(np.float32)
                seg *= np.clip((1 - u) / 0.25, 0, 1).astype(np.float32)[:, None]      # the last quarter dies away
                i1 = min(i0 + n, N)
                music[i0:i1] = seg[:i1 - i0]
                i2 = min(int(ts["resume"] * SR), N) if "resume" in ts else N
                music[i1:i2] = 0
                r = min(int(0.005 * SR), N - i2)
                if r > 0:
                    music[i2:i2 + r] *= np.linspace(0, 1, r, dtype=np.float32)[:, None]
                notes.append(f"tape stop at {ts['at']}s" + (" (top rolled off)" if m.get("tape_stop_lp") else ""))
            self.stems["music_unmuted"] = music.copy() if m.get("mute") else None
            throws = []
            for a, b2 in m.get("mute", []):
                # The music is back at FULL level on the frame the hole ends (the ramp sits inside the hole, it
                # used to straddle the edge and shave 2.5 ms off the drop). And when the track's own hit starts
                # up to 45 ms before that frame (a drop time is only known to a few hundredths), the mute ends
                # just before the hit, so its attack is whole: sound leads picture by less than a frame or two.
                hit = self.hit_before(music.mean(1), float(b2)) if 0 < b2 < self.total else None
                b_eff = float(b2)
                if hit is not None and hit > a + 0.03:
                    b_eff = hit - 0.002
                    notes.append(f"hole {a:g}-{b2:g} s: the music's hit starts {1000 * (b2 - hit):.0f} ms before the hole ends, so the "
                                 f"mute ends at {b_eff:.3f} s and the hit is whole")
                mute_eff.append((float(a), b_eff))
                i0, i1, r = int(a * SR), int(round(b_eff * SR)), int(0.005 * SR)
                if m.get("throw") and i0 > 0 and b_eff - a > 0.12:
                    # a reverb throw: the last 0.3 s before the hole go through a plate that comes up under them and
                    # rings on into the hole (so nothing starts AT the hole), and is gone 60 ms before it ends
                    span = min(float(m.get("tail", b_eff - a - 0.06)), b_eff - a - 0.06)
                    k0 = max(i0 - int(0.3 * SR), 0)
                    dry = self.stems["music_unmuted"][k0:i0].copy()
                    dry[:min(480, len(dry))] *= np.linspace(0, 1, min(480, len(dry)), dtype=np.float32)[:, None]
                    ir = self.reverb_ir(max(span * 1.5, 0.2))
                    nfft = 1 << int(math.ceil(math.log2(len(dry) + len(ir))))
                    wet = np.fft.irfft(np.fft.rfft(dry, nfft, axis=0) * np.fft.rfft(ir, nfft, axis=0), nfft, axis=0)
                    wet = wet[:len(dry) + int(span * SR)].astype(np.float32)
                    nt = len(wet) - len(dry)
                    if nt > 64 and self.lev(dry) > -70:
                        wet *= 10 ** ((self.lev(dry) - 8 - self.lev(wet[len(dry):len(dry) + max(nt // 4, 64)])) / 20)
                        wet[len(dry):] *= (np.cos(np.linspace(0, np.pi / 2, nt, dtype=np.float32)) ** 2)[:, None]
                        throws.append((k0, wet))
                        self.stems.setdefault("throw", []).append((float(a), float(a) + nt / SR))
                g = np.ones(N, np.float32)
                g[max(i0, 0):min(i1, N)] = 0
                g = np.convolve(g, np.ones(r, np.float32) / r, "same")      # 5 ms ramps: down around `a`, up ending on i1
                up0, up1 = max(i1 - r, 0), min(i1, N)
                g[up0:up1] = np.linspace(0, 1, r, dtype=np.float32)[:up1 - up0]
                g[up1:min(up1 + r, N)] = 1
                music *= g[:, None]
                hole_g = g if hole_g is None else hole_g * g
                holes.append((max(i0, 0), min(i1, N)))
                if abed is not None:
                    abed *= g[:, None]                     # the hole is silence: the room tone stops with the music
            if mute_eff:
                self.stems["mute_eff"] = mute_eff
            for i0, wet in throws:
                self.place(music, wet, i0)
            if throws:
                notes.append(f"reverb throw into {len(throws)} hole(s)")
            if m.get("throw") and not throws:
                warn("music.throw: no hole of 0.12 s or more to throw into (it needs a \"mute\" span); nothing was added")
        if abed is not None:
            self.place(amb, abed, 0)
        # ---- speech: levelled, then the music makes room
        if lines:
            target_pre = None
            if m and float(np.abs(music).max()) > 1e-4:
                f = os.path.join(self.tmp, "mus.f32")
                music.tofile(f)
                i_m = self.loudness(["-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", f])[0]
                os.remove(f)
                if i_m > -60:
                    target_pre = i_m - float(sd.get("speech_under_lu", 3))
            self.level_speech(lines, music, target_pre, notes)
            for ln in lines:
                self.place(speech, ln["x"], ln["at"])
            if m:
                spec = self.filter_spec()
                protect = [float(m.get("at", 0))] + [b for _, b in mute_eff] + [float(b) for _, b in m.get("mute", [])]
                protect += [spec[3]] if spec else [float(m["filter_until"])] if m.get("filter_until") else []
                protect += [float(h["until"]) for h in self.holds(m)]
                duck_db, mid_db = self.duck_env(lines, N, protect)
                if duck_db.any():
                    music *= (10 ** (duck_db / 20))[:, None]
                if mid_db.any():
                    music += self.band(music, 300, 4000) * (10 ** (mid_db / 20) - 1)[:, None]
                if duck_db.any() or mid_db.any():
                    notes.append(f"music ducked {-duck_db.min():.0f} dB under speech"
                                 + (f" and {-mid_db.min():.0f} dB more at 300-4000 Hz" if mid_db.any() else ""))
            for ln in lines:
                notes.append(f"speech: clip {ln['idx']} " + ("nothing in the speech band, left as recorded" if ln["quiet"] else
                             f"{ln['gain_db']:+.1f} dB, " + (f"{ln['over_db']:+.1f} dB over music" if ln["over_db"] is not None
                                                             else "no music under it")))
                if ln["over_db"] is not None and ln["over_db"] < float(sd.get("speech_over_music_db", 12)) - 0.5:
                    warn(f"speech: clips[{ln['idx']}] stands only {ln['over_db']:.0f} dB over the music in 1-4 kHz (12 is clear) with the "
                         f"music ducked {ln['duck']:.0f} dB. Duck deeper (\"duck\": {ln['duck'] + 12 - ln['over_db']:.0f} on the clip), "
                         "add \"duck_mid\", or move the line off the loud passage")
        # ---- effects
        hit_db = np.zeros(N, np.float32)
        refs, lev_notes = None, []
        if track is not None and float(np.abs(track).max()) > 1e-4 and e.get("sfx"):
            refs = {"full": self.loudest(track, 3.0), "hi": self.loudest(self.band(track, 400), 3.0),
                    "sub": self.loudest(self.band(track, None, 120), 1.0)}
        hp_sfx = float(sd.get("sfx_highpass_hz", 35))
        spec_ = self.filter_spec() if m else None
        drops_at = sorted({float(b) for _, b in (m.get("mute", []) if m else [])}
                          | ({float(spec_[3])} if spec_ else {float(m["filter_until"])} if m and m.get("filter_until") else set()))
        drops_at = sorted(set(drops_at) | {float(h["until"]) for h in self.holds(m)})
        for x in e.get("sfx", []):
            if x["at"] >= self.total:
                warn(f"sfx at {x['at']}s is after the end of the film ({self.total:.2f}s)")
                continue
            s_in = float(x.get("in", 0))
            y = self.decode(x["src"], s_in, float(x["out"]) - s_in if "out" in x else None)
            if x.get("reverse"):
                y = y[::-1].copy()
            for key, ramp in (("fade_in", (0, 1)), ("fade_out", (1, 0))):
                k = min(int(float(x.get(key, 0)) * SR), len(y))
                if k > 1:
                    w = np.linspace(ramp[0], ramp[1], k, dtype=np.float32)[:, None]
                    if key == "fade_in":
                        y[:k] *= w
                    else:
                        y[-k:] *= w
            if x.get("pan"):                               # constant power: -1 left, 0 as recorded, 1 right
                th = (float(x["pan"]) + 1) * np.pi / 4
                y = y * np.array([math.cos(th), math.sin(th)], np.float32) * math.sqrt(2)
            a0 = int(round(x["at"] * SR))
            name = os.path.basename(x["src"])
            if len(y) > N - a0 > 0 and (len(y) > 5 * SR or "_pack" in x) and "fade_out" not in x:
                # a long sound the film ends inside (an atmosphere, a crowd): it fades over the film's last second
                # instead of being cut dead on the last sample
                y = y[:N - a0].copy()
                k = min(int(1.0 * SR), len(y) // 2)
                if k > 1:
                    y[-k:] *= np.linspace(1, 0, k, dtype=np.float32)[:, None]
                notes.append(f"{name} runs past the end of the film: faded out over its last {k / SR:.1f} s")
            pk0 = float(np.abs(y).max()) if len(y) else 0.0
            if refs and pk0 > 1e-4 and len(y) > 256 and m.get("sfx_level", sd.get("sfx_level", True)):
                if hp_sfx > 0:
                    y = self.band(y, lo=hp_sfx)            # under 35 Hz nothing plays it and the limiter still pays for it
                g, hit, why = self.level_effect(y, x, a0, track, music, refs)
                sustained = not hit and ("_pack" in x or len(y) >= 5 * SR)      # the kit's own short swell and riser stay as they were
                if sustained:
                    g, why = self.level_sustain(y, a0, g, why, music, drops_at)
                y = y * 10 ** (g / 20)
                sub = self.band(y, None, 120)
                e_sub = self.loudest(sub, min(0.5, len(y) / SR))
                if e_sub > refs["sub"] + 0.5:               # no more bass than the track's own loudest second
                    y = y - sub * (1 - 10 ** ((refs["sub"] - e_sub) / 20))
                    why += f", sub held {e_sub - refs['sub']:.0f} dB"
                if sustained:
                    y, why = self.level_bass(y, a0, why, music)
                if "mostly bass" in why and hit and "_pack" in x:
                    warn(f"sfx {name} at {x['at']:g} s is mostly bass (above 400 Hz it is more than 10 dB under its whole level): "
                         "a phone plays almost none of it, and it adds nothing to the drop there. packs.py kit picks an impact "
                         "by the share of its attack above 400 Hz: take that one, or keep this for big speakers only")
                lev_notes.append(f"{name} at {x['at']:g} s {20 * math.log10(max(float(np.abs(y).max()), 1e-6) / pk0):+.1f} dB ({why})")
            else:
                y = y * float(x.get("gain", 1))
            if hole_g is not None and len(y):
                # the hole is silence for everything that was already playing when it began (a long sound, a tail):
                # it takes the hole's gain as the music does. What starts in the hole or on the drop is left alone
                for h0, h1 in holes:
                    if a0 < h0 - int(0.05 * SR) and a0 + len(y) > h0:
                        k0, k1 = h0 - int(0.01 * SR) - a0, min(h1 + int(0.01 * SR) - a0, len(y))
                        if float(np.abs(y[max(h0 - a0, 0):min(h1 - a0, len(y))]).max(initial=0)) > 10 ** (-70 / 20):
                            y = y.copy()
                            y[k0:k1] *= hole_g[a0 + k0:a0 + k1, None]
                            notes.append(f"{name} silenced in the hole at {h0 / SR:.2f} s")
            self.place(sfxb, y, a0)
            self.stems["sfx_each"].append((x["src"], float(x["at"]), y))
            # The music makes room for the ATTACK of a hit only: a short, shallow dip. An effect's tail does not hold
            # the music down (a side-chain keyed on the whole effect took 3-8 dB out of the drop for up to 0.75 s),
            # and slow-attack sounds (riser, swell, whoosh) do not dip it at all.
            env = np.abs(y).max(1) if len(y) else np.zeros(1, np.float32)
            pk = float(env.max())
            on = int(np.argmax(env > 0.5 * pk)) if pk > 0 else 0
            if pk > 0.05 and on < int(0.15 * SR):
                depth = float(sd.get("sfx_duck_db", 2.5)) * min(1.0, pk / 0.3)
                i0 = a0 + on
                at_n, hold, rel = int(0.005 * SR), int(float(sd.get("sfx_duck_hold_ms", 60)) / 1000 * SR), \
                    max(int(float(sd.get("sfx_duck_release_ms", 50)) / 1000 * SR), 1)
                shape = np.concatenate([np.linspace(0, 1, at_n, dtype=np.float32), np.ones(hold, np.float32),
                                        np.linspace(1, 0, rel, dtype=np.float32)]) * -depth
                j0 = i0 - at_n
                k0, k1 = max(j0, 0), min(j0 + len(shape), N)
                if k1 > k0:
                    hit_db[k0:k1] = np.minimum(hit_db[k0:k1], shape[k0 - j0:k1 - j0])
        if lev_notes:
            notes.append("effects set from the music above 400 Hz: " + ", ".join(lev_notes))
        for it in self.items:                              # the sound of Joe's own sign-off tag, if it has one
            tg = (it.get("so") or {}).get("clip")
            if not tg or tg["nat"] <= 0:
                continue
            dsec = it["nf"] / fps
            y = self.decode(tg["src"], float(tg["in"]), dsec)
            y, _ = self.dc_block(y)
            if len(y) < 256 or float(np.abs(y).max()) < 1e-4:
                continue

            def loudest(z, sec=1.0):                       # RMS of the loudest second
                k = min(int(sec * SR), len(z))
                cs = np.concatenate([[0.0], np.cumsum(np.square(z.mean(1), dtype=np.float64))])
                return math.sqrt(max(float((cs[k:] - cs[:-k]).max()) / k, 1e-14))
            # loudness-safe: whatever level the tag was exported at, it sits 3 dB under the music's loudest second
            # (boost capped at 12 dB, cut at 20), so it can neither vanish nor jump out of the film
            g_ = 1.0
            ref = loudest(music) if float(np.abs(music).max()) > 1e-4 else 0.0
            if ref > 0:
                g_ = float(np.clip(ref * 10 ** (-3 / 20) / loudest(y), 0.1, 4.0))
            y = y * (g_ * tg["nat"])
            fi_, fo_ = min(int(0.01 * SR), len(y) // 2), min(int(max((it["so"]["fade_out"]), 0.01) * SR), len(y) // 2)
            y[:fi_] *= np.linspace(0, 1, fi_, dtype=np.float32)[:, None]
            y[-fo_:] *= np.linspace(1, 0, fo_, dtype=np.float32)[:, None]
            self.place(sfxb, y, int(round(it["f0"] / fps * SR)))
            notes.append(f"sign-off clip sound at {20 * math.log10(g_ * tg['nat']):+.1f} dB"
                         + (" (levelled to 3 dB under the music's loudest second)" if ref > 0 else ""))
        if m and m.get("sfx_duck", sd.get("sfx_duck", True)) and hit_db.any():
            music *= (10 ** (hit_db / 20))[:, None]
            notes.append(f"music dips {-hit_db.min():.1f} dB under the attack of {int((np.diff((hit_db < 0).astype(np.int8)) > 0).sum() + (hit_db[0] < 0))} hit(s)")
        self.stems.update(music=music, speech=speech, amb=amb, sfx=sfxb)
        mix = music + speech + amb + sfxb
        guide = bool(m and m.get("guide"))
        rest = speech + amb + sfxb if guide else None
        # AAC overshoots by up to 4 dB when a film starts at full level from its first sample: 30 ms in, 10 ms out
        for n_f, ramp in ((min(int(0.03 * SR), N // 2), (0, 1)), (min(int(0.01 * SR), N // 2), (1, 0))):
            if n_f:
                sl = slice(0, n_f) if ramp == (0, 1) else slice(N - n_f, N)
                mix[sl] *= np.linspace(ramp[0], ramp[1], n_f, dtype=np.float32)[:, None]
                if guide:
                    rest[sl] *= np.linspace(ramp[0], ramp[1], n_f, dtype=np.float32)[:, None]
        target = float(e.get("lufs", STYLE["delivery"]["lufs"]))
        wav = os.path.join(self.tmp, "mix.f32")
        if guide:
            # The guide is left out, so what remains (speech, venue sound, effects) is levelled on its own to the
            # film's target. Loudness is gated: silence between the sounds does not count. (Giving it "the gain
            # the full mix needed" left a spoken line 10 dB low.)
            mix = rest
            # ducks, dips and tape stops describe music that is not there
            notes = [re.sub(r", [-+][\d.]+ dB over music", "", n_) for n_ in notes if n_.startswith(("speech:", "venue"))]
        peak = float(np.abs(mix).max()) if N else 0.0
        info = "silent"
        landed = None
        if peak > 1e-4:
            mix.tofile(wav)
            src = ["-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", wav]
            I, TP = self.loudness(src)
            if I > -69:
                G = target - I
                ceil = float(STYLE["sound"]["true_peak_db"])
                if TP + G <= ceil - 0.2:
                    mix *= 10 ** (G / 20)
                    info = f"gain {G:+.1f} dB, no limiter"
                    self.stems["gain_db"] = G
                    landed = target
                else:
                    # A limiter takes loudness away with the peaks, and the more the gain, the more it takes: one
                    # correction is not enough when a quiet spoken film needs 10 dB of it. Up to five passes, each
                    # correcting by what the last one missed, until the film is within 0.2 LU of its target.
                    dry, need0 = mix, TP + G - ceil + 0.5
                    for p_ in range(5):
                        lim = self.filt(dry, f"volume={G:.2f}dB,aresample=192000,alimiter=limit={ceil - 0.5:.1f}dB:level=disabled:"
                                             f"attack=3:release=60:latency=1,aresample={SR}")
                        lim.tofile(wav)
                        I2, _ = self.loudness(src)
                        if abs(target - I2) <= 0.2 or I2 < -69 or p_ == 4:
                            break
                        G += target - I2
                    mix, landed = lim, I2
                    info = (f"gain {G:+.1f} dB with limiter (peaks needed {need0:.1f} dB of reduction at first, "
                            f"{TP + G - ceil + 0.5:.1f} dB after {p_ + 1} pass(es))")
                    self.stems["gain_db"] = G
                    if I2 > -69 and abs(target - I2) > 0.3:
                        k = int(np.argmax(np.abs(dry).max(1)))
                        warn(f"loudness: the film lands at {I2:.1f} LUFS, {abs(target - I2):.1f} LU {'under' if I2 < target else 'over'} its "
                             f"target of {target:g} after five passes of the limiter: the peak at {k / SR:.1f} s holds the whole film "
                             "down. Lower what sounds at that second (an effect's gain, a shout in a spoken clip) or the \"lufs\" target")
            else:
                info = "too quiet or short to measure; level untouched"
        if guide:
            # seconds with nothing to hear (100 ms windows under -60 dBFS, runs of 1 s or more)
            k = SR // 10
            nwin = N // k
            rms = np.sqrt((mix[:nwin * k].reshape(nwin, k, 2) ** 2).mean(axis=(1, 2))) if nwin else np.zeros(0)
            quiet, run, sil = rms < 1e-3, 0, 0
            for q in list(quiet) + [False]:
                if q:
                    run += 1
                else:
                    sil += run if run >= 10 else 0
                    run = 0
            sil /= 10
            self.guide_silence = sil
            lock = (f"{sil:.1f} s of {self.total:.1f} s are silent: this file is a PICTURE LOCK for Joe to add sound "
                    "to, not a finished film. Say so when you hand it over")
            info = ((f"guide track left out (music.guide); speech and effects levelled on their own to {target:g} LUFS "
                     f"({info}); {sil:.1f} s of {self.total:.1f} s silent: a picture lock, not a finished film")
                    if peak > 1e-4 else
                    "guide track left out (music.guide) and nothing else sounds: the film is silent, a picture lock")
            warn("music.guide: " + lock)
        mix.tofile(wav)
        if peak > 1e-4 and not guide:
            notes += self.sound_report(mix, wav, lines, mute_eff, landed, target)
        self.audio_info = "; ".join([info] + notes)
        self.mix_tp = self.loudness(["-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", wav])[1] if peak > 1e-4 else -99.0
        return wav

    def sound_report(self, mix, wav, lines, mute_eff, landed, target):
        """What the finished mix does where it matters, as notes for the render's "sound:" line: how far the drop
        jumps (warned under 6 dB above 500 Hz, which is all a phone plays), and how far a spoken hook sits under
        the body of the film."""
        out = []
        m = self.edl.get("music") or {}
        N = len(mix)
        spec = self.filter_spec()
        drops = [float(b) for _, b in m.get("mute", [])]   # a hole ends on the drop; with no hole, the setup filter does
        fu = spec[3] if spec else m.get("filter_until")
        held = fu is not None and (not drops or any(abs(float(fu) - d) < 0.5 for d in drops))      # filtered up to this drop
        if fu is not None and not drops:
            drops.append(float(fu))
        hold_ends = [float(h["until"]) for h in self.holds(m)]         # a hold ends on a later drop: measured like the first
        drops += [h for h in hold_ends if not any(abs(h - d) < 0.5 for d in drops)]
        held0 = held
        drops = [d for d in sorted(drops) if 0.6 < d < self.total - 0.6]
        if drops:
            hi = self.band(mix, lo=500)
            bed = bed_hi = None
            for d in drops:
                held = any(abs(h - d) < 0.5 for h in hold_ends) or (held0 and (fu is None or abs(float(fu) - d) < 0.5 or d == drops[0]))
                i0, i1, j0, j1 = int(max(d - 2.5, 0) * SR), int((d - 0.5) * SR), int(d * SR), min(int((d + 2) * SR), N)
                # a spoken line in the setup is levelled to be heard, so the whole mix there can be as loud above
                # 500 Hz as the drop: what has to jump is the music (and effects) under and after the line
                said = [ln for ln in lines if not ln["quiet"] and ln["at"] < i1 and ln["at"] + len(ln["x"]) > i0]
                src, src_hi, what = mix, hi, "the sound"
                if said and self.stems.get("music") is not None:
                    if bed is None:
                        bed = self.stems["music"] + (self.stems["sfx"] if self.stems.get("sfx") is not None else 0)
                        bed_hi = self.band(bed, lo=500)
                    src, src_hi, what = bed, bed_hi, "the music and effects"
                full, top = self.lev(src[j0:j1]) - self.lev(src[i0:i1]), self.lev(src_hi[j0:j1]) - self.lev(src_hi[i0:i1])
                fxn = ""
                sfx_ = self.stems.get("sfx")
                if sfx_ is not None and self.stems.get("music") is not None and float(np.abs(sfx_[i0:j1]).max(initial=0)) > 1e-4:
                    # the same jump with the effects taken out (on the stems, before the master gain): what they cost or add
                    wo = self.stems["music"] + (0 if said else self.stems["speech"]) + self.stems["amb"]
                    wi_hi, wo_hi = self.band(wo + sfx_, lo=500), self.band(wo, lo=500)
                    t_wi = self.lev(wi_hi[j0:j1]) - self.lev(wi_hi[i0:i1])
                    t_wo = self.lev(wo_hi[j0:j1]) - self.lev(wo_hi[i0:i1])
                    fxn = f" (before the master gain and limiter: {t_wi:+.1f} dB with the effects, {t_wo:+.1f} dB without the effects)"
                    if t_wi < t_wo - 2.0:
                        warn(f"drop at {d:g} s: the effects take {t_wo - t_wi:.1f} dB off its jump above 500 Hz ({t_wo:+.1f} dB without "
                             f"them, {t_wi:+.1f} dB with): what plays in the 2 s before the drop is too loud for it. Lower the "
                             "\"gain\" of the riser, swell or atmosphere there, or end it earlier")
                out.append(f"drop at {d:g} s: {top:+.1f} dB above 500 Hz, {full:+.1f} dB full range against the 2 s before" + fxn
                           + (f" (music and effects alone: clips[{said[0]['idx']}] speaks in the setup)" if said else ""))
                least = float(STYLE["sound"].get("drop_jump_db", 6))
                if top < least and said:
                    warn(f"drop at {d:g} s: under the spoken line (clips[{said[0]['idx']}]) the music and effects rise only {top:+.1f} dB above "
                         f"500 Hz ({full:+.1f} dB full range) over the 2 s before the drop, under {least:g} dB: on a phone the drop does "
                         "not land. The line itself is not counted. Let the music duck deeper under it (\"duck\" on the clip), hold "
                         "the music back with \"filter\" up to the drop, or end the line before a hole")
                elif top < least:
                    warn(f"drop at {d:g} s: the sound above 500 Hz rises only {top:+.1f} dB ({full:+.1f} dB full range) over the 2 s "
                         f"before it, under {least:g} dB: on a phone the drop does not land. Hold the setup back: "
                         + (f"\"music\": {{\"filter\": {{\"until\": {d:g}}}}} keeps it at 250-1500 Hz until the drop" if d == drops[0] else
                            f"\"music\": {{\"hold\": {{\"from\": <where the build starts>, \"until\": {d:g}}}}} keeps the build at 250-1500 Hz until this drop")
                         if not held else
                         f"drop at {d:g} s: the sound above 500 Hz rises only {top:+.1f} dB ({full:+.1f} dB full range) over the 2 s "
                         f"before it, under {least:g} dB, with the setup already filtered: on a phone the drop does not land. "
                         "Hold the setup lower (\"db\": -6 in \"filter\"), narrow its band, or set the drop on a passage "
                         "where the track itself steps up")
        hook = next((ln for ln in sorted(lines, key=lambda l: l["at"]) if ln["at"] / SR < 3.0 and not ln["quiet"]), None)
        if hook and landed is not None and len(hook["x"]) >= int(0.8 * SR):
            a = max(hook["at"], 0) / SR
            I, _ = self.loudness(["-f", "f32le", "-ar", str(SR), "-ac", "2", "-ss", f"{a:.3f}", "-t", f"{len(hook['x']) / SR:.3f}", "-i", wav])
            if I > -69:
                out.append(f"hook {abs(landed - I):.1f} LU {'under' if landed >= I else 'over'} the body")
                if landed - I > 6:
                    warn(f"speech: the opening line (clips[{hook['idx']}]) plays {landed - I:.0f} LU under the body of the film: on a phone "
                         "it is lost before the music arrives. Raise its \"nat\", or lower the music's \"gain\"")
        return out

    def tame_peaks(self, wav, over):
        """The encoded file peaked `over` dB above the ceiling: limit the mix that much lower and say so."""
        mix = np.fromfile(wav, np.float32).reshape(-1, 2)
        lim = self.mix_tp - over - 0.3
        mix = self.filt(mix, f"aresample=192000,alimiter=limit={lim:.1f}dB:level=disabled:attack=3:release=60:latency=1,"
                             f"aresample={SR}")
        mix.tofile(wav)
        self.mix_tp = lim
        self.audio_info += f"; limiter added at {lim:.1f} dB after the AAC encode peaked {over:.1f} dB over the ceiling"

    # ------------------------------------------------------------ titles and captions
    def type_conf(self):
        """The type numbers: TYPE (below) with style.json's "type" block over it."""
        if getattr(self, "_type", None) is None:
            t = json.loads(json.dumps(self.TYPE))
            for k, v in (STYLE.get("type") or {}).items():
                if isinstance(v, dict) and isinstance(t.get(k), dict):
                    t[k].update(v)
                elif k != "note":
                    t[k] = v
            self._type = t
        return self._type

    # Measured on frames of his own films (1920x1080): the title is a heavy condensed sans, capital height 72-74 px
    # (frame height / 14.7), width of "AFTRS" 3.40 capital heights, 2.5% from the frame edge; the subtitles are a
    # humanist semibold in sentence case, white with a soft shadow, letter size 61 px (height / 17.6), lines 79 px
    # apart, the block centred at 0.80 of the height, 33 characters on the longest line seen. His fonts are not
    # known: the faces below are open-licence look-alikes ("scale" evens out the capital height between faces).
    TYPE = {"face": "passion",
            "faces": {"passion": {"file": "PassionOne-Regular.ttf", "scale": 1.03},
                      "bebas": {"file": "BebasNeue-Regular.ttf", "scale": 1.0},
                      "anton": {"file": "Anton-Regular.ttf", "scale": 0.82},
                      "archivo": {"file": "ArchivoBlack-Regular.ttf", "scale": 1.0},
                      "opensans": {"file": "OpenSans-ExtraBold.ttf", "scale": 0.98}},
            "fallback": "OpenSans-SemiBold.ttf",
            "captions": {"style": "joe", "font": "OpenSans-SemiBold.ttf", "em": 1 / 17.6, "y": 0.80, "y_reel": 0.70,
                         "pitch": 1.29, "max_chars": 38, "max_width": 0.86, "ass_scale": 1.362, "kinetic_face": "bebas"}}

    def face_src(self, name):
        return os.path.join(SKILL, "fonts", self.type_conf()["faces"][name]["file"])

    def title_font(self, t=None):
        """(font file, size factor) for a title: its own "face", else the film's "face", else the film's "font"
        file, else the default face."""
        T, e = self.type_conf(), self.edl
        name = (t or {}).get("face") or e.get("face")
        if not name and e.get("font") and getattr(self, "font_src", None):
            return self.font_src, 1.0
        name = name or T["face"]
        p = self.face_src(name) if name in T["faces"] else None
        if p and os.path.isfile(p):
            return p, float(T["faces"][name].get("scale", 1.0))
        return getattr(self, "font_src", None) or FONT_DEFAULTS[-1], 1.0

    def fallback_src(self):
        p = os.path.join(SKILL, "fonts", str(self.type_conf().get("fallback") or ""))
        return p if os.path.isfile(p) else None

    def font_file(self, src):
        """A copy of a font inside the temp folder (its path is then safe to quote in a filter, and libass finds
        it through fontsdir). Before the render has a temp folder, a short-lived one made for measuring is used."""
        d = self.tmp or self._mtmp
        key = (d, src)
        if key not in self._fcopy:
            dst = os.path.join(d, f"type{len(self._fcopy)}{os.path.splitext(src)[1].lower() or '.ttf'}")
            shutil.copyfile(src, dst)
            self._fcopy[key] = dst
        return self._fcopy[key]

    _mtmp, _type, _capplan = None, None, None
    _fcopy, _fmeta, _fcq = {}, {}, {}

    def font_meta(self, src):
        """(family, set of code points) of a font file; (None, None) when it cannot be read."""
        if src not in self._fmeta:
            self._fmeta[src] = ttf_info(src)
        return self._fmeta[src]

    def supplied(self, ch):
        """(font file, family) of an installed font that has this character, through fontconfig; None when there is
        none, or no fontconfig. Colour emoji fonts are left out: neither drawtext nor libass can draw them."""
        if ch not in self._fcq:
            got = None
            if shutil.which("fc-list"):
                try:
                    r = sp_run(["fc-list", f":charset={ord(ch):x}", "-f", "%{file}|%{family[0]}|%{style[0]}\n"],
                               capture_output=True, text=True, timeout=20)
                    rows = [l.split("|") for l in r.stdout.splitlines() if l.count("|") == 2]
                except (subprocess.TimeoutExpired, OSError):
                    rows = []
                rows = [x for x in rows if not re.search(r"emoji|sample|upper", x[0] + x[1], re.I)
                        and x[0].lower().endswith((".ttf", ".otf", ".ttc")) and os.path.isfile(x[0])]

                def rank(x):
                    s = (x[1] + " " + x[2]).lower()
                    return (("italic" in s or "oblique" in s), "mono" in s, "serif" in s and "sans" not in s, "unifont" in s,
                            "bold" not in s, x[0])
                if rows:
                    best = min(rows, key=rank)
                    got = (best[0], best[1])
            self._fcq[ch] = got
        return self._fcq[ch]

    def text_ratio(self, line, font=None):
        """Rendered width of a line divided by its font size (measured with drawtext itself). font = a font file
        (default: the film's title face)."""
        src = font or self.title_font()[0]
        if (src, line) in self._tw:
            return self._tw[(src, line)]
        d = self.tmp or self._mtmp
        tf = os.path.join(d, f"m{len(self._tw)}.txt")
        open(tf, "w", encoding="utf-8").write(line)
        raw = ff_raw(["-f", "lavfi", "-i", "color=black:s=8192x160", "-vf",
                      f"drawtext=fontfile='{self.font_file(src)}':textfile='{tf}':expansion=none:fontsize=64:fontcolor=white:x=16:y=40,format=gray",
                      "-frames:v", "1", "-f", "rawvideo", "-"], "measuring title")
        cols = np.where(np.frombuffer(raw, np.uint8).reshape(160, 8192).max(0) > 40)[0]
        r = ((cols[-1] - cols[0] + 1) / 64 if len(cols) else 0.0) + 0.04
        self._tw[(src, line)] = r
        return r

    def clean_text(self, s, font=None, quiet=False):
        """The text with only the characters no font here can draw taken out. A character the face lacks is kept
        when the shipped fallback (Latin, Cyrillic, Greek) or an installed font has it, and the editor is told
        which family draws it."""
        src = font or self.title_font()[0]
        fam, gl = self.font_meta(src)
        if gl is None:
            return s
        fb = self.fallback_src()
        fb_fam, fb_gl = self.font_meta(fb) if fb and fb != src else (None, None)
        out, gone, other = [], set(), {}
        for ch in s:
            if ch == "\n" or ch == " " or ord(ch) in gl:
                out.append(ch)
            elif ch.isspace():
                out.append(" ")
            elif ord(ch) in (0x200D, 0xFE0F, 0xFE0E, 0x200B, 0xFEFF) or ord(ch) < 32:
                continue
            elif fb_gl and ord(ch) in fb_gl:
                other.setdefault(fb_fam, set()).add(ch)
                out.append(ch)
            elif self.supplied(ch):
                other.setdefault(self.supplied(ch)[1], set()).add(ch)
                out.append(ch)
            else:
                gone.add(ch)
        for f_, chs in sorted(other.items()) if not quiet else ():
            warn(f"text: {' '.join(sorted(chs))[:60]} {'is' if len(chs) == 1 else 'are'} not in {fam or 'the font'}; drawn in "
                 f"{f_} instead (a plain title sets that whole line in it; an animated one and captions only those letters)")
        if gone and not quiet:
            warn(f"text: dropped {' '.join(repr(g) for g in sorted(gone))} (no font here has the character)")
        return re.sub(r" {2,}", " ", "".join(out)).strip()

    def line_font(self, line, src):
        """(font file, line) for one drawn line: drawtext sets a line in one font, so a line with a character its
        face lacks is set whole in the font that has the most of it (the fallback first)."""
        _, gl = self.font_meta(src)
        need = {ord(c) for c in line if c != " "}
        if gl is None or need <= gl:
            return src, line
        cands = [self.fallback_src()] + [self.supplied(chr(o))[0] for o in sorted(need - gl) if self.supplied(chr(o))]
        best, miss = src, need - gl
        for c_ in cands:
            g_ = self.font_meta(c_)[1] if c_ else None
            if g_ is not None and len(need - g_) < len(miss):
                best, miss = c_, need - g_
        return best, "".join(ch for ch in line if ord(ch) not in miss)

    def luma_under(self, cut, times, x, y, bw, bh):
        """(highest mean luma 0-255 under a box of the cut over the given times, that time), or None."""
        x, y = max(int(x), 0), max(int(y), 0)
        bw, bh = max(min(int(bw), self.w - x), 2), max(min(int(bh), self.h - y), 2)
        best = None
        for t in times:
            t = min(max(t, 0), self.total - 1 / self.fpsf)
            r = sp_run(["ffmpeg", "-v", "error", "-nostdin"] + self.cut_seek(cut, t) + ["-frames:v", "1", "-vf",
                                f"crop={bw}:{bh}:{x}:{y},scale=32:8:flags=area:in_range=tv:out_range=pc,format=gray",
                                "-f", "rawvideo", "-"], capture_output=True)
            if len(r.stdout) == 256:
                v = float(np.frombuffer(r.stdout, np.uint8).mean())
                if best is None or v > best[0]:
                    best = (v, t)
        return best

    def all_titles(self):
        """The edit list's titles plus the text of each sign-off card."""
        fps = self.fpsf
        titles = [dict(t, _i=i) for i, t in enumerate(self.edl.get("titles", []))]
        for it in self.items:
            so = it["c"].get("signoff") if it["kind"] == "black" else None
            if so and not (it.get("so") or {}).get("clip"):  # with his own tag on the card, no text is drawn
                sp_ = it.get("so") or {"mode": "pop", "fade_in": 0.0, "fade_out": 0.0}
                titles.append({"text": so if isinstance(so, str) else "JOE SAW THIS", "pos": "center",
                               "anim": "pop" if sp_["mode"] == "pop" else "fade", "_fi": sp_["fade_in"], "_fo": sp_["fade_out"],
                               "start": it["f0"] / fps, "end": (it["f0"] + it["nf"]) / fps})
        return titles

    def reel_safe(self):
        """(left, top, right, bottom) in pixels of the part of a 9:16 reel the app leaves clear, or None for any
        other format. style.json delivery.reel.safe: shares of the frame the app covers (top, bottom, side)."""
        if self.edl.get("format") != "reel":
            return None
        s = STYLE["delivery"]["reel"].get("safe") or {}
        try:
            top, bot, side = float(s.get("top", 0)), float(s.get("bottom", 0)), float(s.get("side", 0))
        except (TypeError, ValueError):
            return None
        if not (top or bot or side):
            return None
        return (self.w * side, self.h * top, self.w * (1 - side), self.h * (1 - bot))

    @staticmethod
    def title_name(L):
        return (f"titles[{L['t']['_i']}]" if "_i" in L["t"] else "the sign-off") + f" \"{L['text'][:20]}\""

    TITLE_INSET = 0.05        # a left or right title's distance from its frame edge, and the title-safe margin --check warns under

    def title_one(self, ti, t, titles, kin_ok):
        """Where and how one title is drawn: its lines, font(s), size, position and box. None when there is
        nothing to draw."""
        w, h = self.w, self.h
        col = STYLE["titles"]["main"]["color"]
        # a left or right title stands "inset" of the frame width in from its edge: 5% (title-safe) unless asked.
        # It was 2.5%, which a 3:4 or 4:5 crop of the film cuts into
        ins = float(t.get("inset", self.TITLE_INSET))
        pos = {"left": (f"w*{ins:.4f}", "(h-th)/2", h / 9.5), "right": (f"w*{1 - ins:.4f}-tw", "(h-th)/2", h / 9.5),
               "center": ("(w-tw)/2", "(h-th)/2", h / 9), "sub": ("(w-tw)/2", "h*0.80", max(w, h) / 36)}
        if h > w:   # 9:16: stack name/date in the safe middle band
            s9 = w / 5
            pos.update(left=("(w-tw)/2", "h*0.38", s9), right=("(w-tw)/2", f"h*0.38+{int(s9 * 0.95)}", s9),
                       center=("(w-tw)/2", "(h-th)/2", w / 7), sub=("(w-tw)/2", "h*0.70", w / 22))
        p = t.get("pos", "center")
        fsrc, fscale = self.title_font(t)
        text = self.clean_text(str(t["text"]), fsrc)
        if not text:
            return None
        x, y, size = pos[p]
        if t.get("y") is not None:                     # the title's vertical centre as a share of the frame height
            y = f"h*{float(t['y']):.4f}-th/2" + (f"+{int(w / 5 * 0.95)}" if h > w and p == "right" else "")
        size *= float(t.get("size", 1)) * (1.0 if p == "sub" else fscale)
        colr = t.get("color") or ("#FFFFFF" if p == "sub" else col)
        s, en = float(t["start"]), min(float(t["end"]), self.total)
        L = {"ti": ti, "t": t, "p": p, "text": text, "x": x, "y": y, "colr": colr, "s": s, "en": en, "font": fsrc,
             "dx": 0.0, "dy": 0.0}
        if s >= self.total:
            warn(f"title \"{text[:20]}\" starts after the end of the film; left out")
            return None
        clash = any(o is not t and o.get("pos") in ("left", "right") and o.get("pos") != p
                    and o["start"] < t["end"] and t["start"] < o["end"] for o in titles)
        maxw = ((0.48 - ins) if (p in ("left", "right") and clash and w >= h) else 0.90 if p in ("sub", "center")
                else 1 - 2 * min(ins, self.TITLE_INSET) if p in ("left", "right") else 0.95) * w
        safe = self.reel_safe()
        if safe:
            maxw = min(maxw, safe[2] - safe[0])
        anim = t.get("anim", "fade")
        kin = anim in KINETIC and kin_ok
        if anim in KINETIC and not kin_ok:
            anim = "rise"
        if kin:
            lines = text.split("\n")
            fonts = [fsrc] * len(lines)
            widest = max(max(self.text_ratio(l, fsrc) for l in lines), 0.01)
            size = min(size, maxw / widest)
        else:
            if p == "sub":
                lines, cur = [], ""
                for word in text.replace("\n", " \n ").split(" "):
                    if word == "\n":
                        lines.append(cur); cur = ""
                        continue
                    trial = (cur + " " + word).strip()
                    if cur and self.text_ratio(trial, fsrc) * size > maxw:
                        lines.append(cur); cur = word
                    else:
                        cur = trial
                lines.append(cur)
                lines = [l for l in lines if l]
            else:
                lines = text.split("\n")
            pairs = [self.line_font(l, fsrc) for l in lines]
            fonts, lines = [a for a, _ in pairs], [b for _, b in pairs]
            widest = max(self.text_ratio(l, f_) for l, f_ in zip(lines, fonts))
            if widest * size > maxw:
                new = maxw / widest
                warn(f"title \"{text[:24]}\" shrunk from {size:.0f}px to {new:.0f}px to fit")
                size = new
            size = int(size)
        tw_, th_ = widest * size, size * (0.8 + 1.18 * (len(lines) - 1))
        if kin and anim == "lowerthird":                   # titles.js: left 5%, its foot 14% (30% upright) above the bottom
            th_ = size * (1.25 + (0.6 if t.get("sub") else 0))
            bx, by = w * 0.05, h * (1 - (0.30 if h > w else 0.14)) - th_
        else:
            env = {"w": w, "h": h, "tw": tw_, "th": th_}
            try:
                bx, by = float(eval(x, {"__builtins__": {}}, env)), float(eval(y, {"__builtins__": {}}, env))
            except Exception:
                bx, by = (w - tw_) / 2, (h - th_) / 2
        if safe:                                           # a reel: keep the block where the app draws nothing over it
            dx = max(safe[0] - bx, 0) or min(safe[2] - (bx + tw_), 0)
            dy = max(safe[1] - by, 0) or min(safe[3] - (by + th_), 0)
            if abs(dx) >= 1 or abs(dy) >= 1:
                L["dx"], L["dy"] = dx, dy
                bx, by = bx + dx, by + dy
                warn(f"reel: {self.title_name(L)} moved {abs(dy):.0f} px {'down' if dy > 0 else 'up'}"
                     + (f" and {abs(dx):.0f} px sideways" if abs(dx) >= 1 else "") + " to stay inside the part of a reel the "
                     f"app leaves clear (style.json delivery.reel.safe: {self.reel_safe_text()}; not checked on a phone)")
        if "_i" in t and not (kin and anim == "lowerthird"):
            # title-safe: 5% of the frame on every side (a crop to 3:4 or 4:5 and a TV's overscan both eat the edge)
            near = [(e_, v_) for e_, v_ in (("left", bx / w), ("right", 1 - (bx + tw_) / w), ("top", by / h), ("bottom", 1 - (by + th_) / h))
                    if v_ < self.TITLE_INSET - 0.002]
            key = (t["_i"], tuple(e_ for e_, _ in near))
            if near and key not in self._inset_said:
                self._inset_said.add(key)
                warn(f"titles: {self.title_name(L)} sits " + " and ".join(f"{max(v_, 0) * 100:.1f}% from the {e_} edge" for e_, v_ in near)
                     + f" (title-safe is {self.TITLE_INSET * 100:g}% of the frame on every side; a 3:4 or 4:5 crop cuts into it). "
                     + ("Raise its \"inset\" to 0.05 or leave it out" if t.get("inset") is not None and float(t["inset"]) < self.TITLE_INSET
                        and any(e_ in ("left", "right") for e_, _ in near) else "Move it with \"y\" or make it smaller with \"size\""))
        L.update(anim=anim, kin=kin, lines=lines, fonts=fonts, size=size, widest=widest, box=(bx, by, bx + tw_, by + th_))
        return L

    def reel_safe_text(self):
        s = STYLE["delivery"]["reel"].get("safe") or {}
        return f"top {float(s.get('top', 0)) * 100:.0f}%, bottom {float(s.get('bottom', 0)) * 100:.0f}%, sides {float(s.get('side', 0)) * 100:.0f}%"

    def build_titles(self, cut=None):
        """drawtext filters and overlay inputs for all titles (+ the sign-off cards). cut = the joined picture,
        read to see how bright it is under each title."""
        w, h = self.w, self.h
        titles = self.all_titles()
        draws, overlays = [], []
        kin = [t for t in titles if t.get("anim") in KINETIC]
        kin_ok = self.kinetic_available() if kin else False
        if kin and not kin_ok:
            warn(self.KINETIC_MISSING)
        for ti, t in enumerate(titles):
            L = self.title_one(ti, t, titles, kin_ok)
            if L is None:
                continue
            if L["kin"]:
                try:
                    overlays.append(self.kinetic(ti, t, L["text"], L["p"], L["size"], L["colr"], L["s"], L["en"], L))
                    continue
                except EDLError as ex:                     # the browser died or hung: the title is still drawn
                    warn(f"title \"{L['text'][:24]}\": the animated \"{t['anim']}\" could not be made ({str(ex).splitlines()[-1][:160]}); "
                         "drawn with the plain \"rise\" animation instead")
                    L = self.title_one(ti, t, titles, False)
                    if L is None:
                        continue
            p, text, x, y, size, colr, s, en, lines, anim = (L[k] for k in ("p", "text", "x", "y", "size", "colr", "s", "en", "lines", "anim"))
            if abs(L["dx"]) >= 1:
                x = f"{x}{L['dx']:+.0f}"
            if abs(L["dy"]) >= 1:
                y = f"{y}{L['dy']:+.0f}"
            f = 0.18
            alpha = {"pop": "1", "fade": f"max(0,min(1,min((t-{s})/{f},({en}-t)/{f})))",
                     "rise": f"max(0,min(1,min((t-{s})/0.25,({en}-t)/{f})))"}[anim]
            if "_fo" in t:                                 # the sign-off card: its own fade-in and fade-out
                fi_, fo_ = float(t.get("_fi") or 0), float(t.get("_fo") or 0)
                alpha = "min(" + (f"(t-{s})/{fi_}" if fi_ > 0 else "1") + "," + (f"({en}-t)/{fo_}" if fo_ > 0 else "1") + ")"
                alpha = f"max(0,min(1,{alpha}))"
            dy = f"+{size * 0.45:.1f}*pow(1-min(1,(t-{s})/0.3),3)" if anim == "rise" else ""
            # a dark edge and a drop shadow keep the title readable over a light wall; over a bright picture the
            # edge is made heavier and the editor is told
            bw, bo, sh_o = max(2, size // 22), 0.55, 0.45
            if p != "sub" and cut:
                bx, by, bx1, by1 = L["box"]
                try:
                    lum = self.luma_under(cut, [s + 0.1, (s + en) / 2, en - 0.1], bx, by, bx1 - bx, by1 - by)
                except Exception:
                    lum = None
                if lum is not None and lum[0] > 140:
                    bw, bo, sh_o = max(3, size // 16), 0.9, 0.7
                    warn(f"title \"{text[:24]}\": the picture under it is bright (luma {lum[0]:.0f} of 255 at {lum[1]:.1f}s); "
                         "it gets a heavier dark edge, but coloured text over a light wall is still weak on a phone. "
                         "Move it to a darker part of the frame (\"y\": 0.12 is the top, 0.88 the bottom; \"pos\" "
                         "picks the side), start it on a darker shot, or give it a dark \"color\"")
            sx = max(1, size // 24)
            for n, line in enumerate(lines):
                tf = os.path.join(self.tmp, f"t{ti}_{n}.txt")
                open(tf, "w", encoding="utf-8").write(line)
                edge = (f"borderw={max(2, size // 28)}:bordercolor=black@0.8" if p == "sub" else
                        f"borderw={bw}:bordercolor=black@{bo}:shadowx={sx}:shadowy={sx}:shadowcolor=black@{sh_o}")
                draws.append(f"drawtext=fontfile='{self.font_file(L['fonts'][n])}':textfile='{tf}':expansion=none:"
                             f"x='{x.replace('tw', 'text_w')}':y='{y.replace('th', 'text_h')}+{int(n * size * 1.18)}{dy}':"
                             f"fontsize={size}:fontcolor=0x{rgb601(colr)}:{edge}:alpha='{alpha}':enable='between(t,{s},{en})'")
        return draws, overlays

    KINETIC_MISSING = ("kinetic titles need Node + Playwright with its Chromium browser (scripts/titles.js --check says "
                       "which is missing); not found here, so they are drawn with the plain \"rise\" animation")

    def kinetic_available(self):
        """Can titles.js draw here? Node, the Playwright module and the Chromium it starts must all be there."""
        if getattr(self, "_kin", None) is None:
            js = os.path.join(HERE, "titles.js")
            self._kin = False
            if os.path.exists(js) and shutil.which("node"):
                try:
                    self._kin = sp_run(["node", js, "--check"], capture_output=True, text=True, timeout=30).returncode == 0
                except (subprocess.TimeoutExpired, OSError):
                    self._kin = False
        return self._kin

    def kinetic(self, ti, t, text, p, size, colr, s, en, L=None):
        d = os.path.join(self.tmp, f"kin{ti}")
        os.makedirs(d, exist_ok=True)
        fb = self.fallback_src()
        spec = {"template": t["anim"], "text": text, "sub": t.get("sub", ""), "pos": p, "size": size, "color": colr,
                "inset": float(t.get("inset", self.TITLE_INSET)),
                **({"y": float(t["y"])} if t.get("y") is not None else {}),
                "font": self.font_file(L["font"]) if L else self.font, "w": self.w, "h": self.h, "fps": self.fpsf, "out": d,
                **({"fallback": self.font_file(fb)} if fb else {}),
                **({"shift": [round(L["dx"]), round(L["dy"])]} if L and (abs(L["dx"]) >= 1 or abs(L["dy"]) >= 1) else {}),
                "accent": STYLE["titles"]["main"]["color"]}
        sp = os.path.join(d, "spec.json")
        json.dump(spec, open(sp, "w"))
        try:
            r = sp_run(["node", os.path.join(HERE, "titles.js"), sp], capture_output=True, text=True, timeout=self.KINETIC_TIMEOUT)
        except subprocess.TimeoutExpired:
            raise EDLError(f"titles.js did not finish in {self.KINETIC_TIMEOUT} s (the browser hung)")
        except OSError as ex:
            raise EDLError(f"titles.js could not be started ({ex})")
        if r.returncode or not os.path.exists(os.path.join(d, "0000.png")):
            raise EDLError("titles.js failed:\n" + ((r.stderr or "").strip()[-1500:] or "no frames were written"))
        if t.get("exit"):                                  # leave the way it came: the intro's frames, backwards
            n = len([x for x in os.listdir(d) if re.fullmatch(r"\d{4,}\.png", x)])
            total = int(round(max(en - s, 0.2) * self.fpsf))
            if n >= 2 and total >= 2 * n:
                try:
                    for k in range(n, total):
                        src_k = n - 1 if k < total - n else total - 1 - k
                        os.symlink(os.path.join(d, f"{src_k:04d}.png"), os.path.join(d, f"{k:04d}.png"))
                except OSError:
                    warn(f"title \"{text[:24]}\": the exit could not be set up here (no links in the temp folder); it fades out")
            else:
                warn(f"title \"{text[:24]}\": too short for \"exit\" (the move in and out takes {2 * n / self.fpsf:.2f} s); it fades out")
        return {"dir": d, "start": s, "end": en}

    KINETIC_TIMEOUT = 120

    def caption_plan(self):
        """What the captions will say and where: None without captions, else {"style", "caps": [(start, end, [lines],
        words)], "font", "em", "y", "maxw", "pitch", "boxes", "unused_fix", "deleted"}. Made once, at --check and for
        the render alike, so what is printed is what is burned in."""
        cap = self.edl.get("captions")
        if not cap or not cap.get("words"):
            return None
        if getattr(self, "_capplan", None) is not None:
            return self._capplan
        sys.path.insert(0, HERE)
        import captions as cp
        import unicodedata
        T = self.type_conf()["captions"]
        style = cap.get("style", T["style"])
        if style == "kinetic":
            kf = T.get("kinetic_face")
            font = self.font_src if self.edl.get("font") or kf not in self.type_conf()["faces"] else self.face_src(kf)
        else:
            font = os.path.join(SKILL, "fonts", T["font"])
        if not os.path.isfile(font):
            font = self.font_src
        words, unused, deleted, n_words = {}, None, [], 0
        for k, v in cap["words"].items():
            src = os.path.abspath(self.path(k))
            try:
                ws = cp.load_words(json.load(open(self.path(v))), probe(src)["dur"] if os.path.exists(src) else None)
            except (KeyError, TypeError, ValueError, AttributeError) as ex:
                raise EDLError(f"captions: {v} is not a word-timing file ({type(ex).__name__}: {ex}); it needs "
                               "{\"words\": [{\"text\", \"start\", \"end\"}]}")
            ws, miss = cp.apply_fix(ws, cap.get("fix"))
            unused = set(miss) if unused is None else unused & set(miss)
            keep = []
            for w_ in ws:                                  # a character no font here has would draw as a box
                clean = self.clean_text(w_["text"], font)
                if clean:
                    keep.append(dict(w_, text=clean))
                elif any(unicodedata.category(ch)[0] not in "PZC" for ch in w_["text"]):   # more than punctuation
                    deleted.append((w_["text"], os.path.basename(v), w_["start"]))
            words[src] = keep
            n_words += len(keep)
        segs = []
        for it in self.items:
            c = it["c"]
            if it["kind"] == "clip" and float(c.get("nat", 0)) > 0 and not c.get("ramp") and not c.get("reverse") \
                    and not c.get("subs_in_picture") and os.path.abspath(c["src"]) in words:
                sp_ = float(c.get("speed", 1))
                lead, tail = (float(c.get("a_lead", 0)), float(c.get("a_tail", 0))) if 0.25 <= sp_ <= 4 else (0.0, 0.0)
                st, en_ = it["f0"] / self.fpsf, (it["f0"] + it["nf"]) / self.fpsf
                lead = min(lead, st, c["in"] / sp_)
                segs.append({"src": os.path.abspath(c["src"]), "in": c["in"] - lead * sp_, "out": c["out"] + tail * sp_,
                             "in0": c["in"], "out0": c["out"], "speed": sp_, "start": st - lead, "end": min(en_ + tail, self.total),
                             "idx": it["idx"]})
        w, h = self.w, self.h
        safe = self.reel_safe()
        P = {"style": style, "font": font, "segs": segs, "n_words": n_words, "unused_fix": sorted(unused or ()),
             "deleted": deleted, "boxes": [], "cp": cp, "words": words}
        if style == "kinetic":
            y = float(cap.get("y", 0.84 if w >= h else 0.70))
            base = (h / 11.7 if w >= h else w / 11) * float(cap.get("size", 1))
            if safe:
                y2 = min(max(y, (safe[1] + base) / h), safe[3] / h)
                if abs(y2 - y) * h >= 1:
                    warn(f"reel: the captions moved from {y:.2f} to {y2:.2f} of the height to stay inside the part of a reel "
                         f"the app leaves clear (style.json delivery.reel.safe: {self.reel_safe_text()}; not checked on a phone)")
                    y = y2
            ph = cp.phrases(words, segs, int(cap.get("max_words", 3)), total=self.total)
            P.update(caps=[(a, b, [" ".join(x[0] for x in p).upper()], p) for a, b, p in ph], y=y, em=base, maxw=0.9 * w)
            for a, b, lines, _ in P["caps"]:
                tw_ = min(self.text_ratio(lines[0], font) * int(base), 0.9 * w)
                P["boxes"].append((a, b, ((w - tw_) / 2, h * y - base * 0.75, (w + tw_) / 2, h * y)))
        else:
            em = min(w, h) * float(T["em"]) * float(cap.get("size", 1))
            pitch = float(T["pitch"])
            maxw = float(T["max_width"]) * w
            y = float(cap.get("y", T["y"] if w >= h else T["y_reel"]))
            if safe:
                maxw = min(maxw, safe[2] - safe[0])
                half = (pitch + 0.5) * em                   # two lines, from the top of one to the foot of the other
                y2 = min(max(y, (safe[1] + half) / h), (safe[3] - half) / h)
                if abs(y2 - y) * h >= 1:
                    warn(f"reel: the captions moved from {y:.2f} to {y2:.2f} of the height to stay inside the part of a reel "
                         f"the app leaves clear (style.json delivery.reel.safe: {self.reel_safe_text()}; not checked on a phone)")
                    y = y2
            caps = cp.sentences(words, segs, int(cap.get("max_chars", T["max_chars"])), total=self.total,
                                fits=lambda l: self.text_ratio(l, font) * em <= maxw)
            P.update(caps=caps, y=y, em=em, maxw=maxw, pitch=pitch)
            for a, b, lines, _ in caps:
                tw_ = min(max(self.text_ratio(l, font) for l in lines) * em, maxw)
                th_ = ((len(lines) - 1) * pitch + 1.0) * em
                P["boxes"].append((a, b, ((w - tw_) / 2, h * y - th_ / 2, (w + tw_) / 2, h * y + th_ / 2)))
        self._capplan = P
        return P

    def text_plan(self):
        """Called by run() once the timeline stands (--check and the render): every caption with its time, the
        words the transcript was unsure of, characters no font can draw, text blocks that overlap, and a reel's
        safe area. What it prints at --check is what the render burns in."""
        if getattr(self, "mode", None) not in ("check", "render"):
            return
        notes = self.slow_notes
        made = None
        if not self.tmp:                                   # measuring needs a folder for the text and font files
            made = self._mtmp = self.make_tmp()
        try:
            titles = self.all_titles()
            kin = any(t.get("anim") in KINETIC for t in titles)
            kin_ok = self.kinetic_available() if kin else False
            if kin and not kin_ok:
                warn(self.KINETIC_MISSING)
            blocks = []
            for ti, t in enumerate(titles):
                raw = str(t["text"])
                L = self.title_one(ti, t, titles, kin_ok)
                kept = L["text"] if L else self.clean_text(raw, self.title_font(t)[0], quiet=True)
                lost = [x for x in raw.split() if not self.clean_text(x, self.title_font(t)[0], quiet=True)]
                if lost:
                    raise EDLError(f"{'titles[%d]' % t['_i'] if '_i' in t else 'sign-off'}: no font here can draw "
                                   f"{', '.join(json.dumps(x, ensure_ascii=False) for x in lost[:4])}, so the title would read "
                                   f"{json.dumps(kept, ensure_ascii=False)}. Install a font that has the characters, give one "
                                   "with \"font\", or change the text")
                if L:
                    blocks.append((self.title_name(L), L["s"], L["en"], L["box"], L["p"]))
                    drawn = sorted({self.font_meta(f_)[0] or os.path.basename(f_) for f_ in L["fonts"]})
                    if "_i" in t and (t.get("face") or self.edl.get("face")):
                        notes.append(f"type: {self.title_name(L)} is set in {', '.join(drawn)}")
            P = self.caption_plan()
            if P:
                cp = P["cp"]
                if P["deleted"]:
                    d0 = P["deleted"]
                    raise EDLError("captions: no font here can draw " + ", ".join(
                        f"{json.dumps(x, ensure_ascii=False)} ({f_} at {t_:.2f} s)" for x, f_, t_ in d0[:4])
                        + (f" and {len(d0) - 4} more" if len(d0) > 4 else "") + ", so the word would be missing from the "
                        "caption. Put what should be read in \"captions\": {\"fix\": {\"<the word>\": \"<text>\"}} "
                        "(\"\" leaves it out on purpose), or install a font that has the characters")
                for k in P["unused_fix"]:
                    warn(f"captions: \"fix\" has \"{k}\", but no word in the word file(s) reads that; nothing was changed by it")
                fam = self.font_meta(P["font"])[0] or os.path.basename(P["font"])
                for txt, t_, ci in cp.cut_off(P["words"], P["segs"]):
                    warn(f"captions: \"{txt}\" starts at {t_:.2f} s, inside clips[{ci}], but most of it is said after the clip's "
                         "out: it is not captioned and is cut off in the sound. Move the \"out\" past the word, or give the "
                         "clip an \"a_tail\"")
                short = [(a, b, lines) for a, b, lines, _ in P["caps"] if b - a < cp.MIN_S - 0.02]
                if short:
                    a, b, lines = short[0]
                    warn(f"captions: {len(short)} caption(s) stay up under {cp.MIN_S:g} s, the first \"{' / '.join(lines)[:30]}\" at "
                         f"{a:.2f} s for {b - a:.2f} s: the next one follows too soon to read it. "
                         + ("Raise \"max_words\" or use the \"joe\" style for speech this fast" if P["style"] == "kinetic"
                            else "Check the word times"))
                if P["caps"]:
                    low = 0
                    notes.append(f"captions: {len(P['caps'])} caption(s), style \"{P['style']}\", set in {fam}"
                                 + (" (an open-licence look-alike of the subtitle face in his films, not his font)" if P["style"] == "joe" else "")
                                 + ". Read each against what is said; a word marked * is one the transcript was unsure of; "
                                   "put a wrong one right with \"captions\": {\"fix\": {\"heard\": \"meant\"}}")
                    for a, b, lines, ws in P["caps"]:
                        unsure = [(x[0], x[3]) for x in ws if x[3] is not None and x[3] < cp.UNSURE]
                        low += len(unsure)
                        shown = " / ".join(lines)
                        for x, _ in unsure:
                            shown = re.sub(r"(?<![\w*])" + re.escape(x if P["style"] == "joe" else x.upper()), lambda m: "*" + m.group(0), shown, count=1)
                        notes.append(f"captions: {a:7.2f}-{b:6.2f} s  \"{shown}\""
                                     + ("  unsure: " + ", ".join(f"{x} {c_:.2f}" for x, c_ in unsure) if unsure else ""))
                    if low:
                        warn(f"captions: {low} word(s) the transcript was unsure of (confidence under {cp.UNSURE}) will be burned in "
                             "as they stand; they are marked * in the caption list above. Listen, and correct them with \"fix\"")
                    for (a, b, box), (_, _, lines, _) in zip(P["boxes"], P["caps"]):
                        blocks.append((f"the caption \"{' / '.join(lines)[:24]}\"", a, b, box, "cap"))
            said = set()
            for i, (n1, s1, e1, b1, p1) in enumerate(blocks):
                for n2, s2, e2, b2, p2 in blocks[i + 1:]:
                    if p1 == "cap" and p2 == "cap":
                        continue
                    t0, t1 = max(s1, s2), min(e1, e2)
                    ox, oy = min(b1[2], b2[2]) - max(b1[0], b2[0]), min(b1[3], b2[3]) - max(b1[1], b2[1])
                    key = (n1, n2 if p2 != "cap" else "cap")
                    if t1 - t0 > 0.02 and ox > 2 and oy > 2 and key not in said:
                        said.add(key)
                        warn(f"text: {n1} and {n2} are on screen together from {t0:.2f} to {t1:.2f} s and overlap by "
                             f"{ox:.0f} x {oy:.0f} px; move one (\"y\" on a title, \"y\" in \"captions\") or change its times")
        finally:
            if made:
                self._mtmp = None
                shutil.rmtree(made, ignore_errors=True)
                self._fcopy = {k: v for k, v in self._fcopy.items() if k[0] != made}

    def build_captions(self):
        P = self.caption_plan()
        if not P:
            return None
        cp, cap, font = P["cp"], self.edl["captions"], P["font"]
        self.font_file(font)                               # into the temp folder, where libass looks (fontsdir)
        if self.fallback_src():
            self.font_file(self.fallback_src())
        fam = self.font_meta(font)[0] or "Sans"
        if P["style"] == "kinetic":
            ass, n = cp.build_ass(P["words"], P["segs"], self.w, self.h, fam, P["em"], P["y"],
                                  rgb601(cap.get("color", STYLE["titles"]["main"]["color"])), int(cap.get("max_words", 3)),
                                  measure=lambda s: self.text_ratio(s, font), total=self.total)
        else:
            T = self.type_conf()["captions"]
            ass, n = cp.build_ass_joe(P["caps"], self.w, self.h, fam, P["em"], P["y"],
                                      rgb601(cap["color"]) if cap.get("color") else "FFFFFF", P["pitch"],
                                      widths=lambda s: self.text_ratio(s, font), maxw=P["maxw"], ass_scale=float(T["ass_scale"]))
        if not n:
            warn("captions: none of the " + str(P["n_words"]) + " word(s) in the word file(s) "
                 "fall inside the in/out of a clip with nat > 0; nothing drawn (word times are source seconds)")
            return None
        path = os.path.join(self.tmp, "captions.ass")
        open(path, "w", encoding="utf-8").write(ass)
        self.cap_n = n
        return path

    # ------------------------------------------------------------ final encode
    def encode_audio(self, wav, bitrate):
        """The mix as AAC on its own (a few seconds), so its true peak is known, and put right, before any picture
        is encoded; every deliverable with this bit rate then copies it. Returns (file, true peak dBTP)."""
        path = os.path.join(self.tmp, f"mix-{re.sub(r'[^0-9A-Za-z]', '', str(bitrate))}.mp4")
        ff(["-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", wav, "-t", f"{self.total:.6f}", "-c:a", "aac", "-b:a", str(bitrate),
            "-ar", str(SR), "-ac", "2", "-f", "mp4", path], "encoding the sound")
        self._aac[str(bitrate)] = path
        return path, self.loudness(["-i", path])[1]

    def settle_audio(self, wav, deliver):
        """Encode the mix for every deliverable before the picture, and bring an encoded true peak over the ceiling
        down here (the limiter, at most three times), where a retry costs seconds: it used to be found after the
        video encode, and each retry encoded the whole picture again."""
        ceil = float(STYLE["sound"]["true_peak_db"])
        tamed = False
        for br in dict.fromkeys(str(STYLE["delivery"]["presets"][ps].get("audio", "256k")) for ps in deliver):
            _, tp = self.encode_audio(wav, br)
            for _ in range(3):                             # checked on the encoded sound, where it counts
                if tp <= ceil + 0.05 or tamed:
                    break
                self.tame_peaks(wav, tp - ceil)
                for done in list(self._aac):               # the mix changed: every bit rate already made is made again
                    _, tp_ = self.encode_audio(wav, done)
                    tp = tp_ if done == br else tp
            if tp > ceil + 0.05 and not tamed:
                warn(f"true peak is {tp:.1f} dBTP after limiting three times (ceiling {ceil}); lower \"lufs\" or "
                     "the sfx gains")
            tamed = tamed or "limiter added" in self.audio_info

    def encode(self, cut, wav, preset_name, out, draws, overlays, ass):
        """One deliverable. cut = the joined picture (a file, or input arguments: see cut_in). The sound is the
        mix settle_audio() encoded for this preset's bit rate, copied; without one, wav is encoded here. Written
        as <name>.part<ext>, checked, then moved onto `out`: a failed or stopped encode leaves an earlier film of
        that name as it was."""
        ps = dict(STYLE["delivery"]["presets"][preset_name])
        fmt = STYLE["delivery"][self.edl.get("format", "native")]
        if not hasattr(self, "enc_notes"):
            self.enc_notes = set()
        fps = self.fpsf
        aac = self._aac.get(str(ps.get("audio", "256k")))
        ins = self.cut_in(cut) + (["-i", aac] if aac else ["-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", wav])
        fc, cur = [f"[0:v]settb={self.fps.denominator}/{self.fps.numerator},setpts=N[v0]"], "v0"   # frame n sits at n/fps, whatever the container said
        cur = self.grain_over(fc, cur, preset_name, cut)     # hook (motion and look): the look's grain, over the joined film
        if draws:
            fc.append(f"[{cur}]{','.join(draws)}[vt]"); cur = "vt"
        for k, o in enumerate(overlays):
            ins += ["-framerate", self.fps_s, "-i", os.path.join(o["dir"], "%04d.png")]
            hold = max(o["end"] - o["start"], 0.2)
            fc.append(f"[{k + 2}:v]format=rgba,tpad=stop_mode=clone:stop_duration={hold:.3f},trim=duration={hold:.3f},"
                      f"fade=t=out:st={hold - 0.18:.3f}:d=0.18:alpha=1,scale=out_color_matrix=bt709:out_range=tv,format=yuva420p,"
                      f"setpts=PTS+{o['start']:.4f}/TB[k{k}]")
            fc.append(f"[{cur}][k{k}]overlay=eof_action=pass:enable='between(t,{o['start']:.4f},{o['end']:.4f})'[vo{k}]")
            cur = f"vo{k}"
        tail = []
        if ass:
            tail.append(f"subtitles='{ass}':fontsdir='{os.path.dirname(self.font)}'")
        ow, oh = self.w, self.h
        k = 1.0
        if ps.get("max_short") and min(self.w, self.h) > ps["max_short"]:
            k = ps["max_short"] / min(self.w, self.h)
        if ps.get("max_width") and self.w * k > ps["max_width"]:
            k = ps["max_width"] / self.w
        if k < 1 and not self.draft:
            ow, oh = int(round(self.w * k / 2)) * 2, int(round(self.h * k / 2)) * 2
            tail.append(f"scale={ow}:{oh}:flags=lanczos+accurate_rnd")
        tail.append("format=yuv420p")
        fc.append(f"[{cur}]{','.join(tail)}[v]")
        gop = max(1, int(round(fps * ps.get("gop_s", 5))))
        maxrate = ps.get("maxrate") or fmt.get("maxrate", "24M")
        if isinstance(maxrate, dict):
            maxrate = maxrate["hfr" if fps > 31 else "std"]
        v = ["-c:v", "libx264", "-preset", "veryfast" if self.draft else ps.get("preset", "slow"), "-profile:v", "high",
             "-crf", str(26 if self.draft else ps.get("crf", fmt.get("crf", 16))), "-maxrate", maxrate,
             "-bufsize", f"{int(maxrate.rstrip('M')) * 2}M", "-g", str(gop), "-keyint_min", str(max(1, gop // 2)),
             "-bf", str(ps.get("bframes", 3)), "-flags", "+cgop", "-pix_fmt", "yuv420p", "-r", self.fps_s]
        if ps.get("level"):
            v += ["-level", str(ps["level"]), "-refs", "4"]
        if not self.draft:
            if ps.get("tune"):
                v += ["-tune", str(ps["tune"])]
            xp = ps.get("x264")
            if ps.get("x264_grain") and self.grain_level(cut) >= float(ps.get("grain_from", 1.5)):
                xp = ps["x264_grain"]                       # a grainy picture: keyframes no finer than the frames after them
                self.enc_notes.add(f"grain on flat areas measures {self.grain_level(cut):.1f} code levels: encoded with "
                                   f"{ps['x264_grain']} so a shot does not open sharper than it continues")
            if xp:
                v += ["-x264-params", str(xp)]
            if ps.get("key_on_cuts", True):
                # A keyframe on the first frame of every shot. Left to itself the encoder misses cuts that come soon
                # after a keyframe (bursts, the frames after the drop) and codes them as predicted frames at a
                # coarser step: such a shot starts soft and sharpens over its first frames
                kf = self.cut_frames()
                if kf:
                    v += ["-force_key_frames", ",".join(f"{(n - 0.25) / fps:.5f}" for n in kf)]
        v += ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
        v += ["-c:a", "copy"] if aac else ["-c:a", "aac", "-b:a", ps.get("audio", "256k"), "-ar", str(SR), "-ac", "2"]
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        stem, ext = os.path.splitext(out)
        part = f"{stem}.part{ext or '.mp4'}"               # never straight onto the film's name
        try:
            ff(ins + ["-filter_complex", ";".join(fc), "-map", "[v]", "-map", "1:a", "-frames:v", str(self.nframes),
                      "-t", f"{self.total:.6f}", "-movflags", "+faststart"] + v + [part], f"final encode ({preset_name})")
            # verify what was written
            r = sp_run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration,width,height",
                        "-of", "json", part], capture_output=True, text=True)
            try:
                st = {s["codec_type"]: s for s in json.loads(r.stdout)["streams"]}
                vd, ad = float(st["video"]["duration"]), float(st["audio"]["duration"])
            except (ValueError, KeyError, TypeError):
                raise EDLError(f"{out}: the encoded file cannot be read back ({r.stderr.strip()[-200:]})")
            frame = 1 / fps
            if abs(vd - self.total) > frame + 1e-3:
                raise EDLError(f"{out}: picture is {vd:.3f}s, planned {self.total:.3f}s")
            if abs(ad - self.total) > frame + 0.045:
                raise EDLError(f"{out}: sound is {ad:.3f}s, planned {self.total:.3f}s")
            os.replace(part, out)
            self.grain_report(out, preset_name, cut)         # hook (motion and look): what grain the encode left
            self.pack_report(out, preset_name, cut)          # hook (packs): blacks under each pack layer, measured
        finally:
            if os.path.exists(part):
                try:
                    os.remove(part)
                except OSError:
                    pass
        I, TP = self.loudness(["-i", out])
        return (f"{out}  {ow}x{oh} {self.fps_s} fps  {self.total:.2f}s  "
                + (f"{I:.1f} LUFS, true peak {TP:.1f} dBTP" if I > -69 else "silent")), TP

    # ---- packs: transitions, overlays, textures, grain and flash plates and sounds from Joe's licensed packs, by name.
    # scripts/packs.py fetches one member at a time into a cache outside the repository. Every picture layer goes on
    # in encode(), over the joined film: nothing here can change the film's length, a cut or the sound's sync.
    PACK_LAYER = {"pack", "name", "blend", "strength", "at", "dur", "in", "loop", "fade", "clip", "cap", "fit", "say_so"}
    PACK_TRANS = {"pack", "name", "blend", "strength", "dur", "peak", "fade", "fit", "say_so"}
    PACK_BLENDS = ("screen", "multiply", "grain", "alpha", "key")
    PACK_ALIAS = {"add": "screen", "lighten": "screen", "overlay": "grain", "softlight": "grain", "soft light": "grain",
                  "matte": "multiply", "darken": "multiply"}
    PACK_CONF = {"black_lift_cap": 4.0, "black_ceiling": 20.0, "black_peak": 64.0, "grain_levels": 1.35, "grain_strength": 0.5, "flash_s": 0.4, "trans_reach": 0.45,
                 "grain": None, "flash": None,
                 # a layer the caps turn under min_strength is left out (a veil, not a device); a frame that covers
                 # over flash_cover of the picture is a flash; a multiplied plate may darken the middle of the
                 # picture by multiply_fall at most; a transition under trans_min_frames film frames, or with under
                 # trans_lead of its frames before the cut, is warned about
                 "min_strength": 0.25, "flash_cover": 0.6, "multiply_fall": 0.15, "trans_min_frames": 6, "trans_lead": 0.25}

    def pack_conf(self):
        """style.json "packs" over the defaults. black_lift_cap: levels of 255 the darkest 1% of the MEDIAN frame
        under an overlay or texture may rise; black_ceiling: where the darkest 1% may stand on the frames the
        levels check reads (the middle of each clip; 20 is the gate's milky line); black_peak: where it may stand
        on any other frame (a leak's brightest moment). A layer that would pass one of them is turned down."""
        return dict(self.PACK_CONF, **{k: v for k, v in (STYLE.get("packs") or {}).items() if k in self.PACK_CONF})

    def pack_mod(self):
        if getattr(self, "_pk", None) is None:
            import packs as pk_
            self._pk = pk_
        return self._pk

    def pack_spec(self, v, where, allowed, pack):
        """One pack layer as the edit list writes it -> a checked dict. A string is the member's name."""
        if isinstance(v, str):
            v = {"name": v[5:] if v.startswith("pack:") else v}
        if not isinstance(v, dict) or not isinstance(v.get("name"), str) or not v["name"].strip():
            raise EDLError(f"{where}: takes {{\"pack\": \"{pack}\", \"name\": \"<words of the member's name>\"}} (or the name "
                           "alone); scripts/packs.py find <pack> <words> lists the members")
        bad = sorted(k for k in v if k not in allowed and k not in META and not k.startswith("_"))
        if bad:
            raise EDLError(f"{where}: unknown key(s) {', '.join(bad)}. Allowed: {', '.join(sorted(allowed))}")
        v = dict(v)
        v.setdefault("pack", pack)
        if not isinstance(v["pack"], str):
            raise EDLError(f"{where}: \"pack\" is the pack's name in the pack table, e.g. \"{pack}\"")
        if v.get("blend") is not None:
            b = self.PACK_ALIAS.get(v["blend"], v["blend"]) if isinstance(v["blend"], str) else None
            if b not in self.PACK_BLENDS:
                raise EDLError(f"{where}: blend must be one of {', '.join(self.PACK_BLENDS)} (left out, it follows what "
                               "the plate is: light on black is screened, dark on white multiplied, grey grain added)")
            v["blend"] = b
        self.num(v, "strength", where, lo=0, hi=1)
        self.num(v, "dur", where, above=0)
        for k_ in ("in", "at", "peak"):
            self.num(v, k_, where, lo=0)
        self.num(v, "fade", where, lo=0, hi=5)
        for k_ in ("loop", "cap", "say_so"):
            if k_ in v and not isinstance(v[k_], bool):
                raise EDLError(f"{where}: {k_} must be true or false")
        if "fit" in v and v["fit"] not in ("crop", "stretch"):
            raise EDLError(f"{where}: fit is \"crop\" (fill the film's shape and cut what sticks out) or \"stretch\" (the whole "
                           "plate, drawn to the film's shape)")
        if "clip" in v and (isinstance(v["clip"], bool) or not isinstance(v["clip"], int)):
            raise EDLError(f"{where}: \"clip\" is the index of the clip the layer lies over")
        return v

    def pack_keys(self):
        """Called first by validate(): reads every pack key of the edit list (PACK_KEYS) into self._pack_specs,
        turns a pack transition into a hard cut for the rest of the renderer (the plate is laid over that cut in
        encode()), and gives each pack sound its file and start time. With no pack table ($JOE_PACKS) the pack
        layers are left out and said once; a pack sound falls back to its own "src" when it has one."""
        e = self.edl
        self.pack_notes, self._pack_specs, self.pack_layers, self._pack_flash = [], [], [], False
        pk = self.pack_mod()
        specs, conf = [], self.pack_conf()
        clips = e.get("clips") if isinstance(e.get("clips"), list) else []
        for i, c in enumerate(clips):
            if not isinstance(c, dict):
                continue
            t = c.get("trans")
            if isinstance(t, dict) or (isinstance(t, str) and t.startswith("pack:")):
                if "src" not in c:
                    raise EDLError(f"clips[{i}]: a pack transition goes on a clip with a picture (\"src\")")
                s = self.pack_spec(t, f"clips[{i}] \"trans\"", self.PACK_TRANS, "transitions")
                if not any(isinstance(c_, dict) and ("src" in c_ or "burst" in c_ or "split" in c_ or "grid" in c_) for c_ in clips[:i]):
                    raise EDLError(f"clips[{i}] \"trans\": a pack transition is laid over the cut INTO its clip, and no picture "
                                   "comes before this one: put it on the second clip of the pair")
                if "trans_dur" in c:
                    s.setdefault("dur", c.pop("trans_dur"))
                del c["trans"]
                c["_pack_trans"] = s["name"]
                specs.append(("trans", i, s))
            for key, pack in (("overlay", "overlays"), ("texture", "textures")):
                v = c.get(key)
                if v is None:
                    continue
                for j, one in enumerate(v if isinstance(v, list) else [v]):
                    s = self.pack_spec(one, f"clips[{i}] \"{key}\"" + (f"[{j}]" if isinstance(v, list) else ""),
                                       self.PACK_LAYER - {"clip"}, pack)
                    specs.append((key, i, s))
        top = e.get("overlays")
        if top is not None:
            if not isinstance(top, list):
                raise EDLError("overlays must be a list of {\"pack\": \"overlays\", \"name\": ..., \"at\": seconds, \"dur\": seconds}")
            for j, one in enumerate(top):
                s = self.pack_spec(one, f"overlays[{j}]", self.PACK_LAYER, "overlays")
                if "clip" not in s and "at" not in s:
                    raise EDLError(f"overlays[{j}]: give \"at\" (film seconds) or \"clip\" (the index of the clip it lies over)")
                if "clip" in s and not (0 <= s["clip"] < len(clips) and isinstance(clips[s["clip"]], dict) and "black" not in clips[s["clip"]]):
                    raise EDLError(f"overlays[{j}]: \"clip\": {s['clip']} is not a clip with a picture (the film has clips[0] to "
                                   f"clips[{len(clips) - 1}])")
                specs.append(("overlay", None, s))
        if e.get("texture") is not None:
            specs.append(("texture", None, self.pack_spec(e["texture"], "texture", self.PACK_LAYER, "textures")))
        for key in ("grain", "flash"):
            v = e.get(key, conf.get(key) if pk.available() else None)
            if v is None or v is False:
                continue
            specs.append((key, None, self.pack_spec(v, key, {"pack", "name", "blend", "strength", "dur", "in"}, "overlays")))
        sounds, kept, fell, dropped = [x for x in (e.get("sfx") or []) if isinstance(x, dict) and ("pack" in x or "name" in x)], [], 0, 0
        ab = e.get("ambience")                             # a crowd or room bed from the pack, by name
        ab_pack = isinstance(ab, dict) and ("pack" in ab or "name" in ab)
        have = False
        if specs or sounds or ab_pack:
            try:
                have = bool(pk.table())
            except pk.PackError as ex:
                raise EDLError(f"packs: {ex}")
        if ab_pack:
            if not isinstance(ab.get("name"), str) or not isinstance(ab.get("pack", "sfx"), str):
                raise EDLError("ambience: a pack bed is {\"pack\": \"sfx\", \"name\": \"<words of its name>\", \"gain\": 0.25}")
            if have:
                try:
                    ab["src"] = pk.get(ab.pop("pack", "sfx"), ab.pop("name"), kinds=("audio",))
                except pk.PackError as ex:
                    raise EDLError(f"ambience: {ex}")
                self.pack_notes.append(f"ambience: {os.path.basename(ab['src'])} from the pack, {pk.probe(ab['src']).get('duration', 0):.1f}s")
            else:
                ab.pop("pack", None)
                ab.pop("name", None)
                if not isinstance(ab.get("src"), str):
                    del e["ambience"]
                    dropped += 1
                else:
                    fell += 1
        for i, x in enumerate(e.get("sfx") if isinstance(e.get("sfx"), list) else []):
            is_pack = isinstance(x, dict) and ("pack" in x or "name" in x)
            if not is_pack and not (isinstance(x, dict) and "hit" in x and isinstance(x.get("src"), str)):
                kept.append(x)
                continue
            w = f"sfx[{i}]"
            if is_pack and (not isinstance(x.get("name"), str) or not isinstance(x.get("pack", "sfx"), str)):
                raise EDLError(f"{w}: a pack sound is {{\"pack\": \"sfx\", \"name\": \"<words of its name>\", \"at\" or \"hit\": seconds}}")
            if ("hit" in x) == ("at" in x):
                raise EDLError(f"{w}: give \"at\" (where the file starts) or \"hit\" (where its peak lands), one of them")
            p = None
            if not is_pack:                                # a file of his own placed by its peak: "hit" works the same
                if os.path.isfile(self.path(x["src"])):
                    try:
                        p = pk.probe_sound(self.path(x["src"]))
                    except pk.PackError:
                        p = None
            elif have:
                try:
                    x["src"] = pk.get(x.get("pack", "sfx"), x["name"], kinds=("audio",))
                    p = pk.probe(x["src"])
                except pk.PackError as ex:
                    raise EDLError(f"{w}: {ex}")
                x["_pack"] = round(float(p.get("duration") or 0), 3)
            elif isinstance(x.get("src"), str):
                fell += 1
                if "hit" in x and os.path.isfile(self.path(x["src"])):
                    try:
                        p = pk.probe_sound(self.path(x["src"]))
                    except pk.PackError:
                        p = None
            else:
                dropped += 1
                continue
            if "hit" in x:
                hit = self.num(x, "hit", w, lo=0, need=True)
                x["_hit"] = hit
                lead, holed = 0.0, None
                if p and p.get("class") not in ("hit", "silent"):
                    # A build into a drop that has a hole before it ends where the hole begins: the hole is silence
                    mu = (e.get("music") or {}).get("mute") if isinstance(e.get("music"), dict) else None
                    for sp_ in (mu if isinstance(mu, list) else []):
                        if isinstance(sp_, (list, tuple)) and len(sp_) == 2 and all(isinstance(v_, (int, float)) for v_ in sp_) \
                                and sp_[0] < hit <= sp_[1] + 0.05:
                            holed, hit = hit, float(sp_[0])
                            x["out"] = round(min(float(x.get("out", 1e9)), float(p["peak"])), 4)
                            x.setdefault("fade_out", 0.04)
                            break
                if p and p.get("class") != "silent":
                    lead = max(float(p["half_peak_at"] if p["class"] == "hit" else p["peak"]) - float(x.get("in", 0) or 0), 0.0)
                if lead > hit:                             # the film starts inside the sound: it is cut in later
                    x["in"] = round(float(x.get("in", 0) or 0) + lead - hit, 4)
                    lead = hit
                x["at"] = round(hit - lead, 4)
                if p:
                    self.pack_notes.append(f"{w} {os.path.basename(x['src'])}: {p['class']}, {p['duration']:.2f}s, starts at "
                                           f"{x['at']:.3f}s so its {'attack' if p['class'] == 'hit' else 'peak'} lands on {hit:.3f}s")
                    if holed is not None:
                        self.pack_notes[-1] += (f": the start of the hole before {holed:.3f}s, where it is cut (the hole stays silent)")
            kept.append(x)
        if sounds:
            e["sfx"] = kept
        if (specs or sounds or ab_pack) and not have:
            n = len(specs)
            self.pack_notes.append(
                f"packs: ${pk.ENV_TABLE} is not set, so {n} pack picture layer(s) and {dropped} pack sound(s) this edit list names "
                f"are left out" + (f", and {fell} pack sound(s) play their own \"src\" instead" if fell else "")
                + ". The film renders as it does without packs (its own flash and grain, hard cuts where a pack "
                "transition was asked for)")
            specs = []
        self._pack_specs = specs

    def pack_blend(self, p, kind):
        """The blend a plate asks for, from what packs.py measured on its frames."""
        plate = p.get("plate")
        if plate == "alpha":
            return "alpha"
        if plate == "green-key":
            return "key"
        if plate == "grey":
            return "grain"
        if plate in ("dark-on-white", "wipe"):
            return "multiply"
        if plate == "opaque" and kind == "texture":
            return "multiply"
        return "screen"

    def pack_plan(self):
        """Called by run() once the timeline stands: fetch each pack plate, measure it and place it on whole frames.
        self.pack_layers = [{kind, file, p (its probe), blend, strength, f0, nf, in_s, loop, fade_in, fade_out,
        spans, label}]. A transition is placed so that its peak frame is the first frame after the cut."""
        specs = getattr(self, "_pack_specs", [])
        self.pack_layers = []
        self.pack_sounds()
        if not specs:
            return
        pk, fps, conf = self.pack_mod(), self.fpsf, self.pack_conf()
        span = {}
        for it in self.items:
            a = span.setdefault(it["idx"], [it["f0"], it["f0"]])
            a[1] = it["f0"] + it["nf"]
        pics = [(it["f0"], it["f0"] + it["nf"]) for it in self.items if it["kind"] in ("clip", "split", "grid")]
        order = {"grain": 0, "texture": 1, "overlay": 2, "flash": 3, "trans": 4}
        for kind, i, s in sorted(specs, key=lambda x: order[x[0]]):
            where = {"trans": f"clips[{i}] \"trans\"", "grain": "grain", "flash": "flash"}.get(
                kind, (f"clips[{i}] " if i is not None else "") + f"\"{kind}\"")
            try:
                f = pk.get(s["pack"], s["name"], height=self.h, kinds=("video", "image"))
                p = pk.probe(f)
            except pk.PackError as ex:
                raise EDLError(f"{where}: {ex}")
            still, D = p["kind"] == "image", float(p.get("duration") or 0)
            blend = s.get("blend") or self.pack_blend(p, kind)
            base = {"kind": kind, "file": f, "p": p, "blend": blend, "still": still, "where": where,
                    "name": os.path.basename(f), "cap": s.get("cap", True) and kind in ("overlay", "texture"),
                    "strength": float(s.get("strength", conf["grain_strength"] if blend == "grain" else 1.0)), "spans": None,
                    "fit": s.get("fit") or ("stretch" if (still or blend in ("alpha", "multiply")) else "crop"),
                    "fade_auto": "fade" not in s}
            ends = p.get("ends") or [0.0, 0.0]
            soft = blend in ("screen", "alpha", "key", "multiply")
            copy = self.pack_copy(pk, s, f, p, kind, where, blend, base["fit"])      # which copy, its rate, its shape, its marks
            if kind == "trans":
                if i not in span or still:
                    if still:
                        raise EDLError(f"{where}: {base['name']} is a still image; a transition needs a clip")
                    continue
                # What cannot be a transition here. Every pack transition is a picture laid over a hard cut: a matte
                # that should show the next shot through a moving shape (Punch Hole) blacks the picture out or leaves
                # a veil, and a plate that is a picture of its own (opaque) veils both shots with its colour
                if p.get("plate") in ("wipe", "green-key") or "punch hole" in f.lower():
                    raise EDLError(f"{where}: {base['name']} is a matte for an A/B wipe (the next shot shown through a moving shape), "
                                   "and that wipe is not built: laid over a cut it blacks the picture out or leaves a grey veil. "
                                   "The whole Punch Hole family is refused; take a light-on-black transition (reference.md 17)")
                if p.get("plate") == "opaque" and not s.get("blend"):
                    raise EDLError(f"{where}: {base['name']} is an opaque plate (its median frame covers "
                                   f"{p.get('cover_median', 0) * 100:.0f}% of the picture, its brightest {p.get('cover_max', 0) * 100:.0f}%): "
                                   "screened over a cut it lays a coloured veil over both shots and flashes more than once. Take "
                                   "another member, or write \"blend\": \"screen\" on it to have it anyway (Joe's say-so); the "
                                   "black cap then turns it down or leaves it out")
                fcut = span[i][0]
                peak = min(float(s.get("peak", p.get("peak", D / 2))), D)
                act = p.get("active") or [0.0, D]
                a, b = min(act[0], peak), max(act[1], peak)
                if "dur" in s:
                    a, b = max(a, peak - s["dur"] / 2), min(b, peak + s["dur"] / 2)
                else:                                      # not past the middle of either neighbour, where the levels are read
                    prev = max((it for it in self.items if it["f0"] < fcut), key=lambda it: it["f0"], default=None)
                    nxt = next((it for it in self.items if it["f0"] == fcut), None)
                    ra = conf["trans_reach"] * (prev["nf"] if prev else 0) / fps
                    rb = conf["trans_reach"] * (nxt["nf"] if nxt else 0) / fps
                    a, b = max(a, peak - ra), min(b, peak + rb)
                # The plate's frames are counted, not timed: film frame q after the cut (q < 0 before it) shows plate
                # frame mp + floor(q / R), R = film frames per plate frame, so the peak frame mp is on the first frame
                # after the cut whatever the two rates and the file's time base are. (Trimming by seconds lost a
                # frame on files with a 1/25000 time base: the peak then came one frame BEFORE the cut.)
                fp = float(p.get("fps") or fps)
                nb = max(int(round(D * fp)), 1)
                mp = min(max(int(math.floor(peak * fp + 1e-6)), 0), nb - 1)
                R = fps / fp
                a_f, b_f = min(max(int(math.floor(a * fp + 1e-6)), 0), mp), min(max(int(math.ceil(b * fp - 1e-6)), mp + 1), nb)

                def back(q):                                  # plate frames before the peak, q film frames before the cut
                    return max(1, int(math.floor(q / R + 0.5)))
                pf = 0
                while pf < fcut and mp - back(pf + 1) >= a_f:
                    pf += 1
                n = pf
                while n - pf < self.nframes - fcut and mp + int(math.floor((n - pf) / R + 1e-9)) < b_f:
                    n += 1
                n, f0 = max(n, pf + 1), fcut - pf
                tmap = [mp - back(-q) if q < 0 else min(mp + int(math.floor(q / R + 1e-9)), nb - 1) for q in range(-pf, n - pf)]
                a = tmap[0] / fp
                fd = float(s["fade"]) if "fade" in s else None
                cut_a, cut_b = tmap[0] > int(math.floor(act[0] * fp + 1e-6)), tmap[-1] < int(math.ceil(act[1] * fp - 1e-6)) - 1
                # A fade-in lies wholly before the peak (ffmpeg's fade shows nothing on its first frame): none when the
                # plate peaks in its first frames, or the light at the cut would be faded away. The fade-out's default
                # is set from the last frame actually used, when the black cap reads it (pack_cap)
                fi = fd if fd is not None else (2 / fps if (pf >= 2 and (cut_a or ends[0] > 0.03)) else 0)
                if fd is not None and int(round(fd * fps)) > pf:
                    fi = pf / fps
                    warn(f"{where}: \"fade\" {fd:g}s is longer than the {pf} frame(s) before its peak: the fade-in is cut to "
                         f"{pf} frame(s) so the peak on the cut keeps its light")
                fo = fd if fd is not None else (3 / fps if (cut_b or ends[1] > 0.03) else 0)
                L = dict(base, f0=f0, nf=n, in_s=a, loop=False, cut=fcut, tmap=tmap, fade_in=fi if soft else 0, fade_out=min(fo, (n - pf - 1) / fps) if soft else 0)
                over = sum(1 for it in self.items if f0 < it["f0"] < f0 + n and it["f0"] != fcut)
                self.pack_layers.append(L)
                flz = [r_ for r_ in (p.get("flashes") or []) if tmap[0] / fp <= r_[1] and r_[0] <= (tmap[-1] + 1) / fp] if blend == "screen" else []
                L["flash_plan"] = len(flz)
                self.pack_notes.append(
                    f"pack transition: clips[{i}] {L['name']} ({p.get('plate')}, {blend}; {copy}) over the cut at {fcut / fps:.3f}s: "
                    f"{n} frames ({n / fps:.2f}s of its {D:.2f}s), {pf} before the cut and {n - pf} after; its peak frame "
                    f"(frame {mp} of the file) is planned on the first frame after the cut, and the render prints where it measured it"
                    + (f"; it also lies over {over} other cut(s)" if over else "")
                    + (f"; {len(flz)} run(s) of its frames cover over {conf['flash_cover'] * 100:.0f}% of the picture (up to "
                       f"{max(r_[2] for r_ in flz) * 100:.0f}%): the picture is hidden there and it counts as the film's flash (rule 3)"
                       if flz else ""))
                if n < conf["trans_min_frames"]:
                    warn(f"{where}: {L['name']} comes to {n} film frame(s) ({n / fps:.2f}s) at {fps:g} fps: under "
                         f"{conf['trans_min_frames']:g} frames a transition reads as a blip or not at all. Take a longer member, "
                         "or give \"dur\" when its lit part was measured too short")
                if pf < conf["trans_lead"] * n and n >= 4:
                    warn(f"{where}: {L['name']} peaks in its first frames: {pf} of its {n} frames lie before the cut, so it sits "
                         f"on the incoming shot for {(n - pf) / fps:.2f}s and the outgoing shot gets {'nothing' if pf == 0 else 'almost nothing'}. "
                         "That is an overlay on the new shot, not a transition: take a member that builds to its peak, or give "
                         "\"peak\" (seconds into the file) to put a later frame on the cut")
                if len(flz) > 1:
                    warn(f"{where}: {L['name']} flashes {len(flz)} times (frames over {conf['flash_cover'] * 100:.0f}% of the picture at "
                         + ", ".join(f"{r_[0]:.2f}s" for r_ in flz[:5]) + " of the file): rule 3 allows one flash a film. The black cap "
                         "turns the plate down until the frames away from the cut stay under its peak limit, or leaves it out: "
                         "read the render's warning, or take a member with one burst of light")
                continue
            if kind == "flash":
                at = [it["f0"] for it in self.items if it["kind"] == "clip" and "flash" in (it["c"].get("fx") or [])]
                if not at or still:
                    continue
                peak = min(float(s.get("in", p.get("peak", 0))), max(D - 2 / fps, 0))
                n = max(int(round(min(float(s.get("dur", conf["flash_s"])), D - peak) * fps)), 2)
                for f0 in at:
                    k = max(min(n, self.nframes - f0), 1)
                    self.pack_layers.append(dict(base, f0=f0, nf=k, in_s=peak, loop=False, fade_in=0, fade_out=k / fps))
                self._pack_flash = True
                self.pack_notes.append(f"pack flash: {base['name']} ({blend}) from its brightest frame on {len(at)} flash frame(s), "
                                       f"{n / fps:.2f}s each; the built-in flash is left off")
                continue
            if kind == "grain":
                if not pics:
                    continue
                if "strength" not in s and blend == "grain" and p.get("grain_levels"):
                    # As much grain as this film's own would have been (the look's amount, the share an already
                    # graded source takes, the preset's gain); style.json packs.grain_levels when the look has none.
                    # The plates differ a lot (1.1 to 3.7 levels measured), so the plate's own amount is divided out
                    want = float(conf["grain_levels"])
                    try:
                        gc, gs = self.grain_conf("master"), self.grain_plan()
                        on = sum(n for _, n, v in gs if v > 0)
                        own = sum(n * v for _, n, v in gs) / max(on, 1) * gc["gain"] * gc["fine_per_grain"]
                        want = own if own > 0 else want
                    except (KeyError, TypeError, ValueError, AttributeError):
                        pass
                    base["strength"] = round(min(max(want / float(p["grain_levels"]), 0.03), 1.0), 3)
                    base["grain_want"] = round(want, 2)
                L = dict(base, f0=0, nf=self.nframes, in_s=float(s.get("in", 0)), loop=True, fade_in=0, fade_out=0,
                         spans=None if len(pics) == len(self.items) else pics)
                self.pack_layers.append(L)
                self.pack_notes.append(f"pack grain: {L['name']} ({p.get('plate')}, {blend}) at strength {L['strength']:g}"
                                       + (f" of its own {p['grain_levels']:g} levels of fine detail" if p.get("grain_levels") else "")
                                       + (f" (aim {L['grain_want']:g} levels, what the film's own grain would put in)" if "grain_want" in L else "")
                                       + " over every picture of the film, looped; the look's own grain is left off")
                continue
            if i is not None:
                if i not in span:
                    continue
                c0, c1 = span[i]
            elif "clip" in s:
                if s["clip"] not in span:
                    raise EDLError(f"{where}: clip {s['clip']} is not in the film")
                c0, c1 = span[s["clip"]]
            else:
                c0, c1 = 0, self.nframes
            f0 = c0 + int(round(float(s.get("at", 0)) * fps)) if (i is not None or "clip" in s) else int(round(float(s.get("at", 0)) * fps))
            if (i is not None or "clip" in s) and f0 >= c1 - 1:
                raise EDLError(f"{where}: \"at\": {float(s.get('at', 0)):g} is at or past the end of its clip ({(c1 - c0) / fps:.2f}s long): "
                               "\"at\" is seconds after the clip's start")
            if f0 >= self.nframes:
                raise EDLError(f"{where}: starts at {f0 / fps:.2f}s, after the end of the film ({self.total:.2f}s)")
            in_s = float(s.get("in", 0))
            loop = bool(s.get("loop", blend == "grain" or still))
            room = (c1 if (i is not None or "clip" in s) else self.nframes) - f0
            n = int(round(float(s["dur"]) * fps)) if "dur" in s else room
            if not loop and not still:
                n = min(n, int(round(max(D - in_s, 0) * fps)))
            n = max(min(n, self.nframes - f0), 1)
            whole = f0 == 0 and n >= self.nframes
            fd = float(s["fade"]) if "fade" in s else None
            dflt = 0 if (whole or blend == "grain") else 0.25
            fi = fd if fd is not None else (dflt if (ends[0] > 0.03 or in_s > 0 or still or loop) else 0)
            fo = fd if fd is not None else (dflt if (ends[1] > 0.03 or still or loop or n < int(round(max(D - in_s, 0) * fps))) else 0)
            fi, fo = min(fi, n / fps / 2), min(fo, n / fps / 2)
            if still:                                      # one frame held: nothing to fade on
                fi = fo = 0
            self.pack_layers.append(dict(base, f0=f0, nf=n, in_s=in_s, loop=loop and not still, fade_in=fi, fade_out=fo))
            self.pack_notes.append(f"pack {kind}: {where} {base['name']} ({p.get('plate')}, {blend}; {copy}) at strength "
                                   f"{base['strength']:g} from {f0 / fps:.2f}s for {n / fps:.2f}s" + (", looped" if loop and not still else ""))
            veil = float(p.get("veil", 0)) * 255
            if blend == "screen" and base["cap"] and veil * base["strength"] > conf["black_lift_cap"] / conf["min_strength"]:
                warn(f"{where}: {base['name']} lays light over the WHOLE frame (about {veil:.0f} levels of 255 on its median frame, "
                     f"even where it is darkest): the black cap would turn it under {conf['min_strength']:g} of its strength, so the "
                     "render leaves it out. Take a plate that stays at an edge or is thin, or \"cap\": false for a wash on "
                     "purpose (Joe's say-so)")

    def pack_sounds(self):
        """Called by pack_plan() once the film's length is known: a sound placed past the end of the film is a
        mistake in the edit list, and a long pack sound that the film ends inside is said."""
        for j, x in enumerate(self.edl.get("sfx") or []):
            if isinstance(x, dict) and ("_hit" in x or "_pack" in x):
                t_ = float(x.get("_hit", x.get("at", 0)))
                if t_ >= self.total:
                    key_ = "\"hit\"" if "_hit" in x else "\"at\""
                    raise EDLError(f"sfx[{j}]: {key_} {t_:g}s is past the end of the film ({self.total:.2f}s)")
                left = self.total - float(x.get("at", 0))
                ln = float(x.get("out", x["_pack"]) if "_pack" in x else 0) - float(x.get("in", 0) or 0)
                if "_pack" in x and "out" not in x and ln > left + 0.5:
                    warn(f"sfx[{j}] {os.path.basename(str(x.get('src')))} is {ln:.1f}s long and starts at {float(x.get('at', 0)):.2f}s of a "
                         f"{self.total:.1f}s film: it is faded out before each hole and over the film's last second, and "
                         f"{ln - left:.1f}s of it are never played. Give \"out\" (seconds into the file) and \"fade_out\" to end it "
                         "where you mean")

    def pack_copy(self, pk, s, f, p, kind, where, blend, fit):
        """Words for a layer's note: which copy of the member was taken, its size and rate against the film's; and
        the warnings a plate earns before any frame of the film is read: a copy in the other resolution folder that
        is a different kind of plate, a rate the film's is no whole multiple of, a shape that is not the film's,
        text or graphics that are not Joe's."""
        fps, still = self.fpsf, p["kind"] == "image"
        res = next((d_ for d_ in ("4K", "1080p") if f"/{d_.lower()}/" in f.replace(os.sep, "/").lower()), None)
        bits = [(f"{res} copy" if res else "only copy") + f", {os.path.getsize(f) / 1e6:.1f} MB"]
        fp = float(p.get("fps") or 0)
        if not still and fp > 0:
            r_ = fps / fp if fps >= fp else fp / fps
            even = abs(r_ - round(r_)) < 0.01
            bits.append(f"{fp:g} fps" + ("" if abs(fp - fps) < 0.01 else f" in a {fps:g} fps film"))
            if not even and kind != "grain":
                self._pack_uneven = getattr(self, "_pack_uneven", []) + [f"{os.path.basename(f)} ({fp:g} fps)"]
                warn(f"pack plates at a rate the film's {fps:g} fps is no whole multiple of: " + ", ".join(self._pack_uneven)
                     + ". Their frames are held or dropped unevenly (2-2-1 at 50 fps, one in six dropped at 25): the motion "
                     "of a sweep or a burn stutters a little. Not seen in motion here")
                WARN[:] = [w_ for w_ in WARN if not (w_.startswith("pack plates at a rate") and w_ != WARN[-1])]
        try:
            m = pk.resolve(s["pack"], s["name"], height=self.h, kinds=("video", "image"))
            for t_ in pk.twins(s["pack"], m):
                tf = pk.local_path(s["pack"], t_)
                if os.path.isfile(tf) and os.path.getsize(tf) == t_["size"]:
                    tp = pk.probe(tf)
                    if tp.get("plate") != p.get("plate") or abs(float(tp.get("fps") or 0) - fp) > 0.01:
                        warn(f"{where}: the {pk.res_of(t_['name'])} copy of {os.path.basename(f)} is not the same plate "
                             f"({tp.get('plate')}, {float(tp.get('fps') or 0):g} fps against {p.get('plate')}, {fp:g} fps here): a film "
                             "of the other size gets a different look from this name")
                else:
                    bits.append(f"its {pk.res_of(t_['name'])} copy was not compared")
                break
        except pk.PackError:
            pass
        pw, ph = float(p.get("width") or 0), float(p.get("height") or 0)
        if pw > 0 and ph > 0 and kind != "grain":
            pa, fa = pw / ph, self.w / self.h
            if abs(pa / fa - 1) > 0.02:
                ax = 0 if pa > fa else 1
                lost = (1 - fa / pa if pa > fa else 1 - pa / fa) / 2
                edge = (p.get("edge") or [0, 0])[ax]
                side = "side" if ax == 0 else "top and bottom edge"
                if fit == "crop":
                    bits.append(f"cropped {lost * 100:.1f}% off each {side}")
                    if edge > 0.3 or blend in ("alpha", "multiply") or still:
                        warn(f"{where}: {os.path.basename(f)} is {pw:.0f}x{ph:.0f} and the film {self.w}x{self.h}: filling the film's "
                             f"shape cuts {lost * 100:.1f}% off each {side}, and {edge * 100:.0f}% of what the plate draws lies in its "
                             "outer 8% there (a frame line, corner text, a split mask): it will be cut or pushed out of the picture. "
                             "\"fit\": \"stretch\" draws the whole plate to the film's shape instead")
                else:
                    sq = max(pa / fa, fa / pa)
                    bits.append(f"stretched {100 * (sq - 1):.0f}% to the film's shape")
                    warn(f"{where}: {os.path.basename(f)} is {pw:.0f}x{ph:.0f} and the film {self.w}x{self.h}: the whole plate is "
                         f"drawn to the film's shape, {100 * (sq - 1):.0f}% {'taller' if pa > fa else 'wider'} than it was made, so its "
                         "frame lines and corners stay in the picture but text and circles in it are out of shape. \"fit\": "
                         f"\"crop\" keeps its shape and cuts {lost * 100:.1f}% off each {side}. Look at a still")
        mk = p.get("marks") or pk.marks(f)
        if mk and not s.get("say_so") and kind != "grain":
            warn(f"{where}: {os.path.basename(f)} carries {', '.join(mk)}: someone else's text or graphics on Joe's film, judged from "
                 "its name (nobody read the plate). Look at a still of it; use it on Joe's say-so only and record that with "
                 "\"say_so\": true on the layer")
        return "; ".join(bits)

    def pack_luma(self, args, frames, w=320):
        """{frame number: full-range luma at width w} of some frames of a film (input arguments)."""
        frames = sorted(set(int(n) for n in frames))
        h = int(round(w * self.h / self.w / 2)) * 2
        sel = "+".join(f"eq(n,{n})" for n in frames)
        raw = ff_raw(args + ["-an", "-vf", f"select='{sel}',scale={w}:{h}:flags=area:in_range=tv:out_range=pc,format=gray",
                             "-fps_mode", "passthrough", "-frames:v", str(len(frames)), "-f", "rawvideo", "-"], "reading frames")
        a = np.frombuffer(raw[:len(raw) // (w * h) * w * h], np.uint8).reshape(-1, h, w)
        return {n: a[k].astype(np.float32) for k, n in enumerate(frames[:len(a)])}

    def pack_fade(self, L, n):
        """The layer's fade factor 0..1 on film frame n, as ffmpeg's fade filter gives it (measured): a fade-in of
        fi frames shows k/fi on its frame k (nothing on the first), a fade-out of fo frames 1 - j/fo on its frame j
        (the whole picture on its first, 1/fo on the layer's last)."""
        k, fps = n - L["f0"], self.fpsf
        fi, fo = int(round(L["fade_in"] * fps)), int(round(L["fade_out"] * fps))
        v = 1.0
        if fi > 0:
            v = min(v, k / fi)
        if fo > 0 and k >= L["nf"] - fo:
            v = min(v, 1 - (k - (L["nf"] - fo)) / fo)
        return max(min(v, 1.0), 0.0)

    def pack_frames(self, L, ns, w=320):
        """{film frame: the plate's frame there as RGB 0..1 at width w}: read through the same source chain the
        encode uses (same frame choice, same fit to the film's shape), before its black is taken off and before the
        fades. One ffmpeg run for all of them."""
        h = int(round(w * self.h / self.w / 2)) * 2
        ns = sorted(set(int(n) for n in ns if L["f0"] <= n < L["f0"] + L["nf"]))
        if not ns:
            return {}
        src, _ = self.pack_src(L, "m" + hashlib.md5(L["file"].encode("utf-8", "replace")).hexdigest()[:10], w, h)
        sel = "" if len(ns) == L["nf"] else ",select='" + "+".join(f"eq(n,{n - L['f0']})" for n in ns) + "'"
        r = sp_run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", f"{src}{sel},format=rgb24", "-fps_mode", "passthrough",
                    "-frames:v", str(len(ns)), "-f", "rawvideo", "-"], capture_output=True)
        a = np.frombuffer(r.stdout[:len(r.stdout) // (w * h * 3) * w * h * 3], np.uint8).reshape(-1, h, w, 3)
        return {n: a[k].astype(np.float32) / 255 for k, n in enumerate(ns[:len(a)])}

    def pack_cap(self, L, cut):
        """Blacks stay black, and a plate does not become a veil or a strobe. Read on EVERY frame of the layer (up to
        240; a longer one on 240 spread over it plus the frames the levels check reads), at 320 px: the picture
        from the joined film, the plate through the chain that lays it on.
          screened overlay / texture: the darkest 1% under it rises by at most packs.black_lift_cap (4 of 255) on
            the median frame, stands at most at packs.black_ceiling (20) where the levels are read and at
            packs.black_peak (64) on any frame;
          screened transition: packs.black_peak on every frame further than 2 frames from its cut (a flash before
            or after the cut is not the transition);
          multiplied overlay / texture: the middle of the picture loses at most packs.multiply_fall (15%) of its
            brightness on the median frame.
        The strength is lowered until all hold; under packs.min_strength (0.25) the layer is left out with a
        warning, because what is left is a veil nobody can see that still counts as the film's device. "cap": false
        is Joe's say-so. Also sets a default fade-out when the last frame used is still lit, and counts the frames
        that cover over packs.flash_cover of the picture (L["flash_n"])."""
        if L["strength"] <= 0 or L["blend"] not in ("screen", "multiply") or L["kind"] not in ("overlay", "texture", "trans"):
            return
        conf, fps, p = self.pack_conf(), self.fpsf, L["p"]
        nf, f0 = L["nf"], L["f0"]
        k = min(nf, 240)
        ns = {f0 + int(round(j * (nf - 1) / max(k - 1, 1))) for j in range(k)} | {f0 + nf - 1}
        read = {v["n"] for v in self.views() if f0 <= v["n"] < f0 + nf}      # what the levels check will read
        cutf = L.get("cut")
        if cutf is not None:
            ns |= {n for n in range(cutf - 3, cutf + 4) if f0 <= n < f0 + nf}
        ns = sorted(ns | read)
        base, fgs = self.pack_luma(self.cut_in(cut), ns), self.pack_frames(L, ns)
        ped = np.array(p.get("black_rgb") or [0, 0, 0], np.float32)
        lum = np.array([0.2126, 0.7152, 0.0722], np.float32)
        rows, screen = [], L["blend"] == "screen"
        for n in ns:
            if n not in base or n not in fgs:
                continue
            fg = fgs[n]
            if screen:
                fg = np.clip((fg - ped) / np.maximum(1 - ped, 1e-3), 0, 1)
                rows.append((n, base[n], fg.max(-1), fg @ lum))
            else:
                rows.append((n, base[n], 1 - fg.min(-1), None))
        if not rows:
            return
        h_, w_ = rows[0][1].shape
        mid = (slice(h_ // 4, 3 * h_ // 4), slice(w_ // 4, 3 * w_ // 4))
        last = rows[-1]
        if L.get("fade_auto") and L["fade_out"] <= 0 and nf >= 6 and last[0] == f0 + nf - 1 and float(last[2].mean()) > 0.03 \
                and not L["still"] and not L["loop"] and f0 + nf < self.nframes:
            # the last frame used is still lit: without a fade the layer pops off in one frame
            L["fade_out"] = min(3, nf // 2) / fps if L["kind"] == "trans" else min(0.25, nf / fps / 2)
            self.pack_notes.append(f"pack {L['kind']}: {L['name']} is still lit on its last frame ({float(last[2].mean()) * 100:.0f}% "
                                   f"cover): faded out over its last {int(round(L['fade_out'] * fps))} frames")
        fade = {n: self.pack_fade(L, n) for n, _, _, _ in rows}
        capped = L["cap"] or L["kind"] == "trans"

        def tops(n):
            if L["kind"] == "trans":
                return None if abs(n - cutf) <= 2 else conf["black_peak"]
            return conf["black_ceiling"] if n in read else conf["black_peak"]

        def lifts(s):
            return [(float(np.percentile(y * (1 - s * fade[n] * a) + 255 * s * fade[n] * yf, 1)), float(np.percentile(y, 1)), tops(n))
                    for n, y, a, yf in rows]

        def falls(s):
            return [1 - float((y[mid] * (1 - s * fade[n] * a[mid])).mean()) / max(float(y[mid].mean()), 1.0) for n, y, a, _ in rows]

        def ok(s):
            if not screen:
                return float(np.median(falls(s))) <= conf["multiply_fall"]
            v = lifts(s)
            med = L["kind"] == "trans" or float(np.median([a - b for a, b, _ in v])) <= conf["black_lift_cap"] - 0.5
            return med and all(top is None or a <= max(top - 1.0, b + 1) for a, b, top in v)
        s0 = L["strength"]
        if capped and not (L["kind"] == "trans" and not screen) and not ok(s0):
            lo, hi = 0.0, s0
            for _ in range(10):
                m_ = (lo + hi) / 2
                lo, hi = (m_, hi) if ok(m_) else (lo, m_)
            L["strength"] = round(lo, 3)
            if screen:
                v = lifts(s0)
                gate = [a for a, _, top in v if top == conf["black_ceiling"]]
                far = [a for a, _, top in v if top is not None]
                said = (f"At {s0:g} the darkest 1% would "
                        + (f"stand at {max(far):.0f} of 255 on a frame more than 2 frames from the cut (limit {conf['black_peak']:g}: "
                           "light there is a second flash or a veil, not the transition)" if L["kind"] == "trans" else
                           f"rise by {np.median([a - b for a, b, _ in v]):.0f} levels on the median frame and stand at "
                           f"{max(a for a, _, _ in v):.0f} on the brightest"
                           + (f" and at {max(gate):.0f} on a frame the levels check reads" if gate else "")
                           + f" (caps: +{conf['black_lift_cap']:g} on the median frame, {conf['black_peak']:g} on any frame, "
                           f"{conf['black_ceiling']:g} where the levels are read)") + f"; read on {len(rows)} of its {nf} frames")
            else:
                said = (f"At {s0:g} the middle of the picture would lose {np.median(falls(s0)) * 100:.0f}% of its brightness on the "
                        f"median frame (limit {conf['multiply_fall'] * 100:.0f}%): a multiplied plate may frame the picture, not "
                        "black it out. If the plate is light on black (scratches, scrapes), write \"blend\": \"screen\"")
            if L["strength"] < conf["min_strength"]:
                warn(f"pack {L['kind']}: {L['where']} {L['name']} is LEFT OUT: it would have to be turned down from {s0:g} to "
                     f"{L['strength']:g}, under {conf['min_strength']:g}, where it is a veil nobody sees. {said}. This plate cannot be "
                     "used this way here: take one that stays at an edge or is thin, move it with \"at\" / \"in\""
                     + (", or write \"cap\": false on the layer for a wash on purpose (Joe's say-so)" if L["kind"] != "trans" else "")
                     + ". Take the key out of the edit list: rules_check still counts it as the film's device")
                L["strength"], L["dropped"] = 0.0, True
                return
            warn(f"pack {L['kind']}: {L['where']} {L['name']}: strength lowered from {s0:g} to {L['strength']:g}. {said}. "
                 + ("A leak that crosses the whole frame at full strength cannot stay under them: take one that stays at an edge, "
                    "move it off the middle of the clip with \"at\" or \"in\", or write \"cap\": false on the layer for a wash on "
                    "purpose (Joe's say-so)" if screen and L["kind"] != "trans" else
                    "Take a member whose light is at the cut only" if screen else "\"cap\": false keeps it as written (Joe's say-so)"))
        if screen:                                         # frames that cover most of the picture: a flash to the eye
            cov = [(n, float(a.mean()) * L["strength"] * fade[n]) for n, _, a, _ in rows]
            L["flash_n"] = [n for n, c_ in cov if c_ > conf["flash_cover"]]
            if L["kind"] != "trans" and L["flash_n"]:
                warn(f"pack {L['kind']}: {L['where']} {L['name']} covers over {conf['flash_cover'] * 100:.0f}% of the picture on "
                     f"{len(L['flash_n'])} frame(s) from {L['flash_n'][0] / fps:.2f}s: that is a flash (rule 3 allows one a film) "
                     "and rules_check does not see it")

    def pack_src(self, L, k, W, H):
        """(the filter chain that gives layer k's plate as L["nf"] frames at the film's size and rate, numbered from
        0; the tail that stamps them on the film's clock). The plate's frames are chosen by NUMBER: a start given in
        seconds, compared with timestamps in the file's own time base (1/25000 on the 4K transitions), lost a frame."""
        fps_s, p, nf = self.fps_s, L["p"], L["nf"]
        link = os.path.join(self.tmp, f"pack{k}{os.path.splitext(L['file'])[1].lower()}")
        if not os.path.lexists(link):
            try:
                os.symlink(L["file"], link)
            except OSError:
                shutil.copyfile(L["file"], link)
        fit = (f"scale={W}:{H}:flags=bicubic,setsar=1" if L.get("fit") == "stretch" else
               f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=bicubic,crop={W}:{H},setsar=1")
        tb = f"settb={self.fps.denominator}/{self.fps.numerator}"
        if L["still"]:
            return f"movie='{link}',{fit},loop=loop={max(nf - 1, 0)}:size=1:start=0,{tb},setpts=N", f"{tb},setpts=N"
        fp = float(p.get("fps") or self.fpsf)
        if L.get("tmap"):
            # a transition: the plate frame for every film frame is planned (pack_plan). The distinct frames are
            # picked by number, each is stamped with the first film frame it shows on, and fps= holds it until the next
            tm = L["tmap"]
            first = {}
            for j, m_ in enumerate(tm):
                first.setdefault(m_, j)
            ds = sorted(first)
            pick = (f"trim=start_frame={ds[0]}:end_frame={ds[-1] + 1}" if ds == list(range(ds[0], ds[-1] + 1)) else
                    "select='" + "+".join(f"eq(n,{d})" for d in ds) + "'")
            stamp = "+".join(f"eq(N,{i_})*{first[d]}" for i_, d in enumerate(ds) if first[d])
            src = (f"movie='{link}',{pick},setpts='({stamp or 0})/({self.fpsf:.6f})/TB',fps={fps_s}:start_time=0,"
                   f"tpad=stop_mode=clone:stop={int(math.ceil(self.fpsf / fp)) + 2},trim=end_frame={nf},{fit}")
            return src, f"{tb},setpts=N"
        k0 = int(round(L["in_s"] * fp)) if L["in_s"] > 0 else 0
        src = (f"movie='{link}'" + (":loop=0" if L["loop"] else "") + (f",trim=start_frame={k0}" if k0 else "")
               + f",setpts=N/FRAME_RATE/TB,fps={fps_s}:start_time=0,trim=end_frame={nf},{fit}")
        return src, f"{tb},setpts=N"

    def pack_chain(self, L, k, W, H):
        """Filter-graph lines that make layer k ready to lay on: [pk{k}], the film's size and rate, L["nf"] frames
        whose timestamps are the film frames they belong on. Returns (lines, how it goes on)."""
        p, nf, f0 = L["p"], L["nf"], L["f0"]
        src, tail = self.pack_src(L, k, W, H)
        if L["still"]:
            src = src.rsplit(",loop=loop=", 1)[0]
            tail = f"loop=loop={max(nf - 1, 0)}:size=1:start=0,{tail}"
        fi, fo = int(round(L["fade_in"] * self.fpsf)), int(round(L["fade_out"] * self.fpsf))
        fade = (f",fade=t=in:s=0:n={fi}" if fi > 0 else "") + (f",fade=t=out:s={max(nf - fo, 0)}:n={fo}" if fo > 0 else "")
        s, b, o = L["strength"], L["blend"], f"pk{k}"
        at = f",setpts=PTS+{f0}" if f0 else ""
        if b == "grain":
            # Only the plate's fine detail is added: its distance from a soft copy of itself. The plates are not flat
            # (one measured 107 in the middle and 144 in the corners, and 121-125 from frame to frame); laid on whole
            # that would darken the middle of every shot, faces first, and pump
            return [f"{src},format=yuv420p,split=2[{o}a][{o}b]",
                    f"[{o}b]scale={max(W // 16, 16)}:{max(H // 16, 16)}:flags=area,gblur=sigma=1.5,scale={W}:{H}:flags=bilinear[{o}l]",
                    f"[{o}a][{o}l]blend=c0_mode=grainextract:c1_mode=normal:c2_mode=normal:shortest=1,"
                    f"lutyuv=y='clip(128.5+(val-128)*{s:.4f},0,255)':u=128:v=128,{tail}[{o}]"], "grain"
        if b == "alpha":
            return [f"{src},format=rgba,colorchannelmixer=aa={s:.4f}{fade.replace(',fade=', ',fade=alpha=1:')},{tail}{at}[{o}]"], "over"
        if b == "key":
            return [f"{src},format=yuv420p,chromakey=0x30FF00:0.30:0.08,format=rgba,colorchannelmixer=aa={s:.4f}"
                    f"{fade.replace(',fade=', ',fade=alpha=1:')},{tail}{at}[{o}]"], "over"
        if b == "multiply":
            # dark on white: the picture is multiplied by the plate's darkest channel (white leaves it alone, black
            # is black) and what colour the plate has beyond that is painted on (ink keeps its colour)
            return [f"{src},format=gbrp,split=2[{o}c][{o}m]",
                    f"[{o}m]extractplanes=r+g+b[{o}r][{o}g][{o}b]", f"[{o}r][{o}g]blend=all_mode=darken[{o}rg]",
                    f"[{o}rg][{o}b]blend=all_mode=darken,split[{o}na][{o}nb]", f"[{o}nb]format=gbrp[{o}nc]",
                    f"[{o}c][{o}nc]blend=all_mode=difference[{o}col]",
                    f"[{o}na]negate,lut=c0='val*{s:.4f}'{fade}[{o}al]",
                    f"[{o}col][{o}al]alphamerge,{tail}{at}[{o}]"], "over"
        # screen: light on black. Each channel loses the plate's own black and takes the strength; the plate is laid
        # on with its brightest channel as alpha, so picture + light - picture x light, and black adds nothing at all
        ped = [float(x) for x in (p.get("black_rgb") or [0, 0, 0])]
        lv = ":".join(f"{ch}='clip((val-{pd * 255:.2f})*{s / max(1 - pd, 1e-3):.5f},0,255)'" for ch, pd in zip("rgb", ped))
        return [f"{src},format=gbrp,lutrgb={lv}{fade},split=2[{o}c][{o}m]",
                f"[{o}m]extractplanes=r+g+b[{o}r][{o}g][{o}b]", f"[{o}r][{o}g]blend=all_mode=lighten[{o}rg]",
                f"[{o}rg][{o}b]blend=all_mode=lighten,split[{o}xa][{o}xb]", f"[{o}xb]format=gbrp[{o}xc]",
                f"[{o}c][{o}xc]blend=all_mode=divide[{o}col]", f"[{o}col][{o}xa]alphamerge,{tail}{at}[{o}]"], "over"

    def pack_over(self, fc, cur, preset, cut):
        """Called by grain_over(): lay every pack layer on the joined film, after the grain and under the letterbox
        and the titles. Outside a layer's frames, and wherever its plate adds nothing, the picture is untouched."""
        if not getattr(self, "pack_layers", None):
            return cur
        for k, L in enumerate(self.pack_layers):
            if "capped" not in L:
                L["capped"] = True
                self.pack_cap(L, cut)
            if L["strength"] <= 0:
                continue
            spans = L["spans"] or [(L["f0"], L["f0"] + L["nf"])]
            en = "+".join(f"between(n,{a},{b - 1})" for a, b in spans)
            if L["blend"] == "grain":
                # The plate runs under the whole film from frame 0 (looped) and `enable` picks its frames, so the
                # three streams below always have a frame each. The grain is weighted by the picture: none at
                # black (code 16), all of it from code 48 up, so it cannot lift what is black
                lines, how = self.pack_chain(dict(L, f0=0, nf=self.nframes, loop=not L["still"], in_s=L["in_s"] if L["kind"] == "grain" else 0.0,
                                                  fade_in=0, fade_out=0), k, self.w, self.h)
                fc += lines
                fc.append(f"[{cur}]split=3[pa{k}][pb{k}][pc{k}];[pb{k}]lutyuv=y='clip((val-16)*8,0,255)':u=128:v=128[pm{k}];"
                          f"[pc{k}]lutyuv=y=128:u=128:v=128[pz{k}];[pz{k}][pk{k}][pm{k}]maskedmerge=planes=1[pg{k}];"
                          f"[pa{k}][pg{k}]blend=c0_mode=grainmerge:c1_mode=normal:c2_mode=normal:shortest=1:enable='{en}'[pv{k}]")
                cur = f"pv{k}"
                continue
            lines, how = self.pack_chain(L, k, self.w, self.h)
            fc += lines
            if how == "grain":
                pass
            else:
                fc.append(f"[{cur}][pk{k}]overlay=format=yuv420:eof_action=pass:repeatlast=0:enable='{en}'[pv{k}]")
            cur = f"pv{k}"
        return cur

    def pack_report(self, out, preset, cut):
        """Called by encode() once a film is written: what each pack layer did, read back from the encoded film
        against the joined film. The darkest 1% under it on up to 24 of its frames; for a transition every frame
        from 4 before its cut to 4 after: which frame it changed most (where its peak really is, not where it was
        planned), how much of the picture it changed there, and whether the first frame after the cut changed at
        all. A peak off the cut, a transition nobody will see and a frame over packs.flash_cover are warned about."""
        layers = [L for L in getattr(self, "pack_layers", []) if L["strength"] > 0]
        if not layers or preset != "master":
            return
        conf, fps = self.pack_conf(), self.fpsf
        try:
            r = sp_run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of",
                        "csv=p=0", out], capture_output=True, text=True)
            ow, oh = [int(x) for x in r.stdout.strip().split("\n")[0].split(",")[:2]]
            if abs(ow * self.h - oh * self.w) > 0.02 * oh * self.w:      # another shape (a reel cut from it): not comparable
                return
            want = {}
            for j, L in enumerate(layers):
                k = min(L["nf"], 24)
                ns = sorted({L["f0"] + int(round(i * (L["nf"] - 1) / max(k - 1, 1))) for i in range(k)})
                if L["kind"] == "trans":
                    ns = sorted(set(ns) | {n for n in range(L["cut"] - 4, L["cut"] + 5) if 0 <= n < self.nframes})
                if L["spans"]:
                    ns = [n for n in ns if any(a <= n < b for a, b in L["spans"])]
                want[j] = ns
            allf = sorted({n for v in want.values() for n in v})
            a, b = self.pack_luma(self.cut_in(cut), allf), self.pack_luma(["-i", out], allf)
            self.pack_measured = []
            for j, L in enumerate(layers):
                inside = [n for n in want[j] if n in a and n in b and L["f0"] <= n < L["f0"] + L["nf"]]
                d = [(float(np.percentile(b[n], 1)), float(np.percentile(a[n], 1)), float(b[n].mean() - a[n].mean())) for n in inside]
                if not d:
                    continue
                med = float(np.median([x - y for x, y, _ in d]))
                worst, was = max(((x, y) for x, y, _ in d), key=lambda v: v[0] - v[1])      # the frame where it rose most
                row = {"kind": L["kind"], "name": L["name"], "blend": L["blend"], "strength": L["strength"], "frames": len(d),
                       "p1_lift_median": round(med, 2), "p1_worst": round(worst, 1), "p1_worst_before": round(was, 1), "mean_shift": round(float(np.mean([z for _, _, z in d])), 2)}
                extra = ""
                if L["kind"] == "trans" and L["cut"] in a and L["cut"] in b:
                    c_ = L["cut"]
                    near = [n for n in range(c_ - 4, c_ + 5) if n in a and n in b]
                    ch = {n: float(np.abs(b[n] - a[n]).mean()) for n in near}
                    pkf = max(near, key=lambda n: ch[n])
                    if ch[c_] >= ch[pkf] - max(1.0, 0.03 * ch[pkf]):      # a plate frame held over two film frames: still on the cut
                        pkf = c_
                    share = float((np.abs(b[c_] - a[c_]) > 8).mean())
                    row.update(peak_mean=round(float(b[c_].mean()), 1), peak_mean_before=round(float(a[c_].mean()), 1),
                               peak_frame=pkf, cut_frame=c_, peak_offset=pkf - c_, cut_change=round(ch[c_], 1), cut_share=round(share, 3))
                    extra = (f"; measured: it changes the picture most on frame {pkf} "
                             + ("= the first frame after the cut" if pkf == c_ else
                                f"({abs(pkf - c_)} frame(s) {'BEFORE' if pkf < c_ else 'after'} the cut at frame {c_})")
                             + f"; the first frame after the cut changes by {ch[c_]:.0f} levels on average ({share * 100:.0f}% of its "
                             f"pixels by more than 8), reading {row['peak_mean']:.0f} mean against {row['peak_mean_before']:.0f} without it")
                    # where it peaks: a tie within a level of the cut frame is still "on the cut" (a held plate frame)
                    if pkf != c_ and ch[pkf] > ch[c_] + 1.0 and ch[pkf] >= 4:
                        warn(f"pack transition {L['name']}: measured in the encoded film it is strongest on frame {pkf}, "
                             f"{abs(pkf - c_)} frame(s) {'before' if pkf < c_ else 'after'} the cut (frame {c_}): {ch[pkf]:.0f} levels "
                             f"of change there against {ch[c_]:.0f} on the first frame after the cut. "
                             + ("The plate's measured peak is not its visual peak: give \"peak\" (seconds into the file)" if pkf > c_ else
                                "Its light lands on the outgoing shot: give \"peak\" (seconds into the file) a frame or two earlier, "
                                "or take another member"))
                    if max(ch.values()) < 8 and max(float((np.abs(b[n] - a[n]) > 8).mean()) for n in near) < 0.10:
                        warn(f"pack transition {L['name']}: at its strongest it changes the picture by {max(ch.values()):.1f} levels on "
                             f"average and under 10% of its pixels: nobody will see it, the cut will read as a hard cut, and "
                             "rules_check still counts it as the film's one transition. Take a stronger member or drop the key")
                    elif ch[c_] < 1.0:
                        warn(f"pack transition {L['name']}: the first frame after the cut is unchanged ({ch[c_]:.1f} levels): nothing "
                             "of the plate is on the cut itself, so the cut reads as a hard cut with a layer beside it")
                big = [n for n in inside if L["blend"] == "screen" and float((b[n] - a[n] > 40).mean()) > conf["flash_cover"]]
                row["flash_frames"] = len(big)
                if big and L["kind"] == "trans":
                    off = [n for n in big if abs(n - L["cut"]) > 2]
                    if off:
                        warn(f"pack transition {L['name']}: {len(off)} frame(s) more than 2 frames from the cut light over "
                             f"{conf['flash_cover'] * 100:.0f}% of the picture (first at {off[0] / fps:.2f}s): a second flash beside "
                             "the cut. Rule 3 allows one flash a film")
                self.pack_measured.append(row)
                self.enc_notes.add(
                    f"pack {L['kind']} {L['name']} ({L['blend']}, strength {L['strength']:g}): darkest 1% {med:+.1f} levels on the "
                    f"median frame and {was:.0f} -> {worst:.0f} of 255 where it rose most ({len(d)} frames read, every pack layer "
                    f"on them counted); mean brightness {row['mean_shift']:+.1f}"
                    + (f"; {len(big)} of the frames read light over {conf['flash_cover'] * 100:.0f}% of the picture: a flash" if big else "")
                    + extra + ". Read on frames, not seen in motion")
        except (OSError, ValueError, IndexError, EDLError):
            pass

    # ---- grain (motion and look). One plate over the joined film instead of per-pixel noise on every clip.
    GRAIN = {"scale": 2 / 3, "blur": 1.0, "plate": 16, "amp_per_grain": 0.163, "std_per_grain": 0.3375, "fine_per_grain": 0.625}

    def grain_conf(self, preset=None):
        """The plate's numbers: style.json grade.grain_plate over the defaults. scale = plate size as a share of the
        film's (coarser grain is what an encoder keeps), blur = gaussian sigma on the plate in its own pixels,
        preset_gain = amplitude per delivery preset (instagram lower: the app re-encodes and fine texture costs
        bits there). amp_per_grain is set so a grain value puts in what per-pixel noise of that value did
        (grain 4 = 1.35 levels of 255). Measured on one second of 1080p50 club footage through the master encode,
        as the share of the grain that went in that is found again in the encoded frames: per-pixel noise 6%
        (8.5 Mbit/s), this plate 40% (17 Mbit/s; the clean picture 7.5). A plate at half size and the same blur
        keeps 51% at 18 Mbit/s and looks coarser. None of it was looked at in motion."""
        g = dict(self.GRAIN, **{k: v for k, v in (STYLE.get("grade", {}).get("grain_plate") or {}).items() if k != "note"})
        g["gain"] = float((g.get("preset_gain") or {}).get(preset, 1.0)) if preset else 1.0
        return g

    def grain_plan(self):
        """[(first frame, frames, grain value)] over the film: each clip's look decides (scaled down with the look on
        an already graded source, in full on a photo); a split or grid takes its strongest cell; black, bars and
        the sign-off card have none. Neighbours with the same value are one span."""
        if getattr(self, "_grain_plan", None) is not None:
            return self._grain_plan
        look0, spans = self.edl.get("look", "club"), []
        for it in self.items:
            c, v = it["c"], 0.0
            try:
                if it["kind"] == "clip":
                    v = float((self.look_for(c, c.get("look") or look0) or {}).get("grain") or 0)
                elif it["kind"] in ("split", "grid"):
                    v = max(float((self.look_for(s, s.get("look") or c.get("look") or look0) or {}).get("grain") or 0)
                            for s in c[it["kind"]])
            except (EDLError, KeyError, TypeError, ValueError):
                v = 0.0
            v = round(min(v, 6.0), 2) if v >= 0.5 else 0.0
            if spans and spans[-1][2] == v:
                spans[-1][1] += it["nf"]
            else:
                spans.append([it["f0"], it["nf"], v])
        self._grain_plan = [tuple(x) for x in spans]
        return self._grain_plan

    def grain_fragment(self, w, h, src, dst, spans, gain=1.0, conf=None):
        """Filter-graph lines that put the grain on stream [src] and name the result [dst]. The plate is luma noise,
        new on every frame, made at `scale` of the frame, softened and scaled up, scaled to the grain value and added about
        mid-grey (blend grainmerge): chroma is untouched. spans = [(first frame, frames, grain)]."""
        g = conf or self.grain_conf()
        vals = sorted({v for _, _, v in spans if v > 0})
        if not vals:
            return []
        pw, ph = max(int(w * g["scale"] / 2) * 2, 16), max(int(h * g["scale"] / 2) * 2, 16)
        blur = f",gblur=sigma={float(g['blur']):.2f}:planes=1" if float(g["blur"]) > 0 else ""
        # the carrier is mid-grey (grainmerge adds B - 128; 129 because ffmpeg's noise sits 0.6 under its carrier):
        # a plate a few levels off would darken the whole film
        out = [f"color=c=gray:s={pw}x{ph}:r={self.fps_s},format=yuv420p,lutyuv=y=129:u=128:v=128,noise=c0s={int(g['plate'])}:c0f=t+u{blur},"
               f"scale={w}:{h}:flags=bicubic" + (f",split={len(vals)}" if len(vals) > 1 else "")
               + "".join(f"[gp{k}]" for k in range(len(vals)))]
        whole = len(vals) == 1 and all(v > 0 for _, _, v in spans)
        cur = src
        for k, v in enumerate(vals):
            en = "" if whole else ":enable='" + "+".join(f"between(n,{a},{a + n - 1})" for a, n, v_ in spans if v_ == v) + "'"
            nxt = dst if k == len(vals) - 1 else f"gq{k}"
            # the amplitude is set on the plate (rounded, so a weak grain is not cut off at one side), then added whole
            amp = v * gain * float(g["amp_per_grain"])
            out.append(f"[gp{k}]lutyuv=y='clip(128.5+(val-128.4)*{amp:.4f},0,255)'[gs{k}];"
                       f"[{cur}][gs{k}]blend=c0_mode=grainmerge:c1_mode=normal:c2_mode=normal:shortest=1{en}[{nxt}]")
            cur = nxt
        return out

    def grain_over(self, fc, cur, preset, cut):
        """Called by encode(): append the grain to the graph and return the new stream label. Also tells the encoder
        choice (grain_level) what the film will carry, since the joined picture it measures has no grain yet."""
        cur = self.letterbox_over(fc, self.pack_over(fc, self.grain_only(fc, cur, preset, cut), preset, cut))
        return cur

    def letterbox_bar(self):
        """Height in pixels of one letterbox bar, 0 when none is drawn (said once, at --check too): the frame is
        already that wide, or it is taller than wide (a reel), where 2.39:1 bars would leave a thin strip."""
        lb = self.edl.get("letterbox")
        if not lb:
            return 0
        W, H = self.w, self.h
        bh = int(round((H - W / float(lb["ratio"])) / 2 / 2)) * 2
        if W < H:
            warn(f"letterbox: the film is {W}x{H}, taller than wide: bars for {lb['ratio']}:1 would leave a strip {max(H - 2 * bh, 0)} px "
                 f"high in a {H} px frame. No bars are drawn; take \"letterbox\" out of a reel")
            return 0
        if bh < 2:
            warn(f"letterbox: the film is {W}x{H}, already as wide as {lb['ratio']}:1; no bars are drawn")
            return 0
        return bh

    def inset_rect(self, c, tw, th):
        """(picture width, height, border, centre x, centre y) in pixels of a clip's "inset" in a tw x th frame. A
        default position is kept inside the letterbox bars; a position the edit list gives is only warned about."""
        io = c["inset"]
        own = io.get("src", "self") == "self"
        sc = float(io.get("scale", 0.62 if own else 0.38))
        iw, ih = max(int(tw * sc / 2) * 2, 16), max(int(th * sc / 2) * 2, 16)
        bd = int(round(float(io.get("border", 4)) * min(tw, th) / 1080 / 2)) * 2
        at = io.get("at") or ([0.5, 0.5] if own else [0.74, 0.70])
        cx = min(max(at[0] * tw, iw / 2 + bd + tw * 0.025), tw - iw / 2 - bd - tw * 0.025)
        cy = min(max(at[1] * th, ih / 2 + bd + th * 0.025), th - ih / 2 - bd - th * 0.025)
        bar = self.letterbox_bar() * th / self.h if (tw, th) == (self.w, self.h) or tw * self.h == th * self.w else 0
        lb = self.edl.get("letterbox") or {}
        if bar and lb.get("open_at") is None:
            lo, hi = bar + ih / 2 + bd + th * 0.015, th - bar - ih / 2 - bd - th * 0.015
            if not lo <= cy <= hi:
                if io.get("at") and lo <= hi:
                    warn(f"inset: the inset at {json.dumps(io['at'])} runs under the letterbox bar ({bar:.0f} px): its border is cut "
                         "off there. Move it with \"at\", or leave \"at\" out and it is placed inside the bars")
                elif lo <= hi:
                    cy = min(max(cy, lo), hi)
                else:
                    warn(f"inset: at scale {sc:g} the inset is taller than the picture between the letterbox bars: its top and "
                         "bottom are cut off. Make it smaller with \"scale\"")
        return iw, ih, bd, cx, cy

    def letterbox_over(self, fc, cur):
        """"letterbox": black bars that make the frame `ratio` wide, over the whole film and under the titles. With
        "open_at" the bars slide away from that second on (over "open_s", 0.4 s): the picture opens up, once."""
        lb = self.edl.get("letterbox")
        if not lb:
            return cur
        W, H = self.w, self.h
        bh = self.letterbox_bar()
        if not bh:
            return cur
        if lb.get("open_at") is None:
            fc.append(f"[{cur}]drawbox=x=0:y=0:w=iw:h={bh}:c=black:t=fill,drawbox=x=0:y=ih-{bh}:w=iw:h={bh}:c=black:t=fill[vlb]")
            return "vlb"
        t0, d = float(lb["open_at"]), max(float(lb.get("open_s", 0.4)), 1 / self.fpsf)
        q = f"clip((t-{t0:.4f})/{d:.4f},0,1)"
        q = f"({q}*{q}*(3-2*{q}))"
        fc.append(f"color=black:s={W}x{bh}:r={self.fps_s},format=yuv420p,split[lbt][lbb]")
        fc.append(f"[{cur}][lbt]overlay=x=0:y='-{bh}*{q}':eval=frame:shortest=1[vlt]")
        fc.append(f"[vlt][lbb]overlay=x=0:y='{H - bh}+{bh}*{q}':eval=frame:shortest=1[vlb]")
        return "vlb"

    def grain_only(self, fc, cur, preset, cut):
        if any(L["kind"] == "grain" and L["strength"] > 0 for L in getattr(self, "pack_layers", [])):
            return cur                                     # a pack grain plate is the film's grain: not both
        conf = self.grain_conf(preset)
        spans = self.grain_plan()
        lines = self.grain_fragment(self.w, self.h, cur, "vg", spans, conf["gain"], conf) if conf["gain"] > 0 else []
        if not lines:
            return cur
        on = sum(n for _, n, v in spans if v > 0)
        mean = sum(n * v for _, n, v in spans) / max(on, 1) * conf["gain"]
        self._grain_in = {"std": mean * conf["std_per_grain"], "mean": mean, "share": on / max(self.nframes, 1), "preset": preset}
        if on * 2 >= self.nframes:                          # what the old per-clip grain measured on the joined picture
            self._grain = max(self.grain_level(cut), mean * conf["fine_per_grain"])
        fc += lines
        return "vg"

    def grain_report(self, out, preset, cut):
        """Called by encode() once a film is written: how much of the grain is left in it, and whether the frame
        sizes cycle (grain that pulses). The plate is made again for up to 4 early frames, and the share of it
        found in (encoded film - joined picture) is the survival: a projection, so coding error, titles and the
        footage's own noise do not count as grain."""
        gi = getattr(self, "_grain_in", None)
        if not gi or gi.get("preset") != preset or gi["std"] <= 0:
            return
        try:
            conf = self.grain_conf(preset)
            spans = self.grain_plan()
            on = [n for a, k, v in spans if v > 0 for n in range(a + 1, min(a + k, 200))]
            frames = sorted({on[int(len(on) * q)] for q in (0.1, 0.4, 0.7, 0.95)}) if len(on) >= 8 else []
            r = sp_run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of",
                        "csv=p=0", out], capture_output=True, text=True)
            ow, oh = (int(x) for x in r.stdout.strip().split("\n")[0].split(",")[:2])
            scaled = (ow, oh) != (self.w, self.h)
            sel = "+".join(f"eq(n,{n})" for n in frames)
            sc = f",scale={ow}:{oh}:flags=lanczos+accurate_rnd" if scaled else ""
            tail = ["-fps_mode", "passthrough", "-frames:v", str(len(frames)), "-f", "rawvideo", "-"]
            rd = lambda args: np.frombuffer(sp_run(["ffmpeg", "-v", "error", "-nostdin"] + args + tail, capture_output=True).stdout, np.uint8)
            if frames:
                a = rd(["-i", out, "-vf", f"select='{sel}',format=gray"])
                b = rd(self.cut_in(cut) + ["-vf", f"select='{sel}'{sc},format=gray"])
                fcg = [f"color=c=gray:s={self.w}x{self.h}:r={self.fps_s},format=yuv420p[g0]"] + \
                    self.grain_fragment(self.w, self.h, "g0", "g1", spans, conf["gain"], conf) + [f"[g1]select='{sel}'{sc},format=gray[v]"]
                n = rd(["-filter_complex", ";".join(fcg), "-map", "[v]"])
                k = min(len(a), len(b), len(n)) // (ow * oh)
            else:
                k = 0
            if k:
                a, b, n = (x[:k * ow * oh].reshape(k, oh, ow).astype(np.float32) for x in (a, b, n))
                n -= n.mean()                               # the grey carrier it was put on
                ok = (b > 40) & (b < 190)
                if ok.sum() > 2000 and float((n[ok] ** 2).sum()) > 0:
                    put = float(n[ok].std())
                    left = float(((a - b)[ok] * n[ok]).sum() / (n[ok] ** 2).sum())
                    self.grain_left = getattr(self, "grain_left", {})
                    shift = float((a - b).mean())           # whole frame: grain cannot go under black, so a dark film lifts
                    dark = float((b < 24).mean())
                    self.grain_left[preset] = {"put": round(put, 3), "left": round(left, 3), "shift": round(shift, 2)}
                    self.enc_notes.add(
                        f"{preset}: grain: {put:.2f} code levels went on, {max(left, 0) * 100:.0f}% of it is in the encoded "
                        f"film ({max(left, 0) * put:.2f} levels; measured on {k} frames by matching the plate"
                        + (", film scaled down for this preset" if scaled else "")
                        + f"). Mean brightness {shift:+.2f} levels against the picture without grain"
                        + (f" ({dark * 100:.0f}% of the picture is under 24, where grain can only add)" if abs(shift) >= 0.25 else "")
                        + ". Not seen in motion: look at a 1:1 crop before delivery")
            r = sp_run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=size,flags", "-of",
                        "csv=p=0", out], capture_output=True, text=True)
            sz = np.array([float(x.split(",")[0]) for x in r.stdout.split("\n") if x and "K" not in x.split(",")[1]][:3000])
            if len(sz) >= 60:
                d = sz - np.convolve(sz, np.ones(9) / 9, "same")
                d = d[8:-8]
                best = max(((float(np.corrcoef(d[:-lag], d[lag:])[0, 1]), lag) for lag in (2, 3, 4)), default=(0, 0))
                if best[0] > 0.5:
                    warn(f"encode: {preset}: frame sizes cycle every {best[1]} frames (correlation {best[0]:.2f}): the grain "
                         "pulses at that rate. Lower grade.grain_plate.preset_gain for this preset in style.json, or raise "
                         "its crf (not the rate cap)")
        except (OSError, ValueError, IndexError, EDLError):
            pass

    def grain_level(self, cut):
        """Grain of the finished picture in code levels: fine detail (luma minus its 3x3 mean) on the flattest
        fifth of 8 frames spread over the film. A grainy film is encoded with the preset's "x264_grain" options
        (see delivery.encode_notes in style.json: what suits heavy grain does not suit a clean picture)."""
        if getattr(self, "_grain", None) is not None:
            return self._grain
        w = min(self.w, 960) // 2 * 2
        h = int(round(self.h * w / self.w / 2)) * 2 if w != self.w else self.h
        step = max(self.nframes // 8, 1)
        r = sp_run(["ffmpeg", "-v", "error", "-nostdin"] + self.cut_in(cut) + ["-vf", f"select='not(mod(n-{step // 2},{step}))',crop={w}:{h},format=gray",
                            "-fps_mode", "passthrough", "-frames:v", "8", "-f", "rawvideo", "-"], capture_output=True)
        vals = []
        if r.returncode == 0 and len(r.stdout) >= w * h:
            fr = np.frombuffer(r.stdout[:len(r.stdout) // (w * h) * w * h], np.uint8).reshape(-1, h, w).astype(np.float32)
            b = 32
            for y in fr:
                c = y[1:-1, 1:-1]
                m = sum(y[1 + dy:h - 1 + dy, 1 + dx:w - 1 + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1)) / 9
                hp = c - m
                hb, wb = hp.shape[0] // b, hp.shape[1] // b
                sd = hp[:hb * b, :wb * b].reshape(hb, b, wb, b).std((1, 3))
                mu = c[:hb * b, :wb * b].reshape(hb, b, wb, b).mean((1, 3))
                ok = (mu > 30) & (mu < 200)                 # not crushed, not clipped: grain shows there
                if ok.sum() >= 8:
                    v_ = sd[ok]
                    vals.append(float(v_[v_ <= np.percentile(v_, 20)].mean()))
        self._grain = float(np.median(vals)) if vals else 0.0
        return self._grain

    def cut_frames(self):
        """The frame numbers where the picture changes at once: every hard cut, and each jump of a photo's punch."""
        out = set()
        for it in self.items:
            c = it["c"]
            if it["f0"] > 0 and not (it["kind"] == "clip" and c.get("trans")):
                out.add(int(it["f0"]))
            if it["kind"] == "clip" and not it.get("burst") and probe(c["src"]).get("still"):
                try:
                    g_ = self.still_geo(c, self.w, self.h, nf=it["nf"])
                    out.update(int(it["f0"] + sg_[0]) for sg_ in g_["segs"][1:])
                except (EDLError, KeyError, ValueError):
                    pass
        return sorted(n for n in out if 0 < n < self.nframes)

    # ------------------------------------------------------------ levels of the finished file
    def out_box(self, c, box, frac=0.5, nf=None, tw=None, th=None, cell=False):
        """A box given as 0..1 of the source frame -> 0..1 of the film frame, or of a tw x th split/grid cell
        (None when the fit bends the picture or the box is out of frame)."""
        p = probe(c["src"])
        W_, H_ = tw or self.w, th or self.h
        if p.get("still"):
            g_ = self.still_geo(c, W_, H_, cell=cell, nf=nf)
            i = int(round(frac * (g_["n"] - 1)))
            wx0, wy0, wx1, wy1 = self.still_box(g_, i, stage=True)
            x0, y0, x1, y1 = box
            o = [(x0 * p["w"] + g_["ox"] - wx0) / (wx1 - wx0), (y0 * p["h"] + g_["oy"] - wy0) / (wy1 - wy0),
                 (x1 * p["w"] + g_["ox"] - wx0) / (wx1 - wx0), (y1 * p["h"] + g_["oy"] - wy0) / (wy1 - wy0)]
            o = [min(max(v, 0.0), 1.0) for v in o]
            return o if o[2] - o[0] > 0.01 and o[3] - o[1] > 0.01 else None
        fit = c.get("fit", "cover")
        if fit in ("fisheye", "fisheye-full"):
            return None
        k = (min if fit == "pillar" else max)(W_ / p["w"], H_ / p["h"])
        sw, sh = p["w"] * k, p["h"] * k
        fx_, fy_ = self.focus_of(c, W_, H_, cell=cell) if fit == "cover" else (0.5, 0.5)
        ox, oy = (sw - W_) * fx_, (sh - H_) * fy_
        x0, y0, x1, y1 = box
        o = [(x0 * sw - ox) / W_, (y0 * sh - oy) / H_, (x1 * sw - ox) / W_, (y1 * sh - oy) / H_]
        o = [min(max(v, 0.0), 1.0) for v in o]
        return o if o[2] - o[0] > 0.01 and o[3] - o[1] > 0.01 else None

    def cells_of(self, c, kind):
        """(cell width, cell height, [(x, y), ...]) of a split or grid in the film frame."""
        W, H, subs = self.w, self.h, c[kind]
        if kind == "grid":
            cw, ch = W // 2, H // 2
            return cw, ch, [(0, 0), (cw, 0), (0, ch), (cw, ch)]
        if c.get("bleed"):                                 # panels fill the frame, hairline gutters between
            n, g = len(subs), max(2, int(round(min(W, H) / 360 / 2)) * 2)
            if W >= H:
                cw, ch = int((W - g * (n - 1)) / n / 2) * 2, H        # first panel at 0, last ends at W; gutters take the slack
                return cw, ch, [(int(round(k * (W - cw) / max(n - 1, 1))), 0) for k in range(n)]
            cw, ch = W, int((H - g * (n - 1)) / n / 2) * 2
            return cw, ch, [(0, int(round(k * (H - ch) / max(n - 1, 1)))) for k in range(n)]
        if W >= H:                                         # vertical panels side by side
            ch = int(H * 0.89 / 2) * 2
            cw = min(int(ch * 9 / 16 / 2) * 2, int(W * 0.94 / len(subs) / 2) * 2)
            gap = (W - cw * len(subs)) / (len(subs) + 1)
            return cw, ch, [(int(gap + k * (cw + gap)), (H - ch) // 2) for k in range(len(subs))]
        cw = int(W * 0.94 / 2) * 2                          # 9:16 film: wide panels stacked
        ch = min(int(cw * 9 / 16 / 2) * 2, int(H * 0.72 / len(subs) / 2) * 2)
        gap = (H * 0.76 - ch * len(subs)) / (len(subs) + 1)
        return cw, ch, [((W - cw) // 2, int(H * 0.12 + gap + k * (ch + gap))) for k in range(len(subs))]

    def cell_clip(self, c, s, nf):
        """A split or grid entry as the clip that is rendered for it."""
        s = dict(s)
        s["out"] = min(s["in"] + nf / self.fpsf * float(s.get("speed", 1)), probe(s["src"])["vdur"])
        if probe(s["src"]).get("still"):
            s.setdefault("fit", "cover")
        return s

    def focus_of(self, c, tw, th, cell=False):
        """Crop centre (0..1, 0..1) of a video clip that is cropped to fill tw x th: "focus" / "focus_y" when given;
        in a split or grid cell otherwise the middle of the clip's faces (its "face" box followed through the
        clip, plus "faces"), so a panel does not cut the person it shows; else the middle of the frame."""
        fx, fy = c.get("focus"), c.get("focus_y")
        if fx == "track":                                  # the still centre of a followed crop: the middle of the face's path
            fx, cell = None, True
        if cell and (fx is None or fy is None) and not probe(c["src"]).get("still"):
            bx = [b_ for f_ in self.clip_faces(c) if f_["role"] != "found"
                  for b_ in (f_["track"]["box"] if f_.get("track") else [f_["box"]])]
            if bx:
                p = probe(c["src"])
                k = max(tw / p["w"], th / p["h"])
                sw, sh = p["w"] * k, p["h"] * k
                cx, cy = (min(b_[0] for b_ in bx) + max(b_[2] for b_ in bx)) / 2, (min(b_[1] for b_ in bx) + max(b_[3] for b_ in bx)) / 2
                if fx is None and sw > tw + 1:
                    fx = min(max((cx * sw - tw / 2) / (sw - tw), 0.0), 1.0)
                if fy is None and sh > th + 1:
                    fy = min(max((cy * sh - th / 2) / (sh - th), 0.0), 1.0)
        return float(0.5 if fx is None else fx), float(0.5 if fy is None else fy)

    def check_cells(self):
        """Split and grid panels are narrow: say where a panel cannot hold its photo's faces, and what would."""
        for it in self.items:
            if it["kind"] not in ("split", "grid"):
                continue
            c, kind = it["c"], it["kind"]
            cw, ch, _ = self.cells_of(c, kind)
            for k, s in enumerate(c[kind]):
                w_ = f"clips[{it['idx']}].{kind}[{k}]"
                s = self.cell_clip(c, s, it["nf"])
                p = probe(s["src"])
                name = os.path.basename(s["src"])
                if not p.get("still"):
                    fs = [f_ for f_ in self.clip_faces(s) if f_["role"] != "found"]
                    for f_ in fs:
                        o = self.out_box(s, f_["box"], tw=cw, th=ch, cell=True)
                        k_ = max(cw / p["w"], ch / p["h"])
                        full = (f_["box"][2] - f_["box"][0]) * p["w"] * k_ / cw * (f_["box"][3] - f_["box"][1]) * p["h"] * k_ / ch
                        if o is None or (o[2] - o[0]) * (o[3] - o[1]) < 0.9 * full:
                            warn(f"{kind}: {w_} {name}: the panel cuts the clip's face box. " + (
                                "Its \"focus\" puts the face at the edge: remove it and the panel centres on the face"
                                if "focus" in s or "focus_y" in s else "The face is wider than the panel: use fewer panels or a wider shot"))
                    continue
                cf_ = self.still_geo(s, cw, ch, cell=True, nf=it["nf"]).get("cellfit")
                if not cf_ or (cf_["whole"] == cf_["n"] and not cf_["cut"]):
                    continue
                msg = (f"{kind}: {w_} {name}: {cf_['n']} face(s) span {cf_['span'] * 100:.0f}% of the photo's "
                       f"{'width' if cf_['axis'] == 'x' else 'height'} and the panel shows {cf_['show'] * 100:.0f}%: "
                       f"{cf_['whole']} kept whole, {cf_['cut']} cut at the panel edge, {cf_['n'] - cf_['whole'] - cf_['cut']} left out.")
                if cf_.get("focus_better") is not None:
                    msg += (f" The clip's \"focus\" does this: without it the panel keeps {cf_['focus_better'][0]} whole and cuts "
                            f"{cf_['focus_better'][1]} (that is \"focus\": {cf_['focus_better'][2]:.2f}).")
                n = len(c[kind])
                if kind == "split" and n > 2:
                    alt = dict(c, split=c["split"][:n - 1])
                    cw2, ch2, _ = self.cells_of(alt, "split")
                    show2 = min(1.0, (cw2 / ch2) / (p["w"] / p["h"])) if cf_["axis"] == "x" else min(1.0, (ch2 / cw2) / (p["h"] / p["w"]))
                    msg += (f" With {n - 1} panels each shows {show2 * 100:.0f}%" + (": all its faces would fit." if show2 >= cf_["span"] else ", still too little.")
                            + " Or swap this panel for a photo of one person")
                else:
                    msg += " Swap this panel for a photo whose faces sit closer together, or show the photo full frame"
                msg += (". The faces counted (shares of the photo; the detector can take a poster or a hand for a face: "
                        "look): " + ", ".join(json.dumps(b) for b in cf_.get("boxes", [])[:6]))
                warn(msg)

    def views(self):
        """Every picture the levels check reads: one per clip of 0.3 s or more, one per burst entry, one per split
        or grid cell. {"n" film frame, "label", "idx", "c" clip, "rect" (x, y, w, h) of a cell or None, "f0", "nf"}."""
        out, bj, fps = [], {}, self.fpsf
        look0 = self.edl.get("look", "club")
        for it in self.items:
            c = it["c"]
            if it["kind"] == "clip" and it.get("burst"):
                j = bj[it["idx"]] = bj.get(it["idx"], -1) + 1
                out.append({"n": it["f0"] + it["nf"] // 2, "label": f"clips[{it['idx']}].burst[{j}]", "idx": it["idx"], "c": c,
                            "part": f"b{j}", "rect": None, "f0": it["f0"], "nf": it["nf"], "look": c.get("look") or look0, "scan": True})
            elif it["kind"] == "clip" and it["nf"] / fps >= 0.3:
                # past a flash / transition at the head, before a freeze-flash at the tail
                n = it["f0"] + min(max(int(it["nf"] * 0.5), int(0.2 * fps)), it["nf"] - 1)
                bent = c.get("fit") in ("pillar", "fisheye") or (probe(c["src"]).get("still") and
                                                                 self.still_geo(c, self.w, self.h, nf=it["nf"])["fit"] != "cover")
                out.append({"n": n, "label": f"clips[{it['idx']}]", "idx": it["idx"], "c": c, "part": None, "rect": None,
                            "f0": it["f0"], "nf": it["nf"], "look": c.get("look") or look0, "scan": not bent})
            elif it["kind"] in ("split", "grid"):
                kind = it["kind"]
                cw, ch, cells = self.cells_of(c, kind)
                st = float(c.get("stagger", 0))
                n = it["f0"] + min(it["nf"] - 1, max(it["nf"] // 2, int(st * (len(c[kind]) - 1) * fps) + 1))
                for k, s in enumerate(c[kind]):
                    s = self.cell_clip(c, s, it["nf"])
                    out.append({"n": n, "label": f"clips[{it['idx']}].{kind}[{k}]", "idx": it["idx"], "c": s, "part": f"{kind[0]}{k}",
                                "rect": (cells[k][0], cells[k][1], cw, ch), "f0": it["f0"], "nf": it["nf"],
                                "look": s.get("look") or c.get("look") or look0,
                                "scan": kind == "grid" or bool(c.get("bleed"))})
        return out

    def levels(self, film, quiet=False):
        """Read the encoded film back. For every clip of 0.3 s or more, every burst entry and every split or grid
        cell: the darkest 1% and brightest 1% of full-range luma (0-255) and the median luma of every face in it:
        the clip's "face" box (followed through a video clip), the boxes in "faces", and faces the detector finds
        in the source, which is how a clip marked "face": false still gets its people read. Warns where rules.md
        rule 4 is missed: blacks above 20 (milky), highlights above 250, a face under grade.face_floor (dim),
        under 40 (too dark) or within 8 levels of the frame's black (a silhouette). Also scans each of those
        frames at full size for black bars and wedges at the edges and corners (picture.edge_scan)."""
        vs = self.views()
        if not vs:
            return []
        G = STYLE["grade"]
        floor = float(G.get("face_floor", 40))
        ns = sorted({v["n"] for v in vs})
        sw = 480
        sh = int(round(sw * self.h / self.w / 2)) * 2
        sel = "+".join(f"eq(n,{n})" for n in ns)
        fin = self.cut_in(film)
        raw = ff_raw(fin + ["-an", "-vf", f"select='{sel}',scale={sw}:{sh}:flags=area:in_range=tv:out_range=pc,"
                     "format=gray", "-vsync", "0", "-f", "rawvideo", "-"],
                     "reading levels of " + (os.path.basename(film) if isinstance(film, str) else "the cut"))
        k = len(raw) // (sw * sh)
        fr = dict(zip(ns, np.frombuffer(raw[:k * sw * sh], np.uint8).reshape(k, sh, sw).astype(np.float32)))
        # the same frames at the film's own size, for the edges
        edges = {}
        scan = sorted({v["n"] for v in vs if v["scan"]})
        fw, fh = self.w // (2 if self.draft else 1) // 2 * 2, self.h // (2 if self.draft else 1) // 2 * 2
        if isinstance(film, str):
            try:
                pr = probe(film)
                fw, fh = pr["w"], pr["h"]
            except EDLError:
                pass
        else:                                              # the parts themselves: they are the film's size
            fw, fh = self.w, self.h
        if scan and not quiet:
            p_ = subprocess.Popen(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error"] + fin + ["-an", "-vf",
                                   "select='" + "+".join(f"eq(n,{n})" for n in scan) + "',scale=in_range=tv:out_range=pc,format=gray",
                                   "-vsync", "0", "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  start_new_session=True)
            with _LIVE_LOCK:
                _LIVE.add(p_)
            try:
                for n in scan:
                    buf = p_.stdout.read(fw * fh)
                    if len(buf) < fw * fh:
                        break
                    found = pic.edge_scan(np.frombuffer(buf, np.uint8).reshape(fh, fw))
                    if found:
                        edges[n] = found
            finally:
                p_.stdout.close()
                _kill(p_) if p_.poll() is None and _STOP else None
                p_.wait()
                with _LIVE_LOCK:
                    _LIVE.discard(p_)
        rows, said = [], set()
        for v in vs:
            y, c, n = fr.get(v["n"]), v["c"], v["n"]
            if y is None:
                continue
            tw = th = None
            if v["rect"]:
                x_, y_, tw, th = v["rect"]
                y = y[int(y_ * sh / self.h):max(int((y_ + th) * sh / self.h), int(y_ * sh / self.h) + 2),
                      int(x_ * sw / self.w):max(int((x_ + tw) * sw / self.w), int(x_ * sw / self.w) + 2)]
            look = v["look"]
            p1, p99 = float(np.percentile(y, 1)), float(np.percentile(y, 99))
            frac = (n - v["f0"]) / max(v["nf"] - 1, 1)
            still = bool(probe(c["src"]).get("still"))
            # the source moment this film frame shows: through the ramp or reverse too (a ramped clip used to be
            # read with its faces where they stood at the in point, so a lit face was measured on the wall)
            t_src = c["in"] if still or "out" not in c else self.src_time(c, (n - v["f0"]) / self.fpsf)
            faces = []
            for f_ in self.clip_faces(c):
                if f_["role"] == "found" and c.get("faces") is False:
                    continue
                box = self.out_box(c, self.face_at(f_, t_src), frac, v["nf"], tw=tw, th=th, cell=bool(v["rect"]))
                if box and isinstance(c.get("inset"), dict) and not v["rect"]:
                    # the clip's people are where the inset puts them: inside it when the inset is the clip itself
                    # (the frame behind is a blurred copy), and not readable at all where another clip's inset covers them
                    iw, ih, _, cx, cy = self.inset_rect(c, self.w, self.h)
                    rx0, ry0, rw, rh = (cx - iw / 2) / self.w, (cy - ih / 2) / self.h, iw / self.w, ih / self.h
                    if c["inset"].get("src", "self") == "self":
                        if any(k_ in c["inset"] for k_ in ("in", "speed", "focus", "focus_y", "fit")):
                            continue                       # another moment or framing of the clip: the box says nothing
                        box = [rx0 + box[0] * rw, ry0 + box[1] * rh, rx0 + box[2] * rw, ry0 + box[3] * rh]
                    elif rx0 < (box[0] + box[2]) / 2 < rx0 + rw and ry0 < (box[1] + box[3]) / 2 < ry0 + rh:
                        continue
                if not box or (box[2] - box[0]) * (box[3] - box[1]) < 0.0015:
                    continue
                faces.append({"role": f_["role"], "luma": round(pic.box_median(y, box)), "box": [round(x, 3) for x in box],
                              "src_box": [round(x, 3) for x in f_["box"]]})
            face = next((f_["luma"] for f_ in faces if f_["role"] == "face"), None)
            row = {"clip": v["idx"], "part": v["part"], "label": v["label"], "t": round(n / self.fpsf, 2), "look": look,
                   "p1": round(p1), "p99": round(p99), "face": face, "faces": faces}
            if v["n"] in edges and v["scan"]:
                row["edges"] = edges[v["n"]]
            rows.append(row)
            if quiet:
                continue
            w_ = f"{v['label']} at {n / self.fpsf:.1f}s"
            if row.get("edges") and v["n"] not in said:
                said.add(v["n"])
                warn(f"edges: {w_}: {pic.edge_text(row['edges'])}, with picture right beside it. Look at the frame: a move or "
                     "a crop that leaves the picture, or a bar from the source")
            if not self.looks.get(look) or "bw" in c.get("fx", []) or "cctv" in c.get("fx", []):
                continue
            if p1 > 20:
                warn(f"levels: {w_}: darkest 1% is {p1:.0f} of 255 (target 16 or lower): milky blacks, "
                     "unless this frame has no black in it (haze, a lit wall): look at the still")
            if p99 > 250:
                warn(f"levels: {w_}: brightest 1% is {p99:.0f} of 255 (ceiling 250): clipped highlights")
            if any(f_["role"] == "found" and f_["luma"] < floor for f_ in faces) and id(c) not in said:
                said.add(id(c))                            # read back without a render (--levels): work out which found
                try:                                       # faces the grade left alone, so both reports say the same
                    for l_ in self.exposure(c, look)[4]["left"]:
                        self._left.add((c["src"], tuple(l_["box"])))
                except (EDLError, KeyError, TypeError, ValueError, IndexError):
                    pass
            for f_ in faces:
                fl = f_["luma"]
                off = c.get("face") is False
                who = ("face" if f_["role"] == "face" else "a face listed in \"faces\"" if f_["role"] == "faces" else
                       f"a face the detector finds at {json.dumps(f_['src_box'])} of the source"
                       + (" (the clip is marked \"face\": false, so nothing is exposed for it)" if off else ""))
                fix = ("" if f_["role"] != "found" else
                       (" (not lifted: it sits on the frame's black and is small beside the clip's own face, where the "
                        "detector is often wrong)" if (c["src"], tuple(f_["src_box"])) in self._left else "") +
                       ". If the shot is about that person give the clip that box as \"face\"" + ("" if off else " or add it to \"faces\"")
                       + "; if not, leave it" + ("" if off else " (\"faces\": false stops these lines)"))
                if fl < p1 + 8:
                    warn(f"levels: {w_}: {who} is {fl:.0f}, within 8 levels of the frame's black ({p1:.0f}): a silhouette"
                         + (", use another take" if f_["role"] != "found" else "") + fix)
                elif fl < 40:
                    warn(f"levels: {w_}: {who} is under 40 ({fl:.0f} of 255): too dark to read on a phone" + fix)
                elif fl < floor and not (f_["role"] == "found" and not off and fl >= floor - 5):
                    warn(f"levels: {w_}: {who} is {fl:.0f}, under the floor of {floor:.0f}: dim on a phone at low "
                         "brightness (the local lift is at its limit, or the face moved off its box)" + fix)
        return rows

    @staticmethod
    def levels_text(rows):
        def one(r):
            s_ = f"[{r['clip']}" + (f".{r['part']}" if r.get("part") else "") + f"] {r['p1']}/{r['p99']}"
            fs = [f_["luma"] for f_ in r.get("faces", [])]
            if r["face"] is not None:
                s_ += f"/{r['face']}"
                fs.remove(r["face"])
            if fs:
                s_ += ("/-" if r["face"] is None else "") + "+" + ",".join(str(x) for x in sorted(fs))
            return s_
        return ("  levels (clip, .bN burst entry, .sN split panel, .gN grid cell: darkest 1% / brightest 1% / face, "
                "+ other faces found): " + "; ".join(one(r) for r in rows))

    @staticmethod
    def levels_json(rows, film=None, edl=None, warnings=(), notes=()):
        """The levels table for a program: one JSON object, the rows as levels() returns them (luma 0-255)."""
        def plain(o):                                      # numpy numbers and arrays, whatever a row picked up
            return o.item() if hasattr(o, "item") and not hasattr(o, "__len__") else o.tolist() if hasattr(o, "tolist") else str(o)
        return json.dumps({"film": film, "edl": edl, "rows": rows, "warnings": list(warnings), "notes": list(notes)},
                          indent=1, default=plain)

    # ------------------------------------------------------------ run
    def make_tmp(self):
        """A temp folder whose path is safe inside quoted ffmpeg filter arguments (LUT, font and text files are
        named there): an apostrophe or backslash in $TMPDIR would end the quoting."""
        bad = re.compile(r"['\\\\:%;,\[\]]")
        for root in (tempfile.gettempdir(), self.cache, "/tmp", "/var/tmp", os.getcwd()):
            if not root or bad.search(os.path.abspath(root)):
                continue
            try:
                os.makedirs(root, exist_ok=True)
                self.sweep_tmp(os.path.abspath(root))
                d = tempfile.mkdtemp(prefix="joe-edit-", dir=os.path.abspath(root))
                with open(os.path.join(d, "owner.pid"), "w") as f:
                    f.write(str(os.getpid()))
            except OSError:
                continue
            if os.path.abspath(root) != os.path.abspath(tempfile.gettempdir()):
                warn(f"temp folder: {tempfile.gettempdir()} has a character ffmpeg filters cannot quote; using {root}")
            return d
        raise EDLError(f"no usable temp folder: {tempfile.gettempdir()} has a quote, colon or similar in its path. "
                       "Set TMPDIR to a plain path")

    @staticmethod
    def sweep_tmp(root):
        """Remove the temp folders of renders that were killed outright (kill -9, a crash, the machine going down)
        and so could not clean up: a joe-edit-* folder whose owner.pid names a process that no longer exists. A
        folder kept with --keep has no owner.pid and is never touched."""
        try:
            names = [n for n in os.listdir(root) if n.startswith("joe-edit-")]
        except OSError:
            return
        for n in names:
            d = os.path.join(root, n)
            try:
                pid = int(open(os.path.join(d, "owner.pid")).read().strip() or 0)
            except (OSError, ValueError):
                continue
            if pid <= 0 or pid == os.getpid():
                continue
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                shutil.rmtree(d, ignore_errors=True)
            except OSError:                                # it exists and is someone else's: leave it
                pass

    TEMP_BYTES = 0.31         # bytes of temp space per pixel of every frame: the lossless parts, measured at 1080p60
    TEMP_BYTES_GRAIN = 0.6    # the same under a look with grain (every real look): noise does not compress. Measured
    #                           0.53 on 800 frames of 1080p50 club footage under "room"
    TEMP_BYTES_DRAFT = 0.06   # a draft's parts are lossy

    def temp_need(self):
        """Bytes of temp space the parts of this render are expected to take."""
        if self.draft:
            return self.nframes * self.w * self.h * self.TEMP_BYTES_DRAFT
        look0 = self.edl.get("look", "club")
        secs = grain = 0.0
        for it in getattr(self, "items", []):
            c = it["c"]
            d = float(it.get("d") or 0)
            names = [x.get("look") or c.get("look") or look0 for x in ([c] if it["kind"] == "clip" else
                                                                      c.get("split", c.get("grid", [])) or [c])]
            secs += d
            if it["kind"] in ("clip", "split", "grid") and any(float((self.looks.get(n) or {}).get("grain") or 0) > 0 for n in names):
                grain += d
        share = grain / secs if secs else 0.0
        return self.nframes * self.w * self.h * (self.TEMP_BYTES + (self.TEMP_BYTES_GRAIN - self.TEMP_BYTES) * share)

    def check_space(self, made=None):
        """Stop before the first clip when the temp folder's disk cannot hold the parts (a render that ran out of
        space used to fail minutes in, inside ffmpeg, with its error in the middle of a filter dump). Called again
        as parts finish, with made = (bytes written, frames they hold): the estimate for what is left then comes
        from this film's own parts, not from a table."""
        need = self.temp_need()
        if made and made[1] > 0:
            need = made[0] / made[1] * max(self.nframes - made[1], 0)
        try:
            free = shutil.disk_usage(self.tmp).free
        except OSError:
            return
        if free < 1.2 * need:
            raise EDLError(f"not enough disk space for this render: its temp files need about {need / 1e9:.1f} GB "
                           + (f"more (its first {made[1]} frames took {made[0] / 1e9:.2f} GB; " if made else "(")
                           + f"{self.nframes} frames of {self.w}x{self.h}) and {os.path.dirname(self.tmp)} has {free / 1e9:.1f} GB "
                           f"free (1.2x is wanted: {1.2 * need / 1e9:.1f} GB). Free some space, or point TMPDIR at a "
                           "bigger disk")

    def check_sources(self):
        """Decode one small frame of every video source at the latest point the edit uses. A download that stopped
        early often still opens and reports its full length (its index is at the front); it fails only where the
        data ends, which used to be found in the middle of the render."""
        last = {}
        for it in self.items:
            c = it["c"]
            subs = [c] if it["kind"] == "clip" else c.get("split", c.get("grid", [])) if it["kind"] in ("split", "grid") else []
            for x in subs:
                if "src" not in x or probe(x["src"]).get("still"):
                    continue
                end = x.get("out", x["in"] + float(c.get("dur", 0.1)) * float(x.get("speed", 1)))
                w_ = f"clips[{it['idx']}]"
                if end > last.get(x["src"], (-1, ""))[0]:
                    last[x["src"]] = (end, w_)
            io = c.get("inset") if it["kind"] == "clip" else None
            if isinstance(io, dict) and io.get("src", "self") != "self" and not probe(io["src"]).get("still"):
                end = float(io.get("in", 0)) + it["nf"] / self.fpsf * float(io.get("speed", 1))   # the inset plays as long as its clip
                if end > last.get(io["src"], (-1, ""))[0]:
                    last[io["src"]] = (end, f"clips[{it['idx']}].inset")

        def one(src):
            p = probe(src)
            end, w_ = last[src]
            fr = 1 / float(p["fps"])
            t = max(min(end, p["vdur"]) - 2 * fr, 0.0)
            try:
                r = sp_run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-ss", f"{t:.4f}", "-i", src, "-an", "-frames:v", "1",
                            "-vf", "scale=64:-2,format=gray", "-f", "rawvideo", "-"], capture_output=True, timeout=120)
            except subprocess.TimeoutExpired:
                return None
            if r.returncode == 0 and len(r.stdout) >= 64 * 2:
                return None
            size = os.path.getsize(src)
            return (f"{w_}: {os.path.basename(src)} cannot be decoded at {t:.2f} s, where the edit uses it (the file says it is "
                    f"{p['vdur']:.2f} s long; {size / 1e6:.1f} MB on disk). This is what an incomplete download looks like: "
                    "the file opens, but its picture data stops early. Fetch it again and compare the size with Drive's"
                    + (f"\n{r.stderr.decode('utf-8', 'replace').strip()[-200:]}" if r.stderr.strip() else ""))
        # the music and each effect: decoded as far as the film plays them. A sound file cut short still reports
        # its full length (an mp3's header says it), and the film then ran silent from where the data stopped
        snd = {}
        m = self.edl.get("music")
        if m and os.path.exists(m["src"]):
            snd[m["src"]] = (float(m.get("start", 0)) + max(self.total - float(m.get("at", 0)), 0.0), "music")
        for i, x in enumerate(self.edl.get("sfx", [])):
            if os.path.exists(x["src"]) and self.total - float(x["at"]) > snd.get(x["src"], (0, ""))[0]:
                snd[x["src"]] = (self.total - float(x["at"]), f"sfx[{i}]")
        ab = self.edl.get("ambience")
        if isinstance(ab, dict) and os.path.exists(ab["src"]):
            a_in = float(ab.get("in", 0))
            want = (float(ab["out"]) if "out" in ab else a_in + max(self.total - float(ab.get("at", 0)), 0.0))
            if want > snd.get(ab["src"], (0, ""))[0]:
                snd[ab["src"]] = (want, "ambience")
            # a bed is there to lie under the whole film: said here, before any render, and with "out" given too
            have = min(float(ab["out"]) if "out" in ab else 1e9, probe(ab["src"])["dur"]) - a_in
            need = self.total - float(ab.get("at", 0))
            if have < need - 0.5:
                warn(f"ambience: {os.path.basename(ab['src'])} gives {max(have, 0):.1f} s of sound from \"in\" {a_in:g}"
                     + (f" to \"out\" {float(ab['out']):g}" if "out" in ab else f" (the file holds {probe(ab['src'])['dur']:.1f} s)")
                     + f" and the film needs {need:.1f} s: the bed ends {need - have:.1f} s before the film does, and the room "
                     "goes dead there. Take a longer stretch, a longer file, or check the file is whole")

        def sound(src):
            want, w_ = snd[src]
            want = min(want, probe(src)["dur"])
            if want <= 0.3:
                return None
            try:
                r = sp_run(["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-i", src, "-vn", "-map", "0:a:0", "-t", f"{want + 1:.3f}",
                            "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True, timeout=300)
            except subprocess.TimeoutExpired:
                return None
            got = len(r.stdout) / 16000.0
            if got >= want - 0.25:
                return None
            return (f"{w_}: {os.path.basename(src)} plays for {got:.2f} s and then has no more sound, but the film uses it to "
                    f"{want:.2f} s (the file says it is {probe(src)['dur']:.2f} s long; {os.path.getsize(src) / 1e6:.1f} MB on "
                    "disk). This is what an incomplete download looks like: the film would run silent from there. "
                    "Fetch it again and compare the size with Drive's")
        with cf.ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2)) as ex:
            bad = [b for b in ex.map(one, sorted(last)) if b] + [b for b in ex.map(sound, sorted(snd)) if b]
        if bad:
            raise EDLError("\n".join(bad))

    def say(self, text):
        """Progress, one line at once on stderr (the report on stdout stays as it is): a long render run in the
        background can be watched, and its last line says how it ended."""
        if self.progress:
            self.progress(text)

    def run(self, mode="render", film=None):
        self.mode = mode
        self.validate()
        self.choose_format()
        self.build_timeline()
        if mode in ("check", "render"):
            self.check_sources()
            self.motion_plan()                             # hook (motion and look): handles, shutter, cadence notes
            self.pack_plan()                               # hook (packs): fetch and place the pack plates
            self.text_plan()                               # hook (type): captions as they will read, overlaps, glyphs
        for c, _ in self.all_src_clips():                  # faces of every photo, before anything runs in parallel
            if probe(c["src"]).get("still") and c.get("keep") is not False:
                self.still_faces(c["src"])
        self.pg_lines = self.pregrade_report() if mode in ("check", "render") else []
        if mode in ("check", "render"):
            self.check_cells()
            for it in self.items:                          # a "subject" box that changes nothing is said, not swallowed
                c = it["c"]
                if it["kind"] == "clip" and c.get("subject") and "src" in c and probe(c["src"]).get("still"):
                    g_ = self.still_geo(c, self.w, self.h, nf=it["nf"])
                    if g_["type"] == "hold" and not g_["moving"] and g_["fit"] == "cover" \
                            and abs(g_["SW"] / g_["SH"] - self.w / self.h) < 0.01 * self.w / self.h:
                        self.pg_lines.append(f"clips[{it['idx']}] {os.path.basename(c['src'])}: \"subject\" changes nothing here: the photo is "
                                             "held whole in a frame of its own shape. The box matters once a move, a punch or "
                                             "another frame shape crops the photo")
        as_json = mode == "levels" and getattr(self, "json", False)
        if self.photo_note and mode != "plan" and not as_json:
            print("note: " + self.photo_note)
        if mode == "levels":
            rows = self.levels(film)
            if as_json:                                    # one object on stdout and nothing else
                print(self.levels_json(rows, film=os.path.abspath(film), edl=getattr(self, "edl_file", None),
                                       warnings=[w_ for w_ in WARN if w_.startswith(("levels:", "edges:"))],
                                       notes=[self.photo_note] if self.photo_note else []))
                return
            for r in rows:
                other = [f"{f_['luma']}" + (" (found)" if f_["role"] == "found" else "") for f_ in r["faces"] if f_["role"] != "face"]
                print(f"  {r['label']:22s} {r['t']:7.2f}s  look {r['look']:6s}  darkest 1% {r['p1']:3d}  brightest 1% {r['p99']:3d}"
                      + (f"  face {r['face']}" if r["face"] is not None else "")
                      + (f"  other faces {', '.join(other)}" if other else ""))
            for wmsg in WARN:
                if wmsg.startswith(("levels:", "edges:")):
                    print("warning: " + wmsg)
            return
        if mode == "plan":
            print(json.dumps(self.plan(), indent=1))
            return
        if mode == "check":
            pl = self.plan()
            print(f"{pl['out']}  {self.w}x{self.h} {self.fps_s} fps  {self.total:.2f}s  {len(self.items)} segments")
            for s in pl["segments"]:
                extra = f"{os.path.basename(s['src'])} {s['in']:.2f}-{s['out']:.2f}" if "src" in s else s["kind"]
                if s.get("still"):
                    extra = f"{os.path.basename(s['src'])} photo  {s['move']}"
                print(f"  {s['start']:8.3f}  {s['dur']:6.3f}s  {s['frames']:4d}f  clips[{s['clip']}] {extra}")
            for l_ in self.pg_lines + getattr(self, "card_notes", []) + getattr(self, "slow_notes", []) + getattr(self, "pack_notes", []):
                print("note: " + l_)
            if any(t.get("anim") in ("stagger", "wipe", "lowerthird") for t in self.edl.get("titles", [])
                   if isinstance(t, dict)) and not self.kinetic_available():
                warn(self.KINETIC_MISSING)
            for wmsg in WARN:
                print("warning: " + wmsg)
            look0 = self.edl.get("look", "club")
            nobox = [w_ for c, d, w_ in self.src_clips_where()
                     if "burst" not in w_ and c.get("face") is None and d >= 0.3 and self.looks.get(c.get("look") or look0)]
            if nobox:
                print(f"note: {len(nobox)} graded clip(s) have no \"face\" box ({', '.join(nobox[:8])}"
                      + (" ..." if len(nobox) > 8 else "") + "). A face shot without one is not exposed for the face: "
                      "run scripts/faces.py <edl> to get the boxes, and set \"face\": false on a clip you have looked "
                      "at that has no face to expose for (this note and faces.py then leave it alone)")
            return
        if self.missing_luts and not self.draft:
            raise EDLError(next(w_ for w_ in WARN if w_.startswith("LUT not found")))
        self.tmp = self.make_tmp()
        t_stage, stages = time.time(), []
        t_run = t_stage

        def stage(name):
            nonlocal t_stage
            now = time.time()
            stages.append(f"{name} {now - t_stage:.0f}s")
            self.say(f"  {now - t_run:5.0f}s  {name} done ({now - t_stage:.0f}s)")
            t_stage = now
        if self.cache:
            try:
                os.makedirs(self.cache, exist_ok=True)
            except OSError:
                self.cache = None
        try:
            self.check_space()
            self.say(f"  render: {len(self.items)} segments, {self.total:.2f}s, {self.w}x{self.h} {self.fps_s} fps"
                     + (" DRAFT" if self.draft else ""))
            self.font = os.path.join(self.tmp, "font" + os.path.splitext(self.font_src)[1].lower())
            shutil.copyfile(self.font_src, self.font)
            self.family, self.glyphs = ttf_info(self.font)
            mono = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
            self.mono = self.font
            if os.path.exists(mono):
                self.mono = os.path.join(self.tmp, "mono.ttf")
                shutil.copyfile(mono, self.mono)
            # measure first (scenes share exposure), then render parts in parallel
            todo = [c for c, _ in self.all_src_clips() if "out" in c]
            for it in self.items:
                if it["kind"] == "clip":
                    todo.append(it["c"])
            look0 = self.edl.get("look", "club")
            for c in todo:                                 # faces are followed one clip at a time (one detector)
                if self.looks.get(c.get("look") or look0):
                    self.face_tracks(c)
            with cf.ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2)) as ex:
                list(ex.map(self.sample, [c for c in todo if self.looks.get(c.get("look") or look0)]))
            used = {c.get("look") or it["c"].get("look") or look0 for it in self.items
                    for c in ([it["c"]] if it["kind"] == "clip" else it["c"].get("split", it["c"].get("grid", [])))}
            for name in sorted(used):                      # resolve up front: lut_path is not thread-safe
                g = self.looks.get(name) or {}
                if g.get("lut") and float(g.get("strength", 0)) > 0:
                    self.lut_path(g["lut"])
            stage("measure")
            done, said, lock, made, full = [0], [time.time()], threading.Lock(), [0, 0], []

            def group(a):
                if full:                                   # the disk was found too small: start nothing more
                    return None
                path_ = self.render_group(*a)
                with lock:
                    done[0] += 1
                    try:                                   # is there still room for the rest, at the size these came out?
                        made[0] += os.path.getsize(path_)
                        made[1] += sum(int(x.get("nf") or round(float(x.get("d") or 0) * self.fpsf)) for x in a[1])
                        if done[0] < len(self.groups) and not self.cache_hits:
                            self.check_space(tuple(made))
                    except OSError:
                        pass
                    except EDLError as ex:
                        full.append(ex)
                        raise
                    if done[0] == len(self.groups) or time.time() - said[0] >= 2:
                        said[0] = time.time()
                        self.say(f"  {said[0] - t_run:5.0f}s  clips {done[0]}/{len(self.groups)}")
                return path_
            with cf.ThreadPoolExecutor(max_workers=min(3, os.cpu_count() or 2)) as ex:
                parts = list(ex.map(group, enumerate(self.groups)))
            stage(f"clips ({len(self.groups) - self.cache_hits} encoded, {self.cache_hits} from cache)")
            # The parts are not copied into one file: everything after this reads them in order through the concat
            # demuxer (the copy doubled the temp space a render needs and bought nothing)
            lst = os.path.join(self.tmp, "list.txt")
            open(lst, "w").write("".join(f"file '{p}'\n" for p in parts))
            cut = ["-f", "concat", "-safe", "0", "-i", lst]
            self._parts = [(g[0]["f0"], sum(x["nf"] for x in g), p) for g, p in zip(self.groups, parts)]
            got = self.count_frames(cut)
            if got != self.nframes:
                raise EDLError(f"joined cut has {got} frames, planned {self.nframes}")
            for src, rows in self._flat.items():
                rows = list(rows.values())
                n_src = len({k for k in self._meas if k[0] == src})
                warn(f"flat picture: {len(rows)} of {n_src} clips from {os.path.basename(src)} have black near "
                     f"{np.median([r[1] for r in rows]):.0f} and white near {np.median([r[2] for r in rows]):.0f} of 255 "
                     f"(first at {min(r[0] for r in rows):.1f}s). Camera log footage needs \"log\": \"slog3\" or an "
                     "\"input_lut\"; an already-graded export looks like this too")
            stage("join")
            wav = self.build_audio()
            stage("sound")
            draws, overlays = self.build_titles(cut)
            ass = self.build_captions()
            stage("titles")
            out = self.edl["out"]
            if self.draft:                                 # never under the deliverable's name: a draft is not delivered
                out = os.path.splitext(out)[0] + ".draft" + (os.path.splitext(out)[1] or ".mp4")
            lines, tamed = [], False
            deliver = self.edl.get("deliver", ["master"])
            if self.draft and len(deliver) > 1:            # a draft is for looking at the cut: one file
                print(f"  draft: only the first deliverable is written ({deliver[0]}); {', '.join(deliver[1:])} "
                      "come with the full render")
                deliver = deliver[:1]
            first = None
            self.settle_audio(wav, deliver)                  # the sound is final before any picture is encoded
            stage("sound encode")
            for ps in deliver:
                o = out if ps == "master" else f"{os.path.splitext(out)[0]}.{ps}{os.path.splitext(out)[1] or '.mp4'}"
                first = first or o
                line, tp = self.encode(cut, wav, ps, o, draws, overlays, ass)
                lines.append(line)
                self.written = getattr(self, "written", []) + [os.path.abspath(o)]
                stage(f"encode {ps}")
            lev = self.levels(cut)                           # read on the graded cut: titles do not count as highlights
            stage("levels")
            print(f"{os.path.abspath(first or out)}  {self.total:.2f}s  {len(self.items)} clips" + ("  DRAFT" if self.draft else ""))
            for l in lines:
                print("  " + l)
            print(f"  sound: {self.audio_info}")
            if self.cache_hits:
                print(f"  parts: {self.cache_hits} of {len(self.groups)} taken from the cache ({self.cache}: shared by every "
                      "work folder and session on this machine; --no-cache re-encodes)")
            if getattr(self, "cap_n", 0):
                print(f"  captions: {self.cap_n} phrases")
            notes = [f"clips[{it['idx']}] {it['note']}" for it in self.items if it.get("note") and ("lift 1.00" not in it["note"] or "EASED" in it["note"] or "local lift" in it["note"])]
            eased = [n_ for n_ in notes if "EASED" in n_]
            notes = [n_ for n_ in notes if "EASED" not in n_]
            if notes:
                print("  exposure: " + "; ".join(notes))
            for n_ in eased:
                warn("exposure: " + n_)
            if lev:
                print(self.levels_text(lev))
            for l_ in self.pg_lines + getattr(self, "card_notes", []) + getattr(self, "slow_notes", []) + getattr(self, "pack_notes", []) + [
                    "encode: " + x_ for x_ in sorted(getattr(self, "enc_notes", ()))]:
                print("  " + l_)
            print("  time: " + ", ".join(stages))
            for wmsg in WARN:
                print("warning: " + wmsg)
        finally:
            stop_children()                                # nothing of this render outlives it
            if self.keep:
                try:                                       # a kept folder has no owner: the sweep leaves it alone
                    os.remove(os.path.join(self.tmp, "owner.pid"))
                except OSError:
                    pass
                print("temp kept: " + self.tmp, file=sys.stderr)
            else:
                shutil.rmtree(self.tmp, ignore_errors=True)
            if self.cache:
                self.prune_cache()


class Stopped(BaseException):
    """A signal asked the render to stop."""
    def __init__(self, num):
        self.num = num
        self.name = signal.Signals(num).name


def install_signals():
    """SIGTERM, SIGHUP and Ctrl-C end every child process and unwind the render through its cleanup (the temp
    folder, the unfinished <name>.part file), instead of leaving encoders running and the folder behind. A second
    signal during the cleanup only ends children again."""
    def on_signal(num, frame):
        first = not _STOP
        if first:
            _STOP.append(signal.Signals(num).name)
        stop_children()
        if first:
            raise Stopped(num)
    for name in ("SIGTERM", "SIGHUP", "SIGINT"):
        try:
            signal.signal(getattr(signal, name), on_signal)
        except (AttributeError, ValueError, OSError):      # not on this platform, or not the main thread
            pass


def load_edl(path):
    """The edit list. A key written twice in one object is an error: JSON keeps the last one silently, so a clip
    with two "in" keys was cut somewhere the editor never saw."""
    def pairs(items):
        seen = {}
        for k, v in items:
            if k in seen:
                raise ValueError(f"the key \"{k}\" is written twice in one object (values {json.dumps(seen[k])[:40]} and "
                                 f"{json.dumps(v)[:40]}); JSON would keep only the last. Remove one")
            seen[k] = v
        return seen
    with open(path, encoding="utf-8") as f:
        return json.load(f, object_pairs_hook=pairs)


def need_ffmpeg(tool):
    """Stop with one plain line when ffmpeg or ffprobe is not installed."""
    import shutil
    miss = [x for x in ("ffmpeg", "ffprobe") if not shutil.which(x)]
    if miss:
        sys.exit(f"render.py: {' and '.join(miss)} not found on PATH. Install ffmpeg (apt-get install ffmpeg, or "
                 "brew install ffmpeg); every script in this skill needs it")

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    known = {"--check", "--plan", "--draft", "--keep", "--no-cache", "--no-luts", "--levels", "--json"}
    if "-h" in args or "--help" in flags:
        print(__doc__)
        return
    if len(args) != (2 if "--levels" in flags else 1) or flags - known:
        sys.exit(__doc__.split("\n\n")[0])
    if "--json" in flags and "--levels" not in flags:
        sys.exit("render.py: --json goes with --levels (render.py <edl.json> <film.mp4> --levels --json); --plan already prints JSON")
    need_ffmpeg("render.py")
    try:
        edl = load_edl(args[0])
    except (OSError, ValueError, RecursionError) as ex:
        sys.exit(f"render.py: cannot read EDL: {ex}")
    if not isinstance(edl, dict):
        sys.exit("render.py: the EDL must be a JSON object")
    r = Render(edl, args[0], draft="--draft" in flags, keep="--keep" in flags, cache="--no-cache" not in flags,
               no_luts="--no-luts" in flags)
    r.json, r.edl_file = "--json" in flags, os.path.abspath(args[0])
    mode = "levels" if "--levels" in flags else "plan" if "--plan" in flags else "check" if "--check" in flags else "render"
    rendering = mode == "render"

    def say(text):
        print(text, file=sys.stderr, flush=True)

    def ended(reason=None):
        """The last line of a render, on stderr: DONE <file> or FAILED <reason>."""
        if rendering:
            say("FAILED " + " ".join(str(reason).split())[:300] if reason is not None else
                "DONE " + " ".join(getattr(r, "written", [edl.get("out", "")])))
    if rendering:
        r.progress = say
    install_signals()
    try:
        r.run(mode, film=args[1] if mode == "levels" else None)
        ended()
    except Stopped as ex:                                  # SIGTERM, SIGHUP or Ctrl-C: children ended, temp folder removed
        say(f"render.py: stopped by {ex.name}; its ffmpeg processes were ended and its temp folder removed")
        ended(f"stopped by {ex.name}")
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(128 + ex.num)                             # no second pass through handlers that may be mid-cleanup
    except EDLError as ex:
        if _STOP:
            say(f"render.py: stopped by {_STOP[0]}")
            ended(f"stopped by {_STOP[0]}")
            sys.exit(1)
        say(f"render.py: {ex}")
        ended(str(ex).split("\n")[0])
        sys.exit(1)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, ZeroDivisionError, OverflowError, RecursionError) as ex:
        if os.environ.get("JOE_DEBUG"):
            raise
        say(f"render.py: the edit list could not be read ({type(ex).__name__}: {ex}). Check it against the "
            "reference at the top of render.py (render.py --help); set JOE_DEBUG=1 for the traceback")
        ended(f"the edit list could not be read ({type(ex).__name__})")
        sys.exit(1)


if __name__ == "__main__":
    try:                                                 # "render.py -h | head": the reader left; no traceback
        main()
        sys.stdout.flush()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(0)
