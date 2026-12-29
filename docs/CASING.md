# Casing package and enclosure mechanics

This page defines the board model, the generated Replicator program, the
`padstack-casing/v1` import package, the fit review and the mechanical API.
The loop is: save a project, download a Replicator BuildProgram, build and
print the enclosure in Replicator, then import the casing package back into
Padstack for a fit review against the saved board.

The generator and the review are pure Python and need no Replicator install.
An optional server helper runs the real Replicator `tools.check` and
`tools.printcheck --json` when a checkout is configured.

## Board model

`mechanical.derive_board(project)` returns the board spec for the first board
in the project whose template is in `BOARD_TEMPLATES`. Only
`arduino-uno-r3` exists now. The register is `BOARD_TEMPLATES` in
`server/padstack_server/mechanical.py`; add a template there with the same
fields to support another board.

Arduino Uno R3 defaults:

| Field | Value |
|---|---|
| `width_mm` | 68.58 |
| `depth_mm` | 53.34 |
| `thickness_mm` | 1.6 |
| `mounting_holes` | 4 M3 holes at (-19.05, -24.13), (31.75, -8.89), (-20.32, 24.13) and (31.75, 19.05) mm, diameter 3.2 mm |
| `fingerprint` | lowercase sha256 hex digest of the canonical board geometry |

Board plane coordinates use `x_mm` across the width and `y_mm` across the
depth. In all geometry and in the BuildProgram, X maps to board x, Z maps to
board y, and Y is up. Front is +Z (positive board y), back is -Z, left is -X
and right is +X.

Modeled external ports sit on the left edge (x = -34.29 mm):

| Port | Purpose | Face | y_mm | Width along edge | Height above board | Center above board |
|---|---|---|---|---|---|---|
| `usb-b` | `usb` | left | -11.43 | 12.0 mm | 11.0 mm | 5.5 mm |
| `dc-jack` | `power` | left | 19.05 | 9.0 mm | 11.0 mm | 5.5 mm |

The USB socket sticks out 6.35 mm past the board edge and the DC jack 1.90 mm.
Their openings therefore run up to the tray rim, so the board drops straight
in and the lid closes the slots. The R3 reset button is pressed from above and
has no opening; lift the lid to use it.

All positions come from `server/padstack_server/uno_r3.json`. Casings made
before 2026-12-29 used wrong hole positions and fail the review.

Part height allowance:

- Known project part heights are resistor 6.0 mm, LED 9.0 mm and button
  5.0 mm above the board.
- The allowance is the larger of the tallest known part and the tallest
  modeled board port top (11.0 mm for the Uno), so the cavity always clears
  the connectors.
- With no parts, or with any unknown part kind, the allowance is the
  conservative default 12.0 mm above the board and `part_allowance_source`
  is `default`.

The fingerprint hashes canonical JSON of the board geometry only:
template, width, depth, thickness, sorted mounting holes and sorted ports.
It excludes the part allowance, so adding a bench part does not invalidate a
saved casing. The part allowance is checked separately in the interior height
review.

## Enclosure generator

`mechanical.build_enclosure(project, options)` returns a Replicator
BuildProgram. `mechanical.enclosure_spec(board, options)` computes the same
dimensions as structured data.

Options and defaults:

| Option | Default | Allowed range |
|---|---|---|
| `wall_mm` | 2.4 | 0.8 to 20 mm |
| `clearance_mm` | 1.0 | 0 to 20 mm |
| `floor_mm` | 2.4 | 0.8 to 20 mm |
| `lid_mm` | 2.4 | 0.8 to 20 mm |
| `standoff_height_mm` | 6.0 | 0.5 to 50 mm |
| `top_clearance_mm` | 2.0 | 0 to 50 mm |
| `lip_mm` | 1.5 | 0 to 20 mm (0 removes the lip) |
| `port_margin_mm` | 0.5 | 0 to 10 mm per side |

Derived sizes:

- Outer width = board width + 2 * clearance + 2 * wall.
- Outer depth = board depth + 2 * clearance + 2 * wall.
- Inner width = board width + 2 * clearance; inner depth likewise.
- Inner height = standoffs + board thickness + part allowance + top
  clearance.
- Outer height = floor + inner height + lid.
- Standoffs: four cylinders at the mounting hole coordinates, outer diameter
  5.5 mm, hole diameter 3.2 mm, height `standoff_height_mm`.
- Openings: one rectangular cutout per port, width = port width + 2 *
  `port_margin_mm`, height = port height + 2 * `port_margin_mm`, centered on
  the modeled port.

Program structure:

- `version` 1, `units` "mm", Y up, components `base` and `lid`, material
  `petg_black`.
- Ops use `box`, `cylinder`, `boolean` union and difference, and the `hole`
  modifier (`M3`, `close`, `axis` `y`) for through holes in the floor and
  standoffs.
- The base is an open-top tray with standoffs, mounting holes and side wall
  cutouts.
- The lid sits beside the base on the print plane in print orientation, with
  its optional locating lip pointing up. Both parts print without supports.

Check the generated program on this host:

```sh
/home/user/projects/replicator/.venv/bin/python \
  -m tools.check enclosure.replicator.json
/home/user/projects/replicator/.venv/bin/python \
  -m tools.printcheck enclosure.replicator.json --json
```

Measured on 2026-12-29 with the default options and no project parts:
`tools.check` reports `18 ops, 2 parts, 2 components, 151 x 24 x 60 mm,
0.04 kg`, exit 0 and zero issues. `tools.printcheck --json` reports no
issues, base wall minimum 1.144 mm with 132.1 mm2 overhang (0.61 percent,
under the 2 percent flag), lid wall minimum 1.6 mm and smallest feature
3.9 mm.

## Casing package schema `padstack-casing/v1`

The package is one JSON object. Requests and packages are capped at
1 MiB (1048576 bytes). Unknown fields are rejected at every level. No path
in a package is opened or read.

```json
{
  "format": "padstack-casing",
  "version": 1,
  "captured_at": "2026-12-29T12:00:00Z",
  "units": "mm",
  "source": {"tool": "padstack", "version": "0.3.0", "program_revision": "optional"},
  "board": {
    "width_mm": 68.58,
    "depth_mm": 53.34,
    "thickness_mm": 1.6,
    "mounting_holes": [
      {"id": "mh-1", "x_mm": -30.5, "y_mm": -19.5, "diameter_mm": 3.2}
    ],
    "fingerprint": "<64 lowercase hex characters>"
  },
  "enclosure": {
    "outer": {"width_mm": 75.38, "depth_mm": 60.14, "height_mm": 26.4},
    "wall_mm": 2.4,
    "floor_mm": 2.4,
    "lid_mm": 2.4,
    "inner": {"width_mm": 70.58, "depth_mm": 55.34, "height_mm": 21.6},
    "standoffs": [
      {
        "id": "standoff-1",
        "x_mm": -30.5,
        "y_mm": -19.5,
        "height_mm": 6.0,
        "outer_diameter_mm": 5.5,
        "hole_diameter_mm": 3.2
      }
    ],
    "openings": [
      {
        "id": "opening-usb-b",
        "label": "USB-B",
        "face": "left",
        "shape": "rect",
        "center_u_mm": 17.07,
        "center_v_mm": 15.5,
        "width_mm": 13.0,
        "height_mm": 12.0,
        "purpose": "usb"
      }
    ]
  },
  "print_report": {
    "ok": true,
    "wall_min_mm": 1.144,
    "overhang_mm2": 132.1,
    "feature_mm": 3.9,
    "issues": []
  },
  "notes": "optional text"
}
```

Field rules:

- `format` must be `padstack-casing`, `version` must be integer 1, `units`
  must be `mm`, `captured_at` must be an ISO 8601 timestamp, `imported_at`
  in the stored record is an ISO 8601 timestamp.
- `source.tool` and `source.version` are non-empty strings.
  `program_revision` is optional and may be a string or non-negative integer.
- `board.mounting_holes`: at most 16 entries, unique ids, coordinates
  -1000 to 1000 mm, diameter 0.1 to 100 mm.
- `enclosure.outer` and `inner`: width, depth and height each 0.1 to 1000 mm.
  `wall_mm`, `floor_mm` and `lid_mm` are 0.1 to 100 mm.
- `enclosure.standoffs`: at most 32 entries, unique ids, height 0.1 to
  1000 mm, outer and hole diameter 0.1 to 100 mm.
- `enclosure.openings`: at most 64 entries, unique ids, `label` up to 120
  characters, `face` one of `left`, `right`, `front`, `back`, `top`,
  `bottom`; `shape` `rect` or `circle`; `purpose` one of `usb`, `power`,
  `button`, `vent`, `display`, `other`; centers -1000 to 1000 mm.
  - `rect` needs `width_mm` and `height_mm` (0.1 to 1000 mm) and must not
    include `diameter_mm`.
  - `circle` needs `diameter_mm` (0.1 to 1000 mm); `width_mm` and
    `height_mm` are optional if present.
- `print_report` is optional in the JSON schema so that a missing report can
  be reported by the review as an error. When present:
  - `ok` boolean; `wall_min_mm` number 0 to 1000 or null; `overhang_mm2`
    0 to 10000000; `feature_mm` 0 to 1000.
  - `issues` up to 100 entries with `severity` one of `error`, `warn`,
    `warning`, `fix`, `info`; `kind` and `subject` strings; `message`
    non-empty string up to 1000 characters.
  - `parts` optional, up to 50 entries: `id` plus optional `label`,
    `component`, `overhang_mm2`, `overhang_fraction` (0 to 1),
    `wall_p05_mm`, `wall_min_mm`, `wall_samples` (0 to 1000000) and
    `feature_mm`.
- `notes` optional string up to 4000 characters.

Opening face coordinates:

| Face | `u` axis | `v` axis |
|---|---|---|
| `left`, `right` | Z from back edge (+depth/2), 0 at back, depth at front | Y from enclosure bottom, 0 to outer height |
| `front`, `back` | X from left edge (+width/2), 0 at left, width at right | Y from enclosure bottom |
| `top`, `bottom` | X from left edge | Z from back edge |

The stored project field is:

```json
{
  "mechanical": {
    "format": "padstack-casing",
    "version": 1,
    "imported_at": "2026-12-29T12:00:00Z",
    "package": {},
    "review": {}
  }
}
```

The field is optional. Old projects without it load, save and archive as
before. `store.py` validates it whenever present, including through generic
project saves and archive import.

## Fit review

`mechanical.review_casing(project, package)` is pure and deterministic. It
returns:

```json
{
  "status": "ok",
  "summary": {"ok": 11, "warn": 0, "error": 0, "total": 11},
  "checks": [
    {
      "id": "cavity_fit",
      "severity": "ok",
      "title": "Cavity fits the board",
      "message": "...",
      "suggestion": "",
      "subject": "enclosure.inner"
    }
  ],
  "notes": [
    "These checks compare the casing package with the saved board model. They cannot replace a test print or a physical fit check.",
    "Padstack did not slice or print the enclosure and did not verify printer calibration, material shrinkage or screw length."
  ]
}
```

Status is `error` if any check is an error, else `warn` if any check is a
warning, else `ok`. Checks:

| Check id | Rule |
|---|---|
| `cavity_fit` | Cavity fits board; error when smaller than the board or under 0.25 mm clearance per side; warn under the 1.0 mm default clearance |
| `interior_height` | Interior height covers tallest standoff + board thickness + current part allowance + 1.0 mm minimum top clearance |
| `standoff_positions` | Standoff count matches mounting holes and every hole has a standoff within 0.6 mm |
| `standoff_dimensions` | Hole diameter at least 2.8 mm, outer diameter at least 4.5 mm, hole smaller than outer |
| `opening_usb`, `opening_power` | Required opening exists for the purpose on the port face, center within 1.5 mm of the modeled port position, opening at least port width and height (or circle diameter at least the larger port dimension) |
| `drop_in` | Every socket that sticks out past the board has an opening that runs up to the tray rim, else a warning |
| `opening_targets` | Every opening with purpose `usb`, `power` or `button` matches a modeled port; `vent`, `display` and `other` are allowed anywhere |
| `fingerprint` | Package board fingerprint equals the current board fingerprint; mismatch is an error |
| `board_match` | Package board dimensions and mounting holes match the current board model |
| `print_report` | Missing report or `ok: false` or error/fix issue is an error; warn for wall under 0.8 mm, feature under 0.8 mm, warn issues or part overhang fraction at or above 2 percent |

These checks are model checks. They cannot replace a test print or a physical
fit check.

## HTTP routes

Routes live in `server/padstack_server/api_mechanical.py`. The lead includes
the router in `main.py` before the projects router so the catch-all project
path does not swallow these paths.

| Method and path | Effect |
|---|---|
| `GET /api/projects/{id}/mechanical` | Board spec, default enclosure options, generated enclosure dimensions, standoffs, openings and stored casing record or null |
| `GET /api/projects/{id}/mechanical/enclosure.replicator.json` | Pure Replicator BuildProgram download; query options `wall_mm`, `clearance_mm`, `floor_mm`, `lid_mm`, `standoff_height_mm`, `top_clearance_mm`, `lip_mm`, `port_margin_mm` are validated |
| `GET /api/projects/{id}/mechanical/enclosure/check` | Runs Replicator check and printcheck on the generated program with the same query options; returns `program`, `available`, `ok`, `warning`, `check`, `print_report`. Unavailable tools return 200 with the generated program, `available: false` and a clear warning |
| `POST /api/projects/{id}/mechanical/import` | Accepts multipart `file` plus `expected_revision` field, or JSON `{"package": ..., "expected_revision": n}`, or a raw package with `?expected_revision=n`. Validates, reviews and stores `project["mechanical"]` with revision + 1. Returns `{project, review}`. Stale revision returns the 409 conflict envelope with the current `project`; malformed JSON is 400 `invalid_json`; oversized upload is 413 `casing_too_large` |
| `POST /api/projects/{id}/mechanical/review` | Recomputes review from the stored casing and current board. Optional JSON body `{"expected_revision": n}`. Updates the stored review and bumps revision when the review changed. Returns `{project, review}` |

The optional Replicator helper uses `PADSTACK_REPLICATOR_HOME` (default
`~/projects/replicator`) and `PADSTACK_REPLICATOR_PYTHON`. It runs
`python -m tools.check` and `python -m tools.printcheck --json` with no shell,
a 60 second timeout, and output capped at 64 KiB per stream. Without a
checkout or Python it returns the generated program and a warning.

## Frontend

`web/src/components/MechanicalPanel.tsx` exports `MechanicalPanel`. It uses
`web/src/mechanical.ts` for its own fetch helpers and types, and
`web/src/mechanical.css` for scoped styles. It shows the board and generated
case summary, downloads the Replicator case, imports a casing package with
pending-save flush and `useProject.setState` updates for project, revision
and save state, runs the review, and shows stored casing details, print
report summary and findings. To wire it, import and render `MechanicalPanel`
from `App.tsx`; this branch does not edit `App.tsx`, `main.py`, `api.ts`,
`types.ts`, state files or `styles.css`.
