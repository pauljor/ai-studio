"""Stage 2: obtain a script and derive the scene plan."""

from __future__ import annotations

from dataclasses import asdict

from ai_video_studio.providers.base import ScriptRequest
from ai_video_studio.services.context import StageContext
from ai_video_studio.services.scene_service import build_visual_prompt, estimate_duration
from ai_video_studio.utils.files import write_json


def run_script_stage(ctx: StageContext) -> None:
    """script.json is the source of truth once it exists; edit it freely."""
    path = ctx.directory / "script.json"
    provider = ctx.script_provider
    if path.is_file() and ctx.manager.load_script(ctx.project.id).is_mock and not provider.is_mock:
        path.replace(ctx.directory / "script.mock.json")
        ctx.progress("  set aside an earlier mock script")

    if not path.is_file() or ctx.force:
        provider.require_available()
        source = ctx.project.source_script
        request = ScriptRequest(
            topic=ctx.project.topic,
            language=ctx.settings["language"],
            duration=float(ctx.settings["target_duration"]),
            content_type=ctx.settings["content_type"],
            style=ctx.style,
            project_dir=ctx.directory,
            source_path=ctx.directory / source if source else None,
        )
        script = provider.generate_script(request)
        if not path.is_file() or provider.name != "claude-code":
            write_json(path, script.to_dict())

    ctx.__dict__.pop("script", None)  # reload what is now on disk
    script = ctx.script
    wpm = float(ctx.style.get("words_per_minute", 150))
    plan = [
        {
            **asdict(scene),
            "estimated_duration": scene.estimated_duration
            or estimate_duration(scene.narration, wpm),
            "video_prompt": build_visual_prompt(scene, ctx.style),
        }
        for scene in script.scenes
    ]
    write_json(ctx.directory / "scenes.json", {"title": script.title, "scenes": plan})
    total = sum(float(str(s["estimated_duration"])) for s in plan)
    ctx.progress(f"  {len(plan)} scenes, about {total:.0f}s of video")
