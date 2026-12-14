"""Tiny HTTP client for local model servers (stdlib only)."""

from __future__ import annotations

import json
import shutil
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from ai_video_studio.core.errors import GenerationError

# Local servers must not be routed through a system proxy.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def request_json(
    url: str,
    payload: Any = None,
    *,
    timeout: float = 30.0,
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
) -> Any:
    all_headers = dict(headers or {})
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        all_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=body, headers=all_headers)
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:600]
        raise GenerationError(f"HTTP {exc.code} from {url}: {detail}") from exc
    except (OSError, ValueError) as exc:
        raise GenerationError(f"Request to {url} failed: {exc}") from exc


def download(
    url: str, target: Path, *, timeout: float = 300.0, headers: dict[str, str] | None = None
) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    try:
        request = urllib.request.Request(url, headers=headers or {})
        with _OPENER.open(request, timeout=timeout) as response, partial.open("wb") as out:
            shutil.copyfileobj(response, out)
        partial.replace(target)
    except (OSError, ValueError) as exc:
        partial.unlink(missing_ok=True)
        raise GenerationError(f"Download of {url} failed: {exc}") from exc


def multipart_file(field: str, path: Path) -> tuple[bytes, str]:
    """Encode one file as multipart/form-data. Returns (body, content type)."""
    boundary = uuid.uuid4().hex
    head = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field}"; filename="{path.name}"\r\n'
        "Content-Type: application/octet-stream\r\n\r\n"
    ).encode()
    body = head + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"
