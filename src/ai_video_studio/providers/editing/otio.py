"""Write an OpenTimelineIO file so the edit can be continued in Kdenlive (25.04+).

Import with File > OpenTimelineIO Import. Cuts only: transitions and levels are
baked into the MP4 but not into this timeline.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ai_video_studio.models import Timeline
from ai_video_studio.utils.files import write_json


def _time(seconds: float, fps: int) -> dict[str, Any]:
    return {"OTIO_SCHEMA": "RationalTime.1", "rate": fps, "value": round(seconds * fps)}


def _range(duration: float, fps: int) -> dict[str, Any]:
    return {
        "OTIO_SCHEMA": "TimeRange.1",
        "start_time": _time(0, fps),
        "duration": _time(duration, fps),
    }


def _clip(name: str, path: Path, duration: float, fps: int) -> dict[str, Any]:
    return {
        "OTIO_SCHEMA": "Clip.1",
        "name": name,
        "source_range": _range(duration, fps),
        "media_reference": {
            "OTIO_SCHEMA": "ExternalReference.1",
            "target_url": path.resolve().as_posix(),
            "available_range": _range(duration, fps),
        },
    }


def _track(name: str, kind: str, clips: list[dict[str, Any]]) -> dict[str, Any]:
    return {"OTIO_SCHEMA": "Track.1", "name": name, "kind": kind, "children": clips}


def write_otio(
    path: Path,
    name: str,
    timeline: Timeline,
    visuals: list[Path],
    narration: Path,
    music: Path | None,
    fps: int,
) -> Path:
    """`visuals` are clips already cut to (at least) each scene's duration."""
    tracks = [
        _track(
            "Video",
            "Video",
            [
                _clip(s.scene_id, visual, s.duration, fps)
                for s, visual in zip(timeline.scenes, visuals, strict=True)
            ],
        ),
        _track("Narration", "Audio", [_clip("narration", narration, timeline.duration, fps)]),
    ]
    if music:
        tracks.append(_track("Music", "Audio", [_clip("music", music, timeline.duration, fps)]))
    write_json(
        path,
        {
            "OTIO_SCHEMA": "Timeline.1",
            "name": name,
            "tracks": {"OTIO_SCHEMA": "Stack.1", "name": "tracks", "children": tracks},
        },
    )
    return path
