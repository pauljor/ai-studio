"""Argument parsing and exit codes."""

from __future__ import annotations

import argparse
import os
import sys
import traceback
from collections.abc import Sequence
from pathlib import Path

from ai_video_studio import __version__
from ai_video_studio.assets import KINDS as ASSET_KINDS
from ai_video_studio.catalog import KINDS as CATALOG_KINDS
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

# command -> (stages to run, help); an empty list means the project's workflow
STAGE_COMMANDS: dict[str, tuple[tuple[str, ...], str]] = {
    "generate-script": (
        ("requirements", "script", "script-check", "storyboard", "storyboard-check", "asset-plan"),
        "write or load the script, storyboard it and plan assets",
    ),
    "generate-scenes": (("visuals",), "generate a clip or image per scene"),
    "generate-voice": (("voice",), "generate narration and dialogue"),
    "generate-music": (("audio",), "generate background music and sound effects"),
    "generate-subtitles": (("subtitles",), "write SRT and ASS subtitles"),
    "render": (
        ("subtitles", "compose", "assembly", "qa", "export"),
        "compose, assemble, check and export the video",
    ),
    "run": ((), "run the project's workflow, skipping finished work"),
}

# flag -> setting it overrides
SETTING_FLAGS = {
    "--video-type": "video_type",
    "--visual-style": "visual_style",
    "--storytelling": "storytelling",
    "--structure": "structure",
    "--pacing": "pacing",
    "--audience": "audience",
    "--color-grade": "color_grade",
    "--workflow": "workflow",
    "--language": "language",
    "--voice": "voice",
    "--music-style": "music_style",
    "--output-format": "output_format",
}


def _add_settings_flags(parser: argparse.ArgumentParser) -> None:
    for flag, setting in SETTING_FLAGS.items():
        parser.add_argument(flag, dest=setting, metavar="NAME")
    parser.add_argument("--duration", type=float, help="target length in seconds")
    parser.add_argument("--content-type", help="older names: educational, documentary, ...")
    parser.add_argument("--aspect-ratio", choices=ASPECT_RATIOS)
    parser.add_argument("--resolution", choices=tuple(RESOLUTIONS))
    parser.add_argument("--fps", type=int)
    parser.add_argument("--scene-media", choices=SCENE_MEDIA)
    for kind in PROVIDER_KINDS:
        parser.add_argument(f"--{kind}-provider", metavar="NAME")
    parser.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        dest="assignments",
        help="any setting, e.g. transition.type=dissolve (repeatable)",
    )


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
    create.add_argument("--preset", help="see 'preset list'")
    _add_settings_flags(create)
    create.add_argument(
        "--mock",
        action="store_true",
        help="use mock script, video, voice, music and sound (placeholders, not AI)",
    )
    create.add_argument("--run", action="store_true", help="run the whole pipeline afterwards")

    configure = sub.add_parser("configure", help="change a project's settings")
    configure.add_argument("--project", required=True)
    configure.add_argument("--preset")
    _add_settings_flags(configure)

    for name, (stages, help_text) in STAGE_COMMANDS.items():
        stage = sub.add_parser(name, help=help_text)
        stage.add_argument("--project", required=True)
        stage.add_argument("--force", action="store_true", help="redo finished work")
        if name not in ("render", "run", "generate-subtitles"):
            stage.add_argument("--provider", help="switch the provider for this project")
        if name == "run":
            stage.add_argument("--from", dest="start", default="", metavar="STAGE")
            stage.add_argument("--to", dest="end", default="", metavar="STAGE")
        stage.set_defaults(stages=stages)

    plan = sub.add_parser("plan", help="show which stages are done, stale or pending")
    plan.add_argument("--project", required=True)

    preset = sub.add_parser("preset", help="list, inspect and manage presets")
    actions = preset.add_subparsers(dest="action", required=True)
    actions.add_parser("list")
    actions.add_parser("show").add_argument("name")
    save = actions.add_parser("save", help="from a project, or from settings flags")
    save.add_argument("name")
    save.add_argument("--from-project", metavar="ID")
    save.add_argument("--preset", help="start from this preset")
    save.add_argument("--description", default="")
    _add_settings_flags(save)
    copy = actions.add_parser("copy", help="duplicate a preset so you can modify it")
    copy.add_argument("source")
    copy.add_argument("name")
    _add_settings_flags(copy)
    actions.add_parser("delete").add_argument("name")

    asset = sub.add_parser("asset", help="reusable media shared between projects")
    actions = asset.add_subparsers(dest="action", required=True)
    add = actions.add_parser("add")
    add.add_argument("file", type=Path)
    add.add_argument("--kind", required=True, choices=ASSET_KINDS)
    add.add_argument("--name", default="")
    add.add_argument("--tag", action="append", default=[])
    add.add_argument("--author", default="")
    add.add_argument("--licence", default="")
    add.add_argument("--source", default="")
    listing = actions.add_parser("list")
    listing.add_argument("--kind", default="", choices=("", *ASSET_KINDS))
    listing.add_argument("--tag", default="")
    actions.add_parser("show").add_argument("name")
    actions.add_parser("remove").add_argument("name")

    catalog = sub.add_parser("catalog", help="list video types, styles and other choices")
    catalog.add_argument("kind", nargs="?", choices=CATALOG_KINDS)

    ui = sub.add_parser("ui", help="open the web interface (this computer only)")
    ui.add_argument("--port", type=int, default=8765)
    ui.add_argument("--no-browser", action="store_true")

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
