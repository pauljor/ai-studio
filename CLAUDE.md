# AI Video Studio: instructions for Claude Code

You are the orchestrator. The Python package does the deterministic work; you write
scripts, choose settings and diagnose failures.

## Hard rules

- No paid APIs, subscriptions or credit-based services. Local and open source only.
- Never present mock output as real. Never add a silent fallback from a real provider to a mock.
- Never download large models without the user asking. Give them the command instead.
- Do not call an integration "working" unless you ran it against the real service.

## Default look

The default visual style is `chalkboard`: chalkboard motion graphics, chalk captions (Windows
font Ink Free) and curious, science-lab music. The studio does not draw animation itself: supply one
clip per scene in `inputs/` (`scene_001.mp4`) and set `scene_media` to `video`.
Preferred track, if `assets/music/investigations.mp3` exists: copy it to `inputs/music.mp3` and
add to `inputs/credits.md`: "Investigations" by Kevin MacLeod (incompetech.com), CC BY 3.0.

## Making a video

1. `python -m ai_video_studio doctor` to see what is available.
2. `python -m ai_video_studio create --topic "..."`. Choose `--video-type`, `--visual-style` and
   `--storytelling` to suit the request (`catalog` lists them), or a `--preset`.
3. `python -m ai_video_studio run --project ID`. Exit code 4 means it is waiting for you.
4. Read `projects/ID/script_request.md`, write `projects/ID/script.json`
   (example: `templates/script.json`), check your facts, then run again.
5. On failure, read the error and hint, fix the cause, and rerun. Finished work is skipped.
6. Report the output path, and say if the file name ends in `_MOCK`.

Exit codes: 0 ok, 1 error, 2 usage, 3 config, 4 waiting for script, 5 provider unavailable,
6 generation failed, 7 project problem, 130 interrupted.

To change one scene, edit `script.json` and run again: only dependent artifacts are redone.
To change a project's style or settings, use `configure`, then `plan` to see what is stale.
Shot design fields are listed in `docs/WORKFLOW.md`.

## This user's hardware

Desktop: i5-11400, GTX 1650 4 GB, 16 GB RAM. Laptop: Core Ultra 5, integrated Arc, 16 GB RAM.
Wan 2.2 is impractical on the laptop and marginal on the desktop: prefer
`--preset laptop-lite` (their own images and music, Kokoro voice) unless they ask otherwise.
See `docs/HARDWARE_REQUIREMENTS.md`.

## Changing the code

- Layout: `cli`/`ui` -> `core` -> `services` -> `providers/base.py` interfaces. Services never
  import a concrete provider (the OTIO writer is a file-format helper, not a provider).
- A new video type, style, storytelling approach or preset is a JSON file in `catalog/data/`,
  not code. Services read the `Direction`; they never test for a catalog name.
- No runtime dependencies outside the standard library; model packages stay optional extras.
- `schemas/defaults.py` and the committed `config/` files must match (a test checks it).
- Before finishing: `ruff format src tests`, `ruff check src tests`, `mypy`, `pytest`.
- Tests need no GPU, network or models, and write only to temporary folders.
