"""The whole pipeline with mock providers. No FFmpeg, GPU or network needed."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from ai_video_studio.core.errors import (
    AwaitingInputError,
    GenerationError,
    ProjectError,
    ProviderUnavailableError,
)
from ai_video_studio.core.orchestrator import Orchestrator
from ai_video_studio.providers.voice.mock import MockVoiceProvider
from ai_video_studio.services.rendering_service import contains_mock
from tests.conftest import FIXTURES, MOCK_ALL


def manifest(studio: Orchestrator, project_id: str) -> dict:  # type: ignore[type-arg]
    path = studio.config.output_dir / project_id / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8"))


def attempts(studio: Orchestrator, project_id: str) -> dict[str, int]:
    return {k: v.attempts for k, v in studio.projects.load(project_id).tasks.items()}


def test_full_run(studio: Orchestrator) -> None:
    project = studio.create_project("History of AI", MOCK_ALL)
    studio.run(project.id)

    done = studio.projects.load(project.id)
    assert {s.status for s in done.stages.values()} == {"completed"}
    folder = studio.config.output_dir / project.id
    assert (folder / f"{project.id}_MOCK.mock.json").is_file()
    assert (folder / f"{project.id}_MOCK.srt").is_file()
    assert "MOCK" in (folder / "report.md").read_text(encoding="utf-8")
    data = manifest(studio, project.id)
    assert data["contains_mock"] is True
    assert data["duration_seconds"] == pytest.approx(
        sum(s["duration"] for s in data["scenes"]), 0.01
    )


def test_second_run_repeats_nothing(studio: Orchestrator) -> None:
    project = studio.create_project("Resume", MOCK_ALL)
    studio.run(project.id)
    before = attempts(studio, project.id)
    studio.run(project.id)
    assert attempts(studio, project.id) == before


def test_edited_scene_redoes_only_what_depends_on_it(studio: Orchestrator) -> None:
    project = studio.create_project("Edit", MOCK_ALL)
    studio.run(project.id)
    path = studio.projects.directory(project.id) / "script.json"
    script = json.loads(path.read_text(encoding="utf-8"))
    script["scenes"][1]["narration"] += " Now with a considerably longer closing sentence."
    path.write_text(json.dumps(script), encoding="utf-8")

    with pytest.raises(ProjectError, match="out of date"):
        studio.run(project.id, ["subtitles"])
    studio.run(project.id)
    after = attempts(studio, project.id)
    assert after["voice:scene_001"] == 1
    assert after["voice:scene_002"] == 2
    assert after["visual:scene_001"] == 1
    assert after["assembly"] == 2


def test_failure_is_recorded_and_resumable(
    studio: Orchestrator, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = studio.create_project("Flaky", MOCK_ALL)
    original = MockVoiceProvider.generate_speech

    def flaky(self, request):  # type: ignore[no-untyped-def]
        if request.output_path.stem == "scene_002":
            raise GenerationError("boom")
        return original(self, request)

    monkeypatch.setattr(MockVoiceProvider, "generate_speech", flaky)
    with pytest.raises(GenerationError, match="scene_002: boom"):
        studio.run(project.id)
    state = studio.projects.load(project.id)
    assert state.stages["voice"].status == "failed"
    assert state.tasks["voice:scene_001"].status == "completed"
    assert state.tasks["voice:scene_002"].status == "failed"

    monkeypatch.setattr(MockVoiceProvider, "generate_speech", original)
    studio.run(project.id)
    assert attempts(studio, project.id)["voice:scene_001"] == 1
    assert attempts(studio, project.id)["voice:scene_002"] == 2


def test_deleted_file_is_regenerated(studio: Orchestrator) -> None:
    project = studio.create_project("Deleted", MOCK_ALL)
    studio.run(project.id)
    (studio.projects.directory(project.id) / "scenes" / "scene_001.png").unlink()
    studio.run(project.id, ["scenes"])
    assert attempts(studio, project.id)["visual:scene_001"] == 2


def test_stage_prerequisites(studio: Orchestrator) -> None:
    project = studio.create_project("Order", MOCK_ALL)
    with pytest.raises(ProjectError, match="no script"):
        studio.run(project.id, ["voice"])
    studio.run(project.id, ["script"])
    with pytest.raises(ProjectError, match="Narration"):
        studio.run(project.id, ["music"])


def test_unavailable_provider_never_falls_back_to_mock(studio: Orchestrator) -> None:
    project = studio.create_project("Real", {"providers": {"script": "mock", "voice": "mock"}})
    with pytest.raises(ProviderUnavailableError, match="comfyui"):
        studio.run(project.id)
    state = studio.projects.load(project.id)
    assert state.stages["scenes"].status == "failed"
    assert not any(k.startswith("visual:") for k in state.tasks)


def test_claude_code_handoff(studio: Orchestrator) -> None:
    providers = {**MOCK_ALL["providers"], "script": "claude-code"}  # type: ignore[dict-item]
    project = studio.create_project("Agent topic", {**MOCK_ALL, "providers": providers})
    with pytest.raises(AwaitingInputError):
        studio.run(project.id)
    folder = studio.projects.directory(project.id)
    assert "Agent topic" in (folder / "script_request.md").read_text(encoding="utf-8")
    assert studio.projects.load(project.id).stages["script"].status == "waiting"

    authored = json.dumps(
        {"title": "T", "language": "en-us",
         "scenes": [{"narration": "Real words.", "visual_prompt": "A library."}]}
    )  # fmt: skip
    (folder / "script.json").write_text(authored, encoding="utf-8")
    studio.run(project.id)
    assert (folder / "script.json").read_text(encoding="utf-8") == authored  # left as written


def test_user_script_and_library_media(studio: Orchestrator) -> None:
    project = studio.create_project(
        "Own media",
        {**MOCK_ALL, "providers": {"video": "library", "music": "none", "voice": "mock",
                                   "editing": "mock"}},
        script_file=FIXTURES / "script.txt",
    )  # fmt: skip
    assert project.settings["providers"]["script"] == "manual"
    with pytest.raises(GenerationError, match="2 of 2 scenes failed"):
        studio.run(project.id)
    inputs = studio.projects.directory(project.id) / "inputs"
    for scene in ("scene_001", "scene_002"):
        (inputs / f"{scene}.png").write_bytes(b"picture")
    studio.run(project.id)
    assert studio.projects.load(project.id).tasks["music"].outputs == []

    (inputs / "scene_001.png").write_bytes(b"a different picture")
    studio.run(project.id)
    assert attempts(studio, project.id)["visual:scene_001"] == 3
    assert attempts(studio, project.id)["visual:scene_002"] == 2


def test_switching_away_from_a_mock_script_sets_it_aside(studio: Orchestrator) -> None:
    project = studio.create_project("Switch", MOCK_ALL)
    studio.run(project.id, ["script"])
    with pytest.raises(AwaitingInputError):
        studio.run(project.id, ["script"], provider="claude-code")
    assert (studio.projects.directory(project.id) / "script.mock.json").is_file()


@pytest.mark.parametrize("bad", ["../etc", "UPPER", "a/b", ""])
def test_project_ids_cannot_escape(studio: Orchestrator, bad: str) -> None:
    with pytest.raises(ProjectError):
        studio.projects.load(bad)


def test_tests_leave_the_repository_alone(studio: Orchestrator, tmp_path: Path) -> None:
    assert studio.config.projects_dir.is_relative_to(tmp_path)
    assert studio.config.output_dir.is_relative_to(tmp_path)


def test_image_to_video_mode(studio: Orchestrator) -> None:
    project = studio.create_project("Animate", {**MOCK_ALL, "scene_media": "image-to-video"})
    studio.run(project.id)
    scenes = studio.projects.directory(project.id) / "scenes"
    assert (scenes / "scene_001_still.png").is_file()
    assert (scenes / "scene_001.png").is_file()


def test_removed_mock_scene_does_not_label_the_video(studio: Orchestrator) -> None:
    project = studio.create_project("Trim", MOCK_ALL)
    studio.run(project.id)
    ctx = studio.context(project.id)
    ctx.project.tasks["visual:scene_999"] = replace(ctx.project.tasks["visual:scene_001"])
    ids = {s.id for s in ctx.script.scenes}
    for task_id, record in ctx.project.tasks.items():
        record.is_mock = task_id == "visual:scene_999"
    ctx.script.is_mock = False
    assert "scene_999" not in ids
    assert not contains_mock(ctx)


def test_project_from_before_a_setting_existed_still_loads(studio: Orchestrator) -> None:
    project = studio.create_project("Old", MOCK_ALL)
    del project.settings["still_zoom"]
    studio.projects.save(project)
    assert studio.context(project.id).settings["still_zoom"] is True
