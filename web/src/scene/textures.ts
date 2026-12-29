import * as THREE from 'three';
import { BB, BB_ROWS, UNO_PINS, UNO_PIN_MAP, breadboardHolePositions, holeColumnX } from './layout';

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
    ctx.fillText('PADSTACK · 2643', w * 0.53, h * 0.69);
    ctx.fillStyle = 'rgba(6,9,9,0.95)';
    ctx.beginPath();
    ctx.arc(0, h / 2, h * 0.16, -Math.PI / 2, Math.PI / 2);
    ctx.fill();
    ctx.fillStyle = 'rgba(186,194,190,0.8)';
    ctx.beginPath();
    ctx.arc(w * 0.085, h * 0.82, 5, 0, Math.PI * 2);
    ctx.fill();
  });
}

export function makeBreadboardTexture(): THREE.CanvasTexture | null {
  const W = 2048;
  const H = Math.round((W * 5.5) / 16.5);
  const px = (x: number) => ((x + 8.25) / 16.5) * W;
  const pz = (z: number) => ((z + 2.75) / 5.5) * H;
  const scale = W / 16.5;

  return makeCanvasTexture(W, H, (ctx, w, h) => {
    const rnd = mulberry32(0xbb830);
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
    ctx.fillRect(px(-7.92), gTop, px(7.92) - px(-7.92), gBot - gTop);
    ctx.fillStyle = 'rgba(246,242,232,0.55)';
    ctx.fillRect(px(-7.92), gTop + 1.5, px(7.92) - px(-7.92), 1.5);
    ctx.font = `600 19px ${MONO}`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillStyle = 'rgba(84,78,65,0.72)';
    ctx.fillText('PADSTACK · BB-830', px(5.05), pz(0));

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
      ctx.moveTo(px(-7.86), pz(z));
      ctx.lineTo(px(7.86), pz(z));
      ctx.stroke();
      ctx.globalAlpha = 1;
    });

    // Rail polarity marks at both ends.
    ctx.font = `700 26px ${MONO}`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    for (const side of [-1, 1]) {
      ctx.fillStyle = 'rgba(176,65,58,0.92)';
      ctx.fillText('+', px(side * 7.7), pz(side * 2.04));
      ctx.fillStyle = 'rgba(58,106,163,0.92)';
      ctx.fillText('−', px(side * 7.7), pz(side * 2.52));
    }

    // Row letters on both sides of the terminal banks.
    ctx.font = `700 27px ${MONO}`;
    ctx.fillStyle = 'rgba(78,72,58,0.95)';
    for (const row of BB_ROWS) {
      const z = BB.rows[row];
      ctx.fillText(row, px(-7.8), pz(z));
      ctx.fillText(row, px(7.8), pz(z));
    }

    // Column numbers every five positions.
    ctx.font = `600 18px ${MONO}`;
    ctx.fillStyle = 'rgba(88,82,68,0.95)';
    const columns: number[] = [1];
    for (let col = 5; col <= 60; col += 5) columns.push(col);
    for (const col of columns) {
      const x = holeColumnX(col);
      ctx.fillText(String(col), px(x), pz(-1.925));
      ctx.fillText(String(col), px(x), pz(1.925));
    }

    // Molded recess around every hole. The dark hole itself is instanced geometry.
    for (const [x, z] of breadboardHolePositions()) {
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
  const H = Math.round((W * 5.34) / 6.86);
  const px = (x: number) => ((x + 3.43) / 6.86) * W;
  const pz = (z: number) => ((z + 2.67) / 5.34) * H;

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

    const chipX = (i: number) => 0.45 + (i - 6.5) * 0.14;
    const topDigital = [
      'D0',
      'D1',
      'D2',
      'D3',
      'D4',
      'D5',
      'D6',
      'D7',
      'D8',
      'D9',
      'D10',
      'D11',
      'D12',
      'D13',
    ];
    topDigital.forEach((name, i) => {
      const pin = UNO_PIN_MAP[name];
      if (!pin) return;
      const pts = route(pin.x, -2.05, chipX(i), 0.47, i % 3);
      trace(pts, 5);
      if (i % 3 === 1) vias.push(pts[1]);
    });

    const analog = ['A0', 'A1', 'A2', 'A3', 'A4', 'A5'];
    analog.forEach((name, i) => {
      const pin = UNO_PIN_MAP[name];
      if (!pin) return;
      const pts = route(pin.x, 2.05, chipX(11 - i), 0.97, i);
      trace(pts, 5);
      if (i % 2 === 0) vias.push(pts[pts.length - 2]);
    });

    (['SDA', 'SCL', 'AREF', 'GND3'] as const).forEach((name, i) => {
      const pin = UNO_PIN_MAP[name];
      if (!pin) return;
      const stubX = pin.x - 0.18;
      const stubZ = -1.44 - i * 0.07;
      trace([[pin.x, -2.05], [pin.x, stubZ - 0.18], [stubX, stubZ]], 4.5);
      vias.push([stubX, stubZ]);
    });

    trace([[1.36, 0.97], [1.62, 0.97], [1.92, 0.78]], 4.5);
    trace([[1.22, 0.97], [1.48, 0.97], [1.78, 0.78]], 4.5);
    vias.push([1.62, 0.97], [1.48, 0.97]);

    for (let i = 0; i < 4; i += 1) {
      const z = -1.71 + i * 0.11;
      trace([[-2.05, z], [-1.78, z]], 4);
    }
    trace([[-1.16, -1.55], [-0.82, -1.55], [-0.6, -1.33], [-0.6, -0.35], [-0.46, -0.21], [-0.46, 0.47]], 4.5);
    trace([[-1.16, -1.42], [-0.74, -1.42], [-0.52, -1.2], [-0.52, -0.22], [-0.38, -0.08], [-0.38, 0.47]], 4.5);
    vias.push([-0.6, -1.33], [-0.52, -1.2]);

    trace([[-1.33, 0.28], [-1.14, 0.28], [-1.02, 0.16]], 9);
    trace([[-1.02, 0.16], [-1.02, 0.95]], 9);
    trace([[-1.33, 0.48], [-1.1, 0.48], [-1.02, 0.6]], 9);
    trace([[-1.02, 0.15], [-0.86, -0.01], [-0.45, -0.42], [-0.32, -0.42]], 8);
    trace([[-0.85, -0.42], [-0.85, 1.45], [-0.54, 1.76], [-0.54, 2.02]], 8);
    trace([[-0.95, -0.35], [-0.95, 1.5], [-0.28, 1.85], [-0.28, 2.02]], 7);
    vias.push([-0.45, -0.42], [-0.54, 1.76]);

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

    silk('DIGITAL', 0.88, -1.38, 31, 600, 0.72);
    silk('POWER', -0.42, 1.38, 31, 600, 0.72);
    silk('ANALOG', 2.42, 1.38, 31, 600, 0.72);
    silk('UNO R3', 0.9, -1.0, 52, 700, 0.6);
    silk('PADSTACK', 0.9, -0.87, 19, 500, 0.44);

    ctx.font = `600 29px ${MONO}`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.strokeStyle = 'rgba(230,238,231,0.55)';
    ctx.lineWidth = 3;
    UNO_PINS.forEach((pin, index) => {
      let inside = pin.side === 'top' ? pin.z + 0.37 : pin.z - 0.37;
      if (pin.side === 'bottom' && (index - 18) % 2 === 1) inside -= 0.13;
      ctx.fillStyle = 'rgba(236,243,237,0.92)';
      ctx.fillText(pin.label, px(pin.x), pz(inside));
      const tickStart = pin.side === 'top' ? pin.z + 0.17 : pin.z - 0.17;
      const tickEnd = pin.side === 'top' ? pin.z + 0.07 : pin.z - 0.07;
      ctx.beginPath();
      ctx.moveTo(px(pin.x), pz(tickStart));
      ctx.lineTo(px(pin.x), pz(tickEnd));
      ctx.stroke();
    });

    silk('16.000', 2.15, 1.0, 22, 600, 0.7);
    silk('U1', -0.6, 0.28, 22, 600, 0.65);
    silk('U2', -1.45, -1.05, 22, 600, 0.65);
    silk('RESET', -1.9, -2.39, 20, 600, 0.72);
    silk('7-12V DC', -1.86, 1.12, 22, 600, 0.65);
    silk('ICSP', 3.08, -0.38, 19, 600, 0.65);
    silk('ON', 2.08, -1.48, 17, 600, 0.72);
    silk('L', 2.4, -1.48, 17, 600, 0.72);
    silk('TX', 2.72, -1.48, 17, 600, 0.72);
    silk('RX', 3.04, -1.48, 17, 600, 0.72);

    ctx.fillStyle = 'rgba(230,239,232,0.55)';
    ctx.beginPath();
    ctx.arc(px(-0.6), pz(0.42), 4.5, 0, Math.PI * 2);
    ctx.fill();

    const edge = ctx.createLinearGradient(0, 0, 0, h);
    edge.addColorStop(0, 'rgba(0,0,0,0.12)');
    edge.addColorStop(0.06, 'rgba(0,0,0,0)');
    edge.addColorStop(0.94, 'rgba(0,0,0,0)');
    edge.addColorStop(1, 'rgba(0,0,0,0.14)');
    ctx.fillStyle = edge;
    ctx.fillRect(0, 0, w, h);
  });
}
