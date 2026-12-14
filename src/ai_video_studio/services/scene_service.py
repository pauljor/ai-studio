"""Visual generation per scene, and the shared timeline."""

from __future__ import annotations

import math
import shutil
from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import cast

from ai_video_studio.core.errors import MissingInputError, StudioError
from ai_video_studio.core.task_manager import Work
from ai_video_studio.models import Scene, Timeline, TimelineScene
from ai_video_studio.providers.base import (
    IMAGE_TO_IMAGE,
    IMAGE_TO_VIDEO,
    Provider,
    VideoProvider,
    VideoRequest,
)
from ai_video_studio.services.context import StageContext
from ai_video_studio.services.storyboard import Shot, shots
from ai_video_studio.utils.files import file_signature, fingerprint
from ai_video_studio.utils.media import verify_media

LEAD_IN = 0.25


def generation_size(width: int, height: int, max_width: int, max_height: int) -> tuple[int, int]:
    """Fit the frame into the hardware limit (either orientation), in steps of 32."""
    long_limit, short_limit = max(max_width, max_height), min(max_width, max_height)
    scale = min(1.0, long_limit / max(width, height), short_limit / min(width, height))
    return (
        max(32, round(width * scale / 32) * 32),
        max(32, round(height * scale / 32) * 32),
    )


def build_timeline(
    parts: Sequence[TimelineScene], fps: int, holds: Sequence[float], tail: float
) -> Timeline:
    """Set each part's start and length.

    `parts` carry voice_duration and the hand-over (transition, overlap). A part lasts
    as long as its narration plus breathing room (or its hold), on frame boundaries.
    """
    scenes: list[TimelineScene] = []
    start = 0.0
    incoming = 0.0
    for index, (part, hold) in enumerate(zip(parts, holds, strict=True)):
        lead = LEAD_IN if index == 0 else incoming + 0.15
        wanted = max(hold, lead + part.voice_duration + tail if part.voice_duration else 0.0)
        duration = math.ceil(max(wanted, 1.0) * fps - 1e-6) / fps
        overlap = 0.0 if index == len(parts) - 1 else min(part.overlap, duration / 2)
        scenes.append(
            replace(
                part,
                start=start,
                duration=duration,
                voice_start=start + lead if part.voice_duration else start,
                overlap=overlap,
                transition=part.transition if overlap else "none",
            )
        )
        start += duration
        incoming = overlap
    return Timeline(scenes)


def video_request(ctx: StageContext, shot: Shot) -> VideoRequest:
    hardware = ctx.settings["hardware"]
    limits = {"max_generation_width": 1280, "max_generation_height": 720, "max_clip_seconds": 5}
    if hardware["profile"] != "auto":
        limits.update(ctx.config.catalog.get("hardware", hardware["profile"]))
    limits.update({k: hardware[k] for k in list(limits) if hardware.get(k)})
    width, height = generation_size(
        *ctx.frame, limits["max_generation_width"], limits["max_generation_height"]
    )
    return VideoRequest(
        scene_id=shot.scene.id,
        prompt=shot.prompt,
        negative_prompt=shot.negative_prompt,
        output_stem=ctx.directory / "scenes" / shot.scene.id,
        width=width,
        height=height,
        duration=min(shot.estimated_duration, float(limits["max_clip_seconds"])),
        seed=int(fingerprint(ctx.project.id, shot.scene.id)[:8], 16),
        reference_images=tuple(shot.references),
        init_image=ctx.file_for(shot.scene.source_image) if shot.scene.source_image else None,
        inputs_dir=ctx.inputs_dir,
    )


def _chain(ctx: StageContext, shot: Shot) -> list[Provider]:
    kind = "image" if shot.media == "image" else "video"
    return ctx.chain(kind, shot.scene.visual_provider)


def _hash(ctx: StageContext, shot: Shot, provider: Provider) -> str:
    if shot.media == "asset":
        return fingerprint("asset", file_signature(ctx.file_for(shot.scene.asset)))
    request = video_request(ctx, shot)
    still = ctx.provider("image", shot.scene.visual_provider)
    return fingerprint(
        provider.cache_key(),
        still.cache_key() if shot.media == "image-to-video" else None,
        shot.media,
        request.prompt,
        request.negative_prompt,
        request.width,
        request.height,
        request.duration,
        [file_signature(p) for p in request.reference_images],
        file_signature(request.init_image),
        cast(VideoProvider, provider).source_signature(request),
    )


def visual_current(ctx: StageContext, shot: Shot) -> bool:
    chain = [ctx.provider("video")] if shot.media == "asset" else _chain(ctx, shot)
    task_id = f"visual:{shot.scene.id}"
    return any(ctx.tasks.is_current(task_id, _hash(ctx, shot, p)) for p in chain)


def _generate(ctx: StageContext, shot: Shot, provider: VideoProvider) -> Work:
    if shot.media == "asset":
        source = ctx.file_for(shot.scene.asset)
        target = ctx.directory / "scenes" / f"{shot.scene.id}{source.suffix.lower()}"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        verify_media(target)
        return Work([target], "asset", metadata={"asset": shot.scene.asset})
    request = video_request(ctx, shot)
    mock = provider.is_mock
    needed = IMAGE_TO_IMAGE if shot.media == "image" else IMAGE_TO_VIDEO
    if request.init_image and needed not in provider.capabilities():
        raise MissingInputError(
            f"'{provider.name}' cannot do {needed}, which {shot.scene.id} asks for",
            "Remove 'source_image' from the scene or use a provider that supports it.",
        )
    if shot.media == "image":
        result = provider.generate_image(request)
    elif shot.media == "video" or request.init_image:
        result = provider.generate_video(request)
    else:
        image = cast(VideoProvider, ctx.provider("image", shot.scene.visual_provider))
        image.require_available()
        still = image.generate_image(
            replace(request, output_stem=ctx.directory / "scenes" / f"{shot.scene.id}_still")
        )
        mock = mock or still.is_mock
        result = provider.generate_video(replace(request, init_image=still.path))
    verify_media(result.path)
    return Work([result.path], provider.name, mock or result.is_mock, result.metadata)


def for_each_scene(ctx: StageContext, action: Callable[[int, Scene], None]) -> None:
    """Try every scene, then report all failures together."""
    failures: list[str] = []
    first: StudioError | None = None
    for index, scene in enumerate(ctx.script.scenes):
        try:
            action(index, scene)
        except StudioError as exc:
            first = first or exc
            failures.append(f"{scene.id}: {exc}" + (f" ({exc.hint})" if exc.hint else ""))
            ctx.progress(f"  {scene.id}: FAILED")
    if first:
        raise type(first)(
            f"{len(failures)} of {len(ctx.script.scenes)} scenes failed:\n" + "\n".join(failures),
            "Fix the cause and run the same command again; finished scenes are kept.",
        )


def run_visuals(ctx: StageContext) -> None:
    board = shots(ctx)

    def one(index: int, scene: Scene) -> None:
        shot = board[index]
        task_id = f"visual:{scene.id}"
        if not ctx.force and visual_current(ctx, shot):
            ctx.progress(f"  {scene.id} visual: already done, skipped")
            return
        asset = shot.media == "asset"
        provider = ctx.provider("video") if asset else ctx.usable(_chain(ctx, shot))
        ctx.tasks.run(
            task_id,
            _hash(ctx, shot, provider),
            lambda: _generate(ctx, shot, cast(VideoProvider, provider)),
            label=f"{scene.id} visual",
            force=ctx.force,
            retries=ctx.settings["retries"],
        )

    for_each_scene(ctx, one)
