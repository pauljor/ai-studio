"""Catalog of independent creative and production choices.

Each entry is one JSON file: built-ins ship in `data/`, and files under
`<studio>/library/<kind>/` add entries or override individual keys. Adding a new
style, storytelling approach or workflow needs no code.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from ai_video_studio.core.errors import ConfigError
from ai_video_studio.utils.files import read_json, write_json

BUILTIN = Path(__file__).parent / "data"
ENTRY_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_NUM = (int, float)

# kind -> required keys and their types
SCHEMAS: dict[str, dict[str, Any]] = {
    "video_types": {"label": str, "structure": str, "pacing": str, "subtitle_style": str,
                    "transition": str, "music_style": str, "audience": str,
                    "transition_sound": str, "workflow": str},
    "visual_styles": {"label": str, "prompt": str, "negative_prompt": str, "lighting": str,
                      "color_grade": str, "camera_movements": list},
    "storytelling": {"label": str, "tone": str, "narration_direction": str,
                     "words_per_minute": _NUM, "voice_speed": _NUM, "music_mood": str},
    "structures": {"label": str, "beats": list, "dialogue": bool},
    "pacing": {"label": str, "rate": _NUM, "transition_duration": _NUM, "tail": _NUM,
               "max_scene_seconds": _NUM, "motion": _NUM},
    "subtitle_styles": {"label": str, "font": str, "size": _NUM, "bold": bool, "color": str,
                        "outline_color": str, "outline": _NUM, "box": bool, "position": str,
                        "uppercase": bool, "max_chars": int},
    "color_grades": {"label": str, "filter": str},
    "hardware": {"label": str, "max_generation_width": int, "max_generation_height": int,
                 "max_clip_seconds": _NUM, "encoder": str},
    "workflows": {"label": str, "stages": list},
    "presets": {"description": str, "settings": dict},
    "characters": {"name": str, "description": str},
    "environments": {"name": str, "description": str},
}  # fmt: skip
KINDS = tuple(SCHEMAS)

# Colour grades become FFmpeg filter chains, so only picture-adjusting filters are accepted.
_GRADE_FILTERS = {
    "eq", "hue", "curves", "colorbalance", "colorchannelmixer", "vignette", "noise",
    "unsharp", "gblur",
}  # fmt: skip


class Catalog:
    def __init__(self, user_dir: Path) -> None:
        self.user_dir = user_dir

    def _check_kind(self, kind: str) -> None:
        if kind not in SCHEMAS:
            raise ConfigError(f"Unknown catalog kind '{kind}'", f"Kinds: {', '.join(KINDS)}")

    def ids(self, kind: str) -> list[str]:
        self._check_kind(kind)
        found = {
            path.stem
            for base in (BUILTIN, self.user_dir)
            for path in (base / kind).glob("*.json")
            if ENTRY_ID.match(path.stem)
        }
        return sorted(found)

    def is_builtin(self, kind: str, entry_id: str) -> bool:
        return (BUILTIN / kind / f"{entry_id}.json").is_file()

    def is_user(self, kind: str, entry_id: str) -> bool:
        return (self.user_dir / kind / f"{entry_id}.json").is_file()

    def get(self, kind: str, entry_id: str) -> dict[str, Any]:
        self._check_kind(kind)
        paths = [
            path
            for base in (BUILTIN, self.user_dir)
            if (path := base / kind / f"{entry_id}.json").is_file()
        ]
        if not ENTRY_ID.match(entry_id) or not paths:
            raise ConfigError(
                f"Unknown {kind.replace('_', ' ')} entry '{entry_id}'",
                f"Available: {', '.join(self.ids(kind)) or 'none'}",
            )
        entry: dict[str, Any] = {}
        for path in paths:
            try:
                data = read_json(path)
            except (OSError, json.JSONDecodeError) as exc:
                raise ConfigError(f"Cannot read {path}: {exc}") from exc
            if not isinstance(data, dict):
                raise ConfigError(f"{path} must contain a JSON object")
            entry.update(data)
        self.validate(kind, entry_id, entry)
        return entry

    def validate(self, kind: str, entry_id: str, entry: dict[str, Any]) -> None:
        problems = []
        for key, expected in SCHEMAS[kind].items():
            value = entry.get(key)
            if key not in entry:
                problems.append(f"missing '{key}'")
            elif (isinstance(value, bool) and expected is not bool) or not isinstance(
                value, expected
            ):
                problems.append(f"'{key}' has the wrong type")
        if kind == "color_grades" and not problems:
            names = {part.split("=")[0] for part in entry["filter"].split(",") if part}
            if bad := names - _GRADE_FILTERS:
                problems.append(f"filter may not use {', '.join(sorted(bad))}")
            if any(c in entry["filter"] for c in ";[]"):
                problems.append("filter must be a single chain")
        if problems:
            raise ConfigError(f"Invalid {kind} entry '{entry_id}': {'; '.join(problems)}")

    def save(self, kind: str, entry_id: str, data: dict[str, Any]) -> Path:
        self._check_kind(kind)
        if not ENTRY_ID.match(entry_id):
            raise ConfigError(f"'{entry_id}' is not a valid name (a-z, 0-9, '-' and '_')")
        self.validate(kind, entry_id, data)
        path = self.user_dir / kind / f"{entry_id}.json"
        write_json(path, data)
        return path

    def delete(self, kind: str, entry_id: str) -> None:
        self._check_kind(kind)
        if not ENTRY_ID.match(entry_id) or not self.is_user(kind, entry_id):
            raise ConfigError(
                f"'{entry_id}' is not one of your {kind}; built-ins cannot be deleted"
            )
        (self.user_dir / kind / f"{entry_id}.json").unlink()
