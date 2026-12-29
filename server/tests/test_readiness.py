from __future__ import annotations

import copy
import stat
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from padstack_server import mechanical
from padstack_server.api_projects import router as projects_router
from padstack_server.api_readiness import router as readiness_router
from padstack_server.config import Settings
from padstack_server.firmware_compile import (
    ARDUINO_CLI_ENV,
    CompileFailed,
    CompileTimeout,
    ToolchainUnavailable,
)
from padstack_server.readiness import NOTES, assess_project
from padstack_server.store import ProjectStore

FIXED_TIME = "2026-12-29T12:00:00Z"
FAKE_HEX = ":040000000C94340028\n:00000001FF\n"
CHECK_IDS = ["circuit", "firmware", "bench", "casing", "print", "hardware", "exports"]

FAKE_CLI = """#!/bin/sh
cmd="$1"
shift || true
case "$cmd" in
  version)
    echo "arduino-cli Version: 1.6.1-fake"
    exit 0
    ;;
  core)
    if [ "$1" = "list" ]; then
      echo "ID          Installed Latest Name"
      echo "arduino:avr 1.8.8     1.8.8  Arduino AVR Boards"
      exit 0
    fi
    exit 1
    ;;
  compile)
    out=""
    sketch=""
    while [ "$#" -gt 0 ]; do
      case "$1" in
        --output-dir) out="$2"; shift 2 ;;
        --fqbn|--warnings|--build-path) shift 2 ;;
        --no-color) shift ;;
        *) sketch="$1"; shift ;;
      esac
    done
    base=$(basename "$sketch")
    printf ':040000000C94340028\\n:00000001FF\\n' > "$out/$base.ino.hex"
    echo "Sketch uses 924 bytes (2%) of program storage space. Maximum is 32256 bytes."
    echo "Global variables use 9 bytes (0%) of dynamic memory."
    exit 0
    ;;
esac
exit 1
"""


def _blink_parts() -> list[dict[str, Any]]:
    return [
        {
            "id": "r1",
            "kind": "resistor",
            "name": "R1",
            "value": 220,
            "pins": {"a": "e14", "b": "e18"},
        },
        {
            "id": "d1",
            "kind": "led",
            "name": "D1",
            "color": "red",
            "pins": {"anode": "e20", "cathode": "e22"},
        },
    ]


def _blink_wires() -> list[dict[str, str]]:
    return [
        {"id": "w1", "from": "uno-1:D13", "to": "e14", "color": "amber"},
        {"id": "w2", "from": "e18", "to": "e20", "color": "amber"},
        {"id": "w3", "from": "e22", "to": "uno-1:GND1", "color": "black"},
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


_DEFAULT = object()


def _casing_record(
    project: dict[str, Any],
    print_report: Any = _DEFAULT,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    report = _print_report() if print_report is _DEFAULT else print_report
    package = mechanical.build_casing_package(
        project, options, report, captured_at=FIXED_TIME
    )
    return {
        "format": mechanical.CASING_FORMAT,
        "version": mechanical.CASING_VERSION,
        "imported_at": FIXED_TIME,
        "package": package,
        "review": mechanical.review_casing(project, package),
    }


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    return ProjectStore(tmp_path / "data")


@pytest.fixture
def client(store: ProjectStore, tmp_path: Path) -> TestClient:
    app = FastAPI()
    app.state.store = store
    app.state.settings = Settings(
        data_dir=tmp_path / "data", web_dist=tmp_path / "missing-web"
    )
    app.include_router(readiness_router)
    app.include_router(projects_router)
    return TestClient(app)


def _make_project(
    store: ProjectStore,
    *,
    template: str = "blink-uno",
    parts: Any = _DEFAULT,
    wires: Any = _DEFAULT,
    power: bool = True,
    casing: bool = True,
    print_report: Any = _DEFAULT,
) -> dict[str, Any]:
    project = store.create_project(name="Readiness Test", template=template)
    changed = copy.deepcopy(project)
    if parts is _DEFAULT:
        changed["parts"] = _blink_parts()
    elif parts is not None:
        changed["parts"] = copy.deepcopy(parts)
    if wires is _DEFAULT:
        changed["wires"] = _blink_wires()
    elif wires is not None:
        changed["wires"] = copy.deepcopy(wires)
    if template == "blank":
        changed["bench"] = {"power": False, "outputs": {}}
    else:
        changed["bench"] = {"power": power, "outputs": {"D13": "high"}}
    project = store.save_project(project["id"], changed)
    if casing:
        record = _casing_record(project, print_report)
        project = store.set_mechanical(project["id"], record)
    return project


def _ok_compile(project: dict[str, Any]) -> dict[str, Any]:
    return {
        "ok": True,
        "hex": FAKE_HEX,
        "bytes": 924,
        "compiler": "arduino-cli 1.6.1",
        "warnings": [],
        "output": "",
    }


def _check(report: dict[str, Any], check_id: str) -> dict[str, Any]:
    return next(item for item in report["checks"] if item["id"] == check_id)


def _install_fake_cli(tmp_path: Path) -> Path:
    path = tmp_path / "fake-arduino-cli"
    path.write_text(FAKE_CLI, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


# ---------------------------------------------------------------------------
# Direct assessment


def test_healthy_project_is_ready_and_assessment_is_read_only(
    store: ProjectStore,
) -> None:
    project = _make_project(store)
    before = copy.deepcopy(project)
    report = assess_project(project, compile_fn=_ok_compile)

    assert project == before
    assert report["project_id"] == project["id"]
    assert report["project_name"] == "Readiness Test"
    assert report["revision"] == project["revision"]
    assert report["generated_at"].endswith("Z")
    assert report["status"] == "ok"
    assert report["counts"] == {"ok": 5, "warn": 0, "error": 0, "info": 2}
    assert [item["id"] for item in report["checks"]] == CHECK_IDS
    assert report["notes"] == NOTES
    assert report["notes"] == [
        "Model checks cannot replace a live firmware simulation, a hardware probe or a test print."
    ]

    circuit = _check(report, "circuit")
    assert circuit["severity"] == "ok"
    assert "D1 lit" in circuit["message"]
    assert "R1" in circuit["message"]

    firmware = _check(report, "firmware")
    assert firmware["severity"] == "ok"
    assert firmware["message"] == "Compiles: 924 bytes with arduino-cli 1.6.1"

    bench = _check(report, "bench")
    assert bench["severity"] == "info"
    assert "2 parts" in bench["message"] and "3 wires" in bench["message"]

    casing = _check(report, "casing")
    assert casing["severity"] == "ok"
    assert "Outer 75.38 x 60.14 x 25.4 mm" in casing["message"]
    assert "4 standoffs" in casing["message"]

    print_check = _check(report, "print")
    assert print_check["severity"] == "ok"
    assert "Minimum wall 2.4 mm" in print_check["message"]
    assert "Overhang 0 mm2" in print_check["message"]

    hardware = _check(report, "hardware")
    assert hardware["severity"] == "info"
    assert "Hardware probe" in hardware["suggestion"]

    exports = _check(report, "exports")
    assert exports["severity"] == "ok"
    assert exports["message"] == "Netlist, BOM and build sheet inputs are valid."


def test_compile_failure_is_error_with_bounded_diagnostics(store: ProjectStore) -> None:
    project = _make_project(store)

    def failing(project_doc: dict[str, Any]) -> dict[str, Any]:
        del project_doc
        raise CompileFailed(
            "Compilation failed.",
            "main.ino:2:3: error: 'nope' was not declared in this scope\n" + "x" * 6000,
            "full output",
        )

    report = assess_project(project, compile_fn=failing)
    firmware = _check(report, "firmware")
    assert firmware["severity"] == "error"
    assert firmware["title"] == "Sketch does not compile"
    assert "not declared in this scope" in firmware["message"]
    assert len(firmware["detail"]) <= 2000 + len("\n[truncated]")
    assert firmware["detail"].endswith("[truncated]")
    assert firmware["suggestion"]
    assert report["status"] == "error"
    assert report["counts"]["error"] == 1


def test_toolchain_unavailable_is_warn(store: ProjectStore) -> None:
    project = _make_project(store)

    def missing(project_doc: dict[str, Any]) -> dict[str, Any]:
        del project_doc
        raise ToolchainUnavailable("arduino-cli is not installed.")

    report = assess_project(project, compile_fn=missing)
    firmware = _check(report, "firmware")
    assert firmware["severity"] == "warn"
    assert firmware["title"] == "Toolchain unavailable"
    assert "arduino-cli" in firmware["message"]
    assert report["status"] == "warn"
    assert report["counts"]["warn"] == 1


def test_compile_timeout_is_warn(store: ProjectStore) -> None:
    project = _make_project(store)

    def slow(project_doc: dict[str, Any]) -> dict[str, Any]:
        del project_doc
        raise CompileTimeout("Compilation timed out after 60 seconds.")

    report = assess_project(project, compile_fn=slow)
    firmware = _check(report, "firmware")
    assert firmware["severity"] == "warn"
    assert firmware["title"] == "Compile timed out"
    assert report["status"] == "warn"


def test_missing_firmware_and_missing_main_entry(store: ProjectStore) -> None:
    project = _make_project(store)

    def must_not_run(project_doc: dict[str, Any]) -> dict[str, Any]:
        del project_doc
        raise AssertionError("compile should not run without a sketch")

    no_firmware = copy.deepcopy(project)
    no_firmware.pop("firmware", None)
    report = assess_project(no_firmware, compile_fn=must_not_run)
    firmware = _check(report, "firmware")
    assert firmware["severity"] == "warn"
    assert firmware["title"] == "Sketch source missing"
    assert report["status"] == "warn"

    wrong_entry = copy.deepcopy(project)
    wrong_entry["firmware"] = {
        "entry": "blink.ino",
        "files": [{"path": "blink.ino", "content": "void setup() {} void loop() {}"}],
    }
    report_entry = assess_project(wrong_entry, compile_fn=must_not_run)
    entry_check = _check(report_entry, "firmware")
    assert entry_check["severity"] == "error"
    assert entry_check["title"] == "Sketch entry missing"
    assert report_entry["status"] == "error"


def test_missing_casing_warns_with_replicator_steps(store: ProjectStore) -> None:
    project = _make_project(store, casing=False)
    report = assess_project(project, compile_fn=_ok_compile)
    assert report["status"] == "warn"
    casing = _check(report, "casing")
    assert casing["severity"] == "warn"
    assert casing["title"] == "No casing package imported"
    assert "Replicator" in casing["message"]
    assert "Replicator" in casing["suggestion"]
    print_check = _check(report, "print")
    assert print_check["severity"] == "warn"
    assert print_check["title"] == "Print report missing"


def test_casing_review_is_recomputed_not_trusted_from_stored_review(
    store: ProjectStore,
) -> None:
    project = _make_project(store, casing=False)
    package = mechanical.build_casing_package(
        project, None, _print_report(), captured_at=FIXED_TIME
    )
    package["enclosure"]["inner"]["width_mm"] = 40.0
    package["enclosure"]["inner"]["depth_mm"] = 40.0
    stale_review = {
        "status": "ok",
        "summary": {"ok": 1, "warn": 0, "error": 0, "total": 1},
        "checks": [
            {
                "id": "stored",
                "severity": "ok",
                "title": "Stored review",
                "message": "Looks fine.",
                "suggestion": "",
                "subject": "",
            }
        ],
        "notes": [],
    }
    record = {
        "format": mechanical.CASING_FORMAT,
        "version": mechanical.CASING_VERSION,
        "imported_at": FIXED_TIME,
        "package": package,
        "review": stale_review,
    }
    project = store.set_mechanical(project["id"], record)
    report = assess_project(project, compile_fn=_ok_compile)
    casing = _check(report, "casing")
    assert casing["severity"] == "error"
    assert casing["title"] == "Casing review has errors"
    assert "Cavity" in casing["message"]
    assert report["status"] == "error"


def test_print_report_warnings(store: ProjectStore) -> None:
    project = _make_project(store, print_report=_print_report(wall_min_mm=0.5))
    report = assess_project(project, compile_fn=_ok_compile)
    print_check = _check(report, "print")
    assert print_check["severity"] == "warn"
    assert print_check["title"] == "Print report has warnings"
    assert "Minimum wall 0.5 mm is under 0.8 mm." in print_check["message"]
    assert _check(report, "casing")["severity"] == "warn"
    assert report["status"] == "warn"


def test_print_report_blocking_issue_is_error(store: ProjectStore) -> None:
    report_data = _print_report(
        ok=False,
        issues=[
            {
                "severity": "error",
                "kind": "wall",
                "subject": "base",
                "message": "Wall is below the minimum print thickness.",
            }
        ],
    )
    project = _make_project(store, print_report=report_data)
    result = assess_project(project, compile_fn=_ok_compile)
    print_check = _check(result, "print")
    assert print_check["severity"] == "error"
    assert "Wall is below the minimum print thickness." in print_check["message"]
    assert _check(result, "casing")["severity"] == "error"
    assert result["status"] == "error"


def test_missing_print_report_is_warn(store: ProjectStore) -> None:
    project = _make_project(store, print_report=None)
    result = assess_project(project, compile_fn=_ok_compile)
    print_check = _check(result, "print")
    assert print_check["severity"] == "warn"
    assert print_check["title"] == "Print report missing"
    # The fresh mechanical review treats a missing report as an error check.
    assert _check(result, "casing")["severity"] == "error"


def test_circuit_errors_for_reversed_led_and_short(store: ProjectStore) -> None:
    reversed_parts = _blink_parts()
    reversed_parts[1]["pins"] = {"anode": "e22", "cathode": "e20"}
    reversed_wires = [
        {"id": "w1", "from": "uno-1:D13", "to": "e14", "color": "amber"},
        {"id": "w2", "from": "e18", "to": "e20", "color": "amber"},
        {"id": "w3", "from": "e22", "to": "uno-1:GND1", "color": "black"},
    ]
    project = _make_project(store, parts=reversed_parts, wires=reversed_wires)
    report = assess_project(project, compile_fn=_ok_compile)
    circuit = _check(report, "circuit")
    assert circuit["severity"] == "error"
    assert circuit["title"] == "Circuit has errors"
    assert "D1" in circuit["message"]
    assert "reversed" in circuit["message"].lower()
    assert report["status"] == "error"

    short_project = _make_project(
        store,
        wires=[
            *_blink_wires(),
            {"id": "w4", "from": "uno-1:5V", "to": "uno-1:GND1", "color": "red"},
        ],
    )
    short_report = assess_project(short_project, compile_fn=_ok_compile)
    short_circuit = _check(short_report, "circuit")
    assert short_circuit["severity"] == "error"
    assert "shorted to ground" in short_circuit["message"].lower()
    assert short_report["status"] == "error"


def test_blank_project_warns_but_has_no_errors(store: ProjectStore) -> None:
    project = _make_project(
        store, template="blank", parts=[], wires=[], power=False, casing=False
    )
    report = assess_project(project, compile_fn=_ok_compile)
    assert report["status"] == "warn"
    assert report["counts"]["error"] == 0
    circuit = _check(report, "circuit")
    assert circuit["severity"] == "warn"
    assert circuit["title"] == "Bench power is off"
    bench = _check(report, "bench")
    assert bench["severity"] == "warn"
    assert bench["title"] == "No parts placed"
    assert _check(report, "firmware")["severity"] == "ok"
    assert _check(report, "casing")["severity"] == "warn"
    assert _check(report, "print")["severity"] == "warn"
    assert _check(report, "exports")["severity"] == "ok"


def test_no_wires_placed_warns(store: ProjectStore) -> None:
    project = _make_project(store, wires=[])
    report = assess_project(project, compile_fn=_ok_compile)
    bench = _check(report, "bench")
    assert bench["severity"] == "warn"
    assert bench["title"] == "No wires placed"
    assert report["status"] == "warn"


def test_exports_error_when_project_is_not_saved(store: ProjectStore) -> None:
    project = _make_project(store)
    unsaved = copy.deepcopy(project)
    unsaved.pop("revision", None)
    report = assess_project(unsaved, compile_fn=_ok_compile)
    exports = _check(report, "exports")
    assert exports["severity"] == "error"
    assert exports["title"] == "Project is not saved"
    assert report["status"] == "error"


def test_skip_compile_marks_firmware_info(store: ProjectStore) -> None:
    project = _make_project(store)

    def must_not_run(project_doc: dict[str, Any]) -> dict[str, Any]:
        del project_doc
        raise AssertionError("compile should be skipped")

    report = assess_project(project, compile_fn=must_not_run, skip_compile=True)
    firmware = _check(report, "firmware")
    assert firmware["severity"] == "info"
    assert firmware["title"] == "Compile skipped"
    assert report["status"] == "ok"
    assert report["counts"] == {"ok": 4, "warn": 0, "error": 0, "info": 3}


# ---------------------------------------------------------------------------
# HTTP route


def test_readiness_route_404_and_400(client: TestClient, store: ProjectStore) -> None:
    missing = client.get("/api/projects/no-such-project/readiness")
    assert missing.status_code == 404
    assert missing.json()["error"] == "not_found"

    project = store.create_project(name="Broken Project")
    project_path = store.projects_dir / project["id"] / "project.json"
    project_path.write_text("{not json", encoding="utf-8")
    bad = client.get(f"/api/projects/{project['id']}/readiness")
    assert bad.status_code == 400
    assert bad.json()["error"] == "validation_error"


def test_readiness_route_skip_compile_shape_and_read_only(
    client: TestClient,
    store: ProjectStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _make_project(store)
    monkeypatch.setenv(ARDUINO_CLI_ENV, "/nonexistent/arduino-cli")
    project_dir = store.projects_dir / project["id"]
    before_bytes = (project_dir / "project.json").read_bytes()
    before_entries = sorted(entry.name for entry in project_dir.iterdir())
    before_project = copy.deepcopy(project)

    response = client.get(f"/api/projects/{project['id']}/readiness?skip_compile=true")
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {
        "project_id",
        "project_name",
        "revision",
        "generated_at",
        "status",
        "counts",
        "checks",
        "notes",
    }
    assert body["project_id"] == project["id"]
    assert body["project_name"] == "Readiness Test"
    assert body["revision"] == project["revision"]
    assert body["status"] == "ok"
    assert body["counts"] == {"ok": 4, "warn": 0, "error": 0, "info": 3}
    assert [item["id"] for item in body["checks"]] == CHECK_IDS
    firmware = _check(body, "firmware")
    assert firmware["severity"] == "info"
    assert firmware["title"] == "Compile skipped"
    for item in body["checks"]:
        assert set(item) <= {"id", "severity", "title", "message", "suggestion", "detail"}
        assert item["severity"] in ("ok", "warn", "error", "info")
        assert item["title"] and item["message"]

    assert (project_dir / "project.json").read_bytes() == before_bytes
    assert sorted(entry.name for entry in project_dir.iterdir()) == before_entries
    assert store.get_project(project["id"]) == before_project

    invalid = client.get(f"/api/projects/{project['id']}/readiness?skip_compile=maybe")
    assert invalid.status_code == 400
    assert invalid.json()["error"] == "validation_error"


def test_readiness_route_full_review_with_fake_cli(
    client: TestClient,
    store: ProjectStore,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _install_fake_cli(tmp_path)
    monkeypatch.setenv(ARDUINO_CLI_ENV, str(fake))
    project = _make_project(store)

    response = client.get(f"/api/projects/{project['id']}/readiness")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert body["status"] == "ok"
    assert body["counts"] == {"ok": 5, "warn": 0, "error": 0, "info": 2}
    firmware = _check(body, "firmware")
    assert firmware["severity"] == "ok"
    assert firmware["message"] == "Compiles: 924 bytes with arduino-cli 1.6.1-fake"
