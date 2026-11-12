# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Hardware detection and profile recommendation.

Detection is best-effort and never raises when a tool is missing: a laptop
without NVIDIA drivers is a normal configuration, not an error. The resulting
:class:`HardwareInfo` drives the ``auto`` profile in ``profiles.yaml``.
"""

from __future__ import annotations

import ctypes
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from importlib.resources import files
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

from video_t_research.settings import Profile

PROFILES_RESOURCE = "profiles.yaml"


class ProfileSpec(BaseModel):
    """Resource and model choices for one hardware profile."""

    model_config = ConfigDict(extra="forbid")

    label: str
    context_tokens: int = Field(ge=1024)
    stage_workers: int = Field(ge=1)
    vision_workers: int = Field(ge=1)
    frames_per_minute: float = Field(gt=0)
    max_frames: int = Field(ge=1)
    vision_batch_images: int = Field(ge=1)
    swap_models: bool
    stt_model: str
    vision_model: str
    reasoning_model: str
    embedding_model: str


class GpuThresholds(BaseModel):
    """VRAM thresholds in GiB for nvidia/Apple Silicon."""

    max: float
    pro: float
    standard: float


class RamThresholds(BaseModel):
    """System RAM thresholds in GiB for CPU-only machines."""

    pro: float
    standard: float
    lite: float


class RecommendationConfig(BaseModel):
    """Thresholds used by ``profile: auto``."""

    nvidia_vram_gb: GpuThresholds
    apple_unified_gb: GpuThresholds
    system_ram_gb: RamThresholds


class ProfilesFile(BaseModel):
    """Schema for ``profiles.yaml``."""

    model_config = ConfigDict(extra="forbid")

    schema_version: int
    recommendation: RecommendationConfig
    profiles: dict[Profile, ProfileSpec]


@dataclass(frozen=True)
class HardwareInfo:
    """Detected hardware relevant to local model selection."""

    system: str
    machine: str
    cpu_cores: int
    ram_gb: float
    gpu_names: tuple[str, ...] = ()
    vram_gb: float | None = None
    unified_memory_gb: float | None = None
    apple_silicon: bool = False
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def effective_memory_gb(self) -> float:
        """Memory that bounds the largest model that can be loaded."""
        if self.apple_silicon and self.unified_memory_gb is not None:
            return self.unified_memory_gb
        if self.vram_gb is not None:
            return self.vram_gb
        return self.ram_gb

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the doctor command and API."""
        return {
            "system": self.system,
            "machine": self.machine,
            "cpu_cores": self.cpu_cores,
            "ram_gb": round(self.ram_gb, 1),
            "gpu_names": list(self.gpu_names),
            "vram_gb": round(self.vram_gb, 1) if self.vram_gb is not None else None,
            "unified_memory_gb": (
                round(self.unified_memory_gb, 1) if self.unified_memory_gb is not None else None
            ),
            "apple_silicon": self.apple_silicon,
            "notes": list(self.notes),
        }


@dataclass(frozen=True)
class ResolvedProfile:
    """Result of resolving ``auto`` or a user-selected profile."""

    requested: Profile
    recommended: Profile
    profile: Profile
    spec: ProfileSpec
    reason: str
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def is_auto(self) -> bool:
        """Whether the user asked for auto-detection."""
        return self.requested is Profile.AUTO


@lru_cache(maxsize=1)
def load_profiles() -> ProfilesFile:
    """Load and validate the packaged profile definitions."""
    text = files("video_t_research").joinpath(PROFILES_RESOURCE).read_text(encoding="utf-8")
    loaded = yaml.safe_load(text)
    return ProfilesFile.model_validate(loaded)


def _detect_ram_gb() -> float:
    if sys.platform == "win32":
        return _detect_ram_windows()
    if sys.platform == "darwin":
        value = _run_text(["sysctl", "-n", "hw.memsize"])
        if value and value.isdigit():
            return int(value) / (1024**3)
    try:
        with open("/proc/meminfo", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) / (1024**2)
    except (OSError, ValueError, IndexError):
        pass
    return 0.0


def _detect_ram_windows() -> float:
    class MemoryStatusEx(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    status = MemoryStatusEx()
    status.dwLength = ctypes.sizeof(MemoryStatusEx)
    kernel32 = getattr(ctypes, "windll").kernel32  # noqa: B009 - Windows-only API
    if not kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return 0.0
    return float(status.ullTotalPhys) / (1024**3)


def _run_text(args: list[str], timeout: float = 5.0) -> str | None:
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            check=False,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip()


def _detect_nvidia() -> tuple[tuple[str, ...], float | None, tuple[str, ...]]:
    executable = shutil.which("nvidia-smi")
    if executable:
        output = _run_text(
            [
                executable,
                "--query-gpu=name,memory.total",
                "--format=csv,noheader,nounits",
            ]
        )
        if output:
            names: list[str] = []
            memory_values: list[float] = []
            for line in output.splitlines():
                parts = [part.strip() for part in line.rsplit(",", 1)]
                if len(parts) != 2:
                    continue
                names.append(parts[0])
                try:
                    memory_values.append(float(parts[1]) / 1024.0)
                except ValueError:
                    continue
            if memory_values:
                return tuple(names), max(memory_values), ()
    return _detect_nvidia_pynvml()


def _detect_nvidia_pynvml() -> tuple[tuple[str, ...], float | None, tuple[str, ...]]:
    try:
        import pynvml
    except ImportError:
        return (), None, ("nvidia-smi not found; install NVIDIA drivers for GPU detection.",)

    try:
        pynvml.nvmlInit()
        count = pynvml.nvmlDeviceGetCount()
        names = []
        memory_values = []
        for index in range(count):
            handle = pynvml.nvmlDeviceGetHandleByIndex(index)
            names.append(pynvml.nvmlDeviceGetName(handle))
            memory = pynvml.nvmlDeviceGetMemoryInfo(handle)
            memory_values.append(float(memory.total) / (1024**3))
        pynvml.nvmlShutdown()
    except Exception:
        return (), None, ("NVIDIA GPU detection failed; continuing with CPU/RAM.",)
    if not memory_values:
        return (), None, ()
    return tuple(names), max(memory_values), ()


def detect_hardware() -> HardwareInfo:
    """Detect CPU, RAM, GPU, and Apple Silicon unified memory."""
    system = platform.system() or "unknown"
    machine = platform.machine() or "unknown"
    cpu_cores = os.cpu_count() or 1
    ram_gb = _detect_ram_gb()

    apple_silicon = system == "Darwin" and machine.lower() in {"arm64", "aarch64"}
    notes: list[str] = []
    gpu_names: tuple[str, ...] = ()
    vram_gb: float | None = None
    unified_memory_gb: float | None = None

    if apple_silicon:
        unified_memory_gb = ram_gb
        gpu_names = ("Apple Silicon (unified memory)",)
        notes.append("Apple Silicon uses unified memory shared by CPU and GPU.")
    else:
        gpu_names, vram_gb, gpu_notes = _detect_nvidia()
        notes.extend(gpu_notes)

    if ram_gb <= 0:
        notes.append("Could not determine installed RAM; profile detection may be conservative.")

    return HardwareInfo(
        system=system,
        machine=machine,
        cpu_cores=cpu_cores,
        ram_gb=ram_gb,
        gpu_names=gpu_names,
        vram_gb=vram_gb,
        unified_memory_gb=unified_memory_gb,
        apple_silicon=apple_silicon,
        notes=tuple(notes),
    )


def recommend_profile(
    hardware: HardwareInfo, config: RecommendationConfig | None = None
) -> Profile:
    """Map hardware to the smallest profile that comfortably fits it."""
    thresholds = config or load_profiles().recommendation

    if hardware.apple_silicon:
        return _threshold_profile(
            hardware.unified_memory_gb or hardware.ram_gb,
            thresholds.apple_unified_gb,
        )

    if hardware.vram_gb is not None:
        return _threshold_profile(hardware.vram_gb, thresholds.nvidia_vram_gb)

    ram = hardware.ram_gb
    if ram >= thresholds.system_ram_gb.pro:
        return Profile.PRO
    if ram >= thresholds.system_ram_gb.standard:
        return Profile.STANDARD
    return Profile.LITE


def _threshold_profile(memory_gb: float, thresholds: GpuThresholds) -> Profile:
    if memory_gb >= thresholds.max:
        return Profile.MAX
    if memory_gb >= thresholds.pro:
        return Profile.PRO
    if memory_gb >= thresholds.standard:
        return Profile.STANDARD
    return Profile.LITE


def resolve_profile(
    requested: Profile | str,
    hardware: HardwareInfo | None = None,
    profiles: ProfilesFile | None = None,
) -> ResolvedProfile:
    """Resolve ``auto`` or validate an explicitly requested profile."""
    package = profiles or load_profiles()
    hardware_info = hardware or detect_hardware()
    requested_profile = Profile(requested)
    recommended = recommend_profile(hardware_info, package.recommendation)

    if requested_profile is Profile.AUTO:
        chosen = recommended
        reason = (
            f"Auto selected {chosen.value} for "
            f"{hardware_info.effective_memory_gb:.0f} GB of usable memory."
        )
        return ResolvedProfile(
            requested=requested_profile,
            recommended=recommended,
            profile=chosen,
            spec=package.profiles[chosen],
            reason=reason,
        )

    warnings: list[str] = []
    order = [Profile.LITE, Profile.STANDARD, Profile.PRO, Profile.MAX]
    if order.index(requested_profile) > order.index(recommended):
        warnings.append(
            f"{requested_profile.value} exceeds the recommended "
            f"{recommended.value} profile for this machine; expect slower runs or memory pressure."
        )
    reason = f"Using the user-selected {requested_profile.value} profile."
    return ResolvedProfile(
        requested=requested_profile,
        recommended=recommended,
        profile=requested_profile,
        spec=package.profiles[requested_profile],
        reason=reason,
        warnings=tuple(warnings),
    )
