/**
 * Early Buddhist monastic & sacred precinct builders grounded in Vinaya Cullavagga VI
 * (Senasanakkhandhaka) and Sanci / Bharhut wooden carpentry prototypes:
 *   - addMonasticKuti        (3.8 x 3.2 m individual meditation cell)
 *   - addUpatthanasalaHall   (11.5 x 7.6 m pillared Dhamma / assembly hall with double sala vault)
 *   - addCankamaWalkway      (11.0 x 2.8 m covered walking-meditation cloister)
 *   - addToranaGate          (freestanding carved wooden torana ceremonial gateway)
 *   - addVedikaEnclosure     (octagonal/square wooden vedika sacred-tree railing)
 */
import {
  makeLocalFrame,
  sampleFootprintGround,
  addSteppedPlinth,
  addTimberColumn,
  addVedikaSegment,
  addRecessedDoorway,
  addLatticeWindow,
  addBarrelVaultRoof,
  addHippedThatchRoof,
  addTerracottaJar,
} from "./arch_primitives.js";

export function addMonasticKuti(ctx, x, z, yaw = 0, variant = 0) {
  const { ch, terrainField, trailField, solidColliders } = ctx;
  const w = 3.9;
  const d = 3.4;
  const verandaD = 1.15;
  const plinthH = 0.44;
  const wallH = 2.55;
  const ground = sampleFootprintGround(terrainField, x, z, w * 0.5 + 0.5, d * 0.5 + verandaD * 0.5 + 0.4, yaw);
  const sink = Math.max(0.85, ground.floorY - ground.minY + 0.65);
  const frame = makeLocalFrame(x, ground.floorY, z, yaw);

  // Grounded brick-and-earth plinth extending forward under the veranda
  addSteppedPlinth(ch.brick, frame, w, d + verandaD, plinthH, sink, ["+z"], 1.55, variant % 2 === 0 ? 0xf6dac0 : 0xedd0b4);

  // Main limewashed clay-plaster enclosure shifted back behind the veranda
  const boxZ = -verandaD * 0.5;
  const wallHex = variant % 2 === 0 ? 0xfff6e8 : 0xf8e8cc;
  frame.addBox(ch.plaster, 0, plinthH + wallH * 0.5, boxZ, w - 0.16, wallH, d - 0.16, wallHex, 1.0, 0.34);
  // Traditional geru red-ochre lower wall dado band (3 cm proud of plaster to avoid Z-fighting)
  frame.addBox(ch.brick, 0, plinthH + 0.26, boxZ, w - 0.10, 0.52, d - 0.10, 0xead0b6, 0.96, 0.45);

  // Dark teak corner & mid-wall framing posts
  for (const sx of [-1, 1]) {
    for (const sz of [-1, 1]) {
      frame.addBox(ch.timber, sx * (w * 0.5 - 0.08), plinthH + wallH * 0.5, boxZ + sz * (d * 0.5 - 0.08), 0.18, wallH + 0.04, 0.18, 0xd4aa82, 0.96, 0.5);
    }
    // Veranda front supporting posts
    addTimberColumn(ch.timber, ch.brick, frame, sx * (w * 0.5 - 0.24), plinthH, (d + verandaD) * 0.5 - 0.24, wallH, 0.11, true, 0xd8b28a);
  }
  // Eave tie beam connecting front veranda posts to main wall
  frame.addBox(ch.timber, 0, plinthH + wallH - 0.08, (d + verandaD) * 0.5 - 0.24, w - 0.18, 0.18, 0.18, 0xd0a67c, 1.0, 0.45);
  for (const sx of [-1, 1]) {
    frame.addBox(ch.timber, sx * (w * 0.5 - 0.14), plinthH + wallH - 0.08, 0, 0.16, 0.16, d + verandaD - 0.32, 0xd0a67c, 0.96, 0.45);
  }

  // Low front wooden veranda rail flanking entrance step opening
  const zRail = (d + verandaD) * 0.5 - 0.24;
  addVedikaSegment(ch.timber, frame, -w * 0.5 + 0.28, zRail, -0.82, zRail, plinthH, 0.72, 0xe8c296);
  addVedikaSegment(ch.timber, frame, 0.82, zRail, w * 0.5 - 0.28, zRail, plinthH, 0.72, 0xe8c296);

  // Recessed front doorway + side jala lattice windows
  addRecessedDoorway(ch.timber, ch.dark, ch.brick, frame, 0, plinthH, boxZ + (d - 0.16) * 0.5, 1.18, 2.08, 1);
  addLatticeWindow(ch.timber, ch.dark, frame, w * 0.5 - 0.08, plinthH + 1.48, boxZ, 0.86, 0.76, "+x");
  addLatticeWindow(ch.timber, ch.dark, frame, -w * 0.5 + 0.08, plinthH + 1.48, boxZ, 0.86, 0.76, "-x");

  // Thick overhanging hipped reed-thatch roof
  addHippedThatchRoof(ch.thatch, ch.timber, frame, w, d + verandaD, plinthH + wallH, 1.95, 0.78, variant % 2 === 0 ? 0xf8e6c2 : 0xebd8b0);

  // Subtle clay water jar on the veranda corner
  addTerracottaJar(ch.brick, frame, w * 0.5 - 0.55, plinthH, (d + verandaD) * 0.5 - 0.62, 0.92, 0xf6d0b2);

  trailField.dab(x, z, 3.6, 1, 0.58);
  trailField.dab(x, z, 4.2, 0, 0.45);
  solidColliders.addBox(x, z, w + 0.24, d + verandaD + 0.24, yaw, "kuti");
}

export function addUpatthanasalaHall(ctx, x, z, yaw = 0, scale = 1.0) {
  const { ch, terrainField, trailField, solidColliders } = ctx;
  const w = 11.4 * scale;
  const d = 7.4 * scale;
  const plinthH = 0.78 * scale;
  const colH = 3.55 * scale;
  const ground = sampleFootprintGround(terrainField, x, z, w * 0.5 + 0.8, d * 0.5 + 1.2, yaw);
  const sink = Math.max(1.0, ground.floorY - ground.minY + 0.75);
  const frame = makeLocalFrame(x, ground.floorY, z, yaw);

  // Stepped brick jagati plinth with wide front & side sopana stairs
  addSteppedPlinth(ch.brick, frame, w, d, plinthH, sink, ["+z"], 2.85 * scale, 0xf2d4b8);

  // Warm clay-plaster inner back sanctum wall leaving airy pillared front & sides
  const innerZ = -d * 0.28;
  frame.addBox(ch.plaster, 0, plinthH + colH * 0.5, innerZ, w - 2.6 * scale, colH, 0.42 * scale, 0xfff6e8, 1.0, 0.30);
  // Subtle recessed niche behind raised teaching seat (dhammasana)
  frame.addBox(ch.dark, 0, plinthH + 1.65 * scale, innerZ + 0.22 * scale, 1.85 * scale, 2.25 * scale, 0.14 * scale, 0x2a1f18, 0.75, 0.5);
  frame.addBox(ch.timber, 0, plinthH + 2.82 * scale, innerZ + 0.26 * scale, 2.25 * scale, 0.22 * scale, 0.26 * scale, 0xd8b288, 1.02, 0.45);
  // Raised wooden & brick Dhamma teaching dais inside hall
  frame.addBox(ch.brick, 0, plinthH + 0.22 * scale, innerZ + 1.05 * scale, 2.4 * scale, 0.44 * scale, 1.45 * scale, 0xf4d6b8, 1.0, 0.42);
  frame.addBox(ch.fabric, 0, plinthH + 0.46 * scale, innerZ + 1.05 * scale, 2.05 * scale, 0.08 * scale, 1.15 * scale, 0xc97b36, 1.05, 0.5);

  // Perimeter colonnade of teak columns with bracket capitals
  const colsX = 4;
  for (let i = 0; i <= colsX; i++) {
    const cx = -w * 0.44 + (i / colsX) * (w * 0.88);
    addTimberColumn(ch.timber, ch.brick, frame, cx, plinthH, d * 0.42, colH, 0.16 * scale, true);
    addTimberColumn(ch.timber, ch.brick, frame, cx, plinthH, -d * 0.42, colH, 0.16 * scale, true);
  }
  for (const sx of [-1, 1]) {
    addTimberColumn(ch.timber, ch.brick, frame, sx * w * 0.44, plinthH, 0, colH, 0.16 * scale, true);
  }

  // Heavy perimeter architrave beams
  frame.addBox(ch.timber, 0, plinthH + colH + 0.10 * scale, d * 0.42, w - 0.5 * scale, 0.28 * scale, 0.30 * scale, 0xc8a078, 1.0, 0.38);
  frame.addBox(ch.timber, 0, plinthH + colH + 0.10 * scale, -d * 0.42, w - 0.5 * scale, 0.28 * scale, 0.30 * scale, 0xc8a078, 0.94, 0.38);
  for (const sx of [-1, 1]) {
    frame.addBox(ch.timber, sx * w * 0.44, plinthH + colH + 0.10 * scale, 0, 0.30 * scale, 0.28 * scale, d - 0.5 * scale, 0xc8a078, 0.96, 0.38);
  }

  // Perimeter wooden vedika balustrade (leaving front central staircase wide open)
  addVedikaSegment(ch.timber, frame, -w * 0.44, d * 0.42, -1.65 * scale, d * 0.42, plinthH, 0.98 * scale, 0xe8c498);
  addVedikaSegment(ch.timber, frame, 1.65 * scale, d * 0.42, w * 0.44, d * 0.42, plinthH, 0.98 * scale, 0xe8c498);
  addVedikaSegment(ch.timber, frame, -w * 0.44, -d * 0.42, -w * 0.44, d * 0.42, plinthH, 0.98 * scale, 0xe0ba90);
  addVedikaSegment(ch.timber, frame, w * 0.44, -d * 0.42, w * 0.44, d * 0.42, plinthH, 0.98 * scale, 0xe0ba90);
  addVedikaSegment(ch.timber, frame, -w * 0.44, -d * 0.42, w * 0.44, -d * 0.42, plinthH, 0.98 * scale, 0xd8b288);

  // Lower flared overhanging eave skirt around colonnade
  const eaveTop = plinthH + colH + 0.22 * scale;
  frame.addBox(ch.tile, 0, eaveTop + 0.20 * scale, 0, w + 1.35 * scale, 0.28 * scale, d + 1.35 * scale, 0xf0d2b6, 0.96, 0.36);

  // Clerestory timber gallery band supporting the grand upper sala vault
  const clH = 1.25 * scale;
  const clW = w * 0.80;
  const clD = d * 0.66;
  frame.addBox(ch.plaster, 0, eaveTop + 0.34 * scale + clH * 0.5, 0, clW, clH, clD, 0xfff4e2, 0.98, 0.32);
  // Decorative miniature jala clerestory windows along front & back
  for (const fx of [-2.4, 0, 2.4]) {
    addLatticeWindow(ch.timber, ch.dark, frame, fx * scale, eaveTop + 0.34 * scale + clH * 0.52, clD * 0.5, 0.95 * scale, 0.64 * scale, "+z");
    addLatticeWindow(ch.timber, ch.dark, frame, fx * scale, eaveTop + 0.34 * scale + clH * 0.52, -clD * 0.5, 0.95 * scale, 0.64 * scale, "-z");
  }

  // Grand barrel-vaulted sala / kutagara roof with horseshoe gavaksa gables & kalasa finials
  addBarrelVaultRoof(
    ch.tile,
    ch.timber,
    ch.dark,
    frame,
    clW,
    clD,
    eaveTop + 0.34 * scale + clH,
    2.65 * scale,
    0.72 * scale,
    { roofHex: 0xffe4c8, finials: 3, withGavaksa: true, segArc: 12, ribStep: 2.2 * scale }
  );

  // Flanking bronze/terracotta lamp pillars by front stair cheeks
  for (const sx of [-1, 1]) {
    const lx = sx * 2.15 * scale;
    const lz = d * 0.5 + 0.85 * scale;
    frame.addBox(ch.brick, lx, plinthH * 0.5, lz, 0.44 * scale, plinthH + 0.42 * scale, 0.44 * scale, 0xf6dac0, 1.0, 0.5);
    addTerracottaJar(ch.brick, frame, lx, plinthH + 0.21 * scale, lz, 0.65 * scale, 0xffd6b2);
  }

  trailField.dab(x, z, Math.max(w, d) * 0.72, 1, 0.66);
  trailField.dab(x, z, Math.max(w, d) * 0.82, 0, 0.52);
  solidColliders.addBox(x, z, w + 0.24, d + 0.24, yaw, "upatthanasala");
}

export function addCankamaWalkway(ctx, x, z, yaw = 0, length = 10.6) {
  const { ch, terrainField, trailField, solidColliders } = ctx;
  const w = length;
  const d = 2.65;
  const postH = 2.45;
  const ground = sampleFootprintGround(terrainField, x, z, w * 0.5 + 0.4, d * 0.5 + 0.4, yaw);
  const sink = Math.max(0.7, ground.floorY - ground.minY + 0.5);
  const frame = makeLocalFrame(x, ground.floorY, z, yaw);

  // Low brick-curbed swept-earth track (walkable end-to-end)
  frame.addBox(ch.brick, 0, 0.08 - sink * 0.5, d * 0.5 - 0.14, w, 0.18 + sink, 0.24, 0xf2d4b8, 0.96, 0.45);
  frame.addBox(ch.brick, 0, 0.08 - sink * 0.5, -d * 0.5 + 0.14, w, 0.18 + sink, 0.24, 0xf2d4b8, 0.92, 0.45);
  frame.addBox(ch.plaster, 0, 0.02 - sink * 0.5, 0, w - 0.1, 0.08 + sink, d - 0.42, 0xffeed2, 0.98, 0.35);

  const pairs = Math.max(3, Math.round(w / 2.6));
  for (let i = 0; i <= pairs; i++) {
    const px = -w * 0.46 + (i / pairs) * (w * 0.92);
    for (const sz of [-1, 1]) {
      addTimberColumn(ch.timber, ch.brick, frame, px, 0.12, sz * (d * 0.5 - 0.14), postH, 0.095, true, 0xd8b28a);
    }
  }
  for (const sz of [-1, 1]) {
    frame.addBox(ch.timber, 0, 0.12 + postH, sz * (d * 0.5 - 0.14), w, 0.14, 0.14, 0xc8a078, 0.98, 0.45);
  }
  addHippedThatchRoof(ch.thatch, ch.timber, frame, w, d, 0.12 + postH + 0.06, 1.15, 0.55, 0xf6e2bc);

  trailField.dab(x, z, w * 0.58, 0, 0.65);
  trailField.dab(x, z, d * 0.95, 1, 0.48);
  // Block every perimeter column so the entire central walking cloister stays open end-to-end
  for (let i = 0; i <= pairs; i++) {
    const px = -w * 0.46 + (i / pairs) * (w * 0.92);
    for (const sz of [-1, 1]) {
      const [wx, wz] = frame.toW2(px, sz * (d * 0.5 - 0.14));
      solidColliders.addCircle(wx, wz, 0.16, "cankama_post");
    }
  }
}

/**
 * Freestanding carved wooden Torana ceremonial gateway spanning a walkable road along local Z.
 */
export function addToranaGate(ctx, x, z, yaw = 0, scale = 1.0, wingLen = 2.6) {
  const { ch, terrainField, trailField, solidColliders } = ctx;
  const span = 3.6 * scale;
  const pillarH = 5.3 * scale;
  const ground = sampleFootprintGround(terrainField, x, z, span * 0.5 + wingLen + 0.4, 1.0, yaw);
  const sink = Math.max(0.85, ground.floorY - ground.minY + 0.65);
  const frame = makeLocalFrame(x, ground.floorY, z, yaw);

  for (const sx of [-1, 1]) {
    const px = sx * span * 0.5;
    // Stepped brick pedestal base
    frame.addBox(ch.brick, px, 0.25 - sink * 0.5, 0, 0.88 * scale, 0.5 + sink, 0.88 * scale, 0xf2d4b8, 0.98, 0.48);
    // Stout square carved teak pillar
    frame.addBox(ch.timber, px, 0.5 + (pillarH - 0.5) * 0.5, 0, 0.42 * scale, pillarH - 0.5, 0.42 * scale, 0xd8b088, 1.0, 0.42);
    // Collar molding rings
    frame.addBox(ch.timber, px, pillarH * 0.62, 0, 0.54 * scale, 0.14 * scale, 0.54 * scale, 0xe8c49a, 1.05, 0.5);
    frame.addBox(ch.timber, px, pillarH + 0.08 * scale, 0, 0.58 * scale, 0.16 * scale, 0.58 * scale, 0xefd0a6, 1.08, 0.5);

    // Pillar collider (leaves central 3.6 m road completely walkable!)
    const [wx, wz] = frame.toW2(px, 0);
    solidColliders.addCircle(wx, wz, 0.46 * scale, "torana_pillar");

    // Flanking wooden vedika wing rails
    if (wingLen > 0.5) {
      const xStart = sx * (span * 0.5 + 0.26 * scale);
      const xEnd = sx * (span * 0.5 + wingLen);
      const [wx0, wz0] = frame.toW2(xStart, 0);
      const [wx1, wz1] = frame.toW2(xEnd, 0);
      const yStart = terrainField.getTerrainHeight(wx0, wz0) - ground.floorY;
      const yEnd = terrainField.getTerrainHeight(wx1, wz1) - ground.floorY;
      addVedikaSegment(ch.timber, frame, xStart, 0, xEnd, 0, yStart, 1.28 * scale, 0xe8c298, yEnd, ch.brick, 0.5);
      solidColliders.addSegment(wx0, wz0, wx1, wz1, 0.16, "torana_wing");
    }
  }

  // Two gently arched Sanchi-style horizontal cross-lintels with spiral volute ends
  const archYs = [pillarH * 0.72, pillarH * 0.90];
  for (let i = 0; i < archYs.length; i++) {
    const ay = archYs[i];
    const barW = span + 2.15 * scale - i * 0.25 * scale;
    frame.addBox(ch.timber, 0, ay, 0, barW, 0.28 * scale, 0.28 * scale, 0xe0ba90, 1.02 + i * 0.04, 0.42);
    // Subtle central upward arch swell
    frame.addBox(ch.timber, 0, ay + 0.09 * scale, 0, span * 0.62, 0.14 * scale, 0.30 * scale, 0xefd0a6, 1.08, 0.48);
    // Projecting scrolled volute end-caps
    for (const sx of [-1, 1]) {
      frame.addBox(ch.timber, sx * (barW * 0.5 + 0.14 * scale), ay - 0.03 * scale, 0, 0.30 * scale, 0.38 * scale, 0.32 * scale, 0xf6d8b0, 1.06, 0.5);
    }
  }
  // Vertical struts linking the two architraves
  for (const fx of [-0.95, 0, 0.95]) {
    frame.addBox(ch.timber, fx * scale, (archYs[0] + archYs[1]) * 0.5, 0, 0.18 * scale, archYs[1] - archYs[0], 0.22 * scale, 0xd0a67c, 0.96, 0.5);
  }
  // Crown finial centerpiece
  frame.addLathe(
    ch.brick,
    0,
    archYs[1] + 0.14 * scale,
    0,
    [[0.18 * scale, 0], [0.22 * scale, 0.14 * scale], [0.12 * scale, 0.28 * scale], [0.20 * scale, 0.44 * scale], [0.05 * scale, 0.62 * scale]],
    8,
    0xffe0bc,
    1.08
  );

  trailField.dab(x, z, 3.8 * scale, 0, 0.68);
  trailField.dab(x, z, 2.8 * scale, 1, 0.32);
}

/**
 * Octagonal wooden vedika railing enclosing a sacred tree (Bodhi, Birth Sala) with one open walkable gap.
 * Continuously samples ground elevation at every vertex so adjacent corners meet seamlessly on slopes.
 */
export function addVedikaEnclosure(ctx, x, z, radius = 5.6, gapYaw = Math.PI * 0.25) {
  const { ch, terrainField, trailField, solidColliders } = ctx;
  const sides = 8;
  const gy = terrainField.getTerrainHeight(x, z);
  const frame = makeLocalFrame(x, gy, z, 0);

  for (let i = 0; i < sides; i++) {
    const a0 = (i / sides) * Math.PI * 2;
    const a1 = ((i + 1) / sides) * Math.PI * 2;
    const midA = (a0 + a1) * 0.5;
    const diff = Math.abs(Math.atan2(Math.sin(midA - gapYaw), Math.cos(midA - gapYaw)));
    if (diff < 0.42) continue; // open entrance facing pilgrim approach

    const x0 = Math.cos(a0) * radius;
    const z0 = Math.sin(a0) * radius;
    const x1 = Math.cos(a1) * radius;
    const z1 = Math.sin(a1) * radius;
    const y0 = terrainField.getTerrainHeight(x + x0, z + z0) - gy + 0.04;
    const y1 = terrainField.getTerrainHeight(x + x1, z + z1) - gy + 0.04;
    addVedikaSegment(ch.timber, frame, x0, z0, x1, z1, y0, 1.24, 0xead0ae, y1, ch.brick, 0.55);
    solidColliders.addSegment(x + x0, z + z0, x + x1, z + z1, 0.18, "vedika");
  }
  trailField.dab(x, z, radius + 1.4, 0, 0.52);
  trailField.dab(x, z, radius + 0.6, 1, 0.35);
}
