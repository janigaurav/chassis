"""Hardware detection helpers for CPU, memory, disk, and best-effort GPU discovery."""

from __future__ import annotations

import platform
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import psutil


@dataclass
class GpuInfo:
    name: str
    vendor: str
    vram_total_mb: int | None = None
    vram_used_mb: int | None = None
    backend: str | None = None
    device_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_LLAMA_DEVICE_RE = re.compile(r"^\s*([A-Za-z]+\d+):\s*(.+?)\s*(?:\(([^)]+)\))?\s*$")
_MIB_RE = re.compile(r"(\d+)\s*MiB", re.IGNORECASE)


def probe_nvidia_smi() -> list[GpuInfo]:
    """Query NVIDIA GPU info via nvidia-smi when installed (best effort)."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []

    try:
        completed = subprocess.run(
            [
                exe,
                "--query-gpu=name,memory.total,memory.used",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []

    if completed.returncode != 0:
        return []

    gpus: list[GpuInfo] = []
    for line in completed.stdout.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 3 or not parts[0]:
            continue
        try:
            total_mb = int(parts[1])
            used_mb = int(parts[2])
        except ValueError:
            total_mb = None
            used_mb = None
        gpus.append(
            GpuInfo(
                name=parts[0],
                vendor="NVIDIA",
                vram_total_mb=total_mb,
                vram_used_mb=used_mb,
                backend="CUDA/Vulkan",
            )
        )
    return gpus


def parse_llama_devices(output: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Parse `llama-server --list-devices` output into structured device records."""
    devices: list[dict[str, Any]] = []
    backends: list[str] = ["cpu"]

    for line in output.splitlines():
        match = _LLAMA_DEVICE_RE.match(line)
        if not match:
            continue
        device_id = match.group(1)
        name = match.group(2).strip()
        mem_info = match.group(3) or ""
        mib_matches = _MIB_RE.findall(mem_info)
        total_mb = int(mib_matches[0]) if len(mib_matches) >= 1 else None
        free_mb = int(mib_matches[1]) if len(mib_matches) >= 2 else None

        backend_prefix = re.sub(r"\d+$", "", device_id).lower()
        if backend_prefix and backend_prefix not in backends:
            backends.append(backend_prefix)

        devices.append(
            {
                "id": device_id,
                "name": name,
                "backend": backend_prefix,
                "vram_total_mb": total_mb,
                "vram_free_mb": free_mb,
            }
        )

    return devices, backends


def detect_hardware_snapshot(
    models_dir: Path,
    fallback_dir: Path,
    llama_devices_output: str | None = None,
) -> dict[str, Any]:
    """Collect CPU, RAM, disk, and best-effort GPU/backend info."""
    mem = psutil.virtual_memory()
    disk_target = models_dir if models_dir.exists() else fallback_dir
    disk = shutil.disk_usage(disk_target)

    logical_cores = psutil.cpu_count(logical=True) or 1
    physical_cores = psutil.cpu_count(logical=False) or logical_cores
    processor = platform.processor().strip() or platform.machine() or "Unknown CPU"

    nvidia_gpus = [gpu.to_dict() for gpu in probe_nvidia_smi()]
    devices, backends = (
        parse_llama_devices(llama_devices_output)
        if llama_devices_output
        else ([], ["cpu"])
    )

    if platform.system() == "Darwin" and platform.machine() == "arm64":
        if "metal" not in backends:
            backends.append("metal")

    return {
        "os": {
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "architecture": platform.machine(),
        },
        "cpu": {
            "model": processor,
            "physical_cores": physical_cores,
            "logical_cores": logical_cores,
            "usage_percent": psutil.cpu_percent(interval=None),
        },
        "memory": {
            "total_bytes": mem.total,
            "available_bytes": mem.available,
            "used_bytes": mem.used,
            "used_percent": mem.percent,
        },
        "disk": {
            "path": str(models_dir),
            "total_bytes": disk.total,
            "free_bytes": disk.free,
            "used_bytes": disk.used,
        },
        "gpus": nvidia_gpus,
        "devices": devices,
        "available_backends": backends,
        "hardware_detection_note": (
            "Hardware metrics combine OS CPU/RAM/disk, nvidia-smi (if present), "
            "and llama.cpp device discovery."
        ),
    }
