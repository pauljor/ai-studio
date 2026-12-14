# AI Video Studio

A local, free, open-source, modular video production engine, orchestrated by Claude Code.

No paid APIs, subscriptions or credits. The core has no third-party runtime dependencies.

Video type, visual style and storytelling are independent choices, so one engine makes an
animated explainer, a cinematic story, a vertical social clip or a vintage documentary without
new code.

## Status

| Part | State |
| --- | --- |
| Pipeline, CLI, resume, presets, assets, quality checks | Working, tested |
| FFmpeg rendering (camera moves, transitions, grades, captions, titles, logo, mp4/webm/mov) | Working, tested with real FFmpeg |
| Web interface | Working; tested over HTTP and tried in Chrome |
| Your own script, images, clips and music (`manual`, `library`) | Working, tested |
| Script by Claude Code (`claude-code`) | Hand-off tested |
| Kokoro | Run on the Windows 11 laptop with `en-us` / `af_heart` |
| ComfyUI / Wan 2.2, ACE-Step, Ollama | Adapters written, tested only against fakes. **Not run against the real software** |
| Kdenlive | `.otio` timeline is written. **Import not tried** |

## Quick start (Windows 11, PowerShell)

```powershell
winget install Python.Python.3.12
winget install Gyan.FFmpeg          # then open a new terminal
.\scripts\setup.ps1
.\.venv\Scripts\Activate.ps1
python -m ai_video_studio ui        # web interface on http://127.0.0.1:8765
```

Or from the command line:

```powershell
python -m ai_video_studio create --topic "The History of AI" --preset demo --run
```

The demo uses **mock** generators (striped pictures, beeps) with a real FFmpeg render. The
result is `output\<project>\<project>_MOCK.mp4`.

## Mix and match

```powershell
python -m ai_video_studio create --topic "Why the sky is blue" --video-type educational `
    --visual-style 2d-animation --storytelling documentary-narration
python -m ai_video_studio create --topic "The last lighthouse" --video-type storytelling `
    --visual-style cinematic --storytelling dramatic
```

Four ready-made examples of one engine:

| Preset | Video type | Visual style | Storytelling | Frame |
| --- | --- | --- | --- | --- |
| `example-educational` | Educational | 2D animation | Documentary narration | 16:9 |
| `example-cinematic` | Storytelling | Cinematic | Dramatic | 16:9 |
| `example-social` | Short-form entertainment | Motion graphics | Fast conversational | 9:16 |
| `example-historical` | Documentary | Vintage cinematic | Third person | 16:9 |

The default style is `chalkboard` (chalkboard motion graphics, chalk captions, curious science-lab music mood).
The visual style shapes the prompts, camera moves and colour grade, and can set caption style and music mood. How the pictures really
look depends on the image or video model, or on the files you supply.

## Commands

```text
init | doctor | providers | catalog [KIND] | ui
create --topic "..." [--preset NAME] [--script FILE] [--video-type ...] [--set KEY=VALUE] [--mock] [--run]
run --project ID [--from STAGE] [--to STAGE] [--force]
generate-script | generate-scenes | generate-voice | generate-music | generate-subtitles | render
plan --project ID                  what is done, stale or pending
configure --project ID ...         change a project; only affected stages are redone
status [--project ID]
preset list | show | save | copy | delete
asset add | list | show | remove
```

Prefix each with `python -m ai_video_studio`. Global options go before the command:
`--root`, `-v`, `-vv`, `--log-json`.

## Documentation

- [Workflow](docs/WORKFLOW.md): stages, the script format, presets, assets, settings
- [Architecture](docs/ARCHITECTURE.md): layers, the catalog, adding providers and styles
- [Installation](docs/INSTALLATION.md): Python, FFmpeg, ComfyUI, Kokoro, ACE-Step, Ollama
- [Hardware](docs/HARDWARE_REQUIREMENTS.md): what your machines can and cannot run

## Limits

- Character consistency comes from repeating each character's description in the prompt.
  Reference images work only with a ComfyUI workflow you export that uses them.
- Caption timing is per spoken line, not word by word.
- The built-in sound effects are four simple synthesised sounds. Add your own as assets.
- The web interface is for one person on this computer. It has no accounts.

## Development

```powershell
ruff format src tests
ruff check src tests
mypy
pytest            # rendering tests are skipped if FFmpeg is not found
```
