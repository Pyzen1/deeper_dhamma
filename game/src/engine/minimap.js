/**
 * Illustrated topographic minimap for Pāṭipada's 760x760 Ancient India world.
 * Bakes elevation hillshade, water/fords, ochre paths, and hero tree canopies once
 * per loaded location into an offscreen canvas; draws live walker arrow, camera wedge,
 * and landmark markers every frame.
 */

export const MINIMAP_MIN_X = -112;
export const MINIMAP_MAX_X = 96;
export const MINIMAP_MIN_Z = -96;
export const MINIMAP_MAX_Z = 100;

function hexToRgb(hex, fallback = [140, 120, 90]) {
  if (!hex || typeof hex !== "string") return fallback;
  const clean = hex.replace("#", "");
  if (clean.length !== 6) return fallback;
  const n = parseInt(clean, 16);
  if (Number.isNaN(n)) return fallback;
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function mixRgb(a, b, t) {
  const k = Math.max(0, Math.min(1, t));
  return [
    a[0] + (b[0] - a[0]) * k,
    a[1] + (b[1] - a[1]) * k,
    a[2] + (b[2] - a[2]) * k,
  ];
}

function speciesDotColor(species) {
  switch (species) {
    case "palasa": return "rgba(236, 98, 38, 0.88)";
    case "campaka": return "rgba(244, 218, 138, 0.88)";
    case "acacia": return "rgba(130, 146, 78, 0.82)";
    case "nimba": return "rgba(96, 136, 62, 0.84)";
    case "palmyra": return "rgba(104, 134, 62, 0.86)";
    case "bamboo": return "rgba(136, 164, 68, 0.86)";
    case "pipal": return "rgba(74, 134, 58, 0.88)";
    default: return "rgba(56, 108, 46, 0.84)";
  }
}

export class Minimap {
  /**
   * @param {HTMLCanvasElement} canvas
   * @param {object} callbacks
   * @param {(wx:number, wz:number)=>void} callbacks.onJump
   */
  constructor(canvas, { onJump } = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.onJump = onJump;
    this.res = canvas.width;
    this.baseCanvas = document.createElement("canvas");
    this.baseCanvas.width = this.res;
    this.baseCanvas.height = this.res;
    this.baseCtx = this.baseCanvas.getContext("2d");
    this.zones = [];

    this._onClick = (e) => {
      if (!this.onJump) return;
      const rect = this.canvas.getBoundingClientRect();
      const u = (e.clientX - rect.left) / rect.width;
      const v = (e.clientY - rect.top) / rect.height;
      const wx = MINIMAP_MIN_X + u * (MINIMAP_MAX_X - MINIMAP_MIN_X);
      const wz = MINIMAP_MIN_Z + v * (MINIMAP_MAX_Z - MINIMAP_MIN_Z);
      this.onJump(wx, wz);
    };
    this.canvas.addEventListener("click", this._onClick);
  }

  worldToPx(wx, wz) {
    const u = (wx - MINIMAP_MIN_X) / (MINIMAP_MAX_X - MINIMAP_MIN_X);
    const v = (wz - MINIMAP_MIN_Z) / (MINIMAP_MAX_Z - MINIMAP_MIN_Z);
    return [u * this.res, v * this.res];
  }

  /**
   * Bakes the static topographic map for the newly loaded location.
   * @param {object} data
   */
  bake(data) {
    const { recipe, terrainField, trailField, heroTrees } = data;
    this.zones = recipe?.zones || [];
    const w = this.res;
    const h = this.res;
    const img = this.baseCtx.createImageData(w, h);
    const px = img.data;

    const pal = recipe.palette || {};
    const wat = recipe.water || {};
    const soilA = hexToRgb(pal.soilTintA, [188, 150, 102]);
    const soilB = hexToRgb(pal.soilTintB, [84, 124, 58]);
    const cliff = hexToRgb(pal.cliffTint, [138, 124, 110]);
    const shore = hexToRgb(pal.shoreTint, [218, 198, 160]);
    const deep = hexToRgb(wat.deepCol, [24, 82, 92]);
    const deep2 = hexToRgb(wat.secondaryDeepCol || wat.deepCol, deep);
    const shoal = hexToRgb(wat.shoalCol, [126, 190, 186]);
    const snow = [234, 240, 244];
    const pathCol = mixRgb(soilA, [216, 168, 108], 0.55);

    const aridity = pal.aridity ?? 0.22;
    const slopeStart = pal.slopeRockStart ?? 0.28;
    const wl = terrainField.waterLevel;
    const isSangam = wat.mode === "confluence_sangam";
    const hasNorthSnow = Boolean(recipe.relief?.northHimalaya);
    const isDryNullah = wat.mode === "dry_nullah_or_tanks" && recipe.archetypeId === "magadha_quartzite_hills";

    for (let py = 0; py < h; py++) {
      const wz = MINIMAP_MIN_Z + (py / h) * (MINIMAP_MAX_Z - MINIMAP_MIN_Z);
      for (let pxX = 0; pxX < w; pxX++) {
        const wx = MINIMAP_MIN_X + (pxX / w) * (MINIMAP_MAX_X - MINIMAP_MIN_X);
        const y = terrainField.getTerrainHeight(wx, wz);
        const yE = terrainField.getTerrainHeight(wx + 1.6, wz);
        const yS = terrainField.getTerrainHeight(wx, wz + 1.6);
        const dx = (yE - y) / 1.6;
        const dz = (yS - y) / 1.6;
        const slope = 1.0 - 1.0 / Math.sqrt(1.0 + dx * dx + dz * dz);
        // Subtle NW directional hillshade
        const shade = Math.max(0.62, Math.min(1.24, 1.0 - dx * 0.42 - dz * 0.36));

        const rsd = terrainField.getRiverSignedDistance(wx, wz);
        const psd = terrainField.getPondSignedDistance(wx, wz);
        const inWater = (!isDryNullah && rsd < 2.2 && y < wl + 0.03) || (psd < 1.6 && y < wl + 0.03);

        let rgb;
        if (inWater) {
          const depthT = Math.max(0, Math.min(1, (wl - y) / 1.4));
          const targetDeep = isSangam
            ? mixRgb(deep, deep2, Math.max(0, Math.min(1, (wx - 10 + wz * 0.25) / 20)))
            : deep;
          rgb = mixRgb(shoal, targetDeep, depthT);
        } else {
          const coverT = Math.max(0, Math.min(1, trailField.get(wx, wz, 2) * (1.0 - aridity * 0.55)));
          rgb = mixRgb(soilA, soilB, coverT * 0.85);
          const shoreT = 1.0 - Math.max(0, Math.min(1, (y - wl + 0.1) / 0.72));
          if (!isDryNullah && rsd < 14 || psd < 8) {
            rgb = mixRgb(rgb, shore, shoreT * 0.72);
          }
          const pathMask = trailField.get(wx, wz, 0);
          if (pathMask > 0.12) {
            rgb = mixRgb(rgb, pathCol, Math.min(0.88, pathMask * 0.92));
          }
          const rockT = Math.max(0, Math.min(1, (slope - slopeStart * 0.5) / (slopeStart * 0.85)));
          if (rockT > 0) rgb = mixRgb(rgb, cliff, rockT * 0.88);
          if (hasNorthSnow && y > 18 && wz < -68) {
            rgb = mixRgb(rgb, snow, Math.min(0.7, (y - 18) / 20));
          }
          rgb = [rgb[0] * shade, rgb[1] * shade, rgb[2] * shade];
        }

        const idx = (py * w + pxX) * 4;
        px[idx] = Math.max(0, Math.min(255, rgb[0]));
        px[idx + 1] = Math.max(0, Math.min(255, rgb[1]));
        px[idx + 2] = Math.max(0, Math.min(255, rgb[2]));
        px[idx + 3] = 255;
      }
    }
    this.baseCtx.putImageData(img, 0, 0);

    // Subtle walkable boundary frame (X: -92..74, Z: -74..78)
    const [bx0, bz0] = this.worldToPx(-92, -74);
    const [bx1, bz1] = this.worldToPx(74, 78);
    this.baseCtx.strokeStyle = "rgba(232, 198, 128, 0.34)";
    this.baseCtx.lineWidth = 1;
    this.baseCtx.setLineDash([4, 3]);
    this.baseCtx.strokeRect(bx0, bz0, bx1 - bx0, bz1 - bz0);
    this.baseCtx.setLineDash([]);

    // Hero tree canopy dots
    for (const t of heroTrees || []) {
      const [tx, ty] = this.worldToPx(t.x, t.z);
      const r = t.species === "banyan" || t.species === "pipal" ? 3.2 : 2.1;
      this.baseCtx.fillStyle = speciesDotColor(t.species);
      this.baseCtx.beginPath();
      this.baseCtx.arc(tx, ty, r, 0, Math.PI * 2);
      this.baseCtx.fill();
    }

    // Landmark pins
    for (const z of this.zones) {
      const [zx, zy] = this.worldToPx(z.x, z.z);
      this.baseCtx.fillStyle = "rgba(24, 18, 12, 0.78)";
      this.baseCtx.beginPath();
      this.baseCtx.arc(zx, zy, 3.8, 0, Math.PI * 2);
      this.baseCtx.fill();
      this.baseCtx.strokeStyle = "#e8c474";
      this.baseCtx.lineWidth = 1.25;
      this.baseCtx.stroke();
    }
  }

  /**
   * Renders dynamic player arrow & camera view wedge over the cached map.
   * @param {{x:number, z:number}} pos
   * @param {number} facingYaw
   * @param {number} cameraYaw
   * @param {{x:number, z:number}|null} walkTarget
   */
  render(pos, facingYaw, cameraYaw, walkTarget = null) {
    const ctx = this.ctx;
    ctx.drawImage(this.baseCanvas, 0, 0);

    // Optional walk destination pulse
    if (walkTarget) {
      const [tx, ty] = this.worldToPx(walkTarget.x, walkTarget.z);
      ctx.strokeStyle = "rgba(244, 220, 160, 0.9)";
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.arc(tx, ty, 4.2, 0, Math.PI * 2);
      ctx.stroke();
    }

    const [px, py] = this.worldToPx(pos.x, pos.z);

    // Subtle camera forward look wedge
    const lookAngle = Math.atan2(-Math.cos(cameraYaw), -Math.sin(cameraYaw));
    ctx.fillStyle = "rgba(255, 232, 178, 0.16)";
    ctx.beginPath();
    ctx.moveTo(px, py);
    ctx.arc(px, py, 20, lookAngle - 0.42, lookAngle + 0.42);
    ctx.closePath();
    ctx.fill();

    // Saffron-gold walker chevron pointing along facingYaw
    const heading = Math.atan2(Math.cos(facingYaw), Math.sin(facingYaw));
    ctx.save();
    ctx.translate(px, py);
    ctx.rotate(heading);
    ctx.fillStyle = "#f2a03d";
    ctx.strokeStyle = "#1a120a";
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    ctx.moveTo(6.5, 0);
    ctx.lineTo(-4.5, 4.2);
    ctx.lineTo(-2.5, 0);
    ctx.lineTo(-4.5, -4.2);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    ctx.restore();

    // Tiny compass N indicator
    ctx.fillStyle = "rgba(20, 15, 10, 0.72)";
    ctx.beginPath();
    ctx.arc(this.res * 0.5, 10, 7.5, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#e8c474";
    ctx.font = "bold 9px Georgia, serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("N", this.res * 0.5, 10.5);
  }
}
