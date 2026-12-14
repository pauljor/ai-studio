"""JSON persistence and content fingerprints."""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any


def read_json(path: Path) -> Any:
    # utf-8-sig: Notepad and PowerShell 5 write a byte order mark.
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_text(path: Path, text: str) -> None:
    """Write atomically so an interrupted run never leaves a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text, encoding="utf-8", newline="\n")
    for attempt in range(20):
        try:
            os.replace(temp, path)
            return
        except PermissionError:  # Windows: a reader (the web UI) has the file open
            if attempt == 19:
                raise
            time.sleep(0.05)


def write_json(path: Path, data: Any) -> None:
    write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def fingerprint(*parts: Any) -> str:
    payload = json.dumps(parts, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def file_signature(path: Path | None) -> list[Any]:
    """Cheap change detector for media files."""
    if path is None or not path.exists():
        return []
    stat = path.stat()
    return [path.name, stat.st_size, stat.st_mtime_ns]
