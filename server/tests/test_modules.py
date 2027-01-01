from __future__ import annotations

import copy
import json
import math
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from kassiter_server import modules as catalog
from kassiter_server.build_steps import build_steps, build_steps_markdown
from kassiter_server.circuit import analyze_project
from kassiter_server.config import Settings
from kassiter_server.fabrication import (
    build_bom_rows,
    build_netlist,
    render_bom_csv,
    render_build_sheet,
)
from kassiter_server.instruments import MeasureError, measure, valid_anchor_syntax
from kassiter_server.main import create_app
from kassiter_server.modules import (
    MODULES,
    ModuleCatalogError,
    load_modules,
    validate_module_definition,
)
from kassiter_server.store import ProjectStore, ProjectValidationError


def make_project(
    modules: list[dict[str, Any]] | None = None,
    wires: list[dict[str, Any]] | None = None,
    *,
    power: bool = False,
    outputs: dict[str, Any] | None = None,
    parts: list[dict[str, Any]] | None = None,
    breadboard: str | None = None,
) -> dict[str, Any]:
    project: dict[str, Any] = {
        "version": 1,
        "id": "module-test",
        "name": "Module Test",
        "mode": "lab",
        "lesson": None,
        "created_at": "2027-01-01T00:00:00Z",
        "updated_at": "2027-01-01T00:00:00Z",
        "revision": 1,
        "boards": [
            {
                "id": "uno-1",
                "template": "arduino-uno-r3",
                "position": [-8.4, 0, -4.6],
                "rotation": [0, 0.28, 0],
            }
        ],
        "parts": copy.deepcopy(parts or []),
        "wires": copy.deepcopy(wires or []),
        "modules": copy.deepcopy(modules or []),
        "bench": {
            "power": power,
            "outputs": copy.deepcopy(outputs) if outputs is not None else {"D13": "high"},
        },
        "attachments": [],
        "notes": [],
    }
    if breadboard is not None:
        project["breadboard"] = breadboard
    return project


def module_entry(
    module_id: str,
    template: str,
    position: tuple[float, float, float] = (2.0, 0.0, 1.0),
    rotation: int = 0,
) -> dict[str, Any]:
    return {
        "id": module_id,
        "template": template,
        "position": list(position),
        "rotation": rotation,
    }


def wire(wire_id: str, start: str, end: str) -> dict[str, str]:
    return {"id": wire_id, "from": start, "to": end}


def codes_of(result: dict[str, Any]) -> list[str]:
    return [warning["code"] for warning in result["warnings"]]


def pins_with_use(template_id: str, *uses: str) -> list[str]:
    template = MODULES[template_id]
    return [
        pin["name"] for pin in template["pins"] if pin["use"] in uses
    ]


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    settings = Settings(
        data_dir=tmp_path / "data", web_dist=tmp_path / "missing-web"
    )
    return TestClient(create_app(settings))


def test_catalog_loads_real_seed_modules() -> None:
    assert {"cc1101", "pn532", "rdm6300"} <= set(MODULES)
    assert list(MODULES) == sorted(MODULES)
    for module_id, module in MODULES.items():
        assert module["id"] == module_id
        assert len(module["pins"]) >= 2
        names = [pin["name"] for pin in module["pins"]]
        assert len(names) == len(set(names))
        assert validate_module_definition(module) is module
        for pin in module["pins"]:
            assert 0 <= pin["x_mm"] <= module["width_mm"]
            assert 0 <= pin["y_mm"] <= module["height_mm"]
    cc1101 = MODULES["cc1101"]
    assert cc1101["logic_v"] == 3.3
    assert cc1101["supply"]["max_v"] <= 3.6
    assert cc1101["inputs_5v_tolerant"] is False
    rdm = MODULES["rdm6300"]
    assert rdm["supply"]["nominal_v"] == 5.0
    assert any(pin["use"] == "output" for pin in rdm["pins"])
    pn532 = MODULES["pn532"]
    assert {"SDA", "SCL", "SCK", "MISO", "MOSI", "SS"} <= {
        pin["name"] for pin in pn532["pins"]
    }


def _bad_variants() -> list[tuple[str, dict[str, Any]]]:
    base = copy.deepcopy(MODULES["cc1101"])
    cases: list[tuple[str, dict[str, Any]]] = []

    missing = copy.deepcopy(base)
    del missing["short_name"]
    cases.append(("missing_key", missing))

    wrong_id = copy.deepcopy(base)
    wrong_id["id"] = "other"
    cases.append(("id_mismatch", wrong_id))

    bad_category = copy.deepcopy(base)
    bad_category["category"] = "Other"
    cases.append(("category", bad_category))

    bad_color = copy.deepcopy(base)
    bad_color["pcb_color"] = "green"
    cases.append(("color", bad_color))

    bad_logic = copy.deepcopy(base)
    bad_logic["logic_v"] = 1.8
    cases.append(("logic_v", bad_logic))

    bad_supply = copy.deepcopy(base)
    bad_supply["supply"] = {"min_v": 3.6, "nominal_v": 3.3, "max_v": 3.0}
    cases.append(("supply_order", bad_supply))

    outside = copy.deepcopy(base)
    outside["pins"][0]["x_mm"] = 99.0
    cases.append(("pin_outside", outside))

    duplicate_pin = copy.deepcopy(base)
    duplicate_pin["pins"][1]["name"] = duplicate_pin["pins"][0]["name"]
    cases.append(("duplicate_pin", duplicate_pin))

    bad_use = copy.deepcopy(base)
    bad_use["pins"][0]["use"] = "power"
    cases.append(("pin_use", bad_use))

    bad_name = copy.deepcopy(base)
    bad_name["pins"][0]["name"] = "GND:1"
    cases.append(("pin_name", bad_name))

    one_pin = copy.deepcopy(base)
    one_pin["pins"] = one_pin["pins"][:1]
    cases.append(("one_pin", one_pin))

    no_urls = copy.deepcopy(base)
    no_urls["source_urls"] = []
    cases.append(("source_urls", no_urls))

    bad_prefix = copy.deepcopy(base)
    bad_prefix["prefix"] = "CC1101"
    cases.append(("prefix", bad_prefix))

    bad_tolerant = copy.deepcopy(base)
    bad_tolerant["inputs_5v_tolerant"] = "no"
    cases.append(("tolerant", bad_tolerant))
    return cases


def test_catalog_validation_rejects_bad_definitions() -> None:
    for label, data in _bad_variants():
        with pytest.raises(ModuleCatalogError):
            validate_module_definition(data, expected_id="cc1101")
        assert label


def test_catalog_loader_reads_a_folder_and_raises_on_bad_json(tmp_path: Path) -> None:
    good = copy.deepcopy(MODULES["cc1101"])
    (tmp_path / "cc1101.json").write_text(json.dumps(good), encoding="utf-8")
    loaded = load_modules(tmp_path)
    assert list(loaded) == ["cc1101"]

    bad = copy.deepcopy(MODULES["cc1101"])
    bad["logic_v"] = 12
    (tmp_path / "cc1101.json").write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ModuleCatalogError, match="cc1101.json"):
        load_modules(tmp_path)

    (tmp_path / "cc1101.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(ModuleCatalogError):
        load_modules(tmp_path)


def test_create_writes_modules_and_breadboard_defaults(client: TestClient) -> None:
    created = client.post("/api/projects", json={"template": "blank"})
    assert created.status_code == 201, created.text
    project = created.json()
    assert project["modules"] == []
    assert project["breadboard"] == "600"

    second = client.post(
        "/api/projects", json={"template": "blank", "breadboard": "400"}
    )
    assert second.status_code == 201, second.text
    assert second.json()["breadboard"] == "400"

    bad = client.post(
        "/api/projects", json={"template": "blank", "breadboard": "800"}
    )
    assert bad.status_code == 400
    assert bad.json()["error"] == "validation_error"

    blink_400 = client.post(
        "/api/projects", json={"template": "blink-uno", "breadboard": "400"}
    )
    assert blink_400.status_code == 400
    assert blink_400.json()["error"] == "validation_error"


def test_save_rejects_bad_module_entries(client: TestClient) -> None:
    project = client.post("/api/projects", json={"template": "blank"}).json()
    good = [module_entry("cc1101-1", "cc1101")]

    def put(modules: Any, **extra: Any):
        body = copy.deepcopy(project)
        body["modules"] = modules
        body.update(extra)
        return client.put(
            f"/api/projects/{project['id']}",
            json={"project": body, "expected_revision": project["revision"]},
        )

    cases: list[Any] = [
        [module_entry("cc1101-1", "missing")],
        [module_entry("cc1101-1", "cc1101"), module_entry("cc1101-1", "pn532")],
        [module_entry("uno-1", "cc1101")],
        [module_entry("Bad_ID", "cc1101")],
        [{**module_entry("cc1101-1", "cc1101"), "position": [1.0, 0.0]}],
        [{**module_entry("cc1101-1", "cc1101"), "position": [1.0, "x", 0.0]}],
        [{**module_entry("cc1101-1", "cc1101"), "rotation": 45}],
        "not-a-list",
    ]
    for modules in cases:
        response = put(modules)
        assert response.status_code == 400, (modules, response.text)
        assert response.json()["error"] == "validation_error"

    ok = put(good, breadboard="800")
    assert ok.status_code == 400

    valid = put(
        [
            module_entry("cc1101-1", "cc1101", rotation=0),
            module_entry("pn532-1", "pn532", position=(5.0, 0.0, 1.0), rotation=270),
        ]
    )
    assert valid.status_code == 200, valid.text
    saved = valid.json()
    assert [item["id"] for item in saved["modules"]] == ["cc1101-1", "pn532-1"]
    assert [item["rotation"] for item in saved["modules"]] == [0, 270]


def test_old_project_without_modules_or_breadboard_still_saves(
    client: TestClient,
) -> None:
    project = client.post("/api/projects", json={"template": "blank"}).json()
    old = copy.deepcopy(project)
    del old["modules"]
    del old["breadboard"]
    response = client.put(
        f"/api/projects/{project['id']}",
        json={"project": old, "expected_revision": project["revision"]},
    )
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["modules"] == []
    assert saved["breadboard"] == "600"


def test_unknown_module_anchor_warns_and_does_not_crash() -> None:
    project = make_project(
        modules=[module_entry("cc1101-1", "cc1101")],
        wires=[
            wire("w1", "uno-1:D13", "cc1101-1:NOPE"),
            wire("w2", "uno-1:D13", "ghost-1:VCC"),
            wire("w3", "uno-1:3V3", "cc1101-1:VCC"),
        ],
    )
    result = analyze_project(project)
    unknown = [w for w in result["warnings"] if w["code"] == "unknown_anchor"]
    assert len(unknown) == 2
    assert any("cc1101-1:NOPE" in w["message"] for w in unknown)
    assert any("ghost-1:VCC" in w["message"] for w in unknown)
    assert [m["module_id"] for m in result["modules"]] == ["cc1101-1"]
    wired = {pin["pin"]: pin for pin in result["modules"][0]["pins"]}
    assert wired["VCC"]["net_id"] is not None


def test_module_result_shape_and_unwired_pins() -> None:
    project = make_project(modules=[module_entry("cc1101-1", "cc1101")])
    result = analyze_project(project)
    assert "modules" in result
    assert len(result["modules"]) == 1
    module = result["modules"][0]
    assert set(module) == {
        "module_id",
        "template",
        "name",
        "powered",
        "supply_v",
        "ground_v",
        "pins",
    }
    assert module["module_id"] == "cc1101-1"
    assert module["template"] == "cc1101"
    assert module["name"] == MODULES["cc1101"]["name"]
    assert module["powered"] is False
    assert module["supply_v"] is None
    assert module["ground_v"] is None
    expected_order = [pin["name"] for pin in MODULES["cc1101"]["pins"]]
    assert [pin["pin"] for pin in module["pins"]] == expected_order
    for pin in module["pins"]:
        assert set(pin) == {"pin", "label", "net_id", "voltage"}
        assert pin["net_id"] is None
        assert pin["voltage"] is None
    unpowered = [w for w in result["warnings"] if w["code"] == "module_unpowered"]
    assert len(unpowered) == 1
    assert "cc1101-1" in unpowered[0]["message"]
    assert "supply" in unpowered[0]["message"]
    assert "ground" in unpowered[0]["message"]


def test_cc1101_wired_to_3v3_is_powered_without_warnings() -> None:
    project = make_project(
        modules=[module_entry("cc1101-1", "cc1101")],
        wires=[
            wire("w1", "uno-1:3V3", "cc1101-1:VCC"),
            wire("w2", "uno-1:GND1", "cc1101-1:GND"),
        ],
        power=True,
    )
    result = analyze_project(project)
    assert not [c for c in codes_of(result) if c.startswith("module_")]
    module = result["modules"][0]
    assert module["powered"] is True
    assert module["supply_v"] == pytest.approx(3.3, abs=0.05)
    assert module["ground_v"] == pytest.approx(0.0, abs=0.01)
    pins = {pin["pin"]: pin for pin in module["pins"]}
    assert pins["VCC"]["net_id"] is not None
    assert pins["GND"]["net_id"] is not None
    assert pins["VCC"]["voltage"] == pytest.approx(3.3, abs=0.05)
    probes = {probe["anchor"]: probe for probe in result["probes"]}
    assert "cc1101-1:VCC" in probes
    assert probes["cc1101-1:VCC"]["voltage"] == pytest.approx(3.3, abs=0.05)
    assert probes["cc1101-1:VCC"]["net_id"] == pins["VCC"]["net_id"]


def test_module_unpowered_names_missing_sides() -> None:
    only_vcc = analyze_project(
        make_project(
            modules=[module_entry("cc1101-1", "cc1101")],
            wires=[wire("w1", "uno-1:3V3", "cc1101-1:VCC")],
        )
    )
    warnings = [w for w in only_vcc["warnings"] if w["code"] == "module_unpowered"]
    assert len(warnings) == 1
    assert "ground" in warnings[0]["message"]
    assert "no supply" not in warnings[0]["message"]
    assert only_vcc["modules"][0]["powered"] is False

    only_gnd = analyze_project(
        make_project(
            modules=[module_entry("cc1101-1", "cc1101")],
            wires=[wire("w1", "uno-1:GND1", "cc1101-1:GND")],
        )
    )
    warnings = [w for w in only_gnd["warnings"] if w["code"] == "module_unpowered"]
    assert len(warnings) == 1
    assert "supply" in warnings[0]["message"]
    assert "no ground" not in warnings[0]["message"]


def test_module_overvoltage_on_5v_supply() -> None:
    project = make_project(
        modules=[module_entry("cc1101-1", "cc1101")],
        wires=[
            wire("w1", "uno-1:5V", "cc1101-1:VCC"),
            wire("w2", "uno-1:GND1", "cc1101-1:GND"),
        ],
        power=True,
    )
    result = analyze_project(project)
    warnings = [w for w in result["warnings"] if w["code"] == "module_overvoltage"]
    assert len(warnings) == 1
    assert warnings[0]["severity"] == "error"
    assert "cc1101-1" in warnings[0]["message"]
    assert "5 V" in warnings[0]["message"]
    assert "regulator" in warnings[0]["suggestion"]
    assert result["status"] == "error"


def test_module_undervoltage_on_rdm6300_from_3v3() -> None:
    rdm_vcc = pins_with_use("rdm6300", "supply")[0]
    rdm_gnd = pins_with_use("rdm6300", "gnd")[0]
    low = analyze_project(
        make_project(
            modules=[module_entry("rdm6300-1", "rdm6300")],
            wires=[
                wire("w1", "uno-1:3V3", f"rdm6300-1:{rdm_vcc}"),
                wire("w2", "uno-1:GND1", f"rdm6300-1:{rdm_gnd}"),
            ],
            power=True,
        )
    )
    warnings = [w for w in low["warnings"] if w["code"] == "module_undervoltage"]
    assert len(warnings) == 1
    assert warnings[0]["severity"] == "warning"
    assert "rdm6300-1" in warnings[0]["message"]
    assert low["modules"][0]["powered"] is True

    good = analyze_project(
        make_project(
            modules=[module_entry("rdm6300-1", "rdm6300")],
            wires=[
                wire("w1", "uno-1:5V", f"rdm6300-1:{rdm_vcc}"),
                wire("w2", "uno-1:GND1", f"rdm6300-1:{rdm_gnd}"),
            ],
            power=True,
        )
    )
    assert not [c for c in codes_of(good) if c.startswith("module_")]
    assert good["modules"][0]["supply_v"] == pytest.approx(5.0, abs=0.1)


def test_module_reversed_when_ground_is_on_a_positive_rail() -> None:
    project = make_project(
        modules=[module_entry("cc1101-1", "cc1101")],
        wires=[
            wire("w1", "uno-1:5V", "cc1101-1:GND"),
            wire("w2", "uno-1:GND1", "cc1101-1:VCC"),
        ],
        power=True,
    )
    result = analyze_project(project)
    warnings = [w for w in result["warnings"] if w["code"] == "module_reversed"]
    assert len(warnings) == 1
    assert warnings[0]["severity"] == "error"
    assert "cc1101-1" in warnings[0]["message"]
    assert "Swap" in warnings[0]["suggestion"]


def test_module_logic_overvoltage_lists_offending_pins_once() -> None:
    project = make_project(
        modules=[module_entry("cc1101-1", "cc1101")],
        wires=[
            wire("w1", "uno-1:3V3", "cc1101-1:VCC"),
            wire("w2", "uno-1:GND1", "cc1101-1:GND"),
            wire("w3", "uno-1:D13", "cc1101-1:CSN"),
            wire("w4", "uno-1:D12", "cc1101-1:SCK"),
        ],
        power=True,
        outputs={"D13": "high", "D12": "high"},
    )
    result = analyze_project(project)
    warnings = [
        w for w in result["warnings"] if w["code"] == "module_logic_overvoltage"
    ]
    assert len(warnings) == 1
    warning = warnings[0]
    assert warning["severity"] == "warning"
    assert "cc1101-1" in warning["message"]
    assert "CSN" in warning["message"]
    assert "SCK" in warning["message"]
    assert set(warning["anchors"]) == {"cc1101-1:CSN", "cc1101-1:SCK"}
    assert "level shifter" in warning["suggestion"]

    rdm_vcc = pins_with_use("rdm6300", "supply")[0]
    rdm_gnd = pins_with_use("rdm6300", "gnd")[0]
    rdm_input = pins_with_use("rdm6300", "input", "bidirectional")[0]
    tolerant = analyze_project(
        make_project(
            modules=[module_entry("rdm6300-1", "rdm6300")],
            wires=[
                wire("w1", "uno-1:5V", f"rdm6300-1:{rdm_vcc}"),
                wire("w2", "uno-1:GND1", f"rdm6300-1:{rdm_gnd}"),
                wire("w3", "uno-1:D13", f"rdm6300-1:{rdm_input}"),
            ],
            power=True,
            outputs={"D13": "high"},
        )
    )
    assert "module_logic_overvoltage" not in codes_of(tolerant)

    second = next(
        template_id
        for template_id in ("rc522", "bmp280", "cc1101")
        if template_id in MODULES
        and not MODULES[template_id]["inputs_5v_tolerant"]
        and MODULES[template_id]["supply"]["min_v"] <= 3.3
        <= MODULES[template_id]["supply"]["max_v"]
    )
    second_vcc = pins_with_use(second, "supply")[0]
    second_gnd = pins_with_use(second, "gnd")[0]
    second_signal = pins_with_use(second, "input", "bidirectional")[0]
    other = analyze_project(
        make_project(
            modules=[module_entry(f"{second}-1", second)],
            wires=[
                wire("w1", "uno-1:3V3", f"{second}-1:{second_vcc}"),
                wire("w2", "uno-1:GND1", f"{second}-1:{second_gnd}"),
                wire("w3", "uno-1:D13", f"{second}-1:{second_signal}"),
            ],
            power=True,
            outputs={"D13": "high"},
        )
    )
    other_warnings = [
        w for w in other["warnings"] if w["code"] == "module_logic_overvoltage"
    ]
    assert len(other_warnings) == 1
    assert second_signal in other_warnings[0]["message"]


def test_module_voltage_checks_are_off_when_bench_power_is_off() -> None:
    project = make_project(
        modules=[module_entry("cc1101-1", "cc1101")],
        wires=[
            wire("w1", "uno-1:5V", "cc1101-1:VCC"),
            wire("w2", "uno-1:GND1", "cc1101-1:GND"),
            wire("w3", "uno-1:D13", "cc1101-1:CSN"),
        ],
        power=False,
    )
    result = analyze_project(project)
    forbidden = {
        "module_overvoltage",
        "module_undervoltage",
        "module_reversed",
        "module_logic_overvoltage",
    }
    assert not (forbidden & set(codes_of(result)))


def test_module_supply_pins_share_internal_node_and_flag_collision() -> None:
    vcc_pins = pins_with_use("pn532", "supply")
    gnd_pins = pins_with_use("pn532", "gnd")
    assert len(vcc_pins) >= 2 and len(gnd_pins) >= 2
    same = analyze_project(
        make_project(
            modules=[module_entry("pn532-1", "pn532")],
            wires=[
                wire("w1", "uno-1:3V3", f"pn532-1:{vcc_pins[0]}"),
                wire("w2", "uno-1:3V3", f"pn532-1:{vcc_pins[1]}"),
                wire("w3", "uno-1:GND1", f"pn532-1:{gnd_pins[0]}"),
                wire("w4", "uno-1:GND1", f"pn532-1:{gnd_pins[1]}"),
            ],
            power=True,
        )
    )
    pins = {pin["pin"]: pin for pin in same["modules"][0]["pins"]}
    assert pins[vcc_pins[0]]["net_id"] == pins[vcc_pins[1]]["net_id"]
    assert pins[gnd_pins[0]]["net_id"] == pins[gnd_pins[1]]["net_id"]
    assert same["modules"][0]["powered"] is True

    collision = analyze_project(
        make_project(
            modules=[module_entry("pn532-1", "pn532")],
            wires=[
                wire("w1", "uno-1:3V3", f"pn532-1:{vcc_pins[0]}"),
                wire("w2", "uno-1:5V", f"pn532-1:{vcc_pins[1]}"),
                wire("w3", "uno-1:GND1", f"pn532-1:{gnd_pins[0]}"),
            ],
            power=True,
        )
    )
    assert "supply_collision" in codes_of(collision)


def test_module_net_labels_and_probe_source_include_module_pins() -> None:
    project = make_project(
        modules=[module_entry("cc1101-1", "cc1101")],
        wires=[wire("w1", "cc1101-1:GDO0", "cc1101-1:GDO2")],
    )
    result = analyze_project(project)
    net = next(
        net for net in result["nets"] if "cc1101-1:GDO0" in net["anchors"]
    )
    assert "CC1101 GDO0" in net["label"]
    assert "CC1101 GDO2" in net["label"]
    probes = {probe["anchor"]: probe for probe in result["probes"]}
    assert "cc1101-1:GDO0" in probes
    assert "CC1101 GDO0" in probes["cc1101-1:GDO0"]["source"]
    assert probes["cc1101-1:GDO0"]["net_label"] == net["label"]


def test_build_steps_module_placement_and_wire_labels() -> None:
    short = MODULES["cc1101"]["short_name"]
    project = make_project(
        modules=[module_entry("cc1101-1", "cc1101")],
        wires=[
            wire("w1", "cc1101-1:VCC", "TR1"),
            wire("w2", "cc1101-1:GND", "uno-1:GND1"),
        ],
    )
    project["id"] = "steps-test"
    steps = build_steps(project)["steps"]
    assert [step["kind"] for step in steps] == ["module", "wire", "wire"]
    placement = steps[0]
    assert placement["kind"] == "module"
    assert placement["module_id"] == "cc1101-1"
    assert placement["ref"] == short
    assert placement["anchors"] == []
    assert placement["title"] == (
        f"Place module {short} beside the breadboard."
    )

    first_wire = steps[1]
    assert first_wire["from"] == {
        "anchor": "cc1101-1:VCC",
        "label": f"{short} VCC",
    }
    assert first_wire["to"]["anchor"] == "TR1"
    assert "top red rail (+) hole 1" in first_wire["to"]["label"]
    assert first_wire["title"].startswith(f"Wire {short} VCC to ")

    markdown = build_steps_markdown(project)
    assert f"Place module {short} beside the breadboard." in markdown
    assert f"{short} VCC" in markdown


def test_instruments_probe_module_pin_matches_its_net() -> None:
    project = make_project(
        modules=[module_entry("cc1101-1", "cc1101")],
        wires=[
            wire("w1", "uno-1:3V3", "cc1101-1:VCC"),
            wire("w2", "uno-1:GND1", "cc1101-1:GND"),
        ],
        power=True,
    )
    pin_reading = measure(
        project, "voltage", from_anchor="cc1101-1:VCC", to_anchor="uno-1:GND1"
    )
    board_reading = measure(
        project, "voltage", from_anchor="uno-1:3V3", to_anchor="uno-1:GND1"
    )
    assert pin_reading["valid"] is True
    assert pin_reading["value"] == pytest.approx(board_reading["value"], abs=1e-6)
    assert pin_reading["value"] == pytest.approx(3.3, abs=0.05)
    assert pin_reading["from"]["net_id"] == board_reading["from"]["net_id"]
    assert pin_reading["from"]["label"] == "VCC"

    across = measure(
        project, "voltage", from_anchor="cc1101-1:VCC", to_anchor="cc1101-1:GND"
    )
    assert across["value"] == pytest.approx(3.3, abs=0.05)

    unwired = measure(
        project, "voltage", from_anchor="cc1101-1:CSN", to_anchor="uno-1:GND1"
    )
    assert unwired["valid"] is False
    assert "not in the circuit" in unwired["reason"]

    assert valid_anchor_syntax("cc1101-1:VCC")
    assert valid_anchor_syntax("cc1101-1:CSN+")
    with pytest.raises(MeasureError):
        measure(
            project, "voltage", from_anchor="cc1101-1:BAD:PIN", to_anchor="uno-1:GND1"
        )


def test_bom_netlist_and_build_sheet_include_modules() -> None:
    project = make_project(
        modules=[module_entry("cc1101-1", "cc1101")],
        wires=[
            wire("w1", "uno-1:3V3", "cc1101-1:VCC"),
            wire("w2", "uno-1:GND1", "cc1101-1:GND"),
        ],
        power=True,
    )
    rows = build_bom_rows(project)
    module_rows = [row for row in rows if row["Kind"] == "Module"]
    assert len(module_rows) == 1
    assert module_rows[0]["Reference"] == "cc1101-1"
    assert module_rows[0]["Value"] == MODULES["cc1101"]["name"]
    assert "template cc1101" in module_rows[0]["Notes"]
    assert MODULES["cc1101"]["interface"] in module_rows[0]["Notes"]
    csv_text = render_bom_csv(project)
    assert "cc1101-1,Module," in csv_text

    netlist = build_netlist(project)
    assert len(netlist["modules"]) == 1
    module = netlist["modules"][0]
    assert module["id"] == "cc1101-1"
    assert module["template"] == "cc1101"
    assert set(module["pins"]) == {pin["name"] for pin in MODULES["cc1101"]["pins"]}
    assert module["pins"]["VCC"].startswith("n")
    assert module["pins"]["CSN"] is None
    vcc_net = next(
        net for net in netlist["nets"] if "cc1101-1:VCC" in net["anchors"]
    )
    assert "cc1101-1:VCC" in vcc_net["module_pins"]
    assert vcc_net["label"] == "3V3"

    sheet = render_build_sheet(project)
    assert "## Modules" in sheet
    assert f"- cc1101-1: {MODULES['cc1101']['name']}" in sheet
    assert "| cc1101-1 | Module |" in sheet


def test_mcp_lists_modules_and_reports_modules_in_projects(client: TestClient) -> None:
    created = client.post("/api/projects", json={"template": "blank"}).json()
    project = copy.deepcopy(created)
    project["modules"] = [module_entry("cc1101-1", "cc1101")]
    project["wires"] = [
        wire("w1", "uno-1:3V3", "cc1101-1:VCC"),
        wire("w2", "uno-1:GND1", "cc1101-1:GND"),
    ]
    saved = client.put(
        f"/api/projects/{created['id']}",
        json={"project": project, "expected_revision": created["revision"]},
    )
    assert saved.status_code == 200, saved.text

    def rpc(method: str, params: dict[str, Any] | None = None, msg_id: int = 1):
        message: dict[str, Any] = {"jsonrpc": "2.0", "id": msg_id, "method": method}
        if params is not None:
            message["params"] = params
        response = client.post("/mcp", json=message)
        assert response.status_code == 200, response.text
        return response.json()["result"]

    tools = rpc("tools/list")["tools"]
    names = [tool["name"] for tool in tools]
    assert "list_modules" in names
    module_tool = next(tool for tool in tools if tool["name"] == "list_modules")
    assert module_tool["inputSchema"]["type"] == "object"

    payload = json.loads(
        rpc("tools/call", {"name": "list_modules", "arguments": {}})["content"][0][
            "text"
        ]
    )
    by_id = {module["id"]: module for module in payload["modules"]}
    assert {"cc1101", "pn532", "rdm6300"} <= set(by_id)
    cc = by_id["cc1101"]
    assert cc["logic_v"] == MODULES["cc1101"]["logic_v"]
    assert cc["supply"] == MODULES["cc1101"]["supply"]
    assert cc["supply"]["min_v"] <= cc["supply"]["nominal_v"] <= cc["supply"]["max_v"]
    assert cc["width_mm"] == MODULES["cc1101"]["width_mm"]
    pins = {pin["name"]: pin for pin in cc["pins"]}
    assert pins[pins_with_use("cc1101", "supply")[0]]["use"] == "supply"
    assert pins[pins_with_use("cc1101", "gnd")[0]]["use"] == "gnd"
    assert pins[pins_with_use("cc1101", "input")[0]]["use"] == "input"
    assert cc["source"]
    assert cc["source_urls"]

    read_back = json.loads(
        rpc(
            "tools/call",
            {"name": "read_project", "arguments": {"project_id": created["id"]}},
        )["content"][0]["text"]
    )
    assert read_back["modules"] == project["modules"]
    assert read_back["breadboard"] == "600"

    checked = json.loads(
        rpc(
            "tools/call",
            {"name": "check_circuit", "arguments": {"project_id": created["id"]}},
        )["content"][0]["text"]
    )
    assert len(checked["modules"]) == 1
    assert checked["modules"][0]["module_id"] == "cc1101-1"
    assert checked["modules"][0]["powered"] is True


def test_api_modules_route_returns_catalog(client: TestClient) -> None:
    response = client.get("/api/modules")
    assert response.status_code == 200
    payload = response.json()
    assert set(payload) == {"modules"}
    by_id = {module["id"]: module for module in payload["modules"]}
    assert {"cc1101", "pn532", "rdm6300"} <= set(by_id)
    assert by_id["cc1101"]["pins"] == MODULES["cc1101"]["pins"]
    assert by_id["cc1101"]["pcb_color"].startswith("#")
    assert by_id["pn532"]["pins"] == MODULES["pn532"]["pins"]


def test_archive_roundtrip_preserves_modules_and_breadboard(client: TestClient) -> None:
    created = client.post(
        "/api/projects", json={"template": "blank", "breadboard": "400"}
    ).json()
    project = copy.deepcopy(created)
    project["modules"] = [module_entry("cc1101-1", "cc1101")]
    project["wires"] = [
        wire("w1", "uno-1:3V3", "cc1101-1:VCC"),
        wire("w2", "uno-1:GND1", "cc1101-1:GND"),
    ]
    saved = client.put(
        f"/api/projects/{created['id']}",
        json={"project": project, "expected_revision": created["revision"]},
    )
    assert saved.status_code == 200, saved.text
    exported = client.get(f"/api/projects/{created['id']}/archive.zip")
    assert exported.status_code == 200
    imported = client.post(
        "/api/projects/import",
        files={"file": ("project.zip", exported.content, "application/zip")},
    )
    assert imported.status_code == 201, imported.text
    imported_project = imported.json()
    assert imported_project["breadboard"] == "400"
    assert imported_project["modules"] == project["modules"]
    assert imported_project["wires"] == project["wires"]


def test_store_validation_rejects_non_finite_module_position(
    tmp_path: Path,
) -> None:
    store = ProjectStore(tmp_path)
    project = store.create_project(template="blank")
    project["modules"] = [
        {"id": "cc1101-1", "template": "cc1101", "position": [math.inf, 0, 0], "rotation": 0}
    ]
    with pytest.raises(ProjectValidationError):
        store.save_project(project["id"], project)
    assert catalog.get_module("cc1101") is MODULES["cc1101"]
    assert catalog.pin_names(MODULES["cc1101"])[0] == "GND"
