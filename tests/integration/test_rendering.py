"""Real FFmpeg renders of tiny generated media."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from ai_video_studio.core.orchestrator import Orchestrator
from ai_video_studio.models import RenderSpec, SoundCue, TimelineScene
from ai_video_studio.providers.editing.ffmpeg import FFmpegEditingProvider
from ai_video_studio.services.scene_service import build_timeline
from ai_video_studio.utils import ffmpeg
from ai_video_studio.utils.media import tone, write_mock_png, write_wav
from tests.conftest import MOCK_ALL

pytestmark = [pytest.mark.ffmpeg, pytest.mark.usefixtures("needs_ffmpeg")]


@pytest.mark.parametrize("transition", ["fade", "none"])
def test_render_sample_media(tmp_path: Path, transition: str) -> None:
    spec = RenderSpec(width=160, height=288, fps=12, motion=0.1, color_filter="hue=s=0")
    still = tmp_path / "still.png"
    write_mock_png(still, 160, 90, 1)
    clip = tmp_path / "short_clip.mp4"  # shorter than its scene, so it must loop
    ffmpeg.run_ffmpeg(
        ["-f", "lavfi", "-i", "testsrc=size=64x64:rate=12", "-t", "0.5",
         "-pix_fmt", "yuv420p", str(clip)]
    )  # fmt: skip
    overlap = 0.0 if transition == "none" else 0.5
    parts = [
        TimelineScene(name, 0, 0, 0, 1.0, transition=transition, overlap=overlap)
        for name in ("a", "b")
    ]
    timeline = build_timeline(parts, spec.fps, [0, 0], 0.3)
    narration = tmp_path / "narration.wav"
    music = tmp_path / "music.wav"
    write_wav(narration, tone(timeline.duration, [220]))
    write_wav(music, tone(1.0, [330]))  # shorter than the video

    editor = FFmpegEditingProvider()
    render = tmp_path / "render"
    shots = [
        editor.compose_scene(
            source, part.duration + part.overlap, movement, spec, render / f"{part.scene_id}.mp4"
        )
        for source, part, movement in zip(
            [still, clip], timeline.scenes, ["pan-left", "static"], strict=True
        )
    ]
    video = editor.assemble_video(shots, timeline, spec, render / "video.mp4")
    mixed = editor.add_audio(
        video, narration, music, spec, render / "mixed.mp4", [SoundCue(music, 0.5, 0.4)]
    )
    final = editor.export_video(mixed, spec, tmp_path / "out" / "final.mp4")
    webm = editor.export_video(
        mixed, replace(spec, output_format="webm"), tmp_path / "out" / "final.webm"
    )

    for output in (video, final, webm):
        assert ffmpeg.probe_duration(output) == pytest.approx(timeline.duration, abs=0.2)
    found = ffmpeg.probe_media(final)
    assert (found["width"], found["height"], found["has_audio"]) == (160, 288, True)


EXAMPLES = ["example-educational", "example-cinematic", "example-social", "example-historical"]


@pytest.mark.parametrize("preset", EXAMPLES)
def test_example_combinations_render_with_one_engine(studio: Orchestrator, preset: str) -> None:
    """Four very different videos, the same code. Placeholder generators, real render."""
    overrides = {
        "providers": {**MOCK_ALL["providers"], "editing": "ffmpeg", "sfx": "synth"},  # type: ignore[dict-item]
        "resolution": "480p",
        "fps": 12,
        "target_duration": 10,
        "intro": {"title": "auto", "seconds": 1.0},
    }
    project = studio.create_project(f"Topic for {preset}", overrides, preset=preset)
    studio.run(project.id)

    folder = studio.config.output_dir / project.id
    data = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert data["qa"]["passed"], data["qa"]["errors"]
    assert data["direction"] == studio.context(project.id).direction.labels
    assert ffmpeg.probe_media(folder / f"{project.id}_MOCK.mp4")["has_audio"]


def test_a_bad_shot_is_rebuilt_by_quality_checks(
    studio: Orchestrator, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = FFmpegEditingProvider.compose_scene
    faults = ["scene_002"]

    def truncated(self, source, duration, movement, spec, output):  # type: ignore[no-untyped-def]
        if faults and faults[0] in output.name:
            faults.pop()
            duration = duration - 0.6  # a shot that came out too short
        return original(self, source, duration, movement, spec, output)

    monkeypatch.setattr(FFmpegEditingProvider, "compose_scene", truncated)
    project = studio.create_project(
        "Repair",
        {**MOCK_ALL, "providers": {**MOCK_ALL["providers"], "editing": "ffmpeg"},  # type: ignore[dict-item]
         "aspect_ratio": "1:1", "resolution": "480p", "fps": 12, "target_duration": 8},
    )  # fmt: skip
    ctx = studio.run(project.id)
    report = json.loads((ctx.directory / "qa_report.json").read_text(encoding="utf-8"))
    assert report["passed"]
    assert "compose:scene_002" in report["rebuilt"]


def test_pipeline_produces_mp4_and_otio(studio: Orchestrator) -> None:
    project = studio.create_project(
        "Render me",
        {**MOCK_ALL, "providers": {**MOCK_ALL["providers"], "editing": "ffmpeg"},  # type: ignore[dict-item]
         "aspect_ratio": "1:1", "fps": 12, "target_duration": 8},
    )  # fmt: skip
    studio.run(project.id)
    folder = studio.config.output_dir / project.id
    video = folder / f"{project.id}_MOCK.mp4"
    data = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert ffmpeg.probe_duration(video) == pytest.approx(data["duration_seconds"], abs=0.3)
    timeline = json.loads((folder / f"{project.id}_MOCK.otio").read_text(encoding="utf-8"))
    tracks = timeline["tracks"]["children"]
    assert [t["name"] for t in tracks] == ["Video", "Narration", "Music"]
    assert len(tracks[0]["children"]) == len(data["scenes"])
