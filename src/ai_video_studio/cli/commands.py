"""What each CLI command does."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ai_video_studio.assets import AssetLibrary
from ai_video_studio.catalog import KINDS as CATALOG_KINDS
from ai_video_studio.core.errors import ConfigError
from ai_video_studio.core.orchestrator import Orchestrator
from ai_video_studio.core.pipeline import ALL_STAGES, stage_status
from ai_video_studio.schemas import defaults
from ai_video_studio.schemas.config import PROVIDER_KINDS, deep_merge, parse_assignment
from ai_video_studio.utils import ffmpeg
from ai_video_studio.utils.files import write_json, write_text
from ai_video_studio.utils.hardware import detect_hardware, recommend

# flag destinations shared with cli.app.SETTING_FLAGS
SETTING_FLAGS = {
    name: name
    for name in (
        "video_type", "visual_style", "storytelling", "structure", "pacing", "audience",
        "color_grade", "workflow", "language", "voice", "music_style", "output_format",
    )
}  # fmt: skip

LIBRARY_README = """# Your catalog

Add a JSON file to a folder here to create a new video type, visual style,
storytelling approach, preset, character and so on. A file with the same name as a
built-in one overrides only the keys it contains. See docs/ARCHITECTURE.md.
"""


def dispatch(args: argparse.Namespace, root: Path) -> int:
    if args.command == "init":
        return init(root)
    if args.command == "doctor":
        return doctor(root, strict=args.strict, as_json=args.json)
    studio = Orchestrator.from_root(root, progress=lambda line: print(line, flush=True))
    handlers = {
        "create": lambda: create(studio, args),
        "configure": lambda: configure(studio, args),
        "status": lambda: status(studio, args.project),
        "plan": lambda: plan(studio, args.project),
        "providers": lambda: providers(studio),
        "preset": lambda: preset(studio, args),
        "asset": lambda: asset(studio, args),
        "catalog": lambda: catalog(studio, args.kind),
        "ui": lambda: ui(studio, args),
    }
    if args.command in handlers:
        return handlers[args.command]()
    studio.run(
        args.project,
        args.stages,
        force=args.force,
        provider=getattr(args, "provider", None),
        start=getattr(args, "start", ""),
        end=getattr(args, "end", ""),
    )
    print("done")
    return 0


def init(root: Path) -> int:
    created: list[str] = []

    def add_json(relative: str, data: Any) -> None:
        path = root / relative
        if not path.exists():
            write_json(path, data)
            created.append(relative)

    add_json("config/settings.json", defaults.SETTINGS)
    add_json("config/providers.json", defaults.PROVIDERS)
    add_json("config/presets.json", defaults.PRESETS)
    library = [f"library/{kind}" for kind in CATALOG_KINDS]
    for folder in ("projects", "output", "assets/library", *library):
        path = root / folder
        if not path.is_dir():
            path.mkdir(parents=True)
            created.append(folder + "/")
    readme = root / "library" / "README.md"
    if not readme.exists():
        write_text(readme, LIBRARY_README)
        created.append("library/README.md")
    if created:
        print(f"Initialised {root}:")
        for item in created:
            print(f"  + {item}")
    else:
        print(f"{root} is already initialised; nothing changed")
    return 0


def _overrides(args: argparse.Namespace) -> dict[str, Any]:
    fields = {setting: getattr(args, setting) for setting in SETTING_FLAGS}
    fields |= {
        "target_duration": args.duration,
        "content_type": args.content_type,
        "aspect_ratio": args.aspect_ratio,
        "resolution": args.resolution,
        "fps": args.fps,
        "scene_media": args.scene_media,
    }
    overrides: dict[str, Any] = {k: v for k, v in fields.items() if v is not None}
    chosen: dict[str, str] = {}
    if getattr(args, "mock", False):
        chosen = {kind: "mock" for kind in ("script", "video", "voice", "music", "sfx")}
        if args.script:
            del chosen["script"]
    for kind in PROVIDER_KINDS:
        if value := getattr(args, f"{kind}_provider"):
            chosen[kind] = value
    if chosen:
        overrides["providers"] = chosen
    for assignment in args.assignments:
        overrides = deep_merge(overrides, parse_assignment(assignment))
    return overrides


def create(studio: Orchestrator, args: argparse.Namespace) -> int:
    project = studio.create_project(
        args.topic, _overrides(args), preset=args.preset, script_file=args.script
    )
    print(f"Created project {project.id}")
    s = project.settings
    print(f"Direction: {s['video_type']} / {s['visual_style']} / {s['storytelling']}")
    chosen = ", ".join(f"{k}={v}" for k, v in s["providers"].items() if v)
    print(f"Providers: {chosen}")
    if args.run:
        studio.run(project.id)
        print("done")
    else:
        print(f"Next: python -m ai_video_studio run --project {project.id}")
    return 0


def configure(studio: Orchestrator, args: argparse.Namespace) -> int:
    changes = studio.config.preset_settings(args.preset) if args.preset else {}
    changes = deep_merge(changes, _overrides(args))
    if not changes:
        raise ConfigError("Nothing to change", "Pass --preset, a settings flag or --set.")
    studio.update_settings(args.project, changes)
    return plan(studio, args.project)


def plan(studio: Orchestrator, project_id: str) -> int:
    for name, state in stage_status(studio.context(project_id)):
        print(f"  {name:<17} {state}")
    return 0


def preset(studio: Orchestrator, args: argparse.Namespace) -> int:
    config = studio.config
    if args.action == "list":
        for name in config.preset_names():
            builtin = name not in config.presets and config.catalog.is_builtin("presets", name)
            description = (
                "(config/presets.json)"
                if name in config.presets
                else config.catalog.get("presets", name)["description"]
            )
            print(f"{name:<24} {'built-in' if builtin else 'yours':<9} {description}")
        return 0
    if args.action == "show":
        print(json.dumps(config.preset_settings(args.name), indent=2))
        return 0
    if args.action == "delete":
        config.catalog.delete("presets", args.name)
        print(f"Deleted preset {args.name}")
        return 0
    if config.catalog.is_builtin("presets", args.name):
        raise ConfigError(f"'{args.name}' is a built-in preset; choose another name")
    if args.action == "copy":
        base = config.preset_settings(args.source)
        settings = deep_merge(deep_merge(config.settings, base), _overrides(args))
        description = f"Copy of {args.source}"
    else:
        settings = (
            studio.context(args.from_project).settings if args.from_project else config.settings
        )
        if args.preset:
            settings = config.apply_preset(settings, args.preset)
        settings = deep_merge(settings, _overrides(args))
        description = args.description
    path = studio.save_preset(args.name, settings, description)
    print(f"Saved preset {args.name} to {path}")
    return 0


def asset(studio: Orchestrator, args: argparse.Namespace) -> int:
    library = AssetLibrary(studio.config.assets_dir)
    if args.action == "add":
        added = library.add(
            args.file,
            args.kind,
            args.name,
            tags=args.tag,
            author=args.author,
            licence=args.licence,
            source=args.source,
        )
        print(f"Added {added.reference}")
    elif args.action == "list":
        entries = library.entries(args.kind, args.tag)
        for item in entries:
            print(f"{item.reference:<32} {item.kind:<12} {item.licence or 'no licence recorded'}")
        if not entries:
            print("No assets yet")
    elif args.action == "show":
        print(json.dumps(asdict(library.get(args.name)), indent=2))
        print(library.path(f"asset:{args.name.removeprefix('asset:')}"))
    else:
        library.remove(args.name)
        print(f"Removed {args.name}")
    return 0


def catalog(studio: Orchestrator, kind: str | None) -> int:
    for name in [kind] if kind else CATALOG_KINDS:
        ids = studio.config.catalog.ids(name)
        print(f"{name}: {', '.join(ids) or 'none'}")
    if not kind:
        print("Add your own under library/<kind>/<name>.json")
    return 0


def ui(studio: Orchestrator, args: argparse.Namespace) -> int:
    from ai_video_studio.ui.server import serve  # only needed for this command

    serve(studio.config.root, args.port, open_browser=not args.no_browser)
    return 0


def status(studio: Orchestrator, project_id: str | None) -> int:
    if not project_id:
        ids = studio.projects.list_ids()
        for item in ids:
            print(f"{item}  {studio.projects.load(item).topic}")
        if not ids:
            print("No projects yet")
        return 0
    project = studio.projects.load(project_id)
    print(f"Project: {project.id}\nTopic:   {project.topic}\nCreated: {project.created_at}")
    print("\nStages:")
    for name in ALL_STAGES:
        state = project.stages.get(name)
        line = f"  {name:<17} {state.status if state else 'pending'}"
        if state and state.error:
            line += f"  - {state.error.splitlines()[0]}"
        print(line)
    failed = {k: v for k, v in project.tasks.items() if v.status != "completed"}
    print(f"\nTasks: {len(project.tasks) - len(failed)} completed, {len(failed)} not completed")
    for task_id, record in failed.items():
        print(f"  {task_id}: {record.status} {record.error}")
    if any(t.is_mock for t in project.tasks.values()):
        print("\nThis project contains MOCK output.")
    return 0


def providers(studio: Orchestrator) -> int:
    print(f"{'KIND':<9}{'NAME':<13}{'STATE':<13}DETAIL")
    for kind, name, default, availability in studio.provider_report():
        state = "available" if availability.available else "unavailable"
        marker = f"{name}*" if default else name
        print(f"{kind:<9}{marker:<13}{state:<13}{availability.detail}")
    print("\n* default in config/settings.json")
    return 0


def doctor(root: Path, *, strict: bool, as_json: bool) -> int:
    checks: list[tuple[str, str, str]] = []  # (ok|warn|fail, name, detail)

    def check(ok: bool, name: str, detail: str, level: str = "warn") -> None:
        checks.append(("ok" if ok else level, name, detail))

    version = sys.version_info
    check(version >= (3, 11), "python", f"{version.major}.{version.minor}.{version.micro}", "fail")

    binary = ffmpeg.find_binary("ffmpeg")
    check(binary is not None, "ffmpeg", binary or ffmpeg.INSTALL_HINT)
    if binary:
        check(ffmpeg.has_filter("ass"), "ffmpeg subtitles", "libass filter needed to burn them in")

    studio = None
    config_error = False
    try:
        studio = Orchestrator.from_root(root)
        initialised = (root / "config" / "settings.json").is_file()
        check(initialised, "config", str(root / "config") if initialised
              else "using built-in defaults; run 'init'")  # fmt: skip
    except ConfigError as exc:
        config_error = True
        checks.append(("fail", "config", str(exc)))

    if studio:
        for kind, name in studio.config.settings["providers"].items():
            for entry_kind, entry_name, _, availability in studio.provider_report():
                if (entry_kind, entry_name) == (kind, name):
                    detail = availability.detail
                    if not availability.available and availability.hint:
                        detail += f"\n      {availability.hint}"
                    check(availability.available, f"{kind}: {name}", detail)

    info = detect_hardware(studio.config.output_dir if studio else root)
    advice = recommend(info)

    failed = any(level == "fail" for level, _, _ in checks)
    warned = any(level == "warn" for level, _, _ in checks)
    code = 3 if config_error else 1 if failed else 5 if strict and warned else 0

    if as_json:
        print(json.dumps(
            {
                "checks": [{"status": s, "name": n, "detail": d} for s, n, d in checks],
                "hardware": info.to_dict(),
                "recommendations": [vars(r) for r in advice],
                "exit_code": code,
            },
            indent=2,
        ))  # fmt: skip
        return code

    print("Checks")
    for level, name, detail in checks:
        print(f"  [{level:<4}] {name}: {detail}")
    print("\nHardware")
    print(f"  OS:   {info.os}\n  CPU:  {info.cpu} ({info.cores} threads)")
    print(f"  RAM:  {info.ram_gb if info.ram_gb is not None else 'unknown'} GB")
    for gpu in info.gpus or []:
        memory = f"{gpu.vram_gb} GB" if gpu.vram_gb is not None else "unknown"
        kind = "integrated, shared memory" if gpu.integrated else "dedicated"
        print(f"  GPU:  {gpu.name} ({kind}; reported memory {memory})")
    if not info.gpus:
        print("  GPU:  none detected")
    print(f"  CUDA: {'yes' if info.cuda_available else 'no'} ({info.cuda_detail})")
    print(f"  Disk: {info.disk_free_gb} GB free")
    print("\nRecommendations (from published requirements, not benchmarks)")
    for item in advice:
        print(f"  {item.area:<19} {item.level.upper():<13} {item.detail}")
    return code
