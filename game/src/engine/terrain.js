/**
 * Multi-biome continuous 760x760 Ancient India terrain engine for The Awakened One: Path of the Buddha.
 * Driven by declarative TerrainRecipes exported from databases/buddha_map.db
 * (all 65 Walk Path stops across 45 unique places & 8 physiographic archetypes).
 *
 * Keeps WebGL texture samplers strictly <= 9 by binding only the active recipe's
 * 3 ground PBR pairs (primary, secondary, cliff) from the shared 8-pair CC0 cache.
 */
import * as THREE from "three";
import { buildBotanicalWorld, buildDistantArchetypeGeometries } from "./flora_builder.js";
import { buildGeologyWorld } from "./geology_builder.js";
import { buildFaunaWorld } from "./fauna_builder.js";
import { getStopRecipe } from "../data/walk_path_recipes.js";

export const TERRAIN_SIZE = 760;
export const TERRAIN_SEGMENTS = 240;
export const FIELD_SIZE = 380;
export const FIELD_HALF = FIELD_SIZE * 0.5;
export const FIELD_RES = 768;

const TEXTURE_FALLBACKS = {
  ochre_earth: "#8a6d4b",
  meadow_duff: "#6d7a3c",
  bark_sal: "#5f5640",
  mossy_rock: "#6c6b57",
  river_sand: "#d8be8e",
  ganges_pebbles: "#b5aca0",
  cracked_arid_earth: "#bc7e56",
  cliff_quartzite: "#96857a",
};

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function clamp01(x) {
  return Math.max(0, Math.min(1, x));
}

function smoothstep(e0, e1, x) {
  const t = clamp01((x - e0) / (e1 - e0 || 1e-6));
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

function loadPbrTex(loader, url, isNormal = false) {
  const tex = loader.load(url);
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.anisotropy = 4;
  tex.colorSpace = isNormal ? THREE.NoColorSpace : THREE.SRGBColorSpace;
  return tex;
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

// Shared immutable GPU texture + archetype cache (loaded ONCE across stop switches)
let _sharedAssets = null;
function getSharedTerrainAssets() {
  if (_sharedAssets) return _sharedAssets;
  const loader = new THREE.TextureLoader();
  const pairs = {};
  for (const name of Object.keys(TEXTURE_FALLBACKS)) {
    pairs[name] = {
      map: loadPbrTex(loader, `./assets/textures/${name}.webp`, false),
      normal: loadPbrTex(loader, `./assets/textures/${name}_n.webp`, true),
    };
  }
  const noiseTex = createNoiseForestTexture(mulberry32(918273));
  const archetypes = buildDistantArchetypeGeometries();
  _sharedAssets = { pairs, noiseTex, archetypes };
  return _sharedAssets;
}

function pickWeightedSpecies(weights, r) {
  const entries = Object.entries(weights).filter(([, w]) => w > 0);
  const total = entries.reduce((s, [, w]) => s + w, 0) || 1;
  let acc = r * total;
  for (const [k, w] of entries) {
    acc -= w;
    if (acc <= 0) return k;
  }
  return entries[0]?.[0] || "sala";
}

// Real-world botanical height ranges (meters) for Gangetic Plain & Terai species
// Sources: Wikipedia, World Agroforestry, FAO, PFAF, Flowers of India, Useful Tropical Plants
// Tuple: [min_young_m, max_mature_m]
export const SPECIES_HEIGHT_RANGES = {
  sala:    [7.0, 38.0], // Shorea robusta: avg 18-32 m, max 35-50 m
  banyan:  [6.5, 28.0], // Ficus benghalensis: up to 20-30 m (vast spread)
  pipal:   [6.5, 32.0], // Ficus religiosa: up to 25-30 m (occ. 35 m)
  mango:   [5.0, 26.0], // Mangifera indica: unpruned up to 20-30 m
  bamboo:  [6.0, 26.0], // D. strictus (8-16 m) to Bambusa bambos (25-35 m)
  palmyra: [7.0, 30.0], // Borassus flabellifer: frequently 20-30 m
  palasa:  [4.5, 17.5], // Butea monosperma: typically 10-15 m, max 15-20 m
  nimba:   [5.5, 24.0], // Azadirachta indica: 15-20 m, occ. up to 30 m
  acacia:  [4.5, 17.0], // Vachellia nilotica / Senegalia catechu: 5-20 m (avg 10-15 m)
  campaka: [6.5, 36.0], // Magnolia champaca: canopy tree up to 30-50 m
  simsapa: [6.0, 26.0], // Dalbergia sissoo: typically 20-25 m, occ. 30 m
};

// Skewed multi-aged woodland distribution:
//   25% young saplings (0.0-0.28), 55% mature canopy (0.28-0.78), 20% towering emergents (0.78-1.0)
function sampleHeightT(r) {
  if (r < 0.25) return (r / 0.25) * 0.28;
  if (r < 0.80) return 0.28 + ((r - 0.25) / 0.55) * 0.50;
  return 0.78 + ((r - 0.80) / 0.20) * 0.22;
}

function treeHeightForSpecies(species, r) {
  const [lo, hi] = SPECIES_HEIGHT_RANGES[species] || [6.0, 24.0];
  return lo + (hi - lo) * sampleHeightT(r);
}

function treeTraits(rFn, landmark = false) {
  if (landmark) {
    return {
      girth: 0.96 + rFn() * 0.24,
      foliage: 1.04 + rFn() * 0.28,
      spread: 0.96 + rFn() * 0.18,
    };
  }
  return {
    girth: 0.68 + rFn() * 0.72,
    foliage: 0.55 + rFn() * 0.90,
    spread: 0.78 + rFn() * 0.46,
  };
}

/**
 * Parameterized heightmap + hydrology + named-zone field for any Walk Path TerrainRecipe.
 */
function createTerrainField(recipe) {
  const relief = recipe.relief;
  const water = recipe.water;
  const arch = recipe.archetypeId;
  const seedOff = ((recipe.seed % 997) / 997) * 41.0;
  const waterLevel = water.level ?? -0.38;
  const riverHalfWidth = water.halfWidth ?? 13.5;

  // River centerline X offset by archetype (keeps walkable core clear!)
  const baseRiverX =
    arch === "uruvela_braided_sandbank"
      ? 24.0
      : arch === "gangetic_diara_confluence"
        ? 82.0
        : arch === "middle_ganga_kankar_bluff"
          ? 44.0
          : arch === "malla_sal_river_ford"
            ? 26.0
            : arch === "terai_sal_foothills"
              ? 42.0
              : arch === "magadha_quartzite_hills"
                ? 110.0
                : arch === "western_doab_arid_scrub"
                  ? 26.0
                  : 72.0;

  let tank = null;
  if (water.hasTank) {
    if (arch === "kosala_monastery_park") tank = { x: -58, z: -6, rx: 10.5, rz: 8.2 };
    else if (arch === "terai_sal_foothills") tank = { x: -34, z: -6, rx: 12.0, rz: 9.2 };
    else if (arch === "gangetic_diara_confluence") tank = { x: -42, z: 16, rx: 15.5, rz: 10.5 };
    else if (arch === "malla_sal_river_ford") tank = { x: -44, z: -24, rx: 11.5, rz: 8.6 };
    else if (arch === "magadha_quartzite_hills") tank = null; // Hot spring handled by geology_builder
  }

  function getWaterCenterX(z) {
    const wob =
      arch === "gangetic_diara_confluence"
        ? Math.sin(z * 0.006 + seedOff * 0.2) * 8.0
        : arch === "uruvela_braided_sandbank"
          ? Math.sin(z * 0.014 + 0.3) * 8.5 + Math.cos(z * 0.007) * 6.5
          : Math.sin(z * 0.017 + 0.4) * 9.5 + Math.sin(z * 0.008 - 0.25) * 10.5;
    return baseRiverX - 0.05 * z + wob;
  }

  function getWaterHalfWidth(z) {
    return riverHalfWidth + Math.sin(z * 0.025 + 1.0) * (riverHalfWidth * 0.12);
  }

  function getPondSignedDistance(x, z) {
    if (!tank) return 999;
    const dx = (x - tank.x) / tank.rx;
    const dz = (z - tank.z) / tank.rz;
    const angle = Math.atan2(dz, dx);
    const wobble =
      recipe.water.tankStyle === "stepped_brick"
        ? 1.0
        : 1.0 + Math.sin(angle * 3.0 + 0.8) * 0.08 + Math.cos(angle * 2.0 - 0.4) * 0.06;
    if (recipe.water.tankStyle === "stepped_brick") {
      return Math.max(Math.abs(dx), Math.abs(dz)) * Math.max(tank.rx, tank.rz) - Math.max(tank.rx, tank.rz);
    }
    return (Math.hypot(dx, dz) - wobble) * ((tank.rx + tank.rz) * 0.5);
  }

  function getRiverSignedDistance(x, z) {
    if (water.mode === "confluence_sangam") {
      // Main Gaṅgā channel east + Yamunā branch entering from SW (meeting near x=12, z=2)
      const mainD = Math.abs(x - (28.0 + Math.sin(z * 0.012) * 8.0)) - 17.5;
      const tribX = 28.0 - Math.max(0, z + 6) * 0.85 + Math.sin(z * 0.02) * 5.0;
      const tribD = z > -14 ? Math.abs(x - tribX) - 12.5 : 999;
      return Math.min(mainD, tribD);
    }
    if (water.mode === "dry_nullah_or_tanks" && arch === "magadha_quartzite_hills") {
      return 999;
    }
    return Math.abs(x - getWaterCenterX(z)) - getWaterHalfWidth(z);
  }

  function isWalkableWaterFord(x, z) {
    if (water.mode === "shallow_ford_stream") {
      return Math.abs(z - 2) < 9.5;
    }
    if (water.mode === "braided_channels") {
      return Math.abs(z - 34) < 12.0 || Math.abs(z - 6) < 8.0;
    }
    return false;
  }

  function getTerrainHeight(x, z) {
    const rolling = (fbm(x * 0.015 + 9.2 + seedOff, z * 0.015 + 4.1, 4) - 0.5) * relief.baseAmplitude;
    const micro = (fbm(x * 0.085 + seedOff * 0.3, z * 0.085, 2) - 0.5) * relief.microAmplitude;
    let h = 0.28 + rolling + micro;

    if (relief.mode === "terai_piedmont") {
      h = 0.24 + rolling * 0.55 + micro;
      // Steep Siwalik / Churia foothill ridge + snow-tinted Himavā peaks to the north
      const siwalik = smoothstep(-75, -185, z);
      const peakNoise = Math.pow(fbm(x * 0.008 + 13.0, z * 0.010, 4), 1.18);
      h += siwalik * (9.0 + peakNoise * relief.ridgeHeight);
      const himalaya = smoothstep(-175, -340, z);
      h += himalaya * (18.0 + Math.pow(fbm(x * 0.006, z * 0.007, 4), 1.4) * 52.0);
    } else if (relief.mode === "bangar_floodplain") {
      const laneMask = (1 - smoothstep(8, 22, Math.abs(z + 24))) * (1 - smoothstep(48, 72, Math.abs(x + 2)));
      h = lerp(h, 0.26 + micro * 0.45, laneMask * 0.72);
      const forestDist = Math.hypot((x + 36) * 0.85, (z - 46) * 0.9);
      h += (1 - smoothstep(24, 56, forestDist)) * (0.65 + (fbm(x * 0.036 - 2.0, z * 0.036 + 7.5, 3) - 0.35) * 1.6);
      const gladeFlat = 1 - smoothstep(7, 16, Math.hypot(x + 34, z - 44));
      h = lerp(h, 0.78 + micro * 0.25, gladeFlat * 0.7);
      const radial = Math.hypot(x + 8, z - 2);
      h += smoothstep(95, 255, radial) * (2.4 + fbm(x * 0.0085 + 3.2, z * 0.0085 - 8.4, 4) * 11.5);
      const northHills = smoothstep(-130, -330, z);
      h += northHills * (6.5 + Math.pow(fbm(x * 0.0075 + 21.0, z * 0.009, 4), 1.25) * relief.ridgeHeight);
    } else if (relief.mode === "synclinal_valley") {
      // Dramatic folded NE-SW Precambrian quartzite ridges encircling a narrow intermontane basin
      const rx = (x * 0.84 + z * 0.54);
      const rz = (-x * 0.54 + z * 0.84);
      const ridgeWall = smoothstep(52, 135, Math.abs(rz) + Math.sin(rx * 0.018) * 16.0);
      const fold = Math.abs(Math.sin(rz * 0.038 + fbm(x * 0.012, z * 0.012, 3) * 2.2));
      h = 0.65 + rolling * 0.9 + ridgeWall * (14.0 + fold * relief.ridgeHeight);
      // Walkable ascending Gijjhakūṭa overlook spur in NW-center
      const spur = 1 - smoothstep(14, 44, Math.hypot(x + 12, z + 18));
      h += spur * 4.2;
      // Keep basin center comfortable
      const basin = 1 - smoothstep(18, 42, Math.hypot(x - 12, z - 12));
      h = lerp(h, 0.45 + micro, basin * 0.68);
    } else if (relief.mode === "braided_sandbed") {
      // Level western Bodhimaṇḍa terrace rising smoothly beside wide braided Nerañjarā
      const terrace = smoothstep(22, -16, x - getWaterCenterX(z) + riverHalfWidth);
      h = 0.35 + terrace * 1.45 + rolling * 0.45 + micro * 0.6;
      // Granite-gneiss inselberg hill (Gayāsīsa) flanking NW
      const hill = 1 - smoothstep(14, 48, Math.hypot(x + 42, z + 28));
      h += hill * (recipe.overrides?.graniteInselberg ? 18.0 : 8.5) * (0.75 + fbm(x * 0.04, z * 0.04, 3) * 0.5);
      // Soft outer plateau rim
      h += smoothstep(105, 250, Math.hypot(x, z)) * (2.5 + fbm(x * 0.008, z * 0.008, 3) * 14.0);
    } else if (relief.mode === "incised_kankar_bluff") {
      // Elevated Bangar kankar plateau incised by Yamunā badland gullies
      const edgeX = getWaterCenterX(z) - getWaterHalfWidth(z);
      const onPlateau = smoothstep(edgeX + 4, edgeX - 18, x);
      const gullyWave = Math.sin(z * 0.085 + fbm(x * 0.03, z * 0.03, 2) * 3.0);
      const ravines = onPlateau * smoothstep(edgeX - 42, edgeX - 10, x) * Math.max(0, gullyWave) * 2.6;
      h = 0.35 + onPlateau * relief.bluffHeight - ravines + rolling * 0.55 + micro;
      // Vindhyan mesa scarp on far west for Suṁsumāragiri
      if (recipe.overrides?.vindhyanScarp) {
        h += smoothstep(-48, -110, x) * 14.0;
      }
      h += smoothstep(115, 280, Math.hypot(x, z)) * (1.8 + fbm(x * 0.009, z * 0.009, 3) * 9.0);
    } else if (relief.mode === "mega_diara_plain") {
      // Exceptionally flat Gangetic megafan levee
      h = 0.52 + rolling * 0.42 + micro * 0.65;
      const levee = 1 - smoothstep(2, 18, Math.abs(x - (getWaterCenterX(z) - riverHalfWidth - 6)));
      h += levee * 1.15;
    } else if (relief.mode === "arid_doab_steppe") {
      // Semi-arid Bhur wind-drifted sand ridges + ancient khera mound
      const bhur = Math.sin(x * 0.034 + z * 0.018 + fbm(x * 0.018, z * 0.018, 2) * 2.4);
      h = 0.32 + bhur * 1.55 + rolling * 0.65 + micro;
      const khera = 1 - smoothstep(8, 26, Math.hypot(x + 40, z - 18));
      h += khera * 3.8;
      h += smoothstep(110, 290, Math.hypot(x, z)) * (1.5 + fbm(x * 0.007, z * 0.007, 3) * 8.0);
    } else if (relief.mode === "bhat_ford_groves") {
      h = 0.36 + rolling * 0.50 + micro * 0.7;
      h += smoothstep(110, 280, Math.hypot(x, z)) * (1.4 + fbm(x * 0.008, z * 0.008, 3) * 8.5);
    }

    // --- River & Hydrology Carving ---
    const rsd = getRiverSignedDistance(x, z);
    if (water.mode === "braided_channels" && rsd < 14.0) {
      const drop = 1 - smoothstep(-4.0, 12.5, rsd);
      // Exposed braided golden sandbars rising just above waterLevel inside wide bed!
      const barNoise = Math.sin(x * 0.14 + z * 0.045) * 0.5 + Math.cos(z * 0.075 - x * 0.05) * 0.5;
      const sandbarLift = smoothstep(0.10, 0.58, barNoise) * 0.68;
      const bed = waterLevel - 0.52 + sandbarLift + micro * 0.35;
      h = lerp(h, bed, drop);
    } else if (water.mode === "mega_river_diara" && rsd < 18.0) {
      const drop = 1 - smoothstep(-6.0, 16.0, rsd);
      // Emergent Diara sandbar islands in vast horizon river!
      const islandNoise = fbm(x * 0.022 + seedOff, z * 0.015, 3);
      const isIsland = smoothstep(0.56, 0.70, islandNoise) * 1.45;
      const bed = waterLevel - 1.85 + isIsland;
      h = lerp(h, bed, drop);
    } else if (water.mode === "shallow_ford_stream" && rsd < 12.0) {
      const drop = 1 - smoothstep(-4.5, 11.5, rsd);
      const ford = isWalkableWaterFord(x, z) ? 1.0 - smoothstep(0, 9.5, Math.abs(z - 2)) : 0.0;
      const bed = lerp(waterLevel - 1.05, waterLevel - 0.24, ford) + micro * 0.25;
      h = lerp(h, bed, drop);
    } else if (water.mode === "dry_nullah_or_tanks" && arch === "western_doab_arid_scrub" && rsd < 10.0) {
      const drop = 1 - smoothstep(-3.0, 9.5, rsd);
      const bed = waterLevel + 0.18 + micro * 0.4; // Mostly dry sandy-pebble nullah
      h = lerp(h, bed, drop);
    } else if (rsd < 14.0 && water.mode !== "dry_nullah_or_tanks") {
      const drop = 1 - smoothstep(-5.5, 13.5, rsd);
      const bed = waterLevel - 1.65 + (fbm(x * 0.045, z * 0.045, 2) - 0.5) * 0.26;
      h = lerp(h, bed, drop);
    }

    // Tank / Chaur oxbow lake carving
    if (tank) {
      const psd = getPondSignedDistance(x, z);
      if (psd < 7.0) {
        const drop = 1 - smoothstep(-3.2, 6.6, psd);
        const bed = waterLevel - 1.15 + micro * 0.3;
        h = lerp(h, bed, drop);
      }
    }

    return h;
  }

  function getSlope(x, z) {
    const e = 1.1;
    const dhx = getTerrainHeight(x + e, z) - getTerrainHeight(x - e, z);
    const dhz = getTerrainHeight(x, z + e) - getTerrainHeight(x, z - e);
    const grad = Math.hypot(dhx, dhz) / (2 * e);
    return 1.0 - 1.0 / Math.sqrt(1.0 + grad * grad);
  }

  function getWaterSignedDistance(x, z) {
    return Math.min(getRiverSignedDistance(x, z), getPondSignedDistance(x, z));
  }

  function getZoneAt(x, z) {
    const zones = recipe.zones || [];
    if (zones.length === 0) return { id: recipe.placeSlug, label: recipe.placeName };
    let best = zones[0];
    let bestD = Infinity;
    for (const zObj of zones) {
      const d = Math.hypot(x - zObj.x, z - zObj.z);
      if (d < bestD) {
        bestD = d;
        best = zObj;
      }
    }
    return { id: best.id, label: best.label };
  }

  return {
    waterLevel,
    riverHalfWidth,
    tank,
    getWaterCenterX,
    getWaterHalfWidth,
    getRiverSignedDistance,
    getPondSignedDistance,
    getWaterSignedDistance,
    isWalkableWaterFord,
    getTerrainHeight,
    getSlope,
    getZoneAt,
  };
}

class TrailField {
  constructor(recipe, terrainField) {
    this.pixels = new Uint8Array(FIELD_RES * FIELD_RES * 4);
    this._paintPathsAndBiomes(recipe, terrainField);
  }

  _paintPathsAndBiomes(recipe, tf) {
    const zones = recipe.zones || [];
    if (zones.length >= 2) {
      const pathPts = zones.map((z) => [z.x, z.z]);
      const curve = new THREE.CatmullRomCurve3(pathPts.map(([x, z]) => new THREE.Vector3(x, 0, z)));
      const samples = Math.ceil(curve.getLength() * 3.5);
      for (let i = 0; i <= samples; i++) {
        const pt = curve.getPoint(i / samples);
        const w = 3.2 * (1 + 0.12 * Math.sin(i * 0.08));
        if (tf.getWaterSignedDistance(pt.x, pt.z) > -1.0 || tf.isWalkableWaterFord(pt.x, pt.z)) {
          this.dab(pt.x, pt.z, w, 0, 0.92);
        }
      }
      for (const z of zones) {
        this.dab(z.x, z.z, 6.2, 0, 0.72);
      }
    }

    // Highway crossing
    const hwyPts = [[-96, -24], [-40, -22], [12, -20], [54, -18]];
    const hCurve = new THREE.CatmullRomCurve3(hwyPts.map(([x, z]) => new THREE.Vector3(x, 0, z)));
    for (let i = 0; i <= 220; i++) {
      const pt = hCurve.getPoint(i / 220);
      if (tf.getWaterSignedDistance(pt.x, pt.z) > 0.5) this.dab(pt.x, pt.z, 3.6, 0, 0.85);
    }

    const aridity = recipe.palette.aridity ?? 0.22;
    for (let py = 0; py < FIELD_RES; py++) {
      const z = (py / FIELD_RES) * FIELD_SIZE - FIELD_HALF;
      for (let px = 0; px < FIELD_RES; px++) {
        const x = (px / FIELD_RES) * FIELD_SIZE - FIELD_HALF;
        const idx = 4 * (py * FIELD_RES + px);
        const waterProx = 1 - smoothstep(2.0, 18.0, tf.getWaterSignedDistance(x, z));
        const forestMask =
          recipe.archetypeId === "kosala_monastery_park"
            ? Math.max(
                (1 - smoothstep(24, 56, Math.hypot((x + 36) * 0.85, (z - 46) * 0.9))) * 0.95,
                waterProx * 0.75
              )
            : clamp01((1.0 - aridity) * 0.72 + waterProx * 0.45);
        this.pixels[idx + 2] = Math.round(clamp01(forestMask) * 255);
      }
    }
    if (tf.tank) {
      this.dab(tf.tank.x, tf.tank.z, Math.max(tf.tank.rx, tf.tank.rz) + 1.5, 1, 0.58);
    }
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
  varying vec3 vWorldNormal;
  uniform float tForest;
  uniform float uDappleContrast;
  uniform sampler2D noiseForest;
  vec3 woodlandSunlight(vec3 p) {
    vec2 uv = (p.xz - p.y * vec2(0.696, 0.478)) * 0.015;
    vec2 sway = 0.0022 * vec2(sin(tForest * 0.42 + 6.0 * uv.y), cos(tForest * 0.30 - 4.0 * uv.x));
    vec4 n = texture2D(noiseForest, uv + sway);
    float beam = smoothstep(0.32, 0.66, dot(n, vec4(0.47, 0.27, 0.15, 0.11)));
    float fleck = smoothstep(0.54, 0.76, dot(texture2D(noiseForest, uv * 2.5 - sway), vec4(0.26, 0.26, 0.27, 0.21)));
    vec3 shadeTint = mix(vec3(1.0), vec3(0.44, 0.54, 0.62), uDappleContrast);
    vec3 sunTint = mix(vec3(1.0), vec3(1.24, 1.15, 0.98), uDappleContrast);
    return mix(shadeTint, sunTint, beam) + fleck * (0.30 * uDappleContrast) * vec3(1.0, 0.80, 0.44);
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

/**
 * Builds a complete disposable 760x760 terrain world from a Walk Path TerrainRecipe.
 * Defaults to Sāvatthī stop #41 if no recipe is passed.
 */
export function buildWorldTerrain(scene, recipeInput = null) {
  const recipe = recipeInput || getStopRecipe("savatthi");
  const { pairs, noiseTex, archetypes } = getSharedTerrainAssets();
  const rand = mulberry32(recipe.seed || 20261231);
  const terrainField = createTerrainField(recipe);
  const trailField = new TrailField(recipe, terrainField);
  const solidColliders = [];

  const root = new THREE.Group();
  root.name = `terrain_${recipe.placeSlug}_${recipe.order}`;
  scene.add(root);

  const primaryPair = pairs[recipe.textures.primary] || pairs.ochre_earth;
  const secondaryPair = pairs[recipe.textures.secondary] || pairs.meadow_duff;
  const cliffPair = pairs[recipe.textures.cliff] || pairs.cliff_quartzite;
  const barkPair = pairs.bark_sal;
  const rockPair = pairs.mossy_rock;
  const pebblePair = pairs.ganges_pebbles;

  let trailTexRef = { value: null };
  const sharedUniforms = {
    tForest: { value: 0 },
    uDappleContrast: { value: recipe.atmosphere.dappleContrast ?? 0.85 },
    noiseForest: { value: noiseTex },
    uSoilTintA: { value: new THREE.Color(recipe.palette.soilTintA) },
    uSoilTintB: { value: new THREE.Color(recipe.palette.soilTintB) },
    uCliffTint: { value: new THREE.Color(recipe.palette.cliffTint) },
    uShoreTint: { value: new THREE.Color(recipe.palette.shoreTint) },
    uBedTint: { value: new THREE.Color(recipe.palette.bedTint) },
    uSlopeRockStart: { value: recipe.palette.slopeRockStart ?? 0.28 },
    uAridity: { value: recipe.palette.aridity ?? 0.22 },
    uWaterLevel: { value: terrainField.waterLevel },
    uConfluenceSplit: { value: recipe.water.mode === "confluence_sangam" ? 1.0 : 0.0 },
    uNorthSnow: { value: recipe.relief.northHimalaya ? 1.0 : 0.0 },
    deepCol: { value: new THREE.Color(recipe.water.deepCol) },
    secondaryDeepCol: { value: new THREE.Color(recipe.water.secondaryDeepCol || recipe.water.deepCol) },
    shoalCol: { value: new THREE.Color(recipe.water.shoalCol) },
  };

  const disposableMaterials = [];
  function applyWoodlandShader(mat, kind) {
    mat.customProgramCacheKey = () => `patipada-v4-${kind}`;
    mat.onBeforeCompile = (shader) => {
      Object.assign(shader.uniforms, sharedUniforms);
      if (kind === "floor") {
        shader.uniforms.trailMap = trailTexRef;
        shader.uniforms.duffMap = { value: secondaryPair.map };
        shader.uniforms.duffNormal = { value: secondaryPair.normal };
        shader.uniforms.cliffMap = { value: cliffPair.map };
        shader.uniforms.cliffNormal = { value: cliffPair.normal };
      }

      let vPre = `varying vec3 vWorldPos;\nvarying vec3 vWorldNormal;\nuniform float tForest;\n`;
      if (kind === "flora") vPre += `attribute float bend;\nvarying vec2 vVeinUv;\n`;
      if (kind === "water") vPre += `varying vec2 vPondUv;\n`;

      shader.vertexShader = vPre + shader.vertexShader.replace(
        "#include <begin_vertex>",
        `
        #include <begin_vertex>
        ${
          kind === "flora"
            ? `
            #ifdef USE_INSTANCING
              vec3 wpBase = (modelMatrix * instanceMatrix * vec4(transformed, 1.0)).xyz;
            #else
              vec3 wpBase = (modelMatrix * vec4(transformed, 1.0)).xyz;
            #endif
            float wPhase = tForest * 1.55 + wpBase.x * 0.42 + wpBase.z * 0.28;
            transformed.x += bend * (0.052 * sin(wPhase) + 0.024 * cos(wPhase * 1.83));
            transformed.z += bend * 0.030 * sin(wPhase * 0.67);
          `
            : ""
        }
        #ifdef USE_INSTANCING
          vWorldPos = (modelMatrix * instanceMatrix * vec4(transformed, 1.0)).xyz;
          vWorldNormal = normalize(mat3(modelMatrix) * mat3(instanceMatrix) * objectNormal);
        #else
          vWorldPos = (modelMatrix * vec4(transformed, 1.0)).xyz;
          vWorldNormal = normalize(mat3(modelMatrix) * objectNormal);
        #endif
        `
      );
      if (kind === "flora") {
        shader.vertexShader = shader.vertexShader.replace("#include <uv_vertex>", "#include <uv_vertex>\nvVeinUv = uv;");
      }
      if (kind === "water") {
        shader.vertexShader = shader.vertexShader.replace("#include <uv_vertex>", "#include <uv_vertex>\nvPondUv = uv;");
      }

      let fPre =
        SUNLIGHT_GLSL +
        `\nuniform vec3 uSoilTintA, uSoilTintB, uCliffTint, uShoreTint, uBedTint;\n` +
        `uniform float uSlopeRockStart, uAridity, uWaterLevel, uConfluenceSplit, uNorthSnow;\n`;
      if (kind === "floor") {
        fPre += COTANGENT_FRAME_GLSL + `\nuniform sampler2D trailMap, duffMap, duffNormal, cliffMap, cliffNormal;\n`;
      } else if (kind === "water") {
        fPre += `\nvarying vec2 vPondUv;\nuniform vec3 deepCol, secondaryDeepCol, shoalCol;\n`;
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
          vec2 cliffUV = vec2(gXZ.x * 0.065 + gXZ.y * 0.035, vWorldPos.y * 0.11);

          vec3 dirtSample = texture2D(map, earthUV).rgb;
          vec3 duffSample = texture2D(duffMap, mossUV).rgb;
          vec3 cliffSample = texture2D(cliffMap, cliffUV).rgb;
          float duffLuma = dot(duffSample, vec3(0.29, 0.57, 0.14));

          vec3 coverCol = mix(duffSample, vec3(duffLuma), 0.62) * uSoilTintB * (0.78 + 0.64 * nBroad.g + 0.24 * nFine.r);
          vec3 earthCol = dirtSample * uSoilTintA * 1.45 * (0.78 + 0.42 * nBroad.r + 0.22 * pathMask + 0.14 * nFine.g);

          float spread = dot(nBroad, vec4(0.44, 0.30, 0.15, 0.11)) + 0.13 * (nFine.r - 0.5);
          float erosion = pathMask * 0.86 + 0.48 * (0.46 - spread) + uAridity * 0.34 - forestMask * 0.26;
          float coverMask = 1.0 - smoothstep(0.0, 0.46, erosion);
          coverMask *= smoothstep(0.10, 0.40, spread + 0.38 * aoDab);

          vec3 soil = mix(earthCol, coverCol, coverMask);

          // World-space slope blending into crisp cliff/quartzite/kankar rock face
          float slope = 1.0 - clamp(vWorldNormal.y, 0.0, 1.0);
          float rockMask = smoothstep(uSlopeRockStart * 0.55, uSlopeRockStart * 1.35, slope);
          soil = mix(soil, cliffSample * uCliffTint * 1.38, rockMask);

          // Distant snow-dusted Himavā crestline on Terai / northern foothill vistas
          float snowMask = uNorthSnow * smoothstep(26.0, 48.0, vWorldPos.y) * smoothstep(-155.0, -245.0, gXZ.y);
          soil = mix(soil, vec3(0.92, 0.94, 0.96), snowMask * 0.82);

          // Shoreline sand & submerged bed tint
          float shoreBand = 1.0 - smoothstep(-0.35, 0.60, vWorldPos.y - uWaterLevel);
          soil = mix(soil, uShoreTint * (0.88 + 0.22 * nFine.r), shoreBand * (1.0 - rockMask * 0.7) * 0.72);
          float deepBed = 1.0 - smoothstep(-1.35, -0.05, vWorldPos.y - uWaterLevel);
          soil = mix(soil, uBedTint, deepBed * 0.88);

          soil *= (1.0 - 0.62 * aoDab);
          diffuseColor.rgb = soil;
          `
        );
        shader.fragmentShader = shader.fragmentShader.replace(
          "#include <normal_fragment_maps>",
          `
          vec3 nEarth = texture2D(normalMap, earthUV).xyz * 2.0 - 1.0;
          vec3 nMoss = texture2D(duffNormal, mossUV).xyz * 2.0 - 1.0;
          vec3 nCliff = texture2D(cliffNormal, cliffUV).xyz * 2.0 - 1.0;
          vec3 mapN = mix(mix(nEarth, nMoss, coverMask), nCliff, rockMask);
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
          float splitT = uConfluenceSplit * smoothstep(-6.0, 14.0, wUV.x - 16.0 + wUV.y * 0.25);
          vec3 targetDeep = mix(deepCol, secondaryDeepCol, splitT);
          vec3 waterCol = mix(shoalCol, targetDeep, depthT);
          waterCol += shimmer * vec3(0.26, 0.32, 0.28);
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

      if (kind === "floor" || kind === "water" || kind === "flora" || kind === "rock" || kind === "bark") {
        shader.fragmentShader = shader.fragmentShader.replace(
          "#include <lights_fragment_end>",
          `
          #include <lights_fragment_end>
          reflectedLight.directDiffuse *= ${kind === "rock" ? "1.45" : "1.22"};
          reflectedLight.indirectDiffuse *= ${kind === "bark" || kind === "rock" ? "1.28" : "0.78"};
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
    disposableMaterials.push(mat);
  }

  const barkMat = new THREE.MeshStandardMaterial({ map: barkPair.map, normalMap: barkPair.normal, normalScale: new THREE.Vector2(1.85, 1.85), vertexColors: true, roughness: 0.90 });
  const rockMat = new THREE.MeshStandardMaterial({ map: rockPair.map, normalMap: rockPair.normal, normalScale: new THREE.Vector2(1.25, 1.25), vertexColors: true, roughness: 0.88, color: "#f2ece2" });
  const cliffMat = new THREE.MeshStandardMaterial({ map: cliffPair.map, normalMap: cliffPair.normal, normalScale: new THREE.Vector2(1.45, 1.45), vertexColors: true, roughness: 0.88, color: "#f6eee4" });
  const pebbleMat = new THREE.MeshStandardMaterial({ map: pebblePair.map, normalMap: pebblePair.normal, normalScale: new THREE.Vector2(1.3, 1.3), vertexColors: true, roughness: 0.90 });
  const clayMat = new THREE.MeshStandardMaterial({ map: primaryPair.map, normalMap: primaryPair.normal, normalScale: new THREE.Vector2(1.15, 1.15), vertexColors: true, roughness: 0.96 });
  const floraMat = new THREE.MeshStandardMaterial({ vertexColors: true, side: THREE.DoubleSide, roughness: 0.86 });
  applyWoodlandShader(barkMat, "bark");
  applyWoodlandShader(rockMat, "rock");
  applyWoodlandShader(cliffMat, "rock");
  applyWoodlandShader(pebbleMat, "rock");
  applyWoodlandShader(clayMat, "bark");
  applyWoodlandShader(floraMat, "flora");

  // --- Curated + Procedural Hero Trees (10+ species weighted by Walk Path stop!) ---
  const heroTrees = [];
  const ov = recipe.overrides || {};
  if (ov.bodhiTree) {
    heroTrees.push({ x: -18, z: -6, h: 24.5, species: "pipal", grand: true, ...treeTraits(rand, true) });
  }
  if (ov.twinSala) {
    heroTrees.push({ x: -22, z: -6, h: 28.5, species: "sala", ...treeTraits(rand, true) });
    heroTrees.push({ x: -14, z: -6, h: 25.0, species: "sala", ...treeTraits(rand, true) });
  }
  if (ov.birthSalaAndTank) {
    heroTrees.push({ x: -8, z: 12, h: 27.0, species: "sala", ...treeTraits(rand, true) });
    heroTrees.push({ x: -16, z: 15, h: 22.5, species: "sala", ...treeTraits(rand, true) });
  }
  if (ov.bhaddasalaTree) {
    heroTrees.push({ x: -12, z: -4, h: 26.5, species: "sala", ...treeTraits(rand, true) });
  }
  if (ov.naleruNimba) {
    heroTrees.push({ x: -10, z: -8, h: 18.5, species: "nimba", ...treeTraits(rand, true) });
  }
  if (recipe.archetypeId === "kosala_monastery_park") {
    heroTrees.push(
      { x: 46, z: 18, h: 24.0, species: "banyan", grand: true, ...treeTraits(rand, true) },
      { x: -72, z: -22, h: 17.5, species: "banyan", ...treeTraits(rand) },
      { x: -74, z: -4, h: 25.5, species: "sala", ...treeTraits(rand) },
      { x: -66, z: 11, h: 13.5, species: "mango", ...treeTraits(rand) },
      { x: -42, z: -12, h: 15.8, species: "bamboo", ...treeTraits(rand) },
      { x: -58, z: -26, h: 23.0, species: "palmyra", ...treeTraits(rand) }
    );
  }
  if (ov.gaggaraCampakaLake) {
    for (let i = 0; i < 6; i++) {
      const a = (i / 6) * Math.PI * 2;
      const cx = -42 + Math.cos(a) * 19.5;
      const cz = 16 + Math.sin(a) * 14.5;
      if (terrainField.getWaterSignedDistance(cx, cz) > 2.2) {
        heroTrees.push({ x: cx, z: cz, h: treeHeightForSpecies("campaka", rand()), species: "campaka", ...treeTraits(rand) });
      }
    }
  }

  const targetHeroCount = recipe.archetypeId === "western_doab_arid_scrub" ? 38 : recipe.archetypeId === "uruvela_braided_sandbank" ? 44 : 68;
  let htTries = 0;
  while (heroTrees.length < targetHeroCount && htTries < 2200) {
    htTries++;
    const x = -96 + rand() * 176;
    const z = -82 + rand() * 164;
    if (terrainField.getWaterSignedDistance(x, z) < 3.4) continue;
    if (terrainField.getSlope(x, z) > 0.36) continue;
    if (trailField.get(x, z, 0) > 0.32) continue;
    // Keep hero landmark clearings open
    if (ov.bodhiTree && Math.hypot(x + 18, z + 6) < 9.0) continue;
    if (ov.twinSala && Math.hypot(x + 18, z + 6) < 7.5) continue;
    if (ov.parileyyakaElephant && Math.hypot(x + 16, z + 2) < 8.5) continue;
    let tooClose = false;
    for (const h of heroTrees) {
      if (Math.hypot(x - h.x, z - h.z) < 9.8) {
        tooClose = true;
        break;
      }
    }
    if (tooClose) continue;
    const species = pickWeightedSpecies(recipe.speciesWeights, rand());
    heroTrees.push({ x, z, h: treeHeightForSpecies(species, rand()), species, ...treeTraits(rand) });
  }
  for (const t of heroTrees) {
    const baseCol = t.species === "banyan" || t.species === "pipal" ? 2.0 : t.species === "bamboo" ? 1.45 : 0.95;
    const gScale = Math.max(0.70, Math.min(1.45, (t.girth ?? 1) * Math.pow(t.h / 12.5, 0.35)));
    solidColliders.push({ x: t.x, z: t.z, r: baseCol * gScale });
  }

  // Fallen logs, vammika mounds & boulders sampled safely per recipe
  const fallenLogs = [];
  const logTarget = recipe.understory.fallen_logs ?? 10;
  for (let i = 0; i < logTarget * 4 && fallenLogs.length < logTarget; i++) {
    const x = -78 + rand() * 124;
    const z = -62 + rand() * 126;
    if (terrainField.getWaterSignedDistance(x, z) < 2.2 || trailField.get(x, z, 0) > 0.25 || terrainField.getSlope(x, z) > 0.30) continue;
    fallenLogs.push({ x, z, yaw: rand() * Math.PI, len: 3.4 + rand() * 1.5, r: 0.32 + rand() * 0.12 });
  }

  const vammikaMounds = [];
  const vmTarget = recipe.understory.vammika ?? 4;
  for (let i = 0; i < vmTarget * 5 && vammikaMounds.length < vmTarget; i++) {
    const x = -72 + rand() * 112;
    const z = -54 + rand() * 116;
    if (terrainField.getWaterSignedDistance(x, z) < 2.5 || trailField.get(x, z, 0) > 0.25 || terrainField.getSlope(x, z) > 0.28) continue;
    vammikaMounds.push({ x, z, scale: 0.85 + rand() * 0.38 });
  }

  const boulders = [];
  const bTarget = recipe.archetypeId === "magadha_quartzite_hills" ? 34 : recipe.archetypeId === "gangetic_diara_confluence" ? 14 : 24;
  for (let i = 0; i < bTarget * 5 && boulders.length < bTarget; i++) {
    const x = -80 + rand() * 136;
    const z = -66 + rand() * 132;
    if (terrainField.getWaterSignedDistance(x, z) < 1.6 || trailField.get(x, z, 0) > 0.28) continue;
    boulders.push({ x, z, sc: 0.9 + rand() * 0.65 });
    solidColliders.push({ x, z, r: 1.35 });
  }

  // 1. Build Geological & Cultural Landforms (bakes AO into trailField)
  const { updateGeology } = buildGeologyWorld({
    root,
    recipe,
    terrainField,
    trailField,
    rand,
    solidColliders,
    cliffMat,
    rockMat,
    pebbleMat,
    earthMat: clayMat,
  });

  // 2. Build 10-Species Botanical World (bakes AO into trailField)
  buildBotanicalWorld({
    root,
    recipe,
    terrainField,
    trailField,
    getTerrainHeight: terrainField.getTerrainHeight,
    getRiverCenterX: terrainField.getWaterCenterX,
    getRiverHalfWidth: terrainField.getWaterHalfWidth,
    getRiverSignedDistance: terrainField.getRiverSignedDistance,
    getPondSignedDistance: terrainField.getPondSignedDistance,
    pondCenter: terrainField.tank,
    waterLevel: terrainField.waterLevel,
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

  // 3. Instanced Near & Far Perimeter Forest (6 archetypes matching biome weights!)
  const archKeys = ["sala", "banyan", "palmyra", "pipal", "acacia", "palasa"];
  const nearBuckets = Object.fromEntries(archKeys.map((k) => [k, []]));
  const farBuckets = Object.fromEntries(archKeys.map((k) => [k, []]));
  const perimWeights = {
    sala: (recipe.speciesWeights.sala || 0) + (recipe.speciesWeights.simsapa || 0) * 0.5,
    banyan: (recipe.speciesWeights.banyan || 0) + (recipe.speciesWeights.mango || 0) * 0.7 + (recipe.speciesWeights.campaka || 0) * 0.5,
    palmyra: recipe.speciesWeights.palmyra || 0,
    pipal: (recipe.speciesWeights.pipal || 0) + (recipe.speciesWeights.nimba || 0) * 0.6,
    acacia: recipe.speciesWeights.acacia || 0,
    palasa: recipe.speciesWeights.palasa || 0,
  };
  const neutralTints = recipe.palette.aridity > 0.6
    ? ["#e2d7b4", "#efe3c2", "#d2ca9e", "#e8dcba"]
    : ["#ddebc8", "#eff5dc", "#d2e3c4", "#e6f0d2"];

  let tries = 0;
  let nearCount = 0;
  let farCount = 0;
  const nearMax = recipe.archetypeId === "western_doab_arid_scrub" ? 190 : 300;
  const farMax = recipe.archetypeId === "western_doab_arid_scrub" ? 310 : 480;
  while ((nearCount < nearMax || farCount < farMax) && tries < 14000) {
    tries++;
    const x = (rand() - 0.5) * 680;
    const z = (rand() - 0.5) * 660;
    const d = Math.hypot(x, z);
    if (d < 98 || d > 335) continue;
    if (x > -104 && x < 86 && z > -86 && z < 88) continue;
    if (terrainField.getWaterSignedDistance(x, z) < 3.8) continue;
    if (terrainField.getSlope(x, z) > 0.34) continue;
    const isNear = d < 175;
    if (isNear && nearCount >= nearMax) continue;
    if (!isNear && farCount >= farMax) continue;
    const kind = pickWeightedSpecies(perimWeights, rand());
    // Scale perimeter archetypes against real species base heights (~10.5m sala, ~8.5m banyan, ~11.4m palm, ~6.4m acacia)
    const perimBase = { sala: 10.6, banyan: 8.4, palmyra: 11.4, pipal: 9.2, acacia: 6.4, palasa: 7.4 }[kind] || 9.0;
    const targetH = treeHeightForSpecies(kind, rand());
    const sY = Math.max(0.55, Math.min(3.35, targetH / perimBase));
    const sXZ = Math.pow(sY, 0.58) * (0.82 + rand() * 0.36);
    const entry = {
      x,
      y: terrainField.getTerrainHeight(x, z),
      z,
      scaleXZ: sXZ,
      scaleY: sY,
      yaw: rand() * Math.PI * 2,
      tint: neutralTints[Math.floor(rand() * neutralTints.length)],
    };
    if (isNear) { nearBuckets[kind].push(entry); nearCount++; }
    else { farBuckets[kind].push(entry); farCount++; }
    if (Math.abs(x) < FIELD_HALF - 4 && Math.abs(z) < FIELD_HALF - 4) {
      trailField.dab(x, z, 3.2, 1, 0.58);
    }
  }

  // Finalize baked Trail + AO + Biome DataTexture
  const trailTex = trailField.createTexture();
  trailTexRef.value = trailTex;

  // 4. Sculpted 760 x 760 Heightmap Mesh (binds ONLY 3 ground PBR pairs = 6 samplers!)
  const terrainGeo = new THREE.PlaneGeometry(TERRAIN_SIZE, TERRAIN_SIZE, TERRAIN_SEGMENTS, TERRAIN_SEGMENTS);
  terrainGeo.rotateX(-Math.PI / 2);
  const posAttr = terrainGeo.attributes.position;
  for (let i = 0; i < posAttr.count; i++) {
    posAttr.setY(i, terrainField.getTerrainHeight(posAttr.getX(i), posAttr.getZ(i)));
  }
  terrainGeo.computeVertexNormals();
  const terrainMat = new THREE.MeshStandardMaterial({
    map: primaryPair.map,
    normalMap: primaryPair.normal,
    roughness: 0.95,
    metalness: 0.0,
  });
  applyWoodlandShader(terrainMat, "floor");
  const terrainMesh = new THREE.Mesh(terrainGeo, terrainMat);
  terrainMesh.receiveShadow = true;
  root.add(terrainMesh);

  // 5. Water Meshes (river / braided / mega-river / sangam / stepped tank)
  const waterMat = new THREE.MeshStandardMaterial({
    color: recipe.water.deepCol,
    transparent: true,
    opacity: 0.92,
    roughness: 0.22,
    metalness: 0.14,
  });
  applyWoodlandShader(waterMat, "water");

  if (recipe.water.mode !== "dry_nullah_or_tanks" || recipe.archetypeId === "western_doab_arid_scrub") {
    const riverSegs = 160;
    const rPos = [];
    const rUv = [];
    const rIdx = [];
    for (let i = 0; i <= riverSegs; i++) {
      const t = i / riverSegs;
      const z = lerp(-TERRAIN_SIZE / 2, TERRAIN_SIZE / 2, t);
      const cx = terrainField.getWaterCenterX(z);
      const hw = terrainField.getWaterHalfWidth(z) + 3.0;
      rPos.push(cx - hw, terrainField.waterLevel, z, cx + hw, terrainField.waterLevel, z);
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

    // Secondary Yamunā branch ribbon for Sangam confluence (Payāgapatiṭṭhāna)
    if (recipe.water.mode === "confluence_sangam") {
      const yPos = [];
      const yUv = [];
      const yIdx = [];
      const ySegs = 80;
      for (let i = 0; i <= ySegs; i++) {
        const t = i / ySegs;
        const z = lerp(-12, TERRAIN_SIZE / 2, t);
        const cx = 28.0 - Math.max(0, z + 6) * 0.85 + Math.sin(z * 0.02) * 5.0;
        const hw = 14.5;
        yPos.push(cx - hw, terrainField.waterLevel + 0.01, z, cx + hw, terrainField.waterLevel + 0.01, z);
        yUv.push(0, t, 1, t);
        if (i < ySegs) {
          const b = i * 2;
          yIdx.push(b, b + 2, b + 1, b + 1, b + 2, b + 3);
        }
      }
      const yGeo = new THREE.BufferGeometry();
      yGeo.setAttribute("position", new THREE.Float32BufferAttribute(yPos, 3));
      yGeo.setAttribute("uv", new THREE.Float32BufferAttribute(yUv, 2));
      yGeo.setIndex(yIdx);
      yGeo.computeVertexNormals();
      const yMesh = new THREE.Mesh(yGeo, waterMat);
      root.add(yMesh);
    }
  }

  if (terrainField.tank) {
    const tk = terrainField.tank;
    const pondSegs = recipe.water.tankStyle === "stepped_brick" ? 4 : 56;
    const pPos = [tk.x, terrainField.waterLevel, tk.z];
    const pUv = [0.5, 0.5];
    const pIdx = [];
    for (let i = 0; i <= pondSegs; i++) {
      const ang = recipe.water.tankStyle === "stepped_brick" ? Math.PI * 0.25 + (i / 4) * Math.PI * 2 : (i / pondSegs) * Math.PI * 2;
      const wob = recipe.water.tankStyle === "stepped_brick" ? 1.38 : 1.0 + Math.sin(ang * 3.0 + 0.8) * 0.08 + Math.cos(ang * 2.0 - 0.4) * 0.06;
      const rx = (tk.rx + 1.8) * wob;
      const rz = (tk.rz + 1.8) * wob;
      pPos.push(tk.x + Math.cos(ang) * rx, terrainField.waterLevel, tk.z + Math.sin(ang) * rz);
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
  }

  // 6. Living Ancient India Fauna (7 species including elephant, vultures, Sarus cranes!)
  const { updateFauna } = buildFaunaWorld({
    root,
    recipe,
    terrainField,
    getTerrainHeight: terrainField.getTerrainHeight,
    getRiverCenterX: terrainField.getWaterCenterX,
    getRiverHalfWidth: terrainField.getWaterHalfWidth,
    pondCenter: terrainField.tank,
    waterLevel: terrainField.waterLevel,
    rand,
    solidColliders,
    applyShader: applyWoodlandShader,
  });

  // 7. Mount 6 Perimeter Archetypes (Near shadow-casting + Far horizon ring)
  const oCrownMat = new THREE.MeshStandardMaterial({ color: "#ffffff", vertexColors: true, side: THREE.DoubleSide, roughness: 0.86 });
  applyWoodlandShader(oCrownMat, "flora");
  const dummy = new THREE.Object3D();
  const cTmp = new THREE.Color();
  const mountPerimeterRing = (buckets, castsShadow) => {
    for (const kind of archKeys) {
      const list = buckets[kind];
      if (!list || list.length === 0) continue;
      const arch = archetypes[kind];
      const tMesh = new THREE.InstancedMesh(arch.trunkGeo, barkMat, list.length);
      const cMesh = new THREE.InstancedMesh(arch.crownGeo, oCrownMat, list.length);
      list.forEach((tr, i) => {
        dummy.position.set(tr.x, tr.y - 0.15, tr.z);
        dummy.rotation.set(0, tr.yaw, 0);
        dummy.scale.set(tr.scaleXZ, tr.scaleY, tr.scaleXZ);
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
    // Water collision temporarily disabled so the walker can wade freely through rivers & tanks
    return { x: rx, z: rz };
  }

  function getWaterDepthAt(x, z) {
    const hasRiver = recipe.water.mode !== "dry_nullah_or_tanks" || recipe.archetypeId === "western_doab_arid_scrub";
    const inRiver = hasRiver && terrainField.getRiverSignedDistance(x, z) < 3.0;
    const inPond = Boolean(terrainField.tank) && terrainField.getPondSignedDistance(x, z) < 1.8;
    if (!inRiver && !inPond) return 0;
    return Math.max(0, terrainField.waterLevel - terrainField.getTerrainHeight(x, z));
  }

  function update(elapsed, dappleContrast = recipe.atmosphere.dappleContrast ?? 0.85) {
    sharedUniforms.tForest.value = elapsed;
    sharedUniforms.uDappleContrast.value = dappleContrast;
    updateFauna(elapsed);
    updateGeology(elapsed);
  }

  function dispose() {
    const sharedGeoSet = new Set(Object.values(archetypes).flatMap((a) => [a.trunkGeo, a.crownGeo]));
    root.traverse((obj) => {
      if (obj.geometry && !sharedGeoSet.has(obj.geometry)) {
        obj.geometry.dispose();
      }
    });
    for (const m of disposableMaterials) m.dispose();
    trailTex.dispose();
    scene.remove(root);
  }

  return {
    root,
    recipe,
    terrainMesh,
    getTerrainHeight: terrainField.getTerrainHeight,
    getWaterDepthAt,
    waterLevel: terrainField.waterLevel,
    getZoneAt: terrainField.getZoneAt,
    resolveCollision,
    update,
    dispose,
    minimapData: {
      recipe,
      terrainField,
      trailField,
      heroTrees,
    },
  };
}
