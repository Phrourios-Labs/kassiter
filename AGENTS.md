# Padstack: rules for agents and contributors

Padstack is a local-first engineering lab in the browser: one project document from breadboard to firmware, emulation, real hardware, PCB, enclosure, print and render. A local agent sees the bench through a camera and talks with the user. Read `docs/ARCHITECTURE.md` and `docs/PLAN.md` before changing direction.

## Commands

```sh
./scripts/check.sh                                # server tests + web typecheck and build
PYTHONPATH=server python3 -m pytest -q server/tests
PYTHONPATH=server python3 -m uvicorn padstack_server.main:app --host 127.0.0.1 --port 8768
npm --prefix web run dev                          # http://127.0.0.1:5173, proxies /api to 8768
npm --prefix web run build
python3 tools/make_icons.py                       # regenerate PWA icons
python3 scripts/check_local_only.py               # fail on external URL literals in web/dist
```

## Map

| Path | Owns |
|---|---|
| `server/padstack_server/main.py` | FastAPI app, security headers, health endpoint, static PWA mount |
| `server/padstack_server/config.py` | loopback defaults and paths (`PADSTACK_*` env) |
| `web/src/App.tsx` | application shell, mode switch, panels, server status |
| `web/src/scene/` | procedural Three.js bench: breadboard, boards, parts, wires |
| `web/src/state/` | Zustand state; later the project document view model |
| `web/public/` | PWA manifest, service worker, icons |
| `docs/ARCHITECTURE.md` | system boundaries and decisions |
| `docs/PLAN.md` | phases and proof checks |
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

## Current state (Phase 0)

The 3D bench preview, Learn and Lab mode switch, server health pill, PWA manifest and service worker exist. Wiring, project storage, the agent loop, emulation, KiCad and Replicator bridges are not built yet. The panels label placeholders as placeholders.
