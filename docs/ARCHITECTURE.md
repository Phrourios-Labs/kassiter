# Padstack architecture

Status: Phase 0 scaffold, 2026-12-28. This document is the source of truth for boundaries. Features arrive in the order set by `docs/PLAN.md`.

## What Padstack is

A local-first engineering lab in a browser tab. One project document carries a design through prototype, firmware, emulation, real hardware, PCB, enclosure, print and render. One application shell holds the 3D bench, the instruments and an agent that can read the project, see the bench through a camera, talk with the user and call tools.

Two modes are views over the same project:

- **Learn**: guided projects, pin explanations, ghost wiring, checks before power, hints before answers.
- **Lab**: free build, instruments, firmware, diagnostics, repair, exports and wider agent tools.

The modes change UI depth and agent policy. They never own separate data.

## Non-goals

- Padstack does not replace Replicator's solid kernel, print checks or Cycles renders. It calls Replicator.
- Padstack does not replace KiCad. It hands off to KiCad CLI for ERC, DRC, Gerber, Excellon, BOM and placement files.
- Padstack does not host or train models. It calls the lab's local model and speech services.
- Padstack does not require a cloud account, telemetry or an internet connection at runtime.

## Runtime topology

```
desktop browser / phone PWA            (tailnet only, HTTPS from tailscale serve)
        |
        |  /api + /ws  (same origin)
        v
FastAPI on 127.0.0.1:8768              (workstation)
  |-- project store: local project folders, JSON + assets, git-friendly
  |-- agent runtime: tool loop, policy, approvals, audit log
  |-- /api/health, static PWA from web/dist
  |
  |-- llama-swap http://127.0.0.1:9090/v1   fast, agent, coder, vision roles
  |-- Berth gateway                          Halocline 27B dense for images
  |-- Kokoro TTS http://127.0.0.1:8880       sentence audio, CPU
  |-- whisper.cpp (whisper-cli)              16 kHz mono speech to text
  |
  |-- pyserial / esptool / avrdude / OpenOCD / picotool / arduino-cli / PlatformIO
  |-- QEMU (server-side ESP32 first; separate process)
  |-- lab-mcp tools: serial scan and read, captures, scope snapshot, datasheet lookup
  |-- KiCad CLI: ERC, DRC, Gerber, Excellon, BOM, CPL   (separate process)
  `-- Replicator MCP: enclosure solids, print checks, STL/3MF, Cycles stills
```

The browser never talks to a model, compiler, USB device or tool directly. The server owns those connections, so the phone and desktop get the same behaviour and one audit trail.

## Frontend

- React 19, Vite, TypeScript, Three.js with React Three Fiber and drei, Zustand.
- Installable PWA: manifest, icons, service worker for the app shell. API routes stay network-only.
- One Canvas holds the 3D bench. Docks hold parts, inspector, instruments and agent. A command palette comes later.
- Every model and texture is procedural. No remote HDRs (avoid drei `Environment` presets), fonts, icons or images.
- Phone layout is a companion: the 3D scene plus camera, photo capture and voice. Heavy panels collapse.
- Colour, spacing and state live in CSS custom properties. No hard-coded colours in components.

## Server

- Python 3.11+, FastAPI, Uvicorn, pydantic, pyserial.
- Binds `127.0.0.1` by default. `tailscale serve` provides HTTPS and the tailnet-only URL.
- Serves `web/dist` at `/` when present and `/api/*` for data.
- Security headers on every response: CSP with `default-src 'self'`, no framing, camera and microphone limited to self, no referrer.
- Project folders default to the OS data dir via `PADSTACK_DATA`; the store never writes outside a project folder except the app index.

## One project document

A project is a folder. `project.json` is the source of truth; assets live beside it and are referenced, never overwritten.

Draft shape (fields grow with phases, the document id stays stable):

```json
{
  "version": 1,
  "id": "blink-uno",
  "name": "Blink on Uno",
  "mode": "learn",
  "boards": [{"id": "uno-1", "template": "arduino-uno-r3", "position": [0, 0, 0], "rotation": [0, 0, 0]}],
  "parts": [{"id": "led-1", "type": "led", "pins": {"anode": "f12", "cathode": "g12"}}],
  "wires": [{"id": "w-1", "from": "uno-1:D13", "to": "f12", "color": "amber"}],
  "firmware": {"dir": "firmware/", "entry": "main.ino", "language": "arduino"},
  "simulation": {"engine": "avr8js", "last_run": null},
  "attachments": [{"id": "photo-1", "file": "assets/photo-1.jpg", "kind": "board-photo", "taken": "..."}],
  "notes": [],
  "revisions": []
}
```

Rules:

- Views and modes read the same object. An edit is one validated change with undo.
- Attachments keep the original file. Annotations, boxes and labels are layers in the document.
- Findings and agent claims carry `observed`, `inferred` or `unknown`.
- A project exports cleanly without the app: JSON plus assets, with firmware files in plain text.

## Agent runtime

The agent runs in the server. It is a bounded tool loop against a local OpenAI-compatible endpoint, with the project document and selected frames as context.

- Model roles: `fast` for short hints and classification, `agent` or `coder` for tool loops, `vision` (or Berth Halocline dense) for camera and photo frames.
- One active model per session; avoid cold-load churn because a load costs 10 to 150 s.
- Tools are declared with a tier: `read` (always allowed), `propose` (returns a patch the UI can apply), `gated` (needs a human approval and writes an audit entry).
- Proposed edits arrive as structured patches against the project, validated before they land, like Replicator's BuildProgram patches.
- The agent can request a camera frame, highlight pins or parts in the 3D view and draw an overlay on a photo. It cannot call arbitrary shell commands.

Draft tool groups (names settle when implemented):

| Group | Examples | Tier |
|---|---|---|
| Project | read document, read selection, inspect netlist, read notes | read |
| View | highlight part or net, focus camera, draw annotation | propose |
| Sim | run firmware, step simulation, read serial output | read or propose |
| Vision | capture frame, crop and zoom, save annotation layer | read |
| Fabrication | validate netlist, export Gerber set and BOM | gated |
| Hardware | serial scan and read, scope snapshot, capture analyze | read (from lab-mcp) |
| Hardware | flash firmware, erase, supply set, motor or RF | gated |

The hardware layer reuses `hardware-lab/software/lab-mcp` policy: read-only first, gated writes with the exact command shown, refusals tested.

## Vision and voice

- **Sources**: desktop webcam, phone rear camera through the PWA, microscope camera through v4l2 or OBS. All captured in the browser with `getUserMedia` over HTTPS.
- **Frames**: a frame is sent only when the user or agent asks, or at a low rate while Live is on. A visible indicator stays on while capture is active. Frames are kept in memory unless saved to the project.
- **Vision model**: images go to the local `vision` role or Berth Halocline dense. No image leaves the tailnet.
- **Voice input**: push-to-talk first. Audio is recorded in the browser, posted to the server as 16 kHz mono WAV and transcribed with `whisper-cli`. Full-duplex comes later.
- **Voice output**: Kokoro on CPU, streamed by sentence. Keep answers short and lead with the action.
- **Latency**: turn-based conversation is the target for Phase 1. Continuous listening, wake word and barge-in are later work.
- **Annotations**: the model returns structured marks (pin, box, arrow, text) that the UI draws over the 3D view or the photo. The model never draws pixels.

## Emulation and circuit checks

- **AVR** (Uno, Nano, Mega): `avr8js` in a Web Worker. MIT.
- **RP2040 and RP2350** (Pico): `rp2040js` in a Web Worker. MIT.
- **ESP32 family**: Espressif QEMU on the server, bridged over WebSocket for GPIO, serial and console. Separate process, GPL family.
- **Raspberry Pi Linux**: deferred. Multi-GB boot images and heavy emulation do not earn a place in the first versions.
- **Compile**: `arduino-cli` or PlatformIO on the server, offline toolchains where possible.
- **Circuits**: a small DC solver for breadboard checks first (resistors, LEDs, buttons, simple transistors). SPICE-level analog later through `eecircuit-engine` (MIT, ngspice compiled to WASM) if it holds up.
- **Board templates** are data: pin map, power pins, footprint, family and documentation source. Every pin comes from a local datasheet or vendor page, never from memory. First templates: Arduino Uno R3, Raspberry Pi Pico, ESP32 DevKit, Raspberry Pi 4 and 5 (design target, no Linux emulation).

## Hardware bridge

- Boards connect by USB to the workstation, where the server runs. The PWA on a phone controls the session over the tailnet.
- Serial uses pyserial. Build and flash use arduino-cli or PlatformIO, esptool, avrdude, OpenOCD and picotool.
- The agent sees serial output, build logs, captures and scope snapshots through tools. Read-only calls are open; flash, erase and supply changes are gated and audited.
- The workstation install plan lives in `hardware-lab/docs/software-stack.md`. KiCad, PlatformIO, the flashing tools and OrcaSlicer were not installed on workstation at scaffold time.

## Fabrication

- **PCB**: Padstack produces or accepts a netlist, hands layout to KiCad, and calls `kicad-cli` for ERC, DRC, Gerber, Excellon, BOM and CPL. Padstack does not build a browser PCB layout editor in the first phases.
- **Enclosure and print**: Padstack calls Replicator over MCP with board dimensions, mounting holes and connector positions. Replicator returns printable solids, printability checks, STL/3MF and renders. Padstack shows the results inside the project view so the user stays in one application.
- **Rendering**: real-time view for work; Replicator Cycles stills for finished boards and enclosures.
- **Circuit printing**: assume fab-house outputs first (Gerber, Excellon, BOM, CPL), then SVG/PDF for home etching. Milling or conductive ink is out of scope until requested.

## Local-only enforcement

1. No external runtime origins. The page loads only same-origin assets.
2. CSP `default-src 'self'`; `connect-src 'self'`; images limited to self, data and blob.
3. The service worker ignores cross-origin requests and never caches `/api`.
4. Server config lists the only outbound endpoints: llama-swap, Berth, Kokoro and whisper are local; QEMU, KiCad and Replicator are local processes.
5. `scripts/check_local_only.py` scans the built web bundle for URL literals and fails on anything outside a documented inert allowlist. Keep the allowlist empty of runtime origins.
6. No analytics, update pings, error reporting SDKs or remote fonts.

## Decisions

| Date | Decision | Why |
|---|---|---|
| 2026-12-28 | New app, not a Replicator mode | Replicator is a desktop solid-modelling workshop; Padstack is a real-time browser lab. Shared engine stays behind MCP. |
| 2026-12-28 | PWA plus FastAPI | One interface on desktop and phone; server owns USB, compilers, models and files. |
| 2026-12-28 | Python server | Matches lab-mcp, pyserial, Replicator and hardware tooling. |
| 2026-12-28 | Vite over Next.js | Local SPA served by FastAPI; no SSR need; smaller surface. |
| 2026-12-28 | Do not fork Velxio | AGPLv3 and a large unrelated codebase. Use the same MIT emulator libraries. |
| 2026-12-28 | One project document, two modes | Avoids two applications drifting apart. |
| 2026-12-28 | Replicator over MCP for fabrication | Keeps exact solids, print checks and renders in the tool that already proves them. |
| 2026-12-28 | No Raspberry Pi Linux emulation early | Boot images and emulator binaries add weight without serving the first bench loop. |

## Open questions

- Home etching output: SVG/PDF masks, or a KiCad plot preset?
- Which scope/LA hardware will the first diagnostics phase support (`hardware-lab` has a DHO802 and BM235 planned)?
- Should the repo be public (MIT) or private? Dependencies stay permissive either way.
- Where does the production instance live: workstation directly, or a small container on the same host?
