"""The stages: what each does, what it needs, and whether it is up to date."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ai_video_studio.core.errors import AwaitingInputError, ProjectError, StudioError
from ai_video_studio.core.project_manager import now
from ai_video_studio.models import StageState
from ai_video_studio.services import (
    audio_service,
    export_service,
    planning,
    qa_service,
    rendering_service,
    scene_service,
    subtitle_service,
)
from ai_video_studio.services.context import StageContext
from ai_video_studio.services.storyboard import shots
from ai_video_studio.services.timeline import timeline
from ai_video_studio.services.voice_text import voice_hashes
from ai_video_studio.utils.files import read_json


@dataclass(frozen=True)
class Stage:
    name: str
    run: Callable[[StageContext], None]
    requires: tuple[str, ...]
    current: Callable[[StageContext], bool] | None = None  # None: cheap, simply reruns


def _storyboard_current(ctx: StageContext) -> bool:
    path = ctx.directory / "storyboard.json"
    return path.is_file() and read_json(path) == planning.storyboard(ctx)


def _visuals_current(ctx: StageContext) -> bool:
    return all(scene_service.visual_current(ctx, s) for s in shots(ctx))


def _voice_current(ctx: StageContext) -> bool:
    for scene in ctx.script.scenes:
        task_id = f"voice:{scene.id}"
        if not any(ctx.tasks.is_current(task_id, h) for h in voice_hashes(ctx, scene)):
            return False
    audio_service.narration_file(ctx)
    return True


def _audio_current(ctx: StageContext) -> bool:
    audio_service.music_file(ctx)
    audio_service.sound_cues(ctx, timeline(ctx))
    return True


def _subtitles_current(ctx: StageContext) -> bool:
    return ctx.tasks.is_current("subtitles", subtitle_service.subtitle_hash(ctx))


def _compose_current(ctx: StageContext) -> bool:
    return bool(rendering_service.clips(ctx, timeline(ctx)))


def _assembly_current(ctx: StageContext) -> bool:
    return ctx.tasks.is_current("assembly", rendering_service.assembly_hash(ctx))


def _qa_current(ctx: StageContext) -> bool:
    return _assembly_current(ctx) and ctx.tasks.is_current("qa", qa_service.qa_hash(ctx))


def _export_current(ctx: StageContext) -> bool:
    record = ctx.project.tasks.get("export")
    ready = _assembly_current(ctx) and record is not None and record.status == "completed"
    return ready and record is not None and record.updated_at >= ctx.project.tasks[
        "assembly"
    ].updated_at  # fmt: skip


def _script_current(ctx: StageContext) -> bool:
    return (ctx.directory / "script.json").is_file()


STAGES: dict[str, Stage] = {
    s.name: s
    for s in (
        Stage("requirements", planning.run_requirements, ()),
        Stage("script", planning.run_script, ("requirements",), _script_current),
        Stage("script-check", planning.run_script_check, ("script",)),
        Stage("storyboard", planning.run_storyboard, ("script",), _storyboard_current),
        Stage("storyboard-check", planning.run_storyboard_check, ("storyboard",)),
        Stage("asset-plan", planning.run_asset_plan, ("storyboard",)),
        Stage("visuals", scene_service.run_visuals, ("storyboard",), _visuals_current),
        Stage("voice", audio_service.run_voice, ("script",), _voice_current),
        Stage("audio", audio_service.run_audio, ("voice",), _audio_current),
        Stage("subtitles", subtitle_service.run_subtitles, ("voice",), _subtitles_current),
        Stage("compose", rendering_service.run_compose, ("visuals", "voice"), _compose_current),
        Stage(
            "assembly",
            rendering_service.run_assembly,
            ("compose", "audio", "subtitles"),
            _assembly_current,
        ),
        Stage("qa", qa_service.run_qa, ("assembly",), _qa_current),
        Stage("export", export_service.run_export, ("assembly",), _export_current),
    )
}
# "input" is recorded when the project is created.
ALL_STAGES = ("input", *STAGES)


def select(order: Sequence[str], start: str = "", end: str = "") -> list[str]:
    """The part of a workflow from `start` to `end`, inclusive."""
    names = list(order)
    for name in (start, end):
        if name and name not in names:
            raise ProjectError(
                f"Stage '{name}' is not in this workflow", f"Stages: {', '.join(names)}"
            )
    first = names.index(start) if start else 0
    last = names.index(end) + 1 if end else len(names)
    return names[first:last]


def stage_status(ctx: StageContext) -> list[tuple[str, str]]:
    """(stage, status) for the project's workflow, without running anything.

    Status is done, pending, stale (done before, inputs changed since), failed or waiting.
    """
    result = []
    for name in ctx.direction.stages:
        stage = STAGES[name]
        state = ctx.project.stages.get(name)
        status = "pending"
        if state and state.status in ("failed", "waiting", "running"):
            status = state.status
        elif state and state.status == "completed":
            status = "done"
            if stage.current:
                try:
                    if not stage.current(ctx):
                        status = "stale"
                except StudioError:
                    status = "stale"
        result.append((name, status))
    return result


def _log_handler(ctx: StageContext) -> logging.Handler:
    path = ctx.directory / "logs" / "production.log"
    path.parent.mkdir(exist_ok=True)
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    return handler


def run_stages(ctx: StageContext, names: Sequence[str]) -> None:
    for name in names:
        if name not in STAGES:
            raise ProjectError(f"Unknown stage '{name}'", f"Stages: {', '.join(STAGES)}")
    logger = logging.getLogger("ai_video_studio.production")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    handler = _log_handler(ctx)
    logger.addHandler(handler)
    report = ctx.progress

    def progress(message: str) -> None:
        logger.info("%s", message)
        report(message)

    ctx.progress = ctx.tasks.progress = progress
    try:
        for name in names:
            state = StageState(status="running", updated_at=now())
            ctx.project.stages[name] = state
            ctx.manager.save(ctx.project)
            ctx.progress(f"[{name}]")
            try:
                STAGES[name].run(ctx)
            except AwaitingInputError as exc:
                state.status, state.error = "waiting", str(exc)
                raise
            except BaseException as exc:
                state.status, state.error = "failed", str(exc) or type(exc).__name__
                logger.error("%s failed: %s", name, state.error)
                raise
            else:
                state.status = "completed"
            finally:
                state.updated_at = now()
                ctx.manager.save(ctx.project)
    finally:
        ctx.progress = ctx.tasks.progress = report
        logger.removeHandler(handler)
        handler.close()
