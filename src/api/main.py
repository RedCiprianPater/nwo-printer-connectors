"""NWO Printer Connectors — FastAPI application."""
from __future__ import annotations
import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from ..monitor.jobs import init_db
from ..slicer.base import load_profiles
from .routes import router

app = FastAPI(
    title="NWO Printer Connectors",
    description="Layer 3 — Slicer pipeline and printer adapter mesh for NWO Robotics.",
    version="0.1.0",
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(router)

@app.on_event("startup")
async def startup():
    await init_db()
    load_profiles()

@app.get("/health", tags=["System"])
async def health():
    return {"status": "ok", "service": "nwo-printer-connectors"}
