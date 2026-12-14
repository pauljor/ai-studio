"""Load, merge and validate configuration."""

from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ai_video_studio.core.errors import ConfigError
from ai_video_studio.schemas import defaults
from ai_video_studio.utils.files import read_json

ASPECT_RATIOS = ("16:9", "9:16", "1:1")
RESOLUTIONS = {"720p": 720, "1080p": 1080}
SCENE_MEDIA = ("video", "image", "image-to-video")
TRANSITIONS = ("none", "fade", "dissolve", "wipeleft", "wiperight", "slideleft", "slideright")
ENCODERS = ("libx264", "h264_nvenc", "h264_qsv")
PROVIDER_KINDS = ("script", "video", "voice", "music", "editing")


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def resolution_for(aspect_ratio: str, resolution: str) -> tuple[int, int]:
    short = RESOLUTIONS[resolution]
    long = short * 16 // 9
    return {"16:9": (long, short), "9:16": (short, long), "1:1": (short, short)}[aspect_ratio]


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def validate_settings(settings: dict[str, Any]) -> None:
    """Raise ConfigError listing every problem found."""
    errors: list[str] = []

    def unknown_keys(data: dict[str, Any], template: dict[str, Any], prefix: str) -> None:
        for key, value in data.items():
            if key not in template:
                errors.append(f"unknown setting '{prefix}{key}'")
            elif isinstance(template[key], dict):
                if not isinstance(value, dict):
                    errors.append(f"'{prefix}{key}' must be an object")
                else:
                    unknown_keys(value, template[key], f"{prefix}{key}.")
            elif _is_number(template[key]):
                if not _is_number(value):
                    errors.append(f"'{prefix}{key}' must be a number")
            elif not isinstance(value, type(template[key])):
                errors.append(f"'{prefix}{key}' must be of type {type(template[key]).__name__}")

    unknown_keys(settings, defaults.SETTINGS, "")
    missing = set(defaults.SETTINGS) - set(settings)
    errors.extend(f"missing setting '{key}'" for key in sorted(missing))
    if errors:
        raise ConfigError("Invalid settings: " + "; ".join(errors))

    def choice(name: str, value: Any, options: Any) -> None:
        if value not in options:
            errors.append(f"'{name}' must be one of {', '.join(options)} (got {value!r})")

    def bounded(name: str, value: float, low: float, high: float) -> None:
        if not low <= value <= high:
            errors.append(f"'{name}' must be between {low} and {high} (got {value})")

    choice("aspect_ratio", settings["aspect_ratio"], ASPECT_RATIOS)
    choice("resolution", settings["resolution"], tuple(RESOLUTIONS))
    choice("scene_media", settings["scene_media"], SCENE_MEDIA)
    choice("transition.type", settings["transition"]["type"], TRANSITIONS)
    choice("hardware.encoder", settings["hardware"]["encoder"], ENCODERS)
    for fmt in settings["subtitles"]["formats"]:
        choice("subtitles.formats", fmt, ("srt", "ass"))
    bounded("fps", settings["fps"], 12, 60)
    bounded("target_duration", settings["target_duration"], 5, 1800)
    bounded("voice_speed", settings["voice_speed"], 0.5, 2.0)
    bounded("transition.duration", settings["transition"]["duration"], 0.1, 2.0)
    bounded("subtitles.max_chars", settings["subtitles"]["max_chars"], 16, 80)
    bounded("hardware.max_clip_seconds", settings["hardware"]["max_clip_seconds"], 1, 30)
    for kind in PROVIDER_KINDS:
        if not settings["providers"].get(kind):
            errors.append(f"'providers.{kind}' must name a provider")
    if errors:
        raise ConfigError("Invalid settings: " + "; ".join(errors))


@dataclass
class Config:
    root: Path
    settings: dict[str, Any]
    providers: dict[str, Any]
    presets: dict[str, Any]

    def path(self, value: str) -> Path:
        candidate = Path(value)
        return candidate if candidate.is_absolute() else self.root / candidate

    @property
    def projects_dir(self) -> Path:
        return self.path(self.settings["projects_dir"])

    @property
    def output_dir(self) -> Path:
        return self.path(os.environ.get("AIVS_OUTPUT_DIR") or self.settings["output_dir"])

    def apply_preset(self, settings: dict[str, Any], name: str) -> dict[str, Any]:
        if name not in self.presets:
            raise ConfigError(f"Unknown preset '{name}'", f"Available: {', '.join(self.presets)}")
        return deep_merge(settings, self.presets[name])

    def content_type(self, name: str) -> dict[str, Any]:
        base = defaults.WORKFLOWS.get(name)
        path = self.root / "workflows" / name / "workflow.json"
        if path.is_file():
            data = _read(path)
            return deep_merge(base or defaults.WORKFLOWS["educational"], data)
        if base is None:
            raise ConfigError(f"Unknown content type '{name}'", f"Expected {path}")
        return copy.deepcopy(base)


def _read(path: Path) -> dict[str, Any]:
    try:
        data = read_json(path)
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"Cannot read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must contain a JSON object")
    return data


def load_config(root: Path) -> Config:
    """Merge the files under root/config over the built-in defaults."""

    def layer(filename: str, base: dict[str, Any]) -> dict[str, Any]:
        path = root / "config" / filename
        return deep_merge(base, _read(path)) if path.is_file() else copy.deepcopy(base)

    settings = layer("settings.json", defaults.SETTINGS)
    validate_settings(settings)
    return Config(
        root=root,
        settings=settings,
        providers=layer("providers.json", defaults.PROVIDERS),
        presets=layer("presets.json", defaults.PRESETS),
    )


def find_root(start: Path) -> Path:
    """Nearest ancestor holding config/settings.json, else `start`."""
    if env := os.environ.get("AIVS_HOME"):
        return Path(env).resolve()
    start = start.resolve()
    for candidate in (start, *start.parents):
        if (candidate / "config" / "settings.json").is_file():
            return candidate
    return start
