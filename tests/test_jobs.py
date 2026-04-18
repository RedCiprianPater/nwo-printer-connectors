"""Tests for job state machine."""
from __future__ import annotations
import asyncio, os, pytest

os.environ.setdefault("JOB_DB_URL", "sqlite+aiosqlite:///:memory:")

from src.monitor.jobs import create_job, get_job, list_jobs, update_job, init_db

@pytest.fixture(autouse=True)
async def setup():
    await init_db()

@pytest.mark.asyncio
async def test_create_and_get_job(tmp_path):
    gcode = tmp_path / "test.gcode"
    gcode.write_text("; test gcode")
    job_id = await create_job("test-printer", gcode, profile_name="quality", estimated_time_sec=300)
    assert job_id
    job = await get_job(job_id)
    assert job["printer_id"] == "test-printer"
    assert job["status"] == "queued"
    assert job["estimated_time_sec"] == 300

@pytest.mark.asyncio
async def test_update_job_status(tmp_path):
    gcode = tmp_path / "test.gcode"
    gcode.write_text("; gcode")
    job_id = await create_job("printer-a", gcode)
    await update_job(job_id, status="printing", progress_pct=45.0)
    job = await get_job(job_id)
    assert job["status"] == "printing"
    assert job["progress_pct"] == 45.0

@pytest.mark.asyncio
async def test_list_jobs(tmp_path):
    gcode = tmp_path / "test.gcode"
    gcode.write_text("; gcode")
    await create_job("printer-b", gcode)
    await create_job("printer-b", gcode)
    jobs = await list_jobs(printer_id="printer-b")
    assert len(jobs) >= 2

@pytest.mark.asyncio
async def test_get_nonexistent_job():
    result = await get_job("does-not-exist")
    assert result is None
