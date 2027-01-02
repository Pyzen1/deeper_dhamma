/**
 * Sculpted anatomical geometry builders for 5th-century BCE Ancient Indian fauna.
 * Every species merges static body sub-parts into 1-2 shared BufferGeometries
 * (dramatically reducing draw calls compared to dozens of raw spheres/cylinders).
 *
 * All ground-dwelling animals have their hooves/paws/toes grounded cleanly at local y = 0,
 * facing +Z forward.
 */
import * as THREE from "three";
import { MeshChunk } from "../mesh_chunk.js";
import { TAU } from "../math_utils.js";

/**
 * Lofts a closed organic profile along Z with outward normals and side-projected UVs:
 *   u = 0.0/1.0 ventral belly | u = 0.25/0.75 flanks | u = 0.50 dorsal spine
 *   v = ring.v (0 at tail/rear, 1 at chest/front)
 */
function loftBody(ch, rings, hex = 0xffffff, segs = 12, { shadeFn = null } = {}) {
  for (let i = 0; i < rings.length; i++) {
    const r = rings[i];
    const row = ch.count;
    const rx = r.rx;
    const ry = r.ry;
    const yc = r.y;
    const zc = r.z;
    const v = r.v ?? (i / Math.max(1, rings.length - 1));
    const baseSh = r.shade ?? 1.0;

    for (let s = 0; s <= segs; s++) {
      const u = s / segs;
      const a = u * TAU;
      const ca = Math.cos(a);
      const sa = Math.sin(a);
      const x = sa * rx + (r.x ?? 0);
      const y = yc - ca * ry;
      const sh = shadeFn ? shadeFn(u, v, baseSh) : baseSh * (0.84 + 0.22 * (0.5 - 0.5 * ca));
      ch.vertex(x, y, zc, r.hex ?? hex, sh, 0, u, v);
    }
    if (i > 0) {
      ch.strip(row - segs - 1, segs, false);
    }
  }
}

/** Smoothly builds a lofted tapered tube with custom vertex colors per ring (for beaks, legs, antlers, necks). */
function loftTubeColor(ch, pts, radii, colors, segs = 7, shadeMin = 0.80) {
  const t = new THREE.Vector3();
  const u = new THREE.Vector3();
  const v = new THREE.Vector3();
  const up = new THREE.Vector3(0, 1, 0);
  for (let i = 0; i < pts.length; i++) {
    const [px, py, pz] = pts[i];
    const next = pts[Math.min(pts.length - 1, i + 1)];
    const prev = pts[Math.max(0, i - 1)];
    t.set(next[0] - prev[0], next[1] - prev[1], next[2] - prev[2]);
    if (t.lengthSq() < 1e-8) t.set(0, 1, 0);
    t.normalize();
    if (Math.abs(t.y) > 0.92) u.set(1, 0, 0).cross(t).normalize();
    else u.copy(up).cross(t).normalize();
    v.crossVectors(t, u).normalize();

    const r = radii[Math.min(radii.length - 1, i)];
    const hex = Array.isArray(colors) ? colors[Math.min(colors.length - 1, i)] : colors;
    const row = ch.count;
    const vf = i / Math.max(1, pts.length - 1);
    for (let s = 0; s <= segs; s++) {
      const a = (TAU * s) / segs;
      const ca = Math.cos(a);
      const sa = Math.sin(a);
      const shade = shadeMin + (1.06 - shadeMin) * (0.5 + 0.5 * ca);
      ch.vertex(
        px + (u.x * ca + v.x * sa) * r,
        py + (u.y * ca + v.y * sa) * r,
        pz + (u.z * ca + v.z * sa) * r,
        hex,
        shade,
        0,
        s / segs,
        vf
      );
    }
    if (i > 0) ch.strip(row - segs - 1, segs, false);
  }
}

/**
 * Adds a smooth quadruped limb with distinct knee/hock bends and dark cloven hooves.
 */
function addQuadLeg(ch, pts, radii, upperHex, lowerHex, hoofHex, segs = 7) {
  const cols = pts.map((_, i) => (i >= pts.length - 2 ? hoofHex : i >= pts.length - 3 ? lowerHex : upperHex));
  loftTubeColor(ch, pts, radii, cols, segs, 0.84);
}

/**
 * Adds a splayed 3-toe avian foot at ground level y = 0.
 */
function addBirdFoot(ch, x, z, hex, toeLen = 0.085, toeR = 0.010, spread = 0.55) {
  for (const ang of [-spread, 0, spread]) {
    loftTubeColor(
      ch,
      [[x, 0.018, z], [x + Math.sin(ang) * toeLen, 0.008, z + Math.cos(ang) * toeLen]],
      [toeR, toeR * 0.45],
      hex,
      5,
      0.88
    );
  }
  loftTubeColor(ch, [[x, 0.018, z], [x, 0.008, z - toeLen * 0.48]], [toeR * 0.9, toeR * 0.42], hex, 5, 0.88);
}

// =============================================================================
// 1. SPOTTED CHITAL DEER (Axis axis)
// =============================================================================
export function buildChitalGeometries() {
  // Body + 4 articulated limbs (textured with chitalCoat -> UV side-projected!)
  const bodyCh = new MeshChunk("fauna", { withBend: false });
  loftBody(
    bodyCh,
    [
      { z: -0.58, y: 0.92, rx: 0.01, ry: 0.01, v: 0.00 },
      { z: -0.52, y: 0.90, rx: 0.14, ry: 0.15, v: 0.08 },
      { z: -0.34, y: 0.88, rx: 0.22, ry: 0.23, v: 0.26 },
      { z: -0.10, y: 0.84, rx: 0.21, ry: 0.22, v: 0.48 },
      { z:  0.14, y: 0.84, rx: 0.23, ry: 0.25, v: 0.68 },
      { z:  0.34, y: 0.87, rx: 0.22, ry: 0.26, v: 0.86 },
      { z:  0.48, y: 0.92, rx: 0.14, ry: 0.18, v: 0.96 },
      { z:  0.54, y: 0.95, rx: 0.01, ry: 0.01, v: 1.00 },
    ],
    0xffffff,
    14
  );

  // Use neutral tawny tints on lower limbs (mapped near belly UV 0..0.12 -> warm light tan!)
  const dgLegCh = new MeshChunk("fauna", { withBend: false });
  for (const side of [-1, 1]) {
    // Front legs (elbow slightly back, knee straight, fetlock slight forward)
    addQuadLeg(
      dgLegCh,
      [
        [side * 0.14, 0.82, 0.30],
        [side * 0.14, 0.60, 0.25],
        [side * 0.14, 0.36, 0.30],
        [side * 0.14, 0.06, 0.31],
        [side * 0.14, 0.00, 0.33],
      ],
      [0.068, 0.044, 0.030, 0.022, 0.028],
      0xc2854c,
      0xcfa87e,
      0x34261c,
      7
    );
    // Hind legs (muscular sweeping thigh -> distinct angled hock -> slender cannon bone)
    addQuadLeg(
      dgLegCh,
      [
        [side * 0.15, 0.86, -0.30],
        [side * 0.16, 0.63, -0.26],
        [side * 0.15, 0.39, -0.44],
        [side * 0.15, 0.06, -0.39],
        [side * 0.15, 0.00, -0.37],
      ],
      [0.088, 0.056, 0.034, 0.023, 0.029],
      0xbc7c42,
      0xcfa87e,
      0x34261c,
      7
    );
  }

  // Head + Arched Neck + Ears + optional 3-tine lyre antlers (solid vertex-colored)
  const buildHeadNeck = (isStag) => {
    const ch = new MeshChunk("fauna", { withBend: false });
    // Gracefully arched neck tapering up to head base
    loftTubeColor(
      ch,
      [
        [0, -0.02, -0.04],
        [0, 0.12, 0.04],
        [0, 0.28, 0.12],
        [0, 0.42, 0.17],
      ],
      [0.168, 0.128, 0.098, 0.080],
      [0xba783d, 0xc27f42, 0xc68246, 0xc27e42],
      10,
      0.86
    );
    // Pale cream throat bib down front of neck
    loftTubeColor(
      ch,
      [
        [0, 0.02, 0.07],
        [0, 0.17, 0.12],
        [0, 0.32, 0.16],
      ],
      [0.072, 0.056, 0.044],
      0xeee2cc,
      7,
      0.92
    );
    // Sculpted cervid skull + tapered muzzle + dark nose
    loftBody(
      ch,
      [
        { z: 0.10, y: 0.44, rx: 0.01, ry: 0.01, hex: 0xb8743a },
        { z: 0.17, y: 0.46, rx: 0.088, ry: 0.092, hex: 0xb8743a },
        { z: 0.26, y: 0.44, rx: 0.078, ry: 0.080, hex: 0xc27d42 },
        { z: 0.36, y: 0.39, rx: 0.052, ry: 0.054, hex: 0xc8884e },
        { z: 0.45, y: 0.36, rx: 0.036, ry: 0.038, hex: 0xe6d6bc },
        { z: 0.49, y: 0.36, rx: 0.024, ry: 0.024, hex: 0x261d18 },
        { z: 0.505, y: 0.36, rx: 0.005, ry: 0.005, hex: 0x1e1714 },
      ],
      0xc27d42,
      10
    );
    // Dark expressive eyes & cupped leaf-shaped ears
    for (const side of [-1, 1]) {
      ch.oval(side * 0.068, 0.455, 0.24, 0.016, 0.016, 0.016, 0x1a1412, 6, 4);
      loftTubeColor(
        ch,
        [
          [side * 0.068, 0.49, 0.15],
          [side * 0.135, 0.545, 0.13],
          [side * 0.185, 0.585, 0.11],
        ],
        [0.026, 0.034, 0.008],
        [0xc48248, 0xd8a878, 0x9c6230],
        6,
        0.88
      );
    }
    // Iconic Chital 3-tine lyre-shaped stag antlers
    if (isStag) {
      const antCol = 0xcbb590;
      const tipCol = 0xe8ddc6;
      for (const side of [-1, 1]) {
        // Sweeping main beam (up, out, back, then curving forward-up)
        loftTubeColor(
          ch,
          [
            [side * 0.042, 0.51, 0.18],
            [side * 0.115, 0.64, 0.14],
            [side * 0.215, 0.78, 0.06],
            [side * 0.245, 0.96, 0.05],
            [side * 0.205, 1.12, 0.12],
          ],
          [0.019, 0.016, 0.014, 0.011, 0.004],
          [antCol, antCol, antCol, tipCol, tipCol],
          6,
          0.90
        );
        // Forward brow tine
        loftTubeColor(
          ch,
          [
            [side * 0.092, 0.60, 0.15],
            [side * 0.118, 0.65, 0.26],
            [side * 0.112, 0.74, 0.34],
          ],
          [0.012, 0.009, 0.003],
          [antCol, tipCol, tipCol],
          5,
          0.90
        );
        // Upper rear terminal fork tine
        loftTubeColor(
          ch,
          [
            [side * 0.238, 0.91, 0.05],
            [side * 0.275, 1.00, -0.02],
            [side * 0.282, 1.09, -0.04],
          ],
          [0.011, 0.008, 0.003],
          [antCol, tipCol, tipCol],
          5,
          0.90
        );
      }
    }
    return ch.buildGeometry();
  };

  // Separate white-underside tail for gentle flicking animation
  const tailCh = new MeshChunk("fauna", { withBend: false });
  loftTubeColor(
    tailCh,
    [[0, 0, 0], [0, -0.10, -0.08], [0, -0.22, -0.12]],
    [0.050, 0.036, 0.008],
    [0xd29c64, 0xefe3ce, 0xf6efe0],
    6,
    0.92
  );

  return {
    bodyGeo: bodyCh.buildGeometry(),
    legsGeo: dgLegCh.buildGeometry(),
    headNeckDoeGeo: buildHeadNeck(false),
    headNeckStagGeo: buildHeadNeck(true),
    tailGeo: tailCh.buildGeometry(),
  };
}

// =============================================================================
// 2. WHITE RIVER EGRET (Ardea / Egretta)
// =============================================================================
export function buildEgretGeometries() {
  const bodyCh = new MeshChunk("fauna", { withBend: false });
  // Sleek angled teardrop body + folded wing relief + tapered tail
  loftBody(
    bodyCh,
    [
      { z: -0.28, y: 0.50, rx: 0.01, ry: 0.01, hex: 0xe6e2da },
      { z: -0.18, y: 0.53, rx: 0.058, ry: 0.052, hex: 0xefede6 },
      { z: -0.04, y: 0.58, rx: 0.098, ry: 0.098, hex: 0xf7f5ef },
      { z:  0.10, y: 0.62, rx: 0.092, ry: 0.094, hex: 0xfbf9f4 },
      { z:  0.20, y: 0.65, rx: 0.052, ry: 0.058, hex: 0xf7f5ef },
      { z:  0.24, y: 0.66, rx: 0.01, ry: 0.01, hex: 0xf7f5ef },
    ],
    0xf7f5ef,
    12
  );
  // Subtle folded wing cheeks along sides
  for (const side of [-1, 1]) {
    bodyCh.oval(side * 0.068, 0.585, -0.02, 0.036, 0.068, 0.165, 0xf2f0ea, 8, 5);
  }
  // Long slender dark legs with realistic backward-angled intertarsal ("ankle") joint
  for (const side of [-1, 1]) {
    const legX = side * 0.058;
    const zShift = side * 0.028;
    loftTubeColor(
      bodyCh,
      [
        [legX, 0.52, -0.02 + zShift],
        [legX, 0.27, -0.07 + zShift],
        [legX, 0.008, -0.01 + zShift],
      ],
      [0.016, 0.012, 0.010],
      [0x2b302d, 0x262b28, 0x262b28],
      5,
      0.86
    );
    addBirdFoot(bodyCh, legX, -0.01 + zShift, 0x2c3028, 0.08, 0.008, 0.58);
  }

  // Graceful S-curved neck + sleek head + yellow dagger bill (mounted on neckPivot)
  const neckCh = new MeshChunk("fauna", { withBend: false });
  loftTubeColor(
    neckCh,
    [
      [0, 0.00, 0.00],
      [0, 0.09, 0.09],
      [0, 0.21, 0.11],
      [0, 0.33, 0.02],
      [0, 0.43, -0.01],
      [0, 0.50, 0.04],
    ],
    [0.052, 0.038, 0.032, 0.028, 0.030, 0.036],
    0xfaf8f2,
    8,
    0.88
  );
  // Head & wispy nape plume
  loftBody(
    neckCh,
    [
      { z: -0.02, y: 0.52, rx: 0.008, ry: 0.008, hex: 0xf7f5ef },
      { z:  0.03, y: 0.52, rx: 0.044, ry: 0.040, hex: 0xfbf9f4 },
      { z:  0.09, y: 0.515, rx: 0.036, ry: 0.032, hex: 0xf7f5ef },
      { z:  0.12, y: 0.512, rx: 0.016, ry: 0.016, hex: 0xe6c858 },
    ],
    0xfaf8f2,
    8
  );
  // Long sharp golden-amber dagger bill
  loftTubeColor(
    neckCh,
    [[0, 0.512, 0.105], [0, 0.506, 0.22], [0, 0.498, 0.31]],
    [0.019, 0.011, 0.002],
    [0xe2ae34, 0xdca028, 0xb8821e],
    6,
    0.90
  );
  for (const side of [-1, 1]) {
    neckCh.oval(side * 0.032, 0.524, 0.072, 0.008, 0.008, 0.008, 0x161414, 5, 4);
  }

  return { bodyGeo: bodyCh.buildGeometry(), neckHeadGeo: neckCh.buildGeometry() };
}

// =============================================================================
// 3. SARUS CRANE (Antigone antigone — tallest flying bird, ~1.52 m)
// =============================================================================
export function buildSarusCraneGeometries() {
  const bodyCh = new MeshChunk("fauna", { withBend: false });
  loftBody(
    bodyCh,
    [
      { z: -0.42, y: 0.80, rx: 0.012, ry: 0.012, hex: 0xb6bcc2 },
      { z: -0.28, y: 0.84, rx: 0.11, ry: 0.10, hex: 0xc2c8ce },
      { z: -0.06, y: 0.94, rx: 0.165, ry: 0.155, hex: 0xcdd2d8 },
      { z:  0.16, y: 1.00, rx: 0.155, ry: 0.155, hex: 0xd4d9de },
      { z:  0.30, y: 1.05, rx: 0.088, ry: 0.095, hex: 0xcfd4d8 },
      { z:  0.35, y: 1.07, rx: 0.01, ry: 0.01, hex: 0xcfd4d8 },
    ],
    0xcdd2d8,
    12
  );
  // Draped elongated tertial wing-bustle plumes sweeping over the tail
  for (const side of [-1, 1]) {
    loftTubeColor(
      bodyCh,
      [
        [side * 0.105, 0.96, 0.06],
        [side * 0.125, 0.92, -0.18],
        [side * 0.090, 0.78, -0.40],
        [side * 0.055, 0.66, -0.48],
      ],
      [0.068, 0.072, 0.044, 0.010],
      [0xd2d6dc, 0xd8dce0, 0xe2e6ea, 0x9aa0a6],
      6,
      0.86
    );
  }
  // Long rose-pink wading legs with bent ankle joints
  for (const side of [-1, 1]) {
    const legX = side * 0.085;
    const zShift = side * 0.036;
    loftTubeColor(
      bodyCh,
      [
        [legX, 0.86, -0.02 + zShift],
        [legX, 0.44, -0.09 + zShift],
        [legX, 0.01, -0.02 + zShift],
      ],
      [0.022, 0.016, 0.014],
      [0x9aa0a4, 0xd27e7c, 0xc86c6c],
      6,
      0.86
    );
    addBirdFoot(bodyCh, legX, -0.02 + zShift, 0xc46e6e, 0.11, 0.011, 0.56);
  }

  // Tall graceful neck: pearl-grey lower -> vivid crimson upper -> pale ash-grey crown cap
  const neckCh = new MeshChunk("fauna", { withBend: false });
  loftTubeColor(
    neckCh,
    [
      [0, 0.00, 0.00],
      [0, 0.14, 0.08],
      [0, 0.30, 0.09],
      [0, 0.44, 0.03],
      [0, 0.56, 0.06],
    ],
    [0.072, 0.052, 0.044, 0.040, 0.044],
    [0xcfd4d8, 0xd4d8dc, 0xdcdcdc, 0xc4322a, 0xc8322a],
    8,
    0.88
  );
  // Crimson-red bare head + pale ash-grey crown cap
  neckCh.oval(0, 0.59, 0.08, 0.056, 0.054, 0.072, 0xc63028, 10, 7);
  neckCh.oval(0, 0.628, 0.076, 0.042, 0.022, 0.052, 0xd2d6d0, 8, 5);
  // Long greenish-horn dagger bill
  loftTubeColor(
    neckCh,
    [[0, 0.585, 0.13], [0, 0.576, 0.25], [0, 0.566, 0.36]],
    [0.022, 0.013, 0.002],
    [0x8e9678, 0x7e866a, 0x5c624c],
    6,
    0.88
  );
  for (const side of [-1, 1]) {
    neckCh.oval(side * 0.046, 0.602, 0.108, 0.010, 0.010, 0.010, 0xdc9a28, 5, 4);
  }

  return { bodyGeo: bodyCh.buildGeometry(), neckHeadGeo: neckCh.buildGeometry() };
}

// =============================================================================
// 4. INDIAN PEAFOWL (Pavo cristatus)
// =============================================================================
export function buildPeafowlGeometries() {
  // Body + folded barred wings (textured with peafowlBody!)
  const bodyCh = new MeshChunk("fauna", { withBend: false });
  loftBody(
    bodyCh,
    [
      { z: -0.26, y: 0.40, rx: 0.015, ry: 0.015, v: 0.00 },
      { z: -0.18, y: 0.42, rx: 0.095, ry: 0.088, v: 0.18 },
      { z: -0.02, y: 0.44, rx: 0.145, ry: 0.138, v: 0.50 },
      { z:  0.14, y: 0.46, rx: 0.132, ry: 0.136, v: 0.80 },
      { z:  0.22, y: 0.48, rx: 0.068, ry: 0.072, v: 0.96 },
      { z:  0.25, y: 0.49, rx: 0.012, ry: 0.012, v: 1.00 },
    ],
    0xffffff,
    12
  );

  // Slender legs with splayed toes
  const legCh = new MeshChunk("fauna", { withBend: false });
  for (const side of [-1, 1]) {
    loftTubeColor(
      legCh,
      [
        [side * 0.068, 0.36, -0.01],
        [side * 0.068, 0.18, -0.04],
        [side * 0.068, 0.01, 0.00],
      ],
      [0.018, 0.013, 0.011],
      0x4e463e,
      5,
      0.86
    );
    addBirdFoot(legCh, side * 0.068, 0.0, 0x4e463e, 0.078, 0.009, 0.55);
  }

  // Iridescent cobalt-blue curved neck + head + white facial patch + 5-shaft kalgi crest
  const neckCh = new MeshChunk("fauna", { withBend: false });
  loftTubeColor(
    neckCh,
    [
      [0, -0.02, -0.02],
      [0, 0.10, 0.05],
      [0, 0.24, 0.09],
      [0, 0.38, 0.07],
      [0, 0.46, 0.10],
    ],
    [0.088, 0.064, 0.046, 0.036, 0.042],
    [0x124494, 0x1652a8, 0x1a5cb8, 0x1856b0, 0x164ea4],
    9,
    0.88
  );
  neckCh.oval(0, 0.48, 0.12, 0.050, 0.046, 0.066, 0x164ea4, 9, 6);
  // Iconic white facial patch behind eye + dark eye + horn beak
  for (const side of [-1, 1]) {
    neckCh.oval(side * 0.040, 0.484, 0.132, 0.014, 0.018, 0.026, 0xf2eee4, 6, 4);
    neckCh.oval(side * 0.048, 0.488, 0.136, 0.008, 0.008, 0.008, 0x141010, 5, 4);
  }
  loftTubeColor(
    neckCh,
    [[0, 0.474, 0.175], [0, 0.466, 0.235]],
    [0.016, 0.003],
    [0xbda886, 0x9e8c6e],
    5,
    0.90
  );
  // 5-shaft fan-shaped kalgi crest tipped with iridescent turquoise teardrops
  for (let i = -2; i <= 2; i++) {
    const spread = i * 0.22;
    loftTubeColor(
      neckCh,
      [
        [i * 0.008, 0.515, 0.105],
        [Math.sin(spread) * 0.055, 0.615, 0.095 - Math.abs(i) * 0.012],
      ],
      [0.004, 0.003],
      0x183e72,
      4,
      0.9
    );
    neckCh.oval(Math.sin(spread) * 0.058, 0.625, 0.095 - Math.abs(i) * 0.012, 0.011, 0.016, 0.008, 0x26b4a6, 6, 4);
  }

  // Smooth gently arched billowing train fan sweeping gracefully backward along the ground
  const cols = 10;
  const rows = 6;
  const pos = [];
  const uv = [];
  const ix = [];
  for (let r = 0; r <= rows; r++) {
    const t = r / rows; // 0 = attached at rump, 1 = trailing rear tip
    const z = -t * 1.42;
    const archY = Math.sin(t * Math.PI * 0.65) * 0.05 - Math.pow(t, 1.35) * 0.34;
    const halfW = 0.08 + Math.pow(t, 0.85) * 0.52;
    for (let c = 0; c <= cols; c++) {
      const s = c / cols; // 0..1 across width
      const x = (s - 0.5) * 2.0 * halfW;
      const camber = -(s - 0.5) * (s - 0.5) * 0.22 * (0.3 + 0.7 * t);
      pos.push(x, archY + camber, z);
      uv.push(s, 1.0 - t); // V=1 rump -> V=0 fan tip
    }
  }
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      const a = r * (cols + 1) + c;
      const b = a + 1;
      const d = a + cols + 1;
      const e = d + 1;
      ix.push(a, d, b, b, d, e);
    }
  }
  const trainGeo = new THREE.BufferGeometry();
  trainGeo.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  trainGeo.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
  trainGeo.setIndex(ix);
  trainGeo.computeVertexNormals();

  return {
    bodyGeo: bodyCh.buildGeometry(),
    legsGeo: legCh.buildGeometry(),
    neckHeadGeo: neckCh.buildGeometry(),
    trainGeo,
  };
}

// =============================================================================
// 5. ASIAN FOREST ELEPHANT (Elephas maximus — Pārileyyaka #27)
// =============================================================================
export function buildElephantGeometries() {
  // Body with authentic arched dome back + 4 stout columnar legs integrated high into torso
  const bodyCh = new MeshChunk("fauna", { withBend: false });
  loftBody(
    bodyCh,
    [
      { z: -1.78, y: 1.88, rx: 0.08, ry: 0.08, v: 0.00 },
      { z: -1.52, y: 1.98, rx: 0.68, ry: 0.72, v: 0.14 },
      { z: -0.92, y: 2.12, rx: 0.94, ry: 0.92, v: 0.34 },
      { z: -0.10, y: 2.22, rx: 1.02, ry: 1.04, v: 0.56 }, // high arched spine characteristic of Asian elephant
      { z:  0.68, y: 2.18, rx: 0.98, ry: 1.02, v: 0.76 },
      { z:  1.28, y: 2.10, rx: 0.86, ry: 0.92, v: 0.90 },
      { z:  1.58, y: 2.06, rx: 0.58, ry: 0.64, v: 0.97 },
      { z:  1.72, y: 2.06, rx: 0.18, ry: 0.18, v: 1.00 },
    ],
    0xf2eee8,
    16
  );

  // 4 stout columnar legs extending well into torso shoulders/hips (zero gap!)
  const legOffsets = [
    [-0.48, 0.92],
    [ 0.48, 0.92],
    [-0.50, -0.94],
    [ 0.50, -0.94],
  ];
  for (const [lx, lz] of legOffsets) {
    loftTubeColor(
      bodyCh,
      [
        [lx, 2.08, lz],
        [lx, 1.56, lz],
        [lx, 1.08, lz],
        [lx, 0.58, lz + 0.03],
        [lx, 0.22, lz + 0.02],
        [lx, 0.00, lz + 0.02],
      ],
      [0.48, 0.42, 0.36, 0.33, 0.32, 0.38],
      0xeeeae4,
      12,
      0.88
    );
  }
  const nailCh = new MeshChunk("fauna", { withBend: false });
  for (const [lx, lz] of legOffsets) {
    for (let n = -1.5; n <= 1.5; n += 1.0) {
      const a = n * 0.42;
      nailCh.oval(lx + Math.sin(a) * 0.34, 0.07, lz + 0.02 + Math.cos(a) * 0.34, 0.068, 0.062, 0.048, 0xd8cdb8, 5, 4);
    }
  }

  // Smooth sculpted Asian elephant skull (broad high twin-domed forehead seamlessly meeting cheeks & trunk)
  const headCh = new MeshChunk("fauna", { withBend: false });
  loftBody(
    headCh,
    [
      { z: -0.44, y: 0.06, rx: 0.14, ry: 0.16, v: 0.00 },
      { z: -0.26, y: 0.16, rx: 0.58, ry: 0.68, v: 0.22 },
      { z:  0.00, y: 0.20, rx: 0.66, ry: 0.76, v: 0.50 },
      { z:  0.26, y: 0.12, rx: 0.58, ry: 0.66, v: 0.74 },
      { z:  0.48, y: -0.02, rx: 0.42, ry: 0.48, v: 0.90 },
      { z:  0.62, y: -0.14, rx: 0.24, ry: 0.26, v: 1.00 },
    ],
    0xf4f0ea,
    14
  );
  // Subtle integrated twin parietal forehead lobes (characteristic Elephas maximus profile)
  headCh.oval(-0.18, 0.56, -0.04, 0.30, 0.30, 0.32, 0xf2eee8, 10, 8);
  headCh.oval( 0.18, 0.56, -0.04, 0.30, 0.30, 0.32, 0xf2eee8, 10, 8);
  // Cheeks seamlessly framing upper trunk
  headCh.oval(-0.28, -0.12, 0.34, 0.22, 0.26, 0.24, 0xeee8e0, 8, 6);
  headCh.oval( 0.28, -0.12, 0.34, 0.22, 0.26, 0.24, 0xeee8e0, 8, 6);

  const eyeTuskCh = new MeshChunk("fauna", { withBend: false });
  for (const side of [-1, 1]) {
    eyeTuskCh.oval(side * 0.48, 0.08, 0.34, 0.042, 0.042, 0.042, 0x161210, 6, 4);
    // Gracefully curved ivory tusks sweeping down, forward, and gently up
    loftTubeColor(
      eyeTuskCh,
      [
        [side * 0.24, -0.22, 0.42],
        [side * 0.27, -0.44, 0.72],
        [side * 0.28, -0.48, 1.06],
        [side * 0.25, -0.36, 1.32],
        [side * 0.21, -0.20, 1.48],
      ],
      [0.088, 0.076, 0.060, 0.040, 0.012],
      [0xe4d8be, 0xf0e8d4, 0xf7f2e4, 0xfbf8ee, 0xffffff],
      8,
      0.92
    );
  }

  // Sculpted smaller Asian elephant ears with warm slate interior & pale pinkish rim
  const buildEar = (side) => {
    const shape = new THREE.Shape();
    shape.moveTo(0, 0.34);
    shape.quadraticCurveTo(side * 0.40, 0.48, side * 0.64, 0.16);
    shape.quadraticCurveTo(side * 0.66, -0.22, side * 0.34, -0.48);
    shape.quadraticCurveTo(side * 0.06, -0.52, 0, -0.24);
    shape.closePath();
    const earGeo = new THREE.ExtrudeGeometry(shape, { depth: 0.055, bevelEnabled: true, bevelThickness: 0.02, bevelSize: 0.02, bevelSegments: 2 });
    earGeo.translate(0, 0, -0.028);
    const pos = earGeo.attributes.position;
    const cols = new Float32Array(pos.count * 3);
    const cTmp = new THREE.Color();
    for (let i = 0; i < pos.count; i++) {
      const dist = Math.hypot(pos.getX(i), pos.getY(i));
      cTmp.setHex(dist > 0.46 ? 0xcab0a6 : 0xeae4dc);
      cols[i * 3] = cTmp.r;
      cols[i * 3 + 1] = cTmp.g;
      cols[i * 3 + 2] = cTmp.b;
    }
    earGeo.setAttribute("color", new THREE.BufferAttribute(cols, 3));
    return earGeo;
  };

  // Curved multi-segment tapering Asian elephant trunk (on trunkPivot)
  const trunkCh = new MeshChunk("fauna", { withBend: false });
  loftTubeColor(
    trunkCh,
    [
      [0,  0.14, -0.10],
      [0, -0.16, 0.10],
      [0, -0.50, 0.18],
      [0, -0.84, 0.22],
      [0, -1.18, 0.26],
      [0, -1.48, 0.34],
      [0, -1.68, 0.46],
      [0, -1.74, 0.58],
    ],
    [0.34, 0.28, 0.23, 0.19, 0.16, 0.135, 0.115, 0.088],
    0xf2eee8,
    12,
    0.88
  );

  // Tufted tail
  const tailCh = new MeshChunk("fauna", { withBend: false });
  loftTubeColor(
    tailCh,
    [[0, 0, 0], [0, -0.35, -0.08], [0, -0.78, -0.10], [0, -1.04, -0.08]],
    [0.068, 0.052, 0.038, 0.028],
    [0x605b56, 0x5c5652, 0x544e4a, 0x26221e],
    6,
    0.86
  );
  tailCh.oval(0, -1.12, -0.08, 0.065, 0.125, 0.065, 0x241f1c, 6, 4);

  return {
    bodyGeo: bodyCh.buildGeometry(),
    nailsGeo: nailCh.buildGeometry(),
    headGeo: headCh.buildGeometry(),
    eyeTuskGeo: eyeTuskCh.buildGeometry(),
    earLGeo: buildEar(-1),
    earRGeo: buildEar(1),
    trunkGeo: trunkCh.buildGeometry(),
    tailGeo: tailCh.buildGeometry(),
  };
}

// =============================================================================
// 6. HUMped INDIAN ZEBU CATTLE (Bos indicus — authentic 5th-c BCE settlement fauna)
// =============================================================================
export function buildZebuGeometries() {
  const bodyCh = new MeshChunk("fauna", { withBend: false });
  // Barrel torso with high sloping rump & deep brisket
  loftBody(
    bodyCh,
    [
      { z: -0.92, y: 1.06, rx: 0.02, ry: 0.02, v: 0.00 },
      { z: -0.82, y: 1.04, rx: 0.26, ry: 0.28, v: 0.12 },
      { z: -0.45, y: 1.02, rx: 0.36, ry: 0.38, v: 0.36 },
      { z:  0.02, y: 0.99, rx: 0.38, ry: 0.40, v: 0.62 },
      { z:  0.42, y: 1.02, rx: 0.35, ry: 0.42, v: 0.84 },
      { z:  0.68, y: 1.00, rx: 0.24, ry: 0.32, v: 0.95 },
      { z:  0.76, y: 0.98, rx: 0.04, ry: 0.04, v: 1.00 },
    ],
    0xffffff,
    14
  );
  // Iconic prominent Zebu cervico-thoracic shoulder hump blended warmly into torso
  bodyCh.oval(0, 1.32, 0.36, 0.19, 0.29, 0.34, 0xf2ece2, 12, 8);
  // Pendulous pleated neck dewlap hanging beneath brisket
  loftTubeColor(
    bodyCh,
    [[0, 0.98, 0.68], [0, 0.72, 0.56], [0, 0.58, 0.34]],
    [0.085, 0.098, 0.055],
    [0xc8c0b4, 0xd6cec0, 0xdcd4c6],
    7,
    0.88
  );
  // 4 articulated bovine legs
  for (const side of [-1, 1]) {
    addQuadLeg(
      bodyCh,
      [
        [side * 0.21, 0.88, 0.46],
        [side * 0.21, 0.58, 0.42],
        [side * 0.21, 0.30, 0.46],
        [side * 0.21, 0.06, 0.46],
        [side * 0.21, 0.00, 0.48],
      ],
      [0.095, 0.068, 0.052, 0.044, 0.050],
      0xc8c0b4,
      0xb6aea2,
      0x2f2822,
      7
    );
    addQuadLeg(
      bodyCh,
      [
        [side * 0.22, 0.92, -0.56],
        [side * 0.22, 0.62, -0.54],
        [side * 0.22, 0.34, -0.68],
        [side * 0.22, 0.06, -0.64],
        [side * 0.22, 0.00, -0.62],
      ],
      [0.115, 0.076, 0.054, 0.044, 0.050],
      0xcbc3b8,
      0xb8b0a4,
      0x2f2822,
      7
    );
  }

  // Head + thick neck + drooping ears + lyre-curved pale horns
  const headCh = new MeshChunk("fauna", { withBend: false });
  loftTubeColor(
    headCh,
    [[0, 0.00, -0.02], [0, 0.08, 0.16], [0, 0.16, 0.34]],
    [0.24, 0.19, 0.16],
    [0xcac2b6, 0xd4ccc0, 0xdad2c4],
    10,
    0.88
  );
  loftBody(
    headCh,
    [
      { z: 0.26, y: 0.18, rx: 0.02, ry: 0.02, hex: 0xcbc3b6 },
      { z: 0.34, y: 0.20, rx: 0.145, ry: 0.145, hex: 0xd6cec2 },
      { z: 0.48, y: 0.14, rx: 0.12, ry: 0.115, hex: 0xe2dbd0 },
      { z: 0.62, y: 0.06, rx: 0.088, ry: 0.082, hex: 0xd2c9bc },
      { z: 0.69, y: 0.04, rx: 0.068, ry: 0.056, hex: 0x3b302a }, // moist dark muzzle pad
      { z: 0.72, y: 0.04, rx: 0.012, ry: 0.012, hex: 0x2c2420 },
    ],
    0xdad2c4,
    10
  );
  for (const side of [-1, 1]) {
    headCh.oval(side * 0.122, 0.195, 0.42, 0.020, 0.020, 0.020, 0x1a1412, 6, 4);
    // Soft drooping leaf-shaped Zebu ears
    loftTubeColor(
      headCh,
      [
        [side * 0.12, 0.22, 0.34],
        [side * 0.23, 0.16, 0.33],
        [side * 0.29, 0.08, 0.34],
      ],
      [0.042, 0.052, 0.014],
      [0xd8d0c4, 0xd0c6b8, 0xa89a8c],
      6,
      0.86
    );
    // Lyre-curved pale-grey dark-tipped horns
    loftTubeColor(
      headCh,
      [
        [side * 0.088, 0.29, 0.35],
        [side * 0.18, 0.38, 0.31],
        [side * 0.24, 0.50, 0.33],
        [side * 0.20, 0.61, 0.38],
      ],
      [0.032, 0.024, 0.016, 0.005],
      [0xcbc2b4, 0xb8ae9c, 0x5c5248, 0x2e2620],
      6,
      0.90
    );
  }

  const tailCh = new MeshChunk("fauna", { withBend: false });
  loftTubeColor(
    tailCh,
    [[0, 0, 0], [0, -0.26, -0.06], [0, -0.56, -0.07]],
    [0.036, 0.026, 0.018],
    [0xcac2b6, 0xb6aea2, 0x3b302a],
    5,
    0.88
  );
  tailCh.oval(0, -0.62, -0.07, 0.048, 0.095, 0.048, 0x2c241e, 6, 4);

  return {
    bodyGeo: bodyCh.buildGeometry(),
    headNeckGeo: headCh.buildGeometry(),
    tailGeo: tailCh.buildGeometry(),
  };
}

// =============================================================================
// 7. SOARING VULTURE (Gyps — broad cambered dihedral wings + fingered primaries)
// =============================================================================
export function buildVultureGeometry() {
  const pos = [];
  const pushTri = (a, b, c) => {
    pos.push(a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2]);
  };
  // Body + short wedge tail
  pushTri([0, 0, 0.48], [-0.10, 0, 0.14], [0.10, 0, 0.14]);
  pushTri([-0.10, 0, 0.14], [0, 0, -0.44], [0.10, 0, 0.14]);
  pushTri([-0.18, -0.02, -0.48], [0, 0, -0.22], [0.18, -0.02, -0.48]);

  // Broad dihedral wings + 4 splayed primary feathers on each tip
  for (const s of [-1, 1]) {
    pushTri([s * 0.08, 0, 0.24], [s * 0.72, 0.11, 0.18], [s * 0.72, 0.10, -0.24]);
    pushTri([s * 0.08, 0, 0.24], [s * 0.72, 0.10, -0.24], [s * 0.08, 0, -0.22]);
    // Outer wing hand
    pushTri([s * 0.72, 0.11, 0.18], [s * 1.18, 0.20, 0.08], [s * 1.12, 0.18, -0.18]);
    pushTri([s * 0.72, 0.11, 0.18], [s * 1.12, 0.18, -0.18], [s * 0.72, 0.10, -0.24]);
    // 4 slotted fingered primaries
    for (let f = 0; f < 4; f++) {
      const z0 = 0.07 - f * 0.075;
      const tipX = s * (1.42 - Math.abs(f - 1.2) * 0.08);
      const tipY = 0.26 - f * 0.015;
      const tipZ = z0 + (0.04 - f * 0.03);
      pushTri([s * 1.10, 0.18, z0 + 0.03], [tipX, tipY, tipZ], [s * 1.10, 0.18, z0 - 0.03]);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  geo.computeVertexNormals();
  return geo;
}
