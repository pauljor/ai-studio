"""Project, script and task state."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class DialogueLine:
    character: str
    line: str


@dataclass
class Scene:
    """One storyboard scene. Everything beyond the words is optional shot design."""

    id: str
    narration: str = ""
    visual_prompt: str = ""
    description: str = ""
    mood: str = ""
    estimated_duration: float = 0.0
    beat: str = ""
    dialogue: list[DialogueLine] = field(default_factory=list)
    characters: list[str] = field(default_factory=list)
    subject: str = ""
    environment: str = ""
    visual_direction: str = ""
    camera_angle: str = ""
    camera_movement: str = ""
    lighting: str = ""
    transition: str = ""
    overlay_text: str = ""
    sound_effects: list[str] = field(default_factory=list)
    background_audio: str = ""
    media: str = ""  # "" (project setting), "image" or "video"
    visual_provider: str = ""  # overrides the project's provider for this scene
    asset: str = ""  # use this library asset instead of generating
    source_image: str = ""  # start from this picture (image-to-image or image-to-video)
    hold: float = 0.0  # minimum time on screen, in seconds

    @property
    def spoken_text(self) -> str:
        return " ".join([self.narration, *(d.line for d in self.dialogue)]).strip()


@dataclass
class Script:
    title: str
    language: str
    scenes: list[Scene]
    mood: str = ""
    provider: str = ""
    is_mock: bool = False
    characters: dict[str, dict[str, str]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Empty optional fields are left out so the file stays easy to edit."""
        data = asdict(self)
        data["scenes"] = [
            {k: v for k, v in scene.items() if v not in ("", [], 0, 0.0)}
            for scene in data["scenes"]
        ]
        if not self.characters:
            del data["characters"]
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Script:
        """Build from already validated data (see schemas.documents)."""
        return cls(
            title=data["title"],
            language=data["language"],
            scenes=[
                Scene(**{**s, "dialogue": [DialogueLine(**d) for d in s.get("dialogue", [])]})
                for s in data["scenes"]
            ],
            mood=data.get("mood", ""),
            provider=data.get("provider", ""),
            is_mock=bool(data.get("is_mock", False)),
            characters=data.get("characters", {}),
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
