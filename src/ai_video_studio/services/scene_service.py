"""Stage 3: scene durations, visual prompts, visual generation and the timeline."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from ai_video_studio.core.errors import GenerationError, StudioError
from ai_video_studio.core.task_manager import Work
from ai_video_studio.models import Scene, Timeline, TimelineScene
from ai_video_studio.providers.base import VideoRequest
from ai_video_studio.services.context import StageContext
from ai_video_studio.utils.files import fingerprint

NEGATIVE_PROMPT = "text, subtitles, watermark, logo, blurry, low quality, distorted, deformed"


def estimate_duration(narration: str, words_per_minute: float = 150) -> float:
    words = max(len(narration.split()), len(narration) // 6)  # covers scripts without spaces
    return round(max(2.0, words / words_per_minute * 60 + 0.8), 2)


def build_visual_prompt(scene: Scene, style: dict[str, Any]) -> str:
    look = str(style.get("visual_style", ""))
    prompt = scene.visual_prompt.strip().rstrip(".,")
    return prompt if not look or look in prompt else f"{prompt}, {look}"


def generation_size(width: int, height: int, max_width: int, max_height: int) -> tuple[int, int]:
    """Fit the frame into the hardware limit (either orientation), in steps of 32."""
    long_limit, short_limit = max(max_width, max_height), min(max_width, max_height)
    scale = min(1.0, long_limit / max(width, height), short_limit / min(width, height))
    return (
        max(32, round(width * scale / 32) * 32),
        max(32, round(height * scale / 32) * 32),
    )


def build_timeline(
    scene_ids: Sequence[str],
    voice_durations: Sequence[float],
    overlap: float,
    fps: int,
    visuals: Sequence[Path | None] | None = None,
) -> Timeline:
    """Each scene lasts as long as its narration plus breathing room, on frame boundaries."""
    scenes = []
    start = 0.0
    for index, (scene_id, voice) in enumerate(zip(scene_ids, voice_durations, strict=True)):
        lead = 0.25 if index == 0 else overlap + 0.15
        duration = math.ceil((lead + voice + 0.3) * fps) / fps
        scenes.append(
            TimelineScene(
                scene_id=scene_id,
                start=start,
                duration=duration,
                voice_start=start + lead,
                voice_duration=voice,
                visual=visuals[index] if visuals else None,
            )
        )
        start += duration
    return Timeline(scenes)


def _request(ctx: StageContext, scene: Scene) -> VideoRequest:
    hardware = ctx.settings["hardware"]
    spec = ctx.render_spec
    width, height = generation_size(
        spec.width, spec.height,
        hardware["max_generation_width"], hardware["max_generation_height"],
    )  # fmt: skip
    wpm = float(ctx.style.get("words_per_minute", 150))
    wanted = scene.estimated_duration or estimate_duration(scene.narration, wpm)
    return VideoRequest(
        scene_id=scene.id,
        prompt=build_visual_prompt(scene, ctx.style),
        negative_prompt=NEGATIVE_PROMPT,
        output_stem=ctx.directory / "scenes" / scene.id,
        width=width,
        height=height,
        duration=min(wanted, float(hardware["max_clip_seconds"])),
        seed=int(fingerprint(ctx.project.id, scene.id)[:8], 16),
        inputs_dir=ctx.inputs_dir,
    )


def visual_hash(ctx: StageContext, scene: Scene) -> str:
    request = _request(ctx, scene)
    provider = ctx.video_provider
    return fingerprint(
        provider.cache_key(),
        ctx.settings["scene_media"],
        request.prompt,
        request.width,
        request.height,
        request.duration,
        provider.source_signature(request),
    )


def _generate(ctx: StageContext, scene: Scene) -> Work:
    provider = ctx.video_provider
    request = _request(ctx, scene)
    mode = ctx.settings["scene_media"]
    if mode == "image":
        result = provider.generate_image(request)
    elif mode == "video":
        result = provider.generate_video(request)
    else:
        still = provider.generate_image(
            replace(request, output_stem=ctx.directory / "scenes" / f"{scene.id}_still")
        )
        result = provider.generate_video(replace(request, init_image=still.path))
    if not result.path.is_file():
        raise GenerationError(f"Provider '{provider.name}' returned no file for {scene.id}")
    return Work([result.path], provider.name, result.is_mock, result.metadata)


def for_each_scene(ctx: StageContext, action: Callable[[Scene], None]) -> None:
    """Try every scene, then report all failures together."""
    failures: list[str] = []
    for scene in ctx.script.scenes:
        try:
            action(scene)
        except StudioError as exc:
            failures.append(f"{scene.id}: {exc}" + (f" ({exc.hint})" if exc.hint else ""))
            ctx.progress(f"  {scene.id}: FAILED")
    if failures:
        raise GenerationError(
            f"{len(failures)} of {len(ctx.script.scenes)} scenes failed:\n" + "\n".join(failures),
            "Fix the cause and run the same command again; finished scenes are kept.",
        )


def run_scene_stage(ctx: StageContext) -> None:
    pending = [
        s for s in ctx.script.scenes
        if ctx.force or not ctx.tasks.is_current(f"visual:{s.id}", visual_hash(ctx, s))
    ]  # fmt: skip
    if pending:
        ctx.video_provider.require_available()

    def one(scene: Scene) -> None:
        ctx.tasks.run(
            f"visual:{scene.id}",
            visual_hash(ctx, scene),
            lambda: _generate(ctx, scene),
            label=f"{scene.id} visual",
            force=ctx.force,
        )

    for_each_scene(ctx, one)
