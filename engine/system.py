"""System capabilities and dependency discovery."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class SystemCapabilities:
    cpu_count: int
    memory_bytes: int
    gpu_detected: bool
    gpu_name: str
    blender: str
    blender_version: str
    ffmpeg: str
    ffmpeg_version: str
    hevc_encoders: list[str]
    disk_free_bytes: int

    def as_dict(self) -> dict:
        return asdict(self)


def _run_version(executable: str, args: list[str]) -> str:
    if not executable:
        return ""
    try:
        proc = subprocess.run([executable, *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", errors="replace", timeout=15)
        return (proc.stdout or "").strip().splitlines()[0][:200] if proc.stdout else ""
    except Exception:
        return ""


def find_blender() -> str:
    override = os.environ.get("SOVEREIGN_STUDIO_BLENDER")
    if override and os.path.isfile(override):
        return override
    found = shutil.which("blender")
    if found:
        return found
    roots = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")]
    for root in roots:
        if not root:
            continue
        base = os.path.join(root, "Blender Foundation")
        if os.path.isdir(base):
            candidates = []
            for name in os.listdir(base):
                exe = os.path.join(base, name, "blender.exe")
                if os.path.isfile(exe):
                    candidates.append(exe)
            if candidates:
                return sorted(candidates)[-1]
    return ""


def find_ffmpeg() -> str:
    override = os.environ.get("SOVEREIGN_STUDIO_FFMPEG")
    if override and os.path.isfile(override):
        return override
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        bundled = imageio_ffmpeg.get_ffmpeg_exe()
        if bundled and os.path.isfile(bundled):
            return bundled
    except Exception:
        pass
    return ""


def detect_gpu() -> tuple[bool, str]:
    # GPU-backed Blender devices are discovered by Blender itself. This
    # endpoint must not block on host-specific WMIC/PowerShell probes.
    return False, ""


def detect_capabilities(base_path: str) -> SystemCapabilities:
    cpu_count = os.cpu_count() or 1
    memory_bytes = 0
    try:
        import psutil

        memory_bytes = psutil.virtual_memory().total
    except Exception:
        if os.name == "nt":
            try:
                import ctypes
                class MemoryStatus(ctypes.Structure):
                    _fields_ = [("length", ctypes.c_ulong), ("memory_load", ctypes.c_ulong),
                                ("total_phys", ctypes.c_ulonglong), ("avail_phys", ctypes.c_ulonglong),
                                ("total_page", ctypes.c_ulonglong), ("avail_page", ctypes.c_ulonglong),
                                ("total_virtual", ctypes.c_ulonglong), ("avail_virtual", ctypes.c_ulonglong),
                                ("avail_extended_virtual", ctypes.c_ulonglong)]
                status = MemoryStatus()
                status.length = ctypes.sizeof(status)
                ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
                memory_bytes = int(status.total_phys)
            except Exception:
                pass
    gpu_detected, gpu_name = detect_gpu()
    blender = find_blender()
    ffmpeg = find_ffmpeg()
    hevc_encoders = []
    if ffmpeg:
        proc = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
        for line in (proc.stdout or "").splitlines():
            if "hevc" in line.lower() or "265" in line.lower():
                hevc_encoders.append(line.strip())
    disk_free_bytes = 0
    try:
        disk_free_bytes = shutil.disk_usage(base_path).free
    except Exception:
        pass
    return SystemCapabilities(
        cpu_count=cpu_count,
        memory_bytes=memory_bytes,
        gpu_detected=gpu_detected,
        gpu_name=gpu_name,
        blender=blender,
        blender_version=_run_version(blender, ["--version"]) if blender else "",
        ffmpeg=ffmpeg,
        ffmpeg_version=_run_version(ffmpeg, ["-version"]) if ffmpeg else "",
        hevc_encoders=hevc_encoders,
        disk_free_bytes=disk_free_bytes,
    )
