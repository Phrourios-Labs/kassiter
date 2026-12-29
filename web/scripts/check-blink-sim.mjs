import assert from 'node:assert/strict';
import {
  AvrBlinkMachine,
  BLINK_HEX,
  FirmwareSimulation,
  normalizeFirmware,
  parseIntelHex,
} from '../src/firmware.ts';

const words = parseIntelHex(BLINK_HEX);
assert.equal(words.length, 18, 'Blink image should be 18 instructions');

const machine = new AvrBlinkMachine(BLINK_HEX);
machine.runCycles(1000);
assert.equal(machine.pin13, true, 'PB5 should be high after setup');
const highCycles = machine.cycles;
machine.runCycles(16_000_000);
assert.equal(machine.pin13, false, 'PB5 should be low near 1 s');
const lowCycles = machine.cycles;
machine.runCycles(16_000_000);
assert.equal(machine.pin13, true, 'PB5 should be high again near 2 s');
const highAgainCycles = machine.cycles;

const transitions = [];
const sim = new FirmwareSimulation({
  maxBatchMs: 1100,
  onPin13: (high) => transitions.push(high),
});
sim.start();
sim.step(100);
assert.equal(sim.state.pin13, true, 'simulation pin13 should be high after 100 ms');
sim.step(901);
assert.equal(sim.state.pin13, false, 'simulation pin13 should be low near 1 s');
sim.step(1001);
assert.equal(sim.state.pin13, true, 'simulation pin13 should be high near 2 s');
sim.stop();
assert.equal(sim.state.running, false, 'simulation should stop cleanly');
assert.equal(sim.state.error, null, 'simulation should report no error');
assert.deepEqual(transitions, [true, false, true], 'pin13 callback should follow toggles');
const simCycles = sim.state.cycles;

const adopted = normalizeFirmware(undefined);
assert.equal(adopted.entry, 'main.ino', 'old projects should adopt main.ino');
assert.equal(adopted.files[0].path, 'main.ino');
assert.match(adopted.files[0].content, /digitalWrite\(LED_PIN, HIGH\)/);

console.log(`PASS blink hex: ${words.length} words (${words.length * 2} bytes)`);
console.log(
  `PASS machine: PB5 high at ${highCycles} cycles, low at ${lowCycles} cycles, high at ${highAgainCycles} cycles`,
);
console.log(
  `PASS simulation: pin13 ${transitions.map((v) => (v ? 'high' : 'low')).join(' -> ')}, stopped at ${simCycles} cycles`,
);
console.log('PASS defaults: old project without firmware adopts main.ino Blink');
