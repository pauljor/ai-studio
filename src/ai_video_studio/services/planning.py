"""Requirements, script, storyboard, their checks and the asset plan."""

from __future__ import annotations

import json
from typing import cast

from ai_video_studio.core.errors import ProjectError, StudioError
from ai_video_studio.providers.base import (
    REFERENCE_IMAGES,
    ScriptProvider,
    ScriptRequest,
)
from ai_video_studio.services.context import StageContext
from ai_video_studio.services.storyboard import shots
from ai_video_studio.utils.files import write_json, write_text

EXAMPLE = {
    "title": "...",
    "language": "en-us",
    "mood": "...",
    "characters": {"ada": {"name": "Ada", "description": "looks", "voice": "bf_emma"}},
    "scenes": [
        {
            "id": "scene_001",
            "beat": "hook",
            "narration": "Spoken words.",
            "visual_prompt": "What the picture shows.",
            "camera_movement": "zoom-in",
            "overlay_text": "",
        }
    ],
}


def build_brief(ctx: StageContext) -> str:
    """The complete creative brief, as text a language model or a person can follow."""
    d, settings = ctx.direction, ctx.settings
    duration = settings["target_duration"]
    words = round(duration * d.words_per_minute / 60)
    characters = [
        f"{i} ({ctx.config.catalog.get('characters', i)['description']})"
        for i in ctx.config.catalog.ids("characters")
    ]
    lines = [
        "## Brief",
        f"- Topic: {ctx.project.topic}",
        f"- Video type: {d.labels['video_type']}",
        f"- Storytelling: {d.labels['storytelling']}. {d.narration_direction}",
        f"- Tone: {d.tone}",
        f"- Audience: {d.audience}",
        f"- Visual style: {d.labels['visual_style']} ({d.style_prompt})",
        f"- Narrative structure: {d.labels['structure']}. Beats in order: {', '.join(d.beats)}",
        f"- Pacing: {d.labels['pacing']}; no scene longer than {d.max_scene_seconds:g} seconds",
        f"- Length: {duration} seconds, about {words} spoken words",
        f"- Language: {settings['language']}",
        f"- Frame: {settings['aspect_ratio']}",
        f"- Reusable characters: {'; '.join(characters) or 'none'}",
        "",
        "## Rules",
        "- One scene per idea. Every scene needs narration, dialogue or overlay_text,",
        "  and a visual_prompt that describes only what is seen.",
        "- Check facts. Do not invent quotes, figures or sources.",
        "- Keep recurring people consistent by listing them in 'characters'.",
    ]
    if d.dialogue:
        lines.append(
            "- This structure is dialogue-driven: give scenes a 'dialogue' list of "
            "{character, line} and define each character."
        )
    lines += ["", "## Output format (JSON)", "", json.dumps(EXAMPLE, indent=2), ""]
    return "\n".join(lines)


def run_requirements(ctx: StageContext) -> None:
    d = ctx.direction
    scene_seconds = min(6.0, d.max_scene_seconds)
    write_json(
        ctx.directory / "brief.json",
        {
            "topic": ctx.project.topic,
            "direction": d.to_dict(),
            "concept": {
                "beats": d.beats,
                "suggested_scenes": max(1, round(ctx.settings["target_duration"] / scene_seconds)),
                "spoken_words": round(ctx.settings["target_duration"] * d.words_per_minute / 60),
            },
        },
    )
    write_text(ctx.directory / "brief.md", f"# {ctx.project.topic}\n\n{build_brief(ctx)}")
    ctx.progress(f"  {d.labels['video_type']} / {d.labels['visual_style']} / "
                 f"{d.labels['storytelling']}")  # fmt: skip


def run_script(ctx: StageContext) -> None:
    """script.json is the source of truth once it exists; edit it freely."""
    path = ctx.directory / "script.json"
    primary = ctx.script_provider
    if path.is_file() and ctx.reload_script().is_mock and not primary.is_mock:
        path.replace(ctx.directory / "script.mock.json")
        ctx.progress("  set aside an earlier mock script")

    if not path.is_file() or ctx.force:
        provider = ctx.usable(ctx.chain("script"))
        d, source = ctx.direction, ctx.project.source_script
        request = ScriptRequest(
            topic=ctx.project.topic,
            language=ctx.settings["language"],
            duration=float(ctx.settings["target_duration"]),
            brief=build_brief(ctx),
            beats=d.beats,
            words_per_minute=d.words_per_minute,
            max_scene_seconds=d.max_scene_seconds,
            dialogue=d.dialogue,
            project_dir=ctx.directory,
            source_path=ctx.directory / source if source else None,
        )
        script = cast(ScriptProvider, provider).generate_script(request)
        if not path.is_file() or provider.name != "claude-code":
            write_json(path, script.to_dict())
    ctx.progress(f"  {len(ctx.reload_script().scenes)} scenes")


def run_script_check(ctx: StageContext) -> None:
    script, d = ctx.reload_script(), ctx.direction
    warnings = []
    for scene in script.scenes:
        for line in scene.dialogue:
            ctx.character(line.character)  # raises if undefined
    board = shots(ctx)
    total = sum(s.estimated_duration for s in board)
    target = float(ctx.settings["target_duration"])
    if abs(total - target) > target * 0.25:
        warnings.append(f"estimated length {total:.0f}s is far from the {target:.0f}s target")
    warnings += [
        f"{s.scene.id} runs about {s.estimated_duration:.0f}s, over the "
        f"{d.max_scene_seconds:g}s limit of {d.labels['pacing'].lower()} pacing"
        for s in board
        if s.estimated_duration > d.max_scene_seconds * 1.3
    ]
    write_json(ctx.directory / "script_report.json", {"warnings": warnings})
    for warning in warnings:
        ctx.progress(f"  warning: {warning}")


def storyboard(ctx: StageContext) -> dict[str, object]:
    return {"title": ctx.script.title, "scenes": [s.to_dict() for s in shots(ctx)]}


def run_storyboard(ctx: StageContext) -> None:
    ctx.reload_script()
    write_json(ctx.directory / "storyboard.json", storyboard(ctx))
    total = sum(s.estimated_duration for s in shots(ctx))
    ctx.progress(f"  about {total:.0f}s of video")


def run_storyboard_check(ctx: StageContext) -> None:
    """Catch broken references before anything expensive is generated."""
    problems = []
    for scene in ctx.script.scenes:
        references = [r for r in (scene.asset, scene.source_image) if r]
        if scene.background_audio:
            references.append(scene.background_audio)
        for reference in references:
            try:
                ctx.file_for(reference)
            except StudioError as exc:
                problems.append(f"{scene.id}: {exc}")
        if scene.visual_provider:
            try:
                ctx.provider("video", scene.visual_provider)
            except StudioError as exc:
                problems.append(f"{scene.id}: {exc}")
    for part in ("intro", "outro"):
        if asset := ctx.settings[part]["asset"]:
            try:
                ctx.file_for(asset)
            except StudioError as exc:
                problems.append(f"{part}: {exc}")
    if problems:
        raise ProjectError("Storyboard problems:\n" + "\n".join(problems))


def run_asset_plan(ctx: StageContext) -> None:
    """List what will be generated or must be supplied, and flag what is missing."""
    items = []
    warnings = []
    unavailable: set[str] = set()
    for shot in shots(ctx):
        item = {"scene": shot.scene.id, "media": shot.media, "prompt": shot.prompt}
        if shot.media == "asset":
            item["source"] = shot.scene.asset
        else:
            kind = "image" if shot.media == "image" else "video"
            provider = ctx.provider(kind, shot.scene.visual_provider)
            item["provider"] = provider.name
            if provider.name not in unavailable:
                status = provider.check_availability()
                if not status.available:
                    unavailable.add(provider.name)
                    warnings.append(f"{provider.name} is unavailable: {status.detail}")
            supplied = any(ctx.inputs_dir.glob(f"{shot.scene.id}.*"))
            if provider.name == "library" and not supplied:
                warnings.append(f"add a file for {shot.scene.id} to {ctx.inputs_dir}")
            if shot.references and REFERENCE_IMAGES not in provider.capabilities():
                warnings.append(
                    f"{shot.scene.id}: {provider.name} cannot use reference images; "
                    "only the text description keeps characters consistent"
                )
        items.append(item)
    write_json(ctx.directory / "asset_plan.json", {"items": items, "warnings": warnings})
    for warning in dict.fromkeys(warnings):
        ctx.progress(f"  note: {warning}")
