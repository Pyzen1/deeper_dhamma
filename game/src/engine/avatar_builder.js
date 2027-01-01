/**
 * Sculpted & Cloth-Simulated THREE.SkinnedMesh Monastic Avatar Rig for The Awakened One: Path of the Buddha.
 *
 * Loads deterministic Blender 5.2.1 LTS binary character exports from:
 *   ./assets/models/avatars.json
 *   ./assets/models/bhikkhu.bin   (1.74m, ekaṁsa ticīvara, 25 bones, baked 64-ray AO)
 *   ./assets/models/bhikkhuni.bin (1.63m, pañcacīvara full-shoulder shawl, 25 bones)
 *
 * Supports 3 velocity-driven locomotion gaits (Walk, Hurry, Run) and 9 canonical
 * monastic postures (Stand, Alms Bowl, Añjali Bow, Sit (Seat), Meditate, Sit (Rest),
 * Prostrate, Lie (Back), Lie (Lion)) with smooth quaternion slerp transitions.
 * Only the alms bowl (patta) is attached in alms mode; all seat/mat postures are body-only.
 *
 * Coordinate & Bone Contract (identity bind quaternions aligned to Three.js axes):
 *   +X = Anatomical LEFT
 *   -X = Anatomical RIGHT
 *   +Y = Up (y = 0.000 under bare soles)
 *   +Z = Forward (face, chest, toes)
 *   XYZ Euler mirror rule (L -> R): (rx, -ry, -rz).
 */
import * as THREE from "three";

export const POSTURE_LIST = [
  { id: "stand", label: "Stand" },
  { id: "alms", label: "Alms Bowl" },
  { id: "anjali", label: "Añjali Bow" },
  { id: "sit_chair", label: "Sit (Seat)" },
  { id: "sit_meditate", label: "Meditate" },
  { id: "sit_rest", label: "Sit (Rest)" },
  { id: "kneel_bow", label: "Prostrate" },
  { id: "lie_back", label: "Lie (Back)" },
  { id: "lie_side", label: "Lie (Lion)" },
];

const POSTURE_IDS = new Set(POSTURE_LIST.map((p) => p.id));

const ROLE_PROFILES = {
  bhikkhu: {
    id: "bhikkhu",
    label: "Monk",
    outerColor: "#b35c1a",
    shawlColor: "#9b4b12",
    innerColor: "#78370d",
    armDropZ: 0.0,
  },
  bhikkhuni: {
    id: "bhikkhuni",
    label: "Nun",
    outerColor: "#804428",
    shawlColor: "#935233",
    innerColor: "#5c2e19",
    armDropZ: 0.0,
  },
};

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

function lerp(a, b, t) {
  return a + (b - a) * t;
}

function smoothstep(e0, e1, x) {
  const t = clamp((x - e0) / (e1 - e0 || 1e-6), 0, 1);
  return t * t * (3 - 2 * t);
}

function hash2(x, y) {
  const n = Math.sin(x * 127.1 + y * 311.7) * 43758.5453123;
  return n - Math.floor(n);
}

function mirrorXYZ(r) {
  return [r[0], -r[1], -r[2]];
}

/**
 * Fine 512x512 hand-loomed khadi cotton micro-weave (uniform vat-dyed tone).
 */
function createFineKhadiTextures() {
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

function createContactShadowTexture() {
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

function createWaterRippleTexture() {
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

function applySoftRimShader(mat, strength = 0.24) {
  mat.onBeforeCompile = (shader) => {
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

let _sharedAssetsPromise = null;
function loadSharedAvatarAssets() {
  if (_sharedAssetsPromise) return _sharedAssetsPromise;
  _sharedAssetsPromise = (async () => {
    const khadi = createFineKhadiTextures();
    const shadowTex = createContactShadowTexture();
    const rippleTex = createWaterRippleTexture();

    const fetchManifestAndBins = async (forceReload = false) => {
      const bust = forceReload ? `?bust=${Date.now()}` : "";
      const fetchOpts = { cache: forceReload ? "reload" : "no-cache" };
      const [manifestResp, posesResp] = await Promise.all([
        fetch(`./assets/models/avatars.json${bust}`, fetchOpts),
        fetch(`./assets/data/poses.json${bust}`, fetchOpts).catch(() => null),
      ]);
      if (!manifestResp.ok) throw new Error(`Failed to load avatars.json (${manifestResp.status})`);
      const manifest = await manifestResp.json();
      let posesData = null;
      if (posesResp && posesResp.ok) {
        try {
          posesData = await posesResp.json();
        } catch (e) {
          console.warn("Could not parse poses.json; using built-in defaults:", e);
        }
      }

      const binaries = {};
      let mismatch = false;
      await Promise.all(
        Object.entries(manifest.roles).map(async ([roleKey, meta]) => {
          const ver = forceReload ? `bust=${Date.now()}` : `v=${meta.sha256 || meta.byteLength}`;
          const resp = await fetch(`./assets/models/${meta.bin}?${ver}`, fetchOpts);
          if (!resp.ok) throw new Error(`Failed to load ${meta.bin} (${resp.status})`);
          const buf = await resp.arrayBuffer();
          if (meta.byteLength && buf.byteLength !== meta.byteLength) {
            mismatch = true;
          }
          binaries[roleKey] = buf;
        })
      );
      return { manifest, binaries, posesData, mismatch };
    };

    let { manifest, binaries, posesData, mismatch } = await fetchManifestAndBins(false);
    if (mismatch) {
      ({ manifest, binaries, posesData, mismatch } = await fetchManifestAndBins(true));
      if (mismatch) {
        throw new Error("Avatar binary byteLength mismatch persisted after cache reload");
      }
    }
    return { khadi, shadowTex, rippleTex, manifest, binaries, posesData };
  })().catch((err) => {
    _sharedAssetsPromise = null;
    throw err;
  });
  return _sharedAssetsPromise;
}

function buildSkinnedCharacter(roleKey, meta, arrayBuf, khadi) {
  const profile = ROLE_PROFILES[roleKey];
  const geo = new THREE.BufferGeometry();
  const bufs = meta.buffers;

  const posArr = new Float32Array(arrayBuf, bufs.position.byteOffset, bufs.position.byteLength / 4);
  const nrmArr = new Float32Array(arrayBuf, bufs.normal.byteOffset, bufs.normal.byteLength / 4);
  const uvArr = new Float32Array(arrayBuf, bufs.uv.byteOffset, bufs.uv.byteLength / 4);
  const colArr = new Float32Array(arrayBuf, bufs.color.byteOffset, bufs.color.byteLength / 4);
  const swArr = new Float32Array(arrayBuf, bufs.skinWeight.byteOffset, bufs.skinWeight.byteLength / 4);
  const siArr = new Uint16Array(arrayBuf, bufs.skinIndex.byteOffset, bufs.skinIndex.byteLength / 2);
  const idxArr =
    meta.indexType === "uint32"
      ? new Uint32Array(arrayBuf, bufs.index.byteOffset, bufs.index.byteLength / 4)
      : new Uint16Array(arrayBuf, bufs.index.byteOffset, bufs.index.byteLength / 2);

  geo.setAttribute("position", new THREE.BufferAttribute(posArr, 3));
  geo.setAttribute("normal", new THREE.BufferAttribute(nrmArr, 3));
  geo.setAttribute("uv", new THREE.BufferAttribute(uvArr, 2));
  geo.setAttribute("color", new THREE.BufferAttribute(colArr, 3));
  geo.setAttribute("skinWeight", new THREE.BufferAttribute(swArr, 4));
  geo.setAttribute("skinIndex", new THREE.BufferAttribute(siArr, 4));
  geo.setIndex(new THREE.BufferAttribute(idxArr, 1));

  geo.clearGroups();
  for (const g of meta.groups) {
    geo.addGroup(g.start, g.count, g.materialIndex);
  }

  const skinMat = new THREE.MeshStandardMaterial({
    color: "#ffffff",
    vertexColors: true,
    roughness: 0.68,
    metalness: 0.0,
  });
  applySoftRimShader(skinMat, 0.14);

  const makeClothMat = (hex, roughness = 0.89, rim = 0.25) => {
    const m = new THREE.MeshStandardMaterial({
      color: hex,
      map: khadi.map,
      normalMap: khadi.normalMap,
      normalScale: new THREE.Vector2(0.28, 0.28),
      vertexColors: true,
      roughness,
      metalness: 0.0,
      side: THREE.DoubleSide,
    });
    applySoftRimShader(m, rim);
    return m;
  };

  const eyeMat = new THREE.MeshStandardMaterial({
    color: "#ffffff",
    vertexColors: true,
    roughness: 0.24,
    metalness: 0.02,
  });

  const materials = [
    skinMat,
    makeClothMat(profile.outerColor, 0.89, 0.26),
    makeClothMat(profile.shawlColor, 0.87, 0.28),
    makeClothMat(profile.innerColor, 0.91, 0.20),
    eyeMat,
  ];

  const bones = [];
  const boneMap = {};
  const restPos = {};
  for (const bMeta of meta.bones) {
    const bone = new THREE.Bone();
    bone.name = bMeta.name;
    bone.position.set(bMeta.pos[0], bMeta.pos[1], bMeta.pos[2]);
    bones.push(bone);
    boneMap[bMeta.name] = bone;
    restPos[bMeta.name] = new THREE.Vector3(bMeta.pos[0], bMeta.pos[1], bMeta.pos[2]);
  }
  meta.bones.forEach((bMeta, i) => {
    if (bMeta.parent >= 0) {
      bones[bMeta.parent].add(bones[i]);
    }
  });

  const mesh = new THREE.SkinnedMesh(geo, materials);
  mesh.name = `skinned_${roleKey}`;
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  mesh.frustumCulled = false;

  const skeleton = new THREE.Skeleton(bones);
  mesh.add(bones[0]);
  mesh.bind(skeleton);

  const pelvisMeta = meta.bones.find((b) => b.name === "pelvis");
  const thighMeta = meta.bones.find((b) => b.name === "thigh_L");
  const shinMeta = meta.bones.find((b) => b.name === "shin_L");
  const footMeta = meta.bones.find((b) => b.name === "foot_L");

  const pelvisRestY = pelvisMeta.worldPos[1];
  const pelvisRestX = pelvisMeta.worldPos[0];
  const thighLen = thighMeta.worldPos[1] - shinMeta.worldPos[1];
  const shinLen = shinMeta.worldPos[1] - footMeta.worldPos[1];
  const ankleHeight = footMeta.worldPos[1];
  const hipOffsetFromPelvis = pelvisRestY - thighMeta.worldPos[1];
  const chairPelvisY = ankleHeight + shinLen + thighLen * Math.cos(1.48) + hipOffsetFromPelvis;

  return {
    mesh,
    bones,
    boneMap,
    restPos,
    profile,
    pelvisRestX,
    pelvisRestY,
    thighLen,
    shinLen,
    ankleHeight,
    hipOffsetFromPelvis,
    chairPelvisY,
    hScale: pelvisRestY / 0.9186,
  };
}

function buildAlmsBowl() {
  // Fired iron-clay alms bowl (patta) — profile bottom-to-top for outward normals
  const pattaGroup = new THREE.Group();
  pattaGroup.name = "prop_alms_bowl";
  pattaGroup.visible = false;
  const bowlPts = [
    new THREE.Vector2(0.0, 0.0),
    new THREE.Vector2(0.048, 0.004),
    new THREE.Vector2(0.088, 0.025),
    new THREE.Vector2(0.114, 0.068),
    new THREE.Vector2(0.118, 0.112),
    new THREE.Vector2(0.104, 0.155),
  ];
  const bowlGeo = new THREE.LatheGeometry(bowlPts, 28);
  const bowlMat = new THREE.MeshStandardMaterial({
    color: "#3d3530",
    roughness: 0.34,
    metalness: 0.26,
    side: THREE.DoubleSide,
  });
  const bowlMesh = new THREE.Mesh(bowlGeo, bowlMat);
  bowlMesh.castShadow = true;
  bowlMesh.receiveShadow = true;
  const bowlRim = new THREE.Mesh(
    new THREE.TorusGeometry(0.104, 0.0045, 8, 28),
    new THREE.MeshStandardMaterial({
      color: "#574940",
      roughness: 0.32,
      metalness: 0.30,
    })
  );
  bowlRim.rotation.x = -Math.PI / 2;
  bowlRim.position.y = 0.154;
  const ringMat = new THREE.MeshStandardMaterial({
    color: "#8f4e1d",
    roughness: 0.85,
    metalness: 0.0,
  });
  const standRing = new THREE.Mesh(new THREE.TorusGeometry(0.068, 0.009, 8, 24), ringMat);
  standRing.rotation.x = -Math.PI / 2;
  standRing.position.y = -0.004;
  pattaGroup.add(bowlMesh, bowlRim, standRing);
  return pattaGroup;
}

/**
 * Creates a monastic avatar backed by sculpted Blender 5.2 THREE.SkinnedMesh
 * models with 25-bone animation, 3 locomotion gaits, 9 monastic postures,
 * exact FK foot grounding, alms bowl prop, and wading ripples.
 *
 * @param {object} [options]
 * @param {"bhikkhu"|"bhikkhuni"} [options.role="bhikkhu"]
 * @param {string} [options.posture="stand"]
 */
export function createMonasticAvatar({ role = "bhikkhu", posture = "stand" } = {}) {
  let activeRole = ROLE_PROFILES[role] ? role : "bhikkhu";
  let activePosture = POSTURE_IDS.has(posture) ? posture : "stand";
  let loaded = false;
  let externalPoses = null;
  let livePoseOverride = null;
  const rigs = {};

  const group = new THREE.Group();
  group.name = "monastic_avatar";

  const shadowMat = new THREE.MeshBasicMaterial({
    transparent: true,
    opacity: 0.90,
    depthWrite: false,
  });
  const shadowMesh = new THREE.Mesh(new THREE.PlaneGeometry(1.42, 1.42), shadowMat);
  shadowMesh.rotation.x = -Math.PI / 2;
  shadowMesh.position.y = 0.032;
  group.add(shadowMesh);

  const rippleMat = new THREE.MeshBasicMaterial({
    transparent: true,
    opacity: 0,
    depthWrite: false,
  });
  const wadeRing = new THREE.Mesh(new THREE.PlaneGeometry(1.68, 1.68), rippleMat);
  wadeRing.rotation.x = -Math.PI / 2;
  wadeRing.position.y = 0.04;
  wadeRing.visible = false;
  group.add(wadeRing);

  const pattaGroup = buildAlmsBowl();
  group.add(pattaGroup);

  // Reusable math objects (zero per-frame GC allocations)
  const _targetEuler = new THREE.Euler(0, 0, 0, "XYZ");
  const _targetQ = new THREE.Quaternion();
  const _targetPelvisPos = new THREE.Vector3();
  const _poseRots = {};

  // Animation & inertia state
  let gaitPhase = 0;
  let moveBlend = 0;
  let hurryBlend = 0;
  let runBlend = 0;
  let clothDragZ = 0;
  let clothTurnX = 0;
  let smoothTurnRate = 0;
  let wadeFade = 0;
  let lastState = { dt: 0.016, elapsed: 0, slopePitch: 0, slopeRoll: 0, waterDepth: 0 };

  function syncRoleVisibility() {
    for (const [k, rig] of Object.entries(rigs)) {
      rig.mesh.visible = k === activeRole;
    }
  }

  function clearPoseRots(rig) {
    for (const bone of rig.bones) {
      if (!_poseRots[bone.name]) _poseRots[bone.name] = [0, 0, 0];
      else {
        _poseRots[bone.name][0] = 0;
        _poseRots[bone.name][1] = 0;
        _poseRots[bone.name][2] = 0;
      }
    }
  }

  function setRot(name, rx, ry, rz) {
    const r = _poseRots[name];
    if (r) {
      r[0] = rx;
      r[1] = ry;
      r[2] = rz;
    }
  }

  function applyJsonPose(rig, pData, hs) {
    if (!pData) return;
    if (pData.pelvis) {
      const pv = pData.pelvis;
      const px = pv.x !== undefined ? pv.x : 0;
      const py = pv.useChairY
        ? rig.chairPelvisY + (pv.y || 0)
        : pv.yScaleHs !== undefined
          ? pv.yScaleHs * hs + (pv.y || 0)
          : pv.y !== undefined
            ? pv.y
            : rig.pelvisRestY;
      const pz = pv.zScaleHs !== undefined ? pv.zScaleHs * hs + (pv.z || 0) : (pv.z !== undefined ? pv.z : rig.restPos.pelvis.z);
      _targetPelvisPos.set(px, py, pz);
    }
    if (pData.bones) {
      for (const [bName, rot] of Object.entries(pData.bones)) {
        setRot(bName, rot[0] || 0, rot[1] || 0, rot[2] || 0);
      }
    }
    if (pData.bowl && pData.bowl.visible) {
      const yOff = activeRole === "bhikkhuni" && pData.bowl.yOffNun !== undefined ? pData.bowl.yOffNun : pData.bowl.yOff;
      pattaGroup.visible = true;
      pattaGroup.position.set(
        pData.bowl.xOff || 0,
        _targetPelvisPos.y + yOff * hs,
        pData.bowl.zOff * hs
      );
      pattaGroup.rotation.set(0, 0, 0);
    }
  }

  function applyPose(state = lastState, snap = false) {
    lastState = state;
    const { dt = 0.016, elapsed = 0, slopePitch = 0, slopeRoll = 0, waterDepth = 0 } = state;
    const rig = rigs[activeRole];
    if (!rig) return;

    const hs = rig.hScale;
    const isMovingMode = activePosture === "stand" || activePosture === "alms";
    const m = isMovingMode ? moveBlend : 0;
    const h = isMovingMode ? hurryBlend : 0;
    const r = isMovingMode ? runBlend : 0;

    // Serene breath rhythm (slower 0.17 Hz during formal meditation / lying rest)
    const slowBreath = activePosture === "sit_meditate" || activePosture === "lie_back" || activePosture === "lie_side";
    const breath = Math.sin(elapsed * (slowBreath ? 1.07 : 1.38)) * 0.5 + 0.5;
    const breathAmp = lerp(1.0, 0.45, m);

    clearPoseRots(rig);
    _targetPelvisPos.set(rig.pelvisRestX, rig.pelvisRestY, rig.restPos.pelvis.z);
    pattaGroup.visible = false;

    let shadowScaleX = 0.94;
    let shadowScaleY = 1.06;
    let shadowOffZ = 0;

    if (livePoseOverride) {
      applyJsonPose(rig, livePoseOverride, hs);
    } else if (isMovingMode) {
      const lPhase = gaitPhase;
      const rPhase = gaitPhase + Math.PI;
      const lWave = Math.sin(lPhase);
      const rWave = Math.sin(rPhase);
      const lCos = Math.cos(lPhase);
      const rCos = Math.cos(rPhase);

      const hipAmp = lerp(lerp(0.36, 0.56, h), 0.80, r) * m;
      const lHipX = -lWave * hipAmp;
      const rHipX = -rWave * hipAmp;

      const kneeAmp = lerp(lerp(0.64, 0.92, h), 1.36, r) * m;
      const lKneeX =
        Math.pow(Math.max(0, lCos), 1.15) * kneeAmp +
        Math.pow(Math.max(0, -lCos), 2.0) * 0.14 * m +
        Math.max(0, lWave) * 0.06 * m;
      const rKneeX =
        Math.pow(Math.max(0, rCos), 1.15) * kneeAmp +
        Math.pow(Math.max(0, -rCos), 2.0) * 0.14 * m +
        Math.max(0, rWave) * 0.06 * m;

      const ankleAmp = lerp(lerp(0.18, 0.28, h), 0.42, r) * m;
      const lAnkleX = (Math.max(0, -lWave) * 0.72 - Math.max(0, lWave) * 0.55) * ankleAmp;
      const rAnkleX = (Math.max(0, -rWave) * 0.72 - Math.max(0, rWave) * 0.55) * ankleAmp;
      const lToeX = -Math.max(0, lWave) * lerp(lerp(0.28, 0.45, h), 0.62, r) * m;
      const rToeX = -Math.max(0, rWave) * lerp(lerp(0.28, 0.45, h), 0.62, r) * m;

      // Exact FK foot grounding + 2-beat airborne flight lift when running
      const ankleY = (hipX, kneeX) =>
        -rig.thighLen * Math.cos(hipX) - rig.shinLen * Math.cos(hipX + kneeX);
      const lowestAnkle = Math.min(ankleY(lHipX, lKneeX), ankleY(rHipX, rKneeX));
      const flightLift = Math.max(0, Math.sin(gaitPhase * 2 - 0.35)) * 0.072 * r * m;
      const pelvisY = Math.max(0.74, -lowestAnkle + rig.ankleHeight + rig.hipOffsetFromPelvis) + flightLift;

      const pelvRoll =
        clamp(-smoothTurnRate * m * 0.024, -0.055, 0.055) +
        Math.sin(gaitPhase) * lerp(lerp(0.020, 0.032, h), 0.044, r) * m;
      const pelvYaw = Math.sin(gaitPhase) * lerp(lerp(0.048, 0.082, h), 0.115, r) * m;
      _targetPelvisPos.set(
        rig.pelvisRestX + Math.sin(gaitPhase) * lerp(lerp(0.011, 0.016, h), 0.022, r) * m,
        pelvisY,
        rig.restPos.pelvis.z
      );
      setRot("pelvis", 0, pelvYaw, pelvRoll);

      const lean =
        lerp(lerp(0.024, 0.11, h), 0.25, r) * m +
        clamp(slopePitch * 0.28, -0.09, 0.11);
      const counterYaw = -Math.sin(gaitPhase) * lerp(lerp(0.058, 0.098, h), 0.16, r) * m;
      setRot("spine", lean * 0.45, counterYaw * 0.45, -pelvRoll * 0.4);
      setRot("chest", lean * 0.55 + breath * 0.016 * breathAmp, counterYaw * 0.55, 0);
      setRot("clavicle_L", 0, 0, breath * 0.016 * breathAmp);
      setRot("clavicle_R", 0, 0, -breath * 0.016 * breathAmp);
      setRot("neck", lerp(lerp(0.040, 0.015, h), -0.06, r) - lean * 0.25, -counterYaw * 0.35, 0);
      setRot(
        "head",
        lerp(lerp(0.045, 0.012, h), -0.08, r) - lean * 0.20 + breath * 0.012 * breathAmp,
        Math.sin(elapsed * 0.44) * 0.038 * (1 - m * 0.72),
        -pelvRoll * 0.3
      );

      // Arms: alms-bowl cradle during stand/walk, else arms parallel beside body with palms angled slightly rear
      const extStand = externalPoses?.stand?.bones || {};
      const extAlms = externalPoses?.alms || null;
      if (activePosture === "alms" && r < 0.15) {
        const bowlSway = Math.sin(gaitPhase) * 0.018 * m;
        const cL = extAlms?.bones?.clavicle_L || [-0.002, -0.005, -0.017];
        const uL = extAlms?.bones?.upper_arm_L || [-0.058, -0.633, 0.089];
        const fL = extAlms?.bones?.forearm_L || [-1.600, 1.600, 0.427];
        const hL = extAlms?.bones?.hand_L || [-0.183, -0.345, 0.065];
        setRot("clavicle_L", cL[0], cL[1], cL[2]);
        setRot("upper_arm_L", uL[0] + bowlSway, uL[1], uL[2]);
        setRot("forearm_L", fL[0], fL[1], fL[2]);
        setRot("hand_L", hL[0], hL[1], hL[2]);

        const cR = extAlms?.bones?.clavicle_R || mirrorXYZ(cL);
        const uR = extAlms?.bones?.upper_arm_R || mirrorXYZ(uL);
        const fR = extAlms?.bones?.forearm_R || mirrorXYZ(fL);
        const hR = extAlms?.bones?.hand_R || mirrorXYZ(hL);
        setRot("clavicle_R", cR[0], cR[1], cR[2]);
        setRot("upper_arm_R", uR[0] - bowlSway, uR[1], uR[2]);
        setRot("forearm_R", fR[0], fR[1], fR[2]);
        setRot("hand_R", hR[0], hR[1], hR[2]);

        // Bowl seated from poses.json (zero clip on both Monk & Nun)
        const bDef = extAlms?.bowl || { yOff: 0.114, yOffNun: 0.132, zOff: 0.405 };
        const bowlYOff = activeRole === "bhikkhuni" && bDef.yOffNun !== undefined ? bDef.yOffNun : bDef.yOff;
        const bowlZOff = bDef.zOff;
        pattaGroup.visible = true;
        pattaGroup.position.set(
          bDef.xOff || 0,
          pelvisY + bowlYOff * hs + Math.sin(gaitPhase * 2) * 0.008 * m + breath * 0.004,
          bowlZOff * hs
        );
        pattaGroup.rotation.set(lean * 0.35, 0, -pelvRoll * 0.3);
      } else {
        const armAmpR = lerp(lerp(0.24, 0.42, h), 0.68, r) * m;
        const armAmpL = lerp(lerp(0.16, 0.30, h), 0.64, r) * m;
        const runElbow = -1.38 * r * m;

        const suL = extStand.upper_arm_L || [0.14, -0.04, -0.03];
        const sfL = extStand.forearm_L || [-0.32, 0.0, 0.0];
        const shL = extStand.hand_L || [0.24, -0.35, -0.04];
        const suR = extStand.upper_arm_R || mirrorXYZ(suL);
        const sfR = extStand.forearm_R || mirrorXYZ(sfL);
        const shR = extStand.hand_R || mirrorXYZ(shL);

        setRot("upper_arm_L", suL[0] + Math.sin(gaitPhase) * armAmpL, suL[1], suL[2] + breath * 0.010 * breathAmp);
        setRot(
          "forearm_L",
          lerp(sfL[0] - Math.max(0, -Math.sin(gaitPhase)) * 0.22 * m - h * 0.14 * m, runElbow, r),
          sfL[1],
          sfL[2]
        );
        setRot("hand_L", shL[0], shL[1], shL[2]);

        setRot("upper_arm_R", suR[0] - Math.sin(gaitPhase) * armAmpR, suR[1], suR[2] - breath * 0.010 * breathAmp);
        setRot(
          "forearm_R",
          lerp(sfR[0] - Math.max(0, Math.sin(gaitPhase)) * 0.24 * m - h * 0.18 * m, runElbow, r),
          sfR[1],
          sfR[2]
        );
        setRot("hand_R", shR[0], shR[1], shR[2]);
      }

      setRot("thigh_L", lHipX, 0, 0);
      setRot("shin_L", lKneeX, 0, 0);
      setRot("foot_L", lAnkleX, 0, 0);
      setRot("toe_L", lToeX, 0, 0);

      setRot("thigh_R", rHipX, 0, 0);
      setRot("shin_R", rKneeX, 0, 0);
      setRot("foot_R", rAnkleX, 0, 0);
      setRot("toe_R", rToeX, 0, 0);

      const clothBoost = 1 + r * 0.65;
      setRot("wrist_drape_L", 0.06 + clothDragZ * 0.30 * clothBoost + Math.sin(elapsed * 1.6) * 0.025, 0, -clothTurnX * 0.16);
      setRot("shawl_tail_L", 0.02 + clothDragZ * 0.20 * clothBoost + Math.sin(elapsed * 1.45) * 0.022, 0, -clothTurnX * 0.14);
      setRot("skirt_front_L", -Math.max(0, lWave) * lerp(0.16, 0.28, r) * m - clothDragZ * 0.06, 0, clothTurnX * 0.06);
      setRot("skirt_front_R", -Math.max(0, rWave) * lerp(0.16, 0.28, r) * m - clothDragZ * 0.06, 0, clothTurnX * 0.06);

      const shadowScale = 1.0 + Math.abs(lWave) * lerp(0.12, 0.24, r) * m;
      shadowScaleX = shadowScale * 0.94;
      shadowScaleY = shadowScale * 1.06;
    } else if (activePosture === "anjali") {
      // Standing palms-joined bow (vandana)
      setRot("spine", 0.08, 0, 0);
      setRot("chest", 0.11 + breath * 0.012, 0, 0);
      setRot("neck", 0.14, 0, 0);
      setRot("head", 0.14 + breath * 0.008, 0, 0);

      const cL = [-0.02, -0.10, 0];
      const uL = [-0.124, -0.648, 0.004];
      const fL = [-1.80, -0.016, -0.175];
      const hL = [0.05, 0.18, -0.22];
      setRot("clavicle_L", cL[0], cL[1], cL[2]);
      setRot("upper_arm_L", uL[0], uL[1], uL[2]);
      setRot("forearm_L", fL[0], fL[1], fL[2]);
      setRot("hand_L", hL[0], hL[1], hL[2]);

      const cR = mirrorXYZ(cL);
      const uR = mirrorXYZ(uL);
      const fR = mirrorXYZ(fL);
      const hR = mirrorXYZ(hL);
      setRot("clavicle_R", cR[0], cR[1], cR[2]);
      setRot("upper_arm_R", uR[0], uR[1], uR[2]);
      setRot("forearm_R", fR[0], fR[1], fR[2]);
      setRot("hand_R", hR[0], hR[1], hR[2]);
    } else if (activePosture === "sit_chair") {
      // Body-only upright chair sit posture with bare soles flat at y = 0.000 & palms flat down on knees
      _targetPelvisPos.set(0, rig.chairPelvisY, -0.07);
      setRot("spine", 0.02, 0, 0);
      setRot("chest", 0.02 + breath * 0.014, 0, 0);
      setRot("neck", 0.03, 0, 0);
      setRot("head", 0.03 + breath * 0.008, Math.sin(elapsed * 0.4) * 0.04, 0);

      setRot("thigh_L", -1.48, 0, -0.04);
      setRot("shin_L", 1.48, 0, 0);
      setRot("foot_L", 0, 0, 0);
      setRot("thigh_R", -1.48, 0, 0.04);
      setRot("shin_R", 1.48, 0, 0);
      setRot("foot_R", 0, 0, 0);

      const cL = [-0.002, -0.003, -0.027];
      const uL = [-0.072, -0.405, -0.170];
      const fL = [-0.869, -0.248, 0.392];
      const hL = [-0.166, -0.660, 0.272];
      setRot("clavicle_L", cL[0], cL[1], cL[2]);
      setRot("upper_arm_L", uL[0], uL[1], uL[2]);
      setRot("forearm_L", fL[0], fL[1], fL[2]);
      setRot("hand_L", hL[0], hL[1], hL[2]);
      const cR = mirrorXYZ(cL);
      const uR = mirrorXYZ(uL);
      const fR = mirrorXYZ(fL);
      const hR = mirrorXYZ(hL);
      setRot("clavicle_R", cR[0], cR[1], cR[2]);
      setRot("upper_arm_R", uR[0], uR[1], uR[2]);
      setRot("forearm_R", fR[0], fR[1], fR[2]);
      setRot("hand_R", hR[0], hR[1], hR[2]);

      shadowScaleX = 1.02;
      shadowScaleY = 1.18;
      shadowOffZ = 0.08;
    } else if (activePosture === "sit_meditate") {
      // Body-only cross-legged meditation (pallaṅka) — hands cupped palm-up stacked one on the other in lap
      _targetPelvisPos.set(0, 0.205 * hs, -0.04);
      setRot("spine", 0.015, 0, 0);
      setRot("chest", 0.02 + breath * 0.022, 0, 0);
      setRot("neck", 0.05, 0, 0);
      setRot("head", 0.06 + breath * 0.008, 0, 0);

      setRot("thigh_L", -1.714, 0.560, 0.907);
      setRot("shin_L", 2.539, -0.089, -0.398);
      setRot("foot_L", 0.20, 0, 0.25);

      setRot("thigh_R", -1.684, -0.560, -0.907);
      setRot("shin_R", 2.509, 0.089, 0.398);
      setRot("foot_R", 0.20, 0, -0.25);

      setRot("clavicle_L", 0.043, -0.061, 0.010 + breath * 0.01);
      setRot("upper_arm_L", 0.355, -0.510, 0.085);
      setRot("forearm_L", -1.292, 0.231, -0.280);
      setRot("hand_L", 0.236, 0.839, -0.622);

      // Right hand resting cleanly palm-up directly on top of the left palm in lap
      setRot("clavicle_R", 0.043, 0.061, -0.010 - breath * 0.01);
      setRot("upper_arm_R", 0.330, 0.510, -0.085);
      setRot("forearm_R", -1.322, -0.231, 0.280);
      setRot("hand_R", 0.236, -0.839, 0.622);

      shadowScaleX = 1.12;
      shadowScaleY = 1.04;
      shadowOffZ = 0.08;
    } else if (activePosture === "sit_rest") {
      // Body-only relaxed cross-legged rest (sukha-nisinna) — hands resting palm-down on knees
      _targetPelvisPos.set(0, 0.205 * hs, -0.05);
      setRot("spine", 0.07, 0.03, 0.02);
      setRot("chest", 0.08 + breath * 0.016, 0.02, 0.02);
      setRot("neck", 0.04, -0.02, 0);
      setRot("head", 0.03 + breath * 0.008, Math.sin(elapsed * 0.38) * 0.09, 0);

      setRot("thigh_L", -1.66, 0.50, 0.82);
      setRot("shin_L", 2.42, -0.07, -0.36);
      setRot("foot_L", 0.18, 0, 0.22);

      setRot("thigh_R", -1.60, -0.45, -0.74);
      setRot("shin_R", 2.36, 0.07, 0.32);
      setRot("foot_R", 0.18, 0, -0.22);

      const cL = [0.025, -0.023, 0.029];
      const uL = [0.206, -0.193, 0.242];
      const fL = [-1.037, -0.252, 0.118];
      const hL = [0.263, -0.588, 0.898];
      setRot("clavicle_L", cL[0], cL[1], cL[2]);
      setRot("upper_arm_L", uL[0], uL[1], uL[2]);
      setRot("forearm_L", fL[0], fL[1], fL[2]);
      setRot("hand_L", hL[0], hL[1], hL[2]);
      const cR = mirrorXYZ(cL);
      const uR = mirrorXYZ(uL);
      const fR = mirrorXYZ(fL);
      const hR = mirrorXYZ(hL);
      setRot("clavicle_R", cR[0], cR[1], cR[2]);
      setRot("upper_arm_R", uR[0], uR[1], uR[2]);
      setRot("forearm_R", fR[0], fR[1], fR[2]);
      setRot("hand_R", hR[0], hR[1], hR[2]);

      shadowScaleX = 1.12;
      shadowScaleY = 1.04;
      shadowOffZ = 0.08;
    } else if (activePosture === "kneel_bow") {
      // Body-only five-point prostration (pañcapatiṭṭhita-vandana)
      _targetPelvisPos.set(0, 0.205 * hs, -0.14 * hs);
      setRot("pelvis", 0.68, 0, 0);
      setRot("spine", 0.46, 0, 0);
      setRot("chest", 0.50 + breath * 0.012, 0, 0);
      setRot("neck", -0.12, 0, 0);
      setRot("head", -0.08, 0, 0);

      setRot("thigh_L", -1.88, 0, 0.05);
      setRot("shin_L", 2.77, 0, 0);
      setRot("foot_L", 1.20, 0, 0);
      setRot("thigh_R", -1.88, 0, -0.05);
      setRot("shin_R", 2.77, 0, 0);
      setRot("foot_R", 1.20, 0, 0);

      const uL = [-1.38, -0.06, -0.05];
      const fL = [-1.03, 0.36, -0.64];
      const hL = [0.35, 1.15, 0.0];
      setRot("clavicle_L", uL[0] * 0.12, uL[1] * 0.12, uL[2] * 0.12);
      setRot("upper_arm_L", uL[0], uL[1], uL[2]);
      setRot("forearm_L", fL[0], fL[1], fL[2]);
      setRot("hand_L", hL[0], hL[1], hL[2]);
      const uR = mirrorXYZ(uL);
      const fR = mirrorXYZ(fL);
      const hR = mirrorXYZ(hL);
      setRot("clavicle_R", uR[0] * 0.12, uR[1] * 0.12, uR[2] * 0.12);
      setRot("upper_arm_R", uR[0], uR[1], uR[2]);
      setRot("forearm_R", fR[0], fR[1], fR[2]);
      setRot("hand_R", hR[0], hR[1], hR[2]);

      shadowScaleX = 0.96;
      shadowScaleY = 1.48;
      shadowOffZ = 0.16;
    } else if (activePosture === "lie_back") {
      // Body-only supine rest (uttāna-seyya) — palms face down, firmly sunk into ground (zero float)
      _targetPelvisPos.set(0, 0.042 * hs, 0.04 * hs);
      setRot("pelvis", -Math.PI / 2 + clamp(slopePitch, -0.35, 0.35), 0, -clamp(slopeRoll, -0.35, 0.35));
      setRot("chest", breath * 0.022, 0, 0);
      setRot("neck", 0.12, 0, 0);
      setRot("head", 0.08, 0, 0);

      setRot("thigh_L", 0.03, 0, -0.06);
      setRot("shin_L", 0.04, 0, 0);
      setRot("foot_L", 0.28, -0.20, 0);
      setRot("thigh_R", 0.03, 0, 0.06);
      setRot("shin_R", 0.04, 0, 0);
      setRot("foot_R", 0.28, 0.20, 0);

      setRot("upper_arm_L", 0.08, 0, 0.08);
      setRot("forearm_L", -0.08, 0, 0);
      setRot("hand_L", 0.0, -1.52, 0.0);
      setRot("upper_arm_R", 0.08, 0, -0.08);
      setRot("forearm_R", -0.08, 0, 0);
      setRot("hand_R", 0.0, 1.52, 0.0);

      shadowScaleX = 1.05;
      shadowScaleY = 1.95;
      shadowOffZ = 0.06;
    } else if (activePosture === "lie_side") {
      // Body-only Lion's Posture (sīhaseyya) on right side — firmly sunk into ground (zero float)
      _targetPelvisPos.set(0, 0.095 * hs, 0.04 * hs);
      setRot("pelvis", 0, -Math.PI / 2, Math.PI / 2);
      setRot("chest", breath * 0.020, 0, 0);
      setRot("neck", 0, 0, 0.08);
      setRot("head", 0, 0, 0.10);

      setRot("thigh_R", -0.38, 0, 0.04);
      setRot("shin_R", 0.52, 0, 0);
      setRot("thigh_L", -0.42, 0, -0.07);
      setRot("shin_L", 0.56, 0, 0);

      setRot("clavicle_R", -0.22, 0.09, -0.03);
      setRot("upper_arm_R", -1.515, 0.598, -0.186);
      setRot("forearm_R", -2.112, 0.020, 0.144);

      setRot("upper_arm_L", -0.08, -0.12, -0.12);
      setRot("forearm_L", -0.22, 0, 0);

      shadowScaleX = 1.05;
      shadowScaleY = 1.95;
      shadowOffZ = 0.06;
    }

    // Apply external poses.json overrides cleanly for static postures (preserves breath & slope)
    if (!livePoseOverride && !isMovingMode && externalPoses && externalPoses[activePosture]) {
      applyJsonPose(rig, externalPoses[activePosture], hs);
    }

    // Smooth quaternion slerp blending across all 25 bones
    const safeDt = clamp(dt, 0.001, 0.05);
    const alpha = snap ? 1.0 : 1 - Math.exp(-(moveBlend > 0.2 ? 22 : 10) * safeDt);
    if (snap) {
      rig.boneMap.pelvis.position.copy(_targetPelvisPos);
    } else {
      rig.boneMap.pelvis.position.lerp(_targetPelvisPos, alpha);
    }
    for (const bone of rig.bones) {
      const e = _poseRots[bone.name];
      _targetEuler.set(e[0], e[1], e[2], "XYZ");
      _targetQ.setFromEuler(_targetEuler);
      if (snap) bone.quaternion.copy(_targetQ);
      else bone.quaternion.slerp(_targetQ, alpha);
    }

    // Contact shadow & wading ripples
    shadowMesh.position.set(0, 0.032, shadowOffZ);
    shadowMesh.rotation.set(-Math.PI / 2 + clamp(slopePitch, -0.4, 0.4), 0, clamp(slopeRoll, -0.4, 0.4));
    shadowMesh.scale.set(shadowScaleX, shadowScaleY, 1.0);
    shadowMat.opacity = lerp(0.90, 0.40, wadeFade);

    if (wadeFade > 0.01 && isMovingMode) {
      wadeRing.visible = true;
      wadeRing.position.y = Math.min(0.88, Math.max(0.04, waterDepth + 0.025));
      const pulse = 0.90 + 0.16 * (Math.sin(elapsed * 2.4 + gaitPhase * 0.5) * 0.5 + 0.5);
      wadeRing.scale.setScalar(pulse * (0.98 + m * 0.20 + r * 0.15));
      rippleMat.opacity = wadeFade * (0.60 + m * 0.24);
    } else {
      wadeRing.visible = false;
      rippleMat.opacity = 0;
    }
  }

  // Kick off async binary model loading immediately (cached across instances)
  loadSharedAvatarAssets()
    .then(({ khadi, shadowTex, rippleTex, manifest, binaries, posesData }) => {
      shadowMat.map = shadowTex;
      shadowMat.needsUpdate = true;
      rippleMat.map = rippleTex;
      rippleMat.needsUpdate = true;
      if (posesData && posesData.poses) {
        externalPoses = posesData.poses;
      }

      for (const roleKey of Object.keys(ROLE_PROFILES)) {
        const meta = manifest.roles[roleKey];
        if (!meta || !binaries[roleKey]) continue;
        const rig = buildSkinnedCharacter(roleKey, meta, binaries[roleKey], khadi);
        rigs[roleKey] = rig;
        group.add(rig.mesh);
      }

      loaded = true;
      syncRoleVisibility();
      applyPose(lastState, true);
    })
    .catch((err) => {
      console.error("Failed to load sculpted monastic avatars:", err);
    });

  function resetMotion() {
    gaitPhase = 0;
    moveBlend = 0;
    hurryBlend = 0;
    runBlend = 0;
    clothDragZ = 0;
    clothTurnX = 0;
    smoothTurnRate = 0;
    applyPose({ dt: 0.016, elapsed: 0, slopePitch: 0, slopeRoll: 0, waterDepth: 0 }, true);
  }

  function setPreviewPose({
    posture: nextPosture,
    gaitPhase: p = 0,
    moveBlend: m = 0,
    hurryBlend: h = 0,
    runBlend: r = 0,
    waterDepth = 0,
    elapsed = 0,
  } = {}) {
    if (nextPosture && POSTURE_IDS.has(nextPosture)) {
      activePosture = nextPosture;
    }
    gaitPhase = p;
    moveBlend = clamp(m, 0, 1);
    hurryBlend = clamp(h, 0, 1);
    runBlend = clamp(r, 0, 1);
    clothDragZ = clamp(moveBlend * lerp(lerp(0.45, 0.72, hurryBlend), 1.0, runBlend), 0, 1);
    clothTurnX = 0;
    smoothTurnRate = 0;
    wadeFade = waterDepth > 0.025 ? 1 : 0;
    applyPose({ dt: 0.016, elapsed, slopePitch: 0, slopeRoll: 0, waterDepth }, true);
  }

  function update({
    dt = 0.016,
    elapsed = 0,
    distanceDelta = 0,
    speed = 0,
    hurry = false,
    turnRate = 0,
    slopePitch = 0,
    slopeRoll = 0,
    waterDepth = 0,
  } = {}) {
    const safeDt = clamp(dt, 0.001, 0.05);
    const targetMove = clamp(speed / 0.85, 0, 1);
    const targetHurry = hurry && speed > 4.4 ? clamp((speed - 4.4) / 2.2, 0, 1) : 0;
    const targetRun = hurry && speed > 5.8 ? clamp((speed - 5.8) / 3.0, 0, 1) : 0;

    moveBlend = lerp(moveBlend, targetMove, 1 - Math.exp(-(targetMove > moveBlend ? 12 : 10) * safeDt));
    hurryBlend = lerp(hurryBlend, targetHurry, 1 - Math.exp(-8 * safeDt));
    runBlend = lerp(runBlend, targetRun, 1 - Math.exp(-9 * safeDt));

    if (distanceDelta > 0.0001) {
      const strideMeters = lerp(2.80, 4.35, Math.max(hurryBlend * 0.55, runBlend));
      gaitPhase = (gaitPhase + (distanceDelta / strideMeters) * Math.PI * 2) % (Math.PI * 2);
    }

    const dragTarget = clamp(speed / 9.6, 0, 1);
    clothDragZ = lerp(clothDragZ, dragTarget, 1 - Math.exp(-7 * safeDt));
    smoothTurnRate = lerp(smoothTurnRate, turnRate, 1 - Math.exp(-9 * safeDt));
    clothTurnX = lerp(clothTurnX, clamp(smoothTurnRate * dragTarget * 0.45, -1, 1), 1 - Math.exp(-8 * safeDt));

    const wantWade = waterDepth > 0.025 ? 1 : 0;
    wadeFade = lerp(wadeFade, wantWade, 1 - Math.exp(-10 * safeDt));

    applyPose({ dt: safeDt, elapsed, slopePitch, slopeRoll, waterDepth }, false);
  }

  function setRole(nextRole) {
    const normalized = nextRole === "nun" || nextRole === "bhikkhuni" ? "bhikkhuni" : "bhikkhu";
    if (normalized === activeRole) return activeRole;
    activeRole = normalized;
    syncRoleVisibility();
    applyPose(lastState, true);
    return activeRole;
  }

  function toggleRole() {
    return setRole(activeRole === "bhikkhu" ? "bhikkhuni" : "bhikkhu");
  }

  function setPosture(nextPosture) {
    if (!POSTURE_IDS.has(nextPosture)) return activePosture;
    if (nextPosture === activePosture) return activePosture;
    activePosture = nextPosture;
    if (nextPosture !== "stand" && nextPosture !== "alms") {
      moveBlend = 0;
      hurryBlend = 0;
      runBlend = 0;
      clothDragZ = 0;
    }
    applyPose(lastState, false);
    return activePosture;
  }

  function cyclePosture() {
    const idx = POSTURE_LIST.findIndex((p) => p.id === activePosture);
    const next = POSTURE_LIST[(idx + 1) % POSTURE_LIST.length].id;
    return setPosture(next);
  }

  return {
    group,
    isReady: () => loaded,
    getRole: () => activeRole,
    getLabel: () => ROLE_PROFILES[activeRole].label,
    getPosture: () => activePosture,
    getBoneNames: () => (rigs[activeRole] ? rigs[activeRole].bones.map((b) => b.name) : []),
    getScale: () => (rigs[activeRole] ? rigs[activeRole].hScale : 1.0),
    getPoseData: () => externalPoses,
    setAllPoseData: (nextPoses) => {
      externalPoses = nextPoses;
      if (!livePoseOverride) applyPose(lastState, true);
    },
    setLivePoseOverride: (override) => {
      livePoseOverride = override;
      applyPose(lastState, true);
    },
    setRole,
    toggleRole,
    setPosture,
    cyclePosture,
    resetMotion,
    setPreviewPose,
    update,
  };
}
