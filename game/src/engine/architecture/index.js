/**
 * Settlement layout planner & material-batched static builder for 5th-century BCE Ancient India.
 * Produces 7 material-batched MeshChunks per world (brick, plaster, thatch, tile, timber, fabric, dark)
 * matching all 45 Walk Path locations using `recipe.settlement` ({ tier, arama }).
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

function canPlaceBuilding(terrainField, footprints, x, z, r, maxSlope = 0.20, minWater = 5.5) {
  if (x < -82 || x > 64 || z < -62 || z > 62) return false;
  if (terrainField.getWaterSignedDistance(x, z) < minWater) return false;
  if (terrainField.getSlope(x, z) > maxSlope) return false;
  for (const fp of footprints) {
    if (Math.hypot(x - fp.x, z - fp.z) < r + fp.keepR * 0.72) return false;
  }
  return true;
}

/**
 * Hand-crafted flagship layout for Savatthi (stop #41):
 *   - Jetavana Arama (west, around tank (-58, -6), keeping camera sightline (-33,+8)->(-49,-14) wide open)
 *   - Dvarakotthaka City Gate & pakara rampart at (-19, -23) straddling road along X
 *   - Savatthi Market Lane along x in [-11, +16], z in [-30, -16]
 */
function planSavatthi(items, footprints, trailField) {
  // Jetavana Arama (west)
  pushItem(items, footprints, { type: "torana", x: -34.5, z: -20.5, yaw: Math.PI * 0.46, scale: 1.0, wingLen: 3.4, fw: 1.6, fd: 9.8, keepR: 4.5 });
  pushItem(items, footprints, { type: "upatthanasala", x: -53.0, z: -31.0, yaw: 0.14, scale: 0.96, fw: 11.4, fd: 7.4, keepR: 8.6 });
  pushItem(items, footprints, { type: "kuti", x: -68.0, z: -21.0, yaw: 1.25, variant: 0, fw: 4.0, fd: 4.6, keepR: 4.2 });
  pushItem(items, footprints, { type: "kuti", x: -65.5, z: -31.0, yaw: 0.55, variant: 1, fw: 4.0, fd: 4.6, keepR: 4.2 });
  pushItem(items, footprints, { type: "kuti", x: -40.5, z: -32.5, yaw: -0.35, variant: 0, fw: 4.0, fd: 4.6, keepR: 4.2 });
  pushItem(items, footprints, { type: "cankama", x: -52.5, z: -20.5, yaw: 0.08, length: 9.8, fw: 10.0, fd: 2.8, keepR: 4.2 });

  // Savatthi Fortified Dvarakotthaka City Gate & pakara rampart (east-west road passes straight through!)
  pushItem(items, footprints, { type: "city_gate", x: -19.0, z: -22.5, yaw: Math.PI * 0.5, wingLen: 8.5, fw: 4.2, fd: 26.0, keepR: 7.8 });

  // Savatthi Alms-Round Market Lane (north side facing south onto lane z=-22.5)
  pushItem(items, footprints, { type: "house", x: -7.5, z: -31.5, yaw: 0.04, stories: 2, paletteIdx: 0, fw: 7.6, fd: 5.8, keepR: 5.8 });
  pushItem(items, footprints, { type: "house", x: 3.5, z: -31.5, yaw: -0.04, stories: 2, paletteIdx: 1, fw: 7.6, fd: 5.8, keepR: 5.8 });
  pushItem(items, footprints, { type: "house", x: 14.0, z: -30.5, yaw: -0.08, stories: 1, paletteIdx: 2, fw: 6.6, fd: 5.0, keepR: 5.2 });
  pushItem(items, footprints, { type: "stall", x: -9.0, z: -26.4, yaw: 0.0, awningHex: AWNING_COLORS[0], fw: 3.5, fd: 2.2, keepR: 2.8 });
  pushItem(items, footprints, { type: "stall", x: 1.5, z: -26.5, yaw: 0.06, awningHex: AWNING_COLORS[1], fw: 3.5, fd: 2.2, keepR: 2.8 });
  pushItem(items, footprints, { type: "stall", x: 11.2, z: -26.0, yaw: -0.08, awningHex: AWNING_COLORS[2], fw: 3.5, fd: 2.2, keepR: 2.8 });

  // Savatthi Alms-Round Market Lane (south side facing north onto lane z=-22.5)
  pushItem(items, footprints, { type: "house", x: -6.5, z: -13.5, yaw: Math.PI - 0.05, stories: 1, paletteIdx: 3, fw: 6.6, fd: 5.0, keepR: 5.2 });
  pushItem(items, footprints, { type: "house", x: 6.0, z: -13.2, yaw: Math.PI + 0.06, stories: 2, paletteIdx: 2, fw: 7.6, fd: 5.8, keepR: 5.8 });
  pushItem(items, footprints, { type: "stall", x: 14.5, z: -17.5, yaw: Math.PI - 0.14, awningHex: AWNING_COLORS[3], fw: 3.5, fd: 2.2, keepR: 2.8 });
  pushItem(items, footprints, { type: "ring_well", x: -0.2, z: -18.0, yaw: 0.4, fw: 3.2, fd: 3.2, keepR: 2.8 });
  pushItem(items, footprints, { type: "bullock_cart", x: 15.8, z: -21.2, yaw: Math.PI * 0.46, fw: 2.2, fd: 4.4, keepR: 3.0 });
  pushItem(items, footprints, { type: "props", x: -11.5, z: -15.8, yaw: 0.25, fw: 2.8, fd: 2.2, keepR: 2.2 });
  pushItem(items, footprints, { type: "props", x: 11.5, z: -15.0, yaw: -0.4, fw: 2.8, fd: 2.2, keepR: 2.2 });

  // Sweep ochre packed-earth streets along Jetavana yard & Savatthi market lane
  for (let x = -66; x <= 20; x += 2.5) {
    trailField.dab(x, -22.5, x > -18 && x < 18 ? 4.4 : 3.4, 0, 0.90);
  }
  trailField.dab(-52.5, -26.5, 9.5, 0, 0.52);
}

/**
 * Picks a suitable anchor (ax, az) with low slope and generous river clearance near the first zone.
 */
function findFlatAnchor(terrainField, recipe, baseX, baseZ, radiusList = [0, 10, 20, 30], maxSlope = 0.18, minWater = 9.0) {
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

/**
 * Plans settlement buildings & props deterministically for the active Walk Path location.
 */
export function planSettlementLayout(recipe, terrainField, trailField, rand) {
  const items = [];
  const footprints = [];
  const { pick } = createRngHelpers(rand);
  const slug = recipe.placeSlug || "";
  const settlement = recipe.settlement || { tier: "gama", arama: false };
  const tier = settlement.tier || "gama";
  const hasArama = Boolean(settlement.arama);
  const z0 = (recipe.zones && recipe.zones[0]) || { x: -16, z: -12 };

  if (slug === "savatthi") {
    planSavatthi(items, footprints, trailField);
  } else if (tier === "mahanagara") {
    // Fortified Great City layout positioned gently offset from central landmark
    const [ax, az] = findFlatAnchor(terrainField, recipe, z0.x - 2, Math.max(-34, Math.min(-16, z0.z - 6)), [0, 8, 16, 24], 0.22, 11.0);
    pushItem(items, footprints, { type: "city_gate", x: ax - 15.0, z: az, yaw: Math.PI * 0.5, wingLen: 6.5, fw: 4.0, fd: 22.0, keepR: 7.2 });
    const laneSlots = [
      { type: "house", x: ax - 5.0, z: az - 8.2, yaw: 0.04, stories: 2, paletteIdx: 0, fw: 7.4, fd: 5.6, keepR: 5.6 },
      { type: "house", x: ax + 5.8, z: az - 8.0, yaw: -0.05, stories: 2, paletteIdx: 1, fw: 7.4, fd: 5.6, keepR: 5.6 },
      { type: "house", x: ax - 4.0, z: az + 8.4, yaw: Math.PI - 0.04, stories: 1, paletteIdx: 2, fw: 6.4, fd: 4.8, keepR: 5.0 },
      { type: "house", x: ax + 6.5, z: az + 8.2, yaw: Math.PI + 0.06, stories: 2, paletteIdx: 3, fw: 7.4, fd: 5.6, keepR: 5.6 },
      { type: "stall", x: ax - 5.8, z: az - 3.6, yaw: 0, awningHex: pick(AWNING_COLORS), fw: 3.4, fd: 2.2, keepR: 2.6 },
      { type: "stall", x: ax + 4.8, z: az - 3.5, yaw: 0.05, awningHex: pick(AWNING_COLORS), fw: 3.4, fd: 2.2, keepR: 2.6 },
      { type: "ring_well", x: ax + 0.4, z: az + 3.8, yaw: 0.2, fw: 3.0, fd: 3.0, keepR: 2.6 },
      { type: "bullock_cart", x: ax + 13.0, z: az + 1.2, yaw: Math.PI * 0.48, fw: 2.2, fd: 4.4, keepR: 2.8 },
    ];
    for (const sl of laneSlots) {
      if (canPlaceBuilding(terrainField, [], sl.x, sl.z, 2.0, 0.36, 4.2)) {
        pushItem(items, footprints, sl);
      }
    }
    for (let x = ax - 18; x <= ax + 16; x += 2.5) trailField.dab(x, az, 4.2, 0, 0.88);
    if (hasArama) {
      const [mx, mz] = findFlatAnchor(terrainField, recipe, ax - 32, az + 14, [0, 8, 16, 24], 0.24, 7.5);
      if (canPlaceBuilding(terrainField, footprints, mx, mz, 6.0, 0.32, 6.0)) {
        pushItem(items, footprints, { type: "upatthanasala", x: mx, z: mz, yaw: 0.35, scale: 0.90, fw: 10.6, fd: 6.8, keepR: 7.8 });
        if (canPlaceBuilding(terrainField, footprints, mx + 8.8, mz + 1.5, 2.8, 0.32, 5.0)) {
          pushItem(items, footprints, { type: "kuti", x: mx + 8.8, z: mz + 1.5, yaw: -0.45, variant: 0, fw: 4.0, fd: 4.4, keepR: 4.0 });
        }
      }
    }
  } else if (tier === "nigama") {
    const [ax, az] = findFlatAnchor(terrainField, recipe, z0.x - 4, z0.z - 6, [0, 8, 16, 24], 0.22, 8.5);
    pushItem(items, footprints, { type: "torana", x: ax - 12.0, z: az, yaw: Math.PI * 0.5, scale: 0.95, wingLen: 2.2, fw: 1.6, fd: 8.2, keepR: 3.8 });
    const slots = [
      { type: "upatthanasala", x: ax - 1.5, z: az - 9.0, yaw: 0.06, scale: 0.82, fw: 9.8, fd: 6.4, keepR: 7.2 },
      { type: "house", x: ax + 8.5, z: az - 7.8, yaw: -0.1, stories: 1, paletteIdx: 1, fw: 6.4, fd: 4.8, keepR: 5.0 },
      { type: "house", x: ax + 2.5, z: az + 8.2, yaw: Math.PI + 0.08, stories: 1, paletteIdx: 0, fw: 6.4, fd: 4.8, keepR: 5.0 },
      { type: "stall", x: ax - 4.0, z: az + 4.4, yaw: Math.PI, awningHex: pick(AWNING_COLORS), fw: 3.4, fd: 2.2, keepR: 2.6 },
      { type: "stall", x: ax + 7.2, z: az + 4.2, yaw: Math.PI - 0.12, awningHex: pick(AWNING_COLORS), fw: 3.4, fd: 2.2, keepR: 2.6 },
      { type: "ring_well", x: ax - 7.5, z: az + 4.2, yaw: 0.5, fw: 3.0, fd: 3.0, keepR: 2.6 },
      { type: "bullock_cart", x: ax + 12.5, z: az + 0.5, yaw: Math.PI * 0.44, fw: 2.2, fd: 4.4, keepR: 2.8 },
    ];
    for (const sl of slots) {
      if (canPlaceBuilding(terrainField, [], sl.x, sl.z, 2.0, 0.34, 4.5)) {
        pushItem(items, footprints, sl);
      }
    }
    if (hasArama && canPlaceBuilding(terrainField, footprints, ax - 14.5, az - 9.0, 3.0, 0.32, 5.0)) {
      pushItem(items, footprints, { type: "kuti", x: ax - 14.5, z: az - 9.0, yaw: 0.42, variant: 1, fw: 4.0, fd: 4.4, keepR: 4.0 });
    }
    for (let x = ax - 14; x <= ax + 14; x += 2.5) trailField.dab(x, az, 3.8, 0, 0.85);
  } else if (tier === "gama") {
    const [ax, az] = findFlatAnchor(terrainField, recipe, z0.x - 4, z0.z - 2, [0, 8, 16, 24], 0.22, 8.0);
    const huts = [
      { x: ax - 7.5, z: az - 7.2, yaw: 0.28, variant: 0 },
      { x: ax + 2.5, z: az - 8.5, yaw: -0.18, variant: 1 },
      { x: ax + 10.5, z: az - 2.2, yaw: -1.15, variant: 0 },
      { x: ax - 5.5, z: az + 7.6, yaw: Math.PI - 0.32, variant: 1 },
    ];
    for (const h of huts) {
      if (canPlaceBuilding(terrainField, footprints, h.x, h.z, 2.8, 0.34, 4.5)) {
        pushItem(items, footprints, { type: "village_hut", x: h.x, z: h.z, yaw: h.yaw, variant: h.variant, fw: 4.8, fd: 3.9, keepR: 4.2 });
      }
    }
    if (canPlaceBuilding(terrainField, footprints, ax + 1.5, az + 1.8, 2.0, 0.32, 4.0)) {
      pushItem(items, footprints, { type: "ring_well", x: ax + 1.5, z: az + 1.8, yaw: 0.3, fw: 3.0, fd: 3.0, keepR: 2.6 });
    }
    if (canPlaceBuilding(terrainField, footprints, ax + 7.8, az + 5.8, 2.2, 0.32, 4.0)) {
      pushItem(items, footprints, { type: "bullock_cart", x: ax + 7.8, z: az + 5.8, yaw: 0.9, fw: 2.2, fd: 4.4, keepR: 2.8 });
    }
    if (canPlaceBuilding(terrainField, footprints, ax - 1.5, az - 5.2, 1.4, 0.32, 4.0)) {
      pushItem(items, footprints, { type: "props", x: ax - 1.5, z: az - 5.2, yaw: 0.1, fw: 2.6, fd: 2.0, keepR: 2.2 });
    }
    if (hasArama && canPlaceBuilding(terrainField, footprints, ax - 14.5, az + 2.5, 3.0, 0.32, 5.0)) {
      pushItem(items, footprints, { type: "kuti", x: ax - 14.5, z: az + 2.5, yaw: 0.85, variant: 0, fw: 4.0, fd: 4.4, keepR: 4.0 });
    }
    trailField.dab(ax + 1.0, az, 10.5, 0, 0.62);
  } else if (tier === "sacred_grove") {
    const ov = recipe.overrides || {};
    if (ov.bodhiTree) {
      // Sacred Bodhi tree at (-18, -6) framed by wooden vedika railing & eastern torana
      pushItem(items, footprints, { type: "vedika_enclosure", x: -18, z: -6, radius: 5.8, gapYaw: Math.PI * 0.22, fw: 12.0, fd: 12.0, keepR: 6.4 });
      pushItem(items, footprints, { type: "torana", x: -10.8, z: -1.8, yaw: Math.PI * 0.72, scale: 0.92, wingLen: 1.4, fw: 1.5, fd: 6.6, keepR: 3.2 });
      pushItem(items, footprints, { type: "kuti", x: -30.5, z: -13.5, yaw: 0.65, variant: 0, fw: 4.0, fd: 4.4, keepR: 4.2 });
    } else if (ov.birthSalaAndTank) {
      // Lumbini Birth Sala at (-8, 12) framed by vedika railing & torana
      pushItem(items, footprints, { type: "vedika_enclosure", x: -8, z: 12, radius: 5.6, gapYaw: -Math.PI * 0.5, fw: 11.4, fd: 11.4, keepR: 6.2 });
      pushItem(items, footprints, { type: "torana", x: -8, z: 4.8, yaw: 0.0, scale: 0.92, wingLen: 1.6, fw: 6.8, fd: 1.5, keepR: 3.2 });
      pushItem(items, footprints, { type: "kuti", x: -21.5, z: 4.0, yaw: 0.85, variant: 1, fw: 4.0, fd: 4.4, keepR: 4.2 });
    } else {
      const [ax, az] = findFlatAnchor(terrainField, recipe, z0.x - 2, z0.z - 2, [0, 8, 16], 0.22, 6.5);
      pushItem(items, footprints, { type: "torana", x: ax + 4.5, z: az, yaw: Math.PI * 0.5, scale: 0.90, wingLen: 1.6, fw: 1.5, fd: 6.8, keepR: 3.2 });
      if (canPlaceBuilding(terrainField, footprints, ax - 5.5, az - 4.0, 2.8, 0.30, 5.0)) {
        pushItem(items, footprints, { type: "kuti", x: ax - 5.5, z: az - 4.0, yaw: 0.55, variant: 0, fw: 4.0, fd: 4.4, keepR: 4.2 });
      }
      if (canPlaceBuilding(terrainField, footprints, ax - 4.5, az + 5.5, 2.8, 0.30, 5.0)) {
        pushItem(items, footprints, { type: "kuti", x: ax - 4.5, z: az + 5.5, yaw: -0.65, variant: 1, fw: 4.0, fd: 4.4, keepR: 4.2 });
      }
    }
  } else if (tier === "wilderness") {
    // Pure wilderness for river crossings; solitary hermitage kuti for hill/forest retreats
    if (["pandava_hill", "mankulapabbata", "palileyya"].includes(slug)) {
      const [ax, az] = findFlatAnchor(terrainField, recipe, z0.x - 10, z0.z - 8, [0, 8, 16, 24], 0.24, 6.5);
      if (canPlaceBuilding(terrainField, footprints, ax, az, 2.8, 0.32, 5.5)) {
        pushItem(items, footprints, { type: "kuti", x: ax, z: az, yaw: 0.52, variant: 0, fw: 4.0, fd: 4.4, keepR: 4.2 });
      }
    }
  }

  /**
   * True if world point (x, z) falls inside any building footprint + optional padding
   * (used to keep procedural trees, logs, boulders, and understory grass out of interiors).
   */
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
    return false;
  }

  return { tier, hasArama, items, footprints, isBlocked };
}

/**
 * Compiles planned architecture items into 7 material-batched static MeshChunks on `root`.
 */
export function buildArchitectureWorld({
  root,
  layout,
  terrainField,
  trailField,
  rand,
  solidColliders,
  archMats,
}) {
  if (!layout || !layout.items.length) return { footprints: [] };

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
        addDvarakotthakaCityGate(ctx, it.x, it.z, it.yaw, it.wingLen ?? 8.0);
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
    }
  }

  for (const [kind, chunk] of Object.entries(ch)) {
    if (chunk.count === 0) continue;
    const geo = chunk.buildGeometry();
    const mesh = new THREE.Mesh(geo, archMats[kind]);
    mesh.name = `arch_${kind}`;
    mesh.castShadow = kind !== "dark";
    mesh.receiveShadow = true;
    root.add(mesh);
  }

  return { footprints: layout.footprints };
}
