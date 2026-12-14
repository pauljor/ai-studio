"""Load, merge and validate configuration."""

from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

from ai_video_studio.catalog import Catalog
from ai_video_studio.core.errors import ConfigError
from ai_video_studio.schemas import defaults
from ai_video_studio.utils.files import read_json

ASPECT_RATIOS = ("16:9", "9:16", "1:1", "4:5")
RESOLUTIONS = {"480p": 480, "720p": 720, "1080p": 1080, "1440p": 1440}
SCENE_MEDIA = ("video", "image", "image-to-video")
OUTPUT_FORMATS = ("mp4", "webm", "mov")
TRANSITIONS = ("none", "fade", "dissolve", "wipeleft", "wiperight", "slideleft", "slideright",
               "slideup", "slidedown", "fadeblack", "fadewhite", "circleopen")  # fmt: skip
MOVEMENTS = ("static", "zoom-in", "zoom-out", "pan-left", "pan-right", "pan-up", "pan-down")
ENCODERS = ("auto", "libx264", "h264_nvenc", "h264_qsv")
CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right")
PROVIDER_KINDS = ("script", "image", "video", "voice", "music", "sfx", "editing")

# settings key (dotted) -> catalog kind; "auto" is resolved later from the direction
CATALOG_SETTINGS = {
    "video_type": "video_types",
    "visual_style": "visual_styles",
    "storytelling": "storytelling",
    "structure": "structures",
    "pacing": "pacing",
    "color_grade": "color_grades",
    "workflow": "workflows",
    "subtitles.style": "subtitle_styles",
    "hardware.profile": "hardware",
}

# Settings from earlier versions.
_LEGACY_CONTENT_TYPES = {
    "educational": {"video_type": "educational", "storytelling": "documentary-narration"},
    "documentary": {"video_type": "documentary", "storytelling": "third-person"},
    "storytelling": {"video_type": "storytelling", "storytelling": "cinematic-narrative"},
    "shorts": {"video_type": "entertainment", "storytelling": "conversational"},
}


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def migrate_settings(settings: dict[str, Any]) -> dict[str, Any]:
    """Translate keys from earlier versions. Returns a new dict."""
    result = copy.deepcopy(settings)
    if "content_type" in result:
        legacy = result.pop("content_type")
        for key, value in _LEGACY_CONTENT_TYPES.get(legacy, {}).items():
            result.setdefault(key, value)
    return result


def get_path(settings: dict[str, Any], dotted: str) -> Any:
    value: Any = settings
    for part in dotted.split("."):
        value = value[part]
    return value


def parse_assignment(text: str) -> dict[str, Any]:
    """'transition.type=none' -> {'transition': {'type': 'none'}}, typed like the default."""
    key, separator, raw = text.partition("=")
    if not separator:
        raise ConfigError(f"Expected key=value, got '{text}'")
    parts = key.strip().split(".")
    template: Any = defaults.SETTINGS
    for part in parts:
        if not isinstance(template, dict) or part not in template:
            raise ConfigError(f"Unknown setting '{key}'")
        template = template[part]
    value: Any = raw.strip()
    if isinstance(template, bool):
        if value.lower() not in ("true", "false"):
            raise ConfigError(f"'{key}' must be true or false")
        value = value.lower() == "true"
    elif isinstance(template, int | float):
        try:
            number = float(value)
        except ValueError:
            raise ConfigError(f"'{key}' must be a number") from None
        value = int(number) if number.is_integer() else number
    elif isinstance(template, list):
        value = [item.strip() for item in value.split(",") if item.strip()]
    elif isinstance(template, dict):
        raise ConfigError(f"'{key}' is a group; set one of {', '.join(template)}")
    for part in reversed(parts):
        value = {part: value}
    return dict(value)


def resolution_for(aspect_ratio: str, resolution: str) -> tuple[int, int]:
    """`resolution` names the short edge."""
    short = RESOLUTIONS[resolution]
    wide = short * 16 // 9 // 2 * 2
    return {
        "16:9": (wide, short),
        "9:16": (short, wide),
        "1:1": (short, short),
        "4:5": (short, short * 5 // 4),
    }[aspect_ratio]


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
            elif isinstance(value, list) and not all(isinstance(v, str) for v in value):
                errors.append(f"'{prefix}{key}' must be a list of names")

    unknown_keys(settings, defaults.SETTINGS, "")
    missing = set(defaults.SETTINGS) - set(settings)
    errors.extend(f"missing setting '{key}'" for key in sorted(missing))
    if errors:
        raise ConfigError("Invalid settings: " + "; ".join(errors))

    def choice(name: str, value: Any, options: Any) -> None:
        if value not in options:
            errors.append(f"'{name}' must be one of {', '.join(options)} (got {value!r})")

    def bounded(name: str, low: float, high: float, *, auto: bool = False) -> None:
        value = get_path(settings, name)
        if not (auto and value == 0) and not low <= value <= high:
            errors.append(f"'{name}' must be between {low} and {high} (got {value})")

    choice("aspect_ratio", settings["aspect_ratio"], ASPECT_RATIOS)
    choice("resolution", settings["resolution"], tuple(RESOLUTIONS))
    choice("scene_media", settings["scene_media"], SCENE_MEDIA)
    choice("output_format", settings["output_format"], OUTPUT_FORMATS)
    choice("transition.type", settings["transition"]["type"], ("auto", *TRANSITIONS))
    choice("hardware.encoder", settings["hardware"]["encoder"], ENCODERS)
    choice("logo.position", settings["logo"]["position"], CORNERS)
    for fmt in settings["subtitles"]["formats"]:
        choice("subtitles.formats", fmt, ("srt", "ass"))
    bounded("fps", 12, 60)
    bounded("target_duration", 5, 1800)
    bounded("voice_speed", 0.5, 2.0)
    bounded("retries", 0, 5)
    bounded("logo.scale", 0.02, 0.4)
    bounded("intro.seconds", 0.5, 20)
    bounded("outro.seconds", 0.5, 20)
    bounded("transition.duration", 0.1, 2.0, auto=True)
    bounded("subtitles.max_chars", 12, 80, auto=True)
    bounded("hardware.max_clip_seconds", 1, 30, auto=True)
    for kind in PROVIDER_KINDS:
        if kind != "image" and not settings["providers"].get(kind):
            errors.append(f"'providers.{kind}' must name a provider")
    for kind, names in settings["fallbacks"].items():
        if "mock" in names:
            errors.append(f"'fallbacks.{kind}' must not contain 'mock'")
    if errors:
        raise ConfigError("Invalid settings: " + "; ".join(errors))


@dataclass
class Config:
    root: Path
    settings: dict[str, Any]
    providers: dict[str, Any]
    presets: dict[str, Any]  # legacy flat presets from config/presets.json

    def path(self, value: str) -> Path:
        candidate = Path(value)
        return candidate if candidate.is_absolute() else self.root / candidate

    @property
    def projects_dir(self) -> Path:
        return self.path(self.settings["projects_dir"])

    @property
    def output_dir(self) -> Path:
        return self.path(os.environ.get("AIVS_OUTPUT_DIR") or self.settings["output_dir"])

    @property
    def assets_dir(self) -> Path:
        return self.path(self.settings["assets_dir"])

    @cached_property
    def catalog(self) -> Catalog:
        return Catalog(self.root / "library")

    def validate(self, settings: dict[str, Any]) -> None:
        """Types and ranges, plus every catalog reference."""
        validate_settings(settings)
        for key, kind in CATALOG_SETTINGS.items():
            value = get_path(settings, key)
            if value != "auto":
                self.catalog.get(kind, value)

    def preset_names(self) -> list[str]:
        return sorted(set(self.catalog.ids("presets")) | set(self.presets))

    def preset_settings(self, name: str) -> dict[str, Any]:
        if name in self.presets:
            return migrate_settings(self.presets[name])
        if name not in self.catalog.ids("presets"):
            raise ConfigError(
                f"Unknown preset '{name}'", f"Available: {', '.join(self.preset_names())}"
            )
        return migrate_settings(self.catalog.get("presets", name)["settings"])

    def apply_preset(self, settings: dict[str, Any], name: str) -> dict[str, Any]:
        return deep_merge(settings, self.preset_settings(name))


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

    def layer(filename: str) -> dict[str, Any]:
        path = root / "config" / filename
        return _read(path) if path.is_file() else {}

    settings = deep_merge(defaults.SETTINGS, migrate_settings(layer("settings.json")))
    config = Config(
        root=root,
        settings=settings,
        providers=deep_merge(defaults.PROVIDERS, layer("providers.json")),
        presets=layer("presets.json"),
    )
    config.validate(settings)
    return config


def find_root(start: Path) -> Path:
    """Nearest ancestor holding config/settings.json, else `start`."""
    if env := os.environ.get("AIVS_HOME"):
        return Path(env).resolve()
    start = start.resolve()
    for candidate in (start, *start.parents):
        if (candidate / "config" / "settings.json").is_file():
            return candidate
    return start
