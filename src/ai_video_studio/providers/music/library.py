"""Use your own music track, or none at all."""

from __future__ import annotations

import shutil
from pathlib import Path

from ai_video_studio.core.errors import MissingInputError
from ai_video_studio.providers.base import (
    Availability,
    GenerationResult,
    MusicProvider,
    MusicRequest,
)
from ai_video_studio.utils.files import file_signature

SUFFIXES = (".wav", ".mp3", ".flac", ".m4a", ".ogg")


class LibraryMusicProvider(MusicProvider):
    def check_availability(self) -> Availability:
        return Availability(
            True, "uses inputs/music.* in the project, or providers.json music.library.path"
        )

    def _source(self, inputs_dir: Path | None) -> Path | None:
        candidates = [inputs_dir / f"music{s}" for s in SUFFIXES] if inputs_dir else []
        if configured := self.options.get("path"):
            candidates.append(Path(configured))
        return next((c for c in candidates if c.is_file()), None)

    def source_signature(self, request: MusicRequest) -> list[object]:
        return file_signature(self._source(request.inputs_dir))

    def generate_music(self, request: MusicRequest) -> GenerationResult:
        source = self._source(request.inputs_dir)
        if source is None:
            raise MissingInputError(
                "No music file found",
                f"Add music.wav or music.mp3 to {request.inputs_dir}, "
                "or use --music-provider none.",
            )
        target = request.output_stem.with_suffix(source.suffix.lower())
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        return GenerationResult(target, self.name, metadata={"source": source.name})


class NoMusicProvider(MusicProvider):
    def check_availability(self) -> Availability:
        return Availability(True, "the video gets no background music")

    def generate_music(self, request: MusicRequest) -> None:
        return None
