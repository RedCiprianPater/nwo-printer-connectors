"""
Slicer base class and profile registry.

A slicer takes a mesh file (STL/3MF) and a printer profile,
and produces G-code ready to send to a printer.
"""

from __future__ import annotations

import abc
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

_PROFILES_DIR = Path(__file__).parent.parent.parent / "profiles"


@dataclass
class SliceResult:
    gcode_path: Path
    printer_id: str
    profile_name: str
    estimated_time_sec: int | None = None
    estimated_filament_mm: float | None = None
    layer_count: int | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class PrinterProfile:
    id: str                         # e.g. "voron-2.4"
    name: str                       # e.g. "Voron 2.4 300mm"
    slicer: str                     # "prusa" | "cura"
    profile_file: Path              # .ini (PrusaSlicer) or .json (Cura)
    build_volume_mm: list[float]    # [x, y, z]
    nozzle_diameter_mm: float
    open_source: bool = False
    design_files_url: str | None = None   # URL to printer design files
    description: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "slicer": self.slicer,
            "build_volume_mm": self.build_volume_mm,
            "nozzle_diameter_mm": self.nozzle_diameter_mm,
            "open_source": self.open_source,
            "design_files_url": self.design_files_url,
            "description": self.description,
        }


class BaseSlicerAdapter(abc.ABC):
    """All slicer adapters implement this interface."""

    slicer_name: str = "base"

    @abc.abstractmethod
    async def slice(
        self,
        mesh_path: Path,
        profile: PrinterProfile,
        quality: str = "quality",       # "draft" | "quality" | "fine"
        output_dir: Path | None = None,
        timeout: float = 300.0,
    ) -> SliceResult:
        """
        Slice a mesh file using the given printer profile.

        Args:
            mesh_path: Input STL/3MF file.
            profile: Printer profile with settings.
            quality: Preset quality level.
            output_dir: Where to write the G-code file.
            timeout: Max seconds for the slicer to run.

        Returns:
            SliceResult with the G-code path and statistics.
        """

    @abc.abstractmethod
    def is_available(self) -> bool:
        """Return True if the slicer binary is installed and callable."""


# ── Profile registry ───────────────────────────────────────────────────────────

_PROFILE_REGISTRY: dict[str, PrinterProfile] = {}


def load_profiles() -> dict[str, PrinterProfile]:
    """Load all printer profiles from the profiles/ directory."""
    global _PROFILE_REGISTRY

    index_path = _PROFILES_DIR / "index.json"
    if not index_path.exists():
        return _PROFILE_REGISTRY

    with open(index_path) as f:
        index = json.load(f)

    for entry in index.get("printers", []):
        profile_file = _PROFILES_DIR / entry.get("profile_file", "")
        profile = PrinterProfile(
            id=entry["id"],
            name=entry["name"],
            slicer=entry.get("slicer", "prusa"),
            profile_file=profile_file,
            build_volume_mm=entry.get("build_volume_mm", [220, 220, 250]),
            nozzle_diameter_mm=entry.get("nozzle_diameter_mm", 0.4),
            open_source=entry.get("open_source", False),
            design_files_url=entry.get("design_files_url"),
            description=entry.get("description", ""),
        )
        _PROFILE_REGISTRY[profile.id] = profile

    return _PROFILE_REGISTRY


def get_profile(printer_id: str) -> PrinterProfile | None:
    if not _PROFILE_REGISTRY:
        load_profiles()
    return _PROFILE_REGISTRY.get(printer_id)


def list_profiles() -> list[PrinterProfile]:
    if not _PROFILE_REGISTRY:
        load_profiles()
    return list(_PROFILE_REGISTRY.values())
