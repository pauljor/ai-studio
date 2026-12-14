"""Wan 2.2 through a local ComfyUI server.

The bundled workflow templates have NOT been run against a live server. If ComfyUI
rejects one, export your own working graph with "Export (API)", add the {{...}}
placeholders, and point providers.json -> video.comfyui.workflows at it.
"""

from __future__ import annotations

import json
import os
import time
import urllib.parse
from pathlib import Path
from typing import Any

from ai_video_studio.core.errors import ConfigError, GenerationError
from ai_video_studio.providers.base import (
    IMAGE_TO_IMAGE,
    IMAGE_TO_VIDEO,
    REFERENCE_IMAGES,
    TEXT_TO_IMAGE,
    TEXT_TO_VIDEO,
    Availability,
    GenerationResult,
    JobStatus,
    VideoProvider,
    VideoRequest,
)
from ai_video_studio.utils.files import read_json
from ai_video_studio.utils.http import download, multipart_file, request_json

TEMPLATES = Path(__file__).parent / "comfy_workflows"
DEFAULT_WORKFLOWS = {
    "t2v": "wan22_ti2v_5b_t2v.json",
    "i2v": "wan22_ti2v_5b_i2v.json",
    "image": "wan22_ti2v_5b_image.json",
}
DEFAULT_URL = "http://127.0.0.1:8188"


def fill_placeholders(node: Any, values: dict[str, Any]) -> Any:
    """Replace strings of the exact form {{name}}, keeping the value's type."""
    if isinstance(node, dict):
        return {k: fill_placeholders(v, values) for k, v in node.items()}
    if isinstance(node, list):
        return [fill_placeholders(v, values) for v in node]
    if isinstance(node, str) and node.startswith("{{") and node.endswith("}}"):
        key = node[2:-2]
        if key not in values:
            raise ConfigError(f"Workflow uses unknown placeholder {node}")
        return values[key]
    return node


def frame_count(seconds: float, fps: int) -> int:
    """Wan needs 4n+1 frames."""
    return max(1, round(seconds * fps / 4)) * 4 + 1


def round_to(value: int, step: int = 32) -> int:
    return max(step, round(value / step) * step)


class ComfyUIVideoProvider(VideoProvider):
    limitations = (
        "image-to-image and reference images need your own exported workflow (see INSTALLATION.md)"
    )

    def capabilities(self) -> frozenset[str]:
        found = {TEXT_TO_IMAGE, TEXT_TO_VIDEO, IMAGE_TO_VIDEO}
        custom = self.options.get("workflows", {})
        if "i2i" in custom:
            found.add(IMAGE_TO_IMAGE)
        if any(
            "{{reference_image}}" in Path(p).read_text(encoding="utf-8")
            for p in custom.values()
            if Path(p).is_file()
        ):
            found.add(REFERENCE_IMAGES)
        return frozenset(found)

    @property
    def url(self) -> str:
        return str(
            os.environ.get("AIVS_COMFYUI_URL") or self.options.get("url") or DEFAULT_URL
        ).rstrip("/")

    def check_availability(self) -> Availability:
        hint = "Start ComfyUI (python main.py) or set AIVS_COMFYUI_URL. See INSTALLATION.md."
        try:
            stats = request_json(f"{self.url}/system_stats", timeout=3)
            models = request_json(f"{self.url}/object_info/UNETLoader", timeout=10)
        except GenerationError as exc:
            return Availability(False, f"no ComfyUI server at {self.url} ({exc})", hint)
        model = self.options.get("model", "")
        if model and not self.options.get("workflows") and model not in json.dumps(models):
            return Availability(
                False,
                f"ComfyUI is running but model '{model}' is not installed",
                "Put it in ComfyUI/models/diffusion_models. See INSTALLATION.md.",
            )
        devices = ", ".join(str(d.get("name")) for d in stats.get("devices", []))
        return Availability(True, f"ComfyUI at {self.url} ({devices})")

    def build_workflow(
        self, request: VideoRequest, mode: str, uploaded_image: str = "", reference: str = ""
    ) -> dict[str, Any]:
        custom = self.options.get("workflows", {}).get(mode)
        if not custom and mode not in DEFAULT_WORKFLOWS:
            raise ConfigError(f"No ComfyUI workflow is configured for '{mode}'")
        path = Path(custom) if custom else TEMPLATES / DEFAULT_WORKFLOWS[mode]
        if not path.is_file():
            raise ConfigError(f"ComfyUI workflow not found: {path}")
        fps = int(self.options.get("fps", 24))
        values = {
            "prompt": request.prompt,
            "negative_prompt": request.negative_prompt,
            "width": round_to(request.width),
            "height": round_to(request.height),
            "length": frame_count(request.duration, fps),
            "fps": fps,
            "seed": request.seed,
            "steps": int(self.options.get("steps", 20)),
            "cfg": float(self.options.get("cfg", 5.0)),
            "model": self.options.get("model", ""),
            "text_encoder": self.options.get("text_encoder", ""),
            "vae": self.options.get("vae", ""),
            "image": uploaded_image,
            "reference_image": reference,
            "filename_prefix": f"aivs/{request.scene_id}",
        }
        workflow: dict[str, Any] = fill_placeholders(read_json(path), values)
        return workflow

    def submit(self, workflow: dict[str, Any]) -> str:
        response = request_json(f"{self.url}/prompt", {"prompt": workflow})
        if not response.get("prompt_id"):
            raise GenerationError(f"ComfyUI rejected the workflow: {response}")
        return str(response["prompt_id"])

    def get_status(self, job_id: str) -> JobStatus:
        history = request_json(f"{self.url}/history/{job_id}")
        entry = history.get(job_id)
        if entry is None:
            queue = request_json(f"{self.url}/queue")
            for key, state in (("queue_running", "running"), ("queue_pending", "queued")):
                if any(job_id in item for item in queue.get(key, [])):
                    return JobStatus(job_id, state)
            return JobStatus(job_id, "unknown", "not in history or queue")
        status = entry.get("status", {})
        if status.get("status_str") == "error":
            return JobStatus(job_id, "failed", json.dumps(status.get("messages", []))[-600:])
        return JobStatus(job_id, "completed")

    def _wait(self, job_id: str) -> None:
        deadline = time.monotonic() + float(self.options.get("timeout_seconds", 3600))
        unknown = 0
        while time.monotonic() < deadline:
            status = self.get_status(job_id)
            if status.state == "completed":
                return
            if status.state == "failed":
                raise GenerationError(f"ComfyUI job failed: {status.detail}")
            unknown = unknown + 1 if status.state == "unknown" else 0
            if unknown >= 5:
                raise GenerationError(f"ComfyUI no longer knows job {job_id} (restarted?)")
            time.sleep(float(self.options.get("poll_seconds", 2)))
        raise GenerationError(f"Timed out waiting for ComfyUI job {job_id}")

    def _fetch_output(self, job_id: str, output_stem: Path) -> Path:
        history = request_json(f"{self.url}/history/{job_id}")
        outputs = history[job_id].get("outputs", {})
        files = [
            item
            for node in outputs.values()
            for value in node.values()
            if isinstance(value, list)
            for item in value
            if isinstance(item, dict) and item.get("filename") and item.get("type") == "output"
        ]
        if not files:
            raise GenerationError(f"ComfyUI job {job_id} produced no output file")
        item = files[0]
        target = output_stem.with_suffix(Path(item["filename"]).suffix.lower())
        query = urllib.parse.urlencode(
            {k: item.get(k, "") for k in ("filename", "subfolder", "type")}
        )
        download(f"{self.url}/view?{query}", target)
        return target

    def _upload(self, image: Path) -> str:
        body, content_type = multipart_file("image", image)
        response = request_json(
            f"{self.url}/upload/image", body=body, headers={"Content-Type": content_type}
        )
        return "/".join(filter(None, [response.get("subfolder"), response["name"]]))

    def _generate(self, request: VideoRequest, mode: str) -> GenerationResult:
        uploaded = self._upload(request.init_image) if request.init_image else ""
        reference = ""
        if request.reference_images and REFERENCE_IMAGES in self.capabilities():
            reference = self._upload(request.reference_images[0])
        job_id = self.submit(self.build_workflow(request, mode, uploaded, reference))
        self._wait(job_id)
        path = self._fetch_output(job_id, request.output_stem)
        return GenerationResult(path, self.name, metadata={"job_id": job_id, "mode": mode})

    def generate_video(self, request: VideoRequest) -> GenerationResult:
        return self._generate(request, "i2v" if request.init_image else "t2v")

    def generate_image(self, request: VideoRequest) -> GenerationResult:
        return self._generate(request, "i2i" if request.init_image else "image")
