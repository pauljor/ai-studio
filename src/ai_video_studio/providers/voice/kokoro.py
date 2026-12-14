"""Kokoro-82M through the kokoro-onnx package (CPU friendly, no PyTorch)."""

from __future__ import annotations

import importlib.util
import os
from array import array
from pathlib import Path
from typing import Any

from ai_video_studio.core.errors import GenerationError
from ai_video_studio.providers.base import (
    Availability,
    GenerationResult,
    SpeechRequest,
    VoiceProvider,
)
from ai_video_studio.utils.media import write_wav

HINT = (
    'pip install -e ".[kokoro]", download kokoro-v1.0.onnx and voices-v1.0.bin, then set '
    "AIVS_KOKORO_MODEL and AIVS_KOKORO_VOICES. See INSTALLATION.md."
)

# Kokoro voice names start with a language letter, e.g. af_heart = American, female.
_PREFIXES = {
    "en-us": "a", "en-gb": "b", "es": "e", "fr-fr": "f", "hi": "h",
    "it": "i", "ja": "j", "pt-br": "p", "zh": "z",
}  # fmt: skip


class KokoroVoiceProvider(VoiceProvider):
    _engine: Any = None

    def _file(self, env: str, option: str) -> Path | None:
        value = os.environ.get(env) or self.options.get(option)
        return Path(value) if value else None

    def check_availability(self) -> Availability:
        if importlib.util.find_spec("kokoro_onnx") is None:
            return Availability(False, "the kokoro-onnx package is not installed", HINT)
        for label, path in (
            ("model", self._file("AIVS_KOKORO_MODEL", "model_path")),
            ("voices", self._file("AIVS_KOKORO_VOICES", "voices_path")),
        ):
            if path is None or not path.is_file():
                return Availability(False, f"Kokoro {label} file not found", HINT)
        return Availability(True, "kokoro-onnx and model files found")

    def _load(self) -> Any:
        if self._engine is None:
            self.require_available()
            from kokoro_onnx import Kokoro

            self._engine = Kokoro(
                str(self._file("AIVS_KOKORO_MODEL", "model_path")),
                str(self._file("AIVS_KOKORO_VOICES", "voices_path")),
            )
        return self._engine

    def list_voices(self, language: str = "") -> list[str]:
        voices = [str(v) for v in self._load().get_voices()]
        prefix = _PREFIXES.get(language)
        return [v for v in voices if not prefix or v.startswith(prefix)]

    def generate_speech(self, request: SpeechRequest) -> GenerationResult:
        engine = self._load()
        try:
            samples, rate = engine.create(
                request.text, voice=request.voice, speed=request.speed, lang=request.language
            )
        except (ValueError, AssertionError) as exc:
            raise GenerationError(f"Kokoro failed: {exc}") from exc
        pcm = array("h", (samples.clip(-1.0, 1.0) * 32767).astype("int16").tobytes())
        write_wav(request.output_path, pcm, int(rate))
        return GenerationResult(request.output_path, self.name, duration=len(pcm) / rate)
