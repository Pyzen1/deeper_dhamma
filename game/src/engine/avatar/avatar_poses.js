/**
 * Canonical monastic posture metadata, role profiles, synced fallback pose table
 * (matching assets/data/poses.json 1:1), JSON pose applier, and breath overlay.
 */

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

export const POSTURE_IDS = new Set(POSTURE_LIST.map((p) => p.id));

export const ROLE_PROFILES = {
  bhikkhu: {
    id: "bhikkhu",
    label: "Monk",
    outerColor: "#b35c1a",
    shawlColor: "#9b4b12",
    innerColor: "#78370d",
  },
  bhikkhuni: {
    id: "bhikkhuni",
    label: "Nun",
    outerColor: "#804428",
    shawlColor: "#935233",
    innerColor: "#5c2e19",
  },
};

export const POSTURE_META = {
  stand:        { shadowScaleX: 0.94, shadowScaleY: 1.06, shadowOffZ: 0.0,  shadowY: 0.032, useLieGround: false, isCrossSit: false, slowBreath: false },
  alms:         { shadowScaleX: 0.94, shadowScaleY: 1.06, shadowOffZ: 0.0,  shadowY: 0.032, useLieGround: false, isCrossSit: false, slowBreath: false },
  anjali:       { shadowScaleX: 0.94, shadowScaleY: 1.06, shadowOffZ: 0.0,  shadowY: 0.032, useLieGround: false, isCrossSit: false, slowBreath: false },
  sit_chair:    { shadowScaleX: 1.02, shadowScaleY: 1.18, shadowOffZ: 0.08, shadowY: 0.032, useLieGround: false, isCrossSit: false, slowBreath: false },
  sit_meditate: { shadowScaleX: 1.12, shadowScaleY: 1.04, shadowOffZ: 0.08, shadowY: 0.032, useLieGround: false, isCrossSit: true,  slowBreath: true },
  sit_rest:     { shadowScaleX: 1.12, shadowScaleY: 1.04, shadowOffZ: 0.08, shadowY: 0.032, useLieGround: false, isCrossSit: true,  slowBreath: false },
  kneel_bow:    { shadowScaleX: 0.96, shadowScaleY: 1.48, shadowOffZ: 0.16, shadowY: 0.032, useLieGround: false, isCrossSit: false, slowBreath: false },
  lie_back:     { shadowScaleX: 1.05, shadowScaleY: 1.95, shadowOffZ: 0.06, shadowY: 0.010, useLieGround: true,  isCrossSit: false, slowBreath: true },
  lie_side:     { shadowScaleX: 1.05, shadowScaleY: 1.95, shadowOffZ: 0.06, shadowY: 0.010, useLieGround: true,  isCrossSit: false, slowBreath: true },
};

// Synchronized 1:1 with assets/data/poses.json (used only if fetch fails)
export const FALLBACK_POSES = {
  stand: {
    label: "Stand",
    pelvis: { x: 0, y: 0, z: 0 },
    bones: {
      upper_arm_L: [0.14, -0.04, -0.03],
      forearm_L: [-0.32, 0, 0],
      hand_L: [0.24, -0.35, -0.04],
      upper_arm_R: [0.14, 0.04, 0.03],
      forearm_R: [-0.32, 0, 0],
      hand_R: [0.24, 0.35, 0.04],
    },
  },
  alms: {
    label: "Alms Bowl",
    pelvis: { x: 0, y: 0.948, z: 0 },
    bowl: { visible: true, yOff: 0.14, yOffNun: 0.218, zOff: 0.396, xOff: 0 },
    bones: {
      clavicle_L: [-0.002, -0.005, -0.017],
      upper_arm_L: [-0.058, -0.605, 0.089],
      forearm_L: [-1.53, 1.49, 0.28],
      hand_L: [0.213, -0.715, -0.132],
      clavicle_R: [-0.002, 0.005, 0.017],
      upper_arm_R: [-0.058, 0.605, -0.089],
      forearm_R: [-1.53, -1.49, -0.28],
      hand_R: [0.213, 0.715, 0.132],
    },
  },
  anjali: {
    label: "Añjali Bow",
    bones: {
      spine: [0.08, 0, 0],
      chest: [0.11, 0, 0],
      neck: [0.14, 0, 0],
      head: [0.14, 0, 0],
      clavicle_L: [-0.02, -0.1, 0],
      upper_arm_L: [-0.124, -0.648, 0.004],
      forearm_L: [-1.8, -0.016, -0.175],
      hand_L: [0.05, 0.18, -0.22],
      clavicle_R: [-0.02, 0.1, 0],
      upper_arm_R: [-0.124, 0.648, -0.004],
      forearm_R: [-1.8, 0.016, 0.175],
      hand_R: [0.05, -0.18, 0.22],
    },
  },
  sit_chair: {
    label: "Sit (Seat)",
    pelvis: { x: 0, useChairY: true, y: 0, z: -0.07 },
    bones: {
      spine: [0.02, 0, 0],
      chest: [0.02, 0, 0],
      neck: [0.03, 0, 0],
      head: [0.03, 0, 0],
      thigh_L: [-1.48, 0, -0.04],
      shin_L: [1.48, 0, 0],
      foot_L: [0, 0, 0],
      thigh_R: [-1.48, 0, 0.04],
      shin_R: [1.48, 0, 0],
      foot_R: [0, 0, 0],
      clavicle_L: [-0.002, -0.003, -0.027],
      upper_arm_L: [-0.072, -0.405, -0.17],
      forearm_L: [-0.869, -0.248, 0.392],
      hand_L: [-0.166, -0.66, 0.272],
      clavicle_R: [-0.002, 0.003, 0.027],
      upper_arm_R: [-0.072, 0.405, 0.17],
      forearm_R: [-0.869, 0.248, -0.392],
      hand_R: [-0.166, 0.66, -0.272],
    },
  },
  sit_meditate: {
    label: "Meditate",
    pelvis: { x: 0, yScaleHs: 0.205, y: 0, z: -0.04 },
    bones: {
      spine: [0.015, 0, 0],
      chest: [0.02, 0, 0],
      neck: [0.05, 0, 0],
      head: [0.06, 0, 0],
      thigh_L: [-1.714, 0.56, 0.907],
      shin_L: [2.539, -0.089, -0.398],
      foot_L: [0.2, 0, 0.25],
      thigh_R: [-1.684, -0.56, -0.907],
      shin_R: [2.509, 0.089, 0.398],
      foot_R: [0.2, 0, -0.25],
      clavicle_L: [0.043, -0.061, 0.01],
      upper_arm_L: [0.355, -0.51, 0.085],
      forearm_L: [-1.292, 0.231, -0.28],
      hand_L: [0.236, 0.839, -0.622],
      clavicle_R: [0.043, 0.061, -0.01],
      upper_arm_R: [0.33, 0.51, -0.085],
      forearm_R: [-1.322, -0.231, 0.28],
      hand_R: [0.236, -0.839, 0.622],
    },
  },
  sit_rest: {
    label: "Sit (Rest)",
    pelvis: { x: 0, yScaleHs: 0.205, y: 0, z: -0.05 },
    bones: {
      spine: [0.07, 0.03, 0.02],
      chest: [0.08, 0.02, 0.02],
      neck: [0.04, -0.02, 0],
      head: [0.03, 0, 0],
      thigh_L: [-1.66, 0.5, 0.82],
      shin_L: [2.42, -0.07, -0.36],
      foot_L: [0.18, 0, 0.22],
      thigh_R: [-1.6, -0.45, -0.74],
      shin_R: [2.36, 0.07, 0.32],
      foot_R: [0.18, 0, -0.22],
      clavicle_L: [0.025, -0.023, 0.029],
      upper_arm_L: [0.206, -0.193, 0.242],
      forearm_L: [-1.037, -0.252, 0.118],
      hand_L: [0.263, -0.588, 0.898],
      clavicle_R: [0.025, 0.023, -0.029],
      upper_arm_R: [0.206, 0.193, -0.242],
      forearm_R: [-1.037, 0.252, -0.118],
      hand_R: [0.263, 0.588, -0.898],
    },
  },
  kneel_bow: {
    label: "Prostrate",
    pelvis: { x: 0, yScaleHs: 0.205, zScaleHs: -0.14 },
    bones: {
      pelvis: [0.68, 0, 0],
      spine: [0.46, 0, 0],
      chest: [0.5, 0, 0],
      neck: [-0.12, 0, 0],
      head: [-0.08, 0, 0],
      thigh_L: [-1.88, 0, 0.05],
      shin_L: [2.77, 0, 0],
      foot_L: [1.2, 0, 0],
      thigh_R: [-1.88, 0, -0.05],
      shin_R: [2.77, 0, 0],
      foot_R: [1.2, 0, 0],
      clavicle_L: [-0.1656, -0.0072, -0.006],
      upper_arm_L: [-1.38, -0.06, -0.05],
      forearm_L: [-1.03, 0.36, -0.64],
      hand_L: [0.35, 1.15, 0],
      clavicle_R: [-0.1656, 0.0072, 0.006],
      upper_arm_R: [-1.38, 0.06, 0.05],
      forearm_R: [-1.03, -0.36, 0.64],
      hand_R: [0.35, -1.15, 0],
    },
  },
  lie_back: {
    label: "Lie (Back)",
    pelvis: { x: 0, yScaleHs: 0.042, zScaleHs: 0.04 },
    bones: {
      pelvis: [-1.5708, 0, 0],
      chest: [0, 0, 0],
      neck: [0, 0, 0],
      head: [0, 0, 0],
      thigh_L: [0.03, 0, -0.06],
      shin_L: [0.04, 0, 0],
      foot_L: [0.28, -0.2, 0],
      thigh_R: [0.03, 0, 0.06],
      shin_R: [0.04, 0, 0],
      foot_R: [0.28, 0.2, 0],
      upper_arm_L: [0.08, 0, 0.08],
      forearm_L: [-0.08, 0, 0],
      hand_L: [0, -1.52, 0],
      upper_arm_R: [0.08, 0, -0.08],
      forearm_R: [-0.08, 0, 0],
      hand_R: [0, 1.52, 0],
    },
  },
  lie_side: {
    label: "Lie (Lion)",
    pelvis: { x: 0, yScaleHs: 0.095, zScaleHs: 0.04 },
    bones: {
      pelvis: [0, -1.5708, 1.5708],
      chest: [0, 0, 0],
      neck: [0, 0, 0.08],
      head: [0, 0, 0.1],
      thigh_R: [-0.38, 0, 0.04],
      shin_R: [0.52, 0, 0],
      thigh_L: [-0.42, 0, -0.07],
      shin_L: [0.56, 0, 0],
      clavicle_R: [-0.22, 0.09, -0.03],
      upper_arm_R: [-1.515, 0.598, -0.186],
      forearm_R: [-2.112, 0.02, 0.144],
      upper_arm_L: [-0.08, -0.12, -0.12],
      forearm_L: [-0.22, 0, 0],
    },
  },
};

export function applyJsonPose(rig, pData, hs, activeRole, bowlFilled, targetPelvisPos, poseRots, pattaGroup) {
  if (!pData) return;
  if (pData.pelvis) {
    const pv = pData.pelvis;
    const px = pv.x !== undefined ? pv.x : 0;
    const py = pv.useChairY
      ? rig.chairPelvisY + (pv.y || 0)
      : pv.yScaleHs !== undefined
        ? pv.yScaleHs * hs + (pv.y || 0)
        : pv.y !== undefined && pv.y !== 0
          ? pv.y
          : rig.pelvisRestY;
    const pz = pv.zScaleHs !== undefined
      ? pv.zScaleHs * hs + (pv.z || 0)
      : pv.z !== undefined
        ? pv.z
        : rig.restPos.pelvis.z;
    targetPelvisPos.set(px, py, pz);
  }
  if (pData.bones) {
    for (const [bName, rot] of Object.entries(pData.bones)) {
      const r = poseRots[bName];
      if (r) {
        r[0] = rot[0] || 0;
        r[1] = rot[1] || 0;
        r[2] = rot[2] || 0;
      }
    }
  }
  if (pData.bowl && pData.bowl.visible) {
    const yOff = activeRole === "bhikkhuni" && pData.bowl.yOffNun !== undefined
      ? pData.bowl.yOffNun
      : pData.bowl.yOff;
    pattaGroup.visible = true;
    pattaGroup.userData.riceMesh.visible = Boolean(pData.bowl.filled !== undefined ? pData.bowl.filled : bowlFilled);
    pattaGroup.position.set(
      pData.bowl.xOff || 0,
      targetPelvisPos.y + yOff * hs,
      pData.bowl.zOff * hs
    );
    pattaGroup.rotation.set(0, 0, 0);
  }
}

/** Applies subtle chest/head/clavicle breathing deltas on top of static JSON poses. */
export function applyStaticBreathOverlay(postureId, breath, elapsed, poseRots) {
  const chest = poseRots.chest;
  const head = poseRots.head;
  const cL = poseRots.clavicle_L;
  const cR = poseRots.clavicle_R;
  switch (postureId) {
    case "anjali":
      if (chest) chest[0] += breath * 0.012;
      if (head) head[0] += breath * 0.008;
      break;
    case "sit_chair":
      if (chest) chest[0] += breath * 0.014;
      if (head) {
        head[0] += breath * 0.008;
        head[1] += Math.sin(elapsed * 0.4) * 0.04;
      }
      break;
    case "sit_meditate":
      if (chest) chest[0] += breath * 0.022;
      if (head) head[0] += breath * 0.008;
      if (cL) cL[2] += breath * 0.01;
      if (cR) cR[2] -= breath * 0.01;
      break;
    case "sit_rest":
      if (chest) chest[0] += breath * 0.016;
      if (head) {
        head[0] += breath * 0.008;
        head[1] += Math.sin(elapsed * 0.38) * 0.09;
      }
      break;
    case "kneel_bow":
      if (chest) chest[0] += breath * 0.012;
      break;
    case "lie_back":
      if (chest) chest[0] += breath * 0.022;
      break;
    case "lie_side":
      if (chest) chest[0] += breath * 0.020;
      break;
    default:
      break;
  }
}
