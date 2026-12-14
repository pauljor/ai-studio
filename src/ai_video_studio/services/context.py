"""Everything a stage needs about the project being worked on."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any, cast

from ai_video_studio.core.project_manager import ProjectManager
from ai_video_studio.core.task_manager import Progress, TaskManager
from ai_video_studio.models import Project, RenderSpec, Script
from ai_video_studio.providers.base import (
    EditingProvider,
    MusicProvider,
    Provider,
    ScriptProvider,
    VideoProvider,
    VoiceProvider,
)
from ai_video_studio.providers.registry import create_provider
from ai_video_studio.schemas.config import Config, resolution_for


@dataclass
class StageContext:
    config: Config
    manager: ProjectManager
    project: Project
    tasks: TaskManager
    progress: Progress
    force: bool = False

    @property
    def settings(self) -> dict[str, Any]:
        return self.project.settings

    @property
    def directory(self) -> Path:
        return self.manager.directory(self.project.id)

    @property
    def inputs_dir(self) -> Path:
        return self.directory / "inputs"

    @cached_property
    def script(self) -> Script:
        return self.manager.load_script(self.project.id)

    @cached_property
    def style(self) -> dict[str, Any]:
        return self.config.content_type(self.settings["content_type"])

    def _provider(self, kind: str) -> Provider:
        return create_provider(kind, self.settings["providers"][kind], self.config.providers)

    @cached_property
    def script_provider(self) -> ScriptProvider:
        return cast(ScriptProvider, self._provider("script"))

    @cached_property
    def video_provider(self) -> VideoProvider:
        return cast(VideoProvider, self._provider("video"))

    @cached_property
    def voice_provider(self) -> VoiceProvider:
        return cast(VoiceProvider, self._provider("voice"))

    @cached_property
    def music_provider(self) -> MusicProvider:
        return cast(MusicProvider, self._provider("music"))

    @cached_property
    def editing_provider(self) -> EditingProvider:
        return cast(EditingProvider, self._provider("editing"))

    @property
    def render_spec(self) -> RenderSpec:
        settings = self.settings
        width, height = resolution_for(settings["aspect_ratio"], settings["resolution"])
        return RenderSpec(
            width=width,
            height=height,
            fps=int(settings["fps"]),
            transition=settings["transition"]["type"],
            transition_duration=float(settings["transition"]["duration"]),
            music_volume_db=float(settings["audio"]["music_volume_db"]),
            ducking=settings["audio"]["ducking"],
            target_lufs=float(settings["audio"]["target_lufs"]),
            encoder=settings["hardware"]["encoder"],
            threads=int(settings["hardware"]["threads"]),
            still_zoom=settings["still_zoom"],
        )
