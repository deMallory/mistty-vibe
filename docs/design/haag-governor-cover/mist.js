// Mist layer for the cover board, from cli-lab docs/design/mocks/grain/index.html:
// value noise, 3 octaves, threshold (d-0.32)*1.6, capped at 0.62, interleaved-gradient grain (the rest state).
const zlib = require('zlib'), fs = require('fs');
const [W, H, K, out] = [360, 225, 4, process.argv[2]];
const frac = v => v - Math.floor(v);
const ign = (x, y) => frac(52.9829189 * frac(0.06711056 * x + 0.00583715 * y));
function hash(x, y) { let h = (x * 374761393 + y * 668265263) | 0; h = (h ^ (h >>> 13)) * 1274126177 | 0; return ((h ^ (h >>> 16)) >>> 0) / 4294967295; }
function vnoise(x, y) { const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi; const u = xf*xf*(3-2*xf), v = yf*yf*(3-2*yf); const a = hash(xi,yi), b = hash(xi+1,yi), c = hash(xi,yi+1), d = hash(xi+1,yi+1); return a + (b-a)*u + (c-a)*v + (a-b-c+d)*u*v; }
const fbm = (x, y) => 0.55*vnoise(x,y) + 0.3*vnoise(x*2.03,y*2.03) + 0.15*vnoise(x*4.1,y*4.1);
// Clearings: one per source the lanes read in step 3S (A 9, B 8, C 8, D 7, DT 7 = 39; haag-govna STATUS.md).
// Placement and the 3 by 4 sheet with a folded corner follow placeFiles() and files() in grain/index.html.
// Marks stay out of the type areas (logical px), so no bar hides one.
const KEEP_OUT = [[0, 0, 360, 18], [16, 40, 292, 114], [16, 160, 344, 224]];
function place(n) {
  const F = []; let s = 7, guard = 0;
  const rnd = () => (s = (s * 16807) % 2147483647) / 2147483647;
  while (F.length < n && guard++ < 20000) {
    const x = Math.round(6 + rnd() * (W - 12)), y = Math.round(6 + rnd() * (H - 12));
    if (KEEP_OUT.some(([a, b, c, d]) => x > a - 4 && x < c + 2 && y > b - 5 && y < d + 2)) continue;
    if (F.some(f => Math.hypot(f.x - x, f.y - y) < 22)) continue;
    F.push({ x, y });
  }
  if (F.length < n) throw new Error(`placed ${F.length} of ${n}`);
  return F;
}
const FILES = place(39);
const [r, g, b] = [0xE8, 0x55, 0x9A];
const OW = W * K, OH = H * K, raw = Buffer.alloc((OW * 4 + 1) * OH);
let on = 0;
for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
  let d = fbm(x * 0.035, y * 0.035);
  d = Math.min(1, Math.max(0, (d - 0.32) * 1.6)) * 0.62;
  let clear = 0; for (const f of FILES) { const q = Math.hypot(f.x + 1.5 - x, f.y + 2 - y); if (q < 14) clear = Math.max(clear, 1 - q / 14); }
  d *= 1 - clear;
  const sheet = FILES.some(f => x >= f.x && x < f.x + 3 && y >= f.y && y < f.y + 4 && !(x === f.x + 2 && y === f.y));
  if (!sheet && !(d > 0 && ign(x, y) < d)) continue;
  if (!sheet) on++;
  const [cr, cg, cb] = sheet ? [0x11, 0x0C, 0x14] : [r, g, b];
  for (let dy = 0; dy < K; dy++) for (let dx = 0; dx < K; dx++) {
    const p = (y*K+dy) * (OW*4+1) + 1 + (x*K+dx) * 4;
    raw[p] = cr; raw[p+1] = cg; raw[p+2] = cb; raw[p+3] = 255;
  }
}
const crcT = Array.from({length: 256}, (_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
const crc = buf => { let c = 0xFFFFFFFF; for (const v of buf) c = crcT[(c ^ v) & 255] ^ (c >>> 8); return (c ^ 0xFFFFFFFF) >>> 0; };
const chunk = (t, d) => { const l = Buffer.alloc(4); l.writeUInt32BE(d.length); const td = Buffer.concat([Buffer.from(t), d]); const c = Buffer.alloc(4); c.writeUInt32BE(crc(td)); return Buffer.concat([l, td, c]); };
const ihdr = Buffer.alloc(13); ihdr.writeUInt32BE(OW, 0); ihdr.writeUInt32BE(OH, 4); ihdr[8] = 8; ihdr[9] = 6;
fs.writeFileSync(out, Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]), chunk('IHDR', ihdr), chunk('IDAT', zlib.deflateSync(raw)), chunk('IEND', Buffer.alloc(0))]));
console.log(`files ${FILES.length}, mist share ${(on / (W*H) * 100).toFixed(1)}%`);
