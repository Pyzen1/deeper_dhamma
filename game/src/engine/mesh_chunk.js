/**
 * Shared indexed geometry accumulator for procedural flora and geology chunks.
 * Supports optional wind-bend vertex attribute for foliage sway shaders.
 */
import * as THREE from "three";
import { TAU } from "./math_utils.js";

const _cardQ = new THREE.Quaternion();
const _cardE = new THREE.Euler(0, 0, 0, "YXZ");
const _cardV = new THREE.Vector3();

export class MeshChunk {
  /**
   * @param {string} kind
   * @param {{withBend?: boolean, withCustomNormals?: boolean}} [opts]
   */
  constructor(kind, { withBend = true, withCustomNormals = false } = {}) {
    this.kind = kind;
    this.withBend = withBend;
    this.withCustomNormals = withCustomNormals;
    this.pos = [];
    this.col = [];
    this.uv = [];
    this.bend = withBend ? [] : null;
    this.norm = withCustomNormals ? [] : null;
    this.ix = [];
    this._c = new THREE.Color();
  }

  get count() {
    return this.pos.length / 3;
  }

  vertex(x, y, z, hex, shade = 1.0, bend = 0.0, u = 0, v = 0) {
    this._c.setHex(hex);
    this.pos.push(x, y, z);
    this.col.push(
      Math.min(1, this._c.r * shade),
      Math.min(1, this._c.g * shade),
      Math.min(1, this._c.b * shade)
    );
    if (this.withBend) this.bend.push(bend);
    this.uv.push(u, v);
  }

  /** Convenience helper for static geometry (geology) with no wind bend. */
  vertexUV(x, y, z, hex, shade = 1.0, u = 0, v = 0) {
    this.vertex(x, y, z, hex, shade, 0, u, v);
  }

  strip(start, cols, close = true) {
    for (let i = 0; i < cols; i++) {
      const a = start + i;
      const b = a + 1;
      const c = a + cols + 1;
      const d = c + 1;
      if (close) this.ix.push(a, c, b, b, c, d);
      else this.ix.push(a, b, c, b, d, c);
    }
  }

  /** Lofted tapered organic tube along a polyline (trunks, limbs, roots, culms, stems). */
  stalk(pts, radii, hex, segs = 6, bend = 0, uvScaleU = 1.0, uvScaleV = 0.25) {
    const t = new THREE.Vector3();
    const u = new THREE.Vector3();
    const v = new THREE.Vector3();
    const up = new THREE.Vector3(0, 1, 0);
    let len = 0;
    for (let i = 0; i < pts.length; i++) {
      const [px, py, pz] = pts[i];
      if (i > 0) {
        const [lx, ly, lz] = pts[i - 1];
        len += Math.hypot(px - lx, py - ly, pz - lz);
      }
      const next = pts[Math.min(pts.length - 1, i + 1)];
      const prev = pts[Math.max(0, i - 1)];
      t.set(next[0] - prev[0], next[1] - prev[1], next[2] - prev[2]);
      if (t.lengthSq() < 1e-8) t.set(0, 1, 0);
      t.normalize();
      if (Math.abs(t.y) > 0.92) u.set(1, 0, 0).cross(t).normalize();
      else u.copy(up).cross(t).normalize();
      v.crossVectors(t, u).normalize();

      const r = radii[Math.min(radii.length - 1, i)];
      const row = this.count;
      const frac = i / Math.max(1, pts.length - 1);
      for (let s = 0; s <= segs; s++) {
        const a = (TAU * s) / segs;
        const ca = Math.cos(a);
        const sa = Math.sin(a);
        const shade = 0.72 + 0.34 * (0.5 + 0.5 * ca);
        this.vertex(
          px + (u.x * ca + v.x * sa) * r,
          py + (u.y * ca + v.y * sa) * r,
          pz + (u.z * ca + v.z * sa) * r,
          hex,
          shade,
          bend * frac,
          (s / segs) * uvScaleU,
          len * uvScaleV
        );
      }
      if (i > 0) this.strip(row - segs - 1, segs, false);
    }
  }

  /** Multi-harmonic fluted bark trunk/limb with crevice-to-ridge shading & warm albedo. */
  flutedTrunk(pts, radii, hex = 0xf3e1ca, segs = 14, fluteAmp = 0.085, fluteFreq = 7, ph = 0, uvU = 3.2, uvV = 0.42) {
    const t = new THREE.Vector3();
    const u = new THREE.Vector3();
    const v = new THREE.Vector3();
    const up = new THREE.Vector3(0, 1, 0);
    let len = 0;
    for (let i = 0; i < pts.length; i++) {
      const [px, py, pz] = pts[i];
      if (i > 0) {
        const [lx, ly, lz] = pts[i - 1];
        len += Math.hypot(px - lx, py - ly, pz - lz);
      }
      const next = pts[Math.min(pts.length - 1, i + 1)];
      const prev = pts[Math.max(0, i - 1)];
      t.set(next[0] - prev[0], next[1] - prev[1], next[2] - prev[2]);
      if (t.lengthSq() < 1e-8) t.set(0, 1, 0);
      t.normalize();
      if (Math.abs(t.y) > 0.92) u.set(1, 0, 0).cross(t).normalize();
      else u.copy(up).cross(t).normalize();
      v.crossVectors(t, u).normalize();

      const rBase = radii[Math.min(radii.length - 1, i)];
      const row = this.count;
      const frac = i / Math.max(1, pts.length - 1);
      const flare = 1 + 1.15 * Math.max(0, 0.38 - frac);
      for (let s = 0; s <= segs; s++) {
        const a = (TAU * s) / segs;
        const ca = Math.cos(a);
        const sa = Math.sin(a);
        const wave = 0.65 * Math.cos(fluteFreq * a + ph) + 0.35 * Math.sin((fluteFreq + 4) * a - ph * 1.7);
        const r = rBase * (1 + fluteAmp * flare * wave);
        const ridgeFactor = 0.5 + 0.5 * wave;
        const shade = (0.78 + 0.24 * (0.5 + 0.5 * ca)) * (0.80 + 0.32 * ridgeFactor);
        this.vertex(
          px + (u.x * ca + v.x * sa) * r,
          py + (u.y * ca + v.y * sa) * r,
          pz + (u.z * ca + v.z * sa) * r,
          hex,
          shade,
          0,
          (s / segs) * uvU,
          len * uvV
        );
      }
      if (i > 0) this.strip(row - segs - 1, segs, false);
    }
  }

  /** Stepped ringed Palmyra palm trunk with leaf-scar ridges & flared fibrous root bulb. */
  ringedPalmTrunk(pts, radii, segs = 14, rings = 22, uvU = 2.6, uvV = 0.55) {
    const curve = new THREE.CatmullRomCurve3(pts.map(([x, y, z]) => new THREE.Vector3(x, y, z)));
    const up = new THREE.Vector3(0, 1, 0);
    const u = new THREE.Vector3();
    const v = new THREE.Vector3();
    const totalLen = curve.getLength();
    const sampleR = (f) => {
      const idx = f * (radii.length - 1);
      const i0 = Math.floor(idx);
      const i1 = Math.min(radii.length - 1, i0 + 1);
      return radii[i0] + (radii[i1] - radii[i0]) * (idx - i0);
    };
    const steps = rings * 2;
    for (let i = 0; i <= steps; i++) {
      const f = i / steps;
      const p = curve.getPoint(f);
      const tan = curve.getTangent(f).normalize();
      if (Math.abs(tan.y) > 0.92) u.set(1, 0, 0).cross(tan).normalize();
      else u.copy(up).cross(tan).normalize();
      v.crossVectors(tan, u).normalize();

      const scarWave = Math.sin(f * rings * TAU);
      const bulb = f < 0.09 ? 1 + (1.42 - 1) * Math.pow(1 - f / 0.09, 1.8) : 1.0;
      const r = sampleR(f) * bulb * (1 + 0.055 * scarWave);
      const ridgeHex = scarWave > 0 ? 0xe5d4be : 0x9e8872;
      const row = this.count;
      for (let s = 0; s <= segs; s++) {
        const a = (TAU * s) / segs;
        const ca = Math.cos(a);
        const sa = Math.sin(a);
        const shade = (0.80 + 0.24 * (0.5 + 0.5 * ca)) * (scarWave > 0 ? 1.06 : 0.90);
        this.vertex(
          p.x + (u.x * ca + v.x * sa) * r,
          p.y + (u.y * ca + v.y * sa) * r,
          p.z + (u.z * ca + v.z * sa) * r,
          ridgeHex,
          shade,
          0,
          (s / segs) * uvU,
          f * totalLen * uvV
        );
      }
      if (i > 0) this.strip(row - segs - 1, segs, false);
    }
  }

  /** Sculpted ellipsoid (flower centers, fruits, shelf fungi, plumes). */
  oval(cx, cy, cz, rx, ry, rz, hex, segU = 7, segV = 4, bend = 0) {
    for (let iv = 0; iv <= segV; iv++) {
      const phi = (iv / segV) * Math.PI;
      const sy = Math.cos(phi);
      const sr = Math.sin(phi);
      const row = this.count;
      for (let iu = 0; iu <= segU; iu++) {
        const th = (iu / segU) * TAU;
        const ct = Math.cos(th);
        const st = Math.sin(th);
        const shade = 0.62 + 0.48 * (0.5 + 0.5 * sy);
        this.vertex(cx + ct * sr * rx, cy + sy * ry, cz + st * sr * rz, hex, shade, bend, iu / segU, iv / segV);
      }
      if (iv > 0) this.strip(row - segU - 1, segU, true);
    }
  }

  /** Arched multi-segment 3D leaf/petal with central midrib crease & veinUV shading. */
  leaf(x, y, z, yaw, len, width, rise, arch, hex, bend = 0, mode = "point", rand = Math.random, segOverride = 0) {
    const c = Math.cos(yaw);
    const s = Math.sin(yaw);
    const curl = len * (rand() - 0.5) * 0.24;
    const segs = segOverride > 0 ? segOverride : mode === "dry" ? 3 : len < 0.35 ? 2 : 3;
    for (let i = 0; i <= segs; i++) {
      const t = i / segs;
      const shape = Math.sin(Math.PI * t);
      let w;
      if (mode === "point") w = width * Math.pow(0.005 + shape, 0.85);
      else if (mode === "petal") w = width * shape * (t + 0.44) * 0.88;
      else if (mode === "dry") w = width * Math.pow(0.005 + shape, 0.65) * (i % 2 === 0 ? 0.78 : 1.0);
      else w = width * Math.pow(0.005 + shape, 0.48);

      const d = len * t;
      const off = curl * t * t;
      const px = x + c * d - s * off;
      const pz = z + s * d + c * off;
      const py = y + t * rise + Math.sin(t * Math.PI) * arch;
      const row = this.count;
      const veinV = mode === "petal" ? 0 : t + 0.01;
      const sh = 0.62 + 0.58 * t;
      const ridgeLift = w * (mode === "petal" ? -0.22 : 0.24);
      this.vertex(px - s * w, py, pz + c * w, hex, sh * 0.94, bend * t, -1, veinV);
      this.vertex(px, py + ridgeLift, pz, hex, sh * 1.24, bend * t, 0, veinV);
      this.vertex(px + s * w, py, pz - c * w, hex, sh * 0.78, bend * t, 1, veinV);
      if (i > 0) this.strip(row - 3, 2, true);
    }
  }

  /** Oriented rock/masonry box with per-face shading and scaled UVs. */
  addBox(cx, cy, cz, sx, sy, sz, yaw, pitch, roll, hex, shadeBase = 1.0, uvScale = 0.25) {
    const q = new THREE.Quaternion().setFromEuler(new THREE.Euler(pitch, yaw, roll, "YXZ"));
    const v = new THREE.Vector3();
    const hx = sx * 0.5;
    const hy = sy * 0.5;
    const hz = sz * 0.5;
    const faces = [
      { pts: [[hx, -hy, hz], [hx, -hy, -hz], [hx, hy, -hz], [hx, hy, hz]], sh: 0.92, u: sz, v: sy },
      { pts: [[-hx, -hy, -hz], [-hx, -hy, hz], [-hx, hy, hz], [-hx, hy, -hz]], sh: 0.78, u: sz, v: sy },
      { pts: [[-hx, hy, hz], [hx, hy, hz], [hx, hy, -hz], [-hx, hy, -hz]], sh: 1.12, u: sx, v: sz },
      { pts: [[-hx, -hy, -hz], [hx, -hy, -hz], [hx, -hy, hz], [-hx, -hy, hz]], sh: 0.52, u: sx, v: sz },
      { pts: [[-hx, -hy, hz], [hx, -hy, hz], [hx, hy, hz], [-hx, hy, hz]], sh: 0.98, u: sx, v: sy },
      { pts: [[hx, -hy, -hz], [-hx, -hy, -hz], [-hx, hy, -hz], [hx, hy, -hz]], sh: 0.72, u: sx, v: sy },
    ];
    for (const f of faces) {
      const b = this.count;
      const uvs = [[0, 0], [f.u * uvScale, 0], [f.u * uvScale, f.v * uvScale], [0, f.v * uvScale]];
      for (let i = 0; i < 4; i++) {
        v.set(f.pts[i][0], f.pts[i][1], f.pts[i][2]).applyQuaternion(q);
        this.vertexUV(cx + v.x, cy + v.y, cz + v.z, hex, shadeBase * f.sh, uvs[i][0], uvs[i][1]);
      }
      this.ix.push(b, b + 1, b + 2, b, b + 2, b + 3);
    }
  }

  /** Faceted geological dome, boulder, mound, or terraced earthen form. */
  addFacetedMound(cx, cy, cz, rx, ry, rz, segU, segV, hex, noiseFn, yaw = 0, uvScale = 0.22, flattenTop = 0) {
    const c = Math.cos(yaw);
    const s = Math.sin(yaw);
    const baseRings = [];
    for (let iv = 0; iv <= segV; iv++) {
      const t = iv / segV;
      const row = this.count;
      baseRings.push(row);
      const radScale = Math.pow(Math.max(1e-4, Math.cos(t * Math.PI * 0.495)), flattenTop > 0 ? 0.52 : 0.74);
      let yNorm = Math.sin(t * Math.PI * 0.495);
      if (flattenTop > 0 && yNorm > flattenTop) {
        yNorm = flattenTop + (yNorm - flattenTop) * 0.25;
      }
      for (let iu = 0; iu <= segU; iu++) {
        const a = (TAU * iu) / segU;
        const w = noiseFn ? noiseFn(a, t) : 1.0;
        const lx = Math.cos(a) * rx * radScale * w;
        const lz = Math.sin(a) * rz * radScale * w;
        const ly = ry * (yNorm - 0.14);
        const wx = cx + lx * c - lz * s;
        const wz = cz + lx * s + lz * c;
        const shade = (0.48 + 0.64 * t) * (0.9 + 0.18 * w);
        this.vertexUV(wx, cy + ly, wz, hex, shade, (iu / segU) * (rx + rz) * uvScale * 0.5, t * ry * uvScale);
      }
      if (iv > 0) {
        const prev = baseRings[iv - 1];
        for (let iu = 0; iu < segU; iu++) {
          const a = prev + iu;
          const b = a + 1;
          const d = row + iu;
          const e = d + 1;
          this.ix.push(a, d, b, b, d, e);
        }
      }
    }
  }

  /**
   * Adds a 2-triangle oriented foliage sprig quad (UV 0..1).
   * When withCustomNormals is enabled, computes smooth outward spherical normals
   * relative to crownCenter ([ccx, ccy, ccz, yBias=0.45]) for cohesive crown shading.
   */
  addFoliageCard(cx, cy, cz, w, h, yaw, pitch, roll, hex = 0xffffff, shade = 1.0, bend = 0.25, crownCenter = null) {
    _cardE.set(pitch, yaw, roll, "YXZ");
    _cardQ.setFromEuler(_cardE);
    const hw = w * 0.5;
    const hh = h * 0.5;
    const ccx = crownCenter ? crownCenter[0] : cx;
    const ccy = crownCenter ? crownCenter[1] : cy;
    const ccz = crownCenter ? crownCenter[2] : cz;
    const yBias = crownCenter && crownCenter.length > 3 ? crownCenter[3] : 0.45;
    const corners = [
      [-hw, -hh, 0, 0, 0],
      [hw, -hh, 0, 1, 0],
      [hw, hh, 0, 1, 1],
      [-hw, hh, 0, 0, 1],
    ];
    const b = this.count;
    for (const [lx, ly, lz, u, vt] of corners) {
      _cardV.set(lx, ly, lz).applyQuaternion(_cardQ);
      const vx = cx + _cardV.x;
      const vy = cy + _cardV.y;
      const vz = cz + _cardV.z;
      this.vertex(vx, vy, vz, hex, shade, bend * (vt > 0.5 ? 1.0 : 0.45), u, vt);
      if (this.withCustomNormals) {
        let nx = vx - ccx;
        let ny = (vy - ccy) + yBias;
        let nz = vz - ccz;
        const len = Math.hypot(nx, ny, nz);
        if (len < 1e-4) {
          nx = 0; ny = 1; nz = 0;
        } else {
          nx /= len; ny /= len; nz /= len;
        }
        this.norm.push(nx, ny, nz);
      }
    }
    this.ix.push(b, b + 1, b + 2, b, b + 2, b + 3);
  }

  buildGeometry() {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.Float32BufferAttribute(this.pos, 3));
    geo.setAttribute("color", new THREE.Float32BufferAttribute(this.col, 3));
    geo.setAttribute("uv", new THREE.Float32BufferAttribute(this.uv, 2));
    if (this.withBend) {
      geo.setAttribute("bend", new THREE.Float32BufferAttribute(this.bend, 1));
    }
    geo.setIndex(this.ix);
    if (this.withCustomNormals) {
      geo.setAttribute("normal", new THREE.Float32BufferAttribute(this.norm, 3));
    } else {
      geo.computeVertexNormals();
    }
    return geo;
  }
}
