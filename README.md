# Padstack

A local-first engineering lab that runs in the browser. One project moves from a breadboard idea to firmware, emulation, a real board, a PCB and an enclosure, then to a printed part and a render. A local agent sits inside the bench: it reads the project, sees through a camera, talks with you and calls tools. Nothing leaves your network.

Status: Phase 1 bench and agent (2026-12-28). The interactive breadboard bench, project store, DC circuit check, Learn lesson, local agent tool loop, camera and voice endpoints, and photo annotations are built. Firmware, emulation, hardware tools, KiCad and Replicator bridges arrive in later phases; see [docs/PLAN.md](docs/PLAN.md).

Tailnet deployment: `https://workstation.example.ts.net:8768/` (tailnet only, systemd user unit `padstack.service` on workstation).

## What works now

- **Projects**: create a blink lesson or blank lab bench, open, rename, save, undo and redo. One folder per project under `PADSTACK_DATA` with `project.json`, `assets/` and `chat.json`; saves are atomic and use revision conflict checks.
- **3D bench**: procedural Uno R3 board with labelled pins, 600-hole breadboard plus four 50-hole rails, parts tray, hole snapping, wiring to holes and board pins, move/delete, selection, inspector and silkscreen labels. Everything is generated in code; no model files.
- **Circuit check**: DC nodal solver for 5 V/3V3 rails, D13 output, resistors, LEDs and buttons. Reports shorts, overcurrent, LED current, supply current, nets and the six-step blink lesson. It is not a firmware or transient simulator.
- **Learn and Lab**: Learn shows the Blink on Uno steps with hints and live checks. Lab exposes the free bench, inspector and diagnostics.
- **Local agent**: FastAPI tool loop against an OpenAI-compatible local endpoint (`agent` alias by default). Tools: `read_project`, `check_circuit`, `highlight`, `focus`, `request_camera_frame`, `annotate_photo`, `propose_patch`. Proposed edits need Apply in the UI; the agent never edits silently. A model can request a camera frame; the client sends one and resumes the turn.
- **Camera, voice and photos**: browser camera preview with explicit LIVE indicator, one-frame capture to the agent, push-to-talk recording converted to 16 kHz mono WAV and sent to `whisper-cli`, spoken replies through Kokoro, photo upload (phone capture supported), normalized annotation overlays, and photo analysis through the agent. Errors, missing services and offline states are shown plainly.
- **PWA**: installable shell, service worker, manifest and icons. The API stays network-only. All API traffic is same-origin and the built bundle has no external runtime origins.
- **Phone layout**: under 980 px the bench, inspector, agent and photos stack into one scrollable page with touch-sized controls.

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

The server binds loopback on port 8768 by default. For frontend work with hot reload:

```sh
PYTHONPATH=server python3 -m uvicorn padstack_server.main:app --host 127.0.0.1 --port 8768
npm --prefix web run dev   # http://127.0.0.1:5173, /api proxied to 8768
```

## Local services and configuration

The browser calls only `/api/*` on the same origin. The server calls local services configured by environment variables (see [deploy/padstack.env.example](deploy/padstack.env.example)):

| Variable | Default | Use |
|---|---|---|
| `PADSTACK_LLM_URL` | `http://127.0.0.1:9090/v1` | llama-swap OpenAI-compatible endpoint |
| `PADSTACK_AGENT_MODEL` | `agent` | text model alias for the tool loop |
| `PADSTACK_VISION_MODEL` | `vision` | model alias for turns with a camera/photo frame |
| `PADSTACK_TTS_URL` | `http://127.0.0.1:8880` | Kokoro OpenAI-compatible speech endpoint |
| `PADSTACK_TTS_VOICE` | `af_heart` | Kokoro voice |
| `PADSTACK_TTS_MODEL` | `kokoro` | Kokoro model name |
| `PADSTACK_WHISPER_BIN` | `/usr/bin/whisper-cli` | whisper.cpp binary |
| `PADSTACK_WHISPER_MODEL` | `~/.local/share/voxtype/models/ggml-base.en.bin` | local ggml model |
| `PADSTACK_LLM_TIMEOUT_S` | `180` | model request timeout for cold loads |
| `PADSTACK_DATA` | `~/.local/share/padstack` | project folders |
| `PADSTACK_WEB_DIST` | `web/dist` | built PWA directory |

Speech-to-text runs on the CPU (`whisper-cli -ng`). On workstation the model is `/home/user/kaiwa/models/ggml-small.bin`. Text-to-speech needs Kokoro reachable at `PADSTACK_TTS_URL`; when it is down the API returns a clear 503 and the UI shows the reason.

## Running on workstation

```sh
# repository lives at /home/user/projects/padstack
cp deploy/padstack.env.example deploy/padstack.env  # edit paths and local URLs
uv venv .venv
uv pip install --python .venv/bin/python -e server
cp deploy/padstack.service ~/.config/systemd/user/padstack.service
systemctl --user daemon-reload
systemctl --user enable --now padstack.service
tailscale serve --bg --https=8768 http://127.0.0.1:8768
```

Never expose the port publicly. HTTPS from Tailscale is what lets a phone camera and microphone work in the PWA. To disable the tailnet mapping: `tailscale serve --https=8768 off`.

## Checks

```sh
./scripts/check.sh
```

The script runs the server tests (store, circuit solver, agent loop, speech, API), the web type check, the production build and the local-only bundle check.

```sh
PYTHONPATH=server python3 -m pytest -q server/tests
python3 scripts/check_local_only.py
```

## Layout

```
server/          FastAPI app, project store, circuit solver, agent loop, speech, tests
web/             React + Vite PWA: 3D bench, Learn and Lab shells, agent, camera, voice, photos
deploy/          systemd unit and environment template for workstation
docs/            architecture, phased plan, references and licences, brand direction
scripts/         local checks and helpers
tools/           small repo tools (icon generation)
```

## Docs

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): runtime, data model, tool surface, safety.
- [docs/PLAN.md](docs/PLAN.md): phases and the checks that prove each one.
- [docs/PHASE1_SPEC.md](docs/PHASE1_SPEC.md): the agreed Phase 1 project, circuit, store and agent contract.
- [docs/REFERENCES.md](docs/REFERENCES.md): prior art and dependency licences.
- [docs/BRAND.md](docs/BRAND.md): name, visual direction and interface rules.
- [AGENTS.md](AGENTS.md): rules for agents working in this repo.

## Licence

Not chosen yet. Until a licence file is added, the default is all rights reserved.
