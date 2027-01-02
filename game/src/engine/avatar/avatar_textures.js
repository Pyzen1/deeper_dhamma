/**
 * Procedural canvas textures and soft rim shader for monastic robes, cooked rice,
 * contact shadow, and water wading ripples.
 */
import * as THREE from "three";
import { clamp, smoothstep, hash2 } from "../math_utils.js";

/** Fine 512x512 hand-loomed khadi cotton micro-weave (uniform vat-dyed tone). */
export function createFineKhadiTextures() {
  const size = 512;
  const colCanvas = document.createElement("canvas");
  colCanvas.width = size;
  colCanvas.height = size;
  const cCtx = colCanvas.getContext("2d");

  const nrmCanvas = document.createElement("canvas");
  nrmCanvas.width = size;
  nrmCanvas.height = size;
  const nCtx = nrmCanvas.getContext("2d");

  const cImg = cCtx.createImageData(size, size);
  const nImg = nCtx.createImageData(size, size);
  const heights = new Float32Array(size * size);

  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const idx = y * size + x;
      const warp = Math.sin((x / size) * Math.PI * 256) * 0.5 + 0.5;
      const weft = Math.sin((y / size) * Math.PI * 256 + (x & 1) * 1.2) * 0.5 + 0.5;
      const slub = (hash2(Math.floor(x / 8), y) - 0.5) * 0.12 + (hash2(x, Math.floor(y / 10)) - 0.5) * 0.08;
      const dye =
        Math.sin(x * 0.024 + 0.7) * Math.cos(y * 0.019 - 0.4) * 0.016 +
        Math.sin((x - y) * 0.014) * 0.010;
      const vDist = Math.min(x % 256, 256 - (x % 256));
      const hDist = Math.min((y + 64) % 256, 256 - ((y + 64) % 256));
      const stitch = (vDist <= 1 && y % 8 < 4) || (hDist <= 1 && x % 8 < 4) ? -0.055 : 0;

      const weave = (warp * 0.5 + weft * 0.5 - 0.5) * 0.05;
      const luma = clamp(0.96 + weave + slub * 0.25 + dye + stitch * 0.45, 0.80, 1.0);
      heights[idx] = clamp(0.5 + (warp - weft) * 0.18 + slub * 0.35 + stitch * 0.85, 0, 1);

      const p = idx * 4;
      cImg.data[p] = Math.round(luma * 255);
      cImg.data[p + 1] = Math.round(luma * 251);
      cImg.data[p + 2] = Math.round(luma * 245);
      cImg.data[p + 3] = 255;
    }
  }

  const strength = 1.9;
  for (let y = 0; y < size; y++) {
    const ym = (y - 1 + size) % size;
    const yp = (y + 1) % size;
    for (let x = 0; x < size; x++) {
      const xm = (x - 1 + size) % size;
      const xp = (x + 1) % size;
      const dx = (heights[y * size + xp] - heights[y * size + xm]) * strength;
      const dy = (heights[yp * size + x] - heights[ym * size + x]) * strength;
      const dz = 1.0;
      const invLen = 1.0 / Math.hypot(dx, dy, dz);
      const p = (y * size + x) * 4;
      nImg.data[p] = Math.round((-dx * invLen * 0.5 + 0.5) * 255);
      nImg.data[p + 1] = Math.round((dy * invLen * 0.5 + 0.5) * 255);
      nImg.data[p + 2] = Math.round((dz * invLen * 0.5 + 0.5) * 255);
      nImg.data[p + 3] = 255;
    }
  }

  cCtx.putImageData(cImg, 0, 0);
  nCtx.putImageData(nImg, 0, 0);

  const map = new THREE.CanvasTexture(colCanvas);
  map.wrapS = map.wrapT = THREE.RepeatWrapping;
  map.repeat.set(6, 6);
  map.anisotropy = 4;
  map.colorSpace = THREE.SRGBColorSpace;

  const normalMap = new THREE.CanvasTexture(nrmCanvas);
  normalMap.wrapS = normalMap.wrapT = THREE.RepeatWrapping;
  normalMap.repeat.set(6, 6);
  normalMap.anisotropy = 4;
  normalMap.colorSpace = THREE.NoColorSpace;

  return { map, normalMap };
}

export function createContactShadowTexture() {
  const size = 128;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");
  const grad = ctx.createRadialGradient(size / 2, size / 2, 4, size / 2, size / 2, size / 2);
  grad.addColorStop(0.0, "rgba(14, 9, 5, 0.42)");
  grad.addColorStop(0.45, "rgba(14, 9, 5, 0.26)");
  grad.addColorStop(0.75, "rgba(14, 9, 5, 0.08)");
  grad.addColorStop(1.0, "rgba(14, 9, 5, 0.0)");
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, size, size);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

export function createWaterRippleTexture() {
  const size = 128;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");
  const img = ctx.createImageData(size, size);
  const half = size * 0.5;
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const r = Math.hypot(x - half, y - half) / half;
      const ring1 = Math.exp(-Math.pow((r - 0.48) / 0.052, 2));
      const ring2 = Math.exp(-Math.pow((r - 0.78) / 0.045, 2)) * 0.78;
      const inner = Math.exp(-Math.pow((r - 0.24) / 0.042, 2)) * 0.50;
      const a = clamp((ring1 + ring2 + inner) * smoothstep(1.0, 0.84, r), 0, 1);
      const p = (y * size + x) * 4;
      img.data[p] = 235;
      img.data[p + 1] = 244;
      img.data[p + 2] = 240;
      img.data[p + 3] = Math.round(a * 225);
    }
  }
  ctx.putImageData(img, 0, 0);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

export function createRiceTextures() {
  const size = 256;
  const colCanvas = document.createElement("canvas");
  colCanvas.width = size;
  colCanvas.height = size;
  const cCtx = colCanvas.getContext("2d");

  const nrmCanvas = document.createElement("canvas");
  nrmCanvas.width = size;
  nrmCanvas.height = size;
  const nCtx = nrmCanvas.getContext("2d");

  cCtx.fillStyle = "#cfc3aa";
  cCtx.fillRect(0, 0, size, size);
  nCtx.fillStyle = "rgb(128,128,255)";
  nCtx.fillRect(0, 0, size, size);

  for (let i = 0; i < 620; i++) {
    const x = hash2(i * 1.37, 2.91) * size;
    const y = hash2(i * 3.13, 7.17) * size;
    const ang = hash2(i * 5.71, 1.43) * Math.PI;
    const rx = 4.2 + hash2(i * 2.19, 4.31) * 2.2;
    const ry = 2.0 + hash2(i * 6.07, 9.11) * 0.9;
    const shade = 0.90 + hash2(i * 4.53, 8.23) * 0.10;
    const r = Math.round(245 * shade);
    const g = Math.round(238 * shade);
    const b = Math.round(220 * shade);

    for (const ox of [-size, 0, size]) {
      for (const oy of [-size, 0, size]) {
        const px = x + ox;
        const py = y + oy;
        if (px < -10 || px > size + 10 || py < -10 || py > size + 10) continue;

        cCtx.save();
        cCtx.translate(px, py);
        cCtx.rotate(ang);
        cCtx.fillStyle = "rgba(165, 152, 128, 0.45)";
        cCtx.beginPath();
        cCtx.ellipse(0.6, 0.8, rx, ry, 0, 0, Math.PI * 2);
        cCtx.fill();
        cCtx.fillStyle = `rgb(${r},${g},${b})`;
        cCtx.beginPath();
        cCtx.ellipse(0, 0, rx, ry, 0, 0, Math.PI * 2);
        cCtx.fill();
        cCtx.restore();

        nCtx.save();
        nCtx.translate(px, py);
        nCtx.rotate(ang);
        const grad = nCtx.createRadialGradient(-rx * 0.2, -ry * 0.2, 0.2, 0, 0, rx);
        grad.addColorStop(0, "rgb(148,148,255)");
        grad.addColorStop(0.65, "rgb(128,128,235)");
        grad.addColorStop(1, "rgb(100,100,190)");
        nCtx.fillStyle = grad;
        nCtx.beginPath();
        nCtx.ellipse(0, 0, rx, ry, 0, 0, Math.PI * 2);
        nCtx.fill();
        nCtx.restore();
      }
    }
  }

  const map = new THREE.CanvasTexture(colCanvas);
  map.wrapS = map.wrapT = THREE.RepeatWrapping;
  map.repeat.set(2.2, 2.2);
  map.colorSpace = THREE.SRGBColorSpace;

  const normalMap = new THREE.CanvasTexture(nrmCanvas);
  normalMap.wrapS = normalMap.wrapT = THREE.RepeatWrapping;
  normalMap.repeat.set(2.2, 2.2);
  normalMap.colorSpace = THREE.NoColorSpace;

  return { map, normalMap };
}

export function applySoftRimShader(mat, strength = 0.24, sitUniforms = null) {
  mat.onBeforeCompile = (shader) => {
    if (sitUniforms) {
      shader.uniforms.uSitDrape = sitUniforms.uSitDrape;
      shader.uniforms.uSitCutY = sitUniforms.uSitCutY;
      shader.vertexShader =
        `varying float vBindY;\n` +
        shader.vertexShader.replace(
          "#include <begin_vertex>",
          `#include <begin_vertex>\nvBindY = position.y;`
        );
      shader.fragmentShader =
        `uniform float uSitDrape;\nuniform float uSitCutY;\nvarying float vBindY;\n` +
        shader.fragmentShader.replace(
          "#include <clipping_planes_fragment>",
          `#include <clipping_planes_fragment>\nif (uSitDrape > 0.5 && vBindY < uSitCutY) discard;`
        );
    }
    shader.fragmentShader = shader.fragmentShader.replace(
      "#include <lights_fragment_end>",
      `
      #include <lights_fragment_end>
      float rim = pow(1.0 - clamp(dot(normalize(normal), normalize(vViewPosition)), 0.0, 1.0), 2.8);
      reflectedLight.indirectDiffuse += diffuseColor.rgb * rim * ${strength.toFixed(2)};
      `
    );
  };
}
