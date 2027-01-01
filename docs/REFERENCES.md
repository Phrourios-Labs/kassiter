# References and licences

Checked 2026-12-28; updated 2026-12-29. Kassiter takes behaviour and architecture lessons from these projects. It does not copy code or assets from any project without a permissive licence.

## Prior art

| Project | Stars | Licence | What to learn | What not to do |
|---|---|---|---|---|
| `DhananiParita/Robotics-Lab` | 0 | none (all rights reserved) | The first inspiration for this project. Next.js and React Three Fiber, eight procedural boards, a breadboard with a small nodal solver, a soldering game and a recorder. It covers more boards and parts than Kassiter. | Do not copy code, part models, layout or name. Compared 2026-12-29 at `4df303f`: no shared run of 30 code tokens; the four shared 20-token runs are one invisible click target written the usual React Three Fiber way. |
| `Albatany/VoltCraft` | 14 | MIT | Closest full browser workbench: 3D table, 146 parts, guided projects, code runner, English and Indonesian. Its README cites Robotics Lab as inspiration. | Keep attribution if any code is reused. Prefer writing our own and use it as a behaviour reference. |
| `davidmonterocrespo24/velxio` | 4.7k | AGPLv3 plus commercial licence | Architecture: browser AVR and RP2040 with `avr8js`/`rp2040js`, server QEMU for ESP32 and STM32, compile/flash, serial, instruments, MCP server. | Do not fork or copy code unless Kassiter is AGPL. The self-hosted build drops STM32, Pi Linux and branded boards. |
| `SimonThuillier/simple-circuit-engine` | 11 | MIT | Three.js circuit editor and simulation library with a simple discrete graph model for teaching. | Its model is not physical; good for lessons, not for analog accuracy. |
| `paliguid/BreadBoard` | 0 | none | React + three.js procedural part models with a nodal solver. | No licence; read ideas only. |
| `ryyansafar/openbreadboard` | 2 | none | Browser 3D breadboard scaffold, early. | No licence. |
| `RephilStudios/Breadboard-3D` | 0 | none | Single-page breadboard with a local Ollama circuit prompt. | No licence. |
| `GeneralElectrician/interactive-circuit-simulator` | 0 | none | Three.js breadboard with modified nodal analysis and LED current lighting. | No licence. |
| `ShafinRME/robosim-studio` | 1 | MIT | Early circuit lab with a broad roadmap. | Very early. |
| `boraiks/circuitplan.com` | 447 | AGPL-3.0 | Schematic photo, KiCad, LTspice and SPICE import into a step-by-step breadboard build; a catalog of 466 datasheet-checked parts and 48 modules; checks before power; sharing and MCP. | Do not copy code, catalog files or text: the licence is AGPL-3.0. Kassiter writes its own solver, parts and build guide and offers them local-first, with a 3D bench, firmware, PCB and casing it does not have. |
| `wokwi/wokwi-elements` | 278 | MIT | Web components for electronics part visuals. Wokwi simulator itself is closed. | 2D part visuals, not a 3D bench. |
| `tscircuit/tscircuit` | 3.2k | MIT | Electronics as code with a 3D PCB viewer. | PCB-first, not breadboard-first. |

Wokwi and Tinkercad Circuits are closed products. Fritzing is a desktop application with a 2D breadboard view. CircuitJS is GPL-2.0.

## Libraries Kassiter can build on

| Component | Licence | Use |
|---|---|---|
| `wokwi/avr8js` | MIT | AVR emulation; 0.21.2 runs the built-in Blink image in the browser main thread today, Web Worker later |
| `wokwi/rp2040js` | MIT | RP2040 emulation in a Web Worker |
| `eecircuit-engine` | MIT | Optional later SPICE layer through ngspice compiled to WASM |
| Three.js, React Three Fiber, drei, Zustand | MIT | 3D bench and UI state |
| React, Vite, TypeScript | MIT / Apache-2.0 | PWA build and runtime |
| Replicator (`T-Crypt/replicator`) | MIT | Enclosure modelling, print checks, STL/3MF, Cycles renders over MCP |
| QEMU | GPL-2.0 (project licence) | ESP32 and other server-side emulation as a separate process |
| KiCad CLI | GPL-3.0 | ERC, DRC, Gerber, Excellon, BOM and CPL as a separate process |

## Local services the app calls

These run on your own machine or private network, not in a third-party cloud:

- An OpenAI-compatible model server, such as llama-swap, at `http://127.0.0.1:9090/v1` with `agent` and `vision` models.
- Kokoro TTS at `http://127.0.0.1:8880`.
- `whisper-cli` with a local ggml model for speech to text.

All of these stay loopback or tailnet. No app traffic goes to an outside host.

Kassiter server dependencies are permissive: FastAPI (MIT), Uvicorn (BSD-3-Clause), pydantic (MIT), httpx (BSD-3-Clause), python-multipart (Apache-2.0), pyserial (BSD-3-Clause), pytest (MIT, development only). Frontend dependencies remain MIT/Apache-2.0 as listed above; the 2026-12-29 firmware slice added `avr8js` 0.21.2 (MIT). Fabrication, diagnostics, meter, archive, PCB spec, casing and readiness modules use only the Python standard library and existing solver modules. `tscircuit` is not bundled; the local `tscircuit` CLI (version 0.0.3393 installed outside the repo) runs as a separate process for PCB exports. `arduino-cli` 1.6.1 with `arduino:avr` 1.8.8 runs as a separate local process for firmware compile. Replicator 0.4.0 (MIT) runs as an optional local Python process for `tools.check` and `tools.printcheck` validation; casing generation and review run without it.

## Hardware tools to grow into

- Built 2026-12-29: read-only serial bench probe (`GET /api/hardware/ports`, `POST /api/hardware/probe`) and `firmware/esp32-bench-probe/bench_probe.ino`; details in `docs/HARDWARE.md`. No flashing or supply writes exist yet.

