# Kassiter

![Kassiter desktop workbench with a wired Uno R3, breadboard, live schematic, firmware panel and lesson](docs/images/hero.webp)

<p align="center"><sub>Blink on Uno: a 924-byte sketch compiled with arduino-cli 1.6.1, running in avr8js at 16 MHz. D13 drives the bench, schematic and 12.96 mA LED.</sub></p>

Kassiter is a local-first electronics workshop in the browser. One project carries an idea from breadboard to circuit check, firmware, measurements, schematic, custom carrier PCB, printed enclosure and final build review. It runs on your machine or tailnet, with no cloud account.

Status: December 2026, v0.2.0. A [Phrourios Labs](https://labs.phrourios.com/) project.

## What it does

- **Breadboard bench.** Procedural Uno R3 and 600-hole breadboard in Three.js. Place resistors, LEDs and buttons, route wires to holes, rails and pins, rotate the camera and select parts. No model files or remote assets.
- **Circuit check.** DC nodal solver for 5 V, 3V3, D13, resistors, LEDs and buttons with labeled nets, node voltages, part currents, supply current and probes. Detects supply shorts, output shorts, reversed LEDs, missing current limiting, floating pins, orphan wires and overcurrent. Click an issue to reveal it on the bench.
- **Virtual meter.** Probe any two anchors for voltage, resistance or continuity, or select a part for current and power. Resistance measurements require bench power off and state their limits.
- **Guided lessons.** Five solver-graded lessons: Blink on Uno, Ohm's law, series resistors, parallel resistors and LED current. Each step checks the real circuit and offers a hint.
- **Live schematic.** Generates an SVG schematic from the solved netlist with ANSI resistor, LED, pushbutton, supply and ground symbols, current labels and SVG download.
- **Firmware.** Edit `main.ino`, compile on the server with `arduino-cli` for `arduino:avr:uno`, and run the returned Intel HEX in `avr8js` with Timer0/1/2. PB5 drives D13 on the bench; compiler errors show in the panel. A built-in Blink image works without the toolchain.
- **Carrier PCB.** Builds an Uno R3 shield spec from the project parts, headers and nets. Exports a tscircuit TSX project, Gerbers, KiCad project, PCB and schematic SVG, Circuit JSON and readable netlist through a local `tsci` CLI. A true-scale fit check prints on Letter or A4 paper to compare with your real board.
- **Casing and build review.** Generates a two-part Replicator BuildProgram with standoffs, M3 screw holes and port openings. Import a `kassiter-casing/v1` package from Replicator to check fit, alignment, openings, component clearance and print report. Build review combines circuit, firmware compile, casing, print and export checks into one Ready, Review warnings or Not ready result.
- **Hardware probe.** Scans serial ports and compares live bench-probe readings with the saved project's expected voltages through a read-only JSON-lines protocol. The ESP32 sketch documents 3.3 V limits and divider requirements.
- **Local agent, camera, voice and photos.** A bounded local tool loop reads the project, checks the circuit, highlights parts, proposes patches for Apply, requests camera frames and annotates photos. Push-to-talk uses `whisper-cli`; responses can speak through local Kokoro.
- **Local-first PWA.** Phone layout keeps the bench above a tabbed dock sheet with 44px targets and 16px inputs. A WebGL failure shows a readable fallback. Archive download and import cover the project, chat, firmware and assets.

## Showcase

| Build review and imported casing | Carrier PCB and exports |
| --- | --- |
| ![Imported casing that passes 11 fit checks, next to a Ready build review](docs/images/casing.webp) | ![Uno R3 shield layout at true scale with the printable fit check](docs/images/pcb.webp) |

<p align="center"><img src="docs/images/mobile.webp" width="300" alt="Kassiter phone layout with a fixed bench, tabbed dock sheet and lesson selector"></p>

## Quick start

Requires Python 3.11+ and Node 22+.

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -e "server[dev]"

npm --prefix web install
npm --prefix web run build

python -m kassiter_server
# open http://127.0.0.1:8768
```

Optional local toolchains:

```sh
# Firmware compile for the Uno
arduino-cli core install arduino:avr

# PCB Gerber, KiCad and SVG exports
npm install -g tscircuit
```

The server finds `arduino-cli` and `tsci` on `PATH` or through `KASSITER_ARDUINO_CLI` and `KASSITER_TSCI_BIN`. Casing generation runs without Replicator installed. Set `KASSITER_REPLICATOR_HOME` to use a local Replicator checkout for validation. See [deploy/kassiter.env.example](deploy/kassiter.env.example).

## Local services

Kassiter binds loopback and serves same-origin assets. Runtime calls go only to the local or tailnet services you configure:

| Variable | Default | Use |
| --- | --- | --- |
| `KASSITER_LLM_URL` | `http://127.0.0.1:9090/v1` | llama-swap OpenAI-compatible endpoint |
| `KASSITER_AGENT_MODEL` | `agent` | text model alias |
| `KASSITER_VISION_MODEL` | `vision` | vision model alias |
| `KASSITER_TTS_URL` | `http://127.0.0.1:8880` | Kokoro speech endpoint |
| `KASSITER_WHISPER_BIN` | `/usr/bin/whisper-cli` | local speech-to-text binary |
| `KASSITER_ARDUINO_CLI` | `arduino-cli` on `PATH` | Uno firmware compiler |
| `KASSITER_TSCI_BIN` | `tsci` on `PATH` | tscircuit PCB exporter |
| `KASSITER_REPLICATOR_HOME` | `~/projects/replicator` | optional Replicator validation |
| `KASSITER_ALLOWED_HOSTS` | empty | extra host names the server answers to, comma separated |
| `KASSITER_DATA` | `~/.local/share/kassiter` | project folders |

Kassiter has no login. Keep it on loopback, or publish it on a private network and add that name to `KASSITER_ALLOWED_HOSTS`. See [SECURITY.md](SECURITY.md).

The bench, circuit check, meter, lessons and Blink simulation need none of these services.

## Checks

```sh
./scripts/check.sh
```

The script runs the server tests, web typecheck, Blink firmware simulation check, production build and local-only bundle scan. `scripts/check_local_only.py` fails on external runtime assets.

Individual commands:

```sh
PYTHONPATH=server python3 -m pytest -q server/tests
npm --prefix web run check:blink
python3 scripts/check_local_only.py
```

## Research and sources

Kassiter uses published learning, solver and verification work. The full annotated list of 36 sources and the decisions it drove is in [docs/RESEARCH.md](docs/RESEARCH.md).

- Learning and feedback: retrieval practice ([Roediger and Karpicke 2006](https://doi.org/10.1111/j.1467-9280.2006.01693.x)), feedback ([Hattie and Timperley 2007](https://doi.org/10.3102/003465430298487)) and guided simulations ([Wieman et al. 2008](https://doi.org/10.1126/science.1161948)).
- Circuit tutoring and agent grounding: [AITEE](https://arxiv.org/abs/2505.21582), [CircuTutor](https://arxiv.org/abs/2609.08254), [Wire Your Way](https://arxiv.org/abs/2603.05085) and [Chat Debugging](https://arxiv.org/abs/2608.02955).
- Solver and schematic verification: modified nodal analysis ([Ho et al. 1975](https://doi.org/10.1109/TCS.1975.1084079)), [PCBSchemaGen](https://arxiv.org/abs/2602.00510), [SchGen](https://arxiv.org/abs/2605.30345) and [PCB-QA](https://arxiv.org/abs/2606.23704).
- Tools and standards: `avr8js`, Arduino CLI, tscircuit, Replicator, KiCad CLI, ngspice and [WCAG 2.2](https://www.w3.org/TR/WCAG22/).

Licences and prior art are in [docs/REFERENCES.md](docs/REFERENCES.md).

## Scope and limits

- The DC solver covers 5 V, 3V3, D13, resistors, LEDs and buttons. It is not a transient or AC SPICE engine.
- PCB export targets the Uno R3 shield layout, with positions from KiCad's Uno footprint. No board has been made from it yet: print the fit check, lay it on your Uno and verify the fabrication files before ordering. Kassiter does not claim electrical sign-off.
- Casing checks use modeled geometry and a print report. Test print and physical fit checks remain necessary.
- ESP32 emulation is not built. The ESP32 bench-probe sketch is provided for live measurements and has not been compiled or tested on hardware here.
- Live browser checks used software WebGL in headless Chromium. Physical touch, camera, microphone and live model turns need verification on the target device.

## Docs

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): runtime, data model, routes, tool surface and decisions.
- [docs/PLAN.md](docs/PLAN.md): phases and proof checks.
- [docs/PHASE1_SPEC.md](docs/PHASE1_SPEC.md): project, circuit, store and agent contract.
- [docs/PCB.md](docs/PCB.md), [docs/CASING.md](docs/CASING.md), [docs/HARDWARE.md](docs/HARDWARE.md): board, casing and probe details.
- [docs/REFERENCES.md](docs/REFERENCES.md), [docs/RESEARCH.md](docs/RESEARCH.md), [docs/BRAND.md](docs/BRAND.md).
- [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [CHANGELOG.md](CHANGELOG.md) and [AGENTS.md](AGENTS.md).

## Licence

[Apache-2.0](LICENSE). Copyright 2026 Soteria Solutions LLC and Kassiter contributors. The licence does not cover the Kassiter or Phrourios Labs names; see [NOTICE](NOTICE).
