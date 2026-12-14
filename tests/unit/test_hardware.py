from __future__ import annotations

from pathlib import Path

import pytest

from ai_video_studio.utils import hardware
from ai_video_studio.utils.hardware import (
    EXPERIMENTAL,
    IMPRACTICAL,
    SUPPORTED,
    Gpu,
    HardwareInfo,
    recommend,
)


def machine(gpus: list[Gpu], ram: float = 15.8, cuda: bool = False) -> HardwareInfo:
    return HardwareInfo(
        os="Windows 11", cpu="test", cores=12, ram_gb=ram, gpus=gpus,
        cuda_available=cuda, disk_free_gb=200,
    )  # fmt: skip


def levels(info: HardwareInfo) -> dict[str, str]:
    return {r.area: r.level for r in recommend(info)}


def test_desktop_gtx_1650() -> None:
    result = levels(machine([Gpu("NVIDIA GeForce GTX 1650", "nvidia", 4.0)], cuda=True))
    assert result["Video generation"] == EXPERIMENTAL
    assert result["Voice generation"] == SUPPORTED
    assert result["Music generation"] == EXPERIMENTAL
    assert result["Video rendering"] == SUPPORTED


def test_integrated_graphics_laptop() -> None:
    gpu = Gpu("Intel(R) Arc(TM) 130T GPU (8GB)", "intel", 9.0, integrated=True)
    result = levels(machine([gpu]))
    assert result["Video generation"] == IMPRACTICAL  # shared memory is not CUDA VRAM
    assert result["Music generation"] == EXPERIMENTAL


def test_large_gpu() -> None:
    info = machine([Gpu("NVIDIA RTX", "nvidia", 16.0)], ram=64, cuda=True)
    assert levels(info)["Video generation"] == SUPPORTED


@pytest.mark.parametrize(
    ("name", "integrated"),
    [
        ("Intel(R) Arc(TM) 130T GPU (8GB)", True),
        ("Intel(R) Arc(TM) A770 Graphics", False),
        ("Intel(R) UHD Graphics 730", True),
    ],
)
def test_integrated_detection(name: str, integrated: bool) -> None:
    assert hardware._is_integrated(name) is integrated


def test_detection_without_gpu(tmp_path: Path) -> None:
    info = hardware.detect_hardware(tmp_path / "not-created-yet", gpu_probe=lambda: [])
    assert info.cores >= 1 and not info.cuda_available and info.disk_free_gb > 0
    assert recommend(info)
    assert not (tmp_path / "not-created-yet").exists()


def test_missing_tools_do_not_raise() -> None:
    assert hardware._run(["definitely-not-a-real-program"]) is None
