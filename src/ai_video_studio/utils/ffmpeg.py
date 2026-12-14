"""Locate and run FFmpeg."""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

from ai_video_studio.core.errors import GenerationError, ProviderUnavailableError

log = logging.getLogger(__name__)

INSTALL_HINT = "Install it (winget install Gyan.FFmpeg) or set AIVS_FFMPEG. See INSTALLATION.md."


def find_binary(name: str) -> str | None:
    override = os.environ.get(f"AIVS_{name.upper()}")
    if override:
        return override if Path(override).is_file() else None
    return shutil.which(name)


def run_ffmpeg(args: Sequence[str], *, cwd: Path | None = None) -> None:
    binary = find_binary("ffmpeg")
    if not binary:
        raise ProviderUnavailableError("FFmpeg was not found", INSTALL_HINT)
    command = [binary, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *args]
    log.debug("running ffmpeg", extra={"args_": " ".join(command)})
    result = subprocess.run(
        command, cwd=cwd, capture_output=True, text=True, errors="replace", check=False
    )
    if result.returncode != 0:
        tail = "\n".join(result.stderr.strip().splitlines()[-12:])
        raise GenerationError(f"FFmpeg failed (exit {result.returncode}):\n{tail}")


def has_filter(name: str) -> bool:
    binary = find_binary("ffmpeg")
    if not binary:
        return False
    result = subprocess.run(
        [binary, "-hide_banner", "-filters"], capture_output=True, text=True, check=False
    )
    return re.search(rf"^\s*\S+\s+{re.escape(name)}\s", result.stdout, re.MULTILINE) is not None


def probe_duration(path: Path) -> float:
    """Media duration in seconds, using ffprobe when present and ffmpeg otherwise."""
    ffprobe = find_binary("ffprobe")
    if ffprobe:
        result = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
             str(path)],
            capture_output=True, text=True, check=False,
        )  # fmt: skip
        if result.returncode == 0:
            return float(result.stdout.strip())
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        raise ProviderUnavailableError("FFmpeg was not found", INSTALL_HINT)
    result = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(path)],
        capture_output=True, text=True, errors="replace", check=False,
    )  # fmt: skip
    match = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", result.stderr)
    if not match:
        raise GenerationError(f"Could not read the duration of {path.name}")
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def probe_media(path: Path) -> dict[str, float | bool]:
    """Duration, picture size, frame rate and whether there is sound."""
    binary = find_binary("ffmpeg")
    if not binary:
        raise ProviderUnavailableError("FFmpeg was not found", INSTALL_HINT)
    result = subprocess.run(
        [binary, "-hide_banner", "-i", str(path)],
        capture_output=True, text=True, errors="replace", check=False,
    )  # fmt: skip
    video = next((x for x in result.stderr.splitlines() if " Video: " in x), "")
    size = re.search(r" (\d{2,5})x(\d{2,5})", video)
    rate = re.search(r"([\d.]+) fps", video)
    return {
        "duration": probe_duration(path),
        "width": float(size.group(1)) if size else 0.0,
        "height": float(size.group(2)) if size else 0.0,
        "fps": float(rate.group(1)) if rate else 0.0,
        "has_audio": " Audio: " in result.stderr,
    }
