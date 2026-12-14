"""Hand-off to Claude Code: the agent writes script.json, the pipeline validates it.

No API is called. The provider writes a brief, then stops with exit code 4 until the
file exists.
"""

from __future__ import annotations

import json

from ai_video_studio.core.errors import AwaitingInputError, ProjectError
from ai_video_studio.models import Script
from ai_video_studio.providers.base import Availability, ScriptProvider, ScriptRequest
from ai_video_studio.schemas.documents import validate_script
from ai_video_studio.utils.files import read_json, write_text

BRIEF = """# Script request

Write `{script_path}` for this video, then run:

    python -m ai_video_studio generate-script --project {project_id}

- Topic: {topic}
- Content type: {content_type}
- Language: {language}
- Target duration: {duration:.0f} seconds (about {words} spoken words in total)
- Tone: {tone}
- Visual style: {visual_style}
- Music mood: {music_mood}
- Suggested structure: {structure}

## Format

```json
{{
  "title": "...",
  "language": "{language}",
  "mood": "overall music mood",
  "scenes": [
    {{
      "id": "scene_001",
      "narration": "Words spoken in this scene (one or two sentences).",
      "visual_prompt": "Detailed prompt for the video model: subject, action, camera, light.",
      "description": "Short human description",
      "mood": "scene mood"
    }}
  ]
}}
```

## Rules

- Check facts before stating them.
- Visual prompts describe what is seen; they never ask for on-screen text.
- Keep each scene to about {scene_seconds} seconds of speech.
"""


class ClaudeCodeScriptProvider(ScriptProvider):
    def check_availability(self) -> Availability:
        return Availability(True, "agent hand-off: Claude Code authors script.json")

    def generate_script(self, request: ScriptRequest) -> Script:
        script_path = request.project_dir / "script.json"
        if script_path.is_file():
            try:
                data = read_json(script_path)
            except json.JSONDecodeError as exc:
                raise ProjectError(f"script.json is not valid JSON: {exc}") from exc
            script = Script.from_dict(validate_script(data))
            script.provider = self.name
            return script
        style = request.style
        write_text(
            request.project_dir / "script_request.md",
            BRIEF.format(
                script_path=script_path,
                project_id=request.project_dir.name,
                topic=request.topic,
                content_type=request.content_type,
                language=request.language,
                duration=request.duration,
                words=round(request.duration * style.get("words_per_minute", 150) / 60),
                tone=style.get("tone", ""),
                visual_style=style.get("visual_style", ""),
                music_mood=style.get("music_mood", ""),
                structure=", ".join(style.get("structure", [])),
                scene_seconds=8,
            ),
        )
        raise AwaitingInputError(
            f"Waiting for a script at {script_path}",
            f"In Claude Code, ask: 'write the script for project {request.project_dir.name}'. "
            f"The brief is in {request.project_dir / 'script_request.md'}",
        )
