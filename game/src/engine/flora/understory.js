/**
 * Human-scale understory flora, wetland plants, boulders, fallen logs, vammika mounds,
 * and botanical collar builders. Preserves exact PRNG call order.
 */
import { TAU, HALF_PI, createRngHelpers } from "../math_utils.js";

export function createUnderstoryBuilders({
  getChunk,
  getTerrainHeight,
  getRiverSignedDistance,
  getPondSignedDistance,
  trailField,
  solidColliders,
  waterLevel,
  rand,
  palettes,
}) {
  const { range, pick } = createRngHelpers(rand);
  const { greens, stoneTints } = palettes;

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

  function addKusaGrass(x, z, scale = 1) {
    const ch = getChunk(x, z, "flora");
    const gy = getTerrainHeight(x, z);
    for (let i = 0; i < 8; i++) {
      const a = (i / 8) * TAU + rand() * 0.45;
      const len = range(0.75, 1.32) * scale;
      ch.leaf(x + range(-0.18, 0.18), gy + 0.02, z + range(-0.18, 0.18), a, len, 0.055 * scale, len * range(0.55, 0.92), 0.24 * scale, pick([0x6b8f38, 0x829f46, 0x577830, 0x99ab4e]), 0.48 * scale, "point", rand, 3);
    }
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

  function addIndianWildflowerCluster(x, z, kind, scale = 1) {
    const ch = getChunk(x, z, "flora");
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
      for (let lf = 0; lf < 2; lf++) {
        ch.leaf(ox, oy + h * 0.32, oz, a0 + lf * 2.6, 0.19 * scale, 0.055 * scale, 0.08 * scale, 0.04 * scale, 0x48722d, 0.12, "point", rand, 2);
      }

      if (kind === "marigold") {
        const col = pick([0xf5a623, 0xe88a1e, 0xf7be32]);
        for (let p = 0; p < 8; p++) {
          ch.leaf(tx, oy + h, tz, a0 + (TAU * p) / 8, 0.13 * scale, 0.068 * scale, 0.05 * scale, 0.04 * scale, col, h * 0.4, "petal", rand, 2);
        }
        ch.oval(tx, oy + h + 0.03 * scale, tz, 0.075 * scale, 0.058 * scale, 0.075 * scale, 0xd86b14, 6, 3, h * 0.4);
      } else if (kind === "jasmine") {
        for (let p = 0; p < 5; p++) {
          ch.leaf(tx, oy + h, tz, a0 + (TAU * p) / 5, 0.135 * scale, 0.052 * scale, 0.025 * scale, 0.02 * scale, 0xfbf8ee, h * 0.4, "petal", rand, 2);
        }
        ch.oval(tx, oy + h + 0.02 * scale, tz, 0.028 * scale, 0.022 * scale, 0.028 * scale, 0xe8c44a, 5, 2, h * 0.4);
      } else {
        const col = pick([0x5a6cc8, 0x6d5bc2, 0x4b74b8]);
        for (let s = 0; s < 5; s++) {
          const sy = oy + h * (0.58 + s * 0.11);
          ch.oval(tx + Math.cos(s * 2.1) * 0.045 * scale, sy, tz + Math.sin(s * 2.1) * 0.045 * scale, 0.038 * scale, 0.032 * scale, 0.038 * scale, col, 5, 3, h * 0.42);
        }
      }
    }
    trailField.dab(x, z, 0.48 * scale, 1, 0.28);
  }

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
      ch.oval(tx, gy + ph + 0.16 * scale, tz, 0.068 * scale, 0.29 * scale, 0.068 * scale, 0xf6f3ea, 6, 3, 0.54 * scale);
    }
    trailField.dab(x, z, 0.9 * scale, 1, 0.36);
  }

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

  function addDryScrubAndTussock(x, z, scale = 1) {
    const ch = getChunk(x, z, "flora");
    const gy = getTerrainHeight(x, z);
    if (rand() < 0.48) {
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
      for (let i = 0; i < 9; i++) {
        const a = (i / 9) * TAU + rand() * 0.3;
        ch.leaf(x + range(-0.14, 0.14), gy + 0.01, z + range(-0.14, 0.14), a, range(0.45, 0.88) * scale, 0.042 * scale, range(0.28, 0.64) * scale, 0.18 * scale, pick([0xc8aa5e, 0xb8964e, 0x9b924a, 0xd8be72]), 0.36 * scale, "point", rand, 2);
      }
    }
    trailField.dab(x, z, 0.55 * scale, 1, 0.32);
  }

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
    for (const endIdx of [0, 5]) {
      const ep = pts[endIdx];
      floraCh.oval(ep[0], ep[1], ep[2], r * 0.72, r * 0.66, r * 0.72, 0x3b2618, 7, 3);
    }
    for (let f = 0; f < 5; f++) {
      const ft = range(-0.36, 0.36) * len;
      const fx = x + ca * ft - sa * r * 0.82;
      const fz = z + sa * ft + ca * r * 0.82;
      const fy = getTerrainHeight(fx, fz) + r * range(0.55, 0.95);
      const fs = range(0.14, 0.26);
      floraCh.oval(fx, fy, fz, fs, fs * 0.22, fs * 0.8, 0xe2c29c, 6, 2);
      floraCh.oval(fx, fy + 0.02, fz, fs * 0.84, fs * 0.2, fs * 0.72, 0xb25f34, 6, 2);
    }
    for (let m = 0; m < 3; m++) {
      const mt = (m - 1) * len * 0.34;
      const mx = x + ca * mt + sa * r * 1.25;
      const mz = z + sa * mt - ca * r * 1.25;
      if (getRiverSignedDistance(mx, mz) > 0.6) addPinnateFern(mx, mz, range(0.85, 1.25));
    }
    solidColliders.addSegment(
      x - ca * len * 0.48,
      z - sa * len * 0.48,
      x + ca * len * 0.48,
      z + sa * len * 0.48,
      r,
      "fallen_log"
    );
  }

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
    clayCh.oval(x + 0.24 * scale, gy + 0.14 * scale, z + 0.16 * scale, 0.08 * scale, 0.12 * scale, 0.08 * scale, 0x2c1a10, 5, 3);
    trailField.dab(x, z, 1.15 * scale, 1, 0.72);
    solidColliders.addCircle(x, z, 0.62 * scale, "vammika");
  }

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

  return {
    addGrassTuft,
    addKusaGrass,
    addBroadBush,
    addPinnateFern,
    addIndianWildflowerCluster,
    addBoulder,
    addKansReedClump,
    addCattailReeds,
    addDryScrubAndTussock,
    addBlossomCarpet,
    addFallenLog,
    addVammikaMound,
    addLotus,
    addBotanicalCollar,
  };
}
