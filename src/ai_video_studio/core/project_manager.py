"""Projects on the local filesystem."""

from __future__ import annotations

import copy
import json
import re
import secrets
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ai_video_studio.core.errors import ProjectError
from ai_video_studio.models import Project, Script
from ai_video_studio.schemas.documents import validate_script
from ai_video_studio.utils.files import read_json, write_json

_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:32].strip("-")
    return slug or "video"


class ProjectManager:
    def __init__(self, projects_dir: Path) -> None:
        self.projects_dir = projects_dir

    def directory(self, project_id: str) -> Path:
        # The pattern also stops path traversal through --project.
        if not _ID.match(project_id):
            raise ProjectError(f"Invalid project id '{project_id}'")
        return self.projects_dir / project_id

    def create(
        self, topic: str, settings: dict[str, Any], script_file: Path | None = None
    ) -> Project:
        if not topic.strip():
            raise ProjectError("The topic must not be empty")
        if script_file is not None and not script_file.is_file():
            raise ProjectError(f"Script file not found: {script_file}")
        project = Project(
            id=f"{slugify(topic)}-{secrets.token_hex(3)}",
            topic=topic.strip(),
            created_at=now(),
            settings=copy.deepcopy(settings),
        )
        directory = self.directory(project.id)
        (directory / "inputs").mkdir(parents=True)
        if script_file is not None:
            copied = directory / "inputs" / f"source_script{script_file.suffix.lower()}"
            shutil.copyfile(script_file, copied)
            project.source_script = copied.relative_to(directory).as_posix()
        self.save(project)
        return project

    def save(self, project: Project) -> None:
        write_json(self.directory(project.id) / "project.json", project.to_dict())

    def load(self, project_id: str) -> Project:
        path = self.directory(project_id) / "project.json"
        if not path.is_file():
            known = ", ".join(self.list_ids()) or "none yet"
            raise ProjectError(f"Project '{project_id}' not found", f"Existing projects: {known}")
        try:
            return Project.from_dict(read_json(path))
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ProjectError(f"{path} is corrupt: {exc}") from exc

    def list_ids(self) -> list[str]:
        if not self.projects_dir.is_dir():
            return []
        return sorted(p.parent.name for p in self.projects_dir.glob("*/project.json"))

    def load_script(self, project_id: str) -> Script:
        path = self.directory(project_id) / "script.json"
        if not path.is_file():
            raise ProjectError(
                "This project has no script yet",
                f"Run: python -m ai_video_studio generate-script --project {project_id}",
            )
        try:
            data = read_json(path)
        except json.JSONDecodeError as exc:
            raise ProjectError(f"script.json is not valid JSON: {exc}") from exc
        return Script.from_dict(validate_script(data))
