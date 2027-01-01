# Kassiter

![Kassiter with a wired ESP32-DevKitC, a lit LED, the live schematic and the sketch editor](docs/images/hero.webp)

<p align="center"><sub>An ESP32-DevKitC V4 drives an LED from IO23. The circuit check solves 5.95 mA at 3.3 V.</sub></p>

Kassiter is an open electronics workshop in your browser for Arduino Uno and Nano, ESP32, ESP32-S3 and Raspberry Pi Pico boards, with 25 common breakout modules. Pick a board and a 600-point or 400-point breadboard, wire parts and modules on a 3D bench and let the circuit check catch mistakes before you touch real parts. It runs on your machine or tailnet, with no cloud account.

Status: January 2027, v0.8.0. A [Phrourios Labs](https://labs.phrourios.com/) project.

## Boards

| | ESP32-DevKitC V4 | ESP32 DevKit V1 | ESP32-S3 N16R8 | LilyGo T-Display S3 AMOLED | Seeed XIAO ESP32S3 | Raspberry Pi Pico | Arduino Uno R3 | Arduino Nano |
| --- | :-: | :-: | :-: | :-: | :-: | :-: | :-: | :-: |
| 3D bench, wiring and pin names | yes | yes | yes | yes | yes | yes | yes | yes |
| Circuit check, meter and schematic | yes, 3.3 V | yes, 3.3 V | yes, 3.3 V | yes, 3.3 V | yes, 3.3 V | yes, 3.3 V | yes, 5 V | yes, 5 V |
| Warns when 5 V reaches a 3.3 V pin | yes | yes | yes | yes | yes | yes | not needed | not needed |
| Netlist, parts list and build sheet | yes | yes | yes | yes | yes | yes | yes | yes |
| Sketch editor | yes | yes | yes | yes | yes | yes | yes | yes |
| Compile the sketch | yes | yes | yes | yes | yes | yes | yes | yes |
| Upload to a real board | yes | yes | yes | yes | yes | yes | yes | yes |
| Carrier board design and exports | yes | yes | not yet | not yet | not yet | not yet | shield only | not yet |
| Simulate the sketch on the bench | not yet | not yet | not yet | not yet | not yet | not yet | yes | not yet |
| Case and guided lessons | not yet | not yet | not yet | not yet | not yet | not yet | yes | not yet |

Upload runs on the computer that runs the server: plug the board into that computer. On Linux your user needs access to its serial port (usually the `dialout` group). A Pico resets into BOOTSEL mode and uploads through the RPI-RP2 drive, which must mount on that computer. No upload has been tried on real hardware yet, so tell us what worked.

The Arduino Nano uses its 30-pin DIP layout and 5 V logic. Compile uses `arduino:avr:nano` for the newer bootloader; many Nano clones ship the older bootloader (`cpu=atmega328old`) and the upload panel does not switch it yet. The ESP32 DevKit V1 is the common 30-pin DOIT board with the CP2102 or CH340 USB-serial chip, which many kits (including Elegoo's) ship as their ESP32 board.

The three ESP32-S3 boards are the Seeed XIAO ESP32S3 (14 pins), the LilyGo T-Display S3 AMOLED (28-pin 2 x 14 header) and the Lonely Binary ESP32-S3 N16R8 (44 pins, ESP32-S3-DevKitC-1 V1.6 layout). Pin maps come from the Seeed wiki pinout image, the LilyGo pinout diagram and the Lonely Binary net-list pinout. XIAO compiles with `esp32:esp32:XIAO_ESP32S3`; the other two use `esp32:esp32:esp32s3` with 16 MB flash, OPI PSRAM, QIO 80 MHz and the 16M (3 MB APP/9.9 MB FATFS) partition, as both makers instruct. GPIO35 to GPIO37 on the N16R8 are marked reserved for the octal PSRAM. The boards, pin labels and compile targets are verified; no upload was tried on these boards. Other ESP32 boards need their own pin map.

## Bench modules and breadboards

Kassiter draws 25 common breakout modules on the bench mat from small JSON files: radios (CC1101, NRF24L01+), NFC/RFID (PN532, RC522, RDM6300), wireless (HC-05, NEO-6M GPS), sensors (DHT22, DS18B20, BMP280, BH1750, MPU6050, MQ-2, LDR, HC-SR04, HC-SR501), displays (SSD1306 OLED, 16x2 I2C LCD, TM1637, MAX7219), actuators (SG90 servo, relay module), storage and time (microSD, DS3231) and analog/IO (ADS1115). Add a module from the Parts tray, drag it on the mat, rotate it and run jumper wires from its named pins to breadboard holes, rails or board pins. The circuit check adds supply, reversed-lead and logic-level checks for modules. The schematic, Inspector, Build guide, BOM, netlist and MCP endpoint include them. See [docs/MODULES.md](docs/MODULES.md) and the source table in [server/kassiter_server/modules/README.md](server/kassiter_server/modules/README.md).

A new bench can use the 600-point breadboard (60 columns) or a 400-point breadboard (30 columns and four 25-hole rails, 84 x 54.3 mm). Both use 2.54 mm pitch and rows `a` to `j`; hole names keep the same form.

Next: more footprints and headers for carrier boards (USB-C, SMD parts, sensor breakouts), ESP32-S3 and Pico carrier boards, a 3D board preview, cases for the ESP32, module footprints on carrier boards, and more boards and parts. A new two-row board starts with one JSON file: see [CONTRIBUTING.md](CONTRIBUTING.md).

## What it does

- **Breadboard bench.** Eight boards, 25 modules and a 600-point or 400-point breadboard in Three.js. Place resistors, ceramic and electrolytic capacitors, diodes, buzzers, LEDs and pushbuttons, add modules on the mat, route wires to holes, rails and pins, rotate the camera and select parts. No model files or remote assets.
- **Circuit check.** DC nodal solver for board supplies, output pins at the board's own logic voltage, resistors, capacitors, electrolytic capacitors, diodes, buzzers, LEDs and buttons, with labeled nets, node voltages, part currents, supply current and probes. Detects 5 V on a 3.3 V pin, wires on the ESP32 flash pins, supply shorts, output shorts, reversed LEDs, electrolytic capacitors and buzzers, over voltage on electrolytic capacitors and buzzers, diode overcurrent, missing current limiting, floating pins, orphan wires and overcurrent. For modules it checks supply range, reversed supply leads, 5 V on 3.3 V inputs and missing power or ground. Capacitors are open at DC; diodes use a 0.7 V silicon drop. Click an issue to reveal it on the bench.
- **Virtual meter.** Probe any two anchors for voltage, resistance or continuity, or select a part for current and power. Resistance measurements require bench power off and state their limits.
- **Guided lessons (Uno).** Five solver-graded lessons: Blink on Uno, Ohm's law, series resistors, parallel resistors and LED current. Each step checks the real circuit and offers a hint.
- **Live schematic.** Generates an SVG schematic from the solved netlist with resistor, capacitor, electrolytic capacitor, diode, buzzer, LED, pushbutton, module blocks, supply and ground symbols, value labels, current labels and SVG download.
- **Firmware (all boards; simulation on the Uno).** Edit `main.ino`, compile on the server with `arduino-cli` for the project's board (`arduino:avr:uno`, `arduino:avr:nano`, `esp32:esp32:XIAO_ESP32S3`, `esp32:esp32:esp32s3` with 16 MB flash and OPI PSRAM, `esp32:esp32:esp32`, `esp32:esp32:esp32doit-devkit-v1` or `rp2040:rp2040:rpipico`), and upload the result to a board over USB. On the Uno the returned Intel HEX also runs in `avr8js` with Timer0/1/2; PB5 drives D13 on the bench. Compiler errors show in the panel. A built-in Blink image works on the Uno without the toolchain.
- **Carrier board design (ESP32).** Turns the bench circuit into a custom carrier board around the ESP32-DevKitC V4 or ESP32 DevKit V1. The design saves with the project: outline size, thickness, corner radius, mounting holes, module position and rotation, and each part's position and rotation. Drag parts, the module and holes in the PCB panel, rotate in 90 degree steps, add holes and watch the board checks for overlaps, overhangs and holes under the module. Exports tscircuit TSX, Gerbers, KiCad project, PCB and schematic SVG, Circuit JSON, readable netlist, BOM CSV and placement CSV.
- **Carrier PCB (Uno).** Builds an Uno R3 shield spec from the project parts, headers and nets with fixed header positions. Same exports as the ESP32 carrier board, plus a true-scale fit check that prints on Letter or A4 paper to compare with your real board.
- **Casing (Uno) and build review.** Generates a two-part Replicator BuildProgram with standoffs, M3 screw holes and port openings. Import a `kassiter-casing/v1` package from Replicator to check fit, alignment, openings, component clearance and print report. Build review combines circuit, firmware compile, casing, print and export checks into one Ready, Review warnings or Not ready result.
- **Hardware probe.** Scans serial ports and compares live bench-probe readings with the saved project's expected voltages through a read-only JSON-lines protocol. The ESP32 sketch documents 3.3 V limits and divider requirements.
- **Build guide.** The Build panel turns the saved project into numbered steps: place each part at its breadboard holes, place each module beside the breadboard, then run each wire by color and anchor. Tick steps off as you go, print the sheet or download it as Markdown. Checks run before the parts list, and the guide says when the circuit check is clear.
- **Local MCP endpoint.** `POST /mcp` speaks read-only MCP over Streamable HTTP for an AI chat: board, part and module catalogs, saved projects, circuit check, build steps and BOM CSV. See [docs/MCP.md](docs/MCP.md).
- **Local agent, camera, voice and photos.** A bounded local tool loop reads the project, checks the circuit, highlights parts, proposes patches for Apply, requests camera frames and annotates photos. Push-to-talk uses `whisper-cli`; responses can speak through local Kokoro.
- **Local-first PWA.** Phone layout keeps the bench above a tabbed dock sheet with 44px targets and 16px inputs. A WebGL failure shows a readable fallback. Archive download and import cover the project, chat, firmware and assets.

## Showcase

| Build review and imported casing | Carrier PCB and exports |
| --- | --- |
| ![Imported casing that passes 11 fit checks, next to a Ready build review](docs/images/casing.webp) | ![Uno R3 shield layout at true scale with the printable fit check](docs/images/pcb.webp) |

<p align="center"><img src="docs/images/carrier.webp" width="760" alt="ESP32 carrier board editor with a rounded outline, module socket, placed parts and board checks"></p>

<p align="center"><img src="docs/images/parts-build-0.6.webp" width="760" alt="Arduino Nano bench with all seven part types, the live schematic and the step-by-step Build guide"></p>

<p align="center"><img src="docs/images/modules-0.8.webp" width="760" alt="CC1101 module wired to a 400-point breadboard on the bench, with the wire step in the Build guide and the module block in the schematic"></p>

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
# Firmware compile and upload for the Uno, Nano, ESP32 and Pico
arduino-cli config add board_manager.additional_urls \
  https://espressif.github.io/arduino-esp32/package_esp32_index.json \
  https://github.com/earlephilhower/arduino-pico/releases/download/global/package_rp2040_index.json
arduino-cli core update-index
arduino-cli core install arduino:avr esp32:esp32 rp2040:rp2040

# PCB Gerber, KiCad and SVG exports (BOM and placement CSV work without it)
npm install -g tscircuit
```

The ESP32 core needs about 7 GB of disk. The server finds `arduino-cli` and `tsci` on `PATH` or through `KASSITER_ARDUINO_CLI` and `KASSITER_TSCI_BIN`. Casing generation runs without Replicator installed. Set `KASSITER_REPLICATOR_HOME` to use a local Replicator checkout for validation. See [deploy/kassiter.env.example](deploy/kassiter.env.example).

## Local services

Kassiter binds loopback and serves same-origin assets. Runtime calls go only to the local or tailnet services you configure:

| Variable | Default | Use |
| --- | --- | --- |
| `KASSITER_LLM_URL` | `http://127.0.0.1:9090/v1` | llama-swap OpenAI-compatible endpoint |
| `KASSITER_AGENT_MODEL` | `agent` | text model alias |
| `KASSITER_VISION_MODEL` | `vision` | vision model alias |
| `KASSITER_TTS_URL` | `http://127.0.0.1:8880` | Kokoro speech endpoint |
| `KASSITER_WHISPER_BIN` | `/usr/bin/whisper-cli` | local speech-to-text binary |
| `KASSITER_ARDUINO_CLI` | `arduino-cli` on `PATH` | firmware compiler and upload tool |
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

- The DC solver covers board supplies, output pins, resistors, LEDs and buttons. It is not a transient or AC SPICE engine. Pin drive strength on the ESP32 and Pico is a model estimate, and the check does not know per-pin current limits.
- Pin maps come from the makers' own documents. ESP32 boards from other makers use different pin orders: compare the names printed on yours. No ESP32 or Pico circuit has been compared with real hardware yet.
- Carrier board design covers the ESP32-DevKitC V4 and ESP32 DevKit V1 with the three bench parts (resistor, LED, pushbutton) and the module's two rows of pin headers. Custom footprints, SMD parts, extra headers, a schematic editor and multi-layer routing are not built. The Uno keeps its fixed shield layout with positions from KiCad's Uno footprint. No board has been made from these exports yet: check the Gerbers, BOM, placement files and a printed sample before ordering. The board checks cover placement and clearances, not electrical rules; Kassiter does not claim electrical sign-off.
- Casing checks use modeled geometry and a print report. Test print and physical fit checks remain necessary.
- Compile and upload for the ESP32 and Pico pass automated tests against a fake toolchain and compile with the real cores (ESP32 4.0.0, RP2040 6.5.0). No upload has been tried on a real board yet. Browser simulation stays Uno-only.
- Upload runs `arduino-cli upload` on the server and needs the board plugged into the computer that runs Kassiter. The Pico path uses the RPI-RP2 drive, so a headless server must mount it.
- The ESP32-DevKitC V4 and ESP32 DevKit V1 pin maps follow the makers' and published diagrams. Clone boards can differ in pin order, USB-serial chip and silk labels: compare the names printed on yours. ESP32-S3 and other ESP32 boards need their own pin map.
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
