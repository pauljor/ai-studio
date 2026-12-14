"""Built-in defaults. `init` writes these to config/ and workflows/."""

from __future__ import annotations

from typing import Any

SETTINGS: dict[str, Any] = {
    "language": "en-us",
    "voice": "af_heart",
    "voice_speed": 1.0,
    "music_style": "cinematic ambient",
    "aspect_ratio": "16:9",
    "resolution": "720p",
    "fps": 30,
    "target_duration": 60,
    "content_type": "educational",
    "scene_media": "video",
    "still_zoom": True,
    "output_dir": "output",
    "projects_dir": "projects",
    "providers": {
        "script": "claude-code",
        "video": "comfyui",
        "voice": "kokoro",
        "music": "acestep",
        "editing": "ffmpeg",
    },
    "subtitles": {"formats": ["srt", "ass"], "burn_in": True, "max_chars": 42},
    "transition": {"type": "fade", "duration": 0.5},
    "audio": {"music_volume_db": -18, "ducking": True, "target_lufs": -16},
    "hardware": {
        "encoder": "libx264",
        "threads": 0,
        "max_generation_width": 832,
        "max_generation_height": 480,
        "max_clip_seconds": 5,
    },
}

PROVIDERS: dict[str, Any] = {
    "script": {"claude-code": {}, "manual": {}, "mock": {}},
    "video": {
        "comfyui": {
            "url": "http://127.0.0.1:8188",
            "timeout_seconds": 3600,
            "fps": 24,
            "steps": 20,
            "cfg": 5.0,
            "model": "wan2.2_ti2v_5B_fp16.safetensors",
            "text_encoder": "umt5_xxl_fp8_e4m3fn_scaled.safetensors",
            "vae": "wan2.2_vae.safetensors",
            "workflows": {},
        },
        "library": {},
        "mock": {},
    },
    "voice": {"kokoro": {"model_path": "", "voices_path": ""}, "mock": {}},
    "music": {
        "acestep": {"url": "http://127.0.0.1:8001", "timeout_seconds": 1800},
        "library": {"path": ""},
        "none": {},
        "mock": {},
    },
    "editing": {"ffmpeg": {}, "mock": {}},
}

_MOCK_GENERATION = {"script": "mock", "video": "mock", "voice": "mock", "music": "mock"}

PRESETS: dict[str, Any] = {
    "demo": {
        "providers": _MOCK_GENERATION,
        "target_duration": 20,
    },
    "shorts": {
        "aspect_ratio": "9:16",
        "target_duration": 30,
        "content_type": "shorts",
    },
    "square": {"aspect_ratio": "1:1"},
    "youtube-1080p": {"aspect_ratio": "16:9", "resolution": "1080p"},
    "laptop-lite": {
        "providers": {"video": "library", "music": "library"},
        "scene_media": "image",
    },
}


def _content_type(
    tone: str, visual_style: str, mood: str, wpm: int, transition: str, structure: list[str]
) -> dict[str, Any]:
    return {
        "tone": tone,
        "visual_style": visual_style,
        "music_mood": mood,
        "words_per_minute": wpm,
        "transition": transition,
        "structure": structure,
    }


WORKFLOWS: dict[str, dict[str, Any]] = {
    "educational": _content_type(
        "clear and curious, explains one idea per scene",
        "clean illustrative shot, soft even lighting, high detail",
        "light, optimistic, unobtrusive",
        150,
        "fade",
        ["hook", "context", "explanation", "example", "takeaway"],
    ),
    "documentary": _content_type(
        "measured and factual",
        "cinematic documentary footage, natural light, shallow depth of field",
        "atmospheric, serious, slow",
        140,
        "fade",
        ["cold open", "background", "turning point", "consequences", "today"],
    ),
    "storytelling": _content_type(
        "warm narrative voice with a clear arc",
        "painterly cinematic frame, rich colour, consistent characters",
        "emotive, building",
        140,
        "dissolve",
        ["setting", "conflict", "rising action", "climax", "resolution"],
    ),
    "shorts": _content_type(
        "punchy, fast, one strong hook",
        "bold vertical composition, vivid colour, dynamic motion",
        "energetic, upbeat",
        165,
        "slideleft",
        ["hook", "payoff", "call to action"],
    ),
}
