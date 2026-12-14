"""Validation of script.json, which humans, agents and the UI edit."""

from __future__ import annotations

import re
from typing import Any

from ai_video_studio.core.errors import ProjectError
from ai_video_studio.schemas.config import MOVEMENTS, TRANSITIONS

SCENE_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
TEXT_KEYS = (
    "narration", "visual_prompt", "description", "mood", "beat", "subject", "environment",
    "visual_direction", "camera_angle", "camera_movement", "lighting", "transition",
    "overlay_text", "background_audio", "media", "visual_provider", "asset",
    "source_image",
)  # fmt: skip
LIST_KEYS = ("characters", "sound_effects")
NUMBER_KEYS = ("estimated_duration", "hold")
_SCENE_KEYS = {"id", "dialogue", *TEXT_KEYS, *LIST_KEYS, *NUMBER_KEYS}
_CHOICES = {
    "camera_movement": MOVEMENTS,
    "transition": TRANSITIONS,
    "media": ("image", "video"),
}


def _check_scene(scene: dict[str, Any], where: str, errors: list[str]) -> None:
    if unknown := set(scene) - _SCENE_KEYS:
        errors.append(f"{where} has unknown keys: {', '.join(sorted(unknown))}")
    for key in TEXT_KEYS:
        if not isinstance(scene.get(key, ""), str):
            errors.append(f"{where}.{key} must be a string")
    for key in LIST_KEYS:
        value = scene.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            errors.append(f"{where}.{key} must be a list of names")
    for key in NUMBER_KEYS:
        value = scene.get(key, 0)
        if not isinstance(value, int | float) or not 0 <= value <= 600:
            errors.append(f"{where}.{key} must be a number of seconds")
    for key, options in _CHOICES.items():
        if scene.get(key) and scene[key] not in options:
            errors.append(f"{where}.{key} must be one of {', '.join(options)}")
    dialogue = scene.get("dialogue", [])
    if not isinstance(dialogue, list) or not all(
        isinstance(d, dict)
        and set(d) == {"character", "line"}
        and all(isinstance(v, str) and v.strip() for v in d.values())
        for d in dialogue
    ):
        errors.append(f"{where}.dialogue must be a list of {{character, line}}")


def validate_script(data: Any) -> dict[str, Any]:
    """Return a normalised copy, or raise ProjectError listing every problem."""
    if not isinstance(data, dict):
        raise ProjectError("script.json must be a JSON object")
    errors: list[str] = []
    for key in ("title", "language"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            errors.append(f"'{key}' must be a non-empty string")
    characters = data.get("characters", {})
    if not isinstance(characters, dict) or not all(
        isinstance(c, dict) and all(isinstance(v, str) for v in c.values())
        for c in characters.values()
    ):
        errors.append("'characters' must map an id to {name, description, voice}")
    scenes = data.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        errors.append("'scenes' must be a non-empty list")
        scenes = []
    seen: set[str] = set()
    normalised = []
    for number, scene in enumerate(scenes, start=1):
        where = f"scenes[{number - 1}]"
        if not isinstance(scene, dict):
            errors.append(f"{where} must be an object")
            continue
        scene = {"id": f"scene_{number:03d}", **scene}
        scene_id = scene["id"]
        if not isinstance(scene_id, str) or not SCENE_ID.match(scene_id):
            errors.append(f"{where}.id may only contain letters, digits, '_' and '-'")
        elif scene_id in seen:
            errors.append(f"{where}.id '{scene_id}' is used twice")
        else:
            seen.add(scene_id)
        _check_scene(scene, where, errors)
        spoken = any(str(scene.get(k, "")).strip() for k in ("narration", "overlay_text"))
        if not spoken and not scene.get("dialogue"):
            errors.append(f"{where} needs narration, dialogue or overlay_text")
        if not any(str(scene.get(k, "")).strip() for k in ("visual_prompt", "asset")):
            errors.append(f"{where}.visual_prompt must be a non-empty string")
        normalised.append(scene)
    if errors:
        raise ProjectError("Invalid script: " + "; ".join(errors))
    allowed = {"title", "language", "mood", "provider", "is_mock", "characters"}
    result = {k: v for k, v in data.items() if k in allowed}
    result["scenes"] = normalised
    return result
