/**
 * Sculpted & Cloth-Simulated THREE.SkinnedMesh Monastic Avatar Rig for The Awakened One: Path of the Buddha.
 *
 * Loads deterministic Blender 5.2.1 LTS binary character exports from:
 *   ./assets/models/avatars.json
 *   ./assets/models/bhikkhu.bin   (1.74m, ekamsa ticivara, 25 bones, baked 64-ray AO)
 *   ./assets/models/bhikkhuni.bin (1.63m, pancacivara full-shoulder shawl, 25 bones)
 *
 * Coordinate & Bone Contract (identity bind quaternions aligned to Three.js axes):
 *   +X = Anatomical LEFT, -X = Anatomical RIGHT, +Y = Up (y = 0.000 under soles), +Z = Forward.
 *   XYZ Euler mirror rule (L -> R): (rx, -ry, -rz).
 */
import * as THREE from "three";
import { clamp, lerp, mirrorXYZ } from "../math_utils.js";
import { buildAlmsBowl } from "./avatar_props.js";
import { loadSharedAvatarAssets, buildSkinnedCharacter } from "./avatar_rig.js";
import {
  POSTURE_LIST,
  POSTURE_IDS,
  ROLE_PROFILES,
  POSTURE_META,
  FALLBACK_POSES,
  applyJsonPose,
  applyStaticBreathOverlay,
} from "./avatar_poses.js";

export { POSTURE_LIST, ROLE_PROFILES };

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
  let bowlFilled = false;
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
  const _groundEuler = new THREE.Euler(0, 0, 0, "XYZ");
  const _groundQ = new THREE.Quaternion();
  const _targetPelvisPos = new THREE.Vector3();
  const _poseRots = {};

  let gaitPhase = 0;
  let moveBlend = 0;
  let hurryBlend = 0;
  let runBlend = 0;
  let clothDragZ = 0;
  let clothTurnX = 0;
  let smoothTurnRate = 0;
  let wadeFade = 0;
  let lastState = {
    dt: 0.016,
    elapsed: 0,
    slopePitch: 0,
    slopeRoll: 0,
    liePitch: 0,
    lieRoll: 0,
    lieGroundOffset: 0,
    lieCurveDelta: 0,
    waterDepth: 0,
  };

  function syncRoleVisibility() {
    const isCrossSit = Boolean(POSTURE_META[activePosture]?.isCrossSit);
    for (const [k, rig] of Object.entries(rigs)) {
      const show = k === activeRole;
      rig.mesh.visible = show;
      rig.seatedDrapeMesh.visible = show && isCrossSit;
      if (show && isCrossSit) rig.markDrapeDirty();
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

  function getPoseDef(pid) {
    return (externalPoses && externalPoses[pid]) || FALLBACK_POSES[pid] || null;
  }

  function applyPose(state = lastState, snap = false) {
    lastState = state;
    const {
      dt = 0.016,
      elapsed = 0,
      slopePitch = 0,
      slopeRoll = 0,
      liePitch = slopePitch,
      lieRoll = slopeRoll,
      lieGroundOffset = 0,
      lieCurveDelta = 0,
      waterDepth = 0,
    } = state;
    const rig = rigs[activeRole];
    if (!rig) return;

    const hs = rig.hScale;
    const meta = POSTURE_META[activePosture] || POSTURE_META.stand;
    const isMovingMode = activePosture === "stand" || activePosture === "alms";
    const m = isMovingMode ? moveBlend : 0;
    const h = isMovingMode ? hurryBlend : 0;
    const r = isMovingMode ? runBlend : 0;

    const breath = Math.sin(elapsed * (meta.slowBreath ? 1.07 : 1.38)) * 0.5 + 0.5;
    const breathAmp = lerp(1.0, 0.45, m);

    clearPoseRots(rig);
    _targetPelvisPos.set(rig.pelvisRestX, rig.pelvisRestY, rig.restPos.pelvis.z);
    pattaGroup.visible = false;

    let shadowScaleX = meta.shadowScaleX;
    let shadowScaleY = meta.shadowScaleY;
    const shadowOffZ = meta.shadowOffZ;
    const shadowY = meta.shadowY;
    const useLieGround = meta.useLieGround;

    if (livePoseOverride) {
      applyJsonPose(rig, livePoseOverride, hs, activeRole, bowlFilled, _targetPelvisPos, _poseRots, pattaGroup);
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

      const extStand = getPoseDef("stand")?.bones || {};
      const extAlms = getPoseDef("alms");
      if (activePosture === "alms" && r < 0.15) {
        const bowlSway = Math.sin(gaitPhase) * 0.018 * m;
        const cL = extAlms.bones.clavicle_L;
        const uL = extAlms.bones.upper_arm_L;
        const fL = extAlms.bones.forearm_L;
        const hL = extAlms.bones.hand_L;
        setRot("clavicle_L", cL[0], cL[1], cL[2]);
        setRot("upper_arm_L", uL[0] + bowlSway, uL[1], uL[2]);
        setRot("forearm_L", fL[0], fL[1], fL[2]);
        setRot("hand_L", hL[0], hL[1], hL[2]);

        const cR = extAlms.bones.clavicle_R || mirrorXYZ(cL);
        const uR = extAlms.bones.upper_arm_R || mirrorXYZ(uL);
        const fR = extAlms.bones.forearm_R || mirrorXYZ(fL);
        const hR = extAlms.bones.hand_R || mirrorXYZ(hL);
        setRot("clavicle_R", cR[0], cR[1], cR[2]);
        setRot("upper_arm_R", uR[0] - bowlSway, uR[1], uR[2]);
        setRot("forearm_R", fR[0], fR[1], fR[2]);
        setRot("hand_R", hR[0], hR[1], hR[2]);

        const bDef = extAlms.bowl || FALLBACK_POSES.alms.bowl;
        const bowlYOff = activeRole === "bhikkhuni" && bDef.yOffNun !== undefined ? bDef.yOffNun : bDef.yOff;
        pattaGroup.visible = true;
        pattaGroup.userData.riceMesh.visible = Boolean(bowlFilled || bDef.filled);
        pattaGroup.position.set(
          bDef.xOff || 0,
          pelvisY + bowlYOff * hs + Math.sin(gaitPhase * 2) * 0.008 * m + breath * 0.004,
          bDef.zOff * hs
        );
        pattaGroup.rotation.set(lean * 0.35, 0, -pelvRoll * 0.3);
      } else {
        const armAmpR = lerp(lerp(0.24, 0.42, h), 0.68, r) * m;
        const armAmpL = lerp(lerp(0.16, 0.30, h), 0.64, r) * m;
        const runElbow = -1.38 * r * m;

        const suL = extStand.upper_arm_L || FALLBACK_POSES.stand.bones.upper_arm_L;
        const sfL = extStand.forearm_L || FALLBACK_POSES.stand.bones.forearm_L;
        const shL = extStand.hand_L || FALLBACK_POSES.stand.bones.hand_L;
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
    } else {
      // Static posture resolved from single-source poses.json (or synced FALLBACK_POSES), then subtle breathing
      applyJsonPose(rig, getPoseDef(activePosture), hs, activeRole, bowlFilled, _targetPelvisPos, _poseRots, pattaGroup);
      applyStaticBreathOverlay(activePosture, breath, elapsed, _poseRots);
    }

    // Terrain-plane & curvature conformance for lying postures (supine + side-lying)
    const clampedLiePitch = clamp(liePitch, -0.48, 0.48);
    const clampedLieRoll = clamp(lieRoll, -0.48, 0.48);
    if (useLieGround && !livePoseOverride) {
      _targetPelvisPos.y += clamp(lieGroundOffset, -0.45, 0.45) - 0.012;
      const curveAngle = clamp(Math.atan2(lieCurveDelta, 0.72) * 1.15, -0.32, 0.32);
      if (activePosture === "lie_back") {
        _poseRots.spine[0] -= curveAngle * 0.58;
        _poseRots.chest[0] -= curveAngle * 0.42;
        _poseRots.thigh_L[0] += curveAngle * 0.85;
        _poseRots.thigh_R[0] += curveAngle * 0.85;
      } else if (activePosture === "lie_side") {
        _poseRots.spine[2] += curveAngle * 0.55;
        _poseRots.chest[2] += curveAngle * 0.40;
        _poseRots.thigh_L[2] -= curveAngle * 0.80;
        _poseRots.thigh_R[2] -= curveAngle * 0.80;
      }
      _groundEuler.set(-clampedLiePitch, 0, -clampedLieRoll, "XYZ");
      _groundQ.setFromEuler(_groundEuler);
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
      if (bone.name === "pelvis" && useLieGround && !livePoseOverride) {
        _targetQ.premultiply(_groundQ);
      }
      if (snap) bone.quaternion.copy(_targetQ);
      else bone.quaternion.slerp(_targetQ, alpha);
    }

    // Contact shadow, cross-legged draped cloth & wading ripples
    const isCrossSit = Boolean(meta.isCrossSit);
    rig.sitUniforms.uSitDrape.value = isCrossSit ? 1.0 : 0.0;
    rig.seatedDrapeMesh.visible = isCrossSit;
    if (isCrossSit) {
      rig.updateSeatedDrape(group);
    }

    const shPitch = useLieGround ? -clampedLiePitch : clamp(slopePitch, -0.4, 0.4);
    const shRoll = useLieGround ? -clampedLieRoll : clamp(slopeRoll, -0.4, 0.4);
    shadowMesh.position.set(0, shadowY + (useLieGround ? clamp(lieGroundOffset, -0.45, 0.45) : 0), shadowOffZ);
    shadowMesh.rotation.set(-Math.PI / 2 + shPitch, 0, shRoll);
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

      for (const [roleKey, profile] of Object.entries(ROLE_PROFILES)) {
        const meta = manifest.roles[roleKey];
        if (!meta || !binaries[roleKey]) continue;
        const rig = buildSkinnedCharacter(roleKey, meta, binaries[roleKey], khadi, profile);
        rigs[roleKey] = rig;
        group.add(rig.mesh);
        group.add(rig.seatedDrapeMesh);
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
    liePitch = slopePitch,
    lieRoll = slopeRoll,
    lieGroundOffset = 0,
    lieCurveDelta = 0,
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

    applyPose({ dt: safeDt, elapsed, slopePitch, slopeRoll, liePitch, lieRoll, lieGroundOffset, lieCurveDelta, waterDepth }, false);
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
    if (POSTURE_META[nextPosture]?.isCrossSit && rigs[activeRole]) {
      rigs[activeRole].markDrapeDirty();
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
    getPelvisRestY: () => (rigs[activeRole] ? rigs[activeRole].pelvisRestY : 0.9186),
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
    setBowlFilled: (filled) => {
      bowlFilled = Boolean(filled);
      if (pattaGroup.userData.riceMesh) pattaGroup.userData.riceMesh.visible = bowlFilled;
      return bowlFilled;
    },
    isBowlFilled: () => bowlFilled,
    resetMotion,
    setPreviewPose,
    update,
  };
}
