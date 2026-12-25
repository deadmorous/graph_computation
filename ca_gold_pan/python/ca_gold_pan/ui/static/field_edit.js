// Pure functions of the initial-state editor (vibes/000009, milestone 1): fields of N
// states on a torus, brushes, strokes, copy and paste, cyclic shift, resizing, and a
// codec of paletted PNG files. No DOM here, so editor_selftest.html can test it.
//
// A field: {width, height, n, data: Uint8Array(width * height)}, row 0 at the top, states
// below n. A block (the clipboard) has the same shape. Coordinates wrap on the torus.

export const MAX_STATES = 254;     // as the viewer (state 255 is its "no change")

export function makeField(width, height, n, fill = 0) {
  checkSize(width, height);
  if (!(n >= 2 && n <= MAX_STATES)) throw new Error(`States: 2 to ${MAX_STATES}, not ${n}`);
  if (!(fill >= 0 && fill < n)) throw new Error(`Fill state ${fill} is not below ${n}`);
  return { width, height, n, data: new Uint8Array(width * height).fill(fill) };
}

export const MAX_SIDE = 8192;

function checkSize(width, height) {
  for (const v of [width, height])
    if (!(Number.isInteger(v) && v >= 1 && v <= MAX_SIDE))
      throw new Error(`Field sides: 1 to ${MAX_SIDE}, not ${width}x${height}`);
}

export function cloneField(f) {
  return { width: f.width, height: f.height, n: f.n, data: f.data.slice() };
}

const mod = (a, m) => ((a % m) + m) % m;

export function maxState(f) {
  let m = 0;
  for (const v of f.data) if (v > m) m = v;
  return m;
}

// ---- brushes: rows of spans relative to the brush centre

// A brush of `size` cells (1..500), "square" or "round": {size, rows: [{dy, x0, x1}]}
// with x0..x1 inclusive offsets from the centre cell. The centre of an even-sized brush is
// the cell right and below of its middle, so offsets run from -size/2 to size/2 - 1.
export function makeBrush(shape, size) {
  if (!(Number.isInteger(size) && size >= 1 && size <= 500))
    throw new Error(`Pencil size: 1 to 500, not ${size}`);
  const lo = -Math.floor(size / 2), hi = lo + size - 1;
  const rows = [];
  if (shape === "square") {
    for (let dy = lo; dy <= hi; ++dy) rows.push({ dy, x0: lo, x1: hi });
  } else if (shape === "round") {
    // cells whose centre is strictly inside a circle of diameter `size` about the brush's
    // middle (lo + hi) / 2; a size of 1 or 2 is a square
    const c = (lo + hi) / 2, r2 = (size / 2) ** 2;
    for (let dy = lo; dy <= hi; ++dy) {
      const h2 = (dy - c) ** 2;
      if (size <= 2) { rows.push({ dy, x0: lo, x1: hi }); continue; }
      const half = Math.sqrt(Math.max(0, r2 - h2));
      // x with (x - c)^2 < r2 - h2
      let x0 = Math.ceil(c - half), x1 = Math.floor(c + half);
      if ((x0 - c) ** 2 >= r2 - h2) ++x0;
      if ((x1 - c) ** 2 >= r2 - h2) --x1;
      if (x0 <= x1) rows.push({ dy, x0, x1 });
    }
  } else throw new Error(`Unknown pencil shape ${shape}`);
  return { shape, size, rows };
}

// Paints the brush centred at cell (cx, cy), wrapping on the torus.
export function stamp(f, cx, cy, brush, state) {
  const { width: w, height: h, data } = f;
  for (const { dy, x0, x1 } of brush.rows) {
    const y = mod(cy + dy, h), row = y * w;
    const len = x1 - x0 + 1;
    if (len >= w) { data.fill(state, row, row + w); continue; }
    const a = mod(cx + x0, w), b = a + len;
    if (b <= w) data.fill(state, row + a, row + b);
    else { data.fill(state, row + a, row + w); data.fill(state, row, row + b - w); }
  }
}

// Stamps along the line from (x0, y0) to (x1, y1), the start excluded (it was stamped by
// the previous segment); a step of a few cells for big brushes (the gaps it leaves at the
// edge of a round brush are below 2 cells even at size 500).
export function strokeTo(f, x0, y0, x1, y1, brush, state) {
  const step = Math.max(1, Math.floor(brush.size / 8));
  const dist = Math.max(Math.abs(x1 - x0), Math.abs(y1 - y0));
  if (dist === 0) return;
  const count = Math.ceil(dist / step);
  for (let i = 1; i <= count; ++i) {
    const t = i / count;
    stamp(f, Math.round(x0 + (x1 - x0) * t), Math.round(y0 + (y1 - y0) * t), brush, state);
  }
}

// ---- areas

// A rectangle normalized from two corner cells (inclusive), clamped to the field.
export function rectFromCorners(f, ax, ay, bx, by) {
  const clamp = (v, m) => Math.min(Math.max(v, 0), m - 1);
  const x0 = clamp(Math.min(ax, bx), f.width), x1 = clamp(Math.max(ax, bx), f.width);
  const y0 = clamp(Math.min(ay, by), f.height), y1 = clamp(Math.max(ay, by), f.height);
  return { x: x0, y: y0, w: x1 - x0 + 1, h: y1 - y0 + 1 };
}

// The cells of a rectangle (top-left x, y; wrapping) as a block.
export function copyRect(f, x, y, w, h) {
  const out = { width: w, height: h, n: f.n, data: new Uint8Array(w * h) };
  for (let j = 0; j < h; ++j) {
    const row = mod(y + j, f.height) * f.width;
    for (let i = 0; i < w; ++i) out.data[j * w + i] = f.data[row + mod(x + i, f.width)];
  }
  return out;
}

// Writes a block with its top-left cell at (x, y), wrapping. Refuses states not below f.n.
export function pasteBlock(f, block, x, y) {
  const m = maxState(block);
  if (m >= f.n) throw new Error(`The block has state ${m}, the field only ${f.n} states`);
  for (let j = 0; j < Math.min(block.height, f.height); ++j) {
    const row = mod(y + j, f.height) * f.width;
    for (let i = 0; i < Math.min(block.width, f.width); ++i)
      f.data[row + mod(x + i, f.width)] = block.data[j * block.width + i];
  }
}

export function fillRect(f, x, y, w, h, state) {
  for (let j = 0; j < h; ++j) {
    const row = mod(y + j, f.height) * f.width;
    for (let i = 0; i < w; ++i) f.data[row + mod(x + i, f.width)] = state;
  }
}

// The field shifted cyclically: the cell at (x, y) moves to (x + dx, y + dy).
export function shifted(f, dx, dy) {
  const { width: w, height: h } = f;
  const out = { width: w, height: h, n: f.n, data: new Uint8Array(w * h) };
  const sx = mod(dx, w), sy = mod(dy, h);
  for (let y = 0; y < h; ++y) {
    const src = f.data.subarray(y * w, y * w + w), dst = mod(y + sy, h) * w;
    out.data.set(src.subarray(0, w - sx), dst + sx);
    out.data.set(src.subarray(w - sx), dst);
  }
  return out;
}

// (out - in) / 2 rounded toward negative infinity, as fit_image (gc_app) centres.
export function centerOffset(out, inSize) {
  return Math.floor((out - inSize) / 2);
}

// The field centred on a background of the new size (cropped where it is larger), the same
// arithmetic as the fit_image node.
export function resized(f, width, height, background) {
  const out = makeField(width, height, f.n, background);
  const ox = centerOffset(width, f.width), oy = centerOffset(height, f.height);
  for (let y = 0; y < height; ++y) {
    const iy = y - oy;
    if (iy < 0 || iy >= f.height) continue;
    for (let x = 0; x < width; ++x) {
      const ix = x - ox;
      if (ix >= 0 && ix < f.width) out.data[y * width + x] = f.data[iy * f.width + ix];
    }
  }
  return out;
}

// ---- paletted PNG files

const SIGNATURE = [137, 80, 78, 71, 13, 10, 26, 10];

let crcTable = null;
function crc32(bytes, crc = 0xffffffff) {
  if (!crcTable) {
    crcTable = new Uint32Array(256);
    for (let n = 0; n < 256; ++n) {
      let c = n;
      for (let k = 0; k < 8; ++k) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      crcTable[n] = c >>> 0;
    }
  }
  for (const b of bytes) crc = crcTable[(crc ^ b) & 255] ^ (crc >>> 8);
  return crc;
}

async function pipe(bytes, stream) {
  return new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(stream))
                       .arrayBuffer());
}

// The smallest bit depth of a paletted PNG holding n states.
export function bitDepthFor(n) {
  return n <= 2 ? 1 : n <= 4 ? 2 : n <= 16 ? 4 : 8;
}

// A paletted PNG of the field: palette = `rgb` (n * 3 bytes: the colours of states 0..n-1),
// the smallest bit depth for n, filter 0 on every row, zlib by CompressionStream.
export async function encodePng(f, rgb) {
  if (rgb.length < f.n * 3) throw new Error("The palette has fewer colours than states");
  const depth = bitDepthFor(f.n), perByte = 8 / depth;
  const rowBytes = Math.ceil(f.width / perByte);
  const raw = new Uint8Array((rowBytes + 1) * f.height);
  for (let y = 0; y < f.height; ++y) {
    const base = y * (rowBytes + 1) + 1;       // byte 0 of the row: filter type 0
    for (let x = 0; x < f.width; ++x) {
      const v = f.data[y * f.width + x];
      const shift = 8 - depth * (x % perByte + 1);
      raw[base + Math.floor(x / perByte)] |= v << shift;
    }
  }
  const idat = await pipe(raw, new CompressionStream("deflate"));
  const ihdr = new Uint8Array(13);
  const dv = new DataView(ihdr.buffer);
  dv.setUint32(0, f.width); dv.setUint32(4, f.height);
  ihdr.set([depth, 3, 0, 0, 0], 8);
  const chunks = [chunk("IHDR", ihdr), chunk("PLTE", rgb.subarray(0, f.n * 3)),
                  chunk("IDAT", idat), chunk("IEND", new Uint8Array(0))];
  const out = new Uint8Array(8 + chunks.reduce((s, c) => s + c.length, 0));
  out.set(SIGNATURE, 0);
  let at = 8;
  for (const c of chunks) { out.set(c, at); at += c.length; }
  return out;
}

function chunk(type, body) {
  const out = new Uint8Array(12 + body.length);
  const dv = new DataView(out.buffer);
  dv.setUint32(0, body.length);
  for (let i = 0; i < 4; ++i) out[4 + i] = type.charCodeAt(i);
  out.set(body, 8);
  dv.setUint32(8 + body.length, (crc32(out.subarray(4, 8 + body.length)) ^ 0xffffffff) >>> 0);
  return out;
}

// Decodes a paletted PNG (colour type 3, bit depth 1, 2, 4 or 8, not interlaced):
// {width, height, data: palette indices, rgb: the palette (3 bytes per colour)}.
// Anything else is refused with a message.
export async function decodePng(bytes) {
  bytes = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
  if (bytes.length < 8 || SIGNATURE.some((b, i) => bytes[i] !== b))
    throw new Error("Not a PNG file");
  const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let at = 8, header = null, rgb = null;
  const idat = [];
  while (at + 12 <= bytes.length) {
    const len = dv.getUint32(at);
    const type = String.fromCharCode(...bytes.subarray(at + 4, at + 8));
    if (at + 12 + len > bytes.length) throw new Error("The PNG file is truncated");
    const body = bytes.subarray(at + 8, at + 8 + len);
    const crc = (crc32(bytes.subarray(at + 4, at + 8 + len)) ^ 0xffffffff) >>> 0;
    if (crc !== dv.getUint32(at + 8 + len)) throw new Error(`Bad checksum of PNG chunk ${type}`);
    if (type === "IHDR") {
      const h = new DataView(body.buffer, body.byteOffset, 13);
      header = { width: h.getUint32(0), height: h.getUint32(4), depth: body[8],
                 colorType: body[9], interlace: body[12] };
    } else if (type === "PLTE") rgb = body.slice();
    else if (type === "IDAT") idat.push(body);
    else if (type === "IEND") break;
    at += 12 + len;
  }
  if (!header) throw new Error("The PNG file has no header");
  if (header.colorType !== 3)
    throw new Error("Only paletted PNG files can be loaded (palette index = state); this one " +
                    `has colour type ${header.colorType}`);
  if (![1, 2, 4, 8].includes(header.depth)) throw new Error(`Bad bit depth ${header.depth}`);
  if (header.interlace !== 0) throw new Error("Interlaced PNG files are not supported");
  if (!rgb) throw new Error("The paletted PNG file has no palette");
  checkSize(header.width, header.height);
  const total = idat.reduce((s, b) => s + b.length, 0);
  const joined = new Uint8Array(total);
  let o = 0;
  for (const b of idat) { joined.set(b, o); o += b.length; }
  const raw = await pipe(joined, new DecompressionStream("deflate"));

  const { width, height, depth } = header;
  const perByte = 8 / depth, rowBytes = Math.ceil(width / perByte);
  if (raw.length < (rowBytes + 1) * height) throw new Error("The PNG image data is short");
  const data = new Uint8Array(width * height);
  let prev = new Uint8Array(rowBytes), cur = new Uint8Array(rowBytes);
  const bpp = 1;          // bytes per complete pixel, rounded up to 1 (filters use it)
  for (let y = 0; y < height; ++y) {
    const base = y * (rowBytes + 1), filter = raw[base];
    for (let i = 0; i < rowBytes; ++i) {
      const x = raw[base + 1 + i], a = i >= bpp ? cur[i - bpp] : 0, b = prev[i],
            c = i >= bpp ? prev[i - bpp] : 0;
      let v;
      switch (filter) {
        case 0: v = x; break;
        case 1: v = x + a; break;
        case 2: v = x + b; break;
        case 3: v = x + ((a + b) >> 1); break;
        case 4: {
          const p = a + b - c, pa = Math.abs(p - a), pb = Math.abs(p - b), pc = Math.abs(p - c);
          v = x + (pa <= pb && pa <= pc ? a : pb <= pc ? b : c);
          break;
        }
        default: throw new Error(`Bad PNG filter type ${filter} in row ${y}`);
      }
      cur[i] = v & 255;
    }
    const mask = (1 << depth) - 1;
    for (let x = 0; x < width; ++x) {
      const byte = cur[Math.floor(x / perByte)];
      data[y * width + x] = (byte >> (8 - depth * (x % perByte + 1))) & mask;
    }
    [prev, cur] = [cur, prev];
  }
  return { width, height, data, rgb };
}

// A field from a decoded PNG: N = the palette's length, or the highest index used + 1 if the
// palette is longer than MAX_STATES; at least 2.
export function fieldFromImage(img) {
  const colors = img.rgb.length / 3;
  let m = 0;
  for (const v of img.data) if (v > m) m = v;
  if (m >= colors) throw new Error(`The image uses colour ${m}, its palette has ${colors}`);
  const n = Math.max(2, colors <= MAX_STATES ? colors : m + 1);
  if (n > MAX_STATES) throw new Error(`The image uses ${m + 1} colours, at most ${MAX_STATES} states`);
  return { width: img.width, height: img.height, n, data: img.data };
}
