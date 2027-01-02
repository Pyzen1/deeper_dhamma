/**
 * Parameterized heightmap + hydrology + named-zone field for any Walk Path TerrainRecipe.
 * Also provides sampleSurfaceMotion(x, z, yaw) for 4-point slope & 5-point curved lying fit.
 */
import { lerp, smoothstep, fbm } from "../math_utils.js";
import { TERRAIN_SIZE } from "../world_bounds.js";

const HEIGHT_GRID_N = 513;
const HEIGHT_HALF = TERRAIN_SIZE * 0.5;
const HEIGHT_STEP = TERRAIN_SIZE / (HEIGHT_GRID_N - 1);
const HEIGHT_INV_STEP = 1.0 / HEIGHT_STEP;

export function createTerrainField(recipe) {
  const relief = recipe.relief;
  const water = recipe.water;
  const arch = recipe.archetypeId;
  const seedOff = ((recipe.seed % 997) / 997) * 41.0;
  const waterLevel = water.level ?? -0.38;
  const riverHalfWidth = water.halfWidth ?? 13.5;

  // River centerline X offset by archetype (keeps walkable core clear!)
  const baseRiverX =
    arch === "uruvela_braided_sandbank"
      ? 24.0
      : arch === "gangetic_diara_confluence"
        ? 82.0
        : arch === "middle_ganga_kankar_bluff"
          ? 44.0
          : arch === "malla_sal_river_ford"
            ? 26.0
            : arch === "terai_sal_foothills"
              ? 42.0
              : arch === "magadha_quartzite_hills"
                ? 110.0
                : arch === "western_doab_arid_scrub"
                  ? 26.0
                  : 72.0;

  let tank = null;
  if (water.hasTank) {
    if (arch === "kosala_monastery_park") tank = { x: -58, z: -6, rx: 10.5, rz: 8.2 };
    else if (arch === "terai_sal_foothills") tank = { x: -34, z: -6, rx: 12.0, rz: 9.2 };
    else if (arch === "gangetic_diara_confluence") tank = { x: -42, z: 16, rx: 15.5, rz: 10.5 };
    else if (arch === "malla_sal_river_ford") tank = { x: -44, z: -24, rx: 11.5, rz: 8.6 };
    else if (arch === "magadha_quartzite_hills") tank = null; // Hot spring handled by geology_builder
  }

  function getWaterCenterX(z) {
    const wob =
      arch === "gangetic_diara_confluence"
        ? Math.sin(z * 0.006 + seedOff * 0.2) * 8.0
        : arch === "uruvela_braided_sandbank"
          ? Math.sin(z * 0.014 + 0.3) * 8.5 + Math.cos(z * 0.007) * 6.5
          : Math.sin(z * 0.017 + 0.4) * 9.5 + Math.sin(z * 0.008 - 0.25) * 10.5;
    return baseRiverX - 0.05 * z + wob;
  }

  function getWaterHalfWidth(z) {
    return riverHalfWidth + Math.sin(z * 0.025 + 1.0) * (riverHalfWidth * 0.12);
  }

  function getPondSignedDistance(x, z) {
    if (!tank) return 999;
    const dx = (x - tank.x) / tank.rx;
    const dz = (z - tank.z) / tank.rz;
    const angle = Math.atan2(dz, dx);
    const wobble =
      recipe.water.tankStyle === "stepped_brick"
        ? 1.0
        : 1.0 + Math.sin(angle * 3.0 + 0.8) * 0.08 + Math.cos(angle * 2.0 - 0.4) * 0.06;
    if (recipe.water.tankStyle === "stepped_brick") {
      return Math.max(Math.abs(dx), Math.abs(dz)) * Math.max(tank.rx, tank.rz) - Math.max(tank.rx, tank.rz);
    }
    return (Math.hypot(dx, dz) - wobble) * ((tank.rx + tank.rz) * 0.5);
  }

  function getRiverSignedDistance(x, z) {
    if (water.mode === "confluence_sangam") {
      const mainD = Math.abs(x - (28.0 + Math.sin(z * 0.012) * 8.0)) - 17.5;
      const tribX = 28.0 - Math.max(0, z + 6) * 0.85 + Math.sin(z * 0.02) * 5.0;
      const tribD = z > -14 ? Math.abs(x - tribX) - 12.5 : 999;
      return Math.min(mainD, tribD);
    }
    if (water.mode === "dry_nullah_or_tanks" && arch === "magadha_quartzite_hills") {
      return 999;
    }
    return Math.abs(x - getWaterCenterX(z)) - getWaterHalfWidth(z);
  }

  function isWalkableWaterFord(x, z) {
    if (water.mode === "shallow_ford_stream") {
      return Math.abs(z - 2) < 9.5;
    }
    if (water.mode === "braided_channels") {
      return Math.abs(z - 34) < 12.0 || Math.abs(z - 6) < 8.0;
    }
    return false;
  }

  function evalTerrainHeight(x, z) {
    const rolling = (fbm(x * 0.015 + 9.2 + seedOff, z * 0.015 + 4.1, 4) - 0.5) * relief.baseAmplitude;
    const micro = (fbm(x * 0.085 + seedOff * 0.3, z * 0.085, 2) - 0.5) * relief.microAmplitude;
    let h = 0.28 + rolling + micro;

    if (relief.mode === "terai_piedmont") {
      h = 0.24 + rolling * 0.55 + micro;
      const siwalik = smoothstep(-75, -185, z);
      const peakNoise = Math.pow(fbm(x * 0.008 + 13.0, z * 0.010, 4), 1.18);
      h += siwalik * (9.0 + peakNoise * relief.ridgeHeight);
      const himalaya = smoothstep(-175, -340, z);
      h += himalaya * (18.0 + Math.pow(fbm(x * 0.006, z * 0.007, 4), 1.4) * 52.0);
    } else if (relief.mode === "bangar_floodplain") {
      const laneMask = (1 - smoothstep(8, 22, Math.abs(z + 24))) * (1 - smoothstep(48, 72, Math.abs(x + 2)));
      h = lerp(h, 0.26 + micro * 0.45, laneMask * 0.72);
      const forestDist = Math.hypot((x + 36) * 0.85, (z - 46) * 0.9);
      h += (1 - smoothstep(24, 56, forestDist)) * (0.65 + (fbm(x * 0.036 - 2.0, z * 0.036 + 7.5, 3) - 0.35) * 1.6);
      const gladeFlat = 1 - smoothstep(7, 16, Math.hypot(x + 34, z - 44));
      h = lerp(h, 0.78 + micro * 0.25, gladeFlat * 0.7);
      const radial = Math.hypot(x + 8, z - 2);
      h += smoothstep(95, 255, radial) * (2.4 + fbm(x * 0.0085 + 3.2, z * 0.0085 - 8.4, 4) * 11.5);
      const northHills = smoothstep(-130, -330, z);
      h += northHills * (6.5 + Math.pow(fbm(x * 0.0075 + 21.0, z * 0.009, 4), 1.25) * relief.ridgeHeight);
    } else if (relief.mode === "synclinal_valley") {
      const rx = (x * 0.84 + z * 0.54);
      const rz = (-x * 0.54 + z * 0.84);
      const ridgeWall = smoothstep(52, 135, Math.abs(rz) + Math.sin(rx * 0.018) * 16.0);
      const fold = Math.abs(Math.sin(rz * 0.038 + fbm(x * 0.012, z * 0.012, 3) * 2.2));
      h = 0.65 + rolling * 0.9 + ridgeWall * (14.0 + fold * relief.ridgeHeight);
      const spur = 1 - smoothstep(14, 44, Math.hypot(x + 12, z + 18));
      h += spur * 4.2;
      const basin = 1 - smoothstep(18, 42, Math.hypot(x - 12, z - 12));
      h = lerp(h, 0.45 + micro, basin * 0.68);
    } else if (relief.mode === "braided_sandbed") {
      const terrace = smoothstep(22, -16, x - getWaterCenterX(z) + riverHalfWidth);
      h = 0.35 + terrace * 1.45 + rolling * 0.45 + micro * 0.6;
      const hill = 1 - smoothstep(14, 48, Math.hypot(x + 42, z + 28));
      h += hill * (recipe.overrides?.graniteInselberg ? 18.0 : 8.5) * (0.75 + fbm(x * 0.04, z * 0.04, 3) * 0.5);
      h += smoothstep(105, 250, Math.hypot(x, z)) * (2.5 + fbm(x * 0.008, z * 0.008, 3) * 14.0);
    } else if (relief.mode === "incised_kankar_bluff") {
      const edgeX = getWaterCenterX(z) - getWaterHalfWidth(z);
      const onPlateau = smoothstep(edgeX + 4, edgeX - 18, x);
      const gullyWave = Math.sin(z * 0.085 + fbm(x * 0.03, z * 0.03, 2) * 3.0);
      const ravines = onPlateau * smoothstep(edgeX - 42, edgeX - 10, x) * Math.max(0, gullyWave) * 2.6;
      h = 0.35 + onPlateau * relief.bluffHeight - ravines + rolling * 0.55 + micro;
      if (recipe.overrides?.vindhyanScarp) {
        h += smoothstep(-48, -110, x) * 14.0;
      }
      h += smoothstep(115, 280, Math.hypot(x, z)) * (1.8 + fbm(x * 0.009, z * 0.009, 3) * 9.0);
    } else if (relief.mode === "mega_diara_plain") {
      h = 0.52 + rolling * 0.42 + micro * 0.65;
      const levee = 1 - smoothstep(2, 18, Math.abs(x - (getWaterCenterX(z) - riverHalfWidth - 6)));
      h += levee * 1.15;
    } else if (relief.mode === "arid_doab_steppe") {
      const bhur = Math.sin(x * 0.034 + z * 0.018 + fbm(x * 0.018, z * 0.018, 2) * 2.4);
      h = 0.32 + bhur * 1.55 + rolling * 0.65 + micro;
      const khera = 1 - smoothstep(8, 26, Math.hypot(x + 40, z - 18));
      h += khera * 3.8;
      h += smoothstep(110, 290, Math.hypot(x, z)) * (1.5 + fbm(x * 0.007, z * 0.007, 3) * 8.0);
    } else if (relief.mode === "bhat_ford_groves") {
      h = 0.36 + rolling * 0.50 + micro * 0.7;
      h += smoothstep(110, 280, Math.hypot(x, z)) * (1.4 + fbm(x * 0.008, z * 0.008, 3) * 8.5);
    }

    // River & Hydrology Carving
    const rsd = getRiverSignedDistance(x, z);
    if (water.mode === "braided_channels" && rsd < 14.0) {
      const drop = 1 - smoothstep(-4.0, 12.5, rsd);
      const barNoise = Math.sin(x * 0.14 + z * 0.045) * 0.5 + Math.cos(z * 0.075 - x * 0.05) * 0.5;
      const sandbarLift = smoothstep(0.10, 0.58, barNoise) * 0.68;
      const bed = waterLevel - 0.52 + sandbarLift + micro * 0.35;
      h = lerp(h, bed, drop);
    } else if (water.mode === "mega_river_diara" && rsd < 18.0) {
      const drop = 1 - smoothstep(-6.0, 16.0, rsd);
      const islandNoise = fbm(x * 0.022 + seedOff, z * 0.015, 3);
      const isIsland = smoothstep(0.56, 0.70, islandNoise) * 1.45;
      const bed = waterLevel - 1.85 + isIsland;
      h = lerp(h, bed, drop);
    } else if (water.mode === "shallow_ford_stream" && rsd < 12.0) {
      const drop = 1 - smoothstep(-4.5, 11.5, rsd);
      const ford = isWalkableWaterFord(x, z) ? 1.0 - smoothstep(0, 9.5, Math.abs(z - 2)) : 0.0;
      const bed = lerp(waterLevel - 1.05, waterLevel - 0.24, ford) + micro * 0.25;
      h = lerp(h, bed, drop);
    } else if (water.mode === "dry_nullah_or_tanks" && arch === "western_doab_arid_scrub" && rsd < 10.0) {
      const drop = 1 - smoothstep(-3.0, 9.5, rsd);
      const bed = waterLevel + 0.18 + micro * 0.4;
      h = lerp(h, bed, drop);
    } else if (rsd < 14.0 && water.mode !== "dry_nullah_or_tanks") {
      const drop = 1 - smoothstep(-5.5, 13.5, rsd);
      const bed = waterLevel - 1.65 + (fbm(x * 0.045, z * 0.045, 2) - 0.5) * 0.26;
      h = lerp(h, bed, drop);
    }

    if (tank) {
      const psd = getPondSignedDistance(x, z);
      if (psd < 7.0) {
        const drop = 1 - smoothstep(-3.2, 6.6, psd);
        const bed = waterLevel - 1.15 + micro * 0.3;
        h = lerp(h, bed, drop);
      }
    }

    return h;
  }

  // Pre-bake 513x513 Float32 height grid once per location for O(1) bilinear lookup
  const heightGrid = new Float32Array(HEIGHT_GRID_N * HEIGHT_GRID_N);
  for (let iz = 0; iz < HEIGHT_GRID_N; iz++) {
    const z = -HEIGHT_HALF + iz * HEIGHT_STEP;
    const rowOff = iz * HEIGHT_GRID_N;
    for (let ix = 0; ix < HEIGHT_GRID_N; ix++) {
      const x = -HEIGHT_HALF + ix * HEIGHT_STEP;
      heightGrid[rowOff + ix] = evalTerrainHeight(x, z);
    }
  }

  function getTerrainHeight(x, z) {
    const fx = (x + HEIGHT_HALF) * HEIGHT_INV_STEP;
    const fz = (z + HEIGHT_HALF) * HEIGHT_INV_STEP;
    if (fx < 0 || fz < 0 || fx > HEIGHT_GRID_N - 1 || fz > HEIGHT_GRID_N - 1) {
      return evalTerrainHeight(x, z);
    }
    const ix = Math.min(HEIGHT_GRID_N - 2, Math.floor(fx));
    const iz = Math.min(HEIGHT_GRID_N - 2, Math.floor(fz));
    const tx = fx - ix;
    const tz = fz - iz;
    const r0 = iz * HEIGHT_GRID_N + ix;
    const r1 = r0 + HEIGHT_GRID_N;
    const h00 = heightGrid[r0];
    const h10 = heightGrid[r0 + 1];
    const h01 = heightGrid[r1];
    const h11 = heightGrid[r1 + 1];
    return lerp(lerp(h00, h10, tx), lerp(h01, h11, tx), tz);
  }

  function getSlope(x, z) {
    const e = 1.1;
    const dhx = getTerrainHeight(x + e, z) - getTerrainHeight(x - e, z);
    const dhz = getTerrainHeight(x, z + e) - getTerrainHeight(x, z - e);
    const grad = Math.hypot(dhx, dhz) / (2 * e);
    return 1.0 - 1.0 / Math.sqrt(1.0 + grad * grad);
  }

  function getWaterSignedDistance(x, z) {
    return Math.min(getRiverSignedDistance(x, z), getPondSignedDistance(x, z));
  }

  function getZoneAt(x, z) {
    const zones = recipe.zones || [];
    if (zones.length === 0) return { id: recipe.placeSlug, label: recipe.placeName };
    let best = zones[0];
    let bestD = Infinity;
    for (const zObj of zones) {
      const d = Math.hypot(x - zObj.x, z - zObj.z);
      if (d < bestD) {
        bestD = d;
        best = zObj;
      }
    }
    return { id: best.id, label: best.label };
  }

  const _lieZPts = [-0.72, -0.36, 0.0, 0.42, 0.82];
  const _lieHPts = [0, 0, 0, 0, 0];
  const _surfOut = {
    slopePitch: 0,
    slopeRoll: 0,
    liePitch: 0,
    lieRoll: 0,
    lieGroundOffset: 0,
    lieCurveDelta: 0,
  };

  /**
   * Samples local terrain slope (4-point) and 5-point longitudinal least-squares
   * plane & curvature fit for grounded standing and curved-surface lying postures.
   */
  function sampleSurfaceMotion(x, z, yaw, centerY = getTerrainHeight(x, z)) {
    const sinY = Math.sin(yaw);
    const cosY = Math.cos(yaw);
    const sampleD = 0.35;
    const hFront = getTerrainHeight(x + sinY * sampleD, z + cosY * sampleD);
    const hBack = getTerrainHeight(x - sinY * sampleD, z - cosY * sampleD);
    const hLeft = getTerrainHeight(x + cosY * sampleD, z - sinY * sampleD);
    const hRight = getTerrainHeight(x - cosY * sampleD, z + sinY * sampleD);
    const slopePitch = Math.atan2(hFront - hBack, sampleD * 2);
    const slopeRoll = Math.atan2(hRight - hLeft, sampleD * 2);

    let sumZ = 0;
    let sumH = 0;
    let sumZZ = 0;
    let sumZH = 0;
    for (let i = 0; i < 5; i++) {
      const zp = _lieZPts[i];
      const hp = getTerrainHeight(x + sinY * zp, z + cosY * zp);
      _lieHPts[i] = hp;
      sumZ += zp;
      sumH += hp;
      sumZZ += zp * zp;
      sumZH += zp * hp;
    }
    const nPts = 5;
    const meanZ = sumZ / nPts;
    const meanH = sumH / nPts;
    const denom = sumZZ - nPts * meanZ * meanZ;
    const slopeZ = denom > 1e-6 ? (sumZH - nPts * meanZ * meanH) / denom : 0;

    _surfOut.slopePitch = slopePitch;
    _surfOut.slopeRoll = slopeRoll;
    _surfOut.liePitch = Math.atan(slopeZ);
    _surfOut.lieRoll = slopeRoll;
    _surfOut.lieGroundOffset = (meanH - slopeZ * meanZ) - centerY;
    const chordMidH = 0.5 * (_lieHPts[0] + _lieHPts[4]);
    const midAvgH = (_lieHPts[1] + _lieHPts[2] + _lieHPts[3]) / 3;
    _surfOut.lieCurveDelta = midAvgH - chordMidH;
    return _surfOut;
  }

  return {
    waterLevel,
    riverHalfWidth,
    tank,
    getWaterCenterX,
    getWaterHalfWidth,
    getRiverSignedDistance,
    getPondSignedDistance,
    getWaterSignedDistance,
    isWalkableWaterFord,
    evalTerrainHeight,
    getTerrainHeight,
    getSlope,
    getZoneAt,
    sampleSurfaceMotion,
  };
}
