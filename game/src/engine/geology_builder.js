/**
 * Procedural Ancient India geological & cultural-landform asset builder.
 * Metric scale: 1 world unit ≈ 1 meter.
 *
 * Includes:
 *   1. addQuartziteCrag        — Steeply dipping folded Precambrian quartzite hogbacks (Rajgir)
 *   2. addSandstoneEscarpment  — Horizontally bedded buff-pink Vindhyan/Chunar sandstone ledges
 *   3. addGraniteDomeSlab      — Chotanagpur granite-gneiss inselberg domes & meditation slabs (Gayāsīsa)
 *   4. addRockCaveGrotto       — Overhanging rock-shelter cave arch & dark recessed interior
 *   5. addScreeAndCobbleField  — Angular talus scree aprons OR rounded river cobble/shingle bars
 *   6. addKankarRavineSpur     — Calcareous kankar eroded gully pillars (Kosambī Yamunā ravines)
 *   7. addEarthenCetiyaMound   — Terraced earthen/brick cetiya, khera mounds & Vajrāsana stone seat
 *   8. addSteppedStoneGhat     — Dressed sandstone/brick stepped bathing & ferry ghats
 *   9. addHotSpringPool        — Steaming turquoise Tapodā mineral spring with rising vapor wisps
 *  10. addCyclopeanDryStoneWall — Low polygonal dry-stone retaining walls (Gijjhakūṭa path)
 */
import * as THREE from "three";

const TAU = Math.PI * 2;

class GeoChunk {
  constructor(kind) {
    this.kind = kind;
    this.pos = [];
    this.col = [];
    this.uv = [];
    this.ix = [];
    this._c = new THREE.Color();
  }

  get count() {
    return this.pos.length / 3;
  }

  vertex(x, y, z, hex, shade = 1.0, u = 0, v = 0) {
    this._c.setHex(hex);
    this.pos.push(x, y, z);
    this.col.push(
      Math.min(1, this._c.r * shade),
      Math.min(1, this._c.g * shade),
      Math.min(1, this._c.b * shade)
    );
    this.uv.push(u, v);
  }

  addBox(cx, cy, cz, sx, sy, sz, yaw, pitch, roll, hex, shadeBase = 1.0, uvScale = 0.25) {
    const q = new THREE.Quaternion().setFromEuler(new THREE.Euler(pitch, yaw, roll, "YXZ"));
    const v = new THREE.Vector3();
    const hx = sx * 0.5;
    const hy = sy * 0.5;
    const hz = sz * 0.5;
    const faces = [
      // +X, -X, +Y, -Y, +Z, -Z
      { n: [1, 0, 0], pts: [[hx, -hy, hz], [hx, -hy, -hz], [hx, hy, -hz], [hx, hy, hz]], sh: 0.92, u: sz, v: sy },
      { n: [-1, 0, 0], pts: [[-hx, -hy, -hz], [-hx, -hy, hz], [-hx, hy, hz], [-hx, hy, -hz]], sh: 0.78, u: sz, v: sy },
      { n: [0, 1, 0], pts: [[-hx, hy, hz], [hx, hy, hz], [hx, hy, -hz], [-hx, hy, -hz]], sh: 1.12, u: sx, v: sz },
      { n: [0, -1, 0], pts: [[-hx, -hy, -hz], [hx, -hy, -hz], [hx, -hy, hz], [-hx, -hy, hz]], sh: 0.52, u: sx, v: sz },
      { n: [0, 0, 1], pts: [[-hx, -hy, hz], [hx, -hy, hz], [hx, hy, hz], [-hx, hy, hz]], sh: 0.98, u: sx, v: sy },
      { n: [0, 0, -1], pts: [[hx, -hy, -hz], [-hx, -hy, -hz], [-hx, hy, -hz], [hx, hy, -hz]], sh: 0.72, u: sx, v: sy },
    ];
    for (const f of faces) {
      const b = this.count;
      const uvs = [[0, 0], [f.u * uvScale, 0], [f.u * uvScale, f.v * uvScale], [0, f.v * uvScale]];
      for (let i = 0; i < 4; i++) {
        v.set(f.pts[i][0], f.pts[i][1], f.pts[i][2]).applyQuaternion(q);
        this.vertex(cx + v.x, cy + v.y, cz + v.z, hex, shadeBase * f.sh, uvs[i][0], uvs[i][1]);
      }
      this.ix.push(b, b + 1, b + 2, b, b + 2, b + 3);
    }
  }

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
        this.vertex(wx, cy + ly, wz, hex, shade, (iu / segU) * (rx + rz) * uvScale * 0.5, t * ry * uvScale);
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

  buildGeometry() {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.Float32BufferAttribute(this.pos, 3));
    geo.setAttribute("color", new THREE.Float32BufferAttribute(this.col, 3));
    geo.setAttribute("uv", new THREE.Float32BufferAttribute(this.uv, 2));
    geo.setIndex(this.ix);
    geo.computeVertexNormals();
    return geo;
  }
}

/**
 * Populates geological & cultural landforms for the active Walk Path recipe.
 * Returns { updateGeology(elapsed) } for animated hot-spring steam wisps.
 */
export function buildGeologyWorld({
  root,
  recipe,
  terrainField,
  trailField,
  rand,
  solidColliders,
  cliffMat,
  rockMat,
  pebbleMat,
  earthMat,
}) {
  const chunks = new Map();
  const getChunk = (kind) => {
    let ch = chunks.get(kind);
    if (!ch) {
      ch = new GeoChunk(kind);
      chunks.set(kind, ch);
    }
    return ch;
  };

  const range = (a, b) => a + (b - a) * rand();
  const pick = (arr) => arr[Math.floor(rand() * arr.length)];
  const gCfg = recipe.geology || {};
  const ov = recipe.overrides || {};
  const waterLevel = terrainField.waterLevel;
  const steamWisps = [];

  const isAvoidZone = (x, z, minWater = 2.0, minPath = 0.25) => {
    if (terrainField.getWaterSignedDistance(x, z) < minWater) return true;
    if (trailField.get(x, z, 0) > minPath) return true;
    return false;
  };

  // --- 1. Quartzite Crags (folded Precambrian Rajgir hogbacks) ---
  function addQuartziteCrag(x, z, height = 8.5, width = 6.2, yaw = 0.65) {
    const ch = getChunk("cliff");
    const gy = terrainField.getTerrainHeight(x, z);
    const slabs = 3 + Math.floor(rand() * 3);
    const ca = Math.cos(yaw);
    const sa = Math.sin(yaw);
    const quartzPalette = [0xdfd2c6, 0xcab8a8, 0xbcaca2, 0xeee6dc];
    for (let s = 0; s < slabs; s++) {
      const off = (s - (slabs - 1) * 0.5) * width * 0.34;
      const sx = x + ca * off + range(-0.8, 0.8);
      const sz = z + sa * off + range(-0.8, 0.8);
      const sgy = terrainField.getTerrainHeight(sx, sz);
      const sh = height * (s === Math.floor(slabs / 2) ? range(0.88, 1.15) : range(0.45, 0.86));
      const sw = width * range(0.32, 0.58);
      const sd = width * range(0.18, 0.34);
      const dip = range(0.18, 0.36) * (rand() < 0.7 ? 1 : -1); // steeply dipping bedding
      ch.addBox(sx, sgy + sh * 0.36, sz, sw, sh, sd, yaw + range(-0.18, 0.18), dip, range(-0.1, 0.1), pick(quartzPalette), range(0.82, 1.06), 0.22);
    }
    // Pale quartz-vein rib slice
    ch.addBox(x, gy + height * 0.28, z, width * 0.42, height * 0.55, 0.35, yaw + 0.12, 0.28, 0.05, 0xe8e0d6, 1.08, 0.3);
    trailField.dab(x, z, width * 0.95, 1, 0.76);
    solidColliders.push({ x, z, r: width * 0.46 });
  }

  // --- 2. Vindhyan / Chunar Horizontally Bedded Sandstone Escarpment ---
  function addSandstoneEscarpment(x, z, width = 8.4, height = 5.4, yaw = 0.2) {
    const ch = getChunk("cliff");
    const gy = terrainField.getTerrainHeight(x, z);
    const tiers = 3 + Math.floor(rand() * 2);
    const tones = [0xebd0ae, 0xdfb894, 0xf2dac0, 0xd4a682];
    for (let t = 0; t < tiers; t++) {
      const f = t / tiers;
      const th = (height / tiers) * range(0.88, 1.14);
      const tw = width * (1.0 - f * 0.16) * range(0.92, 1.08);
      const td = width * 0.44 * (1.0 - f * 0.14);
      const ox = range(-0.35, 0.35);
      const oz = range(-0.35, 0.35);
      ch.addBox(
        x + ox,
        gy + t * (height / tiers) + th * 0.28,
        z + oz,
        tw,
        th,
        td,
        yaw + range(-0.08, 0.08),
        range(-0.04, 0.04),
        range(-0.04, 0.04),
        pick(tones),
        0.78 + f * 0.26,
        0.24
      );
    }
    trailField.dab(x, z, width * 0.78, 1, 0.72);
    solidColliders.push({ x, z, r: width * 0.36 });
  }

  // --- 3. Chotanagpur Granite-Gneiss Inselberg Dome & Jointed Slabs ---
  function addGraniteDomeSlab(x, z, rx = 7.5, height = 3.4, yaw = 0, flat = false) {
    const ch = getChunk("rock");
    const gy = terrainField.getTerrainHeight(x, z);
    const ph = rand() * TAU;
    ch.addFacetedMound(
      x,
      gy,
      z,
      rx,
      height,
      rx * range(0.68, 0.92),
      14,
      6,
      flat ? 0xb5afa8 : 0xa09b95,
      (a, t) => 0.92 + 0.11 * Math.sin(3 * a + ph) + 0.05 * Math.cos(6 * a + t * 2.5),
      yaw,
      0.18,
      flat ? 0.62 : 0
    );
    trailField.dab(x, z, rx * 1.18, 1, 0.74);
    if (!flat || height > 2.2) solidColliders.push({ x, z, r: rx * 0.56 });
  }

  // --- 4. Overhanging Rock-Shelter Cave Grotto (Sattapaṇṇi / Pipphali style) ---
  function addRockCaveGrotto(x, z, yaw = 0.2, scale = 1.0) {
    const ch = getChunk("cliff");
    const darkCh = getChunk("dark");
    const gy = terrainField.getTerrainHeight(x, z);
    const ca = Math.cos(yaw);
    const sa = Math.sin(yaw);
    const toW = (lx, lz) => [x + lx * ca + lz * sa, z - lx * sa + lz * ca];

    // Left & right supporting rock piers
    for (const side of [-1, 1]) {
      const [px, pz] = toW(side * 2.15 * scale, 0);
      ch.addBox(px, gy + 1.55 * scale, pz, 1.85 * scale, 3.6 * scale, 3.8 * scale, yaw + side * 0.08, 0.06, -side * 0.08, 0xa89688, 0.9, 0.24);
    }
    // Overhanging brow lintel slab
    const [bx, bz] = toW(0, 0.35 * scale);
    ch.addBox(bx, gy + 3.45 * scale, bz, 6.4 * scale, 1.45 * scale, 4.6 * scale, yaw, 0.14, 0.03, 0xb8a696, 1.0, 0.22);
    // Back rock wall sealing cave
    const [wx, wz] = toW(0, -1.75 * scale);
    darkCh.addBox(wx, gy + 1.6 * scale, wz, 4.6 * scale, 3.5 * scale, 1.2 * scale, yaw, 0, 0, 0x322b26, 0.55, 0.25);
    // Flat threshold meditation slab inside opening
    const [tx, tz] = toW(0, 0.45 * scale);
    ch.addBox(tx, gy + 0.18 * scale, tz, 3.0 * scale, 0.42 * scale, 2.2 * scale, yaw, 0, 0, 0xc8b8a4, 0.96, 0.3);

    trailField.dab(x, z, 4.2 * scale, 1, 0.78);
    solidColliders.push({ x: wx, z: wz, r: 2.2 * scale });
  }

  // --- 5. Angular Talus Scree Apron OR Rounded River Cobble/Shingle Bar ---
  function addScreeAndCobbleField(x, z, radius, count, isRiverShingle = false) {
    const ch = getChunk(isRiverShingle ? "pebble" : "cliff");
    const tones = isRiverShingle
      ? [0xd8d2c4, 0xc6c0b2, 0xb2aca0, 0xa6a8a2, 0xdfd8ca]
      : [0x9e8f82, 0x8a7d72, 0xb2a294, 0x7c7066];
    for (let i = 0; i < count; i++) {
      const a = rand() * TAU;
      const d = Math.sqrt(rand()) * radius;
      const sx = x + Math.cos(a) * d;
      const sz = z + Math.sin(a) * d;
      const sgy = terrainField.getTerrainHeight(sx, sz);
      if (isRiverShingle) {
        const rx = range(0.18, 0.52);
        ch.addFacetedMound(sx, sgy + 0.02, sz, rx, rx * range(0.28, 0.48), rx * range(0.72, 1.05), 7, 3, pick(tones), null, rand() * TAU, 0.8);
      } else {
        const s = range(0.28, 0.88);
        ch.addBox(sx, sgy + s * 0.25, sz, s * range(0.8, 1.3), s * range(0.45, 0.9), s * range(0.7, 1.15), rand() * TAU, range(-0.4, 0.4), range(-0.4, 0.4), pick(tones), range(0.76, 1.04), 0.55);
      }
    }
    trailField.dab(x, z, radius * 0.85, 1, isRiverShingle ? 0.28 : 0.46);
  }

  // --- 6. Calcareous Kankar Ravine Spur (Kosambī Yamunā badlands) ---
  function addKankarRavineSpur(x, z, scale = 1.0) {
    const ch = getChunk("earth");
    const gy = terrainField.getTerrainHeight(x, z);
    const cols = 3 + Math.floor(rand() * 2);
    for (let i = 0; i < cols; i++) {
      const ox = (i - (cols - 1) * 0.5) * 1.35 * scale + range(-0.3, 0.3);
      const oz = range(-0.9, 0.9) * scale;
      const h = range(1.6, 3.8) * scale;
      const r = range(0.75, 1.45) * scale;
      ch.addFacetedMound(
        x + ox,
        gy - 0.15,
        z + oz,
        r,
        h,
        r * range(0.75, 1.15),
        8,
        4,
        pick([0xd6bc96, 0xcab088, 0xdfc8a4]),
        (a, t) => 0.88 + 0.18 * Math.sin(4 * a + i) * (1 - t * 0.4),
        rand() * TAU,
        0.35,
        0.72
      );
    }
    trailField.dab(x, z, 2.8 * scale, 1, 0.62);
    solidColliders.push({ x, z, r: 1.5 * scale });
  }

  // --- 7. Terraced Earthen/Brick Cetiya Mound OR Vajrāsana Stone Seat ---
  function addEarthenCetiyaMound(x, z, radius = 4.5, height = 2.0, style = "cetiya") {
    const ch = getChunk(style === "vajrasana" ? "cliff" : "earth");
    const gy = terrainField.getTerrainHeight(x, z);
    if (style === "vajrasana") {
      // Polished warm sandstone seat beneath Sacred Bodhi Tree (Bodhimaṇḍa)
      ch.addBox(x, gy + 0.24, z, 2.6, 0.52, 1.85, 0.1, 0, 0, 0xd8b482, 1.0, 0.4);
      ch.addBox(x, gy + 0.54, z, 2.25, 0.16, 1.55, 0.1, 0, 0, 0xe4c89a, 1.06, 0.45);
      trailField.dab(x, z, 2.6, 1, 0.55);
      solidColliders.push({ x, z, r: 1.3 });
      return;
    }
    const tiers = 3;
    for (let t = 0; t < tiers; t++) {
      const f = t / tiers;
      const tr = radius * (1.0 - f * 0.28);
      const th = height * 0.46;
      ch.addFacetedMound(x, gy + t * height * 0.30, z, tr, th, tr * 0.96, 14, 3, t % 2 === 0 ? 0xc27b52 : 0xd09266, null, 0, 0.26, 0.65);
    }
    trailField.dab(x, z, radius * 1.15, 1, 0.66);
    solidColliders.push({ x, z, r: radius * 0.72 });
  }

  // --- 8. Stepped Stone / Brick Bathing or Ferry Ghat (terrain-conforming) ---
  function addSteppedStoneGhat(x, z, yaw, width = 8.5, steps = 7, targetY = waterLevel - 0.12) {
    const ch = getChunk("cliff");
    const topY = terrainField.getTerrainHeight(x, z) + 0.08;
    const ca = Math.cos(yaw);
    const sa = Math.sin(yaw);
    const drop = Math.max(0.55, topY - targetY);
    const stepRun = 0.78;
    for (let i = 0; i < steps; i++) {
      const f = i / Math.max(1, steps - 1);
      const dist = f * (steps * stepRun);
      const sx = x + ca * dist;
      const sz = z + sa * dist;
      const groundAt = terrainField.getTerrainHeight(sx, sz);
      const sy = Math.max(groundAt + 0.06, topY - f * drop);
      const stepH = Math.max(0.32, sy - groundAt + 0.18);
      ch.addBox(sx, sy - stepH * 0.5, sz, stepRun + 0.25, stepH, width, yaw, 0, 0, i % 2 === 0 ? 0xe0be98 : 0xd0a882, 0.96 - f * 0.10, 0.35);
    }
    // Low edge curb stones hugging each step rather than protruding beams
    for (const side of [-1, 1]) {
      for (let i = 0; i < steps; i += 2) {
        const f = i / Math.max(1, steps - 1);
        const dist = f * (steps * stepRun);
        const px = x + ca * dist - sa * side * (width * 0.5 + 0.26);
        const pz = z + sa * dist + ca * side * (width * 0.5 + 0.26);
        const gAt = terrainField.getTerrainHeight(px, pz);
        ch.addBox(px, Math.max(gAt + 0.12, topY - f * drop + 0.14), pz, stepRun * 1.9, 0.42, 0.48, yaw, 0, 0, 0xc8a482, 0.98, 0.35);
      }
    }
  }

  // --- 9. Steaming Mineral Tapodā Hot Spring Pool (Rājagaha) ---
  function addHotSpringPool(x, z, radius = 5.4) {
    const rockCh = getChunk("rock");
    const gy = terrainField.getTerrainHeight(x, z);
    // Mineral sinter rim boulders
    for (let i = 0; i < 14; i++) {
      const a = (i / 14) * TAU;
      const r = radius + range(-0.4, 0.6);
      const bx = x + Math.cos(a) * r;
      const bz = z + Math.sin(a) * r;
      rockCh.addFacetedMound(bx, terrainField.getTerrainHeight(bx, bz), bz, range(0.75, 1.35), range(0.45, 0.92), range(0.65, 1.15), 7, 3, pick([0xd9d2be, 0xc2c8be, 0xb2aaa0]), null, rand() * TAU, 0.5);
    }
    // Glowing turquoise mineral water disc
    const poolMat = new THREE.MeshStandardMaterial({
      color: "#3aaea6",
      emissive: "#154646",
      emissiveIntensity: 0.45,
      roughness: 0.16,
      metalness: 0.2,
      transparent: true,
      opacity: 0.90,
    });
    const pool = new THREE.Mesh(new THREE.CircleGeometry(radius * 0.94, 32), poolMat);
    pool.rotation.x = -Math.PI / 2;
    pool.position.set(x, Math.max(gy - 0.18, waterLevel + 0.08), z);
    root.add(pool);

    // Rising gentle steam wisps
    const wispGeo = new THREE.PlaneGeometry(2.6, 2.2);
    const wispMat = new THREE.MeshBasicMaterial({
      color: "#eaf4f0",
      transparent: true,
      opacity: 0.16,
      depthWrite: false,
      side: THREE.DoubleSide,
    });
    for (let w = 0; w < 6; w++) {
      const wm = new THREE.Mesh(wispGeo, wispMat);
      const a = (w / 6) * TAU;
      const baseX = x + Math.cos(a) * (radius * 0.42);
      const baseZ = z + Math.sin(a) * (radius * 0.42);
      wm.position.set(baseX, gy + 0.8 + w * 0.3, baseZ);
      wm.rotation.y = rand() * Math.PI;
      root.add(wm);
      steamWisps.push({ m: wm, baseX, baseZ, baseY: pool.position.y + 0.3, phase: w * 1.15 });
    }
    trailField.dab(x, z, radius * 1.45, 1, 0.52);
  }

  // --- 10. Cyclopean Dry-Stone Retaining Wall (Rājagaha / Gijjhakūṭa path) ---
  function addCyclopeanDryStoneWall(pts, wallH = 1.15) {
    const ch = getChunk("rock");
    for (let i = 0; i < pts.length - 1; i++) {
      const [x0, z0] = pts[i];
      const [x1, z1] = pts[i + 1];
      const segLen = Math.hypot(x1 - x0, z1 - z0);
      const steps = Math.max(1, Math.round(segLen / 1.45));
      const yaw = Math.atan2(-(z1 - z0), x1 - x0);
      for (let s = 0; s < steps; s++) {
        const f = (s + 0.5) / steps;
        const bx = x0 + (x1 - x0) * f;
        const bz = z0 + (z1 - z0) * f;
        const by = terrainField.getTerrainHeight(bx, bz);
        // Bottom coarse polygonal stone course + cap course
        ch.addBox(bx, by + wallH * 0.32, bz, 1.48, wallH * 0.68, 0.82, yaw + range(-0.04, 0.04), 0, range(-0.04, 0.04), pick([0x9f9286, 0x8e8276, 0xb0a396]), 0.90, 0.45);
        ch.addBox(bx, by + wallH * 0.78, bz, 1.38, wallH * 0.38, 0.72, yaw + range(-0.06, 0.06), 0, range(-0.05, 0.05), pick([0xb2a598, 0x9c8e82]), 1.02, 0.48);
      }
    }
  }

  // === Place Recipe Landforms ===
  const arch = recipe.archetypeId;

  // 1. Quartzite crags (Magadha / Rajgir folded ridges)
  const cragCount = gCfg.quartzite_crags || 0;
  for (let i = 0; i < cragCount; i++) {
    const a = (i / Math.max(1, cragCount)) * TAU + range(-0.22, 0.22);
    const dist = i < 6 ? range(28, 48) : range(52, 86);
    const x = Math.cos(a) * dist;
    const z = Math.sin(a) * dist;
    if (isAvoidZone(x, z, 3.0, 0.38)) continue;
    addQuartziteCrag(x, z, range(5.5, 13.5), range(5.2, 10.5), 0.58 + range(-0.22, 0.22));
    if (i % 2 === 0) addScreeAndCobbleField(x + range(-3, 3), z + range(-3, 3), range(3.5, 6.2), 14, false);
  }

  // 2. Vindhyan / Chunar sandstone escarpments
  const ledgeCount = gCfg.sandstone_ledges || 0;
  for (let i = 0; i < ledgeCount; i++) {
    const x = i < 4 ? range(-46, -18) : range(-78, 56);
    const z = i < 4 ? range(10, 42) : range(-64, 68);
    if (isAvoidZone(x, z, 3.5, 0.32)) continue;
    addSandstoneEscarpment(x, z, range(6.5, 11.5), range(2.8, 6.4), range(-0.3, 0.3));
  }

  // 3. Granite-gneiss inselberg domes (Gayāsīsa / Uruvelā northern edge)
  const domeCount = gCfg.granite_domes || 0;
  for (let i = 0; i < domeCount; i++) {
    const isHero = i === 0 && (ov.graniteInselberg || arch === "uruvela_braided_sandbank");
    const x = isHero ? -34 : range(-72, -16);
    const z = isHero ? -20 : range(-58, 54);
    if (!isHero && isAvoidZone(x, z, 4.0, 0.35)) continue;
    addGraniteDomeSlab(x, z, isHero ? 11.5 : range(4.5, 8.8), isHero ? 5.2 : range(1.4, 3.8), range(0, TAU), !isHero && i % 2 === 0);
  }

  // 4. Rock-shelter caves
  const caveCount = gCfg.rock_caves || 0;
  if (caveCount > 0) {
    const caveSpots = [
      [-10, 38, 2.85, 1.08],
      [-48, -22, 0.72, 0.96],
      [26, -34, -0.65, 0.94],
    ];
    for (let i = 0; i < Math.min(caveCount, caveSpots.length); i++) {
      const [cx, cz, yaw, sc] = caveSpots[i];
      if (terrainField.getWaterSignedDistance(cx, cz) > 3.5) {
        addRockCaveGrotto(cx, cz, yaw, sc);
      }
    }
  }

  // 5. Kankar ravine spurs (Kosambī / Middle Gaṅgā / Doab)
  const spurCount = gCfg.kankar_spurs || 0;
  for (let i = 0; i < spurCount; i++) {
    const x = range(-68, 12);
    const z = range(-56, 62);
    if (isAvoidZone(x, z, 2.2, 0.32)) continue;
    addKankarRavineSpur(x, z, range(0.85, 1.45));
  }

  // 6. Scree aprons & river shingle/cobble bars
  const screeCount = gCfg.scree_fields || 0;
  for (let i = 0; i < screeCount; i++) {
    const isShingle = arch === "uruvela_braided_sandbank" || arch === "malla_sal_river_ford" || arch === "terai_sal_foothills";
    if (isShingle) {
      const z = -42 + (i / Math.max(1, screeCount - 1)) * 84;
      const rx = terrainField.getWaterCenterX(z) + (i % 2 === 0 ? -1 : 1) * (terrainField.riverHalfWidth * 0.55);
      addScreeAndCobbleField(rx, z, range(3.5, 6.2), 18, true);
    } else {
      const x = range(-64, 42);
      const z = range(-54, 58);
      if (!isAvoidZone(x, z, 1.8, 0.35)) addScreeAndCobbleField(x, z, range(3.0, 5.4), 12, false);
    }
  }

  // 7. Landmark cultural landforms (Bodhimaṇḍa Vajrāsana, Lumbinī / Kusinārā / Verañjā / Cāpāla)
  if (ov.vajrasanaSeat) {
    addEarthenCetiyaMound(-20, -8, 2.4, 0.6, "vajrasana");
  }
  if (ov.cremationMound || arch === "gangetic_diara_confluence" || arch === "western_doab_arid_scrub" || arch === "malla_sal_river_ford") {
    const mx = arch === "western_doab_arid_scrub" ? -42 : arch === "gangetic_diara_confluence" ? -12 : -40;
    const mz = arch === "western_doab_arid_scrub" ? 18 : arch === "gangetic_diara_confluence" ? 30 : 24;
    if (terrainField.getWaterSignedDistance(mx, mz) > 4.0) {
      addEarthenCetiyaMound(mx, mz, arch === "western_doab_arid_scrub" ? 6.8 : 4.8, arch === "western_doab_arid_scrub" ? 2.6 : 2.1, "cetiya");
    }
  }

  // 8. Stepped bathing & ferry ghats
  if (gCfg.stepped_ghat > 0) {
    if (terrainField.tank && recipe.water.tankStyle !== "natural_lotus" && recipe.water.tankStyle !== "hot_spring") {
      const tk = terrainField.tank;
      addSteppedStoneGhat(tk.x + tk.rx + 1.2, tk.z, Math.PI, 7.6, 6, waterLevel - 0.16);
    }
    if (arch === "gangetic_diara_confluence" || arch === "middle_ganga_kankar_bluff") {
      const gz = arch === "gangetic_diara_confluence" ? 18 : 6;
      const edgeX = terrainField.getWaterCenterX(gz) - terrainField.riverHalfWidth - 3.6;
      addSteppedStoneGhat(edgeX, gz, 0, 8.2, 6, waterLevel - 0.14);
    }
  }

  // 9. Hot spring (Rājagaha Tapodā)
  if (gCfg.hot_spring > 0) {
    addHotSpringPool(-42, 14, 5.2);
  }

  // 10. Cyclopean dry-stone retaining walls along Gijjhakūṭa path
  if (gCfg.cyclopean_walls > 0) {
    addCyclopeanDryStoneWall([[-28, -22], [-18, -14], [-8, -6], [4, 2]], 1.12);
    addCyclopeanDryStoneWall([[-16, 26], [-8, 32], [2, 30]], 1.02);
  }

  // Build chunk meshes
  for (const ch of chunks.values()) {
    if (ch.count === 0) continue;
    const geo = ch.buildGeometry();
    const mat =
      ch.kind === "cliff"
        ? cliffMat
        : ch.kind === "pebble"
          ? pebbleMat
          : ch.kind === "earth"
            ? earthMat
            : ch.kind === "dark"
              ? new THREE.MeshStandardMaterial({ color: "#2d2622", roughness: 0.96, vertexColors: true })
              : rockMat;
    const mesh = new THREE.Mesh(geo, mat);
    mesh.receiveShadow = true;
    mesh.castShadow = ch.kind !== "pebble";
    root.add(mesh);
  }

  function updateGeology(elapsed) {
    for (const w of steamWisps) {
      const t = (elapsed * 0.24 + w.phase) % 1.0;
      w.m.position.y = w.baseY + t * 3.8;
      w.m.position.x = w.baseX + Math.sin(elapsed * 0.55 + w.phase) * 0.65;
      w.m.position.z = w.baseZ + Math.cos(elapsed * 0.42 + w.phase) * 0.45;
      w.m.scale.setScalar(0.75 + t * 0.95);
    }
  }

  return { updateGeology };
}
