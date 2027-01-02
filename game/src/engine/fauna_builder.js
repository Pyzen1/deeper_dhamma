/**
 * Living 5th-century BCE Ancient India fauna builder for The Awakened One: Path of the Buddha:
 *   - Cittalā Migā (Spotted Chital deer herds — grazing & alert head-lift cycles)
 *   - Balākā / Koñca (White river egrets wading in river & tank shoals)
 *   - Mora (Indian peafowl with iridescent neck, crest & eye-spotted train)
 *   - Sārasa (Sarus cranes — tall pearl-grey wetland cranes with crimson heads)
 *   - Gijjha (Soaring vultures / kites wheeling over Magadha/Vindhyan crags)
 *   - Pārileyyaka Nāga / Hatthī (Solitary forest elephant — Pālileyya stop #27)
 *   - Fluttering butterflies & shimmering teal dragonflies
 */
import * as THREE from "three";
import { TAU, createRngHelpers } from "./math_utils.js";

export function buildFaunaWorld({
  root,
  recipe,
  terrainField,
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

  const sampleDrySpot = (preferX, preferZ, spread = 24, maxSlope = 0.28) => {
    for (let i = 0; i < 60; i++) {
      const x = preferX + range(-spread, spread);
      const z = preferZ + range(-spread, spread);
      if (terrainField && terrainField.getWaterSignedDistance(x, z) < 2.5) continue;
      if (terrainField && terrainField.getSlope(x, z) > maxSlope) continue;
      return { x, z };
    }
    return { x: preferX, z: preferZ };
  };

  // Shared fauna materials
  const deerCoatMat = new THREE.MeshStandardMaterial({ color: "#b67942", roughness: 0.86 });
  const deerBellyMat = new THREE.MeshStandardMaterial({ color: "#eadbc4", roughness: 0.9 });
  const deerSpotMat = new THREE.MeshStandardMaterial({ color: "#f6efe0", roughness: 0.88 });
  const deerHoofMat = new THREE.MeshStandardMaterial({ color: "#3b2c20", roughness: 0.85 });
  const antlerMat = new THREE.MeshStandardMaterial({ color: "#c9b38f", roughness: 0.82 });

  const egretWhiteMat = new THREE.MeshStandardMaterial({ color: "#f5f3ec", roughness: 0.72 });
  const egretBeakMat = new THREE.MeshStandardMaterial({ color: "#d6a438", roughness: 0.55 });
  const egretLegMat = new THREE.MeshStandardMaterial({ color: "#2c312e", roughness: 0.78 });

  const craneGreyMat = new THREE.MeshStandardMaterial({ color: "#c8cdd2", roughness: 0.76 });
  const craneRedMat = new THREE.MeshStandardMaterial({ color: "#b9332c", roughness: 0.68 });
  const craneLegMat = new THREE.MeshStandardMaterial({ color: "#cc7a7a", roughness: 0.72 });

  const eleSkinMat = new THREE.MeshStandardMaterial({ color: "#5e5a56", roughness: 0.92 });
  const eleEarMat = new THREE.MeshStandardMaterial({ color: "#55504c", roughness: 0.94, side: THREE.DoubleSide });
  const ivoryMat = new THREE.MeshStandardMaterial({ color: "#f2ebd8", roughness: 0.42 });

  const peaBlueMat = new THREE.MeshStandardMaterial({ color: "#15498c", roughness: 0.36, metalness: 0.32 });
  const peaWingMat = new THREE.MeshStandardMaterial({ color: "#356648", roughness: 0.52, metalness: 0.18 });
  const peaTrainMat = new THREE.MeshStandardMaterial({ color: "#256e4c", roughness: 0.45, metalness: 0.24, side: THREE.DoubleSide });
  const peaEyeMat = new THREE.MeshStandardMaterial({ color: "#d8a836", emissive: "#1a2810", roughness: 0.3, metalness: 0.35 });
  const peaPupilMat = new THREE.MeshStandardMaterial({ color: "#163b72", roughness: 0.3, metalness: 0.4 });

  const shadowDiskGeo = new THREE.CircleGeometry(0.62, 16);
  shadowDiskGeo.rotateX(-Math.PI / 2);
  const shadowDiskMat = new THREE.MeshBasicMaterial({ color: 0x0f0a06, transparent: true, opacity: 0.28, depthWrite: false });

  for (const m of [deerCoatMat, deerBellyMat, egretWhiteMat, craneGreyMat, eleSkinMat, peaWingMat, peaTrainMat]) {
    if (applyShader) applyShader(m, "bark");
  }

  // Per-species shared geometry caches (drastically reduces WebGL geometry count)
  let deerGeos = null;
  const getDeerGeos = () => {
    if (deerGeos) return deerGeos;
    deerGeos = {
      body: new THREE.CapsuleGeometry(0.24, 0.72, 6, 12),
      belly: new THREE.CapsuleGeometry(0.18, 0.58, 5, 10),
      spot: new THREE.SphereGeometry(0.032, 6, 4),
      upperLeg: new THREE.CylinderGeometry(0.048, 0.032, 0.42, 7),
      lowerLeg: new THREE.CylinderGeometry(0.030, 0.022, 0.42, 6),
      hoof: new THREE.CylinderGeometry(0.024, 0.032, 0.06, 6),
      tail: new THREE.ConeGeometry(0.055, 0.22, 6),
      neck: new THREE.CylinderGeometry(0.09, 0.14, 0.46, 9),
      throat: new THREE.CylinderGeometry(0.055, 0.09, 0.36, 8),
      head: new THREE.SphereGeometry(0.115, 10, 8),
      muzzle: new THREE.BoxGeometry(0.075, 0.068, 0.12),
      nose: new THREE.SphereGeometry(0.025, 6, 5),
      ear: new THREE.ConeGeometry(0.042, 0.14, 6),
      antlerBeam: new THREE.CylinderGeometry(0.012, 0.022, 0.48, 6),
      antlerTine: new THREE.CylinderGeometry(0.008, 0.015, 0.22, 5),
    };
    return deerGeos;
  };

  // --- 1. Spotted Chital Deer (Cittalā Migā) ---
  const deerList = [];
  function createChitalDeer(x, z, yaw, scale, isStag, phase) {
    const dg = getDeerGeos();
    const g = new THREE.Group();
    const gy = getTerrainHeight(x, z);
    g.position.set(x, gy, z);
    g.rotation.y = yaw;
    g.scale.setScalar(scale);

    const sh = new THREE.Mesh(shadowDiskGeo, shadowDiskMat);
    sh.scale.set(0.9, 1, 1.35);
    sh.position.y = 0.03;
    g.add(sh);

    const body = new THREE.Mesh(dg.body, deerCoatMat);
    body.rotation.x = Math.PI * 0.5;
    body.position.set(0, 0.86, 0);
    body.scale.set(0.92, 1.0, 1.08);
    body.castShadow = true;
    g.add(body);

    const belly = new THREE.Mesh(dg.belly, deerBellyMat);
    belly.rotation.x = Math.PI * 0.5;
    belly.position.set(0, 0.77, 0);
    g.add(belly);

    for (let s = 0; s < 14; s++) {
      const side = s % 2 === 0 ? 1 : -1;
      const sp = new THREE.Mesh(dg.spot, deerSpotMat);
      sp.scale.set(0.45, 0.9, 1.15);
      sp.position.set(side * (0.195 + (s % 3) * 0.008), 0.86 + ((s * 3) % 5) * 0.038 - 0.04, -0.36 + (s / 13) * 0.68);
      g.add(sp);
    }

    const legOffsets = [[-0.14, 0.34], [0.14, 0.34], [-0.15, -0.34], [0.15, -0.34]];
    for (const [lx, lz] of legOffsets) {
      const u = new THREE.Mesh(dg.upperLeg, deerCoatMat);
      u.position.set(lx, 0.62, lz);
      u.castShadow = true;
      const l = new THREE.Mesh(dg.lowerLeg, deerCoatMat);
      l.position.set(lx, 0.25, lz + (lz < 0 ? -0.025 : 0.01));
      l.castShadow = true;
      const h = new THREE.Mesh(dg.hoof, deerHoofMat);
      h.position.set(lx, 0.03, lz + (lz < 0 ? -0.025 : 0.01));
      g.add(u, l, h);
    }

    const tail = new THREE.Mesh(dg.tail, deerBellyMat);
    tail.rotation.x = -Math.PI * 0.78;
    tail.position.set(0, 0.90, -0.56);
    g.add(tail);

    const neckPivot = new THREE.Group();
    neckPivot.position.set(0, 0.92, 0.42);
    g.add(neckPivot);

    const neck = new THREE.Mesh(dg.neck, deerCoatMat);
    neck.position.set(0, 0.19, 0.11);
    neck.rotation.x = 0.46;
    neck.castShadow = true;
    neckPivot.add(neck);

    const throat = new THREE.Mesh(dg.throat, deerBellyMat);
    throat.position.set(0, 0.17, 0.17);
    throat.rotation.x = 0.46;
    neckPivot.add(throat);

    const head = new THREE.Mesh(dg.head, deerCoatMat);
    head.scale.set(0.84, 0.88, 1.38);
    head.position.set(0, 0.42, 0.28);
    head.castShadow = true;
    neckPivot.add(head);

    const muzzle = new THREE.Mesh(dg.muzzle, deerCoatMat);
    muzzle.position.set(0, 0.38, 0.43);
    neckPivot.add(muzzle);

    const nose = new THREE.Mesh(dg.nose, deerHoofMat);
    nose.position.set(0, 0.39, 0.495);
    neckPivot.add(nose);

    for (const side of [-1, 1]) {
      const ear = new THREE.Mesh(dg.ear, deerCoatMat);
      ear.scale.set(0.55, 1.0, 1.0);
      ear.position.set(side * 0.11, 0.52, 0.22);
      ear.rotation.set(-0.28, 0, -side * 0.72);
      neckPivot.add(ear);
    }

    if (isStag) {
      for (const side of [-1, 1]) {
        const beam = new THREE.Mesh(dg.antlerBeam, antlerMat);
        beam.position.set(side * 0.12, 0.66, 0.18);
        beam.rotation.set(-0.35, 0, -side * 0.42);
        neckPivot.add(beam);
        const tine = new THREE.Mesh(dg.antlerTine, antlerMat);
        tine.position.set(side * 0.17, 0.69, 0.27);
        tine.rotation.set(0.42, 0, -side * 0.28);
        neckPivot.add(tine);
      }
    }

    faunaGroup.add(g);
    deerList.push({ g, neckPivot, tail, phase, baseYaw: yaw, grazes: rand() < 0.65 });
  }

  const deerCount = fCfg.chital ?? 0;
  if (deerCount > 0) {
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
      const spot = sampleDrySpot(a.x + range(-4.5, 4.5), a.z + range(-4.5, 4.5), 4.0);
      createChitalDeer(spot.x, spot.z, range(0, TAU), range(0.84, 1.08), i === 0 || i === Math.ceil(deerCount * 0.58), i * 1.45);
    }
  }

  let egretGeos = null;
  const getEgretGeos = () => {
    if (egretGeos) return egretGeos;
    egretGeos = {
      leg: new THREE.CylinderGeometry(0.014, 0.012, 0.56, 5),
      body: new THREE.CapsuleGeometry(0.11, 0.28, 6, 10),
      neckLow: new THREE.CylinderGeometry(0.032, 0.048, 0.28, 7),
      neckHigh: new THREE.CylinderGeometry(0.026, 0.032, 0.28, 7),
      head: new THREE.SphereGeometry(0.056, 8, 7),
      beak: new THREE.ConeGeometry(0.02, 0.19, 6),
    };
    return egretGeos;
  };

  // --- 2. White River Egrets (Balākā / Koñca) ---
  const egretList = [];
  function createEgret(x, z, yaw, scale, phase) {
    const eg = getEgretGeos();
    const g = new THREE.Group();
    const gy = Math.max(waterLevel - 0.14, getTerrainHeight(x, z));
    g.position.set(x, gy, z);
    g.rotation.y = yaw;
    g.scale.setScalar(scale);

    for (const side of [-1, 1]) {
      const leg = new THREE.Mesh(eg.leg, egretLegMat);
      leg.position.set(side * 0.065, 0.25, side * 0.03);
      g.add(leg);
    }

    const body = new THREE.Mesh(eg.body, egretWhiteMat);
    body.rotation.x = Math.PI * 0.44;
    body.position.set(0, 0.58, -0.02);
    body.scale.set(0.84, 1.0, 0.94);
    body.castShadow = true;
    g.add(body);

    const neckPivot = new THREE.Group();
    neckPivot.position.set(0, 0.65, 0.15);
    g.add(neckPivot);

    const neckLow = new THREE.Mesh(eg.neckLow, egretWhiteMat);
    neckLow.position.set(0, 0.12, 0.04);
    neckLow.rotation.x = 0.22;
    neckPivot.add(neckLow);

    const neckHigh = new THREE.Mesh(eg.neckHigh, egretWhiteMat);
    neckHigh.position.set(0, 0.34, 0.04);
    neckHigh.rotation.x = -0.18;
    neckPivot.add(neckHigh);

    const head = new THREE.Mesh(eg.head, egretWhiteMat);
    head.scale.set(0.85, 0.88, 1.25);
    head.position.set(0, 0.48, 0.035);
    neckPivot.add(head);

    const beak = new THREE.Mesh(eg.beak, egretBeakMat);
    beak.rotation.x = Math.PI * 0.5;
    beak.position.set(0, 0.475, 0.18);
    neckPivot.add(beak);

    faunaGroup.add(g);
    egretList.push({ g, neckPivot, phase });
  }

  const egretCount = fCfg.egrets ?? 0;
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

  let craneGeos = null;
  const getCraneGeos = () => {
    if (craneGeos) return craneGeos;
    craneGeos = {
      leg: new THREE.CylinderGeometry(0.018, 0.015, 0.88, 6),
      body: new THREE.CapsuleGeometry(0.16, 0.40, 6, 10),
      neckLow: new THREE.CylinderGeometry(0.040, 0.062, 0.34, 7),
      neckRed: new THREE.CylinderGeometry(0.036, 0.042, 0.26, 7),
      head: new THREE.SphereGeometry(0.072, 8, 7),
      beak: new THREE.ConeGeometry(0.022, 0.22, 6),
    };
    return craneGeos;
  };

  // --- 3. Sarus Cranes (Sārasa — tall 1.52m pearl-grey wetland cranes with crimson neck) ---
  const craneList = [];
  function createSarusCrane(x, z, yaw, phase) {
    const cg = getCraneGeos();
    const g = new THREE.Group();
    const gy = Math.max(waterLevel - 0.12, getTerrainHeight(x, z));
    g.position.set(x, gy, z);
    g.rotation.y = yaw;

    for (const side of [-1, 1]) {
      const leg = new THREE.Mesh(cg.leg, craneLegMat);
      leg.position.set(side * 0.09, 0.44, side * 0.04);
      g.add(leg);
    }
    const body = new THREE.Mesh(cg.body, craneGreyMat);
    body.rotation.x = Math.PI * 0.42;
    body.position.set(0, 0.94, 0);
    body.scale.set(0.84, 1.0, 1.0);
    body.castShadow = true;
    g.add(body);

    const neckPivot = new THREE.Group();
    neckPivot.position.set(0, 1.05, 0.22);
    g.add(neckPivot);

    const neckLow = new THREE.Mesh(cg.neckLow, craneGreyMat);
    neckLow.position.set(0, 0.14, 0.05);
    neckLow.rotation.x = 0.18;
    neckPivot.add(neckLow);

    const neckRed = new THREE.Mesh(cg.neckRed, craneRedMat);
    neckRed.position.set(0, 0.40, 0.06);
    neckRed.rotation.x = -0.10;
    neckPivot.add(neckRed);

    const head = new THREE.Mesh(cg.head, craneRedMat);
    head.scale.set(0.84, 0.88, 1.24);
    head.position.set(0, 0.56, 0.07);
    neckPivot.add(head);

    const beak = new THREE.Mesh(cg.beak, egretBeakMat);
    beak.rotation.x = Math.PI * 0.5;
    beak.position.set(0, 0.55, 0.22);
    neckPivot.add(beak);

    faunaGroup.add(g);
    craneList.push({ neckPivot, phase });
  }

  const craneCount = fCfg.sarus_cranes ?? 0;
  for (let i = 0; i < craneCount; i++) {
    if (pondCenter) {
      const a = 0.6 + i * 1.45;
      createSarusCrane(
        pondCenter.x + Math.cos(a) * (pondCenter.rx + 1.4),
        pondCenter.z + Math.sin(a) * (pondCenter.rz + 1.4),
        a + Math.PI * 0.6,
        i * 1.9
      );
    } else {
      const z = -12 + i * 10;
      const x = getRiverCenterX(z) - getRiverHalfWidth(z) - 1.6;
      createSarusCrane(x, z, range(0, TAU), i * 1.9);
    }
  }

  let peaGeos = null;
  const getPeaGeos = () => {
    if (peaGeos) return peaGeos;
    const fanGeo = new THREE.CircleGeometry(1.15, 10, -Math.PI * 0.2, Math.PI * 0.4);
    fanGeo.rotateY(Math.PI * 0.5);
    fanGeo.rotateZ(Math.PI * 0.5);
    peaGeos = {
      leg: new THREE.CylinderGeometry(0.015, 0.012, 0.34, 5),
      body: new THREE.CapsuleGeometry(0.14, 0.28, 6, 10),
      breast: new THREE.SphereGeometry(0.115, 8, 7),
      neck: new THREE.CylinderGeometry(0.038, 0.068, 0.32, 8),
      head: new THREE.SphereGeometry(0.062, 8, 7),
      beak: new THREE.ConeGeometry(0.018, 0.08, 5),
      stalk: new THREE.CylinderGeometry(0.005, 0.005, 0.11, 4),
      tip: new THREE.SphereGeometry(0.014, 5, 4),
      fan: fanGeo,
      eye: new THREE.CircleGeometry(0.042, 8),
      pupil: new THREE.CircleGeometry(0.02, 7),
    };
    return peaGeos;
  };

  // --- 4. Indian Peafowl (Mora) ---
  const peaList = [];
  function createPeafowl(x, z, radius, phase) {
    const pg = getPeaGeos();
    const g = new THREE.Group();
    g.position.set(x, getTerrainHeight(x, z), z);

    const sh = new THREE.Mesh(shadowDiskGeo, shadowDiskMat);
    sh.scale.set(0.55, 1, 0.95);
    sh.position.y = 0.03;
    g.add(sh);

    for (const side of [-1, 1]) {
      const leg = new THREE.Mesh(pg.leg, deerHoofMat);
      leg.position.set(side * 0.07, 0.17, 0);
      g.add(leg);
    }

    const body = new THREE.Mesh(pg.body, peaWingMat);
    body.rotation.x = Math.PI * 0.42;
    body.position.set(0, 0.42, 0);
    body.scale.set(0.88, 1.0, 0.96);
    body.castShadow = true;
    g.add(body);

    const neckPivot = new THREE.Group();
    neckPivot.position.set(0, 0.48, 0.16);
    g.add(neckPivot);

    const breast = new THREE.Mesh(pg.breast, peaBlueMat);
    breast.position.set(0, 0.04, 0.04);
    neckPivot.add(breast);

    const neck = new THREE.Mesh(pg.neck, peaBlueMat);
    neck.position.set(0, 0.22, 0.08);
    neck.rotation.x = 0.18;
    neckPivot.add(neck);

    const head = new THREE.Mesh(pg.head, peaBlueMat);
    head.scale.set(0.86, 0.88, 1.18);
    head.position.set(0, 0.40, 0.11);
    neckPivot.add(head);

    const beak = new THREE.Mesh(pg.beak, egretBeakMat);
    beak.rotation.x = Math.PI * 0.5;
    beak.position.set(0, 0.39, 0.20);
    neckPivot.add(beak);

    for (let c = -1; c <= 1; c++) {
      const stalk = new THREE.Mesh(pg.stalk, peaBlueMat);
      stalk.position.set(c * 0.025, 0.49, 0.09);
      stalk.rotation.z = -c * 0.25;
      const tip = new THREE.Mesh(pg.tip, peaEyeMat);
      tip.position.set(c * 0.042, 0.54, 0.09);
      neckPivot.add(stalk, tip);
    }

    const trainGroup = new THREE.Group();
    trainGroup.position.set(0, 0.42, -0.14);
    g.add(trainGroup);
    const train = new THREE.Mesh(pg.fan, peaTrainMat);
    train.rotation.x = -Math.PI * 0.42;
    train.position.set(0, -0.02, -0.02);
    train.castShadow = true;
    trainGroup.add(train);

    const eyes = [
      [0, -0.06, -0.45], [-0.14, -0.08, -0.58], [0.14, -0.08, -0.58],
      [-0.24, -0.12, -0.78], [0, -0.10, -0.82], [0.24, -0.12, -0.78],
    ];
    for (const [ex, ey, ez] of eyes) {
      const e = new THREE.Mesh(pg.eye, peaEyeMat);
      e.rotation.x = -Math.PI * 0.42;
      e.position.set(ex, ey + 0.03, ez);
      const p = new THREE.Mesh(pg.pupil, peaPupilMat);
      p.rotation.x = -Math.PI * 0.42;
      p.position.set(ex, ey + 0.036, ez);
      trainGroup.add(e, p);
    }

    faunaGroup.add(g);
    peaList.push({ g, neckPivot, trainGroup, cx: x, cz: z, radius, phase });
  }

  const peaCount = fCfg.peafowl ?? 0;
  for (let i = 0; i < peaCount; i++) {
    const sp = recipe?.archetypeId === "kosala_monastery_park" && i === 0
      ? { x: -49.0, z: -13.0 }
      : sampleDrySpot(-20 + i * 14, -10 + (i % 2) * 26, 12);
    createPeafowl(sp.x, sp.z, 2.5, i * 2.1);
  }

  let eleGeos = null;
  const getEleGeos = () => {
    if (eleGeos) return eleGeos;
    eleGeos = {
      torso: new THREE.CapsuleGeometry(0.95, 1.85, 8, 14),
      leg: new THREE.CylinderGeometry(0.32, 0.30, 1.65, 10),
      cranium: new THREE.SphereGeometry(0.72, 12, 10),
      ear: new THREE.CircleGeometry(0.66, 10),
      tusk: new THREE.CylinderGeometry(0.025, 0.085, 1.05, 8),
      trunk1: new THREE.CylinderGeometry(0.18, 0.28, 0.92, 9),
      trunk2: new THREE.CylinderGeometry(0.10, 0.18, 0.85, 8),
      tail: new THREE.CylinderGeometry(0.04, 0.06, 0.95, 6),
    };
    return eleGeos;
  };

  // --- 5. Solitary Forest Elephant (Pārileyyaka Nāga / Hatthī, ~2.85 m shoulder) ---
  const eleList = [];
  function createElephant(x, z, yaw) {
    const elg = getEleGeos();
    const g = new THREE.Group();
    g.position.set(x, getTerrainHeight(x, z), z);
    g.rotation.y = yaw;

    const sh = new THREE.Mesh(shadowDiskGeo, shadowDiskMat);
    sh.scale.set(2.4, 1, 3.6);
    sh.position.y = 0.04;
    g.add(sh);

    const torso = new THREE.Mesh(elg.torso, eleSkinMat);
    torso.rotation.x = Math.PI * 0.5;
    torso.position.set(0, 2.05, 0);
    torso.scale.set(0.96, 1.0, 1.08);
    torso.castShadow = true;
    g.add(torso);

    for (const [lx, lz] of [[-0.56, 0.92], [0.56, 0.92], [-0.58, -0.92], [0.58, -0.92]]) {
      const leg = new THREE.Mesh(elg.leg, eleSkinMat);
      leg.position.set(lx, 0.82, lz);
      leg.castShadow = true;
      g.add(leg);
    }

    const headPivot = new THREE.Group();
    headPivot.position.set(0, 2.45, 1.52);
    g.add(headPivot);

    const cranium = new THREE.Mesh(elg.cranium, eleSkinMat);
    cranium.scale.set(0.92, 1.05, 0.96);
    cranium.castShadow = true;
    headPivot.add(cranium);

    const leftEar = new THREE.Mesh(elg.ear, eleEarMat);
    leftEar.position.set(-0.62, 0.08, -0.18);
    leftEar.rotation.y = -0.65;
    const rightEar = new THREE.Mesh(elg.ear, eleEarMat);
    rightEar.position.set(0.62, 0.08, -0.18);
    rightEar.rotation.y = 0.65;
    headPivot.add(leftEar, rightEar);

    for (const side of [-1, 1]) {
      const tusk = new THREE.Mesh(elg.tusk, ivoryMat);
      tusk.position.set(side * 0.34, -0.45, 0.62);
      tusk.rotation.x = 1.05;
      tusk.rotation.z = side * 0.16;
      headPivot.add(tusk);
    }

    const trunkPivot = new THREE.Group();
    trunkPivot.position.set(0, -0.22, 0.62);
    headPivot.add(trunkPivot);
    const trunk1 = new THREE.Mesh(elg.trunk1, eleSkinMat);
    trunk1.position.set(0, -0.42, 0.12);
    trunk1.rotation.x = 0.25;
    const trunk2 = new THREE.Mesh(elg.trunk2, eleSkinMat);
    trunk2.position.set(0, -1.16, 0.30);
    trunk2.rotation.x = -0.18;
    trunkPivot.add(trunk1, trunk2);

    const tail = new THREE.Mesh(elg.tail, eleSkinMat);
    tail.position.set(0, 1.65, -1.68);
    tail.rotation.x = 0.18;
    g.add(tail);

    faunaGroup.add(g);
    if (solidColliders) solidColliders.push({ x, z, r: 2.0 });
    eleList.push({ leftEar, rightEar, trunkPivot, headPivot, tail });
  }

  const eleCount = fCfg.solitary_elephant ?? 0;
  for (let i = 0; i < eleCount; i++) {
    const sp = recipe?.overrides?.parileyyakaElephant ? { x: -16, z: -2 } : sampleDrySpot(-26, 8, 16);
    createElephant(sp.x, sp.z, 0.85);
  }

  // --- 6. Soaring Vultures / Kites (Gijjha) ---
  const vCount = fCfg.vultures ?? 0;
  let vulturesMesh = null;
  const vSpecs = [];
  if (vCount > 0) {
    const vGeo = new THREE.BufferGeometry();
    vGeo.setAttribute(
      "position",
      new THREE.Float32BufferAttribute([
        0, 0, -0.35,   0, 0, 0.45,    1.05, 0.14, 0.05,
        0, 0, -0.35,  -1.05, 0.14, 0.05,  0, 0, 0.45,
      ], 3)
    );
    vGeo.computeVertexNormals();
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

  // --- 7. Instanced Butterflies & Dragonflies ---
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
  wingGeo.setAttribute(
    "color",
    new THREE.Float32BufferAttribute([
      1, 0.85, 0.35,  1, 0.92, 0.65,  0.95, 0.72, 0.24,
      1, 0.85, 0.35,  0.95, 0.72, 0.24,  1, 0.9, 0.55,
      0.95, 0.78, 0.3,  1, 0.9, 0.55,  0.92, 0.66, 0.22,
    ], 3)
  );
  wingGeo.computeVertexNormals();
  const wingMat = new THREE.MeshBasicMaterial({ vertexColors: true, side: THREE.DoubleSide });
  const wings = new THREE.InstancedMesh(wingGeo, wingMat, Math.max(1, bSpecs.length * 2));
  wings.frustumCulled = false;
  if (bSpecs.length > 0) faunaGroup.add(wings);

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
      d.neckPivot.rotation.x = graze * 1.02 + Math.sin(elapsed * 2.1 + d.phase) * 0.04 * graze;
      d.neckPivot.rotation.y = Math.sin(elapsed * 0.28 + d.phase * 1.7) * 0.28 * (1 - graze * 0.7);
      d.tail.rotation.z = Math.sin(elapsed * 3.4 + d.phase) * 0.12;
      d.g.rotation.y = d.baseYaw + Math.sin(elapsed * 0.12 + d.phase) * 0.04;
    }

    for (const e of egretList) {
      const strike = Math.pow(Math.max(0, Math.sin(elapsed * 0.55 + e.phase)), 3.0);
      e.neckPivot.rotation.x = strike * 1.15 + Math.sin(elapsed * 1.1 + e.phase) * 0.05;
      e.neckPivot.rotation.y = Math.sin(elapsed * 0.32 + e.phase * 2.0) * 0.32 * (1 - strike);
    }

    for (const c of craneList) {
      c.neckPivot.rotation.x = Math.pow(Math.max(0, Math.sin(elapsed * 0.36 + c.phase)), 2.5) * 0.72;
      c.neckPivot.rotation.y = Math.sin(elapsed * 0.26 + c.phase) * 0.28;
    }

    for (const p of peaList) {
      const a = elapsed * 0.16 + p.phase;
      const nx = p.cx + Math.cos(a) * p.radius;
      const nz = p.cz + Math.sin(a) * p.radius * 0.8;
      p.g.position.set(nx, getTerrainHeight(nx, nz), nz);
      p.g.rotation.y = Math.atan2(-Math.sin(a), Math.cos(a) * 0.8);
      p.neckPivot.rotation.x = Math.sin(elapsed * 4.2 + p.phase) * 0.08 + Math.max(0, Math.sin(elapsed * 0.5 + p.phase)) * 0.35;
      p.trainGroup.rotation.x = Math.sin(elapsed * 0.9 + p.phase) * 0.08;
      p.trainGroup.rotation.z = Math.sin(elapsed * 1.4 + p.phase) * 0.04;
    }

    for (const el of eleList) {
      const flap = Math.sin(elapsed * 0.85) * 0.22;
      el.leftEar.rotation.y = -0.65 - flap;
      el.rightEar.rotation.y = 0.65 + flap;
      el.trunkPivot.rotation.x = Math.sin(elapsed * 0.65) * 0.24;
      el.trunkPivot.rotation.z = Math.sin(elapsed * 0.42) * 0.14;
      el.headPivot.rotation.y = Math.sin(elapsed * 0.22) * 0.12;
      el.tail.rotation.z = Math.sin(elapsed * 1.6) * 0.18;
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

  return { updateFauna };
}
