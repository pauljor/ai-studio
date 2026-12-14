# Installation (Windows 11)

Only Python is required to run the pipeline with mocks. Add the rest one at a time and run
`python -m ai_video_studio doctor` after each.

> Steps for ComfyUI and ACE-Step come from their official documentation and have **not** been
> run here. The Kokoro steps work on Windows 11 with Python 3.12.

## 1. Python environment

```powershell
winget install Python.Python.3.12
cd C:\path\to\ai-studio
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m ai_video_studio init
```

Use 3.11 or 3.12: the model tools support those most reliably. If activation is blocked:
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`. `.\scripts\setup.ps1` does all of this.

## 2. FFmpeg

```powershell
winget install Gyan.FFmpeg
# open a new terminal
ffmpeg -version
ffmpeg -filters | Select-String " ass "     # needed to burn in subtitles
```

Or unzip a build anywhere and set `AIVS_FFMPEG` (and `AIVS_FFPROBE`) in `.env`.

## 3. Kokoro (narration, runs on CPU)

```powershell
pip install -e ".[kokoro]"
mkdir C:\models\kokoro
$base = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1"
Invoke-WebRequest "$base/kokoro-v1.0.onnx" -OutFile C:\models\kokoro\kokoro-v1.0.onnx
Invoke-WebRequest "$base/voices-v1.0.bin"  -OutFile C:\models\kokoro\voices-v1.0.bin
```

In `.env` (copy it from `.env.example`):

```text
AIVS_KOKORO_MODEL=C:\models\kokoro\kokoro-v1.0.onnx
AIVS_KOKORO_VOICES=C:\models\kokoro\voices-v1.0.bin
```

Choose a voice with `--voice` (default `af_heart`; the first letter is the language) and match
`--language` (`en-us`, `en-gb`, `es`, `fr-fr`, `hi`, `it`, `pt-br`, ...). Non-English text may
need extra phonemiser setup; see the kokoro-onnx examples. Model: Apache 2.0.

## 4. ComfyUI + Wan 2.2 (video)

Read [HARDWARE_REQUIREMENTS.md](HARDWARE_REQUIREMENTS.md) first: on your machines this is
marginal (desktop) or impractical (laptop).

1. Install ComfyUI Desktop or the Windows portable build from the
   [ComfyUI docs](https://docs.comfy.org/) (there are separate NVIDIA and Intel portables).
2. Download from
   [Comfy-Org/Wan_2.2_ComfyUI_Repackaged](https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged):

   | File | Folder under `ComfyUI/models/` |
   | --- | --- |
   | `wan2.2_ti2v_5B_fp16.safetensors` | `diffusion_models/` |
   | `umt5_xxl_fp8_e4m3fn_scaled.safetensors` | `text_encoders/` |
   | `wan2.2_vae.safetensors` | `vae/` |

3. Start it (add `--lowvram` on small GPUs). It listens on `http://127.0.0.1:8188`; change with
   `AIVS_COMFYUI_URL`. ComfyUI Desktop may use another port.

### Workflow templates

The graphs in `src/ai_video_studio/providers/video/comfy_workflows/` are untested. If ComfyUI
rejects one, or to use a GGUF or 14B model:

1. Build a graph that works in the ComfyUI window.
2. **File > Export (API)**.
3. Replace values with `{{prompt}}`, `{{negative_prompt}}`, `{{width}}`, `{{height}}`,
   `{{length}}`, `{{fps}}`, `{{seed}}`, `{{steps}}`, `{{cfg}}`, `{{model}}`,
   `{{text_encoder}}`, `{{vae}}`, `{{image}}` (image-to-video), `{{filename_prefix}}`.
   A placeholder must be the whole JSON string.
4. Point the provider at it in `config/providers.json`:

   ```json
   "comfyui": { "workflows": { "t2v": "C:/path/my_t2v.json" } }
   ```

   Keys: `t2v`, `i2v`, `image`, `i2i`. A workflow containing `{{reference_image}}` receives the
   scene's character or environment picture. Relative paths are resolved from the current
   folder.

## 5. ACE-Step 1.5 (music)

Keep it in its own folder; it has its own environment.

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
git clone https://github.com/ACE-Step/ACE-Step-1.5.git
cd ACE-Step-1.5
uv sync
uv run acestep-api          # http://127.0.0.1:8001
```

Models (about 10 GB) download on first run. No GPU for it? Use `--music-provider library` with
your own royalty-free track, or `--music-provider none`.

## 6. Ollama (optional local script writer)

Claude Code writes scripts by default. For a fully offline writer, install Ollama, pull a model
that fits your RAM, and set it in `config/providers.json`:

```json
"ollama": { "model": "<model name from 'ollama list'>" }
```

Then use `--script-provider ollama`. Small models make factual mistakes: read the script before
publishing. This adapter has not been run against a live Ollama server.

## 7. Kdenlive (optional)

`winget install KDE.Kdenlive` (25.04 or newer), then **File > OpenTimelineIO Import** and pick
`output\<id>\<id>.otio`. The timeline has cuts only; import the `.srt` for subtitles.

## Model configuration

`config/providers.json` holds per-provider options (server URL, model file names, steps, CFG,
timeouts). `config/settings.json` chooses the default provider for each job. Secrets and
machine-specific paths belong in `.env`.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Exit 4, "Waiting for a script" | Ask Claude Code to write `script.json`, or use `--script`, or `--mock` for a test |
| Exit 5, provider unavailable | Run `providers`; start the server or set the URL in `.env` |
| `FFmpeg was not found` after installing | Open a new terminal, or set `AIVS_FFMPEG` |
| ComfyUI HTTP 400 | A node or model name does not match your install: see Workflow templates |
| ComfyUI out of memory | `--lowvram`, lower `hardware.max_generation_width/height` and `max_clip_seconds` |
| Black frames on a GTX 16xx card | Try ComfyUI's `--force-fp32` or `--fp32-vae` (slower, more memory) |
| Quality checks failed | Read `projects/<id>/qa_report.json` |
| Video longer or shorter than asked | Length follows the narration: edit `script.json` |
| Changed `config/settings.json` but an old project ignores it | Projects keep a snapshot; use `configure --project <id>` |
| Anything else | Run again with `-vv` |
