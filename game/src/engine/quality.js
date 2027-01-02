/**
 * Hardware-aware graphics quality profiles with automatic WebGL GPU detection
 * and persistent manual override (`auto` | `low` | `medium` | `high`).
 */

const STORAGE_KEY = "patipada_quality";

export const QUALITY_PROFILES = {
  low: {
    id: "low",
    label: "Low",
    maxDpr: 1.0,
    shadowSize: 1024,
    softShadows: false,
    nearTreesMul: 0.45,
    farTreesMul: 0.40,
    turfMul: 0.35,
    understoryMul: 0.55,
    cityHorizonMul: 0.45,
  },
  medium: {
    id: "medium",
    label: "Med",
    maxDpr: 1.25,
    shadowSize: 1024,
    softShadows: true,
    nearTreesMul: 0.72,
    farTreesMul: 0.65,
    turfMul: 0.65,
    understoryMul: 0.78,
    cityHorizonMul: 0.72,
  },
  high: {
    id: "high",
    label: "High",
    maxDpr: 2.0,
    shadowSize: 2048,
    softShadows: true,
    nearTreesMul: 1.0,
    farTreesMul: 1.0,
    turfMul: 1.0,
    understoryMul: 1.0,
    cityHorizonMul: 1.0,
  },
};

const VALID_MODES = new Set(["auto", "low", "medium", "high"]);

/**
 * Detects a sensible graphics tier from WebGL renderer string, memory, cores, and UA.
 * @param {WebGLRenderingContext|WebGL2RenderingContext|null} gl
 * @returns {"low"|"medium"|"high"}
 */
export function detectHardwareQuality(gl) {
  let gpu = "";
  let maxTex = 4096;
  try {
    if (gl) {
      maxTex = gl.getParameter(gl.MAX_TEXTURE_SIZE) || 4096;
      const ext = gl.getExtension("WEBGL_debug_renderer_info");
      if (ext) {
        gpu = String(gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) || "").toLowerCase();
      } else {
        gpu = String(gl.getParameter(gl.RENDERER) || "").toLowerCase();
      }
    }
  } catch {
    // Ignore restricted debug extension environments
  }

  const ua = typeof navigator !== "undefined" ? String(navigator.userAgent || "").toLowerCase() : "";
  const isMobile = /android|iphone|ipad|ipod|mobile/.test(ua);
  const cores = typeof navigator !== "undefined" ? (navigator.hardwareConcurrency || 0) : 0;
  const memGb = typeof navigator !== "undefined" ? (navigator.deviceMemory || 0) : 0;

  // Software rasterizers, older integrated Intel HD/UHD, mobile GPUs, or tight CPU/RAM
  if (
    maxTex < 4096 ||
    /swiftshader|llvmpipe|software|microsoft basic|subzero/.test(gpu) ||
    /mali|adreno|powervr/.test(gpu) ||
    /intel.*\b(hd|uhd)\s*graphics/.test(gpu) ||
    (memGb > 0 && memGb <= 4) ||
    (cores > 0 && cores <= 4 && isMobile)
  ) {
    return "low";
  }

  // Discrete desktop/workstation GPUs & high-end Apple Silicon
  if (
    /nvidia|geforce|\brtx\b|\bgtx\b|quadro|radeon\s+rx|intel.*\barc\b/.test(gpu) ||
    /apple\s*m\d+\s*(pro|max|ultra)/.test(gpu)
  ) {
    return "high";
  }

  // Modern integrated GPUs (Iris Xe, Apple M1-M4 base, AMD Radeon Vega/Graphics)
  if (/iris|radeon\s*graphics|vega|apple\s*m\d|apple gpu/.test(gpu)) {
    return "medium";
  }

  if (isMobile) return "low";
  if (cores > 0 && cores <= 4) return "low";
  return "medium";
}

export function normalizeQualityMode(raw) {
  const s = String(raw || "").trim().toLowerCase();
  if (s === "med") return "medium";
  return VALID_MODES.has(s) ? s : "auto";
}

export function loadQualityPreference() {
  try {
    return normalizeQualityMode(localStorage.getItem(STORAGE_KEY) || "auto");
  } catch {
    return "auto";
  }
}

export function saveQualityPreference(mode) {
  const norm = normalizeQualityMode(mode);
  try {
    localStorage.setItem(STORAGE_KEY, norm);
  } catch {
    // Ignore private browsing / storage quota errors
  }
  return norm;
}

export function resolveQuality(mode, detectedId) {
  const norm = normalizeQualityMode(mode);
  const id = norm === "auto" ? (QUALITY_PROFILES[detectedId] ? detectedId : "medium") : norm;
  return {
    mode: norm,
    detectedId: QUALITY_PROFILES[detectedId] ? detectedId : "medium",
    profile: QUALITY_PROFILES[id],
  };
}
