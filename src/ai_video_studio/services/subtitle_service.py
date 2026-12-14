"""Stage 6: SRT and ASS subtitles.

Timing is exact per scene (from the narration files) and proportional to text
length inside a scene. It is not word-level forced alignment.
"""

from __future__ import annotations

import math
import textwrap
from dataclasses import dataclass
from pathlib import Path

from ai_video_studio.core.task_manager import Work
from ai_video_studio.models import RenderSpec, Timeline
from ai_video_studio.services.audio_service import narration_timeline
from ai_video_studio.services.context import StageContext
from ai_video_studio.utils.files import fingerprint, write_text

SUBTITLE_DIR = "subtitles"


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    lines: tuple[str, ...]


def split_into_blocks(text: str, max_chars: int) -> list[tuple[str, ...]]:
    """Cues of at most two lines, balanced so no cue is left with a stray word."""
    words = text.split()
    if not words:
        return []
    count = math.ceil(len(textwrap.wrap(" ".join(words), width=max_chars)) / 2)
    while True:
        total = sum(len(w) + 1 for w in words)
        groups: list[list[str]] = [[] for _ in range(count)]
        seen = 0
        for word in words:
            middle = seen + (len(word) + 1) / 2
            groups[min(count - 1, int(middle * count / total))].append(word)
            seen += len(word) + 1
        blocks = [tuple(textwrap.wrap(" ".join(g), width=max_chars)) for g in groups if g]
        if count >= len(words) or all(len(b) <= 2 for b in blocks):
            return blocks
        count += 1


def build_cues(timeline: Timeline, narrations: list[str], max_chars: int = 42) -> list[Cue]:
    cues: list[Cue] = []
    for scene, text in zip(timeline.scenes, narrations, strict=True):
        blocks = split_into_blocks(text, max_chars)
        total = sum(len("".join(b)) for b in blocks)
        start = scene.voice_start
        for block in blocks:
            end = start + scene.voice_duration * len("".join(block)) / total
            cues.append(Cue(start, end, block))
            start = end
    return cues


def _stamp(seconds: float, *, ass: bool) -> str:
    unit = 100 if ass else 1000
    total = round(seconds * unit)
    whole, fraction = divmod(total, unit)
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    if ass:
        return f"{hours}:{minutes:02d}:{secs:02d}.{fraction:02d}"
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{fraction:03d}"


def to_srt(cues: list[Cue]) -> str:
    return "".join(
        f"{i}\n{_stamp(c.start, ass=False)} --> {_stamp(c.end, ass=False)}\n"
        + "\n".join(c.lines)
        + "\n\n"
        for i, c in enumerate(cues, start=1)
    )


def to_ass(cues: list[Cue], spec: RenderSpec) -> str:
    size = round(min(spec.width, spec.height) * 0.06)
    margin_v = round(spec.height * (0.18 if spec.height > spec.width else 0.07))
    margin_h = round(spec.width * 0.06)
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {spec.width}
PlayResY: {spec.height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, \
Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, \
Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,{size},&H00FFFFFF,&H000000FF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,\
1,{max(2, size // 14)},1,2,{margin_h},{margin_h},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    for cue in cues:
        # Braces and backslashes start ASS override codes; neutralise them in narration.
        text = r"\N".join(
            line.replace("\\", "/").replace("{", "(").replace("}", ")") for line in cue.lines
        )
        events.append(
            f"Dialogue: 0,{_stamp(cue.start, ass=True)},{_stamp(cue.end, ass=True)},"
            f"Default,,0,0,0,,{text}"
        )
    return header + "\n".join(events) + "\n"


def subtitle_hash(ctx: StageContext) -> str:
    spec = ctx.render_spec
    return fingerprint(
        narration_timeline(ctx).scenes,
        [s.narration for s in ctx.script.scenes],
        ctx.settings["subtitles"],
        spec.width,
        spec.height,
    )


def ass_path(ctx: StageContext) -> Path:
    return ctx.directory / SUBTITLE_DIR / "subtitles.ass"


def run_subtitle_stage(ctx: StageContext) -> None:
    def work() -> Work:
        options = ctx.settings["subtitles"]
        cues = build_cues(
            narration_timeline(ctx),
            [s.narration for s in ctx.script.scenes],
            int(options["max_chars"]),
        )
        folder = ctx.directory / SUBTITLE_DIR
        outputs = []
        # ASS is always written because burning subtitles in depends on it.
        for fmt in sorted({*options["formats"], "ass"}):
            text = to_srt(cues) if fmt == "srt" else to_ass(cues, ctx.render_spec)
            write_text(folder / f"subtitles.{fmt}", text)
            outputs.append(folder / f"subtitles.{fmt}")
        return Work(outputs, "builtin")

    ctx.tasks.run("subtitles", subtitle_hash(ctx), work, label="subtitles", force=ctx.force)
