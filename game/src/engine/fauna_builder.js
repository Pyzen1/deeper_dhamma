/**
 * Living 5th-century BCE Ancient India fauna builder for Pāṭipada:
 *   - Cittalā Migā (Spotted Chital deer herds — grazing & alert head-lift cycles)
 *   - Balākā / Koñca (White river egrets wading in river & lotus tank shoals)
 *   - Mora (Indian peafowl with iridescent neck, crest & eye-spotted shimmering train)
 *   - Fluttering butterflies & shimmering teal pond/river dragonflies
 */
import * as THREE from "three";

const TAU = Math.PI * 2;

export function buildFaunaWorld({
  root,
  getTerrainHeight,
  getRiverCenterX,
  getRiverHalfWidth,
  pondCenter,
  waterLevel,
  rand,
  applyShader,
}) {
  const faunaGroup = new THREE.Group();
  faunaGroup.name = "ancient_india_fauna";
  root.add(faunaGroup);

  const range = (a, b) => a + (b - a) * rand();

  // Shared fauna materials (warm sunlight shading via woodland shader where suitable)
  const deerCoatMat = new THREE.MeshStandardMaterial({ color: "#b67942", roughness: 0.86 });
  const deerBellyMat = new THREE.MeshStandardMaterial({ color: "#eadbc4", roughness: 0.9 });
  const deerSpotMat = new THREE.MeshStandardMaterial({ color: "#f6efe0", roughness: 0.88 });
  const deerHoofMat = new THREE.MeshStandardMaterial({ color: "#3b2c20", roughness: 0.85 });
  const antlerMat = new THREE.MeshStandardMaterial({ color: "#c9b38f", roughness: 0.82 });

  const egretWhiteMat = new THREE.MeshStandardMaterial({ color: "#f5f3ec", roughness: 0.72 });
  const egretBeakMat = new THREE.MeshStandardMaterial({ color: "#d6a438", roughness: 0.55 });
  const egretLegMat = new THREE.MeshStandardMaterial({ color: "#2c312e", roughness: 0.78 });

  const peaBlueMat = new THREE.MeshStandardMaterial({ color: "#15498c", roughness: 0.36, metalness: 0.32 });
  const peaWingMat = new THREE.MeshStandardMaterial({ color: "#356648", roughness: 0.52, metalness: 0.18 });
  const peaTrainMat = new THREE.MeshStandardMaterial({ color: "#256e4c", roughness: 0.45, metalness: 0.24, side: THREE.DoubleSide });
  const peaEyeMat = new THREE.MeshStandardMaterial({ color: "#d8a836", emissive: "#1a2810", roughness: 0.3, metalness: 0.35 });
  const peaPupilMat = new THREE.MeshStandardMaterial({ color: "#163b72", roughness: 0.3, metalness: 0.4 });
  const shadowDiskGeo = new THREE.CircleGeometry(0.62, 16);
  shadowDiskGeo.rotateX(-Math.PI / 2);
  const shadowDiskMat = new THREE.MeshBasicMaterial({ color: 0x0f0a06, transparent: true, opacity: 0.28, depthWrite: false });

  for (const m of [deerCoatMat, deerBellyMat, egretWhiteMat, peaWingMat, peaTrainMat]) {
    if (applyShader) applyShader(m, "bark");
  }

  // --- 1. Spotted Chital Deer (Cittalā Migā) ---
  const deerList = [];
  function createChitalDeer(x, z, yaw, scale, isStag, phase) {
    const g = new THREE.Group();
    const gy = getTerrainHeight(x, z);
    g.position.set(x, gy, z);
    g.rotation.y = yaw;
    g.scale.setScalar(scale);

    // Contact shadow
    const sh = new THREE.Mesh(shadowDiskGeo, shadowDiskMat);
    sh.scale.set(0.9, 1, 1.35);
    sh.position.y = 0.03;
    g.add(sh);

    // Torso (warm tawny cylinder + rounded chest & rump)
    const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.24, 0.72, 6, 12), deerCoatMat);
    body.rotation.x = Math.PI * 0.5;
    body.position.set(0, 0.86, 0);
    body.scale.set(0.92, 1.0, 1.08);
    body.castShadow = true;
    g.add(body);

    const belly = new THREE.Mesh(new THREE.CapsuleGeometry(0.18, 0.58, 5, 10), deerBellyMat);
    belly.rotation.x = Math.PI * 0.5;
    belly.position.set(0, 0.77, 0);
    g.add(belly);

    // Distinctive white Chital dorsal & flank spots
    const spotGeo = new THREE.SphereGeometry(0.032, 6, 4);
    for (let s = 0; s < 14; s++) {
      const side = s % 2 === 0 ? 1 : -1;
      const sp = new THREE.Mesh(spotGeo, deerSpotMat);
      sp.scale.set(0.45, 0.9, 1.15);
      sp.position.set(
        side * (0.195 + (s % 3) * 0.008),
        0.86 + ((s * 3) % 5) * 0.038 - 0.04,
        -0.36 + (s / 13) * 0.68
      );
      g.add(sp);
    }

    // 4 slender articulated legs + dark hooves
    const legOffsets = [[-0.14, 0.34], [0.14, 0.34], [-0.15, -0.34], [0.15, -0.34]];
    const upperGeo = new THREE.CylinderGeometry(0.048, 0.032, 0.42, 7);
    const lowerGeo = new THREE.CylinderGeometry(0.030, 0.022, 0.42, 6);
    const hoofGeo = new THREE.CylinderGeometry(0.024, 0.032, 0.06, 6);
    for (const [lx, lz] of legOffsets) {
      const u = new THREE.Mesh(upperGeo, deerCoatMat);
      u.position.set(lx, 0.62, lz);
      u.castShadow = true;
      const l = new THREE.Mesh(lowerGeo, deerCoatMat);
      l.position.set(lx, 0.25, lz + (lz < 0 ? -0.025 : 0.01));
      l.castShadow = true;
      const h = new THREE.Mesh(hoofGeo, deerHoofMat);
      h.position.set(lx, 0.03, lz + (lz < 0 ? -0.025 : 0.01));
      g.add(u, l, h);
    }

    // White tail
    const tail = new THREE.Mesh(new THREE.ConeGeometry(0.055, 0.22, 6), deerBellyMat);
    tail.rotation.x = -Math.PI * 0.78;
    tail.position.set(0, 0.90, -0.56);
    g.add(tail);

    // Hinged neck & head pivot (for grazing dip & watchful alert lift!)
    const neckPivot = new THREE.Group();
    neckPivot.position.set(0, 0.92, 0.42);
    g.add(neckPivot);

    const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.09, 0.14, 0.46, 9), deerCoatMat);
    neck.position.set(0, 0.19, 0.11);
    neck.rotation.x = 0.46;
    neck.castShadow = true;
    neckPivot.add(neck);

    const throat = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.09, 0.36, 8), deerBellyMat);
    throat.position.set(0, 0.17, 0.17);
    throat.rotation.x = 0.46;
    neckPivot.add(throat);

    const head = new THREE.Mesh(new THREE.SphereGeometry(0.115, 10, 8), deerCoatMat);
    head.scale.set(0.84, 0.88, 1.38);
    head.position.set(0, 0.42, 0.28);
    head.castShadow = true;
    neckPivot.add(head);

    const muzzle = new THREE.Mesh(new THREE.BoxGeometry(0.075, 0.068, 0.12), deerCoatMat);
    muzzle.position.set(0, 0.38, 0.43);
    neckPivot.add(muzzle);

    const nose = new THREE.Mesh(new THREE.SphereGeometry(0.025, 6, 5), deerHoofMat);
    nose.position.set(0, 0.39, 0.495);
    neckPivot.add(nose);

    const earGeo = new THREE.ConeGeometry(0.042, 0.14, 6);
    for (const side of [-1, 1]) {
      const ear = new THREE.Mesh(earGeo, deerCoatMat);
      ear.scale.set(0.55, 1.0, 1.0);
      ear.position.set(side * 0.11, 0.52, 0.22);
      ear.rotation.set(-0.28, 0, -side * 0.72);
      neckPivot.add(ear);
    }

    // Swept forked antlers on mature stags
    if (isStag) {
      for (const side of [-1, 1]) {
        const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.012, 0.022, 0.48, 6), antlerMat);
        beam.position.set(side * 0.12, 0.66, 0.18);
        beam.rotation.set(-0.35, 0, -side * 0.42);
        neckPivot.add(beam);
        const tine = new THREE.Mesh(new THREE.CylinderGeometry(0.008, 0.015, 0.22, 5), antlerMat);
        tine.position.set(side * 0.17, 0.69, 0.27);
        tine.rotation.set(0.42, 0, -side * 0.28);
        neckPivot.add(tine);
      }
    }

    faunaGroup.add(g);
    deerList.push({ g, neckPivot, tail, phase, baseYaw: yaw, grazes: rand() < 0.65 });
  }

  // Herd 1: Jetavana open meadow west-northwest of Lotus Tank
  const deerSpecs = [
    { x: -45.5, z: -21.5, yaw: 1.2, sc: 1.08, stag: true },
    { x: -43.2, z: -23.0, yaw: 0.4, sc: 0.96, stag: false },
    { x: -47.2, z: -19.2, yaw: 2.1, sc: 0.92, stag: false },
    { x: -42.0, z: -19.8, yaw: -0.6, sc: 0.78, stag: false },
    // Herd 2: Andhavana forest sunlit edge
    { x: -12.5, z: 24.5, yaw: -1.4, sc: 1.06, stag: true },
    { x: -15.2, z: 26.8, yaw: -0.5, sc: 0.95, stag: false },
    { x: -10.8, z: 27.6, yaw: 1.8, sc: 0.88, stag: false },
  ];
  deerSpecs.forEach((d, i) => createChitalDeer(d.x, d.z, d.yaw, d.sc, d.stag, i * 1.45));

  // --- 2. White River Egrets (Balākā / Koñca) ---
  const egretList = [];
  function createEgret(x, z, yaw, scale, phase) {
    const g = new THREE.Group();
    const gy = Math.max(waterLevel - 0.14, getTerrainHeight(x, z));
    g.position.set(x, gy, z);
    g.rotation.y = yaw;
    g.scale.setScalar(scale);

    // Wading legs
    const legGeo = new THREE.CylinderGeometry(0.014, 0.012, 0.56, 5);
    for (const side of [-1, 1]) {
      const leg = new THREE.Mesh(legGeo, egretLegMat);
      leg.position.set(side * 0.065, 0.25, side * 0.03);
      g.add(leg);
    }

    // Sleek ivory body
    const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.11, 0.28, 6, 10), egretWhiteMat);
    body.rotation.x = Math.PI * 0.44;
    body.position.set(0, 0.58, -0.02);
    body.scale.set(0.84, 1.0, 0.94);
    body.castShadow = true;
    g.add(body);

    // Articulated S-curved neck pivot
    const neckPivot = new THREE.Group();
    neckPivot.position.set(0, 0.65, 0.15);
    g.add(neckPivot);

    const neckLow = new THREE.Mesh(new THREE.CylinderGeometry(0.032, 0.048, 0.28, 7), egretWhiteMat);
    neckLow.position.set(0, 0.12, 0.04);
    neckLow.rotation.x = 0.22;
    neckPivot.add(neckLow);

    const neckHigh = new THREE.Mesh(new THREE.CylinderGeometry(0.026, 0.032, 0.28, 7), egretWhiteMat);
    neckHigh.position.set(0, 0.34, 0.04);
    neckHigh.rotation.x = -0.18;
    neckPivot.add(neckHigh);

    const head = new THREE.Mesh(new THREE.SphereGeometry(0.056, 8, 7), egretWhiteMat);
    head.scale.set(0.85, 0.88, 1.25);
    head.position.set(0, 0.48, 0.035);
    neckPivot.add(head);

    const beak = new THREE.Mesh(new THREE.ConeGeometry(0.02, 0.19, 6), egretBeakMat);
    beak.rotation.x = Math.PI * 0.5;
    beak.position.set(0, 0.475, 0.18);
    neckPivot.add(beak);

    faunaGroup.add(g);
    egretList.push({ g, neckPivot, phase, baseYaw: yaw });
  }

  // 5 wading along Aciravatī river shoals
  const egretZs = [-16, -2, 12, 24, 38];
  egretZs.forEach((rz, i) => {
    const cx = getRiverCenterX(rz);
    const hw = getRiverHalfWidth(rz);
    const side = i % 2 === 0 ? -1 : -1;
    const rx = cx + side * (hw - range(0.8, 3.0));
    createEgret(rx, rz + range(-1.5, 1.5), range(0, TAU), range(0.95, 1.18), i * 1.3);
  });
  // 3 wading in Jetavana Lotus Tank shallows
  for (let i = 0; i < 3; i++) {
    const a = i * 2.15 + 0.5;
    const ex = pondCenter.x + Math.cos(a) * (pondCenter.rx * 0.80);
    const ez = pondCenter.z + Math.sin(a) * (pondCenter.rz * 0.80);
    createEgret(ex, ez, a + Math.PI, range(0.92, 1.12), 4.0 + i * 1.7);
  }

  // --- 3. Indian Peafowl (Mora) ---
  const peaList = [];
  function createPeafowl(x, z, radius, phase) {
    const g = new THREE.Group();
    const gy = getTerrainHeight(x, z);
    g.position.set(x, gy, z);

    const sh = new THREE.Mesh(shadowDiskGeo, shadowDiskMat);
    sh.scale.set(0.55, 1, 0.95);
    sh.position.y = 0.03;
    g.add(sh);

    // Legs
    const legGeo = new THREE.CylinderGeometry(0.015, 0.012, 0.34, 5);
    for (const side of [-1, 1]) {
      const leg = new THREE.Mesh(legGeo, deerHoofMat);
      leg.position.set(side * 0.07, 0.17, 0);
      g.add(leg);
    }

    // Body + folded bronze-green wings
    const body = new THREE.Mesh(new THREE.CapsuleGeometry(0.14, 0.28, 6, 10), peaWingMat);
    body.rotation.x = Math.PI * 0.42;
    body.position.set(0, 0.42, 0);
    body.scale.set(0.88, 1.0, 0.96);
    body.castShadow = true;
    g.add(body);

    // Iridescent cobalt-blue neck & breast
    const neckPivot = new THREE.Group();
    neckPivot.position.set(0, 0.48, 0.16);
    g.add(neckPivot);

    const breast = new THREE.Mesh(new THREE.SphereGeometry(0.115, 8, 7), peaBlueMat);
    breast.position.set(0, 0.04, 0.04);
    neckPivot.add(breast);

    const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.038, 0.068, 0.32, 8), peaBlueMat);
    neck.position.set(0, 0.22, 0.08);
    neck.rotation.x = 0.18;
    neckPivot.add(neck);

    const head = new THREE.Mesh(new THREE.SphereGeometry(0.062, 8, 7), peaBlueMat);
    head.scale.set(0.86, 0.88, 1.18);
    head.position.set(0, 0.40, 0.11);
    neckPivot.add(head);

    const beak = new THREE.Mesh(new THREE.ConeGeometry(0.018, 0.08, 5), egretBeakMat);
    beak.rotation.x = Math.PI * 0.5;
    beak.position.set(0, 0.39, 0.20);
    neckPivot.add(beak);

    // Triple royal plume crest
    for (let c = -1; c <= 1; c++) {
      const stalk = new THREE.Mesh(new THREE.CylinderGeometry(0.005, 0.005, 0.11, 4), peaBlueMat);
      stalk.position.set(c * 0.025, 0.49, 0.09);
      stalk.rotation.z = -c * 0.25;
      const tip = new THREE.Mesh(new THREE.SphereGeometry(0.014, 5, 4), peaEyeMat);
      tip.position.set(c * 0.042, 0.54, 0.09);
      neckPivot.add(stalk, tip);
    }

    // Elongated eye-spotted train fanning gently behind
    const trainGroup = new THREE.Group();
    trainGroup.position.set(0, 0.42, -0.14);
    g.add(trainGroup);
    const fanGeo = new THREE.CircleGeometry(1.15, 10, -Math.PI * 0.2, Math.PI * 0.4);
    fanGeo.rotateY(Math.PI * 0.5);
    fanGeo.rotateZ(Math.PI * 0.5);
    const train = new THREE.Mesh(fanGeo, peaTrainMat);
    train.rotation.x = -Math.PI * 0.42;
    train.position.set(0, -0.02, -0.02);
    train.castShadow = true;
    trainGroup.add(train);

    const eyeGeo = new THREE.CircleGeometry(0.042, 8);
    const pupilGeo = new THREE.CircleGeometry(0.02, 7);
    const eyes = [
      [0, -0.06, -0.45], [-0.14, -0.08, -0.58], [0.14, -0.08, -0.58],
      [-0.24, -0.12, -0.78], [0, -0.10, -0.82], [0.24, -0.12, -0.78],
      [-0.14, -0.14, -0.98], [0.14, -0.14, -0.98],
    ];
    for (const [ex, ey, ez] of eyes) {
      const e = new THREE.Mesh(eyeGeo, peaEyeMat);
      e.rotation.x = -Math.PI * 0.42;
      e.position.set(ex, ey + 0.03, ez);
      const p = new THREE.Mesh(pupilGeo, peaPupilMat);
      p.rotation.x = -Math.PI * 0.42;
      p.position.set(ex, ey + 0.036, ez);
      trainGroup.add(e, p);
    }

    faunaGroup.add(g);
    peaList.push({ g, neckPivot, trainGroup, cx: x, cz: z, radius, phase });
  }

  createPeafowl(-49.0, -13.0, 2.6, 0.4);
  createPeafowl(-53.5, 4.5, 2.2, 2.1);
  createPeafowl(-31.0, 41.0, 2.8, 4.2);

  // --- 4. Instanced Butterflies & Pond/River Dragonflies (28 animated insects) ---
  const bAnchors = [
    { x: pondCenter.x, z: pondCenter.z, r: 6.5, h: 1.25 },
    { x: -12, z: -18, r: 5.5, h: 1.45 },
    { x: 18, z: -26, r: 6.0, h: 1.35 },
    { x: 46, z: 16, r: 5.0, h: 1.6 },
    { x: -34, z: 44, r: 5.0, h: 1.45 },
    { x: -64, z: -10, r: 4.5, h: 1.3 },
  ];
  const bSpecs = [];
  for (let i = 0; i < 18; i++) {
    const anc = bAnchors[i % bAnchors.length];
    bSpecs.push({
      x: anc.x + range(-3.5, 3.5),
      z: anc.z + range(-3.5, 3.5),
      r: anc.r * range(0.55, 1.05),
      h: anc.h + range(-0.2, 0.6),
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
  const wings = new THREE.InstancedMesh(wingGeo, wingMat, bSpecs.length * 2);
  wings.frustumCulled = false;
  faunaGroup.add(wings);

  // Dragonflies hovering over Jetavana Lotus Tank & Aciravatī river
  const dSpecs = [];
  for (let i = 0; i < 10; i++) {
    const onPond = i < 5;
    const rz = -12 + (i - 5) * 12;
    dSpecs.push({
      x: onPond ? pondCenter.x + range(-5, 5) : getRiverCenterX(rz) - getRiverHalfWidth(rz) * range(0.3, 0.85),
      z: onPond ? pondCenter.z + range(-4, 4) : rz,
      r: onPond ? range(1.8, 3.2) : range(2.0, 4.0),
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
  const dragonflies = new THREE.InstancedMesh(dfGeo, dfMat, dSpecs.length);
  dragonflies.frustumCulled = false;
  faunaGroup.add(dragonflies);

  const mParent = new THREE.Matrix4();
  const mLocal = new THREE.Matrix4();
  const eul = new THREE.Euler();
  const scV = new THREE.Vector3();
  const posV = new THREE.Vector3();

  function updateFauna(elapsed) {
    // Deer: gentle grazing dip & alert head lift
    for (const d of deerList) {
      const cycle = Math.sin(elapsed * 0.42 + d.phase);
      const graze = d.grazes ? Math.max(0, cycle) : Math.max(0, cycle - 0.35);
      d.neckPivot.rotation.x = graze * 1.02 + Math.sin(elapsed * 2.1 + d.phase) * 0.04 * graze;
      d.neckPivot.rotation.y = Math.sin(elapsed * 0.28 + d.phase * 1.7) * 0.28 * (1 - graze * 0.7);
      d.tail.rotation.z = Math.sin(elapsed * 3.4 + d.phase) * 0.12;
      d.g.rotation.y = d.baseYaw + Math.sin(elapsed * 0.12 + d.phase) * 0.04;
    }

    // Egrets: slow foraging dip & upright watchfulness
    for (const e of egretList) {
      const strike = Math.pow(Math.max(0, Math.sin(elapsed * 0.55 + e.phase)), 3.0);
      e.neckPivot.rotation.x = strike * 1.15 + Math.sin(elapsed * 1.1 + e.phase) * 0.05;
      e.neckPivot.rotation.y = Math.sin(elapsed * 0.32 + e.phase * 2.0) * 0.32 * (1 - strike);
    }

    // Peafowl: slow serene patrol arc & tail shimmer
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

    // Butterflies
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

    // Dragonflies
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

  return { updateFauna };
}
