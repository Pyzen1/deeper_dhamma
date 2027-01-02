/**
 * Binary MakeHuman CC0 SkinnedMesh loader, skeleton builder, and dirty-checked
 * procedural cross-legged seated robe drape.
 */
import * as THREE from "three";
import { clamp, lerp, smoothstep } from "../math_utils.js";
import {
  createFineKhadiTextures,
  createContactShadowTexture,
  createWaterRippleTexture,
  applySoftRimShader,
} from "./avatar_textures.js";

let _sharedAssetsPromise = null;
export function loadSharedAvatarAssets() {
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
        fetch(`./assets/data/poses.json${bust}`, fetchOpts),
      ]);
      if (!manifestResp.ok) throw new Error(`Failed to load avatars.json (${manifestResp.status})`);
      if (!posesResp.ok) throw new Error(`Failed to load poses.json (${posesResp.status})`);
      const manifest = await manifestResp.json();
      const posesData = await posesResp.json();
      if (!posesData || typeof posesData.poses !== "object") {
        throw new Error("Invalid poses.json: missing 'poses' object");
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

export function buildSkinnedCharacter(roleKey, meta, arrayBuf, khadi, profile) {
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

  const sitUniforms = {
    uSitDrape: { value: 0.0 },
    uSitCutY: { value: 0.84 },
  };

  const makeClothMat = (hex, roughness = 0.89, rim = 0.25, clipForSit = false) => {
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
    applySoftRimShader(m, rim, clipForSit ? sitUniforms : null);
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
    makeClothMat(profile.outerColor, 0.89, 0.26, true),
    makeClothMat(profile.shawlColor, 0.87, 0.28, false),
    makeClothMat(profile.innerColor, 0.91, 0.20, true),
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
  sitUniforms.uSitCutY.value = pelvisRestY - 0.085;

  // Procedural cloth sheet draped dynamically over cross-legged thighs, knees & shins
  const drapeNX = 56;
  const drapeNZ = 36;
  const drapeGeo = new THREE.PlaneGeometry(1.0, 1.0, drapeNX, drapeNZ);
  drapeGeo.rotateX(-Math.PI / 2);
  const fullDrapeIndices = Array.from(drapeGeo.index.array);
  const drapeMat = new THREE.MeshStandardMaterial({
    color: profile.outerColor,
    map: khadi.map,
    normalMap: khadi.normalMap,
    normalScale: new THREE.Vector2(0.28, 0.28),
    roughness: 0.89,
    metalness: 0.0,
    side: THREE.DoubleSide,
  });
  applySoftRimShader(drapeMat, 0.26);
  const seatedDrapeMesh = new THREE.Mesh(drapeGeo, drapeMat);
  seatedDrapeMesh.name = `seated_drape_${roleKey}`;
  seatedDrapeMesh.castShadow = true;
  seatedDrapeMesh.receiveShadow = true;
  seatedDrapeMesh.visible = false;

  // Pre-allocated scratch buffers & dirty check state (zero per-frame allocations)
  const _invGroup = new THREE.Matrix4();
  const _dp = new THREE.Vector3();
  const _dtL = new THREE.Vector3();
  const _dsL = new THREE.Vector3();
  const _dfL = new THREE.Vector3();
  const _dtR = new THREE.Vector3();
  const _dsR = new THREE.Vector3();
  const _dfR = new THREE.Vector3();
  const _prevPos = [
    new THREE.Vector3(Infinity, Infinity, Infinity),
    new THREE.Vector3(Infinity, Infinity, Infinity),
    new THREE.Vector3(Infinity, Infinity, Infinity),
    new THREE.Vector3(Infinity, Infinity, Infinity),
    new THREE.Vector3(Infinity, Infinity, Infinity),
    new THREE.Vector3(Infinity, Infinity, Infinity),
    new THREE.Vector3(Infinity, Infinity, Infinity),
  ];
  const keptMask = new Uint8Array(drapeGeo.attributes.position.count);
  const keptIdx = [];
  let drapeDirty = true;

  function capsuleHeightAt(x, z, a, b, rA, rB) {
    const abx = b.x - a.x;
    const abz = b.z - a.z;
    const len2 = abx * abx + abz * abz;
    const t = len2 > 1e-6 ? clamp(((x - a.x) * abx + (z - a.z) * abz) / len2, 0, 1) : 0;
    const cx = a.x + abx * t;
    const cy = a.y + (b.y - a.y) * t;
    const cz = a.z + abz * t;
    const rad = lerp(rA, rB, t);
    const d2 = (x - cx) * (x - cx) + (z - cz) * (z - cz);
    if (d2 >= rad * rad * 2.2) return -1;
    if (d2 < rad * rad) {
      return cy + Math.sqrt(Math.max(0, rad * rad - d2));
    }
    const d = Math.sqrt(d2);
    const f = clamp(1 - (d - rad) / (rad * 0.48), 0, 1);
    return cy * f * f;
  }

  function sMax(a, b, k = 0.032) {
    const h = clamp(0.5 + (0.5 * (b - a)) / k, 0, 1);
    return lerp(a, b, h) + k * h * (1 - h);
  }

  function markDrapeDirty() {
    drapeDirty = true;
  }

  function updateSeatedDrape(parentGroup) {
    parentGroup.updateWorldMatrix(true, false);
    boneMap.pelvis.updateWorldMatrix(true, true);
    _invGroup.copy(parentGroup.matrixWorld).invert();
    const toLocal = (bone, out) => {
      bone.getWorldPosition(out).applyMatrix4(_invGroup);
    };
    toLocal(boneMap.pelvis, _dp);
    toLocal(boneMap.thigh_L, _dtL);
    toLocal(boneMap.shin_L, _dsL);
    toLocal(boneMap.foot_L, _dfL);
    toLocal(boneMap.thigh_R, _dtR);
    toLocal(boneMap.shin_R, _dsR);
    toLocal(boneMap.foot_R, _dfR);

    const cur = [_dp, _dtL, _dsL, _dfL, _dtR, _dsR, _dfR];
    if (!drapeDirty) {
      let moved = false;
      for (let i = 0; i < cur.length; i++) {
        if (cur[i].distanceToSquared(_prevPos[i]) > 1e-8) {
          moved = true;
          break;
        }
      }
      if (!moved) return;
    }
    for (let i = 0; i < cur.length; i++) {
      _prevPos[i].copy(cur[i]);
    }
    drapeDirty = false;

    const hs = pelvisRestY / 0.9186;
    const halfW = Math.max(Math.abs(_dsL.x), Math.abs(_dsR.x)) + 0.13 * hs;
    const zMin = _dp.z - 0.175 * hs;
    const zMax = Math.max(_dsL.z, _dsR.z, _dfL.z, _dfR.z) + 0.145 * hs;

    const pos = drapeGeo.attributes.position;
    for (let i = 0; i < pos.count; i++) {
      const ix = i % (drapeNX + 1);
      const iz = Math.floor(i / (drapeNX + 1));
      const u = ix / drapeNX;
      const v = iz / drapeNZ;
      const x = lerp(-halfW, halfW, u);
      const z = lerp(zMin, zMax, v);

      const hThighL = capsuleHeightAt(x, z, _dtL, _dsL, 0.102 * hs, 0.076 * hs);
      const hThighR = capsuleHeightAt(x, z, _dtR, _dsR, 0.102 * hs, 0.076 * hs);
      const hShinL = capsuleHeightAt(x, z, _dsL, _dfL, 0.074 * hs, 0.052 * hs);
      const hShinR = capsuleHeightAt(x, z, _dsR, _dfR, 0.074 * hs, 0.052 * hs);

      let h = sMax(hThighL, hThighR, 0.022 * hs);
      h = sMax(h, hShinL, 0.026 * hs);
      h = sMax(h, hShinR, 0.026 * hs);

      const dxHip = x - _dp.x;
      const dzHip = z - (_dp.z - 0.005 * hs);
      const hipD = Math.hypot(dxHip * 0.88, dzHip * 1.12);
      const hipRad = 0.185 * hs;
      if (hipD < hipRad * 1.25) {
        const hipDome = (_dp.y + 0.042 * hs) * smoothstep(hipRad * 1.25, hipRad * 0.45, hipD);
        h = Math.max(h, hipDome);
      }

      const ang = Math.atan2(x, z - _dp.z);
      const pleat =
        (Math.sin(ang * 9.0 + z * 8.0) * 0.006 + Math.sin(ang * 15.0 - z * 5.0) * 0.003) *
        hs *
        clamp(1 - h / (0.24 * hs), 0.15, 1.0);

      const rawH = h + 0.014 * hs + pleat;
      const inside = h > 0.002;
      keptMask[i] = inside ? 1 : 0;
      const yFinal = inside ? Math.max(0.003, rawH) : 0.003;

      pos.setXYZ(i, x, yFinal, z);
    }

    keptIdx.length = 0;
    for (let t = 0; t < fullDrapeIndices.length; t += 3) {
      const a = fullDrapeIndices[t];
      const b = fullDrapeIndices[t + 1];
      const c = fullDrapeIndices[t + 2];
      if (keptMask[a] || keptMask[b] || keptMask[c]) {
        keptIdx.push(a, b, c);
      }
    }
    drapeGeo.setIndex(keptIdx);
    pos.needsUpdate = true;
    drapeGeo.computeVertexNormals();
  }

  const thighLen = thighMeta.worldPos[1] - shinMeta.worldPos[1];
  const shinLen = shinMeta.worldPos[1] - footMeta.worldPos[1];
  const ankleHeight = footMeta.worldPos[1];
  const hipOffsetFromPelvis = pelvisRestY - thighMeta.worldPos[1];
  const chairPelvisY = ankleHeight + shinLen + thighLen * Math.cos(1.48) + hipOffsetFromPelvis;

  return {
    mesh,
    seatedDrapeMesh,
    sitUniforms,
    updateSeatedDrape,
    markDrapeDirty,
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
