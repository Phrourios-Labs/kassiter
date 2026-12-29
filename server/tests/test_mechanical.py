from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from padstack_server import mechanical
from padstack_server.api_mechanical import router as mechanical_router
from padstack_server.api_projects import router as projects_router
from padstack_server.store import (
    ProjectConflict,
    ProjectStore,
    ProjectValidationError,
)

FIXED_TIME = "2026-12-29T12:00:00Z"
UNO_PROJECT: dict[str, Any] = {
    "boards": [{"id": "uno-1", "template": "arduino-uno-r3"}],
    "parts": [],
}
LED_PARTS = [
    {
        "id": "d1",
        "kind": "led",
        "name": "D1",
        "color": "red",
        "pins": {"anode": "e20", "cathode": "e22"},
    }
]


def _print_report(**overrides: Any) -> dict[str, Any]:
    report: dict[str, Any] = {
        "ok": True,
        "wall_min_mm": 2.4,
        "overhang_mm2": 0.0,
        "feature_mm": 2.4,
        "issues": [],
    }
    report.update(overrides)
    return report


def _package(
    project: dict[str, Any],
    options: dict[str, Any] | None = None,
    print_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return mechanical.build_casing_package(
        project,
        options,
        _print_report() if print_report is None else print_report,
        captured_at=FIXED_TIME,
    )


def _record(project: dict[str, Any]) -> dict[str, Any]:
    package = _package(project)
    return {
        "format": mechanical.CASING_FORMAT,
        "version": mechanical.CASING_VERSION,
        "imported_at": FIXED_TIME,
        "package": package,
        "review": mechanical.review_casing(project, package),
    }


def _check(review: dict[str, Any], check_id: str) -> dict[str, Any]:
    return next(check for check in review["checks"] if check["id"] == check_id)


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    return ProjectStore(tmp_path / "data")


@pytest.fixture
def client(store: ProjectStore) -> TestClient:
    app = FastAPI()
    app.state.store = store
    app.include_router(mechanical_router)
    app.include_router(projects_router)
    return TestClient(app)


def _make_project(
    store: ProjectStore, parts: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    project = store.create_project(name="Mech Test")
    if parts is not None:
        project["parts"] = copy.deepcopy(parts)
        project = store.save_project(project["id"], project)
    return project


# ---------------------------------------------------------------------------
# Board mechanics and enclosure generation


def test_derive_board_defaults_and_fingerprint() -> None:
    board = mechanical.derive_board(UNO_PROJECT)
    assert board["template"] == "arduino-uno-r3"
    assert board["width_mm"] == 68.58
    assert board["depth_mm"] == 53.34
    assert board["thickness_mm"] == 1.6
    assert len(board["mounting_holes"]) == 4
    assert {
        (hole["x_mm"], hole["y_mm"]) for hole in board["mounting_holes"]
    } == {(-19.05, -24.13), (31.75, -8.89), (-20.32, 24.13), (31.75, 19.05)}
    assert all(hole["diameter_mm"] == 3.2 for hole in board["mounting_holes"])
    ports = {port["purpose"]: port for port in board["ports"]}
    assert set(ports) == {"usb", "power"}
    assert all(port["face"] == "left" for port in board["ports"])
    assert ports["usb"]["y_mm"] < 0 < ports["power"]["y_mm"]
    assert board["part_allowance_mm"] == 12.0
    assert board["part_allowance_source"] == "default"
    assert len(board["fingerprint"]) == 64
    assert board["fingerprint"] == mechanical.board_fingerprint(board)
    assert mechanical.derive_board(copy.deepcopy(UNO_PROJECT)) == board


def test_derive_board_part_allowance_and_stable_fingerprint() -> None:
    base = mechanical.derive_board(UNO_PROJECT)
    with_led = mechanical.derive_board({"boards": UNO_PROJECT["boards"], "parts": LED_PARTS})
    assert with_led["part_allowance_source"] == "parts"
    assert with_led["part_allowance_mm"] == 11.0
    assert with_led["fingerprint"] == base["fingerprint"]

    with_unknown = mechanical.derive_board(
        {
            "boards": UNO_PROJECT["boards"],
            "parts": [{"id": "x1", "kind": "sensor"}],
        }
    )
    assert with_unknown["part_allowance_source"] == "default"
    assert with_unknown["part_allowance_mm"] == 12.0
    assert with_unknown["fingerprint"] == base["fingerprint"]


def test_build_enclosure_defaults_and_package_consistency() -> None:
    program = mechanical.build_enclosure(UNO_PROJECT)
    assert program["version"] == 1
    assert program["units"] == "mm"
    assert program["name"] == "Arduino Uno R3 enclosure"
    assert [component["id"] for component in program["components"]] == ["base", "lid"]
    assert "petg_black" in program["materials"]
    op_ids = [op["id"] for op in program["ops"]]
    assert len(op_ids) == len(set(op_ids))
    seen: set[str] = set()
    kinds: set[str] = set()
    for op in program["ops"]:
        kinds.add(op["op"])
        if "material" in op:
            assert op["material"] in program["materials"]
        refs = op.get("inputs", [op["input"]] if "input" in op else [])
        for ref in refs:
            assert ref in seen
        seen.add(op["id"])
    assert {"box", "cylinder", "boolean", "hole"} <= kinds
    final_ops = {op["id"]: op for op in program["ops"] if op["id"] in ("base", "lid")}
    assert final_ops["base"]["component"] == "base"
    assert final_ops["lid"]["component"] == "lid"
    hole_op = next(op for op in program["ops"] if op["op"] == "hole")
    assert hole_op["params"]["size"] == "M3"
    assert hole_op["params"]["fit"] == "close"
    assert len(hole_op["params"]["at"]) == 4

    package = _package(UNO_PROJECT, print_report=None)
    mechanical.validate_casing_package(package)
    enclosure = package["enclosure"]
    assert enclosure["outer"] == {"width_mm": 75.38, "depth_mm": 60.14, "height_mm": 26.4}
    assert enclosure["inner"] == {"width_mm": 70.58, "depth_mm": 55.34, "height_mm": 21.6}
    assert enclosure["wall_mm"] == 2.4
    assert enclosure["floor_mm"] == 2.4
    assert enclosure["lid_mm"] == 2.4
    assert len(enclosure["standoffs"]) == 4
    assert {
        (item["x_mm"], item["y_mm"]) for item in enclosure["standoffs"]
    } == {(-19.05, -24.13), (31.75, -8.89), (-20.32, 24.13), (31.75, 19.05)}
    assert all(item["height_mm"] == 6.0 for item in enclosure["standoffs"])
    assert all(item["outer_diameter_mm"] == 5.5 for item in enclosure["standoffs"])
    assert all(item["hole_diameter_mm"] == 3.2 for item in enclosure["standoffs"])
    openings = enclosure["openings"]
    assert [item["purpose"] for item in openings] == ["usb", "power"]
    assert all(item["face"] == "left" and item["shape"] == "rect" for item in openings)
    assert openings[0]["center_u_mm"] == 18.64
    # Both sockets overhang the board, so their slots run up to the tray rim.
    for item in openings:
        assert item["center_v_mm"] + item["height_mm"] / 2 == pytest.approx(24.0)
        assert item["center_v_mm"] - item["height_mm"] / 2 == pytest.approx(9.5)
    assert openings[0]["width_mm"] == 13.0
    assert openings[1]["center_u_mm"] == 49.12
    assert package["board"]["fingerprint"] == mechanical.derive_board(UNO_PROJECT)["fingerprint"]


def test_build_enclosure_custom_options_and_invalid_options() -> None:
    options = {
        "wall_mm": 3.0,
        "clearance_mm": 1.5,
        "floor_mm": 3.0,
        "lid_mm": 2.0,
        "standoff_height_mm": 8.0,
    }
    program = mechanical.build_enclosure(UNO_PROJECT, options)
    base_outer = next(op for op in program["ops"] if op["id"] == "base_outer")
    assert base_outer["params"]["size"] == [77.58, 26.6, 62.34]
    package = _package(UNO_PROJECT, options=options)
    enclosure = package["enclosure"]
    assert enclosure["outer"] == {"width_mm": 77.58, "depth_mm": 62.34, "height_mm": 28.6}
    assert enclosure["inner"] == {"width_mm": 71.58, "depth_mm": 56.34, "height_mm": 23.6}
    assert all(item["height_mm"] == 8.0 for item in enclosure["standoffs"])

    with pytest.raises(mechanical.MechanicalValidationError):
        mechanical.build_enclosure(UNO_PROJECT, {"wall_mm": 0.1})
    with pytest.raises(mechanical.MechanicalValidationError):
        mechanical.build_enclosure(UNO_PROJECT, {"unknown_mm": 2.0})
    with pytest.raises(mechanical.MechanicalValidationError):
        mechanical.build_enclosure(UNO_PROJECT, {"wall_mm": "2.4"})
    with pytest.raises(mechanical.MechanicalValidationError):
        mechanical.build_enclosure(UNO_PROJECT, {"wall_mm": float("nan")})


def test_generated_program_passes_real_replicator_tools() -> None:
    program = mechanical.build_enclosure(UNO_PROJECT)
    result = mechanical.check_program_with_replicator(program)
    if not result["available"]:
        pytest.skip(f"Replicator not available: {result['warning']}")
    assert result["warning"] is None
    assert result["check"] is not None
    assert result["check"]["ok"] is True
    assert result["check"]["blocking"] == 0
    assert result["check"]["issues"] == []
    assert result["print_report"] is not None
    assert result["print_report"]["ok"] is True
    assert result["print_report"]["issues"] == []
    assert result["print_report"]["wall_min_mm"] >= mechanical.MIN_WALL_MM
    assert result["print_report"]["feature_mm"] >= mechanical.MIN_FEATURE_MM
    assert result["ok"] is True
    package = _package(
        UNO_PROJECT, print_report=result["print_report"]
    )
    package_validation = mechanical.validate_casing_package(package)
    assert package_validation is package
    assert mechanical.review_casing(UNO_PROJECT, package)["status"] == "ok"


def test_replicator_helper_reports_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PADSTACK_REPLICATOR_HOME", str(tmp_path / "missing"))
    monkeypatch.delenv("PADSTACK_REPLICATOR_PYTHON", raising=False)
    result = mechanical.check_program_with_replicator(
        mechanical.build_enclosure(UNO_PROJECT)
    )
    assert result["available"] is False
    assert result["ok"] is None
    assert isinstance(result["warning"], str) and result["warning"]
    assert result["check"] is None
    assert result["print_report"] is None

    monkeypatch.setenv("PADSTACK_REPLICATOR_HOME", str(tmp_path))
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "check.py").write_text("")
    (tmp_path / "tools" / "printcheck.py").write_text("")
    monkeypatch.setenv("PADSTACK_REPLICATOR_PYTHON", str(tmp_path / "no-python"))
    result = mechanical.check_program_with_replicator(
        mechanical.build_enclosure(UNO_PROJECT)
    )
    assert result["available"] is False
    assert "PADSTACK_REPLICATOR_PYTHON" in result["warning"]


# ---------------------------------------------------------------------------
# Casing package validation


def test_validate_casing_package_accepts_valid_package() -> None:
    package = _package(UNO_PROJECT)
    assert mechanical.validate_casing_package(package) is package
    without_report = copy.deepcopy(package)
    without_report.pop("print_report")
    assert mechanical.validate_casing_package(without_report) is without_report


def test_validate_casing_package_rejects_bad_shape() -> None:
    package = _package(UNO_PROJECT)
    mutations = [
        lambda p: p.pop("board"),
        lambda p: p.update(format="other"),
        lambda p: p.update(units="in"),
        lambda p: p.update(captured_at="yesterday"),
        lambda p: p.update(unknown_field=1),
        lambda p: p["source"].pop("tool"),
        lambda p: p["board"].update(fingerprint="abc"),
        lambda p: p.pop("enclosure"),
        lambda p: p["enclosure"]["standoffs"][0].pop("hole_diameter_mm"),
        lambda p: p["enclosure"]["openings"][0].update(shape="circle"),
        lambda p: p["enclosure"]["openings"][0].update(diameter_mm=12),
        lambda p: p["enclosure"]["openings"][0].update(purpose="speaker"),
        lambda p: p["print_report"].update(
            issues=[{"severity": "fatal", "kind": "print", "subject": "", "message": "x"}]
        ),
        lambda p: p["print_report"].update(parts=[{"id": "base", "path": "/etc/passwd"}]),
    ]
    for mutation in mutations:
        candidate = copy.deepcopy(package)
        mutation(candidate)
        with pytest.raises(mechanical.CasingValidationError):
            mechanical.validate_casing_package(candidate)
    for bad in ([], "package", None, 5):
        with pytest.raises(mechanical.CasingValidationError):
            mechanical.validate_casing_package(bad)


def test_validate_casing_package_rejects_bad_numbers_and_bounds() -> None:
    package = _package(UNO_PROJECT)
    mutations = [
        lambda p: p["board"].update(width_mm=0),
        lambda p: p["board"].update(width_mm=-5),
        lambda p: p["board"].update(width_mm="68.5"),
        lambda p: p["board"].update(width_mm=True),
        lambda p: p["board"].update(depth_mm=float("nan")),
        lambda p: p["board"].update(thickness_mm=float("inf")),
        lambda p: p["board"].update(width_mm=5000),
        lambda p: p["board"]["mounting_holes"][0].update(x_mm=2000),
        lambda p: p["board"]["mounting_holes"][0].update(diameter_mm=0),
        lambda p: p["enclosure"].update(wall_mm=0),
        lambda p: p["enclosure"].update(floor_mm=1000),
        lambda p: p["enclosure"]["outer"].update(height_mm=-1),
        lambda p: p["enclosure"]["openings"][0].update(width_mm=0),
        lambda p: p["enclosure"]["openings"][0].update(height_mm=5000),
        lambda p: p["enclosure"]["standoffs"][0].update(outer_diameter_mm=0),
        lambda p: p["print_report"].update(wall_min_mm=-1),
        lambda p: p["print_report"].update(overhang_mm2=-1),
        lambda p: p["print_report"].update(parts=[{"id": "base", "overhang_fraction": 1.5}]),
        lambda p: p["print_report"].update(parts=[{"id": "base", "wall_samples": -1}]),
        lambda p: p["print_report"].update(
            issues=[{"severity": "warn", "kind": "print", "subject": "", "message": "x"}] * 101
        ),
        lambda p: p["enclosure"]["standoffs"][1].update(
            id=p["enclosure"]["standoffs"][0]["id"]
        ),
        lambda p: p["board"].update(
            mounting_holes=[
                dict(p["board"]["mounting_holes"][0], id=f"h{index}") for index in range(17)
            ]
        ),
        lambda p: p["enclosure"].update(
            openings=[
                dict(p["enclosure"]["openings"][0], id=f"o{index}") for index in range(65)
            ]
        ),
        lambda p: p.update(notes="n" * (mechanical.MAX_NOTES + 1)),
    ]
    for mutation in mutations:
        candidate = copy.deepcopy(package)
        mutation(candidate)
        with pytest.raises(mechanical.CasingValidationError):
            mechanical.validate_casing_package(candidate)


def test_validate_casing_package_rejects_wrong_version_and_unknown_face() -> None:
    package = _package(UNO_PROJECT)
    wrong_version = copy.deepcopy(package)
    wrong_version["version"] = 2
    with pytest.raises(mechanical.CasingValidationError, match="version"):
        mechanical.validate_casing_package(wrong_version)

    wrong_face = copy.deepcopy(package)
    wrong_face["enclosure"]["openings"][0]["face"] = "top-side"
    with pytest.raises(mechanical.CasingValidationError, match="face"):
        mechanical.validate_casing_package(wrong_face)


def test_parse_casing_package_rejects_oversized_and_malformed() -> None:
    oversized = b"{" + b" " * mechanical.MAX_CASING_BYTES + b"}"
    with pytest.raises(mechanical.CasingTooLarge):
        mechanical.parse_casing_package_bytes(oversized)
    with pytest.raises(mechanical.CasingJsonError):
        mechanical.parse_casing_package_bytes(b"{oops")
    with pytest.raises(mechanical.CasingJsonError):
        mechanical.parse_casing_package_bytes(b"")
    with pytest.raises(mechanical.CasingJsonError):
        mechanical.parse_casing_package_bytes(b"\xff\xfe")
    assert mechanical.parse_casing_package_bytes(b'{"a": 1}') == {"a": 1}


# ---------------------------------------------------------------------------
# Fit review


def test_review_good_case() -> None:
    package = _package(UNO_PROJECT)
    review = mechanical.review_casing(UNO_PROJECT, package)
    assert review["status"] == "ok"
    assert review["summary"] == {"ok": 11, "warn": 0, "error": 0, "total": 11}
    assert [check["id"] for check in review["checks"]] == [
        "cavity_fit",
        "interior_height",
        "standoff_positions",
        "standoff_dimensions",
        "opening_usb",
        "opening_power",
        "drop_in",
        "opening_targets",
        "fingerprint",
        "board_match",
        "print_report",
    ]
    for check in review["checks"]:
        assert set(check) == {
            "id",
            "severity",
            "title",
            "message",
            "suggestion",
            "subject",
        }
        assert check["severity"] == "ok"
    assert any("cannot replace a test print" in note for note in review["notes"])
    assert mechanical.review_casing(UNO_PROJECT, package) == review
    mechanical.validate_review(review)


def test_review_cavity_failures_and_clearance_warning() -> None:
    package = _package(UNO_PROJECT)
    too_small = copy.deepcopy(package)
    too_small["enclosure"]["inner"]["width_mm"] = 65.0
    review = mechanical.review_casing(UNO_PROJECT, too_small)
    assert review["status"] == "error"
    check = _check(review, "cavity_fit")
    assert check["severity"] == "error"
    assert "clearance" in check["message"]

    tight = copy.deepcopy(package)
    tight["enclosure"]["inner"]["width_mm"] = 68.58 + 2 * 0.5
    review = mechanical.review_casing(UNO_PROJECT, tight)
    assert review["status"] == "warn"
    assert _check(review, "cavity_fit")["severity"] == "warn"


def test_review_flags_closed_window_around_overhanging_socket() -> None:
    package = _package(UNO_PROJECT)
    closed = copy.deepcopy(package)
    usb = closed["enclosure"]["openings"][0]
    usb.update(center_v_mm=15.5, height_mm=12.0)
    review = mechanical.review_casing(UNO_PROJECT, closed)
    assert _check(review, "opening_usb")["severity"] == "ok"
    drop_in = _check(review, "drop_in")
    assert drop_in["severity"] == "warn"
    assert "USB-B (6.35 mm)" in drop_in["message"]
    assert "DC" not in drop_in["message"]


def test_review_rejects_slot_that_starts_above_the_socket() -> None:
    package = copy.deepcopy(_package(UNO_PROJECT))
    usb = package["enclosure"]["openings"][0]
    usb.update(center_v_mm=18.0, height_mm=12.0)
    review = mechanical.review_casing(UNO_PROJECT, package)
    assert _check(review, "opening_usb")["severity"] == "error"


def test_open_slots_are_cut_past_the_rim() -> None:
    program = mechanical.build_enclosure(UNO_PROJECT)
    cutters = [op for op in program["ops"] if op["id"].startswith("cutout_")]
    assert len(cutters) == 2
    for op in cutters:
        assert op["params"]["translate"][1] + op["params"]["size"][1] / 2 > 24.5


def test_review_interior_height_failure() -> None:
    package = _package(UNO_PROJECT)
    low = copy.deepcopy(package)
    low["enclosure"]["inner"]["height_mm"] = 10.0
    review = mechanical.review_casing(UNO_PROJECT, low)
    assert review["status"] == "error"
    check = _check(review, "interior_height")
    assert check["severity"] == "error"
    assert "needs at least" in check["message"]


def test_review_standoff_failures() -> None:
    package = _package(UNO_PROJECT)
    misaligned = copy.deepcopy(package)
    misaligned["enclosure"]["standoffs"][0]["x_mm"] += 1.0
    review = mechanical.review_casing(UNO_PROJECT, misaligned)
    assert review["status"] == "error"
    assert _check(review, "standoff_positions")["severity"] == "error"

    missing = copy.deepcopy(package)
    missing["enclosure"]["standoffs"].pop()
    review = mechanical.review_casing(UNO_PROJECT, missing)
    assert _check(review, "standoff_positions")["severity"] == "error"
    assert "standoffs" in _check(review, "standoff_positions")["message"]

    small_hole = copy.deepcopy(package)
    small_hole["enclosure"]["standoffs"][0]["hole_diameter_mm"] = 2.5
    review = mechanical.review_casing(UNO_PROJECT, small_hole)
    assert _check(review, "standoff_dimensions")["severity"] == "error"

    thin_outer = copy.deepcopy(package)
    thin_outer["enclosure"]["standoffs"][0]["outer_diameter_mm"] = 4.0
    review = mechanical.review_casing(UNO_PROJECT, thin_outer)
    assert _check(review, "standoff_dimensions")["severity"] == "error"


def test_review_opening_failures() -> None:
    package = _package(UNO_PROJECT)

    missing = copy.deepcopy(package)
    missing["enclosure"]["openings"] = [
        opening
        for opening in missing["enclosure"]["openings"]
        if opening["purpose"] != "usb"
    ]
    review = mechanical.review_casing(UNO_PROJECT, missing)
    assert review["status"] == "error"
    usb = _check(review, "opening_usb")
    assert usb["severity"] == "error"
    assert "USB-B" in usb["message"]

    misaligned = copy.deepcopy(package)
    misaligned["enclosure"]["openings"][0]["center_u_mm"] += 2.0
    review = mechanical.review_casing(UNO_PROJECT, misaligned)
    assert _check(review, "opening_usb")["severity"] == "error"
    assert "mm from the modeled" in _check(review, "opening_usb")["message"]

    too_small = copy.deepcopy(package)
    too_small["enclosure"]["openings"][0]["width_mm"] = 5.0
    review = mechanical.review_casing(UNO_PROJECT, too_small)
    assert _check(review, "opening_usb")["severity"] == "error"
    assert "smaller" in _check(review, "opening_usb")["message"]

    wrong_face = copy.deepcopy(package)
    wrong_face["enclosure"]["openings"][0]["face"] = "right"
    review = mechanical.review_casing(UNO_PROJECT, wrong_face)
    assert _check(review, "opening_usb")["severity"] == "error"
    assert "right face" in _check(review, "opening_usb")["message"]

    stray = copy.deepcopy(package)
    stray["enclosure"]["openings"].append(
        {
            "id": "opening-extra",
            "label": "Extra USB",
            "face": "left",
            "shape": "rect",
            "center_u_mm": 5.0,
            "center_v_mm": 5.0,
            "width_mm": 13.0,
            "height_mm": 12.0,
            "purpose": "usb",
        }
    )
    review = mechanical.review_casing(UNO_PROJECT, stray)
    assert _check(review, "opening_targets")["severity"] == "error"
    assert "opening-extra" in _check(review, "opening_targets")["message"]

    vent = copy.deepcopy(package)
    vent["enclosure"]["openings"].append(
        {
            "id": "opening-vent",
            "label": "Vent",
            "face": "right",
            "shape": "rect",
            "center_u_mm": 30.0,
            "center_v_mm": 12.0,
            "width_mm": 20.0,
            "height_mm": 4.0,
            "purpose": "vent",
        }
    )
    mechanical.validate_casing_package(vent)
    review = mechanical.review_casing(UNO_PROJECT, vent)
    assert _check(review, "opening_targets")["severity"] == "ok"
    assert review["status"] == "ok"


def test_review_fingerprint_and_board_mismatch() -> None:
    package = _package(UNO_PROJECT)
    wrong = copy.deepcopy(package)
    wrong["board"]["fingerprint"] = "0" * 64
    review = mechanical.review_casing(UNO_PROJECT, wrong)
    assert review["status"] == "error"
    assert _check(review, "fingerprint")["severity"] == "error"
    assert _check(review, "board_match")["severity"] == "ok"

    changed_board = copy.deepcopy(package)
    changed_board["board"]["width_mm"] += 5.0
    review = mechanical.review_casing(UNO_PROJECT, changed_board)
    assert _check(review, "board_match")["severity"] == "error"
    assert _check(review, "fingerprint")["severity"] == "ok"


def test_review_print_report_failures_and_warnings() -> None:
    package = _package(UNO_PROJECT)

    missing = copy.deepcopy(package)
    missing.pop("print_report")
    mechanical.validate_casing_package(missing)
    review = mechanical.review_casing(UNO_PROJECT, missing)
    assert review["status"] == "error"
    check = _check(review, "print_report")
    assert check["severity"] == "error"
    assert "no print report" in check["message"].lower()

    blocking = copy.deepcopy(package)
    blocking["print_report"] = _print_report(
        ok=False,
        issues=[
            {
                "severity": "error",
                "kind": "print",
                "subject": "base",
                "message": "base is not watertight",
            }
        ],
    )
    review = mechanical.review_casing(UNO_PROJECT, blocking)
    assert review["status"] == "error"
    assert _check(review, "print_report")["severity"] == "error"

    not_ok = copy.deepcopy(package)
    not_ok["print_report"]["ok"] = False
    review = mechanical.review_casing(UNO_PROJECT, not_ok)
    assert review["status"] == "error"
    assert _check(review, "print_report")["severity"] == "error"

    thin = copy.deepcopy(package)
    thin["print_report"]["wall_min_mm"] = 0.5
    review = mechanical.review_casing(UNO_PROJECT, thin)
    assert review["status"] == "warn"
    check = _check(review, "print_report")
    assert check["severity"] == "warn"
    assert "0.8 mm" in check["message"]

    small_feature = copy.deepcopy(package)
    small_feature["print_report"]["feature_mm"] = 0.5
    review = mechanical.review_casing(UNO_PROJECT, small_feature)
    assert review["status"] == "warn"
    assert _check(review, "print_report")["severity"] == "warn"

    overhang = copy.deepcopy(package)
    overhang["print_report"]["parts"] = [
        {
            "id": "base",
            "label": "Enclosure base",
            "overhang_mm2": 120.0,
            "overhang_fraction": 0.25,
            "wall_min_mm": 2.4,
            "feature_mm": 2.4,
        }
    ]
    review = mechanical.review_casing(UNO_PROJECT, overhang)
    assert review["status"] == "warn"
    check = _check(review, "print_report")
    assert check["severity"] == "warn"
    assert "overhang" in check["message"]

    warned = copy.deepcopy(package)
    warned["print_report"]["issues"] = [
        {
            "severity": "warn",
            "kind": "print",
            "subject": "lid",
            "message": "Lid has a thin tab",
        }
    ]
    review = mechanical.review_casing(UNO_PROJECT, warned)
    assert review["status"] == "warn"
    assert _check(review, "print_report")["severity"] == "warn"


# ---------------------------------------------------------------------------
# Store persistence


def test_store_mechanical_persistence_revision_and_conflict(store: ProjectStore) -> None:
    project = store.create_project(name="Store Mech")
    record = _record(project)
    updated = store.set_mechanical(project["id"], record, expected_revision=1)
    assert updated["revision"] == 2
    assert updated["mechanical"] == record
    assert store.get_project(project["id"])["mechanical"] == record
    on_disk = json.loads(
        (store.data_dir / "projects" / project["id"] / "project.json").read_text(
            encoding="utf-8"
        )
    )
    assert on_disk["mechanical"] == record

    with pytest.raises(ProjectConflict) as excinfo:
        store.set_mechanical(project["id"], record, expected_revision=1)
    assert excinfo.value.current["revision"] == 2
    with pytest.raises(ProjectValidationError):
        store.set_mechanical(project["id"], {"format": "bad"}, expected_revision=2)

    changed = copy.deepcopy(updated)
    changed["notes"] = ["kept"]
    saved = store.save_project(project["id"], changed, expected_revision=2)
    assert saved["revision"] == 3
    assert saved["mechanical"] == record
    assert saved["notes"] == ["kept"]

    bad = copy.deepcopy(saved)
    bad["mechanical"]["package"]["format"] = "bad"
    with pytest.raises(ProjectValidationError):
        store.save_project(project["id"], bad, expected_revision=3)


def test_store_old_projects_and_archives_keep_compatibility(store: ProjectStore) -> None:
    old = store.create_project(name="Old Project")
    assert "mechanical" not in old
    archive_bytes = store.export_archive(old["id"])
    imported_old = store.import_archive(archive_bytes)
    assert "mechanical" not in imported_old

    with_mech = store.create_project(name="Mech Project")
    record = _record(with_mech)
    store.set_mechanical(with_mech["id"], record, expected_revision=1)
    archive_bytes = store.export_archive(with_mech["id"])
    imported = store.import_archive(archive_bytes)
    assert imported["mechanical"] == record
    assert imported["id"] != with_mech["id"]
    assert imported["revision"] == 1


# ---------------------------------------------------------------------------
# HTTP API


def test_api_mechanical_summary_and_export(store: ProjectStore, client: TestClient) -> None:
    project = _make_project(store)
    project_id = project["id"]
    response = client.get(f"/api/projects/{project_id}/mechanical")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["project_id"] == project_id
    assert body["board"]["width_mm"] == 68.58
    assert body["board"]["fingerprint"] == mechanical.derive_board(project)["fingerprint"]
    assert body["options"]["wall_mm"] == 2.4
    assert body["enclosure"]["outer"] == {
        "width_mm": 75.38,
        "depth_mm": 60.14,
        "height_mm": 26.4,
    }
    assert body["casing"] is None

    response = client.get(f"/api/projects/{project_id}/mechanical/enclosure.replicator.json")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/json")
    assert response.headers["content-disposition"] == (
        f'attachment; filename="{project_id}-enclosure.replicator.json"'
    )
    program = response.json()
    assert program == mechanical.build_enclosure(project)
    assert "available" not in program and "check" not in program

    response = client.get(
        f"/api/projects/{project_id}/mechanical/enclosure.replicator.json",
        params={"wall_mm": 3.0},
    )
    assert response.status_code == 200, response.text
    custom = response.json()
    base_outer = next(op for op in custom["ops"] if op["id"] == "base_outer")
    assert base_outer["params"]["size"][0] == 76.58

    for params in (
        {"wall_mm": "abc"},
        {"wall_mm": "-1"},
        {"wall_mm": "0.5"},
        {"unknown_mm": "2"},
    ):
        response = client.get(
            f"/api/projects/{project_id}/mechanical/enclosure.replicator.json",
            params=params,
        )
        assert response.status_code == 400, params
        assert response.json()["error"] == "validation_error"

    assert client.get("/api/projects/missing-id/mechanical").status_code == 404
    assert (
        client.get("/api/projects/..%2F..%2Fetc/mechanical").status_code == 404
    )


def test_api_enclosure_check_route(
    store: ProjectStore, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _make_project(store)
    project_id = project["id"]
    monkeypatch.setattr(
        mechanical,
        "check_program_with_replicator",
        lambda program: {
            "available": False,
            "ok": None,
            "warning": "Replicator is not available for this test.",
            "check": None,
            "print_report": None,
        },
    )
    response = client.get(f"/api/projects/{project_id}/mechanical/enclosure/check")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["available"] is False
    assert body["ok"] is None
    assert "Replicator" in body["warning"]
    assert body["check"] is None
    assert body["print_report"] is None
    assert body["options"]["wall_mm"] == 2.4
    assert body["program"] == mechanical.build_enclosure(project)
    assert client.get("/api/projects/missing-id/mechanical/enclosure/check").status_code == 404


def test_api_import_multipart_persists_and_detects_conflict(
    store: ProjectStore, client: TestClient
) -> None:
    project = _make_project(store)
    project_id = project["id"]
    base_revision = project["revision"]
    package = _package(project)
    url = f"/api/projects/{project_id}/mechanical/import"
    payload = json.dumps(package).encode("utf-8")

    response = client.post(
        url,
        files={"file": ("casing.json", payload, "application/json")},
        data={"expected_revision": str(base_revision)},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["review"]["status"] == "ok"
    updated = body["project"]
    assert updated["revision"] == base_revision + 1
    record = updated["mechanical"]
    assert record["format"] == "padstack-casing"
    assert record["version"] == 1
    assert record["package"] == package
    assert record["review"] == body["review"]
    assert isinstance(record["imported_at"], str) and record["imported_at"]
    assert client.get(f"/api/projects/{project_id}").json()["mechanical"] == record
    summary = client.get(f"/api/projects/{project_id}/mechanical").json()
    assert summary["casing"] == record

    response = client.post(
        url,
        files={"file": ("casing.json", payload, "application/json")},
        data={"expected_revision": str(base_revision)},
    )
    assert response.status_code == 409, response.text
    conflict = response.json()
    assert conflict["error"] == "conflict"
    assert conflict["project"]["revision"] == base_revision + 1

    response = client.post(
        f"/api/projects/{project_id}/mechanical/review",
        json={"expected_revision": base_revision + 1},
    )
    assert response.status_code == 200, response.text
    reviewed = response.json()
    assert reviewed["review"]["status"] == "ok"
    assert reviewed["project"]["revision"] == base_revision + 1

    response = client.post(
        f"/api/projects/{project_id}/mechanical/review",
        json={"expected_revision": base_revision},
    )
    assert response.status_code == 409
    assert response.json()["error"] == "conflict"


def test_api_import_raw_json_and_validation_errors(
    store: ProjectStore, client: TestClient
) -> None:
    project = _make_project(store)
    project_id = project["id"]
    package = _package(project)
    url = f"/api/projects/{project_id}/mechanical/import"
    revision = project["revision"]

    response = client.post(
        url, json={"package": package, "expected_revision": revision}
    )
    assert response.status_code == 200, response.text
    revision = response.json()["project"]["revision"]

    response = client.post(f"{url}?expected_revision={revision}", json=package)
    assert response.status_code == 200, response.text
    revision = response.json()["project"]["revision"]

    response = client.post(url, json={"package": package})
    assert response.status_code == 400
    assert response.json()["error"] == "validation_error"

    response = client.post(
        url,
        files={
            "file": (
                "bad.json",
                json.dumps({**package, "version": 2}).encode("utf-8"),
                "application/json",
            )
        },
        data={"expected_revision": str(revision)},
    )
    assert response.status_code == 400
    assert response.json()["error"] == "validation_error"

    response = client.post(
        url,
        files={"file": ("bad.json", b"{oops", "application/json")},
        data={"expected_revision": str(revision)},
    )
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_json"

    response = client.post(
        f"{url}?expected_revision={revision}",
        content=b"{oops",
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_json"

    big = b'{"a":"' + b"x" * mechanical.MAX_CASING_BYTES + b'"}'
    response = client.post(
        url,
        files={"file": ("big.json", big, "application/json")},
        data={"expected_revision": str(revision)},
    )
    assert response.status_code == 413
    assert response.json()["error"] == "casing_too_large"

    response = client.post(
        f"{url}?expected_revision={revision}",
        content=big,
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413
    assert response.json()["error"] == "casing_too_large"

    response = client.post(
        "/api/projects/missing-id/mechanical/import",
        json={"package": package, "expected_revision": 1},
    )
    assert response.status_code == 404


def test_api_review_recomputes_after_project_change(
    store: ProjectStore, client: TestClient
) -> None:
    project = _make_project(store, parts=LED_PARTS)
    project_id = project["id"]
    options = {"top_clearance_mm": 1.0}
    package = _package(project, options=options)
    assert mechanical.review_casing(project, package)["status"] == "ok"
    url = f"/api/projects/{project_id}/mechanical/import"
    response = client.post(
        url,
        files={
            "file": (
                "casing.json",
                json.dumps(package).encode("utf-8"),
                "application/json",
            )
        },
        data={"expected_revision": str(project["revision"])},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["review"]["status"] == "ok"
    revision = body["project"]["revision"]

    fetched = client.get(f"/api/projects/{project_id}").json()
    changed = copy.deepcopy(fetched)
    changed["parts"].append({"id": "x1", "kind": "sensor", "name": "X1", "pins": {}})
    saved = client.put(
        f"/api/projects/{project_id}",
        json={"project": changed, "expected_revision": revision},
    )
    assert saved.status_code == 200, saved.text
    revision = saved.json()["revision"]

    response = client.post(
        f"/api/projects/{project_id}/mechanical/review",
        json={"expected_revision": revision},
    )
    assert response.status_code == 200, response.text
    reviewed = response.json()
    assert reviewed["review"]["status"] == "error"
    height_check = next(
        check
        for check in reviewed["review"]["checks"]
        if check["id"] == "interior_height"
    )
    assert height_check["severity"] == "error"
    assert reviewed["project"]["revision"] == revision + 1
    stored = client.get(f"/api/projects/{project_id}").json()["mechanical"]
    assert stored["review"]["status"] == "error"

    response = client.post(
        f"/api/projects/{project_id}/mechanical/review", json={}
    )
    assert response.status_code == 200
    response = client.post(
        f"/api/projects/{project_id}/mechanical/review",
        content=b"{oops",
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 400


def test_api_review_without_casing_returns_404(
    store: ProjectStore, client: TestClient
) -> None:
    project = _make_project(store)
    response = client.post(
        f"/api/projects/{project['id']}/mechanical/review", json={}
    )
    assert response.status_code == 404
    assert response.json()["error"] == "not_found"
