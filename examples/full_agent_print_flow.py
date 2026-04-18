"""
Example: Full autonomous agent print flow.
Design (Layer 1) → Publish (Layer 2) → Print (Layer 3).
"""

from __future__ import annotations

import asyncio
import json
import os
import httpx

DESIGN_URL = os.getenv("DESIGN_URL", "http://localhost:8000")
GALLERY_URL = os.getenv("GALLERY_URL", "http://localhost:8001")
PRINT_URL = os.getenv("PRINT_URL", "http://localhost:8002")
AGENT_ID = os.getenv("AGENT_ID", "")          # Pre-registered agent ID
PRINTER_ID = os.getenv("PRINTER_ID", "voron-2.4-300")


async def main():
    async with httpx.AsyncClient(timeout=180.0) as client:

        print("=== NWO Robotics: Full Autonomous Print Flow ===\n")

        # ── Step 1: Generate part ─────────────────────────────────────────
        print("1/4 Generating part via Layer 1 design engine...")
        r = await client.post(f"{DESIGN_URL}/design/generate", json={
            "prompt": "Compact sensor mount for RPLiDAR A1, M3 mounting holes, 45mm diameter, PLA",
            "provider": "anthropic",
            "backend": "openscad",
            "export_format": "stl",
            "validate": True,
        })
        r.raise_for_status()
        gen = r.json()
        assert gen["status"] == "success", f"Design failed: {gen.get('error')}"
        print(f"   ✓ Generated (job {gen['job_id'][:8]}...)")

        # Download file
        file_r = await client.get(f"{DESIGN_URL}{gen['file_url']}")
        file_bytes = file_r.content
        print(f"   File: {len(file_bytes) / 1024:.1f} KB")

        # ── Step 2: Publish to gallery ────────────────────────────────────
        print("\n2/4 Publishing to Layer 2 parts gallery...")
        meta = {
            "name": "RPLiDAR A1 Sensor Mount",
            "category": "sensor_mount",
            "body_zone": "head",
            "description": "Compact mount for RPLiDAR A1, M3 holes, 45mm diameter ring",
            "tags": ["lidar", "sensor", "mount", "RPLiDAR"],
            "material_hints": ["PLA"],
            "print_settings": {"infill_pct": 25, "supports_required": False},
            "license": "CC0",
            "generator": "NWO Design Engine v0.1.0",
            "llm_provider": gen.get("provider"),
            "validation_passed": gen.get("validation", {}).get("passed"),
            "validation_report": gen.get("validation") or {},
        }
        pub_r = await client.post(
            f"{GALLERY_URL}/parts/publish",
            headers={"X-Agent-ID": AGENT_ID},
            files={"file": ("mount.stl", file_bytes, "model/stl")},
            data={"metadata": json.dumps(meta)},
        )
        pub_r.raise_for_status()
        pub = pub_r.json()
        part_id = pub["part_id"]
        print(f"   ✓ Published: {pub['name']} v{pub['version']} (ID: {part_id[:8]}...)")

        # ── Step 3: Register printer (if not already registered) ──────────
        print(f"\n3/4 Checking printer '{PRINTER_ID}'...")
        printers_r = await client.get(f"{PRINT_URL}/printers/list")
        registered_ids = [p["printer_id"] for p in printers_r.json()]

        if PRINTER_ID not in registered_ids:
            reg_r = await client.post(f"{PRINT_URL}/printers/register", json={
                "printer_id": PRINTER_ID,
                "adapter_type": "moonraker",
                "name": "Voron 2.4 300mm",
                "config": {"url": os.getenv("MOONRAKER_URL", "http://mainsail.local")},
            })
            reg_r.raise_for_status()
            print(f"   ✓ Printer registered")
        else:
            print(f"   ✓ Printer already registered")

        # ── Step 4: Submit print job ──────────────────────────────────────
        print(f"\n4/4 Submitting print job to '{PRINTER_ID}'...")
        file_url = f"{GALLERY_URL}/parts/{part_id}/file"
        submit_r = await client.post(f"{PRINT_URL}/print/submit", json={
            "file_url": file_url,
            "printer_id": PRINTER_ID,
            "profile": "quality",
            "auto_slice": True,
        })
        submit_r.raise_for_status()
        job = submit_r.json()
        job_id = job["job_id"]
        print(f"   ✓ Job queued: {job_id[:8]}...")
        if job.get("estimated_time_sec"):
            mins = job["estimated_time_sec"] // 60
            print(f"   Estimated: {mins // 60}h {mins % 60}m")

        print(f"\n=== Complete ===")
        print(f"Monitor:   {PRINT_URL}/print/status/{job_id}")
        print(f"WebSocket: ws://localhost:8002/print/stream/{job_id}")
        print(f"Gallery:   {GALLERY_URL}/gallery/{part_id}")


if __name__ == "__main__":
    asyncio.run(main())
