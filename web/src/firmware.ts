import {
  AVRIOPort,
  AVRTimer,
  CPU,
  PinState,
  avrInstruction,
  portBConfig,
  timer0Config,
  timer1Config,
  timer2Config,
} from 'avr8js';
import type { BoardDef } from './scene/layout';
import type { Firmware, FirmwareFile } from './types';

/** Built-in Blink for a board. The server keeps the same text in store.py. */
export function blinkSketch(board: BoardDef): string {
  if (board.template === 'arduino-uno-r3') return DEFAULT_BLINK_SKETCH;
  if (board.template === 'arduino-nano') {
    return DEFAULT_BLINK_SKETCH.replace('Blink on Uno:', 'Blink on Nano:');
  }
  const pin = board.defaultOutput;
  return DEFAULT_BLINK_SKETCH.replace(
    'Blink on Uno: toggle the built-in LED on D13',
    `Blink on ${board.shortName}: toggle an LED wired to ${pin}`,
  ).replace('LED_PIN = 13', `LED_PIN = ${pin.replace(/\D/g, '')}`);
}

export const DEFAULT_FIRMWARE_ENTRY = 'main.ino';

export const DEFAULT_BLINK_SKETCH = `// Blink on Uno: toggle the built-in LED on D13 once per second.
const int LED_PIN = 13;

void setup() {
  pinMode(LED_PIN, OUTPUT);
}

void loop() {
  digitalWrite(LED_PIN, HIGH);
  delay(1000);
  digitalWrite(LED_PIN, LOW);
  delay(1000);
}
`;

export function defaultFirmware(): Firmware {
  return {
    entry: DEFAULT_FIRMWARE_ENTRY,
    files: [{ path: DEFAULT_FIRMWARE_ENTRY, content: DEFAULT_BLINK_SKETCH }],
  };
}

export function normalizeFirmware(raw: unknown): Firmware {
  if (!raw || typeof raw !== 'object') return defaultFirmware();
  const candidate = raw as Partial<Firmware>;
  if (!Array.isArray(candidate.files)) return defaultFirmware();
  const files: FirmwareFile[] = [];
  const seen = new Set<string>();
  for (const item of candidate.files) {
    if (!item || typeof item !== 'object') continue;
    const entry = item as Partial<FirmwareFile>;
    if (typeof entry.path !== 'string' || !entry.path.trim()) continue;
    if (typeof entry.content !== 'string') continue;
    if (seen.has(entry.path)) continue;
    seen.add(entry.path);
    files.push({ path: entry.path, content: entry.content });
  }
  if (files.length === 0) return defaultFirmware();
  const requested =
    typeof candidate.entry === 'string' && candidate.entry.trim()
      ? candidate.entry
      : '';
  const entry = files.some((file) => file.path === requested) ? requested : files[0].path;
  return { entry, files };
}

// BEGIN GENERATED BLINK HEX
export const BLINK_HEX = [
  ':10000000259A2D9A20E034ED40E3215030404040C5',
  ':10001000E1F72D9820E034ED40E32150304040409E',
  ':04002000E1F7EFCF46',
  ':00000001FF',
].join('\n');
// END GENERATED BLINK HEX

const MAX_FLASH_BYTES = 32 * 1024;

export function parseIntelHex(hex: string): Uint16Array {
  const data = new Map<number, number>();
  let base = 0;
  let maxAddress = -1;
  let sawEof = false;
  const lines = hex.split(/\r?\n/);
  for (let lineIndex = 0; lineIndex < lines.length; lineIndex += 1) {
    const line = lines[lineIndex].trim();
    if (!line) continue;
    if (!line.startsWith(':')) {
      throw new Error(`Intel HEX line ${lineIndex + 1}: missing ':'.`);
    }
    const digits = line.slice(1);
    if (digits.length < 10 || digits.length % 2 !== 0 || !/^[0-9A-Fa-f]+$/.test(digits)) {
      throw new Error(`Intel HEX line ${lineIndex + 1}: invalid record.`);
    }
    const bytes: number[] = [];
    for (let index = 0; index < digits.length; index += 2) {
      bytes.push(parseInt(digits.slice(index, index + 2), 16));
    }
    const length = bytes[0];
    if (bytes.length !== length + 5) {
      throw new Error(`Intel HEX line ${lineIndex + 1}: length mismatch.`);
    }
    let sum = 0;
    for (const byte of bytes) sum = (sum + byte) & 0xff;
    if (sum !== 0) {
      throw new Error(`Intel HEX line ${lineIndex + 1}: bad checksum.`);
    }
    const address = (bytes[1] << 8) | bytes[2];
    const type = bytes[3];
    const payload = bytes.slice(4, 4 + length);
    if (type === 0x00) {
      for (let offset = 0; offset < payload.length; offset += 1) {
        const absolute = base + address + offset;
        if (absolute < 0 || absolute >= MAX_FLASH_BYTES) {
          throw new Error(`Intel HEX line ${lineIndex + 1}: address out of range.`);
        }
        data.set(absolute, payload[offset]);
        if (absolute > maxAddress) maxAddress = absolute;
      }
    } else if (type === 0x01) {
      sawEof = true;
      break;
    } else if (type === 0x02) {
      if (length !== 2) {
        throw new Error(`Intel HEX line ${lineIndex + 1}: invalid extended segment address.`);
      }
      base = ((payload[0] << 8) | payload[1]) << 4;
    } else if (type === 0x04) {
      if (length !== 2) {
        throw new Error(`Intel HEX line ${lineIndex + 1}: invalid extended linear address.`);
      }
      base = ((payload[0] << 8) | payload[1]) << 16;
    } else if (type === 0x03 || type === 0x05) {
      // Start address records are not needed for a bare program image.
    } else {
      throw new Error(`Intel HEX line ${lineIndex + 1}: unsupported record type ${type}.`);
    }
  }
  if (!sawEof) throw new Error('Intel HEX is missing the end-of-file record.');
  if (maxAddress < 0) throw new Error('Intel HEX contains no data.');
  const byteCount = maxAddress + 1 + ((maxAddress + 1) % 2);
  const flash = new Uint8Array(byteCount);
  flash.fill(0xff);
  for (const [address, value] of data) flash[address] = value;
  const words = new Uint16Array(byteCount / 2);
  for (let index = 0; index < words.length; index += 1) {
    words[index] = flash[index * 2] | (flash[index * 2 + 1] << 8);
  }
  return words;
}

export const CPU_CLOCK_HZ = 16_000_000;

export class AvrBlinkMachine {
  readonly cpu: CPU;
  readonly portB: AVRIOPort;
  readonly timers: AVRTimer[];

  constructor(hex: string = BLINK_HEX) {
    this.cpu = new CPU(parseIntelHex(hex));
    this.portB = new AVRIOPort(this.cpu, portBConfig);
    // Arduino core timing uses Timer0; Timer1 and Timer2 cover sketches that use them.
    this.timers = [
      new AVRTimer(this.cpu, timer0Config),
      new AVRTimer(this.cpu, timer1Config),
      new AVRTimer(this.cpu, timer2Config),
    ];
  }

  get pin13(): boolean {
    return this.portB.pinState(5) === PinState.High;
  }

  get cycles(): number {
    return this.cpu.cycles;
  }

  runCycles(cycles: number): void {
    if (!Number.isFinite(cycles) || cycles <= 0) return;
    const budget = Math.floor(cycles);
    const target = this.cpu.cycles + budget;
    const maxSteps = budget + 16;
    let steps = 0;
    while (this.cpu.cycles < target) {
      avrInstruction(this.cpu);
      this.cpu.tick();
      steps += 1;
      if (steps > maxSteps) {
        throw new Error('AVR program did not advance cycles.');
      }
    }
  }
}

export type FirmwareSimState = {
  running: boolean;
  pin13: boolean;
  cycles: number;
  error: string | null;
};

export type FirmwareSimOptions = {
  hex?: string;
  clockHz?: number;
  intervalMs?: number;
  maxBatchMs?: number;
  onState?: (state: FirmwareSimState) => void;
  onPin13?: (high: boolean) => void;
};

const IDLE_SIM_STATE: FirmwareSimState = {
  running: false,
  pin13: false,
  cycles: 0,
  error: null,
};

function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

export class FirmwareSimulation {
  private readonly hex: string;
  private readonly clockHz: number;
  private readonly intervalMs: number;
  private readonly maxBatchMs: number;
  private readonly onState?: (state: FirmwareSimState) => void;
  private readonly onPin13?: (high: boolean) => void;
  private machine: AvrBlinkMachine | null = null;
  private timer: ReturnType<typeof setInterval> | null = null;
  private lastAt = 0;
  private lastPin: boolean | null = null;
  private current: FirmwareSimState = { ...IDLE_SIM_STATE };

  constructor(options: FirmwareSimOptions = {}) {
    this.hex = options.hex ?? BLINK_HEX;
    this.clockHz = options.clockHz ?? CPU_CLOCK_HZ;
    this.intervalMs = options.intervalMs ?? 16;
    this.maxBatchMs = options.maxBatchMs ?? 40;
    this.onState = options.onState;
    this.onPin13 = options.onPin13;
  }

  get state(): FirmwareSimState {
    return { ...this.current };
  }

  start(): FirmwareSimState {
    this.clearTimer();
    try {
      this.machine = new AvrBlinkMachine(this.hex);
    } catch (error) {
      this.machine = null;
      this.emit({
        running: false,
        pin13: false,
        cycles: 0,
        error: errorMessage(error, 'Could not load firmware.'),
      });
      return this.state;
    }
    this.lastAt = performance.now();
    this.lastPin = null;
    this.emit({
      running: true,
      pin13: this.machine.pin13,
      cycles: this.machine.cycles,
      error: null,
    });
    this.timer = setInterval(() => {
      const now = performance.now();
      const elapsed = now - this.lastAt;
      this.lastAt = now;
      this.step(elapsed);
    }, this.intervalMs);
    return this.state;
  }

  stop(): FirmwareSimState {
    this.clearTimer();
    if (this.current.running) {
      this.emit({ ...this.current, running: false });
    }
    return this.state;
  }

  step(elapsedMs: number): FirmwareSimState {
    const machine = this.machine;
    if (!machine || !this.current.running) return this.state;
    const bounded = Math.max(
      0,
      Math.min(Number.isFinite(elapsedMs) ? elapsedMs : 0, this.maxBatchMs),
    );
    const cycles = Math.floor((bounded * this.clockHz) / 1000);
    if (cycles > 0) {
      try {
        machine.runCycles(cycles);
      } catch (error) {
        this.clearTimer();
        this.emit({
          running: false,
          pin13: machine.pin13,
          cycles: machine.cycles,
          error: errorMessage(error, 'Simulation stopped on an error.'),
        });
        return this.state;
      }
    }
    const pin13 = machine.pin13;
    const changed = pin13 !== this.lastPin;
    this.lastPin = pin13;
    if (changed) this.onPin13?.(pin13);
    this.emit({
      running: true,
      pin13,
      cycles: machine.cycles,
      error: null,
    });
    return this.state;
  }

  private clearTimer(): void {
    if (this.timer !== null) {
      clearInterval(this.timer);
      this.timer = null;
    }
  }

  private emit(state: FirmwareSimState): void {
    this.current = state;
    this.onState?.(this.state);
  }
}
