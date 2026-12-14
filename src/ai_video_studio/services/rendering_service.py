"""Stages 7 and 8: assembly, export, manifest and production report."""

from __future__ import annotations

import shutil
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ai_video_studio.core.errors import ProjectError
from ai_video_studio.core.project_manager import now
from ai_video_studio.core.task_manager import Work
from ai_video_studio.models import Timeline
from ai_video_studio.providers.editing.otio import write_otio
from ai_video_studio.services import audio_service, scene_service, subtitle_service
from ai_video_studio.services.context import StageContext
from ai_video_studio.utils.files import file_signature, fingerprint, write_json, write_text


def _visual_files(ctx: StageContext) -> list[Path]:
    files = []
    for scene in ctx.script.scenes:
        task_id = f"visual:{scene.id}"
        if not ctx.tasks.is_current(task_id, scene_service.visual_hash(ctx, scene)):
            raise ProjectError(
                f"The visual for {scene.id} is missing or out of date",
                f"Run: python -m ai_video_studio generate-scenes --project {ctx.project.id}",
            )
        files.append(ctx.tasks.outputs(task_id)[0])
    return files


def _inputs(ctx: StageContext) -> tuple[Timeline, Path, Path | None, Path | None]:
    """Timeline, narration, music and subtitle file, all verified as current."""
    visuals = _visual_files(ctx)
    timeline = audio_service.narration_timeline(ctx, visuals)
    narration = ctx.directory / audio_service.NARRATION
    if not narration.is_file():
        raise ProjectError("The combined narration is missing", "Run generate-voice again.")
    music = audio_service.music_file(ctx)
    subtitles = None
    if ctx.settings["subtitles"]["burn_in"]:
        if not ctx.tasks.is_current("subtitles", subtitle_service.subtitle_hash(ctx)):
            raise ProjectError("Subtitles are out of date", "Run generate-subtitles.")
        subtitles = subtitle_service.ass_path(ctx)
    return timeline, narration, music, subtitles


def assembly_hash(ctx: StageContext) -> str:
    timeline, narration, music, subtitles = _inputs(ctx)
    return fingerprint(
        ctx.editing_provider.cache_key(),
        ctx.render_spec,
        [(s.start, s.duration, file_signature(s.visual)) for s in timeline.scenes],
        file_signature(narration),
        file_signature(music),
        file_signature(subtitles),
    )


def run_assembly_stage(ctx: StageContext) -> None:
    provider = ctx.editing_provider
    input_hash = assembly_hash(ctx)
    if ctx.force or not ctx.tasks.is_current("assembly", input_hash):
        provider.require_available()

    def work() -> Work:
        timeline, narration, music, subtitles = _inputs(ctx)
        spec = ctx.render_spec
        folder = ctx.directory / "render"
        folder.mkdir(exist_ok=True)
        suffix = provider.output_suffix
        ctx.progress("    joining scenes")
        video = provider.assemble_video(timeline, spec, folder / f"video{suffix}")
        ctx.progress("    mixing audio")
        mixed = provider.add_audio(video, narration, music, spec, folder / f"mixed{suffix}")
        if subtitles:
            ctx.progress("    burning subtitles")
            mixed = provider.add_subtitles(mixed, subtitles, spec, folder / f"subtitled{suffix}")
        # The last output is what gets exported.
        return Work([video, mixed], provider.name, provider.is_mock)

    ctx.tasks.run("assembly", input_hash, work, label="assembly", force=ctx.force)


def contains_mock(ctx: StageContext) -> bool:
    """Judged on what is in this video, not on leftovers from removed scenes."""
    used = {"music", "assembly"} | {
        f"{kind}:{scene.id}" for scene in ctx.script.scenes for kind in ("visual", "voice")
    }
    return ctx.script.is_mock or any(
        record.is_mock for task_id, record in ctx.project.tasks.items() if task_id in used
    )


def build_manifest(ctx: StageContext, timeline: Timeline, video: Path) -> dict[str, Any]:
    tasks = ctx.project.tasks
    spec = ctx.render_spec
    return {
        "project_id": ctx.project.id,
        "topic": ctx.project.topic,
        "title": ctx.script.title,
        "exported_at": now(),
        "contains_mock": contains_mock(ctx),
        "video": video.name,
        "duration_seconds": round(timeline.duration, 3),
        "width": spec.width,
        "height": spec.height,
        "fps": spec.fps,
        "providers": ctx.settings["providers"],
        "scenes": [
            {
                "id": s.scene_id,
                "start": round(s.start, 3),
                "duration": round(s.duration, 3),
                "visual": tasks[f"visual:{s.scene_id}"].outputs[0],
                "voice": tasks[f"voice:{s.scene_id}"].outputs[0],
            }
            for s in timeline.scenes
        ],
        "tasks": {k: asdict(v) for k, v in tasks.items() if k != "export"},
    }


def build_report(manifest: dict[str, Any], warnings: list[str]) -> str:
    lines = [f"# Production report: {manifest['title']}", ""]
    if manifest["contains_mock"]:
        lines += ["> **Contains MOCK output.** This is a pipeline test, not a finished video.", ""]
    lines += [
        f"- Project: `{manifest['project_id']}`",
        f"- Exported: {manifest['exported_at']}",
        f"- File: `{manifest['video']}`",
        f"- Length: {manifest['duration_seconds']}s, "
        f"{manifest['width']}x{manifest['height']} at {manifest['fps']} fps",
        "",
        "| Stage | Provider |",
        "| --- | --- |",
        *(f"| {kind} | {name} |" for kind, name in manifest["providers"].items()),
        "",
        "| Scene | Start (s) | Length (s) |",
        "| --- | --- | --- |",
        *(f"| {s['id']} | {s['start']} | {s['duration']} |" for s in manifest["scenes"]),
        "",
    ]
    if warnings:
        lines += ["## Notes", "", *(f"- {w}" for w in warnings), ""]
    return "\n".join(lines)


def run_export_stage(ctx: StageContext) -> None:
    provider = ctx.editing_provider
    if not ctx.tasks.is_current("assembly", assembly_hash(ctx)):
        raise ProjectError("The assembled video is out of date", "Run the render command.")
    assembled = ctx.tasks.outputs("assembly")[-1]
    mock = contains_mock(ctx)
    folder = ctx.config.output_dir / ctx.project.id
    name = ctx.project.id + ("_MOCK" if mock else "")
    target = folder / f"{name}{provider.output_suffix}"

    def work() -> Work:
        folder.mkdir(parents=True, exist_ok=True)
        video = provider.export_video(assembled, ctx.render_spec, target)
        timeline = audio_service.narration_timeline(ctx, _visual_files(ctx))
        outputs = [video]
        for subtitle in ctx.tasks.outputs("subtitles"):
            copy = folder / f"{name}{subtitle.suffix}"
            shutil.copyfile(subtitle, copy)
            outputs.append(copy)
        if not provider.is_mock:
            clips = sorted((ctx.directory / "render").glob("clip_*.mp4"))
            if len(clips) == len(timeline.scenes):
                outputs.append(
                    write_otio(
                        folder / f"{name}.otio",
                        ctx.script.title,
                        timeline,
                        clips,
                        ctx.directory / audio_service.NARRATION,
                        audio_service.music_file(ctx),
                        ctx.render_spec.fps,
                    )
                )
        warnings = []
        target_duration = float(ctx.settings["target_duration"])
        if abs(timeline.duration - target_duration) > target_duration * 0.2:
            warnings.append(
                f"Length {timeline.duration:.0f}s differs from the {target_duration:.0f}s target; "
                "adjust the narration in script.json."
            )
        manifest = build_manifest(ctx, timeline, video)
        write_json(folder / "manifest.json", manifest)
        write_text(folder / "report.md", build_report(manifest, warnings))
        outputs += [folder / "manifest.json", folder / "report.md"]
        return Work(outputs, provider.name, mock)

    ctx.tasks.run(
        "export",
        fingerprint(file_signature(assembled), str(target)),
        work,
        label="export",
        force=ctx.force,
    )
    ctx.progress(f"  output: {target}")
