"""Write the deliverables: video, captions, edit timeline, manifest, report, credits."""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ai_video_studio.assets import PREFIX
from ai_video_studio.core.errors import ProjectError
from ai_video_studio.core.project_manager import now
from ai_video_studio.core.task_manager import Work
from ai_video_studio.models import Timeline
from ai_video_studio.providers.editing.otio import write_otio
from ai_video_studio.services import audio_service, qa_service, rendering_service
from ai_video_studio.services.context import StageContext
from ai_video_studio.services.timeline import timeline
from ai_video_studio.utils.files import file_signature, fingerprint, write_json, write_text


def contains_mock(ctx: StageContext) -> bool:
    """Judged on what is in this video, not on leftovers from removed scenes."""
    plan = timeline(ctx)
    used = {"music", "assembly"} | {
        f"{kind}:{scene.id}" for scene in ctx.script.scenes for kind in ("visual", "voice")
    }
    used |= {f"compose:{p.scene_id}" for p in plan.scenes}
    names = {c.path.stem for c in audio_service.sound_cues(ctx, plan)}
    used |= {f"sfx:{n}" for n in names}
    return ctx.script.is_mock or any(
        record.is_mock for task_id, record in ctx.project.tasks.items() if task_id in used
    )


def used_assets(ctx: StageContext) -> list[str]:
    references = [ctx.settings[p]["asset"] for p in ("intro", "outro", "logo")]
    for scene in ctx.script.scenes:
        references += [scene.asset, scene.background_audio, *scene.sound_effects]
        for character_id in scene.characters:
            references.append(ctx.character(character_id).get("reference", ""))
        references.append(ctx.environment(scene.environment).get("reference", ""))
    return list(dict.fromkeys(r for r in references if r.startswith(PREFIX)))


def credits_text(ctx: StageContext) -> str:
    lines = []
    for reference in used_assets(ctx):
        asset = ctx.assets.get(reference)
        details = [d for d in (asset.author, asset.licence, asset.source) if d]
        lines.append(f"- {asset.name}: {', '.join(details) or 'no licence recorded'}")
    supplied = ctx.inputs_dir / "credits.md"
    extra = supplied.read_text(encoding="utf-8-sig") if supplied.is_file() else ""
    if not lines and not extra:
        return ""
    return "\n".join(["# Credits", "", *lines, "", extra]).rstrip() + "\n"


def build_manifest(ctx: StageContext, plan: Timeline, video: Path) -> dict[str, Any]:
    spec = ctx.render_spec
    qa_path = ctx.directory / "qa_report.json"
    return {
        "project_id": ctx.project.id,
        "topic": ctx.project.topic,
        "title": ctx.script.title,
        "exported_at": now(),
        "contains_mock": contains_mock(ctx),
        "video": video.name,
        "duration_seconds": round(plan.duration, 3),
        "width": spec.width,
        "height": spec.height,
        "fps": spec.fps,
        "direction": ctx.direction.labels,
        "providers": ctx.settings["providers"],
        "qa": json.loads(qa_path.read_text(encoding="utf-8")) if qa_path.is_file() else None,
        "assets": used_assets(ctx),
        "scenes": [
            {"id": s.scene_id, "start": round(s.start, 3), "duration": round(s.duration, 3)}
            for s in plan.scenes
        ],
        "tasks": {k: asdict(v) for k, v in ctx.project.tasks.items() if k != "export"},
    }


def build_report(manifest: dict[str, Any]) -> str:
    lines = [f"# Production report: {manifest['title']}", ""]
    if manifest["contains_mock"]:
        lines += ["> **Contains MOCK output.** This is a pipeline test, not a finished video.", ""]
    lines += [
        f"- Project: `{manifest['project_id']}`",
        f"- Exported: {manifest['exported_at']}",
        f"- File: `{manifest['video']}`",
        f"- Length: {manifest['duration_seconds']}s, "
        f"{manifest['width']}x{manifest['height']} at {manifest['fps']} fps",
        *(f"- {k.replace('_', ' ').title()}: {v}" for k, v in manifest["direction"].items()),
        "",
        "| Stage | Provider |",
        "| --- | --- |",
        *(f"| {k} | {v} |" for k, v in manifest["providers"].items() if v),
        "",
        "| Scene | Start (s) | Length (s) |",
        "| --- | --- | --- |",
        *(f"| {s['id']} | {s['start']} | {s['duration']} |" for s in manifest["scenes"]),
        "",
    ]
    if qa := manifest["qa"]:
        lines += [f"Quality checks: {'passed' if qa['passed'] else 'FAILED'}", ""]
        lines += [f"- {w}" for w in qa["warnings"]]
    return "\n".join(lines) + "\n"


def run_export(ctx: StageContext) -> None:
    provider = ctx.editing_provider
    if not ctx.tasks.is_current("assembly", rendering_service.assembly_hash(ctx)):
        raise ProjectError("The assembled video is out of date", "Run the render command.")
    if "qa" in ctx.direction.stages and not ctx.tasks.is_current("qa", qa_service.qa_hash(ctx)):
        raise ProjectError("The video has not passed quality checks", "Run the render command.")
    assembled = ctx.tasks.outputs("assembly")[-1]
    mock = contains_mock(ctx)
    folder = ctx.config.output_dir / ctx.project.id
    name = ctx.project.id + ("_MOCK" if mock else "")
    spec = ctx.render_spec
    target = folder / f"{name}{provider.output_suffix or '.' + spec.output_format}"

    def work() -> Work:
        folder.mkdir(parents=True, exist_ok=True)
        video = provider.export_video(assembled, spec, target)
        plan = timeline(ctx)
        outputs = [video]
        for subtitle in ctx.tasks.outputs("subtitles"):
            if subtitle.stem == "subtitles":
                copy = folder / f"{name}{subtitle.suffix}"
                shutil.copyfile(subtitle, copy)
                outputs.append(copy)
        if not provider.is_mock:
            outputs.append(
                write_otio(
                    folder / f"{name}.otio",
                    ctx.script.title,
                    plan,
                    rendering_service.clips(ctx, plan),
                    audio_service.narration_file(ctx),
                    audio_service.music_file(ctx),
                    spec.fps,
                )
            )
        if text := credits_text(ctx):
            write_text(folder / "credits.md", text)
            outputs.append(folder / "credits.md")
        manifest = build_manifest(ctx, plan, video)
        write_json(folder / "manifest.json", manifest)
        write_text(folder / "report.md", build_report(manifest))
        outputs += [folder / "manifest.json", folder / "report.md"]
        return Work(outputs, provider.name, mock)

    ctx.tasks.run(
        "export",
        fingerprint(file_signature(assembled), str(target), credits_text(ctx)),
        work,
        label="export",
        force=ctx.force,
    )
    ctx.progress(f"  output: {target}")
