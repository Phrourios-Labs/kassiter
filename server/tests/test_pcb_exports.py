from __future__ import annotations

from typing import Any

from kassiter_server.pcb_exports import bom_csv, placement_csv


def _carrier_spec() -> dict[str, Any]:
    return {
        "template": "esp32-carrier",
        "width_mm": 64.0,
        "height_mm": 51.0,
        "module": {"name": "ESP32 DevKit V1"},
        "headers": [
            {
                "id": "M1",
                "pin_count": 15,
                "x_mm": 0.0,
                "y_mm": 21.035,
                "rotation_deg": 180,
            },
            {
                "id": "M2",
                "pin_count": 15,
                "x_mm": 0.0,
                "y_mm": -4.365,
                "rotation_deg": 180,
            },
        ],
        "parts": [
            {
                "id": "p1",
                "ref": "R1",
                "kind": "resistor",
                "value": 220,
                "footprint": "axial_p2.54mm_id0.7mm_od1.4mm",
                "x_mm": -20.0,
                "y_mm": -12.0,
                "rotation_deg": 0,
            },
            {
                "id": "p2",
                "ref": "D1",
                "kind": "led",
                "value": "red",
                "color": "red",
                "footprint": "led_p2.54mm_pw1.5mm_ph1.5mm_cyw4mm_cyh4mm_tht",
                "x_mm": -10.0,
                "y_mm": -12.0,
                "rotation_deg": 90,
            },
            {
                "id": "p3",
                "ref": "SW1",
                "kind": "button",
                "value": "pushbutton",
                "footprint": "pushbutton",
                "x_mm": 0.0,
                "y_mm": -12.0,
                "rotation_deg": 270,
            },
        ],
    }


def _uno_spec() -> dict[str, Any]:
    return {
        "template": "uno-r3-shield",
        "width_mm": 68.58,
        "height_mm": 53.34,
        "headers": [
            {
                "id": "J1",
                "pin_count": 8,
                "x_mm": 20.32,
                "y_mm": 24.13,
                "rotation_deg": 180,
            },
            {
                "id": "J2",
                "pin_count": 10,
                "x_mm": -4.06,
                "y_mm": 24.13,
                "rotation_deg": 180,
            },
            {
                "id": "J3",
                "pin_count": 8,
                "x_mm": 2.54,
                "y_mm": -24.13,
                "rotation_deg": 0,
            },
            {
                "id": "J4",
                "pin_count": 6,
                "x_mm": 22.86,
                "y_mm": -24.13,
                "rotation_deg": 0,
            },
        ],
        "parts": [
            {
                "id": "r1",
                "ref": "R1",
                "kind": "resistor",
                "value": 220,
                "footprint": "axial_p2.54mm_id0.7mm_od1.4mm",
                "x_mm": -16.0,
                "y_mm": 14.0,
                "rotation_deg": 0,
            },
        ],
    }


def test_bom_csv_carrier_full() -> None:
    text = bom_csv(_carrier_spec())
    assert text == (
        "Ref,Value,Footprint,Quantity,Note\n"
        "R1,220 ohm,axial_p2.54mm_id0.7mm_od1.4mm,1,through-hole\n"
        "D1,red LED,led_p2.54mm_pw1.5mm_ph1.5mm_cyw4mm_cyh4mm_tht,1,through-hole\n"
        "SW1,pushbutton,pushbutton,1,through-hole\n"
        "M1,1x15 female header,2.54mm pin header,1,module socket\n"
        "M2,1x15 female header,2.54mm pin header,1,module socket\n"
        "U1,ESP32 DevKit V1,module socket,1,plugs into M1 and M2\n"
    )
    assert "\r" not in text


def test_bom_csv_uno_shield_has_board_headers_and_no_module() -> None:
    text = bom_csv(_uno_spec())
    assert text == (
        "Ref,Value,Footprint,Quantity,Note\n"
        "R1,220 ohm,axial_p2.54mm_id0.7mm_od1.4mm,1,through-hole\n"
        "J1,1x8 female header,2.54mm pin header,1,board header\n"
        "J2,1x10 female header,2.54mm pin header,1,board header\n"
        "J3,1x8 female header,2.54mm pin header,1,board header\n"
        "J4,1x6 female header,2.54mm pin header,1,board header\n"
    )
    assert "U1" not in text
    assert "module socket" not in text


def test_bom_csv_part_values() -> None:
    spec = _carrier_spec()
    spec["parts"] = [
        {
            "id": "a",
            "ref": "R1",
            "kind": "resistor",
            "value": 1000.0,
            "footprint": "axial",
        },
        {
            "id": "b",
            "ref": "R2",
            "kind": "resistor",
            "value": 470.5,
            "footprint": "axial",
        },
        {
            "id": "c",
            "ref": "D1",
            "kind": "led",
            "value": "blue",
            "color": "blue",
            "footprint": "led",
        },
        {
            "id": "d",
            "ref": "D2",
            "kind": "led",
            "value": "green",
            "footprint": "led",
        },
        {
            "id": "e",
            "ref": "SW1",
            "kind": "button",
            "footprint": "pushbutton",
        },
    ]
    rows = bom_csv(spec).splitlines()
    assert rows[1] == "R1,1000 ohm,axial,1,through-hole"
    assert rows[2] == "R2,470.5 ohm,axial,1,through-hole"
    assert rows[3] == "D1,blue LED,led,1,through-hole"
    assert rows[4] == "D2,green LED,led,1,through-hole"
    assert rows[5] == "SW1,pushbutton,pushbutton,1,through-hole"


def test_bom_csv_escaping_rfc4180() -> None:
    spec = _carrier_spec()
    spec["parts"] = [
        {
            "id": "p1",
            "ref": 'R1, "main"',
            "kind": "led",
            "value": "red",
            "color": "red, bright",
            "footprint": "line one\nline two",
        }
    ]
    spec["headers"] = [
        {"id": 'M,1', "pin_count": 15},
    ]
    spec["module"] = {"name": 'ESP "32", V1'}
    text = bom_csv(spec)
    assert text == (
        "Ref,Value,Footprint,Quantity,Note\n"
        '"R1, ""main""","red, bright LED","line one\nline two",1,through-hole\n'
        '"M,1",1x15 female header,2.54mm pin header,1,module socket\n'
        'U1,"ESP ""32"", V1",module socket,1,plugs into M1 and M2\n'
    )
    assert "\r" not in text


def test_bom_csv_empty_lists() -> None:
    shield = _uno_spec()
    shield["parts"] = []
    shield["headers"] = []
    assert bom_csv(shield) == "Ref,Value,Footprint,Quantity,Note\n"

    carrier = _carrier_spec()
    carrier["parts"] = []
    carrier["headers"] = []
    assert bom_csv(carrier) == (
        "Ref,Value,Footprint,Quantity,Note\n"
        "U1,ESP32 DevKit V1,module socket,1,plugs into M1 and M2\n"
    )


def test_placement_csv_carrier_exact() -> None:
    text = placement_csv(_carrier_spec())
    assert text == (
        "Ref,Value,Package,PosX,PosY,Rot,Side\n"
        "R1,220 ohm,axial_p2.54mm_id0.7mm_od1.4mm,12.000,13.500,0,top\n"
        "D1,red LED,led_p2.54mm_pw1.5mm_ph1.5mm_cyw4mm_cyh4mm_tht,22.000,13.500,90,top\n"
        "SW1,pushbutton,pushbutton,32.000,13.500,270,top\n"
        "M1,1x15 female header,2.54mm pin header,32.000,46.535,180,top\n"
        "M2,1x15 female header,2.54mm pin header,32.000,21.135,180,top\n"
    )
    assert "U1" not in text
    assert "\r" not in text


def test_placement_csv_uno_uses_board_origin() -> None:
    text = placement_csv(_uno_spec())
    assert text == (
        "Ref,Value,Package,PosX,PosY,Rot,Side\n"
        "R1,220 ohm,axial_p2.54mm_id0.7mm_od1.4mm,18.290,40.670,0,top\n"
        "J1,1x8 female header,2.54mm pin header,54.610,50.800,180,top\n"
        "J2,1x10 female header,2.54mm pin header,30.230,50.800,180,top\n"
        "J3,1x8 female header,2.54mm pin header,36.830,2.540,0,top\n"
        "J4,1x6 female header,2.54mm pin header,57.150,2.540,0,top\n"
    )


def test_placement_csv_coordinate_rounding_and_negative_zero() -> None:
    spec = _carrier_spec()
    spec["headers"] = []
    spec["parts"] = [
        {
            "id": "p1",
            "ref": "R1",
            "kind": "resistor",
            "value": 220,
            "footprint": "axial",
            "x_mm": -31.9996,
            "y_mm": -25.5,
            "rotation_deg": 90.0,
        },
        {
            "id": "p2",
            "ref": "R2",
            "kind": "resistor",
            "value": 220,
            "footprint": "axial",
            "x_mm": 1.2344,
            "y_mm": 0.0006,
            "rotation_deg": 0,
        },
    ]
    rows = placement_csv(spec).splitlines()
    assert rows[1] == "R1,220 ohm,axial,0.000,0.000,90,top"
    assert rows[2] == "R2,220 ohm,axial,33.234,25.501,0,top"


def test_placement_csv_escaping() -> None:
    spec = _carrier_spec()
    spec["headers"] = [{"id": 'M,"1"', "pin_count": 15, "x_mm": 0.0, "y_mm": 0.0, "rotation_deg": 180}]
    spec["parts"] = [
        {
            "id": "p1",
            "ref": "R1, main",
            "kind": "led",
            "value": "red",
            "color": "red",
            "footprint": 'axial "big"\nline',
            "x_mm": -20.0,
            "y_mm": -12.0,
            "rotation_deg": 0,
        }
    ]
    text = placement_csv(spec)
    assert text == (
        "Ref,Value,Package,PosX,PosY,Rot,Side\n"
        '"R1, main",red LED,"axial ""big""\nline",12.000,13.500,0,top\n'
        '"M,""1""",1x15 female header,2.54mm pin header,32.000,25.500,180,top\n'
    )
    assert "\r" not in text


def test_exports_deterministic_no_mutation_and_trailing_newline() -> None:
    spec = _carrier_spec()
    snapshot = {key: value for key, value in spec.items()}
    first_bom = bom_csv(spec)
    first_placement = placement_csv(spec)
    assert bom_csv(spec) == first_bom
    assert placement_csv(spec) == first_placement
    assert spec.keys() == snapshot.keys()
    assert len(spec["parts"]) == 3
    assert len(spec["headers"]) == 2
    for text in (first_bom, first_placement):
        assert text.endswith("\n")
        assert not text.endswith("\n\n")
        assert "\r" not in text
        assert text.count("\n") == len(text.splitlines())
