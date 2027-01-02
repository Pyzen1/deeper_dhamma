/**
 * Builds 6 hero-grade multi-part instanced perimeter tree archetypes sharing
 * identical bark fluting/ringing, buttress roots, and curved veinUV leaf fidelity:
 *   - sala:    12-seg fluted bole + 6 buttress roots + 5 limbs + 12 twigs + ~190 curved 2-seg leaves
 *   - banyan:  12-seg fluted bole + 6 buttress roots + 5 limbs + 12 twigs + 4 prop roots + ~200 curved 2-seg leaves
 *   - palmyra: 12-seg ringed palm trunk (18 scars + root bulb + boots) + 16x9 = 144 curved fan leaflets
 *   - pipal:   pale silver-ash trunk, no prop-roots, heart-leaf dome
 *   - acacia:  wide flat-topped savanna umbrella crown (Doab/Kuru horizon)
 *   - palasa:  vermilion-orange blossom crown (Flame of the Forest)
 */
import { MeshChunk } from "../mesh_chunk.js";
import { TAU } from "../math_utils.js";

export function buildDistantArchetypeGeometries() {
  const makeRng = (seed) => {
    let s = seed | 0;
    return () => {
      s = (Math.imul(s, 1664525) + 1013904223) | 0;
      return (s >>> 0) / 4294967296;
    };
  };
  const pickR = (arr, r) => arr[Math.floor(r() * arr.length)];
  const salaColors = [0x3e6b2c, 0x4c7a33, 0x5c8a3a, 0x6f9840, 0x84a844];
  const banyanColors = [0x36642a, 0x437330, 0x548336, 0x68923c, 0x7ca242];
  const palmColors = [0x4c7230, 0x5b8236, 0x6c903e, 0x7e9e46];

  const addLocalButtresses = (ch, count, rBase, len, ph) => {
    for (let k = 0; k < count; k++) {
      const a = (TAU * k) / count + ph;
      const ca = Math.cos(a);
      const sa = Math.sin(a);
      ch.stalk(
        [
          [ca * rBase * 0.35, rBase * 1.1, sa * rBase * 0.35],
          [ca * rBase * 1.05, rBase * 0.35, sa * rBase * 1.05],
          [ca * len, -0.22, sa * len],
        ],
        [rBase * 0.34, rBase * 0.22, rBase * 0.06],
        0xead4ba,
        5,
        0,
        1.4,
        0.38
      );
    }
  };

  // --- Archetype 1: Sala ---
  const sTrunk = new MeshChunk("bark");
  const sCrown = new MeshChunk("flora");
  {
    const r = makeRng(1041);
    sTrunk.flutedTrunk(
      [[0, -0.45, 0], [0.06, 2.2, 0.04], [-0.04, 5.4, -0.05], [0.08, 8.3, 0.02]],
      [0.86, 0.46, 0.35, 0.22],
      0xf3e1ca,
      12,
      0.085,
      7,
      0.4,
      3.2,
      0.42
    );
    addLocalButtresses(sTrunk, 6, 0.72, 1.55, 0.4);
    for (let b = 0; b < 5; b++) {
      const a = (b / 5) * TAU + r() * 0.35;
      const dist = 2.1 + r() * 0.85;
      const bx = Math.cos(a) * dist;
      const bz = Math.sin(a) * dist;
      const by = 8.9 + r() * 1.3;
      sTrunk.flutedTrunk(
        [[0.04, 6.1 + b * 0.38, 0.0], [bx * 0.52, 7.6 + r() * 0.45, bz * 0.52], [bx, by, bz]],
        [0.24, 0.15, 0.07],
        0xead4ba,
        7,
        0.04,
        5,
        b,
        1.6,
        0.4
      );
      const twigCount = b < 2 ? 3 : 2;
      for (let tw = 0; tw < twigCount; tw++) {
        const ta = a + (tw - (twigCount - 1) * 0.5) * 0.72;
        const tLen = 0.95 + r() * 0.55;
        const tx = bx + Math.cos(ta) * tLen;
        const tz = bz + Math.sin(ta) * tLen;
        const ty = by + 0.35 + r() * 0.65;
        sTrunk.stalk([[bx, by, bz], [tx, ty, tz]], [0.07, 0.025], 0xdec5a6, 4, 0, 1.0, 0.4);
        for (let i = 0; i < 14; i++) {
          const la = ta + i * 2.399;
          const rr = Math.sqrt(i / 14) * 1.35;
          const col = i < 5 ? salaColors[0] : pickR(salaColors, r);
          sCrown.leaf(
            tx + Math.cos(la) * rr * 0.68,
            ty + (r() - 0.38) * 1.25,
            tz + Math.sin(la) * rr * 0.68,
            la + (r() - 0.5) * 0.7,
            0.58 + r() * 0.34,
            0.24 + r() * 0.08,
            (r() - 0.32) * 0.45,
            0.14 + r() * 0.12,
            col,
            0.26,
            i < 5 ? "round" : "point",
            r,
            2
          );
        }
      }
    }
    for (let i = 0; i < 22; i++) {
      const la = i * 2.399;
      const rr = Math.sqrt(i / 22) * 1.35;
      sCrown.leaf(Math.cos(la) * rr, 10.6 + r() * 1.1, Math.sin(la) * rr, la, 0.62 + r() * 0.32, 0.27, 0.08 + r() * 0.34, 0.16, pickR(salaColors, r), 0.28, "point", r, 2);
    }
  }

  // --- Archetype 2: Banyan / Mango ---
  const bTrunk = new MeshChunk("bark");
  const bCrown = new MeshChunk("flora");
  {
    const r = makeRng(2083);
    bTrunk.flutedTrunk(
      [[0, -0.45, 0], [0.05, 1.6, -0.05], [-0.04, 3.8, 0.04], [0, 5.5, 0]],
      [1.14, 0.60, 0.48, 0.34],
      0xf2dfc6,
      12,
      0.095,
      8,
      1.1,
      3.4,
      0.42
    );
    addLocalButtresses(bTrunk, 6, 0.96, 2.05, 1.1);
    for (let b = 0; b < 5; b++) {
      const a = (b / 5) * TAU + r() * 0.32;
      const dist = 2.6 + r() * 0.9;
      const bx = Math.cos(a) * dist;
      const bz = Math.sin(a) * dist;
      const by = 6.2 + r() * 1.1;
      bTrunk.flutedTrunk(
        [[0, 4.1 + (b % 2) * 0.35, 0], [bx * 0.54, 5.4 + r() * 0.38, bz * 0.54], [bx, by, bz]],
        [0.30, 0.19, 0.085],
        0xe8d1b5,
        7,
        0.045,
        5,
        b,
        1.8,
        0.4
      );
      if (b < 4) {
        const px = bx * 0.72;
        const pz = bz * 0.72;
        const py = by - 0.35;
        bTrunk.stalk(
          [[px, py, pz], [px + (r() - 0.5) * 0.35, py * 0.5, pz + (r() - 0.5) * 0.35], [px, -0.25, pz]],
          [0.095, 0.068, 0.13],
          0xe2c9aa,
          6,
          0,
          1.2,
          0.38
        );
      }
      const twigCount = b < 2 ? 3 : 2;
      for (let tw = 0; tw < twigCount; tw++) {
        const ta = a + (tw - (twigCount - 1) * 0.5) * 0.76;
        const tLen = 1.05 + r() * 0.55;
        const tx = bx + Math.cos(ta) * tLen;
        const tz = bz + Math.sin(ta) * tLen;
        const ty = by + 0.35 + r() * 0.6;
        bTrunk.stalk([[bx, by, bz], [tx, ty, tz]], [0.08, 0.03], 0xdbc1a2, 4, 0, 1.0, 0.4);
        for (let i = 0; i < 14; i++) {
          const la = ta + i * 2.399;
          const rr = Math.sqrt(i / 14) * 1.48;
          const col = i < 5 ? banyanColors[0] : pickR(banyanColors, r);
          bCrown.leaf(
            tx + Math.cos(la) * rr * 0.7,
            ty + (r() - 0.38) * 1.25,
            tz + Math.sin(la) * rr * 0.7,
            la + (r() - 0.5) * 0.75,
            0.62 + r() * 0.34,
            0.27 + r() * 0.08,
            (r() - 0.32) * 0.42,
            0.16 + r() * 0.12,
            col,
            0.25,
            i < 5 ? "round" : "point",
            r,
            2
          );
        }
      }
    }
    for (let i = 0; i < 32; i++) {
      const la = i * 2.399;
      const rr = Math.sqrt(i / 32) * 1.85;
      bCrown.leaf(Math.cos(la) * rr, 7.6 + r() * 1.0, Math.sin(la) * rr, la, 0.68 + r() * 0.32, 0.29, 0.06 + r() * 0.34, 0.18, pickR(banyanColors, r), 0.26, "point", r, 2);
    }
  }

  // --- Archetype 3: Palmyra Fan Palm ---
  const pTrunk = new MeshChunk("bark");
  const pCrown = new MeshChunk("flora");
  {
    const r = makeRng(3119);
    const pts = [
      [0, -0.35, 0],
      [0.24, 2.8, 0.10],
      [0.58, 6.2, 0.18],
      [0.72, 9.2, 0.14],
      [0.64, 11.4, 0.06],
    ];
    pTrunk.ringedPalmTrunk(pts, [0.46, 0.36, 0.30, 0.26, 0.24], 12, 18, 2.6, 0.55);
    const top = pts[pts.length - 1];
    for (let c = 0; c < 8; c++) {
      const a = (c / 8) * TAU;
      pTrunk.stalk(
        [[top[0] + Math.cos(a) * 0.14, top[1] - 0.55, top[2] + Math.sin(a) * 0.14], [top[0] + Math.cos(a) * 0.44, top[1] - 0.06, top[2] + Math.sin(a) * 0.44]],
        [0.11, 0.065],
        0xcab59c,
        4,
        0,
        0.8,
        0.4
      );
    }
    for (let f = 0; f < 16; f++) {
      const a = (f / 16) * TAU + (f % 2) * 0.12;
      const tier = f % 3;
      const petLen = tier === 0 ? 1.45 : tier === 1 ? 1.72 : 1.25;
      const rise = tier === 0 ? 0.65 : tier === 1 ? -0.15 : 1.25;
      const hx = top[0] + Math.cos(a) * petLen;
      const hz = top[2] + Math.sin(a) * petLen;
      const hy = top[1] + rise;
      pTrunk.stalk([[top[0], top[1], top[2]], [hx, hy, hz]], [0.065, 0.032], 0x8f7a60, 4, 0, 0.8, 0.4);
      for (let lf = -4; lf <= 4; lf++) {
        const fanA = a + lf * 0.21;
        const lLen = (tier === 1 ? 1.38 : 1.18) - Math.abs(lf) * 0.08;
        pCrown.leaf(
          hx,
          hy,
          hz,
          fanA,
          lLen,
          0.095,
          tier === 1 ? -0.58 : -0.12,
          0.22 + (4 - Math.abs(lf)) * 0.025,
          pickR(palmColors, r),
          0.32,
          "point",
          r,
          2
        );
      }
    }
  }

  // --- Archetype 4: Pipal / Assattha ---
  const piTrunk = new MeshChunk("bark");
  const piCrown = new MeshChunk("flora");
  {
    const r = makeRng(4211);
    const pipalColors = [0x2e6426, 0x3b762d, 0x4c8a34, 0x629b3e, 0x9ab046];
    piTrunk.flutedTrunk(
      [[0, -0.45, 0], [0.06, 1.8, -0.04], [-0.04, 4.1, 0.05], [0.02, 5.9, 0]],
      [1.06, 0.56, 0.44, 0.30],
      0xeee8dc,
      12,
      0.09,
      8,
      0.7,
      3.2,
      0.42
    );
    addLocalButtresses(piTrunk, 6, 0.90, 1.95, 0.7);
    for (let b = 0; b < 5; b++) {
      const a = (b / 5) * TAU + r() * 0.3;
      const dist = 2.7 + r() * 0.85;
      const bx = Math.cos(a) * dist;
      const bz = Math.sin(a) * dist;
      const by = 6.9 + r() * 1.1;
      piTrunk.flutedTrunk(
        [[0, 4.6 + (b % 2) * 0.35, 0], [bx * 0.52, 6.0 + r() * 0.4, bz * 0.52], [bx, by, bz]],
        [0.26, 0.16, 0.07],
        0xeae2d4,
        7,
        0.04,
        5,
        b,
        1.6,
        0.4
      );
      for (let tw = 0; tw < 2; tw++) {
        const ta = a + (tw === 0 ? -0.48 : 0.48);
        const tx = bx + Math.cos(ta) * 1.15;
        const tz = bz + Math.sin(ta) * 1.15;
        const ty = by + 0.45 + r() * 0.5;
        piTrunk.stalk([[bx, by, bz], [tx, ty, tz]], [0.07, 0.026], 0xe2d8c6, 4, 0, 1.0, 0.4);
        for (let i = 0; i < 16; i++) {
          const la = ta + i * 2.399;
          const rr = Math.sqrt(i / 16) * 1.45;
          piCrown.leaf(
            tx + Math.cos(la) * rr * 0.72,
            ty + (r() - 0.35) * 1.2,
            tz + Math.sin(la) * rr * 0.72,
            la,
            0.58 + r() * 0.3,
            0.29,
            (r() - 0.35) * 0.36,
            0.14,
            pickR(pipalColors, r),
            0.38,
            "point",
            r,
            2
          );
        }
      }
    }
    for (let i = 0; i < 28; i++) {
      const la = i * 2.399;
      const rr = Math.sqrt(i / 28) * 1.75;
      piCrown.leaf(Math.cos(la) * rr, 8.2 + r() * 1.0, Math.sin(la) * rr, la, 0.64 + r() * 0.3, 0.30, 0.08 + r() * 0.3, 0.16, pickR(pipalColors, r), 0.40, "point", r, 2);
    }
  }

  // --- Archetype 5: Flat-Topped Savanna Acacia ---
  const aTrunk = new MeshChunk("bark");
  const aCrown = new MeshChunk("flora");
  {
    const r = makeRng(5303);
    const acColors = [0x5d7236, 0x6f8440, 0x7f9048, 0x4f632e];
    aTrunk.flutedTrunk(
      [[0, -0.45, 0], [0.18, 1.8, 0.08], [0.28, 3.6, 0.14]],
      [0.62, 0.38, 0.28],
      0x9b866e,
      10,
      0.07,
      6,
      0.2,
      2.6,
      0.42
    );
    addLocalButtresses(aTrunk, 5, 0.56, 1.25, 0.2);
    for (let b = 0; b < 5; b++) {
      const a = (b / 5) * TAU + r() * 0.25;
      const dist = 3.1 + r() * 0.7;
      const bx = 0.28 + Math.cos(a) * dist;
      const bz = 0.14 + Math.sin(a) * dist;
      const by = 5.6 + r() * 0.45;
      aTrunk.stalk([[0.28, 3.4, 0.14], [bx * 0.58, 4.7, bz * 0.58], [bx, by, bz]], [0.20, 0.12, 0.055], 0x8d7860, 5, 0, 1.2, 0.4);
      for (let i = 0; i < 24; i++) {
        const la = a + i * 2.399;
        const rr = Math.sqrt(i / 24) * 1.9;
        aCrown.leaf(
          bx + Math.cos(la) * rr,
          by + (r() - 0.5) * 0.52,
          bz + Math.sin(la) * rr,
          la,
          0.54 + r() * 0.24,
          0.18,
          (r() - 0.5) * 0.18,
          0.08,
          pickR(acColors, r),
          0.28,
          "point",
          r,
          2
        );
      }
    }
    for (let i = 0; i < 26; i++) {
      const la = i * 2.399;
      const rr = Math.sqrt(i / 26) * 2.2;
      aCrown.leaf(0.28 + Math.cos(la) * rr, 6.0 + r() * 0.42, 0.14 + Math.sin(la) * rr, la, 0.56 + r() * 0.2, 0.18, 0.04, 0.08, pickR(acColors, r), 0.30, "point", r, 2);
    }
  }

  // --- Archetype 6: Palasa / Flame of the Forest ---
  const flTrunk = new MeshChunk("bark");
  const flCrown = new MeshChunk("flora");
  {
    const r = makeRng(6421);
    const flLeaf = [0x4c712e, 0x5c8034];
    const flBloom = [0xe6491c, 0xf26b20, 0xfc8e2a];
    flTrunk.flutedTrunk(
      [[0, -0.45, 0], [-0.22, 1.9, 0.15], [0.16, 4.1, -0.10], [0.24, 5.8, 0.05]],
      [0.68, 0.44, 0.32, 0.20],
      0x9a8878,
      10,
      0.095,
      6,
      0.9,
      2.6,
      0.42
    );
    addLocalButtresses(flTrunk, 5, 0.60, 1.3, 0.9);
    for (let b = 0; b < 5; b++) {
      const a = (b / 5) * TAU + r() * 0.35;
      const dist = 2.0 + r() * 0.85;
      const bx = 0.2 + Math.cos(a) * dist;
      const bz = Math.sin(a) * dist;
      const by = 6.6 + r() * 1.4;
      flTrunk.stalk([[0.18, 4.6 + (b % 2) * 0.5, 0], [bx, by, bz]], [0.18, 0.06], 0x8e7c6c, 5, 0, 1.2, 0.4);
      for (let i = 0; i < 18; i++) {
        const la = a + i * 2.399;
        const rr = Math.sqrt(i / 18) * 1.4;
        const isBloom = i % 3 !== 0;
        flCrown.leaf(
          bx + Math.cos(la) * rr * 0.72,
          by + (r() - 0.35) * 1.15,
          bz + Math.sin(la) * rr * 0.72,
          la,
          isBloom ? 0.42 + r() * 0.18 : 0.55 + r() * 0.2,
          isBloom ? 0.22 : 0.25,
          (r() - 0.3) * 0.35,
          0.12,
          isBloom ? pickR(flBloom, r) : pickR(flLeaf, r),
          0.26,
          isBloom ? "petal" : "round",
          r,
          2
        );
      }
    }
  }

  return {
    sala: { trunkGeo: sTrunk.buildGeometry(), crownGeo: sCrown.buildGeometry() },
    banyan: { trunkGeo: bTrunk.buildGeometry(), crownGeo: bCrown.buildGeometry() },
    palmyra: { trunkGeo: pTrunk.buildGeometry(), crownGeo: pCrown.buildGeometry() },
    pipal: { trunkGeo: piTrunk.buildGeometry(), crownGeo: piCrown.buildGeometry() },
    acacia: { trunkGeo: aTrunk.buildGeometry(), crownGeo: aCrown.buildGeometry() },
    palasa: { trunkGeo: flTrunk.buildGeometry(), crownGeo: flCrown.buildGeometry() },
  };
}
