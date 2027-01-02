/**
 * Multi-biome continuous 760x760 Ancient India terrain engine for The Awakened One: Path of the Buddha.
 * Driven by declarative TerrainRecipes exported from databases/buddha_map.db
 * (all 65 Walk Path stops across 45 unique places & 8 physiographic archetypes).
 *
 * Keeps WebGL texture samplers strictly <= 9 by binding only the active recipe's
 * 3 ground PBR pairs (primary, secondary, cliff) from the shared 8-pair CC0 cache.
 */
import * as THREE from "three";
import { lerp, mulberry32 } from "../math_utils.js";
import {
  TERRAIN_SIZE,
  TERRAIN_SEGMENTS,
  FIELD_HALF,
  PLAYABLE_MIN_X,
  PLAYABLE_MAX_X,
  PLAYABLE_MIN_Z,
  PLAYABLE_MAX_Z,
} from "../world_bounds.js";
import {
  buildBotanicalWorld,
  buildDistantArchetypeGeometries,
  buildFarPerimeterArchetypeGeometries,
  CARD_KINDS,
  createFoliageCardTextures,
  SPECIES_HEIGHT_RANGES,
  treeHeightForSpecies,
  treeTraits,
  pickWeightedSpecies,
} from "../flora/index.js";
import { buildGeologyWorld } from "../geology_builder.js";
import { buildFaunaWorld, createFaunaTextures } from "../fauna/index.js";
import { planSettlementLayout, buildArchitectureWorld } from "../architecture/index.js";
import { buildCityHorizonArchetypes, mountCityHorizon } from "../architecture/city_horizon.js";
import { getStopRecipe } from "../../data/walk_path_recipes.js";
import { createTerrainField } from "./terrain_field.js";
import { TrailField } from "./trail_field.js";
import { createWoodlandShaderApplier } from "./woodland_shaders.js";
import { CollisionWorld } from "../collision.js";

export {
  TERRAIN_SIZE,
  TERRAIN_SEGMENTS,
  FIELD_SIZE,
  FIELD_HALF,
  FIELD_RES,
} from "../world_bounds.js";
export { SPECIES_HEIGHT_RANGES };
export const MAX_WADE_DEPTH = 0.65;

const TEXTURE_FALLBACKS = {
  ochre_earth: "#8a6d4b",
  meadow_duff: "#6d7a3c",
  bark_sal: "#5f5640",
  mossy_rock: "#6c6b57",
  river_sand: "#d8be8e",
  ganges_pebbles: "#b5aca0",
  cracked_arid_earth: "#bc7e56",
  cliff_quartzite: "#96857a",
  clay_plaster: "#e6d2b4",
  ancient_brick: "#b86444",
  thatch_reed: "#c2a164",
  terracotta_tile: "#b85538",
  teak_timber: "#61432d",
};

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
  const foliageCardTextures = createFoliageCardTextures();
  const faunaTextures = createFaunaTextures();
  const archetypes = buildDistantArchetypeGeometries();
  const farArchetypes = buildFarPerimeterArchetypeGeometries();
  const horizonArchetypes = buildCityHorizonArchetypes();
  _sharedAssets = { pairs, noiseTex, foliageCardTextures, faunaTextures, archetypes, farArchetypes, horizonArchetypes };
  return _sharedAssets;
}

/**
 * Builds a complete disposable 760x760 terrain world from a Walk Path TerrainRecipe.
 * Defaults to Savatthi stop #41 if no recipe is passed.
 */
export function buildWorldTerrain(scene, recipeInput = null, qualityProfile = null) {
  const recipe = recipeInput || getStopRecipe("savatthi");
  const { pairs, noiseTex, foliageCardTextures, faunaTextures, archetypes, farArchetypes, horizonArchetypes } = getSharedTerrainAssets();
  const rand = mulberry32(recipe.seed || 20261231);
  const terrainField = createTerrainField(recipe);
  const trailField = new TrailField(recipe, terrainField);
  const colliders = new CollisionWorld();
  const startSpot = (recipe.zones && recipe.zones[0]) || { x: -12, z: -6 };

  const root = new THREE.Group();
  root.name = `terrain_${recipe.placeSlug}_${recipe.order}`;
  scene.add(root);

  const primaryPair = pairs[recipe.textures.primary] || pairs.ochre_earth;
  const secondaryPair = pairs[recipe.textures.secondary] || pairs.meadow_duff;
  const cliffPair = pairs[recipe.textures.cliff] || pairs.cliff_quartzite;
  const barkPair = pairs.bark_sal;
  const rockPair = pairs.mossy_rock;
  const pebblePair = pairs.ganges_pebbles;
  const plasterPair = pairs.clay_plaster;
  const brickPair = pairs.ancient_brick;
  const thatchPair = pairs.thatch_reed;
  const tilePair = pairs.terracotta_tile;
  const timberPair = pairs.teak_timber;

  const trailTexRef = { value: null };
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
    uAvatarPos: { value: new THREE.Vector3(0, 1.4, 0) },
    deepCol: { value: new THREE.Color(recipe.water.deepCol) },
    secondaryDeepCol: { value: new THREE.Color(recipe.water.secondaryDeepCol || recipe.water.deepCol) },
    shoalCol: { value: new THREE.Color(recipe.water.shoalCol) },
  };

  const applyBaseShader = createWoodlandShaderApplier(sharedUniforms, {
    secondaryPair,
    cliffPair,
    trailTexRef,
  });
  const disposableMaterials = new Set();
  function applyWoodlandShader(mat, kind) {
    applyBaseShader(mat, kind);
    disposableMaterials.add(mat);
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

  const archMats = {
    brick: new THREE.MeshStandardMaterial({ map: brickPair.map, normalMap: brickPair.normal, normalScale: new THREE.Vector2(1.15, 1.15), vertexColors: true, roughness: 0.90 }),
    plaster: new THREE.MeshStandardMaterial({ map: plasterPair.map, normalMap: plasterPair.normal, normalScale: new THREE.Vector2(0.85, 0.85), vertexColors: true, roughness: 0.94 }),
    thatch: new THREE.MeshStandardMaterial({ map: thatchPair.map, normalMap: thatchPair.normal, normalScale: new THREE.Vector2(1.25, 1.25), vertexColors: true, roughness: 0.96, side: THREE.DoubleSide }),
    tile: new THREE.MeshStandardMaterial({ map: tilePair.map, normalMap: tilePair.normal, normalScale: new THREE.Vector2(1.15, 1.15), vertexColors: true, roughness: 0.86, side: THREE.DoubleSide }),
    timber: new THREE.MeshStandardMaterial({ map: timberPair.map, normalMap: timberPair.normal, normalScale: new THREE.Vector2(1.05, 1.05), vertexColors: true, roughness: 0.88 }),
    fabric: new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.92, side: THREE.DoubleSide }),
    dark: new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.98, side: THREE.DoubleSide }),
  };
  for (const m of Object.values(archMats)) applyWoodlandShader(m, "arch");

  // Foliage card materials (shared by all 11 hero trees AND 6 perimeter archetypes)
  const cardMats = {};
  const cardDepthMats = {};
  for (const ck of CARD_KINDS) {
    const m = new THREE.MeshStandardMaterial({
      color: "#ffffff",
      map: foliageCardTextures[ck],
      alphaTest: 0.42,
      vertexColors: true,
      side: THREE.DoubleSide,
      roughness: 0.84,
    });
    applyWoodlandShader(m, "foliage_card");
    cardMats[ck] = m;

    const dm = new THREE.MeshDepthMaterial({
      depthPacking: THREE.RGBADepthPacking,
      map: foliageCardTextures[ck],
      alphaTest: 0.42,
    });
    cardDepthMats[ck] = dm;
    disposableMaterials.add(dm);
  }

  // Plan settlement footprints BEFORE procedural trees/logs/boulders so streets & interiors stay clear
  const settlementLayout = planSettlementLayout(recipe, terrainField, trailField, rand);

  // Curated + Procedural Hero Trees (11 species weighted by Walk Path stop)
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
    heroTrees.push({ x: -14, z: -10.5, h: 18.5, species: "nimba", ...treeTraits(rand, true) });
  }
  if (recipe.archetypeId === "kosala_monastery_park") {
    heroTrees.push(
      { x: 46, z: 18, h: 24.0, species: "banyan", grand: true, ...treeTraits(rand, true) },
      { x: -72, z: -22, h: 17.5, species: "banyan", ...treeTraits(rand) },
      { x: -74, z: -4, h: 25.5, species: "sala", ...treeTraits(rand) },
      { x: -66, z: 11, h: 13.5, species: "mango", ...treeTraits(rand) },
      { x: -62, z: 16, h: 14.5, species: "bamboo", ...treeTraits(rand) },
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
    if (ov.bodhiTree && Math.hypot(x + 18, z + 6) < 9.0) continue;
    if (ov.twinSala && Math.hypot(x + 18, z + 6) < 7.5) continue;
    if (ov.parileyyakaElephant && Math.hypot(x + 16, z + 2) < 8.5) continue;
    if (Math.hypot(x - startSpot.x, z - startSpot.z) < 5.5) continue;
    // Keep default Jetavana Grove & Tank camera (~(-28, +14)) -> walker (-49, -14) sightline completely clear
    if (recipe.archetypeId === "kosala_monastery_park" && (Math.hypot(x + 41, z - 1) < 16.0 || Math.hypot(x + 31, z - 11) < 19.0)) continue;
    // Keep foreground camera sightlines clear around Savatthi gate/lane & Kosambi bluff
    if (recipe.placeSlug === "savatthi" && Math.hypot(x + 27, z + 15) < 9.5) continue;
    if (recipe.placeSlug === "savatthi" && Math.hypot(x - 1, z + 22) < 9.5) continue;
    if (recipe.placeSlug === "kosambi" && Math.hypot(x + 8, z + 3) < 15.0) continue;
    if (recipe.placeSlug === "pataligama" && Math.hypot(x + 28, z - 2) < 13.0) continue;
    if (settlementLayout.isBlocked(x, z, 2.2, true)) continue;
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
    const baseCol = t.grand
      ? 1.85
      : t.species === "banyan" || t.species === "pipal"
        ? 1.45
        : t.species === "bamboo"
          ? 1.25
          : t.species === "palmyra" || t.species === "acacia"
            ? 0.52
            : 0.78;
    const gScale = Math.max(0.70, Math.min(1.45, (t.girth ?? 1) * Math.pow(t.h / 12.5, 0.35)));
    colliders.addCircle(t.x, t.z, baseCol * gScale, "tree");
  }

  // Fallen logs, vammika mounds & boulders sampled safely per recipe
  const fallenLogs = [];
  const logTarget = recipe.understory.fallen_logs ?? 10;
  for (let i = 0; i < logTarget * 4 && fallenLogs.length < logTarget; i++) {
    const x = -78 + rand() * 124;
    const z = -62 + rand() * 126;
    if (terrainField.getWaterSignedDistance(x, z) < 2.2 || trailField.get(x, z, 0) > 0.25 || terrainField.getSlope(x, z) > 0.30) continue;
    if (Math.hypot(x - startSpot.x, z - startSpot.z) < 5.0) continue;
    if (settlementLayout.isBlocked(x, z, 2.4)) continue;
    fallenLogs.push({ x, z, yaw: rand() * Math.PI, len: 3.4 + rand() * 1.5, r: 0.32 + rand() * 0.12 });
  }

  const vammikaMounds = [];
  const vmTarget = recipe.understory.vammika ?? 4;
  for (let i = 0; i < vmTarget * 5 && vammikaMounds.length < vmTarget; i++) {
    const x = -72 + rand() * 112;
    const z = -54 + rand() * 116;
    if (terrainField.getWaterSignedDistance(x, z) < 2.5 || trailField.get(x, z, 0) > 0.25 || terrainField.getSlope(x, z) > 0.28) continue;
    if (Math.hypot(x - startSpot.x, z - startSpot.z) < 4.5) continue;
    if (settlementLayout.isBlocked(x, z, 2.6)) continue;
    vammikaMounds.push({ x, z, scale: 0.85 + rand() * 0.38 });
  }

  const boulders = [];
  const bTarget = recipe.archetypeId === "magadha_quartzite_hills" ? 34 : recipe.archetypeId === "gangetic_diara_confluence" ? 14 : 24;
  for (let i = 0; i < bTarget * 5 && boulders.length < bTarget; i++) {
    const x = -80 + rand() * 136;
    const z = -66 + rand() * 132;
    if (terrainField.getWaterSignedDistance(x, z) < 1.6 || trailField.get(x, z, 0) > 0.28) continue;
    if (Math.hypot(x - startSpot.x, z - startSpot.z) < 5.0) continue;
    if (settlementLayout.isBlocked(x, z, 2.6)) continue;
    const sc = 0.9 + rand() * 0.65;
    boulders.push({ x, z, sc });
    colliders.addCircle(x, z, sc * 0.95, "boulder");
  }

  // 1. Build Geological & Cultural Landforms (bakes AO into trailField)
  const { updateGeology, occluderMeshes: geoOccluders = [] } = buildGeologyWorld({
    root,
    recipe,
    terrainField,
    trailField,
    rand,
    solidColliders: colliders,
    cliffMat,
    rockMat,
    pebbleMat,
    earthMat: clayMat,
  });

  // Water material shared by river, lotus tank & defensive moats
  const moatWaterMat = new THREE.MeshStandardMaterial({
    color: "#2c6466",
    roughness: 0.22,
    metalness: 0.14,
    transparent: true,
    opacity: 0.90,
  });
  disposableMaterials.add(moatWaterMat);

  // 1b. Build 5th-century BCE Architecture & Settlement Assets (bakes AO into trailField)
  const { footprints: settlementFootprints, occluderMeshes: archOccluders = [] } = buildArchitectureWorld({
    root,
    layout: settlementLayout,
    terrainField,
    trailField,
    rand,
    solidColliders: colliders,
    archMats,
    waterMat: moatWaterMat,
  });

  // 1c. Mount ultra-light instanced outer-city skyline in city horizon sector (3 draw calls)
  mountCityHorizon({
    root,
    terrainField,
    rand,
    qualityProfile,
    citySectorFn: settlementLayout.citySector,
    horizonArchetypes,
    applyShader: applyWoodlandShader,
    baseCount: recipe.placeSlug === "savatthi" ? 185 : 135,
  });

  // 2. Build 11-Species Botanical World (bakes AO into trailField)
  buildBotanicalWorld({
    root,
    recipe,
    terrainField,
    trailField,
    settlementLayout,
    qualityProfile,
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
    solidColliders: colliders,
    barkMat,
    rockMat,
    floraMat,
    clayMat,
    cardMats,
    cardDepthMats,
  });

  // 3. Instanced Near & Far Perimeter Forest (6 archetypes matching biome weights)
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
  const nearMul = qualityProfile?.nearTreesMul ?? 1.0;
  const farMul = qualityProfile?.farTreesMul ?? 1.0;
  const nearMax = Math.round((recipe.archetypeId === "western_doab_arid_scrub" ? 160 : 250) * nearMul);
  const farMax = Math.round((recipe.archetypeId === "western_doab_arid_scrub" ? 280 : 440) * farMul);
  while ((nearCount < nearMax || farCount < farMax) && tries < 14000) {
    tries++;
    const x = (rand() - 0.5) * 680;
    const z = (rand() - 0.5) * 660;
    const d = Math.hypot(x, z);
    if (d < 98 || d > 335) continue;
    if (x > -104 && x < 86 && z > -86 && z < 88) continue;
    if (terrainField.getWaterSignedDistance(x, z) < 3.8) continue;
    if (terrainField.getSlope(x, z) > 0.34) continue;
    // Leave outer-city skyline sector mostly open so rooftops dominate instead of forest
    if (settlementLayout.citySector && settlementLayout.citySector(x, z, false) && rand() < 0.88) continue;
    const isNear = d < 148;
    if (isNear && nearCount >= nearMax) continue;
    if (!isNear && farCount >= farMax) continue;
    const kind = pickWeightedSpecies(perimWeights, rand());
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

  // 4. Sculpted 760 x 760 Heightmap Mesh (binds ONLY 3 ground PBR pairs = 6 samplers)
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

  // 6. Living Ancient India Fauna (8 species including humped Zebu cattle)
  const { updateFauna, getFaunaPositions } = buildFaunaWorld({
    root,
    recipe,
    terrainField,
    settlementLayout,
    faunaTextures,
    getTerrainHeight: terrainField.getTerrainHeight,
    getRiverCenterX: terrainField.getWaterCenterX,
    getRiverHalfWidth: terrainField.getWaterHalfWidth,
    pondCenter: terrainField.tank,
    waterLevel: terrainField.waterLevel,
    rand,
    solidColliders: colliders,
    applyShader: applyWoodlandShader,
  });

  // 7. Mount 6 Perimeter Archetypes (branched trunks + alpha-cutout leaf-sprig cards)
  const dummy = new THREE.Object3D();
  const cTmp = new THREE.Color();
  const mountPerimeterRing = (buckets, archSet, castsShadow) => {
    for (const kind of archKeys) {
      const list = buckets[kind];
      if (!list || list.length === 0) continue;
      const arch = archSet[kind];
      const ck = arch.cardKind || "broadleaf";
      const tMesh = new THREE.InstancedMesh(arch.trunkGeo, barkMat, list.length);
      const cMesh = new THREE.InstancedMesh(arch.crownGeo, cardMats[ck], list.length);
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
      if (castsShadow) cMesh.customDepthMaterial = cardDepthMats[ck];
      tMesh.receiveShadow = true;
      cMesh.receiveShadow = true;
      root.add(tMesh, cMesh);
    }
  };
  const nearArchSet = qualityProfile?.id === "low" ? farArchetypes : archetypes;
  mountPerimeterRing(nearBuckets, nearArchSet, qualityProfile?.id !== "low");
  mountPerimeterRing(farBuckets, farArchetypes, false);

  const cameraOccluders = [terrainMesh, ...archOccluders, ...geoOccluders];

  function getWaterDepthAt(x, z) {
    const hasRiver = recipe.water.mode !== "dry_nullah_or_tanks" || recipe.archetypeId === "western_doab_arid_scrub";
    const inRiver = hasRiver && terrainField.getRiverSignedDistance(x, z) < 3.0;
    const inPond = Boolean(terrainField.tank) && terrainField.getPondSignedDistance(x, z) < 1.8;
    if (!inRiver && !inPond) return 0;
    return Math.max(0, terrainField.waterLevel - terrainField.getTerrainHeight(x, z));
  }

  function resolveDeepWater(rx, rz, prevX, prevZ) {
    const depth = getWaterDepthAt(rx, rz);
    if (depth <= MAX_WADE_DEPTH) return null;

    const e = 0.6;
    const gx = getWaterDepthAt(rx + e, rz) - getWaterDepthAt(rx - e, rz);
    const gz = getWaterDepthAt(rx, rz + e) - getWaterDepthAt(rx, rz - e);
    const gLen = Math.hypot(gx, gz);
    let nx = 1;
    let nz = 0;
    if (gLen > 1e-4) {
      nx = -gx / gLen;
      nz = -gz / gLen;
    } else {
      const pdx = prevX - rx;
      const pdz = prevZ - rz;
      const pd = Math.hypot(pdx, pdz);
      if (pd > 1e-5) {
        nx = pdx / pd;
        nz = pdz / pd;
      }
    }

    if ((prevX !== rx || prevZ !== rz) && getWaterDepthAt(prevX, prevZ) <= MAX_WADE_DEPTH) {
      let lo = 0;
      let hi = 1;
      for (let i = 0; i < 6; i++) {
        const mid = (lo + hi) * 0.5;
        const mx = lerp(prevX, rx, mid);
        const mz = lerp(prevZ, rz, mid);
        if (getWaterDepthAt(mx, mz) <= MAX_WADE_DEPTH) lo = mid;
        else hi = mid;
      }
      let sx = lerp(prevX, rx, lo);
      let sz = lerp(prevZ, rz, lo);
      if (getWaterDepthAt(sx, sz) > MAX_WADE_DEPTH) {
        sx += nx * 0.02;
        sz += nz * 0.02;
      }
      return { x: sx, z: sz, collided: true, normalX: nx, normalZ: nz };
    }

    // Fallback (e.g., direct jumpTo into deep channel): march out along shallow gradient
    let cx = rx;
    let cz = rz;
    for (let s = 0; s < 16; s++) {
      const lx = getWaterDepthAt(cx + e, cz) - getWaterDepthAt(cx - e, cz);
      const lz = getWaterDepthAt(cx, cz + e) - getWaterDepthAt(cx, cz - e);
      const ll = Math.hypot(lx, lz);
      if (ll > 1e-4) {
        nx = -lx / ll;
        nz = -lz / ll;
      }
      cx += nx * 0.5;
      cz += nz * 0.5;
      if (getWaterDepthAt(cx, cz) <= MAX_WADE_DEPTH) break;
    }
    return { x: cx, z: cz, collided: true, normalX: nx, normalZ: nz };
  }

  colliders.setWaterConstraint(resolveDeepWater);
  colliders.finalize();

  function isInMoat(x, z, pad = 0.8) {
    for (const m of settlementLayout.moats || []) {
      if (Math.abs(x - m.x) < m.w * 0.5 + pad && Math.abs(z - m.z) < m.d * 0.5 + pad) {
        return true;
      }
    }
    return false;
  }

  const startPosition = colliders.findNearestClearSpot(startSpot.x, startSpot.z, {
    extraClearance: 0.5,
    maxRadius: 28,
    step: 0.75,
    predicate: (x, z) =>
      terrainField.getWaterSignedDistance(x, z) >= 1.5 &&
      !isInMoat(x, z, 0.8) &&
      terrainField.getSlope(x, z) <= 0.34,
  });

  function resolveCollision(x, z) {
    return colliders.resolvePoint(x, z);
  }

  function moveWithCollision(fromX, fromZ, toX, toZ) {
    return colliders.move(fromX, fromZ, toX, toZ);
  }

  function isPositionClear(x, z, extraClearance = 0) {
    return colliders.isClear(x, z, extraClearance);
  }

  function getCollisionHits(x, z, extraClearance = 0) {
    return colliders.getHits(x, z, extraClearance);
  }

  const causeways = settlementLayout.items.filter((it) => it.type === "causeway");
  function getSurfaceKind(x, z) {
    if (getWaterDepthAt(x, z) > 0.04) return "water";
    for (const cw of causeways) {
      const cwLen = cw.bridgeLen ?? 7.4;
      const cwW = cw.width ?? 4.6;
      if (Math.abs(x - cw.x) <= cwLen * 0.5 && Math.abs(z - cw.z) <= cwW * 0.5) {
        return "wood";
      }
    }
    if (trailField.get(x, z, 0) > 0.35) return "path";
    return "earth";
  }

  function update(elapsed, dappleContrast = recipe.atmosphere.dappleContrast ?? 0.85, avatarPos = null) {
    sharedUniforms.tForest.value = elapsed;
    sharedUniforms.uDappleContrast.value = dappleContrast;
    if (avatarPos) {
      sharedUniforms.uAvatarPos.value.set(avatarPos.x, avatarPos.y + 1.35, avatarPos.z);
    }
    updateFauna(elapsed);
    updateGeology(elapsed);
  }

  /**
   * Disposes every per-world geometry, material (including fauna & geology materials),
   * and the baked trail DataTexture without touching shared cached assets.
   */
  function dispose() {
    const sharedGeoSet = new Set([
      ...Object.values(archetypes).flatMap((a) => [a.trunkGeo, a.crownGeo]),
      ...Object.values(farArchetypes).flatMap((a) => [a.trunkGeo, a.crownGeo]),
      ...Object.values(horizonArchetypes),
    ]);
    const geosToDispose = new Set();
    const matsToDispose = new Set(disposableMaterials);

    root.traverse((obj) => {
      if (obj.geometry && !sharedGeoSet.has(obj.geometry)) {
        geosToDispose.add(obj.geometry);
      }
      if (obj.material) {
        if (Array.isArray(obj.material)) {
          for (const m of obj.material) {
            if (m) matsToDispose.add(m);
          }
        } else {
          matsToDispose.add(obj.material);
        }
      }
    });

    for (const g of geosToDispose) g.dispose();
    for (const m of matsToDispose) m.dispose();
    trailTex.dispose();
    scene.remove(root);
  }

  return {
    root,
    recipe,
    terrainMesh,
    cameraOccluders,
    getTerrainHeight: terrainField.getTerrainHeight,
    getWaterDepthAt,
    getWaterSignedDistance: terrainField.getWaterSignedDistance,
    getSurfaceKind,
    waterLevel: terrainField.waterLevel,
    getZoneAt: terrainField.getZoneAt,
    sampleSurfaceMotion: terrainField.sampleSurfaceMotion,
    resolveCollision,
    moveWithCollision,
    isPositionClear,
    getCollisionHits,
    isInMoat,
    startPosition,
    colliderCount: colliders.count,
    update,
    dispose,
    getFaunaPositions,
    settlementFootprints,
    minimapData: {
      recipe,
      terrainField,
      trailField,
      heroTrees,
      settlementFootprints,
      moats: settlementLayout.moats || [],
    },
  };
}
