"""The shared timeline: intro, scenes and outro, timed from the narration."""

from __future__ import annotations

from pathlib import Path

from ai_video_studio.core.errors import ProjectError
from ai_video_studio.models import Scene, Timeline, TimelineScene
from ai_video_studio.services.context import StageContext
from ai_video_studio.services.scene_service import build_timeline
from ai_video_studio.services.storyboard import shots
from ai_video_studio.services.voice_text import voice_hashes
from ai_video_studio.utils.media import wav_duration

INTRO, OUTRO = "intro", "outro"


def voice_file(ctx: StageContext, scene: Scene) -> Path:
    """This scene's narration file, or an error saying what to run."""
    task_id = f"voice:{scene.id}"
    if not any(ctx.tasks.is_current(task_id, h) for h in voice_hashes(ctx, scene)):
        raise ProjectError(
            f"Narration for {scene.id} is missing or out of date",
            f"Run: python -m ai_video_studio generate-voice --project {ctx.project.id}",
        )
    return ctx.tasks.outputs(task_id)[0]


def card_title(ctx: StageContext, part: str) -> str:
    title = str(ctx.settings[part]["title"])
    return ctx.script.title if title == "auto" else title


def timeline(ctx: StageContext) -> Timeline:
    direction = ctx.direction
    overlap = 0.0 if direction.transition == "none" else direction.transition_duration
    parts: list[TimelineScene] = []
    holds: list[float] = []

    def card(kind: str) -> None:
        if ctx.settings[kind]["title"] or ctx.settings[kind]["asset"]:
            parts.append(
                TimelineScene(kind, 0, 0, 0, 0, transition=direction.transition,
                              overlap=overlap, kind=kind)
            )  # fmt: skip
            holds.append(float(ctx.settings[kind]["seconds"]))

    card(INTRO)
    for shot in shots(ctx):
        scene = shot.scene
        transition = scene.transition or direction.transition
        parts.append(
            TimelineScene(
                scene.id,
                0,
                0,
                0,
                wav_duration(voice_file(ctx, scene)),
                transition=transition,
                overlap=0.0 if transition == "none" else direction.transition_duration,
                movement=shot.movement,
            )
        )
        holds.append(scene.hold)
    card(OUTRO)
    fps = int(ctx.settings["fps"])
    return build_timeline(parts, fps, holds, direction.tail)
