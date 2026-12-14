"""Render settings and the shared timeline."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RenderSpec:
    width: int
    height: int
    fps: int
    transition: str = "fade"  # default; each scene on the timeline carries its own
    transition_duration: float = 0.5
    music_volume_db: float = -18.0
    ducking: bool = True
    target_lufs: float = -16.0
    effects_volume_db: float = -10.0
    encoder: str = "libx264"
    threads: int = 0
    motion: float = 0.0  # zoom/pan amount for still pictures
    color_filter: str = ""
    output_format: str = "mp4"
    logo: Path | None = None
    logo_position: str = "top-right"
    logo_scale: float = 0.1


@dataclass(frozen=True)
class TimelineScene:
    scene_id: str
    start: float  # where the scene begins on the final timeline
    duration: float  # time the scene occupies (excluding the transition tail)
    voice_start: float
    voice_duration: float
    visual: Path | None = None
    transition: str = "none"  # how this scene hands over to the next
    overlap: float = 0.0  # length of that transition
    movement: str = "static"
    kind: str = "scene"  # scene | intro | outro


@dataclass(frozen=True)
class Timeline:
    scenes: list[TimelineScene]

    @property
    def duration(self) -> float:
        return sum(scene.duration for scene in self.scenes)


@dataclass(frozen=True)
class SoundCue:
    path: Path
    start: float
    duration: float = 0.0  # 0: play the whole file
