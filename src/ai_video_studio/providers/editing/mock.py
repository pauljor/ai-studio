"""Records what would be rendered. Produces JSON files, never a video."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from ai_video_studio.models import RenderSpec, SoundCue, Timeline
from ai_video_studio.providers.base import Availability, EditingProvider
from ai_video_studio.utils.files import write_json


class MockEditingProvider(EditingProvider):
    is_mock = True
    output_suffix = ".mock.json"

    def check_availability(self) -> Availability:
        return Availability(True, "mock: writes a render description, not a video")

    def _record(self, output: Path, step: str, details: dict[str, Any]) -> Path:
        write_json(output, {"mock": True, "step": step, **details})
        return output

    def compose_scene(
        self, source: Path, duration: float, movement: str, spec: RenderSpec, output: Path
    ) -> Path:
        return self._record(
            output,
            "compose_scene",
            {"source": source.name, "duration": round(duration, 3), "movement": movement},
        )

    def assemble_video(
        self, clips: Sequence[Path], timeline: Timeline, spec: RenderSpec, output: Path
    ) -> Path:
        return self._record(
            output,
            "assemble_video",
            {
                "duration": timeline.duration,
                "scenes": [s.scene_id for s in timeline.scenes],
                "transitions": [s.transition for s in timeline.scenes],
            },
        )

    def add_audio(
        self,
        video: Path,
        narration: Path,
        music: Path | None,
        spec: RenderSpec,
        output: Path,
        effects: Sequence[SoundCue] = (),
    ) -> Path:
        return self._record(
            output,
            "add_audio",
            {
                "narration": narration.name,
                "music": music.name if music else None,
                "effects": [c.path.stem for c in effects],
            },
        )

    def add_subtitles(self, video: Path, subtitles: Path, spec: RenderSpec, output: Path) -> Path:
        return self._record(output, "add_subtitles", {"subtitles": subtitles.name})

    def export_video(self, video: Path, spec: RenderSpec, output: Path) -> Path:
        return self._record(output, "export_video", {"size": [spec.width, spec.height]})
