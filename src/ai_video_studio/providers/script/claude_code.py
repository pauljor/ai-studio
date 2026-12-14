"""Hand-off to Claude Code: the agent writes script.json, the pipeline validates it.

No API is called. The provider writes the brief, then stops with exit code 4 until the
file exists.
"""

from __future__ import annotations

import json

from ai_video_studio.core.errors import AwaitingInputError, ProjectError
from ai_video_studio.models import Script
from ai_video_studio.providers.base import Availability, ScriptProvider, ScriptRequest
from ai_video_studio.schemas.documents import validate_script
from ai_video_studio.utils.files import read_json, write_text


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
        project_id = request.project_dir.name
        write_text(
            request.project_dir / "script_request.md",
            f"# Script request\n\nWrite `{script_path}`, then run:\n\n"
            f"    python -m ai_video_studio generate-script --project {project_id}\n\n"
            f"{request.brief}",
        )
        raise AwaitingInputError(
            f"Waiting for a script at {script_path}",
            f"In Claude Code, ask: 'write the script for project {project_id}'. "
            f"The brief is in {request.project_dir / 'script_request.md'}",
        )
