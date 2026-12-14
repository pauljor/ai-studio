"""Deterministic placeholder script. Every line is labelled [MOCK]."""

from __future__ import annotations

from ai_video_studio.models import DialogueLine, Scene, Script
from ai_video_studio.providers.base import Availability, ScriptProvider, ScriptRequest


class MockScriptProvider(ScriptProvider):
    is_mock = True

    def check_availability(self) -> Availability:
        return Availability(True, "mock: placeholder text, not AI output")

    def generate_script(self, request: ScriptRequest) -> Script:
        beats = request.beats or ["introduction", "detail", "conclusion"]
        per_scene = max(3.0, min(7.0, request.max_scene_seconds))
        count = max(2, min(len(beats), round(request.duration / per_scene)))
        scenes = []
        for i in range(count):
            beat = beats[i % len(beats)]
            scene = Scene(
                id=f"scene_{i + 1:03d}",
                narration=f"[MOCK] This is the {beat} of a placeholder about {request.topic}.",
                visual_prompt=f"{request.topic}, {beat}",
                description=f"Placeholder {beat} scene",
                beat=beat,
            )
            if request.dialogue and i == 1:
                scene.characters = ["host", "guest"]
                scene.dialogue = [
                    DialogueLine("host", "[MOCK] What happens next?"),
                    DialogueLine("guest", "[MOCK] This placeholder answers."),
                ]
            scenes.append(scene)
        characters = (
            {
                "host": {"name": "Host", "voice": "mock_low", "description": "the host"},
                "guest": {"name": "Guest", "voice": "mock_high", "description": "the guest"},
            }
            if request.dialogue
            else {}
        )
        return Script(
            title=request.topic,
            language=request.language,
            scenes=scenes,
            provider=self.name,
            is_mock=True,
            characters=characters,
        )
