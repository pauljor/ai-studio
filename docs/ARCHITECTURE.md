# Architecture

```text
Claude Code / you
       |
     cli          arguments, output, exit codes
       |
     core         orchestrator, pipeline, project_manager, task_manager
       |
   services       script, scene, audio, subtitle, rendering
       |
 providers/base   ScriptProvider, VideoProvider, VoiceProvider, MusicProvider, EditingProvider
       |
 claude-code      comfyui         kokoro      acestep     ffmpeg
 manual           library         mock        library     mock
 mock             mock                        none, mock
```

Services know only the interfaces. Concrete classes are loaded by name through
`providers/registry.py`, so a model can be replaced by changing configuration.

## Interfaces

| Interface | Methods |
| --- | --- |
| all providers | `check_availability()`, `require_available()`, `cache_key()` |
| `ScriptProvider` | `generate_script()` |
| `VideoProvider` | `generate_video()`, `generate_image()`, `get_status()` |
| `VoiceProvider` | `generate_speech()`, `list_voices()` |
| `MusicProvider` | `generate_music()`, `generate_instrumental()` |
| `EditingProvider` | `assemble_video()`, `add_audio()`, `add_subtitles()`, `export_video()` |

## Project folder

```text
projects/<id>/
  project.json          settings snapshot, stage states, task records
  script.json           source of truth for the content; edit freely
  scenes.json           derived plan (durations, final prompts)
  inputs/               your script, images, clips, music
  scenes/ voice/ music/ subtitles/ render/
output/<id>/
  <id>.mp4  .srt  .ass  .otio  manifest.json  report.md      (<id>_MOCK.* if any mock was used)
```

## Resume model

Every artifact is a *task* (`visual:scene_001`, `voice:scene_002`, `music`, `assembly`, ...)
with a hash of its inputs: provider and options, text, sizes, source files. A task is skipped
only when it completed, the hash is unchanged and its files exist. Editing one scene therefore
redoes that scene and whatever depends on it. A later stage never silently regenerates an
earlier one: it stops and names the command to run.

The state is one JSON file per project, written atomically. Run one command per project at a
time; there is no locking.

## Adding a provider

1. Subclass the interface in `providers/<kind>/`.

   ```python
   class MyVideoProvider(VideoProvider):
       def check_availability(self) -> Availability: ...
       def generate_video(self, request: VideoRequest) -> GenerationResult: ...
       def generate_image(self, request: VideoRequest) -> GenerationResult: ...
       def get_status(self, job_id: str) -> JobStatus: ...
   ```

2. Register it in `_BUILTIN` in `providers/registry.py`, **or** without touching the package,
   add it to `config/providers.json`:

   ```json
   { "video": { "my-model": { "class": "my_package.module:MyVideoProvider", "steps": 30 } } }
   ```

   The other keys arrive as `self.options`.

3. Use it: `--video-provider my-model`, or set `providers.video` in `config/settings.json`.

Rules: write output to the path you are given; raise `GenerationError` on failure; report
honestly from `check_availability()`; set `is_mock = True` for anything that fakes output.
`tests/unit/test_providers.py` checks the contract for built-in providers.

## Decisions

- **Standard library only** at runtime: argparse, urllib, dataclasses, wave. Model software
  runs as a separate local server (ComfyUI, ACE-Step) or an optional package (Kokoro), which
  keeps their large, conflicting dependencies out of this environment.
- **ScriptProvider** was added to the four requested interfaces so script writing is
  replaceable too. The default hands off to Claude Code instead of calling an API.
- **OTIO** rather than a hand-written `.kdenlive` file: a documented, stable interchange format.
- **Subtitle timing** is exact per scene and proportional within it. Word-level alignment would
  need another model.
