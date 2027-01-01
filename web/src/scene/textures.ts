import * as THREE from 'three';
import {
  BB,
  BB_ROWS,
  UNO_BOARD,
  breadboardSpec,
  normalizeBreadboardSize,
  UNO_PINS,
  UNO_PIN_MAP,
  UNO_PWM_PINS,
  breadboardHolePositions,
  holeColumnX,
  isEsp32Board,
  isNanoBoard,
  isS3Board,
  type BoardDef,
} from './layout';
import type { BreadboardSize, ModuleDef } from '../types';
import { UNO_CHIP } from './unoParts';

function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

type CanvasOptions = {
  repeat?: [number, number];
  wrap?: boolean;
};

function makeCanvasTexture(
  width: number,
  height: number,
  draw: (ctx: CanvasRenderingContext2D, w: number, h: number) => void,
  options: CanvasOptions = {},
): THREE.CanvasTexture | null {
  if (typeof document === 'undefined') return null;
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  draw(ctx, width, height);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  if (options.wrap) {
    texture.wrapS = THREE.RepeatWrapping;
    texture.wrapT = THREE.RepeatWrapping;
  }
  if (options.repeat) texture.repeat.set(options.repeat[0], options.repeat[1]);
  texture.needsUpdate = true;
  return texture;
}

const MONO = 'ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace';

/** Flat top plate inset to the bevel, with UVs mapped against the full board size. */
export function topPlateGeometry(width: number, depth: number, inset: number, corner = 0.02): THREE.ShapeGeometry {
  const w = width - inset * 2;
  const d = depth - inset * 2;
  const r = Math.min(corner, w / 2, d / 2);
  const x0 = -w / 2;
  const y0 = -d / 2;
  const shape = new THREE.Shape();
  shape.moveTo(x0 + r, y0);
  shape.lineTo(x0 + w - r, y0);
  shape.quadraticCurveTo(x0 + w, y0, x0 + w, y0 + r);
  shape.lineTo(x0 + w, y0 + d - r);
  shape.quadraticCurveTo(x0 + w, y0 + d, x0 + w - r, y0 + d);
  shape.lineTo(x0 + r, y0 + d);
  shape.quadraticCurveTo(x0, y0 + d, x0, y0 + d - r);
  shape.lineTo(x0, y0 + r);
  shape.quadraticCurveTo(x0, y0, x0 + r, y0);
  const geometry = new THREE.ShapeGeometry(shape);
  const pos = geometry.attributes.position;
  const uv = geometry.attributes.uv;
  for (let i = 0; i < pos.count; i += 1) {
    const x = pos.getX(i);
    const y = pos.getY(i);
    uv.setXY(i, (x + width / 2) / width, (y + depth / 2) / depth);
  }
  uv.needsUpdate = true;
  return geometry;
}

/** Uno outline with drilled mounting holes, in board x and negated z. */
export function unoOutlineShape(): THREE.Shape {
  const shape = new THREE.Shape();
  UNO_BOARD.outline.forEach(([x, z], index) => {
    if (index === 0) shape.moveTo(x, -z);
    else shape.lineTo(x, -z);
  });
  shape.closePath();
  for (const [x, z] of UNO_BOARD.holes) {
    const hole = new THREE.Path();
    hole.absarc(x, -z, UNO_BOARD.holeRadius, 0, Math.PI * 2, true);
    shape.holes.push(hole);
  }
  return shape;
}

/** Flat top face of the Uno, with UVs mapped against the full board size. */
export function unoTopGeometry(): THREE.ShapeGeometry {
  const geometry = new THREE.ShapeGeometry(unoOutlineShape(), 24);
  const pos = geometry.attributes.position;
  const uv = geometry.attributes.uv;
  for (let i = 0; i < pos.count; i += 1) {
    uv.setXY(i, pos.getX(i) / UNO_BOARD.width + 0.5, pos.getY(i) / UNO_BOARD.depth + 0.5);
  }
  uv.needsUpdate = true;
  return geometry;
}

export function makeBenchTexture(): THREE.CanvasTexture | null {
  return makeCanvasTexture(
    512,
    512,
    (ctx, w, h) => {
      const rnd = mulberry32(0x51adbe);
      ctx.fillStyle = '#17211d';
      ctx.fillRect(0, 0, w, h);
      for (let i = 0; i < 14000; i += 1) {
        const light = rnd() > 0.52;
        const alpha = 0.02 + rnd() * 0.055;
        ctx.fillStyle = light
          ? `rgba(178,198,186,${alpha.toFixed(3)})`
          : `rgba(3,7,6,${alpha.toFixed(3)})`;
        const size = rnd() > 0.86 ? 2 : 1;
        ctx.fillRect(rnd() * w, rnd() * h, size, size);
      }
      for (let i = 0; i < 140; i += 1) {
        const x = rnd() * w;
        const y = rnd() * h;
        const len = 6 + rnd() * 22;
        const ang = rnd() * Math.PI;
        ctx.strokeStyle = `rgba(186,202,192,${(0.012 + rnd() * 0.022).toFixed(3)})`;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(x, y);
        ctx.lineTo(x + Math.cos(ang) * len, y + Math.sin(ang) * len);
        ctx.stroke();
      }
    },
    { wrap: true, repeat: [13, 9.5] },
  );
}

export function makeContactShadowTexture(): THREE.CanvasTexture | null {
  return makeCanvasTexture(128, 128, (ctx, w, h) => {
    ctx.clearRect(0, 0, w, h);
    const grad = ctx.createRadialGradient(w / 2, h / 2, w * 0.08, w / 2, h / 2, w * 0.5);
    grad.addColorStop(0, 'rgba(0,0,0,0.6)');
    grad.addColorStop(0.48, 'rgba(0,0,0,0.32)');
    grad.addColorStop(0.78, 'rgba(0,0,0,0.09)');
    grad.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, w, h);
  });
}

export function makeChipTexture(): THREE.CanvasTexture | null {
  return makeCanvasTexture(512, 128, (ctx, w, h) => {
    ctx.clearRect(0, 0, w, h);
    ctx.fillStyle = 'rgba(170,180,176,0.96)';
    ctx.font = `600 38px ${MONO}`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText('ATMEGA328P-PU', w * 0.53, h * 0.35);
    ctx.fillStyle = 'rgba(158,168,164,0.64)';
    ctx.font = `500 24px ${MONO}`;
    ctx.fillText('KASSITER · 2643', w * 0.53, h * 0.69);
  });
}

export function makeBreadboardTexture(
  size: BreadboardSize = '600',
): THREE.CanvasTexture | null {
  const spec = breadboardSpec(normalizeBreadboardSize(size));
  const width = spec.width;
  const depth = spec.depth;
  const halfW = width / 2;
  const halfD = depth / 2;
  const W = 2048;
  const H = Math.round((W * depth) / width);
  const px = (x: number) => ((x + halfW) / width) * W;
  const pz = (z: number) => ((z + halfD) / depth) * H;
  const scale = W / width;
  const label = spec.size === '400' ? 'KASSITER · BB-400' : 'KASSITER · BB-830';

  return makeCanvasTexture(W, H, (ctx, w, h) => {
    const rnd = mulberry32(spec.size === '400' ? 0xbb400 : 0xbb830);
    ctx.fillStyle = '#e9e3d5';
    ctx.fillRect(0, 0, w, h);

    for (let i = 0; i < 4200; i += 1) {
      const light = rnd() > 0.5;
      const alpha = 0.025 + rnd() * 0.055;
      ctx.fillStyle = light
        ? `rgba(252,248,238,${alpha.toFixed(3)})`
        : `rgba(150,142,124,${alpha.toFixed(3)})`;
      ctx.fillRect(rnd() * w, rnd() * h, 1 + (rnd() > 0.9 ? 1 : 0), 1);
    }

    // Centre ravine between the two terminal banks.
    const gTop = pz(-0.13);
    const gBot = pz(0.13);
    const groove = ctx.createLinearGradient(0, gTop, 0, gBot);
    groove.addColorStop(0, '#b8b09e');
    groove.addColorStop(0.35, '#d5cfbe');
    groove.addColorStop(0.72, '#cec7b6');
    groove.addColorStop(1, '#aca594');
    ctx.fillStyle = groove;
    ctx.fillRect(px(-halfW + 0.33), gTop, px(halfW - 0.33) - px(-halfW + 0.33), gBot - gTop);
    ctx.fillStyle = 'rgba(246,242,232,0.55)';
    ctx.fillRect(px(-halfW + 0.33), gTop + 1.5, px(halfW - 0.33) - px(-halfW + 0.33), 1.5);
    ctx.font = `600 19px ${MONO}`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillStyle = 'rgba(84,78,65,0.72)';
    ctx.fillText(label, px(Math.min(5.05, halfW * 0.45)), pz(0));

    // Red and blue rail lines beside the power rails.
    const rails: Array<[number, string]> = [
      [-2.04, '#b0413a'],
      [-2.52, '#3a6aa3'],
      [2.04, '#b0413a'],
      [2.52, '#3a6aa3'],
    ];
    ctx.lineCap = 'round';
    rails.forEach(([z, color]) => {
      ctx.strokeStyle = color;
      ctx.globalAlpha = 0.9;
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.moveTo(px(-halfW + 0.39), pz(z));
      ctx.lineTo(px(halfW - 0.39), pz(z));
      ctx.stroke();
      ctx.globalAlpha = 1;
    });

    // Rail polarity marks at both ends.
    ctx.font = `700 26px ${MONO}`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    for (const side of [-1, 1]) {
      ctx.fillStyle = 'rgba(176,65,58,0.92)';
      ctx.fillText('+', px(side * (halfW - 0.55)), pz(side * 2.04));
      ctx.fillStyle = 'rgba(58,106,163,0.92)';
      ctx.fillText('−', px(side * (halfW - 0.55)), pz(side * 2.52));
    }

    // Row letters on both sides of the terminal banks.
    ctx.font = `700 27px ${MONO}`;
    ctx.fillStyle = 'rgba(78,72,58,0.95)';
    for (const row of BB_ROWS) {
      const z = BB.rows[row];
      ctx.fillText(row, px(-halfW + 0.45), pz(z));
      ctx.fillText(row, px(halfW - 0.45), pz(z));
    }

    // Column numbers every five positions.
    ctx.font = `600 18px ${MONO}`;
    ctx.fillStyle = 'rgba(88,82,68,0.95)';
    const columns: number[] = [1];
    for (let col = 5; col <= spec.cols; col += 5) columns.push(col);
    for (const col of columns) {
      const x = holeColumnX(col, spec.size);
      ctx.fillText(String(col), px(x), pz(-1.925));
      ctx.fillText(String(col), px(x), pz(1.925));
    }

    // Molded recess around every hole. The dark hole itself is instanced geometry.
    for (const [x, z] of breadboardHolePositions(spec.size)) {
      const cx = px(x);
      const cy = pz(z);
      ctx.fillStyle = 'rgba(108,100,84,0.42)';
      ctx.beginPath();
      ctx.arc(cx, cy, 0.088 * scale, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = 'rgba(72,66,55,0.34)';
      ctx.beginPath();
      ctx.arc(cx, cy, 0.066 * scale, 0, Math.PI * 2);
      ctx.fill();
    }

    // Soft edge darkening for the molded rim.
    const edge = ctx.createLinearGradient(0, 0, w, 0);
    edge.addColorStop(0, 'rgba(60,54,42,0.14)');
    edge.addColorStop(0.02, 'rgba(0,0,0,0)');
    edge.addColorStop(0.98, 'rgba(0,0,0,0)');
    edge.addColorStop(1, 'rgba(60,54,42,0.14)');
    ctx.fillStyle = edge;
    ctx.fillRect(0, 0, w, h);
  });
}

export function makeUnoTexture(): THREE.CanvasTexture | null {
  const W = 2048;
  const H = Math.round((W * UNO_BOARD.depth) / UNO_BOARD.width);
  const px = (x: number) => (x / UNO_BOARD.width + 0.5) * W;
  const pz = (z: number) => (z / UNO_BOARD.depth + 0.5) * H;

  return makeCanvasTexture(W, H, (ctx, w, h) => {
    type Pt = [number, number];
    const rnd = mulberry32(0x0a11ce);

    ctx.fillStyle = '#1e6a49';
    ctx.fillRect(0, 0, w, h);

    for (let i = 0; i < 80; i += 1) {
      const x = rnd() * w;
      const y = rnd() * h;
      const r = 40 + rnd() * 150;
      const grad = ctx.createRadialGradient(x, y, 0, x, y, r);
      grad.addColorStop(0, rnd() > 0.5 ? 'rgba(46,140,100,0.07)' : 'rgba(12,58,40,0.1)');
      grad.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = grad;
      ctx.fillRect(x - r, y - r, r * 2, r * 2);
    }

    const vias: Pt[] = [];
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    const trace = (pts: Pt[], width = 5) => {
      const lay = (color: string, lineWidth: number) => {
        ctx.strokeStyle = color;
        ctx.lineWidth = lineWidth;
        ctx.beginPath();
        pts.forEach(([x, z], i) => {
          const cx = px(x);
          const cy = pz(z);
          if (i === 0) ctx.moveTo(cx, cy);
          else ctx.lineTo(cx, cy);
        });
        ctx.stroke();
      };
      lay('rgba(9,42,29,0.9)', width + 2.4);
      lay('rgba(42,126,91,0.95)', width);
      lay('rgba(100,182,142,0.3)', Math.max(1.3, width * 0.32));
    };
    const route = (x1: number, z1: number, x2: number, z2: number, lane = 0): Pt[] => {
      const dx = x2 - x1;
      const abs = Math.abs(dx);
      if (abs < 0.02) return [[x1, z1], [x2, z2]];
      const dir = Math.sign(z2 - z1) || 1;
      const s = Math.sign(dx);
      const span = Math.abs(z2 - z1);
      if (abs <= span - 0.3) {
        const half = abs / 2;
        const mid = (z1 + z2) / 2;
        return [[x1, z1], [x1, mid - dir * half], [x2, mid + dir * half], [x2, z2]];
      }
      const d = Math.min(0.26, Math.max(0.08, (span - 0.34) / 2));
      const zA = z1 + dir * (0.12 + lane * 0.05);
      const zB = zA + dir * d;
      return [
        [x1, z1],
        [x1, zA],
        [x1 + s * d, zB],
        [x2 - s * d, zB],
        [x2, zB + dir * d],
        [x2, z2],
      ];
    };

    const chipX = (column: number) => UNO_CHIP.x + (column - 6.5) * UNO_CHIP.pitch;
    const chipTop = UNO_CHIP.z - UNO_CHIP.rowSpacing / 2;
    const chipBottom = UNO_CHIP.z + UNO_CHIP.rowSpacing / 2;
    const topZ = UNO_PIN_MAP.D0.z + 0.16;
    const bottomZ = UNO_PIN_MAP.A0.z - 0.16;

    // Pins run left to right from D13 to D0, in the same order as the chip side.
    for (let n = 13; n >= 0; n -= 1) {
      const pin = UNO_PIN_MAP[`D${n}`];
      const column = 13 - n;
      const pts = route(pin.x, topZ, chipX(column), chipTop, column % 3);
      trace(pts, 5);
      if (n % 4 === 1) vias.push(pts[1]);
    }
    for (let n = 0; n < 6; n += 1) {
      const pin = UNO_PIN_MAP[`A${n}`];
      const pts = route(pin.x, bottomZ, chipX(8 + n), chipBottom, n);
      trace(pts, 5);
      if (n % 2 === 0) vias.push(pts[pts.length - 2]);
    }

    (['GND3', 'AREF', 'SDA', 'SCL'] as const).forEach((name, i) => {
      const pin = UNO_PIN_MAP[name];
      const z = -1.42 + i * 0.09;
      trace([[pin.x, topZ], [pin.x, z - 0.1], [pin.x + 0.1, z], [-0.62 - i * 0.03, z]], 4.5);
      vias.push([-0.62 - i * 0.03, z]);
    });

    // USB data pair to the interface chip, then serial to the main chip.
    for (const dz of [-0.08, 0.08]) {
      trace([[-2.48, -1.143 + dz], [-1.98, -1.143 + dz]], 5);
    }
    trace([[-1.42, -1.0], [-1.1, -1.0], [-0.86, -0.76], [-0.86, 0.3], [-0.6, 0.56], [-0.3, 0.56], [-0.3, chipTop]], 4.5);
    trace([[-1.42, -0.9], [-1.16, -0.9], [-0.96, -0.7], [-0.96, 0.34], [-0.66, 0.64], [-0.1, 0.64], [-0.05, chipTop]], 4.5);

    // Jack, regulator, capacitors and the supply pins.
    trace([[-2.28, 1.75], [-2.05, 1.75], [-1.85, 1.55], [-1.85, 1.15]], 12);
    trace([[-2.45, 0.62], [-2.1, 0.62], [-1.85, 0.87], [-1.85, 1.15]], 12);
    trace([[-1.85, 1.15], [-1.1, 1.15]], 12);
    for (const name of ['5V', 'GND1', 'VIN'] as const) {
      const pin = UNO_PIN_MAP[name];
      const lane = name === '5V' ? 1.62 : name === 'GND1' ? 1.72 : 1.82;
      trace([[pin.x, bottomZ], [pin.x, lane + 0.1], [pin.x - 0.1, lane], [-0.9, lane], [-1.05, lane - 0.15], [-1.05, 1.3]], 9);
    }
    trace([[UNO_PIN_MAP['3V3'].x, bottomZ], [UNO_PIN_MAP['3V3'].x, 2.02], [-1.3, 2.02]], 7);
    vias.push([-1.3, 2.02], [-0.86, -0.3], [-0.96, -0.3]);

    for (const [x, z] of vias) {
      ctx.beginPath();
      ctx.arc(px(x), pz(z), 5.2, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(9,42,29,0.88)';
      ctx.fill();
      ctx.beginPath();
      ctx.arc(px(x), pz(z), 4, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(197,159,92,0.9)';
      ctx.fill();
      ctx.beginPath();
      ctx.arc(px(x), pz(z), 1.9, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(13,50,35,0.95)';
      ctx.fill();
    }

    const silk = (text: string, x: number, z: number, size: number, weight = 600, alpha = 0.86) => {
      ctx.font = `${weight} ${size}px ${MONO}`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillStyle = `rgba(230,239,232,${alpha})`;
      ctx.fillText(text, px(x), pz(z));
    };

    silk('DIGITAL (PWM ~)', 1.45, -1.78, 32, 600, 0.78);
    silk('POWER', 0.26, 1.72, 30, 600, 0.78);
    silk('ANALOG IN', 2.29, 1.72, 30, 600, 0.78);
    silk('UNO R3', 1.35, -0.72, 104, 700, 0.88);
    silk('KASSITER BENCH MODEL', 1.35, -0.4, 23, 500, 0.62);

    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.strokeStyle = 'rgba(230,238,231,0.6)';
    ctx.lineWidth = 3;
    for (const pin of UNO_PINS) {
      const inward = pin.side === 'top' ? 1 : -1;
      const text = `${UNO_PWM_PINS.has(pin.name) ? '~' : ''}${pin.name}`;
      ctx.save();
      ctx.translate(px(pin.x), pz(pin.z + inward * 0.2));
      // Turned labels leave room for every name at the true 2.54 mm pitch.
      ctx.rotate(pin.side === 'top' ? Math.PI / 2 : -Math.PI / 2);
      ctx.textAlign = 'left';
      ctx.font = `600 36px ${MONO}`;
      ctx.fillStyle = 'rgba(240,246,241,0.96)';
      ctx.fillText(text, 0, 2);
      ctx.restore();
    }

    silk('USB', -2.15, -0.4, 24, 600, 0.6);
    silk('RESET', -2.86, -1.84, 20, 600, 0.8);
    silk('7-12V DC', -2.8, 1.24, 22, 600, 0.72);
    silk('ICSP', 3.05, 0.42, 21, 600, 0.72);
    silk('ON', 2.72, -1.08, 20, 600, 0.8);
    silk('L', -0.02, -1.34, 20, 600, 0.8);
    silk('TX', -0.02, -1.0, 20, 600, 0.8);
    silk('RX', -0.02, -0.78, 20, 600, 0.8);

    const edge = ctx.createLinearGradient(0, 0, 0, h);
    edge.addColorStop(0, 'rgba(0,0,0,0.12)');
    edge.addColorStop(0.06, 'rgba(0,0,0,0)');
    edge.addColorStop(0.94, 'rgba(0,0,0,0)');
    edge.addColorStop(1, 'rgba(0,0,0,0.14)');
    ctx.fillStyle = edge;
    ctx.fillRect(0, 0, w, h);
  });
}

/** Rounded two-row board outline with drilled holes, in board x and negated z. */
export function moduleOutlineShape(board: BoardDef): THREE.Shape {
  const w = board.width / 2;
  const d = board.depth / 2;
  const r = 0.1;
  const shape = new THREE.Shape();
  shape.moveTo(-w + r, -d);
  shape.lineTo(w - r, -d);
  shape.quadraticCurveTo(w, -d, w, -d + r);
  shape.lineTo(w, d - r);
  shape.quadraticCurveTo(w, d, w - r, d);
  shape.lineTo(-w + r, d);
  shape.quadraticCurveTo(-w, d, -w, d - r);
  shape.lineTo(-w, -d + r);
  shape.quadraticCurveTo(-w, -d, -w + r, -d);
  for (const hole of board.holes) {
    const path = new THREE.Path();
    path.absarc(hole.x, -hole.z, hole.radius, 0, Math.PI * 2, true);
    shape.holes.push(path);
  }
  return shape;
}

export function moduleTopGeometry(board: BoardDef): THREE.ShapeGeometry {
  const geometry = new THREE.ShapeGeometry(moduleOutlineShape(board), 20);
  const pos = geometry.attributes.position;
  const uv = geometry.attributes.uv;
  for (let i = 0; i < pos.count; i += 1) {
    uv.setXY(i, pos.getX(i) / board.width + 0.5, pos.getY(i) / board.depth + 0.5);
  }
  uv.needsUpdate = true;
  return geometry;
}

/** Solder mask and pin names for a two-row board. */
export function makeModuleTexture(board: BoardDef): THREE.CanvasTexture | null {
  const scale = 420;
  const px = (x: number) => (x + board.width / 2) * scale;
  const pz = (z: number) => (z + board.depth / 2) * scale;
  const esp32 = isEsp32Board(board.template);
  const s3 = isS3Board(board.template);
  const nano = isNanoBoard(board.template);
  const dark = esp32 || s3;
  return makeCanvasTexture(
    Math.round(board.width * scale),
    Math.round(board.depth * scale),
    (ctx, w, h) => {
      ctx.fillStyle = dark ? '#151b1a' : nano ? '#2463a8' : '#1e6a49';
      ctx.fillRect(0, 0, w, h);
      ctx.textBaseline = 'middle';
      ctx.font = `600 38px ${MONO}`;
      for (const pin of board.pins) {
        const top = pin.side === 'top';
        ctx.save();
        ctx.translate(px(pin.x), pz(pin.z + (top ? 0.15 : -0.15)));
        ctx.rotate(top ? Math.PI / 2 : -Math.PI / 2);
        ctx.textAlign = 'left';
        ctx.fillStyle = 'rgba(240,246,241,0.96)';
        ctx.fillText(
          pin.name
            .replace(/^GND\d$/, 'GND')
            .replace(/^GPIO/, '')
            .replace(/^(VBUS|3V3)_\d$/, '$1'),
          0,
          2,
        );
        ctx.restore();
      }
      ctx.save();
      if (s3) {
        ctx.translate(px(0), pz(0));
        ctx.textAlign = 'center';
        ctx.font = `700 ${board.width < 3 ? 60 : 84}px ${MONO}`;
      } else {
        ctx.translate(px(esp32 ? -1.08 : 1.55), pz(0));
        ctx.textAlign = 'center';
        ctx.font = `700 ${esp32 ? 64 : 84}px ${MONO}`;
      }
      ctx.fillStyle = 'rgba(236,242,237,0.9)';
      if (esp32) ctx.rotate(-Math.PI / 2);
      ctx.fillText(board.shortName, 0, 0);
      ctx.restore();
    },
  );
}

/** PCB top texture for a catalog module: colour, silk name and pin labels. */
export function makeModulePcbTexture(def: ModuleDef): THREE.CanvasTexture | null {
  const sceneW = def.width_mm / 10;
  const sceneH = def.height_mm / 10;
  const pxPerUnit = Math.min(220, 1400 / Math.max(0.8, sceneW));
  const W = Math.max(240, Math.round(sceneW * pxPerUnit));
  const H = Math.max(180, Math.round(sceneH * pxPerUnit));
  const scaleX = W / def.width_mm;
  const scaleY = H / def.height_mm;
  return makeCanvasTexture(W, H, (ctx, w, h) => {
    const rnd = mulberry32(def.id.split('').reduce((acc, ch) => (acc * 31 + ch.charCodeAt(0)) >>> 0, 7));
    ctx.fillStyle = def.pcb_color || '#1f6f43';
    ctx.fillRect(0, 0, w, h);
    for (let i = 0; i < 260; i += 1) {
      const light = rnd() > 0.5;
      ctx.fillStyle = light ? 'rgba(255,255,255,0.035)' : 'rgba(0,0,0,0.05)';
      ctx.fillRect(rnd() * w, rnd() * h, 2 + rnd() * 5, 1 + rnd() * 3);
    }
    // Simple copper traces from each pin toward the centre.
    ctx.lineCap = 'round';
    ctx.strokeStyle = 'rgba(255,255,255,0.10)';
    ctx.lineWidth = Math.max(1.5, w * 0.003);
    for (const pin of def.pins) {
      const x = pin.x_mm * scaleX;
      const y = pin.y_mm * scaleY;
      ctx.beginPath();
      ctx.moveTo(x, y);
      ctx.lineTo(w * 0.5 + (x - w * 0.5) * 0.45, h * 0.5 + (y - h * 0.5) * 0.45);
      ctx.stroke();
    }
    // Mounting holes at the corners.
    ctx.fillStyle = 'rgba(12,16,14,0.55)';
    const holeR = Math.max(3, 0.11 * Math.min(scaleX, scaleY));
    const margin = Math.max(0.18 * scaleX, 0.18 * scaleY);
    for (const [hx, hy] of [
      [margin, margin],
      [w - margin, margin],
      [margin, h - margin],
      [w - margin, h - margin],
    ]) {
      ctx.beginPath();
      ctx.arc(hx, hy, holeR, 0, Math.PI * 2);
      ctx.fill();
    }
    const cx = w / 2;
    const cy = h / 2;
    const fontPx = Math.max(11, Math.min(scaleX * 0.95, scaleY * 0.22, 30));
    // Pin labels beside each pin, shifted toward the PCB centre.
    for (const pin of def.pins) {
      const x = pin.x_mm * scaleX;
      const y = pin.y_mm * scaleY;
      let dx = cx - x;
      let dy = cy - y;
      const len = Math.hypot(dx, dy) || 1;
      dx /= len;
      dy /= len;
      const shift = Math.max(scaleX, scaleY) * 1.15;
      const lx = Math.min(w - 3, Math.max(3, x + dx * shift));
      const ly = Math.min(h - 3, Math.max(3, y + dy * shift));
      ctx.font = `700 ${fontPx}px ${MONO}`;
      ctx.textAlign = Math.abs(dx) >= Math.abs(dy) ? (dx > 0 ? 'left' : 'right') : 'center';
      ctx.textBaseline = 'middle';
      ctx.fillStyle = 'rgba(245,248,242,0.95)';
      ctx.fillText(pin.label || pin.name, lx, ly);
    }
    // Module name in the middle.
    const namePx = Math.max(10, Math.min(scaleX * 0.95, scaleY * 0.3, 28));
    ctx.font = `700 ${namePx}px ${MONO}`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillStyle = 'rgba(246,250,245,0.92)';
    ctx.fillText(def.short_name, cx, cy - namePx * 0.35);
    ctx.font = `500 ${Math.max(8, namePx * 0.55)}px ${MONO}`;
    ctx.fillStyle = 'rgba(238,244,238,0.72)';
    ctx.fillText(def.category, cx, cy + namePx * 0.65);
  });
}
