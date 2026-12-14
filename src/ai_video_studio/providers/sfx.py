"""Sound effects: synthesised in code, taken from your asset library, or none."""

from __future__ import annotations

import math
import random
import shutil
from array import array
from pathlib import Path

from ai_video_studio.assets import AssetLibrary
from ai_video_studio.core.errors import MissingInputError
from ai_video_studio.providers.base import Availability, GenerationResult, SfxProvider
from ai_video_studio.utils.media import SAMPLE_RATE, write_wav


def _envelope(t: float, length: float, attack: float) -> float:
    return min(1.0, t / attack) * max(0.0, 1.0 - t / length) ** 2


def synthesise(name: str) -> array[int]:
    """whoosh, click, chime or boom. Deterministic, so reruns are identical."""
    lengths = {"whoosh": 0.45, "click": 0.08, "chime": 0.9, "boom": 1.1}
    if name not in lengths:
        raise MissingInputError(
            f"No synthesised effect called '{name}'",
            f"Synth effects: {', '.join(lengths)}. Or use the 'library' sfx provider.",
        )
    length = lengths[name]
    noise = random.Random(name)
    smoothed = 0.0
    samples = array("h")
    for i in range(int(length * SAMPLE_RATE)):
        t = i / SAMPLE_RATE
        if name == "whoosh":
            # Low-passed noise whose brightness rises, then fades.
            alpha = 0.02 + 0.25 * t / length
            smoothed += alpha * (noise.uniform(-1, 1) - smoothed)
            value = smoothed * 2.2 * math.sin(math.pi * t / length) ** 2
        elif name == "click":
            value = math.sin(2 * math.pi * 1800 * t) * _envelope(t, length, 0.002)
        elif name == "chime":
            value = (
                sum(math.sin(2 * math.pi * f * t) for f in (880, 1320, 1760))
                / 3
                * _envelope(t, length, 0.01)
            )
        else:
            value = math.sin(2 * math.pi * (70 - 25 * t) * t) * _envelope(t, length, 0.01)
        samples.append(int(max(-1.0, min(1.0, value)) * 0.7 * 32767))
    return samples


class SynthSfxProvider(SfxProvider):
    limitations = "four basic effects: whoosh, click, chime, boom"

    def check_availability(self) -> Availability:
        return Availability(True, "simple effects synthesised in code")

    def generate_effect(self, name: str, output_stem: Path) -> GenerationResult:
        path = output_stem.with_suffix(".wav")
        write_wav(path, synthesise(name))
        return GenerationResult(path, self.name)


class LibrarySfxProvider(SfxProvider):
    def check_availability(self) -> Availability:
        return Availability(True, "uses 'sfx' assets from your library, by name")

    def generate_effect(self, name: str, output_stem: Path) -> GenerationResult:
        # "directory" is filled in by the pipeline from settings.assets_dir.
        library = AssetLibrary(Path(self.options.get("directory", "assets/library")))
        source = library.path(f"asset:{name.removeprefix('asset:')}")
        target = output_stem.with_suffix(source.suffix)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        return GenerationResult(target, self.name)


class NoSfxProvider(SfxProvider):
    def check_availability(self) -> Availability:
        return Availability(True, "the video gets no sound effects")

    def generate_effect(self, name: str, output_stem: Path) -> None:
        return None


class MockSfxProvider(SfxProvider):
    is_mock = True

    def check_availability(self) -> Availability:
        return Availability(True, "mock: a beep for every effect")

    def generate_effect(self, name: str, output_stem: Path) -> GenerationResult:
        path = output_stem.with_suffix(".wav")
        write_wav(path, synthesise("click"))
        return GenerationResult(path, self.name, is_mock=True)
