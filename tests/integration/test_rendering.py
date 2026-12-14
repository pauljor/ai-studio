"""Real FFmpeg renders of tiny generated media."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai_video_studio.core.orchestrator import Orchestrator
from ai_video_studio.models import RenderSpec
from ai_video_studio.providers.editing.ffmpeg import FFmpegEditingProvider
from ai_video_studio.services.scene_service import build_timeline
from ai_video_studio.utils import ffmpeg
from ai_video_studio.utils.media import tone, write_mock_png, write_wav
from tests.conftest import MOCK_ALL

pytestmark = [pytest.mark.ffmpeg, pytest.mark.usefixtures("needs_ffmpeg")]


@pytest.mark.parametrize("transition", ["fade", "none"])
def test_render_sample_media(tmp_path: Path, transition: str) -> None:
    spec = RenderSpec(width=160, height=288, fps=12, transition=transition, still_zoom=True)
    still = tmp_path / "still.png"
    write_mock_png(still, 160, 90, 1)
    clip = tmp_path / "short_clip.mp4"  # shorter than its scene, so it must loop
    ffmpeg.run_ffmpeg(
        ["-f", "lavfi", "-i", "testsrc=size=64x64:rate=12", "-t", "0.5",
         "-pix_fmt", "yuv420p", str(clip)]
    )  # fmt: skip
    timeline = build_timeline(["a", "b"], [1.0, 1.0], spec.overlap, spec.fps, [still, clip])
    narration = tmp_path / "narration.wav"
    music = tmp_path / "music.wav"
    write_wav(narration, tone(timeline.duration, [220]))
    write_wav(music, tone(1.0, [330]))  # shorter than the video

    editor = FFmpegEditingProvider()
    video = editor.assemble_video(timeline, spec, tmp_path / "render" / "video.mp4")
    mixed = editor.add_audio(video, narration, music, spec, tmp_path / "render" / "mixed.mp4")
    final = editor.export_video(mixed, spec, tmp_path / "out" / "final.mp4")

    assert ffmpeg.probe_duration(video) == pytest.approx(timeline.duration, abs=0.2)
    assert ffmpeg.probe_duration(final) == pytest.approx(timeline.duration, abs=0.2)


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
