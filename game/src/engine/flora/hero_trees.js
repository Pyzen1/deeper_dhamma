/**
 * Hero-grade procedural Ancient Indian tree species builders (11 species).
 * Retains sculpted 3D fluted/ringed/buttressed trunks, aerial prop roots, bamboo culms,
 * hanging mangoes, palm fruits, and ground blossom carpets — while replacing heavy
 * dark-underside 3D polygon leaves with luminous species-accurate alpha-cutout leaf-sprig
 * cards shaded with smooth per-tree spherical canopy normals.
 */
import { TAU, lerp, createRngHelpers } from "../math_utils.js";
import { alloR, alloSpan } from "./species_catalog.js";
import { addBillowingCardCluster } from "./foliage_cards.js";

export function createHeroTreeBuilders({ getChunk, getCardChunk, getTerrainHeight, trailField, rand, palettes, addBlossomCarpet }) {
  const { range, pick } = createRngHelpers(rand);
  const { greens, cardPalettes, palasaBloomPalette } = palettes;

  function addTrunkDetails(barkCh, floraCh, x, z, gy, baseR, trunkH, ph, vineTurns = 1) {
    const vPts = [];
    const vSteps = 9;
    const vStart = ph + range(0, 1.5);
    for (let s = 0; s <= vSteps; s++) {
      const f = s / vSteps;
      const a = vStart + f * TAU * vineTurns;
      const vr = baseR * (1.02 - f * 0.22);
      const vx = x + Math.cos(a) * vr;
      const vz = z + Math.sin(a) * vr;
      const vy = gy + 0.12 + f * trunkH * 0.85;
      vPts.push([vx, vy, vz]);
      if (s > 0 && s < vSteps) {
        const side = s % 2 === 0 ? 1 : -1;
        floraCh.leaf(vx, vy, vz, a + side * 1.15, 0.24, 0.11, -0.06, 0.04, pick(greens), 0.06, "round", rand, 2);
      }
    }
    floraCh.stalk(vPts, vPts.map(() => 0.024), 0x4b6e2f, 4, 0, 1.0, 0.4);

    const fBase = vStart + Math.PI * 0.85;
    for (let f = 0; f < 3; f++) {
      const fa = fBase + range(-0.45, 0.45);
      const frac = range(0.18, 0.56);
      const fr = baseR * (0.98 - frac * 0.22);
      const fx = x + Math.cos(fa) * fr;
      const fz = z + Math.sin(fa) * fr;
      const fy = gy + trunkH * frac;
      const fs = range(0.14, 0.24);
      floraCh.oval(fx, fy, fz, fs, fs * 0.22, fs * 0.82, 0xe4c8a4, 6, 2);
      floraCh.oval(fx, fy + 0.02, fz, fs * 0.84, fs * 0.18, fs * 0.72, 0xb86636, 6, 2);
    }
  }

  function addButtressRoots(barkCh, x, z, r, count, lenMin, lenMax, ph) {
    for (let k = 0; k < count; k++) {
      const a = (TAU * k) / count + ph + range(-0.18, 0.18);
      const ca = Math.cos(a);
      const sa = Math.sin(a);
      const rLen = r * range(lenMin, lenMax);
      const pts = [];
      for (let s = 0; s <= 4; s++) {
        const t = s / 4;
        const dist = r * 0.32 + rLen * Math.pow(t, 1.28);
        const px = x + ca * dist - sa * Math.sin(t * TAU) * r * 0.05;
        const pz = z + sa * dist + ca * Math.sin(t * TAU) * r * 0.05;
        const py = getTerrainHeight(px, pz) + r * (0.86 * Math.pow(1 - t, 2.6) - 0.08);
        pts.push([px, py, pz]);
      }
      barkCh.stalk(pts, [0.40, 0.31, 0.22, 0.13, 0.045].map((v) => v * r), 0xebd4b8, 6, 0, 1.6, 0.38);
      trailField.dab(pts[3][0], pts[3][2], r * 0.7, 1, 0.62);
    }
  }

  /**
   * Parameterized 3-order broadleaf tree builder (trunk -> buttresses -> limbs ->
   * optional secondary branches & twigs -> billowing alpha-cutout card canopy).
   */
  function addBroadleafTree(x, z, height, cfg, opts = {}) {
    const girth = opts.girth ?? 1.0;
    const foliage = opts.foliage ?? 1.0;
    const spread = opts.spread ?? 1.0;
    const barkCh = getChunk(x, z, "bark");
    const floraCh = getChunk(x, z, "flora");
    const cardCh = getCardChunk(x, z, cfg.cardKind);
    const gy = getTerrainHeight(x, z);
    const ph = rand() * TAU;

    const baseR = cfg.fixedBaseR ? cfg.fixedBaseR * girth : alloR(height, cfg.refH, cfg.refR, girth);
    const crownSpan = alloSpan(height, cfg.refH, spread);
    const boleH = height * range(cfg.boleMin, cfg.boleMax);
    const leafScale = Math.max(cfg.leafScaleMin, Math.min(cfg.leafScaleMax, 0.84 + foliage * 0.28));

    const swayX = cfg.tallSway ? range(-0.48, 0.48) : 0;
    const swayZ = cfg.tallSway ? range(-0.48, 0.48) : 0;
    const crownCenter = [x + swayX, gy + boleH + height * (cfg.crownCenterFrac ?? 0.34), z + swayZ, cfg.crownBiasY ?? 0.55];
    const flatRatio = cfg.flatRatio ?? 0.92;
    const cardPal = cfg.cardPal;

    const trunkPts = cfg.tallSway
      ? [
          [x, gy - 0.3, z],
          [x + swayX * 0.3, gy + boleH * 0.45, z + swayZ * 0.3],
          [x + swayX * 0.75, gy + boleH, z + swayZ * 0.75],
          [x + swayX, gy + height * 0.80, z + swayZ],
        ]
      : [
          [x, gy - cfg.rootSink, z],
          [x + range(-cfg.midWobble, cfg.midWobble), gy + boleH * cfg.midFrac, z + range(-cfg.midWobble, cfg.midWobble)],
          [x, gy + boleH, z],
        ];
    barkCh.flutedTrunk(trunkPts, cfg.trunkRadii.map((f) => baseR * f), cfg.barkHex, cfg.trunkSegs, cfg.fluteAmp, cfg.fluteFreq, ph, cfg.uvU, cfg.uvV);

    const rootCount = cfg.rootCountFn ? cfg.rootCountFn(girth) : Math.max(4, Math.round(4 + girth * 2));
    addButtressRoots(barkCh, x, z, baseR * (cfg.rootBaseMul ?? 1.0), rootCount, cfg.rootMin, cfg.rootMax, ph);
    if (cfg.vineTurns > 0) {
      addTrunkDetails(barkCh, floraCh, x + swayX * 0.2, z + swayZ * 0.2, gy, baseR * cfg.detailRMul, boleH, ph, cfg.vineTurns);
    }

    const limbs = cfg.limbCountFn ? cfg.limbCountFn(spread, foliage) : Math.max(4, Math.min(8, Math.round(5.8 * (0.78 + foliage * 0.25))));
    const tipSize = (cfg.tipCardSize ?? 2.35) * crownSpan * leafScale;
    const tipCount = Math.max(2, Math.round((cfg.tipCardCount ?? 2.6) * (0.75 + foliage * 0.35)));

    for (let b = 0; b < limbs; b++) {
      const ba = ph + (TAU * b) / limbs + range(-cfg.limbYawJit, cfg.limbYawJit);
      const startX = cfg.tallSway ? x + swayX * 0.8 : x;
      const startZ = cfg.tallSway ? z + swayZ * 0.8 : z;
      const startY = cfg.tallSway ? gy + boleH + (b / limbs) * (height * 0.28) : gy + boleH * cfg.limbStartFrac;
      const reach = range(cfg.reachMin, cfg.reachMax) * crownSpan;
      const ex = x + swayX + Math.cos(ba) * reach;
      const ez = z + swayZ + Math.sin(ba) * reach;
      const ey = (cfg.tallSway ? startY : gy + boleH) + height * range(cfg.riseMin, cfg.riseMax);

      barkCh.flutedTrunk(
        [[startX, startY, startZ], [(x + ex) * 0.5, (startY + ey) * 0.5 + cfg.midArch, (z + ez) * 0.5], [ex, ey, ez]],
        cfg.limbRadii.map((f) => baseR * f),
        cfg.limbHex,
        cfg.limbSegs,
        cfg.limbFlute,
        5,
        ph + b,
        cfg.limbUvU,
        cfg.limbUvV
      );

      if (cfg.secLevels === 0) {
        addBillowingCardCluster(cardCh, ex, ey + 0.35 * flatRatio, ez, tipSize * 1.15, Math.max(3, tipCount + 1), cardPal, rand, {
          flatRatio,
          crownCenter,
          bend: 0.28,
        });
        continue;
      }

      const secCount = cfg.secCountFn ? cfg.secCountFn(foliage) : 2;
      for (let s = 0; s < secCount; s++) {
        const sa = ba + (s - (secCount - 1) * 0.5) * cfg.secSpreadAng;
        const sLen = cfg.secLenFixed ? cfg.secLenFixed * spread : range(cfg.secLenMin, cfg.secLenMax) * crownSpan;
        const sx = ex + Math.cos(sa) * sLen;
        const sz = ez + Math.sin(sa) * sLen;
        const sy = ey + (cfg.secUseSpread ? range(cfg.secRiseMin, cfg.secRiseMax) : range(cfg.secRiseMin, cfg.secRiseMax) * crownSpan);
        barkCh.stalk([[ex, ey, ez], [sx, sy, sz]], cfg.secRadii(baseR), cfg.secHex, cfg.secSegs, 0, cfg.secUvU, cfg.secUvV);

        if (!cfg.hasTwigs) {
          addBillowingCardCluster(cardCh, sx, sy + 0.28 * flatRatio, sz, tipSize * 1.08, Math.max(3, tipCount), cardPal, rand, {
            flatRatio,
            crownCenter,
            bend: 0.28,
          });
          continue;
        }

        for (let tw = 0; tw < 2; tw++) {
          const ta = sa + (tw === 0 ? -0.48 : 0.48);
          const tLen = range(cfg.twigLenMin, cfg.twigLenMax) * crownSpan;
          const tx = sx + Math.cos(ta) * tLen;
          const tz = sz + Math.sin(ta) * tLen;
          const ty = sy + range(cfg.twigRiseMin, cfg.twigRiseMax);
          barkCh.stalk([[sx, sy, sz], [tx, ty, tz]], cfg.twigRadii, cfg.twigHex, 4, 0, 0.9, 0.4);
          addBillowingCardCluster(cardCh, tx, ty + 0.22 * flatRatio, tz, tipSize, tipCount, cardPal, rand, {
            flatRatio,
            crownCenter,
            bend: 0.28,
          });
          if (cfg.onTwigTip) cfg.onTwigTip(floraCh, tx, ty, tz, foliage);
        }
      }
    }

    const capY = cfg.capFromBole ? gy + boleH + height * cfg.capFrac : gy + height * cfg.capFrac;
    const capSize = (cfg.capCardSize ?? 3.15) * crownSpan * leafScale;
    const capCount = Math.max(4, Math.round((cfg.capCardCount ?? 5) * (0.78 + foliage * 0.30)));
    addBillowingCardCluster(cardCh, x + swayX, capY, z + swayZ, capSize, capCount, cardPal, rand, {
      flatRatio,
      crownCenter,
      bend: 0.30,
    });
    trailField.dab(x, z, height * cfg.aoFrac * spread, 1, cfg.aoStrength);
  }

  // --- Broadleaf species configured over addBroadleafTree ---
  function addSalaTree(x, z, height = 13.0, opts = {}) {
    addBroadleafTree(x, z, height, {
      refH: 13.0, refR: 0.68, boleMin: 0.46, boleMax: 0.58,
      tallSway: true, trunkRadii: [1.36, 0.82, 0.66, 0.32], barkHex: 0xf3e1ca,
      trunkSegs: 14, fluteAmp: 0.095, fluteFreq: 8, uvU: 3.4, uvV: 0.44,
      rootBaseMul: 1.15, rootCountFn: (g) => Math.max(4, Math.round(5 + g * 2)), rootMin: 1.35, rootMax: 2.25,
      vineTurns: 1.0, detailRMul: 0.82,
      leafScaleMin: 0.84, leafScaleMax: 1.24,
      limbCountFn: (_s, f) => Math.max(4, Math.min(8, Math.round(5.8 * (0.78 + f * 0.26)))),
      limbYawJit: 0.22, reachMin: 2.8, reachMax: 4.9, riseMin: 0.11, riseMax: 0.23, midArch: 0.3,
      limbRadii: [0.32, 0.19, 0.085], limbHex: 0xe8d0b5, limbSegs: 8, limbFlute: 0.045, limbUvU: 1.8, limbUvV: 0.38,
      secLevels: 1, secCountFn: (f) => (f > 0.85 ? 3 : 2), secSpreadAng: 0.58,
      secLenMin: 1.3, secLenMax: 2.4, secRiseMin: 0.4, secRiseMax: 1.8,
      secRadii: (r) => [r * 0.08, r * 0.038], secHex: 0xdec4a6, secSegs: 5, secUvU: 1.1, secUvV: 0.36,
      hasTwigs: true, twigLenMin: 0.55, twigLenMax: 1.15, twigRiseMin: 0.1, twigRiseMax: 0.42,
      twigRadii: [0.042, 0.016], twigHex: 0xd6ba9c,
      cardKind: "sala", cardPal: cardPalettes.sala, flatRatio: 0.90,
      tipCardSize: 2.55, tipCardCount: 2.5, capCardSize: 3.55, capCardCount: 5,
      crownCenterFrac: 0.30, capFrac: 0.86, aoFrac: 0.30, aoStrength: 0.72,
    }, opts);
  }

  function addMangoTree(x, z, height = 8.8, opts = {}) {
    addBroadleafTree(x, z, height, {
      refH: 9.0, refR: 0.66, boleMin: 0.24, boleMax: 0.33,
      rootSink: 0.25, midFrac: 0.55, midWobble: 0.18,
      trunkRadii: [1.26, 0.82, 0.66], barkHex: 0xf0dcc4,
      trunkSegs: 13, fluteAmp: 0.08, fluteFreq: 7, uvU: 3.2, uvV: 0.42,
      rootMin: 1.25, rootMax: 1.95, vineTurns: 0.85, detailRMul: 0.82,
      leafScaleMin: 0.84, leafScaleMax: 1.24,
      limbStartFrac: 0.92, limbYawJit: 0.22, reachMin: 2.7, reachMax: 4.3, riseMin: 0.22, riseMax: 0.44, midArch: 0,
      limbRadii: [0.32, 0.20, 0.085], limbHex: 0xe5ccb0, limbSegs: 8, limbFlute: 0.045, limbUvU: 1.8, limbUvV: 0.38,
      secLevels: 1, secCountFn: (f) => (f > 0.85 ? 3 : 2), secSpreadAng: 0.58,
      secLenMin: 1.3, secLenMax: 2.2, secRiseMin: -0.2, secRiseMax: 1.6,
      secRadii: (r) => [r * 0.08, r * 0.035], secHex: 0xd8bc9e, secSegs: 5, secUvU: 1.1, secUvV: 0.36,
      hasTwigs: true, twigLenMin: 0.55, twigLenMax: 1.0, twigRiseMin: 0.08, twigRiseMax: 0.38,
      twigRadii: [0.04, 0.015], twigHex: 0xcfb090,
      cardKind: "mango", cardPal: cardPalettes.mango, flatRatio: 0.92,
      tipCardSize: 2.40, tipCardCount: 2.5, capCardSize: 3.35, capCardCount: 5,
      crownCenterFrac: 0.36,
      onTwigTip: (fc, tx, ty, tz, f) => {
        if (rand() < 0.42 * f) {
          const mx = tx + range(-0.45, 0.45);
          const mz = tz + range(-0.45, 0.45);
          const my = ty - range(0.28, 0.52);
          fc.stalk([[tx, ty, tz], [mx, my + 0.12, mz]], [0.012, 0.008], 0x5c6e2c, 3, 0.28);
          fc.oval(mx, my, mz, 0.105, 0.145, 0.095, pick([0xeba428, 0xf2b938, 0xd88820]), 6, 4, 0.28);
        }
      },
      capFrac: 0.78, aoFrac: 0.34, aoStrength: 0.72,
    }, opts);
  }

  function addPipalTree(x, z, height = 12.2, monumental = false, opts = {}) {
    addBroadleafTree(x, z, height, {
      refH: 12.2, refR: 0.96, fixedBaseR: monumental ? 1.48 : 0,
      boleMin: 0.32, boleMax: 0.41,
      rootSink: 0.3, midFrac: 0.45, midWobble: 0.24,
      trunkRadii: [1.28, 0.78, 0.56], barkHex: 0xeee8dc,
      trunkSegs: 14, fluteAmp: 0.095, fluteFreq: 8, uvU: 3.4, uvV: 0.42,
      rootCountFn: (g) => (monumental ? 9 : Math.max(5, Math.round(5 + g * 2.5))), rootMin: 1.45, rootMax: 2.35,
      vineTurns: 0.75, detailRMul: 0.76,
      leafScaleMin: 0.86, leafScaleMax: 1.22,
      limbCountFn: (s) => Math.max(5, Math.min(9, Math.round((monumental ? 8 : 6) * (0.8 + s * 0.22)))),
      limbStartFrac: 0.90, limbYawJit: 0.2,
      reachMin: monumental ? 5.6 : 4.4, reachMax: monumental ? 7.6 : 6.6,
      riseMin: 0.24, riseMax: 0.42, midArch: 0.35,
      limbRadii: [0.32, 0.20, 0.09], limbHex: 0xe8dfd0, limbSegs: 8, limbFlute: 0.048, limbUvU: 1.8, limbUvV: 0.38,
      secLevels: 1, secCountFn: (f) => (f > 0.82 ? 3 : 2), secSpreadAng: 0.58,
      secLenMin: 1.9, secLenMax: 3.0, secRiseMin: 0.7, secRiseMax: 2.2,
      secRadii: (r) => [r * 0.08, r * 0.038], secHex: 0xdfd5c4, secSegs: 5, secUvU: 1.1, secUvV: 0.36,
      hasTwigs: true, twigLenMin: 0.65, twigLenMax: 1.15, twigRiseMin: 0.12, twigRiseMax: 0.44,
      twigRadii: [0.044, 0.016], twigHex: 0xd4c9b6,
      cardKind: "pipal", cardPal: cardPalettes.pipal, flatRatio: 0.90,
      tipCardSize: monumental ? 3.15 : 2.75, tipCardCount: 2.6, capCardSize: monumental ? 4.2 : 3.7, capCardCount: 5.5,
      crownCenterFrac: 0.38, capFromBole: true, capFrac: 0.48, aoFrac: 0.38, aoStrength: 0.72,
    }, opts);
  }

  function addNimbaTree(x, z, height = 9.8, opts = {}) {
    addBroadleafTree(x, z, height, {
      refH: 9.8, refR: 0.64, boleMin: 0.30, boleMax: 0.39,
      rootSink: 0.25, midFrac: 0.5, midWobble: 0.22,
      trunkRadii: [1.24, 0.80, 0.62], barkHex: 0xbba68e,
      trunkSegs: 12, fluteAmp: 0.09, fluteFreq: 8, uvU: 3.4, uvV: 0.44,
      rootMin: 1.25, rootMax: 1.9, vineTurns: 0,
      leafScaleMin: 0.86, leafScaleMax: 1.20,
      limbCountFn: (_s, f) => Math.max(4, Math.min(8, Math.round(5.8 * (0.78 + f * 0.26)))),
      limbStartFrac: 0.9, limbYawJit: 0.2, reachMin: 2.7, reachMax: 4.5, riseMin: 0.24, riseMax: 0.42, midArch: 0.2,
      limbRadii: [0.30, 0.18, 0.08], limbHex: 0xae9880, limbSegs: 7, limbFlute: 0.05, limbUvU: 1.6, limbUvV: 0.4,
      secLevels: 1, secSpreadAng: 0.5, secLenFixed: 1.35, secRiseMin: 0.15, secRiseMax: 0.55, secUseSpread: true,
      secRadii: () => [0.06, 0.025], secHex: 0xa08b72, secSegs: 4, secUvU: 1.0, secUvV: 0.4,
      hasTwigs: false,
      cardKind: "pinnate", cardPal: cardPalettes.nimba, flatRatio: 0.92,
      tipCardSize: 2.65, tipCardCount: 3.0, capCardSize: 3.5, capCardCount: 5,
      crownCenterFrac: 0.36, capFrac: 0.80, aoFrac: 0.35, aoStrength: 0.68,
    }, opts);
  }

  function addCampakaOrSimsapaTree(x, z, height = 10.5, variant = "campaka", opts = {}) {
    const isCampaka = variant === "campaka";
    addBroadleafTree(x, z, height, {
      refH: 10.5, refR: 0.62,
      boleMin: isCampaka ? 0.34 : 0.30, boleMax: isCampaka ? 0.43 : 0.39,
      rootSink: 0.25, midFrac: 0.5, midWobble: 0.24,
      trunkRadii: [1.24, 0.80, 0.58], barkHex: isCampaka ? 0xd8c8b0 : 0xc0ae98,
      trunkSegs: 12, fluteAmp: 0.08, fluteFreq: 7, uvU: 3.0, uvV: 0.42,
      rootMin: 1.25, rootMax: 1.9, vineTurns: 0,
      leafScaleMin: 0.86, leafScaleMax: 1.20,
      limbStartFrac: 0.88, limbYawJit: 0.2,
      reachMin: isCampaka ? 1.9 : 2.7, reachMax: isCampaka ? 3.4 : 4.4,
      riseMin: isCampaka ? 0.18 : 0.22, riseMax: isCampaka ? 0.48 : 0.42, midArch: 0,
      limbRadii: [0.26, 0.16, 0.07], limbHex: 0xcab8a0, limbSegs: 7, limbFlute: 0.04, limbUvU: 1.4, limbUvV: 0.4,
      secLevels: 0,
      cardKind: isCampaka ? "campaka" : "pinnate",
      cardPal: isCampaka ? cardPalettes.campaka : cardPalettes.simsapa,
      flatRatio: 0.90,
      tipCardSize: isCampaka ? 2.5 : 2.8, tipCardCount: 3.0,
      capCardSize: isCampaka ? 3.2 : 3.6, capCardCount: 4.5,
      crownCenterFrac: 0.38, capFrac: isCampaka ? 0.86 : 0.78, aoFrac: 0.30, aoStrength: 0.68,
    }, opts);
  }

  // --- Bespoke structural species ---
  function addBanyanTree(x, z, height = 12.0, grand = false, opts = {}) {
    const girth = opts.girth ?? 1.0;
    const foliage = opts.foliage ?? 1.0;
    const spread = opts.spread ?? 1.0;
    const barkCh = getChunk(x, z, "bark");
    const floraCh = getChunk(x, z, "flora");
    const cardCh = getCardChunk(x, z, "broadleaf");
    const gy = getTerrainHeight(x, z);
    const ph = rand() * TAU;
    const baseR = grand ? 1.55 * girth : alloR(height, 12.0, 1.02, girth);
    const crownSpan = alloSpan(height, 12.0, spread);
    const trunkH = height * range(0.30, 0.38);
    const leanX = range(-0.48, 0.48);
    const leanZ = range(-0.48, 0.48);
    const crownCenter = [x + leanX, gy + trunkH + height * 0.34, z + leanZ, 0.55];

    barkCh.flutedTrunk(
      [
        [x, gy - 0.3, z],
        [x + leanX * 0.3, gy + trunkH * 0.35, z + leanZ * 0.3],
        [x + leanX * 0.7, gy + trunkH * 0.72, z + leanZ * 0.7],
        [x + leanX, gy + trunkH, z + leanZ],
      ],
      [baseR * 1.22, baseR * 0.82, baseR * 0.68, baseR * 0.58],
      0xf3e1ca,
      14,
      0.095,
      8,
      ph,
      3.4,
      0.42
    );
    addButtressRoots(barkCh, x, z, baseR, grand ? 9 : 5 + Math.round(girth * 3), 1.4, 2.35, ph);
    addTrunkDetails(barkCh, floraCh, x + leanX * 0.2, z + leanZ * 0.2, gy, baseR * 0.82, trunkH, ph, 1.1);
    barkCh.oval(x + Math.cos(ph) * baseR * 0.72, gy + trunkH * 0.45, z + Math.sin(ph) * baseR * 0.72, baseR * 0.26, baseR * 0.22, baseR * 0.22, 0xe8d0b4, 6, 4);

    const limbCount = Math.max(5, Math.min(9, Math.round((grand ? 8 : 6.5) * (0.8 + spread * 0.22))));
    const propTargets = Math.max(4, Math.round((grand ? 14 : 9) * (0.65 + foliage * 0.45)));
    const leafScale = Math.max(0.86, Math.min(1.24, 0.84 + foliage * 0.28));
    let propsAdded = 0;
    for (let b = 0; b < limbCount; b++) {
      const ba = ph + (TAU * b) / limbCount + range(-0.22, 0.22);
      const reach = (grand ? range(6.0, 8.6) : range(4.6, 7.2)) * crownSpan;
      const mx = x + leanX + Math.cos(ba) * reach * 0.52;
      const mz = z + leanZ + Math.sin(ba) * reach * 0.52;
      const my = gy + trunkH + height * range(0.18, 0.30);
      const ex = x + leanX + Math.cos(ba) * reach;
      const ez = z + leanZ + Math.sin(ba) * reach;
      const ey = gy + trunkH + height * range(0.28, 0.44);

      barkCh.flutedTrunk(
        [[x + leanX, gy + trunkH * 0.90, z + leanZ], [mx, my, mz], [ex, ey, ez]],
        [baseR * 0.34, baseR * 0.22, baseR * 0.10],
        0xead4ba,
        9,
        0.055,
        5,
        ph + b,
        2.0,
        0.38
      );

      for (let p = 0; p < 2 && propsAdded < propTargets; p++) {
        const pf = p === 0 ? 0.54 : 0.80;
        const ax = x + leanX + Math.cos(ba + (p - 0.5) * 0.16) * reach * pf;
        const az = z + leanZ + Math.sin(ba + (p - 0.5) * 0.16) * reach * pf;
        const topY = p === 0 ? my - 0.08 : ey - 0.12;
        const gY = getTerrainHeight(ax, az);
        const cx1 = ax + range(-0.30, 0.30);
        const cz1 = az + range(-0.30, 0.30);
        const cx2 = ax + range(-0.22, 0.22);
        const cz2 = az + range(-0.22, 0.22);
        const pr = 0.14 * girth + (grand ? 0.04 : 0);
        barkCh.flutedTrunk(
          [[ax, topY + 0.06, az], [cx1, lerp(topY, gY, 0.35), cz1], [cx2, lerp(topY, gY, 0.72), cz2], [ax, gY - 0.10, az]],
          [pr, pr * 0.50, pr * 0.62, pr * 1.06],
          0xe4cbb0,
          8,
          0.07,
          5,
          ph + propsAdded,
          1.4,
          0.42
        );
        for (let rl = 0; rl < 3; rl++) {
          const rla = ph + propsAdded + (TAU * rl) / 3;
          barkCh.stalk(
            [[ax, gY + 0.18, az], [ax + Math.cos(rla) * 0.42, gY - 0.06, az + Math.sin(rla) * 0.42]],
            [0.065, 0.02],
            0xdcc2a4,
            4,
            0,
            0.8,
            0.4
          );
        }
        trailField.dab(ax, az, 0.72, 1, 0.56);
        propsAdded++;
      }

      const secCount = foliage > 0.85 ? 3 : 2;
      for (let s = 0; s < secCount; s++) {
        const sa = ba + (s - (secCount - 1) * 0.5) * 0.62 + range(-0.14, 0.14);
        const sLen = range(2.0, 3.4) * crownSpan;
        const sx = ex + Math.cos(sa) * sLen;
        const sz = ez + Math.sin(sa) * sLen;
        const sy = ey + range(0.5, 2.2) * crownSpan;
        barkCh.stalk([[ex, ey, ez], [sx, sy, sz]], [baseR * 0.09, baseR * 0.045], 0xe2c8aa, 5, 0, 1.2, 0.36);
        for (let tw = 0; tw < 2; tw++) {
          const ta = sa + (tw === 0 ? -0.52 : 0.52) + range(-0.15, 0.15);
          const tLen = range(0.65, 1.25) * crownSpan;
          const tx = sx + Math.cos(ta) * tLen;
          const tz = sz + Math.sin(ta) * tLen;
          const ty = sy + range(0.12, 0.48);
          barkCh.stalk([[sx, sy, sz], [tx, ty, tz]], [0.048, 0.018], 0xd8bc9d, 4, 0, 0.9, 0.4);
          addBillowingCardCluster(cardCh, tx, ty + 0.25, tz, (grand ? 3.2 : 2.75) * crownSpan * leafScale, Math.max(2, Math.round(2.6 * foliage)), cardPalettes.banyan, rand, {
            flatRatio: 0.84,
            crownCenter,
            bend: 0.28,
          });
        }
      }
    }
    addBillowingCardCluster(cardCh, x + leanX, gy + trunkH + height * 0.44, z + leanZ, (grand ? 4.4 : 3.85) * crownSpan * leafScale, Math.max(5, Math.round(6 * foliage)), cardPalettes.banyan, rand, {
      flatRatio: 0.84,
      crownCenter,
      bend: 0.30,
    });
    trailField.dab(x, z, height * 0.42 * spread, 1, 0.78);
  }

  function addBambooClump(x, z, height = 9.2, opts = {}) {
    const girth = opts.girth ?? 1.0;
    const foliage = opts.foliage ?? 1.0;
    const spread = opts.spread ?? 1.0;
    const floraCh = getChunk(x, z, "flora");
    const cardCh = getCardChunk(x, z, "bamboo");
    const gy0 = getTerrainHeight(x, z);
    const crownCenter = [x, gy0 + height * 0.72, z, 0.5];
    const culms = Math.max(7, Math.min(19, Math.round((11 + rand() * 5) * (0.72 + foliage * 0.38))));
    for (let c = 0; c < culms; c++) {
      const a = (c / culms) * TAU + range(-0.26, 0.26);
      const rad = range(0.18, 1.15) * spread;
      const cx = x + Math.cos(a) * rad;
      const cz = z + Math.sin(a) * rad;
      const cy = getTerrainHeight(cx, cz);
      const ch = height * range(0.62, 1.18);
      const archDist = ch * range(0.16, 0.42) * spread;
      const culmR = range(0.072, 0.112) * girth * Math.pow(Math.max(0.5, height / 10.0), 0.30);
      const pts = [];
      const rads = [];
      for (let s = 0; s <= 7; s++) {
        const t = s / 7;
        const off = Math.pow(t, 1.8) * archDist;
        const px = cx + Math.cos(a) * off;
        const pz = cz + Math.sin(a) * off;
        const py = cy - 0.1 + t * ch - Math.pow(t, 3.0) * 0.8;
        pts.push([px, py, pz]);
        rads.push(culmR * (1 - t * 0.56));
        if (s > 0 && s < 7) {
          floraCh.oval(px, py, pz, rads[s] * 1.38, 0.048, rads[s] * 1.38, 0xc9c278, 7, 2, t * 0.35);
        }
        if (s === 1 || s === 2) {
          floraCh.stalk([[px, py, pz], [px + Math.cos(a) * 0.05, py + 0.32, pz + Math.sin(a) * 0.05]], [rads[s] * 1.24, rads[s] * 1.04], 0x8f7248, 6, t * 0.15);
        }
        if (s >= 4) {
          for (let br = 0; br < 2; br++) {
            const ba = a + (br === 0 ? -0.85 : 0.85) + range(-0.22, 0.22);
            const bLen = range(0.50, 0.98);
            const bx = px + Math.cos(ba) * bLen;
            const bz = pz + Math.sin(ba) * bLen;
            const by = py + range(0.05, 0.35);
            floraCh.stalk([[px, py, pz], [bx, by, bz]], [0.022, 0.009], 0x6f8636, 4, t * 0.5);
            const fSize = range(1.15, 1.55) * (0.85 + foliage * 0.2);
            cardCh.addFoliageCard(bx, by, bz, fSize, fSize * 0.92, ba + range(-0.35, 0.35), range(0.45, 0.95), range(-0.3, 0.3), pick(cardPalettes.bamboo), 0.92 + t * 0.14, t * 0.45, crownCenter);
            cardCh.addFoliageCard(bx, by + 0.06, bz, fSize * 0.95, fSize * 0.88, ba + 1.45, range(0.35, 0.85), range(-0.3, 0.3), pick(cardPalettes.bamboo), 0.88 + t * 0.14, t * 0.45, crownCenter);
          }
        }
      }
      floraCh.stalk(pts, rads, pick([0x7a963c, 0x8ea046, 0x6a8634]), 8, 0.46, 1.0, 0.5);
    }
    trailField.dab(x, z, 2.35 * spread, 1, 0.68);
  }

  function addPalmyraPalm(x, z, height = 11.8, opts = {}) {
    const girth = opts.girth ?? 1.0;
    const foliage = opts.foliage ?? 1.0;
    const spread = opts.spread ?? 1.0;
    const barkCh = getChunk(x, z, "bark");
    const floraCh = getChunk(x, z, "flora");
    const cardCh = getCardChunk(x, z, "palmyra");
    const gy = getTerrainHeight(x, z);
    const leanA = rand() * TAU;
    const leanD = range(0.45, 2.25) * (height / 11.8);
    const pts = [
      [x, gy - 0.3, z],
      [x + Math.cos(leanA) * leanD * 0.28, gy + height * 0.25, z + Math.sin(leanA) * leanD * 0.28],
      [x + Math.cos(leanA) * leanD * 0.68, gy + height * 0.56, z + Math.sin(leanA) * leanD * 0.68],
      [x + Math.cos(leanA) * leanD * 0.96, gy + height * 0.82, z + Math.sin(leanA) * leanD * 0.96],
      [x + Math.cos(leanA) * leanD * 0.86, gy + height, z + Math.sin(leanA) * leanD * 0.86],
    ];
    const rScale = girth * Math.pow(Math.max(0.5, height / 12.0), 0.24);
    barkCh.ringedPalmTrunk(pts, [0.44, 0.34, 0.28, 0.24, 0.22].map((v) => v * rScale), 14, Math.max(18, Math.min(48, Math.round(height * 1.9))), 2.6, 0.55);

    for (let r = 0; r < 8; r++) {
      const ra = (r / 8) * TAU + leanA;
      barkCh.stalk(
        [[x + Math.cos(ra) * 0.38 * rScale, gy + 0.32, z + Math.sin(ra) * 0.38 * rScale], [x + Math.cos(ra) * 0.95 * rScale, gy - 0.08, z + Math.sin(ra) * 0.95 * rScale]],
        [0.10 * rScale, 0.03 * rScale],
        0xcab49a,
        4,
        0,
        0.9,
        0.4
      );
    }

    const top = pts[pts.length - 1];
    const crownCenter = [top[0], top[1] - 0.2, top[2], 0.55];
    for (let c = 0; c < 10; c++) {
      const a = (c / 10) * TAU + leanA;
      const by = top[1] - 0.72 + (c % 2) * 0.22;
      barkCh.stalk(
        [[top[0] + Math.cos(a) * 0.16 * rScale, by, top[2] + Math.sin(a) * 0.16 * rScale], [top[0] + Math.cos(a) * 0.52 * rScale, by + 0.52, top[2] + Math.sin(a) * 0.52 * rScale]],
        [0.125 * rScale, 0.072 * rScale],
        c % 2 === 0 ? 0xd2bca0 : 0xa68e74,
        5,
        0,
        0.9,
        0.4
      );
    }
    const fruitClusters = Math.max(1, Math.min(4, Math.round(3 * foliage)));
    for (let f = 0; f < fruitClusters; f++) {
      const fa = leanA + f * (TAU / fruitClusters) + 0.4;
      const cx = top[0] + Math.cos(fa) * 0.42;
      const cz = top[2] + Math.sin(fa) * 0.42;
      const cy = top[1] - 0.52;
      barkCh.stalk([[top[0] + Math.cos(fa) * 0.18, top[1] - 0.15, top[2] + Math.sin(fa) * 0.18], [cx, cy + 0.12, cz]], [0.025, 0.018], 0x8a7052, 4);
      for (let d = 0; d < 4; d++) {
        const da = fa + d * 1.57;
        floraCh.oval(cx + Math.cos(da) * 0.12, cy - (d % 2) * 0.10, cz + Math.sin(da) * 0.12, 0.11, 0.11, 0.11, d % 2 === 0 ? 0x3d251e : 0x6e4428, 6, 4, 0.22);
      }
    }
    const frondCount = Math.max(12, Math.min(20, Math.round(16 * (0.72 + foliage * 0.34))));
    for (let f = 0; f < frondCount; f++) {
      const a = (f / frondCount) * TAU + (f % 2) * 0.10;
      const tier = f % 3;
      const petLen = (tier === 0 ? 1.55 : tier === 1 ? 1.85 : 1.32) * spread;
      const rise = tier === 0 ? 0.72 : tier === 1 ? -0.18 : 1.38;
      const midX = top[0] + Math.cos(a) * petLen * 0.52;
      const midZ = top[2] + Math.sin(a) * petLen * 0.52;
      const midY = top[1] + rise * 0.58 + 0.22;
      const hx = top[0] + Math.cos(a) * petLen;
      const hz = top[2] + Math.sin(a) * petLen;
      const hy = top[1] + rise;
      barkCh.stalk([[top[0], top[1], top[2]], [midX, midY, midZ], [hx, hy, hz]], [0.075, 0.052, 0.032], 0x9b866a, 5, 0, 1.0, 0.45);
      const fanW = (tier === 1 ? 2.8 : 2.45) * spread;
      const fanH = (tier === 1 ? 2.95 : 2.55) * spread;
      const pitch = tier === 0 ? 0.72 : tier === 1 ? 1.12 : 0.42;
      cardCh.addFoliageCard(hx + Math.cos(a) * 0.45, hy + (tier === 2 ? 0.28 : -0.05), hz + Math.sin(a) * 0.45, fanW, fanH, a + Math.PI * 0.5, pitch, range(-0.14, 0.14), pick(cardPalettes.palmyra), tier === 2 ? 1.04 : tier === 0 ? 0.96 : 0.88, 0.30, crownCenter);
    }
    trailField.dab(x, z, 2.5 * spread, 1, 0.58);
  }

  function addPalasaTree(x, z, height = 8.4, opts = {}) {
    const girth = opts.girth ?? 1.0;
    const foliage = opts.foliage ?? 1.0;
    const spread = opts.spread ?? 1.0;
    const barkCh = getChunk(x, z, "bark");
    const cardCh = getCardChunk(x, z, "palasa");
    const gy = getTerrainHeight(x, z);
    const ph = rand() * TAU;
    const baseR = alloR(height, 8.4, 0.60, girth);
    const crownSpan = alloSpan(height, 8.4, spread);
    const kX = range(-0.55, 0.55);
    const kZ = range(-0.55, 0.55);
    const leafScale = Math.max(0.86, Math.min(1.20, 0.86 + foliage * 0.26));
    const crownCenter = [x, gy + height * 0.70, z, 0.5];

    barkCh.flutedTrunk(
      [[x, gy - 0.25, z], [x + kX, gy + height * 0.22, z + kZ], [x - kX * 0.4, gy + height * 0.44, z - kZ * 0.4]],
      [baseR * 1.2, baseR * 0.80, baseR * 0.56],
      0xa89280,
      12,
      0.10,
      6,
      ph,
      3.0,
      0.42
    );
    addButtressRoots(barkCh, x, z, baseR, 5, 1.25, 1.85, ph);

    const limbs = Math.max(4, Math.min(8, Math.round(5.8 * (0.78 + spread * 0.25))));
    for (let b = 0; b < limbs; b++) {
      const ba = ph + (TAU * b) / limbs + range(-0.24, 0.24);
      const reach = range(2.2, 3.8) * crownSpan;
      const bx = x + Math.cos(ba) * reach;
      const bz = z + Math.sin(ba) * reach;
      const by = gy + height * range(0.56, 0.86);
      barkCh.flutedTrunk([[x - kX * 0.3, gy + height * 0.40, z - kZ * 0.3], [(x + bx) * 0.5, (gy + height * 0.42 + by) * 0.5 + 0.25, (z + bz) * 0.5], [bx, by, bz]], [baseR * 0.28, baseR * 0.16, baseR * 0.065], 0x9b8676, 7, 0.06, 5, ph + b, 1.5, 0.4);
      addBillowingCardCluster(cardCh, bx, by + 0.32, bz, 2.55 * crownSpan * leafScale, Math.max(3, Math.round(3.4 * foliage)), cardPalettes.palasa, rand, {
        flatRatio: 0.90,
        crownCenter,
        bend: 0.28,
      });
    }
    addBillowingCardCluster(cardCh, x, gy + height * 0.84, z, 3.05 * crownSpan * leafScale, 3, cardPalettes.palasa, rand, {
      flatRatio: 0.90,
      crownCenter,
      bend: 0.30,
    });
    addBlossomCarpet(x, z, height * 0.46 * spread, palasaBloomPalette, Math.max(14, Math.round(28 * foliage)));
    trailField.dab(x, z, height * 0.32 * spread, 1, 0.62);
  }

  function addAcaciaTree(x, z, height = 6.8, opts = {}) {
    const girth = opts.girth ?? 1.0;
    const foliage = opts.foliage ?? 1.0;
    const spread = opts.spread ?? 1.0;
    const barkCh = getChunk(x, z, "bark");
    const floraCh = getChunk(x, z, "flora");
    const cardCh = getCardChunk(x, z, "pinnate");
    const gy = getTerrainHeight(x, z);
    const ph = rand() * TAU;
    const baseR = alloR(height, 6.8, 0.48, girth);
    const crownSpan = alloSpan(height, 6.8, spread);
    const leanX = range(-0.55, 0.55);
    const leanZ = range(-0.55, 0.55);
    const forkY = gy + height * range(0.36, 0.48);
    const crownCenter = [x + leanX, gy + height * 0.78, z + leanZ, 0.55];

    barkCh.flutedTrunk(
      [[x, gy - 0.25, z], [x + leanX * 0.5, gy + height * 0.22, z + leanZ * 0.5], [x + leanX, forkY, z + leanZ]],
      [baseR * 1.18, baseR * 0.78, baseR * 0.58],
      0x9a846c,
      10,
      0.08,
      6,
      ph,
      2.8,
      0.42
    );
    addButtressRoots(barkCh, x, z, baseR, 5, 1.2, 1.8, ph);
    const limbs = Math.max(4, Math.min(8, Math.round(5.8 * (0.78 + spread * 0.26))));
    for (let b = 0; b < limbs; b++) {
      const ba = ph + (TAU * b) / limbs + range(-0.2, 0.2);
      const reach = range(3.0, 4.6) * crownSpan;
      const bx = x + leanX + Math.cos(ba) * reach;
      const bz = z + leanZ + Math.sin(ba) * reach;
      const by = gy + height * range(0.76, 0.92);
      barkCh.stalk([[x + leanX, forkY, z + leanZ], [(x + leanX + bx) * 0.5, forkY + (by - forkY) * 0.65, (z + leanZ + bz) * 0.5], [bx, by, bz]], [baseR * 0.28, baseR * 0.15, baseR * 0.06], 0x8e7860, 6, 0, 1.4, 0.4);
      addBillowingCardCluster(cardCh, bx, by + 0.14, bz, 3.0 * crownSpan, Math.max(3, Math.round(3.2 * foliage)), cardPalettes.acacia, rand, {
        flatRatio: 0.52,
        crownCenter,
        bend: 0.28,
      });
      if (rand() < 0.55 * foliage) {
        for (let g = 0; g < 3; g++) floraCh.oval(bx + range(-0.8, 0.8), by + 0.18, bz + range(-0.8, 0.8), 0.075, 0.075, 0.075, 0xf2c844, 5, 3, 0.28);
      }
    }
    addBillowingCardCluster(cardCh, x + leanX, gy + height * 0.88, z + leanZ, 3.45 * crownSpan, 4, cardPalettes.acacia, rand, {
      flatRatio: 0.50,
      crownCenter,
      bend: 0.30,
    });
    trailField.dab(x, z, height * 0.40 * spread, 1, 0.52);
  }

  return {
    addBanyanTree,
    addSalaTree,
    addMangoTree,
    addBambooClump,
    addPalmyraPalm,
    addPipalTree,
    addPalasaTree,
    addNimbaTree,
    addAcaciaTree,
    addCampakaOrSimsapaTree,
  };
}
