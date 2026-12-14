"""Use clips or images you supply in projects/<id>/inputs. The no-GPU route to real videos."""

from __future__ import annotations

import shutil
from pathlib import Path

from ai_video_studio.core.errors import MissingInputError
from ai_video_studio.providers.base import (
    IMAGE_TO_VIDEO,
    TEXT_TO_IMAGE,
    TEXT_TO_VIDEO,
    Availability,
    GenerationResult,
    JobStatus,
    VideoProvider,
    VideoRequest,
)
from ai_video_studio.utils.files import file_signature

VIDEO_SUFFIXES = (".mp4", ".mov", ".webm", ".mkv")
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")


def find_input(inputs_dir: Path, stem: str, suffixes: tuple[str, ...]) -> Path | None:
    for suffix in suffixes:
        candidate = inputs_dir / f"{stem}{suffix}"
        if candidate.is_file():
            return candidate
    return None


class LibraryVideoProvider(VideoProvider):
    limitations = "uses only files you supply"

    def capabilities(self) -> frozenset[str]:
        return frozenset({TEXT_TO_IMAGE, TEXT_TO_VIDEO, IMAGE_TO_VIDEO})

    def check_availability(self) -> Availability:
        return Availability(True, "uses files you place in projects/<id>/inputs")

    def source_signature(self, request: VideoRequest) -> list[object]:
        """Makes a replaced input file count as changed input."""
        if request.inputs_dir is None:
            return []
        found = find_input(request.inputs_dir, request.scene_id, VIDEO_SUFFIXES + IMAGE_SUFFIXES)
        return file_signature(found)

    def _copy(self, request: VideoRequest, suffixes: tuple[str, ...]) -> GenerationResult:
        source = (
            find_input(request.inputs_dir, request.scene_id, suffixes)
            if request.inputs_dir
            else None
        )
        if source is None:
            raise MissingInputError(
                f"No file for {request.scene_id}",
                f"Add {request.scene_id} ({', '.join(suffixes)}) to {request.inputs_dir}. "
                f"Prompt: {request.prompt}",
            )
        target = request.output_stem.with_suffix(source.suffix.lower())
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        return GenerationResult(target, self.name, metadata={"source": source.name})

    def generate_video(self, request: VideoRequest) -> GenerationResult:
        return self._copy(request, VIDEO_SUFFIXES + IMAGE_SUFFIXES)

    def generate_image(self, request: VideoRequest) -> GenerationResult:
        return self._copy(request, IMAGE_SUFFIXES)

    def get_status(self, job_id: str) -> JobStatus:
        return JobStatus(job_id, "completed", "file copies finish immediately")
