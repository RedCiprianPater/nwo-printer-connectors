"""
OctoPrint REST adapter.
Supports any printer running OctoPrint (most FDM printers).
API docs: https://docs.octoprint.org/en/master/api/
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import AsyncIterator

import httpx

from .base import BasePrinterAdapter, JobStatus, ProgressEvent, PrinterStatus, PrintJob

_POLL_INTERVAL = 5.0  # seconds


class OctoPrintAdapter(BasePrinterAdapter):
    adapter_name = "octoprint"

    def __init__(
        self,
        url: str | None = None,
        api_key: str | None = None,
        printer_id: str = "octoprint",
    ) -> None:
        self.url = (url or os.getenv("OCTOPRINT_URL", "http://octopi.local")).rstrip("/")
        self.api_key = api_key or os.getenv("OCTOPRINT_API_KEY", "")
        self.printer_id = printer_id

    def _headers(self) -> dict:
        return {"X-Api-Key": self.api_key, "Content-Type": "application/json"}

    def is_reachable(self) -> bool:
        return bool(self.url and self.api_key)

    async def get_status(self) -> PrinterStatus:
        async with httpx.AsyncClient(timeout=10.0) as client:
            try:
                r = await client.get(f"{self.url}/api/printer", headers=self._headers())
                r.raise_for_status()
                data = r.json()
                temps = data.get("temperature", {})
                state = data.get("state", {}).get("text", "unknown").lower()

                job_r = await client.get(f"{self.url}/api/job", headers=self._headers())
                job_data = job_r.json() if job_r.status_code == 200 else {}
                progress = job_data.get("progress", {})

                return PrinterStatus(
                    printer_id=self.printer_id,
                    online=True,
                    status=state,
                    nozzle_temp_c=temps.get("tool0", {}).get("actual"),
                    bed_temp_c=temps.get("bed", {}).get("actual"),
                    nozzle_target_c=temps.get("tool0", {}).get("target"),
                    bed_target_c=temps.get("bed", {}).get("target"),
                    progress_pct=progress.get("completion"),
                    eta_sec=progress.get("printTimeLeft"),
                    current_file=job_data.get("job", {}).get("file", {}).get("name"),
                )
            except Exception:
                return PrinterStatus(printer_id=self.printer_id, online=False, status="unreachable")

    async def upload_and_print(self, job: PrintJob) -> str:
        filename = f"nwo_{job.job_id}.gcode"
        async with httpx.AsyncClient(timeout=120.0) as client:
            with open(job.gcode_path, "rb") as f:
                files = {"file": (filename, f, "application/octet-stream")}
                r = await client.post(
                    f"{self.url}/api/files/local",
                    headers={"X-Api-Key": self.api_key},
                    files=files,
                    data={"print": "true"},
                )
            r.raise_for_status()
        return filename

    async def cancel(self, remote_job_id: str) -> None:
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.delete(
                f"{self.url}/api/job",
                headers=self._headers(),
            )

    async def stream_progress(self, remote_job_id: str) -> AsyncIterator[ProgressEvent]:
        async with httpx.AsyncClient(timeout=10.0) as client:
            while True:
                try:
                    r = await client.get(f"{self.url}/api/job", headers=self._headers())
                    data = r.json()
                    progress = data.get("progress", {})
                    state_text = data.get("state", "").lower()

                    pct = progress.get("completion") or 0.0
                    eta = progress.get("printTimeLeft")

                    if "finish" in state_text or "complet" in state_text:
                        status = JobStatus.complete
                    elif "error" in state_text or "fail" in state_text:
                        status = JobStatus.failed
                    elif "cancel" in state_text:
                        status = JobStatus.cancelled
                    elif "print" in state_text:
                        status = JobStatus.printing
                    else:
                        status = JobStatus.queued

                    temp_r = await client.get(f"{self.url}/api/printer", headers=self._headers())
                    temps = temp_r.json().get("temperature", {}) if temp_r.status_code == 200 else {}

                    yield ProgressEvent(
                        job_id=remote_job_id,
                        status=status,
                        progress_pct=pct,
                        eta_sec=eta,
                        nozzle_temp_c=temps.get("tool0", {}).get("actual"),
                        bed_temp_c=temps.get("bed", {}).get("actual"),
                        message=state_text,
                    )

                    if status in (JobStatus.complete, JobStatus.failed, JobStatus.cancelled):
                        return

                except Exception as e:
                    yield ProgressEvent(
                        job_id=remote_job_id, status=JobStatus.failed,
                        progress_pct=0, eta_sec=None,
                        nozzle_temp_c=None, bed_temp_c=None,
                        message=str(e),
                    )
                    return

                await asyncio.sleep(_POLL_INTERVAL)
