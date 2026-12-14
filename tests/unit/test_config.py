from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai_video_studio.core.errors import ConfigError, ProjectError
from ai_video_studio.schemas import defaults
from ai_video_studio.schemas.config import load_config, resolution_for, validate_settings
from ai_video_studio.schemas.documents import validate_script

REPO = Path(__file__).parents[2]


def test_defaults_are_valid() -> None:
    validate_settings(defaults.SETTINGS)


def test_every_preset_produces_valid_settings(root: Path) -> None:
    config = load_config(root)
    for name in config.presets:
        validate_settings(config.apply_preset(config.settings, name))


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("config/settings.json", defaults.SETTINGS),
        ("config/providers.json", defaults.PROVIDERS),
        ("config/presets.json", defaults.PRESETS),
        *((f"workflows/{n}/workflow.json", d) for n, d in defaults.WORKFLOWS.items()),
    ],
)
def test_committed_files_match_builtin_defaults(filename: str, expected: object) -> None:
    assert json.loads((REPO / filename).read_text(encoding="utf-8")) == expected


@pytest.mark.parametrize(
    ("patch", "message"),
    [
        ({"aspect_ratio": "4:3"}, "aspect_ratio"),
        ({"fps": 500}, "fps"),
        ({"fps": "30"}, "fps"),
        ({"resolution": "4k"}, "resolution"),
        ({"typo_setting": 1}, "typo_setting"),
        ({"audio": {"music_volume_db": -18, "ducking": "yes", "target_lufs": -16}}, "ducking"),
    ],
)
def test_invalid_settings_are_rejected(patch: dict[str, object], message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        validate_settings({**defaults.SETTINGS, **patch})


def test_partial_file_overrides_defaults(root: Path) -> None:
    (root / "config" / "settings.json").write_text('{"fps": 24}', encoding="utf-8-sig")
    settings = load_config(root).settings
    assert settings["fps"] == 24
    assert settings["language"] == "en-us"


def test_broken_json_is_a_config_error(root: Path) -> None:
    (root / "config" / "settings.json").write_text("{", encoding="utf-8")
    with pytest.raises(ConfigError, match=r"settings\.json"):
        load_config(root)


@pytest.mark.parametrize(
    ("aspect", "resolution", "size"),
    [
        ("16:9", "720p", (1280, 720)),
        ("9:16", "1080p", (1080, 1920)),
        ("1:1", "720p", (720, 720)),
    ],
)
def test_resolution(aspect: str, resolution: str, size: tuple[int, int]) -> None:
    assert resolution_for(aspect, resolution) == size


def test_script_gets_default_ids() -> None:
    scene = {"narration": "a", "visual_prompt": "b"}
    script = validate_script({"title": "t", "language": "en-us", "scenes": [scene, scene]})
    assert [s["id"] for s in script["scenes"]] == ["scene_001", "scene_002"]


@pytest.mark.parametrize(
    "scene",
    [
        {"narration": "", "visual_prompt": "x"},
        {"id": "../escape", "narration": "a", "visual_prompt": "b"},
        {"narration": "a", "visual_prompt": "b", "surprise": 1},
    ],
)
def test_bad_scenes_are_rejected(scene: dict[str, object]) -> None:
    with pytest.raises(ProjectError):
        validate_script({"title": "t", "language": "en-us", "scenes": [scene]})


def test_template_script_is_valid() -> None:
    validate_script(json.loads((REPO / "templates" / "script.json").read_text(encoding="utf-8")))
