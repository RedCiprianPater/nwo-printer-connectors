"""FastAPI routes for the NWO Printer Connector service."""
from __future__ import annotations
import asyncio, os, tempfile, uuid
from pathlib import Path
from typing import Annotated
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
import httpx
from ..adapters.registry import get_printer, list_printers, register_printer
from ..adapters.base import JobStatus, PrintJob
from ..monitor.jobs import create_job, get_job, list_jobs, update_job
from ..slicer.base import get_profile, list_profiles
from ..slicer.registry import get_slicer

router = APIRouter()
_OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", "./output/gcode"))
_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


# ── /printers ──────────────────────────────────────────────────────────────────
@router.get("/printers/list", tags=["Printers"])
async def get_printers():
    """List all registered printers and their reachability."""
    return list_printers()


@router.post("/printers/register", tags=["Printers"])
async def add_printer(
    printer_id: str = Form(...),
    adapter_type: str = Form(...),
    name: str = Form(...),
    url: str | None = Form(default=None),
    api_key: str | None = Form(default=None),
    device_ip: str | None = Form(default=None),
    serial: str | None = Form(default=None),
    access_code: str | None = Form(default=None),
    port: str | None = Form(default=None),
    baud: int | None = Form(default=None),
):
    """Register a new printer adapter."""
    kwargs = {k: v for k, v in dict(
        url=url, api_key=api_key, device_ip=device_ip,
        serial=serial, access_code=access_code, port=port, baud=baud,
    ).items() if v is not None}
    try:
        reg = register_printer(printer_id, adapter_type, name, **kwargs)
        return {"printer_id": reg.printer_id, "name": reg.name, "adapter_type": reg.adapter_type}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/printers/{printer_id}/status", tags=["Printers"])
async def printer_status(printer_id: str):
    """Get live printer status (temperatures, progress)."""
    reg = get_printer(printer_id)
    if not reg:
        raise HTTPException(status_code=404, detail="Printer not registered")
    status = await reg.adapter.get_status()
    return status.__dict__


# ── /profiles ─────────────────────────────────────────────────────────────────
@router.get("/profiles/list", tags=["Profiles"])
async def get_profiles():
    """List all available slicer profiles, including open-source printers."""
    return [p.to_dict() for p in list_profiles()]


# ── /print/slice ──────────────────────────────────────────────────────────────
@router.post("/print/slice", tags=["Print"])
async def slice_file(
    file: UploadFile = File(...),
    printer_id: str = Form(...),
    profile: str = Form(default="quality"),
    slicer: str | None = Form(default=None),
):
    """Slice an STL/3MF file and return the G-code download URL."""
    printer_profile = get_profile(printer_id)
    if not printer_profile:
        raise HTTPException(status_code=404, detail=f"No profile for printer '{printer_id}'")

    job_id = str(uuid.uuid4())
    work_dir = _OUTPUT_DIR / job_id
    work_dir.mkdir(parents=True)

    # Save uploaded file
    ext = (file.filename or "part.stl").rsplit(".", 1)[-1]
    mesh_path = work_dir / f"input.{ext}"
    mesh_path.write_bytes(await file.read())

    slicer_adapter = get_slicer(slicer or printer_profile.slicer)
    if not slicer_adapter.is_available():
        raise HTTPException(status_code=503, detail=f"Slicer '{slicer_adapter.slicer_name}' not installed")

    try:
        result = await slicer_adapter.slice(mesh_path, printer_profile, quality=profile, output_dir=work_dir)
    except RuntimeError as e:
        raise HTTPException(status_code=422, detail=str(e))

    return {
        "job_id": job_id,
        "gcode_url": f"/print/gcode/{job_id}/{result.gcode_path.name}",
        "printer_id": printer_id,
        "profile": profile,
        "estimated_time_sec": result.estimated_time_sec,
        "estimated_filament_mm": result.estimated_filament_mm,
        "layer_count": result.layer_count,
        "warnings": result.warnings,
    }


# ── /print/submit ─────────────────────────────────────────────────────────────
@router.post("/print/submit", tags=["Print"])
async def submit_job(payload: dict, background_tasks: BackgroundTasks):
    """
    Slice (if needed) and send a print job to a printer.

    Body:
      - file_url: URL to fetch the STL/3MF (from Layer 2 gallery)
      - printer_id: registered printer ID
      - profile: quality preset (draft|quality|fine)
      - gcode_url: pre-sliced G-code URL (skip slicing if provided)
    """
    printer_id = payload.get("printer_id")
    file_url = payload.get("file_url")
    gcode_url = payload.get("gcode_url")
    profile = payload.get("profile", "quality")

    if not printer_id:
        raise HTTPException(status_code=400, detail="printer_id required")
    if not file_url and not gcode_url:
        raise HTTPException(status_code=400, detail="file_url or gcode_url required")

    reg = get_printer(printer_id)
    if not reg:
        raise HTTPException(status_code=404, detail=f"Printer '{printer_id}' not registered")

    printer_profile = get_profile(printer_id)
    job_id = str(uuid.uuid4())
    work_dir = _OUTPUT_DIR / job_id
    work_dir.mkdir(parents=True)

    # Download the file
    async with httpx.AsyncClient(timeout=60.0) as client:
        src_url = file_url or gcode_url
        r = await client.get(src_url)
        r.raise_for_status()
        ext = src_url.rsplit(".", 1)[-1].lower()
        dl_path = work_dir / f"input.{ext}"
        dl_path.write_bytes(r.content)

    # Slice if not already G-code
    if ext in ("stl", "3mf", "obj"):
        if not printer_profile:
            raise HTTPException(status_code=404, detail=f"No slicer profile for '{printer_id}'")
        slicer_adapter = get_slicer(printer_profile.slicer)
        slice_result = await slicer_adapter.slice(dl_path, printer_profile, quality=profile, output_dir=work_dir)
        gcode_path = slice_result.gcode_path
        est_time = slice_result.estimated_time_sec
        est_fil = slice_result.estimated_filament_mm
        layers = slice_result.layer_count
    else:
        gcode_path = dl_path
        est_time = est_fil = layers = None

    db_job_id = await create_job(
        printer_id=printer_id,
        gcode_path=gcode_path,
        profile_name=profile,
        estimated_time_sec=est_time,
        estimated_filament_mm=est_fil,
        layer_count=layers,
    )

    print_job = PrintJob(job_id=db_job_id, printer_id=printer_id, gcode_path=gcode_path)
    background_tasks.add_task(_run_job, print_job, reg)

    return {
        "job_id": db_job_id,
        "printer_id": printer_id,
        "status": "queued",
        "estimated_time_sec": est_time,
        "estimated_filament_mm": est_fil,
        "layer_count": layers,
    }


async def _run_job(job: PrintJob, reg) -> None:
    """Background task: upload G-code and track progress."""
    try:
        await update_job(job.job_id, status="uploading")
        remote_id = await reg.adapter.upload_and_print(job)
        await update_job(job.job_id, status="printing", remote_job_id=remote_id)
        async for event in reg.adapter.stream_progress(remote_id):
            await update_job(
                job.job_id,
                status=event.status.value,
                progress_pct=event.progress_pct,
                eta_sec=event.eta_sec,
            )
            if event.status in (JobStatus.complete, JobStatus.failed, JobStatus.cancelled):
                break
    except Exception as e:
        await update_job(job.job_id, status="failed", error=str(e))


# ── /print/status ─────────────────────────────────────────────────────────────
@router.get("/print/status/{job_id}", tags=["Print"])
async def job_status(job_id: str):
    """Get print job status."""
    job = await get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.get("/print/jobs", tags=["Print"])
async def jobs_list(printer_id: str | None = None, limit: int = 50):
    """List recent print jobs."""
    return await list_jobs(printer_id=printer_id, limit=limit)


@router.delete("/print/cancel/{job_id}", tags=["Print"])
async def cancel_job(job_id: str):
    """Cancel a running print job."""
    job = await get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    reg = get_printer(job["printer_id"])
    if reg and job.get("remote_job_id"):
        try:
            await reg.adapter.cancel(job["remote_job_id"])
        except Exception:
            pass
    await update_job(job_id, status="cancelled")
    return {"job_id": job_id, "status": "cancelled"}


# ── /print/stream WebSocket ───────────────────────────────────────────────────
@router.websocket("/print/stream/{job_id}")
async def stream_job(websocket: WebSocket, job_id: str):
    """WebSocket stream of live job progress. Sends JSON events until complete."""
    await websocket.accept()
    import json
    try:
        while True:
            job = await get_job(job_id)
            if not job:
                await websocket.send_json({"error": "Job not found"})
                break
            await websocket.send_text(json.dumps(job))
            if job["status"] in ("complete", "failed", "cancelled"):
                break
            await asyncio.sleep(3.0)
    except WebSocketDisconnect:
        pass
    finally:
        await websocket.close()


# ── /print/gcode download ─────────────────────────────────────────────────────
@router.get("/print/gcode/{job_id}/{filename}", tags=["Print"])
async def download_gcode(job_id: str, filename: str):
    """Download generated G-code file."""
    path = _OUTPUT_DIR / job_id / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail="G-code file not found")
    return FileResponse(str(path), filename=filename, media_type="text/plain")
