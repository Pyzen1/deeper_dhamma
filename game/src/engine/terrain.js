/**
 * Expanded 760x760 continuous Ancient India terrain engine for Pāṭipada.
 * Real Poly Haven CC0 512x512 albedo + tangent-space normal maps,
 * 768x768 TrailField (paths + baked AO + biome moss mask),
 * 5 human-scale hero tree species, 3 multi-part distant instanced archetypes,
 * living Ancient India fauna, and shoal-to-deep Aciravatī river + Jetavana Lotus Tank.
 */
import * as THREE from "three";
import { buildBotanicalWorld, buildDistantArchetypeGeometries } from "./flora_builder.js";
import { buildFaunaWorld } from "./fauna_builder.js";

export const TERRAIN_SIZE = 760;
export const TERRAIN_SEGMENTS = 240;
export const FIELD_SIZE = 380;
export const FIELD_HALF = FIELD_SIZE * 0.5;
export const FIELD_RES = 768;
export const WATER_LEVEL = -0.38;

export const POND_CENTER = { x: -58, z: -6, rx: 10.5, rz: 8.2 };

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function smoothstep(e0, e1, x) {
  const t = Math.max(0, Math.min(1, (x - e0) / (e1 - e0 || 1e-6)));
  return t * t * (3 - 2 * t);
}

function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function hash2(ix, iz) {
  const n = Math.sin(ix * 127.1 + iz * 311.7) * 43758.5453123;
  return n - Math.floor(n);
}

function noise2(x, z) {
  const ix = Math.floor(x);
  const iz = Math.floor(z);
  const fx = x - ix;
  const fz = z - iz;
  const ux = fx * fx * (3 - 2 * fx);
  const uz = fz * fz * (3 - 2 * fz);
  return lerp(
    lerp(hash2(ix, iz), hash2(ix + 1, iz), ux),
    lerp(hash2(ix, iz + 1), hash2(ix + 1, iz + 1), ux),
    uz
  );
}

function fbm(x, z, octaves = 4) {
  let sum = 0;
  let amp = 0.5;
  let freq = 1;
  let norm = 0;
  for (let i = 0; i < octaves; i++) {
    sum += noise2(x * freq, z * freq) * amp;
    norm += amp;
    amp *= 0.5;
    freq *= 2.03;
  }
  return sum / norm;
}

export function getRiverCenterX(z) {
  return 72.0 - 0.08 * z + Math.sin(z * 0.017 + 0.4) * 9.5 + Math.sin(z * 0.008 - 0.25) * 11.5;
}

export function getRiverHalfWidth(z) {
  return 13.5 + Math.sin(z * 0.03 + 1.0) * 1.6;
}

export function getRiverSignedDistance(x, z) {
  return Math.abs(x - getRiverCenterX(z)) - getRiverHalfWidth(z);
}

export function getPondSignedDistance(x, z) {
  const dx = (x - POND_CENTER.x) / POND_CENTER.rx;
  const dz = (z - POND_CENTER.z) / POND_CENTER.rz;
  const angle = Math.atan2(dz, dx);
  const wobble = 1.0 + Math.sin(angle * 3.0 + 0.8) * 0.08 + Math.cos(angle * 2.0 - 0.4) * 0.06;
  return (Math.hypot(dx, dz) - wobble) * ((POND_CENTER.rx + POND_CENTER.rz) * 0.5);
}

export function getZoneAt(x, z) {
  if (x < -30 && z < 16) return { id: "jetavana", label: "Jetavana Grove & Lotus Tank" };
  if (z >= 18 && x < 28) return { id: "andhavana", label: "Andhavana Deep Sāla Forest" };
  if (x >= 28 && z >= -18) return { id: "riverbank", label: "Aciravatī River & Banyan Ghat" };
  return { id: "savatthi", label: "Sāvatthī Crossroad & Plain" };
}

export function getTerrainHeight(x, z) {
  const rolling = (fbm(x * 0.015 + 9.2, z * 0.015 + 4.1, 4) - 0.5) * 2.1;
  const micro = (fbm(x * 0.085, z * 0.085, 2) - 0.5) * 0.24;
  let h = 0.28 + rolling + micro;

  // Gently leveled Uttarāpatha road corridor across Sāvatthī plain
  const laneMask = (1 - smoothstep(8, 22, Math.abs(z + 24))) * (1 - smoothstep(48, 72, Math.abs(x + 2)));
  h = lerp(h, 0.26 + micro * 0.45, laneMask * 0.72);

  // Subtle earthen rise beneath Andhavana deep forest
  const forestDist = Math.hypot((x + 36) * 0.85, (z - 46) * 0.9);
  const forestW = 1 - smoothstep(24, 56, forestDist);
  h += forestW * (0.65 + (fbm(x * 0.036 - 2.0, z * 0.036 + 7.5, 3) - 0.35) * 1.6);

  // Quiet clearing floor at (-34, 44)
  const gladeFlat = 1 - smoothstep(7, 16, Math.hypot(x + 34, z - 44));
  h = lerp(h, 0.78 + micro * 0.25, gladeFlat * 0.7);

  // Broad outer basin hills framing the horizon seamlessly
  const radial = Math.hypot(x + 8, z - 2);
  const outerW = smoothstep(95, 255, radial);
  h += outerW * (2.4 + fbm(x * 0.0085 + 3.2, z * 0.0085 - 8.4, 4) * 11.5);

  // Northern foothills (echoing Terai / Himalayan horizon backdrop)
  const northHills = smoothstep(-130, -330, z);
  const ridge = Math.pow(fbm(x * 0.0075 + 21.0, z * 0.009, 4), 1.25);
  h += northHills * (6.5 + ridge * 34.0);

  // Aciravatī river carving
  const rsd = getRiverSignedDistance(x, z);
  if (rsd < 12.5) {
    const drop = 1 - smoothstep(-5.5, 12.0, rsd);
    const bed = WATER_LEVEL - 1.65 + (fbm(x * 0.045, z * 0.045, 2) - 0.5) * 0.28;
    h = lerp(h, bed, drop);
  }

  // Jetavana Lotus Tank carving
  const psd = getPondSignedDistance(x, z);
  if (psd < 6.5) {
    const drop = 1 - smoothstep(-3.2, 6.2, psd);
    const bed = WATER_LEVEL - 1.15 + (fbm(x * 0.11, z * 0.11, 2) - 0.5) * 0.12;
    h = lerp(h, bed, drop);
  }

  return h;
}

function createNoiseForestTexture(rand) {
  const size = 256;
  const pixels = new Uint8Array(size * size * 4);
  const smooth = (t) => t * t * (3 - 2 * t);
  for (let ch = 0; ch < 4; ch++) {
    const n = 8 << ch;
    const grid = Float32Array.from({ length: n * n }, () => rand());
    for (let y = 0; y < size; y++) {
      const fy = (y * n) / size;
      const iy = Math.floor(fy);
      const wy = smooth(fy - iy);
      const r0 = iy * n;
      const r1 = ((iy + 1) % n) * n;
      for (let x = 0; x < size; x++) {
        const fx = (x * n) / size;
        const ix = Math.floor(fx);
        const wx = smooth(fx - ix);
        const c1 = (ix + 1) % n;
        const v0 = grid[r0 + ix] * (1 - wx) + grid[r0 + c1] * wx;
        const v1 = grid[r1 + ix] * (1 - wx) + grid[r1 + c1] * wx;
        pixels[(y * size + x) * 4 + ch] = Math.round(255 * (v0 * (1 - wy) + v1 * wy));
      }
    }
  }
  const tex = new THREE.DataTexture(pixels, size, size, THREE.RGBAFormat);
  tex.magFilter = THREE.LinearFilter;
  tex.minFilter = THREE.LinearFilter;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.needsUpdate = true;
  return tex;
}

class TrailField {
  constructor() {
    this.pixels = new Uint8Array(FIELD_RES * FIELD_RES * 4);
    this._paintPathsAndBiomes();
  }

  _paintPathsAndBiomes() {
    const paths = [
      // Wide Uttarāpatha ochre road across Sāvatthī plain
      { r: 4.4, pts: [[-98, -26], [-70, -24], [-38, -23], [-6, -24], [24, -22], [44, -12], [48, 8], [46, 18]] },
      // Pilgrim path from Sāvatthī crossroad to Jetavana Lotus Tank
      { r: 3.1, pts: [[-36, -23], [-44, -16], [-50, -6], [-48, 8], [-44, 24], [-34, 44]] },
      // Riverbank trail connecting Grand Banyan Ghat to Andhavana glade
      { r: 3.0, pts: [[46, 18], [34, 24], [14, 30], [-10, 38], [-34, 44]] },
      // Northern road leading off into Terai foothills haze
      { r: 3.6, pts: [[-6, -24], [-4, -56], [-10, -96], [-18, -148]] },
    ];
    for (const p of paths) {
      const curve = new THREE.CatmullRomCurve3(p.pts.map(([x, z]) => new THREE.Vector3(x, 0, z)));
      const samples = Math.ceil(curve.getLength() * 4);
      for (let i = 0; i <= samples; i++) {
        const pt = curve.getPoint(i / samples);
        const w = p.r * (1 + 0.12 * Math.sin(i * 0.08) + 0.08 * Math.cos(i * 0.035));
        this.dab(pt.x, pt.z, w, 0, 1.0);
      }
    }
    this.dab(-6, -24, 9.5, 0, 0.88);
    this.dab(-52, -16, 7.5, 0, 0.84);
    this.dab(46, 18, 7.2, 0, 0.82);
    this.dab(-34, 44, 8.2, 0, 0.72);

    for (let py = 0; py < FIELD_RES; py++) {
      const z = (py / FIELD_RES) * FIELD_SIZE - FIELD_HALF;
      for (let px = 0; px < FIELD_RES; px++) {
        const x = (px / FIELD_RES) * FIELD_SIZE - FIELD_HALF;
        const idx = 4 * (py * FIELD_RES + px);
        const forestDist = Math.hypot((x + 36) * 0.85, (z - 46) * 0.9);
        const pondProx = 1 - smoothstep(1.5, 16.0, getPondSignedDistance(x, z));
        const riverProx = 1 - smoothstep(2.0, 18.0, getRiverSignedDistance(x, z));
        const southBias = smoothstep(12, 42, z) * smoothstep(28, -12, x);
        const jetGrove = 1 - smoothstep(16, 38, Math.hypot(x + 58, z + 6));
        const mossMask = Math.max(
          (1 - smoothstep(24, 56, forestDist)) * 0.95,
          southBias * 0.88,
          pondProx * 0.84,
          riverProx * 0.65,
          jetGrove * 0.78
        );
        this.pixels[idx + 2] = Math.round(Math.min(1, mossMask) * 255);
      }
    }
    this.dab(POND_CENTER.x, POND_CENTER.z, 12.2, 1, 0.58);
  }

  dab(wx, wz, radius, ch, strength) {
    const scale = FIELD_RES / FIELD_SIZE;
    const cx = (wx + FIELD_HALF) * scale;
    const cz = (wz + FIELD_HALF) * scale;
    const rPx = radius * scale;
    const invR2 = 1 / (rPx * rPx);
    const valMax = 255 * strength;
    const minX = Math.max(0, Math.floor(cx - rPx));
    const maxX = Math.min(FIELD_RES - 1, Math.ceil(cx + rPx));
    const minZ = Math.max(0, Math.floor(cz - rPx));
    const maxZ = Math.min(FIELD_RES - 1, Math.ceil(cz + rPx));
    for (let pz = minZ; pz <= maxZ; pz++) {
      const dz2 = (pz - cz) * (pz - cz);
      for (let px = minX; px <= maxX; px++) {
        const d2 = ((px - cx) * (px - cx) + dz2) * invR2;
        if (d2 >= 1) continue;
        const fall = 1 - d2;
        const v = Math.min(255, Math.round(valMax * fall * fall));
        const idx = 4 * (pz * FIELD_RES + px) + ch;
        if (v > this.pixels[idx]) this.pixels[idx] = v;
      }
    }
  }

  get(wx, wz, ch = 0) {
    const px = Math.round(((wx + FIELD_HALF) * FIELD_RES) / FIELD_SIZE);
    const pz = Math.round(((wz + FIELD_HALF) * FIELD_RES) / FIELD_SIZE);
    if (px < 0 || px >= FIELD_RES || pz < 0 || pz >= FIELD_RES) return 0;
    return this.pixels[4 * (pz * FIELD_RES + px) + ch] / 255;
  }

  createTexture() {
    const tex = new THREE.DataTexture(this.pixels, FIELD_RES, FIELD_RES, THREE.RGBAFormat);
    tex.magFilter = THREE.LinearFilter;
    tex.minFilter = THREE.LinearFilter;
    tex.wrapS = THREE.ClampToEdgeWrapping;
    tex.wrapT = THREE.ClampToEdgeWrapping;
    tex.needsUpdate = true;
    return tex;
  }
}

const SUNLIGHT_GLSL = `
  varying vec3 vWorldPos;
  uniform float tForest;
  uniform float uDappleContrast;
  uniform sampler2D noiseForest;
  vec3 woodlandSunlight(vec3 p) {
    vec2 uv = (p.xz - p.y * vec2(0.696, 0.478)) * 0.015;
    vec2 sway = 0.0022 * vec2(sin(tForest * 0.42 + 6.0 * uv.y), cos(tForest * 0.30 - 4.0 * uv.x));
    vec4 n = texture2D(noiseForest, uv + sway);
    float beam = smoothstep(0.32, 0.66, dot(n, vec4(0.47, 0.27, 0.15, 0.11)));
    float fleck = smoothstep(0.54, 0.76, dot(texture2D(noiseForest, uv * 2.5 - sway), vec4(0.26, 0.26, 0.27, 0.21)));
    vec3 shadeTint = mix(vec3(1.0), vec3(0.40, 0.52, 0.62), uDappleContrast);
    vec3 sunTint = mix(vec3(1.0), vec3(1.26, 1.16, 0.98), uDappleContrast);
    return mix(shadeTint, sunTint, beam) + fleck * (0.34 * uDappleContrast) * vec3(1.0, 0.80, 0.42);
  }
`;

const COTANGENT_FRAME_GLSL = `
  mat3 buildTbn(vec3 N, vec3 p, vec2 uv) {
    vec3 dp1 = dFdx(p);
    vec3 dp2 = dFdy(p);
    vec2 duv1 = dFdx(uv);
    vec2 duv2 = dFdy(uv);
    vec3 dp2perp = cross(dp2, N);
    vec3 dp1perp = cross(N, dp1);
    vec3 T = dp2perp * duv1.x + dp1perp * duv2.x;
    vec3 B = dp2perp * duv1.y + dp1perp * duv2.y;
    float invmax = inversesqrt(max(dot(T, T), dot(B, B)) + 1e-8);
    return mat3(T * invmax, B * invmax, N);
  }
`;

function loadPbrTex(loader, url, fallbackHex, isNormal = false) {
  const c = document.createElement("canvas");
  c.width = c.height = 1;
  const ctx = c.getContext("2d");
  ctx.fillStyle = isNormal ? "#8080ff" : fallbackHex;
  ctx.fillRect(0, 0, 1, 1);
  const tex = loader.load(url, (loaded) => {
    loaded.dispose();
    loaded.needsUpdate = true;
  });
  tex.image = c;
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.anisotropy = 4;
  tex.colorSpace = isNormal ? THREE.NoColorSpace : THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

export function buildWorldTerrain(scene) {
  const rand = mulberry32(20261231);
  const root = new THREE.Group();
  root.name = "ancient_india_terrain";
  scene.add(root);

  const loader = new THREE.TextureLoader();
  const ochreMap = loadPbrTex(loader, "./assets/textures/ochre_earth.webp", "#6a5a44", false);
  const ochreNorm = loadPbrTex(loader, "./assets/textures/ochre_earth_n.webp", "#8080ff", true);
  const duffMap = loadPbrTex(loader, "./assets/textures/meadow_duff.webp", "#8e703a", false);
  const duffNorm = loadPbrTex(loader, "./assets/textures/meadow_duff_n.webp", "#8080ff", true);
  const barkMap = loadPbrTex(loader, "./assets/textures/bark_sal.webp", "#5f5640", false);
  const barkNorm = loadPbrTex(loader, "./assets/textures/bark_sal_n.webp", "#8080ff", true);
  const rockMap = loadPbrTex(loader, "./assets/textures/mossy_rock.webp", "#6c6b57", false);
  const rockNorm = loadPbrTex(loader, "./assets/textures/mossy_rock_n.webp", "#8080ff", true);

  const noiseTex = createNoiseForestTexture(rand);
  const trailField = new TrailField();
  const solidColliders = [];

  // --- Curated Hero Trees across all 4 expanded zones (5 Authentic Indian Species) ---
  const heroTrees = [
    // Jetavana Grove & Lotus Tank (West)
    { x: -72, z: -22, h: 12.2, species: "banyan" },
    { x: -74, z: -4,  h: 13.0, species: "sala" },
    { x: -66, z: 11,  h: 9.2,  species: "mango" },
    { x: -51, z: -24, h: 8.8,  species: "mango" },
    { x: -42, z: -12, h: 9.5,  species: "bamboo" },
    { x: -70, z: -13, h: 10.2, species: "bamboo" },
    { x: -46, z: 4,   h: 12.4, species: "banyan" },
    { x: -58, z: -26, h: 11.8, species: "palmyra" },
    { x: -78, z: -28, h: 12.6, species: "palmyra" },
    { x: -41, z: -30, h: 9.6,  species: "mango" },
    { x: -62, z: 16,  h: 12.8, species: "sala" },

    // Sāvatthī Crossroad & Northern Alluvial Plain (Center / North)
    { x: -24, z: -34, h: 9.4,  species: "mango" },
    { x: 6,   z: -34, h: 12.2, species: "banyan" },
    { x: 24,  z: -36, h: 11.5, species: "palmyra" },
    { x: 32,  z: -32, h: 12.8, species: "palmyra" },
    { x: -12, z: -46, h: 12.2, species: "palmyra" },
    { x: 14,  z: -52, h: 9.0,  species: "mango" },
    { x: -22, z: -12, h: 9.2,  species: "mango" },
    { x: 12,  z: -12, h: 10.0, species: "bamboo" },
    { x: 34,  z: -20, h: 12.4, species: "palmyra" },
    { x: -30, z: -56, h: 13.4, species: "sala" },
    { x: 4,   z: -62, h: 12.8, species: "palmyra" },
    { x: 28,  z: -56, h: 13.2, species: "sala" },

    // Aciravatī River Valley & Grand Banyan Ghat (East)
    { x: 46,  z: 18,  h: 13.8, species: "banyan", grand: true },
    { x: 38,  z: 4,   h: 9.6,  species: "mango" },
    { x: 40,  z: 34,  h: 10.2, species: "bamboo" },
    { x: 48,  z: 42,  h: 12.5, species: "palmyra" },
    { x: 34,  z: -6,  h: 12.0, species: "palmyra" },
    { x: 44,  z: -28, h: 9.8,  species: "bamboo" },
    { x: 32,  z: 52,  h: 13.0, species: "sala" },
    { x: 42,  z: 62,  h: 12.2, species: "palmyra" },

    // Andhavana Deep Sāla Forest (South / SW — dense cathedral framing (-34, 44) glade)
    { x: -16, z: 22,  h: 13.8, species: "sala" },
    { x: -28, z: 24,  h: 14.5, species: "sala" },
    { x: -46, z: 28,  h: 14.2, species: "sala" },
    { x: -62, z: 32,  h: 14.8, species: "sala" },
    { x: -74, z: 42,  h: 13.6, species: "sala" },
    { x: -66, z: 58,  h: 14.6, species: "sala" },
    { x: -48, z: 62,  h: 14.2, species: "sala" },
    { x: -30, z: 64,  h: 14.8, species: "sala" },
    { x: -12, z: 58,  h: 14.0, species: "sala" },
    { x: 6,   z: 50,  h: 13.5, species: "sala" },
    { x: 18,  z: 44,  h: 12.8, species: "banyan" },
    { x: -2,  z: 34,  h: 13.2, species: "sala" },
    { x: -52, z: 44,  h: 14.5, species: "sala" },
    { x: -18, z: 48,  h: 10.2, species: "bamboo" },
    { x: -58, z: 48,  h: 9.8,  species: "bamboo" },
    { x: -40, z: 28,  h: 12.6, species: "banyan" },
    { x: -78, z: 66,  h: 14.0, species: "sala" },
  ];

  // Expand Hero Trees out across the walkable basin boundary buffer (X ∈ [-102, +84], Z ∈ [-84, +88])
  // so players walking right up to the basin edge ALWAYS see full Hero-grade bark, roots & collars!
  let bufTries = 0;
  let bufAdded = 0;
  while (bufAdded < 34 && bufTries < 900) {
    bufTries++;
    const x = -102 + rand() * 186;
    const z = -84 + rand() * 172;
    // Only populate the outer ring framing the walkable edge
    if (x > -80 && x < 50 && z > -62 && z < 66) continue;
    if (getRiverSignedDistance(x, z) < 4.5 || getPondSignedDistance(x, z) < 6.0) continue;
    if (trailField.get(x, z, 0) > 0.22) continue;
    let tooClose = false;
    for (const h of heroTrees) {
      if (Math.hypot(x - h.x, z - h.z) < 10.5) {
        tooClose = true;
        break;
      }
    }
    if (tooClose) continue;
    const r = rand();
    let species = "sala";
    if (z > 14 && x < 30) species = r < 0.65 ? "sala" : r < 0.85 ? "banyan" : "bamboo";
    else if (x > getRiverCenterX(z) + 4) species = r < 0.36 ? "palmyra" : r < 0.72 ? "banyan" : "sala";
    else species = r < 0.30 ? "palmyra" : r < 0.56 ? "mango" : r < 0.78 ? "sala" : "banyan";
    const h =
      species === "sala"
        ? 11.8 + rand() * 2.8
        : species === "banyan"
          ? 10.8 + rand() * 2.4
          : species === "mango"
            ? 8.2 + rand() * 1.6
            : species === "bamboo"
              ? 8.5 + rand() * 2.0
              : 10.8 + rand() * 2.2;
    heroTrees.push({ x, z, h, species });
    bufAdded++;
  }
  for (const t of heroTrees) {
    solidColliders.push({ x: t.x, z: t.z, r: t.species === "banyan" ? 2.1 : t.species === "bamboo" ? 1.5 : 1.05 });
  }

  // ~18 Mossy fallen sāla logs across Andhavana, Jetavana & riverbank
  const fallenLogs = [
    { x: -24, z: 36, yaw: 0.55, len: 4.4, r: 0.42 },
    { x: -44, z: 52, yaw: -0.4, len: 5.0, r: 0.46 },
    { x: -38, z: 34, yaw: 1.1, len: 3.8, r: 0.36 },
    { x: -54, z: 36, yaw: 0.25, len: 4.2, r: 0.40 },
    { x: -16, z: 38, yaw: -0.8, len: 3.6, r: 0.34 },
    { x: -64, z: 48, yaw: 0.9, len: 4.8, r: 0.44 },
    { x: -26, z: 56, yaw: 0.15, len: 4.5, r: 0.42 },
    { x: -4,  z: 46, yaw: -0.55, len: 4.0, r: 0.38 },
    { x: 10,  z: 38, yaw: 1.35, len: 3.4, r: 0.34 },
    { x: -66, z: -18, yaw: 0.72, len: 3.8, r: 0.36 },
    { x: -48, z: 12, yaw: -0.35, len: 3.2, r: 0.32 },
    { x: -72, z: 4, yaw: 1.2, len: 4.0, r: 0.38 },
    { x: 32,  z: 22, yaw: 0.42, len: 3.6, r: 0.35 },
    { x: 36,  z: 42, yaw: -0.9, len: 3.8, r: 0.36 },
    { x: -18, z: -42, yaw: 0.3, len: 3.4, r: 0.34 },
    { x: 20,  z: -42, yaw: -0.6, len: 3.2, r: 0.32 },
    { x: -8,  z: 66, yaw: 0.8, len: 4.6, r: 0.42 },
    { x: -42, z: 68, yaw: -0.2, len: 4.2, r: 0.40 },
  ];

  // Fluted Vammika termite mounds (MN 23) nestled in Andhavana forest shadows
  const vammikaMounds = [
    { x: -26, z: 46, scale: 1.15 },
    { x: -42, z: 42, scale: 0.95 },
    { x: -50, z: 54, scale: 1.22 },
    { x: -20, z: 32, scale: 0.88 },
    { x: -34, z: 58, scale: 1.05 },
    { x: -10, z: 44, scale: 0.92 },
    { x: -60, z: 38, scale: 1.1 },
    { x: -70, z: 24, scale: 0.96 },
  ];

  // ~28 Weathered Sandstone Boulder Clusters
  const boulders = [
    { x: -46, z: -4, sc: 1.25 }, { x: -68, z: -8, sc: 1.5 }, { x: -58, z: 6, sc: 1.15 },
    { x: -50, z: -18, sc: 1.05 }, { x: -76, z: -16, sc: 1.35 }, { x: -40, z: 10, sc: 1.15 },
    { x: -24, z: -20, sc: 1.0 }, { x: -12, z: -34, sc: 1.2 }, { x: 8, z: -28, sc: 1.1 },
    { x: 22, z: -24, sc: 1.25 }, { x: 18, z: -46, sc: 1.4 }, { x: -26, z: -48, sc: 1.3 },
    { x: 38, z: 12, sc: 1.2 }, { x: 52, z: 10, sc: 1.15 }, { x: 52, z: 24, sc: 1.25 },
    { x: 46, z: 34, sc: 1.35 }, { x: 36, z: 48, sc: 1.1 }, { x: 38, z: -14, sc: 1.2 },
    { x: -28, z: 40, sc: 1.25 }, { x: -40, z: 48, sc: 1.45 }, { x: -22, z: 52, sc: 1.15 },
    { x: -56, z: 50, sc: 1.3 }, { x: -66, z: 38, sc: 1.4 }, { x: -12, z: 36, sc: 1.1 },
    { x: 2, z: 32, sc: 1.2 }, { x: 14, z: 46, sc: 1.15 }, { x: -36, z: 62, sc: 1.35 },
    { x: -72, z: 54, sc: 1.25 },
  ];
  for (const b of boulders) solidColliders.push({ x: b.x, z: b.z, r: b.sc * 0.9 + 0.35 });

  let trailTexRef = { value: null };
  const sharedUniforms = {
    tForest: { value: 0 },
    uDappleContrast: { value: 0.92 },
    noiseForest: { value: noiseTex },
  };

  function applyWoodlandShader(mat, kind) {
    mat.customProgramCacheKey = () => `patipada-v3-${kind}`;
    mat.onBeforeCompile = (shader) => {
      Object.assign(shader.uniforms, sharedUniforms);
      if (kind === "floor") {
        shader.uniforms.trailMap = trailTexRef;
        shader.uniforms.duffMap = { value: duffMap };
        shader.uniforms.duffNormal = { value: duffNorm };
      } else if (kind === "water") {
        shader.uniforms.deepCol = { value: new THREE.Color("#113e42") };
        shader.uniforms.shoalCol = { value: new THREE.Color("#79bdb5") };
      }

      let vPre = `varying vec3 vWorldPos;\nuniform float tForest;\n`;
      if (kind === "flora") vPre += `attribute float bend;\nvarying vec2 vVeinUv;\n`;
      if (kind === "water") vPre += `varying vec2 vPondUv;\n`;

      shader.vertexShader = vPre + shader.vertexShader.replace(
        "#include <begin_vertex>",
        `
        #include <begin_vertex>
        ${
          kind === "flora" || kind === "canopy"
            ? `
            float swayWeight = ${kind === "flora" ? "bend" : "0.24"};
            #ifdef USE_INSTANCING
              vec3 wpBase = (modelMatrix * instanceMatrix * vec4(transformed, 1.0)).xyz;
            #else
              vec3 wpBase = (modelMatrix * vec4(transformed, 1.0)).xyz;
            #endif
            float wPhase = tForest * 1.55 + wpBase.x * 0.42 + wpBase.z * 0.28;
            transformed.x += swayWeight * (0.052 * sin(wPhase) + 0.024 * cos(wPhase * 1.83));
            transformed.z += swayWeight * 0.030 * sin(wPhase * 0.67);
          `
            : ""
        }
        vWorldPos = (modelMatrix * vec4(transformed, 1.0)).xyz;
        `
      );
      if (kind === "flora") {
        shader.vertexShader = shader.vertexShader.replace("#include <uv_vertex>", "#include <uv_vertex>\nvVeinUv = uv;");
      }
      if (kind === "water") {
        shader.vertexShader = shader.vertexShader.replace("#include <uv_vertex>", "#include <uv_vertex>\nvPondUv = uv;");
      }

      let fPre = SUNLIGHT_GLSL;
      if (kind === "floor") {
        fPre += COTANGENT_FRAME_GLSL + `\nuniform sampler2D trailMap, duffMap, duffNormal;\n`;
      } else if (kind === "water") {
        fPre += `\nvarying vec2 vPondUv;\nuniform vec3 deepCol, shoalCol;\n`;
      } else if (kind === "flora") {
        fPre += `\nvarying vec2 vVeinUv;\n`;
      }
      shader.fragmentShader = fPre + shader.fragmentShader;

      if (kind === "floor") {
        shader.fragmentShader = shader.fragmentShader.replace(
          "#include <map_fragment>",
          `
          vec2 gXZ = vWorldPos.xz;
          vec4 nBroad = texture2D(noiseForest, gXZ * 0.024);
          vec4 nFine = texture2D(noiseForest, gXZ * 0.145);
          vec2 trailUV = (gXZ + vec2(${FIELD_HALF.toFixed(1)}) + (nBroad.gb - 0.5) * 1.15 + (nFine.rg - 0.5) * 0.35) / ${FIELD_SIZE.toFixed(1)};
          float inField = step(0.005, trailUV.x) * step(trailUV.x, 0.995) * step(0.005, trailUV.y) * step(trailUV.y, 0.995);
          vec3 fieldVal = texture2D(trailMap, clamp(trailUV, 0.0, 1.0)).rgb * inField;
          float pathMask = fieldVal.r;
          float aoDab = fieldVal.g;
          float forestMask = fieldVal.b;

          vec2 earthUV = vec2(gXZ.x, -gXZ.y) * 0.068 + (nBroad.rb - 0.5) * 0.028;
          vec2 mossUV = vec2(gXZ.x, -gXZ.y) * 0.078 + (nBroad.gb - 0.5) * 0.020;

          vec3 dirtSample = texture2D(map, earthUV).rgb;
          vec3 duffSample = texture2D(duffMap, mossUV).rgb;
          float duffLuma = dot(duffSample, vec3(0.29, 0.57, 0.14));

          vec3 sunlitTurf = vec3(0.56, 0.84, 0.24);
          vec3 deepTurf = vec3(0.32, 0.56, 0.22);
          vec3 turfTint = mix(sunlitTurf, deepTurf, forestMask);
          vec3 duff = mix(duffSample, vec3(duffLuma), 0.70) * turfTint * (0.76 + 0.68 * nBroad.g + 0.28 * nFine.r);
          duff *= mix(vec3(1.10, 0.92, 0.72), vec3(0.68, 1.02, 1.18), nBroad.r);

          vec3 earth = vec3(1.42, 1.12, 0.78) * dirtSample * (0.78 + 0.42 * nBroad.r + 0.24 * pathMask + 0.14 * nFine.g);

          float spread = dot(nBroad, vec4(0.44, 0.30, 0.15, 0.11)) + 0.13 * (nFine.r - 0.5);
          float erosion = pathMask * 0.86 + 0.48 * (0.46 - spread) + 0.16 * (nFine.g - 0.5) + 0.30 * (0.31 - duffLuma) - forestMask * 0.28;
          float mossCover = 1.0 - smoothstep(0.0, 0.44, erosion);
          mossCover *= smoothstep(0.10, 0.40, spread + 0.42 * aoDab);

          float outerPlain = smoothstep(95.0, 230.0, length(gXZ + vec2(8.0, -2.0)));
          vec3 soil = mix(earth, duff, mossCover);
          vec3 farField = mix(earth * 0.96, duff * vec3(1.08, 1.04, 0.86), smoothstep(0.38, 0.68, nBroad.g));
          soil = mix(soil, farField, outerPlain * 0.55);

          float shoreBand = 1.0 - smoothstep(-0.35, 0.55, vWorldPos.y - (${WATER_LEVEL.toFixed(2)}));
          vec3 sand = vec3(0.84, 0.70, 0.50) * (0.88 + 0.24 * nFine.r);
          soil = mix(soil, sand, shoreBand * 0.68);
          float deepBed = 1.0 - smoothstep(${(WATER_LEVEL - 1.35).toFixed(2)}, ${(WATER_LEVEL - 0.05).toFixed(2)}, vWorldPos.y);
          soil = mix(soil, vec3(0.20, 0.24, 0.19), deepBed * 0.88);

          soil *= (1.0 - 0.64 * aoDab);
          diffuseColor.rgb = soil;
          `
        );
        shader.fragmentShader = shader.fragmentShader.replace(
          "#include <normal_fragment_maps>",
          `
          vec3 nEarth = texture2D(normalMap, earthUV).xyz * 2.0 - 1.0;
          vec3 nMoss = texture2D(duffNormal, mossUV).xyz * 2.0 - 1.0;
          vec3 mapN = mix(nEarth, nMoss, mossCover);
          mapN.xy *= 0.95;
          mat3 splatTbn = buildTbn(normalize(normal), -vViewPosition, earthUV);
          normal = normalize(splatTbn * mapN);
          `
        );
      }

      if (kind === "water") {
        shader.fragmentShader = shader.fragmentShader.replace(
          "#include <map_fragment>",
          `
          vec2 wUV = vWorldPos.xz;
          float nA = texture2D(noiseForest, wUV * 0.065 + vec2(tForest * 0.025, -tForest * 0.04)).r;
          float nB = texture2D(noiseForest, wUV * 0.14 + vec2(-tForest * 0.018, tForest * 0.032)).g;
          float shimmer = smoothstep(0.55, 0.80, nA * 0.55 + nB * 0.45);
          float edgeDist = min(vPondUv.x, 1.0 - vPondUv.x);
          float depthT = smoothstep(0.05, 0.40, edgeDist + (nA - 0.5) * 0.12);
          vec3 waterCol = mix(shoalCol, deepCol, depthT);
          waterCol += shimmer * vec3(0.28, 0.34, 0.30);
          float edgeFade = smoothstep(0.0, 0.14, edgeDist + (nB - 0.5) * 0.04);
          float foam = (1.0 - smoothstep(0.02, 0.12, edgeDist + (nB - 0.5) * 0.05)) * 0.24;
          waterCol = mix(waterCol, vec3(0.88, 0.90, 0.84), foam);
          diffuseColor.rgb = waterCol;
          diffuseColor.a = edgeFade * mix(0.62, 0.94, depthT);
          `
        );
      }

      if (kind === "flora") {
        shader.fragmentShader = shader.fragmentShader.replace(
          "#include <color_fragment>",
          `
          #include <color_fragment>
          vec2 rUV = vWorldPos.xz + vWorldPos.y * vec2(0.31, 0.52);
          vec4 flk = texture2D(noiseForest, rUV * 0.72);
          vec4 dst = texture2D(noiseForest, rUV * 1.65);
          diffuseColor.rgb *= 0.80 + 0.14 * flk.g + 0.16 * flk.a + 0.14 * dst.a;
          if (vVeinUv.y > 0.0) {
            float ribs = sin(vVeinUv.y * 42.0 - abs(vVeinUv.x) * 6.0);
            float margin = 1.0 - smoothstep(0.0, 0.12, abs(vVeinUv.x));
            diffuseColor.rgb *= 0.91 + 0.36 * margin + 0.16 * pow(0.5 + 0.5 * ribs, 6.0);
            diffuseColor.rgb += vec3(0.036, 0.030, 0.010) * margin;
          }
          `
        );
      }

      if (kind === "floor" || kind === "water" || kind === "flora" || kind === "canopy" || kind === "rock" || kind === "bark") {
        shader.fragmentShader = shader.fragmentShader.replace(
          "#include <lights_fragment_end>",
          `
          #include <lights_fragment_end>
          reflectedLight.directDiffuse *= 1.22;
          reflectedLight.indirectDiffuse *= ${kind === "bark" ? "1.02" : "0.72"};
          `
        );
        shader.fragmentShader = shader.fragmentShader.replace(
          "#include <opaque_fragment>",
          `
          outgoingLight *= woodlandSunlight(vWorldPos);
          #include <opaque_fragment>
          `
        );
      }
    };
  }

  // Shared PBR Materials
  const barkMat = new THREE.MeshStandardMaterial({
    map: barkMap,
    normalMap: barkNorm,
    normalScale: new THREE.Vector2(1.85, 1.85),
    vertexColors: true,
    roughness: 0.90,
  });
  const rockMat = new THREE.MeshStandardMaterial({
    map: rockMap,
    normalMap: rockNorm,
    normalScale: new THREE.Vector2(1.3, 1.3),
    vertexColors: true,
    roughness: 0.92,
  });
  const clayMat = new THREE.MeshStandardMaterial({
    map: ochreMap,
    normalMap: ochreNorm,
    normalScale: new THREE.Vector2(1.15, 1.15),
    vertexColors: true,
    roughness: 0.96,
  });
  const floraMat = new THREE.MeshStandardMaterial({
    vertexColors: true,
    side: THREE.DoubleSide,
    roughness: 0.86,
  });
  applyWoodlandShader(barkMat, "bark");
  applyWoodlandShader(rockMat, "rock");
  applyWoodlandShader(clayMat, "bark");
  applyWoodlandShader(floraMat, "flora");

  // 1. Build cohesive human-scale botanical world FIRST so all AO dabs bake into trailField
  buildBotanicalWorld({
    root,
    trailField,
    getTerrainHeight,
    getRiverCenterX,
    getRiverHalfWidth,
    getRiverSignedDistance,
    getPondSignedDistance,
    pondCenter: POND_CENTER,
    waterLevel: WATER_LEVEL,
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
  });

  // Pre-compute Near & Far Instanced Perimeter Tree placements + bake AO dabs into trailField!
  const nearBuckets = { sala: [], banyan: [], palmyra: [] };
  const farBuckets = { sala: [], banyan: [], palmyra: [] };
  const neutralTints = ["#ddebc8", "#eff5dc", "#d2e3c4", "#e6f0d2"];
  let tries = 0;
  let nearCount = 0;
  let farCount = 0;
  while ((nearCount < 320 || farCount < 520) && tries < 16000) {
    tries++;
    const x = (rand() - 0.5) * 680;
    const z = (rand() - 0.5) * 660;
    const d = Math.hypot(x + 8, z - 2);
    if (d < 98 || d > 335) continue;
    // Leave generous buffer for the 82 full Hero Trees covering the walkable basin edge
    if (x > -105 && x < 87 && z > -87 && z < 91) continue;
    if (getRiverSignedDistance(x, z) < 3.8) continue;
    if (trailField.get(x, z, 0) > 0.18) continue;

    const isNear = d < 175;
    if (isNear && nearCount >= 320) continue;
    if (!isNear && farCount >= 520) continue;

    const eastBank = x > getRiverCenterX(z) + 5;
    const southOrWest = z > 18 || x < -64;
    if (!eastBank && !southOrWest && rand() > 0.45) continue;

    const pick = rand();
    let kind = "sala";
    if (z > 14 && x < 28) kind = pick < 0.72 ? "sala" : pick < 0.90 ? "banyan" : "palmyra";
    else if (eastBank) kind = pick < 0.34 ? "palmyra" : pick < 0.72 ? "banyan" : "sala";
    else kind = pick < 0.38 ? "palmyra" : pick < 0.70 ? "banyan" : "sala";

    const scale = (0.85 + rand() * 0.52) * (southOrWest ? 1.1 : 1.0);
    const tint = neutralTints[Math.floor(rand() * neutralTints.length)];
    const entry = { x, y: getTerrainHeight(x, z), z, scale, yaw: rand() * Math.PI * 2, tint };
    if (isNear) {
      nearBuckets[kind].push(entry);
      nearCount++;
    } else {
      farBuckets[kind].push(entry);
      farCount++;
    }
    if (Math.abs(x) < FIELD_HALF - 4 && Math.abs(z) < FIELD_HALF - 4) {
      trailField.dab(x, z, 3.2, 1, 0.62);
    }
  }

  // Upload finalized baked Trail + AO + Biome DataTexture (includes Hero + Perimeter AO!)
  trailTexRef.value = trailField.createTexture();

  // 2. Sculpted 760 x 760 Continuous Heightmap Mesh
  const terrainGeo = new THREE.PlaneGeometry(TERRAIN_SIZE, TERRAIN_SIZE, TERRAIN_SEGMENTS, TERRAIN_SEGMENTS);
  terrainGeo.rotateX(-Math.PI / 2);
  const posAttr = terrainGeo.attributes.position;
  for (let i = 0; i < posAttr.count; i++) {
    posAttr.setY(i, getTerrainHeight(posAttr.getX(i), posAttr.getZ(i)));
  }
  terrainGeo.computeVertexNormals();
  const terrainMat = new THREE.MeshStandardMaterial({
    map: ochreMap,
    normalMap: ochreNorm,
    roughness: 0.95,
    metalness: 0.0,
  });
  applyWoodlandShader(terrainMat, "floor");
  const terrainMesh = new THREE.Mesh(terrainGeo, terrainMat);
  terrainMesh.receiveShadow = true;
  root.add(terrainMesh);

  // 3. Curved Aciravatī River + Jetavana Lotus Tank
  const waterMat = new THREE.MeshStandardMaterial({
    color: "#3f7d7d",
    transparent: true,
    opacity: 0.92,
    roughness: 0.22,
    metalness: 0.14,
  });
  applyWoodlandShader(waterMat, "water");

  const riverSegs = 180;
  const rPos = [];
  const rUv = [];
  const rIdx = [];
  for (let i = 0; i <= riverSegs; i++) {
    const t = i / riverSegs;
    const z = lerp(-TERRAIN_SIZE / 2, TERRAIN_SIZE / 2, t);
    const cx = getRiverCenterX(z);
    const hw = getRiverHalfWidth(z) + 2.4;
    rPos.push(cx - hw, WATER_LEVEL, z, cx + hw, WATER_LEVEL, z);
    rUv.push(0, t, 1, t);
    if (i < riverSegs) {
      const b = i * 2;
      rIdx.push(b, b + 2, b + 1, b + 1, b + 2, b + 3);
    }
  }
  const riverGeo = new THREE.BufferGeometry();
  riverGeo.setAttribute("position", new THREE.Float32BufferAttribute(rPos, 3));
  riverGeo.setAttribute("uv", new THREE.Float32BufferAttribute(rUv, 2));
  riverGeo.setIndex(rIdx);
  riverGeo.computeVertexNormals();
  const riverMesh = new THREE.Mesh(riverGeo, waterMat);
  riverMesh.receiveShadow = true;
  root.add(riverMesh);

  const pondSegs = 56;
  const pPos = [POND_CENTER.x, WATER_LEVEL, POND_CENTER.z];
  const pUv = [0.5, 0.5];
  const pIdx = [];
  for (let i = 0; i <= pondSegs; i++) {
    const ang = (i / pondSegs) * Math.PI * 2;
    const wob = 1.0 + Math.sin(ang * 3.0 + 0.8) * 0.08 + Math.cos(ang * 2.0 - 0.4) * 0.06;
    const rx = (POND_CENTER.rx + 1.9) * wob;
    const rz = (POND_CENTER.rz + 1.9) * wob;
    pPos.push(POND_CENTER.x + Math.cos(ang) * rx, WATER_LEVEL, POND_CENTER.z + Math.sin(ang) * rz);
    pUv.push(0.0, i / pondSegs);
    if (i > 0) pIdx.push(0, i + 1, i);
  }
  const pondGeo = new THREE.BufferGeometry();
  pondGeo.setAttribute("position", new THREE.Float32BufferAttribute(pPos, 3));
  pondGeo.setAttribute("uv", new THREE.Float32BufferAttribute(pUv, 2));
  pondGeo.setIndex(pIdx);
  pondGeo.computeVertexNormals();
  const pondMesh = new THREE.Mesh(pondGeo, waterMat);
  pondMesh.receiveShadow = true;
  root.add(pondMesh);

  // 4. Living Ancient India Fauna (Chital deer, White Egrets, Peafowl, Butterflies & Dragonflies)
  const { updateFauna } = buildFaunaWorld({
    root,
    getTerrainHeight,
    getRiverCenterX,
    getRiverHalfWidth,
    pondCenter: POND_CENTER,
    waterLevel: WATER_LEVEL,
    rand,
    applyShader: applyWoodlandShader,
  });

  // 5. Instanced Near & Far Perimeter Forest (hero-grade fluted bark + curved veinUV leaves!)
  const archetypes = buildDistantArchetypeGeometries();
  const oCrownMat = new THREE.MeshStandardMaterial({
    color: "#ffffff",
    vertexColors: true,
    side: THREE.DoubleSide,
    roughness: 0.86,
  });
  applyWoodlandShader(oCrownMat, "flora");

  const dummy = new THREE.Object3D();
  const cTmp = new THREE.Color();
  const mountPerimeterRing = (buckets, castsShadow) => {
    for (const kind of ["sala", "banyan", "palmyra"]) {
      const list = buckets[kind];
      if (list.length === 0) continue;
      const arch = archetypes[kind];
      const tMesh = new THREE.InstancedMesh(arch.trunkGeo, barkMat, list.length);
      const cMesh = new THREE.InstancedMesh(arch.crownGeo, oCrownMat, list.length);
      list.forEach((tr, i) => {
        dummy.position.set(tr.x, tr.y - 0.15, tr.z);
        dummy.rotation.set(0, tr.yaw, 0);
        dummy.scale.set(tr.scale, tr.scale * (0.9 + (i % 5) * 0.045), tr.scale);
        dummy.updateMatrix();
        tMesh.setMatrixAt(i, dummy.matrix);
        cMesh.setMatrixAt(i, dummy.matrix);
        cTmp.set(tr.tint);
        cMesh.setColorAt(i, cTmp);
      });
      tMesh.instanceMatrix.needsUpdate = true;
      cMesh.instanceMatrix.needsUpdate = true;
      if (cMesh.instanceColor) cMesh.instanceColor.needsUpdate = true;
      tMesh.castShadow = castsShadow;
      cMesh.castShadow = castsShadow;
      tMesh.receiveShadow = true;
      cMesh.receiveShadow = true;
      root.add(tMesh, cMesh);
    }
  };
  mountPerimeterRing(nearBuckets, true);
  mountPerimeterRing(farBuckets, false);

  function resolveCollision(x, z) {
    let rx = Math.max(-92, Math.min(74, x));
    let rz = Math.max(-74, Math.min(78, z));
    for (const c of solidColliders) {
      const dx = rx - c.x;
      const dz = rz - c.z;
      const dist = Math.hypot(dx, dz);
      if (dist < c.r && dist > 1e-5) {
        rx = c.x + (dx / dist) * c.r;
        rz = c.z + (dz / dist) * c.r;
      }
    }
    if (getRiverSignedDistance(rx, rz) < 1.2) {
      rx = Math.min(rx, getRiverCenterX(rz) - getRiverHalfWidth(rz) - 1.2);
    }
    const psd = getPondSignedDistance(rx, rz);
    if (psd < 2.4) {
      const dx = rx - POND_CENTER.x;
      const dz = rz - POND_CENTER.z;
      const len = Math.hypot(dx, dz) || 1;
      rx += (dx / len) * (2.4 - psd);
      rz += (dz / len) * (2.4 - psd);
    }
    return { x: rx, z: rz };
  }

  function update(elapsed, dappleContrast = 0.92) {
    sharedUniforms.tForest.value = elapsed;
    sharedUniforms.uDappleContrast.value = dappleContrast;
    updateFauna(elapsed);
  }

  return {
    root,
    terrainMesh,
    getTerrainHeight,
    getZoneAt,
    resolveCollision,
    update,
  };
}
