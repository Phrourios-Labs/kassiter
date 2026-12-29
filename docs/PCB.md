# PCB generation and tscircuit export

Status: Phase 6 PCB work, 2026-12-29. Padstack turns a saved project into a project-specific Uno R3 shield/carrier board spec and a self-contained tscircuit TSX file. It can also run the tscircuit CLI (`tsci`) to export Gerbers, KiCad, SVG, circuit JSON and a readable netlist. This is not a KiCad replacement and it does not run electrical sign-off.

## What the generator produces

- `GET /api/projects/{id}/pcb` returns the board spec JSON. The spec carries the board size, mounting holes, four header definitions with pin positions, parsed project parts with placement and footprints, solver nets with physical pin nodes, connectors and warnings.
- `GET /api/projects/{id}/pcb/tscircuit.tsx` returns the generated TSX as `text/plain` with an attachment filename. It needs only the Python server and works when the tscircuit CLI is missing.
- `GET /api/projects/{id}/pcb/export/{format}` runs `tsci export` in a temporary directory and returns the file bytes. The whitelist is in `server/padstack_server/pcb_tscircuit.py`.

The board spec is built in `server/padstack_server/pcb.py`. The TSX generator and CLI runner live in `server/padstack_server/pcb_tscircuit.py`. Routes live in `server/padstack_server/api_pcb.py` and are included in `main.py` before the projects catch-all.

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

The first carrier template is an Arduino Uno R3 shield. Every position comes from `server/padstack_server/uno_r3.json`, which also drives the 3D bench and the casing. The numbers are the pads and holes of KiCad's `Module:Arduino_UNO_R3_WithMountingHoles`, moved so that 0, 0 is the board centre. Seen from above with USB on the left:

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
- The generated layout uses tscircuit's autorouter. Padstack does not run ERC, DRC or electrical sign-off.
- tscircuit CLI output may change between releases. Verify footprints, drill files, silkscreen and copper before ordering.

## Install the tscircuit CLI

The npm package is `tscircuit` and its CLI is `tsci`. On 2026-12-29 the npm registry returned latest version `0.0.3393`, not 0.1.x. The npm CLI entry point uses a `#!/usr/bin/env bun` shebang, so the `bun` runtime must be available.

Global install with bun on `PATH`:

```sh
npm install -g tscircuit
tsci --version
```

Local install used for the checks below, under `/home/user/.local/share/padstack-tools`:

```sh
npm install tscircuit bun
```

This installed `tscircuit@0.0.3393` and `bun@1.5.0` in `/home/user/.local/share/padstack-tools`. The wrapper `/home/user/.local/share/padstack-tools/bin/tsci` runs the CLI with that local bun:

```sh
#!/bin/sh
exec /home/user/.local/share/padstack-tools/node_modules/.bin/bun /home/user/.local/share/padstack-tools/node_modules/tscircuit/cli.mjs "$@"
```

The server resolves the CLI in this order: `PADSTACK_TSCI_BIN`, `tsci` on `PATH`, `~/.local/bin/tsci`, `~/.npm-global/bin/tsci`. To use the local install, set `PADSTACK_TSCI_BIN=/home/user/.local/share/padstack-tools/bin/tsci` in the server environment. `PADSTACK_TSCI_TIMEOUT_S` sets the export timeout in seconds; the default is 90 and the cap is 300.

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
- With `PADSTACK_TSCI_BIN=/home/user/.local/share/padstack-tools/bin/tsci`, `pytest -q server/tests/test_pcb.py` gave 8 passed, including the real tscircuit export test.
- `npm --prefix web run typecheck`: exit 0, no diagnostics.
- `npm --prefix web run build`: exit 0. 617 modules, `dist/assets/index-HQgmMPoL.css` 49.27 kB, `dist/assets/index-ChjLifCe.js` 1,340.66 kB, build finished in about 0.4 s.
- `python3 scripts/check_local_only.py`: `ok: 8 permitted inert URL literal(s), no external runtime resources`.

Real tscircuit export on the Blink project with `tscircuit@0.0.3393` and `tsci --version` output `0.0.3393`:

- Gerbers ZIP: 91,140 bytes. Entries: `F_Cu.gbr` 3916, `F_SilkScreen.gbr` 65553, `F_Mask.gbr` 3201, `F_Paste.gbr` 1977, `B_Cu.gbr` 3373, `B_SilkScreen.gbr` 1959, `B_Mask.gbr` 3182, `B_Paste.gbr` 1958, `Edge_Cuts.gbr` 493, `F_Fab.gbr` 2231, `drill-L1-L2.drl` 1076, `drill_npth.drl` 397, `bom.csv` 221, `pick_and_place.csv` 185.
- KiCad ZIP: 1,992,413 bytes. Entries: `shield.kicad_sch` 41994, `shield.kicad_pcb` 34747, `shield.kicad_pro` 1528, `3dmodels/tscircuit_builtin.3dshapes/pinrow8_p2.54.step` 203246, `pinrow10_p2.54.step` 253588, `pinrow6_p2.54.step` 152053, `axial_p2.54mm_id0.7mm_od1.4mm.step` 1303899.
- PCB SVG: 68,061 bytes. Schematic SVG: 85,721 bytes. Circuit JSON: 124,088 bytes with 1 `pcb_board`, 4 `pcb_hole`, 6 `pcb_component`, 5 `pcb_trace` and 0 autorouting, missing-trace, port or component errors. Readable netlist: 1,709 bytes.

Real export timings for that Blink project were about 3.7 to 5.2 seconds per format in the final run on workstation. The readable netlist took 10.7 seconds in an earlier run.
