# Padstack

A local-first engineering lab that runs in the browser. One project moves from a breadboard idea to firmware, emulation, a real board, a PCB and an enclosure, then to a printed part and a render. A local agent sits inside the bench: it reads the project, sees through a camera, talks with you and calls tools. Nothing leaves your network.

Status: Phase 0 scaffold (2026-12-28). The 3D bench is a visual preview. Wiring, emulation, the agent and hardware tools arrive in later phases; see [docs/PLAN.md](docs/PLAN.md).

## Principles

- **One project document.** Boards, parts, wires, nets, firmware, attachments, measurements and notes live in one project. Learn, Lab, simulation and fabrication are views of it.
- **Local only.** The server binds to loopback. `tailscale serve` publishes it to the tailnet with HTTPS. The agent calls local services only (llama-swap, Berth, Kokoro, whisper.cpp). No CDN, remote font, telemetry or cloud model.
- **The agent uses tools, not guesses.** The model proposes; code checks. Findings carry observed, inferred or unknown labels. Physical actions such as flashing or driving a supply need explicit approval and go to an audit log.
- **Replicator fabricates.** Enclosures, print checks, STL and 3MF output, and Cycles renders come from Replicator over MCP. Padstack is the bench and does not grow a second solid kernel.
- **Two depths, one lab.** Learn adds guided steps, hints and checks. Lab exposes the full bench, instruments and exports.

## Quick start

Requires Python 3.11+ and Node 22+.

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -e "server[dev]"

npm --prefix web install
npm --prefix web run build

python -m padstack_server
# open http://127.0.0.1:8768
```

For frontend work with hot reload, run the API and Vite in two terminals:

```sh
PYTHONPATH=server python3 -m uvicorn padstack_server.main:app --host 127.0.0.1 --port 8768
npm --prefix web run dev   # http://127.0.0.1:5173, /api proxied to 8768
```

Publish to the tailnet only:

```sh
tailscale serve --bg https / http://127.0.0.1:8768
```

Never expose the port publicly. HTTPS from Tailscale is what lets a phone camera and microphone work in the PWA.

## Checks

```sh
./scripts/check.sh
```

The script runs the server tests, the web type check, the production build and the local-only bundle check.

## Layout

```
server/          FastAPI app, project store, agent tools, hardware and fabrication bridges
web/             React + Vite PWA: 3D bench, Learn and Lab shells, phone companion
docs/            architecture, phased plan, references and licences, brand direction
scripts/         local checks and helpers
tools/           small repo tools (icon generation)
```

## Docs

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): runtime, data model, tool surface, safety.
- [docs/PLAN.md](docs/PLAN.md): phases and the checks that prove each one.
- [docs/REFERENCES.md](docs/REFERENCES.md): prior art and dependency licences.
- [docs/BRAND.md](docs/BRAND.md): name, visual direction and interface rules.
- [AGENTS.md](AGENTS.md): rules for agents working in this repo.

## Licence

Not chosen yet. Until a licence file is added, the default is all rights reserved.
