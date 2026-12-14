from __future__ import annotations

import pytest

from ai_video_studio.models import RenderSpec, TimelineScene
from ai_video_studio.providers.editing.ffmpeg import audio_graph, transition_graph
from ai_video_studio.providers.script.manual import split_into_scenes
from ai_video_studio.services.scene_service import build_timeline, generation_size
from ai_video_studio.services.storyboard import estimate_duration
from ai_video_studio.services.subtitle_service import (
    split_into_blocks,
    timed_cues,
    to_ass,
    to_srt,
)

SPEC = RenderSpec(width=1280, height=720, fps=30)


def test_longer_narration_takes_longer() -> None:
    assert estimate_duration("word " * 50) > estimate_duration("word " * 5) >= 2.0


@pytest.mark.parametrize("frame", [(1280, 720), (720, 1280), (1080, 1080), (1920, 1080)])
def test_generation_size_respects_limits(frame: tuple[int, int]) -> None:
    width, height = generation_size(*frame, 832, 480)
    assert width % 32 == 0 and height % 32 == 0
    assert max(width, height) <= 832 and min(width, height) <= 480
    assert (width > height) == (frame[0] > frame[1])


def part(scene_id: str, voice: float, transition: str = "fade") -> TimelineScene:
    overlap = 0.0 if transition == "none" else 0.5
    return TimelineScene(scene_id, 0, 0, 0, voice, transition=transition, overlap=overlap)


def test_timeline_is_contiguous_and_contains_the_voice() -> None:
    timeline = build_timeline([part("a", 2.0), part("b", 3.0)], 30, [0.0, 8.0], 0.3)
    first, second = timeline.scenes
    assert second.start == pytest.approx(first.duration)
    assert second.voice_start >= second.start + 0.5  # not during the transition
    assert second.duration >= 8.0  # a hold keeps a scene on screen
    assert second.overlap == 0  # nothing follows the last scene
    for scene in timeline.scenes:
        assert scene.voice_start + scene.voice_duration <= scene.start + scene.duration


def test_subtitles_stay_inside_narration() -> None:
    text = "one two three four five six seven eight nine ten " * 4
    cues = timed_cues(text, 1, 8, 20)
    assert len(cues) > 1
    assert cues[0].start == 1
    assert cues[-1].end == pytest.approx(9)
    assert all(len(c.lines) <= 2 and all(len(x) <= 20 for x in c.lines) for c in cues)
    assert " ".join(line for c in cues for line in c.lines) == text.strip()


def test_no_stray_word_cue() -> None:
    text = "[MOCK] This is the hook of a placeholder video about The History of AI Intelligence."
    blocks = split_into_blocks(text, 42)
    assert min(len(" ".join(b).split()) for b in blocks) > 1


def test_subtitle_formats() -> None:
    style = {
        "size": 0.06, "color": "#FFE45C", "outline_color": "#101010", "outline": 0.1,
        "box": False, "bold": True, "font": "Arial", "position": "bottom", "uppercase": True,
    }  # fmt: skip
    cues = timed_cues("{\\b1}Hi", 3661.5, 1, 42)
    assert "01:01:01,500 --> 01:01:02,500" in to_srt(cues)
    ass = to_ass(cues, 1280, 720, style)
    assert "Dialogue: 0,1:01:01.50,1:01:02.50" in ass
    assert "&H005CE4FF" in ass  # #FFE45C in ASS byte order
    assert "HI" in ass
    assert "{" not in ass.split("[Events]")[1]  # narration cannot inject override tags


def test_split_into_scenes() -> None:
    text = "# heading\n\nFirst paragraph.\n\n" + "A long sentence with words. " * 20
    scenes = split_into_scenes(text, max_words=20)
    assert scenes[0] == "First paragraph."
    assert len(scenes) > 2
    assert all(len(s.split()) <= 20 for s in scenes)


def test_transition_offsets_follow_scene_starts() -> None:
    graph, label = transition_graph([3.0, 4.0, 5.0], [("fade", 0.5), ("wipeleft", 0.25)], 30)
    assert "offset=3.000" in graph and "offset=7.000" in graph
    assert "transition=wipeleft:duration=0.250" in graph
    assert label == "[vout]"


def test_cut_uses_concat() -> None:
    graph, _ = transition_graph([3.0, 4.0], [("none", 0)], 30)
    assert "concat=n=2" in graph
    mixed, _ = transition_graph([3.0, 4.0, 2.0], [("none", 0), ("fade", 0.5)], 30)
    assert "duration=0.033" in mixed  # a cut among fades


def test_audio_graph_ducks_only_with_music() -> None:
    assert "sidechaincompress" in audio_graph(10, True, SPEC)
    assert "sidechaincompress" not in audio_graph(10, False, SPEC)


def test_audio_graph_places_effects() -> None:
    graph = audio_graph(10, True, SPEC, [(1.5, 0), (4.0, 2.0)])
    assert "[3:a]" in graph and "adelay=1500" in graph and "atrim=0:2.000" in graph
    assert "amix=inputs=4" in graph
