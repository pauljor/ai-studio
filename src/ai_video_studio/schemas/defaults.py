"""Built-in defaults. `init` writes these to config/.

"auto" (or 0 for numbers) means: decide from the chosen video type, visual style,
storytelling approach or hardware profile.
"""

from __future__ import annotations

from typing import Any

SETTINGS: dict[str, Any] = {
    # Creative direction: independent choices from the catalog.
    "video_type": "educational",
    "visual_style": "chalkboard",
    "storytelling": "documentary-narration",
    "structure": "auto",
    "pacing": "auto",
    "audience": "auto",
    "color_grade": "auto",
    "workflow": "auto",
    # Output
    "language": "en-us",
    "aspect_ratio": "16:9",
    "resolution": "720p",
    "fps": 30,
    "output_format": "mp4",
    "target_duration": 60,
    # Voice and audio
    "voice": "af_heart",
    "voice_speed": 1.0,
    "music_style": "auto",
    "audio": {"music_volume_db": -18, "ducking": True, "target_lufs": -16},
    "sound_effects": {"enabled": True, "volume_db": -10, "on_transition": "auto"},
    # Picture and editing
    "scene_media": "video",
    "still_zoom": True,
    "transition": {"type": "auto", "duration": 0},
    "subtitles": {
        "formats": ["srt", "ass"],
        "burn_in": True,
        "style": "auto",
        "max_chars": 0,
        "speaker_names": True,
    },
    "intro": {"title": "", "seconds": 2.5, "asset": ""},
    "outro": {"title": "", "seconds": 2.5, "asset": ""},
    "logo": {"asset": "", "position": "top-right", "scale": 0.1},
    # Storage
    "output_dir": "output",
    "projects_dir": "projects",
    "assets_dir": "assets/library",
    # Execution
    "providers": {
        "script": "claude-code",
        "image": "",
        "video": "comfyui",
        "voice": "kokoro",
        "music": "acestep",
        "sfx": "synth",
        "editing": "ffmpeg",
    },
    "fallbacks": {"script": [], "image": [], "video": [], "voice": [], "music": []},
    "retries": 1,
    "hardware": {
        "profile": "auto",
        "encoder": "auto",
        "threads": 0,
        "max_generation_width": 0,
        "max_generation_height": 0,
        "max_clip_seconds": 0,
    },
}

PROVIDERS: dict[str, Any] = {
    "script": {
        "claude-code": {},
        "manual": {},
        "ollama": {"url": "http://127.0.0.1:11434", "model": "", "timeout_seconds": 900},
        "mock": {},
    },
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
    "voice": {"kokoro": {"model_path": "", "voices_path": ""}, "none": {}, "mock": {}},
    "music": {
        "acestep": {"url": "http://127.0.0.1:8001", "timeout_seconds": 1800},
        "library": {"path": ""},
        "none": {},
        "mock": {},
    },
    "sfx": {"synth": {}, "library": {}, "none": {}, "mock": {}},
    "editing": {"ffmpeg": {}, "mock": {}},
}

PRESETS: dict[str, Any] = {}  # built-in presets live in the catalog
