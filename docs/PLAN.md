# Padstack plan

Each phase ends with a check that proves it. A phase stays open until the check passes in a clean shell.

## Phase 0: scaffold (done, 2026-12-28)

- Local-first repository with README, AGENTS, architecture, plan, references and brand docs.
- FastAPI server on loopback, `/api/health`, security headers, static PWA mount, tests.
- React 19 + Vite + Three.js PWA shell with Learn and Lab modes and a procedural 3D bench preview (breadboard, Uno-style board, jumpers, LED, resistor).
- PWA manifest, icons, service worker, local-only check script.
- Proof: `./scripts/check.sh` passes; the built page loads from the server in a browser.

## Phase 1: the bench and the agent (built 2026-12-28; field check pending)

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

## Phase 2: firmware, emulation and real boards

- Firmware editor and file tree; compile with arduino-cli or PlatformIO on the server.
- AVR emulation with `avr8js` and RP2040 emulation with `rp2040js` in Web Workers, with virtual parts and serial monitor.
- Circuit coupling: GPIO pins drive the project's virtual parts; the DC/event layer reports state.
- ESP32 first pass on local QEMU, GPIO and serial bridged to the bench.
- Board templates: Uno R3, Pico, ESP32 DevKit; then Nano, Mega, C3/S3, Pi 4 and 5 pinout-only targets.
- Real hardware: serial scan and read from `lab-mcp`; build and flash through esptool, avrdude, OpenOCD, picotool behind explicit approval; audit entries.
- Lab mode diagnostics: serial console, logic/serial capture import, scope snapshot read.

Exit check: blink on the Uno simulator, then the same project flashes a real board over USB after one approval; the serial monitor confirms the run; the audit log holds the flash command and result.

## Phase 3: fabrication and repair

- Netlist export and KiCad handoff; `kicad-cli` ERC, DRC, Gerber, Excellon, BOM and CPL through gated tools.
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

Verify Phase 1 in a real browser on desktop and phone (Browser switch on), run one live `agent` and `vision` turn with llama-swap, and start Kokoro (gpu-host) to check spoken replies. Then start Phase 2 with the firmware editor and `avr8js` blink simulation for the same Uno project.
