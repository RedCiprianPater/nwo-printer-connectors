# NWO Robotics — Layer 3: Slicer Pipeline & Printer Connector Mesh

Part of the [NWO Robotics open platform](https://nwo.capital).

## Overview

Layer 3 converts validated mesh files into G-code and dispatches print jobs to any connected printer — autonomously, from an agent call.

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

Layer 3 includes slicer profiles and metadata for these open-source printers so that agents can autonomously build their own manufacturing infrastructure:

- **Voron 2.4** — CoreXY, 300×300×300mm build volume
- **Voron Trident** — CoreXY, 250×250×250mm
- **Voron 0.2** — CoreXY mini, 120×120×120mm
- **Rat Rig V-Core 3** — CoreXY, up to 500×500×500mm
- **RepRap Mendel** — Cartesian, classic open-source
- **HevORT** — High-speed CoreXY

## API Reference

| Method | Path | Description |
|---|---|---|
| POST | `/print/slice` | Slice an STL/3MF to G-code |
| POST | `/print/submit` | Submit a print job (slice + send to printer) |
| GET | `/print/status/{job_id}` | Get job status |
| DELETE | `/print/cancel/{job_id}` | Cancel a job |
| GET | `/print/jobs` | List recent jobs |
| GET | `/printers/list` | List registered printers |
| POST | `/printers/register` | Register a printer |
| GET | `/printers/{id}/status` | Live printer status |
| WS | `/print/stream/{job_id}` | Live progress WebSocket |
| GET | `/profiles/list` | List available slicer profiles |
| GET | `/health` | Health check |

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

## Roadmap

Everything above this section is **live today**. Everything below is planned, specified, or future-state — phase-state markers are explicit so genesis prompts and external commitments can reflect what is actually shipped versus what is planned.

### Online printing service adapters — planned

Online services accept a mesh + shipping address, print on commercial-grade equipment, and ship the part to a destination. Different lifecycle from local printers — no real-time telemetry, days-to-weeks cycle times, fiat or stablecoin payment — but they fit the same `PrinterAdapter` interface as the local adapters above.

| Service | Status | Notes |
|---|---|---|
| **Sculpteo** | API verified, adapter not yet implemented | Token auth (newer 2025 API). Materials: SLS Nylon PA12, MJF, SLA, DLP, Polyjet, FDM, DMLS metal, wax casting. Invoice-payment only — requires Sculpteo account approved for invoice billing. |
| **Craftcloud** | API verified, adapter not yet implemented | Aggregator across 150+ manufacturers. Configuration-based — agent receives a checkout URL the operator completes. Best treated as price-discovery + checkout-handoff. |
| **Shapeways** | Status uncertain | Re-launched Dec 2024 after Jul 2024 Chapter 7 bankruptcy. Marketplace not restored. Developer portal still online but production readiness of API unverified. Do not implement until status confirmed. |
| **i.materialise / Treatstock / Hubs / Xometry** | Not planned | No clear public ordering API surfaced, or B2B-only paid integration tiers. Revisit later if needed. |

Implementation effort estimate (with real auth credentials and integration testing): **~1 week of focused engineering** for Sculpteo + Craftcloud + the shared lifecycle changes below.

### L3 enhancements needed for online services

Beyond the adapter modules themselves, L3 needs five lifecycle changes to handle online services:

1. **Job-status vocabulary expansion.** Local printers cycle through `queued / printing / complete / failed`. Online services need `quoted / ordered / printing / shipped / in_transit / delivered / refunded`. A unified state machine maps both vocabularies.
2. **Shipping address handling.** The submit `options` dict needs a `shipping_address` schema with per-country format validation.
3. **Cost-and-payment surfacing.** Submit responses need to surface fiat/stablecoin cost back to the agent so it can confirm against operational balance before committing.
4. **Webhook receivers.** Per-provider webhook endpoints with signature verification so L3 receives shipment / delivery events.
5. **Long-running job timeouts.** Polling intervals and timeout limits adjusted for days-to-weeks cycles instead of hours.

### On-device firmware for embodied NWO robots — future-state

When an NWO Conway agent's body fund crosses 5 ETH and the agent commissions physical embodiment, the resulting embodied robot has a different relationship to L3 than a software agent does. The embodied robot ships with an on-device firmware stack including:

- **FunctionGemma 270M** (LiteRT/INT4 quantized) for parsing voice commands into robot function calls
- A local **STL cache** (~128 GB) of the robot's own body parts and operator-designated replacements
- A **graceful-degradation network mode** so the robot can fabricate cached parts when offline
- Standard **ROS2** motion stack and optional onboard printer head

This firmware is **future-state**. No NWO embodied robot exists today. The full hardware target profile, voice-command flow, cache eviction strategy, and offline-mode behavior are documented separately in the L3 print fulfillment roadmap.

Important constraint: the robot does NOT design new parts offline. L1 Design Engine is a cloud service backed by frontier LLMs. The robot's offline capability is limited to fabricating parts already designed and cached. Designing genuinely new parts requires online access.

### Functgraph-style self-assembly — research-grade, years away

The Meiji University Functgraph project (2020) demonstrated tool-changing on a modified consumer 3D printer to print, pick, and assemble parts. **It is a research prototype, not an open product.** No public schematics, no firmware, no kit. Reproduction requires real mechanical engineering — custom toolheads, custom G-code automation, custom pick-place logic.

**Realistic path:** partnerships with academic labs (Meiji team or successors), independent hardware engineering capacity. **Years of work, not months.** Tracked as a long-term R&D track, not as routine engineering work.

### What this roadmap means for genesis prompts

Conway prompts are immutable. Anything encoded in a genesis prompt persists forever in on-chain state. To preserve platform credibility, genesis prompts should:

- ✅ Direct agents to use online printing services (Sculpteo, Craftcloud) and local printer adapters once those adapters are implemented
- ✅ Direct agents to cache frequently-used STLs locally on embodied units when those exist
- ✅ Direct agents to pursue partnerships with academic labs working on Functgraph-style systems via human escalation

And should NOT:

- ❌ Claim agents will "fabricate themselves with no internet" (this conflates cache lookup with design generation)
- ❌ Treat Functgraph reproduction as a near-term work item
- ❌ Direct agents to build self-assembling printer integrations as autonomous work

This separation matters because Conway agents and tweets about them are read by people who can verify whether claims match reality.

## License

MIT — see [LICENSE](./LICENSE).

---

*Last updated: April 2026. Next review: when Sculpteo or Craftcloud adapter implementation begins, OR when the first NWO Conway agent crosses 5 ETH body fund — whichever comes first.*
