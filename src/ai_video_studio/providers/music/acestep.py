"""ACE-Step 1.5 through its local REST server (`uv run acestep-api`).

Written from the published API docs; not yet tested against a live server.
"""

from __future__ import annotations

import json
import os
import time
import urllib.parse
from typing import Any

from ai_video_studio.core.errors import GenerationError
from ai_video_studio.providers.base import (
    Availability,
    GenerationResult,
    MusicProvider,
    MusicRequest,
)
from ai_video_studio.utils.http import download, request_json

DEFAULT_URL = "http://127.0.0.1:8001"
MIN_SECONDS, MAX_SECONDS = 10.0, 600.0


class AceStepMusicProvider(MusicProvider):
    @property
    def url(self) -> str:
        return str(
            os.environ.get("AIVS_ACESTEP_URL") or self.options.get("url") or DEFAULT_URL
        ).rstrip("/")

    def _headers(self) -> dict[str, str]:
        key = os.environ.get("AIVS_ACESTEP_API_KEY")
        return {"Authorization": f"Bearer {key}"} if key else {}

    def check_availability(self) -> Availability:
        try:
            request_json(f"{self.url}/health", timeout=3, headers=self._headers())
        except GenerationError as exc:
            return Availability(
                False,
                f"no ACE-Step server at {self.url} ({exc})",
                "Start it with 'uv run acestep-api' or set AIVS_ACESTEP_URL. See INSTALLATION.md.",
            )
        return Availability(True, f"ACE-Step API at {self.url}")

    def _wait(self, task_id: str) -> dict[str, Any]:
        deadline = time.monotonic() + float(self.options.get("timeout_seconds", 1800))
        while time.monotonic() < deadline:
            response = request_json(
                f"{self.url}/query_result", {"task_id_list": [task_id]}, headers=self._headers()
            )
            entry = (response.get("data") or [{}])[0]
            if entry.get("status") == 2:
                raise GenerationError(f"ACE-Step task failed: {entry.get('result')}")
            if entry.get("status") == 1:
                items = json.loads(entry["result"])
                if not items or not items[0].get("file"):
                    raise GenerationError("ACE-Step returned no audio file")
                return dict(items[0])
            time.sleep(float(self.options.get("poll_seconds", 2)))
        raise GenerationError(f"Timed out waiting for ACE-Step task {task_id}")

    def generate_music(self, request: MusicRequest) -> GenerationResult:
        duration = min(MAX_SECONDS, max(MIN_SECONDS, request.duration))
        payload = {
            "prompt": request.prompt,
            "lyrics": "[Instrumental]" if request.instrumental else "",
            "audio_duration": duration,
            "audio_format": "wav",
            "use_random_seed": False,
            "seed": request.seed,
        }
        response = request_json(f"{self.url}/release_task", payload, headers=self._headers())
        task_id = (response.get("data") or {}).get("task_id")
        if not task_id:
            raise GenerationError(f"ACE-Step rejected the request: {response}")
        item = self._wait(str(task_id))
        target = request.output_stem.with_suffix(".wav")
        download(
            urllib.parse.urljoin(self.url + "/", item["file"]), target, headers=self._headers()
        )
        return GenerationResult(target, self.name, duration=duration, metadata={"task_id": task_id})
