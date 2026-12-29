; Bare-metal ATmega328P Blink for the Arduino Uno.
; PB5 is Arduino D13. Toggles every ~1 second at 16 MHz.
; Assembled to the checked-in Intel HEX by build_blink.py.
;
; Loop body counts 3,200,000 iterations of 5 cycles = 16,000,000 cycles.

    .text
    .globl _start
_start:
    sbi 0x04, 5          ; DDRB |= 1 << 5 (PB5 output)
blink:
    sbi 0x05, 5          ; PORTB |= 1 << 5, LED on
    ldi r18, 0x00
    ldi r19, 0xD4
    ldi r20, 0x30        ; 0x30D400 = 3,200,000
on_delay:
    subi r18, 1
    sbci r19, 0
    sbci r20, 0
    brne on_delay
    cbi 0x05, 5          ; PORTB &= ~(1 << 5), LED off
    ldi r18, 0x00
    ldi r19, 0xD4
    ldi r20, 0x30
off_delay:
    subi r18, 1
    sbci r19, 0
    sbci r20, 0
    brne off_delay
    rjmp blink
