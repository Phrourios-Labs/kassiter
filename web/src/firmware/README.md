# Built-in Blink firmware

`blink.S` is a bare-metal ATmega328P program for the Arduino Uno. It sets PB5
(Arduino D13) as an output and toggles it once per second at 16 MHz.

`build_blink.py` encodes the same instructions and writes the Intel HEX into
the generated `BLINK_HEX` block in `web/src/firmware.ts`.

## Rebuild

```sh
python3 web/src/firmware/build_blink.py
python3 web/src/firmware/build_blink.py --check
npm --prefix web run check:blink
```

The script uses only the Python standard library. The local machine has clang
with the AVR target, llvm-mc and llvm-objcopy, but no AVR linker (`ld.lld` or
`avr-ld`). `llvm-mc` leaves PC-relative branches as relocations in the object
file, so an object copied with `llvm-objcopy -O ihex` keeps self-loop branch
bytes. The generator writes the resolved encodings directly. The encodings
match `llvm-mc --disassemble -triple=avr -mcpu=atmega328p` output.

## Timing

Each half-period loops 3,200,000 times. Each loop is `subi` + `sbci` + `sbci`
+ taken `brne` = 5 cycles, so one half-period is 16,000,000 cycles = 1.0 s at
16 MHz. PB5 starts high 2 cycles into the program, goes low after ~1 s, and
toggles every ~1 s after that.
