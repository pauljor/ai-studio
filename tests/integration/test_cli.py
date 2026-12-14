from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from ai_video_studio.main import main


def cli(root: Path, *args: str) -> int:
    return main(["--root", str(root), *args])


def mock_project(root: Path, capsys: pytest.CaptureFixture[str]) -> str:
    assert cli(root, "create", "--topic", "CLI test", "--mock", "--editing-provider", "mock") == 0
    match = re.search(r"Created project (\S+)", capsys.readouterr().out)
    assert match
    return match.group(1)


def test_init_is_idempotent_and_keeps_edits(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli(tmp_path, "init") == 0
    settings = tmp_path / "config" / "settings.json"
    settings.write_text('{"fps": 25}', encoding="utf-8")
    assert cli(tmp_path, "init") == 0
    assert settings.read_text(encoding="utf-8") == '{"fps": 25}'
    assert "nothing changed" in capsys.readouterr().out


def test_stage_commands(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    project = mock_project(root, capsys)
    for command in (
        "generate-script", "generate-scenes", "generate-voice", "generate-music",
        "generate-subtitles", "render", "status",
    ):  # fmt: skip
        assert cli(root, command, "--project", project) == 0, command
    out = capsys.readouterr().out
    assert "MOCK" in out and "export            completed" in out


def test_status_lists_projects(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    project = mock_project(root, capsys)
    assert cli(root, "status") == 0
    assert project in capsys.readouterr().out


@pytest.mark.parametrize(
    ("args", "code"),
    [
        (["status", "--project", "missing"], 7),
        (["create", "--topic", "x", "--preset", "nope"], 3),
        (["create", "--topic", "x", "--video-provider", "nope"], 3),
        (["create", "--topic", "x", "--fps", "999"], 3),
        (["create", "--topic", "   "], 7),
    ],
)
def test_error_exit_codes(
    root: Path, capsys: pytest.CaptureFixture[str], args: list[str], code: int
) -> None:
    assert cli(root, *args) == code
    assert "error:" in capsys.readouterr().err


def test_waiting_for_script_is_exit_4(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli(root, "create", "--topic", "Agent", "--run") == 4
    assert "hint:" in capsys.readouterr().err


def test_unavailable_provider_is_exit_5(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = cli(root, "create", "--topic", "x", "--mock", "--video-provider", "comfyui", "--run")
    assert code == 5


def test_usage_error_is_exit_2(root: Path) -> None:
    with pytest.raises(SystemExit) as info:
        cli(root, "create")
    assert info.value.code == 2


def test_providers_and_doctor(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli(root, "providers") == 0
    assert "comfyui*" in capsys.readouterr().out
    assert cli(root, "doctor", "--json") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["hardware"]["cores"] >= 1 and report["recommendations"]
    assert cli(root, "doctor", "--strict") == 5  # ComfyUI is unreachable in tests


def test_module_entry_point() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "ai_video_studio", "--help"],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert result.returncode == 0 and "generate-script" in result.stdout


def test_preset_management(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli(root, "preset", "copy", "example-cinematic", "noir-story", "--color-grade",
               "noir") == 0  # fmt: skip
    assert cli(root, "preset", "list") == 0
    assert "noir-story" in capsys.readouterr().out
    assert cli(root, "preset", "show", "noir-story") == 0
    assert '"color_grade": "noir"' in capsys.readouterr().out
    assert cli(root, "create", "--topic", "x", "--preset", "noir-story", "--mock") == 0
    assert cli(root, "preset", "delete", "noir-story") == 0
    assert cli(root, "preset", "delete", "example-cinematic") == 3  # built in


def test_configure_plan_assets_and_catalog(
    root: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    project = mock_project(root, capsys)
    assert cli(root, "run", "--project", project) == 0
    assert cli(root, "configure", "--project", project, "--set", "transition.type=none") == 0
    assert "stale" in capsys.readouterr().out
    assert cli(root, "run", "--project", project, "--to", "script") == 0

    source = tmp_path / "bell.wav"
    source.write_bytes(b"RIFF")
    assert cli(root, "asset", "add", str(source), "--kind", "sfx", "--licence", "CC0") == 0
    assert cli(root, "asset", "list") == 0
    assert cli(root, "catalog", "storytelling") == 0
    out = capsys.readouterr().out
    assert "asset:bell@1" in out and "mystery" in out
