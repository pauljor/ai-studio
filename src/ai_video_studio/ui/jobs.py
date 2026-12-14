"""One background production run per project."""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from ai_video_studio.core.errors import ProjectError, StudioError


@dataclass
class Job:
    messages: deque[str] = field(default_factory=lambda: deque(maxlen=200))
    error: str = ""
    running: bool = True
    thread: threading.Thread | None = None


class Jobs:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def get(self, project_id: str) -> Job | None:
        return self._jobs.get(project_id)

    def busy(self, project_id: str) -> bool:
        job = self._jobs.get(project_id)
        return bool(job and job.running)

    def start(self, project_id: str, action: Callable[[Callable[[str], None]], object]) -> Job:
        with self._lock:
            if self.busy(project_id):
                raise ProjectError("This project is already running")
            job = self._jobs[project_id] = Job()

        def work() -> None:
            try:
                action(job.messages.append)
            except StudioError as exc:
                job.error = f"{exc}\n{exc.hint}".strip()
            except Exception as exc:
                job.error = f"unexpected {type(exc).__name__}: {exc}"
            finally:
                job.running = False

        job.thread = threading.Thread(target=work, daemon=True)
        job.thread.start()
        return job
