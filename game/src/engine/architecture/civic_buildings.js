/**
 * 5th-century BCE Ancient Indian urban, civic, rural, and street micro-prop builders
 * grounded in Sanci/Bharhut bas-reliefs and NBPW archaeological excavations:
 *   - addDvarakotthakaCityGate   (fortified brick pakara ramparts, twin bastion towers, sala gatehouse)
 *   - addCourtyardMerchantHouse  (1F or 2F limewashed house with balcony, jala windows, sala vault roof)
 *   - addVillageHut              (rural mud-plaster & reed-thatch gama hut)
 *   - addMarketStall             (timber bazaar stall with dyed cotton awning, spice baskets, pots)
 *   - addRingWell                (NBPW circular brick ring-well with timber pulley & clay jars)
 *   - addBullockCart             (ancient Indian sakata cart with 8-spoke wheels & bamboo hood)
 *   - addStreetPropsCluster      (ghata jars, grain silo, lamp pillar, bench, woven bamboo fence)
 */
import {
  makeLocalFrame,
  sampleFootprintGround,
  addSteppedPlinth,
  addTimberColumn,
  addVedikaSegment,
  addRecessedDoorway,
  addLatticeWindow,
  addOverhangingBalcony,
  addBarrelVaultRoof,
  addHippedThatchRoof,
  addLoftedWallBand,
  addTerracottaJar,
} from "./arch_primitives.js";

const HOUSE_PLASTER_PALETTE = [0xfff6e8, 0xf8e6c8, 0xf2d8b4, 0xfffaf0];

/**
 * Fortified twin-towered Dvarakotthaka city gateway spanning a clear 4.8 m walkable road along local Z.
 * Flanking battered red-brick pakara ramparts run along local ±X.
 */
export function addDvarakotthakaCityGate(ctx, x, z, yaw = 0, wingLen = 9.5) {
  const { ch, terrainField, trailField, solidColliders } = ctx;
  const roadSpan = 4.8;
  const towerW = 3.6;
  const towerD = 4.0;
  const towerH = 6.2;
  const wallH = 3.9;
  const gateLintelY = 4.05;

  const ground = sampleFootprintGround(terrainField, x, z, roadSpan * 0.5 + towerW + wingLen * 0.6, towerD * 0.5 + 0.6, yaw);
  const sink = Math.max(1.2, ground.floorY - ground.minY + 0.9);
  const frame = makeLocalFrame(x, ground.floorY, z, yaw);

  // Twin flanking bastion towers (non-overlapping 3-tier masonry split)
  const lowerTop = towerH * 0.56;
  const upperTop = towerH - 0.26;
  for (const sx of [-1, 1]) {
    const tx = sx * (roadSpan * 0.5 + towerW * 0.5);
    // Lower battered fired-brick shaft (y: -sink .. towerH * 0.56)
    const lowerH = lowerTop + sink;
    frame.addBox(ch.brick, tx, lowerTop - lowerH * 0.5, 0, towerW + 0.35, lowerH, towerD + 0.35, 0xebd0b4, 0.96, 0.34);
    // Upper brick shaft (y: towerH * 0.56 .. towerH - 0.26)
    const upperH = upperTop - lowerTop;
    frame.addBox(ch.brick, tx, lowerTop + upperH * 0.5, 0, towerW + 0.08, upperH, towerD + 0.08, 0xf6dcc2, 1.02, 0.36);
    // Stone/brick string-course cornice ledge (y: towerH - 0.26 .. towerH)
    frame.addBox(ch.brick, tx, upperTop + 0.13, 0, towerW + 0.52, 0.26, towerD + 0.52, 0xffe8d0, 1.06, 0.42);

    // Narrow defensive window slits on outer faces
    for (const fz of ["+z", "-z"]) {
      const lz = fz === "+z" ? towerD * 0.5 + 0.12 : -(towerD * 0.5 + 0.12);
      addLatticeWindow(ch.timber, ch.dark, frame, tx, 3.85, lz, 0.72, 0.96, fz);
    }

    // Upper overhanging timber watch-gallery with vedika railing & corner posts
    const gY = towerH;
    const gW = towerW + 0.75;
    const gD = towerD + 0.75;
    frame.addBox(ch.timber, tx, gY + 0.08, 0, gW, 0.20, gD, 0xd4aa82, 0.95, 0.42);
    for (const cx of [-1, 1]) {
      for (const cz of [-1, 1]) {
        addTimberColumn(ch.timber, ch.brick, frame, tx + cx * (gW * 0.42), gY + 0.18, cz * (gD * 0.42), 2.05, 0.11, true);
      }
    }
    addVedikaSegment(ch.timber, frame, tx - gW * 0.46, gD * 0.46, tx + gW * 0.46, gD * 0.46, gY + 0.18, 0.92, 0xeac498);
    addVedikaSegment(ch.timber, frame, tx - gW * 0.46, -gD * 0.46, tx + gW * 0.46, -gD * 0.46, gY + 0.18, 0.92, 0xeac498);
    addVedikaSegment(ch.timber, frame, tx + sx * gW * 0.46, -gD * 0.46, tx + sx * gW * 0.46, gD * 0.46, gY + 0.18, 0.92, 0xeac498);

    // Barrel-vaulted terracotta watch-pavilion roof atop each tower
    const tFrame = makeLocalFrame(...frame.toW(tx, gY + 2.22, 0), yaw);
    addBarrelVaultRoof(ch.tile, ch.timber, ch.dark, tFrame, gW - 0.3, gD - 0.3, 0, 1.55, 0.45, {
      roofHex: 0xffe2c6,
      finials: 1,
      withGavaksa: true,
      segArc: 8,
    });

    // Tower OBB collider (never blocks central 4.8 m road)
    const [twx, twz] = frame.toW2(tx, 0);
    solidColliders.addBox(twx, twz, towerW + 0.35, towerD + 0.35, yaw, "city_gate_tower");

    // Flanking battered red-brick pakara rampart wall (starts cleanly at outer tower face)
    if (wingLen > 1.0) {
      const xStart = sx * (roadSpan * 0.5 + towerW + 0.175);
      const xEnd = sx * (roadSpan * 0.5 + towerW + 0.175 + wingLen);
      const [wx0, wz0] = frame.toW2(xStart, 0);
      const [wx1, wz1] = frame.toW2(xEnd, 0);
      addRampartWallRun(ctx, wx0, wz0, wx1, wz1, wallH);
    }
  }

  // Heavy teak overhead lintel bridge spanning the 4.8 m clear walkable passage
  frame.addBox(ch.timber, 0, gateLintelY, 0, roadSpan + 0.6, 0.42, towerD - 0.15, 0xc49c76, 0.94, 0.38);
  for (const sz of [-1, 1]) {
    frame.addBox(ch.timber, 0, gateLintelY + 0.08, sz * (towerD * 0.44), roadSpan + 0.8, 0.48, 0.34, 0xd8b288, 1.02, 0.42);
    // Open pinned-back massive wooden city gate leaves flanking passage edges
    for (const sx of [-1, 1]) {
      frame.addBox(ch.timber, sx * (roadSpan * 0.5 - 0.16), gateLintelY * 0.46, sz * 0.85, 0.20, gateLintelY - 0.35, 1.65, 0xc89e74, 0.90, 0.42);
    }
  }

  // Upper central gatehouse bridge chamber (plaster + jala windows + vedika balcony)
  const chamberH = 2.65;
  frame.addBox(ch.plaster, 0, gateLintelY + 0.21 + chamberH * 0.5, 0, roadSpan + 0.4, chamberH, towerD * 0.82, 0xfff5e4, 1.0, 0.34);
  for (const fz of ["+z", "-z"]) {
    const sgn = fz === "+z" ? 1 : -1;
    addOverhangingBalcony(ch.timber, frame, 0, gateLintelY + 0.26, sgn * (towerD * 0.41), roadSpan - 0.4, 0.78, sgn);
    addLatticeWindow(ch.timber, ch.dark, frame, -1.15, gateLintelY + 1.65, sgn * (towerD * 0.41), 0.96, 0.88, fz);
    addLatticeWindow(ch.timber, ch.dark, frame, 1.15, gateLintelY + 1.65, sgn * (towerD * 0.41), 0.96, 0.88, fz);
  }

  // Hero central barrel-vaulted sala gatehouse roof crowning the passage
  addBarrelVaultRoof(ch.tile, ch.timber, ch.dark, frame, roadSpan + 0.65, towerD * 0.86, gateLintelY + 0.21 + chamberH, 2.35, 0.68, {
    roofHex: 0xffe4c8,
    finials: 3,
    withGavaksa: true,
    segArc: 12,
    ribStep: 2.0,
  });

  trailField.dab(x, z, roadSpan * 0.75, 0, 0.92);
  trailField.dab(x, z, towerW + wingLen * 0.4, 1, 0.56);
}

/**
 * Hero 1- or 2-story Early Historic urban courtyard/merchant house.
 */
export function addCourtyardMerchantHouse(ctx, x, z, yaw = 0, stories = 2, paletteIdx = 0) {
  const { ch, terrainField, trailField, solidColliders } = ctx;
  const w = stories >= 2 ? 7.4 : 6.4;
  const d = stories >= 2 ? 5.6 : 4.8;
  const plinthH = 0.54;
  const f1H = 2.85;
  const f2H = stories >= 2 ? 2.55 : 0;
  const ground = sampleFootprintGround(terrainField, x, z, w * 0.5 + 0.6, d * 0.5 + 0.8, yaw);
  const sink = Math.max(0.95, ground.floorY - ground.minY + 0.75);
  const frame = makeLocalFrame(x, ground.floorY, z, yaw);
  const wallHex = HOUSE_PLASTER_PALETTE[paletteIdx % HOUSE_PLASTER_PALETTE.length];

  // Grounded fired-brick plinth + front street steps
  addSteppedPlinth(ch.brick, frame, w, d, plinthH, sink, ["+z"], 1.9, 0xf2d4b8);

  // Ground floor limewashed mud-plaster mass + exposed dark teak frame posts
  frame.addBox(ch.plaster, 0, plinthH + f1H * 0.5, 0, w - 0.16, f1H, d - 0.16, wallHex, 1.0, 0.34);
  // Traditional geru red-ochre lower wall dado band (3 cm proud of plaster to avoid Z-fighting)
  frame.addBox(ch.brick, 0, plinthH + 0.28, 0, w - 0.10, 0.56, d - 0.10, 0xead0b6, 0.96, 0.45);
  for (const sx of [-1, 1]) {
    for (const sz of [-1, 1]) {
      frame.addBox(ch.timber, sx * (w * 0.5 - 0.08), plinthH + f1H * 0.5, sz * (d * 0.5 - 0.08), 0.20, f1H + 0.06, 0.20, 0xd4aa82, 0.96, 0.48);
    }
    frame.addBox(ch.timber, sx * (w * 0.5 - 0.06), plinthH + f1H - 0.08, 0, 0.18, 0.18, d, 0xc8a078, 0.94, 0.45);
  }
  for (const sz of [-1, 1]) {
    frame.addBox(ch.timber, 0, plinthH + f1H - 0.08, sz * (d * 0.5 - 0.06), w, 0.18, 0.18, 0xc8a078, 1.0, 0.45);
  }

  // Street-facing recessed alms doorway & carved jala windows
  addRecessedDoorway(ch.timber, ch.dark, ch.brick, frame, 0, plinthH, (d - 0.16) * 0.5, 1.28, 2.18, 1);
  addLatticeWindow(ch.timber, ch.dark, frame, -w * 0.31, plinthH + 1.56, (d - 0.16) * 0.5, 0.92, 0.84, "+z");
  addLatticeWindow(ch.timber, ch.dark, frame, w * 0.31, plinthH + 1.56, (d - 0.16) * 0.5, 0.92, 0.84, "+z");
  addLatticeWindow(ch.timber, ch.dark, frame, w * 0.5 - 0.08, plinthH + 1.56, 0, 0.92, 0.84, "+x");
  addLatticeWindow(ch.timber, ch.dark, frame, -w * 0.5 + 0.08, plinthH + 1.56, 0, 0.92, 0.84, "-x");

  if (stories >= 2) {
    // Timber belt cornice separating ground & upper floor + projecting eaves awning
    const f2Base = plinthH + f1H;
    frame.addBox(ch.tile, 0, f2Base + 0.08, d * 0.5 + 0.32, w + 0.45, 0.14, 0.85, 0xf0d2b6, 0.98, 0.42, 0.18, 0);

    // Upper floor slightly inset plaster chamber
    const uw = w - 0.45;
    const ud = d - 0.45;
    frame.addBox(ch.plaster, 0, f2Base + f2H * 0.5, 0, uw, f2H, ud, wallHex, 1.04, 0.34);
    for (const sx of [-1, 1]) {
      for (const sz of [-1, 1]) {
        frame.addBox(ch.timber, sx * (uw * 0.5 - 0.04), f2Base + f2H * 0.5, sz * (ud * 0.5 - 0.04), 0.18, f2H, 0.18, 0xd8b288, 0.98, 0.48);
      }
    }

    // Overhanging Sanchi-style bracketed balcony with mini vedika rail
    addOverhangingBalcony(ch.timber, frame, 0, f2Base + 0.18, ud * 0.5, w * 0.62, 1.08, 1);
    addRecessedDoorway(ch.timber, ch.dark, ch.brick, frame, 0, f2Base + 0.24, ud * 0.5, 1.08, 1.92, 1);
    addLatticeWindow(ch.timber, ch.dark, frame, -uw * 0.32, f2Base + 1.38, ud * 0.5, 0.84, 0.76, "+z");
    addLatticeWindow(ch.timber, ch.dark, frame, uw * 0.32, f2Base + 1.38, ud * 0.5, 0.84, 0.76, "+z");

    // Iconic barrel-vaulted terracotta sala roof with horseshoe gavaksa gables & finials
    addBarrelVaultRoof(ch.tile, ch.timber, ch.dark, frame, uw + 0.1, ud + 0.1, f2Base + f2H, 2.25, 0.68, {
      roofHex: paletteIdx % 2 === 0 ? 0xffe4c8 : 0xf0d2b6,
      finials: 3,
      withGavaksa: true,
      segArc: 10,
      ribStep: 2.3,
    });
  } else {
    // 1-story terracotta-tiled sala roof with shaded front porch canopy
    frame.addBox(ch.tile, 0, plinthH + f1H - 0.18, d * 0.5 + 0.52, w * 0.62, 0.12, 1.15, 0xf2d4b8, 0.98, 0.42, 0.24, 0);
    for (const sx of [-1, 1]) {
      addTimberColumn(ch.timber, ch.brick, frame, sx * (w * 0.28), plinthH, d * 0.5 + 0.94, f1H - 0.28, 0.085, true);
    }
    addBarrelVaultRoof(ch.tile, ch.timber, ch.dark, frame, w, d, plinthH + f1H, 1.85, 0.62, {
      roofHex: 0xf4d6ba,
      finials: 2,
      withGavaksa: true,
      segArc: 10,
    });
  }

  // Street-side water jar beside entrance
  addTerracottaJar(ch.brick, frame, w * 0.38, plinthH, d * 0.5 + 0.35, 0.85, 0xf6d0b4);

  trailField.dab(x, z, Math.max(w, d) * 0.68, 1, 0.64);
  trailField.dab(x, z, Math.max(w, d) * 0.72, 0, 0.36);
  solidColliders.addBox(x, z, w + 0.24, d + 0.24, yaw, "house");
  if (stories < 2) {
    for (const sx of [-1, 1]) {
      const [px, pz] = frame.toW2(sx * (w * 0.28), d * 0.5 + 0.94);
      solidColliders.addCircle(px, pz, 0.16, "porch_column");
    }
  }
}

/**
 * Rural gama mud-plaster & wattle-and-daub hut with overhanging reed thatch roof.
 */
export function addVillageHut(ctx, x, z, yaw = 0, variant = 0) {
  const { ch, terrainField, trailField, solidColliders } = ctx;
  const w = 4.6 + (variant % 2) * 0.5;
  const d = 3.7;
  const plinthH = 0.34;
  const wallH = 2.35;
  const ground = sampleFootprintGround(terrainField, x, z, w * 0.5 + 0.5, d * 0.5 + 0.5, yaw);
  const sink = Math.max(0.85, ground.floorY - ground.minY + 0.65);
  const frame = makeLocalFrame(x, ground.floorY, z, yaw);

  addSteppedPlinth(ch.brick, frame, w, d, plinthH, sink, ["+z"], 1.5, 0xecd0b2);
  frame.addBox(ch.plaster, 0, plinthH + wallH * 0.5, 0, w - 0.14, wallH, d - 0.14, variant % 2 === 0 ? 0xfff0d6 : 0xf4dec0, 1.0, 0.38);
  frame.addBox(ch.brick, 0, plinthH + 0.24, 0, w - 0.08, 0.48, d - 0.08, 0xe8ccb0, 0.96, 0.45);

  // Teak corner posts & bamboo porch beam
  for (const sx of [-1, 1]) {
    for (const sz of [-1, 1]) {
      frame.addBox(ch.timber, sx * (w * 0.5 - 0.06), plinthH + wallH * 0.5, sz * (d * 0.5 - 0.06), 0.16, wallH, 0.16, 0xd4aa82, 0.94, 0.5);
    }
  }
  addRecessedDoorway(ch.timber, ch.dark, ch.brick, frame, -0.35, plinthH, (d - 0.14) * 0.5, 1.12, 1.98, 1);
  addLatticeWindow(ch.timber, ch.dark, frame, 1.15, plinthH + 1.38, (d - 0.14) * 0.5, 0.72, 0.64, "+z");
  addHippedThatchRoof(ch.thatch, ch.timber, frame, w, d, plinthH + wallH, 1.85, 0.82, variant % 2 === 0 ? 0xfae6c0 : 0xebd6ac);

  // Side earthen grain jar
  addTerracottaJar(ch.brick, frame, w * 0.5 + 0.42, 0, 0.3, 1.05, 0xf2ccb0);

  trailField.dab(x, z, 3.8, 1, 0.56);
  trailField.dab(x, z, 4.5, 0, 0.45);
  solidColliders.addBox(x, z, w + 0.24, d + 0.24, yaw, "village_hut");
}

/**
 * Open timber bazaar stall with angled natural-dye cotton awning, counter, spice baskets & pots.
 */
export function addMarketStall(ctx, x, z, yaw = 0, awningHex = 0xc98838) {
  const { ch, terrainField, trailField, solidColliders } = ctx;
  const w = 3.4;
  const d = 2.1;
  const ground = sampleFootprintGround(terrainField, x, z, w * 0.5 + 0.3, d * 0.5 + 0.3, yaw);
  const frame = makeLocalFrame(x, ground.floorY, z, yaw);

  // Timber frame poles (taller at back, lower at front for angled awning)
  for (const sx of [-1, 1]) {
    frame.addBox(ch.timber, sx * (w * 0.46), 1.32, -d * 0.44, 0.11, 2.75, 0.11, 0xd4aa82, 0.96, 0.5);
    frame.addBox(ch.timber, sx * (w * 0.46), 1.08, d * 0.44, 0.11, 2.25, 0.11, 0xd4aa82, 1.0, 0.5);
  }
  // Angled dyed-cotton awning canopy (front + rear valance flaps)
  frame.addBox(ch.fabric, 0, 2.38, 0.04, w + 0.42, 0.06, d + 0.58, awningHex, 1.06, 0.45, 0.24, 0);
  frame.addBox(ch.fabric, 0, 2.04, d * 0.44 + 0.28, w + 0.42, 0.24, 0.05, awningHex, 0.92, 0.5);

  // Wooden counter + woven cloth runner
  frame.addBox(ch.timber, 0, 0.42, 0.18, w - 0.18, 0.84, 0.96, 0xe0ba90, 0.98, 0.48);
  frame.addBox(ch.fabric, 0, 0.86, 0.18, w - 0.28, 0.05, 0.88, 0xe8d4a6, 1.02, 0.5);

  // Spice/grain baskets & stacked terracotta pots
  const spiceColors = [0xe4ab3a, 0xba4c38, 0xe8d4a2, 0x8b9c46];
  for (let i = 0; i < 4; i++) {
    const bx = -1.05 + i * 0.70;
    frame.addLathe(ch.thatch, bx, 0.88, 0.18, [[0.18, 0], [0.24, 0.16], [0.20, 0.22]], 8, 0xe8d0a0, 0.98);
    frame.addLathe(ch.fabric, bx, 1.04, 0.18, [[0.19, 0], [0.12, 0.10], [0.02, 0.14]], 8, spiceColors[i], 1.06);
  }
  addTerracottaJar(ch.brick, frame, -w * 0.34, 0, -0.58, 0.88, 0xf6d0b4);
  addTerracottaJar(ch.brick, frame, -w * 0.18, 0, -0.62, 0.68, 0xebd0b4);

  trailField.dab(x, z, 2.5, 1, 0.44);
  solidColliders.addBox(x, z, w, d, yaw, "market_stall");
}

/**
 * NBPW-period circular brick ring-well with stepped paving apron, teak A-frame pulley, and clay jars.
 */
export function addRingWell(ctx, x, z, yaw = 0) {
  const { ch, terrainField, trailField, solidColliders } = ctx;
  const ground = sampleFootprintGround(terrainField, x, z, 2.2, 2.2, yaw);
  const sink = Math.max(0.95, ground.floorY - ground.minY + 0.65);
  const frame = makeLocalFrame(x, ground.floorY + 0.08, z, yaw);

  // Octagonal stepped brick paving apron
  frame.addLathe(
    ch.brick,
    0,
    -sink,
    0,
    [[2.15, 0], [2.15, sink + 0.12], [1.95, sink + 0.18], [1.95, sink + 0.24]],
    10,
    0xf4d6ba,
    0.96,
    2.4,
    0.6
  );
  // Circular terracotta ring-well curb
  frame.addLathe(
    ch.brick,
    0,
    0.18,
    0,
    [[1.12, 0], [1.08, 0.78], [1.18, 0.86], [0.96, 0.90], [0.84, 0.84], [0.84, 0.0]],
    14,
    0xffe0c4,
    1.04,
    2.6,
    0.8
  );
  // Dark water surface inside well
  frame.addLathe(ch.dark, 0, 0.48, 0, [[0.01, 0], [0.82, 0]], 12, 0x16282a, 0.75);

  // Teak A-frame uprights & crossbeam with pulley wheel
  for (const sx of [-1, 1]) {
    frame.addBox(ch.timber, sx * 1.05, 1.38, 0, 0.14, 2.38, 0.14, 0xd4aa82, 0.96, 0.5);
  }
  frame.addBox(ch.timber, 0, 2.48, 0, 2.55, 0.14, 0.18, 0xe8c49a, 1.02, 0.45);
  // Rope & hanging clay pot
  frame.addBox(ch.thatch, 0, 1.82, 0, 0.05, 1.24, 0.05, 0xf2dfc0, 1.0, 0.5);
  addTerracottaJar(ch.brick, frame, 0, 1.02, 0, 0.48, 0xf6d0b2);
  // Two water jars resting on apron
  addTerracottaJar(ch.brick, frame, 1.38, 0.18, 0.82, 0.92, 0xf4ccb0);
  addTerracottaJar(ch.brick, frame, -1.28, 0.18, 0.96, 0.76, 0xecd0b4);

  trailField.dab(x, z, 2.8, 0, 0.65);
  trailField.dab(x, z, 2.3, 1, 0.50);
  solidColliders.addCircle(x, z, 1.25, "ring_well");
}

/**
 * Ancient Indian sakata bullock cart with twin 8-spoke wooden wheels & arched woven bamboo canopy.
 */
export function addBullockCart(ctx, x, z, yaw = 0) {
  const { ch, terrainField, trailField, solidColliders } = ctx;
  const ground = sampleFootprintGround(terrainField, x, z, 1.2, 2.2, yaw);
  const frame = makeLocalFrame(x, ground.floorY, z, yaw);
  const wheelR = 0.66;

  // Axle beam
  frame.addBox(ch.timber, 0, wheelR, 0, 1.98, 0.12, 0.12, 0xc8a078, 0.92, 0.5);

  // Twin 8-spoke wooden wheels at lx = ±0.92
  for (const sx of [-1, 1]) {
    const wx = sx * 0.92;
    const rimSegs = 12;
    for (let i = 0; i < rimSegs; i++) {
      const a0 = (i / rimSegs) * Math.PI * 2;
      const a1 = ((i + 1) / rimSegs) * Math.PI * 2;
      const z0 = Math.cos(a0) * wheelR;
      const y0 = wheelR + Math.sin(a0) * wheelR;
      const z1 = Math.cos(a1) * wheelR;
      const y1 = wheelR + Math.sin(a1) * wheelR;
      const len = Math.hypot(z1 - z0, y1 - y0) + 0.03;
      const ang = Math.atan2(y1 - y0, z1 - z0);
      frame.addBox(ch.timber, wx, (y0 + y1) * 0.5, (z0 + z1) * 0.5, 0.09, 0.10, len, 0xd4aa82, 0.98, 0.5, -ang, 0);
    }
    for (let i = 0; i < 4; i++) {
      const a = (i / 4) * Math.PI;
      frame.addBox(ch.timber, wx, wheelR, 0, 0.06, 0.06, wheelR * 1.95, 0xe8c298, 1.0, 0.5, a, 0);
    }
    frame.addBox(ch.timber, wx, wheelR, 0, 0.20, 0.18, 0.18, 0xb88e66, 0.9, 0.5);
  }

  // Plank bed & side lattice rails
  frame.addBox(ch.timber, 0, wheelR + 0.14, 0, 1.56, 0.11, 2.55, 0xe4be94, 1.02, 0.45);
  for (const sx of [-1, 1]) {
    frame.addBox(ch.timber, sx * 0.72, wheelR + 0.42, 0, 0.08, 0.46, 2.48, 0xd8b088, 0.96, 0.48);
  }

  // Arched woven bamboo-mat canopy hood
  const segs = 7;
  for (let i = 0; i < segs; i++) {
    const a0 = (i / segs) * Math.PI;
    const a1 = ((i + 1) / segs) * Math.PI;
    const x0 = -Math.cos(a0) * 0.78;
    const y0 = wheelR + 0.58 + Math.sin(a0) * 0.96;
    const x1 = -Math.cos(a1) * 0.78;
    const y1 = wheelR + 0.58 + Math.sin(a1) * 0.96;
    const segW = Math.hypot(x1 - x0, y1 - y0) + 0.04;
    const ang = Math.atan2(y1 - y0, x1 - x0);
    frame.addBox(ch.thatch, (x0 + x1) * 0.5, (y0 + y1) * 0.5, -0.10, segW, 0.07, 2.08, 0xf8e4bc, 0.98, 0.55, 0, ang);
  }

  // Forward yoke shafts resting gently toward the earth
  for (const sx of [-0.46, 0.46]) {
    frame.addBox(ch.timber, sx, wheelR - 0.14, 2.15, 0.09, 0.09, 2.05, 0xd4aa82, 0.95, 0.5, 0.24, 0);
  }
  frame.addBox(ch.timber, 0, 0.28, 3.05, 1.38, 0.09, 0.10, 0xe4be94, 1.0, 0.5);

  trailField.dab(x, z, 2.4, 1, 0.46);
  solidColliders.addBox(x, z, 2.0, 2.6, yaw, "bullock_cart");
  const [y0x, y0z] = frame.toW2(0, 1.0);
  const [y1x, y1z] = frame.toW2(0, 3.05);
  solidColliders.addSegment(y0x, y0z, y1x, y1z, 0.55, "bullock_cart_yoke");
}

/**
 * Street-side micro-props cluster: terracotta jars, grain silo, stone lamp pillar, bench.
 */
export function addStreetPropsCluster(ctx, x, z, yaw = 0) {
  const { ch, terrainField, trailField, solidColliders } = ctx;
  const ground = sampleFootprintGround(terrainField, x, z, 1.4, 1.2, yaw);
  const frame = makeLocalFrame(x, ground.floorY, z, yaw);

  // Plastered earthen grain silo (kotha)
  frame.addLathe(ch.plaster, -0.75, -0.05, -0.25, [[0.56, 0], [0.58, 0.72], [0.52, 1.18], [0.46, 1.26]], 10, 0xfff0d4, 0.98);
  frame.addLathe(ch.thatch, -0.75, 1.15, -0.25, [[0.72, 0], [0.36, 0.34], [0.04, 0.52]], 10, 0xf6e2b8, 1.0);

  // Terracotta ghata jars
  addTerracottaJar(ch.brick, frame, 0.15, 0, 0.18, 0.95, 0xf6d0b4);
  addTerracottaJar(ch.brick, frame, 0.56, 0, -0.15, 0.72, 0xebd0b4);

  // Low wooden seat bench
  frame.addBox(ch.timber, 0.45, 0.38, 0.72, 1.35, 0.10, 0.42, 0xe4be94, 1.0, 0.5);
  for (const sx of [-0.48, 0.48]) {
    frame.addBox(ch.timber, 0.45 + sx, 0.19, 0.72, 0.12, 0.38, 0.36, 0xc8a078, 0.9, 0.5);
  }

  // Carved brick oil-lamp pillar (dipastambha)
  frame.addBox(ch.brick, -0.25, 0.16, 0.85, 0.48, 0.32, 0.48, 0xf2d4b8, 1.0, 0.5);
  frame.addBox(ch.brick, -0.25, 0.72, 0.85, 0.24, 0.88, 0.24, 0xf8e0c4, 1.04, 0.5);
  frame.addBox(ch.brick, -0.25, 1.20, 0.85, 0.38, 0.12, 0.38, 0xffeed6, 1.08, 0.5);

  trailField.dab(x, z, 1.8, 1, 0.42);
  solidColliders.addBox(x, z, 2.2, 2.0, yaw, "street_props");
}

/**
 * Continuous battered red-brick pakara rampart wall run with crenellated parapet merlons.
 * Terrain-conforming per segment with spaced colliders (leaves optional gate gap open).
 */
export function addRampartWallRun(ctx, x0, z0, x1, z1, wallH = 3.9, gapCenter = null, gapHalf = 0) {
  const { ch, terrainField, trailField, solidColliders } = ctx;
  const dx = x1 - x0;
  const dz = z1 - z0;
  const totalLen = Math.hypot(dx, dz);
  if (totalLen < 0.6) return;
  const ux = dx / totalLen;
  const uz = dz / totalLen;
  const yaw = Math.atan2(-dz, dx);

  // Determine continuous sub-runs (splitting cleanly if a gap is specified)
  const runs = [];
  if (gapCenter && gapHalf > 0) {
    const proj = (gapCenter.x - x0) * ux + (gapCenter.z - z0) * uz;
    const g0 = Math.max(0, proj - gapHalf);
    const g1 = Math.min(totalLen, proj + gapHalf);
    if (g0 > 0.6) runs.push([0, g0]);
    if (totalLen - g1 > 0.6) runs.push([g1, totalLen]);
  } else {
    runs.push([0, totalLen]);
  }

  for (const [d0, d1] of runs) {
    const sx0 = x0 + ux * d0;
    const sz0 = z0 + uz * d0;
    const sx1 = x0 + ux * d1;
    const sz1 = z0 + uz * d1;
    const runLen = d1 - d0;
    if (runLen < 0.6) continue;

    // 3 stacked, strictly non-overlapping continuous lofted wall tiers (zero Z-fighting!)
    addLoftedWallBand(ch.brick, terrainField, sx0, sz0, sx1, sz1, 1.275, 0, wallH * 0.56, 0xe8cab0, 0.92, 0.34, 4.8, 1.8);
    addLoftedWallBand(ch.brick, terrainField, sx0, sz0, sx1, sz1, 1.01, wallH * 0.56, wallH - 0.03, 0xf2d6ba, 0.98, 0.36, 4.8, 0.0);
    addLoftedWallBand(ch.brick, terrainField, sx0, sz0, sx1, sz1, 1.11, wallH - 0.03, wallH + 0.11, 0xffe6cc, 1.04, 0.42, 4.8, 0.0);

    // Stepped merlon crenellations strictly inset by 0.95 m from both ends, flush atop coping (y = wallH + 0.11)
    const innerSpan = runLen - 1.9;
    if (innerSpan >= 0.1) {
      const mCount = Math.max(1, Math.floor(innerSpan / 1.85) + 1);
      for (let m = 0; m < mCount; m++) {
        const md = mCount === 1 ? runLen * 0.5 : 0.95 + (m / (mCount - 1)) * innerSpan;
        const mx = sx0 + ux * md;
        const mz = sz0 + uz * md;
        const gy = terrainField.getTerrainHeight(mx, mz);
        const mFrame = makeLocalFrame(mx, gy, mz, yaw);
        for (const fz of [-0.82, 0.82]) {
          // Lower block: y from wallH + 0.11 to wallH + 0.57 (h = 0.46, cy = wallH + 0.34)
          mFrame.addBox(ch.brick, 0, wallH + 0.34, fz, 0.82, 0.46, 0.36, 0xf6dac0, 1.04, 0.44);
          // Cap block: y from wallH + 0.57 to wallH + 0.71 (h = 0.14, cy = wallH + 0.64)
          mFrame.addBox(ch.brick, 0, wallH + 0.64, fz, 0.62, 0.14, 0.40, 0xffebd6, 1.08, 0.45);
        }
      }
    }

    const dabSteps = Math.max(1, Math.round(runLen / 4.8));
    for (let i = 0; i <= dabSteps; i++) {
      const f = i / dabSteps;
      trailField.dab(sx0 + (sx1 - sx0) * f, sz0 + (sz1 - sz0) * f, 3.0, 1, 0.52);
    }
    solidColliders.addSegment(sx0, sz0, sx1, sz1, 1.28, "rampart");
  }
}

/**
 * Corner / flank brick attalaka bastion watchtower with timber gallery and sala cap.
 */
export function addBastionTower(ctx, x, z, yaw = 0, scale = 1.0) {
  const { ch, terrainField, trailField, solidColliders } = ctx;
  const w = 4.2 * scale;
  const d = 4.2 * scale;
  const h = 6.0 * scale;
  const ground = sampleFootprintGround(terrainField, x, z, w * 0.55, d * 0.55, yaw);
  const sink = Math.max(1.3, ground.floorY - ground.minY + 1.0);
  const frame = makeLocalFrame(x, ground.floorY, z, yaw);

  // Non-overlapping 3-tier masonry shaft
  const lowerTop = h * 0.56;
  const upperTop = h - 0.24;
  const lowerH = lowerTop + sink;
  frame.addBox(ch.brick, 0, lowerTop - lowerH * 0.5, 0, w + 0.36, lowerH, d + 0.36, 0xebd0b4, 0.95, 0.34);
  const upperH = upperTop - lowerTop;
  frame.addBox(ch.brick, 0, lowerTop + upperH * 0.5, 0, w + 0.08, upperH, d + 0.08, 0xf6dcc2, 1.02, 0.36);
  frame.addBox(ch.brick, 0, upperTop + 0.12, 0, w + 0.55, 0.24, d + 0.55, 0xffe8d0, 1.06, 0.42);

  for (const face of ["+z", "-z", "+x", "-x"]) {
    const isZ = face === "+z" || face === "-z";
    const sgn = face === "+z" || face === "+x" ? 1 : -1;
    addLatticeWindow(ch.timber, ch.dark, frame, isZ ? 0 : sgn * (w * 0.5 + 0.08), h * 0.62, isZ ? sgn * (d * 0.5 + 0.08) : 0, 0.72, 0.88, face);
  }

  // Timber watch gallery + vedika rail + sala barrel-vault pavilion
  const gW = w + 0.78;
  const gD = d + 0.78;
  frame.addBox(ch.timber, 0, h + 0.08, 0, gW, 0.20, gD, 0xd4aa82, 0.95, 0.42);
  for (const cx of [-1, 1]) {
    for (const cz of [-1, 1]) {
      addTimberColumn(ch.timber, ch.brick, frame, cx * (gW * 0.42), h + 0.18, cz * (gD * 0.42), 1.95 * scale, 0.11 * scale, true);
    }
  }
  addVedikaSegment(ch.timber, frame, -gW * 0.46, gD * 0.46, gW * 0.46, gD * 0.46, h + 0.18, 0.88, 0xeac498);
  addVedikaSegment(ch.timber, frame, -gW * 0.46, -gD * 0.46, gW * 0.46, -gD * 0.46, h + 0.18, 0.88, 0xeac498);
  addVedikaSegment(ch.timber, frame, -gW * 0.46, -gD * 0.46, -gW * 0.46, gD * 0.46, h + 0.18, 0.88, 0xeac498);
  addVedikaSegment(ch.timber, frame, gW * 0.46, -gD * 0.46, gW * 0.46, gD * 0.46, h + 0.18, 0.88, 0xeac498);

  const tFrame = makeLocalFrame(...frame.toW(0, h + 2.12 * scale, 0), yaw);
  addBarrelVaultRoof(ch.tile, ch.timber, ch.dark, tFrame, gW - 0.25, gD - 0.25, 0, 1.55 * scale, 0.48 * scale, {
    roofHex: 0xffe2c6,
    finials: 1,
    withGavaksa: true,
    segArc: 8,
  });

  trailField.dab(x, z, w * 0.85, 1, 0.58);
  solidColliders.addBox(x, z, w + 0.36, d + 0.36, yaw, "bastion");
}

/**
 * Timber-and-brick causeway bridge crossing an exterior defensive moat (parikha).
 * Leaves the central span completely walkable; water strip itself is mounted via animated waterMat.
 */
export function addMoatCauseway(ctx, x, z, yaw = 0, bridgeLen = 7.4, width = 4.6) {
  const { ch, terrainField, trailField, solidColliders } = ctx;
  const gy = terrainField.getTerrainHeight(x, z);
  const frame = makeLocalFrame(x, gy, z, yaw);
  // Sunken brick abutment piers & thick timber deck
  frame.addBox(ch.brick, 0, -0.35, 0, bridgeLen + 0.6, 1.35, width + 0.4, 0xebd0b4, 0.92, 0.36);
  frame.addBox(ch.timber, 0, 0.34, 0, bridgeLen, 0.18, width, 0xd8b48c, 1.0, 0.42);
  // Side wooden vedika bridge parapets
  addVedikaSegment(ch.timber, frame, -bridgeLen * 0.5, width * 0.47, bridgeLen * 0.5, width * 0.47, 0.42, 0.96, 0xe8c498);
  addVedikaSegment(ch.timber, frame, -bridgeLen * 0.5, -width * 0.47, bridgeLen * 0.5, -width * 0.47, 0.42, 0.96, 0xe8c498);
  // Parapet capsule colliders keep the central 3.8 m deck walkable while blocking falls sideways
  for (const sgn of [-1, 1]) {
    const [r0x, r0z] = frame.toW2(-bridgeLen * 0.5, sgn * width * 0.47);
    const [r1x, r1z] = frame.toW2(bridgeLen * 0.5, sgn * width * 0.47);
    solidColliders.addSegment(r0x, r0z, r1x, r1z, 0.16, "causeway_rail");
  }
  trailField.dab(x, z, Math.max(bridgeLen, width) * 0.62, 0, 0.92);
}

/**
 * Low mud-brick courtyard enclosure wall (kudya) with terracotta coping tiles connecting houses into blocks.
 */
export function addCompoundWall(ctx, x0, z0, x1, z1, h = 1.68, withGateGap = false, isMonastery = false) {
  const { ch, terrainField, trailField, solidColliders } = ctx;
  const dx = x1 - x0;
  const dz = z1 - z0;
  const len = Math.hypot(dx, dz);
  if (len < 0.8) return;

  const buildSeg = (f0, f1) => {
    const sx0 = x0 + dx * f0;
    const sz0 = z0 + dz * f0;
    const sx1 = x0 + dx * f1;
    const sz1 = z0 + dz * f1;
    const segL = Math.hypot(sx1 - sx0, sz1 - sz0);
    if (segL < 0.4) return;

    // 3 non-overlapping continuous lofted tiers (brick base, plaster shaft, terracotta coping)
    addLoftedWallBand(ch.brick, terrainField, sx0, sz0, sx1, sz1, 0.23, 0, 0.52, 0xedd0b4, 0.94, 0.44, 4.8, 1.0);
    addLoftedWallBand(ch.plaster, terrainField, sx0, sz0, sx1, sz1, 0.18, 0.52, h - 0.12, isMonastery ? 0xfff4e0 : 0xf4e0c2, 0.98, 0.36, 4.8, 0.0);
    addLoftedWallBand(ch.tile, terrainField, sx0, sz0, sx1, sz1, 0.28, h - 0.12, h + 0.04, 0xedd0b4, 0.98, 0.45, 4.8, 0.0);

    const dabSteps = Math.max(1, Math.round(segL / 3.2));
    for (let i = 0; i <= dabSteps; i++) {
      const f = i / dabSteps;
      trailField.dab(sx0 + (sx1 - sx0) * f, sz0 + (sz1 - sz0) * f, 1.3, 1, 0.36);
    }
    solidColliders.addSegment(sx0, sz0, sx1, sz1, 0.24, "compound_wall");
  };

  if (withGateGap && len > 4.2) {
    const gapFrac = 2.4 / len;
    buildSeg(0, 0.5 - gapFrac * 0.5);
    buildSeg(0.5 + gapFrac * 0.5, 1.0);
  } else {
    buildSeg(0, 1.0);
  }
}

/**
 * Pillared civic crossroads assembly pavilion (Santhagara / Singhata hall).
 */
export function addCivicSanthagara(ctx, x, z, yaw = 0, scale = 1.0) {
  const { ch, terrainField, trailField, solidColliders } = ctx;
  const w = 9.2 * scale;
  const d = 6.2 * scale;
  const plinthH = 0.62 * scale;
  const colH = 3.15 * scale;
  const ground = sampleFootprintGround(terrainField, x, z, w * 0.5 + 0.6, d * 0.5 + 0.8, yaw);
  const sink = Math.max(0.95, ground.floorY - ground.minY + 0.7);
  const frame = makeLocalFrame(x, ground.floorY, z, yaw);

  addSteppedPlinth(ch.brick, frame, w, d, plinthH, sink, ["+z", "-z"], 2.3 * scale, 0xf2d4b8);
  for (let i = 0; i <= 3; i++) {
    const cx = -w * 0.42 + (i / 3) * (w * 0.84);
    addTimberColumn(ch.timber, ch.brick, frame, cx, plinthH, d * 0.40, colH, 0.14 * scale, true);
    addTimberColumn(ch.timber, ch.brick, frame, cx, plinthH, -d * 0.40, colH, 0.14 * scale, true);
  }
  frame.addBox(ch.timber, 0, plinthH + colH + 0.08 * scale, d * 0.40, w - 0.4 * scale, 0.24 * scale, 0.26 * scale, 0xc8a078, 1.0, 0.4);
  frame.addBox(ch.timber, 0, plinthH + colH + 0.08 * scale, -d * 0.40, w - 0.4 * scale, 0.24 * scale, 0.26 * scale, 0xc8a078, 0.95, 0.4);
  for (const sx of [-1, 1]) {
    frame.addBox(ch.timber, sx * w * 0.42, plinthH + colH + 0.08 * scale, 0, 0.26 * scale, 0.24 * scale, d - 0.4 * scale, 0xc8a078, 0.96, 0.4);
  }
  // Low side vedika balustrades
  addVedikaSegment(ch.timber, frame, -w * 0.42, -d * 0.40, -w * 0.42, d * 0.40, plinthH, 0.86 * scale, 0xe8c498);
  addVedikaSegment(ch.timber, frame, w * 0.42, -d * 0.40, w * 0.42, d * 0.40, plinthH, 0.86 * scale, 0xe8c498);
  // Central low civic bench dais
  frame.addBox(ch.brick, 0, plinthH + 0.16 * scale, 0, 3.0 * scale, 0.32 * scale, 1.5 * scale, 0xf6dac0, 1.0, 0.45);
  frame.addBox(ch.fabric, 0, plinthH + 0.34 * scale, 0, 2.7 * scale, 0.06 * scale, 1.2 * scale, 0xb8683a, 1.04, 0.5);

  addBarrelVaultRoof(ch.tile, ch.timber, ch.dark, frame, w, d, plinthH + colH + 0.20 * scale, 2.25 * scale, 0.65 * scale, {
    roofHex: 0xf4d6ba,
    finials: 3,
    withGavaksa: true,
    segArc: 10,
    ribStep: 2.2 * scale,
  });

  trailField.dab(x, z, Math.max(w, d) * 0.72, 1, 0.62);
  trailField.dab(x, z, Math.max(w, d) * 0.85, 0, 0.60);
  solidColliders.addBox(x, z, w + 0.24, d + 0.24, yaw, "santhagara");
}

/**
 * Artisan workshop: "kiln" (potter's domed brick kiln + drying jars) or "loom" (open weaver shed).
 */
export function addArtisanWorkshop(ctx, x, z, yaw = 0, kind = "kiln") {
  const { ch, terrainField, trailField, solidColliders } = ctx;
  const ground = sampleFootprintGround(terrainField, x, z, 2.8, 2.2, yaw);
  const frame = makeLocalFrame(x, ground.floorY, z, yaw);

  if (kind === "kiln") {
    // Low brick yard pad + domed brick pottery kiln
    frame.addBox(ch.brick, 0, -0.35, 0, 5.4, 0.9, 4.2, 0xebd0b4, 0.92, 0.38);
    frame.addLathe(
      ch.brick,
      -0.8,
      0.08,
      0,
      [[1.55, 0], [1.62, 0.75], [1.35, 1.48], [0.78, 1.98], [0.46, 2.22], [0.54, 2.38]],
      12,
      0xf2d0b4,
      0.98,
      2.4,
      0.9
    );
    frame.addBox(ch.dark, -0.8, 0.52, 1.54, 0.76, 0.86, 0.20, 0x221812, 0.78, 0.5);
    // Rows of drying terracotta ghata jars
    for (let r = 0; r < 2; r++) {
      for (let c = 0; c < 3; c++) {
        addTerracottaJar(ch.brick, frame, 1.15 + c * 0.55, 0.10, -0.65 + r * 0.72, 0.76 + (r + c) * 0.06, 0xf8d2b4);
      }
    }
    solidColliders.addBox(x, z, 5.4, 4.2, yaw, "workshop");
  } else {
    // Open-sided weaver's timber shed with dyed cloth bolts draped across beam
    const w = 5.2;
    const d = 3.2;
    frame.addBox(ch.brick, 0, -0.35, 0, w + 0.3, 0.9, d + 0.3, 0xebd0b4, 0.94, 0.4);
    for (const sx of [-1, 1]) {
      for (const sz of [-1, 1]) {
        addTimberColumn(ch.timber, ch.brick, frame, sx * (w * 0.45), 0.1, sz * (d * 0.42), 2.35, 0.10, false);
      }
    }
    addHippedThatchRoof(ch.thatch, ch.timber, frame, w, d, 2.48, 1.35, 0.55, 0xf6e2bc);
    // Wooden loom frame & draped natural-dye cloth bolts
    frame.addBox(ch.timber, -0.9, 0.95, 0, 1.8, 0.14, 1.2, 0xd8b288, 1.0, 0.45);
    const dyes = [0xc48b3c, 0x9c4836, 0x3b5268];
    for (let i = 0; i < 3; i++) {
      frame.addBox(ch.fabric, 0.8 + i * 0.55, 1.25, -0.35, 0.36, 1.05, 0.14, dyes[i], 1.02, 0.5, 0.18, 0);
    }
    solidColliders.addBox(x, z, 5.2, 3.2, yaw, "workshop");
  }
  trailField.dab(x, z, 3.6, 0, 0.58);
  trailField.dab(x, z, 3.2, 1, 0.42);
}

/**
 * Rectangular bunded Magadhan khetta agricultural crop fields (paddy green & golden barley).
 * Purely flat ground relief + low raised earth bund ridges (walkable!).
 */
export function addBundedFields(ctx, x, z, yaw = 0, cols = 3, rows = 2, cellW = 7.2, cellD = 5.6) {
  const { ch, terrainField, trailField, rand } = ctx;
  const totalW = cols * cellW;
  const totalD = rows * cellD;
  const cx0 = -totalW * 0.5;
  const cz0 = -totalD * 0.5;
  const ca = Math.cos(yaw);
  const sa = Math.sin(yaw);
  const toW2 = (lx, lz) => [x + lx * ca + lz * sa, z - lx * sa + lz * ca];
  const cropTones = [0x465826, 0x52642a, 0x7c682e, 0x5c6e30, 0x867032];

  // Track which cells were placed so shared bunds are drawn cleanly once with zero overlap
  const placed = Array.from({ length: rows }, () => Array(cols).fill(false));
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const lx = cx0 + (c + 0.5) * cellW;
      const lz = cz0 + (r + 0.5) * cellD;
      const [wx, wz] = toW2(lx, lz);
      if (terrainField.getWaterSignedDistance(wx, wz) < 3.0) continue;
      placed[r][c] = true;
      const gy = terrainField.getTerrainHeight(wx, wz);
      const frame = makeLocalFrame(wx, gy, wz, yaw);
      const tone = cropTones[(r * cols + c + Math.floor(rand() * 2)) % cropTones.length];
      frame.addBox(ch.fabric, 0, 0.04, 0, cellW - 0.42, 0.14, cellD - 0.42, tone, 0.94 + rand() * 0.12, 0.4);
      trailField.dab(wx, wz, Math.max(cellW, cellD) * 0.52, 0, 0.32);
    }
  }

  // Horizontal bund ridges (drawn once per edge)
  for (let r = 0; r <= rows; r++) {
    for (let c = 0; c < cols; c++) {
      const adj = (r > 0 && placed[r - 1][c]) || (r < rows && placed[r][c]);
      if (!adj) continue;
      const lx = cx0 + (c + 0.5) * cellW;
      const lz = cz0 + r * cellD;
      const [wx, wz] = toW2(lx, lz);
      const gy = terrainField.getTerrainHeight(wx, wz);
      const frame = makeLocalFrame(wx, gy, wz, yaw);
      frame.addBox(ch.brick, 0, 0.11, 0, cellW, 0.26, 0.38, 0xd8b48e, 0.88, 0.42);
    }
  }

  // Vertical bund segments trimmed strictly between horizontal bunds (zero corner Z-fighting)
  const vLen = Math.max(0.2, cellD - 0.38);
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c <= cols; c++) {
      const adj = (c > 0 && placed[r][c - 1]) || (c < cols && placed[r][c]);
      if (!adj) continue;
      const lx = cx0 + c * cellW;
      const lz = cz0 + (r + 0.5) * cellD;
      const [wx, wz] = toW2(lx, lz);
      const gy = terrainField.getTerrainHeight(wx, wz);
      const frame = makeLocalFrame(wx, gy, wz, yaw);
      frame.addBox(ch.brick, 0, 0.10, 0, 0.38, 0.24, vLen, 0xd8b48e, 0.84, 0.42);
    }
  }
}
