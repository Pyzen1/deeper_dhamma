/**
 * Species-accurate procedural 256x256 RGBA alpha-cutout leaf-sprig card textures
 * for all 11 Ancient Indian tree species, plus billowing dome card placement helper.
 *
 * All tintable foliage textures are painted in luminous sage-to-cream greens so
 * per-species vertexColors and instance tints read lushly without dark undersides.
 */
import * as THREE from "three";
import { TAU } from "../math_utils.js";

export const CARD_KINDS = [
  "broadleaf",
  "sala",
  "pipal",
  "mango",
  "pinnate",
  "bamboo",
  "palmyra",
  "palasa",
  "campaka",
];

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

function finalizeCardTexture(canvas) {
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  tex.wrapS = THREE.ClampToEdgeWrapping;
  tex.wrapT = THREE.ClampToEdgeWrapping;
  tex.needsUpdate = true;
  return tex;
}

function makeCanvas() {
  const c = document.createElement("canvas");
  c.width = 256;
  c.height = 256;
  return c;
}

function paintOvalLeaf(ctx, x, y, angle, len, wid, fillCol, veinCol) {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(angle);
  ctx.beginPath();
  ctx.moveTo(0, 0);
  ctx.bezierCurveTo(len * 0.28, -wid * 0.66, len * 0.72, -wid * 0.50, len, 0);
  ctx.bezierCurveTo(len * 0.72, wid * 0.50, len * 0.28, wid * 0.66, 0, 0);
  ctx.closePath();
  ctx.fillStyle = fillCol;
  ctx.fill();
  ctx.strokeStyle = veinCol;
  ctx.lineWidth = Math.max(1.0, wid * 0.08);
  ctx.beginPath();
  ctx.moveTo(len * 0.08, 0);
  ctx.lineTo(len * 0.86, 0);
  ctx.stroke();
  ctx.restore();
}

/** Iconic cordate (heart-shaped) Ficus religiosa leaf with long drip-tip. */
function paintPipalLeaf(ctx, x, y, angle, len, wid, fillCol, veinCol) {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(angle);
  // Short slender petiole
  ctx.strokeStyle = "#7a684a";
  ctx.lineWidth = 1.6;
  ctx.beginPath();
  ctx.moveTo(-len * 0.14, 0);
  ctx.lineTo(len * 0.06, 0);
  ctx.stroke();

  ctx.beginPath();
  ctx.moveTo(len * 0.08, 0);
  // Rounded heart lobes near base, sweeping into long narrow acuminate drip-tip
  ctx.bezierCurveTo(-len * 0.08, -wid * 0.52, len * 0.34, -wid * 0.80, len * 0.58, -wid * 0.24);
  ctx.quadraticCurveTo(len * 0.78, -wid * 0.06, len * 1.06, 0);
  ctx.quadraticCurveTo(len * 0.78, wid * 0.06, len * 0.58, wid * 0.24);
  ctx.bezierCurveTo(len * 0.34, wid * 0.80, -len * 0.08, wid * 0.52, len * 0.08, 0);
  ctx.closePath();
  ctx.fillStyle = fillCol;
  ctx.fill();

  ctx.strokeStyle = veinCol;
  ctx.lineWidth = 1.1;
  ctx.beginPath();
  ctx.moveTo(len * 0.08, 0);
  ctx.lineTo(len * 0.94, 0);
  ctx.moveTo(len * 0.26, 0);
  ctx.lineTo(len * 0.44, -wid * 0.36);
  ctx.moveTo(len * 0.26, 0);
  ctx.lineTo(len * 0.44, wid * 0.36);
  ctx.moveTo(len * 0.44, 0);
  ctx.lineTo(len * 0.58, -wid * 0.22);
  ctx.moveTo(len * 0.44, 0);
  ctx.lineTo(len * 0.58, wid * 0.22);
  ctx.stroke();
  ctx.restore();
}

/** Narrow lance-shaped leaf (mango, bamboo, campaka). */
function paintLanceLeaf(ctx, x, y, angle, len, wid, fillCol, veinCol, arch = 0) {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(angle);
  ctx.beginPath();
  ctx.moveTo(0, 0);
  ctx.quadraticCurveTo(len * 0.38, -wid * 0.65 + arch * 0.5, len, arch);
  ctx.quadraticCurveTo(len * 0.38, wid * 0.65 + arch * 0.5, 0, 0);
  ctx.closePath();
  ctx.fillStyle = fillCol;
  ctx.fill();
  ctx.strokeStyle = veinCol;
  ctx.lineWidth = Math.max(0.9, wid * 0.11);
  ctx.beginPath();
  ctx.moveTo(len * 0.04, 0);
  ctx.quadraticCurveTo(len * 0.45, arch * 0.4, len * 0.92, arch * 0.92);
  ctx.stroke();
  ctx.restore();
}

function drawTwigs(ctx, r, count = 4, color = "#887b5e") {
  ctx.strokeStyle = color;
  ctx.lineCap = "round";
  for (let i = 0; i < count; i++) {
    const a = (i / count) * TAU + (r() - 0.5) * 0.55;
    const bx = 128 + (r() - 0.5) * 26;
    const by = 128 + (r() - 0.5) * 26;
    const mx = bx + Math.cos(a + 0.18) * 32;
    const my = by + Math.sin(a + 0.18) * 32;
    const ex = bx + Math.cos(a - 0.1) * (54 + r() * 24);
    const ey = by + Math.sin(a - 0.1) * (54 + r() * 24);
    ctx.lineWidth = 2.0 + r() * 0.9;
    ctx.beginPath();
    ctx.moveTo(bx, by);
    ctx.quadraticCurveTo(mx, my, ex, ey);
    ctx.stroke();
  }
}

function buildBroadleafCard() {
  const c = makeCanvas();
  const ctx = c.getContext("2d");
  const r = makeRng(7123);
  drawTwigs(ctx, r, 6);
  const shades = ["#8eb272", "#a2c484", "#b8d696", "#cde4a8", "#e0f0bc", "#9aba7c"];
  const vein = "rgba(235, 246, 200, 0.48)";
  for (let i = 0; i < 20; i++) {
    const a = r() * TAU;
    const d = 10 + r() * 44;
    paintOvalLeaf(ctx, 128 + Math.cos(a) * d, 128 + Math.sin(a) * d, a + (r() - 0.5) * 0.65, 36 + r() * 18, 22 + r() * 10, shades[i % 2], "rgba(190,215,160,0.35)");
  }
  for (let i = 0; i < 34; i++) {
    const a = (i / 34) * TAU + (r() - 0.5) * 0.25;
    const d = 28 + r() * 46;
    paintOvalLeaf(ctx, 128 + Math.cos(a) * d, 128 + Math.sin(a) * d, a + (r() - 0.5) * 0.55, 34 + r() * 20, 20 + r() * 9, pickR(shades.slice(1), r), vein);
  }
  // Subtle crimson banyan figs tucked inside foliage
  for (let i = 0; i < 5; i++) {
    const a = r() * TAU;
    const d = 20 + r() * 44;
    ctx.fillStyle = pickR(["#c8503c", "#b64232", "#d8684c"], r);
    ctx.beginPath();
    ctx.arc(128 + Math.cos(a) * d, 128 + Math.sin(a) * d, 4.5 + r() * 1.8, 0, TAU);
    ctx.fill();
  }
  return finalizeCardTexture(c);
}

function buildSalaCard() {
  const c = makeCanvas();
  const ctx = c.getContext("2d");
  const r = makeRng(7411);
  drawTwigs(ctx, r, 6, "#5c4a34");
  const shades = ["#8cb270", "#a0c482", "#b4d694", "#c8e2a6", "#dcecb8", "#96bc7a"];
  const vein = "rgba(238, 248, 202, 0.52)";
  for (let i = 0; i < 18; i++) {
    const a = r() * TAU;
    const d = 8 + r() * 40;
    paintOvalLeaf(ctx, 128 + Math.cos(a) * d, 128 + Math.sin(a) * d, a + (r() - 0.5) * 0.5, 40 + r() * 18, 21 + r() * 8, shades[i % 2], "rgba(195,218,162,0.35)");
  }
  for (let i = 0; i < 32; i++) {
    const a = (i / 32) * TAU + (r() - 0.5) * 0.22;
    const d = 26 + r() * 46;
    paintOvalLeaf(ctx, 128 + Math.cos(a) * d, 128 + Math.sin(a) * d, a + (r() - 0.5) * 0.45, 38 + r() * 20, 19 + r() * 8, pickR(shades.slice(1), r), vein);
  }
  // Delicate cream-gold Shorea robusta panicle blossom flecks
  for (let i = 0; i < 10; i++) {
    const a = r() * TAU;
    const d = 34 + r() * 52;
    const bx = 128 + Math.cos(a) * d;
    const by = 128 + Math.sin(a) * d;
    for (let k = 0; k < 5; k++) {
      ctx.fillStyle = pickR(["#faf2cc", "#f4e6b0", "#fff8dc"], r);
      ctx.beginPath();
      ctx.arc(bx + (r() - 0.5) * 18, by + (r() - 0.5) * 18, 3.2 + r() * 2.2, 0, TAU);
      ctx.fill();
    }
  }
  return finalizeCardTexture(c);
}

function buildPipalCard() {
  const c = makeCanvas();
  const ctx = c.getContext("2d");
  const r = makeRng(7829);
  drawTwigs(ctx, r, 6, "#6a5e4c");
  const shades = ["#92b870", "#a6ca82", "#bcdb94", "#d0e6a8", "#e2f2bc", "#c8d084"];
  const vein = "rgba(242, 250, 208, 0.55)";
  for (let i = 0; i < 14; i++) {
    const a = r() * TAU;
    const d = 10 + r() * 38;
    paintPipalLeaf(ctx, 128 + Math.cos(a) * d, 128 + Math.sin(a) * d, a + (r() - 0.5) * 0.6, 36 + r() * 14, 30 + r() * 10, shades[i % 2], vein);
  }
  for (let i = 0; i < 24; i++) {
    const a = (i / 24) * TAU + (r() - 0.5) * 0.28;
    const d = 26 + r() * 48;
    paintPipalLeaf(ctx, 128 + Math.cos(a) * d, 128 + Math.sin(a) * d, a + (r() - 0.5) * 0.55, 38 + r() * 16, 31 + r() * 10, pickR(shades.slice(1), r), vein);
  }
  return finalizeCardTexture(c);
}

function buildMangoCard() {
  const c = makeCanvas();
  const ctx = c.getContext("2d");
  const r = makeRng(8011);
  drawTwigs(ctx, r, 5, "#5c4a32");
  const shades = ["#86ac6a", "#98be7a", "#acd08a", "#c0de9c", "#d6eaaf", "#b6cc7c"];
  const vein = "rgba(236, 246, 198, 0.55)";
  // Radiating whorl rosettes of long slender drooping lance leaves
  const centers = [[128, 128], [86, 108], [168, 108], [100, 158], [156, 158]];
  for (const [cx, cy] of centers) {
    const n = cx === 128 ? 14 : 11;
    for (let i = 0; i < n; i++) {
      const a = (i / n) * TAU + (r() - 0.5) * 0.28;
      paintLanceLeaf(ctx, cx, cy, a, 50 + r() * 20, 13 + r() * 4, pickR(shades, r), vein, (r() - 0.5) * 10);
    }
  }
  return finalizeCardTexture(c);
}

function buildPinnateCard() {
  const c = makeCanvas();
  const ctx = c.getContext("2d");
  const r = makeRng(8147);
  const shades = ["#92b870", "#a6ca80", "#bada92", "#cee6a4", "#e0f0b6"];
  const vein = "rgba(235, 245, 200, 0.40)";
  // Feathery radiating compound rachis fronds with paired oval leaflets (~42% open sky)
  const fronds = 11;
  for (let f = 0; f < fronds; f++) {
    const a = (f / fronds) * TAU + (r() - 0.5) * 0.25;
    const len = 76 + r() * 34;
    const curve = (r() - 0.5) * 0.35;
    const ex = 128 + Math.cos(a) * len;
    const ey = 128 + Math.sin(a) * len;
    const mx = 128 + Math.cos(a + curve) * len * 0.52;
    const my = 128 + Math.sin(a + curve) * len * 0.52;

    ctx.strokeStyle = "#707846";
    ctx.lineWidth = 2.0;
    ctx.beginPath();
    ctx.moveTo(128, 128);
    ctx.quadraticCurveTo(mx, my, ex, ey);
    ctx.stroke();

    const pairs = 7;
    for (let p = 1; p <= pairs; p++) {
      const t = p / (pairs + 0.5);
      const u = 1 - t;
      const px = u * u * 128 + 2 * u * t * mx + t * t * ex;
      const py = u * u * 128 + 2 * u * t * my + t * t * ey;
      const leafL = (18 + Math.sin(t * Math.PI) * 14) * (0.9 + r() * 0.2);
      const leafW = 7.5 + Math.sin(t * Math.PI) * 3.5;
      const shade = pickR(shades, r);
      paintOvalLeaf(ctx, px, py, a + 1.05, leafL, leafW, shade, vein);
      paintOvalLeaf(ctx, px, py, a - 1.05, leafL, leafW, shade, vein);
    }
    paintOvalLeaf(ctx, ex, ey, a, 16, 7.5, pickR(shades.slice(2), r), vein);
  }
  return finalizeCardTexture(c);
}

function buildBambooCard() {
  const c = makeCanvas();
  const ctx = c.getContext("2d");
  const r = makeRng(8209);
  const shades = ["#a2c670", "#b6d680", "#cae494", "#dcf0a8", "#94b862"];
  const vein = "rgba(240, 248, 204, 0.50)";
  const twigs = [
    [128, 198, 128, 96],
    [128, 174, 72, 114],
    [128, 174, 184, 112],
    [128, 146, 56, 152],
    [128, 146, 200, 150],
  ];
  ctx.strokeStyle = "#7a9442";
  ctx.lineWidth = 2.6;
  ctx.lineCap = "round";
  for (const [x1, y1, x2, y2] of twigs) {
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.stroke();
    const blades = 7;
    for (let i = 0; i < blades; i++) {
      const a = Math.atan2(y2 - y1, x2 - x1) + (i - (blades - 1) * 0.5) * 0.34 + (r() - 0.5) * 0.14;
      paintLanceLeaf(ctx, x2, y2, a, 46 + r() * 24, 8.5 + r() * 2.5, pickR(shades, r), vein, 5 + r() * 5);
    }
  }
  return finalizeCardTexture(c);
}

function buildPalmyraCard() {
  const c = makeCanvas();
  const ctx = c.getContext("2d");
  const r = makeRng(8241);
  ctx.strokeStyle = "#8a7a56";
  ctx.lineWidth = 7;
  ctx.beginPath();
  ctx.moveTo(128, 246);
  ctx.lineTo(128, 136);
  ctx.stroke();

  const shades = ["#92b470", "#a6c680", "#bcd892", "#d0e6a4"];
  const blades = 17;
  for (let i = 0; i < blades; i++) {
    const t = i / (blades - 1);
    const a = -Math.PI * 1.04 + t * Math.PI * 1.08;
    const len = 104 + Math.sin(t * Math.PI) * 24 + (r() - 0.5) * 8;
    paintLanceLeaf(ctx, 128, 146, a, len, 13 + (r() - 0.5) * 3, shades[i % shades.length], "rgba(235,244,195,0.48)", 0);
  }
  ctx.fillStyle = "#9ab268";
  ctx.beginPath();
  ctx.arc(128, 146, 17, 0, TAU);
  ctx.fill();
  return finalizeCardTexture(c);
}

function buildPalasaCard() {
  const c = makeCanvas();
  const ctx = c.getContext("2d");
  const r = makeRng(9317);
  drawTwigs(ctx, r, 5, "#5c4a38");
  const greens = ["#7e9e58", "#92b064", "#a6c274"];
  for (let i = 0; i < 18; i++) {
    const a = (i / 18) * TAU + (r() - 0.5) * 0.3;
    const d = 18 + r() * 44;
    paintOvalLeaf(ctx, 128 + Math.cos(a) * d, 128 + Math.sin(a) * d, a, 38 + r() * 16, 20 + r() * 8, pickR(greens, r), "rgba(220,235,180,0.4)");
  }
  const blooms = ["#f25820", "#ff7726", "#ff9634", "#dc4218"];
  for (let i = 0; i < 32; i++) {
    const a = (i / 32) * TAU + (r() - 0.5) * 0.35;
    const d = 14 + r() * 68;
    paintOvalLeaf(ctx, 128 + Math.cos(a) * d, 128 + Math.sin(a) * d, a + (r() - 0.5) * 0.9, 28 + r() * 18, 16 + r() * 8, pickR(blooms, r), "rgba(255,220,140,0.52)");
  }
  return finalizeCardTexture(c);
}

function buildCampakaCard() {
  const c = makeCanvas();
  const ctx = c.getContext("2d");
  const r = makeRng(9539);
  drawTwigs(ctx, r, 5, "#6a5c44");
  const shades = ["#8ab46e", "#9ec680", "#b2d692", "#c6e2a6", "#d8ecba"];
  const vein = "rgba(238, 248, 204, 0.5)";
  for (let i = 0; i < 28; i++) {
    const a = (i / 28) * TAU + (r() - 0.5) * 0.25;
    const d = 18 + r() * 46;
    paintLanceLeaf(ctx, 128 + Math.cos(a) * d, 128 + Math.sin(a) * d, a + (r() - 0.5) * 0.4, 42 + r() * 18, 17 + r() * 6, pickR(shades, r), vein, 0);
  }
  // Golden Magnolia champaca star-shaped blossoms
  for (let i = 0; i < 11; i++) {
    const a = r() * TAU;
    const d = 22 + r() * 58;
    const bx = 128 + Math.cos(a) * d;
    const by = 128 + Math.sin(a) * d;
    const rot = r() * TAU;
    for (let p = 0; p < 6; p++) {
      paintLanceLeaf(ctx, bx, by, rot + (p / 6) * TAU, 15 + r() * 5, 5.5, pickR(["#ffd978", "#ffea9c", "#f6c450"], r), "rgba(255,250,220,0.5)", 0);
    }
  }
  return finalizeCardTexture(c);
}

/**
 * Generates all 9 species-accurate 256x256 RGBA alpha-cutout leaf-sprig textures (cached once).
 */
export function createFoliageCardTextures() {
  return {
    broadleaf: buildBroadleafCard(),
    sala: buildSalaCard(),
    pipal: buildPipalCard(),
    mango: buildMangoCard(),
    pinnate: buildPinnateCard(),
    bamboo: buildBambooCard(),
    palmyra: buildPalmyraCard(),
    palasa: buildPalasaCard(),
    campaka: buildCampakaCard(),
  };
}

/**
 * Places a lush billowing 3D dome of angled leaf-sprig cards around a branch tip.
 * Mixes shallow umbrella/drape cards (~40%) with diagonal outward flank cards (~60%)
 * so eye-level (0°) Follow mode sees rounded tropical boughs with zero vertical plumes.
 */
export function addBillowingCardCluster(
  ch,
  cx,
  cy,
  cz,
  size,
  count,
  palette,
  rand,
  { flatRatio = 1.0, crownCenter = null, bend = 0.28 } = {}
) {
  for (let i = 0; i < count; i++) {
    const isRoof = (i % 5 === 0) || (i % 5 === 3);
    const a = (i / count) * TAU + (rand() - 0.5) * 0.42;
    const offR = count <= 2 ? size * 0.10 : size * (0.14 + rand() * 0.26);
    const ox = cx + Math.cos(a) * offR;
    const oz = cz + Math.sin(a) * offR;
    const oy = cy + (isRoof ? 0.14 + rand() * 0.16 : (rand() - 0.46) * 0.26) * size * flatRatio;

    const w = size * (isRoof ? 1.08 + rand() * 0.24 : 0.90 + rand() * 0.28);
    const h = size * (0.86 + rand() * 0.26) * flatRatio;
    const pitch = isRoof ? 0.85 + rand() * 0.48 : 0.35 + rand() * 0.43;
    const roll = (rand() - 0.5) * 0.65;
    const yaw = a + (rand() - 0.5) * 0.7;
    const shade = 0.86 + 0.22 * ((i + 1) / Math.max(1, count));
    ch.addFoliageCard(ox, oy, oz, w, h, yaw, pitch, roll, pickR(palette, rand), shade, bend, crownCenter);
  }
}
