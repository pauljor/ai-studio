"""SRT and ASS captions, plus the titles and overlays drawn on the picture.

Timing is exact per spoken line (from the audio files) and proportional to text
length inside a line. It is not word-level forced alignment.
"""

from __future__ import annotations

import math
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ai_video_studio.core.task_manager import Work
from ai_video_studio.models import Timeline
from ai_video_studio.services.context import StageContext
from ai_video_studio.services.timeline import card_title, timeline
from ai_video_studio.utils.files import fingerprint, write_text

SUBTITLE_DIR = "subtitles"


@dataclass(frozen=True)
class Cue:
    start: float
    end: float
    lines: tuple[str, ...]
    style: str = "Default"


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


def timed_cues(text: str, start: float, duration: float, max_chars: int) -> list[Cue]:
    blocks = split_into_blocks(text, max_chars)
    total = sum(len("".join(b)) for b in blocks)
    cues = []
    for block in blocks:
        end = start + duration * len("".join(block)) / total
        cues.append(Cue(start, end, block))
        start = end
    return cues


def _font_size(width: int, height: int, style: dict[str, Any]) -> int:
    return round(min(width, height) * float(style["size"]))


def max_chars(width: int, height: int, style: dict[str, Any]) -> int:
    """The style's line length, shortened when the frame is too narrow for it."""
    fits = int(width * 0.88 / (_font_size(width, height, style) * 0.55))
    return max(12, min(int(style["max_chars"]), fits))


def caption_cues(ctx: StageContext, plan: Timeline) -> list[Cue]:
    width = max_chars(*ctx.frame, ctx.direction.subtitle)
    speakers = ctx.settings["subtitles"]["speaker_names"]
    cues: list[Cue] = []
    for part in plan.scenes:
        if part.kind != "scene":
            continue
        record = ctx.project.tasks[f"voice:{part.scene_id}"]
        for segment in record.metadata.get("segments", []):
            text = segment["text"]
            if segment["speaker"] and speakers:
                text = f"{segment['speaker']}: {text}"
            cues += timed_cues(
                text, part.voice_start + segment["start"], segment["duration"], width
            )
    return cues


def title_cues(ctx: StageContext, plan: Timeline) -> list[Cue]:
    """Intro/outro titles and per-scene overlay text."""
    scenes = {s.id: s for s in ctx.script.scenes}
    width = max(12, max_chars(*ctx.frame, ctx.direction.subtitle) // 2)
    cues = []
    for part in plan.scenes:
        if part.kind == "scene":
            text, style = scenes[part.scene_id].overlay_text, "Overlay"
        else:
            text, style = card_title(ctx, part.kind), "Title"
        if text.strip():
            cues.append(
                Cue(
                    part.start + 0.2,
                    part.start + part.duration,
                    tuple(textwrap.wrap(text, width=width)),
                    style,
                )
            )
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


def _colour(value: str, alpha: str = "00") -> str:
    """#RRGGBB -> ASS &HAABBGGRR."""
    value = value.lstrip("#")
    return f"&H{alpha}{value[4:6]}{value[2:4]}{value[0:2]}".upper()


def to_ass(cues: list[Cue], width: int, height: int, style: dict[str, Any]) -> str:
    size = _font_size(width, height, style)
    margin_v = round(height * (0.18 if height > width else 0.07))
    margin_h = round(width * 0.06)
    text_colour = _colour(style["color"])
    edge = _colour(style["outline_color"], "60" if style["box"] else "00")
    border = 3 if style["box"] else 1
    outline = max(1, round(size * float(style["outline"])))
    bold = -1 if style["bold"] else 0
    alignment = {"bottom": 2, "middle": 5, "top": 8}.get(style["position"], 2)
    font = str(style["font"]).replace(",", " ")

    def line(name: str, points: int, align: int, margin: int) -> str:
        return (
            f"Style: {name},{font},{points},{text_colour},&H000000FF,{edge},&H80000000,"
            f"{bold},0,0,0,100,100,0,0,{border},{outline},1,{align},"
            f"{margin_h},{margin_h},{margin},1\n"
        )

    header = (
        f"[Script Info]\nScriptType: v4.00+\nPlayResX: {width}\nPlayResY: {height}\n"
        "WrapStyle: 0\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        + line("Default", size, alignment, margin_v)
        + line("Title", round(size * 1.6), 5, margin_v)
        + line("Overlay", round(size * 1.15), 8, margin_v)
        + "\n[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    events = []
    for cue in cues:
        # Braces and backslashes start ASS override codes; neutralise them in narration.
        parts = [t.replace("\\", "/").replace("{", "(").replace("}", ")") for t in cue.lines]
        if style["uppercase"]:
            parts = [t.upper() for t in parts]
        events.append(
            f"Dialogue: 0,{_stamp(cue.start, ass=True)},{_stamp(cue.end, ass=True)},"
            f"{cue.style},,0,0,0,," + r"\N".join(parts)
        )
    return header + "\n".join(events) + "\n"


def subtitle_hash(ctx: StageContext) -> str:
    plan = timeline(ctx)
    return fingerprint(
        plan.scenes,
        [(s.narration, s.overlay_text, s.dialogue) for s in ctx.script.scenes],
        ctx.settings["subtitles"],
        ctx.direction.subtitle,
        ctx.frame,
        card_title(ctx, "intro"),
        card_title(ctx, "outro"),
    )


def burn_file(ctx: StageContext) -> Path | None:
    """The ASS file to draw on the picture, if there is anything to draw."""
    path = ctx.directory / SUBTITLE_DIR / "burn_in.ass"
    return path if path in ctx.tasks.outputs("subtitles") else None


def run_subtitles(ctx: StageContext) -> None:
    def work() -> Work:
        options, plan = ctx.settings["subtitles"], timeline(ctx)
        width, height = ctx.frame
        style = ctx.direction.subtitle
        captions = caption_cues(ctx, plan)
        folder = ctx.directory / SUBTITLE_DIR
        outputs = []
        for fmt in sorted(set(options["formats"])):
            text = to_srt(captions) if fmt == "srt" else to_ass(captions, width, height, style)
            write_text(folder / f"subtitles.{fmt}", text)
            outputs.append(folder / f"subtitles.{fmt}")
        drawn = [*(captions if options["burn_in"] else []), *title_cues(ctx, plan)]
        if drawn:
            write_text(folder / "burn_in.ass", to_ass(drawn, width, height, style))
            outputs.append(folder / "burn_in.ass")
        return Work(outputs, "builtin")

    ctx.tasks.run("subtitles", subtitle_hash(ctx), work, label="subtitles", force=ctx.force)
