# Hardware requirements

These ratings come from the projects' published requirements and general experience, **not from
benchmarks on your machines**. `python -m ai_video_studio doctor` applies the same rules to
whatever it detects.

- **Supported**: expected to work well.
- **Experimental**: may work, slowly or with tuning; may fail.
- **Impractical**: do not plan on it.

## Your machines

| Task | Desktop: i5-11400, GTX 1650 4 GB, 16 GB | Laptop: Core Ultra 5 225H, Arc 130T (shared), 16 GB |
| --- | --- | --- |
| Script (Claude Code) | Supported | Supported |
| Kokoro narration (CPU) | Supported | Supported |
| FFmpeg rendering 720p/1080p | Supported | Supported |
| ACE-Step music | Experimental | Experimental (slow) |
| Wan 2.2 video | Experimental, barely | Impractical |

The laptop column reflects detection run on it. The desktop column is derived from its
specification; `doctor` has not been run there.

## Why Wan 2.2 is the problem

ComfyUI's documentation says the 5B model fits well on **8 GB** of VRAM with native
offloading. The GTX 1650 has 4 GB and the text encoder alone is several gigabytes, so it
depends on quantised (GGUF) weights, `--lowvram` and heavy use of 16 GB of system RAM. Expect
many minutes per few-second clip, and possibly out-of-memory errors. The 14B models are out of
reach. An integrated GPU shares system RAM and has no CUDA.

## ACE-Step

Its documentation lists 4 GB VRAM as the minimum (DiT-only, INT8, CPU offload) and supports
Intel XPU and CPU. Both of your machines are at or below that floor.

## Recommended setup

- **Either machine:** `--preset laptop-lite`: Kokoro narration, your own or openly licensed
  images and music, FFmpeg rendering.
- **Desktop, to experiment:** `--scene-media image` with ComfyUI generating one still per scene
  (the `image` workflow), which is far cheaper than video. A smaller image model in your own
  exported workflow is cheaper still.
- **Real AI video:** needs an NVIDIA GPU with 8 GB or more, ideally 12 GB+, and 32 GB RAM.

## Disk

Allow about 25 GB or more for Wan 2.2 5B with its encoder, about 10 GB for ACE-Step and under
1 GB for Kokoro.
