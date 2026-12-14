"""A sustained chord. Not generated music."""

from __future__ import annotations

from ai_video_studio.providers.base import (
    Availability,
    GenerationResult,
    MusicProvider,
    MusicRequest,
)
from ai_video_studio.utils.media import tone, write_wav


class MockMusicProvider(MusicProvider):
    is_mock = True

    def check_availability(self) -> Availability:
        return Availability(True, "mock: a plain chord, not AI music")

    def generate_music(self, request: MusicRequest) -> GenerationResult:
        path = request.output_stem.with_suffix(".wav")
        write_wav(path, tone(request.duration, [131, 165, 196], amplitude=0.3))
        return GenerationResult(path, self.name, is_mock=True, duration=request.duration)
