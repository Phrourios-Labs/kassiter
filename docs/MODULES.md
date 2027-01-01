# Bench modules

Kassiter can place breakout modules beside the breadboard: sensors, radios, displays, actuators,
storage and interface boards. A module has named pins, a small 3D PCB on the mat and a schematic
block. You wire its pins to breadboard holes, rails or board pins with jumper wires, the same way
you wire a part or a board pin.

Module files live in `server/kassiter_server/modules/`. Each file is a small JSON description of one
common breakout board: outline size, pin positions and names, supply range, logic voltage and the
sources those facts came from. The web app draws the module from that file; the server uses it for
checks, build steps, netlist and BOM.

## Adding a module

1. Copy an existing file in `server/kassiter_server/modules/`.
2. Set `id` and `prefix` to a lowercase slug (`pn532`, `cc1101`, ...), and list every header pin
   with its position in millimetres from the top-left corner of the board, seen from above.
3. Mark each pin `gnd`, `supply`, `input`, `output`, `bidirectional` or `other`.
4. Record the supply range, logic voltage, whether inputs tolerate 5 V, and the source URLs you
   checked for pin order and electrical limits.
5. Run the tests. `server/tests/test_modules_catalog.py` checks every catalog file, and
   `server/tests/test_modules.py` checks the server wiring, checks and output.

Use facts from the maker's datasheet, wiki or manual. Board clones vary: say in `notes` what varies
and check the labels printed on your board before you wire it.

## Wiring anchors

A module pin anchor is `<moduleId>:<pinName>`, for example `cc1101-1:VCC` or `pn532-1:SDA`. The
module id is `<prefix>-<number>` and starts at 1. Board pins use the same `id:pin` form, so the
solver checks boards first and modules second. A wire to a missing module or pin shows the normal
`unknown_anchor` warning.

Module supply pins are connected together inside the module, and module ground pins are connected
together inside the module. Other pins are independent.

## Checks

The circuit check adds these module findings:

| Code | Severity | When |
| --- | --- | --- |
| `module_unpowered` | warning | No supply pin reaches a board supply, or no ground pin reaches a board ground |
| `module_reversed` | error | With bench power on, the supply pin sits more than 0.3 V below the ground pin |
| `module_overvoltage` | error | Supply voltage is above the module maximum plus 0.25 V |
| `module_undervoltage` | warning | Bench power is on and supply voltage is below the module minimum minus 0.25 V |
| `module_logic_overvoltage` | warning | Bench power is on and an input sits above the module logic voltage plus 0.3 V on a board that does not tolerate 5 V inputs |

The check is steady DC. It does not simulate SPI, I2C, UART, 1-Wire or PWM traffic, run a driver,
or model the module's current draw in the nodal solver. A clear check says the supply and logic
levels are safe; it does not say the firmware or bus protocol is right.

## 400-point breadboard

New benches can use a 600-point breadboard (60 columns) or a 400-point breadboard (30 columns,
four rails of 25 holes, 84 x 54.3 mm). Both use the same 2.54 mm pitch and the same rows `a` to `j`.
Hole anchors use the same names (`e14`, `TR12`); the 400-point board accepts columns 1 to 30 and
rail holes 1 to 25. Existing projects stay on the 600-point board.

## Catalog

The full catalog table is in `server/kassiter_server/modules/README.md`.
