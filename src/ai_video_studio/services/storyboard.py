"""Turn a script plus the creative direction into a shot-by-shot storyboard.

Edit script.json to change a shot; storyboard.json is derived from it.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

from ai_video_studio.models import Scene
from ai_video_studio.services.context import StageContext

NEGATIVE_PROMPT = "text, subtitles, watermark, logo, blurry, low quality, distorted, deformed"


@dataclass(frozen=True)
class Shot:
    scene: Scene
    prompt: str
    negative_prompt: str
    movement: str
    media: str  # image | video | image-to-video | asset
    estimated_duration: float
    references: list[Path] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            **asdict(self.scene),
            "prompt": self.prompt,
            "negative_prompt": self.negative_prompt,
            "camera_movement": self.movement,
            "media": self.media,
            "estimated_duration": self.estimated_duration,
            "references": [str(p) for p in self.references],
        }


def estimate_duration(text: str, words_per_minute: float = 150) -> float:
    words = max(len(text.split()), len(text) // 6)  # covers scripts without spaces
    return round(max(2.0, words / words_per_minute * 60 + 0.8), 2)


def _join(parts: list[str]) -> str:
    """Comma-join, dropping empty parts and ones already said."""
    result: list[str] = []
    for part in parts:
        part = part.strip().rstrip(".,; ")
        if part and not any(part.lower() in kept.lower() for kept in result):
            result.append(part)
    return ", ".join(result)


def build_shot(ctx: StageContext, scene: Scene, index: int) -> Shot:
    direction = ctx.direction
    references = []
    cast = []
    for character_id in scene.characters:
        character = ctx.character(character_id)
        cast.append(f"{character.get('name', character_id)}: {character.get('description', '')}")
        if character.get("reference"):
            references.append(ctx.file_for(character["reference"]))
    place = ctx.environment(scene.environment)
    if place.get("reference"):
        references.append(ctx.file_for(place["reference"]))
    prompt = _join(
        [
            scene.visual_prompt,
            scene.subject,
            *cast,
            place.get("description", ""),
            scene.visual_direction,
            scene.camera_angle,
            scene.lighting or direction.lighting,
            scene.mood,
            direction.style_prompt,
        ]
    )
    media = "asset" if scene.asset else scene.media or ctx.settings["scene_media"]
    moves = direction.camera_movements
    return Shot(
        scene=scene,
        prompt=prompt,
        negative_prompt=_join([NEGATIVE_PROMPT, direction.negative_prompt]),
        movement=scene.camera_movement or moves[index % len(moves)],
        media=media,
        estimated_duration=max(
            scene.hold,
            scene.estimated_duration
            or estimate_duration(
                scene.spoken_text or scene.overlay_text, direction.words_per_minute
            ),
        ),
        references=references,
    )


def shots(ctx: StageContext) -> list[Shot]:
    return [build_shot(ctx, scene, i) for i, scene in enumerate(ctx.script.scenes)]
