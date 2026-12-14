"""Application errors. Each carries the CLI exit code it maps to."""

from __future__ import annotations


class StudioError(Exception):
    exit_code = 1

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(message)
        self.hint = hint


class ConfigError(StudioError):
    exit_code = 3


class AwaitingInputError(StudioError):
    """A stage is waiting for a human or agent to author a file."""

    exit_code = 4


class ProviderUnavailableError(StudioError):
    exit_code = 5


class GenerationError(StudioError):
    exit_code = 6
    retryable = True


class MissingInputError(GenerationError):
    """A file the user must supply is absent; retrying cannot help."""

    retryable = False


class ProjectError(StudioError):
    """Missing project, invalid project data or unmet stage prerequisite."""

    exit_code = 7
