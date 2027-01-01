# Kassiter: rules for agents and contributors

Kassiter is a local-first engineering lab in the browser: one project document from breadboard to firmware, emulation, real hardware, PCB, enclosure, print and render. A local agent sees the bench through a camera and talks with the user. Read `docs/ARCHITECTURE.md` and `docs/PLAN.md` before changing direction.

## Commands

```sh
./scripts/check.sh                                # server tests + web typecheck, build and local-only check
PYTHONPATH=server python3 -m pytest -q server/tests
PYTHONPATH=server python3 -m uvicorn kassiter_server.main:app --host 127.0.0.1 --port 8768
npm --prefix web run dev                          # http://127.0.0.1:5173, proxies /api to 8768
npm --prefix web run build
npm --prefix web run check:blink                  # run avr8js Blink image, assert PB5 toggles
python3 web/src/firmware/build_blink.py --check   # verify generated Blink HEX is current
python3 tools/make_icons.py                       # regenerate PWA icons
python3 scripts/check_local_only.py               # fail on external URL literals in web/dist
```

On the server copy `deploy/kassiter.env.example` to `deploy/kassiter.env` and install `deploy/kassiter.service` as a user unit.

## Map

| Path | Owns |
|---|---|
| `server/kassiter_server/uno_r3.json` | the only source of Uno R3 positions, in mm; used by the bench, PCB and casing. Never copy its numbers into code |
| `server/kassiter_server/main.py` | FastAPI app, security headers, health, circuit check route, static PWA mount |
| `server/kassiter_server/config.py` | loopback defaults, paths and local service settings (`KASSITER_*` env) |
| `server/kassiter_server/origin_guard.py` | refuses unknown host names and other websites |
| `server/kassiter_server/store.py` | project folders, atomic JSON saves, revisions, firmware files, assets, annotations, chat, optional casing record |
| `server/kassiter_server/archive.py` | validated project archive export and import |
| `server/kassiter_server/api_projects.py` | project, asset, annotation, chat and archive routes |
| `server/kassiter_server/boards.py`, `modules.py`, `breadboards.py` | board pin data, bench module catalog (`modules/*.json`), 600-point and 400-point breadboard geometry |
| `server/kassiter_server/circuit.py` | net extraction, DC solver, diagnostics, module checks, probes, lesson dispatch |
| `server/kassiter_server/lessons.py` | five solver-graded DC lessons |
| `server/kassiter_server/instruments.py`, `api_instruments.py` | voltage, current, power, resistance, continuity API |
| `server/kassiter_server/fabrication.py`, `api_fabrication.py` | deterministic netlist, BOM CSV and build-sheet Markdown |
| `server/kassiter_server/build_steps.py`, `api_build.py` | guided build steps JSON, Markdown export and routes |
| `server/kassiter_server/mcp_server.py` | read-only MCP endpoint at `POST /mcp` |
| `server/kassiter_server/firmware_compile.py`, `api_firmware.py` | arduino-cli compile endpoint |
| `server/kassiter_server/pcb.py`, `pcb_tscircuit.py`, `api_pcb.py` | Uno shield spec, tscircuit TSX and cached tsci exports |
| `server/kassiter_server/mechanical.py`, `api_mechanical.py` | Replicator BuildProgram, casing package validation, fit review |
| `server/kassiter_server/readiness.py`, `api_readiness.py` | combined build review |
| `server/kassiter_server/hardware.py`, `api_hardware.py` | serial port scan and read-only bench-probe compare |
| `server/kassiter_server/agent.py` | bounded local model tool loop and frame-request sessions |
| `server/kassiter_server/voice.py` | whisper-cli transcription and Kokoro speech client |
| `server/kassiter_server/api_agent.py` | agent chat and voice HTTP routes |
| `web/src/App.tsx` | application shell, project name, mode switch, stage controls, undo keys |
| `web/src/scene/` | procedural Three.js bench: textured boards, 600/400-point breadboard, parts, modules on the mat, wires, lighting, highlights, focus, camera fit |
| `web/src/schematic.ts` | deterministic SVG schematic layout, part symbols and module blocks |
| `web/src/state/` | Zustand project state, autosave, undo/redo, runtime outputs, agent actions, patch ops |
| `web/src/modules/catalog.ts` | loads the server module JSON into the browser; Vite strips source URLs from the bundle |
| `web/src/firmware.ts` | Blink Intel HEX, avr8js simulation, D13 runtime override support |
| `web/src/firmware/` | bare-metal Blink source, deterministic HEX generator and README |
| `web/src/components/` | project list, exports, build review, lesson, parts, inspector, diagnostics, meter, schematic, hardware, PCB, casing, firmware, agent, photo panels |
| `web/src/media.ts` | image resize, camera frame capture, 16 kHz mono WAV encoding |
| `web/public/` | PWA manifest, service worker, icons |
| `firmware/esp32-bench-probe/` | ESP32 serial bench-probe sketch (not compiled in this repo) |
| `deploy/` | systemd user unit and environment template |
| `docs/ARCHITECTURE.md` | system boundaries and decisions |
| `docs/PLAN.md` | phases and proof checks |
| `docs/PHASE1_SPEC.md` | Phase 1 contract: document shape, anchors, store API, solver output, agent API |
| `docs/PCB.md`, `docs/CASING.md`, `docs/HARDWARE.md`, `docs/MCP.md` | board export, casing package, bench-probe protocol, MCP tools and limits |
| `docs/REFERENCES.md`, `docs/RESEARCH.md` | prior art, licences, annotated research and design implications |
| `docs/BRAND.md` | name, tokens, visual rules |

## Contributing

The project is Apache-2.0. Work on a feature branch and open a pull request; do not push to `main`. Do not commit private host names, home paths, keys or project data. Commits carry no AI attribution.

## Invariants

1. **Local only.** The server binds loopback. Runtime calls go only to same-origin endpoints and the local model, speech and lab services named in `docs/ARCHITECTURE.md`. No CDN, remote font, remote HDR, analytics or cloud model. A test must fail on any new external origin.
2. **One project document.** Learn, Lab, simulation, repair and fabrication read and write the same project. A mode is a UI and agent-policy view, never a second store.
3. **No copied code from restricted projects.** `DhananiParita/Robotics-Lab` has no licence and `davidmonterocrespo24/velxio` is AGPLv3. Use them for behaviour and architecture lessons only. Every dependency must be MIT, BSD or Apache-2.0, or run as a separate external process (QEMU, KiCad).
4. **The model proposes, code checks.** Numbers and checks come from solvers, measurements and local datasheets. Findings are marked observed, inferred or unknown.
5. **Physical actions are gated.** Flashing, erasing, supply changes and anything that moves or heats need explicit human approval and an audit entry. Read-only tools come first. Do not add a tool that bypasses the gate.
6. **The agent never touches the GPU directly.** It calls a local model server over its endpoint. One model job at a time.
7. **Procedural geometry first.** Parts and boards are built in code. No downloaded model files, textures or remote assets.
8. **Check every claim.** Run `./scripts/check.sh` and report the real output. If a feature is not wired, the UI says so.

## Current state (working build, 2026-12-31)

The interactive bench, project store with undo and autosave, structured DC diagnostics, virtual meter, five solver-graded lessons, live schematic, firmware source compile with `arduino-cli` and Blink simulation in `avr8js`, local agent tool loop, camera frame request, push-to-talk STT, Kokoro TTS endpoint, photo upload with annotations, project archives, Uno shield PCB exports through `tscircuit`, Replicator casing generation and import review, build readiness, serial bench probe, PWA and tailnet deployment exist. Version 0.6.0 adds the Arduino Nano board, four bench parts (ceramic and electrolytic capacitors, diodes, buzzers), guided build steps with a printable Build panel, and a read-only local MCP endpoint. Version 0.7.0 adds three ESP32-S3 boards: Seeed XIAO ESP32S3, LilyGo T-Display S3 AMOLED and ESP32-S3 N16R8. Version 0.8.0 adds 25 bench modules on the mat with supply and logic checks, `<moduleId>:<pin>` jumper anchors, a 400-point breadboard option and a `list_modules` MCP tool. Automated tests and headless browser checks cover desktop and phone layouts. Physical touch, camera and microphone hardware, live model turns, ESP32 bench-probe hardware and test prints remain unverified. KiCad ERC/DRC, live Replicator MCP editing, RP2040 and ESP32 emulation are not built, and the UI does not claim they are.
