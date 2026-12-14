# AI Video Studio

A local, free, open-source video production pipeline orchestrated by Claude Code:
topic → script → scenes → narration → music → subtitles → MP4.

No paid APIs, subscriptions or credits. The core has no third-party runtime dependencies.

## Status

| Part | State |
| --- | --- |
| Pipeline, CLI, resume, configuration, hardware detection | Working, tested |
| FFmpeg rendering (transitions, ducking, loudness, burned-in subtitles) | Working, tested with real FFmpeg |
| Your own script, images, clips and music (`manual`, `library`) | Working, tested |
| Script by Claude Code (`claude-code`) | Hand-off tested |
| ComfyUI / Wan 2.2, ACE-Step | Adapters written, tested only against fakes. **Not run against the real software** |
| Kokoro | Run on the Windows 11 laptop with `en-us` / `af_heart` |
| Kdenlive | `.otio` timeline is written. **Import not tried** |

## Quick start (Windows 11, PowerShell)

```powershell
winget install Python.Python.3.12
winget install Gyan.FFmpeg          # then open a new terminal
.\scripts\setup.ps1
.\.venv\Scripts\Activate.ps1
python -m ai_video_studio create --topic "The History of Artificial Intelligence" --preset demo --run
```

The demo uses **mock** generators (striped pictures, beeps) with a real FFmpeg render. The
result is `output\<project>\<project>_MOCK.mp4`. Without FFmpeg, add
`--editing-provider mock` to exercise the pipeline without producing a video.

## Commands

```text
python -m ai_video_studio init
python -m ai_video_studio create --topic "..." [--preset NAME] [--script FILE] [--mock] [--run]
python -m ai_video_studio generate-script    --project ID
python -m ai_video_studio generate-scenes    --project ID
python -m ai_video_studio generate-voice     --project ID
python -m ai_video_studio generate-music     --project ID
python -m ai_video_studio generate-subtitles --project ID
python -m ai_video_studio render             --project ID
python -m ai_video_studio run                --project ID
python -m ai_video_studio status             [--project ID]
python -m ai_video_studio providers
python -m ai_video_studio doctor             [--strict] [--json]
```

`--force` redoes finished work. `--provider NAME` on a `generate-*` command switches the back
end for that project. Global options go before the command: `--root`, `-v`, `-vv`, `--log-json`.

## Documentation

- [Installation](docs/INSTALLATION.md): Python, FFmpeg, ComfyUI, Kokoro, ACE-Step, troubleshooting
- [Workflow](docs/WORKFLOW.md): stages, resuming, configuration, a first real video
- [Architecture](docs/ARCHITECTURE.md): layers and how to add a provider
- [Hardware](docs/HARDWARE_REQUIREMENTS.md): what your machines can and cannot run

## Development

```powershell
ruff format src tests
ruff check src tests
mypy
pytest            # rendering tests are skipped if FFmpeg is not found
```
