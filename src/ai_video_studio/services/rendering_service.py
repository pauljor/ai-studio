"""Compose each shot, then assemble the final video."""

from __future__ import annotations

from pathlib import Path

from ai_video_studio.core.errors import ProjectError
from ai_video_studio.core.task_manager import Work
from ai_video_studio.models import Timeline, TimelineScene
from ai_video_studio.services import audio_service, scene_service, subtitle_service
from ai_video_studio.services.context import StageContext
from ai_video_studio.services.storyboard import shots
from ai_video_studio.services.timeline import timeline
from ai_video_studio.utils.files import file_signature, fingerprint
from ai_video_studio.utils.media import write_solid_png

CARD_COLOUR = (18, 20, 28)


def visual_file(ctx: StageContext, part: TimelineScene) -> Path:
    """The picture behind one timeline part."""
    if part.kind != "scene":
        asset = ctx.settings[part.kind]["asset"]
        if asset:
            return ctx.file_for(asset)
        card = ctx.directory / "render" / "card.png"
        width, height = ctx.frame
        if not card.is_file():
            write_solid_png(card, width, height, CARD_COLOUR)
        return card
    shot = next(s for s in shots(ctx) if s.scene.id == part.scene_id)
    if not scene_service.visual_current(ctx, shot):
        raise ProjectError(
            f"The visual for {part.scene_id} is missing or out of date",
            f"Run: python -m ai_video_studio generate-scenes --project {ctx.project.id}",
        )
    return ctx.tasks.outputs(f"visual:{part.scene_id}")[0]


def _clip_path(ctx: StageContext, part: TimelineScene) -> Path:
    suffix = ctx.editing_provider.output_suffix or ".mp4"
    return ctx.directory / "render" / f"clip_{part.scene_id}{suffix}"


def _compose_hash(ctx: StageContext, part: TimelineScene) -> str:
    spec = ctx.render_spec
    return fingerprint(
        ctx.editing_provider.cache_key(),
        file_signature(visual_file(ctx, part)),
        round(part.duration + part.overlap, 4),
        part.movement,
        (spec.width, spec.height, spec.fps, spec.motion, spec.color_filter, spec.encoder),
    )


def run_compose(ctx: StageContext) -> None:
    provider = ctx.editing_provider
    plan = timeline(ctx)
    spec = ctx.render_spec
    for part in plan.scenes:
        task_id = f"compose:{part.scene_id}"
        input_hash = _compose_hash(ctx, part)
        if ctx.force or not ctx.tasks.is_current(task_id, input_hash):
            provider.require_available()

        def work(part: TimelineScene = part) -> Work:
            clip = provider.compose_scene(
                visual_file(ctx, part),
                part.duration + part.overlap,
                part.movement,
                spec,
                _clip_path(ctx, part),
            )
            return Work([clip], provider.name, provider.is_mock)

        ctx.tasks.run(
            task_id, input_hash, work, label=f"{part.scene_id} shot",
            force=ctx.force, retries=ctx.settings["retries"],
        )  # fmt: skip


def clips(ctx: StageContext, plan: Timeline) -> list[Path]:
    files = []
    for part in plan.scenes:
        task_id = f"compose:{part.scene_id}"
        if not ctx.tasks.is_current(task_id, _compose_hash(ctx, part)):
            raise ProjectError(
                f"The shot for {part.scene_id} is missing or out of date",
                f"Run: python -m ai_video_studio render --project {ctx.project.id}",
            )
        files.append(ctx.tasks.outputs(task_id)[0])
    return files


def assembly_hash(ctx: StageContext) -> str:
    plan = timeline(ctx)
    burn = None
    subtitle_task = ctx.project.tasks.get("subtitles")
    if subtitle_task is None or not ctx.tasks.is_current(
        "subtitles", subtitle_service.subtitle_hash(ctx)
    ):
        raise ProjectError("Subtitles are missing or out of date", "Run generate-subtitles.")
    burn = subtitle_service.burn_file(ctx)
    return fingerprint(
        ctx.editing_provider.cache_key(),
        ctx.render_spec,
        plan.scenes,
        [file_signature(c) for c in clips(ctx, plan)],
        file_signature(audio_service.narration_file(ctx)),
        file_signature(audio_service.music_file(ctx)),
        [
            (file_signature(c.path), c.start, c.duration)
            for c in audio_service.sound_cues(ctx, plan)
        ],
        file_signature(burn),
        file_signature(ctx.render_spec.logo),
    )


def run_assembly(ctx: StageContext) -> None:
    provider = ctx.editing_provider
    input_hash = assembly_hash(ctx)
    if ctx.force or not ctx.tasks.is_current("assembly", input_hash):
        provider.require_available()

    def work() -> Work:
        plan, spec = timeline(ctx), ctx.render_spec
        folder = ctx.directory / "render"
        folder.mkdir(exist_ok=True)
        suffix = provider.output_suffix or ".mp4"
        ctx.progress("    joining shots")
        video = provider.assemble_video(clips(ctx, plan), plan, spec, folder / f"video{suffix}")
        ctx.progress("    mixing audio")
        mixed = provider.add_audio(
            video,
            audio_service.narration_file(ctx),
            audio_service.music_file(ctx),
            spec,
            folder / f"mixed{suffix}",
            audio_service.sound_cues(ctx, plan),
        )
        if burn := subtitle_service.burn_file(ctx):
            ctx.progress("    drawing captions and titles")
            mixed = provider.add_subtitles(mixed, burn, spec, folder / f"subtitled{suffix}")
        # The last output is what gets checked and exported.
        return Work([video, mixed], provider.name, provider.is_mock)

    ctx.tasks.run(
        "assembly", input_hash, work, label="assembly",
        force=ctx.force, retries=ctx.settings["retries"],
    )  # fmt: skip
