"""Hardware detection and per-task recommendations. Never raises on unknown hardware."""

from __future__ import annotations

import ctypes
import importlib.util
import os
import platform
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

SUPPORTED = "supported"
EXPERIMENTAL = "experimental"
IMPRACTICAL = "impractical"

_GB = 1024**3


@dataclass
class Gpu:
    name: str
    vendor: str
    vram_gb: float | None
    integrated: bool = False


@dataclass
class HardwareInfo:
    os: str
    cpu: str
    cores: int
    ram_gb: float | None
    gpus: list[Gpu] = field(default_factory=list)
    cuda_available: bool = False
    cuda_detail: str = "no NVIDIA driver detected"
    disk_free_gb: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def nvidia_vram_gb(self) -> float:
        return max((g.vram_gb or 0.0 for g in self.gpus if g.vendor == "nvidia"), default=0.0)


@dataclass
class Recommendation:
    area: str
    level: str
    detail: str


def _run(command: list[str]) -> str | None:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=15, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def _vendor(name: str) -> str:
    lowered = name.lower()
    for vendor, markers in {
        "nvidia": ("nvidia", "geforce", "quadro", "rtx", "gtx"),
        "amd": ("amd", "radeon"),
        "intel": ("intel",),
        "apple": ("apple",),
    }.items():
        if any(marker in lowered for marker in markers):
            return vendor
    return "unknown"


def _is_integrated(name: str) -> bool:
    lowered = name.lower()
    if "intel" in lowered:
        # Discrete Arc cards are named like "Arc A770" / "Arc B580"; iGPUs like "Arc 130T".
        return not any(f"arc(tm) {p}" in lowered or f"arc {p}" in lowered for p in ("a", "b"))
    return "radeon(tm) graphics" in lowered or "apple" in lowered


def _windows_cpu() -> str:
    import winreg

    key = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:  # type: ignore[attr-defined,unused-ignore]
        return str(winreg.QueryValueEx(handle, "ProcessorNameString")[0]).strip()  # type: ignore[attr-defined,unused-ignore]


def detect_cpu() -> str:
    try:
        if sys.platform == "win32":
            return _windows_cpu()
        cpuinfo = Path("/proc/cpuinfo")
        if cpuinfo.exists():
            for line in cpuinfo.read_text().splitlines():
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
        if sys.platform == "darwin":
            out = _run(["sysctl", "-n", "machdep.cpu.brand_string"])
            if out:
                return out.strip()
    except OSError:
        pass
    return platform.processor() or "unknown"


def detect_ram_gb() -> float | None:
    if sys.platform == "win32":

        class MemoryStatus(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
                (name, ctypes.c_ulonglong)
                for name in (
                    "ullTotalPhys",
                    "ullAvailPhys",
                    "ullTotalPageFile",
                    "ullAvailPageFile",
                    "ullTotalVirtual",
                    "ullAvailVirtual",
                    "ullAvailExtendedVirtual",
                )
            ]

        status = MemoryStatus()
        status.dwLength = ctypes.sizeof(MemoryStatus)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):  # type: ignore[attr-defined,unused-ignore]
            return round(float(status.ullTotalPhys) / _GB, 1)
        return None
    try:
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / _GB, 1)  # type: ignore[attr-defined,unused-ignore]
    except (AttributeError, OSError, ValueError):
        return None


def _nvidia_gpus() -> list[Gpu]:
    out = _run(
        ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"]
    )  # fmt: skip
    gpus = []
    for line in (out or "").splitlines():
        name, _, memory = line.rpartition(",")
        if name and memory.strip().isdigit():
            gpus.append(Gpu(name.strip(), "nvidia", round(int(memory) / 1024, 1)))
    return gpus


def _windows_gpus() -> list[Gpu]:
    """Read adapters from the registry (WMI caps AdapterRAM at 4 GB)."""
    import winreg

    base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    gpus: list[Gpu] = []
    for index in range(16):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{base}\\{index:04d}") as key:  # type: ignore[attr-defined,unused-ignore]
                name = str(winreg.QueryValueEx(key, "DriverDesc")[0])  # type: ignore[attr-defined,unused-ignore]
                try:
                    raw = winreg.QueryValueEx(key, "HardwareInformation.qwMemorySize")[0]  # type: ignore[attr-defined,unused-ignore]
                    vram: float | None = round(int(raw) / _GB, 1)
                except (OSError, ValueError, TypeError):
                    vram = None
        except OSError:
            continue
        vendor = _vendor(name)
        if vendor != "unknown":
            gpus.append(Gpu(name, vendor, vram, _is_integrated(name)))
    return gpus


def detect_gpus() -> list[Gpu]:
    nvidia = _nvidia_gpus()
    others: list[Gpu] = []
    if sys.platform == "win32":
        try:
            others = _windows_gpus()
        except OSError:
            others = []
    elif shutil.which("lspci"):
        for line in (_run(["lspci"]) or "").splitlines():
            if "VGA" in line or "3D controller" in line:
                name = line.split(":", 2)[-1].strip()
                others.append(Gpu(name, _vendor(name), None, _is_integrated(name)))
    if nvidia:
        others = [g for g in others if g.vendor != "nvidia"]
    return nvidia + others


def detect_cuda(gpus: list[Gpu]) -> tuple[bool, str]:
    if not any(g.vendor == "nvidia" for g in gpus):
        return False, "no NVIDIA GPU detected"
    if importlib.util.find_spec("torch") is not None:
        try:
            import torch

            if torch.cuda.is_available():
                return True, f"PyTorch CUDA {torch.version.cuda}"
            return False, "PyTorch is installed here but reports no CUDA"
        except (ImportError, OSError) as exc:
            return False, f"PyTorch failed to import: {exc}"
    if _run(["nvidia-smi"]) is not None:
        return True, "NVIDIA driver present (PyTorch not installed in this environment)"
    return False, "NVIDIA GPU found but nvidia-smi does not work"


def detect_hardware(path: Path, gpu_probe: Callable[[], list[Gpu]] = detect_gpus) -> HardwareInfo:
    gpus = gpu_probe()
    cuda, detail = detect_cuda(gpus)
    existing = path.resolve()
    while not existing.exists():
        existing = existing.parent
    return HardwareInfo(
        os=f"{platform.system()} {platform.release()}",
        cpu=detect_cpu(),
        cores=os.cpu_count() or 1,
        ram_gb=detect_ram_gb(),
        gpus=gpus,
        cuda_available=cuda,
        cuda_detail=detail,
        disk_free_gb=round(shutil.disk_usage(existing).free / _GB, 1),
    )


def recommend(info: HardwareInfo) -> list[Recommendation]:
    """Rule-of-thumb guidance from published requirements, not from benchmarks."""
    vram = info.nvidia_vram_gb if info.cuda_available else 0.0
    ram = info.ram_gb or 0.0
    results: list[Recommendation] = []

    def add(area: str, level: str, detail: str) -> None:
        results.append(Recommendation(area, level, detail))

    if vram >= 8:
        add("Local AI inference", SUPPORTED, f"NVIDIA GPU with {vram:g} GB VRAM.")
    elif vram >= 3.5:
        add(
            "Local AI inference",
            EXPERIMENTAL,
            f"{vram:g} GB VRAM: only small or quantised models; expect offloading to RAM.",
        )
    else:
        add("Local AI inference", EXPERIMENTAL, "No usable CUDA GPU: small models on CPU only.")

    if vram >= 12 and ram >= 32:
        add("Video generation", SUPPORTED, "Wan 2.2 5B; 14B with offloading or quantisation.")
    elif vram >= 7.5:
        add("Video generation", SUPPORTED, "Wan 2.2 TI2V 5B with ComfyUI native offloading.")
    elif vram >= 3.5:
        add(
            "Video generation",
            EXPERIMENTAL,
            "Wan 2.2 only as a quantised (GGUF) 5B at low resolution with --lowvram. Expect many "
            "minutes per clip and possible out-of-memory errors. Prefer scene_media=image or the "
            "'library' video provider.",
        )
    else:
        add(
            "Video generation",
            IMPRACTICAL,
            "No CUDA GPU with enough VRAM for Wan 2.2. Use the 'library' video provider or "
            "generate on another machine.",
        )

    if ram >= 8:
        add("Voice generation", SUPPORTED, "Kokoro (82M parameters) runs on CPU.")
    else:
        add("Voice generation", EXPERIMENTAL, "Kokoro should run on CPU; RAM is limited.")

    if vram >= 8:
        add("Music generation", SUPPORTED, "ACE-Step 1.5 on GPU.")
    elif vram >= 3.5:
        add(
            "Music generation",
            EXPERIMENTAL,
            "ACE-Step 1.5 lists 4 GB as the minimum (DiT-only, CPU offload, INT8).",
        )
    elif ram >= 15:  # a "16 GB" machine reports about 15.4
        add(
            "Music generation",
            EXPERIMENTAL,
            "ACE-Step on CPU or integrated graphics is slow; the 'library' music provider "
            "avoids it.",
        )
    else:
        add("Music generation", IMPRACTICAL, "Use the 'library' or 'none' music provider.")

    if info.cores >= 4:
        encoder = ""
        if any(g.vendor == "nvidia" for g in info.gpus):
            encoder = " Optional hardware encoder: h264_nvenc."
        elif any(g.vendor == "intel" for g in info.gpus):
            encoder = " Optional hardware encoder: h264_qsv."
        add("Video rendering", SUPPORTED, "FFmpeg x264 at 720p/1080p." + encoder)
    else:
        add("Video rendering", EXPERIMENTAL, "Few CPU cores: render at 720p.")

    if info.disk_free_gb < 50:
        add(
            "Disk space",
            EXPERIMENTAL,
            f"{info.disk_free_gb:g} GB free; video models need tens of GB.",
        )
    else:
        add("Disk space", SUPPORTED, f"{info.disk_free_gb:g} GB free.")
    return results


def profile_name(info: HardwareInfo) -> str:
    """Which catalog hardware profile fits this machine."""
    vram = info.nvidia_vram_gb
    if vram >= 12:
        return "high-gpu"
    if vram >= 8:
        return "mid-gpu"
    return "low-vram" if vram > 0 else "cpu-only"
