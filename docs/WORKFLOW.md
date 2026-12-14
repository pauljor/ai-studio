# Workflow

## Stages

| Stage | Command | Needs | Writes |
| --- | --- | --- | --- |
| input | `create` | | `project.json` |
| script | `generate-script` | | `script.json`, `scenes.json` |
| scenes | `generate-scenes` | script | `scenes/` |
| voice | `generate-voice` | script | `voice/` (per scene and `narration.wav`) |
| music | `generate-music` | voice | `music/` |
| subtitles | `generate-subtitles` | voice | `subtitles/` |
| assembly | `render` | scenes, voice, music, subtitles | `render/` |
| export | `render` | assembly | `output/<id>/` |

`run` does everything and skips what is already done. After a failure or Ctrl+C, run the same
command again.

Narration sets the timing: each scene lasts as long as its speech plus a short pause. Short
clips loop to fill their scene. Music is looped or trimmed to the video length and ducked under
the voice.

## First test pipeline

```powershell
python -m ai_video_studio create --topic "The History of AI" --preset demo --run
python -m ai_video_studio status
```

## A first real video on modest hardware

No GPU is needed. Narration is AI (Kokoro); pictures and music are yours.

```powershell
python -m ai_video_studio create --topic "The History of AI" --preset laptop-lite
# ask Claude Code to write the script (see projects\<id>\script_request.md)
python -m ai_video_studio generate-script --project <id>
# put scene_001.jpg, scene_002.jpg, ... and music.mp3 into projects\<id>\inputs
python -m ai_video_studio run --project <id>
```

If a picture is missing, the error lists each scene with its visual prompt. You can also supply
the script yourself: `create --topic "..." --script my_script.txt` (one scene per paragraph).

## Configuration

Precedence: command-line options > `--preset` > `config/settings.json` > built-in defaults.
The result is stored in the project when it is created.

| Setting | Default | Notes |
| --- | --- | --- |
| `language` | `en-us` | |
| `voice`, `voice_speed` | `af_heart`, `1.0` | |
| `music_style` | `cinematic ambient` | combined with the script's mood |
| `aspect_ratio` | `16:9` | also `9:16`, `1:1` |
| `resolution` | `720p` | or `1080p` (short edge) |
| `fps` | `30` | |
| `target_duration` | `60` | seconds; guides script length |
| `content_type` | `educational` | see `workflows/` |
| `scene_media` | `video` | `image`, or `image-to-video` |
| `still_zoom` | `true` | slow zoom on still pictures |
| `output_dir`, `projects_dir` | `output`, `projects` | |
| `providers.*` | claude-code, comfyui, kokoro, acestep, ffmpeg | |
| `transition.type`, `.duration` | `fade`, `0.5` | `none`, `dissolve`, `wipeleft`, `slideleft`, ... |
| `subtitles.burn_in` | `true` | `.srt` and `.ass` are exported either way |
| `audio.*` | -18 dB music, ducking, -16 LUFS | |
| `hardware.encoder` | `libx264` | `h264_nvenc`, `h264_qsv` if your FFmpeg and driver support them |
| `hardware.max_generation_width/height` | `832` x `480` | AI clips are generated at this limit, then upscaled |
| `hardware.max_clip_seconds` | `5` | longest generated clip |

Presets: `demo`, `shorts`, `square`, `youtube-1080p`, `laptop-lite`.

Content types (`workflows/<name>/workflow.json`) set tone, visual style, music mood, speaking
rate and structure. Add a folder to add a type. The transition field is a suggestion for
authors; rendering uses `transition.type` from settings.
