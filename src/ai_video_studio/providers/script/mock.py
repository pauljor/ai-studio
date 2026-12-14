"""Deterministic placeholder script. Every line is labelled [MOCK]."""

from __future__ import annotations

from ai_video_studio.models import Scene, Script
from ai_video_studio.providers.base import Availability, ScriptProvider, ScriptRequest


class MockScriptProvider(ScriptProvider):
    is_mock = True

    def check_availability(self) -> Availability:
        return Availability(True, "mock: placeholder text, not AI output")

    def generate_script(self, request: ScriptRequest) -> Script:
        beats = request.style.get("structure") or ["introduction", "detail", "conclusion"]
        count = max(2, min(len(beats), round(request.duration / 7)))
        scenes = [
            Scene(
                id=f"scene_{i + 1:03d}",
                narration=(
                    f"[MOCK] This is the {beats[i % len(beats)]} of a placeholder video "
                    f"about {request.topic}."
                ),
                visual_prompt=f"{request.topic}, {beats[i % len(beats)]}",
                description=f"Placeholder {beats[i % len(beats)]} scene",
                mood=str(request.style.get("music_mood", "")),
            )
            for i in range(count)
        ]
        return Script(
            title=request.topic,
            language=request.language,
            scenes=scenes,
            mood=str(request.style.get("music_mood", "")),
            provider=self.name,
            is_mock=True,
        )
