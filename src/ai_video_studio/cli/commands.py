"""What each CLI command does."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from ai_video_studio.core.errors import ConfigError
from ai_video_studio.core.orchestrator import Orchestrator
from ai_video_studio.core.pipeline import ALL_STAGES
from ai_video_studio.schemas import defaults
from ai_video_studio.schemas.config import PROVIDER_KINDS
from ai_video_studio.utils import ffmpeg
from ai_video_studio.utils.files import write_json
from ai_video_studio.utils.hardware import detect_hardware, recommend


def dispatch(args: argparse.Namespace, root: Path) -> int:
    if args.command == "init":
        return init(root)
    if args.command == "doctor":
        return doctor(root, strict=args.strict, as_json=args.json)
    studio = Orchestrator.from_root(root, progress=lambda line: print(line, flush=True))
    if args.command == "create":
        return create(studio, args)
    if args.command == "status":
        return status(studio, args.project)
    if args.command == "providers":
        return providers(studio)
    studio.run(args.project, args.stages, force=args.force,
               provider=getattr(args, "provider", None))  # fmt: skip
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
    for name, data in defaults.WORKFLOWS.items():
        add_json(f"workflows/{name}/workflow.json", data)
    for folder in ("projects", "output", "assets/voice", "assets/music", "assets/images",
                   "assets/videos"):  # fmt: skip
        path = root / folder
        if not path.is_dir():
            path.mkdir(parents=True)
            created.append(folder + "/")
    if created:
        print(f"Initialised {root}:")
        for item in created:
            print(f"  + {item}")
    else:
        print(f"{root} is already initialised; nothing changed")
    return 0


def _overrides(args: argparse.Namespace) -> dict[str, Any]:
    fields = {
        "target_duration": args.duration,
        "language": args.language,
        "voice": args.voice,
        "music_style": args.music_style,
        "content_type": args.content_type,
        "aspect_ratio": args.aspect_ratio,
        "resolution": args.resolution,
        "fps": args.fps,
        "scene_media": args.scene_media,
    }
    overrides: dict[str, Any] = {k: v for k, v in fields.items() if v is not None}
    chosen: dict[str, str] = {}
    if args.mock:
        chosen = {kind: "mock" for kind in ("script", "video", "voice", "music")}
        if args.script:
            del chosen["script"]
    for kind in PROVIDER_KINDS:
        if value := getattr(args, f"{kind}_provider"):
            chosen[kind] = value
    if chosen:
        overrides["providers"] = chosen
    return overrides


def create(studio: Orchestrator, args: argparse.Namespace) -> int:
    project = studio.create_project(
        args.topic, _overrides(args), preset=args.preset, script_file=args.script
    )
    print(f"Created project {project.id}")
    chosen = ", ".join(f"{k}={v}" for k, v in project.settings["providers"].items())
    print(f"Providers: {chosen}")
    if args.run:
        studio.run(project.id)
        print("done")
    else:
        print(f"Next: python -m ai_video_studio run --project {project.id}")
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
        line = f"  {name:<10} {state.status if state else 'pending'}"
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
