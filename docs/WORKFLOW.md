# Workflow

## Stages

| Stage | Does | Writes |
| --- | --- | --- |
| requirements | resolves your choices into a brief | `brief.json`, `brief.md` |
| script | writes or loads the script | `script.json` |
| script-check | characters exist, length and scene limits | `script_report.json` |
| storyboard | prompts, camera moves, durations | `storyboard.json` |
| storyboard-check | referenced files and providers exist | |
| asset-plan | what will be generated or must be supplied | `asset_plan.json` |
| visuals | a picture or clip per scene | `scenes/` |
| voice | narration and dialogue | `voice/` |
| audio | music and sound effects | `music/`, `sfx/` |
| subtitles | captions, titles, overlays | `subtitles/` |
| compose | one finished shot per scene, plus intro/outro | `render/` |
| assembly | joins shots, mixes audio, draws text, adds logo | `render/` |
| qa | checks files, sizes, lengths, audio and caption timing | `qa_report.json` |
| export | video, captions, edit timeline, report, credits | `output/<id>/` |

`run` does everything that is not already done. `--from` and `--to` run part of it, and `plan`
shows what is stale. The `preview` workflow stops after the asset plan; `no-music` skips audio.

Failed scene generation is retried (`retries`, default 1). If quality checks find a broken or
wrong-length shot, it is rebuilt once and checked again.

Narration sets the timing: a scene lasts as long as its speech plus a pause, or its `hold`.

## A first real video on modest hardware

No GPU is needed. Narration is AI (Kokoro); pictures and music are yours.

```powershell
python -m ai_video_studio create --topic "The History of AI" --preset laptop-lite
# ask Claude Code to write the script (see projects\<id>\script_request.md)
python -m ai_video_studio run --project <id> --to asset-plan
# put scene_001.jpg, scene_002.jpg, ... and music.mp3 into projects\<id>\inputs
python -m ai_video_studio run --project <id>
```

You can also supply the script: `create --topic "..." --script my_script.txt` (one scene per
paragraph). Put `credits.md` in `inputs/` to have it copied to the output.

## The script

`templates/script.json` is an example. Each scene needs words (`narration`, `dialogue` or
`overlay_text`) and a picture (`visual_prompt` or `asset`). Everything else is optional:

| Field | Meaning |
| --- | --- |
| `beat`, `description`, `mood` | planning notes; mood also goes into the prompt |
| `dialogue` | list of `{character, line}` |
| `characters`, `environment` | ids from the script or your library (environment may be free text) |
| `subject`, `visual_direction`, `camera_angle`, `lighting` | added to the prompt |
| `camera_movement` | `static`, `zoom-in`, `zoom-out`, `pan-left/right/up/down` (still pictures) |
| `transition` | how this scene hands over to the next |
| `overlay_text`, `hold` | text on screen; minimum seconds |
| `sound_effects` | `whoosh`, `click`, `chime`, `boom`, or `asset:name` |
| `background_audio` | an `asset:name` played under the scene |
| `media`, `visual_provider` | override the project for this scene |
| `asset` | use this file instead of generating |
| `source_image` | start from this picture (needs image-to-image or image-to-video support) |

Define recurring people once, at the top level:

```json
"characters": { "ada": { "name": "Ada", "description": "tall, red coat", "voice": "bf_emma" } }
```

## Presets

```powershell
python -m ai_video_studio preset list
python -m ai_video_studio preset copy example-cinematic noir-story --color-grade noir
python -m ai_video_studio preset save my-style --from-project <id>
python -m ai_video_studio create --topic "..." --preset noir-story --aspect-ratio 9:16
```

Your presets are files in `library/presets/`. You never need a preset: flags work alone.

## Assets

```powershell
python -m ai_video_studio asset add logo.png --kind logo --author "Me" --licence CC0
python -m ai_video_studio create --topic "..." --set logo.asset=asset:logo --set intro.title=auto
```

Adding different content under the same name makes a new version; `asset:logo@1` pins one.
Licences and authors of the assets a video uses are written to its `credits.md`.

## Configuration

Precedence: command-line options > `--preset` > `config/settings.json` > built-in defaults.
The result is stored in the project; change it later with `configure`.

| Setting | Default | Notes |
| --- | --- | --- |
| `video_type`, `visual_style`, `storytelling` | educational, chalkboard, documentary-narration | see `catalog` |
| `structure`, `pacing`, `audience`, `color_grade`, `workflow`, `music_style` | `auto` | from the catalog |
| `aspect_ratio` | `16:9` | also `9:16`, `1:1`, `4:5` |
| `resolution`, `fps`, `output_format` | `720p`, `30`, `mp4` | 480p to 1440p; `webm`, `mov` |
| `target_duration` | `60` | seconds; guides script length |
| `language`, `voice`, `voice_speed` | `en-us`, `af_heart`, `1.0` | |
| `scene_media` | `video` | `image`, or `image-to-video` |
| `transition.type`, `.duration` | `auto`, `0` | `none`, `fade`, `dissolve`, `wipeleft`, ... |
| `subtitles.style`, `.burn_in`, `.speaker_names` | `auto`, `true`, `true` | |
| `intro.title`, `.asset`, `.seconds` (and `outro`) | empty | title `auto` uses the video title |
| `logo.asset`, `.position`, `.scale` | empty | |
| `sound_effects.*`, `audio.*` | on; music -18 dB, ducking, -16 LUFS | |
| `providers.*` | claude-code, comfyui, kokoro, acestep, synth, ffmpeg | |
| `fallbacks.*` | none | e.g. `--set fallbacks.music=library` |
| `hardware.profile` | `auto` | detected when the project is created |

Settings from the earlier version still work: `content_type` is translated, and the old
`workflows/<type>/` folders are replaced by the catalog.
