"""Assemble the final video with FFmpeg."""

from __future__ import annotations

import math
import shutil
from pathlib import Path

from ai_video_studio.core.errors import GenerationError
from ai_video_studio.models import RenderSpec, Timeline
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


def still_filter(duration: float, spec: RenderSpec) -> str:
    """Slow zoom towards the centre of a single picture (8% over the scene)."""
    frames = math.ceil(duration * spec.fps)
    # zoompan moves in whole pixels, so work at double size to avoid jitter.
    large = f"{spec.width * 2}:{spec.height * 2}"
    return (
        f"scale={large}:force_original_aspect_ratio=increase,crop={large},"
        f"zoompan=z='1+0.08*on/{frames}':d={frames}:s={spec.width}x{spec.height}:fps={spec.fps}"
        ":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)',"
        "scale=out_range=tv,setsar=1,settb=AVTB,format=yuv420p"
    )


def transition_graph(durations: list[float], spec: RenderSpec) -> tuple[str, str]:
    """Filter graph joining inputs 0..n-1. `durations` are the scene durations.

    Each clip except the last is `overlap` seconds longer than its scene, so a
    transition starts exactly where the next scene starts.
    """
    count = len(durations)
    if count == 1:
        return "[0:v]null[vout]", "[vout]"
    if spec.overlap == 0:
        inputs = "".join(f"[{i}:v]" for i in range(count))
        return f"{inputs}concat=n={count}:v=1:a=0[vout]", "[vout]"
    parts = []
    previous = "[0:v]"
    offset = 0.0
    for index in range(1, count):
        offset += durations[index - 1]
        label = "[vout]" if index == count - 1 else f"[x{index}]"
        parts.append(
            f"{previous}[{index}:v]xfade=transition={spec.transition}"
            f":duration={spec.overlap:.3f}:offset={offset:.3f}{label}"
        )
        previous = label
    return ";".join(parts), "[vout]"


def audio_graph(duration: float, has_music: bool, spec: RenderSpec) -> str:
    """Inputs: 1 = narration, 2 = music. Output label: [aout]."""
    fmt = "aformat=sample_rates=48000:channel_layouts=stereo"
    final = f"loudnorm=I={spec.target_lufs}:TP=-1.5:LRA=11,aresample=48000[aout]"
    if not has_music:
        return f"[1:a]{fmt},apad,atrim=0:{duration:.3f},{final}"
    fade = min(2.0, duration / 4)
    music = (
        f"[2:a]{fmt},atrim=0:{duration:.3f},volume={spec.music_volume_db}dB,"
        f"afade=t=in:d=0.5,afade=t=out:st={duration - fade:.3f}:d={fade:.3f}[music]"
    )
    voice = f"[1:a]{fmt},apad,atrim=0:{duration:.3f}"
    if spec.ducking:
        return (
            f"{voice},asplit=2[voice][key];{music};"
            "[music][key]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=400[ducked];"
            f"[voice][ducked]amix=inputs=2:duration=first:normalize=0,{final}"
        )
    return f"{voice}[voice];{music};[voice][music]amix=inputs=2:duration=first:normalize=0,{final}"


class FFmpegEditingProvider(EditingProvider):
    def check_availability(self) -> Availability:
        if not ffmpeg.find_binary("ffmpeg"):
            return Availability(False, "FFmpeg was not found", ffmpeg.INSTALL_HINT)
        return Availability(True, f"FFmpeg at {ffmpeg.find_binary('ffmpeg')}")

    def normalise_clip(self, source: Path, duration: float, spec: RenderSpec, output: Path) -> Path:
        """Fit a still or clip to the frame size and exact duration (loops if short)."""
        still = source.suffix.lower() in STILL_SUFFIXES
        loop = ["-loop", "1"] if still else ["-stream_loop", "-1"]
        size = f"{spec.width}:{spec.height}"
        chain = (
            f"scale={size}:force_original_aspect_ratio=increase,crop={size},"
            f"scale=out_range=tv,setsar=1,fps={spec.fps},settb=AVTB,format=yuv420p"
        )
        if still and spec.still_zoom:
            loop, chain = [], still_filter(duration, spec)  # zoompan makes the frames itself
        ffmpeg.run_ffmpeg(
            [*loop, "-i", str(source), "-t", f"{duration:.3f}", "-an", "-vf", chain,
             *video_codec_args(spec, 16), str(output)]
        )  # fmt: skip
        return output

    def assemble_video(self, timeline: Timeline, spec: RenderSpec, output: Path) -> Path:
        if not timeline.scenes:
            raise GenerationError("The timeline has no scenes")
        output.parent.mkdir(parents=True, exist_ok=True)
        for old in output.parent.glob("clip_*.mp4"):
            old.unlink()
        clips = []
        for index, scene in enumerate(timeline.scenes):
            if scene.visual is None or not scene.visual.is_file():
                raise GenerationError(f"{scene.scene_id} has no visual file")
            tail = spec.overlap if index < len(timeline.scenes) - 1 else 0.0
            clips.append(
                self.normalise_clip(
                    scene.visual,
                    scene.duration + tail,
                    spec,
                    output.parent / f"clip_{index:03d}.mp4",
                )
            )
        graph, label = transition_graph([s.duration for s in timeline.scenes], spec)
        inputs = [arg for clip in clips for arg in ("-i", str(clip))]
        ffmpeg.run_ffmpeg(
            [*inputs, "-filter_complex", graph, "-map", label,
             "-t", f"{timeline.duration:.3f}", *video_codec_args(spec, 16), str(output)]
        )  # fmt: skip
        return output

    def add_audio(
        self, video: Path, narration: Path, music: Path | None, spec: RenderSpec, output: Path
    ) -> Path:
        duration = ffmpeg.probe_duration(video)
        inputs = ["-i", str(video), "-i", str(narration)]
        if music:
            inputs += ["-stream_loop", "-1", "-i", str(music)]  # covers short tracks
        ffmpeg.run_ffmpeg(
            [*inputs, "-filter_complex", audio_graph(duration, music is not None, spec),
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
        ffmpeg.run_ffmpeg(["-i", str(video), "-c", "copy", "-movflags", "+faststart", str(output)])
        return output
