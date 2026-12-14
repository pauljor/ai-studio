"""The programmatic API used by the CLI, scripts and agents."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from ai_video_studio.core.errors import ProjectError
from ai_video_studio.core.pipeline import STAGES, run_stages
from ai_video_studio.core.project_manager import ProjectManager, now
from ai_video_studio.core.task_manager import Progress, TaskManager
from ai_video_studio.models import Project, StageState
from ai_video_studio.providers.base import Availability
from ai_video_studio.providers.registry import KINDS, available_names, create_provider
from ai_video_studio.schemas import defaults
from ai_video_studio.schemas.config import Config, deep_merge, load_config, validate_settings
from ai_video_studio.services.context import StageContext

_STAGE_PROVIDER = {"script": "script", "scenes": "video", "voice": "voice", "music": "music",
                   "assembly": "editing", "export": "editing"}  # fmt: skip


class Orchestrator:
    def __init__(self, config: Config, progress: Progress = lambda _: None) -> None:
        self.config = config
        self.progress = progress
        self.projects = ProjectManager(config.projects_dir)

    @classmethod
    def from_root(cls, root: Path, progress: Progress = lambda _: None) -> Orchestrator:
        return cls(load_config(root), progress)

    def create_project(
        self,
        topic: str,
        overrides: dict[str, Any] | None = None,
        preset: str | None = None,
        script_file: Path | None = None,
    ) -> Project:
        """Settings precedence: overrides, then preset, then config/settings.json."""
        settings = self.config.settings
        if preset:
            settings = self.config.apply_preset(settings, preset)
        overrides = dict(overrides or {})
        if script_file is not None:
            overrides = deep_merge({"providers": {"script": "manual"}}, overrides)
        settings = deep_merge(settings, overrides)
        validate_settings(settings)
        self.config.content_type(settings["content_type"])
        for kind, name in settings["providers"].items():
            create_provider(kind, name, self.config.providers)  # fail early on typos
        project = self.projects.create(topic, settings, script_file)
        project.stages["input"] = StageState("completed", now())
        self.projects.save(project)
        return project

    def context(self, project_id: str, force: bool = False) -> StageContext:
        project = self.projects.load(project_id)
        # Projects saved by an older version lack newer settings.
        project.settings = deep_merge(defaults.SETTINGS, project.settings)
        validate_settings(project.settings)
        tasks = TaskManager(self.projects, project, self.progress)
        return StageContext(self.config, self.projects, project, tasks, self.progress, force)

    def run(
        self,
        project_id: str,
        stages: Sequence[str] = tuple(STAGES),
        *,
        force: bool = False,
        provider: str | None = None,
    ) -> StageContext:
        """Run stages in order. `provider` switches the back end and is remembered."""
        ctx = self.context(project_id, force)
        if provider:
            kinds = {_STAGE_PROVIDER[s] for s in stages if s in _STAGE_PROVIDER}
            if len(kinds) != 1:
                raise ProjectError("A provider can only be chosen for a single kind of stage")
            kind = kinds.pop()
            create_provider(kind, provider, self.config.providers)
            ctx.project.settings["providers"][kind] = provider
        run_stages(ctx, stages)
        return ctx

    def provider_report(self) -> list[tuple[str, str, bool, Availability]]:
        """(kind, name, is the default, availability) for every registered provider."""
        report = []
        for kind in KINDS:
            for name in available_names(kind, self.config.providers):
                provider = create_provider(kind, name, self.config.providers)
                default = self.config.settings["providers"][kind] == name
                report.append((kind, name, default, provider.check_availability()))
        return report
