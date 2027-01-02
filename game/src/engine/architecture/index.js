/**
 * Monumental settlement layout planner & material-batched static builder for 5th-c BCE Ancient India.
 * Option 1 architecture:
 *   - mahanagara: continuous brick pakara ramparts, attalaka bastions, exterior moat + causeway,
 *                 multi-block courtyard-walled quarters, Santhagara hall, workshops, + instanced outer-city horizon
 *   - nigama:     Torana entrance, assembly hall, 8-9 town buildings, stalls, well, cart + bunded khetta fields
 *   - gama:       7-8 thatched huts in 2 fenced kin-clusters, well, cart, silos + bunded khetta fields
 *   - sacred_grove: wooden vedika enclosure, torana gate, tranquil kutis
 *   - wilderness: pure nature (or solitary hermitage kuti on hill/forest retreats)
 */
import * as THREE from "three";
import { MeshChunk } from "../mesh_chunk.js";
import { createRngHelpers } from "../math_utils.js";
import {
  addMonasticKuti,
  addUpatthanasalaHall,
  addCankamaWalkway,
  addToranaGate,
  addVedikaEnclosure,
} from "./monastery_buildings.js";
import {
  addDvarakotthakaCityGate,
  addCourtyardMerchantHouse,
  addVillageHut,
  addMarketStall,
  addRingWell,
  addBullockCart,
  addStreetPropsCluster,
  addRampartWallRun,
  addBastionTower,
  addMoatCauseway,
  addCompoundWall,
  addCivicSanthagara,
  addArtisanWorkshop,
  addBundedFields,
} from "./civic_buildings.js";

const AWNING_COLORS = [0xc48b3c, 0x9c4836, 0x3b5268, 0xcab88c];

function pushItem(items, footprints, spec) {
  items.push(spec);
  footprints.push({
    x: spec.x,
    z: spec.z,
    w: spec.fw ?? 4.0,
    d: spec.fd ?? 4.0,
    yaw: spec.yaw ?? 0,
    kind: spec.type,
    keepR: spec.keepR ?? Math.max(spec.fw ?? 4, spec.fd ?? 4) * 0.62 + 1.8,
  });
}

function pushWallLine(items, footprints, x0, z0, x1, z1, kind, extra = {}) {
  const len = Math.hypot(x1 - x0, z1 - z0);
  const yaw = Math.atan2(-(z1 - z0), x1 - x0);
  const width = kind === "rampart" ? 2.8 : 0.7;
  items.push({ type: kind, x0, z0, x1, z1, ...extra });
  footprints.push({
    x: (x0 + x1) * 0.5,
    z: (z0 + z1) * 0.5,
    w: len,
    d: width,
    yaw,
    kind,
    keepR: len * 0.5 + 1.4,
  });
}

function canPlaceBuilding(terrainField, footprints, x, z, r, maxSlope = 0.24, minWater = 5.0, clearPt = null) {
  if (x < -86 || x > 68 || z < -70 || z > 68) return false;
  if (terrainField.getWaterSignedDistance(x, z) < minWater) return false;
  if (terrainField.getSlope(x, z) > maxSlope) return false;
  if (clearPt && Math.hypot(x - clearPt.x, z - clearPt.z) < r + 2.8) return false;
  for (const fp of footprints) {
    if (fp.kind === "bunded_fields") continue;
    if (Math.hypot(x - fp.x, z - fp.z) < r + Math.min(fp.keepR, 8.0) * 0.62) return false;
  }
  return true;
}

/**
 * Hand-crafted monumental flagship layout for Savatthi (stop #41):
 *   - West/South continuous brick pakara rampart + 3 bastion towers + moat & causeway bridge
 *   - Multi-block walled Savatthi urban quarter (~22 buildings + Santhagara + workshops)
 *   - Expanded walled Jetavana Arama (west, keeping default tank sightline (-33,+8)->(-49,-14) open)
 *   - North outer-city horizon sector (`x > -21 && z < -54`)
 */
function planSavatthi(items, footprints, trailField, moats) {
  // --- 1. Expanded Walled Jetavana Arama (west) ---
  pushItem(items, footprints, { type: "torana", x: -34.5, z: -22.0, yaw: Math.PI * 0.5, scale: 1.0, wingLen: 3.4, fw: 1.6, fd: 9.8, keepR: 4.5 });
  pushItem(items, footprints, { type: "upatthanasala", x: -53.0, z: -31.5, yaw: 0.10, scale: 0.96, fw: 11.4, fd: 7.4, keepR: 8.6 });
  pushItem(items, footprints, { type: "cankama", x: -52.5, z: -20.5, yaw: 0.04, length: 9.8, fw: 10.0, fd: 2.8, keepR: 4.2 });
  pushItem(items, footprints, { type: "kuti", x: -68.0, z: -21.0, yaw: 1.25, variant: 0, fw: 4.0, fd: 4.6, keepR: 4.2 });
  pushItem(items, footprints, { type: "kuti", x: -66.0, z: -32.0, yaw: 0.52, variant: 1, fw: 4.0, fd: 4.6, keepR: 4.2 });
  pushItem(items, footprints, { type: "kuti", x: -40.5, z: -33.0, yaw: -0.35, variant: 0, fw: 4.0, fd: 4.6, keepR: 4.2 });
  pushItem(items, footprints, { type: "kuti", x: -54.0, z: -43.5, yaw: 0.04, variant: 1, fw: 4.0, fd: 4.6, keepR: 4.2 });
  pushItem(items, footprints, { type: "kuti", x: -42.0, z: -44.5, yaw: -0.22, variant: 0, fw: 4.0, fd: 4.6, keepR: 4.2 });
  // Low monastery compound wall framing north/east side of Jetavana (clean L-corner abut, zero overlap)
  pushWallLine(items, footprints, -74.0, -49.5, -34.5, -49.5, "compound_wall", { h: 1.45, isMonastery: true });
  pushWallLine(items, footprints, -34.5, -49.25, -34.5, -27.3, "compound_wall", { h: 1.45, isMonastery: true });

  // --- 2. Continuous Fortified Rampart + Bastions + Exterior Moat ---
  // Pass wingLen: 0 so rampart runs meet outer tower faces cleanly (z = -22.5 ± 6.0)
  pushItem(items, footprints, { type: "city_gate", x: -19.0, z: -22.5, yaw: Math.PI * 0.5, wingLen: 0, fw: 4.2, fd: 12.6, keepR: 7.4 });
  // Continuous west wall split cleanly around bastions (-19, -56) and (-19, -3.5) and gate (-19, -22.5)
  pushWallLine(items, footprints, -19.0, -76.0, -19.0, -58.1, "rampart", { wallH: 3.9 });
  pushWallLine(items, footprints, -19.0, -53.9, -19.0, -28.55, "rampart", { wallH: 3.9 });
  pushWallLine(items, footprints, -19.0, -16.45, -19.0, -5.7, "rampart", { wallH: 3.9 });
  // Continuous south wall cleanly between corner bastion (-19, -3.5) and east bastion (25, -3.5)
  pushWallLine(items, footprints, -16.8, -3.5, 22.9, -3.5, "rampart", { wallH: 3.9 });
  // Corner & flank attalaka bastion towers
  pushItem(items, footprints, { type: "bastion", x: -19.0, z: -56.0, yaw: Math.PI * 0.5, scale: 1.0, fw: 4.6, fd: 4.6, keepR: 4.2 });
  pushItem(items, footprints, { type: "bastion", x: -19.0, z: -3.5, yaw: Math.PI * 0.25, scale: 1.05, fw: 4.8, fd: 4.8, keepR: 4.4 });
  pushItem(items, footprints, { type: "bastion", x: 25.0, z: -3.5, yaw: 0.0, scale: 1.0, fw: 4.6, fd: 4.6, keepR: 4.2 });

  // Exterior parikha defensive moat strip & walkable causeway bridge straight to gate
  moats.push({ x: -24.5, z: -39.0, w: 6.2, d: 68.0, yaw: 0 });
  pushItem(items, footprints, { type: "causeway", x: -24.5, z: -22.5, yaw: 0, bridgeLen: 7.8, width: 4.6, fw: 8.2, fd: 5.0, keepR: 4.5 });

  // --- 3. Multi-Block Walkable Savatthi Urban Quarter (~20 buildings + courtyard walls) ---
  // Main Alms-Round Avenue (z = -22.5, x in [-13, 25]) + North-South Cross-Lane (x = 4, z in [-68, -10])
  // Block A — South of avenue (z ~ -12.5)
  pushItem(items, footprints, { type: "house", x: -9.5, z: -12.8, yaw: Math.PI - 0.02, stories: 1, paletteIdx: 3, fw: 6.6, fd: 5.0, keepR: 5.2 });
  pushItem(items, footprints, { type: "house", x: -1.5, z: -12.5, yaw: Math.PI + 0.02, stories: 2, paletteIdx: 1, fw: 7.6, fd: 5.8, keepR: 5.6 });
  pushItem(items, footprints, { type: "house", x: 11.2, z: -12.6, yaw: Math.PI, stories: 2, paletteIdx: 2, fw: 7.6, fd: 5.8, keepR: 5.6 });
  pushItem(items, footprints, { type: "workshop", x: 21.0, z: -12.0, yaw: Math.PI - 0.15, kind: "kiln", fw: 5.8, fd: 4.4, keepR: 4.2 });
  pushWallLine(items, footprints, -17.4, -12.5, -13.1, -12.5, "compound_wall", { h: 1.75 });
  pushWallLine(items, footprints, 15.2, -12.2, 18.1, -12.2, "compound_wall", { h: 1.75 });

  // Block B — Central Mid-North Avenue Frontage (z ~ -31.8)
  pushItem(items, footprints, { type: "house", x: -10.0, z: -31.8, yaw: 0.02, stories: 2, paletteIdx: 0, fw: 7.6, fd: 5.8, keepR: 5.6 });
  pushItem(items, footprints, { type: "house", x: -1.6, z: -31.8, yaw: -0.02, stories: 2, paletteIdx: 1, fw: 7.6, fd: 5.8, keepR: 5.6 });
  pushItem(items, footprints, { type: "santhagara", x: 12.6, z: -33.2, yaw: 0.0, scale: 0.94, fw: 9.0, fd: 6.2, keepR: 6.8 });
  pushItem(items, footprints, { type: "workshop", x: 22.8, z: -32.2, yaw: -0.08, kind: "loom", fw: 5.4, fd: 3.4, keepR: 3.8 });
  pushWallLine(items, footprints, -17.4, -31.5, -14.1, -31.5, "compound_wall", { h: 1.72 });

  // Block C — Inner North Residential Quarter (z ~ -47..-62, blending into outer-city horizon!)
  pushItem(items, footprints, { type: "house", x: -10.2, z: -45.5, yaw: Math.PI * 0.5, stories: 2, paletteIdx: 2, fw: 5.8, fd: 7.6, keepR: 5.4 });
  pushItem(items, footprints, { type: "house", x: -1.5, z: -46.2, yaw: Math.PI, stories: 1, paletteIdx: 0, fw: 6.6, fd: 5.0, keepR: 5.0 });
  pushItem(items, footprints, { type: "house", x: 12.2, z: -47.0, yaw: Math.PI, stories: 2, paletteIdx: 3, fw: 7.6, fd: 5.8, keepR: 5.6 });
  pushItem(items, footprints, { type: "house", x: 21.8, z: -46.5, yaw: -Math.PI * 0.5, stories: 2, paletteIdx: 1, fw: 5.8, fd: 7.6, keepR: 5.4 });
  pushWallLine(items, footprints, -14.0, -50.2, 2.0, -50.2, "compound_wall", { h: 1.8 });
  pushWallLine(items, footprints, 8.2, -50.2, 25.0, -50.2, "compound_wall", { h: 1.8 });

  pushItem(items, footprints, { type: "house", x: -9.8, z: -59.0, yaw: 0.0, stories: 2, paletteIdx: 1, fw: 7.6, fd: 5.8, keepR: 5.6 });
  pushItem(items, footprints, { type: "house", x: -0.6, z: -59.2, yaw: 0.0, stories: 2, paletteIdx: 0, fw: 7.6, fd: 5.8, keepR: 5.6 });
  pushItem(items, footprints, { type: "house", x: 11.8, z: -59.0, yaw: 0.0, stories: 1, paletteIdx: 2, fw: 6.6, fd: 5.0, keepR: 5.0 });
  pushItem(items, footprints, { type: "house", x: 20.6, z: -59.0, yaw: 0.0, stories: 2, paletteIdx: 3, fw: 7.6, fd: 5.8, keepR: 5.6 });
  pushItem(items, footprints, { type: "ring_well", x: 4.4, z: -52.5, yaw: 0.3, fw: 3.2, fd: 3.2, keepR: 2.8 });

  // Market stalls, central crossroad ring-well, cart & props along the alms-round avenue
  pushItem(items, footprints, { type: "stall", x: -10.5, z: -26.5, yaw: 0.0, awningHex: AWNING_COLORS[0], fw: 3.5, fd: 2.2, keepR: 2.6 });
  pushItem(items, footprints, { type: "stall", x: -2.0, z: -26.5, yaw: 0.04, awningHex: AWNING_COLORS[1], fw: 3.5, fd: 2.2, keepR: 2.6 });
  pushItem(items, footprints, { type: "stall", x: 10.6, z: -26.5, yaw: -0.04, awningHex: AWNING_COLORS[2], fw: 3.5, fd: 2.2, keepR: 2.6 });
  pushItem(items, footprints, { type: "stall", x: 16.5, z: -17.5, yaw: Math.PI, awningHex: AWNING_COLORS[3], fw: 3.5, fd: 2.2, keepR: 2.6 });
  pushItem(items, footprints, { type: "ring_well", x: 4.2, z: -17.8, yaw: 0.4, fw: 3.2, fd: 3.2, keepR: 2.8 });
  pushItem(items, footprints, { type: "bullock_cart", x: 18.8, z: -21.8, yaw: Math.PI * 0.48, fw: 2.2, fd: 4.4, keepR: 3.0 });
  pushItem(items, footprints, { type: "props", x: -13.2, z: -16.8, yaw: 0.25, fw: 2.8, fd: 2.2, keepR: 2.2 });
  pushItem(items, footprints, { type: "props", x: 11.4, z: -16.8, yaw: -0.35, fw: 2.8, fd: 2.2, keepR: 2.2 });

  // Sweep packed-earth streets along avenue, cross-lane, moat causeway & Jetavana yard
  for (let x = -66; x <= 28; x += 2.5) {
    trailField.dab(x, -22.5, x > -18 && x < 24 ? 4.8 : 3.4, 0, 0.90);
  }
  for (let z = -66; z <= -8; z += 2.5) {
    trailField.dab(4.2, z, 4.0, 0, 0.88);
    trailField.dab(12.0, -39.5, 4.2, 0, 0.72);
  }
  for (let x = -14; x <= 26; x += 3.0) {
    trailField.dab(x, -39.5, 3.6, 0, 0.78);
    trailField.dab(x, -53.0, 3.4, 0, 0.72);
  }
  trailField.dab(-52.5, -26.5, 9.5, 0, 0.52);

  // Outer-city skyline sector behind Savatthi's north rampart (replaces perimeter jungle!)
  return (x, z, forBuildings = false) => {
    if (forBuildings) return x > -18 && x < 120 && z < -66 && z > -295;
    return x > -22 && x < 126 && z < -62 && z > -305;
  };
}

function findFlatAnchor(terrainField, baseX, baseZ, radiusList = [0, 10, 20, 30], maxSlope = 0.20, minWater = 9.0) {
  for (const r of radiusList) {
    const steps = r === 0 ? 1 : 12;
    for (let i = 0; i < steps; i++) {
      const a = (i / steps) * Math.PI * 2;
      const cx = baseX + Math.cos(a) * r;
      const cz = baseZ + Math.sin(a) * r;
      if (cx < -68 || cx > 46 || cz < -50 || cz > 48) continue;
      if (terrainField.getWaterSignedDistance(cx, cz) < minWater) continue;
      if (terrainField.getSlope(cx, cz) <= maxSlope) return [cx, cz];
    }
  }
  return [baseX, baseZ];
}

export function planSettlementLayout(recipe, terrainField, trailField, rand) {
  const items = [];
  const footprints = [];
  const moats = [];
  const { pick } = createRngHelpers(rand);
  const slug = recipe.placeSlug || "";
  const settlement = recipe.settlement || { tier: "gama", arama: false };
  const tier = settlement.tier || "gama";
  const hasArama = Boolean(settlement.arama);
  const z0 = (recipe.zones && recipe.zones[0]) || { x: -16, z: -12 };
  let citySector = null;

  if (slug === "savatthi") {
    citySector = planSavatthi(items, footprints, trailField, moats);
  } else if (tier === "mahanagara") {
    const [ax, az] = findFlatAnchor(terrainField, z0.x, Math.max(-28, Math.min(-16, z0.z)), [0, 8, 16, 24], 0.24, 11.0);
    const gateX = ax - 15.0;
    pushItem(items, footprints, { type: "city_gate", x: gateX, z: az, yaw: Math.PI * 0.5, wingLen: 0, fw: 4.0, fd: 12.6, keepR: 7.2 });
    pushWallLine(items, footprints, gateX, az - 44.0, gateX, az - 38.05, "rampart", { wallH: 3.8 });
    pushWallLine(items, footprints, gateX, az - 33.95, gateX, az - 6.05, "rampart", { wallH: 3.8 });
    pushWallLine(items, footprints, gateX, az + 6.05, gateX, az + 15.8, "rampart", { wallH: 3.8 });
    // Clamp south rampart east endpoint so it stays clear of river water
    let southEndX = ax + 24.0;
    while (southEndX > gateX + 5.0 && terrainField.getWaterSignedDistance(southEndX, az + 18.0) < 3.0) {
      southEndX -= 2.0;
    }
    if (southEndX > gateX + 3.0) {
      pushWallLine(items, footprints, gateX + 2.2, az + 18.0, southEndX, az + 18.0, "rampart", { wallH: 3.8 });
    }
    pushItem(items, footprints, { type: "bastion", x: gateX, z: az - 36.0, yaw: Math.PI * 0.5, scale: 0.96, fw: 4.4, fd: 4.4, keepR: 4.0 });
    pushItem(items, footprints, { type: "bastion", x: gateX, z: az + 18.0, yaw: Math.PI * 0.25, scale: 1.0, fw: 4.6, fd: 4.6, keepR: 4.2 });
    moats.push({ x: gateX - 5.2, z: az - 13.0, w: 5.6, d: 52.0, yaw: 0 });
    pushItem(items, footprints, { type: "causeway", x: gateX - 5.2, z: az, yaw: 0, bridgeLen: 7.2, width: 4.4, fw: 7.6, fd: 4.8, keepR: 4.2 });

    const laneSlots = [
      { type: "house", x: ax - 6.0, z: az - 8.6, yaw: 0.02, stories: 2, paletteIdx: 0, fw: 7.4, fd: 5.6, keepR: 5.4 },
      { type: "house", x: ax + 4.8, z: az - 8.4, yaw: -0.02, stories: 2, paletteIdx: 1, fw: 7.4, fd: 5.6, keepR: 5.4 },
      { type: "santhagara", x: ax + 16.0, z: az - 9.0, yaw: 0.0, scale: 0.88, fw: 8.4, fd: 5.8, keepR: 6.2 },
      { type: "house", x: ax - 5.2, z: az + 8.6, yaw: Math.PI - 0.02, stories: 1, paletteIdx: 2, fw: 6.4, fd: 4.8, keepR: 4.8 },
      { type: "house", x: ax + 5.8, z: az + 8.4, yaw: Math.PI + 0.04, stories: 2, paletteIdx: 3, fw: 7.4, fd: 5.6, keepR: 5.4 },
      { type: "workshop", x: ax + 16.8, z: az + 8.6, yaw: Math.PI, kind: "kiln", fw: 5.6, fd: 4.2, keepR: 4.0 },
      { type: "house", x: ax - 5.8, z: az - 23.0, yaw: Math.PI, stories: 2, paletteIdx: 2, fw: 7.4, fd: 5.6, keepR: 5.4 },
      { type: "house", x: ax + 5.2, z: az - 23.2, yaw: Math.PI, stories: 2, paletteIdx: 0, fw: 7.4, fd: 5.6, keepR: 5.4 },
      { type: "house", x: ax + 15.8, z: az - 23.0, yaw: Math.PI, stories: 1, paletteIdx: 3, fw: 6.4, fd: 4.8, keepR: 4.8 },
      { type: "house", x: ax - 4.0, z: az - 36.5, yaw: 0.0, stories: 2, paletteIdx: 1, fw: 7.4, fd: 5.6, keepR: 5.4 },
      { type: "house", x: ax + 6.8, z: az - 36.5, yaw: 0.0, stories: 2, paletteIdx: 2, fw: 7.4, fd: 5.6, keepR: 5.4 },
      { type: "stall", x: ax - 5.8, z: az - 3.6, yaw: 0, awningHex: pick(AWNING_COLORS), fw: 3.4, fd: 2.2, keepR: 2.6 },
      { type: "stall", x: ax + 4.8, z: az - 3.5, yaw: 0.05, awningHex: pick(AWNING_COLORS), fw: 3.4, fd: 2.2, keepR: 2.6 },
      { type: "ring_well", x: ax + 0.4, z: az + 3.8, yaw: 0.2, fw: 3.0, fd: 3.0, keepR: 2.6 },
      { type: "bullock_cart", x: ax + 13.0, z: az + 1.2, yaw: Math.PI * 0.48, fw: 2.2, fd: 4.4, keepR: 2.8 },
    ];
    for (const sl of laneSlots) {
      const slR = Math.max(sl.fw ?? 3.0, sl.fd ?? 3.0) * 0.45;
      if (canPlaceBuilding(terrainField, [], sl.x, sl.z, slR, 0.36, 4.2, z0)) {
        pushItem(items, footprints, sl);
      }
    }
    pushWallLine(items, footprints, ax - 10.2, az - 26.2, ax + 18.0, az - 26.2, "compound_wall", { h: 1.72 });
    for (let x = ax - 24; x <= ax + 22; x += 2.5) {
      trailField.dab(x, az, 4.4, 0, 0.88);
      trailField.dab(x, az - 16.0, 3.6, 0, 0.72);
    }
    for (let z = az - 38; z <= az + 14; z += 2.5) trailField.dab(ax + 0.4, z, 3.8, 0, 0.80);

    if (hasArama) {
      const [mx, mz] = findFlatAnchor(terrainField, ax - 32, az + 16, [0, 8, 16, 24], 0.26, 7.0);
      if (canPlaceBuilding(terrainField, footprints, mx, mz, 5.5, 0.34, 5.5, z0)) {
        pushItem(items, footprints, { type: "upatthanasala", x: mx, z: mz, yaw: 0.35, scale: 0.90, fw: 10.6, fd: 6.8, keepR: 7.4 });
        if (canPlaceBuilding(terrainField, footprints, mx + 9.0, mz + 1.5, 2.8, 0.32, 5.0, z0)) {
          pushItem(items, footprints, { type: "kuti", x: mx + 9.0, z: mz + 1.5, yaw: -0.45, variant: 0, fw: 4.0, fd: 4.4, keepR: 4.0 });
        }
      }
    }

    citySector = (x, z, forBuildings = false) => {
      if (forBuildings) return x > gateX && x < ax + 115 && z < az - 44 && z > -290;
      return x > gateX - 4 && x < ax + 122 && z < az - 40 && z > -300;
    };
  } else if (tier === "nigama") {
    const [ax, az] = findFlatAnchor(terrainField, z0.x - 2, z0.z, [0, 8, 16, 24], 0.24, 8.5);
    pushItem(items, footprints, { type: "torana", x: ax - 13.5, z: az, yaw: Math.PI * 0.5, scale: 0.95, wingLen: 2.8, fw: 1.6, fd: 9.0, keepR: 3.8 });
    pushWallLine(items, footprints, ax - 13.5, az - 18.0, ax - 13.5, az - 5.2, "compound_wall", { h: 1.85 });
    pushWallLine(items, footprints, ax - 13.5, az + 5.2, ax - 13.5, az + 14.0, "compound_wall", { h: 1.85 });
    const slots = [
      { type: "upatthanasala", x: ax - 2.0, z: az - 9.4, yaw: 0.04, scale: 0.84, fw: 9.8, fd: 6.4, keepR: 7.0 },
      { type: "house", x: ax + 8.6, z: az - 8.2, yaw: -0.06, stories: 2, paletteIdx: 1, fw: 7.4, fd: 5.6, keepR: 5.4 },
      { type: "house", x: ax + 18.2, z: az - 8.0, yaw: -0.08, stories: 1, paletteIdx: 2, fw: 6.4, fd: 4.8, keepR: 4.8 },
      { type: "house", x: ax + 1.5, z: az + 8.4, yaw: Math.PI + 0.04, stories: 1, paletteIdx: 0, fw: 6.4, fd: 4.8, keepR: 4.8 },
      { type: "house", x: ax + 11.2, z: az + 8.4, yaw: Math.PI, stories: 1, paletteIdx: 3, fw: 6.4, fd: 4.8, keepR: 4.8 },
      { type: "workshop", x: ax + 20.5, z: az + 8.2, yaw: Math.PI, kind: "loom", fw: 5.4, fd: 3.4, keepR: 3.8 },
      { type: "stall", x: ax - 4.0, z: az + 4.4, yaw: Math.PI, awningHex: pick(AWNING_COLORS), fw: 3.4, fd: 2.2, keepR: 2.6 },
      { type: "stall", x: ax + 7.2, z: az + 4.2, yaw: Math.PI - 0.12, awningHex: pick(AWNING_COLORS), fw: 3.4, fd: 2.2, keepR: 2.6 },
      { type: "ring_well", x: ax - 7.5, z: az + 4.2, yaw: 0.5, fw: 3.0, fd: 3.0, keepR: 2.6 },
      { type: "bullock_cart", x: ax + 13.5, z: az + 0.5, yaw: Math.PI * 0.44, fw: 2.2, fd: 4.4, keepR: 2.8 },
    ];
    for (const sl of slots) {
      const slR = Math.max(sl.fw ?? 3.0, sl.fd ?? 3.0) * 0.45;
      if (canPlaceBuilding(terrainField, [], sl.x, sl.z, slR, 0.34, 4.5, z0)) {
        pushItem(items, footprints, sl);
      }
    }
    if (hasArama && canPlaceBuilding(terrainField, footprints, ax - 18.0, az - 9.0, 3.0, 0.32, 5.0, z0)) {
      pushItem(items, footprints, { type: "kuti", x: ax - 18.0, z: az - 9.0, yaw: 0.42, variant: 1, fw: 4.0, fd: 4.4, keepR: 4.0 });
    }
    pushItem(items, footprints, { type: "bunded_fields", x: ax + 4.0, z: az - 25.0, yaw: 0.04, cols: 4, rows: 2, cellW: 7.4, cellD: 5.4, fw: 30, fd: 11, keepR: 15 });
    for (let x = ax - 16; x <= ax + 22; x += 2.5) trailField.dab(x, az, 3.8, 0, 0.86);
  } else if (tier === "gama") {
    const [ax, az] = findFlatAnchor(terrainField, z0.x - 4, z0.z - 2, [0, 8, 16, 24], 0.24, 8.0);
    const huts = [
      { x: ax - 7.8, z: az - 7.4, yaw: 0.24, variant: 0 },
      { x: ax + 2.2, z: az - 8.6, yaw: -0.14, variant: 1 },
      { x: ax + 11.4, z: az - 3.0, yaw: -1.15, variant: 0 },
      { x: ax - 5.6, z: az + 7.6, yaw: Math.PI - 0.26, variant: 1 },
      { x: ax + 5.2, z: az + 8.8, yaw: Math.PI + 0.18, variant: 0 },
      { x: ax - 15.2, z: az - 1.5, yaw: 1.15, variant: 1 },
      { x: ax + 12.2, z: az + 5.6, yaw: -2.05, variant: 0 },
    ];
    for (const h of huts) {
      if (canPlaceBuilding(terrainField, footprints, h.x, h.z, 2.8, 0.34, 4.5, z0)) {
        pushItem(items, footprints, { type: "village_hut", x: h.x, z: h.z, yaw: h.yaw, variant: h.variant, fw: 4.8, fd: 3.9, keepR: 4.2 });
      }
    }
    if (canPlaceBuilding(terrainField, footprints, ax + 1.5, az + 1.8, 2.0, 0.32, 4.0, z0)) {
      pushItem(items, footprints, { type: "ring_well", x: ax + 1.5, z: az + 1.8, yaw: 0.3, fw: 3.0, fd: 3.0, keepR: 2.6 });
    }
    if (canPlaceBuilding(terrainField, footprints, ax + 7.8, az + 5.8, 2.2, 0.32, 4.0, z0)) {
      pushItem(items, footprints, { type: "bullock_cart", x: ax + 7.8, z: az + 5.8, yaw: 0.9, fw: 2.2, fd: 4.4, keepR: 2.8 });
    }
    if (canPlaceBuilding(terrainField, footprints, ax - 1.5, az - 5.2, 1.4, 0.32, 4.0, z0)) {
      pushItem(items, footprints, { type: "props", x: ax - 1.5, z: az - 5.2, yaw: 0.1, fw: 2.6, fd: 2.0, keepR: 2.2 });
    }
    if (hasArama && canPlaceBuilding(terrainField, footprints, ax - 18.0, az + 6.5, 3.0, 0.32, 5.0, z0)) {
      pushItem(items, footprints, { type: "kuti", x: ax - 18.0, z: az + 6.5, yaw: 0.85, variant: 0, fw: 4.0, fd: 4.4, keepR: 4.0 });
    }
    // Signature Magadhan rectangular bunded paddy/barley fields (khetta) beside village
    pushItem(items, footprints, { type: "bunded_fields", x: ax - 1.0, z: az - 21.5, yaw: 0.06, cols: 4, rows: 2, cellW: 7.4, cellD: 5.5, fw: 30, fd: 11, keepR: 15 });
    trailField.dab(ax + 1.0, az, 12.5, 0, 0.62);
  } else if (tier === "sacred_grove") {
    const ov = recipe.overrides || {};
    if (ov.bodhiTree) {
      pushItem(items, footprints, { type: "vedika_enclosure", x: -18, z: -6, radius: 5.8, gapYaw: Math.PI * 0.125, fw: 12.0, fd: 12.0, keepR: 6.4 });
      pushItem(items, footprints, { type: "torana", x: -10.15, z: -2.75, yaw: Math.PI * 0.375, scale: 0.92, wingLen: 1.4, fw: 1.5, fd: 6.6, keepR: 3.2 });
      pushItem(items, footprints, { type: "kuti", x: -30.5, z: -13.5, yaw: 0.65, variant: 0, fw: 4.0, fd: 4.4, keepR: 4.2 });
      pushItem(items, footprints, { type: "kuti", x: -29.0, z: 3.0, yaw: -0.42, variant: 1, fw: 4.0, fd: 4.4, keepR: 4.2 });
    } else if (ov.birthSalaAndTank) {
      pushItem(items, footprints, { type: "vedika_enclosure", x: -8, z: 12, radius: 5.6, gapYaw: -Math.PI * 0.5, fw: 11.4, fd: 11.4, keepR: 6.2 });
      pushItem(items, footprints, { type: "torana", x: -8, z: 4.8, yaw: 0.0, scale: 0.92, wingLen: 1.6, fw: 6.8, fd: 1.5, keepR: 3.2 });
      pushItem(items, footprints, { type: "kuti", x: -21.5, z: 4.0, yaw: 0.85, variant: 1, fw: 4.0, fd: 4.4, keepR: 4.2 });
    } else {
      const [ax, az] = findFlatAnchor(terrainField, z0.x - 2, z0.z - 2, [0, 8, 16], 0.22, 6.5);
      pushItem(items, footprints, { type: "torana", x: ax + 4.5, z: az, yaw: Math.PI * 0.5, scale: 0.90, wingLen: 1.6, fw: 1.5, fd: 6.8, keepR: 3.2 });
      if (canPlaceBuilding(terrainField, footprints, ax - 5.5, az - 4.0, 2.8, 0.30, 5.0, z0)) {
        pushItem(items, footprints, { type: "kuti", x: ax - 5.5, z: az - 4.0, yaw: 0.55, variant: 0, fw: 4.0, fd: 4.4, keepR: 4.2 });
      }
      if (canPlaceBuilding(terrainField, footprints, ax - 4.5, az + 5.5, 2.8, 0.30, 5.0, z0)) {
        pushItem(items, footprints, { type: "kuti", x: ax - 4.5, z: az + 5.5, yaw: -0.65, variant: 1, fw: 4.0, fd: 4.4, keepR: 4.2 });
      }
    }
  } else if (tier === "wilderness") {
    if (["pandava_hill", "mankulapabbata", "palileyya"].includes(slug)) {
      const [ax, az] = findFlatAnchor(terrainField, z0.x - 10, z0.z - 8, [0, 8, 16, 24], 0.24, 6.5);
      if (canPlaceBuilding(terrainField, footprints, ax, az, 2.8, 0.32, 5.5, z0)) {
        pushItem(items, footprints, { type: "kuti", x: ax, z: az, yaw: 0.52, variant: 0, fw: 4.0, fd: 4.4, keepR: 4.2 });
      }
    }
  }

  function isBlocked(x, z, pad = 0.0, skipVedika = false) {
    for (const fp of footprints) {
      if (skipVedika && fp.kind === "vedika_enclosure") continue;
      if (Math.hypot(x - fp.x, z - fp.z) > fp.keepR + pad + 2.5) continue;
      const dx = x - fp.x;
      const dz = z - fp.z;
      const ca = Math.cos(-fp.yaw);
      const sa = Math.sin(-fp.yaw);
      const lx = dx * ca + dz * sa;
      const lz = -dx * sa + dz * ca;
      if (Math.abs(lx) < fp.w * 0.5 + pad && Math.abs(lz) < fp.d * 0.5 + pad) {
        return true;
      }
    }
    for (const m of moats) {
      if (Math.abs(x - m.x) < m.w * 0.5 + pad && Math.abs(z - m.z) < m.d * 0.5 + pad) {
        return true;
      }
    }
    return false;
  }

  return { tier, hasArama, items, footprints, moats, citySector, isBlocked };
}

export function buildArchitectureWorld({
  root,
  layout,
  terrainField,
  trailField,
  rand,
  solidColliders,
  archMats,
  waterMat,
}) {
  if (!layout || (!layout.items.length && !layout.moats?.length)) return { footprints: [], occluderMeshes: [] };

  const ch = {
    brick: new MeshChunk("brick", { withBend: false }),
    plaster: new MeshChunk("plaster", { withBend: false }),
    thatch: new MeshChunk("thatch", { withBend: false }),
    tile: new MeshChunk("tile", { withBend: false }),
    timber: new MeshChunk("timber", { withBend: false }),
    fabric: new MeshChunk("fabric", { withBend: false }),
    dark: new MeshChunk("dark", { withBend: false }),
  };

  const ctx = { ch, terrainField, trailField, rand, solidColliders };
  for (const it of layout.items) {
    switch (it.type) {
      case "kuti":
        addMonasticKuti(ctx, it.x, it.z, it.yaw, it.variant ?? 0);
        break;
      case "upatthanasala":
        addUpatthanasalaHall(ctx, it.x, it.z, it.yaw, it.scale ?? 1.0);
        break;
      case "cankama":
        addCankamaWalkway(ctx, it.x, it.z, it.yaw, it.length ?? 10.0);
        break;
      case "torana":
        addToranaGate(ctx, it.x, it.z, it.yaw, it.scale ?? 1.0, it.wingLen ?? 2.2);
        break;
      case "vedika_enclosure":
        addVedikaEnclosure(ctx, it.x, it.z, it.radius ?? 5.6, it.gapYaw ?? 0);
        break;
      case "city_gate":
        addDvarakotthakaCityGate(ctx, it.x, it.z, it.yaw, it.wingLen ?? 3.5);
        break;
      case "house":
        addCourtyardMerchantHouse(ctx, it.x, it.z, it.yaw, it.stories ?? 2, it.paletteIdx ?? 0);
        break;
      case "village_hut":
        addVillageHut(ctx, it.x, it.z, it.yaw, it.variant ?? 0);
        break;
      case "stall":
        addMarketStall(ctx, it.x, it.z, it.yaw, it.awningHex ?? AWNING_COLORS[0]);
        break;
      case "ring_well":
        addRingWell(ctx, it.x, it.z, it.yaw ?? 0);
        break;
      case "bullock_cart":
        addBullockCart(ctx, it.x, it.z, it.yaw ?? 0);
        break;
      case "props":
        addStreetPropsCluster(ctx, it.x, it.z, it.yaw ?? 0);
        break;
      case "rampart":
        addRampartWallRun(ctx, it.x0, it.z0, it.x1, it.z1, it.wallH ?? 3.9);
        break;
      case "bastion":
        addBastionTower(ctx, it.x, it.z, it.yaw ?? 0, it.scale ?? 1.0);
        break;
      case "causeway":
        addMoatCauseway(ctx, it.x, it.z, it.yaw ?? 0, it.bridgeLen ?? 7.4, it.width ?? 4.6);
        break;
      case "compound_wall":
        addCompoundWall(ctx, it.x0, it.z0, it.x1, it.z1, it.h ?? 1.72, Boolean(it.withGateGap), Boolean(it.isMonastery));
        break;
      case "santhagara":
        addCivicSanthagara(ctx, it.x, it.z, it.yaw ?? 0, it.scale ?? 1.0);
        break;
      case "workshop":
        addArtisanWorkshop(ctx, it.x, it.z, it.yaw ?? 0, it.kind ?? "kiln");
        break;
      case "bunded_fields":
        addBundedFields(ctx, it.x, it.z, it.yaw ?? 0, it.cols ?? 4, it.rows ?? 2, it.cellW ?? 7.4, it.cellD ?? 5.4);
        break;
    }
  }

  const occluderMeshes = [];
  for (const [kind, chunk] of Object.entries(ch)) {
    if (chunk.count === 0) continue;
    const geo = chunk.buildGeometry();
    const mesh = new THREE.Mesh(geo, archMats[kind]);
    mesh.name = `arch_${kind}`;
    mesh.castShadow = kind !== "dark" && kind !== "fabric";
    mesh.receiveShadow = true;
    root.add(mesh);
    if (kind === "brick" || kind === "plaster" || kind === "tile" || kind === "thatch" || kind === "timber") {
      occluderMeshes.push(mesh);
    }
  }

  // Mount exterior defensive moats (parikha) as terrain-conforming dark-teal strips
  if (layout.moats && layout.moats.length > 0 && waterMat) {
    const mGeo = new THREE.BufferGeometry();
    const pos = [];
    const uv = [];
    const idx = [];
    const segs = 14;
    const causeways = layout.items.filter((it) => it.type === "causeway");
    for (const m of layout.moats) {
      const hw = m.w * 0.5;
      const hd = m.d * 0.5;
      const base = pos.length / 3;
      for (let i = 0; i <= segs; i++) {
        const t = i / segs;
        const z = m.z - hd + t * m.d;
        const yL = terrainField.getTerrainHeight(m.x - hw, z);
        const yC = terrainField.getTerrainHeight(m.x, z);
        const yR = terrainField.getTerrainHeight(m.x + hw, z);
        const wy = Math.max(yL, yC, yR) + 0.04;
        pos.push(m.x - hw, wy, z, m.x + hw, wy, z);
        uv.push(0, t, 1, t);
        if (i > 0) {
          const r0 = base + (i - 1) * 2;
          const r1 = base + i * 2;
          idx.push(r0, r1, r0 + 1, r0 + 1, r1, r1 + 1);
        }
      }
      trailField.dab(m.x, m.z, Math.max(hw, hd) * 0.4, 1, 0.55);

      // Split moat OBB colliders cleanly around any crossing causeway bridge deck
      const zMin = m.z - hd;
      const zMax = m.z + hd;
      let spans = [[zMin, zMax]];
      for (const cw of causeways) {
        const cwLen = cw.bridgeLen ?? 7.4;
        const cwW = cw.width ?? 4.6;
        if (Math.abs(cw.x - m.x) < hw + cwLen * 0.5) {
          const g0 = cw.z - cwW * 0.5;
          const g1 = cw.z + cwW * 0.5;
          const next = [];
          for (const [s0, s1] of spans) {
            if (g1 <= s0 || g0 >= s1) {
              next.push([s0, s1]);
            } else {
              if (g0 - s0 > 0.3) next.push([s0, g0]);
              if (s1 - g1 > 0.3) next.push([g1, s1]);
            }
          }
          spans = next;
        }
      }
      for (const [s0, s1] of spans) {
        const segLen = s1 - s0;
        if (segLen > 0.3) {
          solidColliders.addBox(m.x, (s0 + s1) * 0.5, m.w, segLen, 0, "moat");
        }
      }
    }
    mGeo.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
    mGeo.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
    mGeo.setIndex(idx);
    mGeo.computeVertexNormals();
    const moatMesh = new THREE.Mesh(mGeo, waterMat);
    moatMesh.name = "arch_moat";
    moatMesh.receiveShadow = true;
    root.add(moatMesh);
  }

  return { footprints: layout.footprints, occluderMeshes };
}
