# PCB generation and tscircuit export

Status: Phase 6 PCB work, 2026-12-29. Kassiter turns a saved project into a project-specific Uno R3 shield/carrier board spec and a self-contained tscircuit TSX file. It can also run the tscircuit CLI (`tsci`) to export Gerbers, KiCad, SVG, circuit JSON and a readable netlist. This is not a KiCad replacement and it does not run electrical sign-off.

## What the generator produces

- `GET /api/projects/{id}/pcb` returns the board spec JSON. The spec carries the board size, mounting holes, four header definitions with pin positions, parsed project parts with placement and footprints, solver nets with physical pin nodes, connectors and warnings.
- `GET /api/projects/{id}/pcb/tscircuit.tsx` returns the generated TSX as `text/plain` with an attachment filename. It needs only the Python server and works when the tscircuit CLI is missing.
- `GET /api/projects/{id}/pcb/export/{format}` runs `tsci export` in a temporary directory and returns the file bytes. The whitelist is in `server/kassiter_server/pcb_tscircuit.py`.

The board spec is built in `server/kassiter_server/pcb.py`. The TSX generator and CLI runner live in `server/kassiter_server/pcb_tscircuit.py`. Routes live in `server/kassiter_server/api_pcb.py` and are included in `main.py` before the projects catch-all.

The spec is version 1 with:

- `project`: saved project id and name.
- `template`: `uno-r3-shield`.
- `width_mm` 68.58, `height_mm` 53.34, `thickness_mm` 1.6.
- `mounting_holes`: H1 (-19.05, 24.13), H2 (31.75, 8.89), H3 (-20.32, -24.13) and H4 (31.75, -19.05) mm, diameter 3.2 mm.
- `headers`: J1 to J4 with `pin_count`, center `x_mm`/`y_mm`, pitch 2.54 mm and per-pin `name`, `x_mm`, `y_mm`, `anchor`.
- `parts`: parsed parts with `id`, `ref`, safe tscircuit `name`, `kind`, `value`, `color`, `pins` (logical pin to net id), `pin_anchors`, `pcb_pins`, `footprint`, `height_mm`, `x_mm`, `y_mm`, `rotation_deg`.
- `nets`: from `analyze_project` on the saved project, with `anchors`, `label`, `board_pins`, `board_pin_labels`, `nodes` (header or part pins with PCB selectors) and `traceable`.
- `anchor_to_net`: every valid anchor mapped to its net id.
- `board_pin_labels`: every board pin anchor mapped to its Uno pin name.
- `connectors`: modeled USB-B and DC barrel jack positions on the left edge.
- `warnings`: solver warnings plus generator warnings for skipped parts, unconnected parts, unrouted nets, renamed parts, placement overflow, missing boards and modeled connectors.

## Uno R3 shield scope

The first carrier template is an Arduino Uno R3 shield. Every position comes from `server/kassiter_server/uno_r3.json`, which also drives the 3D bench and the casing. The numbers are the pads and holes of KiCad's `Module:Arduino_UNO_R3_WithMountingHoles`, moved so that 0, 0 is the board centre. Seen from above with USB on the left:

| Header | Pins from pin 1 | Pin count | Center (mm) |
| --- | --- | --- | --- |
| J1 | D0 to D7, right to left | 8 | (20.32, 24.13) |
| J2 | D8 to D13, GND3, AREF, SDA, SCL, right to left | 10 | (-4.06, 24.13) |
| J3 | NC, IOREF, RESET, 3V3, 5V, GND1, GND2, VIN | 8 | (2.54, -24.13) |
| J4 | A0 to A5 | 6 | (22.86, -24.13) |

D7 and D8 are 4.06 mm apart, not 2.54 mm. That is the real Uno spacing.

`server/tests/test_geometry.py` holds its own copy of the KiCad numbers. It checks the pin map, the PCB spec, the casing and, when `tsci` is installed, the pads and holes in the exported Circuit JSON.

Before 2026-12-29 the model was wrong: the header rows were 44.4 mm apart instead of 48.26 mm, the digital pins ran in the wrong direction and the holes formed a rectangle. Do not use boards or cases exported before that date.

## Fit check

`GET /api/projects/{id}/pcb/fit-check.svg` draws the shield at true scale without `tsci`. `view=letter` (default) and `view=a4` return a page to print at 100%, with a 50 mm bar to check the printer. `view=board` returns the drawing shown in the PCB panel. Print the page, lay it on the real board and push a pin through the corner pads. It checks positions only, not the circuit or part heights.

## Parts

Parts use deterministic slots in a 6 by 4 grid inside the header rows and mounting holes. No slot sits over the USB shell or the DC jack, where soldered leads could touch metal. The suggested through-hole footprints and heights are:

| Kind | Footprint | Height (mm) |
| --- | --- | --- |
| resistor | `axial_p2.54mm_id0.7mm_od1.4mm` | 2.5 |
| LED | `led_p2.54mm_pw1.5mm_ph1.5mm_cyw4mm_cyh4mm_tht` | 8.6 |
| pushbutton | `pushbutton` | 5.0 |

The TSX file has no imports. It declares the board outline, four holes, four pin headers with pin labels, parsed parts, one trace per adjacent pair of physical pins in each traceable net, and silkscreen text for part references, connector labels and the board title. LEDs use `cadModel={null}` so `tsci export` did not try to fetch a colored LED 3D model from the tscircuit model CDN during our checks.

Nets with fewer than two physical pins are not traced. Unsupported parts, unconnected parts, unknown anchors and unrouted nets appear as warnings in the JSON spec and as comment lines in the TSX so nothing is dropped silently.

The TSX sets `placementDrcChecksDisabled` on the board. The real Uno positions put header and mounting-hole courtyards close together (SCL is 3.56 mm from a hole centre), and tscircuit rejects that. Disabling placement DRC checks lets the tscircuit autorouter route traces at the required coordinates. Treat the routed layout as a starting point, not a verified fabrication layout.

Current limits:

- Header, hole and connector positions come from the KiCad footprint and have not been checked against a physical board here. Clone boards can differ, so print the fit check. The USB-B and DC barrel jack entries are marked `modeled: true` and are not footprints on the shield. Measure the physical board before ordering an enclosure.
- Pushbuttons map to tscircuit's `pushbutton` footprint. The component model uses `pin1` and `pin2` as the two switch contacts; footprint holes 3 and 4 stay unconnected in the TSX.
- Only one Arduino Uno R3 board instance is modeled. Extra boards produce a warning.
- Placement supports 24 slots. More parts reuse slots and produce a `placement_overflow` warning.
- The generated layout uses tscircuit's autorouter. Kassiter does not run ERC, DRC or electrical sign-off.
- tscircuit CLI output may change between releases. Verify footprints, drill files, silkscreen and copper before ordering.

## Install the tscircuit CLI

The npm package is `tscircuit` and its CLI is `tsci`. On 2026-12-29 the npm registry returned latest version `0.0.3393`, not 0.1.x. The npm CLI entry point uses a `#!/usr/bin/env bun` shebang, so the `bun` runtime must be available.

Global install with bun on `PATH`:

```sh
npm install -g tscircuit
tsci --version
```

Local install used for the checks below, under `/home/user/.local/share/kassiter-tools`:

```sh
npm install tscircuit bun
```

This installed `tscircuit@0.0.3393` and `bun@1.5.0` in `/home/user/.local/share/kassiter-tools`. The wrapper `/home/user/.local/share/kassiter-tools/bin/tsci` runs the CLI with that local bun:

```sh
#!/bin/sh
exec /home/user/.local/share/kassiter-tools/node_modules/.bin/bun /home/user/.local/share/kassiter-tools/node_modules/tscircuit/cli.mjs "$@"
```

The server resolves the CLI in this order: `KASSITER_TSCI_BIN`, `tsci` on `PATH`, `~/.local/bin/tsci`, `~/.npm-global/bin/tsci`. To use the local install, set `KASSITER_TSCI_BIN=/home/user/.local/share/kassiter-tools/bin/tsci` in the server environment. `KASSITER_TSCI_TIMEOUT_S` sets the export timeout in seconds; the default is 90 and the cap is 300.

The export runner uses `subprocess.Popen` with `shell=False`, writes the TSX and output into a temporary directory, uses a clean environment with `HOME` inside that directory, passes `--disable-parts-engine`, caps output at 32 MiB, and bounds stderr to 4,000 characters. It never writes into the project folder.

## Export formats

| Route format | `tsci -f` format | Response type | Download filename |
| --- | --- | --- | --- |
| `gerbers` | `gerbers` | `application/zip` | `{id}-gerbers.zip` |
| `kicad-zip` | `kicad_zip` | `application/zip` | `{id}-kicad.zip` |
| `pcb-svg` | `pcb-svg` | `image/svg+xml` | `{id}-pcb.svg` |
| `schematic-svg` | `schematic-svg` | `image/svg+xml` | `{id}-schematic.svg` |
| `json` | `json` | `application/json` | `{id}-circuit.json` |
| `readable-netlist` | `readable-netlist` | `text/plain` | `{id}-netlist.txt` |

Errors:

- Unknown project or bad project id: 404 `not_found` envelope.
- Format outside the whitelist: 400 `invalid_format`.
- Missing or unusable CLI: 503 `pcb_toolchain_unavailable` with an install hint.
- CLI non-zero exit or missing/empty output: 422 `pcb_export_failed` with bounded `stderr`.
- Export timeout: 504 `pcb_export_timeout`.

## Frontend panel

`web/src/components/PcbPanel.tsx` exports `PcbPanel`. It fetches and shows the saved board summary, headers, parts, routed nets, warnings and an inline PCB SVG preview. Download buttons flush pending saves before downloading. The TSX button works without the CLI; other exports show a busy state, error text and a 503 install hint when the CLI is missing. It imports `web/src/pcb.css` itself. Wire it into the app as `<PcbPanel />` inside a dock section; it takes no props and reads `useProject` selectors and `flushSave` from the project store.

## Verification

Run from the repository root:

```sh
PYTHONPATH=server python3 -m pytest -q server/tests
npm --prefix web run typecheck
npm --prefix web run build
python3 scripts/check_local_only.py
```

Results on 2026-12-29:

- `pytest`: exit 0. 187 tests collected, 1 skipped (`test_real_tsci_export_blink` skips when `tsci` is not resolvable), 186 passed.
- With `KASSITER_TSCI_BIN=/home/user/.local/share/kassiter-tools/bin/tsci`, `pytest -q server/tests/test_pcb.py` gave 8 passed, including the real tscircuit export test.
- `npm --prefix web run typecheck`: exit 0, no diagnostics.
- `npm --prefix web run build`: exit 0. 617 modules, `dist/assets/index-HQgmMPoL.css` 49.27 kB, `dist/assets/index-ChjLifCe.js` 1,340.66 kB, build finished in about 0.4 s.
- `python3 scripts/check_local_only.py`: `ok: 8 permitted inert URL literal(s), no external runtime resources`.

Real tscircuit export on the Blink project with `tscircuit@0.0.3393` and `tsci --version` output `0.0.3393`:

- Gerbers ZIP: 91,140 bytes. Entries: `F_Cu.gbr` 3916, `F_SilkScreen.gbr` 65553, `F_Mask.gbr` 3201, `F_Paste.gbr` 1977, `B_Cu.gbr` 3373, `B_SilkScreen.gbr` 1959, `B_Mask.gbr` 3182, `B_Paste.gbr` 1958, `Edge_Cuts.gbr` 493, `F_Fab.gbr` 2231, `drill-L1-L2.drl` 1076, `drill_npth.drl` 397, `bom.csv` 221, `pick_and_place.csv` 185.
- KiCad ZIP: 1,992,413 bytes. Entries: `shield.kicad_sch` 41994, `shield.kicad_pcb` 34747, `shield.kicad_pro` 1528, `3dmodels/tscircuit_builtin.3dshapes/pinrow8_p2.54.step` 203246, `pinrow10_p2.54.step` 253588, `pinrow6_p2.54.step` 152053, `axial_p2.54mm_id0.7mm_od1.4mm.step` 1303899.
- PCB SVG: 68,061 bytes. Schematic SVG: 85,721 bytes. Circuit JSON: 124,088 bytes with 1 `pcb_board`, 4 `pcb_hole`, 6 `pcb_component`, 5 `pcb_trace` and 0 autorouting, missing-trace, port or component errors. Readable netlist: 1,709 bytes.

Real export timings for that Blink project were about 3.7 to 5.2 seconds per format in the final run on workstation. The readable netlist took 10.7 seconds in an earlier run.

## ESP32 carrier boards (built 2026-12-30, v0.5.0)

Kassiter turns an ESP32 bench project into a custom carrier board around the module. The board design saves with the project in the optional `project.pcb` field, so the bench circuit, firmware, board layout and fabrication files stay in one document. The Uno R3 shield stays fixed as described above; the Pico is not supported yet and returns 409 `board_not_supported`.

### Saved design: `project.pcb`

```json
{
  "version": 1,
  "width_mm": 64.0,
  "height_mm": 51.0,
  "thickness_mm": 1.6,
  "corner_radius_mm": 3.0,
  "mounting_holes": [
    {"id": "H1", "x_mm": -28.5, "y_mm": 22.0, "diameter_mm": 3.2}
  ],
  "module": {"x_mm": 0.0, "y_mm": 8.335, "rotation_deg": 0},
  "parts": {
    "r1": {"x_mm": -27.0, "y_mm": -9.0, "rotation_deg": 0}
  }
}
```

Coordinates are board-centred millimetres: +x right, +y up. Validation in `server/kassiter_server/pcb_design.py` is strict: required keys only, finite numbers (never booleans), width and height 15 to 300 mm, thickness 0.4 to 3.2 mm, corner radius 0 to half the shorter side, 0 to 16 holes with unique ids of up to 16 letters, digits, `_` or `-` and diameters 0.5 to 8 mm, module and part rotations in 0, 90, 180 or 270 degrees, up to 200 part placements. An invalid design is rejected by `PUT /api/projects/{id}` with 400 `validation_error`. Uno projects accept the field but ignore it.

### Defaults and auto-placement

| | ESP32 DevKit V1 | ESP32-DevKitC V4 |
|---|---|---|
| Module size | 51.45 x 28.33 mm | 47.42 x 27.9 mm |
| Pin rows | 2 x 15, 2.54 mm pitch, rows at y +/-12.7 | 2 x 19, 2.54 mm pitch, rows at y +/-12.7 |
| Default board | 64 x 51 mm | 60 x 50 mm |
| Default module position | (0, 8.335) mm | (0, 8.05) mm |
| Default holes | 4 x 3.2 mm at (+/-28.5, +/-22) | 4 x 3.2 mm at (+/-26.5, +/-21.5) |

Defaults: thickness 1.6 mm, corner radius 3 mm, module at x = 0 near the top edge with 3 mm clearance. Holes are inset 3.5 mm from the corners and named H1 to H4 clockwise from top-left. The defaults follow the module size: width = ceil(module width + 12) mm, height = ceil(module height + 22) mm. Parts from the project without a saved placement are placed on a 1 mm grid below the module, first free position scanning top to bottom and left to right, with 1 mm to the module outline, 0.5 mm to holes, mounted parts and the board edge, using the courtyard sizes below. Stale part ids in the saved design are dropped from the effective design returned by the API.

### Board spec

`GET /api/projects/{id}/pcb` returns `template: "esp32-carrier"`, `editable: true`, the board size and corner radius, the mounting holes, the module block (template, name, size, position, rotation, header ids) and the effective `design`. `headers` holds two entries:

- `M1`: the module's top row, female pin header, pin labels in board order, pins store their absolute position and `anchor` (`esp32-v1-1:EN`).
- `M2`: the module's bottom row, same shape.

Row pins sit at local `x = row.x_mm + index * row.step_mm`, `y = row.y_mm`, rotated by the module rotation around the module position. Header centre is the midpoint of its first and last pin; `rotation_deg` is `(180 + module rotation) % 360` because rows run right to left at rotation 0. Parts include the existing fields plus `pads`, mapping each logical pin to its absolute pad position: resistor and LED pads at +/-1.27 mm, button pads at +/-2.25 mm along the part's local x axis, rotated with the part. Nets, `anchor_to_net` and `board_pin_labels` follow the shield spec; header nodes use ref `M1` or `M2` and the pin name.

### Board checks

`pcb_checks.check_carrier` returns a deterministic list in `spec["checks"]`. Courtyard half extents are 3.6 x 1.4 mm (resistor), 2.6 x 2.6 mm (LED), 3.3 x 3.3 mm (button) and half the module size; rotation 90 or 270 swaps the extents. Edge margin and hole clearance are 0.5 mm; the gap between parts is 0.5 mm.

| Code | Severity | Rule |
|---|---|---|
| `board_size` | error | width or height outside 15 to 300 mm, thickness outside 0.4 to 3.2 mm, corner radius outside 0 to half the shorter side |
| `module_outside_board` | error | module box not inside the outline inset 0.5 mm |
| `hole_outside_board` | error | hole centre closer than radius + 0.5 mm to an edge |
| `hole_overlap` | error | two holes closer than their radii + 0.5 mm |
| `hole_under_module` | error | hole circle meets the module box |
| `part_outside_board` | error | part box not inside the outline inset 0.5 mm |
| `part_overlap` | error | two part boxes closer than 0.5 mm |
| `part_over_hole` | error | part box meets a circle of hole radius + 0.5 mm |
| `part_under_module` | warning | part box meets the module box |

The checks cover placement and clearance only. They do not check electrical rules, current, heat, routing or fabrication limits. Solver warnings and unrouted or unconnected net warnings stay in `spec["warnings"]`.

### tscircuit TSX and exports

`pcb_tscircuit.render_spec_tsx` dispatches on the spec template. For `esp32-carrier` it emits:

- `<board>` with width, height, thickness, `borderRadius` when non-zero, title and `placementDrcChecksDisabled`.
- `<silkscreenrect>` for the module outline, swapped for 90 and 270 degree module rotations.
- `<hole>` for every mounting hole.
- `<pinheader gender="female">` for M1 and M2 with `pinLabels` and the computed rotation and position. Rotated headers get explicit upright `<silkscreentext>` labels just outside the module outline; when the module is rotated 180 degrees the header rotation is 0 and tscircuit prints the labels itself.
- `<resistor>`, `<led cadModel={null}>` and `<pushbutton>` with their footprints, positions and rotations.
- One `<trace>` per adjacent node pair in each traceable net, using selectors like `.M2 > .D23`, `.R1 > .pin1` and `.D1 > .anode`.

The existing export route serves Gerbers ZIP, KiCad ZIP, PCB and schematic SVG, Circuit JSON and readable netlist for carrier projects too, through `tsci` with the same cache, bounds and error codes. Two formats are built in Python without `tsci`: `export/bom-csv` and `export/placement-csv`. BOM rows cover the parts, the module headers and the module (`U1`). Placement rows cover parts and headers in board-centred mm converted to a lower-left origin (`x + width/2`, `y + height/2`), rotation as placed in Kassiter and side `top`. Check the fab's rotation convention before ordering assembly. The Uno shield offers the same two CSV exports. Fit check SVG stays Uno-only (`require_uno`).

### Editor

`web/src/components/BoardEditor.tsx` draws the board rounded outline, holes, module outline with both pin rows, parts with pads and net connection lines on an SVG canvas. Parts, the module and holes drag with pointer events on a 0.5 mm grid; pointerup commits one project edit for undo. Controls set X/Y, rotate 90 degrees, add and delete holes, edit hole diameter, board width, height, thickness and corner radius, toggle connection lines and reset the layout (`resetPcbDesign` deletes `project.pcb`). Every edit saves the full design through the existing project save path, so revision checks and conflict handling stay the same.

### Limits

- Only the ESP32 DevKit V1 and ESP32-DevKitC V4 carrier templates exist. The bench parts (resistor, LED, pushbutton, capacitor, electrolytic capacitor, diode, buzzer) and the module's two header rows are the only footprints. Custom footprints, SMD parts, extra pin headers, connectors, a schematic editor, multi-layer routing and panelization are not built.
- The board checks are geometric placement checks, not ERC/DRC, and routing comes from tscircuit's autorouter at export time. If the autorouter cannot route a net, the export still exits 0 and the Circuit JSON carries a `pcb_trace_missing_error`; check the Circuit JSON or exported PCB before ordering.
- No carrier board has been fabricated or tested. Check the Gerbers, BOM, placement CSV and a printed sample before ordering.


### Verification (2026-12-30)

- Server tests: 400 collected. Without `tsci` on `PATH`, 397 passed and 3 real-CLI tests skipped. With `KASSITER_TSCI_BIN` pointing at `tsci` 0.0.3393, `./scripts/check.sh` passed: server tests, web typecheck, Blink simulation check, production build and the local-only bundle scan.
- Real `tsci` export of a three-part ESP32 DevKit V1 carrier (R1, D1, SW1; 64 x 51 mm, four holes, five components): Circuit JSON 139,700 bytes with 6 `pcb_trace` elements (route lengths 2 to 6 points), 0 error elements, 4 `pcb_hole`, 5 `pcb_component`; PCB SVG 78,756 bytes; schematic SVG 85,640 bytes; Gerbers ZIP 100,043 bytes (`F_Cu.gbr`, `B_Cu.gbr`, `F_Mask.gbr`, `B_Mask.gbr`, `F_Paste.gbr`, `B_Paste.gbr`, `F_Silkscreen.gbr`, `B_Silkscreen.gbr`, `F_Fab.gbr`, `Edge_Cuts.gbr`, two drill files, `bom.csv`, `pick_and_place.csv`); KiCad ZIP 3,474,471 bytes; readable netlist 1,789 bytes. Export times were 4.8 to 7.7 seconds per format.
- Browser (Playwright, Chromium with software WebGL): on a 1536 x 1088 desktop and a 390 x 844 phone viewport the editor fit its column with no horizontal overflow (307 px dock and 358 px sheet). Dragging R1 moved it in 0.5 mm steps and saved; rotating D1 stored 90 degrees; setting SW1 X to 40 mm produced `part_outside_board` in the panel; adding and deleting hole H5 worked; BOM CSV, Placement CSV and TSX downloads matched the saved design; the routed preview and Gerbers ZIP (98,929 bytes) came from the local `tsci`; Reset layout removed `project.pcb` and cleared the checks; the Uno shield panel and the other dock panels did not change. No console errors.
- Not tested: dragging on a physical touch screen, any fabricated carrier board, or mirrors of the Gerbers at a fabrication house.

## Bench part footprints (built 2026-12-31, v0.6.0)

The four parts added in 0.6.0 carry pads, courtyards and footprints in both the Uno shield and ESP32 carrier specs:

| Part | Footprint | Pads | Courtyard (mm) |
|---|---|---|---|
| Ceramic capacitor | `radial_p5.08mm_id0.7mm_od1.4mm` | 2, 5.08 mm pitch | 6.4 x 3.4 |
| Electrolytic capacitor | `radial_p2.5mm_id0.8mm_od1.6mm_electrolytic` | 2, 2.5 mm pitch | 6.6 x 6.6 |
| Diode 1N4007 | `axial_p10.16mm_id0.9mm_od1.4mm` | 2, 10.16 mm pitch | 12.0 x 3.2 |
| Diode 1N4148 | `axial_p7.62mm_id0.7mm_od1.4mm` | 2, 7.62 mm pitch | 12.0 x 3.2 |
| Buzzer | `radial_p7.62mm_id0.9mm_od1.8mm_electrolytic` | 2, 7.62 mm pitch | 12.4 x 12.4 |

The TSX emits capacitors, electrolytic capacitors and buzzers as `<chip>` with `pinLabels` (`.a/.b`, `.plus/.minus`) and diodes as `<diode>` (`.anode/.cathode`), because tscircuit has no buzzer symbol and `<capacitor>` rejects custom pin labels. Shield placement keeps existing part slots for projects that only use the old three parts and uses the next free slot for new parts. Carrier auto-placement uses the courtyards above. A real `tsci` 0.0.3393 export of an Uno shield and an ESP32 carrier with all four new parts produced 0 error items, 0 missing footprints, 0 missing traces, 10 and 9 `pcb_trace` elements, and Gerbers with copper and drill files.
