"""
Bambu Lab adapter — LAN mode MQTT protocol.
Works with X1C, X1, P1P, P1S, A1 series.

Bambu LAN mode: device must have LAN mode enabled in settings.
Protocol: MQTT on port 8883 (TLS, self-signed cert).
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from pathlib import Path
from typing import AsyncIterator

from .base import BasePrinterAdapter, JobStatus, ProgressEvent, PrinterStatus, PrintJob

_POLL_INTERVAL = 5.0


class BambuAdapter(BasePrinterAdapter):
    adapter_name = "bambu"

    def __init__(
        self,
        device_ip: str | None = None,
        serial: str | None = None,
        access_code: str | None = None,
        printer_id: str = "bambu",
    ) -> None:
        self.device_ip = device_ip or os.getenv("BAMBU_DEVICE_IP", "")
        self.serial = serial or os.getenv("BAMBU_SERIAL", "")
        self.access_code = access_code or os.getenv("BAMBU_ACCESS_CODE", "")
        self.mqtt_port = int(os.getenv("BAMBU_MQTT_PORT", "8883"))
        self.printer_id = printer_id
        self._last_status: dict = {}

    def is_reachable(self) -> bool:
        return bool(self.device_ip and self.serial and self.access_code)

    def _topic_report(self) -> str:
        return f"device/{self.serial}/report"

    def _topic_request(self) -> str:
        return f"device/{self.serial}/request"

    async def _connect_mqtt(self):
        """Return a connected aiomqtt client."""
        try:
            import aiomqtt
        except ImportError:
            raise RuntimeError("aiomqtt not installed. Run: pip install aiomqtt")

        return aiomqtt.Client(
            hostname=self.device_ip,
            port=self.mqtt_port,
            username="bblp",
            password=self.access_code,
            tls_insecure=True,
        )

    async def get_status(self) -> PrinterStatus:
        # Bambu status is subscription-based; return cached or unknown
        s = self._last_status
        return PrinterStatus(
            printer_id=self.printer_id,
            online=bool(s),
            status=s.get("gcode_state", "unknown").lower(),
            nozzle_temp_c=s.get("nozzle_temper"),
            bed_temp_c=s.get("bed_temper"),
            nozzle_target_c=s.get("nozzle_target_temper"),
            bed_target_c=s.get("bed_target_temper"),
            progress_pct=s.get("mc_percent"),
            eta_sec=s.get("mc_remaining_time", 0) * 60 if s.get("mc_remaining_time") else None,
            current_file=s.get("subtask_name"),
        )

    async def upload_and_print(self, job: PrintJob) -> str:
        """
        Bambu LAN FTP upload + MQTT print command.
        Files are uploaded to the printer's internal FTP (port 990, FTPS).
        """
        remote_name = f"nwo_{job.job_id}.gcode"
        await self._ftp_upload(job.gcode_path, remote_name)
        await self._send_print_command(remote_name)
        return remote_name

    async def _ftp_upload(self, local_path: Path, remote_name: str) -> None:
        """Upload via FTPS to Bambu printer."""
        import ftplib
        import ssl

        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE

        def _upload():
            with ftplib.FTP_TLS(context=ctx) as ftp:
                ftp.connect(self.device_ip, 990, timeout=30)
                ftp.login("bblp", self.access_code)
                ftp.prot_p()
                with open(local_path, "rb") as f:
                    ftp.storbinary(f"STOR {remote_name}", f)

        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, _upload)

    async def _send_print_command(self, filename: str) -> None:
        cmd = {
            "print": {
                "sequence_id": "1",
                "command": "project_file",
                "param": f"Metadata/plate_1.gcode",
                "subtask_name": filename,
                "url": f"ftp://{filename}",
                "bed_type": "auto",
                "timelapse": False,
                "bed_leveling": True,
                "flow_cali": False,
                "vibration_cali": True,
                "layer_inspect": False,
                "use_ams": False,
            }
        }
        try:
            client = await self._connect_mqtt()
            async with client:
                await client.publish(self._topic_request(), json.dumps(cmd))
        except Exception:
            pass  # MQTT publish is best-effort

    async def cancel(self, remote_job_id: str) -> None:
        cmd = {"print": {"sequence_id": "1", "command": "stop"}}
        try:
            client = await self._connect_mqtt()
            async with client:
                await client.publish(self._topic_request(), json.dumps(cmd))
        except Exception:
            pass

    async def stream_progress(self, remote_job_id: str) -> AsyncIterator[ProgressEvent]:
        try:
            client = await self._connect_mqtt()
            async with client:
                await client.subscribe(self._topic_report())
                async for msg in client.messages:
                    data = json.loads(msg.payload).get("print", {})
                    self._last_status = data
                    state = data.get("gcode_state", "").lower()
                    status_map = {
                        "running": JobStatus.printing,
                        "finish": JobStatus.complete,
                        "failed": JobStatus.failed,
                        "pause": JobStatus.paused,
                    }
                    status = status_map.get(state, JobStatus.printing)
                    yield ProgressEvent(
                        job_id=remote_job_id,
                        status=status,
                        progress_pct=data.get("mc_percent", 0),
                        eta_sec=data.get("mc_remaining_time", 0) * 60,
                        nozzle_temp_c=data.get("nozzle_temper"),
                        bed_temp_c=data.get("bed_temper"),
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
