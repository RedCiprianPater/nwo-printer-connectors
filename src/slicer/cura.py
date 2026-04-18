"""
CuraEngine headless slicer adapter.
Uses: CuraEngine slice -j <definition.json> -o output.gcode -l input.stl
"""

from __future__ import annotations

import asyncio
import re
import shutil
import tempfile
from pathlib import Path

from .base import BaseSlicerAdapter, PrinterProfile, SliceResult

_DEFAULT_BIN = "CuraEngine"


class CuraEngineAdapter(BaseSlicerAdapter):
    slicer_name = "cura"

    def __init__(self, binary: str | None = None) -> None:
        import os
        self.binary = binary or os.getenv("CURA_ENGINE_BIN", _DEFAULT_BIN)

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

        cmd = [
            self.binary, "slice",
            "-o", str(gcode_path),
            "-l", str(mesh_path),
        ]

        # Load Cura JSON definition if present
        if profile.profile_file.exists():
            cmd += ["-j", str(profile.profile_file)]

        # Quality → layer height
        layer_heights = {"draft": "0.3", "quality": "0.2", "fine": "0.1"}
        lh = layer_heights.get(quality, "0.2")
        cmd += ["-s", f"layer_height={lh}"]

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            raise RuntimeError(f"CuraEngine timed out after {timeout}s")

        if proc.returncode != 0:
            err = (stdout.decode(errors="replace") + stderr.decode(errors="replace")).strip()
            raise RuntimeError(f"CuraEngine failed (exit {proc.returncode}):\n{err}")

        if not gcode_path.exists():
            raise RuntimeError("CuraEngine exited OK but no G-code was produced")

        out_text = stdout.decode(errors="replace") + stderr.decode(errors="replace")

        return SliceResult(
            gcode_path=gcode_path,
            printer_id=profile.id,
            profile_name=quality,
            estimated_time_sec=_parse_cura_time(out_text),
            estimated_filament_mm=_parse_cura_filament(out_text),
        )


def _parse_cura_time(text: str) -> int | None:
    m = re.search(r"Print time:\s*([\d]+):(\d+):(\d+)", text)
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
    return None


def _parse_cura_filament(text: str) -> float | None:
    m = re.search(r"Filament:\s*([\d.]+)mm", text)
    return float(m.group(1)) if m else None
