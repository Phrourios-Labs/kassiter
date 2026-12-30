# Kassiter hardware probe

Status: Phase 4 serial bench probe, protocol 1. Built and tested on the server with
fake serial ports and a Linux pty. Not tested against physical hardware. The ESP32
sketch compiles with `esp32:esp32` 4.0.0 (301,521 bytes, 2026-12-30); it has not
been uploaded to a board or run there.

The hardware probe reads live bench voltages from a small device connected by USB
serial and compares them with the saved project's circuit check. It is read-only:
it lists ports, sends two commands, reads replies and closes the port. It does not
flash, reset, supply power or change the project.

## Server routes

### `GET /api/hardware/ports`

Lists serial ports from `serial.tools.list_ports.comports()` without opening any
port.

```json
{
  "ports": [
    {
      "device": "/dev/ttyACM0",
      "description": "Arduino Uno",
      "manufacturer": "Arduino (www.arduino.cc)",
      "vid": 9025,
      "pid": 67,
      "serial_number": "8573",
      "profile": "uno"
    }
  ],
  "pyserial": true
}
```

`profile` is a suggestion only: `uno`, `esp32` or `unknown`. The server marks
`esp32` for Espressif USB IDs, CP210x bridges and descriptions that mention ESP32,
and `uno` for Arduino USB IDs and descriptions that mention Arduino or Uno. Other
boards are `unknown`; a CH340 clone is `unknown` unless its description names the
board. `manufacturer`, `vid`, `pid` and `serial_number` are `null` when the driver
does not report them.

When pyserial is missing the route returns HTTP 200 with `ports: []`,
`pyserial: false` and a plain `message`. A scan error returns the same shape with
a message.

### `POST /api/hardware/probe`

Request body:

```json
{
  "project_id": "blink-on-uno-a1b2",
  "port": "/dev/ttyUSB0",
  "baud": 115200,
  "timeout_ms": 1500
}
```

- `baud` defaults to 115200 and must be 300 to 921600.
- `timeout_ms` defaults to 1500 and must be 200 to 5000. It applies to each
  command reply.
- `port` must be an absolute path under `/dev` with only letters, digits, `.`,
  `_`, `+` or `-` in each segment. `.` and `..` segments, other directories and
  non-character devices are rejected. Symlinks under `/dev` may resolve only
  inside `/dev`.
- Concurrent probes of the same device are serialized by a lock per resolved
  device path. Different devices can be probed at the same time.
- The server opens the port with pyserial, short read and write timeouts, sends
  `PING`, then `SAMPLE`, validates both replies, and closes the port in every
  case including errors and timeouts.

Success response:

```json
{
  "port": "/dev/ttyUSB0",
  "protocol": 1,
  "firmware": "bench-probe-1.0",
  "board": "esp32-devkit",
  "sampled_at": "2026-12-29T15:19:00Z",
  "channels": [
    {"id": "5v", "label": "5V", "role": "5v", "millivolts": 5010, "unit": "mV"}
  ],
  "expected": [
    {
      "id": "uno-1:5V",
      "label": "5V",
      "aliases": ["5V", "uno-1:5V", "uno-1"],
      "role": "5v",
      "millivolts": 5000,
      "net": "n1",
      "tolerance_millivolts": 500
    }
  ],
  "findings": [
    {
      "channel_id": "5v",
      "label": "Supply 5V",
      "role": "5v",
      "expected": 5000,
      "measured": 5010,
      "delta": 10,
      "status": "ok",
      "suggestion": "Within tolerance of the saved project."
    }
  ],
  "summary": {
    "status": "ok",
    "ok": 1,
    "warn": 0,
    "error": 0,
    "matched": 1,
    "channels": 1,
    "expected": 1
  }
}
```

All voltages in `channels`, `expected` and `findings` are millivolts. `unit` is
always `mV`.

Errors use the standard `{"error": "<code>", "message": "<text>"}` envelope:

| Status | `error` | When |
|---|---|---|
| 400 | `invalid_port` | Port path is not a safe `/dev` device path |
| 400 | `validation_error` | Missing field, bad type, `baud` or `timeout_ms` out of range |
| 400 | `invalid_json` | Request body is not JSON |
| 404 | `not_found` | Project does not exist |
| 404 | `port_not_found` | Device path is missing or not a character device |
| 502 | `probe_protocol_error` | Reply is non-ASCII, not JSON, oversized, wrong type, wrong protocol or has invalid fields |
| 503 | `serial_unavailable` | pyserial is missing or the port could not be opened |
| 503 | `serial_error` | A serial read or write failed |
| 503 | `probe_timeout` | No valid reply arrived before `timeout_ms` |

## Serial protocol 1

The link is line-oriented ASCII at 115200 baud, 8N1. The host sends one command
line ending in LF. The device answers exactly one JSON object on one line ending
in LF or CRLF. No shell, no binary framing and no echo of commands.

Bounds enforced by the server:

- reply line at most 2048 bytes, CRLF not included
- at most 8 lines per command
- up to 2 leading non-JSON lines are skipped as boot noise, such as ESP32 ROM
  banners; more non-JSON lines are a protocol error
- at most 32 channels
- text fields printable ASCII, at most 64 characters (`id`, `label`), 32 (`role`),
  16 (`unit`), 240 (`note`)
- `millivolts` finite and between -5000 and 100000
- `protocol` must be the integer `1`

### `PING`

Request line: `PING`

Reply:

```json
{
  "type": "pong",
  "protocol": 1,
  "firmware": "bench-probe-1.0",
  "board": "esp32-devkit",
  "channels": [
    {"id": "5v", "label": "5V", "role": "5v", "unit": "mV"}
  ]
}
```

`firmware` and `board` are required non-empty strings. `channels` is a list of
descriptors with `id`, `label` and `role`, plus optional `unit`. The server checks
the shape; the descriptors are informational.

### `SAMPLE`

Request line: `SAMPLE`

Reply:

```json
{
  "type": "sample",
  "protocol": 1,
  "channels": [
    {
      "id": "d13",
      "label": "D13",
      "role": "digital",
      "millivolts": 4680,
      "digital": true,
      "unit": "mV"
    }
  ],
  "note": "optional ASCII note"
}
```

Each channel requires `id` (unique), `label`, `role` and numeric `millivolts`.
`digital` is an optional boolean and `unit` is optional, defaulting to `mV`.

Conventional roles are `5v`, `3v3`, `gnd`, `digital`, `led`, `analog` and `other`.
A device may use its own strings; matching falls back to label.

An unknown command may answer
`{"type":"error","protocol":1,"message":"unknown_command"}`. The server treats a
wrong `type` as a protocol error.

## Expected values and findings

Expected nets come from `analyze_project(project)` and the saved project document:

- board supply pins: `5V` is 5 V and `3V3` is 3.3 V when bench power is on, 0 V
  when bench power is off
- board ground pins: 0 V
- digital outputs `D2` to `D13` set high or low: 5 V or 0 V when bench power is on,
  0 V when it is off (`D13` high/low is the main Blink case)
- lit LED nets: the anode net is expected at cathode voltage plus LED forward
  voltage (`Vf` for its colour) plus the series resistance drop from the solver
  current; the cathode net is computed the same way when only the anode is
  anchored. This adds e.g. `D1 anode` around 1.8 V for a red LED on D13 through
  220 ohms.

Expected nets that share a net with the same voltage merge their labels and
aliases. Tolerance is 10 percent of the expected voltage, rounded to 10 mV, with
a floor of 300 mV. A finding is `ok` within tolerance, `warn` within 4 times the
tolerance, and `error` beyond that.

Measured channels map to expected nets one to one:

1. exact normalized match on channel `id` or `label` against an expected `id`,
   `label` or alias (case and punctuation ignored)
2. containment of an expected label inside a longer channel id or label
3. unique role match when exactly one expected net and one channel share a role

Unmatched measured channels and unmatched expected nets are reported as `warn`
findings with a suggestion. Each matched finding includes `expected`, `measured`,
`delta` (measured minus expected, all mV), `status` and a plain `suggestion`.

## ESP32 bench-probe sketch

`firmware/esp32-bench-probe/bench_probe.ino` implements protocol 1 on the ESP32
Arduino core. It reads a small editable `CHANNELS` table:

| id | label | role | pin | input | scale |
|---|---|---|---|---|---|
| `gnd` | GND | gnd | GPIO34 | ADC1 | 1.0 |
| `5v` | 5V | 5v | GPIO35 | ADC1 | 2.0 |
| `3v3` | 3V3 | 3v3 | GPIO32 | ADC1 | 1.0 |
| `d13` | D13 | digital | GPIO33 | ADC1 | 2.0 |
| `led1` | LED1 anode | led | GPIO36 | ADC1 | 1.0 |
| `btn` | BUTTON | digital | GPIO4 | digital, pull-up | 1.0 |

Safety limits:

- ESP32 GPIO is 3.3 V only. Never connect 5 V, 12 V or a higher signal directly
  to any pin. Use a resistor divider or buffer and share ground. Do not connect a
  live circuit directly without conditioning.
- The 5V and D13 rows assume a 2:1 divider (10 kOhm top, 10 kOhm bottom, for
  example) so 5 V becomes 2.5 V at the pin. The `scale` value undoes the divider
  in software. Without the divider, remove those rows or use a buffer.
- Analog inputs read 0 to about 3.3 V with `ADC_11db`; `analogReadMilliVolts`
  applies the ESP32 calibration.
- The table uses ADC1 pins so readings stay valid with WiFi off. The digital
  table entry uses `digitalRead` with `INPUT_PULLUP`; it must only switch to ground.
- The sketch has a bounded 48-byte command buffer, uses no shell and discards
  overlong lines.
- Opening the serial port can reset the board. The host skips up to two boot
  lines; probe again or raise `timeout_ms` if the first reply is missed.

The sketch folder name must match the `.ino` name, so copy `bench_probe.ino` into a
folder called `bench_probe` before compiling:
`arduino-cli compile --fqbn esp32:esp32:esp32 /path/to/bench_probe`. The AVR core
cannot compile this sketch.

## UI panel

`web/src/components/HardwarePanel.tsx` with `web/src/hardware.css` and
`web/src/hardware.ts` is a self-contained dock section.

- **Scan ports** calls `GET /api/hardware/ports`. Ports are listed with device,
  description and suggested profile; a scan runs when the panel mounts and the
  server is online. No port is opened.
- **Read live bench** calls `flushSave()` first, then
  `POST /api/hardware/probe` with the current project id and chosen port. It is
  disabled while the server is offline, no project is open, no port is selected,
  a save conflict exists or a probe is already running.
- Results show firmware, board, protocol, summary counts, a table of channel,
  expected, measured and status, and non-ok findings with plain suggestions.
- The panel note states protocol 1 and the 3.3 V input limit.

To mount it, import `HardwarePanel` in `web/src/App.tsx` and render it in a dock
group, for example inside the right dock after `<Diagnostics />`:

```tsx
<div className="dock-group" data-group="guide">
  <Diagnostics />
  <HardwarePanel />
</div>
```

`HardwarePanel` imports its CSS itself. It reads only existing store selectors
(`project`, `serverOnline`, `saveState`, `flushSave`) and does not change the
store. On mobile it appears under the Guide/Lab tab when placed in the `guide`
group, or under Firmware when placed in the `firmware` group.

Visual and touch checks in a browser were not run in this session; layout and
touch targets are verified by typecheck and build only.

## Verification

Server tests in `server/tests/test_hardware.py` cover:

- port listing shape, profiles, null metadata and missing pyserial
- router inclusion in `create_app`
- successful probe over fake serial and over a real Linux pty with a responder
- expected net construction for powered and unpowered Blink projects
- mismatch findings for zero supply and open/high outputs, plus suggestions
- malformed JSON, non-ASCII, wrong type, wrong protocol, too much boot noise,
  oversized lines and malformed sample channels
- timeouts and port closure on every failure path
- invalid and traversal port paths, missing devices and missing projects
- parameter bounds, bad JSON and missing pyserial
- per-device serialization under two concurrent probes

What still needs real hardware verification: opening an actual Uno or ESP32 over
USB, Arduino/ESP32 serial reset behaviour on open, divider readings under load,
the ESP32 sketch compiling and flashing with an installed ESP32 core, and browser
layout and touch interaction for the panel.
