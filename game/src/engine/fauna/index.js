/**
 * Living 5th-century BCE Ancient India fauna builder for The Awakened One: Path of the Buddha:
 *   - Cittalā Migā (Spotted Chital deer herds — sculpted anatomy, painted coat, 3-tine antlers)
 *   - Balākā / Koñca (White river egrets — S-curved neck, bent ankle joints, splayed toes)
 *   - Mora (Indian peafowl — cobalt neck, 5-shaft kalgi crest, arched ocelli feather train)
 *   - Sārasa (Sarus cranes — tall 1.52m pearl-grey cranes with crimson head & pale crown cap)
 *   - Pārileyyaka Nāga / Hatthī (Asian forest elephant — twin-domed head, curved tusks & trunk)
 *   - Go / Balivadda (Humped Indian Zebu cattle — prominent shoulder hump, dewlap, lyre horns)
 *   - Gijjha (Soaring vultures — broad dihedral wings with fingered primary tips)
 *   - Butterflies (Indian species tints) & shimmering teal dragonflies
 *
 * Uses merged multi-part geometries (1-2 draw calls per animal group instead of 15-30 primitives)
 * and shared cached Canvas2D textures (zero texture leaks on stop/quality switches).
 */
import * as THREE from "three";
import { TAU, createRngHelpers } from "../math_utils.js";
import { createFaunaTextures } from "./fauna_textures.js";
import {
  buildChitalGeometries,
  buildEgretGeometries,
  buildSarusCraneGeometries,
  buildPeafowlGeometries,
  buildElephantGeometries,
  buildZebuGeometries,
  buildVultureGeometry,
} from "./fauna_geometry.js";

export { createFaunaTextures };

export function buildFaunaWorld({
  root,
  recipe,
  terrainField,
  settlementLayout,
  faunaTextures,
  getTerrainHeight,
  getRiverCenterX,
  getRiverHalfWidth,
  pondCenter,
  waterLevel,
  rand,
  solidColliders,
  applyShader,
}) {
  const faunaGroup = new THREE.Group();
  faunaGroup.name = "ancient_india_fauna";
  root.add(faunaGroup);

  const tex = faunaTextures || createFaunaTextures();
  const { range } = createRngHelpers(rand);
  const fCfg = recipe?.fauna || {
    chital: 7,
    egrets: 8,
    peafowl: 3,
    sarus_cranes: 0,
    vultures: 0,
    solitary_elephant: 0,
    butterflies: 18,
    dragonflies: 10,
  };

  const z0Start = (recipe?.zones && recipe.zones[0]) || null;
  const sampleDrySpot = (preferX, preferZ, spread = 24, maxSlope = 0.28, padBuilding = 2.0, avoidStartR = 0) => {
    for (let i = 0; i < 60; i++) {
      const x = preferX + range(-spread, spread);
      const z = preferZ + range(-spread, spread);
      if (terrainField && terrainField.getWaterSignedDistance(x, z) < 2.5) continue;
      if (terrainField && terrainField.getSlope(x, z) > maxSlope) continue;
      if (settlementLayout && settlementLayout.isBlocked(x, z, padBuilding, true)) continue;
      if (avoidStartR > 0 && z0Start && Math.hypot(x - z0Start.x, z - z0Start.z) < avoidStartR) continue;
      return { x, z };
    }
    return { x: preferX, z: preferZ };
  };

  // Shared fauna materials (disposed cleanly per-world by terrain.dispose(); textures stay cached!)
  const chitalCoatMat = new THREE.MeshStandardMaterial({ map: tex.chitalCoat, roughness: 0.86 });
  const vertexMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.80 });
  const avianMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.68 });
  const peaBodyMat = new THREE.MeshStandardMaterial({ map: tex.peafowlBody, roughness: 0.48, metalness: 0.20 });
  const peaNeckMat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.36, metalness: 0.32 });
  const peaTrainMat = new THREE.MeshStandardMaterial({
    map: tex.peafowlTrain,
    alphaTest: 0.35,
    side: THREE.DoubleSide,
    roughness: 0.42,
    metalness: 0.24,
  });
  const eleSkinMat = new THREE.MeshStandardMaterial({ map: tex.elephantSkin, vertexColors: true, roughness: 0.92 });
  const eleEarMat = new THREE.MeshStandardMaterial({ map: tex.elephantSkin, vertexColors: true, roughness: 0.92, side: THREE.DoubleSide });
  const zebuCoatMat = new THREE.MeshStandardMaterial({ map: tex.zebuCoat, roughness: 0.86 });

  const shadowDiskGeo = new THREE.CircleGeometry(0.62, 16);
  shadowDiskGeo.rotateX(-Math.PI / 2);
  const shadowDiskMat = new THREE.MeshBasicMaterial({ color: 0x0f0a06, transparent: true, opacity: 0.26, depthWrite: false });

  for (const m of [chitalCoatMat, vertexMat, avianMat, peaBodyMat, eleSkinMat, eleEarMat, zebuCoatMat]) {
    if (applyShader) applyShader(m, "bark");
  }

  const positions = {
    chital: [],
    egret: [],
    sarus_crane: [],
    peafowl: [],
    elephant: [],
    zebu: [],
  };

  // --- 1. Spotted Chital Deer (Cittalā Migā) ---
  const deerList = [];
  let deerGeos = null;
  const deerCount = fCfg.chital ?? 0;
  if (deerCount > 0) {
    deerGeos = buildChitalGeometries();
    const herdAnchor1 =
      recipe?.archetypeId === "kosala_monastery_park"
        ? { x: -45, z: -21 }
        : recipe?.overrides?.isipatanaDeerPark
          ? { x: -24, z: -8 }
          : sampleDrySpot(-28, -14, 18);
    const herdAnchor2 =
      recipe?.archetypeId === "kosala_monastery_park"
        ? { x: -13, z: 26 }
        : sampleDrySpot(-22, 22, 18);

    for (let i = 0; i < deerCount; i++) {
      const a = i < Math.ceil(deerCount * 0.58) ? herdAnchor1 : herdAnchor2;
      const spot = i === 0 && recipe?.archetypeId === "kosala_monastery_park"
        ? { x: -45.2, z: -21.0 }
        : sampleDrySpot(a.x + range(-4.0, 4.0), a.z + range(-4.0, 4.0), 4.0);
      const isStag = i === 0 || i === Math.ceil(deerCount * 0.58);
      const yaw = i === 0 && recipe?.archetypeId === "kosala_monastery_park" ? 0.95 : range(0, TAU);
      const scale = i === 0 ? 1.06 : range(0.86, 1.04);

      const g = new THREE.Group();
      g.position.set(spot.x, getTerrainHeight(spot.x, spot.z), spot.z);
      g.rotation.y = yaw;
      g.scale.setScalar(scale);

      const sh = new THREE.Mesh(shadowDiskGeo, shadowDiskMat);
      sh.scale.set(0.85, 1, 1.35);
      sh.position.y = 0.03;
      g.add(sh);

      const body = new THREE.Mesh(deerGeos.bodyGeo, chitalCoatMat);
      body.castShadow = true;
      const legs = new THREE.Mesh(deerGeos.legsGeo, vertexMat);
      legs.castShadow = true;
      g.add(body, legs);

      const neckPivot = new THREE.Group();
      neckPivot.position.set(0, 0.92, 0.42);
      const neckHead = new THREE.Mesh(isStag ? deerGeos.headNeckStagGeo : deerGeos.headNeckDoeGeo, vertexMat);
      neckHead.castShadow = true;
      neckPivot.add(neckHead);
      g.add(neckPivot);

      const tail = new THREE.Mesh(deerGeos.tailGeo, vertexMat);
      tail.position.set(0, 0.92, -0.52);
      g.add(tail);

      faunaGroup.add(g);
      deerList.push({ g, neckPivot, tail, phase: i * 1.45, baseYaw: yaw, grazes: !isStag && rand() < 0.65 });
      positions.chital.push({ x: spot.x, z: spot.z, isStag });
    }
  }

  // --- 2. White River Egrets (Balākā / Koñca) ---
  const egretList = [];
  const egretCount = fCfg.egrets ?? 0;
  if (egretCount > 0) {
    const eg = buildEgretGeometries();
    const createEgret = (x, z, yaw, scale, phase) => {
      const g = new THREE.Group();
      const gy = Math.max(waterLevel - 0.14, getTerrainHeight(x, z));
      g.position.set(x, gy, z);
      g.rotation.y = yaw;
      g.scale.setScalar(scale);

      const body = new THREE.Mesh(eg.bodyGeo, avianMat);
      body.castShadow = true;
      g.add(body);

      const neckPivot = new THREE.Group();
      neckPivot.position.set(0, 0.62, 0.18);
      const nh = new THREE.Mesh(eg.neckHeadGeo, avianMat);
      nh.castShadow = true;
      neckPivot.add(nh);
      g.add(neckPivot);

      faunaGroup.add(g);
      egretList.push({ g, neckPivot, phase });
      positions.egret.push({ x, z });
    };

    for (let i = 0; i < egretCount; i++) {
      if (pondCenter && i >= Math.ceil(egretCount * 0.6)) {
        const a = i * 2.15 + 0.5;
        createEgret(
          pondCenter.x + Math.cos(a) * (pondCenter.rx * 0.78),
          pondCenter.z + Math.sin(a) * (pondCenter.rz * 0.78),
          a + Math.PI,
          range(0.92, 1.15),
          i * 1.4
        );
      } else if (recipe?.water?.mode !== "dry_nullah_or_tanks") {
        const rz = -28 + (i / Math.max(1, egretCount)) * 68;
        const cx = getRiverCenterX(rz);
        const hw = getRiverHalfWidth(rz);
        const rx = cx - hw + range(1.0, Math.min(4.2, hw * 0.65));
        createEgret(rx, rz + range(-1.5, 1.5), range(0, TAU), range(0.95, 1.18), i * 1.3);
      }
    }
  }

  // --- 3. Sarus Cranes (Sārasa — tall 1.52m pearl-grey cranes with crimson head) ---
  const craneList = [];
  const craneCount = fCfg.sarus_cranes ?? 0;
  if (craneCount > 0) {
    const cg = buildSarusCraneGeometries();
    const createCrane = (x, z, yaw, phase) => {
      const g = new THREE.Group();
      const gy = Math.max(waterLevel - 0.12, getTerrainHeight(x, z));
      g.position.set(x, gy, z);
      g.rotation.y = yaw;

      const body = new THREE.Mesh(cg.bodyGeo, avianMat);
      body.castShadow = true;
      g.add(body);

      const neckPivot = new THREE.Group();
      neckPivot.position.set(0, 1.02, 0.25);
      const nh = new THREE.Mesh(cg.neckHeadGeo, avianMat);
      nh.castShadow = true;
      neckPivot.add(nh);
      g.add(neckPivot);

      faunaGroup.add(g);
      craneList.push({ neckPivot, phase });
      positions.sarus_crane.push({ x, z });
    };

    for (let i = 0; i < craneCount; i++) {
      if (pondCenter) {
        const a = 0.6 + i * 1.45;
        createCrane(
          pondCenter.x + Math.cos(a) * (pondCenter.rx + 1.4),
          pondCenter.z + Math.sin(a) * (pondCenter.rz + 1.4),
          a + Math.PI * 0.6,
          i * 1.9
        );
      } else {
        const z = -12 + i * 10;
        const x = getRiverCenterX(z) - getRiverHalfWidth(z) - 1.6;
        createCrane(x, z, range(0, TAU), i * 1.9);
      }
    }
  }

  // --- 4. Indian Peafowl (Mora) ---
  const peaList = [];
  const peaCount = fCfg.peafowl ?? 0;
  if (peaCount > 0) {
    const pg = buildPeafowlGeometries();
    for (let i = 0; i < peaCount; i++) {
      const sp = recipe?.archetypeId === "kosala_monastery_park" && i === 0
        ? { x: -49.0, z: -13.0 }
        : sampleDrySpot(-20 + i * 14, -10 + (i % 2) * 26, 12);

      const g = new THREE.Group();
      g.position.set(sp.x, getTerrainHeight(sp.x, sp.z), sp.z);

      const sh = new THREE.Mesh(shadowDiskGeo, shadowDiskMat);
      sh.scale.set(0.55, 1, 1.15);
      sh.position.y = 0.03;
      g.add(sh);

      const body = new THREE.Mesh(pg.bodyGeo, peaBodyMat);
      body.castShadow = true;
      const legs = new THREE.Mesh(pg.legsGeo, avianMat);
      g.add(body, legs);

      const neckPivot = new THREE.Group();
      neckPivot.position.set(0, 0.45, 0.16);
      const nh = new THREE.Mesh(pg.neckHeadGeo, peaNeckMat);
      nh.castShadow = true;
      neckPivot.add(nh);
      g.add(neckPivot);

      const trainGroup = new THREE.Group();
      trainGroup.position.set(0, 0.44, -0.18);
      const train = new THREE.Mesh(pg.trainGeo, peaTrainMat);
      train.castShadow = true;
      trainGroup.add(train);
      g.add(trainGroup);

      faunaGroup.add(g);
      peaList.push({ g, neckPivot, trainGroup, cx: sp.x, cz: sp.z, radius: 2.2, phase: i * 2.1 });
      positions.peafowl.push({ x: sp.x, z: sp.z });
    }
  }

  // --- 5. Solitary Forest Elephant (Elephas maximus — Pārileyyaka #27) ---
  const eleList = [];
  const eleCount = fCfg.solitary_elephant ?? 0;
  if (eleCount > 0) {
    const elg = buildElephantGeometries();
    for (let i = 0; i < eleCount; i++) {
      const sp = recipe?.overrides?.parileyyakaElephant ? { x: -16, z: -2 } : sampleDrySpot(-26, 8, 16, 0.28, 2.0, 4.0);
      const g = new THREE.Group();
      g.position.set(sp.x, getTerrainHeight(sp.x, sp.z), sp.z);
      g.rotation.y = 0.92;

      const sh = new THREE.Mesh(shadowDiskGeo, shadowDiskMat);
      sh.scale.set(2.5, 1, 3.8);
      sh.position.y = 0.04;
      g.add(sh);

      const body = new THREE.Mesh(elg.bodyGeo, eleSkinMat);
      body.castShadow = true;
      const nails = new THREE.Mesh(elg.nailsGeo, vertexMat);
      g.add(body, nails);

      const headPivot = new THREE.Group();
      headPivot.position.set(0, 2.38, 1.56);
      const head = new THREE.Mesh(elg.headGeo, eleSkinMat);
      head.castShadow = true;
      const eyeTusks = new THREE.Mesh(elg.eyeTuskGeo, vertexMat);
      eyeTusks.castShadow = true;
      headPivot.add(head, eyeTusks);

      const leftEar = new THREE.Mesh(elg.earLGeo, eleEarMat);
      leftEar.position.set(-0.56, 0.14, -0.14);
      leftEar.rotation.y = 0.42;
      const rightEar = new THREE.Mesh(elg.earRGeo, eleEarMat);
      rightEar.position.set(0.56, 0.14, -0.14);
      rightEar.rotation.y = -0.42;
      headPivot.add(leftEar, rightEar);

      const trunkPivot = new THREE.Group();
      trunkPivot.position.set(0, -0.08, 0.58);
      const trunk = new THREE.Mesh(elg.trunkGeo, eleSkinMat);
      trunk.castShadow = true;
      trunkPivot.add(trunk);
      headPivot.add(trunkPivot);
      g.add(headPivot);

      const tail = new THREE.Mesh(elg.tailGeo, vertexMat);
      tail.position.set(0, 1.92, -1.72);
      g.add(tail);

      faunaGroup.add(g);
      if (solidColliders) solidColliders.addCircle(sp.x, sp.z, 1.85, "elephant");
      eleList.push({ leftEar, rightEar, trunkPivot, headPivot, tail });
      positions.elephant.push({ x: sp.x, z: sp.z });
    }
  }

  // --- 6. Humped Indian Zebu Cattle (Bos indicus — peaceful settlement fauna) ---
  const zebuList = [];
  const tier = settlementLayout?.tier || "wilderness";
  const zebuCount = tier === "mahanagara" ? 4 : tier === "nigama" ? 3 : tier === "gama" ? 2 : 0;
  if (zebuCount > 0) {
    const zg = buildZebuGeometries();
    const curatedSavatthi = [
      { x: -31.2, z: -21.8, yaw: 1.05 },
      { x: -30.6, z: -18.8, yaw: 0.45 },
      { x: 1.5, z: -31.5, yaw: -1.4 },
      { x: -12.0, z: -14.5, yaw: 2.1 },
    ];
    for (let i = 0; i < zebuCount; i++) {
      let sp;
      let yaw;
      if (recipe?.placeSlug === "savatthi" && i < curatedSavatthi.length) {
        sp = { x: curatedSavatthi[i].x, z: curatedSavatthi[i].z };
        yaw = curatedSavatthi[i].yaw;
      } else {
        const z0 = (recipe?.zones && recipe.zones[0]) || { x: -16, z: -12 };
        sp = sampleDrySpot(z0.x - 10 + i * 7, z0.z - 8 + (i % 2) * 8, 12, 0.24, 1.8, 4.0);
        yaw = range(0, TAU);
      }

      const g = new THREE.Group();
      g.position.set(sp.x, getTerrainHeight(sp.x, sp.z), sp.z);
      g.rotation.y = yaw;
      const sc = range(0.92, 1.06);
      g.scale.setScalar(sc);

      const sh = new THREE.Mesh(shadowDiskGeo, shadowDiskMat);
      sh.scale.set(1.2, 1, 1.9);
      sh.position.y = 0.03;
      g.add(sh);

      const body = new THREE.Mesh(zg.bodyGeo, zebuCoatMat);
      body.castShadow = true;
      g.add(body);

      const neckPivot = new THREE.Group();
      neckPivot.position.set(0, 1.04, 0.62);
      const nh = new THREE.Mesh(zg.headNeckGeo, vertexMat);
      nh.castShadow = true;
      neckPivot.add(nh);
      g.add(neckPivot);

      const tail = new THREE.Mesh(zg.tailGeo, vertexMat);
      tail.position.set(0, 1.06, -0.88);
      g.add(tail);

      faunaGroup.add(g);
      if (solidColliders) solidColliders.addCircle(sp.x, sp.z, 0.85, "zebu");
      zebuList.push({ neckPivot, tail, phase: i * 1.8, grazes: i % 2 === 0 });
      positions.zebu.push({ x: sp.x, z: sp.z });
    }
  }

  // --- 7. Soaring Vultures / Kites (Gijjha) ---
  const vCount = fCfg.vultures ?? 0;
  let vulturesMesh = null;
  const vSpecs = [];
  if (vCount > 0) {
    const vGeo = buildVultureGeometry();
    const vMat = new THREE.MeshBasicMaterial({ color: "#2d2520", side: THREE.DoubleSide });
    vulturesMesh = new THREE.InstancedMesh(vGeo, vMat, vCount);
    vulturesMesh.frustumCulled = false;
    faunaGroup.add(vulturesMesh);
    for (let i = 0; i < vCount; i++) {
      vSpecs.push({
        cx: range(-28, 22),
        cz: range(-24, 24),
        r: range(14, 34),
        h: range(22, 42),
        rate: range(0.14, 0.24),
        phase: (i / vCount) * TAU + rand() * 0.8,
        scale: range(0.9, 1.35),
      });
    }
  }

  // --- 8. Instanced Butterflies (Indian species tints) & Dragonflies ---
  const bCount = fCfg.butterflies ?? 16;
  const bSpecs = [];
  for (let i = 0; i < bCount; i++) {
    const sp = sampleDrySpot(-16 + (i % 4) * 14 - 20, -18 + Math.floor(i / 4) * 12, 10);
    bSpecs.push({
      x: sp.x,
      z: sp.z,
      r: range(2.8, 5.8),
      h: range(1.15, 1.85),
      phase: i * 2.1 + rand() * 3,
      rate: range(0.42, 0.72),
      size: range(0.75, 1.15),
    });
  }
  const wingGeo = new THREE.BufferGeometry();
  wingGeo.setAttribute(
    "position",
    new THREE.Float32BufferAttribute([
      0, 0, -0.05,  0.19, 0.02, -0.15,  0.29, 0.03, 0.02,
      0, 0, -0.05,  0.29, 0.03, 0.02,   0.15, 0.01, 0.12,
      0, 0,  0.03,  0.15, 0.01, 0.12,   0.08, -0.01, 0.21,
    ], 3)
  );
  wingGeo.computeVertexNormals();
  const wingMat = new THREE.MeshBasicMaterial({ color: "#ffffff", side: THREE.DoubleSide });
  const wings = new THREE.InstancedMesh(wingGeo, wingMat, Math.max(1, bSpecs.length * 2));
  wings.frustumCulled = false;
  if (bSpecs.length > 0) {
    // Authentic Indian butterfly palette: Plain Tiger, Common Grass Yellow, Common Mormon cream
    const bfPalette = [0xe88628, 0xf2d03e, 0xf5eed4, 0xdd6b22];
    const cTmp = new THREE.Color();
    for (let i = 0; i < bSpecs.length; i++) {
      cTmp.setHex(bfPalette[i % bfPalette.length]);
      wings.setColorAt(i * 2, cTmp);
      wings.setColorAt(i * 2 + 1, cTmp);
    }
    if (wings.instanceColor) wings.instanceColor.needsUpdate = true;
    faunaGroup.add(wings);
  }

  const dCount = fCfg.dragonflies ?? 8;
  const dSpecs = [];
  for (let i = 0; i < dCount; i++) {
    const onPond = pondCenter && i < Math.ceil(dCount * 0.5);
    const rz = -16 + i * 9;
    dSpecs.push({
      x: onPond ? pondCenter.x + range(-4, 4) : getRiverCenterX(rz) - getRiverHalfWidth(rz) * range(0.3, 0.8),
      z: onPond ? pondCenter.z + range(-4, 4) : rz,
      r: onPond ? range(1.8, 3.0) : range(2.0, 3.8),
      h: waterLevel + range(0.55, 1.05),
      phase: i * 1.9 + rand() * 3,
      rate: range(0.9, 1.45),
    });
  }
  const dfGeo = new THREE.BufferGeometry();
  dfGeo.setAttribute(
    "position",
    new THREE.Float32BufferAttribute([
      0, 0, -0.22,  0.02, 0.01, 0.14,  -0.02, 0.01, 0.14,
      0, 0.01, 0.04,  0.24, 0.03, 0.09,   0.22, 0.02, -0.02,
      0, 0.01, 0.04, -0.24, 0.03, 0.09,  -0.22, 0.02, -0.02,
    ], 3)
  );
  const dfMat = new THREE.MeshBasicMaterial({ color: "#4ed2d8", transparent: true, opacity: 0.82, side: THREE.DoubleSide });
  const dragonflies = new THREE.InstancedMesh(dfGeo, dfMat, Math.max(1, dSpecs.length));
  dragonflies.frustumCulled = false;
  if (dSpecs.length > 0) faunaGroup.add(dragonflies);

  const mParent = new THREE.Matrix4();
  const mLocal = new THREE.Matrix4();
  const eul = new THREE.Euler();
  const scV = new THREE.Vector3();
  const posV = new THREE.Vector3();

  function updateFauna(elapsed) {
    for (const d of deerList) {
      const cycle = Math.sin(elapsed * 0.42 + d.phase);
      const graze = d.grazes ? Math.max(0, cycle) : Math.max(0, cycle - 0.35);
      d.neckPivot.rotation.x = graze * 0.96 + Math.sin(elapsed * 2.1 + d.phase) * 0.035 * graze;
      d.neckPivot.rotation.y = Math.sin(elapsed * 0.28 + d.phase * 1.7) * 0.28 * (1 - graze * 0.7);
      d.tail.rotation.z = Math.sin(elapsed * 3.4 + d.phase) * 0.12;
      d.g.rotation.y = d.baseYaw + Math.sin(elapsed * 0.12 + d.phase) * 0.04;
    }

    for (const e of egretList) {
      const strike = Math.pow(Math.max(0, Math.sin(elapsed * 0.55 + e.phase)), 3.0);
      e.neckPivot.rotation.x = strike * 1.05 + Math.sin(elapsed * 1.1 + e.phase) * 0.04;
      e.neckPivot.rotation.y = Math.sin(elapsed * 0.32 + e.phase * 2.0) * 0.30 * (1 - strike);
    }

    for (const c of craneList) {
      c.neckPivot.rotation.x = Math.pow(Math.max(0, Math.sin(elapsed * 0.36 + c.phase)), 2.5) * 0.65;
      c.neckPivot.rotation.y = Math.sin(elapsed * 0.26 + c.phase) * 0.25;
    }

    for (const p of peaList) {
      const a = elapsed * 0.14 + p.phase;
      const nx = p.cx + Math.cos(a) * p.radius;
      const nz = p.cz + Math.sin(a) * p.radius * 0.8;
      p.g.position.set(nx, getTerrainHeight(nx, nz), nz);
      p.g.rotation.y = Math.atan2(-Math.sin(a), Math.cos(a) * 0.8);
      p.neckPivot.rotation.x = Math.sin(elapsed * 4.0 + p.phase) * 0.06 + Math.max(0, Math.sin(elapsed * 0.48 + p.phase)) * 0.28;
      p.trainGroup.rotation.x = Math.sin(elapsed * 0.85 + p.phase) * 0.05;
      p.trainGroup.rotation.z = Math.sin(elapsed * 1.3 + p.phase) * 0.03;
    }

    for (const el of eleList) {
      const flap = Math.sin(elapsed * 0.82) * 0.18;
      el.leftEar.rotation.y = 0.42 + flap;
      el.rightEar.rotation.y = -0.42 - flap;
      el.trunkPivot.rotation.x = Math.sin(elapsed * 0.62) * 0.20;
      el.trunkPivot.rotation.z = Math.sin(elapsed * 0.40) * 0.12;
      el.headPivot.rotation.y = Math.sin(elapsed * 0.22) * 0.10;
      el.tail.rotation.z = Math.sin(elapsed * 1.5) * 0.16;
    }

    for (const z of zebuList) {
      const cycle = Math.sin(elapsed * 0.34 + z.phase);
      const graze = z.grazes ? Math.max(0, cycle) : Math.max(0, cycle - 0.5);
      z.neckPivot.rotation.x = graze * 0.72 + Math.sin(elapsed * 1.6 + z.phase) * 0.03;
      z.neckPivot.rotation.y = Math.sin(elapsed * 0.22 + z.phase) * 0.20 * (1 - graze * 0.7);
      z.tail.rotation.z = Math.sin(elapsed * 2.4 + z.phase) * 0.18;
    }

    if (vulturesMesh) {
      for (let i = 0; i < vSpecs.length; i++) {
        const v = vSpecs[i];
        const a = elapsed * v.rate + v.phase;
        const wx = v.cx + Math.cos(a) * v.r;
        const wz = v.cz + Math.sin(a) * v.r;
        const wy = v.h + Math.sin(a * 2.0) * 1.8;
        eul.set(0.06, -a, -0.22, "YXZ");
        mParent.makeRotationFromEuler(eul).scale(scV.setScalar(v.scale)).setPosition(wx, wy, wz);
        vulturesMesh.setMatrixAt(i, mParent);
      }
      vulturesMesh.instanceMatrix.needsUpdate = true;
    }

    if (bSpecs.length > 0) {
      for (let i = 0; i < bSpecs.length; i++) {
        const b = bSpecs[i];
        const g = elapsed * b.rate + b.phase;
        const p = g + 0.37 * Math.sin(g * 0.94);
        const wx = b.x + b.r * (Math.sin(p) + 0.16 * Math.sin(p * 2.1));
        const wz = b.z + b.r * 0.78 * Math.cos(p * 1.45 + b.phase);
        const wy = getTerrainHeight(wx, wz) + b.h + 0.42 * Math.sin(p * 1.2) + 0.1 * Math.sin(g * 5);
        const yaw = Math.atan2(-Math.cos(p), 1.15 * Math.sin(p * 1.45 + b.phase));
        eul.set(0.18 * Math.cos(p), yaw, 0.2 * Math.sin(p * 2.0), "YXZ");
        mParent.makeRotationFromEuler(eul).scale(scV.setScalar(b.size)).setPosition(wx, wy, wz);
        const flap = 0.25 + 0.85 * (0.5 + 0.5 * Math.sin(elapsed * 16 + b.phase));
        mLocal.makeRotationZ(flap).premultiply(mParent);
        wings.setMatrixAt(i * 2, mLocal);
        mLocal.makeRotationZ(Math.PI - flap).premultiply(mParent);
        wings.setMatrixAt(i * 2 + 1, mLocal);
      }
      wings.instanceMatrix.needsUpdate = true;
    }

    if (dSpecs.length > 0) {
      for (let i = 0; i < dSpecs.length; i++) {
        const d = dSpecs[i];
        const t = elapsed * d.rate + d.phase;
        const hover = Math.sin(t * 0.65) > 0.35 ? 0.12 : 1.0;
        const wx = d.x + Math.sin(t) * d.r * hover;
        const wz = d.z + Math.sin(t * 2.0) * d.r * 0.5 * hover;
        const wy = d.h + Math.sin(t * 2.4) * 0.14;
        eul.set(0, Math.atan2(Math.cos(t), Math.cos(t * 2.0) * 1.0), 0, "YXZ");
        posV.set(wx, wy, wz);
        mParent.makeRotationFromEuler(eul).setPosition(posV);
        dragonflies.setMatrixAt(i, mParent);
      }
      dragonflies.instanceMatrix.needsUpdate = true;
    }
  }

  function getFaunaPositions() {
    return {
      ...positions,
      peafowl: peaList.map((p) => ({ x: p.g.position.x, z: p.g.position.z })),
    };
  }

  return { updateFauna, getFaunaPositions };
}
