"""Quality checks on the assembled video, with one automatic rebuild of broken parts."""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field

from ai_video_studio.core.errors import GenerationError, ProjectError, StudioError
from ai_video_studio.core.task_manager import Work
from ai_video_studio.services import rendering_service, subtitle_service
from ai_video_studio.services.context import StageContext
from ai_video_studio.services.timeline import timeline
from ai_video_studio.utils import ffmpeg
from ai_video_studio.utils.files import file_signature, fingerprint, write_json
from ai_video_studio.utils.media import verify_media

TOLERANCE = 0.25  # seconds
MAX_CHARS_PER_SECOND = 25


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checked: list[str] = field(default_factory=list)
    broken: list[str] = field(default_factory=list)  # task ids worth rebuilding

    def fail(self, message: str, task_id: str = "") -> None:
        self.errors.append(message)
        if task_id:
            self.broken.append(task_id)


def _check_media(ctx: StageContext, report: Report) -> None:
    """Probe the real files. Mock editing writes no media, so there is nothing to probe."""
    plan, spec = timeline(ctx), ctx.render_spec
    for part, clip in zip(plan.scenes, rendering_service.clips(ctx, plan), strict=True):
        task_id = f"compose:{part.scene_id}"
        try:
            found = ffmpeg.probe_media(clip)
        except StudioError as exc:
            report.fail(f"{part.scene_id}: the shot cannot be read ({exc})", task_id)
            continue
        if abs(found["duration"] - part.duration - part.overlap) > TOLERANCE:
            report.fail(f"{part.scene_id}: the shot has the wrong length", task_id)
        if (found["width"], found["height"]) != (spec.width, spec.height):
            report.fail(f"{part.scene_id}: the shot has the wrong size", task_id)
    final = ctx.tasks.outputs("assembly")[-1]
    try:
        found = ffmpeg.probe_media(final)
    except StudioError as exc:
        report.fail(f"the video cannot be read ({exc})", "assembly")
        return
    if abs(found["duration"] - plan.duration) > TOLERANCE:
        report.fail(f"video is {found['duration']:.2f}s, expected {plan.duration:.2f}s", "assembly")
    if (found["width"], found["height"]) != (spec.width, spec.height):
        report.fail(f"video is not {spec.width}x{spec.height}", "assembly")
    if abs(found["fps"] - spec.fps) > 0.1:
        report.fail(f"video runs at {found['fps']} fps, expected {spec.fps}", "assembly")
    if not found["has_audio"]:
        report.fail("video has no audio track", "assembly")
    report.checked += ["shot length and size", "video length, size, fps and audio"]


def _check_captions(ctx: StageContext, report: Report) -> None:
    plan = timeline(ctx)
    cues = subtitle_service.caption_cues(ctx, plan)
    for before, after in itertools.pairwise(cues):
        if after.start < before.end - 0.01:
            report.fail(f"captions overlap at {after.start:.1f}s")
    if cues and cues[-1].end > plan.duration + 0.01:
        report.fail("captions run past the end of the video")
    fast = sum(
        1 for c in cues if len(" ".join(c.lines)) / max(0.1, c.end - c.start) > MAX_CHARS_PER_SECOND
    )
    if fast:
        report.warnings.append(f"{fast} caption(s) are too fast to read comfortably")
    report.checked.append("caption timing")


def inspect(ctx: StageContext) -> Report:
    report = Report()
    plan = timeline(ctx)
    for scene, part in zip(
        ctx.script.scenes, [p for p in plan.scenes if p.kind == "scene"], strict=True
    ):
        for kind in ("visual", "voice"):
            try:
                verify_media(ctx.tasks.outputs(f"{kind}:{scene.id}")[0])
            except (GenerationError, IndexError):
                report.fail(f"{scene.id}: the {kind} file is missing or broken",
                            f"{kind}:{scene.id}")  # fmt: skip
        if not scene.spoken_text:
            report.warnings.append(f"{scene.id} has no narration or dialogue")
        if part.voice_start + part.voice_duration > part.start + part.duration + 0.01:
            report.fail(f"{scene.id}: speech is longer than the scene")
    report.checked += ["scene files", "audio timing"]
    _check_captions(ctx, report)
    if not ctx.editing_provider.is_mock:
        _check_media(ctx, report)
    else:
        report.warnings.append("mock editing: no real video to inspect")
    target = float(ctx.settings["target_duration"])
    if abs(plan.duration - target) > target * 0.2:
        report.warnings.append(
            f"Length {plan.duration:.0f}s differs from the {target:.0f}s target; "
            "adjust the narration in script.json."
        )
    return report


def qa_hash(ctx: StageContext) -> str:
    assembled = ctx.tasks.outputs("assembly")
    return fingerprint(file_signature(assembled[-1]) if assembled else None)


def run_qa(ctx: StageContext) -> None:
    if not ctx.tasks.is_current("assembly", rendering_service.assembly_hash(ctx)):
        raise ProjectError("The assembled video is out of date", "Run the render command.")
    if not ctx.force and ctx.tasks.is_current("qa", qa_hash(ctx)):
        ctx.progress("  quality checks: already passed, skipped")
        return
    report = inspect(ctx)
    rebuilt: list[str] = []
    if any(t.startswith(("compose:", "assembly")) for t in report.broken):
        rebuilt = sorted(set(report.broken))
        ctx.progress(f"  rebuilding: {', '.join(rebuilt)}")
        for task_id in [*rebuilt, "assembly"]:
            ctx.project.tasks.pop(task_id, None)
        rendering_service.run_compose(ctx)
        rendering_service.run_assembly(ctx)
        report = inspect(ctx)

    path = ctx.directory / "qa_report.json"
    write_json(
        path,
        {
            "passed": not report.errors,
            "errors": report.errors,
            "warnings": report.warnings,
            "checked": report.checked,
            "rebuilt": rebuilt,
        },
    )
    for warning in report.warnings:
        ctx.progress(f"  warning: {warning}")
    if report.errors:
        names = ", ".join(sorted({re.split(r":", e)[0] for e in report.errors}))
        raise GenerationError(
            "Quality checks failed: " + "; ".join(report.errors),
            f"See {path}. Affected: {names}",
        )
    ctx.tasks.run(
        "qa", qa_hash(ctx), lambda: Work([path], "builtin"), label="quality checks", force=True
    )
