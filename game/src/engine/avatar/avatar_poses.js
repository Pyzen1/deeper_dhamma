/**
 * Canonical monastic posture metadata, role profiles, JSON pose applier, and breath overlay.
 * Bone rotations and bowl offsets live solely in assets/data/poses.json (single source of truth).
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
