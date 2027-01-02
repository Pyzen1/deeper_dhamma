/**
 * DOM inspector controls for Pose Studio: pelvis offsets, alms bowl prop, and 25 bones
 * with L <-> R sagittal mirroring.
 */
import { mirrorXYZ } from "../engine/math_utils.js";

export const BONE_GROUPS = [
  { title: "Torso & Head", bones: ["pelvis", "spine", "chest", "neck", "head"] },
  { title: "Left Arm (+X)", bones: ["clavicle_L", "upper_arm_L", "forearm_L", "hand_L"] },
  { title: "Right Arm (-X)", bones: ["clavicle_R", "upper_arm_R", "forearm_R", "hand_R"] },
  { title: "Left Leg (+X)", bones: ["thigh_L", "shin_L", "foot_L", "toe_L"] },
  { title: "Right Leg (-X)", bones: ["thigh_R", "shin_R", "foot_R", "toe_R"] },
  { title: "Cloth Helpers", bones: ["wrist_drape_L", "shawl_tail_L", "skirt_front_L", "skirt_front_R"] },
];

export function round3(n) {
  return Math.round(n * 1000) / 1000;
}

function deg(rad) {
  return Math.round((rad * 180) / Math.PI) + "°";
}

function mirrorBoneName(name) {
  if (name.endsWith("_L")) return name.slice(0, -2) + "_R";
  if (name.endsWith("_R")) return name.slice(0, -2) + "_L";
  return null;
}

export function createPoseControls({ container, chkMirror, onChange, onBowlFilledChange }) {
  const inputRefs = new Map();

  function syncAxisUI(key, val) {
    const ref = inputRefs.get(key);
    if (!ref) return;
    ref.range.value = String(val);
    ref.num.value = String(round3(val));
    if (ref.degEl) ref.degEl.textContent = deg(val);
  }

  function makeAxisRow(label, cls, min, max, step, value, showDeg, onValChange) {
    const row = document.createElement("div");
    row.className = "axis-row";
    const lbl = document.createElement("span");
    lbl.className = `axis-lbl ${cls}`;
    lbl.textContent = label;
    const range = document.createElement("input");
    range.type = "range";
    range.min = String(min);
    range.max = String(max);
    range.step = String(step);
    range.value = String(value);
    const num = document.createElement("input");
    num.type = "number";
    num.step = String(step);
    num.value = String(round3(value));
    const degEl = document.createElement("span");
    degEl.className = "axis-deg";
    degEl.textContent = showDeg ? deg(value) : "m";

    const commit = (raw) => {
      const v = parseFloat(raw);
      if (!Number.isFinite(v)) return;
      range.value = String(v);
      num.value = String(round3(v));
      if (showDeg) degEl.textContent = deg(v);
      onValChange(v);
    };
    range.addEventListener("input", () => commit(range.value));
    num.addEventListener("change", () => commit(num.value));
    row.append(lbl, range, num, degEl);
    return { row, range, num, degEl: showDeg ? degEl : null };
  }

  function render(workingPose, postureId) {
    container.innerHTML = "";
    inputRefs.clear();
    if (!workingPose) return;

    // 1. Pelvis / Ground Offset
    const secPelvis = document.createElement("details");
    secPelvis.className = "ctrl-section";
    secPelvis.open = true;
    secPelvis.innerHTML = `<summary>Pelvis / Ground Offset</summary>`;
    const bodyP = document.createElement("div");
    bodyP.className = "ctrl-body";
    const pv = workingPose.pelvis;
    const pCard = document.createElement("div");
    pCard.className = "bone-card";
    const useYKey = pv.useChairY ? "y" : pv.yScaleHs !== undefined ? "yScaleHs" : "y";
    const useZKey = pv.zScaleHs !== undefined ? "zScaleHs" : "z";
    const rPx = makeAxisRow("X", "ax-x", -0.5, 0.5, 0.002, pv.x || 0, false, (v) => {
      pv.x = round3(v);
      onChange?.();
    });
    const rPy = makeAxisRow("Y", "ax-y", -0.5, 1.2, 0.002, pv[useYKey] || 0, false, (v) => {
      pv[useYKey] = round3(v);
      onChange?.();
    });
    const rPz = makeAxisRow("Z", "ax-z", -0.5, 0.5, 0.002, pv[useZKey] || 0, false, (v) => {
      pv[useZKey] = round3(v);
      onChange?.();
    });
    pCard.append(rPx.row, rPy.row, rPz.row);
    bodyP.append(pCard);
    secPelvis.append(bodyP);
    container.append(secPelvis);

    // 2. Alms Bowl Prop
    const secBowl = document.createElement("details");
    secBowl.className = "ctrl-section";
    secBowl.open = Boolean(workingPose.bowl?.visible);
    secBowl.innerHTML = `<summary>Alms Bowl (patta)</summary>`;
    const bodyB = document.createElement("div");
    bodyB.className = "ctrl-body";
    const bw = workingPose.bowl;

    const visLbl = document.createElement("label");
    visLbl.className = "mirror-toggle";
    const visChk = document.createElement("input");
    visChk.type = "checkbox";
    visChk.checked = Boolean(bw.visible);
    visChk.addEventListener("change", () => {
      bw.visible = visChk.checked;
      onChange?.();
    });
    visLbl.append(visChk, document.createTextNode("Show alms bowl"));
    bodyB.append(visLbl);

    const fillLbl = document.createElement("label");
    fillLbl.className = "mirror-toggle";
    const fillChk = document.createElement("input");
    fillChk.type = "checkbox";
    fillChk.checked = Boolean(bw.filled);
    fillChk.addEventListener("change", () => {
      bw.filled = fillChk.checked;
      onBowlFilledChange?.(fillChk.checked);
      onChange?.();
    });
    fillLbl.append(fillChk, document.createTextNode("Filled with rice"));
    bodyB.append(fillLbl);

    const bCard = document.createElement("div");
    bCard.className = "bone-card";
    const bX = makeAxisRow("X", "ax-x", -0.3, 0.3, 0.002, bw.xOff || 0, false, (v) => {
      bw.xOff = round3(v);
      onChange?.();
    });
    const bY = makeAxisRow("Y", "ax-y", -0.2, 0.45, 0.002, bw.yOff ?? 0.114, false, (v) => {
      bw.yOff = round3(v);
      onChange?.();
    });
    const bYN = makeAxisRow("Yn", "ax-y", -0.2, 0.45, 0.002, bw.yOffNun ?? bw.yOff ?? 0.132, false, (v) => {
      bw.yOffNun = round3(v);
      onChange?.();
    });
    const bZ = makeAxisRow("Z", "ax-z", 0.0, 0.65, 0.002, bw.zOff ?? 0.405, false, (v) => {
      bw.zOff = round3(v);
      onChange?.();
    });
    bCard.append(bX.row, bY.row, bYN.row, bZ.row);
    bodyB.append(bCard);
    secBowl.append(bodyB);
    container.append(secBowl);

    // 3. Bone Groups
    const activeBones = new Set(Object.keys(workingPose.bones));
    for (const grp of BONE_GROUPS) {
      const sec = document.createElement("details");
      sec.className = "ctrl-section";
      sec.open = grp.title.includes("Left Arm") || (grp.title.includes("Torso") && postureId.startsWith("lie"));
      sec.innerHTML = `<summary>${grp.title}</summary>`;
      const body = document.createElement("div");
      body.className = "ctrl-body";

      for (const boneName of grp.bones) {
        const cur = workingPose.bones[boneName] || [0, 0, 0];
        const card = document.createElement("div");
        card.className = `bone-card${activeBones.has(boneName) ? " active" : ""}`;

        const title = document.createElement("div");
        title.className = "bone-title";
        const span = document.createElement("span");
        span.textContent = boneName;
        const resetBtn = document.createElement("button");
        resetBtn.type = "button";
        resetBtn.className = "bone-reset";
        resetBtn.textContent = "0°";
        resetBtn.addEventListener("click", (ev) => {
          ev.stopPropagation();
          workingPose.bones[boneName] = [0, 0, 0];
          ["0", "1", "2"].forEach((idx) => syncAxisUI(`${boneName}:${idx}`, 0));
          if (chkMirror.checked) {
            const mName = mirrorBoneName(boneName);
            if (mName) {
              workingPose.bones[mName] = [0, 0, 0];
              ["0", "1", "2"].forEach((idx) => syncAxisUI(`${mName}:${idx}`, 0));
            }
          }
          onChange?.();
        });
        title.append(span, resetBtn);
        card.append(title);

        for (const [lbl, cls, ai] of [["X", "ax-x", 0], ["Y", "ax-y", 1], ["Z", "ax-z", 2]]) {
          const ref = makeAxisRow(lbl, cls, -3.142, 3.142, 0.005, cur[ai] || 0, true, (v) => {
            if (!workingPose.bones[boneName]) workingPose.bones[boneName] = [0, 0, 0];
            workingPose.bones[boneName][ai] = round3(v);
            card.classList.add("active");
            if (chkMirror.checked) {
              const mName = mirrorBoneName(boneName);
              if (mName) {
                const mv = mirrorXYZ(workingPose.bones[boneName]);
                workingPose.bones[mName] = [round3(mv[0]), round3(mv[1]), round3(mv[2])];
                syncAxisUI(`${mName}:0`, workingPose.bones[mName][0]);
                syncAxisUI(`${mName}:1`, workingPose.bones[mName][1]);
                syncAxisUI(`${mName}:2`, workingPose.bones[mName][2]);
              }
            }
            onChange?.();
          });
          inputRefs.set(`${boneName}:${ai}`, ref);
          card.append(ref.row);
        }
        body.append(card);
      }
      sec.append(body);
      container.append(sec);
    }
  }

  return { render };
}
