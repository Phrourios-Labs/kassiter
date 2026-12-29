#!/usr/bin/env python3
"""Generate the built-in ATmega328P Blink Intel HEX in web/src/firmware.ts.

The local LLVM tools can assemble and compile for AVR, but there is no AVR
linker (no ld.lld or avr-ld), and llvm-mc leaves PC-relative branches as
relocations in the object file. This script encodes the 18 instructions from
blink.S directly and writes the checked-in Intel HEX block.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TARGET = HERE.parent / "firmware.ts"
BEGIN = "// BEGIN GENERATED BLINK HEX"
END = "// END GENERATED BLINK HEX"


def ldi(rd: int, k: int) -> int:
    assert 16 <= rd <= 31 and 0 <= k <= 0xFF
    return 0xE000 | ((k & 0xF0) << 4) | ((rd - 16) << 4) | (k & 0x0F)


def subi(rd: int, k: int) -> int:
    assert 16 <= rd <= 31 and 0 <= k <= 0xFF
    return 0x5000 | ((k & 0xF0) << 4) | ((rd - 16) << 4) | (k & 0x0F)


def sbci(rd: int, k: int) -> int:
    assert 16 <= rd <= 31 and 0 <= k <= 0xFF
    return 0x4000 | ((k & 0xF0) << 4) | ((rd - 16) << 4) | (k & 0x0F)


def brne(offset_words: int) -> int:
    assert -(1 << 6) <= offset_words < (1 << 6)
    return 0xF401 | ((offset_words & 0x7F) << 3)


def rjmp(offset_words: int) -> int:
    assert -(1 << 11) <= offset_words < (1 << 11)
    return 0xC000 | (offset_words & 0xFFF)


def sbi(io_addr: int, bit: int) -> int:
    assert 0 <= io_addr <= 31 and 0 <= bit <= 7
    return 0x9A00 | (io_addr << 3) | bit


def cbi(io_addr: int, bit: int) -> int:
    assert 0 <= io_addr <= 31 and 0 <= bit <= 7
    return 0x9800 | (io_addr << 3) | bit


def blink_words() -> list[int]:
    # 3,200,000 loop iterations * 5 cycles = 16,000,000 cycles = 1.0 s at 16 MHz.
    delay_count = 3_200_000
    delay_lo = delay_count & 0xFF
    delay_mid = (delay_count >> 8) & 0xFF
    delay_hi = (delay_count >> 16) & 0xFF
    return [
        sbi(0x04, 5),
        sbi(0x05, 5),
        ldi(18, delay_lo),
        ldi(19, delay_mid),
        ldi(20, delay_hi),
        subi(18, 1),
        sbci(19, 0),
        sbci(20, 0),
        brne(-4),
        cbi(0x05, 5),
        ldi(18, delay_lo),
        ldi(19, delay_mid),
        ldi(20, delay_hi),
        subi(18, 1),
        sbci(19, 0),
        sbci(20, 0),
        brne(-4),
        rjmp(-17),
    ]


def words_to_bytes(words: list[int]) -> bytes:
    data = bytearray()
    for word in words:
        assert 0 <= word <= 0xFFFF
        data.append(word & 0xFF)
        data.append((word >> 8) & 0xFF)
    return bytes(data)


def intel_hex(data: bytes) -> list[str]:
    lines: list[str] = []
    for offset in range(0, len(data), 16):
        chunk = data[offset : offset + 16]
        record = [len(chunk), (offset >> 8) & 0xFF, offset & 0xFF, 0x00, *chunk]
        checksum = (-sum(record)) & 0xFF
        lines.append(
            ":" + "".join(f"{byte:02X}" for byte in record) + f"{checksum:02X}"
        )
    lines.append(":00000001FF")
    return lines


def render_block(lines: list[str]) -> str:
    body = "\n".join(f"  '{line}'," for line in lines)
    return f"{BEGIN}\nexport const BLINK_HEX = [\n{body}\n].join('\\n');\n{END}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify firmware.ts already contains the generated hex",
    )
    args = parser.parse_args()

    words = blink_words()
    data = words_to_bytes(words)
    lines = intel_hex(data)
    block = render_block(lines)
    text = TARGET.read_text(encoding="utf-8")
    pattern = re.compile(re.escape(BEGIN) + r".*?" + re.escape(END), re.DOTALL)
    if pattern.search(text) is None:
        print(f"missing generated hex markers in {TARGET}", file=sys.stderr)
        return 1
    updated = pattern.sub(lambda _: block, text, count=1)
    if args.check:
        if updated != text:
            print(f"FAIL {TARGET} is stale; run web/src/firmware/build_blink.py")
            return 1
        print(
            f"ok: {TARGET.name} matches generated blink hex "
            f"({len(words)} words, {len(data)} bytes)"
        )
        return 0
    TARGET.write_text(updated, encoding="utf-8")
    for line in lines:
        print(line)
    print(
        f"wrote {len(words)} words ({len(data)} bytes) into {TARGET.name}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
