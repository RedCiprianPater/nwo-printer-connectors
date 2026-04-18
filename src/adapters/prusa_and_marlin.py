"""
Prusa Connect REST adapter (MK4, XL, Mini+).
API: https://connect.prusa3d.com/docs
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import AsyncIterator

import httpx

from .base import BasePrinterAdapter, JobStatus, ProgressEvent, PrinterStatus, PrintJob

_PRUSA_API = "https://connect.prusa3d.com"
_POLL_INTERVAL = 5.0


class PrusaConnectAdapter(BasePrinterAdapter):
    adapter_name = "prusa_connect"

    def __init__(
        self,
        token: str | None = None,
        printer_uuid: str | None = None,
        printer_id: str = "prusa_connect",
    ) -> None:
        self.token = token or os.getenv("PRUSA_CONNECT_TOKEN", "")
        self.printer_uuid = printer_uuid or os.getenv("PRUSA_PRINTER_UUID", "")
        self.printer_id = printer_id

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}

    def is_reachable(self) -> bool:
        return bool(self.token and self.printer_uuid)

    async def get_status(self) -> PrinterStatus:
        async with httpx.AsyncClient(timeout=10.0) as client:
            try:
                r = await client.get(
                    f"{_PRUSA_API}/p/telemetry",
                    headers=self._headers(),
                )
                r.raise_for_status()
                data = r.json()
                return PrinterStatus(
                    printer_id=self.printer_id,
                    online=True,
                    status=data.get("state", {}).get("text", "unknown").lower(),
                    nozzle_temp_c=data.get("temperature", {}).get("nozzle", {}).get("actual"),
                    bed_temp_c=data.get("temperature", {}).get("bed", {}).get("actual"),
                    progress_pct=data.get("job", {}).get("progress"),
                    eta_sec=data.get("job", {}).get("time_remaining"),
                    current_file=data.get("job", {}).get("file", {}).get("name"),
                )
            except Exception:
                return PrinterStatus(printer_id=self.printer_id, online=False, status="unreachable")

    async def upload_and_print(self, job: PrintJob) -> str:
        filename = f"nwo_{job.job_id}.gcode"
        async with httpx.AsyncClient(timeout=120.0) as client:
            with open(job.gcode_path, "rb") as f:
                r = await client.put(
                    f"{_PRUSA_API}/p/files/usb/{filename}",
                    headers=self._headers(),
                    content=f.read(),
                )
            r.raise_for_status()
            # Start print
            await client.post(
                f"{_PRUSA_API}/p/job",
                headers={**self._headers(), "Content-Type": "application/json"},
                json={"command": "start", "file": f"/usb/{filename}"},
            )
        return filename

    async def cancel(self, remote_job_id: str) -> None:
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.post(
                f"{_PRUSA_API}/p/job",
                headers={**self._headers(), "Content-Type": "application/json"},
                json={"command": "cancel"},
            )

    async def stream_progress(self, remote_job_id: str) -> AsyncIterator[ProgressEvent]:
        async with httpx.AsyncClient(timeout=10.0) as client:
            while True:
                try:
                    status = await self.get_status()
                    state_text = status.status
                    if "finish" in state_text or "complet" in state_text:
                        js = JobStatus.complete
                    elif "error" in state_text or "fail" in state_text:
                        js = JobStatus.failed
                    elif "cancel" in state_text:
                        js = JobStatus.cancelled
                    elif "print" in state_text:
                        js = JobStatus.printing
                    else:
                        js = JobStatus.queued

                    yield ProgressEvent(
                        job_id=remote_job_id, status=js,
                        progress_pct=status.progress_pct or 0,
                        eta_sec=status.eta_sec,
                        nozzle_temp_c=status.nozzle_temp_c,
                        bed_temp_c=status.bed_temp_c,
                        message=state_text,
                    )
                    if js in (JobStatus.complete, JobStatus.failed, JobStatus.cancelled):
                        return
                except Exception as e:
                    yield ProgressEvent(
                        job_id=remote_job_id, status=JobStatus.failed,
                        progress_pct=0, eta_sec=None,
                        nozzle_temp_c=None, bed_temp_c=None, message=str(e),
                    )
                    return
                await asyncio.sleep(_POLL_INTERVAL)


# ── Marlin serial adapter ──────────────────────────────────────────────────────

class MarlinSerialAdapter(BasePrinterAdapter):
    """
    Raw G-code streaming over USB serial to any Marlin / Repetier printer.
    Sends M105 (temperature query) and M27 (SD print status) for progress.
    """
    adapter_name = "marlin_serial"

    def __init__(
        self,
        port: str | None = None,
        baud: int | None = None,
        printer_id: str = "marlin",
    ) -> None:
        self.port = port or os.getenv("MARLIN_PORT", "/dev/ttyUSB0")
        self.baud = baud or int(os.getenv("MARLIN_BAUD", "115200"))
        self.printer_id = printer_id

    def is_reachable(self) -> bool:
        return bool(self.port)

    async def get_status(self) -> PrinterStatus:
        # Simplified: attempt to open port and send M105
        try:
            import serial
            ser = serial.Serial(self.port, self.baud, timeout=2)
            ser.write(b"M105\n")
            await asyncio.sleep(0.5)
            response = ser.readline().decode(errors="replace")
            ser.close()
            # Parse T:210.3 /210.0 B:60.1 /60.0
            import re
            nt = re.search(r"T:([\d.]+)", response)
            bt = re.search(r"B:([\d.]+)", response)
            return PrinterStatus(
                printer_id=self.printer_id,
                online=True,
                status="idle",
                nozzle_temp_c=float(nt.group(1)) if nt else None,
                bed_temp_c=float(bt.group(1)) if bt else None,
            )
        except Exception:
            return PrinterStatus(printer_id=self.printer_id, online=False, status="unreachable")

    async def upload_and_print(self, job: PrintJob) -> str:
        """
        Stream G-code lines to the printer over serial.
        This runs in an executor to avoid blocking the event loop.
        """
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, self._stream_gcode, job.gcode_path)
        return job.job_id

    def _stream_gcode(self, gcode_path: Path) -> None:
        import serial
        import time

        ser = serial.Serial(self.port, self.baud, timeout=10)
        time.sleep(2)  # Wait for Marlin greeting
        ser.readline()  # Consume greeting

        with open(gcode_path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith(";"):
                    continue
                ser.write((line + "\n").encode())
                # Wait for "ok" acknowledgement
                while True:
                    resp = ser.readline().decode(errors="replace")
                    if resp.startswith("ok"):
                        break
                    if "error" in resp.lower():
                        ser.close()
                        raise RuntimeError(f"Marlin error: {resp}")

        ser.close()

    async def cancel(self, remote_job_id: str) -> None:
        try:
            import serial
            ser = serial.Serial(self.port, self.baud, timeout=2)
            ser.write(b"M112\n")  # Emergency stop
            ser.close()
        except Exception:
            pass

    async def stream_progress(self, remote_job_id: str) -> AsyncIterator[ProgressEvent]:
        # Marlin serial doesn't have a clean progress stream
        # Yield a single "printing" event and let the caller handle it
        yield ProgressEvent(
            job_id=remote_job_id, status=JobStatus.printing,
            progress_pct=0, eta_sec=None,
            nozzle_temp_c=None, bed_temp_c=None,
            message="Streaming G-code via serial — no live progress available",
        )
