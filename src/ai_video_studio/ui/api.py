"""What the web interface can read and change. No HTTP in here."""

from __future__ import annotations

import json
import re
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ai_video_studio.assets import KINDS as ASSET_KINDS
from ai_video_studio.assets import AssetLibrary
from ai_video_studio.core.errors import ProjectError, StudioError
from ai_video_studio.core.orchestrator import Orchestrator
from ai_video_studio.core.pipeline import STAGES, stage_status
from ai_video_studio.schemas.config import (
    ASPECT_RATIOS,
    MOVEMENTS,
    OUTPUT_FORMATS,
    RESOLUTIONS,
    SCENE_MEDIA,
    TRANSITIONS,
    deep_merge,
)
from ai_video_studio.schemas.documents import validate_script
from ai_video_studio.ui.jobs import Jobs
from ai_video_studio.utils.files import read_json, write_json

DIMENSIONS = {
    "video_type": "video_types",
    "visual_style": "visual_styles",
    "storytelling": "storytelling",
    "structure": "structures",
    "pacing": "pacing",
    "color_grade": "color_grades",
    "workflow": "workflows",
}


class Api:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.jobs = Jobs()

    def studio(self) -> Orchestrator:
        # Loaded per request so edits to config/ and library/ take effect at once.
        return Orchestrator.from_root(self.root)

    def _idle(self, project_id: str) -> None:
        if self.jobs.busy(project_id):
            raise ProjectError("Wait for the current run to finish before changing this project")

    def options(self) -> dict[str, Any]:
        config = self.studio().config
        return {
            "dimensions": {
                setting: [
                    {"id": i, "label": config.catalog.get(kind, i)["label"]}
                    for i in config.catalog.ids(kind)
                ]
                for setting, kind in DIMENSIONS.items()
            },
            "presets": config.preset_names(),
            "aspect_ratio": ASPECT_RATIOS,
            "resolution": list(RESOLUTIONS),
            "scene_media": SCENE_MEDIA,
            "output_format": OUTPUT_FORMATS,
            "transitions": TRANSITIONS,
            "movements": MOVEMENTS,
            "asset_kinds": ASSET_KINDS,
            "defaults": config.settings,
        }

    def providers(self) -> list[dict[str, Any]]:
        return [
            {"kind": k, "name": n, "default": d, "available": a.available, "detail": a.detail}
            for k, n, d, a in self.studio().provider_report()
        ]

    def projects(self) -> list[dict[str, Any]]:
        manager = self.studio().projects
        result = []
        for project_id in manager.list_ids():
            try:
                project = manager.load(project_id)
            except StudioError:
                continue
            exported = project.stages.get("export")
            result.append(
                {
                    "id": project.id,
                    "topic": project.topic,
                    "created": project.created_at,
                    "exported": bool(exported and exported.status == "completed"),
                    "running": self.jobs.busy(project.id),
                }
            )
        return sorted(result, key=lambda p: str(p["created"]), reverse=True)

    def create(self, body: dict[str, Any]) -> dict[str, str]:
        settings = dict(body.get("settings") or {})
        if body.get("mock"):
            mock = {k: "mock" for k in ("script", "video", "voice", "music", "sfx")}
            settings = deep_merge(settings, {"providers": mock})
        project = self.studio().create_project(
            str(body.get("topic", "")), settings, preset=body.get("preset") or None
        )
        return {"id": project.id}

    def project(self, project_id: str) -> dict[str, Any]:
        studio = self.studio()
        ctx = studio.context(project_id)
        job = self.jobs.get(project_id)
        running = self.jobs.busy(project_id)
        if running:  # the files are changing; report what the run has recorded
            status = [
                (n, ctx.project.stages[n].status if n in ctx.project.stages else "pending")
                for n in ctx.direction.stages
            ]
        else:
            status = stage_status(ctx)
        script_path = ctx.directory / "script.json"
        script, script_error = None, ""
        if script_path.is_file():
            try:
                script = read_json(script_path)
            except json.JSONDecodeError as exc:
                script_error = f"script.json is not valid JSON: {exc}"

        def url(path: Path, base: Path, prefix: str) -> str:
            relative = path.resolve().relative_to(base.resolve()).as_posix()
            return f"/files/{prefix}/{project_id}/{quote(relative)}?v={path.stat().st_mtime_ns}"

        media: dict[str, dict[str, str]] = {}
        for task_id, record in ctx.project.tasks.items():
            kind, _, scene_id = task_id.partition(":")
            if kind in ("visual", "voice") and record.outputs:
                path = ctx.directory / record.outputs[0]
                if path.is_file():
                    media.setdefault(scene_id, {})[kind] = url(path, ctx.directory, "project")
        output = ctx.config.output_dir / project_id
        outputs = (
            [
                {"name": p.name, "url": url(p, output, "output")}
                for p in sorted(output.iterdir())
                if p.is_file()
            ]
            if output.is_dir()
            else []
        )
        qa = ctx.directory / "qa_report.json"
        return {
            "id": project_id,
            "topic": ctx.project.topic,
            "settings": ctx.project.settings,
            "labels": ctx.direction.labels,
            "stages": [
                {
                    "name": name,
                    "status": state,
                    "error": ctx.project.stages[name].error if name in ctx.project.stages else "",
                }
                for name, state in status
            ],
            "script": script,
            "script_error": script_error,
            "media": media,
            "outputs": outputs,
            "qa": read_json(qa) if qa.is_file() else None,
            "running": running,
            "log": list(job.messages) if job else [],
            "error": job.error if job else "",
        }

    def save_script(self, project_id: str, body: dict[str, Any]) -> dict[str, bool]:
        self._idle(project_id)
        ctx = self.studio().context(project_id)
        script = validate_script(body)
        write_json(ctx.directory / "script.json", script)
        return {"saved": True}

    def save_settings(self, project_id: str, body: dict[str, Any]) -> dict[str, bool]:
        self._idle(project_id)
        self.studio().update_settings(project_id, body)
        return {"saved": True}

    def run(self, project_id: str, body: dict[str, Any]) -> dict[str, bool]:
        stages = [str(s) for s in body.get("stages") or []]
        if unknown := set(stages) - set(STAGES):
            raise ProjectError(f"Unknown stage '{unknown.pop()}'")
        start, end = str(body.get("from") or ""), str(body.get("to") or "")
        force = bool(body.get("force"))
        self.studio().context(project_id)  # fail now if the project is unusable

        def action(progress: Any) -> None:
            studio = Orchestrator.from_root(self.root, progress)
            studio.run(project_id, stages, force=force, start=start, end=end)

        self.jobs.start(project_id, action)
        return {"started": True}

    def regenerate(self, project_id: str, body: dict[str, Any]) -> dict[str, bool]:
        """Forget one scene's picture or narration, then make it again."""
        self._idle(project_id)
        scene, kind = str(body.get("scene", "")), str(body.get("kind", ""))
        if kind not in ("visual", "voice") or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", scene):
            raise ProjectError("Choose a scene and 'visual' or 'voice'")
        studio = self.studio()
        ctx = studio.context(project_id)
        ctx.project.tasks.pop(f"{kind}:{scene}", None)
        studio.projects.save(ctx.project)
        return self.run(project_id, {"stages": ["visuals" if kind == "visual" else "voice"]})

    def save_preset(self, body: dict[str, Any]) -> dict[str, bool]:
        studio = self.studio()
        name = str(body.get("name", ""))
        if studio.config.catalog.is_builtin("presets", name):
            raise ProjectError(f"'{name}' is a built-in preset; choose another name")
        studio.save_preset(name, studio.context(str(body.get("project", ""))).settings)
        return {"saved": True}

    def assets(self) -> list[dict[str, Any]]:
        library = AssetLibrary(self.studio().config.assets_dir)
        return [{**asdict(a), "url": f"/files/asset/{quote(a.name)}"} for a in library.entries()]

    def add_asset(self, query: dict[str, str], data: bytes) -> dict[str, str]:
        suffix = Path(query.get("filename", "")).suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,8}", suffix):
            raise ProjectError("The file needs a normal extension")
        library = AssetLibrary(self.studio().config.assets_dir)
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / f"upload{suffix}"
            source.write_bytes(data)
            asset = library.add(
                source,
                query.get("kind", "other"),
                query.get("name") or re.sub(
                    r"[^a-z0-9_-]+", "-", Path(query["filename"]).stem.lower()
                ).strip("-_"),
                author=query.get("author", ""),
                licence=query.get("licence", ""),
                source=query.get("source", ""),
            )  # fmt: skip
        return {"reference": asset.reference}

    def file(self, area: str, owner: str, relative: str) -> Path:
        """Resolve a download, refusing anything outside the allowed folders."""
        studio = self.studio()
        if area == "asset":
            return AssetLibrary(studio.config.assets_dir).path(f"asset:{owner}")
        if area == "project":
            base = studio.projects.directory(owner)
        elif area == "output":
            studio.projects.directory(owner)  # validates the id
            base = studio.config.output_dir / owner
        else:
            raise ProjectError("Not found")
        path = (base / relative).resolve()
        if not path.is_relative_to(base.resolve()) or not path.is_file():
            raise ProjectError("Not found")
        return path
