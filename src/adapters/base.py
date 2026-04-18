"""
Abstract base for all printer adapters.
Every adapter exposes the same interface regardless of firmware/protocol.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import AsyncIterator


class JobStatus(str, Enum):
    queued = "queued"
    uploading = "uploading"
    printing = "printing"
    paused = "paused"
    complete = "complete"
    failed = "failed"
    cancelled = "cancelled"


@dataclass
class PrinterStatus:
    printer_id: str
    online: bool
    status: str                         # "idle" | "printing" | "paused" | "error"
    nozzle_temp_c: float | None = None
    bed_temp_c: float | None = None
    nozzle_target_c: float | None = None
    bed_target_c: float | None = None
    progress_pct: float | None = None
    eta_sec: int | None = None
    current_file: str | None = None
    extra: dict = field(default_factory=dict)


@dataclass
class PrintJob:
    job_id: str
    printer_id: str
    gcode_path: Path
    status: JobStatus = JobStatus.queued
    progress_pct: float = 0.0
    eta_sec: int | None = None
    error: str | None = None


@dataclass
class ProgressEvent:
    job_id: str
    status: JobStatus
    progress_pct: float
    eta_sec: int | None
    nozzle_temp_c: float | None
    bed_temp_c: float | None
    message: str = ""


class BasePrinterAdapter(abc.ABC):
    """
    All printer adapters must implement this interface.
    Adapters are instantiated once per printer registration and cached.
    """

    adapter_name: str = "base"

    @abc.abstractmethod
    async def upload_and_print(self, job: PrintJob) -> str:
        """
        Upload G-code and start printing.

        Args:
            job: PrintJob with gcode_path and job_id.

        Returns:
            Remote job ID / filename on the printer (for tracking).
        """

    @abc.abstractmethod
    async def get_status(self) -> PrinterStatus:
        """Return current printer status (temperatures, progress, etc.)."""

    @abc.abstractmethod
    async def cancel(self, remote_job_id: str) -> None:
        """Cancel the running print job."""

    @abc.abstractmethod
    async def stream_progress(self, remote_job_id: str) -> AsyncIterator[ProgressEvent]:
        """
        Async generator that yields ProgressEvents until the job completes or fails.
        Implementations should poll or subscribe as appropriate.
        """

    @abc.abstractmethod
    def is_reachable(self) -> bool:
        """
        Quick synchronous check — returns True if the adapter is configured.
        Does NOT make a network call.
        """
