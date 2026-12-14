"""Shared fixtures. Everything happens in pytest's temporary directories."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from ai_video_studio.cli import commands
from ai_video_studio.core import orchestrator
from ai_video_studio.core.orchestrator import Orchestrator
from ai_video_studio.utils import ffmpeg

FIXTURES = Path(__file__).parent / "fixtures"

MOCK_ALL = {
    "providers": {
        "script": "mock",
        "video": "mock",
        "voice": "mock",
        "music": "mock",
        "sfx": "mock",
        "editing": "mock",
    },
    "target_duration": 15,
}


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """A developer's .env or running servers must not influence the tests."""
    for name in list(os.environ):
        if name.startswith("AIVS_") and name not in ("AIVS_FFMPEG", "AIVS_FFPROBE"):
            monkeypatch.delenv(name)
    # No hardware probing, and port 9 (discard) is never a model server.
    monkeypatch.setattr(orchestrator, "detected_profile", lambda _: "cpu-only")
    monkeypatch.setenv("AIVS_OLLAMA_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("AIVS_COMFYUI_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("AIVS_ACESTEP_URL", "http://127.0.0.1:9")


@pytest.fixture
def root(tmp_path: Path) -> Path:
    folder = tmp_path / "studio"
    commands.init(folder)
    return folder


@pytest.fixture
def studio(root: Path) -> Orchestrator:
    return Orchestrator.from_root(root)


@pytest.fixture
def needs_ffmpeg() -> None:
    if not ffmpeg.find_binary("ffmpeg"):
        pytest.skip("FFmpeg not found (set AIVS_FFMPEG to run rendering tests)")
