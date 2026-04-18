"""
PrusaSlicer headless slicer adapter.
Uses the PrusaSlicer CLI: prusa-slicer --export-gcode --load <profile.ini>
"""

from __future__ import annotations

import asyncio
import re
import shutil
import tempfile
from pathlib import Path

from .base import BaseSlicerAdapter, PrinterProfile, SliceResult

_DEFAULT_BIN = "prusa-slicer"

# Quality preset → layer height modifier key in PrusaSlicer CLI
_QUALITY_MAP = {
    "draft": "--layer-height=0.3",
    "quality": "--layer-height=0.2",
    "fine": "--layer-height=0.1",
}


class PrusaSlicerAdapter(BaseSlicerAdapter):
    slicer_name = "prusa"

    def __init__(self, binary: str | None = None) -> None:
        import os
        self.binary = binary or os.getenv("PRUSA_SLICER_BIN", _DEFAULT_BIN)

    def is_available(self) -> bool:
        return shutil.which(self.binary) is not None

    async def slice(
        self,
        mesh_path: Path,
        profile: PrinterProfile,
        quality: str = "quality",
        output_dir: Path | None = None,
        timeout: float = 300.0,
    ) -> SliceResult:
        work_dir = Path(tempfile.mkdtemp()) if output_dir is None else output_dir
        work_dir.mkdir(parents=True, exist_ok=True)

        gcode_path = work_dir / (mesh_path.stem + ".gcode")
        layer_flag = _QUALITY_MAP.get(quality, "--layer-height=0.2")

        cmd = [
            self.binary,
            "--export-gcode",
            "--output", str(gcode_path),
            layer_flag,
        ]

        # Load profile ini if it exists
        if profile.profile_file.exists():
            cmd += ["--load", str(profile.profile_file)]

        cmd.append(str(mesh_path))

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            raise RuntimeError(f"PrusaSlicer timed out after {timeout}s")

        if proc.returncode != 0:
            err = stderr.decode(errors="replace").strip()
            raise RuntimeError(f"PrusaSlicer failed (exit {proc.returncode}):\n{err}")

        if not gcode_path.exists():
            raise RuntimeError("PrusaSlicer exited OK but no G-code file was created")

        stdout_text = stdout.decode(errors="replace")
        return SliceResult(
            gcode_path=gcode_path,
            printer_id=profile.id,
            profile_name=quality,
            estimated_time_sec=_parse_time(stdout_text),
            estimated_filament_mm=_parse_filament(stdout_text),
            layer_count=_parse_layers(stdout_text),
        )


def _parse_time(text: str) -> int | None:
    m = re.search(r"estimated printing time.*?=\s*([\d]+)h?\s*([\d]+)m?\s*([\d]+)s?", text, re.I)
    if m:
        h, m_, s = int(m.group(1) or 0), int(m.group(2) or 0), int(m.group(3) or 0)
        return h * 3600 + m_ * 60 + s
    return None


def _parse_filament(text: str) -> float | None:
    m = re.search(r"filament used \[mm\]\s*=\s*([\d.]+)", text, re.I)
    return float(m.group(1)) if m else None


def _parse_layers(text: str) -> int | None:
    m = re.search(r"total layers count\s*=\s*(\d+)", text, re.I)
    return int(m.group(1)) if m else None
