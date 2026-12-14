"""Provider registration and construction.

A new provider is registered here, or with no code change by adding
"class": "package.module:ClassName" to its entry in config/providers.json.
"""

from __future__ import annotations

import importlib
from typing import Any

from ai_video_studio.core.errors import ConfigError
from ai_video_studio.providers.base import (
    EditingProvider,
    MusicProvider,
    Provider,
    ScriptProvider,
    SfxProvider,
    VideoProvider,
    VoiceProvider,
)

# Plain `type`: mypy rejects abstract classes as values of dict[str, type[Provider]].
KINDS: dict[str, type] = {
    "script": ScriptProvider,
    "image": VideoProvider,
    "video": VideoProvider,
    "voice": VoiceProvider,
    "music": MusicProvider,
    "sfx": SfxProvider,
    "editing": EditingProvider,
}

_PACKAGE = "ai_video_studio.providers"

_BUILTIN: dict[str, dict[str, str]] = {
    "script": {
        "claude-code": "script.claude_code:ClaudeCodeScriptProvider",
        "manual": "script.manual:ManualScriptProvider",
        "ollama": "script.ollama:OllamaScriptProvider",
        "mock": "script.mock:MockScriptProvider",
    },
    "video": {
        "comfyui": "video.comfyui:ComfyUIVideoProvider",
        "library": "video.library:LibraryVideoProvider",
        "mock": "video.mock:MockVideoProvider",
    },
    "voice": {
        "kokoro": "voice.kokoro:KokoroVoiceProvider",
        "none": "voice.silent:NoVoiceProvider",
        "mock": "voice.mock:MockVoiceProvider",
    },
    "music": {
        "acestep": "music.acestep:AceStepMusicProvider",
        "library": "music.library:LibraryMusicProvider",
        "none": "music.library:NoMusicProvider",
        "mock": "music.mock:MockMusicProvider",
    },
    "sfx": {
        "synth": "sfx:SynthSfxProvider",
        "library": "sfx:LibrarySfxProvider",
        "none": "sfx:NoSfxProvider",
        "mock": "sfx:MockSfxProvider",
    },
    "editing": {
        "ffmpeg": "editing.ffmpeg:FFmpegEditingProvider",
        "mock": "editing.mock:MockEditingProvider",
    },
}


# The separate image slot accepts any visual provider.
_BUILTIN["image"] = _BUILTIN["video"]


def _config_kind(kind: str) -> str:
    return "video" if kind == "image" else kind


def available_names(kind: str, providers_config: dict[str, Any]) -> list[str]:
    configured = {
        name
        for name, options in providers_config.get(_config_kind(kind), {}).items()
        if isinstance(options, dict) and options.get("class")
    }
    return sorted(set(_BUILTIN[kind]) | configured)


def create_provider(kind: str, name: str, providers_config: dict[str, Any]) -> Provider:
    if kind not in KINDS:
        raise ConfigError(f"Unknown provider kind '{kind}'")
    options = dict(providers_config.get(_config_kind(kind), {}).get(name, {}))
    target = options.pop("class", None)
    if target is None:
        if name not in _BUILTIN[kind]:
            raise ConfigError(
                f"Unknown {kind} provider '{name}'",
                f"Available: {', '.join(available_names(kind, providers_config))}",
            )
        target = f"{_PACKAGE}.{_BUILTIN[kind][name]}"
    module_name, _, class_name = str(target).partition(":")
    try:
        cls = getattr(importlib.import_module(module_name), class_name)
    except (ImportError, AttributeError, ValueError) as exc:
        raise ConfigError(f"Cannot load {kind} provider '{name}' from '{target}': {exc}") from exc
    if not (isinstance(cls, type) and issubclass(cls, Provider) and issubclass(cls, KINDS[kind])):
        raise ConfigError(f"'{target}' is not a {KINDS[kind].__name__}")
    provider: Provider = cls(options)
    provider.name = name
    return provider
