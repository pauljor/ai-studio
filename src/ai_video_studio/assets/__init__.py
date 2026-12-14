"""Reusable, versioned media assets shared by all projects.

index.json records each asset's versions with their origin and licence, so credits
can be produced automatically. References look like `asset:name` or `asset:name@2`.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ai_video_studio.core.errors import ProjectError
from ai_video_studio.utils.files import read_json, write_json

KINDS = ("image", "video", "audio", "music", "sfx", "character", "environment", "logo",
         "font", "subtitle", "other")  # fmt: skip
NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
PREFIX = "asset:"


@dataclass
class Asset:
    name: str
    kind: str
    version: int
    file: str  # relative to the library folder
    sha256: str
    added_at: str
    tags: list[str] = field(default_factory=list)
    author: str = ""
    licence: str = ""
    source: str = ""

    @property
    def reference(self) -> str:
        return f"{PREFIX}{self.name}@{self.version}"


class AssetLibrary:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.index = directory / "index.json"

    def _load(self) -> dict[str, list[Asset]]:
        if not self.index.is_file():
            return {}
        try:
            data: dict[str, Any] = read_json(self.index)
            return {name: [Asset(**v) for v in versions] for name, versions in data.items()}
        except (json.JSONDecodeError, TypeError, AttributeError) as exc:
            raise ProjectError(f"{self.index} is corrupt: {exc}") from exc

    def _save(self, assets: dict[str, list[Asset]]) -> None:
        write_json(self.index, {n: [asdict(v) for v in vs] for n, vs in assets.items()})

    def add(
        self,
        source_file: Path,
        kind: str,
        name: str = "",
        *,
        tags: list[str] | None = None,
        author: str = "",
        licence: str = "",
        source: str = "",
    ) -> Asset:
        """Copy a file in. Different content under an existing name is a new version."""
        if not source_file.is_file():
            raise ProjectError(f"File not found: {source_file}")
        if kind not in KINDS:
            raise ProjectError(f"Unknown asset kind '{kind}'", f"Kinds: {', '.join(KINDS)}")
        name = name or re.sub(r"[^a-z0-9_-]+", "-", source_file.stem.lower()).strip("-_")
        if not NAME.match(name):
            raise ProjectError(f"'{name}' is not a valid asset name (a-z, 0-9, '-', '_')")
        digest = hashlib.sha256(source_file.read_bytes()).hexdigest()
        assets = self._load()
        versions = assets.setdefault(name, [])
        if versions and versions[0].kind != kind:
            raise ProjectError(f"'{name}' already exists as a {versions[0].kind} asset")
        for existing in versions:
            if existing.sha256 == digest:
                return existing
        number = max((v.version for v in versions), default=0) + 1
        relative = f"files/{name}/v{number}{source_file.suffix.lower()}"
        target = self.directory / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_file, target)
        asset = Asset(
            name, kind, number, relative, digest,
            datetime.now(UTC).isoformat(timespec="seconds"),
            sorted(set(tags or [])), author, licence, source,
        )  # fmt: skip
        versions.append(asset)
        self._save(assets)
        return asset

    def entries(self, kind: str = "", tag: str = "") -> list[Asset]:
        """Latest version of each asset."""
        latest = [versions[-1] for versions in self._load().values() if versions]
        return sorted(
            (a for a in latest if (not kind or a.kind == kind) and (not tag or tag in a.tags)),
            key=lambda a: a.name,
        )

    def get(self, reference: str) -> Asset:
        name, _, version = reference.removeprefix(PREFIX).partition("@")
        versions = self._load().get(name, [])
        if version:
            versions = [v for v in versions if str(v.version) == version]
        if not versions:
            known = ", ".join(a.name for a in self.entries()) or "none"
            raise ProjectError(f"Asset '{reference}' not found", f"Assets: {known}")
        return versions[-1]

    def path(self, reference: str) -> Path:
        """File behind a reference; a plain path is returned unchanged."""
        if not reference.startswith(PREFIX):
            return Path(reference)
        path = self.directory / self.get(reference).file
        if not path.is_file():
            raise ProjectError(f"The file of '{reference}' is missing: {path}")
        return path

    def remove(self, name: str) -> None:
        assets = self._load()
        if name not in assets:
            raise ProjectError(f"Asset '{name}' not found")
        del assets[name]
        self._save(assets)
        shutil.rmtree(self.directory / "files" / name, ignore_errors=True)
