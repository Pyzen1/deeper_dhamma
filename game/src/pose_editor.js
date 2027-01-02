/**
 * Interactive 3D Pose Studio for The Awakened One: Path of the Buddha.
 * Loads ./assets/data/poses.json and renders the exact live SkinnedMesh avatars
 * & alms bowl prop on a flat y = 0.000 studio floor so contact & clipping are crystal clear.
 *
 * Saving:
 *   1. Tries POST /api/save_poses (supported when served by tools/dev_server.py --run).
 *   2. Falls back to File System Access API (showSaveFilePicker) if available.
 *   3. Falls back to downloading poses.json cleanly.
 */
import * as THREE from "three";
import { createMonasticAvatar, POSTURE_LIST } from "./engine/avatar/index.js";
import { mirrorXYZ } from "./engine/math_utils.js";

const BONE_GROUPS = [
  { title: "Torso & Head", bones: ["pelvis", "spine", "chest", "neck", "head"] },
  { title: "Left Arm (+X)", bones: ["clavicle_L", "upper_arm_L", "forearm_L", "hand_L"] },
  { title: "Right Arm (-X)", bones: ["clavicle_R", "upper_arm_R", "forearm_R", "hand_R"] },
  { title: "Left Leg (+X)", bones: ["thigh_L", "shin_L", "foot_L", "toe_L"] },
  { title: "Right Leg (-X)", bones: ["thigh_R", "shin_R", "foot_R", "toe_R"] },
  { title: "Cloth Helpers", bones: ["wrist_drape_L", "shawl_tail_L", "skirt_front_L", "skirt_front_R"] },
];

function deepClone(obj) {
  return JSON.parse(JSON.stringify(obj));
}

function mirrorBoneName(name) {
  if (name.endsWith("_L")) return name.slice(0, -2) + "_R";
  if (name.endsWith("_R")) return name.slice(0, -2) + "_L";
  return null;
}

function round3(n) {
  return Math.round(n * 1000) / 1000;
}

function deg(rad) {
  return Math.round((rad * 180) / Math.PI) + "°";
}

async function boot() {
  const canvas = document.getElementById("canvas");
  const postureSelect = document.getElementById("posture-select");
  const btnRole = document.getElementById("btn-role");
  const btnGrid = document.getElementById("btn-grid");
  const btnReset = document.getElementById("btn-reset-pose");
  const btnCopy = document.getElementById("btn-copy-json");
  const btnDownload = document.getElementById("btn-download");
  const btnSave = document.getElementById("btn-save");
  const btnCenterCam = document.getElementById("btn-focus-reset");
  const chkMirror = document.getElementById("chk-mirror");
  const container = document.getElementById("controls-container");
  const statusEl = document.getElementById("save-status");
  const linkTerrain = document.getElementById("link-terrain");

  const params = new URLSearchParams(window.location.search);
  const initialRole = (params.get("role") || "").toLowerCase() === "nun" || (params.get("role") || "").toLowerCase() === "bhikkhuni"
    ? "bhikkhuni"
    : "bhikkhu";
  const initialPosture = POSTURE_LIST.some((p) => p.id === params.get("posture"))
    ? params.get("posture")
    : "alms";

  for (const p of POSTURE_LIST) {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = p.label;
    postureSelect.appendChild(opt);
  }
  postureSelect.value = initialPosture;

  // Renderer & Scene
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#1f1d19");

  const camera = new THREE.PerspectiveCamera(36, 1, 0.05, 80);

  // Studio lighting (neutral warm key + cool fill + rim)
  const hemi = new THREE.HemisphereLight("#fff1d6", "#3d352c", 0.72);
  scene.add(hemi);

  const keyLight = new THREE.DirectionalLight("#fff2da", 2.15);
  keyLight.position.set(2.8, 4.4, 3.6);
  keyLight.castShadow = true;
  keyLight.shadow.mapSize.set(1024, 1024);
  keyLight.shadow.camera.near = 0.5;
  keyLight.shadow.camera.far = 14;
  keyLight.shadow.camera.left = -2.2;
  keyLight.shadow.camera.right = 2.2;
  keyLight.shadow.camera.top = 2.6;
  keyLight.shadow.camera.bottom = -1.2;
  keyLight.shadow.bias = -0.0005;
  scene.add(keyLight);

  const fillLight = new THREE.DirectionalLight("#bfd4ec", 0.65);
  fillLight.position.set(-3.2, 2.2, 1.4);
  scene.add(fillLight);

  const rimLight = new THREE.DirectionalLight("#ffd9a6", 0.55);
  rimLight.position.set(-1.2, 2.4, -3.5);
  scene.add(rimLight);

  // Flat studio floor at exact y = 0.000
  const floorGeo = new THREE.CircleGeometry(4.5, 48);
  const floorMat = new THREE.MeshStandardMaterial({
    color: "#3e372e",
    roughness: 0.92,
    metalness: 0.0,
  });
  const floor = new THREE.Mesh(floorGeo, floorMat);
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = 0.0;
  floor.receiveShadow = true;
  scene.add(floor);

  const grid = new THREE.GridHelper(6, 24, "#b89052", "#4e4437");
  grid.position.y = 0.002;
  scene.add(grid);

  // Spherical orbit camera
  const camState = { yaw: 0.52, pitch: 0.24, dist: 2.35, targetY: 0.94 };

  function resetCameraForPosture(pid) {
    if (pid === "lie_back" || pid === "lie_side") {
      camState.targetY = 0.16;
      camState.dist = 2.65;
      camState.pitch = 0.42;
      camState.yaw = 0.85;
    } else if (pid === "sit_chair") {
      camState.targetY = 0.66;
      camState.dist = 2.05;
      camState.pitch = 0.18;
      camState.yaw = 0.95;
    } else if (pid === "sit_meditate" || pid === "sit_rest" || pid === "kneel_bow") {
      camState.targetY = 0.46;
      camState.dist = 2.05;
      camState.pitch = 0.25;
      camState.yaw = 0.65;
    } else if (pid === "alms") {
      camState.targetY = 0.98;
      camState.dist = 1.65;
      camState.pitch = 0.22;
      camState.yaw = 0.58;
    } else {
      camState.targetY = 0.92;
      camState.dist = 2.35;
      camState.pitch = 0.16;
      camState.yaw = 0.48;
    }
    updateCamera();
  }

  function updateCamera() {
    const cx = Math.sin(camState.yaw) * Math.cos(camState.pitch) * camState.dist;
    const cy = camState.targetY + Math.sin(camState.pitch) * camState.dist;
    const cz = Math.cos(camState.yaw) * Math.cos(camState.pitch) * camState.dist;
    camera.position.set(cx, Math.max(0.06, cy), cz);
    camera.lookAt(0, camState.targetY, 0);
  }

  let dragging = false;
  let lastX = 0;
  let lastY = 0;
  let panMode = false;
  canvas.addEventListener("contextmenu", (e) => e.preventDefault());
  canvas.addEventListener("pointerdown", (e) => {
    dragging = true;
    panMode = e.shiftKey || e.button === 1;
    lastX = e.clientX;
    lastY = e.clientY;
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    const dx = e.clientX - lastX;
    const dy = e.clientY - lastY;
    lastX = e.clientX;
    lastY = e.clientY;
    if (panMode) {
      camState.targetY = Math.max(0.05, Math.min(1.65, camState.targetY + dy * 0.0028));
    } else {
      camState.yaw -= dx * 0.008;
      camState.pitch = Math.max(-0.08, Math.min(1.48, camState.pitch + dy * 0.007));
    }
    updateCamera();
  });
  canvas.addEventListener("pointerup", (e) => {
    dragging = false;
    canvas.releasePointerCapture(e.pointerId);
  });
  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    camState.dist = Math.max(0.65, Math.min(6.0, camState.dist + e.deltaY * 0.0018));
    updateCamera();
  }, { passive: false });

  function handleResize() {
    const w = window.innerWidth;
    const h = window.innerHeight;
    renderer.setSize(w, h, false);
    camera.aspect = w / Math.max(1, h);
    camera.updateProjectionMatrix();
  }
  window.addEventListener("resize", handleResize);
  handleResize();

  // Load avatar & poses.json
  const avatar = createMonasticAvatar({ role: initialRole, posture: initialPosture });
  scene.add(avatar.group);
  btnRole.textContent = avatar.getLabel();

  let fullDoc = null;
  let savedSnapshot = null;
  let workingPose = null;
  const inputRefs = new Map();

  function setStatus(msg) {
    statusEl.textContent = msg;
  }

  function updateTerrainLink() {
    const roleQ = avatar.getRole() === "bhikkhuni" ? "nun" : "monk";
    linkTerrain.href = `./index.html?role=${roleQ}&posture=${encodeURIComponent(postureSelect.value)}`;
  }

  function ensurePoseStructure(pid) {
    const src = fullDoc.poses[pid] || { label: pid, bones: {} };
    const p = deepClone(src);
    if (!p.bones) p.bones = {};
    const restY = round3(avatar.getPelvisRestY());
    if (!p.pelvis) {
      p.pelvis = { x: 0, y: restY, z: 0 };
    } else if (pid === "stand" && !p.pelvis.useChairY && p.pelvis.yScaleHs === undefined && p.pelvis.y === 0) {
      p.pelvis.y = restY;
    }
    if (!p.bowl) p.bowl = { visible: pid === "alms", xOff: 0, yOff: 0.114, yOffNun: 0.132, zOff: 0.405 };
    return p;
  }

  function applyWorkingPose() {
    if (!workingPose) return;
    avatar.setLivePoseOverride(workingPose);
    fullDoc.poses[postureSelect.value] = deepClone(workingPose);
  }

  function syncAxisUI(key, val) {
    const ref = inputRefs.get(key);
    if (!ref) return;
    ref.range.value = String(val);
    ref.num.value = String(round3(val));
    if (ref.degEl) ref.degEl.textContent = deg(val);
  }

  function makeAxisRow(label, cls, min, max, step, value, showDeg, onChange) {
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
      onChange(v);
    };
    range.addEventListener("input", () => commit(range.value));
    num.addEventListener("change", () => commit(num.value));
    row.append(lbl, range, num, degEl);
    return { row, range, num, degEl: showDeg ? degEl : null };
  }

  function renderControls() {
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
      applyWorkingPose();
    });
    const rPy = makeAxisRow("Y", "ax-y", -0.5, 1.2, 0.002, pv[useYKey] || 0, false, (v) => {
      pv[useYKey] = round3(v);
      applyWorkingPose();
    });
    const rPz = makeAxisRow("Z", "ax-z", -0.5, 0.5, 0.002, pv[useZKey] || 0, false, (v) => {
      pv[useZKey] = round3(v);
      applyWorkingPose();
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
      applyWorkingPose();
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
      avatar.setBowlFilled(fillChk.checked);
      applyWorkingPose();
    });
    fillLbl.append(fillChk, document.createTextNode("Filled with rice"));
    bodyB.append(fillLbl);

    const bCard = document.createElement("div");
    bCard.className = "bone-card";
    const bX = makeAxisRow("X", "ax-x", -0.3, 0.3, 0.002, bw.xOff || 0, false, (v) => {
      bw.xOff = round3(v);
      applyWorkingPose();
    });
    const bY = makeAxisRow("Y", "ax-y", -0.2, 0.45, 0.002, bw.yOff ?? 0.114, false, (v) => {
      bw.yOff = round3(v);
      applyWorkingPose();
    });
    const bYN = makeAxisRow("Yn", "ax-y", -0.2, 0.45, 0.002, bw.yOffNun ?? bw.yOff ?? 0.132, false, (v) => {
      bw.yOffNun = round3(v);
      applyWorkingPose();
    });
    const bZ = makeAxisRow("Z", "ax-z", 0.0, 0.65, 0.002, bw.zOff ?? 0.405, false, (v) => {
      bw.zOff = round3(v);
      applyWorkingPose();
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
      sec.open = grp.title.includes("Left Arm") || (grp.title.includes("Torso") && postureSelect.value.startsWith("lie"));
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
          applyWorkingPose();
        });
        title.append(span, resetBtn);
        card.append(title);

        const axes = [
          ["X", "ax-x", 0],
          ["Y", "ax-y", 1],
          ["Z", "ax-z", 2],
        ];
        for (const [lbl, cls, ai] of axes) {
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
            applyWorkingPose();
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

  function cleanExportDoc() {
    const out = deepClone(fullDoc);
    for (const [pid, p] of Object.entries(out.poses)) {
      if (p.bowl && !p.bowl.visible && pid !== "alms") {
        delete p.bowl;
      }
    }
    return out;
  }

  function downloadJson() {
    const text = JSON.stringify(cleanExportDoc(), null, 2) + "\n";
    const blob = new Blob([text], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "poses.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1500);
    setStatus("Downloaded poses.json");
  }

  async function savePoses() {
    const payload = JSON.stringify(cleanExportDoc(), null, 2) + "\n";
    // 1. Direct write via optional tools/dev_server.py --run
    try {
      const resp = await fetch("./api/save_poses", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: payload,
      });
      if (resp.ok) {
        savedSnapshot = deepClone(fullDoc);
        avatar.setAllPoseData(deepClone(fullDoc.poses));
        setStatus("Saved to assets/data/poses.json");
        return;
      }
    } catch {
      // Fall through to File System Access API / download
    }

    // 2. File System Access API (Chrome/Edge)
    if (window.showSaveFilePicker) {
      try {
        const handle = await window.showSaveFilePicker({
          suggestedName: "poses.json",
          types: [{ description: "JSON", accept: { "application/json": [".json"] } }],
        });
        const w = await handle.createWritable();
        await w.write(payload);
        await w.close();
        savedSnapshot = deepClone(fullDoc);
        avatar.setAllPoseData(deepClone(fullDoc.poses));
        setStatus("Saved poses.json");
        return;
      } catch (err) {
        if (err && err.name === "AbortError") return;
      }
    }

    // 3. Fallback download
    downloadJson();
  }

  function selectPosture(pid) {
    avatar.setPosture(pid);
    workingPose = ensurePoseStructure(pid);
    applyWorkingPose();
    renderControls();
    resetCameraForPosture(pid);
    updateTerrainLink();
    setStatus(`Editing ${pid}`);
  }

  postureSelect.addEventListener("change", () => selectPosture(postureSelect.value));
  btnRole.addEventListener("click", () => {
    avatar.toggleRole();
    btnRole.textContent = avatar.getLabel();
    applyWorkingPose();
    updateTerrainLink();
  });
  btnGrid.addEventListener("click", () => {
    grid.visible = !grid.visible;
  });
  btnCenterCam.addEventListener("click", () => resetCameraForPosture(postureSelect.value));
  btnReset.addEventListener("click", () => {
    if (!savedSnapshot) return;
    fullDoc.poses[postureSelect.value] = deepClone(savedSnapshot.poses[postureSelect.value]);
    selectPosture(postureSelect.value);
    setStatus("Reverted to saved JSON");
  });
  btnCopy.addEventListener("click", async () => {
    const text = JSON.stringify(workingPose, null, 2);
    try {
      await navigator.clipboard.writeText(text);
      setStatus("Copied posture JSON");
    } catch {
      setStatus("Clipboard blocked — use Download");
    }
  });
  btnDownload.addEventListener("click", downloadJson);
  btnSave.addEventListener("click", savePoses);

  // Load poses.json
  const resp = await fetch(`./assets/data/poses.json?v=${Date.now()}`, { cache: "no-cache" });
  if (!resp.ok) {
    setStatus("Failed to load poses.json");
    return;
  }
  fullDoc = await resp.json();
  savedSnapshot = deepClone(fullDoc);

  // Wait briefly for binary avatar assets to finish loading
  const waitReady = () =>
    new Promise((resolve) => {
      const check = () => (avatar.isReady() ? resolve() : setTimeout(check, 40));
      check();
    });
  await waitReady();
  avatar.setAllPoseData(deepClone(fullDoc.poses));
  selectPosture(initialPosture);
  setStatus("Loaded assets/data/poses.json");

  function tick() {
    requestAnimationFrame(tick);
    renderer.render(scene, camera);
  }
  requestAnimationFrame(tick);
}

boot();
