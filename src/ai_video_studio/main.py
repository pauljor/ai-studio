"""Process entry point."""

from __future__ import annotations

from collections.abc import Sequence

from ai_video_studio.cli.app import run


def main(argv: Sequence[str] | None = None) -> int:
    return run(argv)
