# Phase 1 contract

Status: agreed 2026-12-28 for the Phase 1 build. Server and web code follow this
contract until a later phase changes it. `docs/ARCHITECTURE.md` stays the source
of truth for boundaries.

## Project document

A project lives in `data_dir/projects/<project_id>/`. Files:

- `project.json`: the source of truth.
- `assets/`: uploaded images and originals.
- `chat.json`: visible agent transcript, a list of `{role, content, created_at}`.

Shape:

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
  "boards": [
    {
      "id": "uno-1",
      "template": "arduino-uno-r3",
      "position": [-8.4, 0, -4.6],
      "rotation": [0, 0.28, 0]
    }
  ],
  "parts": [],
  "wires": [],
  "bench": {"power": false, "outputs": {"D13": "high"}},
  "attachments": [],
  "notes": []
}
```

`mode` is `learn` or `lab`. `lesson` is `blink-uno` or `null`.

### Parts

Part ids match `[a-z0-9-]+` and are unique in the project. Recommended prefixes:
`r1`, `d1`, `sw1`.

```json
{"id": "r1", "kind": "resistor", "name": "R1", "value": 220, "pins": {"a": "e14", "b": "e18"}}
{"id": "d1", "kind": "led", "name": "D1", "color": "red", "pins": {"anode": "e20", "cathode": "e22"}}
{"id": "sw1", "kind": "button", "name": "SW1", "pins": {"a": "e24", "b": "e27"}, "pressed": false}
```

- Resistor `value` is a number in ohms, 1 to 10,000,000.
- LED `color` is one of `red` (Vf 1.8 V), `yellow` (2.0 V), `green` (2.2 V),
  `blue` (3.0 V), `white` (3.1 V).
- Button `pressed` is a boolean. It is normally open. Closed when `pressed` is
  true.

### Wires and anchors

An anchor is a breadboard hole or a board pin:

- Terminal strip hole: `[a-j][1-60]`, for example `e27`. Columns count 1 to 60
  from the left. Rows `a` to `e` are the top half and `f` to `j` the bottom
  half. All five holes in one column of one half connect together.
- Power rail hole: `TR1..TR50` (top red), `TB1..TB50` (top blue), `BR1..BR50`
  (bottom red), `BN1..BN50` (bottom blue). All holes on one rail connect
  together. Rails do not connect to each other or to terminal strips.
- Board pin: `<board_id>:<pin>`, for example `uno-1:D13`, `uno-1:5V`,
  `uno-1:GND1`. `arduino-uno-r3` pins:
  - Top header: `D0` to `D13` in order, then `GND3`, `AREF`, `SDA`, `SCL`.
  - Bottom header: `NC`, `IOREF`, `RESET`, `3V3`, `5V`, `GND1`, `GND2`,
    `VIN`, then `A0` to `A5`.
  - `GND1`, `GND2` and `GND3` are the same electrical ground node internally.
  - Digital outputs come from `bench.outputs` (`D2` to `D13`): `high` is a
    5 V source with 25 ohm series resistance, `low` is 0 V with 25 ohm series
    resistance, absent is high impedance. Pins not listed are high impedance.
  - `5V` is a 5 V source with 0.1 ohm series resistance, active when
    `bench.power` is true. `3V3` is a 3.3 V source with 0.2 ohm series
    resistance, active when `bench.power` is true. `GND*` is the 0 V reference.
    All other pins have no electrical model in Phase 1.

Wire shape: `{"id": "w1", "from": "uno-1:D13", "to": "e14", "color": "amber"}`.
Colors are free strings; the UI offers a palette.

### Attachments

```json
{
  "id": "att-a1b2c3d4",
  "file": "assets/att-a1b2c3d4.jpg",
  "kind": "board-photo",
  "mime": "image/jpeg",
  "bytes": 123456,
  "sha256": "hex",
  "created_at": "2026-12-28T22:00:00Z",
  "annotations": [
    {"id": "m1", "kind": "box", "x": 0.1, "y": 0.2, "w": 0.3, "h": 0.2,
     "label": "U1 regulator", "color": "amber", "source": "agent", "certainty": "inferred"}
  ]
}
```

Annotation coordinates are normalized 0 to 1 against the image top-left.
Kinds: `box` (`x`, `y`, `w`, `h`), `pin` (`x`, `y`, optional `r` in 0..0.2),
`arrow` (`x`, `y`, `x2`, `y2`), `text` (`x`, `y`, `label`). `label` is at most
200 characters. `source` is `user` or `agent`. `certainty` is `observed`,
`inferred` or `unknown`.

### Templates

- `blink-uno`: name default `Blink on Uno`, `mode: "learn"`, `lesson:
  "blink-uno"`, board `uno-1` at the position above, empty parts and wires,
  `bench: {"power": false, "outputs": {"D13": "high"}}`.
- `blank`: name default `Lab bench`, `mode: "lab"`, `lesson: null`, board
  `uno-1`, empty parts and wires, `bench: {"power": false, "outputs": {}}`.

## Store API

The store is a `ProjectStore(data_dir)` class. It reads and writes under
`data_dir/projects/`. Writes are atomic (temp file then replace). All JSON API
errors return `{"error": "<code>", "message": "<text>"}`.

- `GET /api/projects` -> `{"projects": [summary, ...]}` sorted by `updated_at`
  descending. Summary: `id`, `name`, `mode`, `lesson`, `updated_at`,
  `revision`.
- `POST /api/projects` body `{"name"?: str, "template"?: "blink-uno"|"blank"}`
  -> `201` full project document. The server assigns a unique slug id.
- `GET /api/projects/{project_id}` -> project document, `404` if missing.
- `PUT /api/projects/{project_id}` body `{"project": {...},
  "expected_revision"?: int}` -> saved document. The server keeps `id`,
  updates `updated_at`, and increments `revision`. If `expected_revision` is
  present and differs from the stored revision, return `409` with
  `{"error": "conflict", "message": "...", "project": <current>}`. Validate the
  core shape (`version == 1`, lists `boards`, `parts`, `wires`, `attachments`,
  `notes`; `mode` in `learn|lab`; `bench` object) and return `400` on bad shape.
- `POST /api/projects/{project_id}/attachments` multipart form: `file` (image),
  optional `kind` (default `board-photo`) -> `201`
  `{"attachment": <attachment>, "project": <updated project>}`. Accept
  png/jpeg/webp/gif, maximum 15 MB. Keep original bytes. Store as
  `assets/<attachment_id>.<ext>`. Increment revision. Return `413` for too
  large, `415` for unsupported type.
- `GET /api/projects/{project_id}/assets/{filename}` -> original bytes with its
  stored content type. Reject traversal and missing files with `404`.
- `PUT /api/projects/{project_id}/attachments/{attachment_id}/annotations` body
  `{"annotations": [...]}` -> updated project. Validate each mark against the
  annotation shape above; return `400` on bad marks.
- `GET /api/projects/{project_id}/chat` -> `{"messages": [...]}`.
- `PUT /api/projects/{project_id}/chat` body `{"messages": [...]}` ->
  `{"messages": [...]}`. Keep at most 200 visible messages, each with role
  `user` or `assistant`, string content at most 8,000 characters, and a
  `created_at` timestamp.

The router reads the store from `request.app.state.store`. Tests create a
FastAPI app, set `app.state.store = ProjectStore(tmp_path)`, and include the
router.

## Circuit result

`analyze_project(project: dict) -> dict` in `circuit.py`. It never mutates the
input. Output:

```json
{
  "status": "off | ok | warning | error",
  "powered": false,
  "short": false,
  "warnings": [
    {"code": "short_5v_gnd", "severity": "error", "message": "...", "part_id": null}
  ],
  "nets": [{"id": "n1", "anchors": ["e14", "uno-1:D13"]}],
  "net_of": {"e14": "n1", "uno-1:D13": "n1"},
  "leds": [{"part_id": "d1", "name": "D1", "current_ma": 14.0, "on": true, "vf": 1.8}],
  "resistors": [{"part_id": "r1", "name": "R1", "current_ma": 14.0}],
  "buttons": [{"part_id": "sw1", "name": "SW1", "pressed": false}],
  "supply": {"current_ma": 14.0, "d13_current_ma": 14.0},
  "lesson": null
}
```

Rules:

- Warnings carry `code`, `severity` (`error|warning|info`), `message`, and
  optional `part_id`. Status is `error` if any error warning, else `warning` if
  any warning, else `off` when `bench.power` is false, else `ok`.
- A structural short between the `5V` net and a `GND` net sets `short: true` and
  an error warning `short_5v_gnd`, even when power is off.
- Use a small DC solver (nodal analysis) for resistors, LEDs and buttons.
  LED model: forward voltage from color plus a small series resistance, so a
  220 ohm resistor from D13 high (5 V through 25 ohm) to ground gives a
  measured current near 14 mA. An LED with more than 30 mA, or a 5 V supply
  current over 500 mA, is an error. A lit LED with less than 1 mA is a
  warning. An LED with no closed path is not a warning by itself.
- Unpowered runs still return nets and parts, with zero currents.
- When `lesson` is `blink-uno`, `lesson` in the result is
  `{"id": "blink-uno", "complete": bool, "steps": [{"id", "title", "done", "hint"}]}`.
  Steps, in order:
  1. `resistor`: a 100 to 1000 ohm resistor is placed.
  2. `led`: an LED is placed.
  3. `d13_to_resistor`: D13 shares a net with one pin of that resistor.
  4. `resistor_to_led`: the other resistor pin shares a net with an LED anode.
  5. `led_to_gnd`: that LED cathode shares a net with a board GND pin.
  6. `power_and_current`: bench power is on, that LED is on, current is 5 to
     25 mA, and there are no error warnings.
  Each step has a short title and a hint that asks a question before giving the
  answer. `complete` is true when all six are done.
- Unknown hole/board/pin/part references never raise. Add a warning with
  `severity: "warning"` and code `unknown_anchor`, `unknown_part` or
  `invalid_part`, and skip that item.
- `net_of` lists anchors that exist in the project (part pins, wire ends and
  the `uno-1` board pins). Nets include only anchors referenced by the project
  or its board pins.

## Agent API (Phase 1)

- `POST /api/agent/chat` body:
  `{"project_id": str, "message"?: str, "session_id"?: str, "image"?: data URL,
  "resume_frame"?: bool}`.
  The server runs a bounded OpenAI-compatible tool loop against config
  `llm_url` and `agent_model`. Returns:
  `{"reply": str, "actions": [...], "frame_request": bool, "messages": [...],
  "model": str}`.
  Actions are UI instructions, not project edits:
  - `{"type": "highlight", "target": "anchor|part|wire|net", "id": "...", "label": "..."}`
  - `{"type": "focus", "id": "part id or anchor", "label": "...", "level": "info|work|detail"}`
  - `{"type": "propose_patch", "summary": "...", "ops": [...]}` where ops are
    `add_part`, `move_part`, `remove_part`, `add_wire`, `remove_wire`,
    `set_power`, `set_output`, `swap_led_pins`. The UI validates and applies
    them with undo or rejects them.
  - `{"type": "annotate_photo", "attachment_id": str, "annotations": [...]}`
    with normalized marks as above.
- Tools exposed to the model: `read_project`, `check_circuit`,
  `highlight`, `focus`, `request_camera_frame`, `annotate_photo`,
  `propose_patch`.
- If the model asks for a camera frame and the request has no `image`, stop,
  keep the pending conversation for `session_id`, and return
  `frame_request: true` plus a short reply asking for a frame. A follow-up
  request with `session_id`, `image`, and `resume_frame: true` resumes the
  loop.
- Persist visible user and assistant messages in `chat.json` through the store.
- `POST /api/voice/transcribe` multipart `file` (16 kHz mono WAV) ->
  `{"text": str}`. Calls `whisper-cli` with config `whisper_model`. Return
  `503` when the binary or model is missing, `400` for bad audio.
- `POST /api/voice/speak` body `{"text": str, "voice"?: str, "speed"?: float}`
  -> audio bytes from the configured Kokoro OpenAI-compatible endpoint. Return
  `503` with a clear error when the service is unreachable.
- Config settings (from env, defaults in parentheses):
  `llm_url` (`http://127.0.0.1:9090/v1`), `agent_model` (`agent`),
  `vision_model` (`vision`), `tts_url` (`http://127.0.0.1:8880`),
  `tts_voice` (`af_heart`), `tts_model` (`kokoro`), `whisper_bin`
  (`/usr/bin/whisper-cli`), `whisper_model`
  (`~/.local/share/voxtype/models/ggml-base.en.bin`), `llm_timeout_s` (180).
  Env names are `KASSITER_LLM_URL`, `KASSITER_AGENT_MODEL`,
  `KASSITER_VISION_MODEL`, `KASSITER_TTS_URL`, `KASSITER_TTS_VOICE`,
  `KASSITER_TTS_MODEL`, `KASSITER_WHISPER_BIN`, `KASSITER_WHISPER_MODEL`,
  `KASSITER_LLM_TIMEOUT_S`.

## Web UI state (Phase 1)

- The Zustand store owns the project document plus view state: active tool
  (`select|place|wire|move`), pending part kind/value, wire anchor, selected
  part/wire/photo, bench highlight, agent transcript, camera active flag,
  undo stack.
- Edits carry undo. Saves are debounced (`PUT /api/projects/{id}` with
  `expected_revision`). A conflict reloads the server document and shows a
  notice.
- All model, voice and photo routes are same-origin `/api/*`. No cross-origin
  calls, fonts, images or model endpoints in the browser.

## Physical conventions for the 3D bench

- Breadboard local coordinates: x = `(col - 30.5) * 0.254` for column 1..60,
  z rows: a -1.78, b -1.526, c -1.272, d -1.018, e -0.764, f 0.764, g 1.018,
  h 1.272, i 1.526, j 1.78. Height 0.85.
- Rails: x = `(n - 25.5) * 0.254` for n 1..50. z: TR -2.16, TB -2.36,
  BR 2.16, BN 2.36.
- Board pins: `uno-1` local coordinates follow the pin order in the spec; the
  web `layout.ts` owns the exact 3D positions and labels.
