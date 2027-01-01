# Kassiter architecture

Status: working build, 2026-12-30 (v0.5.0). Phase 1 built the bench and agent (2026-12-28). The 2026-12-29 build added firmware compile with `arduino-cli`, a tabbed phone dock sheet with installable PWA icons, project archive export and import, a read-only hardware probe bridge, structured circuit diagnostics, a live schematic, a virtual meter, five solver-graded lessons, Uno shield PCB exports through tscircuit, Replicator casing generation and import review, and one build-readiness check. The v0.5.0 build adds an editable ESP32 carrier board saved in `project.pcb`, a browser board editor, placement checks, BOM and placement CSV exports and carrier TSX export. This document is the source of truth for boundaries. Features arrive in the order set by `docs/PLAN.md`. The exact Phase 1 data, store, solver and agent contract is in `docs/PHASE1_SPEC.md`. Research notes live in `docs/RESEARCH.md`, board details in `docs/PCB.md`, casing details in `docs/CASING.md` and the bench-probe protocol in `docs/HARDWARE.md`.

## What Kassiter is

A local-first engineering lab in a browser tab. One project document carries a design through prototype, firmware, emulation, real hardware, PCB, enclosure, print and render. One application shell holds the 3D bench, the instruments and an agent that can read the project, see the bench through a camera, talk with the user and call tools.

Two modes are views over the same project:

- **Learn**: guided projects, pin explanations, ghost wiring, checks before power, hints before answers.
- **Lab**: free build, instruments, firmware, diagnostics, repair, exports and wider agent tools.

The modes change UI depth and agent policy. They never own separate data.

## Non-goals

- Kassiter does not replace Replicator's solid kernel, print checks or Cycles renders. It calls Replicator.
- Kassiter does not replace KiCad. It hands off to KiCad CLI for ERC, DRC, Gerber, Excellon, BOM and placement files.
- Kassiter does not host or train models. It calls the lab's local model and speech services.
- Kassiter does not require a cloud account, telemetry or an internet connection at runtime.

## Runtime topology

```
desktop browser / phone PWA            (tailnet only, HTTPS from tailscale serve)
        |
        |  /api + /ws  (same origin)
        v
FastAPI on 127.0.0.1:8768              (workstation, user unit kassiter.service)
  |-- project store: projects/<id>/{project.json, assets/, chat.json}, atomic writes
  |-- archive: validated zip export and import under size and path limits
  |-- circuit solver: nets, DC analysis, diagnostics, probes, lesson progress
  |-- instruments: voltage, current, power, resistance and continuity API
  |-- firmware compile and upload: arduino-cli 1.6.1, avr/esp32/rp2040 cores, temp build, saved build for upload
  |-- PCB export: Uno shield spec, tscircuit TSX, cached tsci exports
  |-- casing: Replicator BuildProgram generation and kassiter-casing/v1 review
  |-- readiness: combined circuit, firmware, bench, casing, print and export review
  |-- hardware probe: pyserial port scan and read-only JSON-lines serial probe
  |-- agent runtime: bounded tool loop, frame-request sessions, visible chat log
  |-- /api/health, /api/circuit/check, static PWA from web/dist
  |
  |-- llama-swap http://127.0.0.1:9090/v1   agent role (and vision role) via env config
  |-- Kokoro TTS http://127.0.0.1:8880   sentence audio, CPU, via env
  |-- whisper-cli /usr/bin/whisper-cli      CPU only (-ng), 16 kHz mono WAV input
  |
  |-- tscircuit CLI        local Node process for Gerber, KiCad, SVG and JSON exports
  |-- Replicator tools     optional local Python check and printcheck validation
  |-- esptool / avrdude / OpenOCD / picotool / PlatformIO (not built)
  |-- QEMU (server-side ESP32 first; separate process)                                (not built)
  |-- lab-mcp tools: captures, scope snapshot, datasheet lookup                       (not built)
  |-- KiCad CLI: ERC, DRC, Gerber, Excellon, BOM, CPL   (separate process)            (not built)
  `-- Replicator MCP: live solid editing, STL/3MF, Cycles stills                      (not built)
```

The browser never talks to a model, compiler, USB device or tool directly. The server owns those connections, so the phone and desktop get the same behaviour and one audit trail.

## Frontend

- React 19, Vite, TypeScript, Three.js with React Three Fiber and drei, Zustand.
- Installable PWA: manifest, icons, service worker for the app shell. API routes stay network-only.
- One Canvas holds the 3D bench: procedural boards with silkscreen pin labels, a 600-point (60 column, four 50-hole rails) or 400-point (30 column, four 25-hole rails) breadboard, parts tray, procedural module PCBs on the mat with named pins, wire drawing to holes, rails, board pins and module pins, part and module move/select/inspect, LED lighting from the solver, agent highlight/focus labels and camera target panning. A 2026-12-29 pass added procedural canvas textures, detailed board and breadboard geometry, local materials, lighting, contact shadows and aspect-aware camera framing.
- Docks hold projects, exports, build review, guided lesson and parts on the left; inspector, live schematic, firmware sketchbook, diagnostics, virtual meter, hardware probe, PCB panel, casing panel, agent, camera/voice controls and photos sit in the right dock. Under 980 px the layout keeps the topbar and 3D stage fixed above a scrollable dock sheet with five sticky tabs (Parts, Learn or Lab, Agent, Firmware, Project), 44px touch targets and safe-area padding. A short-landscape layout puts stage and sheet side by side. A WebGL failure shows a readable stage fallback while the rest of the bench stays usable.
- Every model and texture is procedural. No remote HDRs (avoid drei `Environment` presets), fonts, icons or images. Illumination uses local lights plus a PMREM environment built from Three's local `RoomEnvironment`. Wires route in tidy, deterministic curves with plugs at both ends and a low-power scene profile on phones.
- Colour, spacing and state live in CSS custom properties. No hard-coded colours in components.
- Zustand holds one project document plus view state: active tool, selection, hover, highlight/focus, agent transcript, undo/redo stacks and autosave state. Edits are debounced saves with `expected_revision` conflict detection.

## Server

- Python 3.11+, FastAPI, Uvicorn, pydantic, httpx, python-multipart, pyserial.
- Binds `127.0.0.1` by default (port 8768). `tailscale serve` provides HTTPS and the tailnet-only URL. On workstation a user systemd unit reads `deploy/kassiter.env`.
- Serves `web/dist` at `/` when present and `/api/*` for data.
- Modules: `store.py` (project folders, revisions, firmware files, assets, annotations, chat, archive, optional casing record), `archive.py` (zip parsing and safety checks), `api_projects.py` (project, asset, chat, archive routes), `boards.py` (board pin maps), `modules.py` (bench module catalog), `breadboards.py` (600-point and 400-point geometry), `circuit.py` (nets, nodal DC solver, diagnostics, lesson dispatch), `lessons.py` (five solver-graded lessons), `instruments.py` and `api_instruments.py` (meter API), `fabrication.py` (netlist, BOM, build sheet), `api_fabrication.py` (export routes), `firmware_compile.py` and `api_firmware.py` (arduino-cli compile endpoint), `pcb.py`, `pcb_tscircuit.py` and `api_pcb.py` (shield spec, TSX and cached tsci exports), `mechanical.py` and `api_mechanical.py` (Replicator program, casing validation, fit review), `readiness.py` and `api_readiness.py` (combined build review), `hardware.py` and `api_hardware.py` (serial port scan and bench-probe compare), `agent.py` (tool loop, frame sessions), `voice.py` (whisper-cli and Kokoro client), `api_agent.py` (chat and voice routes), `main.py` (app, headers, health, `/api/circuit/check`).
- Security headers on every response: CSP with `default-src 'self'`, no framing, camera and microphone limited to self, no referrer.
- Project folders default to `~/.local/share/kassiter` via `KASSITER_DATA`; the store never writes outside a project folder. Chat transcripts live in `chat.json` beside `project.json`.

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
  "boards": [{"id": "uno-1", "template": "arduino-uno-r3", "position": [-8.6, 0, 1.3], "rotation": [0, 0.28, 0]}],
  "breadboard": "600",
  "modules": [{"id": "cc1101-1", "template": "cc1101", "position": [9.5, 0, 4.2], "rotation": 0}],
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
- A project exports cleanly without the app: JSON plus assets. Firmware source files are stored as text in `firmware.files`; `firmware` is optional for old projects and picked up as a default on open. `modules` and `breadboard` are optional for old projects: missing `modules` means none and missing `breadboard` means the 600-point board. Module wires use `<moduleId>:<pin>` anchors beside board `<boardId>:<pin>` anchors. `lesson` accepts `blink-uno`, `ohms-law`, `series-resistors`, `parallel-resistors`, `led-current` or null. Optional `mechanical` stores the latest validated casing package and review. `GET /api/projects/{id}/archive.zip` bundles the project, chat and assets; `POST /api/projects/import` validates member paths, sizes, hashes and project shape, then creates a fresh project id at revision 1. Archives are capped at 100 MiB, 512 entries and 100 MiB uncompressed.

## Agent runtime

The agent runs in the server (`agent.py`). It is a bounded (6-step) tool loop against a local OpenAI-compatible endpoint, with the project summary, recent visible transcript and an optional camera or photo frame.

- Model roles: `agent` for tool loops and `vision` for turns with an image; set by `KASSITER_AGENT_MODEL` and `KASSITER_VISION_MODEL`. The server never loads a model itself.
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

- The agent cannot call arbitrary shell commands, edit files, flash hardware or change the project directly. Gated hardware tools arrive with USB support, using the same policy: read-only first, gated writes with the exact command shown, refusals tested, audit entries.
- Pending camera-frame conversations live in server memory for the session id (capped at 16), so a restart drops an unfinished frame request; the visible transcript is saved per project.
- When the local model endpoint is down or returns an error, the API returns 503 with a plain message and no fabricated reply.

## Vision and voice

- **Sources**: desktop webcam, phone rear camera through the PWA, microscope camera through v4l2 or OBS. All captured in the browser with `getUserMedia` over HTTPS. The camera preview has an explicit LIVE indicator.
- **Frames**: a frame is sent when the user asks (See bench or a message while the camera is active) or when the agent requests one and the client resumes with it. Frames are kept in memory and resized to 1024 px max JPEG; they are not stored in the project unless uploaded as a photo.
- **Vision model**: image turns call the configured `vision` role, local only. No image leaves the tailnet.
- **Voice input**: push-to-talk. The browser records, decodes, resamples and encodes 16 kHz mono 16-bit WAV (`web/src/media.ts`), then posts it to `/api/voice/transcribe`. The server runs `whisper-cli -nt -np -l en -ng -m <model>` on CPU with a 120 s timeout. Errors are 400 (bad audio), 503 (binary or model missing) and 502 (whisper failure).
- **Voice output**: `/api/voice/speak` posts to the configured Kokoro OpenAI-compatible `/v1/audio/speech` endpoint (MP3 by default) and returns audio bytes; an unreachable service returns 503 with a plain reason. The browser plays the blob when `Speak replies` is on and strips markdown before speaking.
- **Latency**: turn-based conversation is the Phase 1 target. Continuous listening, wake word and barge-in are later work.
- **Annotations**: the model returns structured marks (box, pin, arrow, text) with normalized coordinates; the UI draws them over the photo and stores them in the project. The model never draws pixels. Users can remove marks or upload photos from a phone camera input.

## Emulation and circuit checks

- **Circuits (built, extended 2026-12-29; parts added 2026-12-31)**: a pure-Python DC solver in `circuit.py`. Union-find nets over terminal strips, four rails, board pins and wires; nodal analysis with Gaussian elimination for resistors, LEDs (color Vf plus series resistance), buttons, diodes (0.7 V forward drop with on/off iteration, 1N4148 and 1N4007 current limits) and buzzers (150 ohm DC load); capacitors and electrolytic capacitors are open at DC and report their voltage drop. Supplies and output pins come from the board template (Uno and Nano at 5 V with 25 ohm, Pico at 3.3 V with 40 ohm, ESP32 at 3.3 V with 30 ohm; the last two resistances are estimates), high-Z when absent. Result adds labeled nets with kinds, node voltages, per-anchor probes, part voltage drops and `capacitors`, `diodes` and `buzzers` readings. Diagnostics cover `short_5v_gnd`, `short_3v3_gnd`, `supply_collision`, `output_short`, `output_conflict`, `led_reversed`, `led_no_resistor`, `led_overcurrent`, `led_dim`, `electrolytic_reversed`, `electrolytic_overvoltage`, `diode_overcurrent`, `buzzer_reversed`, `buzzer_overvoltage`, `floating_pin`, `orphan_wire`, `open_circuit`, `missing_power`, unknown anchor and invalid part codes. The Diagnostics panel reveals an affected part, wire, net or anchor on the click; the Inspector shows pin nets, sources and readings.
- **Virtual meter (built 2026-12-29)**: `POST /api/circuit/measure` in `instruments.py` returns voltage between anchors, part or supply current and power, and unpowered equivalent resistance and continuity. Resistance and continuity refuse a powered bench. LEDs are treated as open, pressed buttons as closed. The meter posts the current unsaved project and refreshes on changes.
- **Lessons (built 2026-12-29)**: Blink on Uno keeps its original six-step check. Ohm's law, series resistors, parallel resistors and LED current add solver-graded topological and numeric checks with hints.
- **Schematic (built 2026-12-29)**: `web/src/schematic.ts` builds deterministic lanes from the solved netlist; `SchematicPanel` renders resistor, capacitor, electrolytic capacitor, diode, buzzer, LED, pushbutton, supply and ground symbols, value labels, current labels and SVG download.
- **Emulation (built 2026-12-29)**: the firmware sketchbook stores sketch files in the project and edits them with undo and autosave. `POST /api/projects/{id}/firmware/compile` saves and compiles `main.ino` with `arduino-cli` (`arduino:avr:uno`), validates paths and size limits, builds in a temporary directory and returns Intel HEX, compiler version, warnings and bounded diagnostics. The browser loads the returned HEX into `avr8js` (`CPU`, `AVRIOPort`, Timer0/1/2), runs 16 MHz time in 16 ms batches capped at 40 ms, watches PB5 (D13) and feeds that state to the bench through a runtime output override. A bundled Blink HEX stays available as a no-toolchain fallback. `npm --prefix web run check:blink` proves the built-in image toggles high, low, high at one-second intervals; a live test compiled the default sketch to 924 bytes and 9 bytes of globals and observed PB5 toggling. Runtime overrides are not saved to the project or undo stack, and simulation never forces bench power on. RP2040/RP2350 (`rp2040js`), ESP32 emulation and multi-board emulation are not built.
- **Compile (built 2026-12-29; ESP32, Pico and DevKit V1 added 2026-12-30)**: `BOARD_TARGETS` in `firmware_compile.py` maps each board to its core, FQBN and output files: `arduino:avr:uno` and `arduino:avr:nano` (`.hex`), `esp32:esp32:XIAO_ESP32S3` and `esp32:esp32:esp32s3` with `CDCOnBoot=cdc,FlashMode=qio,FlashSize=16M,PartitionScheme=app3M_fat9M_16MB,PSRAM=opi` for the LilyGo and N16R8 boards, plus `esp32:esp32:esp32` and `esp32:esp32:esp32doit-devkit-v1` (`.bin`, `.bootloader.bin`, `.partitions.bin`) and `rp2040:rp2040:rpipico` (`.uf2`). Nano clones with the older bootloader need `cpu=atmega328old`; the panel does not switch it yet. Server resolves `KASSITER_ARDUINO_CLI`, `PATH` then `~/.local/bin/arduino-cli`; missing CLI or a missing core returns 503 `firmware_toolchain_unavailable` naming the core. Compile errors return 422 `compile_failed` with diagnostics. Source limits are 64 KiB per file and 256 KiB total across `.ino`, `.h`, `.hpp`, `.c`, `.cpp` and `.S`. On success the upload files and `build.json` (FQBN, sketch name, size and a SHA-256 of the firmware) are saved under `<data>/builds/<project_id>/`.
- **Upload (built 2026-12-30)**: `POST /api/projects/{id}/firmware/upload` takes a port, checks it is a `/dev` character device, checks the saved build matches the current firmware digest and board, then runs `arduino-cli upload --fqbn ... --port ... --input-dir <build>`. Missing build or a changed sketch return 409 `not_compiled` or `stale_build`; a rejected upload returns 422 `upload_failed` with diagnostics. The browser simulation still runs only on the Uno; the other boards report compiled size and upload status.
- **Board templates**: `arduino-uno-r3`, `arduino-nano`, `xiao-esp32s3`, `lilygo-t-display-s3-amoled`, `esp32-s3-n16r8`, `raspberry-pi-pico`, `esp32-devkitc-v4` and `esp32-devkit-v1` exist. Nano, Pico and the two ESP32 boards are JSON files in `server/kassiter_server/` that the solver and the 3D bench both read: rows, pins, use, supplies, logic voltage and positions. The Nano pin rows follow the Arduino Nano full pinout A000005 (30 pins, 5 V logic, 15.24 mm row spacing, 2.54 mm pitch); its two RESET and two GND pins carry numbered names (`RESET1`, `RESET2`, `GND1`, `GND2`) and A6/A7 are input-only. The three S3 boards are two-row JSON boards too: XIAO ESP32S3 (14 pins from the Seeed wiki pinout image, `xiao-1`), LilyGo T-Display S3 AMOLED (28 pins from the LilyGo pinout diagram, `tdisplay-1`) and ESP32-S3 N16R8 (44 pins in L1-L22/R1-R22 order from the Lonely Binary net-list pinout, `s3-1`, with GPIO35 to GPIO37 reserved for the octal PSRAM). Their pin rows are stored from the USB end to the far end; the texture shortens `GPIO` to the printed number. `require_uno` in `boards.py` stops the shield and case tools on other boards; the API answers 409 `board_not_supported`. Compile and upload support all eight through `BOARD_TARGETS`. Mega, other S3/C3 boards and Pi 4/5 pin maps come later; none are claimed now. An ESP32 can act as a physical voltage probe through the hardware bridge, not as a simulated board.
- **PCB export (built 2026-12-29)**: `pcb.py` derives an Uno R3 shield board spec (68.58 x 53.34 x 1.6 mm, four M3 holes, four pin headers J1-J4, placed parts, solved nets and modeled ports). `pcb_tscircuit.py` emits a deterministic TSX board; `api_pcb.py` serves spec, TSX and cached exports through a local `tsci` CLI: Gerbers ZIP, KiCad ZIP, PCB and schematic SVG, Circuit JSON and readable netlist. Export cache keys on project id, saved revision and format. Connector positions are modeled; KiCad ERC/DRC and electrical sign-off are not built.
- **ESP32 carrier boards (built 2026-12-30, v0.5.0)**: optional `project.pcb` stores the board design (outline, thickness, corner radius, mounting holes, module position and rotation, part positions and rotations) with strict validation in `pcb_design.py`; missing parts are auto-placed on a 1 mm grid. `build_board_spec` dispatches to `build_carrier_spec` for `esp32-devkit-v1` and `esp32-devkitc-v4`: headers M1 and M2 are female module sockets at the board's real pin rows, parts carry their pad positions, and `pcb_checks.check_carrier` returns placement and clearance findings in `spec["checks"]`. `pcb_tscircuit.py` renders the rounded outline, module outline, headers, parts, holes and traces. `pcb_exports.py` builds BOM CSV and placement CSV in pure Python for both the shield and the carrier. `web/src/components/BoardEditor.tsx` edits the design in the PCB panel. This is a carrier layout tool around the solved circuit, not a schematic capture or multi-layer routing editor.
- **Casing (built 2026-12-29)**: `mechanical.py` derives board dimensions, holes and ports and generates a two-part Replicator BuildProgram (base, lid, standoffs, M3 holes, USB-B, DC jack and reset openings). Optional Replicator `tools.check` and `tools.printcheck` validation attach when `KASSITER_REPLICATOR_HOME` exists. `kassiter-casing/v1` import packages are validated with strict unknown-field rejection, capped at 1 MiB and reviewed across 11 fit, alignment, fingerprint and print checks. The stored record lives in optional `project.mechanical`; import uses expected-revision locking.
- **Build review (built 2026-12-29)**: `GET /api/projects/{id}/readiness` compiles the sketch on demand and runs circuit, firmware, bench, casing, print, hardware note and fabrication-input checks. Overall status is error, warn or ok. `skip_compile=true` skips compilation.
- **SPICE-level analog** through `eecircuit-engine` (MIT) or ngspice is a later option if the DC solver is not enough. `docs/RESEARCH.md` lists the cross-check plan.

## Hardware bridge

- **Serial bench probe (partial, built 2026-12-29)**: `GET /api/hardware/ports` lists serial ports without opening them. `POST /api/hardware/probe` opens one validated `/dev` path with pyserial, sends `PING` and `SAMPLE` as ASCII JSON lines, validates each reply with size and field limits, closes the port, and compares measured channels with the saved project's expected nets from `analyze_project`. Results carry `ok`, `warn` or `error` findings with plain suggestions. Protocol 1 and safety rules live in `docs/HARDWARE.md`. `firmware/esp32-bench-probe/bench_probe.ino` implements the device side for an ESP32 with 3.3 V-safe channels and divider warnings; it was not compiled against an ESP32 core and no physical hardware was tested.
- **Boards connect by USB to the workstation**, where the server runs. The PWA on a phone controls the session over the tailnet.
- **Upload (built 2026-12-30)**: `arduino-cli upload` runs on the server for a user-pressed Upload. The board must be plugged into the computer running the server: avrdude for the Uno, esptool for the ESP32, uf2conv for the Pico (1200-baud reset, then the RPI-RP2 drive). The agent has no flash or upload tool; erase, reset and supply control are not built. The probe is read-only.
- `arduino-cli` 1.6.1 with `arduino:avr` 1.8.8, `esp32:esp32` 4.0.0 and `rp2040:rp2040` 6.5.0 are the versions tested for firmware compilation.

## Fabrication

- **Handoff exports (partial, built 2026-12-29; build guide 2026-12-31)**: pure-Python `fabrication.py` builds a deterministic netlist JSON, BOM CSV and build-sheet Markdown from the project and the circuit solver's nets. `build_steps.py` turns a saved project into numbered place and wire steps with anchor labels and a checks summary; routes `GET /api/projects/{id}/build-steps` and `GET /api/projects/{id}/export/build-steps.md` serve JSON and Markdown. The Build panel (`BuildPanel.tsx`, `build.css`) ticks steps locally, prints a clean sheet through print CSS and downloads the Markdown. The read-only MCP endpoint at `POST /mcp` (`mcp_server.py`) exposes boards, parts, projects, project read, circuit check, build steps and BOM CSV as seven tools; see `docs/MCP.md`. Routes are `GET /api/projects/{id}/export/netlist.json`, `bom.csv` and `build-sheet.md`; missing projects return the JSON 404 envelope. The Exports panel flushes pending saves before download. Exports include solver warnings and the note that Kassiter did not run electrical sign-off.
- **PCB**: Kassiter exports a project-specific Uno shield PCB and an editable ESP32 carrier board through tscircuit, including Gerbers, KiCad project, SVG and Circuit JSON, plus pure-Python BOM CSV and placement CSV. New parts (capacitor, electrolytic capacitor, diode, buzzer) carry pad positions, footprints and BOM rows in the same specs. Direct `kicad-cli` ERC, DRC, Gerber, Excellon, BOM and CPL calls are not built; the KiCad files come from tscircuit. The carrier board editor covers outline, holes, module placement and part placement on dedicated carrier templates; it does not cover custom footprints, SMD placement, extra headers, schematic capture or multi-layer routing.
- **Enclosure and print**: Kassiter generates a Replicator BuildProgram from the board spec and imports the resulting casing package for fit, alignment, print-report and fingerprint review. Live Replicator MCP construction, STL/3MF export from Kassiter and Cycles renders inside the project view remain to be wired; Replicator owns those outputs today.
- **Rendering**: real-time view for work; Replicator Cycles stills for finished boards and enclosures.
- **Circuit printing**: assume fab-house outputs first (Gerber, Excellon, BOM, CPL), then SVG/PDF for home etching. Milling or conductive ink is out of scope until requested.

## Local-only enforcement

1. No external runtime origins. The page loads only same-origin assets.
2. CSP `default-src 'self'`; `connect-src 'self'`; images limited to self, data and blob.
3. The service worker ignores cross-origin requests and never caches `/api`.
4. Server config lists the only outbound endpoints: llama-swap, Kokoro and whisper are local or tailnet; QEMU, KiCad and Replicator are local processes when built. Settings come from `KASSITER_*` env; the browser never receives service URLs.
5. `scripts/check_local_only.py` scans the built web bundle for URL literals and fails on anything outside a documented inert allowlist. Keep the allowlist empty of runtime origins.
6. No analytics, update pings, error reporting SDKs or remote fonts.

## Decisions

| Date | Decision | Why |
|---|---|---|
| 2026-12-28 | New app, not a Replicator mode | Replicator is a desktop solid-modelling workshop; Kassiter is a real-time browser lab. Shared engine stays behind MCP. |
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
| 2026-12-29 | Firmware stored as optional `firmware.files` in the project document | One project document; old projects still load; sketch source stays portable and compiles only on request. |
| 2026-12-29 | Built-in Blink image encoded by a checked-in Python generator | Host has clang/llvm-mc for AVR but no AVR linker; deterministic encoding plus avr8js timing proves PB5 toggles. |
| 2026-12-29 | Simulation D13 output is a runtime override, not saved or undoable | Avoids undo/autosave churn at 1 Hz while the bench solver still sees the live pin state. |
| 2026-12-29 | Fabrication exports are deterministic pure Python | Reuses solver nets and needs no new dependency; useful handoff before KiCad integration. |
| 2026-12-29 | Local `RoomEnvironment` PMREM instead of drei `Environment` | Removes drei HDRI preset URLs from the bundle; local-only scan is clean. |
| 2026-12-29 | Firmware compile through server-side `arduino-cli` | Runs the real sketch source, keeps toolchain off the browser, and uses a fixed FQBN with no shell. |
| 2026-12-30 | Build output kept per project for upload, keyed by firmware SHA-256 | Upload runs the real `arduino-cli upload` without recompiling; a changed sketch is refused until compiled again. |
| 2026-12-30 | Upload through the server's ports, not WebSerial | Reuses the pyserial scan and arduino-cli recipes; the trade-off is the board must be plugged into the server machine. |
| 2026-12-29 | Archives are validated zip bundles with fresh project ids on import | Backups stay portable without trusting member paths, hashes or sizes. |
| 2026-12-29 | Bench probe is read-only serial JSON with fixed bounds | Live troubleshooting starts read-only; no flash or supply writes before gated hardware tools exist. |
| 2026-12-29 | Phone dock is a tabbed sheet under a fixed stage | Keeps the bench visible while panels stay one tap away on a small screen. |
| 2026-12-29 | Diagnostic checks expose titles, suggestions and reveal targets | The solver remains the source of truth; the UI explains each finding and shows it on the bench. |
| 2026-12-29 | Resistance and continuity refuse powered benches | Mirrors a real ohmmeter and avoids presenting an active circuit as a passive measurement. |
| 2026-12-29 | Lessons graded by topology and solver readings | Keeps guidance tied to the real circuit instead of fixed part ids or click sequences. |
| 2026-12-29 | PCB export through a local tscircuit CLI with bounded cache | Reuses a real EDA toolchain without bundling a 90 MB CLI in the browser; caching keeps previews fast per saved revision. |
| 2026-12-29 | Uno shield is the first carrier board model | Matches the only simulated controller; connector positions stay explicitly modeled until validated against hardware. |
| 2026-12-29 | Replicator exchange is a generated BuildProgram plus imported casing package | Keeps exact solid modelling and print checks in Replicator while Kassiter checks fit, alignment and project fingerprints. |
| 2026-12-29 | Kassiter is a multi-board bench, not an Uno tool | The operator wants ESP32, Pico and similar boards. Uno-only tools refuse other boards until they support them. |
| 2026-12-29 | Build review compiles firmware on demand and never edits the project | Gives one honest Ready, Review warnings or Not ready result without saving derived state. |
| 2026-12-30 | Custom carrier design lives in optional `project.pcb` and only overrides outline, holes and placements | One project document; old projects load unchanged; nets, parts and footprints still come from the saved circuit and the board template. |
| 2026-12-30 | Carrier board checks run in pure Python on the spec | Fast and deterministic in the panel; they cover placement and clearances, not electrical rules or routing. |
| 2026-12-30 | BOM and placement CSV are generated in Python, not through tsci | Fab handoff files stay available without the CLI and use board-centred mm converted to a lower-left origin. |
| 2026-12-30 | Carrier boards come before a full PCB editor | The verified breadboard circuit to an orderable board is Kassiter's difference; arbitrary schematic capture and dense multi-layer routing stay out of scope for now. |
| 2026-12-31 | Capacitors are open at DC; diodes and buzzers use simple DC models | Keeps the nodal solver exact for resistors and LEDs while covering polarity, voltage rating and forward current checks without a SPICE dependency. |
| 2026-12-31 | Build steps are generated on the server from the saved project | One generator feeds the Build panel, the Markdown export and the MCP tool; the browser stays a view. |
| 2026-12-31 | MCP is read-only, local and stateless | External chats can read the bench catalog, check and build steps without changing project data; the same loopback and tailnet trust as the API applies. |
| 2026-12-31 | Arduino Nano pin map from the Arduino full pinout PDF, not from a clone | The official A000005 pinout and mechanical dimensions match the DIP-30 header; clones vary in USB chip and bootloader and the docstring says so. |
| 2027-01-01 | ESP32-S3 boards use the 16 MB, OPI PSRAM, QIO, 3 MB APP partition target from the makers | LilyGo and Lonely Binary both instruct ESP32S3 Dev Module with those settings for N16R8 modules; the XIAO keeps its own board definition. |
| 2027-01-01 | N16R8 octal PSRAM pins GPIO35 to GPIO37 are reserved | The Lonely Binary net-list pinout shows them on the header while the octal PSRAM uses them; the solver refuses to drive them as outputs. |
| 2027-01-01 | Bench modules are JSON catalog entries on the mat with `<moduleId>:<pin>` jumper anchors | One portable file per breakout holds pins, supply and logic limits and sources; the bench checks DC supply and logic levels without simulating bus protocols. |
| 2027-01-01 | One breadboard per project, 600-point or 400-point chosen at creation | Keeps existing hole anchors unchanged; a 400-point board uses columns 1 to 30 and rails 1 to 25. |
| 2027-01-01 | Module catalog validates from public sources; clone variation is written down | Pin order and limits come from maker manuals and datasheets; estimated dimensions and clone differences live in each file's source and notes. |

## Open questions

- Home etching output: SVG/PDF masks, or a KiCad plot preset?
- Which scope/LA hardware will the first diagnostics phase support?
- Should the repo be public (MIT) or private? Dependencies stay permissive either way.
- Which carrier footprints come next: generic pin headers and connectors, SMD passives, or a Raspberry Pi Pico carrier?
- Physical ESP32 bench-probe power conditioning, divider calibration and enclosure fit still need bench verification.
- Kokoro TTS is optional: add a fallback voice, or accept the clear 503 when it is down.
