from __future__ import annotations

import copy
import json
import os
import pty
import select
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from padstack_server import hardware
from padstack_server.config import Settings
from padstack_server.main import create_app


class FakeSerial:
    def __init__(self, handler, **kwargs: Any) -> None:
        self.handler = handler
        self.kwargs = kwargs
        self.writes: list[bytes] = []
        self.closed = False
        self.reset_calls = 0
        self.dtr = True
        self.rts = True
        self._buffer = bytearray()

    def reset_input_buffer(self) -> None:
        self.reset_calls += 1

    def write(self, data: bytes) -> int:
        payload = bytes(data)
        self.writes.append(payload)
        reply = self.handler(payload)
        if reply:
            self._buffer.extend(reply)
        return len(payload)

    def flush(self) -> None:
        pass

    def readline(self, size: int = -1) -> bytes:
        if not self._buffer:
            return b""
        newline = self._buffer.find(b"\n")
        end = newline + 1 if newline != -1 else len(self._buffer)
        chunk = bytes(self._buffer[:end])
        del self._buffer[:end]
        if size is not None and size >= 0:
            chunk = chunk[:size]
        return chunk

    def close(self) -> None:
        self.closed = True


class FakeSerialModule:
    SerialException = RuntimeError

    def __init__(self, handler, created: list[FakeSerial]) -> None:
        self._handler = handler
        self._created = created

    def Serial(self, **kwargs: Any) -> FakeSerial:
        handle = FakeSerial(self._handler, **kwargs)
        self._created.append(handle)
        return handle


class ForbiddenSerial:
    def Serial(self, **kwargs: Any) -> Any:
        raise AssertionError("serial port must not be opened")


def _install_fake(monkeypatch: pytest.MonkeyPatch, handler) -> list[FakeSerial]:
    created: list[FakeSerial] = []
    monkeypatch.setattr(hardware, "_serial", FakeSerialModule(handler, created))
    return created


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    settings = Settings(data_dir=tmp_path / "data", web_dist=tmp_path / "missing-web")
    return TestClient(create_app(settings))


@pytest.fixture
def device_path():
    master, slave = pty.openpty()
    path = os.ttyname(slave)
    yield path
    os.close(slave)
    os.close(master)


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


def _create_blink(
    client: TestClient,
    power: bool = True,
    outputs: dict[str, str] | None = None,
) -> dict[str, Any]:
    created = client.post("/api/projects", json={"name": "Blink Test"})
    assert created.status_code == 201, created.text
    project = created.json()
    changed = copy.deepcopy(project)
    changed["parts"] = _blink_parts()
    changed["wires"] = _blink_wires()
    changed["bench"] = {
        "power": power,
        "outputs": outputs if outputs is not None else {"D13": "high"},
    }
    saved = client.put(
        f"/api/projects/{project['id']}",
        json={"project": changed, "expected_revision": project["revision"]},
    )
    assert saved.status_code == 200, saved.text
    return saved.json()


def _pong(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "type": "pong",
        "protocol": 1,
        "firmware": "bench-probe-test",
        "board": "esp32-devkit",
        "channels": [
            {"id": "5v", "label": "5V", "role": "5v"},
            {"id": "3v3", "label": "3V3", "role": "3v3"},
            {"id": "gnd", "label": "GND", "role": "gnd"},
            {"id": "d13", "label": "D13", "role": "digital"},
            {"id": "led1", "label": "D1 anode", "role": "led"},
        ],
    }
    payload.update(overrides)
    return payload


def _sample(channels: list[dict[str, Any]] | None = None, **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "type": "sample",
        "protocol": 1,
        "channels": channels
        if channels is not None
        else [
            {"id": "5v", "label": "Supply 5V", "role": "5v", "millivolts": 5010},
            {"id": "3v3", "label": "3.3 V rail", "role": "3v3", "millivolts": 3290},
            {"id": "gnd", "label": "Ground", "role": "gnd", "millivolts": 12},
            {
                "id": "d13",
                "label": "D13",
                "role": "digital",
                "millivolts": 4680,
                "digital": True,
            },
            {"id": "led1", "label": "D1 anode", "role": "led", "millivolts": 1820},
        ],
    }
    payload.update(overrides)
    return payload


def _line(payload: dict[str, Any]) -> bytes:
    return json.dumps(payload).encode("ascii") + b"\n"


def _handler(
    *,
    pong: dict[str, Any] | None = None,
    sample: dict[str, Any] | None = None,
    pong_raw: bytes | None = None,
    sample_raw: bytes | None = None,
):
    pong_reply = pong_raw if pong_raw is not None else _line(pong or _pong())
    sample_reply = sample_raw if sample_raw is not None else _line(sample or _sample())

    def handle(data: bytes) -> bytes:
        command = data.decode("ascii", "replace").strip()
        if command == "PING":
            return pong_reply
        if command == "SAMPLE":
            return sample_reply
        return b""

    return handle


def test_ports_listing_shape_and_profiles(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    infos = [
        SimpleNamespace(
            device="/dev/ttyACM0",
            description="Arduino Uno",
            manufacturer="Arduino (www.arduino.cc)",
            vid=0x2341,
            pid=0x0043,
            serial_number="8573",
        ),
        SimpleNamespace(
            device="/dev/ttyUSB0",
            description="CP2102 USB to UART Bridge Controller",
            manufacturer="Silicon Labs",
            vid=0x10C4,
            pid=0xEA60,
            serial_number="0001",
        ),
        SimpleNamespace(
            device="/dev/ttyACM1",
            description="USB JTAG/serial debug unit",
            manufacturer="Espressif",
            vid=0x303A,
            pid=0x1001,
            serial_number=None,
        ),
        SimpleNamespace(
            device="/dev/ttyS0",
            description="n/a",
            manufacturer=None,
            vid=None,
            pid=None,
            serial_number=None,
        ),
    ]
    opened = {"opened": False}

    def comports():
        return list(infos)

    monkeypatch.setattr(
        hardware, "_list_ports", SimpleNamespace(comports=comports)
    )
    monkeypatch.setattr(
        hardware,
        "_serial",
        SimpleNamespace(Serial=lambda **kwargs: opened.__setitem__("opened", True)),
    )
    response = client.get("/api/hardware/ports")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["pyserial"] is True
    assert body["hidden_legacy"] == 1
    assert "message" in body
    assert opened["opened"] is False
    assert [port["device"] for port in body["ports"]] == [
        "/dev/ttyACM0",
        "/dev/ttyACM1",
        "/dev/ttyUSB0",
    ]
    full = client.get("/api/hardware/ports", params={"include_legacy": "true"})
    assert full.status_code == 200
    assert [port["device"] for port in full.json()["ports"]] == [
        "/dev/ttyACM0",
        "/dev/ttyACM1",
        "/dev/ttyS0",
        "/dev/ttyUSB0",
    ]
    by_device = {port["device"]: port for port in full.json()["ports"]}
    assert set(by_device["/dev/ttyACM0"]) == {
        "device",
        "description",
        "manufacturer",
        "vid",
        "pid",
        "serial_number",
        "profile",
    }
    assert by_device["/dev/ttyACM0"]["profile"] == "uno"
    assert by_device["/dev/ttyACM0"]["vid"] == 0x2341
    assert by_device["/dev/ttyUSB0"]["profile"] == "esp32"
    assert by_device["/dev/ttyACM1"]["profile"] == "esp32"
    assert by_device["/dev/ttyS0"]["profile"] == "unknown"
    assert by_device["/dev/ttyS0"]["manufacturer"] is None
    assert by_device["/dev/ttyS0"]["vid"] is None
    assert by_device["/dev/ttyS0"]["pid"] is None
    assert by_device["/dev/ttyS0"]["serial_number"] is None


def test_ports_endpoint_when_pyserial_missing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hardware, "_list_ports", None)
    response = client.get("/api/hardware/ports")
    assert response.status_code == 200
    body = response.json()
    assert body["ports"] == []
    assert body["pyserial"] is False
    assert "pyserial" in body["message"]


def test_hardware_routes_are_wired_into_app(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hardware, "_list_ports", SimpleNamespace(comports=lambda: []))
    assert client.get("/api/hardware/ports").json() == {
        "ports": [],
        "pyserial": True,
        "hidden_legacy": 0,
    }
    missing = client.post(
        "/api/hardware/probe", json={"project_id": "missing", "port": "/dev/null"}
    )
    assert missing.status_code == 404
    assert missing.json()["error"] == "not_found"


def test_probe_success_and_comparison(
    client: TestClient,
    device_path: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _create_blink(client)
    handles = _install_fake(monkeypatch, _handler())
    response = client.post(
        "/api/hardware/probe",
        json={"project_id": project["id"], "port": device_path, "timeout_ms": 1000},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["port"] == device_path
    assert body["protocol"] == 1
    assert body["firmware"] == "bench-probe-test"
    assert body["board"] == "esp32-devkit"
    assert body["sampled_at"].endswith("Z")
    assert len(body["channels"]) == 5
    assert body["channels"][0] == {
        "id": "5v",
        "label": "Supply 5V",
        "role": "5v",
        "millivolts": 5010.0,
        "unit": "mV",
    }
    assert body["channels"][3]["digital"] is True

    expected = {entry["label"]: entry for entry in body["expected"]}
    assert set(expected) == {"5V", "3V3", "GND", "D13", "D1 anode"}
    assert expected["5V"]["millivolts"] == 5000.0
    assert expected["3V3"]["millivolts"] == 3300.0
    assert expected["GND"]["millivolts"] == 0.0
    assert expected["D13"]["millivolts"] == 5000.0
    assert 1800.0 <= expected["D1 anode"]["millivolts"] <= 1900.0

    assert body["summary"] == {
        "status": "ok",
        "ok": 5,
        "warn": 0,
        "error": 0,
        "matched": 5,
        "channels": 5,
        "expected": 5,
    }
    assert len(body["findings"]) == 5
    for finding in body["findings"]:
        assert finding["status"] == "ok"
        assert set(finding) == {
            "channel_id",
            "label",
            "role",
            "expected",
            "measured",
            "delta",
            "status",
            "suggestion",
        }

    assert len(handles) == 1
    handle = handles[0]
    assert handle.closed is True
    assert handle.reset_calls == 1
    assert handle.writes == [b"PING\n", b"SAMPLE\n"]
    assert handle.kwargs["port"] == device_path
    assert handle.kwargs["baudrate"] == 115200
    assert handle.kwargs["timeout"] <= 0.5


def test_probe_mismatch_findings_for_short_and_open(
    client: TestClient,
    device_path: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _create_blink(client)
    sample = _sample(
        [
            {"id": "5v", "label": "5V", "role": "5v", "millivolts": 0},
            {"id": "3v3", "label": "3V3", "role": "3v3", "millivolts": 3300},
            {"id": "gnd", "label": "GND", "role": "gnd", "millivolts": 2000},
            {
                "id": "d13",
                "label": "D13",
                "role": "digital",
                "millivolts": 0,
                "digital": False,
            },
            {"id": "led1", "label": "D1 anode", "role": "led", "millivolts": 0},
        ]
    )
    _install_fake(monkeypatch, _handler(sample=sample))
    response = client.post(
        "/api/hardware/probe",
        json={"project_id": project["id"], "port": device_path, "timeout_ms": 1000},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    findings = {finding["channel_id"]: finding for finding in body["findings"]}
    assert findings["5v"]["status"] == "error"
    assert findings["5v"]["expected"] == 5000.0
    assert findings["5v"]["measured"] == 0.0
    assert findings["5v"]["delta"] == -5000.0
    assert "5 V supply" in findings["5v"]["suggestion"]
    assert "short" in findings["5v"]["suggestion"]
    assert findings["d13"]["status"] == "error"
    assert "Expected high on D13" in findings["d13"]["suggestion"]
    assert findings["gnd"]["status"] == "error"
    assert "ground" in findings["gnd"]["suggestion"].lower()
    assert findings["led1"]["status"] == "error"
    assert "LED" in findings["led1"]["suggestion"]
    assert findings["3v3"]["status"] == "ok"
    assert body["summary"] == {
        "status": "error",
        "ok": 1,
        "warn": 0,
        "error": 4,
        "matched": 5,
        "channels": 5,
        "expected": 5,
    }


@pytest.mark.parametrize(
    ("pong_raw", "fragment"),
    [
        (b'{"type": "pong", "protocol": 1\n', "JSON"),
        (
            b'{"type": "pong", "protocol": 1, "firmware": "caf\xc3\xa9", '
            b'"board": "x", "channels": []}\n',
            "ASCII",
        ),
        (b'{"type": "sample", "protocol": 1, "channels": []}\n', "pong"),
        (
            b'{"type": "pong", "protocol": 2, "firmware": "f", "board": "b", '
            b'"channels": []}\n',
            "protocol",
        ),
        (b"boot one\nboot two\nboot three\n", "JSON"),
    ],
)
def test_probe_rejects_malformed_responses(
    client: TestClient,
    device_path: str,
    monkeypatch: pytest.MonkeyPatch,
    pong_raw: bytes,
    fragment: str,
) -> None:
    project = _create_blink(client)
    handles = _install_fake(monkeypatch, _handler(pong_raw=pong_raw))
    response = client.post(
        "/api/hardware/probe",
        json={"project_id": project["id"], "port": device_path, "timeout_ms": 500},
    )
    assert response.status_code == 502, response.text
    body = response.json()
    assert body["error"] == "probe_protocol_error"
    assert fragment in body["message"]
    assert len(handles) == 1
    assert handles[0].closed is True
    assert handles[0].writes == [b"PING\n"]


def test_probe_rejects_oversized_response_line(
    client: TestClient,
    device_path: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _create_blink(client)
    oversized = (
        b'{"type":"pong","protocol":1,"firmware":"'
        + b"a" * (hardware.MAX_LINE_BYTES + 100)
        + b'","board":"b","channels":[]}\n'
    )
    handles = _install_fake(monkeypatch, _handler(pong_raw=oversized))
    response = client.post(
        "/api/hardware/probe",
        json={"project_id": project["id"], "port": device_path, "timeout_ms": 500},
    )
    assert response.status_code == 502, response.text
    body = response.json()
    assert body["error"] == "probe_protocol_error"
    assert "exceeds" in body["message"]
    assert handles[0].closed is True


def test_probe_rejects_malformed_sample_response(
    client: TestClient,
    device_path: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _create_blink(client)
    bad_sample = (
        b'{"type":"sample","protocol":1,"channels":['
        b'{"id":"a","label":"A","role":"analog","millivolts":NaN}]}\n'
    )
    handles = _install_fake(monkeypatch, _handler(sample_raw=bad_sample))
    response = client.post(
        "/api/hardware/probe",
        json={"project_id": project["id"], "port": device_path, "timeout_ms": 500},
    )
    assert response.status_code == 502, response.text
    assert response.json()["error"] == "probe_protocol_error"
    assert handles[0].closed is True
    assert handles[0].writes == [b"PING\n", b"SAMPLE\n"]


def test_probe_skips_bounded_boot_noise(
    client: TestClient,
    device_path: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _create_blink(client)
    noisy_pong = b"ESP-ROM:esp32s3\nrst:0x1 (POWERON)\n" + _line(_pong())
    _install_fake(monkeypatch, _handler(pong_raw=noisy_pong))
    response = client.post(
        "/api/hardware/probe",
        json={"project_id": project["id"], "port": device_path, "timeout_ms": 500},
    )
    assert response.status_code == 200, response.text
    assert response.json()["summary"]["status"] == "ok"


def test_probe_timeout_closes_port(
    client: TestClient,
    device_path: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _create_blink(client)
    handles = _install_fake(monkeypatch, lambda data: b"")
    started = time.monotonic()
    response = client.post(
        "/api/hardware/probe",
        json={"project_id": project["id"], "port": device_path, "timeout_ms": 200},
    )
    elapsed = time.monotonic() - started
    assert response.status_code == 503, response.text
    body = response.json()
    assert body["error"] == "probe_timeout"
    assert "timeout" in body["message"]
    assert elapsed < 2.0
    assert handles[0].closed is True
    assert handles[0].writes == [b"PING\n"]


@pytest.mark.parametrize(
    "bad_port",
    [
        "ttyUSB0",
        "/dev/../etc/passwd",
        "/dev/ttyUSB0/../../etc/passwd",
        "/dev/./ttyUSB0",
        "/dev//ttyUSB0",
        "/dev/",
        "/dev/tty USB0",
        "/dev/ttyUSB0;reboot",
        "/tmp/ttyUSB0",
        "/dev/ttyUSB0\x00",
    ],
)
def test_probe_rejects_invalid_and_traversal_ports(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    bad_port: str,
) -> None:
    project = _create_blink(client)
    monkeypatch.setattr(hardware, "_serial", ForbiddenSerial())
    response = client.post(
        "/api/hardware/probe",
        json={"project_id": project["id"], "port": bad_port, "timeout_ms": 500},
    )
    assert response.status_code == 400, response.text
    assert response.json()["error"] == "invalid_port"


def test_probe_rejects_missing_device(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _create_blink(client)
    monkeypatch.setattr(hardware, "_serial", ForbiddenSerial())
    response = client.post(
        "/api/hardware/probe",
        json={
            "project_id": project["id"],
            "port": "/dev/padstack-test-missing-device",
            "timeout_ms": 500,
        },
    )
    assert response.status_code == 404, response.text
    body = response.json()
    assert body["error"] == "port_not_found"
    assert "not found" in body["message"]


def test_probe_missing_project_returns_404(
    client: TestClient, device_path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hardware, "_serial", ForbiddenSerial())
    response = client.post(
        "/api/hardware/probe",
        json={"project_id": "no-such-project", "port": device_path},
    )
    assert response.status_code == 404
    assert response.json()["error"] == "not_found"


@pytest.mark.parametrize(
    "overrides",
    [
        {"baud": 100},
        {"baud": 2000000},
        {"baud": True},
        {"timeout_ms": 10},
        {"timeout_ms": 9999},
    ],
)
def test_probe_validates_bounds(
    client: TestClient,
    device_path: str,
    monkeypatch: pytest.MonkeyPatch,
    overrides: dict[str, Any],
) -> None:
    project = _create_blink(client)
    monkeypatch.setattr(hardware, "_serial", ForbiddenSerial())
    payload = {"project_id": project["id"], "port": device_path}
    payload.update(overrides)
    response = client.post("/api/hardware/probe", json=payload)
    assert response.status_code == 400, response.text
    assert response.json()["error"] == "validation_error"


def test_probe_rejects_bad_json_and_missing_fields(
    client: TestClient, device_path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hardware, "_serial", ForbiddenSerial())
    bad_json = client.post(
        "/api/hardware/probe",
        content="{not json",
        headers={"Content-Type": "application/json"},
    )
    assert bad_json.status_code == 400
    assert bad_json.json()["error"] == "invalid_json"
    missing = client.post("/api/hardware/probe", json={"port": device_path})
    assert missing.status_code == 400
    assert missing.json()["error"] == "validation_error"


def test_probe_when_pyserial_missing(
    client: TestClient, device_path: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _create_blink(client)
    monkeypatch.setattr(hardware, "_serial", None)
    response = client.post(
        "/api/hardware/probe",
        json={"project_id": project["id"], "port": device_path, "timeout_ms": 500},
    )
    assert response.status_code == 503, response.text
    body = response.json()
    assert body["error"] == "serial_unavailable"
    assert "pyserial" in body["message"]


def test_build_expected_powered_and_unpowered(client: TestClient) -> None:
    project = _create_blink(client, power=True)
    entries = {entry["label"]: entry for entry in hardware.build_expected(project)}
    assert len(hardware.build_expected(project)) == 5
    assert entries["5V"]["role"] == "5v"
    assert entries["5V"]["millivolts"] == 5000.0
    assert entries["3V3"]["role"] == "3v3"
    assert entries["3V3"]["millivolts"] == 3300.0
    assert entries["GND"]["role"] == "gnd"
    assert entries["GND"]["millivolts"] == 0.0
    assert entries["D13"]["role"] == "digital"
    assert entries["D13"]["millivolts"] == 5000.0
    assert entries["D1 anode"]["role"] == "led"
    assert 1800.0 <= entries["D1 anode"]["millivolts"] <= 1900.0

    unpowered = copy.deepcopy(project)
    unpowered["bench"]["power"] = False
    off = {entry["label"]: entry for entry in hardware.build_expected(unpowered)}
    assert off["5V"]["millivolts"] == 0.0
    assert off["3V3"]["millivolts"] == 0.0
    assert off["D13"]["millivolts"] == 0.0
    assert "D1 anode" not in off


def test_compare_channels_unmatched_and_role_fallback() -> None:
    expected = [
        {
            "id": "e1",
            "label": "5V",
            "aliases": ["5V"],
            "role": "5v",
            "millivolts": 5000.0,
            "net": "n1",
            "tolerance_millivolts": 500.0,
        },
        {
            "id": "e2",
            "label": "D1 anode",
            "aliases": ["D1 anode"],
            "role": "led",
            "millivolts": 1800.0,
            "net": "n2",
            "tolerance_millivolts": 300.0,
        },
    ]
    channels = [
        {
            "id": "c1",
            "label": "probe one",
            "role": "5v",
            "millivolts": 5010.0,
            "unit": "mV",
        },
        {
            "id": "c2",
            "label": "aux",
            "role": "analog",
            "millivolts": 900.0,
            "unit": "mV",
        },
    ]
    findings, summary = hardware.compare_channels(channels, expected)
    by_label = {finding["label"]: finding for finding in findings}
    assert by_label["probe one"]["channel_id"] == "c1"
    assert by_label["probe one"]["status"] == "ok"
    assert by_label["probe one"]["delta"] == 10.0
    assert by_label["D1 anode"]["channel_id"] is None
    assert by_label["D1 anode"]["status"] == "warn"
    assert by_label["D1 anode"]["measured"] is None
    assert by_label["aux"]["expected"] is None
    assert by_label["aux"]["status"] == "warn"
    assert summary == {
        "status": "warn",
        "ok": 1,
        "warn": 2,
        "error": 0,
        "matched": 1,
        "channels": 2,
        "expected": 2,
    }


def test_probe_serializes_same_device(
    client: TestClient,
    device_path: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = _create_blink(client)
    state = {"active": 0, "peak": 0}
    guard = threading.Lock()
    pong_line = _line(_pong())
    sample_line = _line(_sample())

    def handle(data: bytes) -> bytes:
        command = data.decode("ascii", "replace").strip()
        if command == "PING":
            with guard:
                state["active"] += 1
                state["peak"] = max(state["peak"], state["active"])
            time.sleep(0.03)
            with guard:
                state["active"] -= 1
            return pong_line
        if command == "SAMPLE":
            return sample_line
        return b""

    _install_fake(monkeypatch, handle)
    results: list[dict[str, Any]] = []
    errors: list[BaseException] = []

    def run() -> None:
        try:
            results.append(hardware.probe_project(project, device_path, 115200, 1000))
        except BaseException as exc:  # pragma: no cover - surfaced in assertion
            errors.append(exc)

    threads = [threading.Thread(target=run) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5.0)
    assert errors == []
    assert len(results) == 2
    assert all(result["summary"]["status"] == "ok" for result in results)
    assert state["peak"] == 1


def test_probe_over_pty_with_responder(client: TestClient) -> None:
    master, slave = pty.openpty()
    path = os.ttyname(slave)
    stop = threading.Event()

    def responder() -> None:
        buffer = b""
        while not stop.is_set():
            ready, _, _ = select.select([master], [], [], 0.05)
            if not ready:
                continue
            try:
                chunk = os.read(master, 256)
            except OSError:
                break
            if not chunk:
                continue
            buffer += chunk
            while b"\n" in buffer:
                line, _, buffer = buffer.partition(b"\n")
                command = line.decode("ascii", "replace").strip()
                if command == "PING":
                    os.write(master, _line(_pong()))
                elif command == "SAMPLE":
                    os.write(master, _line(_sample()))

    thread = threading.Thread(target=responder, daemon=True)
    thread.start()
    try:
        project = _create_blink(client)
        response = client.post(
            "/api/hardware/probe",
            json={"project_id": project["id"], "port": path, "timeout_ms": 2000},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["port"] == path
        assert body["firmware"] == "bench-probe-test"
        assert body["summary"]["status"] == "ok"
    finally:
        stop.set()
        thread.join(timeout=1.0)
        os.close(master)
        os.close(slave)
