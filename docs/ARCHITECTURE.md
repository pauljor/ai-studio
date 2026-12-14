# Architecture

```text
Claude Code / you
   |              |
  cli          ui (local web page)
   \              /
    core            orchestrator, pipeline, direction, project and task managers
      |
    services        planning, storyboard, scene, audio, subtitle, rendering, qa, export
      |
    providers/base  script, visual, voice, music, sfx, editing interfaces
      |
    claude-code  ollama  manual | comfyui  library | kokoro  none | acestep  library  none
    synth  library  none | ffmpeg            (each kind also has a mock)

  catalog/   creative and production choices as JSON      assets/   shared, versioned media
```

Services know only the interfaces. Concrete classes are loaded by name through
`providers/registry.py`, so a model is replaced by changing configuration.

## The catalog and the direction

Each choice is a JSON file under `src/ai_video_studio/catalog/data/<kind>/`. Files under
`library/<kind>/` in your studio folder add new entries, or override single keys of a built-in
one.

| Kind | Decides |
| --- | --- |
| `video_types` | default structure, pacing, captions, transition, music, audience |
| `visual_styles` | prompt wording, lighting, camera moves, colour grade |
| `storytelling` | tone, writing direction, speaking rate, music mood |
| `structures` | narrative beats, whether it is dialogue driven |
| `pacing` | speaking rate factor, pauses, transition length, scene limit, motion |
| `subtitle_styles`, `color_grades` | the look of captions and picture |
| `workflows` | which stages run |
| `hardware` | generation size and clip length limits, encoder |
| `presets` | a saved combination of settings |
| `characters`, `environments` | reusable descriptions, voices and reference pictures |

`core/direction.py` resolves the settings and these entries into one `Direction`. An explicit
setting always wins; `auto` takes the catalog value. Services read the `Direction` and never
test for a particular type or style name (a test enforces this), which is why any combination
works.

A new style is one file:

```json
// library/visual_styles/paper-cut.json
{ "label": "Paper cut", "prompt": "layered paper cut-out art", "negative_prompt": "photograph",
  "lighting": "soft shadows", "color_grade": "warm", "camera_movements": ["zoom-in", "pan-right"] }
```

## Providers

| Interface | Methods |
| --- | --- |
| all | `check_availability()`, `require_available()`, `capabilities()`, `cache_key()`, `limitations` |
| `ScriptProvider` | `generate_script()` |
| `VideoProvider` | `generate_video()`, `generate_image()`, `get_status()` |
| `VoiceProvider` | `generate_speech()`, `list_voices()` |
| `MusicProvider` | `generate_music()`, `generate_instrumental()` |
| `SfxProvider` | `generate_effect()` |
| `EditingProvider` | `compose_scene()`, `assemble_video()`, `add_audio()`, `add_subtitles()`, `export_video()` |

A project can use several at once: separate `image` and `video` providers, and a
`visual_provider` on any single scene. `fallbacks.<kind>` lists providers to try when the first
is unavailable; a warning is printed, and a mock is never accepted as a fallback.

To add one, subclass the interface, then register it in `providers/registry.py` or, without
touching the package, in `config/providers.json`:

```json
{ "video": { "my-model": { "class": "my_package.module:MyVideoProvider", "steps": 30 } } }
```

Other keys arrive as `self.options`. Write output to the path you are given, raise
`GenerationError` on failure (it is retried), report honestly from `check_availability()`, and
set `is_mock = True` for anything that fakes output.

## Project folder

```text
projects/<id>/
  project.json        settings, stage states, task records
  brief.md/.json      the creative brief
  script.json         source of truth for content and shot design; edit freely
  storyboard.json     derived: final prompts, camera moves, durations
  asset_plan.json     what will be generated or must be supplied
  qa_report.json      quality check results
  logs/production.log
  inputs/ scenes/ voice/ music/ sfx/ subtitles/ render/
output/<id>/
  video, .srt, .ass, .otio, manifest.json, report.md, credits.md   (<id>_MOCK.* if any mock)
```

## Resume model

Every artifact is a task (`visual:scene_001`, `voice:scene_002`, `compose:intro`, `music`,
`assembly`, ...) with a hash of its inputs. A task is skipped only when it completed, the hash is
unchanged and its files exist. So an edit or a setting change redoes exactly what depends on
it. A stage never silently regenerates an earlier one: it stops and names the command to run.

State is one JSON file per project, written atomically. The web interface runs one job per
project; do not run the command line on the same project at the same time.

## Web interface safety

It listens on 127.0.0.1 only, rejects other `Host` headers, sends no CORS headers, requires a
custom header on every change, serves files only from project, output and asset folders, and
shows project text as text, never as HTML.

## Decisions

- **Standard library only** at runtime, including the web server. Model software runs as a
  separate local server or an optional package.
- **script.json holds shot design** rather than a second editable storyboard file, so there is
  one place to change a scene.
- **Catalog files, not classes,** for creative choices: they are data.
- **OTIO** rather than a hand-written `.kdenlive` file.
