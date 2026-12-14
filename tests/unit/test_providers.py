"""Contract tests that every registered provider must pass, plus adapter tests."""

from __future__ import annotations

import inspect
import json
from pathlib import Path
from typing import Any

import pytest

from ai_video_studio.core.errors import ConfigError, GenerationError, ProviderUnavailableError
from ai_video_studio.providers import registry, sfx
from ai_video_studio.providers.base import (
    EditingProvider,
    MusicProvider,
    MusicRequest,
    ScriptRequest,
    SpeechRequest,
    VideoProvider,
    VideoRequest,
    VoiceProvider,
)
from ai_video_studio.providers.music import acestep
from ai_video_studio.providers.script import ollama
from ai_video_studio.providers.video import comfyui
from ai_video_studio.schemas import defaults
from ai_video_studio.utils.media import wav_duration

ALL = [
    (kind, name)
    for kind in registry.KINDS
    for name in registry.available_names(kind, defaults.PROVIDERS)
]


def make(kind: str, name: str) -> Any:
    return registry.create_provider(kind, name, defaults.PROVIDERS)


def video_request(tmp_path: Path, **extra: Any) -> VideoRequest:
    return VideoRequest("scene_001", "a robot", tmp_path / "scene_001", 640, 360, 3.0, **extra)


@pytest.mark.parametrize(("kind", "name"), ALL)
def test_contract(kind: str, name: str) -> None:
    provider = make(kind, name)
    assert isinstance(provider, registry.KINDS[kind])
    assert provider.name == name
    assert provider.is_mock == (name == "mock")
    assert not inspect.isabstract(type(provider))
    status = provider.check_availability()
    assert status.detail
    if name == "mock":
        assert status.available and "mock" in status.detail


@pytest.mark.parametrize(
    ("interface", "methods"),
    [
        (VideoProvider, "generate_video generate_image get_status check_availability"),
        (VoiceProvider, "generate_speech list_voices check_availability"),
        (MusicProvider, "generate_music generate_instrumental check_availability"),
        (EditingProvider, "assemble_video add_audio add_subtitles export_video"),
    ],
)
def test_required_interface(interface: type, methods: str) -> None:
    assert all(callable(getattr(interface, m)) for m in methods.split())


@pytest.mark.parametrize(("kind", "name"), [("video", "comfyui"), ("music", "acestep")])
def test_offline_servers_are_reported(kind: str, name: str) -> None:
    provider = make(kind, name)
    assert not provider.check_availability().available
    with pytest.raises(ProviderUnavailableError, match=name):
        provider.require_available()


def test_unknown_provider() -> None:
    with pytest.raises(ConfigError, match="Unknown video provider"):
        make("video", "nope")


def test_provider_from_configured_class() -> None:
    config = {
        "video": {"custom": {"class": "ai_video_studio.providers.video.mock:MockVideoProvider"}}
    }
    assert registry.create_provider("video", "custom", config).name == "custom"
    assert "custom" in registry.available_names("video", config)


def test_configured_class_of_wrong_kind_is_rejected() -> None:
    config = {"voice": {"bad": {"class": "ai_video_studio.providers.video.mock:MockVideoProvider"}}}
    with pytest.raises(ConfigError, match="not a VoiceProvider"):
        registry.create_provider("voice", "bad", config)


def test_mock_outputs(tmp_path: Path) -> None:
    image = make("video", "mock").generate_video(video_request(tmp_path))
    assert image.is_mock and image.path.read_bytes().startswith(b"\x89PNG")
    speech = make("voice", "mock").generate_speech(
        SpeechRequest("five words are spoken here", "mock_low", "en-us", tmp_path / "v.wav")
    )
    assert speech.is_mock and wav_duration(speech.path) == pytest.approx(2.0, abs=0.01)
    music = make("music", "mock").generate_instrumental(
        MusicRequest("calm", 3.0, tmp_path / "m", instrumental=False)
    )
    assert music.is_mock and wav_duration(music.path) == pytest.approx(3.0, abs=0.01)


def test_no_music_provider(tmp_path: Path) -> None:
    assert make("music", "none").generate_instrumental(MusicRequest("x", 5, tmp_path / "m")) is None


def test_library_provider_asks_for_missing_files(tmp_path: Path) -> None:
    with pytest.raises(GenerationError) as info:
        make("video", "library").generate_video(video_request(tmp_path, inputs_dir=tmp_path))
    assert "scene_001" in info.value.hint and "a robot" in info.value.hint


@pytest.mark.parametrize("mode", ["t2v", "i2v", "image"])
def test_comfy_workflow_templates_are_complete(tmp_path: Path, mode: str) -> None:
    provider = make("video", "comfyui")
    graph = provider.build_workflow(video_request(tmp_path), mode, "uploaded.png")
    assert "{{" not in json.dumps(graph)
    nodes = {node["class_type"]: node["inputs"] for node in graph.values()}
    assert nodes["Wan22ImageToVideoLatent"]["width"] == 640
    assert nodes["Wan22ImageToVideoLatent"]["length"] == (1 if mode == "image" else 73)
    assert ("LoadImage" in nodes) == (mode == "i2v")
    for node in graph.values():  # every link points at an existing node
        for value in node["inputs"].values():
            if isinstance(value, list):
                assert value[0] in graph


def test_comfy_frame_count_is_4n_plus_1() -> None:
    assert all(comfyui.frame_count(s, 24) % 4 == 1 for s in (0.1, 1, 2.7, 5))


def test_comfy_generate_against_fake_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercises our request handling only; it does not prove ComfyUI compatibility."""
    calls: list[str] = []

    def fake_json(url: str, payload: Any = None, **_: Any) -> Any:
        calls.append(url.rsplit("/", 1)[-1])
        if url.endswith("/prompt"):
            return {"prompt_id": "abc"}
        output = {"filename": "clip.mp4", "subfolder": "aivs", "type": "output"}
        return {
            "abc": {"status": {"status_str": "success"}, "outputs": {"11": {"images": [output]}}}
        }

    monkeypatch.setattr(comfyui, "request_json", fake_json)
    monkeypatch.setattr(comfyui, "download", lambda url, target, **_: target.write_bytes(b"x"))
    result = make("video", "comfyui").generate_video(video_request(tmp_path))
    assert result.path.name == "scene_001.mp4" and not result.is_mock
    assert calls[0] == "prompt"


def test_acestep_generate_against_fake_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Payload and parsing follow the documented API; no real server is involved."""
    sent: dict[str, Any] = {}

    def fake_json(url: str, payload: Any = None, **_: Any) -> Any:
        if url.endswith("/release_task"):
            sent.update(payload)
            return {"data": {"task_id": "t1"}}
        result = json.dumps([{"file": "/v1/audio?path=a.wav"}])
        return {"data": [{"task_id": "t1", "status": 1, "result": result}]}

    monkeypatch.setattr(acestep, "request_json", fake_json)
    monkeypatch.setattr(acestep, "download", lambda url, target, **_: target.write_bytes(b"x"))
    result = make("music", "acestep").generate_instrumental(
        MusicRequest("calm", 4.0, tmp_path / "music")
    )
    assert sent["lyrics"] == "[Instrumental]"
    assert sent["audio_duration"] == 10.0  # raised to the model's minimum
    assert result.path.exists()


def test_ollama_generate_against_fake_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replies = [
        "not json",
        json.dumps({"title": "T", "scenes": [{"narration": "a", "visual_prompt": "b"}]}),
    ]
    sent: list[Any] = []

    def fake_json(url: str, payload: Any = None, **_: Any) -> Any:
        if url.endswith("/api/tags"):
            return {"models": [{"name": "small:latest"}]}
        sent.append(payload)
        return {"response": replies.pop(0)}

    monkeypatch.setattr(ollama, "request_json", fake_json)
    provider = ollama.OllamaScriptProvider({"model": "small"})
    assert provider.check_availability().available
    assert not ollama.OllamaScriptProvider({"model": "other"}).check_availability().available

    request = ScriptRequest("Topic", "en-us", 30, "THE BRIEF", [], 150, 6, False, tmp_path)
    with pytest.raises(GenerationError):  # retryable
        provider.generate_script(request)
    script = provider.generate_script(request)
    assert script.language == "en-us" and not script.is_mock
    assert "THE BRIEF" in sent[0]["prompt"] and sent[0]["stream"] is False


def test_synth_effects_are_deterministic_and_named(tmp_path: Path) -> None:
    provider = sfx.SynthSfxProvider()
    first = provider.generate_effect("whoosh", tmp_path / "a").path.read_bytes()
    assert provider.generate_effect("whoosh", tmp_path / "b").path.read_bytes() == first
    with pytest.raises(GenerationError, match="No synthesised effect"):
        provider.generate_effect("thunder", tmp_path / "c")
