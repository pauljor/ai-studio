"""The ordered stages. Each one can be run alone and resumed."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from ai_video_studio.core.errors import AwaitingInputError, ProjectError
from ai_video_studio.core.project_manager import now
from ai_video_studio.models import StageState
from ai_video_studio.services.audio_service import run_music_stage, run_voice_stage
from ai_video_studio.services.context import StageContext
from ai_video_studio.services.rendering_service import run_assembly_stage, run_export_stage
from ai_video_studio.services.scene_service import run_scene_stage
from ai_video_studio.services.script_service import run_script_stage
from ai_video_studio.services.subtitle_service import run_subtitle_stage

# "input" is recorded when the project is created.
STAGES: dict[str, Callable[[StageContext], None]] = {
    "script": run_script_stage,
    "scenes": run_scene_stage,
    "voice": run_voice_stage,
    "music": run_music_stage,
    "subtitles": run_subtitle_stage,
    "assembly": run_assembly_stage,
    "export": run_export_stage,
}
ALL_STAGES = ("input", *STAGES)


def run_stages(ctx: StageContext, names: Sequence[str]) -> None:
    for name in names:
        if name not in STAGES:
            raise ProjectError(f"Unknown stage '{name}'")
        state = StageState(status="running", updated_at=now())
        ctx.project.stages[name] = state
        ctx.manager.save(ctx.project)
        ctx.progress(f"[{name}]")
        try:
            STAGES[name](ctx)
        except AwaitingInputError as exc:
            state.status, state.error = "waiting", str(exc)
            raise
        except BaseException as exc:
            state.status, state.error = "failed", str(exc) or type(exc).__name__
            raise
        else:
            state.status = "completed"
        finally:
            state.updated_at = now()
            ctx.manager.save(ctx.project)
