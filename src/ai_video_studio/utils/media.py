"""Stdlib media writers: PCM WAV, and PNG stills for mock providers."""

from __future__ import annotations

import math
import struct
import wave
import zlib
from array import array
from collections.abc import Sequence
from pathlib import Path

from ai_video_studio.core.errors import GenerationError

SAMPLE_RATE = 24000

_GLYPHS = {
    "M": ("10001", "11011", "10101", "10101", "10001", "10001", "10001"),
    "O": ("01110", "10001", "10001", "10001", "10001", "10001", "01110"),
    "C": ("01110", "10001", "10000", "10000", "10000", "10001", "01110"),
    "K": ("10001", "10010", "10100", "11000", "10100", "10010", "10001"),
}


def write_wav(path: Path, samples: array[int], rate: int = SAMPLE_RATE) -> None:
    """Write mono 16-bit PCM."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(samples.tobytes())


def wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as handle:
        return handle.getnframes() / float(handle.getframerate())


def tone(
    duration: float,
    frequencies: Sequence[float],
    amplitude: float = 0.2,
    rate: int = SAMPLE_RATE,
    pulse_hz: float = 0.0,
) -> array[int]:
    total = max(1, int(duration * rate))
    # Build one second and repeat it: fast, and seamless for integer frequencies.
    block = array("h")
    for i in range(min(total, rate)):
        t = i / rate
        value = sum(math.sin(2 * math.pi * f * t) for f in frequencies) / len(frequencies)
        if pulse_hz:
            value *= max(0.0, math.sin(2 * math.pi * pulse_hz * t))
        block.append(int(value * amplitude * 32767))
    result = block * (total // len(block) + 1)
    del result[total:]
    return result


def concat_wavs_on_timeline(
    clips: Sequence[tuple[Path, float]], total_duration: float, output: Path
) -> None:
    """Place mono 16-bit WAV clips at their start times on a silent track."""
    if not clips:
        raise ValueError("No clips to place on the timeline")
    with wave.open(str(clips[0][0]), "rb") as first:
        rate = first.getframerate()
    track = array("h", bytes(int(total_duration * rate) * 2))
    for path, start in clips:
        with wave.open(str(path), "rb") as handle:
            if (handle.getframerate(), handle.getnchannels(), handle.getsampwidth()) != (
                rate,
                1,
                2,
            ):
                raise ValueError(f"{path.name}: expected mono 16-bit WAV at {rate} Hz")
            data = array("h", handle.readframes(handle.getnframes()))
        offset = int(start * rate)
        end = min(len(track), offset + len(data))
        track[offset:end] = data[: max(0, end - offset)]
    write_wav(output, track, rate)


def _chunk(kind: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(kind + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)


def write_mock_png(path: Path, width: int, height: int, variant: int) -> None:
    """A striped placeholder that says MOCK, so it cannot be mistaken for AI output."""
    hue = (40 + variant * 47) % 160
    dark = bytes((30 + hue // 2, 40, 90 + hue // 2))
    light = bytes((60 + hue // 2, 70, 130 + hue // 2))
    band = 40
    period = dark * band + light * band
    repeated = period * (width // (band * 2) + 3)
    rows = [bytearray(repeated[(y % (band * 2)) * 3 :][: width * 3]) for y in range(height)]

    word = "MOCK"
    scale = max(1, width // (len(word) * 6 + 4))
    left = (width - (len(word) * 6 - 1) * scale) // 2
    top = (height - 7 * scale) // 2
    for index, letter in enumerate(word):
        for gy, bits in enumerate(_GLYPHS[letter]):
            for gx, bit in enumerate(bits):
                if bit != "1":
                    continue
                x = left + (index * 6 + gx) * scale
                for y in range(max(0, top + gy * scale), min(height, top + (gy + 1) * scale)):
                    rows[y][x * 3 : (x + scale) * 3] = b"\xff" * (scale * 3)

    raw = b"".join(b"\x00" + bytes(row[: width * 3]) for row in rows)
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(raw, 6))
        + _chunk(b"IEND", b"")
    )


def verify_media(path: Path) -> None:
    """Reject missing, empty or obviously broken files right after generation."""
    if not path.is_file() or path.stat().st_size == 0:
        raise GenerationError(f"No usable file was written: {path.name}")
    suffix = path.suffix.lower()
    with path.open("rb") as handle:
        head = handle.read(12)
    signatures = {".png": b"\x89PNG", ".jpg": b"\xff\xd8", ".jpeg": b"\xff\xd8", ".wav": b"RIFF"}
    expected = signatures.get(suffix)
    if expected and not head.startswith(expected):
        raise GenerationError(f"{path.name} is not a valid {suffix[1:]} file")


def write_solid_png(path: Path, width: int, height: int, colour: tuple[int, int, int]) -> None:
    """A plain background for title cards."""
    row = b"\x00" + bytes(colour) * width
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(row * height, 6))
        + _chunk(b"IEND", b"")
    )
