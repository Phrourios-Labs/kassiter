"""Serial bench-probe protocol and project comparison for Kassiter."""

from __future__ import annotations

import json
import math
import os
import re
import stat
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .boards import BOARD_TEMPLATES, pin_anchor
from .circuit import LED_SERIES_OHMS, analyze_project

try:
    import serial as _serial
except ImportError:  # pragma: no cover - replaced in tests
    _serial = None

try:
    from serial.tools import list_ports as _list_ports
except ImportError:  # pragma: no cover - replaced in tests
    _list_ports = None

PROTOCOL_VERSION = 1
DEFAULT_BAUD = 115200
MIN_BAUD = 300
MAX_BAUD = 921600
DEFAULT_TIMEOUT_MS = 1500
MIN_TIMEOUT_MS = 200
MAX_TIMEOUT_MS = 5000
MAX_LINE_BYTES = 2048
MAX_CHANNELS = 32
MAX_RESPONSE_LINES = 8
MAX_NOISE_LINES = 2
MAX_TEXT_LENGTH = 64
MAX_ROLE_LENGTH = 32
MAX_UNIT_LENGTH = 16
MAX_NOTE_LENGTH = 240
MIN_MILLIVOLTS = -5000.0
MAX_MILLIVOLTS = 100000.0
WARN_TOLERANCE_FACTOR = 4.0
SERIAL_READ_TIMEOUT_S = 0.05
SERIAL_WRITE_TIMEOUT_S = 0.5

_SAFE_PORT_RE = re.compile(r"^/dev/(?:[A-Za-z0-9._+-]+/)*[A-Za-z0-9._+-]+$")
_ARDUINO_VIDS = frozenset({0x2341, 0x2A03})
_ESP32_VIDS = frozenset({0x303A})
_PICO_VIDS = frozenset({0x2E8A})
_CP210X = (0x10C4, 0xEA60)


class HardwareError(Exception):
    """Base class for hardware bridge errors."""


class InvalidPortError(HardwareError):
    """The requested serial device path is unsafe or malformed."""


class PortNotFoundError(HardwareError):
    """The serial device does not exist or is not a character device."""


class HardwareValidationError(HardwareError):
    """A request parameter is outside its allowed range."""


class PyserialUnavailableError(HardwareError):
    """pyserial is not importable on the server."""


class SerialOpenError(HardwareError):
    """pyserial could not open the device."""


class SerialIOError(HardwareError):
    """A serial read or write failed."""


class ProbeTimeoutError(HardwareError):
    """The device did not answer within the timeout."""


class ProbeProtocolError(HardwareError):
    """The device replied with malformed, oversized or unexpected data."""


_locks_guard = threading.Lock()
_device_locks: dict[str, threading.Lock] = {}


def _device_lock(device: str) -> threading.Lock:
    with _locks_guard:
        lock = _device_locks.get(device)
        if lock is None:
            lock = threading.Lock()
            _device_locks[device] = lock
        return lock


def _suggest_profile(
    device: str,
    description: str,
    manufacturer: str | None,
    vid: int | None,
    pid: int | None,
) -> str:
    text = " ".join(part for part in (device, description, manufacturer) if part).lower()
    if "esp32" in text or vid in _ESP32_VIDS or (vid, pid) == _CP210X:
        return "esp32"
    if "pico" in text or "raspberry" in text or vid in _PICO_VIDS:
        return "pico"
    if "arduino" in text or "uno" in text or vid in _ARDUINO_VIDS:
        return "uno"
    return "unknown"


def _is_legacy_port(port: dict[str, Any]) -> bool:
    return (
        bool(re.fullmatch(r"/dev/ttyS\d+", port["device"]))
        and port["description"].strip().lower() in ("", "n/a")
        and port["vid"] is None
        and port["pid"] is None
    )


def _normalized_port(info: Any) -> dict[str, Any]:
    raw_device = getattr(info, "device", None)
    device = raw_device if isinstance(raw_device, str) else ("" if raw_device is None else str(raw_device))
    raw_description = getattr(info, "description", None)
    description = (
        raw_description
        if isinstance(raw_description, str)
        else ("" if raw_description is None else str(raw_description))
    )
    manufacturer = getattr(info, "manufacturer", None)
    if not isinstance(manufacturer, str):
        manufacturer = None
    serial_number = getattr(info, "serial_number", None)
    if not isinstance(serial_number, str):
        serial_number = None
    vid = getattr(info, "vid", None)
    if isinstance(vid, bool) or not isinstance(vid, int):
        vid = None
    pid = getattr(info, "pid", None)
    if isinstance(pid, bool) or not isinstance(pid, int):
        pid = None
    return {
        "device": device,
        "description": description,
        "manufacturer": manufacturer,
        "vid": vid,
        "pid": pid,
        "serial_number": serial_number,
        "profile": _suggest_profile(device, description, manufacturer, vid, pid),
    }


def _all_serial_ports() -> list[dict[str, Any]]:
    if _list_ports is None:
        return []
    ports = [_normalized_port(info) for info in _list_ports.comports()]
    ports.sort(key=lambda item: item["device"])
    return ports


def list_serial_ports(include_legacy: bool = False) -> list[dict[str, Any]]:
    ports = _all_serial_ports()
    if include_legacy:
        return ports
    return [port for port in ports if not _is_legacy_port(port)]


def ports_payload(include_legacy: bool = False) -> dict[str, Any]:
    if _list_ports is None:
        return {
            "ports": [],
            "pyserial": False,
            "hidden_legacy": 0,
            "message": "pyserial is not available on the server; install pyserial to scan serial ports.",
        }
    try:
        all_ports = _all_serial_ports()
        legacy = [port for port in all_ports if _is_legacy_port(port)]
        ports = all_ports if include_legacy else [
            port for port in all_ports if not _is_legacy_port(port)
        ]
    except Exception as exc:  # pragma: no cover - defensive around host libraries
        return {
            "ports": [],
            "pyserial": True,
            "hidden_legacy": 0,
            "message": f"Serial port scan failed: {exc}",
        }
    hidden = 0 if include_legacy else len(legacy)
    payload: dict[str, Any] = {
        "ports": ports,
        "pyserial": True,
        "hidden_legacy": hidden,
    }
    if hidden:
        payload["message"] = (
            f"{hidden} built-in serial port{'s' if hidden != 1 else ''} hidden. "
            "Use include_legacy=1 to list them."
        )
    return payload


def _check_int(value: Any, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise HardwareValidationError(f"{name} must be an integer.")
    if value < low or value > high:
        raise HardwareValidationError(f"{name} must be between {low} and {high}.")
    return value


def validate_baud(baud: Any) -> int:
    return _check_int(baud, "baud", MIN_BAUD, MAX_BAUD)


def validate_timeout_ms(timeout_ms: Any) -> int:
    return _check_int(timeout_ms, "timeout_ms", MIN_TIMEOUT_MS, MAX_TIMEOUT_MS)


def validate_port(port: Any) -> str:
    if not isinstance(port, str) or not port or len(port) > 200 or "\x00" in port:
        raise InvalidPortError("Serial port must be a short /dev device path.")
    if not _SAFE_PORT_RE.fullmatch(port):
        raise InvalidPortError("Serial port must be an absolute /dev device path.")
    if any(part in (".", "..") for part in port.split("/")[2:]):
        raise InvalidPortError("Serial port path must not contain . or .. segments.")
    try:
        resolved = Path(port).resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise PortNotFoundError(f"Serial port is not accessible: {port}") from exc
    try:
        resolved.relative_to(Path("/dev"))
    except ValueError as exc:
        raise InvalidPortError("Serial port path must stay inside /dev.") from exc
    try:
        info = os.stat(resolved)
    except FileNotFoundError as exc:
        raise PortNotFoundError(f"Serial port not found: {port}") from exc
    except OSError as exc:
        raise PortNotFoundError(f"Serial port is not accessible: {port}") from exc
    if not stat.S_ISCHR(info.st_mode):
        raise PortNotFoundError(f"Path is not a serial device: {port}")
    return str(resolved)


def _clean_text(value: Any, field: str, max_length: int) -> str:
    if not isinstance(value, str):
        raise ProbeProtocolError(f"{field} must be a string.")
    text = value.strip()
    if not text:
        raise ProbeProtocolError(f"{field} must not be empty.")
    if len(text) > max_length:
        raise ProbeProtocolError(f"{field} exceeds {max_length} characters.")
    if any(ord(ch) < 32 or ord(ch) > 126 for ch in text):
        raise ProbeProtocolError(f"{field} must contain printable ASCII only.")
    return text


def _clean_optional_text(value: Any, field: str, max_length: int) -> str | None:
    if value is None:
        return None
    return _clean_text(value, field, max_length)


def _check_protocol(payload: dict[str, Any]) -> None:
    protocol = payload.get("protocol")
    if isinstance(protocol, bool) or not isinstance(protocol, int) or protocol != PROTOCOL_VERSION:
        raise ProbeProtocolError(f"Unsupported protocol version: {protocol!r}.")


def _validate_descriptors(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        raise ProbeProtocolError("channels must be a list.")
    if len(raw) > MAX_CHANNELS:
        raise ProbeProtocolError(f"channels exceeds the limit of {MAX_CHANNELS}.")
    descriptors: list[dict[str, str]] = []
    for index, item in enumerate(raw):
        prefix = f"channels[{index}]"
        if not isinstance(item, dict):
            raise ProbeProtocolError(f"{prefix} must be an object.")
        descriptor = {
            "id": _clean_text(item.get("id"), f"{prefix}.id", MAX_TEXT_LENGTH),
            "label": _clean_text(item.get("label"), f"{prefix}.label", MAX_TEXT_LENGTH),
            "role": _clean_text(item.get("role"), f"{prefix}.role", MAX_ROLE_LENGTH),
        }
        unit = _clean_optional_text(item.get("unit"), f"{prefix}.unit", MAX_UNIT_LENGTH)
        if unit:
            descriptor["unit"] = unit
        descriptors.append(descriptor)
    return descriptors


def _validate_pong(payload: dict[str, Any]) -> dict[str, Any]:
    _check_protocol(payload)
    return {
        "type": "pong",
        "protocol": PROTOCOL_VERSION,
        "firmware": _clean_text(payload.get("firmware"), "firmware", MAX_TEXT_LENGTH),
        "board": _clean_text(payload.get("board"), "board", MAX_TEXT_LENGTH),
        "channels": _validate_descriptors(payload.get("channels")),
    }


def _validate_sample(payload: dict[str, Any]) -> dict[str, Any]:
    _check_protocol(payload)
    raw_channels = payload.get("channels")
    if not isinstance(raw_channels, list):
        raise ProbeProtocolError("channels must be a list.")
    if len(raw_channels) > MAX_CHANNELS:
        raise ProbeProtocolError(f"channels exceeds the limit of {MAX_CHANNELS}.")
    channels: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(raw_channels):
        prefix = f"channels[{index}]"
        if not isinstance(item, dict):
            raise ProbeProtocolError(f"{prefix} must be an object.")
        channel_id = _clean_text(item.get("id"), f"{prefix}.id", MAX_TEXT_LENGTH)
        if channel_id in seen_ids:
            raise ProbeProtocolError(f"Duplicate channel id: {channel_id!r}.")
        seen_ids.add(channel_id)
        label = _clean_text(item.get("label"), f"{prefix}.label", MAX_TEXT_LENGTH)
        role = _clean_text(item.get("role"), f"{prefix}.role", MAX_ROLE_LENGTH)
        raw_mv = item.get("millivolts")
        if isinstance(raw_mv, bool) or not isinstance(raw_mv, (int, float)):
            raise ProbeProtocolError(f"{prefix}.millivolts must be a number.")
        millivolts = float(raw_mv)
        if (
            not math.isfinite(millivolts)
            or millivolts < MIN_MILLIVOLTS
            or millivolts > MAX_MILLIVOLTS
        ):
            raise ProbeProtocolError(f"{prefix}.millivolts is outside the supported range.")
        channel: dict[str, Any] = {
            "id": channel_id,
            "label": label,
            "role": role,
            "millivolts": round(millivolts, 1),
        }
        raw_digital = item.get("digital")
        if raw_digital is not None:
            if isinstance(raw_digital, bool):
                channel["digital"] = raw_digital
            elif isinstance(raw_digital, int) and raw_digital in (0, 1):
                channel["digital"] = bool(raw_digital)
            else:
                raise ProbeProtocolError(f"{prefix}.digital must be a boolean.")
        unit = _clean_optional_text(item.get("unit"), f"{prefix}.unit", MAX_UNIT_LENGTH)
        channel["unit"] = unit or "mV"
        channels.append(channel)
    result: dict[str, Any] = {
        "type": "sample",
        "protocol": PROTOCOL_VERSION,
        "channels": channels,
    }
    note = _clean_optional_text(payload.get("note"), "note", MAX_NOTE_LENGTH)
    if note:
        result["note"] = note
    return result


def _open_serial(device: str, baud: int) -> Any:
    if _serial is None:
        raise PyserialUnavailableError("pyserial is not available on the server.")
    try:
        handle = _serial.Serial(
            port=device,
            baudrate=baud,
            timeout=SERIAL_READ_TIMEOUT_S,
            write_timeout=SERIAL_WRITE_TIMEOUT_S,
            xonxoff=False,
            rtscts=False,
            dsrdtr=False,
        )
    except Exception as exc:
        raise SerialOpenError(f"Could not open {device}: {exc}") from exc
    for attribute in ("dtr", "rts"):
        try:
            setattr(handle, attribute, False)
        except Exception:
            pass
    try:
        handle.reset_input_buffer()
    except Exception:
        pass
    return handle


def _write_command(handle: Any, command: str) -> None:
    data = command.encode("ascii") + b"\n"
    try:
        handle.write(data)
        handle.flush()
    except Exception as exc:
        raise SerialIOError(f"Serial write failed: {exc}") from exc


def _read_line(handle: Any, deadline: float, max_bytes: int) -> bytes:
    buffer = bytearray()
    while True:
        if time.monotonic() >= deadline:
            raise ProbeTimeoutError("No response from the device within the timeout.")
        remaining = max_bytes + 1 - len(buffer)
        try:
            chunk = handle.readline(remaining)
        except Exception as exc:
            raise SerialIOError(f"Serial read failed: {exc}") from exc
        if not chunk:
            continue
        if not isinstance(chunk, (bytes, bytearray)):
            raise ProbeProtocolError("Serial port returned non-bytes data.")
        buffer.extend(chunk)
        if len(buffer) > max_bytes:
            raise ProbeProtocolError(
                f"Device response line exceeds the {max_bytes}-byte limit."
            )
        newline = buffer.find(b"\n")
        if newline != -1:
            return bytes(buffer[:newline])


def _read_json_response(handle: Any, expected_type: str, timeout_ms: int) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_ms / 1000.0
    noise_lines = 0
    lines_seen = 0
    while True:
        raw = _read_line(handle, deadline, MAX_LINE_BYTES)
        lines_seen += 1
        if lines_seen > MAX_RESPONSE_LINES:
            raise ProbeProtocolError("Device sent too many lines for one command.")
        try:
            text = raw.decode("ascii")
        except UnicodeDecodeError as exc:
            raise ProbeProtocolError("Device response is not ASCII.") from exc
        text = text.strip()
        if not text:
            continue
        if not text.startswith("{"):
            if noise_lines < MAX_NOISE_LINES:
                noise_lines += 1
                continue
            raise ProbeProtocolError("Device response is not a JSON object.")
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ProbeProtocolError(f"Device response is not valid JSON: {exc.msg}.") from exc
        if not isinstance(parsed, dict):
            raise ProbeProtocolError("Device response must be a JSON object.")
        if parsed.get("type") != expected_type:
            raise ProbeProtocolError(
                f"Expected a {expected_type} response, got {parsed.get('type')!r}."
            )
        return parsed


def _run_session(
    device: str, baud: int, timeout_ms: int
) -> tuple[dict[str, Any], dict[str, Any]]:
    handle = _open_serial(device, baud)
    try:
        _write_command(handle, "PING")
        pong = _validate_pong(_read_json_response(handle, "pong", timeout_ms))
        _write_command(handle, "SAMPLE")
        sample = _validate_sample(_read_json_response(handle, "sample", timeout_ms))
        return pong, sample
    finally:
        try:
            handle.close()
        except Exception:
            pass


def _tolerance_mv(millivolts: float) -> float:
    return float(max(300, int(round(abs(millivolts) * 0.10 / 10.0)) * 10))


def build_expected(project: dict[str, Any]) -> list[dict[str, Any]]:
    analysis = analyze_project(project)
    net_of = analysis["net_of"]
    powered = bool(analysis["powered"])
    boards: list[tuple[str, Any]] = []
    raw_boards = project.get("boards")
    if isinstance(raw_boards, list):
        for board in raw_boards:
            if not isinstance(board, dict):
                continue
            board_id = board.get("id")
            template_id = board.get("template")
            if not isinstance(board_id, str) or not isinstance(template_id, str):
                continue
            template = BOARD_TEMPLATES.get(template_id)
            if template is not None:
                boards.append((board_id, template))
    bench = project.get("bench")
    if not isinstance(bench, dict):
        bench = {}
    outputs = bench.get("outputs")
    if not isinstance(outputs, dict):
        outputs = {}
    multiple = len(boards) > 1
    entries: list[dict[str, Any]] = []
    by_net: dict[str, list[dict[str, Any]]] = {}

    def add_net(
        net_id: str | None,
        *,
        entry_id: str,
        label: str,
        role: str,
        millivolts: float,
        aliases: list[str],
    ) -> None:
        if net_id is None:
            return
        mv = round(float(millivolts), 1)
        clean_aliases: list[str] = []
        for alias in [label, entry_id, *aliases]:
            if alias and alias not in clean_aliases:
                clean_aliases.append(alias)
        for existing in by_net.get(net_id, []):
            if abs(existing["millivolts"] - mv) < 0.05:
                for alias in clean_aliases:
                    if alias not in existing["aliases"]:
                        existing["aliases"].append(alias)
                return
        entry = {
            "id": entry_id,
            "label": label,
            "aliases": clean_aliases,
            "role": role,
            "millivolts": mv,
            "net": net_id,
            "tolerance_millivolts": _tolerance_mv(mv),
        }
        entries.append(entry)
        by_net.setdefault(net_id, []).append(entry)

    def add_anchor(anchor: str, **fields: Any) -> None:
        add_net(net_of.get(anchor), **fields)

    for board_id, template in boards:
        for pin, supply in template["supply_pins"].items():
            role = "5v" if pin in ("5V", "VBUS") else "3v3" if pin == "3V3" else "supply"
            label = pin if not multiple else f"{pin} {board_id}"
            mv = float(supply["voltage"]) * 1000.0 if powered else 0.0
            add_anchor(
                pin_anchor(board_id, pin),
                entry_id=f"{board_id}:{pin}",
                label=label,
                role=role,
                millivolts=mv,
                aliases=[pin, board_id],
            )
        for pin in sorted(template["gnd_pins"]):
            label = "GND" if not multiple else f"GND {board_id}"
            add_anchor(
                pin_anchor(board_id, pin),
                entry_id=f"{board_id}:{pin}",
                label=label,
                role="gnd",
                millivolts=0.0,
                aliases=["GND", pin, board_id],
            )
        for pin in template["output_pins"]:
            state = outputs.get(pin)
            if state not in ("high", "low"):
                continue
            mv = (template["logic_v"] * 1000.0 if state == "high" else 0.0) if powered else 0.0
            label = pin if not multiple else f"{pin} {board_id}"
            add_anchor(
                pin_anchor(board_id, pin),
                entry_id=f"{board_id}:{pin}",
                label=label,
                role="digital",
                millivolts=mv,
                aliases=[pin, board_id],
            )

    parts_by_id: dict[str, dict[str, Any]] = {}
    raw_parts = project.get("parts")
    if isinstance(raw_parts, list):
        for part in raw_parts:
            if isinstance(part, dict) and isinstance(part.get("id"), str):
                parts_by_id[part["id"]] = part
    for led in analysis["leds"]:
        if not led.get("on"):
            continue
        part = parts_by_id.get(led["part_id"])
        if not part or part.get("kind") != "led":
            continue
        pins = part.get("pins")
        if not isinstance(pins, dict):
            continue
        anode_anchor = pins.get("anode")
        cathode_anchor = pins.get("cathode")
        if not isinstance(anode_anchor, str) or not isinstance(cathode_anchor, str):
            continue
        anode_net = net_of.get(anode_anchor)
        cathode_net = net_of.get(cathode_anchor)
        if not anode_net or not cathode_net:
            continue
        vdiff_mv = (
            float(led.get("vf", 0.0)) * 1000.0
            + (float(led.get("current_ma", 0.0)) / 1000.0) * LED_SERIES_OHMS * 1000.0
        )
        anode_entries = by_net.get(anode_net, [])
        cathode_entries = by_net.get(cathode_net, [])
        name = str(led.get("name") or led["part_id"])
        part_id = str(led["part_id"])
        if cathode_entries and not anode_entries:
            add_net(
                anode_net,
                entry_id=f"led:{part_id}:anode",
                label=f"{name} anode",
                role="led",
                millivolts=cathode_entries[0]["millivolts"] + vdiff_mv,
                aliases=[f"{part_id} anode"],
            )
        elif anode_entries and not cathode_entries:
            add_net(
                cathode_net,
                entry_id=f"led:{part_id}:cathode",
                label=f"{name} cathode",
                role="led",
                millivolts=anode_entries[0]["millivolts"] - vdiff_mv,
                aliases=[f"{part_id} cathode"],
            )
    return entries


def _normalize_token(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value).lower())


def _match_channels(
    channels: list[dict[str, Any]], expected: list[dict[str, Any]]
) -> dict[int, int]:
    pairs: dict[int, int] = {}
    used_channels: set[int] = set()

    def claim(expected_index: int, channel_index: int) -> None:
        pairs[expected_index] = channel_index
        used_channels.add(channel_index)

    for expected_index, entry in enumerate(expected):
        keys = {
            _normalize_token(value)
            for value in [entry["id"], entry["label"], *entry.get("aliases", [])]
        }
        keys.discard("")
        for channel_index, channel in enumerate(channels):
            if channel_index in used_channels:
                continue
            tokens = {
                _normalize_token(channel.get("id", "")),
                _normalize_token(channel.get("label", "")),
            }
            tokens.discard("")
            if keys & tokens:
                claim(expected_index, channel_index)
                break

    for expected_index, entry in enumerate(expected):
        if expected_index in pairs:
            continue
        keys = {
            _normalize_token(value)
            for value in [entry["id"], entry["label"], *entry.get("aliases", [])]
        }
        keys = {key for key in keys if len(key) >= 2}
        for channel_index, channel in enumerate(channels):
            if channel_index in used_channels:
                continue
            tokens = {
                _normalize_token(channel.get("id", "")),
                _normalize_token(channel.get("label", "")),
            }
            matched = False
            for token in tokens:
                if len(token) < 3:
                    continue
                for key in keys:
                    if len(token) > len(key) and key in token:
                        matched = True
                        break
                if matched:
                    break
            if matched:
                claim(expected_index, channel_index)
                break

    for expected_index, entry in enumerate(expected):
        if expected_index in pairs:
            continue
        role = _normalize_token(entry.get("role", ""))
        if not role:
            continue
        same_role_expected = [
            index
            for index, item in enumerate(expected)
            if index not in pairs and _normalize_token(item.get("role", "")) == role
        ]
        if len(same_role_expected) != 1:
            continue
        candidates = [
            index
            for index, channel in enumerate(channels)
            if index not in used_channels and _normalize_token(channel.get("role", "")) == role
        ]
        if len(candidates) == 1:
            claim(expected_index, candidates[0])
    return pairs


def _format_volts(millivolts: float) -> str:
    return f"{millivolts / 1000.0:.2f} V"


def _suggestion(
    entry: dict[str, Any], measured: float, delta: float, status: str
) -> str:
    if status == "ok":
        return "Within tolerance of the saved project."
    expected_mv = float(entry["millivolts"])
    label = entry["label"]
    role = entry.get("role", "other")
    expected_text = _format_volts(expected_mv)
    measured_text = _format_volts(measured)
    if role == "5v":
        return (
            f"Expected {expected_text}, measured {measured_text}. "
            "Check the 5 V supply, the power switch and for a short to ground."
        )
    if role == "3v3":
        return (
            f"Expected {expected_text}, measured {measured_text}. "
            "Check the 3.3 V regulator and its ground connection."
        )
    if role == "gnd":
        return (
            f"Expected {expected_text} on ground, measured {measured_text}. "
            "Check the ground lead and common ground."
        )
    if role == "digital":
        if expected_mv > 1000.0:
            return (
                f"Expected high on {label} ({expected_text}), measured {measured_text}. "
                "Check the output state, sketch and wiring."
            )
        return (
            f"Expected low on {label} ({expected_text}), measured {measured_text}. "
            "Check the output state, sketch and wiring, or for a short to a supply."
        )
    if role == "led":
        return (
            f"Expected {expected_text} at {label}, measured {measured_text}. "
            "Check LED orientation, the series resistor and the connections."
        )
    if role == "supply":
        return (
            f"Expected {expected_text}, measured {measured_text}. "
            f"Check the supply and wiring for {label}."
        )
    return (
        f"Expected {expected_text}, measured {measured_text} "
        f"({delta / 1000.0:+.2f} V). Check the probe connection and the saved project."
    )


def compare_channels(
    channels: list[dict[str, Any]], expected: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    pairs = _match_channels(channels, expected)
    matched_channels = set(pairs.values())
    findings: list[dict[str, Any]] = []
    for expected_index, entry in enumerate(expected):
        expected_mv = float(entry["millivolts"])
        if expected_index in pairs:
            channel = channels[pairs[expected_index]]
            measured = float(channel["millivolts"])
            delta = round(measured - expected_mv, 1)
            tolerance = float(
                entry.get("tolerance_millivolts", _tolerance_mv(expected_mv))
            )
            if abs(delta) <= tolerance:
                status = "ok"
            elif abs(delta) <= tolerance * WARN_TOLERANCE_FACTOR:
                status = "warn"
            else:
                status = "error"
            findings.append(
                {
                    "channel_id": channel["id"],
                    "label": channel["label"],
                    "role": entry.get("role", "other"),
                    "expected": round(expected_mv, 1),
                    "measured": round(measured, 1),
                    "delta": delta,
                    "status": status,
                    "suggestion": _suggestion(entry, measured, delta, status),
                }
            )
        else:
            findings.append(
                {
                    "channel_id": None,
                    "label": entry["label"],
                    "role": entry.get("role", "other"),
                    "expected": round(expected_mv, 1),
                    "measured": None,
                    "delta": None,
                    "status": "warn",
                    "suggestion": (
                        f"No channel reported {entry['label']}. Connect a probe channel "
                        f"and label it {entry['label']}."
                    ),
                }
            )
    for channel_index, channel in enumerate(channels):
        if channel_index in matched_channels:
            continue
        findings.append(
            {
                "channel_id": channel["id"],
                "label": channel["label"],
                "role": channel.get("role", "other"),
                "expected": None,
                "measured": round(float(channel["millivolts"]), 1),
                "delta": None,
                "status": "warn",
                "suggestion": (
                    "No matching expected net in the saved project. Label this channel "
                    "with a net name such as 5V, 3V3, GND, D13 or a LED name."
                ),
            }
        )
    counts = {"ok": 0, "warn": 0, "error": 0}
    for finding in findings:
        counts[finding["status"]] += 1
    status = "error" if counts["error"] else "warn" if counts["warn"] else "ok"
    summary = {
        "status": status,
        "ok": counts["ok"],
        "warn": counts["warn"],
        "error": counts["error"],
        "matched": len(pairs),
        "channels": len(channels),
        "expected": len(expected),
    }
    return findings, summary


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def probe_project(
    project: dict[str, Any],
    port: str,
    baud: int = DEFAULT_BAUD,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
) -> dict[str, Any]:
    baud = validate_baud(baud)
    timeout_ms = validate_timeout_ms(timeout_ms)
    device = validate_port(port)
    expected = build_expected(project)
    with _device_lock(device):
        pong, sample = _run_session(device, baud, timeout_ms)
    channels = sample["channels"]
    findings, summary = compare_channels(channels, expected)
    return {
        "port": port,
        "protocol": PROTOCOL_VERSION,
        "firmware": pong["firmware"],
        "board": pong["board"],
        "sampled_at": _utc_now(),
        "channels": channels,
        "expected": expected,
        "findings": findings,
        "summary": summary,
    }
