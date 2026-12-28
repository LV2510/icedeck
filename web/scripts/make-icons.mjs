// Draws the IceDeck glyph (an ice crystal) and writes the PNG icons.
// No dependencies: distance-field shapes, 4x4 supersampling, zlib for the PNG.
import { mkdirSync, writeFileSync } from 'node:fs';
import { crc32, deflateSync } from 'node:zlib';

const BG = [0x07, 0x0b, 0x11];
const ICE = [0xa5, 0xdc, 0xf7];
const STROKE = 0.026;

// One arm pointing up, in units of the icon size; repeated every 60 degrees.
const arm = [
  [0, 0, 0, -0.31],
  [0, -0.19, 0.075, -0.265],
  [0, -0.19, -0.075, -0.265],
];
const segments = [];
for (let i = 0; i < 6; i++) {
  const c = Math.cos((i * Math.PI) / 3);
  const s = Math.sin((i * Math.PI) / 3);
  for (const [x1, y1, x2, y2] of arm) {
    segments.push([x1 * c - y1 * s, x1 * s + y1 * c, x2 * c - y2 * s, x2 * s + y2 * c]);
  }
}

function inside(x, y) {
  return segments.some(([x1, y1, x2, y2]) => {
    const dx = x2 - x1;
    const dy = y2 - y1;
    const t = Math.max(0, Math.min(1, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)));
    return Math.hypot(x - x1 - t * dx, y - y1 - t * dy) <= STROKE / 2;
  });
}

function chunk(type, data) {
  const body = Buffer.concat([Buffer.from(type, 'latin1'), data]);
  const out = Buffer.alloc(body.length + 8);
  out.writeUInt32BE(data.length, 0);
  body.copy(out, 4);
  out.writeUInt32BE(crc32(body), body.length + 4);
  return out;
}

function png(size) {
  const N = 4;
  const raw = Buffer.alloc(size * (size * 3 + 1));
  for (let py = 0; py < size; py++) {
    for (let px = 0; px < size; px++) {
      let hits = 0;
      for (let k = 0; k < N * N; k++) {
        const x = (px + ((k % N) + 0.5) / N) / size - 0.5;
        const y = (py + (Math.floor(k / N) + 0.5) / N) / size - 0.5;
        if (inside(x, y)) hits++;
      }
      const a = hits / (N * N);
      for (let ch = 0; ch < 3; ch++) {
        raw[py * (size * 3 + 1) + 1 + px * 3 + ch] = Math.round(BG[ch] + (ICE[ch] - BG[ch]) * a);
      }
    }
  }
  const head = Buffer.alloc(13);
  head.writeUInt32BE(size, 0);
  head.writeUInt32BE(size, 4);
  head.set([8, 2, 0, 0, 0], 8); // 8-bit RGB
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk('IHDR', head),
    chunk('IDAT', deflateSync(raw, { level: 9 })),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}

const dir = new URL('../public/icons/', import.meta.url);
mkdirSync(dir, { recursive: true });
for (const [name, size] of [['apple-touch-icon', 180], ['icon-192', 192], ['icon-512', 512]]) {
  writeFileSync(new URL(`${name}.png`, dir), png(size));
}
