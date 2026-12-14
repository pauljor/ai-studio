# How Rainbows Form: tasks

Author: pauljor. Owners: `[you]` supply or decide, `[claude]` write and run, `[tool]` generate or render.
`<slug>` is this folder; `<id>` is the project id printed by `create`.

## 0. Pre-flight
- [ ] 0.1 [you] Install FFmpeg: `winget install Gyan.FFmpeg`, then open a new terminal (NFR2, R1)
- [x] 0.2 [claude] `python -m ai_video_studio doctor`: ffmpeg and kokoro are ok (D6)

Note on 0.1: not done. This render used a temporary FFmpeg binary through `AIVS_FFMPEG`.

## 1. Script sign-off
- [x] 1.1 [you] Approve the script and open questions OQ1, OQ3, OQ4 (FR1, FR7)
- [x] 1.2 [claude] Create the project (FR7, D1 to D7):
      `python -m ai_video_studio create --topic "How Rainbows Form" --script docs/specs/how-rainbows-form/script.json --preset laptop-lite --video-type educational --visual-style minimalist --storytelling documentary-narration --structure hook-explain-conclude --pacing medium --duration 60 --resolution 1080p`
      Confirm with `plan` that the script provider is `manual`.

## 2. Assets
- [x] 2.1 [claude] Draw scenes 2 to 9 as HTML/SVG in `projects/<id>/diagrams/`; capture each to `projects/<id>/inputs/scene_00N.png` with
      `msedge --headless --screenshot=<png> --window-size=1920,1080 --hide-scrollbars <file url>` (FR2 to FR6, FR8, D2)
- [x] 2.2 [claude] Check each PNG: exactly 1920x1080, geometry as in design.md, bottom 25% clear (FR8, NFR4, R3)
- [x] 2.3 [you] Approve the photo download (name, source, size stated first); [claude] save it as `inputs/scene_001.jpg`, check the 16:9 crop (FR1, R2)
- [x] 2.4 [claude] Copy the CC0 piano track to `inputs/music.ogg`; write `inputs/credits.md` with the photo author and licence (NFR3)

## 3. Voice, audio and assembly
- [x] 3.1 [tool] `python -m ai_video_studio run --project <id>` (FR7, NFR1)
- [x] 3.2 [claude] Check the length is 54 to 66 s and listen for "42" and "40"; adjust voice speed or wording and rerun (R4, R5)

Note on 3.2: 57.1 s. Numbers checked from the voice engine's phonemes, not by ear (4.2).

## 4. Quality, review, delivery
- [x] 4.1 [claude] Read `qa_report.json`; check one frame per scene for caption overlap (AC7, AC8)
- [ ] 4.2 [you] Watch `output/<id>/` and tick the checklist below; [claude] report the file path (NFR5)

### Review checklist
- [ ] AC1 question in the first 5 s
- [ ] AC2 white light is a mix
- [ ] AC3 bend, split, bounce, exit
- [ ] AC4 angles right, red on the outside
- [ ] AC5 sun behind, rain in front
- [ ] AC6 full circle
- [ ] AC7 captions match and cover nothing
- [ ] AC8 54 to 66 s, 1080p, no `_MOCK`, QA passed
- [ ] AC9 credits complete
- [ ] Facts match the claims table; pronunciation is natural
