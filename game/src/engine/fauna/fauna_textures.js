/**
 * Procedural 256x256 Canvas2D animal coat and plumage textures for 5th-century BCE Indian fauna.
 * Cached ONCE inside getSharedTerrainAssets() so zero GPU textures leak across stop switches.
 *
 * UV convention for lofted anatomical bodies (loftAnatomicalBody):
 *   - u = 0.0 / 1.0 : ventral belly / chest midline
 *   - u = 0.25 / 0.75: flanks (left / right sides)
 *   - u = 0.50       : dorsal spine midline
 *   - v = 0.0        : tail / rear tip
 *   - v = 1.0        : chest / front / neck base
 */
import * as THREE from "three";
import { TAU } from "../math_utils.js";

function makeRng(seed) {
  let s = seed | 0;
  return () => {
    s = (Math.imul(s, 1664525) + 1013904223) | 0;
    return (s >>> 0) / 4294967296;
  };
}

function makeCanvas() {
  const c = document.createElement("canvas");
  c.width = 256;
  c.height = 256;
  return c;
}

function finalizeTex(canvas, { repeatX = false } = {}) {
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  tex.wrapS = repeatX ? THREE.RepeatWrapping : THREE.ClampToEdgeWrapping;
  tex.wrapT = THREE.ClampToEdgeWrapping;
  tex.needsUpdate = true;
  return tex;
}

/**
 * Axis axis (Spotted Chital deer) coat:
 * warm golden-tawny chestnut back, dark dorsal spine line, neat staggered rows of
 * crisp cream-ivory elliptical spots along flanks/haunches, soft cream belly.
 */
function buildChitalCoatTexture() {
  const c = makeCanvas();
  const ctx = c.getContext("2d");
  const r = makeRng(44101);

  // Base gradient: pale cream belly (u=0,1) -> warm golden rufous flanks -> rich tawny chestnut back (u=0.5)
  const g = ctx.createLinearGradient(0, 0, 256, 0);
  g.addColorStop(0.00, "#ede0c8");
  g.addColorStop(0.11, "#e2c8a0");
  g.addColorStop(0.20, "#c88644");
  g.addColorStop(0.36, "#b96f32");
  g.addColorStop(0.50, "#9c5626");
  g.addColorStop(0.64, "#b96f32");
  g.addColorStop(0.80, "#c88644");
  g.addColorStop(0.89, "#e2c8a0");
  g.addColorStop(1.00, "#ede0c8");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 256, 256);

  // Subtle fur grain streaks along nose-to-tail (vertical v)
  for (let i = 0; i < 480; i++) {
    const x = r() * 256;
    const y = r() * 256;
    ctx.strokeStyle = r() > 0.5 ? "rgba(255, 224, 180, 0.12)" : "rgba(80, 38, 12, 0.12)";
    ctx.lineWidth = 1.0;
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + (r() - 0.5) * 1.5, y + 7 + r() * 10);
    ctx.stroke();
  }

  // Soft dark chocolate dorsal spine stripe running from tail to withers
  const sp = ctx.createLinearGradient(112, 0, 144, 0);
  sp.addColorStop(0.0, "rgba(62, 32, 14, 0.0)");
  sp.addColorStop(0.5, "rgba(54, 26, 10, 0.72)");
  sp.addColorStop(1.0, "rgba(62, 32, 14, 0.0)");
  ctx.fillStyle = sp;
  ctx.fillRect(112, 0, 32, 256);

  // Cream-ivory staggered Chital spots along left and right flanks (avoiding belly & spine)
  const flankRows = [
    { u: 56, count: 8, rx: 3.4, ry: 4.8 },
    { u: 74, count: 10, rx: 3.8, ry: 5.4 },
    { u: 92, count: 11, rx: 4.0, ry: 5.8 },
    { u: 110, count: 9, rx: 3.4, ry: 4.6 },
    { u: 146, count: 9, rx: 3.4, ry: 4.6 },
    { u: 164, count: 11, rx: 4.0, ry: 5.8 },
    { u: 182, count: 10, rx: 3.8, ry: 5.4 },
    { u: 200, count: 8, rx: 3.4, ry: 4.8 },
  ];
  for (let ri = 0; ri < flankRows.length; ri++) {
    const row = flankRows[ri];
    for (let k = 0; k < row.count; k++) {
      const y = 30 + ((k + (ri % 2) * 0.48) / row.count) * 196 + (r() - 0.5) * 6;
      const x = row.u + (r() - 0.5) * 5;
      const rx = row.rx * (0.82 + r() * 0.34);
      const ry = row.ry * (0.82 + r() * 0.34);
      ctx.fillStyle = "rgba(250, 240, 218, 0.90)";
      ctx.beginPath();
      ctx.ellipse(x, y, rx, ry, (r() - 0.5) * 0.25, 0, TAU);
      ctx.fill();
    }
  }

  return finalizeTex(c, { repeatX: true });
}

/**
 * Pavo cristatus (Indian Peafowl) train feather fan (RGBA alpha-cutout):
 * shimmering bronze-emerald trailing plumes with staggered iridescent
 * turquoise/gold/cobalt-indigo ocelli eye-spots and feathered edges.
 */
function buildPeafowlTrainTexture() {
  const c = makeCanvas();
  const ctx = c.getContext("2d");
  const r = makeRng(55203);
  ctx.clearRect(0, 0, 256, 256);

  // V=1 (top y=0) attaches at rump; V=0 (bottom y=256) trails out into rounded scalloped fan edge
  const barbCount = 88;
  for (let i = 0; i < barbCount; i++) {
    const t = i / (barbCount - 1);
    const spread = (t - 0.5) * 2.0;
    const endX = 128 + spread * 116;
    const endY = 236 - spread * spread * 78 - (r() * 14);
    const hueShift = r();
    ctx.strokeStyle =
      hueShift < 0.38
        ? "rgba(44, 128, 86, 0.88)"
        : hueShift < 0.72
          ? "rgba(88, 146, 62, 0.84)"
          : "rgba(136, 134, 44, 0.80)";
    ctx.lineWidth = 4.2 + r() * 1.8;
    ctx.lineCap = "round";
    ctx.beginPath();
    ctx.moveTo(128 + spread * 18, 4);
    ctx.quadraticCurveTo(128 + spread * 76, 98, endX, endY);
    ctx.stroke();

    // Fine feathery side barbs near lower tip
    ctx.strokeStyle = "rgba(74, 152, 86, 0.55)";
    ctx.lineWidth = 1.4;
    for (let s = 0; s < 5; s++) {
      const f = 0.45 + s * 0.11;
      const bx = 128 + spread * (18 + f * 98);
      const by = 4 + f * (endY - 4);
      ctx.beginPath();
      ctx.moveTo(bx, by);
      ctx.lineTo(bx + (r() - 0.5) * 14, by + 9);
      ctx.stroke();
    }
  }

  // Paint 3 staggered rows of iconic peacock ocelli ("eyes")
  const drawOcellus = (ox, oy, sc) => {
    // Outer bronze-gold halo
    ctx.fillStyle = "#c99b32";
    ctx.beginPath();
    ctx.ellipse(ox, oy, 11.5 * sc, 13.5 * sc, 0, 0, TAU);
    ctx.fill();
    // Copper-olive ring
    ctx.fillStyle = "#7a9e3e";
    ctx.beginPath();
    ctx.ellipse(ox, oy, 9.2 * sc, 10.8 * sc, 0, 0, TAU);
    ctx.fill();
    // Bright iridescent turquoise heart
    ctx.fillStyle = "#2db9b8";
    ctx.beginPath();
    ctx.ellipse(ox, oy + 0.6 * sc, 6.8 * sc, 8.0 * sc, 0, 0, TAU);
    ctx.fill();
    // Deep sapphire-indigo notched pupil
    ctx.fillStyle = "#162d6e";
    ctx.beginPath();
    ctx.ellipse(ox, oy + 2.0 * sc, 4.3 * sc, 4.9 * sc, 0, 0, TAU);
    ctx.fill();
    // Tiny specular highlight
    ctx.fillStyle = "rgba(210, 250, 255, 0.65)";
    ctx.beginPath();
    ctx.arc(ox - 1.4 * sc, oy - 1.8 * sc, 1.4 * sc, 0, TAU);
    ctx.fill();
  };

  // Upper row (closer to rump)
  for (let i = 0; i < 4; i++) {
    const t = (i + 0.5) / 4 - 0.5;
    drawOcellus(128 + t * 116, 78 - t * t * 38, 0.72);
  }
  // Middle row
  for (let i = 0; i < 5; i++) {
    const t = (i + 0.5) / 5 - 0.5;
    drawOcellus(128 + t * 168, 134 - t * t * 56, 0.88);
  }
  // Lower outer display row
  for (let i = 0; i < 6; i++) {
    const t = (i + 0.5) / 6 - 0.5;
    drawOcellus(128 + t * 204, 198 - t * t * 76, 0.96);
  }

  return finalizeTex(c, { repeatX: false });
}

/**
 * Indian Peafowl body coat: deep iridescent cobalt breast transitioning into
 * finely barred warm-buff & charcoal-brown wing coverts.
 */
function buildPeafowlBodyTexture() {
  const c = makeCanvas();
  const ctx = c.getContext("2d");
  const r = makeRng(55901);

  // Back/wings warm buff-grey with dark rippling barring; chest/front (high y -> low v?)
  // Canvas Y=0 maps to V=1 (front/chest) in Three.js flipY=true!
  const g = ctx.createLinearGradient(0, 0, 0, 256);
  g.addColorStop(0.00, "#12428c");
  g.addColorStop(0.32, "#1956a0");
  g.addColorStop(0.46, "#2c6466");
  g.addColorStop(0.60, "#7c6b4e");
  g.addColorStop(1.00, "#4f4638");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 256, 256);

  // Fine scalloped barring across folded wings (lower half of canvas)
  ctx.strokeStyle = "rgba(32, 26, 22, 0.58)";
  ctx.lineWidth = 2.0;
  for (let y = 112; y < 256; y += 8) {
    ctx.beginPath();
    for (let x = 0; x <= 256; x += 8) {
      const yy = y + Math.sin(x * 0.16 + y * 0.1) * 2.5;
      if (x === 0) ctx.moveTo(x, yy);
      else ctx.lineTo(x, yy);
    }
    ctx.stroke();
  }
  // Subtle bronze shoulder sheen
  for (let i = 0; i < 120; i++) {
    ctx.fillStyle = r() > 0.5 ? "rgba(64, 152, 108, 0.16)" : "rgba(218, 188, 134, 0.14)";
    ctx.fillRect(r() * 256, 98 + r() * 140, 10, 2.5);
  }
  return finalizeTex(c, { repeatX: true });
}

/**
 * Elephas maximus (Asian Forest Elephant) hide:
 * weathered wrinkled slate-grey skin with subtle warm brownish-dust highlights and
 * pale pinkish-grey depigmentation mottling characteristic of Asian elephants.
 */
function buildElephantSkinTexture() {
  const c = makeCanvas();
  const ctx = c.getContext("2d");
  const r = makeRng(66317);

  // Luminous weathered warm slate-grey base so vertexColors + lighting never crush dark
  ctx.fillStyle = "#98928a";
  ctx.fillRect(0, 0, 256, 256);

  // Broad soft tonal mottling + subtle pinkish-grey Asian depigmentation
  for (let i = 0; i < 110; i++) {
    const x = r() * 256;
    const y = r() * 256;
    const rad = 16 + r() * 34;
    const tone = r();
    ctx.fillStyle =
      tone < 0.45
        ? "rgba(128, 122, 114, 0.16)"
        : tone < 0.85
          ? "rgba(170, 160, 148, 0.16)"
          : "rgba(198, 174, 164, 0.14)";
    ctx.beginPath();
    ctx.arc(x, y, rad, 0, TAU);
    ctx.fill();
  }

  // Subtle organic hide creases (low contrast — avoids zebra striping!)
  for (let i = 0; i < 180; i++) {
    const x = r() * 256;
    const y = r() * 256;
    ctx.strokeStyle = r() > 0.4 ? "rgba(74, 68, 62, 0.18)" : "rgba(196, 188, 176, 0.16)";
    ctx.lineWidth = 0.8 + r() * 0.9;
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.quadraticCurveTo(x + 12 + r() * 14, y + (r() - 0.5) * 6, x + 22 + r() * 22, y + (r() - 0.5) * 6);
    ctx.stroke();
  }
  return finalizeTex(c, { repeatX: true });
}

/**
 * Bos indicus (Humped Indian Zebu cattle) coat:
 * luminous warm ivory-cream hide with characteristic smoky ash-grey shading over
 * the shoulder hump, neck dewlap, and fore-limbs.
 */
function buildZebuCoatTexture() {
  const c = makeCanvas();
  const ctx = c.getContext("2d");
  const r = makeRng(77419);

  // Warm sunlit ivory-fawn coat grading from smoky grey hump/shoulders to warm cream flanks
  const g = ctx.createLinearGradient(0, 0, 0, 256);
  g.addColorStop(0.00, "#8f8980");
  g.addColorStop(0.26, "#b4ab9c");
  g.addColorStop(0.55, "#d8cfbe");
  g.addColorStop(0.84, "#cdc2ae");
  g.addColorStop(1.00, "#a89d8c");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 256, 256);

  // Broad warm-tan dorsal shading + subtle flank mottling
  const d = ctx.createLinearGradient(76, 0, 180, 0);
  d.addColorStop(0.0, "rgba(96, 86, 74, 0.0)");
  d.addColorStop(0.5, "rgba(92, 82, 70, 0.34)");
  d.addColorStop(1.0, "rgba(96, 86, 74, 0.0)");
  ctx.fillStyle = d;
  ctx.fillRect(76, 0, 104, 256);

  for (let i = 0; i < 65; i++) {
    ctx.fillStyle = r() > 0.5 ? "rgba(138, 126, 108, 0.14)" : "rgba(232, 224, 206, 0.14)";
    ctx.beginPath();
    ctx.arc(r() * 256, r() * 256, 12 + r() * 26, 0, TAU);
    ctx.fill();
  }

  for (let i = 0; i < 420; i++) {
    const x = r() * 256;
    const y = r() * 256;
    ctx.strokeStyle = r() > 0.5 ? "rgba(248, 240, 222, 0.18)" : "rgba(102, 92, 78, 0.15)";
    ctx.lineWidth = 1.0;
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(x + (r() - 0.5) * 1.2, y + 6 + r() * 8);
    ctx.stroke();
  }
  return finalizeTex(c, { repeatX: true });
}

export function createFaunaTextures() {
  return {
    chitalCoat: buildChitalCoatTexture(),
    peafowlTrain: buildPeafowlTrainTexture(),
    peafowlBody: buildPeafowlBodyTexture(),
    elephantSkin: buildElephantSkinTexture(),
    zebuCoat: buildZebuCoatTexture(),
  };
}
