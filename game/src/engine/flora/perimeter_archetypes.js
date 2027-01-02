/**
 * Builds 6 branched perimeter tree archetypes for BOTH near (100-148 m) and far (148-335 m)
 * rings using real forked trunks + species-accurate alpha-cutout painted leaf-sprig cards
 * with smooth spherical canopy normals and billowing crown layering.
 *
 * Triangle budget (vs. previous ~2,400 tris/tree hero-leaf near & ~250-tri blob far):
 *   - Near perimeter archetype: ~140-185 tris/tree (lacy real-leaf silhouette + leafy shadow)
 *   - Far perimeter archetype:   ~65-95 tris/tree  (forked trunk + crossed leaf-sprig cards)
 */
import * as THREE from "three";
import { MeshChunk } from "../mesh_chunk.js";
import { TAU } from "../math_utils.js";
import { createFoliageCardTextures, addBillowingCardCluster } from "./foliage_cards.js";

export { createFoliageCardTextures };

function makeRng(seed) {
  let s = seed | 0;
  return () => {
    s = (Math.imul(s, 1664525) + 1013904223) | 0;
    return (s >>> 0) / 4294967296;
  };
}

function pickR(arr, r) {
  return arr[Math.floor(r() * arr.length)];
}

/**
 * Replaces flat crossed-card normals with smooth outward-pointing spherical canopy normals
 * so intersecting leaf-sprig cards shade cohesively like a sunlit 3D tree crown.
 */
function applySphericalCrownNormals(geo, centerY, yBias = 0.42) {
  const pos = geo.attributes.position;
  const norm = new Float32Array(pos.count * 3);
  const v = new THREE.Vector3();
  for (let i = 0; i < pos.count; i++) {
    v.set(pos.getX(i), (pos.getY(i) - centerY) + yBias, pos.getZ(i));
    if (v.lengthSq() < 1e-5) v.set(0, 1, 0);
    else v.normalize();
    norm[i * 3] = v.x;
    norm[i * 3 + 1] = v.y;
    norm[i * 3 + 2] = v.z;
  }
  geo.setAttribute("normal", new THREE.BufferAttribute(norm, 3));
  return geo;
}

function addLocalButtresses(ch, count, rBase, len, ph) {
  for (let k = 0; k < count; k++) {
    const a = (TAU * k) / count + ph;
    const ca = Math.cos(a);
    const sa = Math.sin(a);
    ch.stalk(
      [
        [ca * rBase * 0.35, rBase * 1.1, sa * rBase * 0.35],
        [ca * rBase * 1.02, rBase * 0.32, sa * rBase * 1.02],
        [ca * len, -0.22, sa * len],
      ],
      [rBase * 0.32, rBase * 0.20, rBase * 0.06],
      0xead4ba,
      5,
      0,
      1.4,
      0.38
    );
  }
}

function buildBroadleafArchetype({
  seed,
  trunkPts,
  trunkRadii,
  trunkHex,
  buttressCount,
  limbCount,
  limbStartY,
  limbDist,
  limbY,
  limbR,
  cardsPerLimb,
  cardSize,
  topCards,
  topY,
  palette,
  propRoots = 0,
  flatRatio = 1.0,
  trunkSegs = 8,
  crownCenterY = 8.0,
  cardKind = "broadleaf",
}) {
  const r = makeRng(seed);
  const tr = new MeshChunk("bark");
  const cr = new MeshChunk("flora");
  const crownCenter = [0, crownCenterY, 0, 0.45];

  tr.flutedTrunk(trunkPts, trunkRadii, trunkHex, trunkSegs, 0.075, 6, seed * 0.1, 2.8, 0.42);
  if (buttressCount > 0) {
    addLocalButtresses(tr, buttressCount, trunkRadii[0] * 0.85, trunkRadii[0] * 1.85, seed * 0.05);
  }

  for (let b = 0; b < limbCount; b++) {
    const a = (b / limbCount) * TAU + (r() - 0.5) * 0.42;
    const dist = limbDist * (0.85 + r() * 0.32);
    const bx = Math.cos(a) * dist;
    const bz = Math.sin(a) * dist;
    const by = limbY + (r() - 0.35) * 1.1;
    tr.stalk(
      [[0, limbStartY + (b % 2) * 0.42, 0], [bx * 0.55, (limbStartY + by) * 0.52, bz * 0.55], [bx, by, bz]],
      [limbR, limbR * 0.65, limbR * 0.30],
      trunkHex,
      5,
      0,
      1.5,
      0.4
    );
    if (b < propRoots) {
      const px = bx * 0.72;
      const pz = bz * 0.72;
      tr.stalk(
        [[px, by - 0.3, pz], [px + (r() - 0.5) * 0.28, by * 0.48, pz + (r() - 0.5) * 0.28], [px, -0.25, pz]],
        [0.09, 0.065, 0.12],
        trunkHex,
        4,
        0,
        1.2,
        0.4
      );
    }
    addBillowingCardCluster(cr, bx, by + 0.50 * flatRatio, bz, cardSize, cardsPerLimb, palette, r, {
      flatRatio,
      crownCenter,
      bend: 0.26,
    });
  }

  if (topCards > 0) {
    addBillowingCardCluster(cr, 0, topY, 0, cardSize * 1.12, topCards, palette, r, {
      flatRatio,
      crownCenter,
      bend: 0.28,
    });
  }

  return {
    trunkGeo: tr.buildGeometry(),
    crownGeo: applySphericalCrownNormals(cr.buildGeometry(), crownCenterY),
    cardKind,
  };
}

function buildPalmyraArchetype(seed, fanCount, trunkSegs) {
  const r = makeRng(seed);
  const tr = new MeshChunk("bark");
  const cr = new MeshChunk("flora");
  const palmPalette = [0xd8ecc0, 0xe8f4cc, 0xc8e0b2, 0xf0f8d8];

  tr.stalk(
    [[0, -0.45, 0], [0.18, 4.2, 0.08], [0.06, 8.2, -0.05], [0.04, 11.4, 0]],
    [0.52, 0.32, 0.24, 0.18],
    0xcfb89c,
    trunkSegs,
    0,
    1.6,
    0.45
  );
  for (let i = 0; i < fanCount; i++) {
    const a = (i / fanCount) * TAU + (r() - 0.5) * 0.18;
    const tierPitch = i % 2 === 0 ? 0.62 : 1.08;
    const ox = 0.04 + Math.cos(a) * 1.45;
    const oz = Math.sin(a) * 1.45;
    const oy = 11.45 + (i % 2 === 0 ? 0.65 : -0.15);
    cr.addFoliageCard(ox, oy, oz, 3.0, 3.2, a + Math.PI * 0.5, tierPitch, (r() - 0.5) * 0.2, pickR(palmPalette, r), 0.90 + (i % 2) * 0.14, 0.22);
  }
  return {
    trunkGeo: tr.buildGeometry(),
    crownGeo: applySphericalCrownNormals(cr.buildGeometry(), 11.2, 0.5),
    cardKind: "palmyra",
  };
}

/**
 * Near perimeter ring (100-148 m, shadow-casting on Medium/High):
 * branched fluted trunks + species-matched alpha-cutout painted leaf-sprig cards (~140-185 tris/tree).
 */
export function buildDistantArchetypeGeometries() {
  const salaTint = [0x86b466, 0x9ac476, 0xacd484, 0xbce094];
  const banyanTint = [0x76a25c, 0x88b46a, 0x9cc478, 0xaed286];
  const pipalTint = [0x88b866, 0x9cc876, 0xb4da86, 0xc8e498];
  const acTint = [0x9ab268, 0xaec476, 0xc0d484];
  const palasaTint = [0xf6f2ec, 0xffece0, 0xffe4d2];

  return {
    sala: buildBroadleafArchetype({
      seed: 1041,
      trunkPts: [[0, -0.45, 0], [0.06, 2.4, 0.04], [-0.04, 5.8, -0.05], [0.08, 8.6, 0.02]],
      trunkRadii: [0.84, 0.45, 0.34, 0.20],
      trunkHex: 0xf0deca,
      buttressCount: 5,
      limbCount: 5,
      limbStartY: 6.2,
      limbDist: 2.35,
      limbY: 9.2,
      limbR: 0.22,
      cardsPerLimb: 3,
      cardSize: 3.5,
      topCards: 4,
      topY: 11.0,
      palette: salaTint,
      crownCenterY: 9.2,
      cardKind: "sala",
    }),
    banyan: buildBroadleafArchetype({
      seed: 2083,
      trunkPts: [[0, -0.45, 0], [0.05, 1.8, -0.05], [-0.04, 3.8, 0.04], [0, 5.6, 0]],
      trunkRadii: [1.10, 0.58, 0.46, 0.32],
      trunkHex: 0xeedcc4,
      buttressCount: 5,
      limbCount: 5,
      limbStartY: 4.3,
      limbDist: 3.1,
      limbY: 6.8,
      limbR: 0.28,
      cardsPerLimb: 3,
      cardSize: 4.1,
      topCards: 4,
      topY: 8.5,
      palette: banyanTint,
      propRoots: 3,
      flatRatio: 0.86,
      crownCenterY: 6.9,
      cardKind: "broadleaf",
    }),
    palmyra: buildPalmyraArchetype(3119, 10, 7),
    pipal: buildBroadleafArchetype({
      seed: 4211,
      trunkPts: [[0, -0.45, 0], [-0.05, 2.2, 0.04], [0.05, 4.8, -0.04], [0, 6.8, 0]],
      trunkRadii: [0.92, 0.52, 0.38, 0.24],
      trunkHex: 0xdad0c2,
      buttressCount: 4,
      limbCount: 5,
      limbStartY: 5.0,
      limbDist: 2.8,
      limbY: 8.2,
      limbR: 0.24,
      cardsPerLimb: 3,
      cardSize: 3.9,
      topCards: 4,
      topY: 10.2,
      palette: pipalTint,
      crownCenterY: 8.4,
      cardKind: "pipal",
    }),
    acacia: buildBroadleafArchetype({
      seed: 5309,
      trunkPts: [[0, -0.45, 0], [0.14, 2.2, 0.06], [0.22, 4.6, 0.04]],
      trunkRadii: [0.58, 0.34, 0.20],
      trunkHex: 0x9f8b76,
      buttressCount: 3,
      limbCount: 5,
      limbStartY: 4.0,
      limbDist: 3.4,
      limbY: 5.7,
      limbR: 0.16,
      cardsPerLimb: 3,
      cardSize: 3.6,
      topCards: 3,
      topY: 6.3,
      palette: acTint,
      flatRatio: 0.54,
      crownCenterY: 5.6,
      cardKind: "pinnate",
    }),
    palasa: buildBroadleafArchetype({
      seed: 6421,
      trunkPts: [[0, -0.45, 0], [-0.20, 1.9, 0.14], [0.14, 4.2, -0.08], [0.22, 5.8, 0.05]],
      trunkRadii: [0.66, 0.42, 0.30, 0.19],
      trunkHex: 0x9a8878,
      buttressCount: 4,
      limbCount: 4,
      limbStartY: 4.6,
      limbDist: 2.2,
      limbY: 6.8,
      limbR: 0.18,
      cardsPerLimb: 3,
      cardSize: 3.3,
      topCards: 3,
      topY: 7.9,
      palette: palasaTint,
      crownCenterY: 6.9,
      cardKind: "palasa",
    }),
  };
}

/**
 * Far horizon ring (148-335 m, AND near ring on Low quality):
 * lightweight forked trunks + crossed alpha-cutout leaf-sprig cards (~65-95 tris/tree).
 */
export function buildFarPerimeterArchetypeGeometries() {
  const salaTint = [0x86b466, 0x9ac476, 0xacd484];
  const banyanTint = [0x76a25c, 0x88b46a, 0x9cc478];
  const pipalTint = [0x88b866, 0xa0c87a, 0xb4d888];
  const acTint = [0x9ab268, 0xb2c67a];
  const palasaTint = [0xf6f2ec, 0xffece0];

  return {
    sala: buildBroadleafArchetype({
      seed: 1041,
      trunkPts: [[0, -0.45, 0], [0.04, 4.2, 0.02], [0.02, 8.6, 0]],
      trunkRadii: [0.78, 0.40, 0.22],
      trunkHex: 0xebd6bc,
      buttressCount: 0,
      limbCount: 3,
      limbStartY: 6.2,
      limbDist: 2.1,
      limbY: 9.0,
      limbR: 0.20,
      cardsPerLimb: 2,
      cardSize: 4.2,
      topCards: 3,
      topY: 10.9,
      palette: salaTint,
      trunkSegs: 6,
      crownCenterY: 9.2,
      cardKind: "sala",
    }),
    banyan: buildBroadleafArchetype({
      seed: 2083,
      trunkPts: [[0, -0.45, 0], [0, 3.0, 0], [0, 5.5, 0]],
      trunkRadii: [1.02, 0.54, 0.34],
      trunkHex: 0xead4ba,
      buttressCount: 0,
      limbCount: 3,
      limbStartY: 4.2,
      limbDist: 2.8,
      limbY: 6.6,
      limbR: 0.26,
      cardsPerLimb: 2,
      cardSize: 4.9,
      topCards: 3,
      topY: 8.1,
      palette: banyanTint,
      flatRatio: 0.85,
      trunkSegs: 6,
      crownCenterY: 6.8,
      cardKind: "broadleaf",
    }),
    palmyra: buildPalmyraArchetype(3119, 7, 5),
    pipal: buildBroadleafArchetype({
      seed: 4211,
      trunkPts: [[0, -0.45, 0], [0, 3.4, 0], [0, 6.6, 0]],
      trunkRadii: [0.86, 0.46, 0.26],
      trunkHex: 0xdad0c2,
      buttressCount: 0,
      limbCount: 3,
      limbStartY: 4.8,
      limbDist: 2.5,
      limbY: 8.0,
      limbR: 0.22,
      cardsPerLimb: 2,
      cardSize: 4.5,
      topCards: 3,
      topY: 9.8,
      palette: pipalTint,
      trunkSegs: 6,
      crownCenterY: 8.2,
      cardKind: "pipal",
    }),
    acacia: buildBroadleafArchetype({
      seed: 5309,
      trunkPts: [[0, -0.45, 0], [0.16, 4.5, 0.04]],
      trunkRadii: [0.54, 0.24],
      trunkHex: 0x9f8b76,
      buttressCount: 0,
      limbCount: 3,
      limbStartY: 3.9,
      limbDist: 3.1,
      limbY: 5.6,
      limbR: 0.15,
      cardsPerLimb: 2,
      cardSize: 4.3,
      topCards: 2,
      topY: 6.1,
      palette: acTint,
      flatRatio: 0.54,
      trunkSegs: 5,
      crownCenterY: 5.5,
      cardKind: "pinnate",
    }),
    palasa: buildBroadleafArchetype({
      seed: 6421,
      trunkPts: [[0, -0.45, 0], [0.14, 3.1, -0.05], [0.20, 5.7, 0.04]],
      trunkRadii: [0.62, 0.34, 0.20],
      trunkHex: 0x9a8878,
      buttressCount: 0,
      limbCount: 3,
      limbStartY: 4.6,
      limbDist: 2.1,
      limbY: 6.8,
      limbR: 0.17,
      cardsPerLimb: 2,
      cardSize: 3.9,
      topCards: 2,
      topY: 7.8,
      palette: palasaTint,
      trunkSegs: 5,
      crownCenterY: 6.8,
      cardKind: "palasa",
    }),
  };
}
