# Padstack: rules for agents and contributors

Padstack is a local-first engineering lab in the browser: one project document from breadboard to firmware, emulation, real hardware, PCB, enclosure, print and render. A local agent sees the bench through a camera and talks with the user. Read `docs/ARCHITECTURE.md` and `docs/PLAN.md` before changing direction.

## Commands

```sh
./scripts/check.sh                                # server tests + web typecheck, build and local-only check
PYTHONPATH=server python3 -m pytest -q server/tests
PYTHONPATH=server python3 -m uvicorn padstack_server.main:app --host 127.0.0.1 --port 8768
npm --prefix web run dev                          # http://127.0.0.1:5173, proxies /api to 8768
npm --prefix web run build
npm --prefix web run check:blink                  # run avr8js Blink image, assert PB5 toggles
python3 web/src/firmware/build_blink.py --check   # verify generated Blink HEX is current
python3 tools/make_icons.py                       # regenerate PWA icons
python3 scripts/check_local_only.py               # fail on external URL literals in web/dist
```

On the server copy `deploy/padstack.env.example` to `deploy/padstack.env` and install `deploy/padstack.service` as a user unit.

## Map

| Path | Owns |
|---|---|
| `server/padstack_server/main.py` | FastAPI app, security headers, health, circuit check route, static PWA mount |
| `server/padstack_server/config.py` | loopback defaults, paths and local service settings (`PADSTACK_*` env) |
| `server/padstack_server/store.py` | project folders, atomic JSON saves, revisions, firmware files, assets, annotations, chat |
| `server/padstack_server/api_projects.py` | project, asset, annotation and chat routes |
| `server/padstack_server/boards.py` | board pin data (`arduino-uno-r3`) |
| `server/padstack_server/circuit.py` | net extraction, DC solver, warnings, blink lesson progress |
| `server/padstack_server/fabrication.py` | deterministic netlist, BOM CSV and build-sheet Markdown from solver nets |
| `server/padstack_server/api_fabrication.py` | export download routes |
| `server/padstack_server/agent.py` | bounded local model tool loop and frame-request sessions |
| `server/padstack_server/voice.py` | whisper-cli transcription and Kokoro speech client |
| `server/padstack_server/api_agent.py` | agent chat and voice HTTP routes |
| `web/src/App.tsx` | application shell, project name, mode switch, stage controls, undo keys |
| `web/src/scene/` | procedural Three.js bench: textured Uno, breadboard, parts, wires, lighting, highlights, focus, camera fit |
| `web/src/state/` | Zustand project state, autosave, undo/redo, runtime outputs, agent actions, patch ops |
| `web/src/firmware.ts` | Blink Intel HEX, avr8js simulation, D13 runtime override support |
| `web/src/firmware/` | bare-metal Blink source, deterministic HEX generator and README |
| `web/src/components/` | project list, exports, lesson, parts tray, inspector, diagnostics, firmware sketchbook, agent panel, photo panel |
| `web/src/media.ts` | image resize, camera frame capture, 16 kHz mono WAV encoding |
| `web/public/` | PWA manifest, service worker, icons |
| `deploy/` | systemd user unit and environment template for workstation |
| `docs/ARCHITECTURE.md` | system boundaries and decisions |
| `docs/PLAN.md` | phases and proof checks |
| `docs/PHASE1_SPEC.md` | Phase 1 contract: document shape, anchors, store API, solver output, agent API |
| `docs/REFERENCES.md` | prior art and licence notes |
| `docs/BRAND.md` | name, tokens, visual rules |

## Invariants

1. **Local only.** The server binds loopback. Runtime calls go only to same-origin endpoints and the local model, speech and lab services named in `docs/ARCHITECTURE.md`. No CDN, remote font, remote HDR, analytics or cloud model. A test must fail on any new external origin.
2. **One project document.** Learn, Lab, simulation, repair and fabrication read and write the same project. A mode is a UI and agent-policy view, never a second store.
3. **No copied code from restricted projects.** `DhananiParita/Robotics-Lab` has no licence and `davidmonterocrespo24/velxio` is AGPLv3. Use them for behaviour and architecture lessons only. Every dependency must be MIT, BSD or Apache-2.0, or run as a separate external process (QEMU, KiCad).
4. **The model proposes, code checks.** Numbers and checks come from solvers, measurements and local datasheets. Findings are marked observed, inferred or unknown.
5. **Physical actions are gated.** Flashing, erasing, supply changes and anything that moves or heats need explicit human approval and an audit entry. Read-only tools come first. Do not add a tool that bypasses the gate.
6. **The agent never touches the GPU directly.** It calls llama-swap or Berth over their local endpoints. One model job at a time.
7. **Procedural geometry first.** Parts and boards are built in code. No downloaded model files, textures or remote assets.
8. **Check every claim.** Run `./scripts/check.sh` and report the real output. If a feature is not wired, the UI says so.

## Current state (Phase 2 in progress, 2026-12-29)

The interactive bench, project store with undo and autosave, DC circuit check, Blink lesson, local agent tool loop, camera frame request, push-to-talk STT, Kokoro TTS endpoint, photo upload with annotations, PWA and tailnet deployment exist. On 2026-12-29 the UI and 3D bench were redesigned, projects gained firmware sketch files with a real ATmega328P Blink simulation in `avr8js`, and the server gained netlist, BOM and build-sheet exports. Automated tests pass and the server runs as `padstack.service` on workstation behind `tailscale serve` on port 8768. Source compilation, more boards, USB hardware tools, KiCad and Replicator bridges are not built yet; the UI does not claim they are. The browser visual check and live model inference were not run in the build session because the Browser switch was off and the GPU was left idle; verify those in the next session.
