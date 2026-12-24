"""Export constraints and bitrate calculations for Sovereign Studio."""

from __future__ import annotations

import math
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class ExportPlan:
    duration_seconds: float
    target_size_mb: int
    audio_kbps: int
    container_kbps: int
    video_kbps: int
    fps: int
    width: int
    height: int

    def as_dict(self) -> dict:
        return asdict(self)


def calculate_export_plan(
    duration_seconds: float,
    width: int = 1920,
    height: int = 1080,
    fps: int = 24,
    target_size_mb: int = 300,
    audio_kbps: int = 128,
) -> ExportPlan:
    duration = max(1.0, float(duration_seconds))
    target_mb = max(1, min(int(target_size_mb), 300))
    target_bits = target_mb * 8 * 1024 * 1024
    container_kbps = 96
    container_bits = container_kbps * 1000 * duration
    video_kbps = max(128, int((target_bits - audio_kbps * 1000 * duration - container_bits) / 1000 / duration))
    return ExportPlan(
        duration_seconds=round(duration, 2),
        target_size_mb=target_mb,
        audio_kbps=audio_kbps,
        container_kbps=container_kbps,
        video_kbps=video_kbps,
        fps=fps,
        width=width,
        height=height,
    )


def verify_export(path: str | Path, target_size_mb: int = 300) -> dict:
    file_path = Path(path)
    exists = file_path.is_file()
    size_bytes = file_path.stat().st_size if exists else 0
    size_mb = size_bytes / (1024 * 1024)
    return {
        "exists": exists,
        "size_bytes": size_bytes,
        "size_mb": round(size_mb, 3),
        "target_size_mb": target_size_mb,
        "within_limit": exists and size_bytes <= target_size_mb * 1024 * 1024,
    }


def probe_duration(ffmpeg: str, video_path: str) -> Optional[float]:
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", video_path],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    import re

    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr or "")
    if not match:
        return None
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
