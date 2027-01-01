/**
 * Cohesive human-scale Ancient India (5th-century BCE) 3D botanical builder.
 * Metric scale: 1 world unit ≈ 1 meter (walker ≈ 1.75m, trees 4.5–38m, wildflowers 0.22–0.52m).
 *
 * Includes:
 *   - 5 hero tree species: Nigrodha (Banyan), Sāla, Amba (Mango), Veḷu (Bamboo), Tāla (Palmyra)
 *   - 3 multi-part distant instanced perimeter archetypes (real barkMat + ~110-leaf crowns)
 *   - Mossy fallen sāla logs with shelf bracket fungi & fern collars
 *   - Fluted Vammika termite mounds (MN 23)
 *   - Plumed Kusa/Munja grass, pinnate ferns, Indian wildflowers (marigold, jasmine, wild indigo)
 *   - Raised-stem 20-petal sacred lotuses, mossy sandstone boulders, ~4,500 turf micro-tufts, ~2,200 fallen leaves
 */
import * as THREE from "three";

const TAU = Math.PI * 2;
const HALF_PI = Math.PI * 0.5;

/** Accumulates vertices, vertex colors, UVs, and wind-bend weights into spatial chunks. */
class ChunkMesh {
  constructor(kind) {
    this.kind = kind;
    this.pos = [];
    this.col = [];
    this.uv = [];
    this.bend = [];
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
    this.bend.push(bend);
    this.uv.push(u, v);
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

  /** Fast 4-vertex folded diamond leaf blade for distant instanced canopy archetypes. */
  quickLeaf(x, y, z, yaw, len, w, rise, arch, hex, bend = 0.22) {
    const c = Math.cos(yaw);
    const s = Math.sin(yaw);
    const mx = x + c * len * 0.5;
    const mz = z + s * len * 0.5;
    const my = y + rise * 0.5 + arch;
    const b = this.count;
    this.vertex(x, y, z, hex, 0.65, 0, 0, 0.05);
    this.vertex(mx - s * w, my - w * 0.18, mz + c * w, hex, 0.96, bend * 0.5, -1, 0.5);
    this.vertex(mx + s * w, my - w * 0.18, mz - c * w, hex, 0.80, bend * 0.5, 1, 0.5);
    this.vertex(x + c * len, y + rise, z + s * len, hex, 1.26, bend, 0, 1.0);
    this.ix.push(b, b + 1, b + 3, b, b + 3, b + 2);
  }

  buildGeometry() {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.Float32BufferAttribute(this.pos, 3));
    geo.setAttribute("color", new THREE.Float32BufferAttribute(this.col, 3));
    geo.setAttribute("uv", new THREE.Float32BufferAttribute(this.uv, 2));
    geo.setAttribute("bend", new THREE.Float32BufferAttribute(this.bend, 1));
    geo.setIndex(this.ix);
    geo.computeVertexNormals();
    return geo;
  }
}

/**
 * Builds 3 hero-grade multi-part instanced perimeter tree archetypes sharing
 * identical bark fluting/ringing, buttress roots, and curved veinUV leaf fidelity:
 *   - sala:    12-seg fluted bole + 6 buttress roots + 5 limbs + 12 twigs + ~190 curved 2-seg leaves
 *   - banyan:  12-seg fluted bole + 6 buttress roots + 5 limbs + 12 twigs + 4 prop roots + ~200 curved 2-seg leaves
 *   - palmyra: 12-seg ringed palm trunk (18 scars + root bulb + boots) + 16×9 = 144 curved fan leaflets
 */
export function buildDistantArchetypeGeometries() {
  const makeRng = (seed) => {
    let s = seed | 0;
    return () => {
      s = (Math.imul(s, 1664525) + 1013904223) | 0;
      return (s >>> 0) / 4294967296;
    };
  };
  const pickR = (arr, r) => arr[Math.floor(r() * arr.length)];
  const salaColors = [0x3e6b2c, 0x4c7a33, 0x5c8a3a, 0x6f9840, 0x84a844];
  const banyanColors = [0x36642a, 0x437330, 0x548336, 0x68923c, 0x7ca242];
  const palmColors = [0x4c7230, 0x5b8236, 0x6c903e, 0x7e9e46];

  const addLocalButtresses = (ch, count, rBase, len, ph) => {
    for (let k = 0; k < count; k++) {
      const a = (TAU * k) / count + ph;
      const ca = Math.cos(a);
      const sa = Math.sin(a);
      ch.stalk(
        [
          [ca * rBase * 0.35, rBase * 1.1, sa * rBase * 0.35],
          [ca * rBase * 1.05, rBase * 0.35, sa * rBase * 1.05],
          [ca * len, -0.22, sa * len],
        ],
        [rBase * 0.34, rBase * 0.22, rBase * 0.06],
        0xead4ba,
        5,
        0,
        1.4,
        0.38
      );
    }
  };

  // --- Archetype 1: Sāla (hero-grade fluted bark + 6 roots + 12 twigs + ~190 curved veined leaves) ---
  const sTrunk = new ChunkMesh("bark");
  const sCrown = new ChunkMesh("flora");
  {
    const r = makeRng(1041);
    sTrunk.flutedTrunk(
      [[0, -0.45, 0], [0.06, 2.2, 0.04], [-0.04, 5.4, -0.05], [0.08, 8.3, 0.02]],
      [0.86, 0.46, 0.35, 0.22],
      0xf3e1ca,
      12,
      0.085,
      7,
      0.4,
      3.2,
      0.42
    );
    addLocalButtresses(sTrunk, 6, 0.72, 1.55, 0.4);
    for (let b = 0; b < 5; b++) {
      const a = (b / 5) * TAU + r() * 0.35;
      const dist = 2.1 + r() * 0.85;
      const bx = Math.cos(a) * dist;
      const bz = Math.sin(a) * dist;
      const by = 8.9 + r() * 1.3;
      sTrunk.flutedTrunk(
        [[0.04, 6.1 + b * 0.38, 0.0], [bx * 0.52, 7.6 + r() * 0.45, bz * 0.52], [bx, by, bz]],
        [0.24, 0.15, 0.07],
        0xead4ba,
        7,
        0.04,
        5,
        b,
        1.6,
        0.4
      );
      const twigCount = b < 2 ? 3 : 2;
      for (let tw = 0; tw < twigCount; tw++) {
        const ta = a + (tw - (twigCount - 1) * 0.5) * 0.72;
        const tLen = 0.95 + r() * 0.55;
        const tx = bx + Math.cos(ta) * tLen;
        const tz = bz + Math.sin(ta) * tLen;
        const ty = by + 0.35 + r() * 0.65;
        sTrunk.stalk([[bx, by, bz], [tx, ty, tz]], [0.07, 0.025], 0xdec5a6, 4, 0, 1.0, 0.4);
        for (let i = 0; i < 14; i++) {
          const la = ta + i * 2.399;
          const rr = Math.sqrt(i / 14) * 1.35;
          const col = i < 5 ? salaColors[0] : pickR(salaColors, r);
          sCrown.leaf(
            tx + Math.cos(la) * rr * 0.68,
            ty + (r() - 0.38) * 1.25,
            tz + Math.sin(la) * rr * 0.68,
            la + (r() - 0.5) * 0.7,
            0.58 + r() * 0.34,
            0.24 + r() * 0.08,
            (r() - 0.32) * 0.45,
            0.14 + r() * 0.12,
            col,
            0.26,
            i < 5 ? "round" : "point",
            r,
            2
          );
        }
      }
    }
    // Apex spray (22 curved veined leaves)
    for (let i = 0; i < 22; i++) {
      const la = i * 2.399;
      const rr = Math.sqrt(i / 22) * 1.35;
      sCrown.leaf(Math.cos(la) * rr, 10.6 + r() * 1.1, Math.sin(la) * rr, la, 0.62 + r() * 0.32, 0.27, 0.08 + r() * 0.34, 0.16, pickR(salaColors, r), 0.28, "point", r, 2);
    }
  }

  // --- Archetype 2: Banyan / Mango (hero-grade fluted bark + 6 roots + 4 prop roots + ~200 curved veined leaves) ---
  const bTrunk = new ChunkMesh("bark");
  const bCrown = new ChunkMesh("flora");
  {
    const r = makeRng(2083);
    bTrunk.flutedTrunk(
      [[0, -0.45, 0], [0.05, 1.6, -0.05], [-0.04, 3.8, 0.04], [0, 5.5, 0]],
      [1.14, 0.60, 0.48, 0.34],
      0xf2dfc6,
      12,
      0.095,
      8,
      1.1,
      3.4,
      0.42
    );
    addLocalButtresses(bTrunk, 6, 0.96, 2.05, 1.1);
    for (let b = 0; b < 5; b++) {
      const a = (b / 5) * TAU + r() * 0.32;
      const dist = 2.6 + r() * 0.9;
      const bx = Math.cos(a) * dist;
      const bz = Math.sin(a) * dist;
      const by = 6.2 + r() * 1.1;
      bTrunk.flutedTrunk(
        [[0, 4.1 + (b % 2) * 0.35, 0], [bx * 0.54, 5.4 + r() * 0.38, bz * 0.54], [bx, by, bz]],
        [0.30, 0.19, 0.085],
        0xe8d1b5,
        7,
        0.045,
        5,
        b,
        1.8,
        0.4
      );
      if (b < 4) {
        const px = bx * 0.72;
        const pz = bz * 0.72;
        const py = by - 0.35;
        bTrunk.stalk(
          [[px, py, pz], [px + (r() - 0.5) * 0.35, py * 0.5, pz + (r() - 0.5) * 0.35], [px, -0.25, pz]],
          [0.095, 0.068, 0.13],
          0xe2c9aa,
          6,
          0,
          1.2,
          0.38
        );
      }
      const twigCount = b < 2 ? 3 : 2;
      for (let tw = 0; tw < twigCount; tw++) {
        const ta = a + (tw - (twigCount - 1) * 0.5) * 0.76;
        const tLen = 1.05 + r() * 0.55;
        const tx = bx + Math.cos(ta) * tLen;
        const tz = bz + Math.sin(ta) * tLen;
        const ty = by + 0.35 + r() * 0.6;
        bTrunk.stalk([[bx, by, bz], [tx, ty, tz]], [0.08, 0.03], 0xdbc1a2, 4, 0, 1.0, 0.4);
        for (let i = 0; i < 14; i++) {
          const la = ta + i * 2.399;
          const rr = Math.sqrt(i / 14) * 1.48;
          const col = i < 5 ? banyanColors[0] : pickR(banyanColors, r);
          bCrown.leaf(
            tx + Math.cos(la) * rr * 0.7,
            ty + (r() - 0.38) * 1.25,
            tz + Math.sin(la) * rr * 0.7,
            la + (r() - 0.5) * 0.75,
            0.62 + r() * 0.34,
            0.27 + r() * 0.08,
            (r() - 0.32) * 0.42,
            0.16 + r() * 0.12,
            col,
            0.25,
            i < 5 ? "round" : "point",
            r,
            2
          );
        }
      }
    }
    // Upper dome cap (32 curved veined leaves)
    for (let i = 0; i < 32; i++) {
      const la = i * 2.399;
      const rr = Math.sqrt(i / 32) * 1.85;
      bCrown.leaf(Math.cos(la) * rr, 7.6 + r() * 1.0, Math.sin(la) * rr, la, 0.68 + r() * 0.32, 0.29, 0.06 + r() * 0.34, 0.18, pickR(banyanColors, r), 0.26, "point", r, 2);
    }
  }

  // --- Archetype 3: Palmyra Fan Palm (ringed trunk + bulb + boots + 16×9 = 144 curved fan leaflets) ---
  const pTrunk = new ChunkMesh("bark");
  const pCrown = new ChunkMesh("flora");
  {
    const r = makeRng(3119);
    const pts = [
      [0, -0.35, 0],
      [0.24, 2.8, 0.10],
      [0.58, 6.2, 0.18],
      [0.72, 9.2, 0.14],
      [0.64, 11.4, 0.06],
    ];
    pTrunk.ringedPalmTrunk(pts, [0.46, 0.36, 0.30, 0.26, 0.24], 12, 18, 2.6, 0.55);
    const top = pts[pts.length - 1];
    // Crownshaft petiole-base boots
    for (let c = 0; c < 8; c++) {
      const a = (c / 8) * TAU;
      pTrunk.stalk(
        [[top[0] + Math.cos(a) * 0.14, top[1] - 0.55, top[2] + Math.sin(a) * 0.14], [top[0] + Math.cos(a) * 0.44, top[1] - 0.06, top[2] + Math.sin(a) * 0.44]],
        [0.11, 0.065],
        0xcab59c,
        4,
        0,
        0.8,
        0.4
      );
    }
    // 16 arched petioles × 9 slender curved pleated fan leaflets = 144 blades
    for (let f = 0; f < 16; f++) {
      const a = (f / 16) * TAU + (f % 2) * 0.12;
      const tier = f % 3;
      const petLen = tier === 0 ? 1.45 : tier === 1 ? 1.72 : 1.25;
      const rise = tier === 0 ? 0.65 : tier === 1 ? -0.15 : 1.25;
      const hx = top[0] + Math.cos(a) * petLen;
      const hz = top[2] + Math.sin(a) * petLen;
      const hy = top[1] + rise;
      pTrunk.stalk([[top[0], top[1], top[2]], [hx, hy, hz]], [0.065, 0.032], 0x8f7a60, 4, 0, 0.8, 0.4);
      for (let lf = -4; lf <= 4; lf++) {
        const fanA = a + lf * 0.21;
        const lLen = (tier === 1 ? 1.38 : 1.18) - Math.abs(lf) * 0.08;
        pCrown.leaf(
          hx,
          hy,
          hz,
          fanA,
          lLen,
          0.095,
          tier === 1 ? -0.58 : -0.12,
          0.22 + (4 - Math.abs(lf)) * 0.025,
          pickR(palmColors, r),
          0.32,
          "point",
          r,
          2
        );
      }
    }
  }

  // --- Archetype 4: Pipal / Assattha (pale silver-ash trunk, no prop-roots, heart-leaf dome) ---
  const piTrunk = new ChunkMesh("bark");
  const piCrown = new ChunkMesh("flora");
  {
    const r = makeRng(4211);
    const pipalColors = [0x2e6426, 0x3b762d, 0x4c8a34, 0x629b3e, 0x9ab046];
    piTrunk.flutedTrunk(
      [[0, -0.45, 0], [0.06, 1.8, -0.04], [-0.04, 4.1, 0.05], [0.02, 5.9, 0]],
      [1.06, 0.56, 0.44, 0.30],
      0xeee8dc,
      12,
      0.09,
      8,
      0.7,
      3.2,
      0.42
    );
    addLocalButtresses(piTrunk, 6, 0.90, 1.95, 0.7);
    for (let b = 0; b < 5; b++) {
      const a = (b / 5) * TAU + r() * 0.3;
      const dist = 2.7 + r() * 0.85;
      const bx = Math.cos(a) * dist;
      const bz = Math.sin(a) * dist;
      const by = 6.9 + r() * 1.1;
      piTrunk.flutedTrunk(
        [[0, 4.6 + (b % 2) * 0.35, 0], [bx * 0.52, 6.0 + r() * 0.4, bz * 0.52], [bx, by, bz]],
        [0.26, 0.16, 0.07],
        0xeae2d4,
        7,
        0.04,
        5,
        b,
        1.6,
        0.4
      );
      for (let tw = 0; tw < 2; tw++) {
        const ta = a + (tw === 0 ? -0.48 : 0.48);
        const tx = bx + Math.cos(ta) * 1.15;
        const tz = bz + Math.sin(ta) * 1.15;
        const ty = by + 0.45 + r() * 0.5;
        piTrunk.stalk([[bx, by, bz], [tx, ty, tz]], [0.07, 0.026], 0xe2d8c6, 4, 0, 1.0, 0.4);
        for (let i = 0; i < 16; i++) {
          const la = ta + i * 2.399;
          const rr = Math.sqrt(i / 16) * 1.45;
          piCrown.leaf(
            tx + Math.cos(la) * rr * 0.72,
            ty + (r() - 0.35) * 1.2,
            tz + Math.sin(la) * rr * 0.72,
            la,
            0.58 + r() * 0.3,
            0.29,
            (r() - 0.35) * 0.36,
            0.14,
            pickR(pipalColors, r),
            0.38,
            "point",
            r,
            2
          );
        }
      }
    }
    for (let i = 0; i < 28; i++) {
      const la = i * 2.399;
      const rr = Math.sqrt(i / 28) * 1.75;
      piCrown.leaf(Math.cos(la) * rr, 8.2 + r() * 1.0, Math.sin(la) * rr, la, 0.64 + r() * 0.3, 0.30, 0.08 + r() * 0.3, 0.16, pickR(pipalColors, r), 0.40, "point", r, 2);
    }
  }

  // --- Archetype 5: Flat-Topped Savanna Acacia (wide umbrella crown, Doab/Kuru horizon) ---
  const aTrunk = new ChunkMesh("bark");
  const aCrown = new ChunkMesh("flora");
  {
    const r = makeRng(5303);
    const acColors = [0x5d7236, 0x6f8440, 0x7f9048, 0x4f632e];
    aTrunk.flutedTrunk(
      [[0, -0.45, 0], [0.18, 1.8, 0.08], [0.28, 3.6, 0.14]],
      [0.62, 0.38, 0.28],
      0x9b866e,
      10,
      0.07,
      6,
      0.2,
      2.6,
      0.42
    );
    addLocalButtresses(aTrunk, 5, 0.56, 1.25, 0.2);
    for (let b = 0; b < 5; b++) {
      const a = (b / 5) * TAU + r() * 0.25;
      const dist = 3.1 + r() * 0.7;
      const bx = 0.28 + Math.cos(a) * dist;
      const bz = 0.14 + Math.sin(a) * dist;
      const by = 5.6 + r() * 0.45;
      aTrunk.stalk([[0.28, 3.4, 0.14], [bx * 0.58, 4.7, bz * 0.58], [bx, by, bz]], [0.20, 0.12, 0.055], 0x8d7860, 5, 0, 1.2, 0.4);
      for (let i = 0; i < 24; i++) {
        const la = a + i * 2.399;
        const rr = Math.sqrt(i / 24) * 1.9;
        aCrown.leaf(
          bx + Math.cos(la) * rr,
          by + (r() - 0.5) * 0.52,
          bz + Math.sin(la) * rr,
          la,
          0.54 + r() * 0.24,
          0.18,
          (r() - 0.5) * 0.18,
          0.08,
          pickR(acColors, r),
          0.28,
          "point",
          r,
          2
        );
      }
    }
    for (let i = 0; i < 26; i++) {
      const la = i * 2.399;
      const rr = Math.sqrt(i / 26) * 2.2;
      aCrown.leaf(0.28 + Math.cos(la) * rr, 6.0 + r() * 0.42, 0.14 + Math.sin(la) * rr, la, 0.56 + r() * 0.2, 0.18, 0.04, 0.08, pickR(acColors, r), 0.30, "point", r, 2);
    }
  }

  // --- Archetype 6: Palāsa / Flame of the Forest (vermilion-orange blossom crown) ---
  const flTrunk = new ChunkMesh("bark");
  const flCrown = new ChunkMesh("flora");
  {
    const r = makeRng(6421);
    const flLeaf = [0x4c712e, 0x5c8034];
    const flBloom = [0xe6491c, 0xf26b20, 0xfc8e2a];
    flTrunk.flutedTrunk(
      [[0, -0.45, 0], [-0.22, 1.9, 0.15], [0.16, 4.1, -0.10], [0.24, 5.8, 0.05]],
      [0.68, 0.44, 0.32, 0.20],
      0x9a8878,
      10,
      0.095,
      6,
      0.9,
      2.6,
      0.42
    );
    addLocalButtresses(flTrunk, 5, 0.60, 1.3, 0.9);
    for (let b = 0; b < 5; b++) {
      const a = (b / 5) * TAU + r() * 0.35;
      const dist = 2.0 + r() * 0.85;
      const bx = 0.2 + Math.cos(a) * dist;
      const bz = Math.sin(a) * dist;
      const by = 6.6 + r() * 1.4;
      flTrunk.stalk([[0.18, 4.6 + (b % 2) * 0.5, 0], [bx, by, bz]], [0.18, 0.06], 0x8e7c6c, 5, 0, 1.2, 0.4);
      for (let i = 0; i < 18; i++) {
        const la = a + i * 2.399;
        const rr = Math.sqrt(i / 18) * 1.4;
        const isBloom = i % 3 !== 0;
        flCrown.leaf(
          bx + Math.cos(la) * rr * 0.72,
          by + (r() - 0.35) * 1.15,
          bz + Math.sin(la) * rr * 0.72,
          la,
          isBloom ? 0.42 + r() * 0.18 : 0.55 + r() * 0.2,
          isBloom ? 0.22 : 0.25,
          (r() - 0.3) * 0.35,
          0.12,
          isBloom ? pickR(flBloom, r) : pickR(flLeaf, r),
          0.26,
          isBloom ? "petal" : "round",
          r,
          2
        );
      }
    }
  }

  return {
    sala: { trunkGeo: sTrunk.buildGeometry(), crownGeo: sCrown.buildGeometry() },
    banyan: { trunkGeo: bTrunk.buildGeometry(), crownGeo: bCrown.buildGeometry() },
    palmyra: { trunkGeo: pTrunk.buildGeometry(), crownGeo: pCrown.buildGeometry() },
    pipal: { trunkGeo: piTrunk.buildGeometry(), crownGeo: piCrown.buildGeometry() },
    acacia: { trunkGeo: aTrunk.buildGeometry(), crownGeo: aCrown.buildGeometry() },
    palasa: { trunkGeo: flTrunk.buildGeometry(), crownGeo: flCrown.buildGeometry() },
  };
}

/**
 * Populates all cohesive human-scale Ancient Indian trees, mossy fallen logs,
 * vammika termite mounds, sandstone boulders, water flora, plumed kusa grass,
 * wildflowers, pinnate ferns, turf micro-carpet, and fallen leaf litter.
 */
export function buildBotanicalWorld({
  root,
  recipe,
  terrainField,
  trailField,
  getTerrainHeight,
  getRiverCenterX,
  getRiverHalfWidth,
  getRiverSignedDistance,
  getPondSignedDistance,
  pondCenter,
  waterLevel,
  rand,
  heroTrees,
  fallenLogs,
  vammikaMounds,
  boulders,
  solidColliders,
  barkMat,
  rockMat,
  floraMat,
  clayMat,
}) {
  const chunks = new Map();
  const getChunk = (x, z, kind = "flora") => {
    const key = `${kind}:${Math.floor(x / 28)}:${Math.floor(z / 28)}`;
    let ch = chunks.get(key);
    if (!ch) {
      ch = new ChunkMesh(kind);
      chunks.set(key, ch);
    }
    return ch;
  };

  const range = (a, b) => a + (b - a) * rand();
  const pick = (arr) => arr[Math.floor(rand() * arr.length)];
  const lerpVal = (a, b, t) => a + (b - a) * t;

  // Authentic Ancient Indian botanical palette (10 species)
  const aridity = recipe?.palette?.aridity ?? 0.22;
  const greens = aridity > 0.6
    ? [0x7e8a42, 0x949a4c, 0x627036, 0xaba454, 0x74803e, 0x8d8848]
    : [0x588435, 0x6c963c, 0x3e652a, 0x869e44, 0x4b7732, 0x345a2c, 0x94aa46];
  const salaPalette = [0x366226, 0x2c5222, 0x4f7d2f, 0x638c36, 0x446d2c, 0x76963c];
  const banyanPalette = [0x2d5824, 0x39682a, 0x4a782f, 0x24491f, 0x5c8434];
  const pipalPalette = [0x2e6426, 0x3c772d, 0x4f8c35, 0x649b3f, 0x94a846, 0xb87e42];
  const mangoPalette = [0x244e23, 0x2f5e27, 0x3c6d2c, 0x567f30, 0x6b8f34];
  const bambooPalette = [0x6e8d38, 0x829f42, 0x5a792e, 0x98af4e];
  const palmPalette = [0x4c6f2f, 0x5f8236, 0x3e5e26, 0x749040];
  const palasaLeafPalette = [0x466d2d, 0x587e34, 0x68883a];
  const palasaBloomPalette = [0xe8481d, 0xf46d22, 0xff942e, 0xd83b18];
  const nimbaPalette = [0x467430, 0x5a8838, 0x6b9840, 0x3e6628];
  const acaciaPalette = [0x586d34, 0x6b803d, 0x7c8e46, 0x4d602c];
  const campakaPalette = [0x285626, 0x36682c, 0x467932, 0x558638];
  const simsapaPalette = [0x4b7334, 0x5e843c, 0x709244, 0x3d5e2b];
  const dryLeaves = [0xbc7c36, 0xa1622a, 0xd49a48, 0x8a512a, 0xc98b3e, 0x7c4f2b];
  const stoneTints = [0xffffff, 0xe2ddd2, 0xc8c2b4, 0xbab4a6, 0xc9bfa8];

  // --- Turf Grass Tuft (curved multi-segment blades with root AO) ---
  function addGrassTuft(x, z, scale = 1, blades = 5) {
    const ch = getChunk(x, z, "flora");
    const gy = getTerrainHeight(x, z);
    const baseHex = pick(greens);
    for (let i = 0; i < blades; i++) {
      const a = rand() * TAU;
      const dx = Math.cos(a);
      const dz = Math.sin(a);
      const h = range(0.28, 0.72) * scale;
      const w = range(0.022, 0.052) * scale;
      const ox = x + scale * range(-0.16, 0.16);
      const oz = z + scale * range(-0.16, 0.16);
      const lean = h * range(0.16, 0.68);
      const col = rand() < 0.6 ? baseHex : pick(greens);
      const b = ch.count;
      ch.vertex(ox - dz * w, gy - 0.02, oz + dx * w, col, 0.34, 0, -1, 0);
      ch.vertex(ox + dz * w, gy - 0.02, oz - dx * w, col, 0.42, 0, 1, 0);
      ch.vertex(ox + dx * lean * 0.32 - dz * w * 0.66, gy + h * 0.56, oz + dz * lean * 0.32 + dx * w * 0.66, col, 0.84, h * 0.25, -0.7, 0.5);
      ch.vertex(ox + dx * lean * 0.32 + dz * w * 0.66, gy + h * 0.56, oz + dz * lean * 0.32 - dx * w * 0.66, col, 0.98, h * 0.25, 0.7, 0.5);
      ch.vertex(ox + dx * lean, gy + h, oz + dz * lean, col, 1.46, h, 0, 1);
      ch.ix.push(b, b + 1, b + 2, b + 2, b + 1, b + 3, b + 2, b + 3, b + 4);
    }
    if (scale > 0.7) trailField.dab(x, z, Math.max(0.35, scale * 0.6), 1, 0.32);
  }

  // --- Tall Plumed Kusa / Munja Grass (0.8 – 1.4 m with silvery seed plumes) ---
  function addKusaGrass(x, z, scale = 1) {
    const ch = getChunk(x, z, "flora");
    const gy = getTerrainHeight(x, z);
    for (let i = 0; i < 8; i++) {
      const a = (i / 8) * TAU + rand() * 0.45;
      const len = range(0.75, 1.32) * scale;
      ch.leaf(x + range(-0.18, 0.18), gy + 0.02, z + range(-0.18, 0.18), a, len, 0.055 * scale, len * range(0.55, 0.92), 0.24 * scale, pick([0x6b8f38, 0x829f46, 0x577830, 0x99ab4e]), 0.48 * scale, "point", rand, 3);
    }
    // 2–3 upright silvery-cream plumes
    const plumes = 2 + (rand() > 0.45 ? 1 : 0);
    for (let p = 0; p < plumes; p++) {
      const a = rand() * TAU;
      const ph = range(0.95, 1.42) * scale;
      const tx = x + Math.cos(a) * 0.22 * scale;
      const tz = z + Math.sin(a) * 0.22 * scale;
      ch.stalk([[x, gy, z], [(x + tx) * 0.5, gy + ph * 0.55, (z + tz) * 0.5], [tx, gy + ph, tz]], [0.022 * scale, 0.016 * scale, 0.010 * scale], 0x929b50, 4, 0.42 * scale);
      ch.oval(tx, gy + ph + 0.11 * scale, tz, 0.052 * scale, 0.19 * scale, 0.052 * scale, 0xe8e2cc, 6, 3, 0.45 * scale);
    }
    trailField.dab(x, z, 0.85 * scale, 1, 0.42);
  }

  // --- Broad Leafy Understory Bush ---
  function addBroadBush(x, z, scale = 1) {
    const ch = getChunk(x, z, "flora");
    const gy = getTerrainHeight(x, z);
    const n = 7 + Math.floor(rand() * 4);
    const baseHex = pick(greens);
    for (let i = 0; i < n; i++) {
      const len = scale * range(0.45, 0.92);
      ch.leaf(x, gy + 0.03, z, (TAU * i) / n + rand() * 0.38, len, len * range(0.18, 0.28), scale * range(0.18, 0.62), scale * range(0.18, 0.42), rand() < 0.7 ? baseHex : pick(greens), scale * 0.55, "point", rand, 3);
    }
    trailField.dab(x, z, scale * 1.1, 1, 0.52);
  }

  // --- True Pinnate 7-Frond Fern ---
  function addPinnateFern(x, z, scale = 1) {
    const ch = getChunk(x, z, "flora");
    const gy = getTerrainHeight(x, z);
    for (let f = 0; f < 7; f++) {
      const ang = (TAU * f) / 7 + rand() * 0.48;
      const ca = Math.cos(ang);
      const sa = Math.sin(ang);
      const len = scale * range(0.55, 0.98);
      const rise = scale * range(0.22, 0.56);
      const arch = scale * range(0.20, 0.36);
      const pts = [];
      const col = pick(greens);
      for (let s = 0; s <= 6; s++) {
        const t = s / 6;
        const px = x + ca * t * len;
        const pz = z + sa * t * len;
        const py = gy + 0.02 + t * rise + Math.sin(t * Math.PI) * arch;
        pts.push([px, py, pz]);
        if (s >= 1) {
          for (const side of [-1, 1]) {
            const la = ang + side * range(0.82, 1.12);
            const lLen = (1.14 - t) * scale * 0.30;
            const b = ch.count;
            ch.vertex(px, py, pz, col, 0.72, scale * t * 0.32, 0, 0.1);
            ch.vertex(px + Math.cos(la) * lLen * 0.58 - sa * 0.045 * scale, py + 0.04 * scale, pz + Math.sin(la) * lLen * 0.58 + ca * 0.045 * scale, col, 1.0, scale * t * 0.32, -0.8, 0.5);
            ch.vertex(px + Math.cos(la) * lLen, py + 0.055 * scale, pz + Math.sin(la) * lLen, col, 1.32, scale * t * 0.32, 0, 0.9);
            ch.vertex(px + Math.cos(la) * lLen * 0.5 + sa * 0.045 * scale, py + 0.045 * scale, pz + Math.sin(la) * lLen * 0.5 - ca * 0.045 * scale, col, 0.88, scale * t * 0.32, 0.8, 0.5);
            ch.ix.push(b, b + 1, b + 2, b, b + 2, b + 3);
          }
        }
      }
      ch.stalk(pts, [0.024, 0.020, 0.017, 0.014, 0.012, 0.009, 0.005].map((v) => v * scale), col, 3, scale * 0.32);
    }
    trailField.dab(x, z, scale * 0.9, 1, 0.54);
  }

  // --- Human-Scale Indian Wildflowers (0.22 – 0.52 m): marigold | jasmine | indigo ---
  function addIndianWildflowerCluster(x, z, kind, scale = 1) {
    const ch = getChunk(x, z, "flora");
    const gy = getTerrainHeight(x, z);
    const blooms = 3 + Math.floor(rand() * 3);
    for (let i = 0; i < blooms; i++) {
      const ox = x + range(-0.34, 0.34) * scale;
      const oz = z + range(-0.34, 0.34) * scale;
      const oy = getTerrainHeight(ox, oz);
      const h = range(0.22, 0.48) * scale;
      const a0 = rand() * TAU;
      const tx = ox + Math.cos(a0) * 0.06 * scale;
      const tz = oz + Math.sin(a0) * 0.06 * scale;
      ch.stalk([[ox, oy, oz], [tx, oy + h, tz]], [0.018 * scale, 0.012 * scale], 0x4f782b, 3, h * 0.45);
      // 2–3 basal leaves
      for (let lf = 0; lf < 2; lf++) {
        ch.leaf(ox, oy + h * 0.32, oz, a0 + lf * 2.6, 0.19 * scale, 0.055 * scale, 0.08 * scale, 0.04 * scale, 0x48722d, 0.12, "point", rand, 2);
      }

      if (kind === "marigold") {
        // Ruffled golden-saffron Tagetes pom-pom bloom
        const col = pick([0xf5a623, 0xe88a1e, 0xf7be32]);
        for (let p = 0; p < 8; p++) {
          ch.leaf(tx, oy + h, tz, a0 + (TAU * p) / 8, 0.13 * scale, 0.068 * scale, 0.05 * scale, 0.04 * scale, col, h * 0.4, "petal", rand, 2);
        }
        ch.oval(tx, oy + h + 0.03 * scale, tz, 0.075 * scale, 0.058 * scale, 0.075 * scale, 0xd86b14, 6, 3, h * 0.4);
      } else if (kind === "jasmine") {
        // Star-like 5-petal ivory mallikā jasmine
        for (let p = 0; p < 5; p++) {
          ch.leaf(tx, oy + h, tz, a0 + (TAU * p) / 5, 0.135 * scale, 0.052 * scale, 0.025 * scale, 0.02 * scale, 0xfbf8ee, h * 0.4, "petal", rand, 2);
        }
        ch.oval(tx, oy + h + 0.02 * scale, tz, 0.028 * scale, 0.022 * scale, 0.028 * scale, 0xe8c44a, 5, 2, h * 0.4);
      } else {
        // Blue-violet wild indigo raceme spikes
        const col = pick([0x5a6cc8, 0x6d5bc2, 0x4b74b8]);
        for (let s = 0; s < 5; s++) {
          const sy = oy + h * (0.58 + s * 0.11);
          ch.oval(tx + Math.cos(s * 2.1) * 0.045 * scale, sy, tz + Math.sin(s * 2.1) * 0.045 * scale, 0.038 * scale, 0.032 * scale, 0.038 * scale, col, 5, 3, h * 0.42);
        }
      }
    }
    trailField.dab(x, z, 0.48 * scale, 1, 0.28);
  }

  // --- Sculpted Multi-Harmonic Sandstone Boulder ---
  function addBoulder(x, z, r, detailed = false) {
    const ch = getChunk(x, z, "rock");
    const gy = getTerrainHeight(x, z);
    const segU = detailed ? 14 : r < 0.35 ? 6 : 9;
    const segV = detailed ? 6 : r < 0.35 ? 3 : 4;
    const h = r * range(0.46, 0.86);
    const asp = range(0.70, 1.06);
    const tint = pick(stoneTints);
    const lean = range(-0.20, 0.20);
    const ph = rand() * TAU;
    for (let iv = 0; iv <= segV; iv++) {
      const t = iv / segV;
      const row = ch.count;
      const rad = r * Math.pow(1e-4 + Math.cos(t * HALF_PI * 0.98), 0.72);
      for (let iu = 0; iu <= segU; iu++) {
        const a = (TAU * iu) / segU;
        const rr = rad * (0.94 + 0.13 * Math.sin(3 * a + ph) + 0.055 * Math.cos(7 * a + iv * 2 + ph));
        ch.vertex(
          x + rr * Math.cos(a) + t * lean * r,
          gy + h * (Math.sin(t * HALF_PI * 0.98) - 0.18 + Math.sin(a * 3 + ph) * 0.06),
          z + rr * Math.sin(a) * asp,
          tint,
          0.44 + 0.72 * t,
          0,
          (iu / segU) * 1.9 + ph * 0.2,
          t * 0.72
        );
      }
      if (iv > 0) ch.strip(row - segU - 1, segU, true);
    }
    trailField.dab(x, z, Math.max(0.32, r * 1.5), 1, 0.78);
  }

  // --- Shared helper: climbing pippalī vine & shelf bracket fungi on lower trunks ---
  function addTrunkDetails(barkCh, floraCh, x, z, gy, baseR, trunkH, ph, vineTurns = 1) {
    // 1 climbing forest-pepper vine with small heart-shaped leaves
    const vPts = [];
    const vSteps = 9;
    const vStart = ph + range(0, 1.5);
    for (let s = 0; s <= vSteps; s++) {
      const f = s / vSteps;
      const a = vStart + f * TAU * vineTurns;
      const vr = baseR * (1.02 - f * 0.22);
      const vx = x + Math.cos(a) * vr;
      const vz = z + Math.sin(a) * vr;
      const vy = gy + 0.12 + f * trunkH * 0.85;
      vPts.push([vx, vy, vz]);
      if (s > 0 && s < vSteps) {
        const side = s % 2 === 0 ? 1 : -1;
        floraCh.leaf(vx, vy, vz, a + side * 1.15, 0.24, 0.11, -0.06, 0.04, pick(greens), 0.06, "round", rand, 2);
      }
    }
    floraCh.stalk(vPts, vPts.map(() => 0.024), 0x4b6e2f, 4, 0, 1.0, 0.4);

    // 3 layered shelf bracket fungi clusters along shaded side
    const fBase = vStart + Math.PI * 0.85;
    for (let f = 0; f < 3; f++) {
      const fa = fBase + range(-0.45, 0.45);
      const frac = range(0.18, 0.56);
      const fr = baseR * (0.98 - frac * 0.22);
      const fx = x + Math.cos(fa) * fr;
      const fz = z + Math.sin(fa) * fr;
      const fy = gy + trunkH * frac;
      const fs = range(0.14, 0.24);
      floraCh.oval(fx, fy, fz, fs, fs * 0.22, fs * 0.82, 0xe4c8a4, 6, 2);
      floraCh.oval(fx, fy + 0.02, fz, fs * 0.84, fs * 0.18, fs * 0.72, 0xb86636, 6, 2);
    }
  }

  // --- Shared helper: fluted buttress roots gripping terrain contour ---
  function addButtressRoots(barkCh, x, z, r, count, lenMin, lenMax, ph) {
    for (let k = 0; k < count; k++) {
      const a = (TAU * k) / count + ph + range(-0.18, 0.18);
      const ca = Math.cos(a);
      const sa = Math.sin(a);
      const rLen = r * range(lenMin, lenMax);
      const pts = [];
      for (let s = 0; s <= 4; s++) {
        const t = s / 4;
        const dist = r * 0.32 + rLen * Math.pow(t, 1.28);
        const px = x + ca * dist - sa * Math.sin(t * TAU) * r * 0.05;
        const pz = z + sa * dist + ca * Math.sin(t * TAU) * r * 0.05;
        const py = getTerrainHeight(px, pz) + r * (0.86 * Math.pow(1 - t, 2.6) - 0.08);
        pts.push([px, py, pz]);
      }
      barkCh.stalk(pts, [0.40, 0.31, 0.22, 0.13, 0.045].map((v) => v * r), 0xebd4b8, 6, 0, 1.6, 0.38);
      trailField.dab(pts[3][0], pts[3][2], r * 0.7, 1, 0.62);
    }
  }

  // Sublinear allometric scaling: keeps towering 25-38m trees stately instead of ballooning trunks/crowns
  const alloR = (h, refH, refR, girth = 1.0) => refR * Math.pow(Math.max(0.35, h / refH), 0.62) * girth;
  const alloSpan = (h, refH, refSpan) => refSpan * Math.pow(Math.max(0.45, h / refH), 0.54);

  // --- Shared helper: dense volumetric layered 3D leaf spray cluster ---
  function addLeafSprayCluster(floraCh, cx, cy, cz, count, spread, leafLen, leafW, pal, randFn, innerSegs = 2) {
    // Inner darker shaded foliage core scales cleanly with leaf count (sparse saplings stay airy!)
    const innerCount = Math.max(3, Math.round(count * 0.40));
    for (let i = 0; i < innerCount; i++) {
      const la = i * 2.399 + randFn() * 0.6;
      const rad = Math.sqrt(i / innerCount) * spread * 0.56;
      const lx = cx + Math.cos(la) * rad;
      const lz = cz + Math.sin(la) * rad;
      const ly = cy - 0.12 + (randFn() - 0.42) * spread * 0.56;
      const len = leafLen * range(0.75, 1.08);
      floraCh.leaf(lx, ly, lz, la + range(-0.6, 0.6), len, leafW * range(0.90, 1.24), range(-0.24, 0.28) * len, len * range(0.14, 0.26), pal[0], 0.26, "round", randFn, innerSegs);
    }
    // Outer sunlit layered leaves with midrib vein translucency
    for (let i = 0; i < count; i++) {
      const la = i * 2.399 + randFn() * 0.5;
      const rad = Math.sqrt(i / count) * spread;
      const lx = cx + Math.cos(la) * rad * 0.74;
      const lz = cz + Math.sin(la) * rad * 0.74;
      const ly = cy + (randFn() - 0.36) * spread * 0.80;
      const len = leafLen * range(0.68, 1.16);
      floraCh.leaf(lx, ly, lz, la + range(-0.55, 0.55), len, leafW * range(0.84, 1.18), range(-0.34, 0.38) * len, len * range(0.14, 0.28), pick(pal), 0.32, "point", randFn, 3);
    }
  }

  // --- HERO TREE 1: Nigrodha / Banyan (fluted bole, 6–10 roots, 3rd-order twigs, prop rootlets) ---
  function addBanyanTree(x, z, height = 12.0, grand = false, opts = {}) {
    const girth = opts.girth ?? 1.0;
    const foliage = opts.foliage ?? 1.0;
    const spread = opts.spread ?? 1.0;
    const barkCh = getChunk(x, z, "bark");
    const floraCh = getChunk(x, z, "flora");
    const gy = getTerrainHeight(x, z);
    const ph = rand() * TAU;
    const baseR = grand ? 1.55 * girth : alloR(height, 12.0, 1.02, girth);
    const crownSpan = alloSpan(height, 12.0, spread);
    const trunkH = height * range(0.30, 0.38);
    const leanX = range(-0.48, 0.48);
    const leanZ = range(-0.48, 0.48);

    barkCh.flutedTrunk(
      [
        [x, gy - 0.3, z],
        [x + leanX * 0.3, gy + trunkH * 0.35, z + leanZ * 0.3],
        [x + leanX * 0.7, gy + trunkH * 0.72, z + leanZ * 0.7],
        [x + leanX, gy + trunkH, z + leanZ],
      ],
      [baseR * 1.22, baseR * 0.82, baseR * 0.68, baseR * 0.58],
      0xf3e1ca,
      14,
      0.095,
      8,
      ph,
      3.4,
      0.42
    );
    addButtressRoots(barkCh, x, z, baseR, grand ? 9 : 5 + Math.round(girth * 3), 1.4, 2.35, ph);
    addTrunkDetails(barkCh, floraCh, x + leanX * 0.2, z + leanZ * 0.2, gy, baseR * 0.82, trunkH, ph, 1.1);
    // Gnarled bark burls
    barkCh.oval(x + Math.cos(ph) * baseR * 0.72, gy + trunkH * 0.45, z + Math.sin(ph) * baseR * 0.72, baseR * 0.26, baseR * 0.22, baseR * 0.22, 0xe8d0b4, 6, 4);

    const limbCount = Math.max(5, Math.min(9, Math.round((grand ? 8 : 6.5) * (0.8 + spread * 0.22))));
    const propTargets = Math.max(4, Math.round((grand ? 14 : 9) * (0.65 + foliage * 0.45)));
    const leafScale = Math.max(0.84, Math.min(1.24, 0.82 + foliage * 0.28));
    const crownRich = Math.min(1.55, Math.pow(Math.max(0.75, height / 12.0), 0.38));
    let propsAdded = 0;
    for (let b = 0; b < limbCount; b++) {
      const ba = ph + (TAU * b) / limbCount + range(-0.22, 0.22);
      const reach = (grand ? range(6.0, 8.6) : range(4.6, 7.2)) * crownSpan;
      const mx = x + leanX + Math.cos(ba) * reach * 0.52;
      const mz = z + leanZ + Math.sin(ba) * reach * 0.52;
      const my = gy + trunkH + height * range(0.18, 0.30);
      const ex = x + leanX + Math.cos(ba) * reach;
      const ez = z + leanZ + Math.sin(ba) * reach;
      const ey = gy + trunkH + height * range(0.28, 0.44);

      barkCh.flutedTrunk(
        [[x + leanX, gy + trunkH * 0.90, z + leanZ], [mx, my, mz], [ex, ey, ez]],
        [baseR * 0.34, baseR * 0.22, baseR * 0.10],
        0xead4ba,
        9,
        0.055,
        5,
        ph + b,
        2.0,
        0.38
      );

      // Hanging fluted warm-bark aerial prop-roots with collar flare & 3 ground rootlets
      for (let p = 0; p < 2 && propsAdded < propTargets; p++) {
        const pf = p === 0 ? 0.54 : 0.80;
        const ax = x + leanX + Math.cos(ba + (p - 0.5) * 0.16) * reach * pf;
        const az = z + leanZ + Math.sin(ba + (p - 0.5) * 0.16) * reach * pf;
        const topY = p === 0 ? my - 0.08 : ey - 0.12;
        const gY = getTerrainHeight(ax, az);
        const cx1 = ax + range(-0.30, 0.30);
        const cz1 = az + range(-0.30, 0.30);
        const cx2 = ax + range(-0.22, 0.22);
        const cz2 = az + range(-0.22, 0.22);
        const pr = 0.14 * girth + (grand ? 0.04 : 0);
        barkCh.flutedTrunk(
          [[ax, topY + 0.06, az], [cx1, lerpVal(topY, gY, 0.35), cz1], [cx2, lerpVal(topY, gY, 0.72), cz2], [ax, gY - 0.10, az]],
          [pr, pr * 0.50, pr * 0.62, pr * 1.06],
          0xe4cbb0,
          8,
          0.07,
          5,
          ph + propsAdded,
          1.4,
          0.42
        );
        // 3 small soil-gripping rootlets
        for (let rl = 0; rl < 3; rl++) {
          const rla = ph + propsAdded + (TAU * rl) / 3;
          barkCh.stalk(
            [[ax, gY + 0.18, az], [ax + Math.cos(rla) * 0.42, gY - 0.06, az + Math.sin(rla) * 0.42]],
            [0.065, 0.02],
            0xdcc2a4,
            4,
            0,
            0.8,
            0.4
          );
        }
        trailField.dab(ax, az, 0.72, 1, 0.56);
        propsAdded++;
      }

      // 2–3 secondary branches → 2 fine 3rd-order twigs each
      const secCount = foliage > 0.85 ? 3 : 2;
      for (let s = 0; s < secCount; s++) {
        const sa = ba + (s - (secCount - 1) * 0.5) * 0.62 + range(-0.14, 0.14);
        const sLen = range(2.0, 3.4) * crownSpan;
        const sx = ex + Math.cos(sa) * sLen;
        const sz = ez + Math.sin(sa) * sLen;
        const sy = ey + range(0.5, 2.2) * crownSpan;
        barkCh.stalk([[ex, ey, ez], [sx, sy, sz]], [baseR * 0.09, baseR * 0.045], 0xe2c8aa, 5, 0, 1.2, 0.36);
        for (let tw = 0; tw < 2; tw++) {
          const ta = sa + (tw === 0 ? -0.52 : 0.52) + range(-0.15, 0.15);
          const tLen = range(0.65, 1.25) * crownSpan;
          const tx = sx + Math.cos(ta) * tLen;
          const tz = sz + Math.sin(ta) * tLen;
          const ty = sy + range(0.12, 0.48);
          barkCh.stalk([[sx, sy, sz], [tx, ty, tz]], [0.048, 0.018], 0xd8bc9d, 4, 0, 0.9, 0.4);
          addLeafSprayCluster(floraCh, tx, ty, tz, Math.max(6, Math.round(14 * foliage * crownRich)), (grand ? 2.2 : 1.85) * crownSpan, 0.58 * leafScale, 0.25 * leafScale, banyanPalette, rand, 2);
        }
      }
    }
    addLeafSprayCluster(floraCh, x + leanX, gy + trunkH + height * 0.44, z + leanZ, Math.max(18, Math.round(42 * foliage * crownRich)), 2.8 * crownSpan, 0.64 * leafScale, 0.28 * leafScale, banyanPalette, rand, 2);
    trailField.dab(x, z, height * 0.42 * spread, 1, 0.78);
  }

  // --- HERO TREE 2: Sāla (Shorea robusta, varied height/girth/crown fullness) ---
  function addSalaTree(x, z, height = 13.0, opts = {}) {
    const girth = opts.girth ?? 1.0;
    const foliage = opts.foliage ?? 1.0;
    const spread = opts.spread ?? 1.0;
    const barkCh = getChunk(x, z, "bark");
    const floraCh = getChunk(x, z, "flora");
    const gy = getTerrainHeight(x, z);
    const ph = rand() * TAU;
    const baseR = alloR(height, 13.0, 0.68, girth);
    const crownSpan = alloSpan(height, 13.0, spread);
    const crownRich = Math.min(1.60, Math.pow(Math.max(0.75, height / 13.0), 0.40));
    const boleH = height * range(0.46, 0.58);
    const swayX = range(-0.48, 0.48);
    const swayZ = range(-0.48, 0.48);
    const leafScale = Math.max(0.82, Math.min(1.24, 0.82 + foliage * 0.28));

    barkCh.flutedTrunk(
      [
        [x, gy - 0.3, z],
        [x + swayX * 0.3, gy + boleH * 0.45, z + swayZ * 0.3],
        [x + swayX * 0.75, gy + boleH, z + swayZ * 0.75],
        [x + swayX, gy + height * 0.80, z + swayZ],
      ],
      [baseR * 1.36, baseR * 0.82, baseR * 0.66, baseR * 0.32],
      0xf3e1ca,
      14,
      0.095,
      8,
      ph,
      3.4,
      0.44
    );
    addButtressRoots(barkCh, x, z, baseR * 1.15, Math.max(4, Math.round(5 + girth * 2)), 1.35, 2.25, ph);
    addTrunkDetails(barkCh, floraCh, x + swayX * 0.2, z + swayZ * 0.2, gy, baseR * 0.82, boleH, ph, 1.0);

    const limbs = Math.max(4, Math.min(8, Math.round(5.8 * (0.78 + foliage * 0.26))));
    const secPerLimb = foliage > 0.85 ? 3 : 2;
    for (let b = 0; b < limbs; b++) {
      const ba = ph + (TAU * b) / limbs + range(-0.22, 0.22);
      const startY = gy + boleH + (b / limbs) * (height * 0.28);
      const reach = range(2.8, 4.9) * crownSpan;
      const ex = x + swayX + Math.cos(ba) * reach;
      const ez = z + swayZ + Math.sin(ba) * reach;
      const ey = startY + height * range(0.11, 0.23);
      barkCh.flutedTrunk(
        [[x + swayX * 0.8, startY, z + swayZ * 0.8], [(x + ex) * 0.5, (startY + ey) * 0.5 + 0.3, (z + ez) * 0.5], [ex, ey, ez]],
        [baseR * 0.32, baseR * 0.19, baseR * 0.085],
        0xe8d0b5,
        8,
        0.045,
        5,
        ph + b,
        1.8,
        0.38
      );
      for (let s = 0; s < secPerLimb; s++) {
        const sa = ba + (s - (secPerLimb - 1) * 0.5) * 0.58;
        const sLen = range(1.3, 2.4) * crownSpan;
        const sx = ex + Math.cos(sa) * sLen;
        const sz = ez + Math.sin(sa) * sLen;
        const sy = ey + range(0.4, 1.8) * crownSpan;
        barkCh.stalk([[ex, ey, ez], [sx, sy, sz]], [baseR * 0.08, baseR * 0.038], 0xdec4a6, 5, 0, 1.1, 0.36);
        for (let tw = 0; tw < 2; tw++) {
          const ta = sa + (tw === 0 ? -0.48 : 0.48);
          const tLen = range(0.55, 1.15) * crownSpan;
          const tx = sx + Math.cos(ta) * tLen;
          const tz = sz + Math.sin(ta) * tLen;
          const ty = sy + range(0.1, 0.42);
          barkCh.stalk([[sx, sy, sz], [tx, ty, tz]], [0.042, 0.016], 0xd6ba9c, 4, 0, 0.9, 0.4);
          addLeafSprayCluster(floraCh, tx, ty, tz, Math.max(5, Math.round(13 * foliage * crownRich)), 1.75 * crownSpan, 0.56 * leafScale, 0.24 * leafScale, salaPalette, rand, 2);
          if (rand() < 0.38 * foliage) {
            for (let bl = 0; bl < 4; bl++) {
              floraCh.oval(tx + range(-0.65, 0.65), ty + range(-0.08, 0.42), tz + range(-0.65, 0.65), 0.11, 0.075, 0.11, pick([0xf5ecbe, 0xeee0a6]), 5, 3, 0.30);
            }
          }
        }
      }
    }
    addLeafSprayCluster(floraCh, x + swayX, gy + height * 0.86, z + swayZ, Math.max(14, Math.round(38 * foliage * crownRich)), 2.4 * crownSpan, 0.62 * leafScale, 0.26 * leafScale, salaPalette, rand, 2);
    trailField.dab(x, z, height * 0.30 * spread, 1, 0.72);
  }

  // --- HERO TREE 3: Amba / Mango (varied height, girth, spread, leaf density & fruiting) ---
  function addMangoTree(x, z, height = 8.8, opts = {}) {
    const girth = opts.girth ?? 1.0;
    const foliage = opts.foliage ?? 1.0;
    const spread = opts.spread ?? 1.0;
    const barkCh = getChunk(x, z, "bark");
    const floraCh = getChunk(x, z, "flora");
    const gy = getTerrainHeight(x, z);
    const ph = rand() * TAU;
    const baseR = alloR(height, 9.0, 0.66, girth);
    const crownSpan = alloSpan(height, 9.0, spread);
    const crownRich = Math.min(1.55, Math.pow(Math.max(0.75, height / 9.0), 0.36));
    const boleH = height * range(0.24, 0.33);
    const leafScale = Math.max(0.82, Math.min(1.24, 0.82 + foliage * 0.28));

    barkCh.flutedTrunk(
      [[x, gy - 0.25, z], [x + range(-0.18, 0.18), gy + boleH * 0.55, z + range(-0.18, 0.18)], [x, gy + boleH, z]],
      [baseR * 1.26, baseR * 0.82, baseR * 0.66],
      0xf0dcc4,
      13,
      0.08,
      7,
      ph,
      3.2,
      0.42
    );
    addButtressRoots(barkCh, x, z, baseR, Math.max(4, Math.round(4 + girth * 2)), 1.25, 1.95, ph);
    addTrunkDetails(barkCh, floraCh, x, z, gy, baseR * 0.82, boleH, ph, 0.85);

    const limbs = Math.max(4, Math.min(8, Math.round(5.8 * (0.78 + foliage * 0.25))));
    const secPerLimb = foliage > 0.85 ? 3 : 2;
    for (let b = 0; b < limbs; b++) {
      const ba = ph + (TAU * b) / limbs + range(-0.22, 0.22);
      const reach = range(2.7, 4.3) * crownSpan;
      const ex = x + Math.cos(ba) * reach;
      const ez = z + Math.sin(ba) * reach;
      const ey = gy + boleH + height * range(0.22, 0.44);
      barkCh.flutedTrunk(
        [[x, gy + boleH * 0.92, z], [(x + ex) * 0.5, (gy + boleH + ey) * 0.5, (z + ez) * 0.5], [ex, ey, ez]],
        [baseR * 0.32, baseR * 0.20, baseR * 0.085],
        0xe5ccb0,
        8,
        0.045,
        5,
        ph + b,
        1.8,
        0.38
      );
      for (let s = 0; s < secPerLimb; s++) {
        const sa = ba + (s - (secPerLimb - 1) * 0.5) * 0.58;
        const sLen = range(1.3, 2.2) * crownSpan;
        const sx = ex + Math.cos(sa) * sLen;
        const sz = ez + Math.sin(sa) * sLen;
        const sy = ey + range(-0.2, 1.6) * crownSpan;
        barkCh.stalk([[ex, ey, ez], [sx, sy, sz]], [baseR * 0.08, baseR * 0.035], 0xd8bc9e, 5, 0, 1.1, 0.36);
        for (let tw = 0; tw < 2; tw++) {
          const ta = sa + (tw === 0 ? -0.5 : 0.5);
          const tLen = range(0.55, 1.0) * crownSpan;
          const tx = sx + Math.cos(ta) * tLen;
          const tz = sz + Math.sin(ta) * tLen;
          const ty = sy + range(0.08, 0.38);
          barkCh.stalk([[sx, sy, sz], [tx, ty, tz]], [0.04, 0.015], 0xcfb090, 4, 0, 0.9, 0.4);
          addLeafSprayCluster(floraCh, tx, ty, tz, Math.max(6, Math.round(14 * foliage * crownRich)), 1.65 * crownSpan, 0.54 * leafScale, 0.18 * leafScale, mangoPalette, rand, 2);
          if (rand() < 0.42 * foliage) {
            const mx = tx + range(-0.45, 0.45);
            const mz = tz + range(-0.45, 0.45);
            const my = ty - range(0.28, 0.52);
            floraCh.stalk([[tx, ty, tz], [mx, my + 0.12, mz]], [0.012, 0.008], 0x5c6e2c, 3, 0.28);
            floraCh.oval(mx, my, mz, 0.105, 0.145, 0.095, pick([0xeba428, 0xf2b938, 0xd88820]), 6, 4, 0.28);
          }
        }
      }
    }
    addLeafSprayCluster(floraCh, x, gy + height * 0.78, z, Math.max(16, Math.round(40 * foliage)), 2.2 * spread, 0.58 * leafScale, 0.19 * leafScale, mangoPalette, rand, 2);
    trailField.dab(x, z, height * 0.34 * spread, 1, 0.72);
  }

  // --- HERO TREE 4: Veḷu / Giant Clumping Bamboo (7–19 culms, varied thickness & leafiness) ---
  function addBambooClump(x, z, height = 9.2, opts = {}) {
    const girth = opts.girth ?? 1.0;
    const foliage = opts.foliage ?? 1.0;
    const spread = opts.spread ?? 1.0;
    const floraCh = getChunk(x, z, "flora");
    const culms = Math.max(7, Math.min(19, Math.round((11 + rand() * 5) * (0.72 + foliage * 0.38))));
    const bladesPerTwig = Math.max(3, Math.min(7, Math.round(5 * (0.68 + foliage * 0.38))));
    for (let c = 0; c < culms; c++) {
      const a = (c / culms) * TAU + range(-0.26, 0.26);
      const rad = range(0.18, 1.15) * spread;
      const cx = x + Math.cos(a) * rad;
      const cz = z + Math.sin(a) * rad;
      const cy = getTerrainHeight(cx, cz);
      const ch = height * range(0.62, 1.18);
      const archDist = ch * range(0.16, 0.42) * spread;
      const culmR = range(0.072, 0.112) * girth * Math.pow(Math.max(0.5, height / 10.0), 0.30);
      const pts = [];
      const rads = [];
      for (let s = 0; s <= 7; s++) {
        const t = s / 7;
        const off = Math.pow(t, 1.8) * archDist;
        const px = cx + Math.cos(a) * off;
        const pz = cz + Math.sin(a) * off;
        const py = cy - 0.1 + t * ch - Math.pow(t, 3.0) * 0.8;
        pts.push([px, py, pz]);
        rads.push(culmR * (1 - t * 0.56));
        if (s > 0 && s < 7) {
          floraCh.oval(px, py, pz, rads[s] * 1.38, 0.048, rads[s] * 1.38, 0xc9c278, 7, 2, t * 0.35);
        }
        if (s === 1 || s === 2) {
          floraCh.stalk([[px, py, pz], [px + Math.cos(a) * 0.05, py + 0.32, pz + Math.sin(a) * 0.05]], [rads[s] * 1.24, rads[s] * 1.04], 0x8f7248, 6, t * 0.15);
        }
        if (s >= 4) {
          for (let br = 0; br < 2; br++) {
            const ba = a + (br === 0 ? -0.85 : 0.85) + range(-0.22, 0.22);
            const bLen = range(0.50, 0.98);
            const bx = px + Math.cos(ba) * bLen;
            const bz = pz + Math.sin(ba) * bLen;
            const by = py + range(0.05, 0.35);
            floraCh.stalk([[px, py, pz], [bx, by, bz]], [0.022, 0.009], 0x6f8636, 4, t * 0.5);
            for (let l = 0; l < bladesPerTwig; l++) {
              const la = ba + (l - (bladesPerTwig - 1) * 0.5) * 0.42 + range(-0.15, 0.15);
              floraCh.leaf(bx, by, bz, la, range(0.40, 0.72), 0.065, range(-0.26, 0.12), 0.09, pick(bambooPalette), t * 0.60, "point", rand, 3);
            }
          }
        }
      }
      floraCh.stalk(pts, rads, pick([0x7a963c, 0x8ea046, 0x6a8634]), 8, 0.46, 1.0, 0.5);
    }
    trailField.dab(x, z, 2.35 * spread, 1, 0.68);
  }

  // --- HERO TREE 5: Tāla / Palmyra Fan Palm (varied height, girth, lean, frond & leaflet counts) ---
  function addPalmyraPalm(x, z, height = 11.8, opts = {}) {
    const girth = opts.girth ?? 1.0;
    const foliage = opts.foliage ?? 1.0;
    const spread = opts.spread ?? 1.0;
    const barkCh = getChunk(x, z, "bark");
    const floraCh = getChunk(x, z, "flora");
    const gy = getTerrainHeight(x, z);
    const leanA = rand() * TAU;
    const leanD = range(0.45, 2.25) * (height / 11.8);
    const pts = [
      [x, gy - 0.3, z],
      [x + Math.cos(leanA) * leanD * 0.28, gy + height * 0.25, z + Math.sin(leanA) * leanD * 0.28],
      [x + Math.cos(leanA) * leanD * 0.68, gy + height * 0.56, z + Math.sin(leanA) * leanD * 0.68],
      [x + Math.cos(leanA) * leanD * 0.96, gy + height * 0.82, z + Math.sin(leanA) * leanD * 0.96],
      [x + Math.cos(leanA) * leanD * 0.86, gy + height, z + Math.sin(leanA) * leanD * 0.86],
    ];
    // Real Borassus flabellifer stays remarkably slender even at 25-30m
    const rScale = girth * Math.pow(Math.max(0.5, height / 12.0), 0.24);
    barkCh.ringedPalmTrunk(pts, [0.44, 0.34, 0.28, 0.24, 0.22].map((v) => v * rScale), 14, Math.max(18, Math.min(48, Math.round(height * 1.9))), 2.6, 0.55);

    // 8 short fibrous basal rootlets gripping soil around the root bulb
    for (let r = 0; r < 8; r++) {
      const ra = (r / 8) * TAU + leanA;
      barkCh.stalk(
        [[x + Math.cos(ra) * 0.38 * rScale, gy + 0.32, z + Math.sin(ra) * 0.38 * rScale], [x + Math.cos(ra) * 0.95 * rScale, gy - 0.08, z + Math.sin(ra) * 0.95 * rScale]],
        [0.10 * rScale, 0.03 * rScale],
        0xcab49a,
        4,
        0,
        0.9,
        0.4
      );
    }

    const top = pts[pts.length - 1];
    for (let c = 0; c < 10; c++) {
      const a = (c / 10) * TAU + leanA;
      const by = top[1] - 0.72 + (c % 2) * 0.22;
      barkCh.stalk(
        [[top[0] + Math.cos(a) * 0.16 * rScale, by, top[2] + Math.sin(a) * 0.16 * rScale], [top[0] + Math.cos(a) * 0.52 * rScale, by + 0.52, top[2] + Math.sin(a) * 0.52 * rScale]],
        [0.125 * rScale, 0.072 * rScale],
        c % 2 === 0 ? 0xd2bca0 : 0xa68e74,
        5,
        0,
        0.9,
        0.4
      );
    }
    // 1–4 hanging clusters of glossy dark-amber/plum palmyra fruits
    const fruitClusters = Math.max(1, Math.min(4, Math.round(3 * foliage)));
    for (let f = 0; f < fruitClusters; f++) {
      const fa = leanA + f * (TAU / fruitClusters) + 0.4;
      const cx = top[0] + Math.cos(fa) * 0.42;
      const cz = top[2] + Math.sin(fa) * 0.42;
      const cy = top[1] - 0.52;
      barkCh.stalk([[top[0] + Math.cos(fa) * 0.18, top[1] - 0.15, top[2] + Math.sin(fa) * 0.18], [cx, cy + 0.12, cz]], [0.025, 0.018], 0x8a7052, 4);
      for (let d = 0; d < 4; d++) {
        const da = fa + d * 1.57;
        floraCh.oval(cx + Math.cos(da) * 0.12, cy - (d % 2) * 0.10, cz + Math.sin(da) * 0.12, 0.11, 0.11, 0.11, d % 2 === 0 ? 0x3d251e : 0x6e4428, 6, 4, 0.22);
      }
    }
    // 12–24 arched petioles × 7–13 slender curved pleated fan leaflets
    const frondCount = Math.max(12, Math.min(24, Math.round(18 * (0.68 + foliage * 0.42))));
    const halfLeaflets = Math.max(3, Math.min(6, Math.round(4.6 * (0.72 + foliage * 0.34))));
    for (let f = 0; f < frondCount; f++) {
      const a = (f / frondCount) * TAU + (f % 2) * 0.10;
      const tier = f % 3;
      const petLen = (tier === 0 ? 1.55 : tier === 1 ? 1.85 : 1.32) * spread;
      const rise = tier === 0 ? 0.72 : tier === 1 ? -0.18 : 1.38;
      const midX = top[0] + Math.cos(a) * petLen * 0.52;
      const midZ = top[2] + Math.sin(a) * petLen * 0.52;
      const midY = top[1] + rise * 0.58 + 0.22;
      const hx = top[0] + Math.cos(a) * petLen;
      const hz = top[2] + Math.sin(a) * petLen;
      const hy = top[1] + rise;
      barkCh.stalk([[top[0], top[1], top[2]], [midX, midY, midZ], [hx, hy, hz]], [0.075, 0.052, 0.032], 0x9b866a, 5, 0, 1.0, 0.45);
      floraCh.oval(hx, hy, hz, 0.08, 0.05, 0.08, 0x5c7232, 5, 2, 0.3);
      for (let lf = -halfLeaflets; lf <= halfLeaflets; lf++) {
        const fanA = a + lf * (0.85 / halfLeaflets);
        const lLen = ((tier === 1 ? 1.52 : 1.24) - Math.abs(lf) * 0.07) * spread;
        const lRise = (tier === 1 ? -0.68 : -0.18) - Math.abs(lf) * 0.03;
        const lArch = 0.24 + (halfLeaflets - Math.abs(lf)) * 0.028;
        const shadeHex = Math.abs(lf) > 3 ? palmPalette[0] : pick(palmPalette);
        floraCh.leaf(hx, hy, hz, fanA, lLen, 0.095 + (Math.abs(lf) < 2 ? 0.015 : 0), lRise, lArch, shadeHex, 0.38, "point", rand, 3);
      }
    }
    trailField.dab(x, z, 2.5 * spread, 1, 0.58);
  }

  // --- NEW HERO SPECIES 6: Assattha / Pipal (Ficus religiosa — NO prop-roots, pale silver-ash bark) ---
  function addPipalTree(x, z, height = 12.2, monumental = false, opts = {}) {
    const girth = opts.girth ?? 1.0;
    const foliage = opts.foliage ?? 1.0;
    const spread = opts.spread ?? 1.0;
    const barkCh = getChunk(x, z, "bark");
    const floraCh = getChunk(x, z, "flora");
    const gy = getTerrainHeight(x, z);
    const ph = rand() * TAU;
    const baseR = monumental ? 1.48 * girth : alloR(height, 12.2, 0.96, girth);
    const crownSpan = alloSpan(height, 12.2, spread);
    const crownRich = Math.min(1.55, Math.pow(Math.max(0.75, height / 12.2), 0.38));
    const trunkH = height * range(0.32, 0.41);
    const leafScale = Math.max(0.84, Math.min(1.18, 0.82 + foliage * 0.28));

    barkCh.flutedTrunk(
      [[x, gy - 0.3, z], [x + range(-0.24, 0.24), gy + trunkH * 0.45, z + range(-0.24, 0.24)], [x, gy + trunkH, z]],
      [baseR * 1.28, baseR * 0.78, baseR * 0.56],
      0xeee8dc,
      14,
      0.095,
      8,
      ph,
      3.4,
      0.42
    );
    addButtressRoots(barkCh, x, z, baseR, monumental ? 9 : Math.max(5, Math.round(5 + girth * 2.5)), 1.45, 2.35, ph);
    addTrunkDetails(barkCh, floraCh, x, z, gy, baseR * 0.76, trunkH, ph, 0.75);

    const limbs = Math.max(5, Math.min(9, Math.round((monumental ? 8 : 6) * (0.8 + spread * 0.22))));
    const secPerLimb = foliage > 0.82 ? 3 : 2;
    for (let b = 0; b < limbs; b++) {
      const ba = ph + (TAU * b) / limbs + range(-0.2, 0.2);
      const reach = (monumental ? range(5.6, 7.6) : range(4.4, 6.6)) * crownSpan;
      const ex = x + Math.cos(ba) * reach;
      const ez = z + Math.sin(ba) * reach;
      const ey = gy + trunkH + height * range(0.24, 0.42);
      barkCh.flutedTrunk(
        [[x, gy + trunkH * 0.90, z], [(x + ex) * 0.5, (gy + trunkH + ey) * 0.5 + 0.35, (z + ez) * 0.5], [ex, ey, ez]],
        [baseR * 0.32, baseR * 0.20, baseR * 0.09],
        0xe8dfd0,
        8,
        0.048,
        5,
        ph + b,
        1.8,
        0.38
      );
      for (let s = 0; s < secPerLimb; s++) {
        const sa = ba + (s - (secPerLimb - 1) * 0.5) * 0.58;
        const sLen = range(1.9, 3.0) * crownSpan;
        const sx = ex + Math.cos(sa) * sLen;
        const sz = ez + Math.sin(sa) * sLen;
        const sy = ey + range(0.7, 2.2) * crownSpan;
        barkCh.stalk([[ex, ey, ez], [sx, sy, sz]], [baseR * 0.08, baseR * 0.038], 0xdfd5c4, 5, 0, 1.1, 0.36);
        for (let tw = 0; tw < 2; tw++) {
          const ta = sa + (tw === 0 ? -0.48 : 0.48);
          const tx = sx + Math.cos(ta) * range(0.65, 1.15) * crownSpan;
          const tz = sz + Math.sin(ta) * range(0.65, 1.15) * crownSpan;
          const ty = sy + range(0.12, 0.44);
          barkCh.stalk([[sx, sy, sz], [tx, ty, tz]], [0.044, 0.016], 0xd4c9b6, 4, 0, 0.9, 0.4);
          addLeafSprayCluster(floraCh, tx, ty, tz, Math.max(6, Math.round(14 * foliage * crownRich)), (monumental ? 2.15 : 1.75) * crownSpan, 0.60 * leafScale, 0.29 * leafScale, pipalPalette, rand, 2);
        }
      }
    }
    addLeafSprayCluster(floraCh, x, gy + trunkH + height * 0.48, z, Math.max(16, Math.round(42 * foliage * crownRich)), 2.7 * crownSpan, 0.66 * leafScale, 0.31 * leafScale, pipalPalette, rand, 2);
    trailField.dab(x, z, height * 0.38 * spread, 1, 0.72);
  }

  // --- NEW HERO SPECIES 7: Palāsa / Flame of the Forest (Butea monosperma) ---
  function addPalasaTree(x, z, height = 8.4, opts = {}) {
    const girth = opts.girth ?? 1.0;
    const foliage = opts.foliage ?? 1.0;
    const spread = opts.spread ?? 1.0;
    const barkCh = getChunk(x, z, "bark");
    const floraCh = getChunk(x, z, "flora");
    const gy = getTerrainHeight(x, z);
    const ph = rand() * TAU;
    const baseR = alloR(height, 8.4, 0.60, girth);
    const crownSpan = alloSpan(height, 8.4, spread);
    const kX = range(-0.55, 0.55);
    const kZ = range(-0.55, 0.55);
    const leafScale = Math.max(0.84, Math.min(1.18, 0.84 + foliage * 0.26));

    barkCh.flutedTrunk(
      [[x, gy - 0.25, z], [x + kX, gy + height * 0.22, z + kZ], [x - kX * 0.4, gy + height * 0.44, z - kZ * 0.4]],
      [baseR * 1.2, baseR * 0.80, baseR * 0.56],
      0xa89280,
      12,
      0.10,
      6,
      ph,
      3.0,
      0.42
    );
    addButtressRoots(barkCh, x, z, baseR, 5, 1.25, 1.85, ph);

    const limbs = Math.max(4, Math.min(8, Math.round(5.8 * (0.78 + spread * 0.25))));
    const bloomCount = Math.max(7, Math.round(14 * foliage));
    for (let b = 0; b < limbs; b++) {
      const ba = ph + (TAU * b) / limbs + range(-0.24, 0.24);
      const reach = range(2.2, 3.8) * crownSpan;
      const bx = x + Math.cos(ba) * reach;
      const bz = z + Math.sin(ba) * reach;
      const by = gy + height * range(0.56, 0.86);
      barkCh.flutedTrunk([[x - kX * 0.3, gy + height * 0.40, z - kZ * 0.3], [(x + bx) * 0.5, (gy + height * 0.42 + by) * 0.5 + 0.25, (z + bz) * 0.5], [bx, by, bz]], [baseR * 0.28, baseR * 0.16, baseR * 0.065], 0x9b8676, 7, 0.06, 5, ph + b, 1.5, 0.4);
      addLeafSprayCluster(floraCh, bx, by, bz, Math.max(5, Math.round(12 * foliage)), 1.55 * spread, 0.50 * leafScale, 0.24 * leafScale, palasaLeafPalette, rand, 2);
      for (let bl = 0; bl < bloomCount; bl++) {
        const la = bl * 2.399 + ba;
        const rr = Math.sqrt(bl / bloomCount) * 1.35 * spread;
        floraCh.leaf(bx + Math.cos(la) * rr, by + range(-0.25, 0.55), bz + Math.sin(la) * rr, la, range(0.32, 0.52), 0.20, range(-0.1, 0.34), 0.12, pick(palasaBloomPalette), 0.26, "petal", rand, 2);
      }
    }
    addBlossomCarpet(x, z, height * 0.46 * spread, palasaBloomPalette, Math.max(14, Math.round(28 * foliage)));
    trailField.dab(x, z, height * 0.32 * spread, 1, 0.62);
  }

  // --- NEW HERO SPECIES 8: Nimba / Neem (Azadirachta indica — Verañjā / Doab shade tree) ---
  function addNimbaTree(x, z, height = 9.8, opts = {}) {
    const girth = opts.girth ?? 1.0;
    const foliage = opts.foliage ?? 1.0;
    const spread = opts.spread ?? 1.0;
    const barkCh = getChunk(x, z, "bark");
    const floraCh = getChunk(x, z, "flora");
    const gy = getTerrainHeight(x, z);
    const ph = rand() * TAU;
    const baseR = alloR(height, 9.8, 0.64, girth);
    const crownSpan = alloSpan(height, 9.8, spread);
    const boleH = height * range(0.30, 0.39);
    const leafScale = Math.max(0.84, Math.min(1.18, 0.82 + foliage * 0.28));
    barkCh.flutedTrunk(
      [[x, gy - 0.25, z], [x + range(-0.22, 0.22), gy + boleH * 0.5, z + range(-0.22, 0.22)], [x, gy + boleH, z]],
      [baseR * 1.24, baseR * 0.80, baseR * 0.62],
      0xbba68e,
      12,
      0.09,
      8,
      ph,
      3.4,
      0.44
    );
    addButtressRoots(barkCh, x, z, baseR, Math.max(4, Math.round(4 + girth * 2)), 1.25, 1.9, ph);
    const limbs = Math.max(4, Math.min(8, Math.round(5.8 * (0.78 + foliage * 0.26))));
    for (let b = 0; b < limbs; b++) {
      const ba = ph + (TAU * b) / limbs + range(-0.2, 0.2);
      const reach = range(2.7, 4.5) * crownSpan;
      const ex = x + Math.cos(ba) * reach;
      const ez = z + Math.sin(ba) * reach;
      const ey = gy + boleH + height * range(0.24, 0.42);
      barkCh.flutedTrunk([[x, gy + boleH * 0.9, z], [(x + ex) * 0.5, (gy + boleH + ey) * 0.5 + 0.2, (z + ez) * 0.5], [ex, ey, ez]], [baseR * 0.30, baseR * 0.18, baseR * 0.08], 0xae9880, 7, 0.05, 5, ph + b, 1.6, 0.4);
      for (let s = 0; s < 2; s++) {
        const sa = ba + (s === 0 ? -0.5 : 0.5);
        const sx = ex + Math.cos(sa) * 1.35 * spread;
        const sz = ez + Math.sin(sa) * 1.35 * spread;
        const sy = ey + range(0.15, 0.55);
        barkCh.stalk([[ex, ey, ez], [sx, sy, sz]], [0.06, 0.025], 0xa08b72, 4, 0, 1.0, 0.4);
        addLeafSprayCluster(floraCh, sx, sy, sz, Math.max(7, Math.round(18 * foliage)), 1.85 * spread, 0.50 * leafScale, 0.16 * leafScale, nimbaPalette, rand, 2);
        if (rand() < 0.38 * foliage) {
          for (let c = 0; c < 4; c++) floraCh.oval(sx + range(-0.6, 0.6), sy + range(-0.1, 0.35), sz + range(-0.6, 0.6), 0.09, 0.06, 0.09, 0xf2f0dc, 5, 2, 0.24);
        }
      }
    }
    addLeafSprayCluster(floraCh, x, gy + height * 0.80, z, Math.max(14, Math.round(36 * foliage)), 2.3 * spread, 0.54 * leafScale, 0.17 * leafScale, nimbaPalette, rand, 2);
    trailField.dab(x, z, height * 0.35 * spread, 1, 0.68);
  }

  // --- NEW HERO SPECIES 9: Khadira / Babool Acacia (wide flat-topped savanna umbrella canopy) ---
  function addAcaciaTree(x, z, height = 6.8, opts = {}) {
    const girth = opts.girth ?? 1.0;
    const foliage = opts.foliage ?? 1.0;
    const spread = opts.spread ?? 1.0;
    const barkCh = getChunk(x, z, "bark");
    const floraCh = getChunk(x, z, "flora");
    const gy = getTerrainHeight(x, z);
    const ph = rand() * TAU;
    const baseR = alloR(height, 6.8, 0.48, girth);
    const crownSpan = alloSpan(height, 6.8, spread);
    const leanX = range(-0.55, 0.55);
    const leanZ = range(-0.55, 0.55);
    const forkY = gy + height * range(0.36, 0.48);
    barkCh.flutedTrunk(
      [[x, gy - 0.25, z], [x + leanX * 0.5, gy + height * 0.22, z + leanZ * 0.5], [x + leanX, forkY, z + leanZ]],
      [baseR * 1.18, baseR * 0.78, baseR * 0.58],
      0x9a846c,
      10,
      0.08,
      6,
      ph,
      2.8,
      0.42
    );
    addButtressRoots(barkCh, x, z, baseR, 5, 1.2, 1.8, ph);
    const limbs = Math.max(4, Math.min(8, Math.round(5.8 * (0.78 + spread * 0.26))));
    const padLeaves = Math.max(10, Math.round(24 * foliage));
    for (let b = 0; b < limbs; b++) {
      const ba = ph + (TAU * b) / limbs + range(-0.2, 0.2);
      const reach = range(3.0, 4.6) * crownSpan;
      const bx = x + leanX + Math.cos(ba) * reach;
      const bz = z + leanZ + Math.sin(ba) * reach;
      const by = gy + height * range(0.76, 0.92);
      barkCh.stalk([[x + leanX, forkY, z + leanZ], [(x + leanX + bx) * 0.5, forkY + (by - forkY) * 0.65, (z + leanZ + bz) * 0.5], [bx, by, bz]], [baseR * 0.28, baseR * 0.15, baseR * 0.06], 0x8e7860, 6, 0, 1.4, 0.4);
      for (let i = 0; i < padLeaves; i++) {
        const la = ba + i * 2.399;
        const rr = Math.sqrt(i / padLeaves) * 2.05 * spread;
        floraCh.leaf(bx + Math.cos(la) * rr, by + range(-0.22, 0.26), bz + Math.sin(la) * rr, la, range(0.45, 0.68), 0.17, range(-0.08, 0.14), 0.08, pick(acaciaPalette), 0.28, "point", rand, 2);
      }
      if (rand() < 0.55 * foliage) {
        for (let g = 0; g < 3; g++) floraCh.oval(bx + range(-0.8, 0.8), by + 0.18, bz + range(-0.8, 0.8), 0.075, 0.075, 0.075, 0xf2c844, 5, 3, 0.28);
      }
    }
    const capLeaves = Math.max(12, Math.round(30 * foliage));
    for (let i = 0; i < capLeaves; i++) {
      const la = i * 2.399;
      const rr = Math.sqrt(i / capLeaves) * 2.3 * spread;
      floraCh.leaf(x + leanX + Math.cos(la) * rr, gy + height * 0.88 + range(-0.18, 0.24), z + leanZ + Math.sin(la) * rr, la, 0.52, 0.17, 0.04, 0.08, pick(acaciaPalette), 0.30, "point", rand, 2);
    }
    trailField.dab(x, z, height * 0.40 * spread, 1, 0.52);
  }

  // --- NEW HERO SPECIES 10: Campaka (Magnolia champaca) / Siṁsapā (Dalbergia sissoo) ---
  function addCampakaOrSimsapaTree(x, z, height = 10.5, variant = "campaka", opts = {}) {
    const girth = opts.girth ?? 1.0;
    const foliage = opts.foliage ?? 1.0;
    const spread = opts.spread ?? 1.0;
    const isCampaka = variant === "campaka";
    const barkCh = getChunk(x, z, "bark");
    const floraCh = getChunk(x, z, "flora");
    const gy = getTerrainHeight(x, z);
    const ph = rand() * TAU;
    const baseR = alloR(height, 10.5, 0.62, girth);
    const crownSpan = alloSpan(height, 10.5, spread);
    const boleH = height * (isCampaka ? range(0.34, 0.43) : range(0.30, 0.39));
    const leafScale = Math.max(0.84, Math.min(1.18, 0.82 + foliage * 0.28));

    barkCh.flutedTrunk(
      [[x, gy - 0.25, z], [x + range(-0.24, 0.24), gy + boleH * 0.5, z + range(-0.24, 0.24)], [x, gy + boleH, z]],
      [baseR * 1.24, baseR * 0.80, baseR * 0.58],
      isCampaka ? 0xd8c8b0 : 0xc0ae98,
      12,
      0.08,
      7,
      ph,
      3.0,
      0.42
    );
    addButtressRoots(barkCh, x, z, baseR, Math.max(4, Math.round(4 + girth * 2)), 1.25, 1.9, ph);
    const pal = isCampaka ? campakaPalette : simsapaPalette;
    const limbs = Math.max(4, Math.min(8, Math.round(5.8 * (0.78 + foliage * 0.25))));
    for (let b = 0; b < limbs; b++) {
      const ba = ph + (TAU * b) / limbs + range(-0.2, 0.2);
      const reach = (isCampaka ? range(1.9, 3.4) : range(2.7, 4.4)) * crownSpan;
      const ex = x + Math.cos(ba) * reach;
      const ez = z + Math.sin(ba) * reach;
      const ey = gy + boleH + height * (isCampaka ? range(0.18, 0.48) : range(0.22, 0.42));
      barkCh.flutedTrunk([[x, gy + boleH * 0.88, z], [(x + ex) * 0.5, (gy + boleH + ey) * 0.5, (z + ez) * 0.5], [ex, ey, ez]], [baseR * 0.26, baseR * 0.16, baseR * 0.07], 0xcab8a0, 7, 0.04, 5, ph + b, 1.4, 0.4);
      addLeafSprayCluster(floraCh, ex, ey, ez, Math.max(8, Math.round(20 * foliage)), 1.65 * spread, 0.56 * leafScale, 0.22 * leafScale, pal, rand, 2);
      if (isCampaka) {
        const blCount = Math.max(3, Math.round(6 * foliage));
        for (let bl = 0; bl < blCount; bl++) {
          const bx = ex + range(-0.85, 0.85);
          const bz = ez + range(-0.85, 0.85);
          const by = ey + range(-0.15, 0.55);
          for (let p = 0; p < 5; p++) {
            floraCh.leaf(bx, by, bz, p * 1.256 + bl, 0.24, 0.085, 0.05, 0.03, pick([0xf7dca0, 0xfff4d8, 0xf2c66a]), 0.24, "petal", rand, 2);
          }
        }
      }
    }
    addLeafSprayCluster(floraCh, x, gy + height * (isCampaka ? 0.86 : 0.78), z, Math.max(14, Math.round(34 * foliage)), (isCampaka ? 1.85 : 2.25) * spread, 0.58 * leafScale, 0.22 * leafScale, pal, rand, 2);
    trailField.dab(x, z, height * 0.30 * spread, 1, 0.68);
  }

  // --- NEW UNDERSTORY 1: Tall Silvery Kans Riverine Reeds (Saccharum spontaneum, 1.3 – 2.0 m) ---
  function addKansReedClump(x, z, scale = 1) {
    const ch = getChunk(x, z, "flora");
    const gy = getTerrainHeight(x, z);
    for (let i = 0; i < 9; i++) {
      const a = (i / 9) * TAU + rand() * 0.4;
      const len = range(1.15, 1.78) * scale;
      ch.leaf(x + range(-0.22, 0.22), gy + 0.02, z + range(-0.22, 0.22), a, len, 0.058 * scale, len * range(0.62, 0.94), 0.28 * scale, pick([0x7b9848, 0x93a854, 0x6b843e, 0xa8b262]), 0.56 * scale, "point", rand, 3);
    }
    for (let p = 0; p < 4; p++) {
      const a = rand() * TAU;
      const ph = range(1.35, 1.95) * scale;
      const tx = x + Math.cos(a) * 0.28 * scale;
      const tz = z + Math.sin(a) * 0.28 * scale;
      ch.stalk([[x, gy, z], [(x + tx) * 0.5, gy + ph * 0.55, (z + tz) * 0.5], [tx, gy + ph, tz]], [0.022 * scale, 0.015 * scale, 0.010 * scale], 0xa5aa62, 4, 0.50 * scale);
      // Tall silky pure-white feathery Kans plume
      ch.oval(tx, gy + ph + 0.16 * scale, tz, 0.068 * scale, 0.29 * scale, 0.068 * scale, 0xf6f3ea, 6, 3, 0.54 * scale);
    }
    trailField.dab(x, z, 0.9 * scale, 1, 0.36);
  }

  // --- NEW UNDERSTORY 2: Wetland Cattails / Typha Reeds (Chaurs, Jheels, Gaggarā Lake) ---
  function addCattailReeds(x, z, scale = 1) {
    const ch = getChunk(x, z, "flora");
    const gy = Math.max(waterLevel - 0.15, getTerrainHeight(x, z));
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * TAU + rand() * 0.4;
      ch.leaf(x + range(-0.18, 0.18), gy, z + range(-0.18, 0.18), a, range(0.95, 1.48) * scale, 0.052 * scale, range(0.95, 1.42) * scale, 0.09 * scale, pick([0x4c7834, 0x5c863c, 0x3e662a]), 0.44 * scale, "point", rand, 2);
    }
    for (let c = 0; c < 3; c++) {
      const ox = x + range(-0.18, 0.18) * scale;
      const oz = z + range(-0.18, 0.18) * scale;
      const h = range(1.15, 1.56) * scale;
      ch.stalk([[ox, gy, oz], [ox, gy + h, oz]], [0.02 * scale, 0.014 * scale], 0x5b7e34, 4, 0.42 * scale);
      ch.oval(ox, gy + h - 0.14 * scale, oz, 0.048 * scale, 0.19 * scale, 0.048 * scale, 0x4b2e1d, 6, 3, 0.42 * scale);
    }
  }

  // --- NEW UNDERSTORY 3: Thorny Badara Scrub & Golden Dry Tussock Grass (Doab / Rajgir) ---
  function addDryScrubAndTussock(x, z, scale = 1) {
    const ch = getChunk(x, z, "flora");
    const gy = getTerrainHeight(x, z);
    if (rand() < 0.48) {
      // Woody dry thorny bush (Badara / Ziziphus)
      for (let b = 0; b < 5; b++) {
        const a = (b / 5) * TAU + rand() * 0.4;
        const len = range(0.45, 0.85) * scale;
        const tx = x + Math.cos(a) * len;
        const tz = z + Math.sin(a) * len;
        const ty = gy + range(0.32, 0.68) * scale;
        ch.stalk([[x, gy, z], [tx, ty, tz]], [0.032 * scale, 0.012 * scale], 0x705840, 4, 0.12);
        for (let l = 0; l < 4; l++) {
          ch.leaf(tx, ty, tz, a + (l - 1.5) * 0.7, 0.24 * scale, 0.11 * scale, 0.04, 0.04, pick([0x7b8544, 0x8f8e48, 0x6c7538]), 0.14, "round", rand, 2);
        }
      }
    } else {
      // Sun-bleached golden-straw tussock clump
      for (let i = 0; i < 9; i++) {
        const a = (i / 9) * TAU + rand() * 0.3;
        ch.leaf(x + range(-0.14, 0.14), gy + 0.01, z + range(-0.14, 0.14), a, range(0.45, 0.88) * scale, 0.042 * scale, range(0.28, 0.64) * scale, 0.18 * scale, pick([0xc8aa5e, 0xb8964e, 0x9b924a, 0xd8be72]), 0.36 * scale, "point", rand, 2);
      }
    }
    trailField.dab(x, z, 0.55 * scale, 1, 0.32);
  }

  // --- NEW UNDERSTORY 4: Fallen Blossom Petal Carpet (Twin Sāla / Lumbinī / Palāsa) ---
  function addBlossomCarpet(x, z, radius, paletteHex, count = 140) {
    const ch = getChunk(x, z, "flora");
    for (let i = 0; i < count; i++) {
      const a = rand() * TAU;
      const d = Math.sqrt(rand()) * radius;
      const px = x + Math.cos(a) * d;
      const pz = z + Math.sin(a) * d;
      if (getRiverSignedDistance(px, pz) < 0.4) continue;
      const py = getTerrainHeight(px, pz) + 0.036;
      const col = typeof paletteHex[0] === "string"
        ? parseInt(pick(paletteHex).replace("#", ""), 16)
        : pick(paletteHex);
      ch.leaf(px, py, pz, rand() * TAU, range(0.11, 0.22), range(0.06, 0.11), 0.015, 0.02, col, 0, "petal", rand, 1);
    }
  }

  // --- Mossy Fallen Sāla Log with Shelf Bracket Fungi & Fern Collar ---
  function addFallenLog(x, z, yaw, len, r) {
    const barkCh = getChunk(x, z, "bark");
    const floraCh = getChunk(x, z, "flora");
    const ca = Math.cos(yaw);
    const sa = Math.sin(yaw);
    const pts = [];
    for (let s = 0; s <= 5; s++) {
      const t = s / 5 - 0.5;
      const px = x + ca * t * len;
      const pz = z + sa * t * len;
      const py = getTerrainHeight(px, pz) + r * 0.62;
      pts.push([px, py, pz]);
      trailField.dab(px, pz, r * 2.2, 1, 0.68);
    }
    barkCh.stalk(pts, [r * 1.05, r * 0.98, r * 0.95, r * 0.92, r * 0.86, r * 0.78], 0xd6b898, 9, 0, 2.4, 0.26);
    // Darker weathered hollow end caps
    for (const endIdx of [0, 5]) {
      const ep = pts[endIdx];
      floraCh.oval(ep[0], ep[1], ep[2], r * 0.72, r * 0.66, r * 0.72, 0x3b2618, 7, 3);
    }
    // Shelf bracket fungi along shaded side
    for (let f = 0; f < 5; f++) {
      const ft = range(-0.36, 0.36) * len;
      const fx = x + ca * ft - sa * r * 0.82;
      const fz = z + sa * ft + ca * r * 0.82;
      const fy = getTerrainHeight(fx, fz) + r * range(0.55, 0.95);
      const fs = range(0.14, 0.26);
      floraCh.oval(fx, fy, fz, fs, fs * 0.22, fs * 0.8, 0xe2c29c, 6, 2);
      floraCh.oval(fx, fy + 0.02, fz, fs * 0.84, fs * 0.2, fs * 0.72, 0xb25f34, 6, 2);
    }
    // Moss tufts + companion pinnate ferns
    for (let m = 0; m < 3; m++) {
      const mt = (m - 1) * len * 0.34;
      const mx = x + ca * mt + sa * r * 1.25;
      const mz = z + sa * mt - ca * r * 1.25;
      if (getRiverSignedDistance(mx, mz) > 0.6) addPinnateFern(mx, mz, range(0.85, 1.25));
    }
    solidColliders.push({ x, z, r: r * 1.5 });
  }

  // --- Fluted Vammika Termite Mound (MN 23, 0.5 – 0.9 m clay spires) ---
  function addVammikaMound(x, z, scale = 1.0) {
    const clayCh = getChunk(x, z, "clay");
    const gy = getTerrainHeight(x, z);
    const spires = 4 + Math.floor(rand() * 3);
    for (let s = 0; s < spires; s++) {
      const isMain = s === 0;
      const a = (s / spires) * TAU + rand() * 0.4;
      const dist = isMain ? 0 : range(0.18, 0.46) * scale;
      const sx = x + Math.cos(a) * dist;
      const sz = z + Math.sin(a) * dist;
      const h = (isMain ? range(0.72, 0.96) : range(0.36, 0.66)) * scale;
      const r0 = (isMain ? 0.36 : 0.20) * scale;
      clayCh.stalk(
        [[sx, gy - 0.08, sz], [sx + range(-0.04, 0.04), gy + h * 0.48, sz + range(-0.04, 0.04)], [sx + range(-0.05, 0.05), gy + h, sz + range(-0.05, 0.05)]],
        [r0, r0 * 0.64, r0 * 0.22],
        pick([0xd69262, 0xc47e50, 0xe09f6c]),
        7,
        0,
        1.4,
        0.5
      );
    }
    // Dark basal vent hollows
    clayCh.oval(x + 0.24 * scale, gy + 0.14 * scale, z + 0.16 * scale, 0.08 * scale, 0.12 * scale, 0.08 * scale, 0x2c1a10, 5, 3);
    trailField.dab(x, z, 1.15 * scale, 1, 0.72);
    solidColliders.push({ x, z, r: 0.65 * scale });
  }

  // --- Raised-Stem Notched Lily Pad + 20-Petal Sacred Lotus (Paduma / Puṇḍarīka) ---
  function addLotus(x, z, r, withBloom = true) {
    const ch = getChunk(x, z, "flora");
    const a0 = rand() * TAU;
    const base = ch.count;
    const col = pick([0x4c9428, 0x6fa343, 0x7cb052, 0x5ca65a]);
    ch.vertex(x, waterLevel + 0.04, z, col, 0.68);
    const segs = 12;
    for (let i = 0; i <= segs; i++) {
      const a = a0 + (i * (TAU - 0.42)) / segs;
      ch.vertex(x + Math.cos(a) * r, waterLevel + 0.07 + Math.sin(a * 3) * r * 0.028, z + Math.sin(a) * r, col, i % 2 ? 0.88 : 1.24);
      if (i > 0) ch.ix.push(base, base + i + 1, base + i);
    }
    if (withBloom) {
      const stemH = r * 0.46;
      ch.stalk([[x, waterLevel - 0.05, z], [x, waterLevel + stemH, z]], [0.024, 0.018], 0x4b782e, 4, 0.08);
      const isWhite = rand() < 0.3;
      const outer = isWhite ? 0xf7f2e8 : 0xf2a7ba;
      const inner = isWhite ? 0xffffff : 0xffe4ec;
      for (let i = 0; i < 20; i++) {
        const isIn = i >= 12;
        ch.leaf(x, waterLevel + stemH, z, i * 2.399, r * (isIn ? 0.36 : 0.68), r * 0.145, r * (isIn ? 0.56 : 0.28), -0.04 * r, isIn ? inner : outer, 0, "petal", rand, 2);
      }
      ch.oval(x, waterLevel + stemH + r * 0.15, z, r * 0.15, r * 0.18, r * 0.15, 0xf7be28, 6, 3);
    }
  }

  // --- Cohesive Human-Scale Understory Collar around Trees & Boulders ---
  function addBotanicalCollar(x, z, r, isRock = false) {
    const fKind = pick(["marigold", "jasmine", "indigo"]);
    const ph = rand() * TAU;
    const items = isRock ? 9 : 13;
    for (let j = 0; j < items; j++) {
      const a = ph + (TAU * j) / items + range(-0.18, 0.18);
      const dist = r * range(0.95, 1.48) + 0.3;
      const px = x + Math.cos(a) * dist;
      const pz = z + Math.sin(a) * dist;
      if (getRiverSignedDistance(px, pz) < 0.4 || getPondSignedDistance(px, pz) < 0.4) continue;
      if (j < 3) addIndianWildflowerCluster(px, pz, fKind, range(0.85, 1.15));
      else if (j < 6) addPinnateFern(px, pz, range(0.95, 1.4));
      else if (j === 6 && !isRock) addBroadBush(px, pz, range(0.75, 1.2));
      else addGrassTuft(px, pz, range(0.65, 1.1), 6);
    }
  }

  // 1. Build all 10+ hero Ancient Indian tree species with per-tree height, girth, spread & leafiness
  for (const t of heroTrees) {
    const opts = { girth: t.girth ?? 1.0, foliage: t.foliage ?? 1.0, spread: t.spread ?? 1.0 };
    if (t.species === "banyan") addBanyanTree(t.x, t.z, t.h, Boolean(t.grand), opts);
    else if (t.species === "sala") addSalaTree(t.x, t.z, t.h, opts);
    else if (t.species === "mango") addMangoTree(t.x, t.z, t.h, opts);
    else if (t.species === "bamboo") addBambooClump(t.x, t.z, t.h, opts);
    else if (t.species === "palmyra") addPalmyraPalm(t.x, t.z, t.h, opts);
    else if (t.species === "pipal") addPipalTree(t.x, t.z, t.h, Boolean(t.grand), opts);
    else if (t.species === "palasa") addPalasaTree(t.x, t.z, t.h, opts);
    else if (t.species === "nimba") addNimbaTree(t.x, t.z, t.h, opts);
    else if (t.species === "acacia") addAcaciaTree(t.x, t.z, t.h, opts);
    else if (t.species === "campaka") addCampakaOrSimsapaTree(t.x, t.z, t.h, "campaka", opts);
    else if (t.species === "simsapa") addCampakaOrSimsapaTree(t.x, t.z, t.h, "simsapa", opts);
    addBotanicalCollar(t.x, t.z, ((t.species === "banyan" || t.species === "pipal") ? 2.4 : 1.5) * (0.8 + opts.girth * 0.2), false);
  }

  // Golden-cream Sāla blossom carpet at Kusinārā Twin Sāla & Lumbinī Birth Grove
  if (recipe?.overrides?.twinSala) {
    addBlossomCarpet(-18, -6, 9.5, recipe.overrides.blossomColors || ["#f6ebc2", "#eedca0", "#fbf4dc"], 260);
  } else if (recipe?.overrides?.birthSalaAndTank) {
    addBlossomCarpet(-8, 12, 8.5, recipe.overrides.blossomColors || ["#f6ecc0", "#eee0a8", "#faf4d8"], 220);
  }

  // 2. Mossy Fallen Logs
  for (const log of fallenLogs) {
    addFallenLog(log.x, log.z, log.yaw, log.len, log.r);
  }

  // 3. Fluted Vammika Termite Mounds (MN 23)
  for (const vm of vammikaMounds) {
    addVammikaMound(vm.x, vm.z, vm.scale);
  }

  // 4. Sandstone Boulder Clusters
  for (const b of boulders) {
    addBoulder(b.x, b.z, b.sc * 1.1, true);
    for (let k = 0; k < 4; k++) {
      const a = rand() * TAU;
      addBoulder(b.x + b.sc * 1.05 * Math.cos(a), b.z + b.sc * 0.92 * Math.sin(a), b.sc * range(0.24, 0.50), k === 0);
    }
    addBotanicalCollar(b.x, b.z, b.sc * 1.1, true);
  }

  const uCfg = recipe?.understory || {
    turf: 4200, kusa: 140, kans_reeds: 50, cattails: 30, ferns: 360, wildflowers: 400, dry_scrub: 20,
  };
  const hasPond = Boolean(pondCenter);
  const canPlaceDry = (x, z, minWater = 1.1, maxPath = 0.45) => {
    if (getRiverSignedDistance(x, z) < minWater) return false;
    if (hasPond && getPondSignedDistance(x, z) < minWater) return false;
    if (trailField.get(x, z, 0) > maxPath) return false;
    if (terrainField && terrainField.getSlope(x, z) > 0.34) return false;
    return true;
  };

  // 5. Dress Tank/Chaur/Lake rim (when present) + Riverbank
  if (hasPond) {
    const rimCount = recipe?.water?.tankStyle === "chaur_lake" ? 56 : 48;
    for (let i = 0; i < rimCount; i++) {
      const a = (TAU * i) / rimCount;
      const wob = 1 + Math.sin(a * 3 + 0.8) * 0.08 + Math.cos(a * 2 - 0.4) * 0.06;
      const px = pondCenter.x + Math.cos(a) * (pondCenter.rx + range(0.2, 0.95)) * wob;
      const pz = pondCenter.z + Math.sin(a) * (pondCenter.rz + range(0.2, 0.95)) * wob;
      if (i % 3 !== 0 && recipe?.water?.tankStyle !== "stepped_brick") addBoulder(px, pz, range(0.32, 0.78), false);
      if (rand() < 0.55) addKusaGrass(px, pz, range(0.75, 1.08));
      else if (rand() < 0.45 && (uCfg.cattails || 0) > 20) addCattailReeds(px, pz, range(0.85, 1.18));
      if (i % 7 === 1) addIndianWildflowerCluster(px, pz, i % 2 === 0 ? "marigold" : "jasmine", 1.05);
    }
    const lotusCount = recipe?.water?.tankStyle === "hot_spring" ? 0 : 28;
    for (let i = 0; i < lotusCount; i++) {
      const a = rand() * TAU;
      const rr = 0.22 + rand() * 0.62;
      addLotus(pondCenter.x + Math.cos(a) * pondCenter.rx * rr, pondCenter.z + Math.sin(a) * pondCenter.rz * rr, range(0.45, 0.88), i % 2 === 0);
    }
  }

  // Riverbank boulders, reeds, and calm-cove lotuses (skip deep mega-river center)
  const rhw = getRiverHalfWidth(0);
  const calmRiver = recipe?.water?.mode !== "braided_channels" && recipe?.water?.mode !== "dry_nullah_or_tanks";
  if (calmRiver) {
    for (let z = -54; z <= 66; z += 7.0) {
      const edgeSide = -1;
      const rx = getRiverCenterX(z) + edgeSide * (getRiverHalfWidth(z) - range(2.2, 5.2));
      if (recipe?.water?.mode === "mega_river_diara") addCattailReeds(rx, z, range(0.9, 1.25));
      else addLotus(rx, z + range(-1.8, 1.8), range(0.42, 0.85), rand() > 0.35);
    }
  }
  for (let z = -66; z <= 72; z += 4.6) {
    const rx = getRiverCenterX(z) - (getRiverHalfWidth(z) + range(0.2, 1.3));
    if (rand() < 0.72 && recipe?.water?.mode !== "braided_channels") addBoulder(rx, z, range(0.38, 0.88), false);
    if (rand() < 0.68) addKansReedClump(rx - 1.3, z, range(0.75, 1.15));
    else if (rand() < 0.45) addKusaGrass(rx - 1.1, z, range(0.8, 1.2));
  }

  // Braided sandbar Kans reed islands (Uruvelā / Nerañjarā)
  if (recipe?.water?.mode === "braided_channels") {
    for (let i = 0; i < 42; i++) {
      const z = -58 + rand() * 116;
      const cx = getRiverCenterX(z) + (rand() - 0.5) * rhw * 1.65;
      if (getTerrainHeight(cx, z) > waterLevel + 0.08) {
        addKansReedClump(cx, z, range(0.78, 1.18));
      }
    }
  }

  // 6. Pinnate Ferns
  const fernCount = uCfg.ferns ?? 320;
  for (let i = 0; i < fernCount; i++) {
    const inForest = recipe?.archetypeId === "kosala_monastery_park" && i < fernCount * 0.6;
    const x = inForest ? -86 + rand() * 116 : -88 + rand() * 150;
    const z = inForest ? 16 + rand() * 62 : -68 + rand() * 140;
    if (!canPlaceDry(x, z, 1.2, 0.45)) continue;
    addPinnateFern(x, z, range(0.82, 1.45));
  }

  // 7. Human-Scale Indian Wildflower Clusters
  const flowerCount = uCfg.wildflowers ?? 360;
  for (let i = 0; i < flowerCount; i++) {
    const x = -88 + rand() * 154;
    const z = -68 + rand() * 142;
    if (!canPlaceDry(x, z, 1.3, 0.42)) continue;
    const kind = z < -10 && x > -25 ? (rand() < 0.55 ? "indigo" : "marigold") : rand() < 0.45 ? "marigold" : rand() < 0.8 ? "jasmine" : "indigo";
    addIndianWildflowerCluster(x, z, kind, range(0.82, 1.22));
  }

  // 8. Plumed Kusa / Munja Grass Clumps + Kans Reeds + Cattails + Dry Scrub
  const kusaCount = uCfg.kusa ?? 120;
  for (let i = 0; i < kusaCount; i++) {
    const x = -86 + rand() * 152;
    const z = -70 + rand() * 144;
    if (!canPlaceDry(x, z, 1.0, 0.45)) continue;
    addKusaGrass(x, z, range(0.82, 1.22));
  }
  const kansCount = uCfg.kans_reeds ?? 40;
  for (let i = 0; i < kansCount; i++) {
    const x = -86 + rand() * 152;
    const z = -70 + rand() * 144;
    if (!canPlaceDry(x, z, 0.6, 0.45)) continue;
    addKansReedClump(x, z, range(0.75, 1.15));
  }
  const cattailCount = uCfg.cattails ?? 20;
  for (let i = 0; i < cattailCount; i++) {
    const z = -62 + rand() * 124;
    const x = getRiverCenterX(z) - getRiverHalfWidth(z) - range(0.1, 2.8);
    if (trailField.get(x, z, 0) > 0.42) continue;
    addCattailReeds(x, z, range(0.82, 1.22));
  }
  const scrubCount = uCfg.dry_scrub ?? 20;
  for (let i = 0; i < scrubCount; i++) {
    const x = -86 + rand() * 152;
    const z = -70 + rand() * 144;
    if (!canPlaceDry(x, z, 1.6, 0.42)) continue;
    addDryScrubAndTussock(x, z, range(0.85, 1.32));
  }

  // 9. Fine Short Turf Grass Micro-Carpet
  const turfCount = uCfg.turf ?? 3600;
  for (let i = 0; i < turfCount; i++) {
    const x = -92 + rand() * 164;
    const z = -74 + rand() * 152;
    if (!canPlaceDry(x, z, 0.8, 0.58)) continue;
    addGrassTuft(x, z, range(0.32, 0.68), 4);
  }

  // 10. Curled 3D Fallen Ochre/Russet Leaves
  const leafCount = aridity > 0.6 ? 900 : 1900;
  for (let i = 0; i < leafCount; i++) {
    const x = -90 + rand() * 160;
    const z = -72 + rand() * 148;
    if (!canPlaceDry(x, z, 0.5, 0.99)) continue;
    const ch = getChunk(x, z, "flora");
    const gy = getTerrainHeight(x, z) + 0.032;
    const len = range(0.16, 0.30);
    ch.leaf(x, gy, z, rand() * TAU, len, len * 0.42, 0.015, 0.026, pick(dryLeaves), 0, "dry", rand, 2);
  }

  // Finalize spatial chunk meshes
  for (const ch of chunks.values()) {
    if (ch.count === 0) continue;
    const geo = ch.buildGeometry();
    const mat = ch.kind === "bark" ? barkMat : ch.kind === "rock" ? rockMat : ch.kind === "clay" ? clayMat : floraMat;
    const mesh = new THREE.Mesh(geo, mat);
    mesh.receiveShadow = true;
    mesh.castShadow = ch.kind === "bark" || ch.kind === "rock" || ch.kind === "clay";
    root.add(mesh);
  }
}
