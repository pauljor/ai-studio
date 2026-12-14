"""Project, script and task state."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Scene:
    id: str
    narration: str
    visual_prompt: str
    description: str = ""
    mood: str = ""
    estimated_duration: float = 0.0


@dataclass
class Script:
    title: str
    language: str
    scenes: list[Scene]
    mood: str = ""
    provider: str = ""
    is_mock: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Script:
        """Build from already validated data (see schemas.documents)."""
        return cls(
            title=data["title"],
            language=data["language"],
            scenes=[Scene(**scene) for scene in data["scenes"]],
            mood=data.get("mood", ""),
            provider=data.get("provider", ""),
            is_mock=bool(data.get("is_mock", False)),
        )


@dataclass
class StageState:
    status: str = "pending"  # pending | running | completed | failed | waiting
    updated_at: str = ""
    error: str = ""


@dataclass
class TaskRecord:
    """One generated artifact. `input_hash` decides whether it can be reused."""

    status: str = "pending"  # pending | running | completed | failed
    input_hash: str = ""
    outputs: list[str] = field(default_factory=list)  # relative to the project directory
    provider: str = ""
    is_mock: bool = False
    attempts: int = 0
    error: str = ""
    updated_at: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Project:
    id: str
    topic: str
    created_at: str
    settings: dict[str, Any]
    source_script: str = ""  # relative path of a user-provided script
    stages: dict[str, StageState] = field(default_factory=dict)
    tasks: dict[str, TaskRecord] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Project:
        return cls(
            id=data["id"],
            topic=data["topic"],
            created_at=data["created_at"],
            settings=data["settings"],
            source_script=data.get("source_script", ""),
            stages={k: StageState(**v) for k, v in data.get("stages", {}).items()},
            tasks={k: TaskRecord(**v) for k, v in data.get("tasks", {}).items()},
        )
