"""Resumable units of work: finished tasks with unchanged inputs are not repeated."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ai_video_studio.core.errors import GenerationError
from ai_video_studio.core.project_manager import ProjectManager, now
from ai_video_studio.models import Project, TaskRecord

log = logging.getLogger(__name__)

Progress = Callable[[str], None]


@dataclass
class Work:
    """What a task produced."""

    outputs: list[Path]
    provider: str
    is_mock: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


class TaskManager:
    def __init__(
        self, manager: ProjectManager, project: Project, progress: Progress = lambda _: None
    ) -> None:
        self.manager = manager
        self.project = project
        self.progress = progress
        self.directory = manager.directory(project.id)

    def outputs(self, task_id: str) -> list[Path]:
        record = self.project.tasks.get(task_id)
        return [self.directory / o for o in record.outputs] if record else []

    def is_current(self, task_id: str, input_hash: str) -> bool:
        record = self.project.tasks.get(task_id)
        return (
            record is not None
            and record.status == "completed"
            and record.input_hash == input_hash
            and all(path.exists() for path in self.outputs(task_id))
        )

    def _relative(self, path: Path) -> str:
        # Exports live outside the project folder; keep those absolute.
        resolved, base = path.resolve(), self.directory.resolve()
        return (
            resolved.relative_to(base).as_posix()
            if resolved.is_relative_to(base)
            else resolved.as_posix()
        )

    def run(
        self,
        task_id: str,
        input_hash: str,
        action: Callable[[], Work],
        *,
        label: str,
        force: bool = False,
        retries: int = 0,
    ) -> TaskRecord:
        if not force and self.is_current(task_id, input_hash):
            self.progress(f"  {label}: already done, skipped")
            return self.project.tasks[task_id]
        previous = self.project.tasks.get(task_id)
        record = TaskRecord(
            status="running",
            input_hash=input_hash,
            attempts=(previous.attempts if previous else 0) + 1,
            updated_at=now(),
        )
        self.project.tasks[task_id] = record
        self.manager.save(self.project)
        self.progress(f"  {label}: working...")
        remaining = retries
        while True:
            try:
                work = action()
                break
            except BaseException as exc:  # record interrupts too, then re-raise
                record.status, record.error, record.updated_at = "failed", str(exc), now()
                self.manager.save(self.project)
                log.warning("task failed", extra={"task": task_id, "error": str(exc)})
                if not (isinstance(exc, GenerationError) and exc.retryable and remaining > 0):
                    raise
                remaining -= 1
                record.attempts += 1
                record.status, record.error = "running", ""
                self.progress(f"  {label}: failed, retrying ({exc})")
        record.status, record.updated_at = "completed", now()
        record.outputs = [self._relative(p) for p in work.outputs]
        record.provider, record.is_mock, record.metadata = (
            work.provider,
            work.is_mock,
            work.metadata,
        )
        self.manager.save(self.project)
        log.info("task completed", extra={"task": task_id, "provider": work.provider})
        return record
