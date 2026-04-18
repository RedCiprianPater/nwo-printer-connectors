"""NWO Printer Connectors CLI."""
from __future__ import annotations
import asyncio, os, click
from rich.console import Console
from rich.table import Table
console = Console()

@click.group()
def cli():
    """NWO Robotics Printer Connectors — Layer 3."""

@cli.command()
@click.option("--host", default=None)
@click.option("--port", default=None, type=int)
@click.option("--reload", is_flag=True)
def serve(host, port, reload):
    """Start the printer connector API."""
    import uvicorn
    _host = host or os.getenv("API_HOST", "0.0.0.0")
    _port = port or int(os.getenv("API_PORT", "8002"))
    console.print(f"\n[bold]NWO Printer Connectors[/bold] → http://{_host}:{_port}\n")
    uvicorn.run("src.api.main:app", host=_host, port=_port, reload=reload)

@cli.command()
def printers():
    """List registered printers."""
    from src.adapters.registry import list_printers
    from src.slicer.base import load_profiles
    load_profiles()
    t = Table(title="Registered Printers")
    t.add_column("ID"); t.add_column("Name"); t.add_column("Adapter"); t.add_column("Reachable")
    for p in list_printers():
        t.add_row(p["printer_id"], p["name"], p["adapter_type"],
                  "[green]✓[/green]" if p["reachable"] else "[dim]✗[/dim]")
    console.print(t)

@cli.command()
def profiles():
    """List available slicer profiles."""
    from src.slicer.base import list_profiles, load_profiles
    load_profiles()
    t = Table(title="Printer Profiles")
    t.add_column("ID"); t.add_column("Name"); t.add_column("Slicer")
    t.add_column("Build volume (mm)"); t.add_column("Open source")
    for p in list_profiles():
        vol = " × ".join(str(int(v)) for v in p.build_volume_mm)
        t.add_row(p.id, p.name, p.slicer, vol,
                  "[green]✓[/green]" if p.open_source else "—")
    console.print(t)

@cli.command()
@click.argument("file_path")
@click.option("--printer", "-p", required=True)
@click.option("--quality", "-q", default="quality")
def slice_file(file_path, printer, quality):
    """Slice a mesh file to G-code."""
    asyncio.run(_slice(file_path, printer, quality))

async def _slice(file_path, printer_id, quality):
    from pathlib import Path
    from src.slicer.base import get_profile, load_profiles
    from src.slicer.registry import get_slicer
    load_profiles()
    profile = get_profile(printer_id)
    if not profile:
        console.print(f"[red]No profile for '{printer_id}'[/red]")
        return
    slicer = get_slicer(profile.slicer)
    if not slicer.is_available():
        console.print(f"[red]Slicer '{slicer.slicer_name}' not installed[/red]")
        return
    with console.status(f"Slicing with {slicer.slicer_name}..."):
        result = await slicer.slice(Path(file_path), profile, quality=quality)
    console.print(f"[green]✓[/green] G-code → {result.gcode_path}")
    if result.estimated_time_sec:
        m, s = divmod(result.estimated_time_sec, 60)
        console.print(f"  Estimated time : {m}m {s}s")
    if result.estimated_filament_mm:
        console.print(f"  Filament       : {result.estimated_filament_mm:.0f} mm")

if __name__ == "__main__":
    cli()
