"""Compose, assemble and export with FFmpeg."""

from __future__ import annotations

import math
import shutil
from collections.abc import Sequence
from pathlib import Path

from ai_video_studio.core.errors import GenerationError
from ai_video_studio.models import RenderSpec, SoundCue, Timeline
from ai_video_studio.providers.base import Availability, EditingProvider
from ai_video_studio.utils import ffmpeg

STILL_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def video_codec_args(spec: RenderSpec, quality: int) -> list[str]:
    args = ["-c:v", spec.encoder]
    if spec.encoder == "libx264":
        args += ["-preset", "medium", "-crf", str(quality)]
    elif spec.encoder == "h264_nvenc":
        args += ["-preset", "p5", "-cq", str(quality)]
    else:
        args += ["-global_quality", str(quality)]
    if spec.threads:
        args += ["-threads", str(spec.threads)]
    return [*args, "-pix_fmt", "yuv420p", "-r", str(spec.fps)]


def _finish(spec: RenderSpec) -> str:
    """Grade, then normalise range and timebase so shots can be joined."""
    grade = f"{spec.color_filter}," if spec.color_filter else ""
    return f"{grade}scale=out_range=tv,setsar=1,settb=AVTB,format=yuv420p"


def still_filter(duration: float, movement: str, spec: RenderSpec) -> str:
    """Camera movement over a single picture: zoom or pan by `spec.motion`."""
    frames = math.ceil(duration * spec.fps)
    amount = 0.0 if movement == "static" else spec.motion
    progress = f"on/{frames}"
    centre_x, centre_y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    zoom, x, y = f"{1 + amount}", centre_x, centre_y
    if movement == "zoom-in":
        zoom = f"1+{amount}*{progress}"
    elif movement == "zoom-out":
        zoom = f"{1 + amount}-{amount}*{progress}"
    elif movement == "pan-right":
        x = f"(iw-iw/zoom)*{progress}"
    elif movement == "pan-left":
        x = f"(iw-iw/zoom)*(1-{progress})"
    elif movement == "pan-down":
        y = f"(ih-ih/zoom)*{progress}"
    elif movement == "pan-up":
        y = f"(ih-ih/zoom)*(1-{progress})"
    else:
        zoom = "1"
    # zoompan moves in whole pixels, so work at double size to avoid jitter.
    large = f"{spec.width * 2}:{spec.height * 2}"
    return (
        f"scale={large}:force_original_aspect_ratio=increase,crop={large},"
        f"zoompan=z='{zoom}':d={frames}:s={spec.width}x{spec.height}:fps={spec.fps}"
        f":x='{x}':y='{y}',{_finish(spec)}"
    )


def transition_graph(
    durations: Sequence[float], transitions: Sequence[tuple[str, float]], fps: int
) -> tuple[str, str]:
    """Filter graph joining inputs 0..n-1.

    `transitions[i]` is (name, seconds) from scene i to the next. Clip i is that much
    longer than its scene, so each transition starts where the next scene starts.
    """
    count = len(durations)
    if count == 1:
        return "[0:v]null[vout]", "[vout]"
    if all(seconds == 0 for _, seconds in transitions[: count - 1]):
        inputs = "".join(f"[{i}:v]" for i in range(count))
        return f"{inputs}concat=n={count}:v=1:a=0[vout]", "[vout]"
    parts = []
    previous = "[0:v]"
    offset = 0.0
    for index in range(1, count):
        offset += durations[index - 1]
        name, seconds = transitions[index - 1]
        if seconds == 0:  # a cut inside a chain of fades: a one-frame fade
            name, seconds = "fade", 1 / fps
        label = "[vout]" if index == count - 1 else f"[x{index}]"
        parts.append(
            f"{previous}[{index}:v]xfade=transition={name}"
            f":duration={seconds:.3f}:offset={offset:.3f}{label}"
        )
        previous = label
    return ";".join(parts), "[vout]"


def audio_graph(
    duration: float,
    has_music: bool,
    spec: RenderSpec,
    effect_starts: Sequence[tuple[float, float]] = (),
) -> str:
    """Inputs: 1 = narration, then music (if any), then effects. Output label: [aout]."""
    fmt = "aformat=sample_rates=48000:channel_layouts=stereo"
    final = f"loudnorm=I={spec.target_lufs}:TP=-1.5:LRA=11,aresample=48000[aout]"
    graphs: list[str] = []
    mix = ["[voice]"]
    voice = f"[1:a]{fmt},apad,atrim=0:{duration:.3f}"
    if has_music:
        fade = min(2.0, duration / 4)
        music = (
            f"[2:a]{fmt},atrim=0:{duration:.3f},volume={spec.music_volume_db}dB,"
            f"afade=t=in:d=0.5,afade=t=out:st={duration - fade:.3f}:d={fade:.3f}[music]"
        )
        if spec.ducking:
            graphs += [
                f"{voice},asplit=2[voice][key]",
                music,
                "[music][key]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=400"
                "[ducked]",
            ]
            mix.append("[ducked]")
        else:
            graphs += [f"{voice}[voice]", music]
            mix.append("[music]")
    else:
        graphs.append(f"{voice}[voice]")
    first_effect = 3 if has_music else 2
    for number, (start, length) in enumerate(effect_starts):
        trim = f"atrim=0:{length:.3f}," if length else ""
        graphs.append(
            f"[{first_effect + number}:a]{fmt},{trim}volume={spec.effects_volume_db}dB,"
            f"adelay={round(start * 1000)}:all=1[fx{number}]"
        )
        mix.append(f"[fx{number}]")
    if len(mix) == 1:
        return f"{graphs[0].removesuffix('[voice]')},{final}"
    graphs.append(f"{''.join(mix)}amix=inputs={len(mix)}:duration=first:normalize=0,{final}")
    return ";".join(graphs)


class FFmpegEditingProvider(EditingProvider):
    def check_availability(self) -> Availability:
        if not ffmpeg.find_binary("ffmpeg"):
            return Availability(False, "FFmpeg was not found", ffmpeg.INSTALL_HINT)
        return Availability(True, f"FFmpeg at {ffmpeg.find_binary('ffmpeg')}")

    def compose_scene(
        self, source: Path, duration: float, movement: str, spec: RenderSpec, output: Path
    ) -> Path:
        """Fit a still or clip to the frame and exact duration (clips loop if short)."""
        output.parent.mkdir(parents=True, exist_ok=True)
        still = source.suffix.lower() in STILL_SUFFIXES
        if still and spec.motion and movement != "static":
            loop: list[str] = []  # zoompan makes the frames itself
            chain = still_filter(duration, movement, spec)
        else:
            loop = ["-loop", "1"] if still else ["-stream_loop", "-1"]
            size = f"{spec.width}:{spec.height}"
            chain = (
                f"scale={size}:force_original_aspect_ratio=increase,crop={size},"
                f"fps={spec.fps},{_finish(spec)}"
            )
        ffmpeg.run_ffmpeg(
            [*loop, "-i", str(source), "-t", f"{duration:.3f}", "-an", "-vf", chain,
             *video_codec_args(spec, 16), str(output)]
        )  # fmt: skip
        return output

    def assemble_video(
        self, clips: Sequence[Path], timeline: Timeline, spec: RenderSpec, output: Path
    ) -> Path:
        if not timeline.scenes or len(clips) != len(timeline.scenes):
            raise GenerationError("Each scene on the timeline needs one composed clip")
        output.parent.mkdir(parents=True, exist_ok=True)
        graph, label = transition_graph(
            [s.duration for s in timeline.scenes],
            [(s.transition, s.overlap) for s in timeline.scenes],
            spec.fps,
        )
        inputs = [arg for clip in clips for arg in ("-i", str(clip))]
        if spec.logo:
            width = max(16, round(spec.width * spec.logo_scale))
            margin = round(spec.width * 0.03)
            vertical, _, horizontal = spec.logo_position.partition("-")
            x = str(margin) if horizontal == "left" else f"W-w-{margin}"
            y = str(margin) if vertical == "top" else f"H-h-{margin}"
            graph += (
                f";[{len(clips)}:v]scale={width}:-1[logo];"
                f"{label}[logo]overlay={x}:{y},format=yuv420p[branded]"
            )
            inputs += ["-i", str(spec.logo)]
            label = "[branded]"
        ffmpeg.run_ffmpeg(
            [*inputs, "-filter_complex", graph, "-map", label,
             "-t", f"{timeline.duration:.3f}", *video_codec_args(spec, 16), str(output)]
        )  # fmt: skip
        return output

    def add_audio(
        self,
        video: Path,
        narration: Path,
        music: Path | None,
        spec: RenderSpec,
        output: Path,
        effects: Sequence[SoundCue] = (),
    ) -> Path:
        duration = ffmpeg.probe_duration(video)
        inputs = ["-i", str(video), "-i", str(narration)]
        if music:
            inputs += ["-stream_loop", "-1", "-i", str(music)]  # covers short tracks
        for cue in effects:
            inputs += ["-i", str(cue.path)]
        graph = audio_graph(
            duration, music is not None, spec, [(c.start, c.duration) for c in effects]
        )
        ffmpeg.run_ffmpeg(
            [*inputs, "-filter_complex", graph,
             "-map", "0:v", "-map", "[aout]", "-c:v", "copy",
             "-c:a", "aac", "-b:a", "192k", "-t", f"{duration:.3f}", str(output)]
        )  # fmt: skip
        return output

    def add_subtitles(self, video: Path, subtitles: Path, spec: RenderSpec, output: Path) -> Path:
        # Run inside the output folder with a bare filename: Windows paths (drive
        # colons, backslashes) cannot be passed safely inside an FFmpeg filter.
        local = output.parent / "burn.ass"
        shutil.copyfile(subtitles, local)
        ffmpeg.run_ffmpeg(
            ["-i", str(video.resolve()), "-vf", f"ass={local.name}",
             *video_codec_args(spec, 18), "-c:a", "copy", str(output.resolve())],
            cwd=output.parent,
        )  # fmt: skip
        return output

    def export_video(self, video: Path, spec: RenderSpec, output: Path) -> Path:
        output.parent.mkdir(parents=True, exist_ok=True)
        if spec.output_format == "webm":
            codecs = ["-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-row-mt", "1",
                      "-c:a", "libopus", "-b:a", "160k"]  # fmt: skip
        else:
            codecs = ["-c", "copy", "-movflags", "+faststart"]
        ffmpeg.run_ffmpeg(["-i", str(video), *codecs, str(output)])
        return output
