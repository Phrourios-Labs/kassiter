# Padstack architecture

Status: Phase 2 in progress, 2026-12-29. Phase 1 built the bench and agent (2026-12-28); firmware sketch files with Blink `avr8js` simulation, fabrication exports, the UI polish pass and the 3D bench visual pass landed on 2026-12-29. This document is the source of truth for boundaries. Features arrive in the order set by `docs/PLAN.md`. The exact Phase 1 data, store, solver and agent contract is in `docs/PHASE1_SPEC.md`.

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
FastAPI on 127.0.0.1:8768              (workstation, user unit padstack.service)
  |-- project store: projects/<id>/{project.json, assets/, chat.json}, atomic writes
  |-- circuit solver: nets, DC analysis, warnings, blink lesson progress
  |-- agent runtime: bounded tool loop, frame-request sessions, visible chat log
  |-- /api/health, /api/circuit/check, static PWA from web/dist
  |
  |-- llama-swap http://127.0.0.1:9090/v1   agent role (and vision role) via env config
  |-- Kokoro TTS https://gpu-host.example.ts.net:8880   sentence audio, CPU, via env
  |-- whisper-cli /usr/bin/whisper-cli      CPU only (-ng), 16 kHz mono WAV input
  |
  |-- pyserial / esptool / avrdude / OpenOCD / picotool / arduino-cli / PlatformIO   (not built)
  |-- QEMU (server-side ESP32 first; separate process)                                (not built)
  |-- lab-mcp tools: serial scan and read, captures, scope snapshot, datasheet lookup (not built)
  |-- KiCad CLI: ERC, DRC, Gerber, Excellon, BOM, CPL   (separate process)            (not built)
  `-- Replicator MCP: enclosure solids, print checks, STL/3MF, Cycles stills          (not built)
```

The browser never talks to a model, compiler, USB device or tool directly. The server owns those connections, so the phone and desktop get the same behaviour and one audit trail.

## Frontend

- React 19, Vite, TypeScript, Three.js with React Three Fiber and drei, Zustand.
- Installable PWA: manifest, icons, service worker for the app shell. API routes stay network-only.
- One Canvas holds the 3D bench: procedural Uno R3 with silkscreen pin labels, breadboard with 600 terminal holes and four 50-hole rails, parts tray with resistors, LEDs and a pushbutton, wire drawing to holes and board pins, part move/select/inspect, LED lighting from the solver, agent highlight/focus labels and camera target panning. A 2026-12-29 pass added procedural canvas textures, detailed board and breadboard geometry, local materials, lighting, contact shadows and aspect-aware camera framing.
- Docks hold projects and exports plus the guided lesson and parts on the left; inspector, firmware sketchbook, diagnostics, agent, camera/voice controls and photos sit in the right dock. Under 980 px the page stacks into one scrollable mobile companion with the bench first, 40 px touch targets and safe-area padding.
- Every model and texture is procedural. No remote HDRs (avoid drei `Environment` presets), fonts, icons or images. Illumination uses local lights plus a PMREM environment built from Three's local `RoomEnvironment`.
- Colour, spacing and state live in CSS custom properties. No hard-coded colours in components.
- Zustand holds one project document plus view state: active tool, selection, hover, highlight/focus, agent transcript, undo/redo stacks and autosave state. Edits are debounced saves with `expected_revision` conflict detection.

## Server

- Python 3.11+, FastAPI, Uvicorn, pydantic, httpx, python-multipart, pyserial.
- Binds `127.0.0.1` by default (port 8768; 8765 is taken by Repograph on devbox). `tailscale serve` provides HTTPS and the tailnet-only URL. On workstation a user systemd unit reads `deploy/padstack.env`.
- Serves `web/dist` at `/` when present and `/api/*` for data.
- Modules: `store.py` (project folders, revisions, firmware files, assets, annotations, chat), `api_projects.py`, `boards.py` (Uno pin map), `circuit.py` (nets, nodal DC solver, warnings, blink lesson), `fabrication.py` (netlist, BOM, build sheet), `api_fabrication.py` (export routes), `agent.py` (tool loop, frame sessions), `voice.py` (whisper-cli and Kokoro client), `api_agent.py` (chat and voice routes), `main.py` (app, headers, health, `/api/circuit/check`).
- Security headers on every response: CSP with `default-src 'self'`, no framing, camera and microphone limited to self, no referrer.
- Project folders default to `~/.local/share/padstack` via `PADSTACK_DATA`; the store never writes outside a project folder. Chat transcripts live in `chat.json` beside `project.json`.

## One project document

A project is a folder. `project.json` is the source of truth; assets live beside it and are referenced, never overwritten.

Actual shape (see `docs/PHASE1_SPEC.md` for the full contract):

```json
{
  "version": 1,
  "id": "blink-on-uno-a1b2",
  "name": "Blink on Uno",
  "mode": "learn",
  "lesson": "blink-uno",
  "created_at": "2026-12-28T22:00:00Z",
  "updated_at": "2026-12-28T22:00:00Z",
  "revision": 1,
  "boards": [{"id": "uno-1", "template": "arduino-uno-r3", "position": [-8.4, 0, -4.6], "rotation": [0, 0.28, 0]}],
  "parts": [{"id": "r1", "kind": "resistor", "name": "R1", "value": 220, "pins": {"a": "e14", "b": "e18"}}],
  "wires": [{"id": "w1", "from": "uno-1:D13", "to": "e14", "color": "amber"}],
  "bench": {"power": false, "outputs": {"D13": "high"}},
  "firmware": {"entry": "main.ino", "files": [{"path": "main.ino", "content": "// Blink on Uno ..."}]},
  "attachments": [{"id": "att-a1b2c3d4", "file": "assets/att-a1b2c3d4.png", "kind": "board-photo", "mime": "image/png", "bytes": 1234, "sha256": "...", "created_at": "...", "annotations": []}],
  "notes": []
}
```

Rules:

- Views and modes read the same object. An edit is one validated change with undo in the browser, then a debounced save with `expected_revision`; a mismatch returns 409 with the server document.
- The web UI keeps undo snapshots in memory. The server keeps revision fields but no per-edit diff log yet.
- Attachments keep the original file. Annotations, boxes, pins, arrows and labels are normalized 0..1 layers in the document. Agent marks carry `source: "agent"` and an `observed`, `inferred` or `unknown` label.
- Chat transcript is visible messages only (`chat.json`): user and assistant text, capped at 200 messages and 8,000 characters each. Internal tool calls are not persisted.
- Agent patch proposals are on-screen only until the user clicks Apply; Apply runs the validated ops in the browser with undo and autosave.
- A project exports cleanly without the app: JSON plus assets. Firmware source files are stored as text in `firmware.files`; `firmware` is optional for old projects and picked up as a default on open. Source compilation is not built yet.

## Agent runtime

The agent runs in the server (`agent.py`). It is a bounded (6-step) tool loop against a local OpenAI-compatible endpoint, with the project summary, recent visible transcript and an optional camera or photo frame.

- Model roles: `agent` for tool loops and `vision` for turns with an image; set by `PADSTACK_AGENT_MODEL` and `PADSTACK_VISION_MODEL`. On the lab llama-swap config both aliases resolve to the Halocline A3B console. The server never loads a model itself.
- One active model per session; avoid cold-load churn because a load costs 10 to 150 s.
- Tools are declared server-side and validated before they become UI actions:

| Tool | Tier | Effect |
|---|---|---|
| `read_project` | read | Returns project document and latest circuit check |
| `check_circuit` | read | Returns warnings, currents, supply, nets and lesson progress |
| `highlight` | propose view | Marks an anchor, part, wire or net in the 3D view |
| `focus` | propose view | Highlights a target and pans the camera target toward it |
| `request_camera_frame` | read request | Stops the loop and asks the browser for one frame; a follow-up request with `resume_frame` continues the turn |
| `annotate_photo` | propose view | Adds normalized marks to an attachment; the UI stores them with undo |
| `propose_patch` | propose edit | Returns structured ops (`add_part`, `move_part`, `remove_part`, `add_wire`, `remove_wire`, `set_power`, `set_output`, `swap_led_pins`); the UI applies them only after Apply |

- The agent cannot call arbitrary shell commands, edit files, flash hardware or change the project directly. Gated hardware tools from `hardware-lab/software/lab-mcp` arrive with USB support, using the same policy: read-only first, gated writes with the exact command shown, refusals tested, audit entries.
- Pending camera-frame conversations live in server memory for the session id (capped at 16), so a restart drops an unfinished frame request; the visible transcript is saved per project.
- When the local model endpoint is down or returns an error, the API returns 503 with a plain message and no fabricated reply.

## Vision and voice

- **Sources**: desktop webcam, phone rear camera through the PWA, microscope camera through v4l2 or OBS. All captured in the browser with `getUserMedia` over HTTPS. The camera preview has an explicit LIVE indicator.
- **Frames**: a frame is sent when the user asks (See bench or a message while the camera is active) or when the agent requests one and the client resumes with it. Frames are kept in memory and resized to 1024 px max JPEG; they are not stored in the project unless uploaded as a photo.
- **Vision model**: image turns call the configured `vision` role, local only. On the lab llama-swap config it resolves to the same Halocline A3B console as `agent`. No image leaves the tailnet.
- **Voice input**: push-to-talk. The browser records, decodes, resamples and encodes 16 kHz mono 16-bit WAV (`web/src/media.ts`), then posts it to `/api/voice/transcribe`. The server runs `whisper-cli -nt -np -l en -ng -m <model>` on CPU with a 120 s timeout. Errors are 400 (bad audio), 503 (binary or model missing) and 502 (whisper failure).
- **Voice output**: `/api/voice/speak` posts to the configured Kokoro OpenAI-compatible `/v1/audio/speech` endpoint (MP3 by default) and returns audio bytes; an unreachable service returns 503 with a plain reason. The browser plays the blob when `Speak replies` is on and strips markdown before speaking.
- **Latency**: turn-based conversation is the Phase 1 target. Continuous listening, wake word and barge-in are later work.
- **Annotations**: the model returns structured marks (box, pin, arrow, text) with normalized coordinates; the UI draws them over the photo and stores them in the project. The model never draws pixels. Users can remove marks or upload photos from a phone camera input.

## Emulation and circuit checks

- **Circuits (Phase 1, built)**: a pure-Python DC solver in `circuit.py`. Union-find nets over terminal strips, four rails, Uno pins and wires; nodal analysis with Gaussian elimination for resistors, LEDs (color Vf plus series resistance) and buttons; 5 V source (0.1 ohm) and 3V3 source (0.2 ohm), D2-D13 outputs with 25 ohm series resistance, high-Z when absent. Reports short between 5V and GND even unpowered, overcurrent (over 500 mA supply or 30 mA LED), dim LED (under 1 mA), LED/resistor/button currents, supply currents, nets and the six-step Blink on Uno lesson check.
- **Emulation (partial, built 2026-12-29)**: the firmware sketchbook stores sketch files in the project and edits them with undo and autosave. Run loads a built-in bare-metal ATmega328P Blink Intel HEX generated by `web/src/firmware/build_blink.py` into `avr8js` (`CPU` plus `AVRIOPort`), runs 16 MHz time in 16 ms interval batches capped at 40 ms, watches PORTB bit 5 (D13) and feeds that state to the bench through a browser runtime output override. It never forces bench power on, and the override is not saved to the project or undo stack. `npm --prefix web run check:blink` proves PB5 toggles high, low, high at one-second intervals. Source edits are saved but not compiled; a fixed built-in image runs. RP2040/RP2350 (`rp2040js`), Raspberry Pi Linux and multi-board emulation are not built.
- **Compile (Phase 2, not built)**: `arduino-cli` or PlatformIO on the server, offline toolchains where possible. The current Blink image is hand-assembled bare metal because no AVR linker is installed; this is not general source compilation.
- **Board templates**: `arduino-uno-r3` pin data and 3D geometry exist. Pico, ESP32 DevKit, Nano, Mega, C3/S3 and Pi 4/5 pin maps come in Phase 2 from local datasheets; none are claimed now.
- **ESP32** with Espressif QEMU on the server bridged over WebSocket is not built.
- **SPICE-level analog** through `eecircuit-engine` (MIT) is a later option if the DC solver is not enough.

## Hardware bridge

- Boards connect by USB to the workstation, where the server runs. The PWA on a phone controls the session over the tailnet.
- Serial uses pyserial. Build and flash use arduino-cli or PlatformIO, esptool, avrdude, OpenOCD and picotool.
- The agent sees serial output, build logs, captures and scope snapshots through tools. Read-only calls are open; flash, erase and supply changes are gated and audited.
- The workstation install plan lives in `hardware-lab/docs/software-stack.md`. KiCad, PlatformIO, the flashing tools and OrcaSlicer were not installed on workstation at scaffold time.

## Fabrication

- **Handoff exports (partial, built 2026-12-29)**: pure-Python `fabrication.py` builds a deterministic netlist JSON, BOM CSV and build-sheet Markdown from the project and the circuit solver's nets. Routes are `GET /api/projects/{id}/export/netlist.json`, `bom.csv` and `build-sheet.md`; missing projects return the JSON 404 envelope. The Exports panel flushes pending saves before download. Exports include solver warnings and the note that Padstack did not run electrical sign-off.
- **PCB**: Padstack produces or accepts a netlist, hands layout to KiCad, and calls `kicad-cli` for ERC, DRC, Gerber, Excellon, BOM and CPL. KiCad handoff and `kicad-cli` calls are not built yet. Padstack does not build a browser PCB layout editor in the first phases.
- **Enclosure and print**: Padstack calls Replicator over MCP with board dimensions, mounting holes and connector positions. Replicator returns printable solids, printability checks, STL/3MF and renders. Padstack shows the results inside the project view so the user stays in one application.
- **Rendering**: real-time view for work; Replicator Cycles stills for finished boards and enclosures.
- **Circuit printing**: assume fab-house outputs first (Gerber, Excellon, BOM, CPL), then SVG/PDF for home etching. Milling or conductive ink is out of scope until requested.

## Local-only enforcement

1. No external runtime origins. The page loads only same-origin assets.
2. CSP `default-src 'self'`; `connect-src 'self'`; images limited to self, data and blob.
3. The service worker ignores cross-origin requests and never caches `/api`.
4. Server config lists the only outbound endpoints: llama-swap, Kokoro and whisper are local or tailnet; QEMU, KiCad and Replicator are local processes when built. Settings come from `PADSTACK_*` env; the browser never receives service URLs.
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
| 2026-12-28 | Phase 1 port 8768 | 8765 is already used by Repograph on devbox. |
| 2026-12-28 | Project JSON folder plus assets and chat.json | Human-readable, easy to back up, one folder per project; atomic replace avoids torn writes. |
| 2026-12-28 | Agent proposes edits as ops; browser applies with undo | The model cannot mutate the document or call shell; each change stays reversible and visible. |
| 2026-12-28 | Camera frame request stored in server memory per session | Avoids holding a model connection open across the user's camera permission gesture; unfinished requests drop on restart. |
| 2026-12-28 | STT CPU-only (`whisper-cli -ng`) | Keeps speech recognition off the single GPU and away from model VRAM; short clips transcribe in a few seconds. |
| 2026-12-28 | Tailscale serve on port 8768; user systemd unit on workstation | Tailnet-only HTTPS is needed for phone camera and microphone; no public exposure. |
| 2026-12-29 | Firmware stored as optional `firmware.files` in the project document | One project document; old projects still load; no filesystem paths or compiler side effects yet. |
| 2026-12-29 | Built-in Blink image encoded by a checked-in Python generator | Host has clang/llvm-mc for AVR but no AVR linker; deterministic encoding plus avr8js timing proves PB5 toggles. |
| 2026-12-29 | Simulation D13 output is a runtime override, not saved or undoable | Avoids undo/autosave churn at 1 Hz while the bench solver still sees the live pin state. |
| 2026-12-29 | Fabrication exports are deterministic pure Python | Reuses solver nets and needs no new dependency; useful handoff before KiCad integration. |
| 2026-12-29 | Local `RoomEnvironment` PMREM instead of drei `Environment` | Removes drei HDRI preset URLs from the bundle; local-only scan is clean. |

## Open questions

- Home etching output: SVG/PDF masks, or a KiCad plot preset?
- Which scope/LA hardware will the first diagnostics phase support (`hardware-lab` has a DHO802 and BM235 planned)?
- Should the repo be public (MIT) or private? Dependencies stay permissive either way.
- Production instance is currently `/home/user/projects/padstack` on workstation as a user unit; move it to a container later only if isolation needs it.
- Kokoro TTS depends on gpu-host being online; add a fallback local CPU voice or accept the clear 503 until gpu-host is up.
