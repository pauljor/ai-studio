"""Render settings and the shared timeline."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RenderSpec:
    width: int
    height: int
    fps: int
    transition: str = "fade"  # "none" or an FFmpeg xfade transition name
    transition_duration: float = 0.5
    music_volume_db: float = -18.0
    ducking: bool = True
    target_lufs: float = -16.0
    encoder: str = "libx264"
    threads: int = 0
    still_zoom: bool = False

    @property
    def overlap(self) -> float:
        return 0.0 if self.transition == "none" else self.transition_duration


@dataclass(frozen=True)
class TimelineScene:
    scene_id: str
    start: float  # where the scene begins on the final timeline
    duration: float  # time the scene occupies (excluding the transition tail)
    voice_start: float
    voice_duration: float
    visual: Path | None = None


@dataclass(frozen=True)
class Timeline:
    scenes: list[TimelineScene]

    @property
    def duration(self) -> float:
        return sum(scene.duration for scene in self.scenes)
