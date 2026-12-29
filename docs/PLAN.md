# Padstack plan

Each phase ends with a check that proves it. A phase stays open until the check passes in a clean shell.

## Phase 0: scaffold (done, 2026-12-28)

- Local-first repository with README, AGENTS, architecture, plan, references and brand docs.
- FastAPI server on loopback, `/api/health`, security headers, static PWA mount, tests.
- React 19 + Vite + Three.js PWA shell with Learn and Lab modes and a procedural 3D bench preview (breadboard, Uno-style board, jumpers, LED, resistor).
- PWA manifest, icons, service worker, local-only check script.
- Proof: `./scripts/check.sh` passes; the built page loads from the server in a browser.

## Phase 1: the bench and the agent (built 2026-12-28; UI/3D pass 2026-12-29; field check pending)

Goal: the loop that makes Padstack different works on one project.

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
- Kokoro TTS could not be verified live: gpu-host was offline and `PADSTACK_TTS_URL` timed out; the API returns the documented 503 until Kokoro is running.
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
- Real bare-metal ATmega328P Blink Intel HEX generated deterministically by `web/src/firmware/build_blink.py`; avr8js `CPU` and `AVRIOPort` run at 16 MHz in 16 ms batches, watch PB5 (D13) and drive D13 through a runtime output override on the bench. `npm --prefix web run check:blink` proves PB5 toggles at one-second intervals. Source compilation from the editor is not built; the simulation runs the built-in image and says so in the UI.
- Server tests for firmware defaults, validation and old projects without firmware (16 tests).

Still open:

- Firmware editor and file tree are minimal (entry file plus source editor); compile with arduino-cli or PlatformIO on the server from edited source.
- AVR emulation beyond the built-in Blink image; RP2040 emulation with `rp2040js` in a Web Worker; multi-board projects; serial monitor.
- Circuit coupling beyond D13 output override; GPIO inputs and virtual parts.
- ESP32 first pass on local QEMU, GPIO and serial bridged to the bench.
- Board templates: Uno R3 exists; Pico, ESP32 DevKit, Nano, Mega, C3/S3 and Pi 4/5 pinouts come next.
- Real hardware: serial scan and read from `lab-mcp`; build and flash through esptool, avrdude, OpenOCD, picotool behind explicit approval; audit entries.
- Lab mode diagnostics: serial console, logic/serial capture import, scope snapshot read.

Exit check: blink on the Uno simulator, then the same project flashes a real board over USB after one approval; the serial monitor confirms the run; the audit log holds the flash command and result.

## Phase 3: fabrication and repair (partial, started 2026-12-29)

Built 2026-12-29:

- Backend fabrication exports: deterministic netlist JSON, BOM CSV and build-sheet Markdown from the project and solver nets, with tests. Routes live under `/api/projects/{id}/export/`; the Exports panel flushes pending saves and downloads them.

Still open:

- KiCad handoff and `kicad-cli` ERC, DRC, Gerber, Excellon, BOM and CPL through gated tools; no KiCad integration yet.
- Replicator MCP bridge: board dimensions and holes to enclosure solids, printability report, STL/3MF, Cycles render shown inside the project view.
- Repair workflow: photo or microscope capture, crop and zoom, model marks parts and test points, checklist with meter or scope steps; originals kept, findings labelled.
- Part inventory linked to `hardware-lab/docs/bom.csv` and `lab-inventory.md`; project log entries with photos, measurements and settings.

Exit check: one project produces a fab-ready Gerber set and BOM, a printable enclosure checked by Replicator, and a render; a board photo yields an annotated repair sheet with at least one verified identification.

## Phase 4: depth and curriculum

- Full Learn curriculum across boards with progression, quizzes and Socratic hints.
- More circuit simulation: `eecircuit-engine` analog layer, mixed signal checks, virtual scope and logic analyzer.
- More boards, sensors and modules from a verified data library.
- Continuous voice session with barge-in once local latency supports it.
- Multi-board projects and taught examples for the lab's own hardware (handheld, A12 board study).

## Deferred

- Raspberry Pi Linux emulation.
- In-browser PCB layout editor.
- Full-duplex wake-word voice.
- Any cloud sync, accounts or telemetry.
- Mobile native applications.

## Immediate next step

Field-check the redesigned UI, 3D bench and FirmwarePanel in a real browser on desktop and phone with the Browser switch on; place and wire parts, run the Blink simulation, check the exports and mobile layout. Run one live `agent` and `vision` turn with llama-swap. Then add source compilation for the firmware editor and more board templates for Phase 2.
