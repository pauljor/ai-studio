"""Catalog, creative direction and asset library."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai_video_studio.assets import AssetLibrary
from ai_video_studio.catalog import KINDS, Catalog
from ai_video_studio.core.direction import resolve
from ai_video_studio.core.errors import ConfigError, ProjectError
from ai_video_studio.schemas import defaults
from ai_video_studio.schemas.config import deep_merge, parse_assignment

PACKAGE = Path(__file__).parents[2] / "src" / "ai_video_studio"


def catalog(tmp_path: Path) -> Catalog:
    return Catalog(tmp_path / "library")


def test_every_builtin_entry_is_valid(tmp_path: Path) -> None:
    built_in = catalog(tmp_path)
    for kind in KINDS:
        for entry_id in built_in.ids(kind):
            built_in.get(kind, entry_id)


def test_every_combination_of_dimensions_resolves(tmp_path: Path) -> None:
    built_in = catalog(tmp_path)
    for video in built_in.ids("video_types"):
        for look in built_in.ids("visual_styles"):
            for telling in built_in.ids("storytelling"):
                choice = {"video_type": video, "visual_style": look, "storytelling": telling}
                resolve(deep_merge(defaults.SETTINGS, choice), built_in)


def test_explicit_settings_win_over_auto(tmp_path: Path) -> None:
    changes = {"pacing": "slow", "transition": {"type": "none"}, "music_style": "solo piano"}
    direction = resolve(deep_merge(defaults.SETTINGS, changes), catalog(tmp_path))
    assert direction.labels["pacing"] == "Slow"
    assert direction.transition == "none"
    assert direction.music_prompt == "solo piano"


def test_a_new_style_needs_only_a_file(tmp_path: Path) -> None:
    mine = catalog(tmp_path)
    base = mine.get("visual_styles", "anime")
    mine.save("visual_styles", "paper-cut", {**base, "label": "Paper cut", "prompt": "paper"})
    direction = resolve(deep_merge(defaults.SETTINGS, {"visual_style": "paper-cut"}), mine)
    assert direction.style_prompt == "paper"


def test_a_user_file_overrides_only_its_keys(tmp_path: Path) -> None:
    mine = catalog(tmp_path)
    (mine.user_dir / "pacing").mkdir(parents=True)
    (mine.user_dir / "pacing" / "fast.json").write_text('{"tail": 0.01}', encoding="utf-8")
    entry = mine.get("pacing", "fast")
    assert entry["tail"] == 0.01 and entry["label"] == "Fast"


@pytest.mark.parametrize(
    "bad", ["movie=secret.mp4", "eq=contrast=1;nullsrc", "drawtext=textfile=x"]
)
def test_colour_grades_cannot_smuggle_filters(tmp_path: Path, bad: str) -> None:
    with pytest.raises(ConfigError):
        catalog(tmp_path).save("color_grades", "evil", {"label": "x", "filter": bad})


@pytest.mark.parametrize("name", ["../x", "a/b", "", "UPPER"])
def test_entry_names_cannot_escape(tmp_path: Path, name: str) -> None:
    with pytest.raises(ConfigError):
        catalog(tmp_path).get("pacing", name)


def test_services_never_branch_on_a_catalog_name(tmp_path: Path) -> None:
    built_in = catalog(tmp_path)
    names = [
        entry
        for kind in ("video_types", "visual_styles", "storytelling")
        for entry in built_in.ids(kind)
    ]
    source = "".join(p.read_text(encoding="utf-8") for p in (PACKAGE / "services").glob("*.py"))
    assert [n for n in names if f'"{n}"' in source] == []


def test_assignments_are_typed_like_the_default() -> None:
    assert parse_assignment("fps=24") == {"fps": 24}
    assert parse_assignment("subtitles.burn_in=false") == {"subtitles": {"burn_in": False}}
    assert parse_assignment("fallbacks.voice=none") == {"fallbacks": {"voice": ["none"]}}
    for bad in ("nope=1", "fps=fast", "subtitles=1", "fps"):
        with pytest.raises(ConfigError):
            parse_assignment(bad)


def test_assets_are_versioned(tmp_path: Path) -> None:
    library = AssetLibrary(tmp_path / "assets")
    source = tmp_path / "Logo File.png"
    source.write_bytes(b"one")
    first = library.add(source, "logo")
    assert library.add(source, "logo").version == first.version == 1  # same content
    source.write_bytes(b"two")
    assert library.add(source, "logo", first.name).version == 2
    assert library.path("asset:logo-file@1").read_bytes() == b"one"
    assert library.path("asset:logo-file").read_bytes() == b"two"
    with pytest.raises(ProjectError, match="already exists"):
        library.add(source, "image", "logo-file")
    library.remove("logo-file")
    with pytest.raises(ProjectError):
        library.get("asset:logo-file")


def test_index_is_readable_json(tmp_path: Path) -> None:
    library = AssetLibrary(tmp_path / "assets")
    source = tmp_path / "a.wav"
    source.write_bytes(b"x")
    library.add(source, "sfx", licence="CC0")
    assert json.loads(library.index.read_text(encoding="utf-8"))["a"][0]["licence"] == "CC0"


def test_a_visual_style_can_set_captions_and_music(tmp_path: Path) -> None:
    built_in = Catalog(tmp_path)
    chalk = resolve(defaults.SETTINGS, built_in)
    assert chalk.visual_style == "chalkboard"
    assert chalk.subtitle["label"] == "Chalk"
    assert chalk.music_prompt.startswith("curious")

    plain = resolve(deep_merge(defaults.SETTINGS, {"visual_style": "realistic"}), built_in)
    assert plain.subtitle["label"] != "Chalk"
    assert not plain.music_prompt.startswith("curious")
