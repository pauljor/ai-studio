"""The programmatic API used by the CLI, the web interface, scripts and agents."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from ai_video_studio.core.direction import resolve
from ai_video_studio.core.errors import ProjectError
from ai_video_studio.core.pipeline import STAGES, run_stages, select
from ai_video_studio.core.project_manager import ProjectManager, now
from ai_video_studio.core.task_manager import Progress, TaskManager
from ai_video_studio.models import Project, StageState
from ai_video_studio.providers.base import Availability
from ai_video_studio.providers.registry import KINDS, available_names, create_provider
from ai_video_studio.schemas import defaults
from ai_video_studio.schemas.config import (
    Config,
    deep_merge,
    load_config,
    migrate_settings,
)
from ai_video_studio.services.context import StageContext
from ai_video_studio.utils.hardware import detect_hardware, profile_name

_STAGE_PROVIDER = {"script": "script", "visuals": "video", "voice": "voice", "audio": "music",
                   "compose": "editing", "assembly": "editing", "export": "editing"}  # fmt: skip


def detected_profile(root: Path) -> str:
    return profile_name(detect_hardware(root))


class Orchestrator:
    def __init__(self, config: Config, progress: Progress = lambda _: None) -> None:
        self.config = config
        self.progress = progress
        self.projects = ProjectManager(config.projects_dir)
        self.profile_detector = detected_profile

    @classmethod
    def from_root(cls, root: Path, progress: Progress = lambda _: None) -> Orchestrator:
        return cls(load_config(root), progress)

    def settings_for(
        self, overrides: dict[str, Any] | None = None, preset: str | None = None
    ) -> dict[str, Any]:
        """Precedence: overrides, then preset, then config/settings.json."""
        settings = self.config.settings
        if preset:
            settings = self.config.apply_preset(settings, preset)
        settings = deep_merge(settings, migrate_settings(overrides or {}))
        self.config.validate(settings)
        for kind, name in settings["providers"].items():
            if name:
                create_provider(kind, name, self.config.providers)  # fail early on typos
        return settings

    def create_project(
        self,
        topic: str,
        overrides: dict[str, Any] | None = None,
        preset: str | None = None,
        script_file: Path | None = None,
    ) -> Project:
        overrides = dict(overrides or {})
        if script_file is not None:
            overrides = deep_merge({"providers": {"script": "manual"}}, overrides)
        settings = self.settings_for(overrides, preset)
        if settings["hardware"]["profile"] == "auto":
            settings = deep_merge(
                settings, {"hardware": {"profile": self.profile_detector(self.config.root)}}
            )
        project = self.projects.create(topic, settings, script_file)
        project.stages["input"] = StageState("completed", now())
        self.projects.save(project)
        return project

    def context(self, project_id: str, force: bool = False) -> StageContext:
        project = self.projects.load(project_id)
        # Projects saved by an older version lack newer settings.
        project.settings = deep_merge(defaults.SETTINGS, migrate_settings(project.settings))
        self.config.validate(project.settings)
        tasks = TaskManager(self.projects, project, self.progress)
        return StageContext(self.config, self.projects, project, tasks, self.progress, force)

    def update_settings(self, project_id: str, changes: dict[str, Any]) -> Project:
        """Change a project's configuration; only affected stages are redone."""
        ctx = self.context(project_id)
        ctx.project.settings = deep_merge(ctx.project.settings, migrate_settings(changes))
        self.config.validate(ctx.project.settings)
        resolve(ctx.project.settings, self.config.catalog)
        self.projects.save(ctx.project)
        return ctx.project

    def run(
        self,
        project_id: str,
        stages: Sequence[str] = (),
        *,
        force: bool = False,
        provider: str | None = None,
        start: str = "",
        end: str = "",
    ) -> StageContext:
        """Run stages (default: the project's workflow). `provider` is remembered."""
        ctx = self.context(project_id, force)
        stages = list(stages) or select(ctx.direction.stages, start, end)
        if provider:
            kinds = {_STAGE_PROVIDER[s] for s in stages if s in _STAGE_PROVIDER}
            if len(kinds) != 1:
                raise ProjectError("A provider can only be chosen for a single kind of stage")
            kind = kinds.pop()
            create_provider(kind, provider, self.config.providers)
            ctx.project.settings["providers"][kind] = provider
        run_stages(ctx, stages)
        return ctx

    def save_preset(self, name: str, settings: dict[str, Any], description: str = "") -> Path:
        """Save the differences from the configured defaults as a reusable preset."""

        def difference(new: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
            result: dict[str, Any] = {}
            for key, value in new.items():
                if isinstance(value, dict) and isinstance(base.get(key), dict):
                    if inner := difference(value, base[key]):
                        result[key] = inner
                elif value != base.get(key):
                    result[key] = value
            return result

        changed = difference(settings, self.config.settings)
        for machine_specific in ("hardware", "output_dir", "projects_dir", "assets_dir"):
            changed.pop(machine_specific, None)
        self.config.validate(deep_merge(self.config.settings, changed))
        return self.config.catalog.save(
            "presets", name, {"description": description or name, "settings": changed}
        )

    def provider_report(self) -> list[tuple[str, str, bool, Availability]]:
        """(kind, name, is the default, availability) for every registered provider."""
        report = []
        for kind in KINDS:
            if kind == "image":
                continue
            for name in available_names(kind, self.config.providers):
                provider = create_provider(kind, name, self.config.providers)
                default = self.config.settings["providers"][kind] == name
                report.append((kind, name, default, provider.check_availability()))
        return report


__all__ = ["STAGES", "Orchestrator"]
