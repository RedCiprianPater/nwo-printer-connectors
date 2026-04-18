"""
Job monitor — tracks print job state and persists to SQLite.
Acts as the state machine for all print jobs.
"""

from __future__ import annotations

import asyncio
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import Column, DateTime, Float, Integer, String, Text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

_DB_URL = os.getenv("JOB_DB_URL", "sqlite+aiosqlite:///./jobs.db")
_engine = create_async_engine(_DB_URL, echo=False)
_SessionLocal = async_sessionmaker(_engine, class_=AsyncSession, expire_on_commit=False)


def _now():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class JobRecord(Base):
    __tablename__ = "jobs"
    id = Column(String, primary_key=True)
    printer_id = Column(String, nullable=False)
    gcode_path = Column(String, nullable=False)
    remote_job_id = Column(String, nullable=True)
    status = Column(String, default="queued")
    progress_pct = Column(Float, default=0.0)
    eta_sec = Column(Integer, nullable=True)
    estimated_time_sec = Column(Integer, nullable=True)
    estimated_filament_mm = Column(Float, nullable=True)
    layer_count = Column(Integer, nullable=True)
    profile_name = Column(String, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)
    completed_at = Column(DateTime, nullable=True)
    extra = Column(Text, default="{}")  # JSON


async def init_db() -> None:
    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def create_job(
    printer_id: str,
    gcode_path: Path,
    profile_name: str | None = None,
    estimated_time_sec: int | None = None,
    estimated_filament_mm: float | None = None,
    layer_count: int | None = None,
) -> str:
    job_id = str(uuid.uuid4())
    async with _SessionLocal() as db:
        job = JobRecord(
            id=job_id,
            printer_id=printer_id,
            gcode_path=str(gcode_path),
            profile_name=profile_name,
            estimated_time_sec=estimated_time_sec,
            estimated_filament_mm=estimated_filament_mm,
            layer_count=layer_count,
        )
        db.add(job)
        await db.commit()
    return job_id


async def update_job(
    job_id: str,
    status: str | None = None,
    progress_pct: float | None = None,
    eta_sec: int | None = None,
    remote_job_id: str | None = None,
    error: str | None = None,
) -> None:
    from sqlalchemy import update
    updates: dict = {"updated_at": _now()}
    if status is not None:
        updates["status"] = status
        if status in ("complete", "failed", "cancelled"):
            updates["completed_at"] = _now()
    if progress_pct is not None:
        updates["progress_pct"] = progress_pct
    if eta_sec is not None:
        updates["eta_sec"] = eta_sec
    if remote_job_id is not None:
        updates["remote_job_id"] = remote_job_id
    if error is not None:
        updates["error"] = error

    async with _SessionLocal() as db:
        await db.execute(
            update(JobRecord).where(JobRecord.id == job_id).values(**updates)
        )
        await db.commit()


async def get_job(job_id: str) -> dict | None:
    from sqlalchemy import select
    async with _SessionLocal() as db:
        row = (await db.execute(select(JobRecord).where(JobRecord.id == job_id))).scalar_one_or_none()
        if not row:
            return None
        return _job_to_dict(row)


async def list_jobs(printer_id: str | None = None, limit: int = 50) -> list[dict]:
    from sqlalchemy import select, desc
    async with _SessionLocal() as db:
        stmt = select(JobRecord).order_by(desc(JobRecord.created_at)).limit(limit)
        if printer_id:
            stmt = stmt.where(JobRecord.printer_id == printer_id)
        rows = (await db.execute(stmt)).scalars().all()
        return [_job_to_dict(r) for r in rows]


def _job_to_dict(row: JobRecord) -> dict:
    return {
        "job_id": row.id,
        "printer_id": row.printer_id,
        "status": row.status,
        "progress_pct": row.progress_pct,
        "eta_sec": row.eta_sec,
        "estimated_time_sec": row.estimated_time_sec,
        "estimated_filament_mm": row.estimated_filament_mm,
        "layer_count": row.layer_count,
        "profile_name": row.profile_name,
        "remote_job_id": row.remote_job_id,
        "error": row.error,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
    }
