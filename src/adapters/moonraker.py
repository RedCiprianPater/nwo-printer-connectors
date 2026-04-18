"""
Moonraker adapter for Klipper-based printers (Voron, Rat Rig, etc.)
API docs: https://moonraker.readthedocs.io/en/latest/web_api/
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import AsyncIterator

import httpx

from .base import BasePrinterAdapter, JobStatus, ProgressEvent, PrinterStatus, PrintJob

_POLL_INTERVAL = 3.0


class MoonrakerAdapter(BasePrinterAdapter):
    adapter_name = "moonraker"

    def __init__(self, url: str | None = None, printer_id: str = "moonraker") -> None:
        self.url = (url or os.getenv("MOONRAKER_URL", "http://mainsail.local")).rstrip("/")
        self.printer_id = printer_id

    def is_reachable(self) -> bool:
        return bool(self.url)

    async def get_status(self) -> PrinterStatus:
        async with httpx.AsyncClient(timeout=10.0) as client:
            try:
                r = await client.get(
                    f"{self.url}/printer/objects/query",
                    params={"heater_bed": None, "extruder": None,
                            "print_stats": None, "display_status": None},
                )
                r.raise_for_status()
                status = r.json().get("result", {}).get("status", {})
                extruder = status.get("extruder", {})
                bed = status.get("heater_bed", {})
                stats = status.get("print_stats", {})
                display = status.get("display_status", {})
                state = stats.get("state", "unknown")
                return PrinterStatus(
                    printer_id=self.printer_id,
                    online=True,
                    status=state,
                    nozzle_temp_c=extruder.get("temperature"),
                    bed_temp_c=bed.get("temperature"),
                    nozzle_target_c=extruder.get("target"),
                    bed_target_c=bed.get("target"),
                    progress_pct=(display.get("progress") or 0) * 100,
                    current_file=stats.get("filename"),
                )
            except Exception:
                return PrinterStatus(printer_id=self.printer_id, online=False, status="unreachable")

    async def upload_and_print(self, job: PrintJob) -> str:
        filename = f"nwo_{job.job_id}.gcode"
        async with httpx.AsyncClient(timeout=120.0) as client:
            with open(job.gcode_path, "rb") as f:
                r = await client.post(
                    f"{self.url}/server/files/upload",
                    files={"file": (filename, f, "application/octet-stream")},
                    data={"print": "true"},
                )
            r.raise_for_status()
        return filename

    async def cancel(self, remote_job_id: str) -> None:
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.post(f"{self.url}/printer/print/cancel")

    async def stream_progress(self, remote_job_id: str) -> AsyncIterator[ProgressEvent]:
        async with httpx.AsyncClient(timeout=10.0) as client:
            while True:
                try:
                    r = await client.get(
                        f"{self.url}/printer/objects/query",
                        params={"print_stats": None, "display_status": None,
                                "extruder": None, "heater_bed": None},
                    )
                    data = r.json().get("result", {}).get("status", {})
                    stats = data.get("print_stats", {})
                    display = data.get("display_status", {})
                    state = stats.get("state", "unknown")

                    status_map = {
                        "printing": JobStatus.printing,
                        "complete": JobStatus.complete,
                        "error": JobStatus.failed,
                        "cancelled": JobStatus.cancelled,
                        "paused": JobStatus.paused,
                    }
                    status = status_map.get(state, JobStatus.queued)

                    yield ProgressEvent(
                        job_id=remote_job_id,
                        status=status,
                        progress_pct=(display.get("progress") or 0) * 100,
                        eta_sec=None,
                        nozzle_temp_c=data.get("extruder", {}).get("temperature"),
                        bed_temp_c=data.get("heater_bed", {}).get("temperature"),
                        message=state,
                    )

                    if status in (JobStatus.complete, JobStatus.failed, JobStatus.cancelled):
                        return

                except Exception as e:
                    yield ProgressEvent(
                        job_id=remote_job_id, status=JobStatus.failed,
                        progress_pct=0, eta_sec=None,
                        nozzle_temp_c=None, bed_temp_c=None, message=str(e),
                    )
                    return

                await asyncio.sleep(_POLL_INTERVAL)
