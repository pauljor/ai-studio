"""Validation of script.json, which humans and agents edit by hand."""

from __future__ import annotations

import re
from typing import Any

from ai_video_studio.core.errors import ProjectError

SCENE_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_SCENE_KEYS = {"id", "narration", "visual_prompt", "description", "mood", "estimated_duration"}


def validate_script(data: Any) -> dict[str, Any]:
    """Return a normalised copy, or raise ProjectError listing every problem."""
    if not isinstance(data, dict):
        raise ProjectError("script.json must be a JSON object")
    errors: list[str] = []
    for key in ("title", "language"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            errors.append(f"'{key}' must be a non-empty string")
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
        if unknown := set(scene) - _SCENE_KEYS:
            errors.append(f"{where} has unknown keys: {', '.join(sorted(unknown))}")
        scene_id = scene["id"]
        if not isinstance(scene_id, str) or not SCENE_ID.match(scene_id):
            errors.append(f"{where}.id may only contain letters, digits, '_' and '-'")
        elif scene_id in seen:
            errors.append(f"{where}.id '{scene_id}' is used twice")
        else:
            seen.add(scene_id)
        for key in ("narration", "visual_prompt"):
            if not isinstance(scene.get(key), str) or not scene[key].strip():
                errors.append(f"{where}.{key} must be a non-empty string")
        for key in ("description", "mood"):
            if not isinstance(scene.get(key, ""), str):
                errors.append(f"{where}.{key} must be a string")
        duration = scene.get("estimated_duration", 0)
        if not isinstance(duration, int | float) or duration < 0:
            errors.append(f"{where}.estimated_duration must be a positive number")
        normalised.append(scene)
    if errors:
        raise ProjectError("Invalid script: " + "; ".join(errors))
    allowed = {"title", "language", "mood", "provider", "is_mock"}
    result = {k: v for k, v in data.items() if k in allowed}
    result["scenes"] = normalised
    return result
