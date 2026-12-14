"""Argument parsing and exit codes."""

from __future__ import annotations

import argparse
import os
import sys
import traceback
from collections.abc import Sequence
from pathlib import Path

from ai_video_studio import __version__
from ai_video_studio.cli import commands
from ai_video_studio.core.errors import StudioError
from ai_video_studio.schemas.config import (
    ASPECT_RATIOS,
    PROVIDER_KINDS,
    RESOLUTIONS,
    SCENE_MEDIA,
    find_root,
)
from ai_video_studio.utils.env import load_env_file
from ai_video_studio.utils.logging import configure_logging

EPILOG = """exit codes: 0 ok, 1 error, 2 usage, 3 configuration, 4 waiting for a script,
5 provider unavailable, 6 generation failed, 7 project problem, 130 interrupted"""

# command -> (stages to run, help)
STAGE_COMMANDS: dict[str, tuple[tuple[str, ...], str]] = {
    "generate-script": (("script",), "write or load the script and plan scenes"),
    "generate-scenes": (("scenes",), "generate a clip or image per scene"),
    "generate-voice": (("voice",), "generate narration"),
    "generate-music": (("music",), "generate background music"),
    "generate-subtitles": (("subtitles",), "write SRT and ASS subtitles"),
    "render": (("subtitles", "assembly", "export"), "assemble and export the video"),
    "run": (
        ("script", "scenes", "voice", "music", "subtitles", "assembly", "export"),
        "run every stage, skipping finished work",
    ),
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ai_video_studio",
        description="Local AI video production studio.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--root", type=Path, help="studio folder (default: found from cwd)")
    parser.add_argument("-v", "--verbose", action="count", default=0, help="-v info, -vv debug")
    parser.add_argument("--log-json", action="store_true", help="log as JSON lines")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="create config and folders (never overwrites)")

    create = sub.add_parser("create", help="create a project")
    create.add_argument("--topic", required=True)
    create.add_argument("--script", type=Path, help="your own script (.txt, .md or .json)")
    create.add_argument("--preset", help="preset from config/presets.json")
    create.add_argument("--duration", type=float, help="target length in seconds")
    create.add_argument("--language")
    create.add_argument("--voice")
    create.add_argument("--music-style")
    create.add_argument("--content-type", help="educational, documentary, storytelling, shorts")
    create.add_argument("--aspect-ratio", choices=ASPECT_RATIOS)
    create.add_argument("--resolution", choices=tuple(RESOLUTIONS))
    create.add_argument("--fps", type=int)
    create.add_argument("--scene-media", choices=SCENE_MEDIA)
    for kind in PROVIDER_KINDS:
        create.add_argument(f"--{kind}-provider", metavar="NAME")
    create.add_argument(
        "--mock",
        action="store_true",
        help="use mock script, video, voice and music (placeholders, not AI)",
    )
    create.add_argument("--run", action="store_true", help="run the whole pipeline afterwards")

    for name, (stages, help_text) in STAGE_COMMANDS.items():
        stage = sub.add_parser(name, help=help_text)
        stage.add_argument("--project", required=True)
        stage.add_argument("--force", action="store_true", help="redo finished work")
        if name not in ("render", "run", "generate-subtitles"):
            stage.add_argument("--provider", help="switch the provider for this project")
        stage.set_defaults(stages=stages)

    status = sub.add_parser("status", help="show a project, or list projects")
    status.add_argument("--project")

    sub.add_parser("providers", help="list providers and whether they are available")

    doctor = sub.add_parser("doctor", help="check the environment and hardware")
    doctor.add_argument("--strict", action="store_true", help="exit non-zero on warnings")
    doctor.add_argument("--json", action="store_true", help="machine-readable output")
    return parser


def run(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(errors="replace")  # legacy Windows consoles
    args = build_parser().parse_args(argv)
    try:
        root = (args.root or find_root(Path.cwd())).resolve()
        load_env_file(root / ".env")
        level = ("ERROR", "INFO", "DEBUG")[min(args.verbose, 2)]
        configure_logging(os.environ.get("AIVS_LOG_LEVEL") or level, args.log_json)
        return commands.dispatch(args, root)
    except StudioError as exc:
        print(f"error: {exc}", file=sys.stderr)
        if exc.hint:
            print(f"hint: {exc.hint}", file=sys.stderr)
        return exc.exit_code
    except KeyboardInterrupt:
        print("interrupted; run the same command to resume", file=sys.stderr)
        return 130
    except Exception as exc:
        if args.verbose:
            traceback.print_exc()
        print(f"error: unexpected {type(exc).__name__}: {exc} (use -v for details)",
              file=sys.stderr)  # fmt: skip
        return 1
