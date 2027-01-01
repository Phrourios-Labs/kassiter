# Changelog

## 0.8.0

### Added

- Bench modules on the mat: 25 breakout modules described by JSON catalog files in
  `server/kassiter_server/modules/`: CC1101, PN532, RDM6300, RC522, NRF24L01+, HC-05, NEO-6M,
  DHT22, DS18B20, BMP280, BH1750, MPU6050, MQ-2, LDR, HC-SR04, HC-SR501, SG90, SSD1306,
  LCD1602 I2C, TM1637, relay, DS3231, microSD, ADS1115 and MAX7219.
- Module wires: `<moduleId>:<pin>` jumper anchors to breadboard holes, rails and board pins,
  clickable pins on the 3D module, a Modules list in the Parts tray, module Inspector card with
  pin roles and live supply status, rotate and remove.
- Module checks in the circuit solver: missing supply or ground, reversed supply, overvoltage,
  undervoltage, and 5 V logic on a module input. Circuit results include per-module power and
  pin voltages.
- 400-point breadboard option (30 columns, four 25-hole rails, 84 x 54.3 mm) beside the
  600-point board, chosen when a bench is created.
- Module steps in the Build guide, module blocks in the live schematic and SVG, module entries
  in the netlist, BOM CSV and build sheet, and a `list_modules` tool on the local MCP endpoint.
- `GET /api/modules` serves the bench module catalog.

### Changed

- Project documents carry optional `modules` and `breadboard` fields; old projects load with no
  modules and the 600-point board.
- Module geometry is drawn from catalog pin coordinates; module source URLs stay out of the web
  bundle.

## 0.7.0

### Added

- Seeed XIAO ESP32S3 board, 14 pins (D0 to D10, 3V3, GND, 5V), 3.3 V logic, 21 x 17.8 mm,
  instance `xiao-1`, default output D0 and compile target `esp32:esp32:XIAO_ESP32S3`.
- LilyGo T-Display S3 AMOLED board, 28-pin 2 x 14 header with GPIO1 to GPIO3, GPIO10 to GPIO16,
  GPIO39 to GPIO46, three 3V3 pins, two VBUS pins and five GND pins, 3.3 V logic, 58.8 x 25.5 mm,
  instance `tdisplay-1`, default output GPIO1 and compile target `esp32:esp32:esp32s3` with
  16 MB flash, OPI PSRAM, QIO 80 MHz, USB CDC on boot and the 16M 3 MB APP/9.9 MB FATFS partition.
- Lonely Binary ESP32-S3 N16R8 board (ESP32-S3-DevKitC-1 V1.6 layout), 44 pins in two 22-pin rows
  read from the Lonely Binary net-list pinout, 3.3 V logic, GPIO35 to GPIO37 reserved for the octal
  PSRAM, RGB LED on GPIO48, instance `s3-1`, default output GPIO4 and the same 16 MB OPI PSRAM
  compile target as the LilyGo.
- Dark PCB rendering for the three S3 boards, short pin labels on the board texture, three new
  Blink defaults and board pin-group values.

### Changed

- `BOARD_TEMPLATES` and `BOARD_INSTANCES` hold eight boards. The carrier and shield tools still
  refuse the new boards with 409 `board_not_supported`.
- README board table now adds the three S3 boards and marks the Pico carrier column as not yet.

## 0.6.0

### Added

- Four bench parts, each with solver readings and checks, 3D models, schematic symbols,
  Inspector controls, PCB pad positions and footprints, BOM and build-sheet rows:
  - Ceramic capacitor (`capacitor`, 0.1 nF to 10 mF). Open at DC; the Inspector shows its voltage drop.
  - Electrolytic capacitor (`electrolytic`, 0.1 to 100000 uF with a 1 to 100 V rating). Open at DC;
    flags `electrolytic_reversed` and `electrolytic_overvoltage` on a powered bench.
  - Diode (`diode`, 1N4148 or 1N4007) with a 0.7 V forward drop and `diode_overcurrent` at 0.2 A or
    1 A.
  - Active buzzer (`buzzer`, 3.3, 5 or 12 V rated), modelled as a 150 ohm load with a sounding state
    and `buzzer_reversed` and `buzzer_overvoltage` checks. No audio plays.
- Arduino Nano board: 30-pin DIP pin map from the Arduino Nano full pinout A000005, 5 V logic, blue
  3D board, instance `nano-1`, default output D13 and compile target `arduino:avr:nano`.
- Guided build steps. `GET /api/projects/{id}/build-steps` returns numbered place and wire steps
  with human anchor labels, part and wire counts and the solver checks. `GET
  /api/projects/{id}/export/build-steps.md` downloads the same guide as Markdown. The new Build panel
  lists the steps, ticks them off, shows the check result before the parts list, prints a clean sheet
  through print CSS and downloads the Markdown.
- Local read-only MCP endpoint at `POST /mcp` over stateless Streamable HTTP JSON-RPC 2.0. Seven
  tools: `list_boards`, `list_parts`, `list_projects`, `read_project`, `check_circuit`,
  `build_steps` and `bom_csv`. Setup and limits are in `docs/MCP.md`.

### Changed

- The circuit solver handles the four new part kinds inside the same nodal analysis and leaves the
  resistor, LED and button numbers unchanged.
- `instruments.py` reads current and power for capacitors, diodes and buzzers in the meter.
- PCB export, board checks and the carrier/shield BOM and placement CSV cover the new parts.

## 0.5.0

### Added

- Custom carrier boards for the ESP32 DevKit V1 and ESP32-DevKitC V4. The board design saves with the
  project (`project.pcb`): outline width and height, thickness, corner radius, mounting holes, the
  module position and rotation, and each part's position and rotation. Parts without a saved
  placement are placed automatically on a one millimetre grid.
- Board editor in the PCB panel: drag parts, the module and mounting holes on a millimetre canvas,
  rotate in 90 degree steps, add or delete holes, change the board size and corner radius, reset the
  layout and toggle net connection lines. Undo and redo work through the project store.
- Board checks for carrier boards: parts or the module outside the outline, holes off the board or
  overlapping, overlapping parts, parts under the module or over a hole, and out-of-range board
  sizes. The PCB panel lists each finding with its severity.
- Carrier board export through tscircuit: rounded board outline, female module pin headers with pin
  labels, mounting holes, parts and routed connections. The TSX, Gerbers, KiCad ZIP, PCB and
  schematic SVG, Circuit JSON and readable netlist now work for ESP32 carrier projects, not only for
  the Uno shield.
- BOM CSV and placement CSV exports for the Uno shield and the ESP32 carrier boards, built in Python
  without the tscircuit CLI. Placement positions use an origin at the board's lower-left corner.
- The PCB spec includes pad positions for each part and the module pins, so the editor draws
  connections before export.

### Changed

- `build_board_spec` returns an editable `esp32-carrier` spec for the ESP32 boards. The Pico and other
  boards still return 409 `board_not_supported` with a message that names the supported boards.
- The PCB panel appears for ESP32 projects. The casing panel stays Uno-only.
- The board-only tools test now checks that the shield and case tools refuse ESP32 boards while the
  PCB spec works for them.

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
