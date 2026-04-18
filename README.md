# NWO Robotics — Layer 3: Slicer Pipeline & Printer Connector Mesh

Part of the [NWO Robotics](https://nworobotics.cloud) open platform.

## Overview

Layer 3 converts validated mesh files into G-code and dispatches print jobs
to any connected printer — autonomously, from an agent call.

```
Layer 2 (Parts Gallery)
    │  GET /parts/{id}/file → STL
    ▼
┌────────────────────────────────────────────────────────┐
│            Slicer Pipeline (Layer 3)                   │
│                                                        │
│  STL/3MF ──► Slicer Service ──► G-code                │
│              (PrusaSlicer /      │                     │
│               CuraEngine)        ▼                     │
│                          Printer Adapter               │
│                          ┌──────────────────────┐      │
│                          │ OctoPrint  REST       │      │
│                          │ Moonraker  (Klipper)  │      │
│                          │ Bambu Lab  MQTT       │      │
│                          │ Prusa Connect         │      │
│                          │ Marlin     Serial     │      │
│                          └──────────────────────┘      │
│                                   │                    │
│                          Job Monitor (WebSocket)        │
└────────────────────────────────────────────────────────┘
    │  WS /print/stream → live telemetry
    ▼
Layer 4 (Skill files) / Agent consumer
```

## Features

- **Slicer service** — headless PrusaSlicer CLI and CuraEngine with per-printer profile library
- **Printer adapters** — OctoPrint, Moonraker/Klipper, Bambu Lab (MQTT), Prusa Connect, Marlin serial
- **Open-source printer index** — Voron, RepRap, Rat Rig, HevORT in the profile library so robots can print their own printers
- **Job monitor** — WebSocket stream of live print progress, temperature, ETA
- **REST API** — slice, submit, status, cancel, list printers
- **Agent-first design** — every endpoint is designed to be called by an autonomous agent with no human in the loop

## Quick Start

```bash
docker compose up
```

### Slice a file

```bash
curl -X POST http://localhost:8002/print/slice \
  -F "file=@./bracket.stl" \
  -F "printer_id=voron-2.4" \
  -F "profile=quality"
```

### Submit a print job

```bash
curl -X POST http://localhost:8002/print/submit \
  -H "Content-Type: application/json" \
  -d '{"file_url": "http://localhost:8001/parts/abc123/file", "printer_id": "my-printer", "profile": "quality"}'
```

### Stream job progress

```
ws://localhost:8002/print/stream/{job_id}
```

## Supported Printer Adapters

| Adapter | Protocol | Firmware |
|---|---|---|
| `octoprint` | REST + WebSocket | Any (OctoPrint plugin) |
| `moonraker` | REST + WebSocket | Klipper |
| `bambu` | MQTT (LAN mode) | Bambu Lab proprietary |
| `prusa_connect` | REST | PrusaFirmware (MK4, XL) |
| `marlin_serial` | G-code over USB/TCP | Marlin, Repetier |

## Open-Source Printer Profiles

Layer 3 includes slicer profiles and metadata for these open-source printers
so that agents can autonomously build their own manufacturing infrastructure:

- **Voron 2.4** — CoreXY, 300×300×300mm build volume
- **Voron Trident** — CoreXY, 250×250×250mm
- **Voron 0.2** — CoreXY mini, 120×120×120mm
- **Rat Rig V-Core 3** — CoreXY, up to 500×500×500mm
- **RepRap Mendel** — Cartesian, classic open-source
- **HevORT** — High-speed CoreXY

## API Reference

| Method | Path | Description |
|---|---|---|
| `POST` | `/print/slice` | Slice an STL/3MF to G-code |
| `POST` | `/print/submit` | Submit a print job (slice + send to printer) |
| `GET` | `/print/status/{job_id}` | Get job status |
| `DELETE` | `/print/cancel/{job_id}` | Cancel a job |
| `GET` | `/print/jobs` | List recent jobs |
| `GET` | `/printers/list` | List registered printers |
| `POST` | `/printers/register` | Register a printer |
| `GET` | `/printers/{id}/status` | Live printer status |
| `WS` | `/print/stream/{job_id}` | Live progress WebSocket |
| `GET` | `/profiles/list` | List available slicer profiles |
| `GET` | `/health` | Health check |

## Project Structure

```
nwo-printer-connectors/
├── src/
│   ├── slicer/         # PrusaSlicer + CuraEngine headless wrappers
│   ├── adapters/       # Per-printer protocol adapters
│   ├── api/            # FastAPI app + routes + WebSocket
│   └── monitor/        # Job state machine + progress tracking
├── profiles/           # Slicer profiles per printer model
├── tests/
├── examples/
└── docker-compose.yml
```

## License

MIT
