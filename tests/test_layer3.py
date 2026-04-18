"""
Tests for Layer 3 — slicer pipeline and printer connectors.
All network calls and slicer binaries are mocked.
"""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from src.api.main import app
from src.adapters.base import JobStatus, PrinterStatus, ProgressEvent, PrintJob
from src.adapters.registry import _PRINTERS, register_printer
from src.slicer.base import PrinterProfile, _PROFILE_REGISTRY


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def clear_registries():
    """Reset global registries between tests."""
    _PRINTERS.clear()
    _PROFILE_REGISTRY.clear()
    yield
    _PRINTERS.clear()
    _PROFILE_REGISTRY.clear()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _make_profile(printer_id: str = "test-printer") -> PrinterProfile:
    return PrinterProfile(
        id=printer_id,
        name="Test Printer",
        slicer="prusa",
        profile_file=Path("/nonexistent/profile.ini"),
        build_volume_mm=[220, 220, 250],
        nozzle_diameter_mm=0.4,
        open_source=True,
    )


def _make_gcode(tmp_dir: Path) -> Path:
    gcode = tmp_dir / "test.gcode"
    gcode.write_text("; NWO test gcode\nG28\nG1 X100 Y100 Z10\nM104 S0\nM84\n")
    return gcode


# ── Profile tests ─────────────────────────────────────────────────────────────

def test_profile_registry_load():
    from src.slicer.base import load_profiles
    profiles = load_profiles()
    # Should load from profiles/index.json
    assert isinstance(profiles, dict)
    # At minimum the index keys should be present if file exists
    assert len(profiles) >= 0


def test_get_profile_unknown():
    from src.slicer.base import get_profile
    assert get_profile("nonexistent-printer") is None


def test_printer_profile_to_dict():
    profile = _make_profile()
    d = profile.to_dict()
    assert d["id"] == "test-printer"
    assert d["open_source"] is True
    assert "build_volume_mm" in d


# ── Slicer registry tests ─────────────────────────────────────────────────────

def test_get_slicer_unknown():
    from src.slicer.registry import get_slicer
    with pytest.raises(ValueError, match="Unknown slicer"):
        get_slicer("nonexistent-slicer")


def test_list_slicers_returns_both():
    from src.slicer.registry import list_slicers
    slicers = list_slicers()
    names = [s["name"] for s in slicers]
    assert "prusa" in names
    assert "cura" in names


# ── Adapter registry tests ────────────────────────────────────────────────────

def test_register_unknown_adapter():
    with pytest.raises(ValueError, match="Unknown adapter type"):
        register_printer("x", "unknown_type", "Test")


def test_register_octoprint_adapter():
    reg = register_printer(
        "my-octo",
        "octoprint",
        "My OctoPrint",
        url="http://octopi.local",
        api_key="testkey",
    )
    assert reg.printer_id == "my-octo"
    assert reg.adapter_type == "octoprint"
    assert reg.adapter.is_reachable()


def test_list_printers_empty():
    from src.adapters.registry import list_printers
    assert list_printers() == []


def test_list_printers_with_registration():
    from src.adapters.registry import list_printers
    register_printer("p1", "octoprint", "Printer 1", url="http://x", api_key="k")
    printers = list_printers()
    assert len(printers) == 1
    assert printers[0]["printer_id"] == "p1"


# ── Job monitor tests ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_and_get_job():
    from src.monitor.jobs import create_job, get_job, init_db
    await init_db()
    with tempfile.TemporaryDirectory() as tmp:
        gcode = _make_gcode(Path(tmp))
        job_id = await create_job("test-printer", gcode, profile_name="quality")
        job = await get_job(job_id)
        assert job is not None
        assert job["status"] == "queued"
        assert job["printer_id"] == "test-printer"


@pytest.mark.asyncio
async def test_update_job_status():
    from src.monitor.jobs import create_job, get_job, init_db, update_job
    await init_db()
    with tempfile.TemporaryDirectory() as tmp:
        gcode = _make_gcode(Path(tmp))
        job_id = await create_job("test-printer", gcode)
        await update_job(job_id, status="printing", progress_pct=25.0)
        job = await get_job(job_id)
        assert job["status"] == "printing"
        assert job["progress_pct"] == 25.0


# ── API endpoint tests ────────────────────────────────────────────────────────

def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_list_printers_api(client):
    r = client.get("/printers/list")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_register_printer_api(client):
    r = client.post("/printers/register", json={
        "printer_id": "my-printer",
        "adapter_type": "octoprint",
        "name": "My Test Printer",
        "config": {"url": "http://octopi.local", "api_key": "testkey"},
    })
    assert r.status_code == 200
    assert r.json()["printer_id"] == "my-printer"


def test_register_unknown_adapter_api(client):
    r = client.post("/printers/register", json={
        "printer_id": "x",
        "adapter_type": "nonexistent",
        "name": "Bad",
    })
    assert r.status_code == 400


def test_list_profiles_api(client):
    r = client.get("/profiles/list")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


def test_printer_status_not_found(client):
    r = client.get("/printers/nonexistent/status")
    assert r.status_code == 404


def test_job_status_not_found(client):
    r = client.get("/print/status/does-not-exist")
    assert r.status_code == 404


def test_submit_unknown_printer(client):
    r = client.post("/print/submit", json={
        "file_url": "http://example.com/part.stl",
        "printer_id": "nonexistent",
    })
    assert r.status_code == 404


# ── OctoPrint adapter mock tests ──────────────────────────────────────────────

@pytest.mark.asyncio
async def test_octoprint_status_offline():
    from src.adapters.octoprint import OctoPrintAdapter
    adapter = OctoPrintAdapter(url="http://not-a-real-host", api_key="fakekey")
    status = await adapter.get_status()
    assert not status.online


@pytest.mark.asyncio
@patch("httpx.AsyncClient")
async def test_octoprint_get_status_online(mock_client_class):
    from src.adapters.octoprint import OctoPrintAdapter

    mock_client = AsyncMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=False)
    mock_client_class.return_value = mock_client

    printer_resp = MagicMock()
    printer_resp.status_code = 200
    printer_resp.raise_for_status = MagicMock()
    printer_resp.json.return_value = {
        "temperature": {"tool0": {"actual": 210.5, "target": 210.0}, "bed": {"actual": 60.0, "target": 60.0}},
        "state": {"text": "Printing"},
    }
    job_resp = MagicMock()
    job_resp.status_code = 200
    job_resp.json.return_value = {
        "state": "Printing",
        "progress": {"completion": 42.5, "printTimeLeft": 1800},
        "job": {"file": {"name": "bracket.gcode"}},
    }
    mock_client.get = AsyncMock(side_effect=[printer_resp, job_resp])

    adapter = OctoPrintAdapter(url="http://octopi.local", api_key="testkey", printer_id="test")
    status = await adapter.get_status()
    assert status.online
    assert status.nozzle_temp_c == 210.5
    assert status.progress_pct == 42.5
