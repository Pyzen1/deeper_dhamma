/**
 * Low-level 5th-century BCE Ancient Indian architectural geometry primitives.
 * Metric scale: 1 world unit ≈ 1 meter (avatar ≈ 1.75 m).
 *
 * Conventions:
 *   - Local frame: +Z is front facade, +X is right, +Y is up.
 *   - All roofs generate solid thick eaves (top + underside + gable caps) with outward CCW normals.
 *   - No glass panes: windows use recessed dark backing + carved wooden jala lattice grilles.
 */
import * as THREE from "three";

export function makeLocalFrame(cx, baseY, cz, yaw = 0) {
  const ca = Math.cos(yaw);
  const sa = Math.sin(yaw);
  return {
    cx,
    baseY,
    cz,
    yaw,
    toW(lx, ly, lz) {
      return [cx + lx * ca + lz * sa, baseY + ly, cz - lx * sa + lz * ca];
    },
    toW2(lx, lz) {
      return [cx + lx * ca + lz * sa, cz - lx * sa + lz * ca];
    },
    addBox(ch, lx, ly, lz, sx, sy, sz, hex, shade = 1.0, uvScale = 0.35, pitch = 0, roll = 0, localYaw = 0) {
      const [wx, wy, wz] = this.toW(lx, ly, lz);
      ch.addBox(wx, wy, wz, sx, sy, sz, yaw + localYaw, pitch, roll, hex, shade, uvScale);
    },
    /** Oriented cylinder / turned finial / jar / column helper along local Y. */
    addLathe(ch, lx, ly0, lz, profile, segs, hex, shadeBase = 1.0, uvU = 2.0, uvV = 0.5) {
      const base = ch.count;
      let accLen = 0;
      for (let i = 0; i < profile.length; i++) {
        const [r, py] = profile[i];
        if (i > 0) {
          const [pr, ppy] = profile[i - 1];
          accLen += Math.hypot(r - pr, py - ppy);
        }
        const row = ch.count;
        for (let s = 0; s <= segs; s++) {
          const a = (s / segs) * Math.PI * 2;
          const ca2 = Math.cos(a);
          const sa2 = Math.sin(a);
          const [wx, wy, wz] = this.toW(lx + ca2 * r, ly0 + py, lz + sa2 * r);
          const sh = shadeBase * (0.78 + 0.28 * (0.5 + 0.5 * ca2));
          ch.vertexUV(wx, wy, wz, hex, sh, (s / segs) * uvU, accLen * uvV);
        }
        if (i > 0) {
          const prev = row - (segs + 1);
          for (let s = 0; s < segs; s++) {
            const a = prev + s;
            const b = a + 1;
            const c = row + s;
            const d = c + 1;
            ch.ix.push(a, c, b, b, c, d);
          }
        }
      }
      return base;
    },
  };
}

/**
 * Samples terrain height across the building footprint (corners + edge midpoints + center)
 * so plinths sink cleanly past minY (zero floating corners on slopes).
 */
export function sampleFootprintGround(terrainField, cx, cz, halfW, halfD, yaw = 0) {
  const ca = Math.cos(yaw);
  const sa = Math.sin(yaw);
  const pts = [
    [0, 0],
    [-halfW, -halfD], [halfW, -halfD], [halfW, halfD], [-halfW, halfD],
    [0, -halfD], [0, halfD], [-halfW, 0], [halfW, 0],
  ];
  let minY = Infinity;
  let maxY = -Infinity;
  let sum = 0;
  for (const [lx, lz] of pts) {
    const wx = cx + lx * ca + lz * sa;
    const wz = cz - lx * sa + lz * ca;
    const y = terrainField.getTerrainHeight(wx, wz);
    if (y < minY) minY = y;
    if (y > maxY) maxY = y;
    sum += y;
  }
  const avgY = sum / pts.length;
  // Slight extra lift above maxY so sloping ground never pokes through plinths or well aprons
  const floorY = Math.max(avgY + 0.08, maxY - 0.14);
  return { minY, maxY, avgY, floorY, slopeSpan: maxY - minY };
}

/**
 * Adds a grounded stepped brick/earth foundation plinth (jagati) extending down below minY.
 * `stepSides` lists local directions where sopana entrance steps project (e.g. ["+z"]).
 */
export function addSteppedPlinth(chBrick, frame, w, d, plinthH, sinkDepth = 1.0, stepSides = ["+z"], stepWidth = 2.0, hex = 0xf4d8c0) {
  const totalH = plinthH + sinkDepth;
  const lowerH = totalH - 0.22;
  const lowerCy = (plinthH - 0.22 - sinkDepth) * 0.5;
  // Lower wider battered footing (y: -sinkDepth .. plinthH - 0.22)
  frame.addBox(chBrick, 0, lowerCy, 0, w + 0.36, lowerH, d + 0.36, hex, 0.90, 0.38);
  // Crisp non-overlapping upper deck band (y: plinthH - 0.22 .. plinthH - 0.06)
  frame.addBox(chBrick, 0, plinthH - 0.14, 0, w + 0.12, 0.16, d + 0.12, hex, 1.02, 0.42);
  // Non-overlapping coping lip (y: plinthH - 0.06 .. plinthH + 0.02)
  frame.addBox(chBrick, 0, plinthH - 0.02, 0, w + 0.22, 0.08, d + 0.22, 0xffeedc, 1.05, 0.45);

  const stepCount = Math.max(2, Math.min(4, Math.ceil(plinthH / 0.22)));
  const stepRise = plinthH / stepCount;
  const stepRun = 0.34;
  for (const side of stepSides) {
    for (let s = 0; s < stepCount; s++) {
      const sh = stepRise * (stepCount - s) + sinkDepth * 0.55;
      const sy = stepRise * (stepCount - s) * 0.5 - sinkDepth * 0.275;
      const out = (s + 0.5) * stepRun + 0.12;
      if (side === "+z") {
        frame.addBox(chBrick, 0, sy, d * 0.5 + out, stepWidth, sh, stepRun + 0.06, hex, 0.96 + s * 0.02, 0.45);
      } else if (side === "-z") {
        frame.addBox(chBrick, 0, sy, -d * 0.5 - out, stepWidth, sh, stepRun + 0.06, hex, 0.96 + s * 0.02, 0.45);
      } else if (side === "+x") {
        frame.addBox(chBrick, w * 0.5 + out, sy, 0, stepRun + 0.06, sh, stepWidth, hex, 0.96 + s * 0.02, 0.45);
      } else if (side === "-x") {
        frame.addBox(chBrick, -w * 0.5 - out, sy, 0, stepRun + 0.06, sh, stepWidth, hex, 0.96 + s * 0.02, 0.45);
      }
    }
    // Low cheek-walls flanking entrance stairs
    for (const sgn of [-1, 1]) {
      const cheekLen = stepCount * stepRun + 0.22;
      const cheekH = plinthH * 0.72 + sinkDepth * 0.45;
      const cheekY = plinthH * 0.36 - sinkDepth * 0.225;
      if (side === "+z") {
        frame.addBox(chBrick, sgn * (stepWidth * 0.5 + 0.12), cheekY, d * 0.5 + cheekLen * 0.5, 0.22, cheekH, cheekLen, 0xf8e0c6, 1.0, 0.45);
      } else if (side === "-z") {
        frame.addBox(chBrick, sgn * (stepWidth * 0.5 + 0.12), cheekY, -d * 0.5 - cheekLen * 0.5, 0.22, cheekH, cheekLen, 0xf8e0c6, 1.0, 0.45);
      }
    }
  }
}

/**
 * Adds a square/chamfered seasoned teak post on a brick base pad with optional 2-way corbel bracket.
 */
export function addTimberColumn(chTimber, chBrick, frame, lx, ly0, lz, h, r = 0.12, withBracket = true, hex = 0xd6b08a) {
  // Small brick base pad
  frame.addBox(chBrick, lx, ly0 + 0.09, lz, r * 3.1, 0.18, r * 3.1, 0xf2d4b8, 0.98, 0.5);
  // Shaft
  frame.addBox(chTimber, lx, ly0 + 0.18 + (h - 0.18) * 0.5, lz, r * 1.9, h - 0.18, r * 1.9, hex, 1.0, 0.45);
  // Base molding collar
  frame.addBox(chTimber, lx, ly0 + 0.23, lz, r * 2.3, 0.11, r * 2.3, 0xc49c76, 0.96, 0.5);
  if (withBracket) {
    // Stepped Sanchi-style corbel bracket capital
    frame.addBox(chTimber, lx, ly0 + h - 0.24, lz, r * 2.6, 0.12, r * 2.6, 0xe4bf96, 1.06, 0.5);
    frame.addBox(chTimber, lx, ly0 + h - 0.11, lz, r * 5.2, 0.16, r * 2.2, 0xd0a880, 1.0, 0.48);
    frame.addBox(chTimber, lx, ly0 + h - 0.11, lz, r * 2.2, 0.16, r * 5.2, 0xd0a880, 1.0, 0.48);
  }
}

/**
 * Adds an authentic Early Historic Buddhist wooden vedika railing between local (x0,z0) and (x1,z1):
 * square vertical thabha posts, 3 horizontal suci rails, rounded usnisa coping beam.
 * Optional `y1` slopes rails smoothly across uneven ground; `sinkCurb` grounds the base below soil.
 */
export function addVedikaSegment(chTimber, frame, x0, z0, x1, z1, y0 = 0, h = 1.22, hex = 0xe2bc92, y1 = y0, chBrick = null, sinkCurb = 0.0) {
  const dx = x1 - x0;
  const dz = z1 - z0;
  const dy = y1 - y0;
  const len = Math.hypot(dx, dz);
  if (len < 0.25) return;
  const localYaw = Math.atan2(-dz, dx);
  const slopeRoll = Math.atan2(dy, len);
  const beamLen = Math.hypot(len, dy);
  const bays = Math.max(1, Math.round(len / 1.05));
  const mx = (x0 + x1) * 0.5;
  const mz = (z0 + z1) * 0.5;
  const my = (y0 + y1) * 0.5;

  // Optional grounded brick sleeper curb under sacred enclosure rails
  if (chBrick && sinkCurb > 0.05) {
    frame.addBox(chBrick, mx, my + 0.02 - sinkCurb * 0.5, mz, beamLen + 0.22, sinkCurb + 0.14, 0.28, 0xf2d4b8, 0.94, 0.45, 0, slopeRoll, localYaw);
  }

  // Bottom plinth sleeper rail
  frame.addBox(chTimber, mx, my + 0.08, mz, beamLen + 0.14, 0.14, 0.20, hex, 0.90, 0.45, 0, slopeRoll, localYaw);
  // Three horizontal suci lenticular crossbars
  for (const frac of [0.30, 0.54, 0.77]) {
    frame.addBox(chTimber, mx, my + h * frac, mz, beamLen + 0.08, 0.11, 0.11, hex, 1.02, 0.5, 0, slopeRoll, localYaw);
  }
  // Top rounded usnisa coping rail
  frame.addBox(chTimber, mx, my + h - 0.06, mz, beamLen + 0.20, 0.15, 0.23, 0xf6d4aa, 1.08, 0.45, 0, slopeRoll, localYaw);

  // Vertical thabha posts seated at interpolated ground height
  for (let i = 0; i <= bays; i++) {
    const f = i / bays;
    const px = x0 + dx * f;
    const pz = z0 + dz * f;
    const py = y0 + dy * f;
    frame.addBox(chTimber, px, py + h * 0.5 - sinkCurb * 0.2, pz, 0.20, h + 0.06 + sinkCurb * 0.4, 0.20, 0xd0a67c, 0.96, 0.5, 0, 0, localYaw);
  }
}

/**
 * Adds a dark recessed doorway sized generously for the 1.75 m monk avatar (default 1.25 × 2.18 m),
 * with projecting teak jambs, stepped lintel, and brick threshold.
 */
export function addRecessedDoorway(chTimber, chDark, chBrick, frame, lx, ly0, lz, w = 1.26, h = 2.18, faceSign = 1) {
  const zOut = lz + faceSign * 0.08;
  // Dark interior recess (never glass)
  frame.addBox(chDark, lx, ly0 + h * 0.5, lz + faceSign * 0.02, w, h, 0.08, 0x261d17, 0.85, 0.5);
  // Threshold sill
  frame.addBox(chBrick, lx, ly0 + 0.05, zOut + faceSign * 0.06, w + 0.42, 0.10, 0.30, 0xf4d6b8, 0.98, 0.5);
  // Side teak jambs
  for (const s of [-1, 1]) {
    frame.addBox(chTimber, lx + s * (w * 0.5 + 0.08), ly0 + h * 0.5, zOut, 0.18, h + 0.08, 0.22, 0xc8a078, 0.98, 0.5);
  }
  // Double-stepped carved lintel beam with projecting ears
  frame.addBox(chTimber, lx, ly0 + h + 0.08, zOut + faceSign * 0.02, w + 0.58, 0.18, 0.26, 0xd6b086, 1.04, 0.45);
  frame.addBox(chTimber, lx, ly0 + h + 0.22, zOut + faceSign * 0.04, w + 0.34, 0.12, 0.22, 0xe8c49a, 1.08, 0.48);
  // Half-open inner wooden door leaves
  for (const s of [-1, 1]) {
    frame.addBox(chTimber, lx + s * (w * 0.37), ly0 + h * 0.48, lz + faceSign * 0.05, w * 0.23, h - 0.10, 0.07, 0xa8825e, 0.86, 0.5);
  }
}

/**
 * Adds a carved wooden jala lattice window (zero glass) set against a dark interior recess.
 * `face` is "+z", "-z", "+x", or "-x".
 */
export function addLatticeWindow(chTimber, chDark, frame, lx, ly, lz, w = 0.92, h = 0.84, face = "+z") {
  const isZ = face === "+z" || face === "-z";
  const sgn = face === "+z" || face === "+x" ? 1 : -1;
  const rot = isZ ? 0 : Math.PI * 0.5;
  const ox = isZ ? 0 : sgn * 0.05;
  const oz = isZ ? sgn * 0.05 : 0;

  // Dark backing
  frame.addBox(chDark, lx + ox * 0.35, ly, lz + oz * 0.35, w, h, 0.07, 0x241b15, 0.8, 0.5, 0, 0, rot);
  // Outer frame
  const bx = isZ ? 0 : sgn * 0.09;
  const bz = isZ ? sgn * 0.09 : 0;
  frame.addBox(chTimber, lx + bx, ly + h * 0.5, lz + bz, w + 0.24, 0.12, 0.18, 0xd4ae86, 1.04, 0.5, 0, 0, rot);
  frame.addBox(chTimber, lx + bx, ly - h * 0.5, lz + bz, w + 0.28, 0.13, 0.22, 0xc8a078, 0.96, 0.5, 0, 0, rot);
  for (const s of [-1, 1]) {
    const sx = isZ ? s * (w * 0.5 + 0.05) : bx;
    const sz = isZ ? bz : -s * (w * 0.5 + 0.05);
    frame.addBox(chTimber, lx + sx, ly, lz + sz, 0.11, h + 0.04, 0.16, 0xd4ae86, 0.98, 0.5, 0, 0, rot);
  }
  // Vertical & horizontal wooden jala lattice bars
  for (let i = -1; i <= 1; i++) {
    const gx = isZ ? i * (w * 0.26) : bx * 0.85;
    const gz = isZ ? bz * 0.85 : -i * (w * 0.26);
    frame.addBox(chTimber, lx + gx, ly, lz + gz, 0.05, h - 0.06, 0.07, 0xe8c49a, 1.04, 0.5, 0, 0, rot);
  }
  frame.addBox(chTimber, lx + bx * 0.85, ly, lz + bz * 0.85, w - 0.06, 0.05, 0.07, 0xe8c49a, 1.04, 0.5, 0, 0, rot);
  // Projecting wooden rain drip hood above window
  frame.addBox(chTimber, lx + bx * 2.1, ly + h * 0.5 + 0.13, lz + bz * 2.1, w + 0.36, 0.08, 0.34, 0xbc946e, 1.02, 0.5, sgn * 0.22, 0, rot);
}

/**
 * Adds a Sanchi-style corbel-bracketed overhanging timber balcony wrapped with a mini vedika rail.
 */
export function addOverhangingBalcony(chTimber, frame, lx, ly, lz, w = 3.2, proj = 1.05, faceSign = 1) {
  const zMid = lz + faceSign * (proj * 0.5);
  // Floor deck slab
  frame.addBox(chTimber, lx, ly, zMid, w, 0.16, proj + 0.14, 0xd8b48c, 0.98, 0.42);
  // Supporting curved/stepped corbel brackets underneath
  const bCount = Math.max(2, Math.round(w / 1.15) + 1);
  for (let i = 0; i < bCount; i++) {
    const f = bCount === 1 ? 0 : (i / (bCount - 1) - 0.5);
    const bx = lx + f * (w - 0.36);
    frame.addBox(chTimber, bx, ly - 0.22, lz + faceSign * (proj * 0.34), 0.14, 0.28, proj * 0.72, 0xc29870, 0.90, 0.5);
    frame.addBox(chTimber, bx, ly - 0.40, lz + faceSign * (proj * 0.16), 0.14, 0.24, proj * 0.36, 0xb28860, 0.84, 0.5);
  }
  // Mini vedika railing enclosing front & sides
  const zFront = lz + faceSign * (proj - 0.06);
  addVedikaSegment(chTimber, frame, lx - w * 0.48, zFront, lx + w * 0.48, zFront, ly + 0.08, 0.84, 0xe8c49a);
  addVedikaSegment(chTimber, frame, lx - w * 0.48, lz, lx - w * 0.48, zFront, ly + 0.08, 0.84, 0xe0ba90);
  addVedikaSegment(chTimber, frame, lx + w * 0.48, lz, lx + w * 0.48, zFront, ly + 0.08, 0.84, 0xe0ba90);
}

/**
 * Adds a smooth Ancient Indian barrel-vaulted (sala / chaitya) roof running along local X,
 * complete with solid underside ceiling, projecting timber eave rafters, ridge beam,
 * terracotta kalasa finials, and horseshoe gavaksa / kudu arched gable dormers at both ends.
 */
export function addBarrelVaultRoof(
  chRoof,
  chTimber,
  chDark,
  frame,
  w,
  d,
  wallTopY,
  ridgeH = 2.55,
  overhang = 0.65,
  { roofHex = 0xffe4cc, finials = 3, withGavaksa = true, segArc = 10, ribStep = 0.0 } = {}
) {
  const halfL = w * 0.5 + overhang;
  const halfS = d * 0.5 + overhang;
  const thick = 0.18;
  const xSegs = 2;

  // Profile curve: authentic slightly pinched wooden-rib sala barrel vault
  const profilePt = (t) => {
    const ang = t * Math.PI; // 0 (back -Z) -> PI/2 (top) -> PI (front +Z)
    const flare = 1.0 + 0.07 * Math.pow(Math.abs(Math.cos(ang)), 2.2);
    const lz = -Math.cos(ang) * halfS * flare;
    const ly = wallTopY + ridgeH * Math.pow(Math.max(0, Math.sin(ang)), 0.78);
    return [lz, ly];
  };

  // Top curved tile shell (outward CCW normals: +Z x +X = +Y)
  const topStart = chRoof.count;
  for (let ix = 0; ix <= xSegs; ix++) {
    const lx = -halfL + (ix / xSegs) * (halfL * 2);
    const u = (ix / xSegs) * ((halfL * 2) * 0.42);
    for (let it = 0; it <= segArc; it++) {
      const t = it / segArc;
      const [lz, ly] = profilePt(t);
      const [wx, wy, wz] = frame.toW(lx, ly, lz);
      const shade = 0.78 + 0.30 * Math.sin(t * Math.PI);
      chRoof.vertexUV(wx, wy, wz, roofHex, shade, u, t * (halfS * 0.85));
    }
    if (ix > 0) {
      const prev = topStart + (ix - 1) * (segArc + 1);
      const curr = topStart + ix * (segArc + 1);
      for (let it = 0; it < segArc; it++) {
        const a = prev + it;
        const b = a + 1;
        const c = curr + it;
        const dIdx = c + 1;
        chRoof.ix.push(a, b, c, b, dIdx, c);
      }
    }
  }

  // Solid dark-wood underside ceiling (inward normals flipped so eaves never vanish)
  const botStart = chTimber.count;
  for (let ix = 0; ix <= xSegs; ix++) {
    const lx = -halfL + (ix / xSegs) * (halfL * 2);
    const u = (ix / xSegs) * ((halfL * 2) * 0.42);
    for (let it = 0; it <= segArc; it++) {
      const t = it / segArc;
      const [lz, ly] = profilePt(t);
      const [wx, wy, wz] = frame.toW(lx, ly - thick, lz * 0.975);
      chTimber.vertexUV(wx, wy, wz, 0xb8906a, 0.74, u, t * (halfS * 0.55));
    }
    if (ix > 0) {
      const prev = botStart + (ix - 1) * (segArc + 1);
      const curr = botStart + ix * (segArc + 1);
      for (let it = 0; it < segArc; it++) {
        const a = prev + it;
        const b = a + 1;
        const c = curr + it;
        const dIdx = c + 1;
        chTimber.ix.push(a, c, b, b, c, dIdx);
      }
    }
  }

  // Eave fascia boards along front & back edges
  for (const sgn of [-1, 1]) {
    frame.addBox(chTimber, 0, wallTopY - 0.06, sgn * halfS * 1.05, halfL * 2 + 0.08, 0.22, 0.14, 0xc29870, 0.94, 0.45);
    // Projecting curved timber rafter tails beneath eaves
    const rCount = Math.max(4, Math.round((halfL * 2) / 0.92));
    for (let i = 0; i <= rCount; i++) {
      const rx = -halfL + 0.16 + (i / rCount) * (halfL * 2 - 0.32);
      frame.addBox(chTimber, rx, wallTopY - 0.14, sgn * (d * 0.5 + overhang * 0.52), 0.10, 0.11, overhang * 1.12, 0xd4aa82, 0.92, 0.5);
    }
  }

  // Solid gable end panels & horseshoe gavaksa / kudu arched gable frames at lx = ±halfL
  for (const endSgn of [-1, 1]) {
    const gx = endSgn * (halfL - 0.04);
    const centerIdx = chDark.count;
    const [wcx, wcy, wcz] = frame.toW(gx, wallTopY, 0);
    chDark.vertexUV(wcx, wcy, wcz, 0x2b2019, 0.72, 0.5, 0);
    for (let it = 0; it <= segArc; it++) {
      const t = it / segArc;
      const [lz, ly] = profilePt(t);
      const [wx, wy, wz] = frame.toW(gx, ly - 0.06, lz * 0.95);
      chDark.vertexUV(wx, wy, wz, 0x2b2019, 0.78 + 0.14 * Math.sin(t * Math.PI), t, (ly - wallTopY) * 0.4);
    }
    for (let it = 0; it < segArc; it++) {
      const p1 = centerIdx + 1 + it;
      const p2 = p1 + 1;
      // Normal points toward +X when endSgn > 0, -X when endSgn < 0
      if (endSgn > 0) chDark.ix.push(centerIdx, p1, p2);
      else chDark.ix.push(centerIdx, p2, p1);
    }

    // Thick projecting curved wooden bargeboard rim hugging the vault arch
    for (let it = 0; it < segArc; it++) {
      const [z0, y0] = profilePt(it / segArc);
      const [z1, y1] = profilePt((it + 1) / segArc);
      const dz = z1 - z0;
      const dy = y1 - y0;
      const segLen = Math.hypot(dz, dy) + 0.06;
      const roll = Math.atan2(dy, dz);
      frame.addBox(
        chTimber,
        endSgn * (halfL + 0.03),
        (y0 + y1) * 0.5 - 0.04,
        (z0 + z1) * 0.5,
        0.18,
        0.22,
        segLen,
        0xe4bc92,
        1.04,
        0.45,
        -roll,
        0
      );
    }

    if (withGavaksa) {
      // Iconic horizontal tie-beam across gable + radiating wooden chaitya lattice ribs
      frame.addBox(chTimber, endSgn * (halfL + 0.05), wallTopY + 0.04, 0, 0.22, 0.18, halfS * 2.02, 0xd4aa82, 1.0, 0.45);
      // Central king-post & side struts forming authentic wooden jala gable window
      frame.addBox(chTimber, endSgn * (halfL + 0.02), wallTopY + ridgeH * 0.45, 0, 0.12, ridgeH * 0.88, 0.12, 0xe8c49a, 1.02, 0.5);
      for (const sgn of [-1, 1]) {
        frame.addBox(chTimber, endSgn * (halfL + 0.02), wallTopY + ridgeH * 0.34, sgn * halfS * 0.36, 0.10, ridgeH * 0.62, 0.10, 0xe8c49a, 0.96, 0.5);
      }
      // Curved horseshoe inner arch trim framing the dark recess
      const innerR = Math.min(halfS * 0.56, ridgeH * 0.72);
      const archSegs = 6;
      for (let i = 0; i < archSegs; i++) {
        const a0 = -0.25 + (i / archSegs) * (Math.PI + 0.5);
        const a1 = -0.25 + ((i + 1) / archSegs) * (Math.PI + 0.5);
        const az0 = -Math.cos(a0) * innerR;
        const ay0 = wallTopY + 0.42 + Math.sin(a0) * innerR * 0.92;
        const az1 = -Math.cos(a1) * innerR;
        const ay1 = wallTopY + 0.42 + Math.sin(a1) * innerR * 0.92;
        const len = Math.hypot(az1 - az0, ay1 - ay0) + 0.04;
        const ang = Math.atan2(ay1 - ay0, az1 - az0);
        frame.addBox(chTimber, endSgn * (halfL + 0.07), (ay0 + ay1) * 0.5, (az0 + az1) * 0.5, 0.12, 0.12, len, 0xf8d8b0, 1.08, 0.5, -ang, 0);
      }
    }
  }

  // Optional intermediate decorative timber roof ribs on grand halls
  if (ribStep > 0) {
    const count = Math.max(1, Math.floor((halfL * 1.8) / ribStep));
    for (let i = 1; i < count; i++) {
      const rx = -halfL + (i / count) * (halfL * 2);
      frame.addBox(chTimber, rx, wallTopY + ridgeH - 0.02, 0, 0.14, 0.12, 0.24, 0xd4aa82, 1.0, 0.5);
    }
  }

  // Terracotta ridge beam + kalasa (pot-shaped) finials
  frame.addBox(chRoof, 0, wallTopY + ridgeH + 0.08, 0, halfL * 2 + 0.22, 0.20, 0.34, 0xf2ccb0, 1.04, 0.45);
  if (finials > 0) {
    const finialProfile = [
      [0.14, 0.0],
      [0.16, 0.10],
      [0.09, 0.20],
      [0.18, 0.34],
      [0.14, 0.48],
      [0.06, 0.58],
      [0.02, 0.72],
    ];
    for (let i = 0; i < finials; i++) {
      const fx = finials === 1 ? 0 : (-halfL * 0.72 + (i / (finials - 1)) * (halfL * 1.44));
      frame.addLathe(chRoof, fx, wallTopY + ridgeH + 0.16, 0, finialProfile, 8, 0xffe4c4, 1.08, 1.5, 0.8);
    }
  }
}

/**
 * Adds a thick, flared 4-sided hipped reed-thatch roof with solid underside,
 * woven ridge cap, and projecting wooden eave fascia.
 */
export function addHippedThatchRoof(
  chThatch,
  chTimber,
  frame,
  w,
  d,
  wallTopY,
  ridgeH = 1.65,
  overhang = 0.72,
  hex = 0xf4e4c4
) {
  const hw = w * 0.5 + overhang;
  const hd = d * 0.5 + overhang;
  const ridgeHalf = Math.max(0.25, (w - d) * 0.5 + 0.25);
  const thick = 0.16;

  // Build outward-facing 4 slopes (2 trapezoids front/back, 2 triangles left/right)
  const addQuad = (ch, p0, p1, p2, p3, color, shade, uScale = 0.5, vScale = 0.5) => {
    const b = ch.count;
    const pts = [p0, p1, p2, p3];
    const uvs = [[0, 0], [uScale, 0], [uScale * 0.85, vScale], [uScale * 0.15, vScale]];
    for (let i = 0; i < 4; i++) {
      const [wx, wy, wz] = frame.toW(pts[i][0], pts[i][1], pts[i][2]);
      ch.vertexUV(wx, wy, wz, color, shade, uvs[i][0], uvs[i][1]);
    }
    ch.ix.push(b, b + 1, b + 2, b, b + 2, b + 3);
  };
  const addTri = (ch, p0, p1, p2, color, shade, uScale = 0.5, vScale = 0.5) => {
    const b = ch.count;
    const pts = [p0, p1, p2];
    const uvs = [[0, 0], [uScale, 0], [uScale * 0.5, vScale]];
    for (let i = 0; i < 3; i++) {
      const [wx, wy, wz] = frame.toW(pts[i][0], pts[i][1], pts[i][2]);
      ch.vertexUV(wx, wy, wz, color, shade, uvs[i][0], uvs[i][1]);
    }
    ch.ix.push(b, b + 1, b + 2);
  };

  // Eave skirt lip (thick woven reed edge)
  const eaveH = wallTopY;
  const rTop = wallTopY + ridgeH;
  const rL = [-ridgeHalf, rTop, 0];
  const rR = [ridgeHalf, rTop, 0];
  const fl = [-hw, eaveH, hd];
  const fr = [hw, eaveH, hd];
  const br = [hw, eaveH, -hd];
  const bl = [-hw, eaveH, -hd];

  // Top slopes (outward CCW)
  addQuad(chThatch, fl, fr, rR, rL, hex, 1.04, hw * 1.1, hd * 0.9); // Front (+Z)
  addQuad(chThatch, br, bl, rL, rR, hex, 0.88, hw * 1.1, hd * 0.9); // Back (-Z)
  addTri(chThatch, fr, br, rR, hex, 0.96, hd * 1.1, hw * 0.85);      // Right (+X)
  addTri(chThatch, bl, fl, rL, hex, 0.82, hd * 1.1, hw * 0.85);      // Left (-X)

  // Solid underside shadow shell (flipped CCW)
  const flB = [-hw, eaveH - thick, hd];
  const frB = [hw, eaveH - thick, hd];
  const brB = [hw, eaveH - thick, -hd];
  const blB = [-hw, eaveH - thick, -hd];
  const rLB = [-ridgeHalf, rTop - thick, 0];
  const rRB = [ridgeHalf, rTop - thick, 0];
  addQuad(chTimber, frB, flB, rLB, rRB, 0xc29870, 0.65, hw, hd);
  addQuad(chTimber, blB, brB, rRB, rLB, 0xc29870, 0.62, hw, hd);
  addTri(chTimber, brB, frB, rRB, 0xc29870, 0.62, hd, hw);
  addTri(chTimber, flB, blB, rLB, 0xc29870, 0.60, hd, hw);

  // Thick reed drip-edge fascia band around perimeter
  for (const sgn of [-1, 1]) {
    frame.addBox(chThatch, 0, eaveH - thick * 0.5, sgn * (hd - 0.04), hw * 2.02, thick + 0.06, 0.14, 0xdcc49a, 0.86, 0.6);
    frame.addBox(chThatch, sgn * (hw - 0.04), eaveH - thick * 0.5, 0, 0.14, thick + 0.06, hd * 2.02, 0xdcc49a, 0.84, 0.6);
  }

  // Braided reed ridge cap beam
  frame.addBox(chThatch, 0, rTop + 0.08, 0, ridgeHalf * 2 + 0.34, 0.22, 0.32, 0xd4ba88, 0.96, 0.55);
}

/**
 * Builds a single continuous terrain-following extruded rectangular wall band from (x0, z0) to (x1, z1)
 * with zero segment-to-segment overlap and continuous distance-based UVs (eliminates Z-fighting and mortar seams).
 */
export function addLoftedWallBand(
  ch,
  terrainField,
  x0,
  z0,
  x1,
  z1,
  hw,
  yBotRel,
  yTopRel,
  hex,
  shadeBase = 1.0,
  uvScale = 0.36,
  segTargetLen = 4.8,
  sinkExtra = 0.0
) {
  const dx = x1 - x0;
  const dz = z1 - z0;
  const totalLen = Math.hypot(dx, dz);
  if (totalLen < 0.05) return;

  const ux = dx / totalLen;
  const uz = dz / totalLen;
  // Right normal R such that R x T = +Y (outward CCW faces)
  const rx = -uz;
  const rz = ux;

  const segs = Math.max(1, Math.round(totalLen / segTargetLen));
  const stations = [];
  for (let i = 0; i <= segs; i++) {
    const f = i / segs;
    const dist = f * totalLen;
    const px = x0 + dx * f;
    const pz = z0 + dz * f;
    const gy = terrainField.getTerrainHeight(px, pz);
    stations.push({
      dist,
      lx: px - rx * hw,
      lz: pz - rz * hw,
      rx: px + rx * hw,
      rz: pz + rz * hw,
      yBot: gy + yBotRel - sinkExtra,
      yTop: gy + yTopRel,
    });
  }

  const pushQuad = (p0, p1, p2, p3, u0, v0, u1, v1, u2, v2, u3, v3, shade) => {
    const b = ch.count;
    ch.vertexUV(p0[0], p0[1], p0[2], hex, shade, u0, v0);
    ch.vertexUV(p1[0], p1[1], p1[2], hex, shade, u1, v1);
    ch.vertexUV(p2[0], p2[1], p2[2], hex, shade, u2, v2);
    ch.vertexUV(p3[0], p3[1], p3[2], hex, shade, u3, v3);
    ch.ix.push(b, b + 1, b + 2, b, b + 2, b + 3);
  };

  const thick = hw * 2;
  for (let i = 0; i < segs; i++) {
    const s0 = stations[i];
    const s1 = stations[i + 1];
    const u0 = s0.dist * uvScale;
    const u1 = s1.dist * uvScale;
    const vB0 = s0.yBot * uvScale;
    const vT0 = s0.yTop * uvScale;
    const vB1 = s1.yBot * uvScale;
    const vT1 = s1.yTop * uvScale;

    // +R side (shade * 0.98)
    pushQuad(
      [s0.rx, s0.yBot, s0.rz],
      [s1.rx, s1.yBot, s1.rz],
      [s1.rx, s1.yTop, s1.rz],
      [s0.rx, s0.yTop, s0.rz],
      u0, vB0, u1, vB1, u1, vT1, u0, vT0,
      shadeBase * 0.98
    );
    // -R side (shade * 0.78)
    pushQuad(
      [s1.lx, s1.yBot, s1.lz],
      [s0.lx, s0.yBot, s0.lz],
      [s0.lx, s0.yTop, s0.lz],
      [s1.lx, s1.yTop, s1.lz],
      u1, vB1, u0, vB0, u0, vT0, u1, vT1,
      shadeBase * 0.78
    );
    // Top face (shade * 1.12)
    pushQuad(
      [s0.rx, s0.yTop, s0.rz],
      [s1.rx, s1.yTop, s1.rz],
      [s1.lx, s1.yTop, s1.lz],
      [s0.lx, s0.yTop, s0.lz],
      u0, 0, u1, 0, u1, thick * uvScale, u0, thick * uvScale,
      shadeBase * 1.12
    );
  }

  // Start cap at i=0 (normal -T)
  const st0 = stations[0];
  pushQuad(
    [st0.lx, st0.yBot, st0.lz],
    [st0.rx, st0.yBot, st0.rz],
    [st0.rx, st0.yTop, st0.rz],
    [st0.lx, st0.yTop, st0.lz],
    0, st0.yBot * uvScale, thick * uvScale, st0.yBot * uvScale, thick * uvScale, st0.yTop * uvScale, 0, st0.yTop * uvScale,
    shadeBase * 0.86
  );
  // End cap at i=segs (normal +T)
  const st1 = stations[segs];
  pushQuad(
    [st1.rx, st1.yBot, st1.rz],
    [st1.lx, st1.yBot, st1.lz],
    [st1.lx, st1.yTop, st1.lz],
    [st1.rx, st1.yTop, st1.rz],
    0, st1.yBot * uvScale, thick * uvScale, st1.yBot * uvScale, thick * uvScale, st1.yTop * uvScale, 0, st1.yTop * uvScale,
    shadeBase * 0.86
  );
}

/**
 * Adds a simple ancient Indian terracotta ghata (round water pot) seated at (lx, ly0, lz).
 */
export function addTerracottaJar(chBrick, frame, lx, ly0, lz, scale = 1.0, hex = 0xf6d0b4) {
  const prof = [
    [0.11 * scale, 0.0],
    [0.24 * scale, 0.16 * scale],
    [0.27 * scale, 0.32 * scale],
    [0.18 * scale, 0.46 * scale],
    [0.11 * scale, 0.54 * scale],
    [0.15 * scale, 0.60 * scale],
  ];
  frame.addLathe(chBrick, lx, ly0, lz, prof, 9, hex, 1.02, 1.8, 1.1);
}
