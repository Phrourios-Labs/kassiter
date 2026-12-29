# Padstack plan

Each phase ends with a check that proves it. A phase stays open until the check passes in a clean shell.

## Phase 0: scaffold (done, 2026-12-28)

- Local-first repository with README, AGENTS, architecture, plan, references and brand docs.
- FastAPI server on loopback, `/api/health`, security headers, static PWA mount, tests.
- React 19 + Vite + Three.js PWA shell with Learn and Lab modes and a procedural 3D bench preview (breadboard, Uno-style board, jumpers, LED, resistor).
- PWA manifest, icons, service worker, local-only check script.
- Proof: `./scripts/check.sh` passes; the built page loads from the server in a browser.

## Phase 1: the bench and the agent

Goal: the loop that makes Padstack different works on one project.

- Project store: create, open, save, list; one `project.json` per project; attachments folder; undo for edits.
- 3D bench: parts tray, place and move parts, breadboard hole snapping, wire drawing, selection and inspector.
- Small DC check: supply, resistor, LED, button; warns on short and unsafe LED current before power.
- Learn shell: first guided project (blink an LED on Uno) with step checks and hints. Lab shell reveals free build and notes.
- Local agent: server tool loop with project read, view highlight, camera frame request and annotation patch. Chat panel with transcript.
- Camera and voice: webcam and phone capture, push-to-talk STT via `whisper-cli`, sentence TTS via Kokoro, explicit Live indicator.
- Photo upload from the phone into the project as an attachment with annotation layers.
- PWA served by FastAPI and published through `tailscale serve`.
- Egress check: `scripts/check_local_only.py` already runs in `./scripts/check.sh`; widen it as the server grows.

Exit check: from a phone on the tailnet, open Padstack over HTTPS, start the blink project, place an LED and resistor, ask the agent by voice where to put the resistor, and get a pin highlight on screen; save and reopen the project on the desktop.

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

Start Phase 1 with the project store, the wireable 3D bench, and the agent tool loop in that order. Keep the scaffold's panels honest until each piece lands.
