"""No narration: silence of a readable length, so captions and music still time correctly."""

from __future__ import annotations

from array import array

from ai_video_studio.providers.base import (
    Availability,
    GenerationResult,
    SpeechRequest,
    VoiceProvider,
)
from ai_video_studio.utils.media import SAMPLE_RATE, write_wav


class NoVoiceProvider(VoiceProvider):
    def check_availability(self) -> Availability:
        return Availability(True, "no spoken voice; captions only")

    def list_voices(self, language: str = "") -> list[str]:
        return []

    def generate_speech(self, request: SpeechRequest) -> GenerationResult:
        seconds = max(1.0, len(request.text.split()) / 2.5 / request.speed)
        write_wav(request.output_path, array("h", bytes(int(seconds * SAMPLE_RATE) * 2)))
        return GenerationResult(request.output_path, self.name, duration=seconds)
