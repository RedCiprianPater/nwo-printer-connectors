"""Tests for printer adapter base behaviour and registry."""
from __future__ import annotations
import asyncio, pytest
from unittest.mock import AsyncMock, patch
from src.adapters.registry import register_printer, get_printer, list_printers
from src.adapters.base import JobStatus, PrinterStatus, PrintJob, ProgressEvent
from pathlib import Path

def test_register_and_get_printer():
    register_printer("test-octo", "octoprint", "Test OctoPrint", url="http://test.local", api_key="key123")
    reg = get_printer("test-octo")
    assert reg is not None
    assert reg.name == "Test OctoPrint"
    assert reg.adapter_type == "octoprint"

def test_unknown_adapter_raises():
    with pytest.raises(ValueError, match="Unknown adapter"):
        register_printer("bad", "nonexistent", "Bad")

def test_list_printers_includes_registered():
    register_printer("test-moon", "moonraker", "Test Moonraker", url="http://mainsail.local")
    printers = list_printers()
    ids = [p["printer_id"] for p in printers]
    assert "test-moon" in ids

def test_octoprint_is_reachable_with_key():
    register_printer("octo-reachable", "octoprint", "Reachable", url="http://x.local", api_key="mykey")
    reg = get_printer("octo-reachable")
    assert reg.adapter.is_reachable()

def test_octoprint_not_reachable_without_key():
    register_printer("octo-nokey", "octoprint", "No key", url="http://x.local")
    reg = get_printer("octo-nokey")
    assert not reg.adapter.is_reachable()

def test_moonraker_reachable_with_url():
    register_printer("moon-r", "moonraker", "Moon", url="http://moon.local")
    reg = get_printer("moon-r")
    assert reg.adapter.is_reachable()
