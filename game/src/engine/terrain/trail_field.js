/**
 * RGBA DataTexture field storing pilgrim paths (R), baked ambient occlusion dabs (G),
 * and biome forest cover mask (B).
 */
import * as THREE from "three";
import { clamp01, smoothstep } from "../math_utils.js";
import { FIELD_SIZE, FIELD_HALF, FIELD_RES } from "../world_bounds.js";

export class TrailField {
  constructor(recipe, terrainField) {
    this.pixels = new Uint8Array(FIELD_RES * FIELD_RES * 4);
    this._paintPathsAndBiomes(recipe, terrainField);
  }

  _paintPathsAndBiomes(recipe, tf) {
    const zones = recipe.zones || [];
    if (zones.length >= 2) {
      const pathPts = zones.map((z) => [z.x, z.z]);
      const curve = new THREE.CatmullRomCurve3(pathPts.map(([x, z]) => new THREE.Vector3(x, 0, z)));
      const samples = Math.ceil(curve.getLength() * 3.5);
      for (let i = 0; i <= samples; i++) {
        const pt = curve.getPoint(i / samples);
        const w = 3.2 * (1 + 0.12 * Math.sin(i * 0.08));
        if (tf.getWaterSignedDistance(pt.x, pt.z) > -1.0 || tf.isWalkableWaterFord(pt.x, pt.z)) {
          this.dab(pt.x, pt.z, w, 0, 0.92);
        }
      }
      for (const z of zones) {
        this.dab(z.x, z.z, 6.2, 0, 0.72);
      }
    }

    const hwyPts = [[-96, -24], [-40, -22], [12, -20], [54, -18]];
    const hCurve = new THREE.CatmullRomCurve3(hwyPts.map(([x, z]) => new THREE.Vector3(x, 0, z)));
    for (let i = 0; i <= 220; i++) {
      const pt = hCurve.getPoint(i / 220);
      if (tf.getWaterSignedDistance(pt.x, pt.z) > 0.5) this.dab(pt.x, pt.z, 3.6, 0, 0.85);
    }

    const aridity = recipe.palette.aridity ?? 0.22;
    for (let py = 0; py < FIELD_RES; py++) {
      const z = (py / FIELD_RES) * FIELD_SIZE - FIELD_HALF;
      for (let px = 0; px < FIELD_RES; px++) {
        const x = (px / FIELD_RES) * FIELD_SIZE - FIELD_HALF;
        const idx = 4 * (py * FIELD_RES + px);
        const waterProx = 1 - smoothstep(2.0, 18.0, tf.getWaterSignedDistance(x, z));
        const forestMask =
          recipe.archetypeId === "kosala_monastery_park"
            ? Math.max(
                (1 - smoothstep(24, 56, Math.hypot((x + 36) * 0.85, (z - 46) * 0.9))) * 0.95,
                waterProx * 0.75
              )
            : clamp01((1.0 - aridity) * 0.72 + waterProx * 0.45);
        this.pixels[idx + 2] = Math.round(clamp01(forestMask) * 255);
      }
    }
    if (tf.tank) {
      this.dab(tf.tank.x, tf.tank.z, Math.max(tf.tank.rx, tf.tank.rz) + 1.5, 1, 0.58);
    }
  }

  dab(wx, wz, radius, ch, strength) {
    const scale = FIELD_RES / FIELD_SIZE;
    const cx = (wx + FIELD_HALF) * scale;
    const cz = (wz + FIELD_HALF) * scale;
    const rPx = radius * scale;
    const invR2 = 1 / (rPx * rPx);
    const valMax = 255 * strength;
    const minX = Math.max(0, Math.floor(cx - rPx));
    const maxX = Math.min(FIELD_RES - 1, Math.ceil(cx + rPx));
    const minZ = Math.max(0, Math.floor(cz - rPx));
    const maxZ = Math.min(FIELD_RES - 1, Math.ceil(cz + rPx));
    for (let pz = minZ; pz <= maxZ; pz++) {
      const dz2 = (pz - cz) * (pz - cz);
      for (let px = minX; px <= maxX; px++) {
        const d2 = ((px - cx) * (px - cx) + dz2) * invR2;
        if (d2 >= 1) continue;
        const fall = 1 - d2;
        const v = Math.min(255, Math.round(valMax * fall * fall));
        const idx = 4 * (pz * FIELD_RES + px) + ch;
        if (v > this.pixels[idx]) this.pixels[idx] = v;
      }
    }
  }

  get(wx, wz, ch = 0) {
    const px = Math.round(((wx + FIELD_HALF) * FIELD_RES) / FIELD_SIZE);
    const pz = Math.round(((wz + FIELD_HALF) * FIELD_RES) / FIELD_SIZE);
    if (px < 0 || px >= FIELD_RES || pz < 0 || pz >= FIELD_RES) return 0;
    return this.pixels[4 * (pz * FIELD_RES + px) + ch] / 255;
  }

  createTexture() {
    const tex = new THREE.DataTexture(this.pixels, FIELD_RES, FIELD_RES, THREE.RGBAFormat);
    tex.magFilter = THREE.LinearFilter;
    tex.minFilter = THREE.LinearFilter;
    tex.wrapS = THREE.ClampToEdgeWrapping;
    tex.wrapT = THREE.ClampToEdgeWrapping;
    tex.needsUpdate = true;
    return tex;
  }
}
