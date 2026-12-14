"""Resolve the independent creative choices into the values production code uses.

A visual style may also name its own caption style and music mood. Services read a
Direction; none of them knows the name of a video type, style or storytelling approach, so new
combinations need no new code.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

from ai_video_studio.catalog import Catalog


@dataclass(frozen=True)
class Direction:
    video_type: str
    visual_style: str
    storytelling: str
    labels: dict[str, str]
    audience: str
    tone: str
    narration_direction: str
    words_per_minute: float
    voice_speed: float
    beats: list[str]
    dialogue: bool
    style_prompt: str
    negative_prompt: str
    lighting: str
    camera_movements: list[str]
    color_filter: str
    motion: float
    max_scene_seconds: float
    tail: float
    transition: str
    transition_duration: float
    transition_sound: str
    subtitle: dict[str, Any]
    music_prompt: str
    workflow: str
    stages: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def resolve(settings: dict[str, Any], catalog: Catalog) -> Direction:
    """Explicit settings win; "auto" takes the value from the matching catalog entry."""

    def pick(value: str, fallback: str) -> str:
        return fallback if value == "auto" else value

    video = catalog.get("video_types", settings["video_type"])
    look = catalog.get("visual_styles", settings["visual_style"])
    telling = catalog.get("storytelling", settings["storytelling"])
    structure = catalog.get("structures", pick(settings["structure"], video["structure"]))
    pacing = catalog.get("pacing", pick(settings["pacing"], video["pacing"]))
    grade = catalog.get("color_grades", pick(settings["color_grade"], look["color_grade"]))
    subtitle = catalog.get(
        "subtitle_styles",
        pick(settings["subtitles"]["style"], look.get("subtitle_style") or video["subtitle_style"]),
    )
    if settings["subtitles"]["max_chars"]:
        subtitle["max_chars"] = settings["subtitles"]["max_chars"]
    workflow_id = pick(settings["workflow"], video["workflow"])
    sound = settings["sound_effects"]

    return Direction(
        video_type=settings["video_type"],
        visual_style=settings["visual_style"],
        storytelling=settings["storytelling"],
        labels={
            "video_type": video["label"],
            "visual_style": look["label"],
            "storytelling": telling["label"],
            "structure": structure["label"],
            "pacing": pacing["label"],
        },
        audience=pick(settings["audience"], video["audience"]),
        tone=telling["tone"],
        narration_direction=telling["narration_direction"],
        words_per_minute=telling["words_per_minute"] * pacing["rate"],
        voice_speed=round(min(2.0, max(0.5, settings["voice_speed"] * telling["voice_speed"])), 3),
        beats=list(structure["beats"]),
        dialogue=structure["dialogue"],
        style_prompt=look["prompt"],
        negative_prompt=look["negative_prompt"],
        lighting=look["lighting"],
        camera_movements=list(look["camera_movements"]) or ["static"],
        color_filter=grade["filter"],
        motion=pacing["motion"] if settings["still_zoom"] else 0.0,
        max_scene_seconds=pacing["max_scene_seconds"],
        tail=pacing["tail"],
        transition=pick(settings["transition"]["type"], video["transition"]),
        transition_duration=settings["transition"]["duration"] or pacing["transition_duration"],
        transition_sound=(
            pick(sound["on_transition"], video["transition_sound"]) if sound["enabled"] else ""
        ),
        subtitle=subtitle,
        music_prompt=pick(
            settings["music_style"],
            look.get("music_style") or f"{video['music_style']}, {telling['music_mood']}",
        ),
        workflow=workflow_id,
        stages=list(catalog.get("workflows", workflow_id)["stages"]),
    )
