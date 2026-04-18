"""Slicer registry — pick the right slicer for a given printer profile."""

from __future__ import annotations

import os

from .base import BaseSlicerAdapter
from .cura import CuraEngineAdapter
from .prusa import PrusaSlicerAdapter

_DEFAULT = os.getenv("DEFAULT_SLICER", "prusa")

_ADAPTERS: dict[str, type[BaseSlicerAdapter]] = {
    "prusa": PrusaSlicerAdapter,
    "cura": CuraEngineAdapter,
}


def get_slicer(slicer_name: str | None = None) -> BaseSlicerAdapter:
    name = slicer_name or _DEFAULT
    cls = _ADAPTERS.get(name)
    if cls is None:
        raise ValueError(f"Unknown slicer '{name}'. Available: {list(_ADAPTERS)}")
    return cls()


def list_slicers() -> list[dict]:
    return [
        {"name": name, "available": cls().is_available()}
        for name, cls in _ADAPTERS.items()
    ]
