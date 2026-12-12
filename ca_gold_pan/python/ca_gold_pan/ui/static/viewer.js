// The run viewer: steps a sum rule on a torus with WebGL2, exactly as ca::step.
//
// The field is two R8UI textures (ping-pong); a fragment shader per step sums the 3x3
// neighbourhood with texelFetch (wrapping on the torus), looks the sum up in the rule table
// and keeps the state where the table says "no change". The table is an R8UI texture
// TABLE_WIDTH wide (a 1D table wrapped into rows: WebGL2 guarantees only 2048 texels per
// side, 254 states need 2278 entries). A second shader maps states to colours. Integer
// arithmetic only, so frames equal the C++ ones (checked by tests in headless Chrome).

const TABLE_WIDTH = 256;
const NO_CHANGE = 255;

const VERTEX = `#version 300 es
in vec2 a_pos;
void main() { gl_Position = vec4(a_pos, 0.0, 1.0); }`;

const STEP = `#version 300 es
precision highp float; precision highp int; precision highp usampler2D;
uniform usampler2D u_field;
uniform usampler2D u_table;
uniform bool u_count_self;
out uint o_state;
uint at(ivec2 p) { return texelFetch(u_field, p, 0).r; }
void main() {
  ivec2 size = textureSize(u_field, 0);
  ivec2 p = ivec2(gl_FragCoord.xy);
  int xl = (p.x + size.x - 1) % size.x, xr = (p.x + 1) % size.x;
  int yl = (p.y + size.y - 1) % size.y, yr = (p.y + 1) % size.y;
  uint c = at(p);
  uint s = at(ivec2(xl, yl)) + at(ivec2(p.x, yl)) + at(ivec2(xr, yl))
         + at(ivec2(xl, p.y))                     + at(ivec2(xr, p.y))
         + at(ivec2(xl, yr)) + at(ivec2(p.x, yr)) + at(ivec2(xr, yr));
  if (u_count_self) s += c;
  int i = int(s);
  uint v = texelFetch(u_table, ivec2(i % ${TABLE_WIDTH}, i / ${TABLE_WIDTH}), 0).r;
  o_state = v == ${NO_CHANGE}u ? c : v;
}`;

// Draws the field 1:1 into the canvas (CSS scales it, pixelated); row 0 at the top.
const SHOW = `#version 300 es
precision highp float; precision highp int; precision highp usampler2D;
uniform usampler2D u_field;
uniform sampler2D u_palette;
out vec4 o_color;
void main() {
  ivec2 size = textureSize(u_field, 0);
  ivec2 p = ivec2(int(gl_FragCoord.x), size.y - 1 - int(gl_FragCoord.y));
  o_color = texelFetch(u_palette, ivec2(int(texelFetch(u_field, p, 0).r), 0), 0);
}`;

// gc_visual's colours (gc_export.PALETTE) for states 0..9; generated colours beyond.
const GC_PALETTE = [0x000000, 0xffffff, 0xe6194b, 0x3cb44b, 0x4363d8,
                    0xffe119, 0x42d4f4, 0xf032e6, 0xf58231, 0x808080];

export function paletteRgba(stateCount) {
  const rgba = new Uint8Array(256 * 4);
  for (let s = 0; s < 256; ++s) {
    let rgb;
    if (s >= stateCount) rgb = [255, 0, 255];
    else if (s < GC_PALETTE.length) {
      const c = GC_PALETTE[s];
      rgb = [c >> 16, (c >> 8) & 255, c & 255];
    } else {
      // Golden-angle hues, three lightness levels, so neighbouring states differ.
      const h = (s * 137.508) % 360, l = [0.45, 0.6, 0.75][s % 3], k = n => (n + h / 30) % 12;
      const a = 0.85 * Math.min(l, 1 - l);
      const f = n => l - a * Math.max(-1, Math.min(k(n) - 3, 9 - k(n), 1));
      rgb = [f(0), f(8), f(4)].map(v => Math.round(255 * v));
    }
    rgba.set([...rgb, 255], 4 * s);
  }
  return rgba;
}

export class Viewer {
  constructor(canvas) {
    this.canvas = canvas;
    const gl = canvas.getContext("webgl2", { antialias: false, depth: false,
                                             preserveDrawingBuffer: true });
    if (!gl) throw new Error("WebGL2 is not available in this browser");
    this.gl = gl;
    this.stepProgram = this._program(STEP);
    this.showProgram = this._program(SHOW);
    const quad = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, quad);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]),
                  gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
    gl.pixelStorei(gl.PACK_ALIGNMENT, 1);
    this.loaded = false;
    this.steps = 0;
  }

  _compile(type, source) {
    const gl = this.gl, s = gl.createShader(type);
    gl.shaderSource(s, source);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
    return s;
  }

  _program(fragment) {
    const gl = this.gl, p = gl.createProgram();
    gl.attachShader(p, this._compile(gl.VERTEX_SHADER, VERTEX));
    gl.attachShader(p, this._compile(gl.FRAGMENT_SHADER, fragment));
    gl.bindAttribLocation(p, 0, "a_pos");
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
    return p;
  }

  _texture(internal, format, type, w, h, data) {
    const gl = this.gl, t = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, t);
    gl.texImage2D(gl.TEXTURE_2D, 0, internal, w, h, 0, format, type, data);
    for (const p of [gl.TEXTURE_MIN_FILTER, gl.TEXTURE_MAG_FILTER])
      gl.texParameteri(gl.TEXTURE_2D, p, gl.NEAREST);
    for (const p of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T])
      gl.texParameteri(gl.TEXTURE_2D, p, gl.CLAMP_TO_EDGE);
    return t;
  }

  _release() {
    const gl = this.gl;
    if (!this.loaded) return;
    for (const t of [...this.textures, this.table, this.palette]) gl.deleteTexture(t);
    for (const f of this.fbos) gl.deleteFramebuffer(f);
    this.loaded = false;
  }

  // meta: {width, height, table, state_count, count_self}; field: Uint8Array, row-major.
  load(meta, field) {
    const gl = this.gl;
    const w = meta.width, h = meta.height;
    if (field.length !== w * h) throw new Error(`field has ${field.length} cells, expected ${w * h}`);
    const max = gl.getParameter(gl.MAX_TEXTURE_SIZE);
    if (w > max || h > max) throw new Error(`field ${w}x${h} exceeds this GPU's ${max} texels per side`);
    this._release();
    this.width = w; this.height = h; this.meta = meta;
    this.initial = field;
    const rows = Math.ceil(meta.table.length / TABLE_WIDTH);
    const table = new Uint8Array(rows * TABLE_WIDTH).fill(NO_CHANGE);
    table.set(meta.table);
    this.table = this._texture(gl.R8UI, gl.RED_INTEGER, gl.UNSIGNED_BYTE, TABLE_WIDTH, rows, table);
    this.palette = this._texture(gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, 256, 1,
                                 paletteRgba(meta.state_count));
    this.textures = [0, 1].map(() =>
      this._texture(gl.R8UI, gl.RED_INTEGER, gl.UNSIGNED_BYTE, w, h, null));
    this.fbos = this.textures.map(t => {
      const f = gl.createFramebuffer();
      gl.bindFramebuffer(gl.FRAMEBUFFER, f);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t, 0);
      if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE)
        throw new Error("R8UI framebuffer is not supported");
      return f;
    });
    this.loaded = true;
    this.canvas.width = w;
    this.canvas.height = h;
    gl.useProgram(this.stepProgram);
    gl.uniform1i(gl.getUniformLocation(this.stepProgram, "u_field"), 0);
    gl.uniform1i(gl.getUniformLocation(this.stepProgram, "u_table"), 1);
    gl.uniform1i(gl.getUniformLocation(this.stepProgram, "u_count_self"), meta.count_self ? 1 : 0);
    gl.useProgram(this.showProgram);
    gl.uniform1i(gl.getUniformLocation(this.showProgram, "u_field"), 0);
    gl.uniform1i(gl.getUniformLocation(this.showProgram, "u_palette"), 1);
    this.reset();
  }

  reset() {
    const gl = this.gl;
    this.cur = 0;
    this.steps = 0;
    gl.bindTexture(gl.TEXTURE_2D, this.textures[0]);
    gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, this.width, this.height, gl.RED_INTEGER,
                     gl.UNSIGNED_BYTE, this.initial);
    this.draw();
  }

  step(n = 1) {
    const gl = this.gl;
    gl.useProgram(this.stepProgram);
    gl.viewport(0, 0, this.width, this.height);
    gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, this.table);
    gl.activeTexture(gl.TEXTURE0);
    for (let i = 0; i < n; ++i) {
      gl.bindTexture(gl.TEXTURE_2D, this.textures[this.cur]);
      gl.bindFramebuffer(gl.FRAMEBUFFER, this.fbos[1 - this.cur]);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      this.cur = 1 - this.cur;
    }
    this.steps += n;
  }

  // Steps to step `target` (from the start if it lies behind), in chunks, without drawing.
  async goTo(target, onProgress) {
    if (target < this.steps) this.reset();
    while (this.steps < target) {
      this.step(Math.min(200, target - this.steps));
      this.finish();
      if (onProgress) onProgress(this.steps);
      await new Promise(r => setTimeout(r, 0));
    }
    this.draw();
  }

  draw() {
    const gl = this.gl;
    gl.useProgram(this.showProgram);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.viewport(0, 0, this.width, this.height);
    gl.activeTexture(gl.TEXTURE1); gl.bindTexture(gl.TEXTURE_2D, this.palette);
    gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D, this.textures[this.cur]);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  }

  // The current field, row-major (integer read-back needs RGBA_INTEGER / UNSIGNED_INT).
  readField(w = this.width, h = this.height) {
    const gl = this.gl;
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.fbos[this.cur]);
    const rgba = new Uint32Array(w * h * 4);
    gl.readPixels(0, 0, w, h, gl.RGBA_INTEGER, gl.UNSIGNED_INT, rgba);
    const out = new Uint8Array(w * h);
    for (let i = 0; i < out.length; ++i) out[i] = rgba[4 * i];
    return out;
  }

  // Waits for the GPU (gl.finish() may return early).
  finish() { this.readField(1, 1); }

  stateAt(x, y) {
    const gl = this.gl;
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.fbos[this.cur]);
    const v = new Uint32Array(4);
    gl.readPixels(x, y, 1, 1, gl.RGBA_INTEGER, gl.UNSIGNED_INT, v);
    return v[0];
  }

  rendererName() {
    const ext = this.gl.getExtension("WEBGL_debug_renderer_info");
    return ext ? this.gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : this.gl.getParameter(this.gl.RENDERER);
  }
}

export function base64(bytes) {
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000)
    s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s);
}
