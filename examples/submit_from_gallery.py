"""
Example: fetch a part from Layer 2 gallery and print it on a registered printer.
Full autonomous agent flow — no human in the loop.
"""
import asyncio, httpx, os

GALLERY_URL = os.getenv("GALLERY_URL", "http://localhost:8001")
PRINT_URL   = os.getenv("PRINT_URL", "http://localhost:8002")

async def main():
    async with httpx.AsyncClient(timeout=60.0) as client:
        # 1. Register the printer
        print("Registering printer...")
        r = await client.post(f"{PRINT_URL}/printers/register",
            data={"printer_id": "my-voron", "adapter_type": "moonraker",
                  "name": "Voron 2.4", "url": "http://mainsail.local"})
        print(f"  {r.json()}")

        # 2. Search gallery for a part
        print("\nSearching gallery for servo bracket...")
        r = await client.get(f"{GALLERY_URL}/parts/search",
            params={"q": "servo bracket", "category": "joint", "limit": 1})
        results = r.json()["results"]
        if not results:
            print("No parts found — seed the gallery first"); return
        part = results[0]
        file_url = f"{GALLERY_URL}/parts/{part['id']}/file"
        print(f"  Found: {part['name']} ({part['file_format'].upper()})")

        # 3. Submit print job
        print(f"\nSubmitting to my-voron...")
        r = await client.post(f"{PRINT_URL}/print/submit", json={
            "file_url": file_url,
            "printer_id": "my-voron",
            "profile": "quality",
        })
        job = r.json()
        job_id = job["job_id"]
        print(f"  Job ID: {job_id}")

        # 4. Poll status
        print("\nMonitoring job...")
        for _ in range(10):
            await asyncio.sleep(5)
            r = await client.get(f"{PRINT_URL}/print/status/{job_id}")
            s = r.json()
            print(f"  {s['status']:12} {s['progress_pct']:.0f}%  eta={s['eta_sec']}s")
            if s["status"] in ("complete", "failed", "cancelled"):
                break

if __name__ == "__main__":
    asyncio.run(main())
