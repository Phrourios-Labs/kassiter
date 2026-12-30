# Changelog

## 0.4.0

### Added

- Compile the sketch for the ESP32-DevKitC V4 and Raspberry Pi Pico on the server, with the same
  limits and error reports as the Uno. The ESP32 produces a `.bin` with its bootloader and partition
  table; the Pico produces a `.uf2`. Browser simulation stays Uno-only.
- Upload the compiled sketch over USB from the Firmware panel. Choose a port from a scan (Pico and
  ESP32 ports are labelled) and press Upload to board. The server runs `arduino-cli upload` against
  the computer it runs on, so the board must be plugged into that computer. The sketch must not
  change between compile and upload.
- The serial port scan labels Raspberry Pi boards as Pico.
- ESP32 DevKit V1, the common 30-pin DOIT board found in starter kits, on the bench and in compile
  (FQBN `esp32:esp32:esp32doit-devkit-v1`). Its pin map comes from two published pinout diagrams
  checked against each other.

### Changed

- The build review compiles for every supported board.
- Board `require_uno` now covers only the shield and case tools.

### Fixed

- The ESP32 bench-probe sketch compiles with ESP32 core 4.0.0. A constant named `LINE_MAX` clashed with
  a system macro.

## 0.3.0

### Added

- Raspberry Pi Pico and ESP32-DevKitC V4 on the bench, with their real pin order, 3.3 V outputs,
  circuit check, meter, schematic, parts list and build sheet. Choose the board when you start a lab
  bench. Compile, simulation, shields, cases and lessons still need the Uno.
- The circuit check stops you when 5 V reaches a 3.3 V pin, directly or through a resistor, and when a
  wire uses the ESP32 pins that run its flash chip.
- The Inspector can drive any output pin, not only D13.
- Printable fit check on Letter and A4, a board layout that shows without an export, and pin hints.

### Changed

- Shield, case and compile routes answer 409 `board_not_supported` for other boards, so you never get
  an Uno file by mistake.
- The project is now called Kassiter; it was Padstack. Environment variables start with `KASSITER_`,
  data lives in `~/.local/share/kassiter`, and casing packages use `kassiter-casing/v1`. Move your
  data folder and export old casings again.

### Security

- The server refuses unknown host names and requests from other websites. Before this, a page open
  in the same browser could reach a running Kassiter. If you publish Kassiter through a proxy or
  `tailscale serve`, add its name to `KASSITER_ALLOWED_HOSTS` or it will answer 400.

### Fixed

- The schematic no longer says "Powered" while bench power is off.
- The Uno R3 now matches KiCad's footprint in the bench, PCB and casing. Boards and cases exported
  before 2026-12-29 have the wrong positions: export them again.
- The casing lets the USB socket through, and parts on the shield stay clear of it.

## 0.2.0

The first working bench: breadboard, DC solver, meter, five lessons, schematic, firmware compile and
Blink simulation, shield export, casing generation and review, build review, bench probe and local
agent.
