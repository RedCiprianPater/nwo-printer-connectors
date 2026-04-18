"""
Printer adapter registry.
Maps printer_id → adapter instance.
Printers are registered at startup from config or via the API.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .base import BasePrinterAdapter
from .bambu import BambuAdapter
from .moonraker import MoonrakerAdapter
from .octoprint import OctoPrintAdapter
from .prusa_and_marlin import MarlinSerialAdapter, PrusaConnectAdapter


@dataclass
class PrinterRegistration:
    printer_id: str
    adapter_type: str
    name: str
    adapter: BasePrinterAdapter
    config: dict[str, Any] = field(default_factory=dict)


_PRINTERS: dict[str, PrinterRegistration] = {}


def register_printer(
    printer_id: str,
    adapter_type: str,
    name: str,
    **config: Any,
) -> PrinterRegistration:
    """
    Register a printer and its adapter.

    Args:
        printer_id: Unique identifier (e.g. "my-voron").
        adapter_type: One of: octoprint | moonraker | bambu | prusa_connect | marlin_serial
        name: Human-readable name.
        **config: Adapter-specific kwargs (url, api_key, device_ip, etc.)

    Returns:
        PrinterRegistration
    """
    adapter_map = {
        "octoprint": OctoPrintAdapter,
        "moonraker": MoonrakerAdapter,
        "bambu": BambuAdapter,
        "prusa_connect": PrusaConnectAdapter,
        "marlin_serial": MarlinSerialAdapter,
    }

    cls = adapter_map.get(adapter_type)
    if cls is None:
        raise ValueError(f"Unknown adapter type '{adapter_type}'. Available: {list(adapter_map)}")

    adapter = cls(printer_id=printer_id, **config)
    reg = PrinterRegistration(
        printer_id=printer_id,
        adapter_type=adapter_type,
        name=name,
        adapter=adapter,
        config=config,
    )
    _PRINTERS[printer_id] = reg
    return reg


def get_printer(printer_id: str) -> PrinterRegistration | None:
    return _PRINTERS.get(printer_id)


def list_printers() -> list[dict]:
    return [
        {
            "printer_id": r.printer_id,
            "name": r.name,
            "adapter_type": r.adapter_type,
            "reachable": r.adapter.is_reachable(),
        }
        for r in _PRINTERS.values()
    ]
