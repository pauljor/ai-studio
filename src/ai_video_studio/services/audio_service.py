"""Narration and dialogue, background music and sound effects."""

from __future__ import annotations

import math
from array import array
from pathlib import Path
from typing import cast

from ai_video_studio.assets import PREFIX
from ai_video_studio.core.errors import ProjectError
from ai_video_studio.core.task_manager import Work
from ai_video_studio.models import Scene, SoundCue, Timeline
from ai_video_studio.providers.base import (
    MusicProvider,
    MusicRequest,
    SpeechRequest,
    VoiceProvider,
)
from ai_video_studio.services.context import StageContext
from ai_video_studio.services.scene_service import for_each_scene
from ai_video_studio.services.timeline import timeline, voice_file
from ai_video_studio.services.voice_text import lines, voice_hash, voice_hashes
from ai_video_studio.utils.files import file_signature, fingerprint
from ai_video_studio.utils.media import (
    SAMPLE_RATE,
    concat_wavs_on_timeline,
    verify_media,
    wav_duration,
    write_wav,
)

NARRATION = "voice/narration.wav"
LINE_GAP = 0.3


def _speak(ctx: StageContext, scene: Scene, provider: VoiceProvider) -> Work:
    target = ctx.directory / "voice" / f"{scene.id}.wav"
    spoken = lines(ctx, scene)
    if not spoken:  # caption-only scene: silence long enough to read it
        seconds = max(scene.hold, len(scene.overlay_text.split()) / 2.5, 1.5)
        write_wav(target, array("h", bytes(int(seconds * SAMPLE_RATE) * 2)))
        return Work([target], "builtin", metadata={"segments": []})

    segments = []
    clips = []
    mock = False
    offset = 0.0
    for number, line in enumerate(spoken):
        path = target if len(spoken) == 1 else target.with_name(f"{scene.id}_{number}.wav")
        result = provider.generate_speech(
            SpeechRequest(
                text=line.text,
                voice=line.voice,
                language=ctx.settings["language"],
                speed=ctx.direction.voice_speed,
                output_path=path,
            )
        )
        verify_media(result.path)
        mock = mock or result.is_mock
        length = wav_duration(result.path)
        segments.append(
            {"speaker": line.speaker, "text": line.text, "start": offset, "duration": length}
        )
        clips.append((result.path, offset))
        offset += length + LINE_GAP
    if len(spoken) > 1:
        concat_wavs_on_timeline(clips, offset - LINE_GAP, target)
    return Work([target], provider.name, mock, {"segments": segments})


def run_voice(ctx: StageContext) -> None:
    def one(_: int, scene: Scene) -> None:
        task_id = f"voice:{scene.id}"
        current = any(ctx.tasks.is_current(task_id, h) for h in voice_hashes(ctx, scene))
        if current and not ctx.force:
            ctx.progress(f"  {scene.id} narration: already done, skipped")
            return
        provider = ctx.usable(ctx.chain("voice")) if lines(ctx, scene) else ctx.voice_provider
        ctx.tasks.run(
            task_id,
            voice_hash(ctx, scene, provider),
            lambda: _speak(ctx, scene, cast(VoiceProvider, provider)),
            label=f"{scene.id} narration",
            force=ctx.force,
            retries=ctx.settings["retries"],
        )

    for_each_scene(ctx, one)

    plan = timeline(ctx)
    placed = [
        (voice_file(ctx, scene), part.voice_start)
        for scene, part in zip(
            ctx.script.scenes, [p for p in plan.scenes if p.kind == "scene"], strict=True
        )
    ]
    combined = ctx.directory / NARRATION

    def combine() -> Work:
        concat_wavs_on_timeline(placed, plan.duration, combined)
        mock = any(ctx.project.tasks[f"voice:{s.id}"].is_mock for s in ctx.script.scenes)
        return Work([combined], ctx.voice_provider.name, mock)

    ctx.tasks.run(
        "narration", narration_hash(ctx, plan), combine,
        label="combined narration", force=ctx.force,
    )  # fmt: skip
    ctx.progress(f"  video length: {plan.duration:.1f}s "
                 f"(target {ctx.settings['target_duration']}s)")  # fmt: skip


def narration_hash(ctx: StageContext, plan: Timeline) -> str:
    return fingerprint(
        [file_signature(voice_file(ctx, s)) for s in ctx.script.scenes],
        [p.voice_start for p in plan.scenes],
        plan.duration,
    )


def narration_file(ctx: StageContext) -> Path:
    if not ctx.tasks.is_current("narration", narration_hash(ctx, timeline(ctx))):
        raise ProjectError(
            "The combined narration is missing or out of date",
            f"Run: python -m ai_video_studio generate-voice --project {ctx.project.id}",
        )
    return ctx.tasks.outputs("narration")[0]


# --- music ---------------------------------------------------------------------------


def music_request(ctx: StageContext) -> MusicRequest:
    parts = [ctx.direction.music_prompt, ctx.script.mood, "instrumental background music"]
    return MusicRequest(
        prompt=", ".join(p for p in parts if p),
        duration=float(math.ceil(timeline(ctx).duration)),
        output_stem=ctx.directory / "music" / "music",
        instrumental=True,
        seed=int(fingerprint(ctx.project.id, "music")[:8], 16),
        inputs_dir=ctx.inputs_dir,
    )


def _music_hash(ctx: StageContext, request: MusicRequest, provider: MusicProvider) -> str:
    return fingerprint(
        provider.cache_key(), request.prompt, request.duration, provider.source_signature(request)
    )


def music_current(ctx: StageContext) -> bool:
    request = music_request(ctx)
    return any(
        ctx.tasks.is_current("music", _music_hash(ctx, request, cast(MusicProvider, p)))
        for p in ctx.chain("music")
    )


def run_music(ctx: StageContext) -> None:
    request = music_request(ctx)
    if not ctx.force and music_current(ctx):
        ctx.progress("  background music: already done, skipped")
        return
    provider = cast(MusicProvider, ctx.usable(ctx.chain("music")))

    def work() -> Work:
        result = provider.generate_instrumental(request)
        if result is None:
            return Work([], provider.name)
        verify_media(result.path)
        return Work([result.path], provider.name, result.is_mock, result.metadata)

    ctx.tasks.run(
        "music", _music_hash(ctx, request, provider), work,
        label="background music", force=ctx.force, retries=ctx.settings["retries"],
    )  # fmt: skip


def music_file(ctx: StageContext) -> Path | None:
    if "audio" not in ctx.direction.stages:
        return None
    if not music_current(ctx):
        raise ProjectError(
            "Background music is missing or out of date",
            f"Run: python -m ai_video_studio generate-music --project {ctx.project.id}",
        )
    outputs = ctx.tasks.outputs("music")
    return outputs[0] if outputs else None


# --- sound effects -------------------------------------------------------------------


def _wanted_cues(ctx: StageContext, plan: Timeline) -> list[tuple[str, float, float]]:
    """(effect name or asset reference, start, maximum length or 0)."""
    if not ctx.settings["sound_effects"]["enabled"]:
        return []
    scenes = {s.id: s for s in ctx.script.scenes}
    cues = []
    for index, part in enumerate(plan.scenes):
        if index and ctx.direction.transition_sound:
            cues.append((ctx.direction.transition_sound, max(0.0, part.start - 0.2), 0.0))
        if scene := scenes.get(part.scene_id):
            cues += [(name, part.start + 0.1, 0.0) for name in scene.sound_effects]
            if scene.background_audio:
                cues.append((scene.background_audio, part.start, part.duration))
    return cues


def _effect_hash(ctx: StageContext, name: str) -> str:
    if name.startswith(PREFIX):
        return fingerprint("asset", file_signature(ctx.assets.path(name)))
    return fingerprint(ctx.sfx_provider.cache_key(), name)


def _effect_task(name: str) -> str:
    return f"sfx:{name}"


def run_effects(ctx: StageContext) -> None:
    for name in dict.fromkeys(n for n, _, _ in _wanted_cues(ctx, timeline(ctx))):

        def work(name: str = name) -> Work:
            if name.startswith(PREFIX):
                return Work([ctx.assets.path(name)], "asset")
            provider = ctx.sfx_provider
            stem = ctx.directory / "sfx" / name
            result = provider.generate_effect(name, stem)
            if result is None:
                return Work([], provider.name)
            verify_media(result.path)
            return Work([result.path], provider.name, result.is_mock)

        ctx.tasks.run(
            _effect_task(name), _effect_hash(ctx, name), work,
            label=f"sound '{name}'", force=ctx.force,
        )  # fmt: skip


def run_audio(ctx: StageContext) -> None:
    run_music(ctx)
    run_effects(ctx)


def sound_cues(ctx: StageContext, plan: Timeline) -> list[SoundCue]:
    if "audio" not in ctx.direction.stages:
        return []
    cues = []
    for name, start, length in _wanted_cues(ctx, plan):
        if not ctx.tasks.is_current(_effect_task(name), _effect_hash(ctx, name)):
            raise ProjectError(
                f"The sound effect '{name}' is missing or out of date",
                f"Run: python -m ai_video_studio generate-music --project {ctx.project.id}",
            )
        for path in ctx.tasks.outputs(_effect_task(name)):
            cues.append(SoundCue(path, start, length))
    return cues
