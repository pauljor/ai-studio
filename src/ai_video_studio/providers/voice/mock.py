"""Pulsing beeps with a speech-like length. Not speech."""

from __future__ import annotations

from ai_video_studio.providers.base import (
    Availability,
    GenerationResult,
    SpeechRequest,
    VoiceProvider,
)
from ai_video_studio.utils.media import tone, wav_duration, write_wav

WORDS_PER_SECOND = 2.5


class MockVoiceProvider(VoiceProvider):
    is_mock = True
    VOICES = ("mock_low", "mock_high")

    def check_availability(self) -> Availability:
        return Availability(True, "mock: beeps instead of speech")

    def list_voices(self, language: str = "") -> list[str]:
        return list(self.VOICES)

    def generate_speech(self, request: SpeechRequest) -> GenerationResult:
        duration = max(1.0, len(request.text.split()) / WORDS_PER_SECOND / request.speed)
        pitch = 440 if request.voice == "mock_high" else 220
        write_wav(request.output_path, tone(duration, [pitch], amplitude=0.25, pulse_hz=3))
        return GenerationResult(
            request.output_path, self.name, is_mock=True,
            duration=wav_duration(request.output_path),
        )  # fmt: skip
