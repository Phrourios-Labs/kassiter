# Kassiter plan

Each phase ends with a check that proves it. A phase stays open until the check passes in a clean shell.

## Phase 0: scaffold (done, 2026-12-28)

- Local-first repository with README, AGENTS, architecture, plan, references and brand docs.
- FastAPI server on loopback, `/api/health`, security headers, static PWA mount, tests.
- React 19 + Vite + Three.js PWA shell with Learn and Lab modes and a procedural 3D bench preview (breadboard, Uno-style board, jumpers, LED, resistor).
- PWA manifest, icons, service worker, local-only check script.
- Proof: `./scripts/check.sh` passes; the built page loads from the server in a browser.

## Phase 1: the bench and the agent (built 2026-12-28; UI/3D pass 2026-12-29; field check pending)

Goal: the loop that makes Kassiter different works on one project.

Delivered:

- Project store: create (Blink lesson or blank bench), open, rename, save, list; one `project.json` per project plus `assets/` and `chat.json`; atomic writes, revision conflict checks and browser undo/redo.
- 3D bench: parts tray (220 ohm and 1 k ohm resistors, red and green LEDs, pushbutton), place and move parts on breadboard holes, wires to holes, rails and board pins, selection and inspector, procedural Uno R3 pin labels and silkscreen.
- DC check: 5 V and 3V3 rails, D13 output, resistors, LEDs and buttons; nets, current readings, short and overcurrent warnings before and while powered.
- Learn shell: Blink on Uno with six checked steps and hints. Lab shell: free bench, inspector, diagnostics.
- Local agent: server tool loop (`read_project`, `check_circuit`, `highlight`, `focus`, `request_camera_frame`, `annotate_photo`, `propose_patch`), transcript in `chat.json`, Apply/Dismiss for proposed ops, camera frame request and resume.
- Camera and voice: webcam preview with explicit LIVE indicator and one-frame capture; push-to-talk recording converted to 16 kHz mono WAV and sent to `whisper-cli`; Kokoro TTS endpoint with clear 503 when the service is down.
- Photos: phone/file photo upload stored as original assets, normalized annotation overlays from the agent, per-mark removal, photo analysis through the agent.
- PWA served by FastAPI on loopback 8768; systemd user unit on workstation; `tailscale serve` HTTPS on port 8768 exposing it to the tailnet only.
- Egress check: `scripts/check_local_only.py` runs in `./scripts/check.sh` and reports only inert URL literals.

Proof so far (2026-12-28):

- `./scripts/check.sh` exits 0: 71 server tests, TypeScript check, Vite production build, local-only check.
- Live HTTP smoke on a test server and on the workstation deployment: create project, circuit check, save/conflict, photo upload/fetch, annotation save, agent tool call against a scripted local OpenAI-compatible stub (highlight action returned and chat saved), agent unavailable returns 503, live whisper-cli transcription of an espeak sample returned the expected sentence on workstation.
- Tailnet HTTPS check from devbox: `/`, `/api/health`, manifest, service worker and icons return 200 with CSP and Permissions-Policy.

Still open for the exit check:

- Browser visual and touch check (Browser switch was off during the build session): place parts and wires by hand, confirm labels, highlights and mobile layout.
- Live model call through llama-swap (`agent`/`vision` aliases) was not run because no chat model was loaded and the GPU was left idle. Test with a small prompt once allowed.
- Kokoro TTS could not be verified live: `KASSITER_TTS_URL` timed out; the API returns the documented 503 until Kokoro is running.
- Real microphone capture in a browser and phone camera permissions over HTTPS are unverified on hardware.

Added 2026-12-29:

- UI polish pass on the shell, docks, panels, typography, spacing, copy, focus states and mobile layout; 4 px spacing rhythm, sentence-case copy, 16 px icons and touch targets sized for phones.
- 3D bench visual pass with local procedural textures for the FR4 board, silkscreen, molded breadboard, parts and bench mat; instanced header pins and solder fillets, detailed Uno connectors and chip, warm and cool lights, contact shadows and aspect-aware camera framing. Local `RoomEnvironment` PMREM avoids remote HDRI presets.

Proof (2026-12-29):

- `./scripts/check.sh` exits 0: 93 server tests, web typecheck, `npm --prefix web run check:blink`, Vite production build (611 modules) and local-only bundle check (8 inert URL literals, no runtime origins).
- `npm --prefix web run check:blink` output: `PASS blink hex: 18 words (36 bytes)`, `PASS machine: PB5 high at 1000 cycles, low at 16001000 cycles, high at 32001001 cycles`, `PASS simulation: pin13 high -> low -> high, stopped at 32032001 cycles`, `PASS defaults: old project without firmware adopts main.ino Blink`.
- Live HTTP smoke on a test server: create Blink project with firmware, save edited firmware, check circuit with powered D13 (12.955 mA LED), download netlist JSON, BOM CSV and build-sheet Markdown, and verify 404 envelope for a missing project. Built bundle contains the firmware and export panels.
- Still unverified: browser rendering and interactions for the new UI, 3D scene and FirmwarePanel; the Browser switch was off during the session.

## Phase 2: firmware, emulation and real boards (partial, started 2026-12-29)

Built 2026-12-29:

- Firmware sketchbook in `ProjectDoc.firmware` with default Blink `main.ino`, optional for old projects; `FirmwarePanel` textarea with undo and autosave; reset to built-in Blink source.
- Real bare-metal ATmega328P Blink Intel HEX generated deterministically by `web/src/firmware/build_blink.py`; avr8js `CPU`, `AVRIOPort` and Timer0/1/2 run at 16 MHz in 16 ms batches, watch PB5 (D13) and drive D13 through a runtime output override on the bench. `npm --prefix web run check:blink` proves PB5 toggles at one-second intervals.
- Source compilation built 2026-12-29: `POST /api/projects/{id}/firmware/compile` runs `arduino-cli` 1.6.1 with `arduino:avr` 1.8.8 for `arduino:avr:uno`, returns Intel HEX and diagnostics, and the Firmware panel compiles the saved sketch then runs the returned bytes. The default Blink sketch compiles to 924 bytes of program storage and 9 bytes of globals. The built-in Blink image remains as a no-toolchain fallback.
- Server tests for firmware defaults, validation, compilation and old projects without firmware.
- Added 2026-12-30: compile targets for the ESP32-DevKitC V4 and Pico, compiled output kept in `<data>/builds/<project_id>/`, and `POST /api/projects/{id}/firmware/upload` running `arduino-cli upload` for the selected serial port, with stale-sketch checks and tests. No upload on real hardware yet.
- Added 2026-12-31: Arduino Nano board (30-pin pin map from the Arduino Nano full pinout A000005, 5 V logic, blue 3D board, instance `nano-1`) and compile target `arduino:avr:nano`. Blink compiles through the API; no real upload yet.
- Added 2027-01-01: Seeed XIAO ESP32S3 (14 pins), LilyGo T-Display S3 AMOLED (28-pin header) and ESP32-S3 N16R8 (44 pins from the Lonely Binary net-list pinout, GPIO35-37 reserved for octal PSRAM). Compile targets: `esp32:esp32:XIAO_ESP32S3`, and `esp32:esp32:esp32s3` with 16 MB flash, OPI PSRAM, QIO and the 3 MB APP partition for the LilyGo and N16R8. All three compile Blink through the API; no real upload yet.
- Added 2027-01-01: 25 bench modules on the mat from JSON files in `server/kassiter_server/modules/` (CC1101, PN532, RDM6300, RC522, NRF24L01+, HC-05, NEO-6M, DHT22, DS18B20, BMP280, BH1750, MPU6050, MQ-2, LDR, HC-SR04, HC-SR501, SG90, SSD1306, LCD1602 I2C, TM1637, relay, DS3231, microSD, ADS1115, MAX7219). Module pins wire with `<moduleId>:<pin>` anchors; the solver checks missing power or ground, reversed supply, overvoltage, undervoltage and logic overvoltage. Modules appear in 3D, schematic, Inspector, Build guide, netlist, BOM and MCP `list_modules`; `GET /api/modules` serves the catalog. New benches can pick a 400-point breadboard (30 columns, four 25-hole rails, 84 x 54.3 mm) or the 600-point board.

Still open:

- Firmware editor and file tree are minimal (entry file plus source editor); add sketch files and PlatformIO support.
- AVR emulation beyond compiled Blink sketches; RP2040 emulation with `rp2040js` in a Web Worker; an ESP32 emulator; multi-board projects; serial monitor; browser-side upload without the server; ESP32-S3 and other board pin maps.
- Circuit coupling beyond D13 output override; GPIO inputs and virtual parts.
- ESP32 first pass on local QEMU, GPIO and serial bridged to the bench.
- Board templates: Uno R3, Nano, XIAO ESP32S3, LilyGo T-Display S3 AMOLED, ESP32-S3 N16R8, Pico, ESP32-DevKitC V4 and ESP32 DevKit V1 exist on the bench with compile targets. Next: Mega, other S3/C3 boards and Pi 4/5 pin maps, plus more modules and carrier-board module footprints.
- Real hardware: flash through esptool, avrdude, OpenOCD or picotool behind explicit approval; audit entries. The read-only serial bench probe exists now.
- Lab mode diagnostics: serial console, logic/serial capture import, scope snapshot read.

Exit check: blink on the Uno simulator, then the same project flashes a real board over USB after one approval; the serial monitor confirms the run; the audit log holds the flash command and result.

## Phase 3: fabrication and repair (partial, started 2026-12-29)

Built 2026-12-29:

- Backend fabrication exports: deterministic netlist JSON, BOM CSV and build-sheet Markdown from the project and solver nets, with tests. Routes live under `/api/projects/{id}/export/`; the Exports panel flushes pending saves and downloads them.
- Project archives: `GET /api/projects/{id}/archive.zip` and `POST /api/projects/import` with path, size, hash and shape checks; import creates a new project id at revision 1.
- Carrier PCB export built 2026-12-29: Uno R3 shield spec, deterministic tscircuit TSX, Gerbers ZIP, KiCad ZIP, PCB and schematic SVG, Circuit JSON and readable netlist. Real `tsci` 0.0.3393 export verified on Blink; exports cache per saved revision. Connector positions are modeled.
- ESP32 carrier board editor built 2026-12-30: `project.pcb` outline, holes, module and part placements for the ESP32 DevKit V1 and ESP32-DevKitC V4; geometric board checks; BOM CSV and placement CSV in Python; carrier TSX with rounded outline, module socket, parts and routed traces through `tsci`; browser SVG editor with drag, rotate and undo. Verified with a three-part carrier export (six routed traces, no errors) and a browser run on desktop and a 390 px phone viewport.
- Casing loop built 2026-12-29: Replicator BuildProgram with base, lid, standoffs, holes and port openings; real Replicator `tools.check` reported 18 ops, 2 parts, 151 x 24 x 60 mm, 0.04 kg and zero issues; `printcheck` reported zero issues, 1.144 mm minimum wall. `kassiter-casing/v1` import package passes 11 fit, alignment, fingerprint and print checks.
- Build review built 2026-12-29: combines circuit, on-demand firmware compile, bench, casing, print, hardware note and fabrication inputs. Blink with the imported casing reports Ready: 5 pass, 2 notes.
- Guided build steps and local MCP built 2026-12-31: `GET /api/projects/{id}/build-steps` and `/export/build-steps.md` turn a saved project into numbered place and wire steps with a checks summary; the Build panel ticks steps, prints a clean sheet and downloads Markdown. `POST /mcp` exposes seven read-only MCP tools (boards, parts, projects, project read, circuit check, build steps, BOM).

Still open:

- Direct `kicad-cli` ERC, DRC and Gerber runs; current KiCad files come from tscircuit.
- Replicator MCP bridge for live solid editing, STL/3MF export from Kassiter and Cycles renders inside the project view. The BuildProgram export and casing import review exist now.
- Repair workflow: photo or microscope capture, crop and zoom, model marks parts and test points, checklist with meter or scope steps; originals kept, findings labelled.
- Part inventory linked to a parts list file; project log entries with photos, measurements and settings.
- More carrier templates and footprints: Raspberry Pi Pico carrier, generic pin headers, SMD passives, HDMI, USB, FPC and ribbon connectors.

Exit check: one project produces a fab-ready Gerber set and BOM, a printable enclosure checked by Replicator, and a render; a board photo yields an annotated repair sheet with at least one verified identification.

## Phase 4: depth and curriculum (built 2026-12-29; extended 2026-12-31)

Built 2026-12-31:

- Four new bench parts: ceramic capacitor, electrolytic capacitor, diode (1N4148, 1N4007) and active buzzer, with solver readings and checks, 3D bench models, schematic symbols, Inspector readings, PCB footprints, BOM and build-sheet rows.

Built 2026-12-29:

- Structured circuit diagnostics with labeled nets, node voltages, probes and part voltage drops; new checks for 3V3 short, supply collision, output short or conflict, reversed LED, missing current limiting, floating pins, orphan wires, open circuit and missing power. Clickable Diagnostics and richer Inspector.
- Virtual meter API and panel: voltage, current, power, resistance and continuity. Blink reads 4.676 V D13 to GND and 12.955 mA; series 220+220 reads 440 ohm, parallel reads 110 ohm, open paths read O.L.
- Five solver-graded lessons with selector: Blink on Uno, Ohm's law, series resistors, parallel resistors and LED current.
- Live schematic SVG panel from the solved netlist with ANSI symbols, current labels and download.
- Tidy 3D bench: camera fit from real bounds, buried-board geometry fix, deterministic low wire arcs with Dupont plugs, larger parts, designator sprites and clearer lighting.
- University-style shell polish and phone layout fix: fixed stage above a tabbed dock sheet, build-review and new panels, 320px overflow check, short landscape side-by-side, WebGL fallback.
- Hardware probe UI and legacy-port filtering; serial protocol, ESP32 sketch and read-only compare with solver expectations.
- Cited research notes in `docs/RESEARCH.md` (36 sources) and project docs for PCB, casing and hardware.

Still open:

- More circuit simulation: SPICE cross-check, transient and AC layers, virtual scope and logic analyzer.
- More boards and connectors; live Replicator solid/print output; classroom evaluation with pre/post concept checks.
- Continuous voice session with barge-in once local latency supports it.
- Multi-board projects and taught examples for the lab's own hardware (handheld, A12 board study).

## Deferred

- Raspberry Pi Linux emulation.
- A general-purpose PCB layout editor with schematic capture, arbitrary footprints and multi-layer routing. Kassiter's carrier board editor covers placement around the solved circuit.
- Full-duplex wake-word voice.
- Any cloud sync, accounts or telemetry.
- Mobile native applications.

## Immediate next step

Field-check the app on a phone and desktop with the Browser switch on: touch gestures, safe areas, camera and microphone permissions, and a live `agent` or `vision` turn through llama-swap. Test the ESP32 bench-probe sketch and divider on real hardware. Run a test print of the generated case and measure fit. Order one small ESP32 carrier board from the exported Gerbers and BOM, build it and record what failed. Then add the next footprints (headers and connectors, SMD parts) and transient/SPICE checks.
