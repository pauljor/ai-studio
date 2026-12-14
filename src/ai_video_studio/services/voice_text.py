"""What each scene says, in which voice."""

from __future__ import annotations

from dataclasses import dataclass

from ai_video_studio.models import Scene
from ai_video_studio.providers.base import Provider
from ai_video_studio.services.context import StageContext
from ai_video_studio.utils.files import fingerprint


@dataclass(frozen=True)
class Line:
    speaker: str  # "" for the narrator
    text: str
    voice: str


def lines(ctx: StageContext, scene: Scene) -> list[Line]:
    narrator = str(ctx.settings["voice"])
    result = [Line("", scene.narration, narrator)] if scene.narration.strip() else []
    for item in scene.dialogue:
        character = ctx.character(item.character)
        result.append(
            Line(
                character.get("name", item.character),
                item.line,
                character.get("voice") or narrator,
            )
        )
    return result


def voice_hash(ctx: StageContext, scene: Scene, provider: Provider) -> str:
    spoken = [(x.speaker, x.text, x.voice) for x in lines(ctx, scene)]
    return fingerprint(
        provider.cache_key(),
        spoken or [scene.overlay_text, scene.hold],
        ctx.settings["language"],
        ctx.direction.voice_speed,
    )


def voice_hashes(ctx: StageContext, scene: Scene) -> list[str]:
    """One per provider that may legitimately have produced the audio."""
    return [voice_hash(ctx, scene, p) for p in ctx.chain("voice")]
