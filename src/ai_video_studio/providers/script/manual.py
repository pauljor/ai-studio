"""Use a script supplied by the user (.txt/.md paragraphs, or script.json format). No AI."""

from __future__ import annotations

import json
import re

from ai_video_studio.core.errors import ProjectError
from ai_video_studio.models import Scene, Script
from ai_video_studio.providers.base import Availability, ScriptProvider, ScriptRequest
from ai_video_studio.schemas.documents import validate_script
from ai_video_studio.utils.files import read_json

MAX_WORDS_PER_SCENE = 30


def split_into_scenes(text: str, max_words: int = MAX_WORDS_PER_SCENE) -> list[str]:
    """One scene per paragraph; long paragraphs break at sentence ends."""
    scenes: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text):
        cleaned = " ".join(
            line.strip() for line in paragraph.splitlines() if not line.startswith("#")
        ).strip()
        if not cleaned:
            continue
        current: list[str] = []
        for sentence in re.split(r"(?<=[.!?。！？])\s+", cleaned):  # noqa: RUF001 (CJK punctuation)
            if current and len(" ".join([*current, sentence]).split()) > max_words:
                scenes.append(" ".join(current))
                current = []
            current.append(sentence)
        scenes.append(" ".join(current))
    return scenes


class ManualScriptProvider(ScriptProvider):
    def check_availability(self) -> Availability:
        return Availability(True, "splits a user-provided script into scenes")

    def generate_script(self, request: ScriptRequest) -> Script:
        path = request.source_path
        if path is None or not path.is_file():
            raise ProjectError(
                "The manual script provider needs a script file",
                "Create the project with --script path/to/script.txt",
            )
        if path.suffix.lower() == ".json":
            try:
                data = read_json(path)
            except json.JSONDecodeError as exc:
                raise ProjectError(f"{path.name} is not valid JSON: {exc}") from exc
            script = Script.from_dict(validate_script(data))
            script.provider = self.name
            return script
        paragraphs = split_into_scenes(path.read_text(encoding="utf-8-sig"))
        if not paragraphs:
            raise ProjectError(f"{path.name} contains no narration text")
        style = str(request.style.get("visual_style", ""))
        scenes = [
            Scene(
                id=f"scene_{i:03d}",
                narration=text,
                visual_prompt=", ".join(filter(None, [request.topic, text[:200], style])),
            )
            for i, text in enumerate(paragraphs, start=1)
        ]
        return Script(
            title=request.topic,
            language=request.language,
            scenes=scenes,
            mood=str(request.style.get("music_mood", "")),
            provider=self.name,
        )
