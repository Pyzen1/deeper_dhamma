/**
 * Cohesive human-scale Ancient India (5th-century BCE) 3D botanical builder.
 * Metric scale: 1 world unit ≈ 1 meter (walker ≈ 1.75m, trees 4.5-38m, wildflowers 0.22-0.52m).
 *
 * Includes:
 *   - 11 hero tree species & 6 instanced distant perimeter archetypes
 *   - Mossy fallen sala logs, fluted Vammika termite mounds (MN 23), boulders
 *   - Kusa/Kans grass, cattails, ferns, Indian wildflowers, lotuses, dry scrub, turf, fallen leaves
 */
import * as THREE from "three";
import { MeshChunk } from "../mesh_chunk.js";
import { TAU, createRngHelpers } from "../math_utils.js";
import { PLAYABLE_MIN_X, PLAYABLE_MAX_X, PLAYABLE_MIN_Z, PLAYABLE_MAX_Z } from "../world_bounds.js";
import { getBotanicalPalettes } from "./species_catalog.js";
import { createUnderstoryBuilders } from "./understory.js";
import { createHeroTreeBuilders } from "./hero_trees.js";

export {
  buildDistantArchetypeGeometries,
  buildFarPerimeterArchetypeGeometries,
} from "./perimeter_archetypes.js";
export {
  CARD_KINDS,
  createFoliageCardTextures,
} from "./foliage_cards.js";
export {
  SPECIES_HEIGHT_RANGES,
  sampleHeightT,
  treeHeightForSpecies,
  treeTraits,
  pickWeightedSpecies,
  getBotanicalPalettes,
} from "./species_catalog.js";

export function buildBotanicalWorld({
  root,
  recipe,
  terrainField,
  trailField,
  settlementLayout,
  qualityProfile,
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
  cardMats,
  cardDepthMats,
}) {
  const chunks = new Map();
  const getChunk = (x, z, kind = "flora") => {
    const key = `${kind}:${Math.floor(x / 56)}:${Math.floor(z / 56)}`;
    let ch = chunks.get(key);
    if (!ch) {
      ch = new MeshChunk(kind);
      chunks.set(key, ch);
    }
    return ch;
  };
  const getCardChunk = (x, z, cardKind = "broadleaf") => {
    const key = `card:${cardKind}:${Math.floor(x / 84)}:${Math.floor(z / 84)}`;
    let ch = chunks.get(key);
    if (!ch) {
      ch = new MeshChunk(`card:${cardKind}`, { withBend: true, withCustomNormals: true });
      chunks.set(key, ch);
    }
    return ch;
  };

  const { range, pick } = createRngHelpers(rand);
  const aridity = recipe?.palette?.aridity ?? 0.22;
  const palettes = getBotanicalPalettes(aridity);
  const { dryLeaves } = palettes;

  const understory = createUnderstoryBuilders({
    getChunk,
    getTerrainHeight,
    getRiverSignedDistance,
    getPondSignedDistance,
    trailField,
    solidColliders,
    waterLevel,
    rand,
    palettes,
  });

  const trees = createHeroTreeBuilders({
    getChunk,
    getCardChunk,
    getTerrainHeight,
    trailField,
    rand,
    palettes,
    addBlossomCarpet: understory.addBlossomCarpet,
  });

  // 1. Build all 11 hero Ancient Indian tree species with per-tree traits
  for (const t of heroTrees) {
    const opts = { girth: t.girth ?? 1.0, foliage: t.foliage ?? 1.0, spread: t.spread ?? 1.0 };
    if (t.species === "banyan") trees.addBanyanTree(t.x, t.z, t.h, Boolean(t.grand), opts);
    else if (t.species === "sala") trees.addSalaTree(t.x, t.z, t.h, opts);
    else if (t.species === "mango") trees.addMangoTree(t.x, t.z, t.h, opts);
    else if (t.species === "bamboo") trees.addBambooClump(t.x, t.z, t.h, opts);
    else if (t.species === "palmyra") trees.addPalmyraPalm(t.x, t.z, t.h, opts);
    else if (t.species === "pipal") trees.addPipalTree(t.x, t.z, t.h, Boolean(t.grand), opts);
    else if (t.species === "palasa") trees.addPalasaTree(t.x, t.z, t.h, opts);
    else if (t.species === "nimba") trees.addNimbaTree(t.x, t.z, t.h, opts);
    else if (t.species === "acacia") trees.addAcaciaTree(t.x, t.z, t.h, opts);
    else if (t.species === "campaka") trees.addCampakaOrSimsapaTree(t.x, t.z, t.h, "campaka", opts);
    else if (t.species === "simsapa") trees.addCampakaOrSimsapaTree(t.x, t.z, t.h, "simsapa", opts);
    understory.addBotanicalCollar(t.x, t.z, ((t.species === "banyan" || t.species === "pipal") ? 2.4 : 1.5) * (0.8 + opts.girth * 0.2), false);
  }

  // Golden-cream Sala blossom carpet at Kusinara Twin Sala & Lumbini Birth Grove
  if (recipe?.overrides?.twinSala) {
    understory.addBlossomCarpet(-18, -6, 9.5, recipe.overrides.blossomColors || ["#f6ebc2", "#eedca0", "#fbf4dc"], 260);
  } else if (recipe?.overrides?.birthSalaAndTank) {
    understory.addBlossomCarpet(-8, 12, 8.5, recipe.overrides.blossomColors || ["#f6ecc0", "#eee0a8", "#faf4d8"], 220);
  }

  // 2. Mossy Fallen Logs
  for (const log of fallenLogs) {
    understory.addFallenLog(log.x, log.z, log.yaw, log.len, log.r);
  }

  // 3. Fluted Vammika Termite Mounds (MN 23)
  for (const vm of vammikaMounds) {
    understory.addVammikaMound(vm.x, vm.z, vm.scale);
  }

  // 4. Sandstone Boulder Clusters
  for (const b of boulders) {
    understory.addBoulder(b.x, b.z, b.sc * 1.1, true);
    for (let k = 0; k < 4; k++) {
      const a = rand() * TAU;
      understory.addBoulder(b.x + b.sc * 1.05 * Math.cos(a), b.z + b.sc * 0.92 * Math.sin(a), b.sc * range(0.24, 0.50), k === 0);
    }
    understory.addBotanicalCollar(b.x, b.z, b.sc * 1.1, true);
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
    if (settlementLayout && settlementLayout.isBlocked(x, z, 0.35, true)) return false;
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
      if (i % 3 !== 0 && recipe?.water?.tankStyle !== "stepped_brick") understory.addBoulder(px, pz, range(0.32, 0.78), false);
      if (rand() < 0.55) understory.addKusaGrass(px, pz, range(0.75, 1.08));
      else if (rand() < 0.45 && (uCfg.cattails || 0) > 20) understory.addCattailReeds(px, pz, range(0.85, 1.18));
      if (i % 7 === 1) understory.addIndianWildflowerCluster(px, pz, i % 2 === 0 ? "marigold" : "jasmine", 1.05);
    }
    const lotusCount = recipe?.water?.tankStyle === "hot_spring" ? 0 : 28;
    for (let i = 0; i < lotusCount; i++) {
      const a = rand() * TAU;
      const rr = 0.22 + rand() * 0.62;
      understory.addLotus(pondCenter.x + Math.cos(a) * pondCenter.rx * rr, pondCenter.z + Math.sin(a) * pondCenter.rz * rr, range(0.45, 0.88), i % 2 === 0);
    }
  }

  const rhw = getRiverHalfWidth(0);
  const calmRiver = recipe?.water?.mode !== "braided_channels" && recipe?.water?.mode !== "dry_nullah_or_tanks";
  if (calmRiver) {
    for (let z = -54; z <= 66; z += 7.0) {
      const rx = getRiverCenterX(z) - (getRiverHalfWidth(z) - range(2.2, 5.2));
      if (recipe?.water?.mode === "mega_river_diara") understory.addCattailReeds(rx, z, range(0.9, 1.25));
      else understory.addLotus(rx, z + range(-1.8, 1.8), range(0.42, 0.85), rand() > 0.35);
    }
  }
  for (let z = -66; z <= 72; z += 4.6) {
    const rx = getRiverCenterX(z) - (getRiverHalfWidth(z) + range(0.2, 1.3));
    if (rand() < 0.72 && recipe?.water?.mode !== "braided_channels") understory.addBoulder(rx, z, range(0.38, 0.88), false);
    if (rand() < 0.68) understory.addKansReedClump(rx - 1.3, z, range(0.75, 1.15));
    else if (rand() < 0.45) understory.addKusaGrass(rx - 1.1, z, range(0.8, 1.2));
  }

  if (recipe?.water?.mode === "braided_channels") {
    for (let i = 0; i < 42; i++) {
      const z = -58 + rand() * 116;
      const cx = getRiverCenterX(z) + (rand() - 0.5) * rhw * 1.65;
      if (getTerrainHeight(cx, z) > waterLevel + 0.08) {
        understory.addKansReedClump(cx, z, range(0.78, 1.18));
      }
    }
  }

  const uMul = qualityProfile?.understoryMul ?? 1.0;
  const tMul = qualityProfile?.turfMul ?? 1.0;

  // 6. Pinnate Ferns
  const fernCount = Math.round((uCfg.ferns ?? 320) * uMul);
  for (let i = 0; i < fernCount; i++) {
    const inForest = recipe?.archetypeId === "kosala_monastery_park" && i < fernCount * 0.6;
    const x = inForest ? -86 + rand() * 116 : -88 + rand() * 150;
    const z = inForest ? 16 + rand() * 62 : -68 + rand() * 140;
    if (!canPlaceDry(x, z, 1.2, 0.45)) continue;
    understory.addPinnateFern(x, z, range(0.82, 1.45));
  }

  // 7. Human-Scale Indian Wildflower Clusters
  const flowerCount = Math.round((uCfg.wildflowers ?? 360) * uMul);
  for (let i = 0; i < flowerCount; i++) {
    const x = -88 + rand() * 154;
    const z = -68 + rand() * 142;
    if (!canPlaceDry(x, z, 1.3, 0.42)) continue;
    const kind = z < -10 && x > -25 ? (rand() < 0.55 ? "indigo" : "marigold") : rand() < 0.45 ? "marigold" : rand() < 0.8 ? "jasmine" : "indigo";
    understory.addIndianWildflowerCluster(x, z, kind, range(0.82, 1.22));
  }

  // 8. Plumed Kusa / Munja Grass Clumps + Kans Reeds + Cattails + Dry Scrub
  const kusaCount = Math.round((uCfg.kusa ?? 120) * uMul);
  for (let i = 0; i < kusaCount; i++) {
    const x = -86 + rand() * 152;
    const z = -70 + rand() * 144;
    if (!canPlaceDry(x, z, 1.0, 0.45)) continue;
    understory.addKusaGrass(x, z, range(0.82, 1.22));
  }
  const kansCount = Math.round((uCfg.kans_reeds ?? 40) * uMul);
  for (let i = 0; i < kansCount; i++) {
    const x = -86 + rand() * 152;
    const z = -70 + rand() * 144;
    if (!canPlaceDry(x, z, 0.6, 0.45)) continue;
    understory.addKansReedClump(x, z, range(0.75, 1.15));
  }
  const cattailCount = Math.round((uCfg.cattails ?? 20) * uMul);
  for (let i = 0; i < cattailCount; i++) {
    const z = -62 + rand() * 124;
    const x = getRiverCenterX(z) - getRiverHalfWidth(z) - range(0.1, 2.8);
    if (trailField.get(x, z, 0) > 0.42) continue;
    understory.addCattailReeds(x, z, range(0.82, 1.22));
  }
  const scrubCount = Math.round((uCfg.dry_scrub ?? 20) * uMul);
  for (let i = 0; i < scrubCount; i++) {
    const x = -86 + rand() * 152;
    const z = -70 + rand() * 144;
    if (!canPlaceDry(x, z, 1.6, 0.42)) continue;
    understory.addDryScrubAndTussock(x, z, range(0.85, 1.32));
  }

  // 9. Fine Short Turf Grass Micro-Carpet
  const turfCount = Math.round((uCfg.turf ?? 3600) * tMul);
  const turfSpanX = PLAYABLE_MAX_X - PLAYABLE_MIN_X - 2; // 164m
  const turfSpanZ = PLAYABLE_MAX_Z - PLAYABLE_MIN_Z;     // 152m
  for (let i = 0; i < turfCount; i++) {
    const x = PLAYABLE_MIN_X + rand() * turfSpanX;
    const z = PLAYABLE_MIN_Z + rand() * turfSpanZ;
    if (!canPlaceDry(x, z, 0.8, 0.58)) continue;
    understory.addGrassTuft(x, z, range(0.32, 0.68), 4);
  }

  // 10. Curled 3D Fallen Ochre/Russet Leaves
  const leafCount = Math.round((aridity > 0.6 ? 900 : 1900) * tMul);
  for (let i = 0; i < leafCount; i++) {
    const x = (PLAYABLE_MIN_X + 2) + rand() * (turfSpanX - 4);
    const z = (PLAYABLE_MIN_Z + 2) + rand() * (turfSpanZ - 4);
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
    if (ch.kind.startsWith("card:")) {
      const cardKind = ch.kind.slice(5);
      const mat = cardMats[cardKind] || cardMats.broadleaf;
      const mesh = new THREE.Mesh(geo, mat);
      mesh.receiveShadow = true;
      mesh.castShadow = true;
      if (cardDepthMats && cardDepthMats[cardKind]) {
        mesh.customDepthMaterial = cardDepthMats[cardKind];
      }
      root.add(mesh);
      continue;
    }
    const mat = ch.kind === "bark" ? barkMat : ch.kind === "rock" ? rockMat : ch.kind === "clay" ? clayMat : floraMat;
    const mesh = new THREE.Mesh(geo, mat);
    mesh.receiveShadow = true;
    mesh.castShadow = ch.kind === "bark" || ch.kind === "rock" || ch.kind === "clay";
    root.add(mesh);
  }
}
