"""Provider interfaces. Business logic depends on these, never on a specific model."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from ai_video_studio.core.errors import ProviderUnavailableError
from ai_video_studio.models import RenderSpec, Script, Timeline


@dataclass(frozen=True)
class Availability:
    available: bool
    detail: str
    hint: str = ""


@dataclass(frozen=True)
class GenerationResult:
    path: Path
    provider: str
    is_mock: bool = False
    duration: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class JobStatus:
    job_id: str
    state: str  # queued | running | completed | failed | unknown
    detail: str = ""


@dataclass(frozen=True)
class ScriptRequest:
    topic: str
    language: str
    duration: float
    content_type: str
    style: dict[str, Any]
    project_dir: Path
    source_path: Path | None = None


@dataclass(frozen=True)
class VideoRequest:
    scene_id: str
    prompt: str
    output_stem: Path  # the provider chooses the file extension
    width: int
    height: int
    duration: float
    negative_prompt: str = ""
    seed: int = 0
    init_image: Path | None = None
    inputs_dir: Path | None = None


@dataclass(frozen=True)
class SpeechRequest:
    text: str
    voice: str
    language: str
    output_path: Path  # mono 16-bit WAV
    speed: float = 1.0


@dataclass(frozen=True)
class MusicRequest:
    prompt: str
    duration: float
    output_stem: Path
    instrumental: bool = True
    seed: int = 0
    inputs_dir: Path | None = None


class Provider(ABC):
    name: str = ""
    is_mock: bool = False

    def __init__(self, options: dict[str, Any] | None = None) -> None:
        self.options = dict(options or {})

    @abstractmethod
    def check_availability(self) -> Availability: ...

    def require_available(self) -> None:
        status = self.check_availability()
        if not status.available:
            raise ProviderUnavailableError(
                f"Provider '{self.name}' is unavailable: {status.detail}", status.hint
            )

    def cache_key(self) -> dict[str, Any]:
        """Settings that change the output. Part of each task's input hash."""
        return {"provider": self.name, "options": self.options}


class ScriptProvider(Provider):
    @abstractmethod
    def generate_script(self, request: ScriptRequest) -> Script: ...


class VideoProvider(Provider):
    @abstractmethod
    def generate_video(self, request: VideoRequest) -> GenerationResult: ...

    @abstractmethod
    def generate_image(self, request: VideoRequest) -> GenerationResult: ...

    @abstractmethod
    def get_status(self, job_id: str) -> JobStatus: ...

    def source_signature(self, request: VideoRequest) -> list[object]:
        """State of any external input file, so replacing it triggers a redo."""
        return []


class VoiceProvider(Provider):
    @abstractmethod
    def generate_speech(self, request: SpeechRequest) -> GenerationResult: ...

    @abstractmethod
    def list_voices(self, language: str = "") -> list[str]: ...


class MusicProvider(Provider):
    @abstractmethod
    def generate_music(self, request: MusicRequest) -> GenerationResult | None:
        """Return None only when the provider's purpose is to add no music."""

    def generate_instrumental(self, request: MusicRequest) -> GenerationResult | None:
        return self.generate_music(replace(request, instrumental=True))

    def source_signature(self, request: MusicRequest) -> list[object]:
        return []


class EditingProvider(Provider):
    output_suffix: str = ".mp4"

    @abstractmethod
    def assemble_video(self, timeline: Timeline, spec: RenderSpec, output: Path) -> Path:
        """Join the scene visuals, with transitions, into a silent video."""

    @abstractmethod
    def add_audio(
        self, video: Path, narration: Path, music: Path | None, spec: RenderSpec, output: Path
    ) -> Path: ...

    @abstractmethod
    def add_subtitles(self, video: Path, subtitles: Path, spec: RenderSpec, output: Path) -> Path:
        """Burn an ASS subtitle file into the picture."""

    @abstractmethod
    def export_video(self, video: Path, spec: RenderSpec, output: Path) -> Path: ...
