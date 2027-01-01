"""Catalog checks for the bench module JSON files.

Plain Python only; this test does not import the server module loader.
"""

import json
import re
from pathlib import Path

import pytest

MODULES_DIR = Path(__file__).resolve().parents[1] / "kassiter_server" / "modules"

REQUIRED_KEYS = {
    "id",
    "name",
    "short_name",
    "prefix",
    "category",
    "summary",
    "interface",
    "width_mm",
    "height_mm",
    "thickness_mm",
    "pcb_color",
    "logic_v",
    "inputs_5v_tolerant",
    "supply",
    "current_ma",
    "pins",
    "source",
    "source_urls",
}

CATEGORIES = {
    "Radio",
    "NFC/RFID",
    "Wireless",
    "Sensors",
    "Displays",
    "Actuators",
    "Storage & time",
    "Analog & IO",
}

USES = {"gnd", "supply", "input", "output", "bidirectional", "other"}

REQUIRED_24 = [
    "cc1101",
    "pn532",
    "rdm6300",
    "rc522",
    "nrf24l01",
    "hc-05",
    "neo-6m",
    "dht22",
    "ds18b20",
    "bmp280",
    "bh1750",
    "mpu6050",
    "mq-2",
    "ldr",
    "hc-sr04",
    "hc-sr501",
    "sg90",
    "ssd1306",
    "lcd1602-i2c",
    "tm1637",
    "relay-1ch",
    "ds3231",
    "microsd",
    "ads1115",
]

SLUG_RE = re.compile(r"^[a-z0-9-]+$")
PIN_NAME_RE = re.compile(r"^[A-Za-z0-9_+-]+$")
HEX_COLOUR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def load_modules():
    files = sorted(MODULES_DIR.glob("*.json"))
    assert files, f"no module JSON files in {MODULES_DIR}"
    loaded = {}
    for path in files:
        with path.open(encoding="utf-8") as fh:
            data = json.load(fh)
        loaded[path.stem] = data
    return loaded


MODULES = load_modules()


def test_required_module_ids_exist():
    for module_id in REQUIRED_24:
        assert module_id in MODULES, f"missing required module {module_id}"


def test_every_module_file_validates_schema():
    for stem, mod in MODULES.items():
        assert isinstance(mod, dict), stem
        missing = REQUIRED_KEYS - set(mod)
        assert not missing, f"{stem}: missing keys {sorted(missing)}"

        assert mod["id"] == stem, f"{stem}: id does not match filename"
        assert SLUG_RE.match(mod["id"]), f"{stem}: bad id"
        assert SLUG_RE.match(mod["prefix"]), f"{stem}: bad prefix"

        for key in ("name", "short_name", "category", "summary", "interface", "source"):
            assert isinstance(mod[key], str), f"{stem}: {key} must be a string"
            assert mod[key].strip(), f"{stem}: {key} is empty"

        assert mod["category"] in CATEGORIES, f"{stem}: bad category {mod['category']}"

        for key in ("width_mm", "height_mm", "thickness_mm"):
            assert isinstance(mod[key], (int, float)) and not isinstance(mod[key], bool), (
                f"{stem}: {key} must be a number"
            )
            assert mod[key] > 0, f"{stem}: {key} must be positive"

        assert isinstance(mod["pcb_color"], str) and HEX_COLOUR_RE.match(mod["pcb_color"]), (
            f"{stem}: pcb_color must be #rrggbb"
        )

        assert mod["logic_v"] in (3.3, 5.0), f"{stem}: logic_v must be 3.3 or 5.0"
        assert isinstance(mod["inputs_5v_tolerant"], bool), f"{stem}: inputs_5v_tolerant must be bool"

        supply = mod["supply"]
        assert isinstance(supply, dict), f"{stem}: supply must be an object"
        for key in ("min_v", "max_v", "nominal_v"):
            assert isinstance(supply.get(key), (int, float)) and not isinstance(
                supply.get(key), bool
            ), f"{stem}: supply.{key} must be a number"
        assert supply["min_v"] <= supply["nominal_v"] <= supply["max_v"], (
            f"{stem}: supply ordering invalid"
        )

        current = mod.get("current_ma")
        assert current is None or (
            isinstance(current, (int, float)) and not isinstance(current, bool) and current >= 0
        ), f"{stem}: current_ma must be a number or null"

        pins = mod["pins"]
        assert isinstance(pins, list) and len(pins) >= 2, f"{stem}: needs at least 2 pins"
        names = set()
        uses_found = set()
        for pin in pins:
            assert isinstance(pin, dict), f"{stem}: pin must be an object"
            for key in ("name", "x_mm", "y_mm", "use", "role"):
                assert key in pin, f"{stem}: pin missing {key}"
            name = pin["name"]
            assert isinstance(name, str) and PIN_NAME_RE.match(name), (
                f"{stem}: bad pin name {name!r}"
            )
            assert name not in names, f"{stem}: duplicate pin name {name}"
            names.add(name)

            if "label" in pin:
                assert isinstance(pin["label"], str) and pin["label"].strip(), (
                    f"{stem}: bad label on {name}"
                )
            assert isinstance(pin["role"], str) and pin["role"].strip(), (
                f"{stem}: empty role on {name}"
            )
            assert pin["use"] in USES, f"{stem}: bad use on {name}"
            uses_found.add(pin["use"])

            for key, limit in (("x_mm", mod["width_mm"]), ("y_mm", mod["height_mm"])):
                value = pin[key]
                assert isinstance(value, (int, float)) and not isinstance(value, bool), (
                    f"{stem}: {name} {key} must be a number"
                )
                assert 0 <= value <= limit, f"{stem}: {name} outside outline ({key}={value})"

        assert "supply" in uses_found, f"{stem}: no supply pin"
        assert "gnd" in uses_found, f"{stem}: no gnd pin"

        urls = mod["source_urls"]
        assert isinstance(urls, list) and urls, f"{stem}: source_urls must be a non-empty list"
        for url in urls:
            assert isinstance(url, str) and url.startswith(("http://", "https://")), (
                f"{stem}: bad source URL {url!r}"
            )

        if "notes" in mod:
            assert isinstance(mod["notes"], list), f"{stem}: notes must be a list"
            for note in mod["notes"]:
                assert isinstance(note, str) and note.strip(), f"{stem}: empty note"


def test_unique_ids_and_prefixes():
    ids = [m["id"] for m in MODULES.values()]
    prefixes = [m["prefix"] for m in MODULES.values()]
    assert len(ids) == len(set(ids)), "duplicate module ids"
    assert len(prefixes) == len(set(prefixes)), "duplicate module prefixes"


def test_cc1101_facts():
    mod = MODULES["cc1101"]
    assert mod["supply"]["max_v"] <= 3.6
    assert mod["logic_v"] == 3.3
    assert mod["inputs_5v_tolerant"] is False
    assert len(mod["pins"]) == 8
    assert any("5 V" in note or "5V" in note for note in mod.get("notes", []))


def test_pn532_facts():
    mod = MODULES["pn532"]
    names = {pin["name"] for pin in mod["pins"]}
    assert {"SDA", "SCL", "SCK", "MISO", "MOSI", "SS"} <= names


def test_rdm6300_facts():
    mod = MODULES["rdm6300"]
    assert mod["supply"]["nominal_v"] == 5.0
    assert mod["logic_v"] == 5.0
    uses = {pin["name"]: pin["use"] for pin in mod["pins"]}
    assert uses["TX"] == "output"
    assert {"ANT1", "ANT2"} <= set(uses)


def test_nrf24_facts():
    mod = MODULES["nrf24l01"]
    assert mod["supply"]["max_v"] <= 3.6
    assert mod["logic_v"] == 3.3
    assert len(mod["pins"]) == 8


def test_hc05_facts():
    mod = MODULES["hc-05"]
    assert mod["logic_v"] == 3.3
    assert mod["supply"]["max_v"] > 5.0
    assert mod["inputs_5v_tolerant"] is False


def test_mq2_facts():
    mod = MODULES["mq-2"]
    assert mod["supply"]["nominal_v"] == 5.0
    assert {"VCC", "GND", "DO", "AO"} <= {pin["name"] for pin in mod["pins"]}


def test_sg90_facts():
    mod = MODULES["sg90"]
    pins = {pin["name"]: pin for pin in mod["pins"]}
    assert "PWM" in pins
    assert pins["PWM"]["use"] == "input"
    assert mod["supply"]["nominal_v"] == 5.0


def test_all_pins_are_unique_within_each_module():
    for stem, mod in MODULES.items():
        names = [pin["name"] for pin in mod["pins"]]
        assert len(names) == len(set(names)), f"{stem}: duplicate pin names"
