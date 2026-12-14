"""Stages 4 and 5: narration and background music."""

from __future__ import annotations

import math
from pathlib import Path

from ai_video_studio.core.errors import GenerationError, ProjectError
from ai_video_studio.core.task_manager import Work
from ai_video_studio.models import Scene, Timeline
from ai_video_studio.providers.base import MusicRequest, SpeechRequest
from ai_video_studio.services.context import StageContext
from ai_video_studio.services.scene_service import build_timeline, for_each_scene
from ai_video_studio.utils.files import file_signature, fingerprint
from ai_video_studio.utils.media import concat_wavs_on_timeline, wav_duration

NARRATION = "voice/narration.wav"


def voice_hash(ctx: StageContext, scene: Scene) -> str:
    return fingerprint(
        ctx.voice_provider.cache_key(),
        scene.narration,
        ctx.settings["voice"],
        ctx.settings["language"],
        ctx.settings["voice_speed"],
    )


def voice_files(ctx: StageContext) -> list[Path]:
    """Narration files of every scene, or an error saying what to run."""
    files = []
    for scene in ctx.script.scenes:
        task_id = f"voice:{scene.id}"
        if not ctx.tasks.is_current(task_id, voice_hash(ctx, scene)):
            raise ProjectError(
                f"Narration for {scene.id} is missing or out of date",
                f"Run: python -m ai_video_studio generate-voice --project {ctx.project.id}",
            )
        files.append(ctx.tasks.outputs(task_id)[0])
    return files


def narration_timeline(ctx: StageContext, visuals: list[Path] | None = None) -> Timeline:
    spec = ctx.render_spec
    return build_timeline(
        [s.id for s in ctx.script.scenes],
        [wav_duration(f) for f in voice_files(ctx)],
        spec.overlap,
        spec.fps,
        visuals,
    )


def run_voice_stage(ctx: StageContext) -> None:
    pending = [
        s for s in ctx.script.scenes
        if ctx.force or not ctx.tasks.is_current(f"voice:{s.id}", voice_hash(ctx, s))
    ]  # fmt: skip
    if pending:
        ctx.voice_provider.require_available()

    def one(scene: Scene) -> None:
        def work() -> Work:
            result = ctx.voice_provider.generate_speech(
                SpeechRequest(
                    text=scene.narration,
                    voice=ctx.settings["voice"],
                    language=ctx.settings["language"],
                    speed=float(ctx.settings["voice_speed"]),
                    output_path=ctx.directory / "voice" / f"{scene.id}.wav",
                )
            )
            if not result.path.is_file():
                raise GenerationError(f"No audio was written for {scene.id}")
            return Work([result.path], ctx.voice_provider.name, result.is_mock)

        ctx.tasks.run(
            f"voice:{scene.id}", voice_hash(ctx, scene), work,
            label=f"{scene.id} narration", force=ctx.force,
        )  # fmt: skip

    for_each_scene(ctx, one)

    files = voice_files(ctx)
    timeline = narration_timeline(ctx)
    combined = ctx.directory / NARRATION
    placed = [(f, s.voice_start) for f, s in zip(files, timeline.scenes, strict=True)]

    def combine() -> Work:
        concat_wavs_on_timeline(placed, timeline.duration, combined)
        mock = any(ctx.project.tasks[f"voice:{s.id}"].is_mock for s in ctx.script.scenes)
        return Work([combined], ctx.voice_provider.name, mock)

    ctx.tasks.run(
        "narration",
        fingerprint([(file_signature(f), start) for f, start in placed], timeline.duration),
        combine,
        label="combined narration",
        force=ctx.force,
    )
    ctx.progress(f"  video length: {timeline.duration:.1f}s "
                 f"(target {ctx.settings['target_duration']}s)")  # fmt: skip


def _music_request(ctx: StageContext) -> MusicRequest:
    mood = ctx.script.mood or str(ctx.style.get("music_mood", ""))
    prompt = ", ".join(
        filter(None, [ctx.settings["music_style"], mood, "instrumental background music"])
    )
    return MusicRequest(
        prompt=prompt,
        duration=float(math.ceil(narration_timeline(ctx).duration)),
        output_stem=ctx.directory / "music" / "music",
        instrumental=True,
        seed=int(fingerprint(ctx.project.id, "music")[:8], 16),
        inputs_dir=ctx.inputs_dir,
    )


def music_hash(ctx: StageContext) -> str:
    request = _music_request(ctx)
    provider = ctx.music_provider
    return fingerprint(
        provider.cache_key(), request.prompt, request.duration, provider.source_signature(request)
    )


def music_file(ctx: StageContext) -> Path | None:
    if not ctx.tasks.is_current("music", music_hash(ctx)):
        raise ProjectError(
            "Background music is missing or out of date",
            f"Run: python -m ai_video_studio generate-music --project {ctx.project.id}",
        )
    outputs = ctx.tasks.outputs("music")
    return outputs[0] if outputs else None


def run_music_stage(ctx: StageContext) -> None:
    request = _music_request(ctx)
    provider = ctx.music_provider
    if ctx.force or not ctx.tasks.is_current("music", music_hash(ctx)):
        provider.require_available()

    def work() -> Work:
        result = provider.generate_instrumental(request)
        if result is None:
            return Work([], provider.name)
        if not result.path.is_file():
            raise GenerationError(f"Provider '{provider.name}' returned no music file")
        return Work([result.path], provider.name, result.is_mock, result.metadata)

    ctx.tasks.run("music", music_hash(ctx), work, label="background music", force=ctx.force)
