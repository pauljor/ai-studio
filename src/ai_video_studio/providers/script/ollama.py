"""Write scripts with a local language model served by Ollama (free, offline).

Written from Ollama's API documentation; not yet tested against a live server.
"""

from __future__ import annotations

import json
import os

from ai_video_studio.core.errors import GenerationError, ProjectError
from ai_video_studio.models import Script
from ai_video_studio.providers.base import Availability, ScriptProvider, ScriptRequest
from ai_video_studio.schemas.documents import validate_script
from ai_video_studio.utils.http import request_json

DEFAULT_URL = "http://127.0.0.1:11434"
HINT = "Install Ollama, run 'ollama pull <model>' and set providers.json script.ollama.model."


class OllamaScriptProvider(ScriptProvider):
    limitations = "small local models can get facts and formatting wrong; review the script"

    @property
    def url(self) -> str:
        return str(
            os.environ.get("AIVS_OLLAMA_URL") or self.options.get("url") or DEFAULT_URL
        ).rstrip("/")

    @property
    def model(self) -> str:
        return str(os.environ.get("AIVS_OLLAMA_MODEL") or self.options.get("model") or "")

    def check_availability(self) -> Availability:
        try:
            tags = request_json(f"{self.url}/api/tags", timeout=3)
        except GenerationError as exc:
            return Availability(False, f"no Ollama server at {self.url} ({exc})", HINT)
        names = [str(m.get("name", "")) for m in tags.get("models", [])]
        if not self.model:
            return Availability(False, "no model configured", HINT)
        if self.model not in names and f"{self.model}:latest" not in names:
            return Availability(False, f"model '{self.model}' is not installed", HINT)
        return Availability(True, f"Ollama at {self.url}, model {self.model}")

    def generate_script(self, request: ScriptRequest) -> Script:
        response = request_json(
            f"{self.url}/api/generate",
            {
                "model": self.model,
                "prompt": f"{request.brief}\nReply with the JSON object only.",
                "format": "json",
                "stream": False,
            },
            timeout=float(self.options.get("timeout_seconds", 900)),
        )
        try:
            data = json.loads(response["response"])
            data.setdefault("language", request.language)
            data.pop("is_mock", None)
            script = Script.from_dict(validate_script(data))
        except (KeyError, TypeError, AttributeError, ValueError, ProjectError) as exc:
            # GenerationError is retried by the task manager.
            raise GenerationError(f"The model did not return a usable script: {exc}") from exc
        script.provider = self.name
        return script
