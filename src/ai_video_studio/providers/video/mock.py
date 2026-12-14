"""Placeholder stills marked MOCK. No model, no GPU, no FFmpeg needed."""

from __future__ import annotations

from ai_video_studio.providers.base import (
    IMAGE_TO_IMAGE,
    IMAGE_TO_VIDEO,
    REFERENCE_IMAGES,
    TEXT_TO_IMAGE,
    TEXT_TO_VIDEO,
    Availability,
    GenerationResult,
    JobStatus,
    VideoProvider,
    VideoRequest,
)
from ai_video_studio.utils.media import write_mock_png


class MockVideoProvider(VideoProvider):
    is_mock = True

    def capabilities(self) -> frozenset[str]:
        return frozenset(
            {TEXT_TO_IMAGE, IMAGE_TO_IMAGE, TEXT_TO_VIDEO, IMAGE_TO_VIDEO, REFERENCE_IMAGES}
        )

    def check_availability(self) -> Availability:
        return Availability(True, "mock: striped placeholders, not AI output")

    def generate_video(self, request: VideoRequest) -> GenerationResult:
        # A still stands in for a clip; the editing provider loops it to length.
        return self.generate_image(request)

    def generate_image(self, request: VideoRequest) -> GenerationResult:
        path = request.output_stem.with_suffix(".png")
        write_mock_png(path, request.width, request.height, variant=request.seed % 997)
        return GenerationResult(path, self.name, is_mock=True)

    def get_status(self, job_id: str) -> JobStatus:
        return JobStatus(job_id, "completed", "mock jobs finish immediately")
