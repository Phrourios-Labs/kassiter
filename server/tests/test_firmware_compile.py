from __future__ import annotations

import copy
import json
import stat
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from kassiter_server.config import Settings
from kassiter_server.firmware_compile import (
    ARDUINO_CLI_ENV,
    MAX_SOURCE_FILE_BYTES,
    ToolchainUnavailable,
    compile_firmware,
    resolve_arduino_cli,
)
from kassiter_server.main import create_app

FAKE_HEX = ":040000000C94340028\n:00000001FF\n"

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
    if [ -z "$out" ] || [ -z "$sketch" ]; then
      echo "error: fake cli missing arguments" >&2
      exit 2
    fi
    base=$(basename "$sketch")
    if grep -q "BROKEN_SKETCH" "$sketch/$base.ino"; then
      echo "$sketch/$base.ino: In function 'void setup()':" >&2
      echo "$sketch/$base.ino:2:3: error: 'nope' was not declared in this scope" >&2
      echo "Error during build: exit status 1" >&2
      echo "Compilation error: exit status 1" >&2
      exit 1
    fi
    if grep -q "WARN_SKETCH" "$sketch/$base.ino"; then
      echo "$sketch/$base.ino:1:5: warning: unused variable 'x' [-Wunused-variable]" >&2
    fi
    printf ':040000000C94340028\\n:00000001FF\\n' > "$out/$base.ino.hex"
    echo "Sketch uses 128 bytes (0%) of program storage space. Maximum is 32256 bytes."
    echo "Global variables use 9 bytes (0%) of dynamic memory."
    exit 0
    ;;
esac
echo "unexpected command" >&2
exit 1
"""

NO_CORE_CLI = """#!/bin/sh
case "$1" in
  version) echo "arduino-cli Version: 1.6.1-fake"; exit 0 ;;
  core) echo "ID Installed Latest Name"; exit 0 ;;
esac
exit 1
"""


def _install_fake_cli(tmp_path: Path, script: str = FAKE_CLI) -> Path:
    path = tmp_path / "fake-arduino-cli"
    path.write_text(script, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    settings = Settings(data_dir=tmp_path / "data", web_dist=tmp_path / "missing-web")
    return TestClient(create_app(settings))


def _create_project(client: TestClient) -> dict[str, Any]:
    response = client.post("/api/projects", json={"template": "blink-uno"})
    assert response.status_code == 201, response.text
    return response.json()


def _save_firmware(
    client: TestClient, project: dict[str, Any], firmware: Any
) -> Any:
    changed = copy.deepcopy(project)
    changed["firmware"] = firmware
    return client.put(
        f"/api/projects/{project['id']}",
        json={"project": changed, "expected_revision": project["revision"]},
    )


def test_compile_endpoint_success_with_fake_cli(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _install_fake_cli(tmp_path)
    monkeypatch.setenv(ARDUINO_CLI_ENV, str(fake))
    project = _create_project(client)
    response = client.post(f"/api/projects/{project['id']}/firmware/compile")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["hex"] == FAKE_HEX
    assert body["bytes"] == 128
    assert body["compiler"] == "arduino-cli 1.6.1-fake"
    assert body["warnings"] == []
    assert "Sketch uses 128 bytes" in body["output"]


def test_compile_endpoint_returns_failure_diagnostics(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _install_fake_cli(tmp_path)
    monkeypatch.setenv(ARDUINO_CLI_ENV, str(fake))
    project = _create_project(client)
    firmware = copy.deepcopy(project["firmware"])
    firmware["files"][0]["content"] = (
        "void setup() {\n  BROKEN_SKETCH();\n}\n\nvoid loop() {}\n"
    )
    saved = _save_firmware(client, project, firmware)
    assert saved.status_code == 200, saved.text
    response = client.post(f"/api/projects/{project['id']}/firmware/compile")
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["error"] == "compile_failed"
    assert "error: 'nope' was not declared in this scope" in body["diagnostics"]
    assert "Error during build" in body["diagnostics"]
    assert "main.ino:2:3" in body["diagnostics"]
    assert "kassiter-compile-" not in body["diagnostics"]
    assert "Compilation error" in body["output"]


def test_compile_function_reports_warnings_and_nested_files(
    tmp_path: Path,
) -> None:
    fake = _install_fake_cli(tmp_path)
    firmware = {
        "entry": "blink.ino",
        "files": [
            {
                "path": "blink.ino",
                "content": "// WARN_SKETCH\nvoid setup() {}\nvoid loop() {}\n",
            },
            {"path": "include/helper.h", "content": "#define HELPER 1\n"},
        ],
    }
    result = compile_firmware(firmware, cli_path=fake)
    assert result["ok"] is True
    assert result["hex"] == FAKE_HEX
    assert result["bytes"] == 128
    assert result["warnings"], "warning line should be reported"
    assert "unused variable 'x'" in result["warnings"][0]


def test_missing_cli_returns_503(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(ARDUINO_CLI_ENV, raising=False)
    empty_bin = tmp_path / "empty-bin"
    empty_bin.mkdir()
    monkeypatch.setenv("PATH", str(empty_bin))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    project = _create_project(client)
    response = client.post(f"/api/projects/{project['id']}/firmware/compile")
    assert response.status_code == 503, response.text
    body = response.json()
    assert body["error"] == "firmware_toolchain_unavailable"
    assert "arduino-cli" in body["message"]


def test_missing_core_returns_503(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _install_fake_cli(tmp_path, NO_CORE_CLI)
    monkeypatch.setenv(ARDUINO_CLI_ENV, str(fake))
    project = _create_project(client)
    response = client.post(f"/api/projects/{project['id']}/firmware/compile")
    assert response.status_code == 503, response.text
    body = response.json()
    assert body["error"] == "firmware_toolchain_unavailable"
    assert "arduino:avr" in body["message"]


UNSAFE_FIRMWARE_CASES = [
    (
        "entry traversal",
        {
            "entry": "../evil.ino",
            "files": [{"path": "../evil.ino", "content": "void setup() {}"}],
        },
    ),
    (
        "entry in subfolder",
        {
            "entry": "sub/main.ino",
            "files": [{"path": "sub/main.ino", "content": "void setup() {}"}],
        },
    ),
    (
        "entry unsafe name",
        {
            "entry": "bad name.ino",
            "files": [{"path": "bad name.ino", "content": "void setup() {}"}],
        },
    ),
    (
        "file traversal",
        {
            "entry": "main.ino",
            "files": [
                {"path": "main.ino", "content": "void setup() {}"},
                {"path": "../outside.h", "content": "#define X 1\n"},
            ],
        },
    ),
    (
        "absolute file",
        {
            "entry": "main.ino",
            "files": [
                {"path": "main.ino", "content": "void setup() {}"},
                {"path": "/abs/evil.h", "content": "#define X 1\n"},
            ],
        },
    ),
    (
        "disallowed extension",
        {
            "entry": "main.ino",
            "files": [
                {"path": "main.ino", "content": "void setup() {}"},
                {"path": "notes.txt", "content": "hello\n"},
            ],
        },
    ),
]


@pytest.mark.parametrize(
    ("label", "firmware"),
    UNSAFE_FIRMWARE_CASES,
    ids=[item[0] for item in UNSAFE_FIRMWARE_CASES],
)
def test_unsafe_entry_or_path_is_rejected(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    label: str,
    firmware: dict[str, Any],
) -> None:
    del label
    fake = _install_fake_cli(tmp_path)
    monkeypatch.setenv(ARDUINO_CLI_ENV, str(fake))
    project = _create_project(client)
    saved = _save_firmware(client, project, firmware)
    assert saved.status_code == 200, saved.text
    response = client.post(f"/api/projects/{project['id']}/firmware/compile")
    assert response.status_code == 400, response.text
    body = response.json()
    assert body["error"] == "invalid_firmware"
    assert body["message"]


def test_project_without_firmware_returns_400(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _install_fake_cli(tmp_path)
    monkeypatch.setenv(ARDUINO_CLI_ENV, str(fake))
    project = _create_project(client)
    changed = copy.deepcopy(project)
    del changed["firmware"]
    saved = client.put(
        f"/api/projects/{project['id']}",
        json={"project": changed, "expected_revision": project["revision"]},
    )
    assert saved.status_code == 200, saved.text
    response = client.post(f"/api/projects/{project['id']}/firmware/compile")
    assert response.status_code == 400, response.text
    body = response.json()
    assert body["error"] == "invalid_firmware"
    assert "firmware" in body["message"].lower()


def test_oversized_firmware_content_is_rejected(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _install_fake_cli(tmp_path)
    monkeypatch.setenv(ARDUINO_CLI_ENV, str(fake))
    project = _create_project(client)
    firmware = copy.deepcopy(project["firmware"])
    firmware["files"][0]["content"] = "x" * (MAX_SOURCE_FILE_BYTES + 1)
    saved = _save_firmware(client, project, firmware)
    assert saved.status_code == 200, saved.text
    response = client.post(f"/api/projects/{project['id']}/firmware/compile")
    assert response.status_code == 400, response.text
    body = response.json()
    assert body["error"] == "invalid_firmware"
    assert str(MAX_SOURCE_FILE_BYTES) in body["message"]


def test_compile_missing_project_returns_404(client: TestClient) -> None:
    response = client.post("/api/projects/no-such-project/firmware/compile")
    assert response.status_code == 404, response.text
    body = response.json()
    assert body["error"] == "not_found"


def _real_toolchain_available() -> bool:
    try:
        cli = resolve_arduino_cli()
    except ToolchainUnavailable:
        return False
    try:
        proc = subprocess.run(
            [str(cli), "core", "list"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0 and "arduino:avr" in proc.stdout


@pytest.mark.skipif(
    not _real_toolchain_available(),
    reason="arduino-cli with the arduino:avr core is not installed",
)
def test_real_arduino_cli_compiles_default_blink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(ARDUINO_CLI_ENV, raising=False)
    settings = Settings(data_dir=tmp_path / "data", web_dist=tmp_path / "missing-web")
    client = TestClient(create_app(settings))
    project = _create_project(client)
    response = client.post(f"/api/projects/{project['id']}/firmware/compile")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["bytes"] > 0
    assert body["compiler"].startswith("arduino-cli ")
    assert body["hex"].startswith(":")
    assert body["hex"].strip().endswith(":00000001FF")
    assert "Sketch uses" in body["output"]


MULTI_CLI = """#!/bin/sh
cmd="$1"
shift || true
case "$cmd" in
  version)
    echo "arduino-cli Version: 1.6.1-fake"
    exit 0
    ;;
  core)
    if [ "$1" = "list" ]; then
      printf 'ID Installed Latest Name\\n'
      printf 'arduino:avr 1.8.8 1.8.8 Arduino AVR Boards\\n'
      printf 'esp32:esp32 4.0.0 4.0.0 esp32\\n'
      printf 'rp2040:rp2040 6.5.0 6.5.0 Pico\\n'
      exit 0
    fi
    exit 1
    ;;
  compile)
    out=""
    fqbn=""
    sketch=""
    while [ "$#" -gt 0 ]; do
      case "$1" in
        --output-dir) out="$2"; shift 2 ;;
        --fqbn) fqbn="$2"; shift 2 ;;
        --warnings|--build-path) shift 2 ;;
        --no-color) shift ;;
        *) sketch="$1"; shift ;;
      esac
    done
    base=$(basename "$sketch")
    case "$fqbn" in
      esp32:*)
        printf 'BIN' > "$out/$base.ino.bin"
        printf 'BOOT' > "$out/$base.ino.bootloader.bin"
        printf 'PART' > "$out/$base.ino.partitions.bin"
        printf 'ELF' > "$out/$base.ino.elf"
        echo "Sketch uses 263009 bytes (20%) of program storage space."
        exit 0
        ;;
      rp2040:*)
        printf 'UF2' > "$out/$base.ino.uf2"
        printf 'ELF' > "$out/$base.ino.elf"
        echo "Sketch uses 54304 bytes (3%) of program storage space."
        exit 0
        ;;
      *)
        printf ':040000000C94340028\\n:00000001FF\\n' > "$out/$base.ino.hex"
        echo "Sketch uses 128 bytes (0%) of program storage space."
        exit 0
        ;;
    esac
    ;;
  upload)
    printf '%s\\n' "$@" >> "@LOG@"
    if [ -f "@FAIL@" ]; then
      echo "Failed uploading: no serial data received." >&2
      exit 1
    fi
    echo "Upload complete."
    exit 0
    ;;
esac
echo "unexpected command" >&2
exit 1
"""


def _install_multi_cli(tmp_path: Path) -> tuple[Path, Path, Path]:
    log = tmp_path / "upload.log"
    fail = tmp_path / "fail-upload"
    path = tmp_path / "multi-arduino-cli"
    path.write_text(
        MULTI_CLI.replace("@LOG@", str(log)).replace("@FAIL@", str(fail)),
        encoding="utf-8",
    )
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path, log, fail


def _create_board_client(tmp_path: Path) -> tuple[TestClient, Path]:
    data = tmp_path / "data"
    settings = Settings(data_dir=data, web_dist=tmp_path / "missing-web")
    return TestClient(create_app(settings)), data


def _create_board_project(client: TestClient, board: str) -> dict[str, Any]:
    response = client.post(
        "/api/projects", json={"template": "blank", "board": board, "name": f"{board} bench"}
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_compile_esp32_saves_bin_artifacts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, _log, _fail = _install_multi_cli(tmp_path)
    monkeypatch.setenv(ARDUINO_CLI_ENV, str(fake))
    client, data = _create_board_client(tmp_path)
    project = _create_board_project(client, "esp32-devkitc-v4")
    response = client.post(f"/api/projects/{project['id']}/firmware/compile")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["board"] == "esp32-devkitc-v4"
    assert body["fqbn"] == "esp32:esp32:esp32"
    assert body["format"] == "bin"
    assert body["file"] == "main.ino.bin"
    assert body["size"] == 3
    assert body["bytes"] == 263009
    assert "hex" not in body
    build = data / "builds" / project["id"]
    assert (build / "main.ino.bin").read_bytes() == b"BIN"
    assert (build / "main.ino.bootloader.bin").read_bytes() == b"BOOT"
    assert (build / "main.ino.partitions.bin").read_bytes() == b"PART"
    assert not (build / "main.ino.elf").exists()
    meta = json.loads((build / "build.json").read_text(encoding="utf-8"))
    assert meta["fqbn"] == "esp32:esp32:esp32"
    assert meta["files"] == [
        "main.ino.bin",
        "main.ino.bootloader.bin",
        "main.ino.partitions.bin",
    ]
    assert meta["firmware_sha256"]


def test_compile_esp32_devkit_v1_uses_its_board_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, _log, _fail = _install_multi_cli(tmp_path)
    monkeypatch.setenv(ARDUINO_CLI_ENV, str(fake))
    client, _data = _create_board_client(tmp_path)
    project = _create_board_project(client, "esp32-devkit-v1")
    response = client.post(f"/api/projects/{project['id']}/firmware/compile")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["board"] == "esp32-devkit-v1"
    assert body["fqbn"] == "esp32:esp32:esp32doit-devkit-v1"
    assert body["format"] == "bin"


def test_compile_pico_saves_uf2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake, _log, _fail = _install_multi_cli(tmp_path)
    monkeypatch.setenv(ARDUINO_CLI_ENV, str(fake))
    client, data = _create_board_client(tmp_path)
    project = _create_board_project(client, "raspberry-pi-pico")
    response = client.post(f"/api/projects/{project['id']}/firmware/compile")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["fqbn"] == "rp2040:rp2040:rpipico"
    assert body["format"] == "uf2"
    assert body["bytes"] == 54304
    assert "hex" not in body
    build = data / "builds" / project["id"]
    assert (build / "main.ino.uf2").read_bytes() == b"UF2"
    assert not (build / "main.ino.elf").exists()


def test_missing_esp32_core_names_the_core(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _install_fake_cli(tmp_path)
    monkeypatch.setenv(ARDUINO_CLI_ENV, str(fake))
    client, _data = _create_board_client(tmp_path)
    project = _create_board_project(client, "esp32-devkitc-v4")
    response = client.post(f"/api/projects/{project['id']}/firmware/compile")
    assert response.status_code == 503, response.text
    assert "esp32:esp32" in response.json()["message"]


def test_upload_compiled_esp32_passes_fqbn_port_and_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, log, _fail = _install_multi_cli(tmp_path)
    monkeypatch.setenv(ARDUINO_CLI_ENV, str(fake))
    client, data = _create_board_client(tmp_path)
    project = _create_board_project(client, "esp32-devkitc-v4")
    compiled = client.post(f"/api/projects/{project['id']}/firmware/compile")
    assert compiled.status_code == 200, compiled.text
    response = client.post(
        f"/api/projects/{project['id']}/firmware/upload", json={"port": "/dev/null"}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["port"] == "/dev/null"
    assert body["fqbn"] == "esp32:esp32:esp32"
    args = log.read_text(encoding="utf-8").splitlines()
    build = str(data / "builds" / project["id"])
    assert "--fqbn" in args and "esp32:esp32:esp32" in args
    assert "--port" in args and "/dev/null" in args
    assert "--input-dir" in args and build in args


def test_upload_needs_a_compile_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, _log, _fail = _install_multi_cli(tmp_path)
    monkeypatch.setenv(ARDUINO_CLI_ENV, str(fake))
    client, _data = _create_board_client(tmp_path)
    project = _create_board_project(client, "raspberry-pi-pico")
    response = client.post(
        f"/api/projects/{project['id']}/firmware/upload", json={"port": "/dev/null"}
    )
    assert response.status_code == 409, response.text
    assert response.json()["error"] == "not_compiled"


def test_upload_refuses_an_edited_sketch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, _log, _fail = _install_multi_cli(tmp_path)
    monkeypatch.setenv(ARDUINO_CLI_ENV, str(fake))
    client, _data = _create_board_client(tmp_path)
    project = _create_board_project(client, "raspberry-pi-pico")
    compiled = client.post(f"/api/projects/{project['id']}/firmware/compile")
    assert compiled.status_code == 200, compiled.text
    edited = copy.deepcopy(project)
    edited["firmware"]["files"][0]["content"] += "\n// changed\n"
    saved = client.put(
        f"/api/projects/{project['id']}",
        json={"project": edited, "expected_revision": project["revision"]},
    )
    assert saved.status_code == 200, saved.text
    response = client.post(
        f"/api/projects/{project['id']}/firmware/upload", json={"port": "/dev/null"}
    )
    assert response.status_code == 409, response.text
    assert response.json()["error"] == "stale_build"


def test_upload_reports_failure_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, _log, fail = _install_multi_cli(tmp_path)
    monkeypatch.setenv(ARDUINO_CLI_ENV, str(fake))
    client, _data = _create_board_client(tmp_path)
    project = _create_board_project(client, "esp32-devkitc-v4")
    compiled = client.post(f"/api/projects/{project['id']}/firmware/compile")
    assert compiled.status_code == 200, compiled.text
    fail.write_text("fail", encoding="utf-8")
    response = client.post(
        f"/api/projects/{project['id']}/firmware/upload", json={"port": "/dev/null"}
    )
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["error"] == "upload_failed"
    assert "Failed uploading" in body["diagnostics"]


def test_upload_rejects_an_unsafe_port(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake, _log, _fail = _install_multi_cli(tmp_path)
    monkeypatch.setenv(ARDUINO_CLI_ENV, str(fake))
    client, _data = _create_board_client(tmp_path)
    project = _create_board_project(client, "esp32-devkitc-v4")
    response = client.post(
        f"/api/projects/{project['id']}/firmware/upload", json={"port": "../etc/passwd"}
    )
    assert response.status_code == 400, response.text
    assert response.json()["error"] == "invalid_port"
    missing = client.post(
        f"/api/projects/{project['id']}/firmware/upload",
        json={"port": "/dev/ttyNOPE9"},
    )
    assert missing.status_code == 404, missing.text
    assert missing.json()["error"] == "port_not_found"


def _real_core_available(core: str) -> bool:
    try:
        cli = resolve_arduino_cli()
    except ToolchainUnavailable:
        return False
    try:
        proc = subprocess.run(
            [str(cli), "core", "list"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0 and f"{core} " in proc.stdout


@pytest.mark.parametrize(
    ("board", "core", "suffix"),
    (
        ("esp32-devkitc-v4", "esp32:esp32", ".bin"),
        ("raspberry-pi-pico", "rp2040:rp2040", ".uf2"),
    ),
)
def test_real_cli_compiles_other_boards(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    board: str,
    core: str,
    suffix: str,
) -> None:
    if not _real_core_available(core):
        pytest.skip(f"{core} core is not installed")
    monkeypatch.delenv(ARDUINO_CLI_ENV, raising=False)
    settings = Settings(data_dir=tmp_path / "data", web_dist=tmp_path / "missing-web")
    client = TestClient(create_app(settings))
    made = client.post("/api/projects", json={"template": "blank", "board": board})
    assert made.status_code == 201, made.text
    project = made.json()
    response = client.post(f"/api/projects/{project['id']}/firmware/compile")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["format"] == suffix.lstrip(".")
    assert body["file"] == f"main.ino{suffix}"
    assert body["bytes"] > 0
    assert body["fqbn"].startswith(core)
    assert "hex" not in body
    build = tmp_path / "data" / "builds" / project["id"]
    assert (build / f"main.ino{suffix}").stat().st_size > 0
    if board == "esp32-devkitc-v4":
        assert (build / "main.ino.bootloader.bin").stat().st_size > 0
        assert (build / "main.ino.partitions.bin").stat().st_size > 0
