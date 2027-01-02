/**
 * Fixed north-up proportional topographic minimap for The Awakened One: Path of the Buddha:
 *   - Calm non-spinning atlas locked 1:1 to playable world bounds (166 x 152 m)
 *   - Crisp square-cornered upright white camera view box clamped to map edges
 *   - External toolbar compass (circle + radial camera-heading line + N/E/S/W)
 */

import {
  PLAYABLE_MIN_X,
  PLAYABLE_MAX_X,
  PLAYABLE_MIN_Z,
  PLAYABLE_MAX_Z,
  MINIMAP_VIEW_PAD,
  MINIMAP_WIDTH,
  MINIMAP_HEIGHT,
} from "./world_bounds.js";

export const MINIMAP_MIN_X = PLAYABLE_MIN_X;
export const MINIMAP_MAX_X = PLAYABLE_MAX_X;
export const MINIMAP_MIN_Z = PLAYABLE_MIN_Z;
export const MINIMAP_MAX_Z = PLAYABLE_MAX_Z;
export { MINIMAP_VIEW_PAD, MINIMAP_WIDTH, MINIMAP_HEIGHT };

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
   * @param {(wx:number, wz:number)=>void} [callbacks.onPan]
   * @param {()=>void} [callbacks.onResetFocus]
   * @param {(deltaZoom:number)=>void} [callbacks.onZoom]
   */
  constructor(canvas, { onPan, onResetFocus, onZoom } = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.onPan = onPan;
    this.onResetFocus = onResetFocus;
    this.onZoom = onZoom;
    this.width = canvas.width;
    this.height = canvas.height;
    this.baseCanvas = document.createElement("canvas");
    this.baseCanvas.width = this.width;
    this.baseCanvas.height = this.height;
    this.baseCtx = this.baseCanvas.getContext("2d");
    this.zones = [];
    this.dragging = false;

    const eventToCanvasPx = (e) => {
      const rect = this.canvas.getBoundingClientRect();
      return [
        ((e.clientX - rect.left) / rect.width) * this.width,
        ((e.clientY - rect.top) / rect.height) * this.height,
      ];
    };

    const pxToWorld = (mx, my) => {
      const u = Math.max(0, Math.min(1, mx / this.width));
      const v = Math.max(0, Math.min(1, my / this.height));
      return [
        MINIMAP_MIN_X + u * (MINIMAP_MAX_X - MINIMAP_MIN_X),
        MINIMAP_MIN_Z + v * (MINIMAP_MAX_Z - MINIMAP_MIN_Z),
      ];
    };

    this._onPointerDown = (e) => {
      if (e.button !== 0 && e.pointerType !== "touch") return;
      e.preventDefault();
      e.stopPropagation();
      const [mx, my] = eventToCanvasPx(e);
      this.dragging = true;
      this.canvas.setPointerCapture?.(e.pointerId);
      const [wx, wz] = pxToWorld(mx, my);
      this.onPan?.(wx, wz);
    };
    this._onPointerMove = (e) => {
      if (!this.dragging) {
        this.canvas.style.cursor = "grab";
        return;
      }
      e.preventDefault();
      const [mx, my] = eventToCanvasPx(e);
      const [wx, wz] = pxToWorld(mx, my);
      this.onPan?.(wx, wz);
    };
    this._onPointerUp = (e) => {
      if (!this.dragging) return;
      this.dragging = false;
      this.canvas.releasePointerCapture?.(e.pointerId);
    };
    this._onDoubleClick = (e) => {
      e.preventDefault();
      e.stopPropagation();
      this.onResetFocus?.();
    };
    this._onWheel = (e) => {
      e.preventDefault();
      e.stopPropagation();
      this.onZoom?.(e.deltaY * 0.02);
    };

    this.canvas.addEventListener("pointerdown", this._onPointerDown);
    this.canvas.addEventListener("pointermove", this._onPointerMove);
    this.canvas.addEventListener("pointerup", this._onPointerUp);
    this.canvas.addEventListener("pointercancel", this._onPointerUp);
    this.canvas.addEventListener("dblclick", this._onDoubleClick);
    this.canvas.addEventListener("wheel", this._onWheel, { passive: false });
  }

  dispose() {
    this.canvas.removeEventListener("pointerdown", this._onPointerDown);
    this.canvas.removeEventListener("pointermove", this._onPointerMove);
    this.canvas.removeEventListener("pointerup", this._onPointerUp);
    this.canvas.removeEventListener("pointercancel", this._onPointerUp);
    this.canvas.removeEventListener("dblclick", this._onDoubleClick);
    this.canvas.removeEventListener("wheel", this._onWheel);
  }

  worldToPx(wx, wz) {
    const u = (wx - MINIMAP_MIN_X) / (MINIMAP_MAX_X - MINIMAP_MIN_X);
    const v = (wz - MINIMAP_MIN_Z) / (MINIMAP_MAX_Z - MINIMAP_MIN_Z);
    return [u * this.width, v * this.height];
  }

  /**
   * Bakes the static north-up topographic map matching exact playable world edges.
   * @param {object} data
   */
  bake(data) {
    const { recipe, terrainField, trailField, heroTrees, settlementFootprints, moats } = data;
    this.zones = recipe?.zones || [];
    const w = this.width;
    const h = this.height;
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
          if ((!isDryNullah && rsd < 14) || psd < 8) {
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

    // Defensive moats (parikha) rendered in muted teal before ramparts
    for (const m of moats || []) {
      const [mx, my] = this.worldToPx(m.x, m.z);
      const scaleX = this.width / (MINIMAP_MAX_X - MINIMAP_MIN_X);
      const scaleZ = this.height / (MINIMAP_MAX_Z - MINIMAP_MIN_Z);
      this.baseCtx.fillStyle = "rgba(38, 108, 114, 0.88)";
      this.baseCtx.fillRect(mx - (m.w * scaleX) * 0.5, my - (m.d * scaleZ) * 0.5, Math.max(1.5, m.w * scaleX), Math.max(2, m.d * scaleZ));
    }

    // Ancient Indian settlement & monastic footprints (terracotta roofs / ramparts / timber / fields)
    for (const fp of settlementFootprints || []) {
      const [fx, fy] = this.worldToPx(fp.x, fp.z);
      const scaleX = this.width / (MINIMAP_MAX_X - MINIMAP_MIN_X);
      const scaleZ = this.height / (MINIMAP_MAX_Z - MINIMAP_MIN_Z);
      const fwPx = Math.max(1.6, fp.w * scaleX);
      const fdPx = Math.max(1.6, fp.d * scaleZ);
      this.baseCtx.save();
      this.baseCtx.translate(fx, fy);
      this.baseCtx.rotate(-fp.yaw);
      if (fp.kind === "bunded_fields") {
        this.baseCtx.fillStyle = "rgba(128, 152, 68, 0.62)";
        this.baseCtx.fillRect(-fwPx * 0.5, -fdPx * 0.5, fwPx, fdPx);
        this.baseCtx.strokeStyle = "rgba(116, 86, 52, 0.65)";
        this.baseCtx.lineWidth = 0.7;
        this.baseCtx.strokeRect(-fwPx * 0.5, -fdPx * 0.5, fwPx, fdPx);
      } else if (fp.kind === "vedika_enclosure") {
        this.baseCtx.strokeStyle = "rgba(124, 82, 48, 0.85)";
        this.baseCtx.lineWidth = 1.0;
        this.baseCtx.beginPath();
        this.baseCtx.arc(0, 0, fwPx * 0.45, 0, Math.PI * 2);
        this.baseCtx.stroke();
      } else if (fp.kind === "ring_well") {
        this.baseCtx.fillStyle = "rgba(156, 86, 56, 0.92)";
        this.baseCtx.beginPath();
        this.baseCtx.arc(0, 0, Math.max(1.6, fwPx * 0.35), 0, Math.PI * 2);
        this.baseCtx.fill();
      } else if (fp.kind === "city_gate" || fp.kind === "rampart" || fp.kind === "bastion") {
        this.baseCtx.fillStyle = "rgba(148, 66, 44, 0.94)";
        this.baseCtx.fillRect(-fwPx * 0.5, -fdPx * 0.5, fwPx, fdPx);
        this.baseCtx.strokeStyle = "rgba(62, 34, 20, 0.72)";
        this.baseCtx.lineWidth = 0.6;
        this.baseCtx.strokeRect(-fwPx * 0.5, -fdPx * 0.5, fwPx, fdPx);
      } else if (fp.kind === "compound_wall") {
        this.baseCtx.fillStyle = "rgba(196, 152, 108, 0.82)";
        this.baseCtx.fillRect(-fwPx * 0.5, -fdPx * 0.5, fwPx, Math.max(1.0, fdPx));
      } else if (fp.kind === "stall" || fp.kind === "props" || fp.kind === "bullock_cart" || fp.kind === "causeway") {
        this.baseCtx.fillStyle = "rgba(212, 160, 88, 0.82)";
        this.baseCtx.fillRect(-fwPx * 0.5, -fdPx * 0.5, fwPx, fdPx);
      } else {
        this.baseCtx.fillStyle = fp.kind === "kuti" || fp.kind === "village_hut" || fp.kind === "cankama"
          ? "rgba(194, 154, 86, 0.90)"
          : "rgba(178, 86, 54, 0.92)";
        this.baseCtx.fillRect(-fwPx * 0.5, -fdPx * 0.5, fwPx, fdPx);
        this.baseCtx.strokeStyle = "rgba(74, 42, 24, 0.65)";
        this.baseCtx.lineWidth = 0.6;
        this.baseCtx.strokeRect(-fwPx * 0.5, -fdPx * 0.5, fwPx, fdPx);
      }
      this.baseCtx.restore();
    }

    // Hero tree canopy dots scaled subtly by tree height & spread
    for (const t of heroTrees || []) {
      const [tx, ty] = this.worldToPx(t.x, t.z);
      const baseR = t.species === "banyan" || t.species === "pipal" ? 3.0 : 1.95;
      const r = Math.max(1.2, Math.min(5.0, baseR * Math.pow(t.h / 13.0, 0.55) * (0.78 + (t.spread ?? 1) * 0.22)));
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
   * Renders the calm north-up map, upright white view box, and walker chevron.
   * @param {{x:number, z:number}} pos
   * @param {number} facingYaw
   * @param {{x:number, z:number}|null} walkTarget
   * @param {{x:number, z:number}|null} cameraFocus
   * @param {{cx:number, cz:number, halfW:number, halfH:number}|null} viewRect
   */
  render(pos, facingYaw, walkTarget = null, cameraFocus = null, viewRect = null) {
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
    const [fx, fy] = cameraFocus ? this.worldToPx(cameraFocus.x, cameraFocus.z) : [px, py];

    // Subtle dashed tether when camera view box is panned away from character
    if (cameraFocus) {
      ctx.strokeStyle = "rgba(255, 240, 198, 0.45)";
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(px, py);
      ctx.lineTo(fx, fy);
      ctx.stroke();
      ctx.setLineDash([]);
    }

    // Crisp axis-aligned square-cornered white view box clamped to minimap edges
    if (viewRect) {
      const [x0, y0] = this.worldToPx(viewRect.cx - viewRect.halfW, viewRect.cz - viewRect.halfH);
      const [x1, y1] = this.worldToPx(viewRect.cx + viewRect.halfW, viewRect.cz + viewRect.halfH);
      const pad = MINIMAP_VIEW_PAD;
      const rw = Math.min(this.width - pad * 2, Math.max(6, x1 - x0));
      const rh = Math.min(this.height - pad * 2, Math.max(6, y1 - y0));
      const bx = Math.max(pad, Math.min(this.width - pad - rw, x0));
      const by = Math.max(pad, Math.min(this.height - pad - rh, y0));

      ctx.save();
      ctx.lineJoin = "miter";
      ctx.fillStyle = "rgba(255, 250, 232, 0.07)";
      ctx.fillRect(bx, by, rw, rh);
      ctx.strokeStyle = "rgba(12, 9, 6, 0.62)";
      ctx.lineWidth = 3.6;
      ctx.strokeRect(bx, by, rw, rh);
      ctx.strokeStyle = "rgba(255, 251, 238, 0.96)";
      ctx.lineWidth = 1.9;
      ctx.strokeRect(bx, by, rw, rh);
      ctx.restore();
    }

    // Saffron-gold walker chevron pointing along true world facingYaw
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
  }
}

/**
 * Renders the external toolbar compass: circle with N/E/S/W cardinal references
 * and a radial line pointing in the live camera forward direction.
 * @param {HTMLCanvasElement} canvas
 * @param {number} cameraYaw
 */
export function renderCompass(canvas, cameraYaw) {
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  const cx = w * 0.5;
  const cy = h * 0.5;
  const r = Math.min(w, h) * 0.22;
  const labelDist = r + w * 0.14;

  const normYaw = Math.abs(Math.atan2(Math.sin(cameraYaw), Math.cos(cameraYaw)));
  const isNorth = normYaw < 0.04;
  const lookAngle = Math.atan2(-Math.cos(cameraYaw), -Math.sin(cameraYaw));

  ctx.clearRect(0, 0, w, h);

  // Dial fill & rim
  ctx.save();
  ctx.fillStyle = isNorth ? "rgba(20, 15, 10, 0.85)" : "rgba(76, 50, 20, 0.9)";
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.fill();
  ctx.strokeStyle = isNorth ? "rgba(232, 196, 116, 0.6)" : "#f6dfa4";
  ctx.lineWidth = w * 0.028;
  ctx.stroke();

  // Subtle cardinal ticks inside the circle
  ctx.strokeStyle = "rgba(232, 196, 116, 0.42)";
  ctx.lineWidth = w * 0.02;
  for (const a of [0, Math.PI * 0.5, Math.PI]) {
    ctx.beginPath();
    ctx.moveTo(cx + Math.cos(a) * (r - w * 0.055), cy + Math.sin(a) * (r - w * 0.055));
    ctx.lineTo(cx + Math.cos(a) * (r - w * 0.01), cy + Math.sin(a) * (r - w * 0.01));
    ctx.stroke();
  }
  // Highlighted North tick at 12 o'clock
  ctx.strokeStyle = "#f2a03d";
  ctx.lineWidth = w * 0.03;
  ctx.beginPath();
  ctx.moveTo(cx, cy - r + w * 0.072);
  ctx.lineTo(cx, cy - r + w * 0.01);
  ctx.stroke();

  // Radial heading line from center toward camera forward direction
  const lineLen = r - w * 0.04;
  ctx.strokeStyle = isNorth ? "#f6e4bc" : "#fff7e4";
  ctx.lineWidth = w * 0.04;
  ctx.lineCap = "round";
  ctx.beginPath();
  ctx.moveTo(cx, cy);
  ctx.lineTo(cx + Math.cos(lookAngle) * lineLen, cy + Math.sin(lookAngle) * lineLen);
  ctx.stroke();

  // Center pivot dot
  ctx.fillStyle = isNorth ? "#e8c474" : "#f2a03d";
  ctx.beginPath();
  ctx.arc(cx, cy, w * 0.04, 0, Math.PI * 2);
  ctx.fill();

  // Larger cardinal direction labels around the dial (uniform size, weight, and color)
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.font = `700 ${Math.round(w * 0.21)}px Georgia, serif`;
  ctx.fillStyle = isNorth ? "#f2a03d" : "#ffd28a";
  ctx.fillText("N", cx, cy - labelDist);
  ctx.fillText("E", cx + labelDist, cy + 0.5);
  ctx.fillText("S", cx, cy + labelDist + 0.5);
  ctx.fillText("W", cx - labelDist, cy + 0.5);
  ctx.restore();
}

/**
 * Renders the external toolbar pitch indicator matching the compass style:
 * a crisp quarter-circle wedge (0°..90°) with allowed-range arc, default tick,
 * live radial elevation arm, and a large degree readout underneath.
 * @param {HTMLCanvasElement} canvas
 * @param {number} pitchRad
 * @param {number} defaultPitchRad
 * @param {number} minPitchRad
 * @param {number} maxPitchRad
 */
export function renderPitchDial(canvas, pitchRad, defaultPitchRad, minPitchRad, maxPitchRad) {
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  const cx = w * 0.5;

  const isDefault = Math.abs(pitchRad - defaultPitchRad) < 0.01;
  ctx.clearRect(0, 0, w, h);

  // Quarter-circle wedge centered horizontally above the large degree readout
  const qr = Math.min(w, h) * 0.44;
  const ax = cx - qr * 0.48;
  const ay = h * 0.58;

  const bottomArc = Math.max(0, -minPitchRad);

  ctx.save();
  ctx.fillStyle = isDefault ? "rgba(20, 15, 10, 0.85)" : "rgba(76, 50, 20, 0.9)";
  ctx.beginPath();
  ctx.moveTo(ax, ay);
  ctx.lineTo(ax + Math.cos(bottomArc) * qr, ay + Math.sin(bottomArc) * qr);
  ctx.arc(ax, ay, qr, bottomArc, -Math.PI * 0.5, true);
  ctx.closePath();
  ctx.fill();
  ctx.strokeStyle = isDefault ? "rgba(232, 196, 116, 0.6)" : "#f6dfa4";
  ctx.lineWidth = w * 0.028;
  ctx.lineJoin = "round";
  ctx.stroke();

  if (bottomArc > 0) {
    ctx.strokeStyle = "rgba(232, 196, 116, 0.26)";
    ctx.lineWidth = w * 0.016;
    ctx.beginPath();
    ctx.moveTo(ax, ay);
    ctx.lineTo(ax + qr * 0.96, ay);
    ctx.stroke();
  }

  // Subtle highlight showing allowed pitch range [minPitchRad, maxPitchRad] along rim
  ctx.strokeStyle = "rgba(242, 160, 61, 0.42)";
  ctx.lineWidth = w * 0.036;
  ctx.beginPath();
  ctx.arc(ax, ay, qr - w * 0.022, -maxPitchRad, -minPitchRad, false);
  ctx.stroke();

  // Amber tick marking default pitch angle along the rim
  const defR0 = qr * 0.72;
  const defR1 = qr * 1.02;
  ctx.strokeStyle = "#f2a03d";
  ctx.lineWidth = w * 0.032;
  ctx.lineCap = "round";
  ctx.beginPath();
  ctx.moveTo(ax + Math.cos(-defaultPitchRad) * defR0, ay + Math.sin(-defaultPitchRad) * defR0);
  ctx.lineTo(ax + Math.cos(-defaultPitchRad) * defR1, ay + Math.sin(-defaultPitchRad) * defR1);
  ctx.stroke();

  // Live pitch radial arm
  const armLen = qr * 0.92;
  ctx.strokeStyle = isDefault ? "#f6e4bc" : "#fff7e4";
  ctx.lineWidth = w * 0.042;
  ctx.lineCap = "round";
  ctx.beginPath();
  ctx.moveTo(ax, ay);
  ctx.lineTo(ax + Math.cos(-pitchRad) * armLen, ay + Math.sin(-pitchRad) * armLen);
  ctx.stroke();

  // Pivot dot
  ctx.fillStyle = isDefault ? "#e8c474" : "#f2a03d";
  ctx.beginPath();
  ctx.arc(ax, ay, w * 0.04, 0, Math.PI * 2);
  ctx.fill();

  // Large degree readout underneath, matching compass font size/weight/color
  const deg = Math.round((pitchRad * 180) / Math.PI);
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.font = `700 ${Math.round(w * 0.24)}px Georgia, serif`;
  ctx.fillStyle = isDefault ? "#f2a03d" : "#ffd28a";
  ctx.fillText(`${deg}°`, cx, h * 0.8);
  ctx.restore();
}
