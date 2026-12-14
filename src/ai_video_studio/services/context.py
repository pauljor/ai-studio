"""Everything a stage needs about the project being worked on."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any, cast

from ai_video_studio.assets import PREFIX, AssetLibrary
from ai_video_studio.core.direction import Direction, resolve
from ai_video_studio.core.errors import ConfigError, ProjectError
from ai_video_studio.core.project_manager import ProjectManager
from ai_video_studio.core.task_manager import Progress, TaskManager
from ai_video_studio.models import Project, RenderSpec, Script
from ai_video_studio.providers.base import (
    EditingProvider,
    MusicProvider,
    Provider,
    ScriptProvider,
    SfxProvider,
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
    _providers: dict[tuple[str, str], Provider] = field(default_factory=dict)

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

    def reload_script(self) -> Script:
        self.__dict__.pop("script", None)
        return self.script

    @cached_property
    def direction(self) -> Direction:
        return resolve(self.settings, self.config.catalog)

    @cached_property
    def assets(self) -> AssetLibrary:
        return AssetLibrary(self.config.assets_dir)

    def file_for(self, reference: str) -> Path:
        """An 'asset:name' reference, or a path relative to the project's inputs."""
        if reference.startswith(PREFIX):
            return self.assets.path(reference)
        path = (self.inputs_dir / reference).resolve()
        if not path.is_relative_to(self.inputs_dir.resolve()):
            raise ProjectError(f"'{reference}' must stay inside the project's inputs folder")
        if not path.is_file():
            raise ProjectError(f"File not found: {path}")
        return path

    def character(self, character_id: str) -> dict[str, str]:
        """Defined in script.json, else reusable from library/characters."""
        if character_id in self.script.characters:
            return {"name": character_id, **self.script.characters[character_id]}
        try:
            entry = self.config.catalog.get("characters", character_id)
        except ConfigError:
            raise ProjectError(
                f"Unknown character '{character_id}'",
                "Define it under 'characters' in script.json or in library/characters/.",
            ) from None
        return {k: str(v) for k, v in entry.items()}

    def environment(self, value: str) -> dict[str, str]:
        """A library environment by id, else the text itself."""
        if value and value in self.config.catalog.ids("environments"):
            return {k: str(v) for k, v in self.config.catalog.get("environments", value).items()}
        return {"name": value, "description": value}

    def provider(self, kind: str, name: str = "") -> Provider:
        if not name:
            name = self.settings["providers"][kind]
            if kind == "image" and not name:
                name = self.settings["providers"]["video"]
        key = (kind, name)
        if key not in self._providers:
            config = self.config.providers
            if kind == "sfx" and name == "library":
                options = {**config["sfx"].get(name, {}), "directory": str(self.config.assets_dir)}
                config = {**config, "sfx": {**config["sfx"], name: options}}
            self._providers[key] = create_provider(kind, name, config)
        return self._providers[key]

    def chain(self, kind: str, override: str = "") -> list[Provider]:
        """The configured provider followed by any fallbacks."""
        primary = self.provider(kind, override)
        if override:
            return [primary]
        backups = self.settings["fallbacks"].get(kind, [])
        return [primary, *(self.provider(kind, n) for n in backups)]

    def usable(self, chain: list[Provider]) -> Provider:
        """First available provider of a chain; raises the primary's error if none is."""
        if len(chain) > 1:
            for index, candidate in enumerate(chain):
                status = candidate.check_availability()
                if status.available:
                    if index:
                        self.progress(
                            f"  WARNING: '{chain[0].name}' is unavailable; "
                            f"using fallback '{candidate.name}'"
                        )
                    return candidate
        chain[0].require_available()
        return chain[0]

    @property
    def script_provider(self) -> ScriptProvider:
        return cast(ScriptProvider, self.provider("script"))

    @property
    def video_provider(self) -> VideoProvider:
        return cast(VideoProvider, self.provider("video"))

    @property
    def voice_provider(self) -> VoiceProvider:
        return cast(VoiceProvider, self.provider("voice"))

    @property
    def music_provider(self) -> MusicProvider:
        return cast(MusicProvider, self.provider("music"))

    @property
    def sfx_provider(self) -> SfxProvider:
        return cast(SfxProvider, self.provider("sfx"))

    @property
    def editing_provider(self) -> EditingProvider:
        return cast(EditingProvider, self.provider("editing"))

    @property
    def frame(self) -> tuple[int, int]:
        return resolution_for(self.settings["aspect_ratio"], self.settings["resolution"])

    @property
    def encoder(self) -> str:
        chosen = str(self.settings["hardware"]["encoder"])
        if chosen != "auto":
            return chosen
        profile = self.settings["hardware"]["profile"]
        if profile == "auto":
            return "libx264"
        return str(self.config.catalog.get("hardware", profile)["encoder"])

    @property
    def render_spec(self) -> RenderSpec:
        settings, direction = self.settings, self.direction
        width, height = self.frame
        logo = settings["logo"]["asset"]
        return RenderSpec(
            width=width,
            height=height,
            fps=int(settings["fps"]),
            transition=direction.transition,
            transition_duration=float(direction.transition_duration),
            music_volume_db=float(settings["audio"]["music_volume_db"]),
            ducking=settings["audio"]["ducking"],
            target_lufs=float(settings["audio"]["target_lufs"]),
            effects_volume_db=float(settings["sound_effects"]["volume_db"]),
            encoder=self.encoder,
            threads=int(settings["hardware"]["threads"]),
            motion=direction.motion,
            color_filter=direction.color_filter,
            output_format=settings["output_format"],
            logo=self.file_for(logo) if logo else None,
            logo_position=settings["logo"]["position"],
            logo_scale=float(settings["logo"]["scale"]),
        )
