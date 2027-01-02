/**
 * Interactive 3D Pose Studio for The Awakened One: Path of the Buddha.
 * Loads ./assets/data/poses.json and renders the exact live SkinnedMesh avatars
 * & alms bowl prop on a flat y = 0.000 studio floor so contact & clipping are crystal clear.
 *
 * Saving:
 *   1. Tries POST /api/save_poses (supported when served by `make run` / tools/dev_server.py --run).
 *   2. Falls back to File System Access API (showSaveFilePicker) if available.
 *   3. Falls back to downloading poses.json cleanly.
 */
import { createMonasticAvatar, POSTURE_LIST } from "./engine/avatar/index.js";
import { createStudioScene } from "./studio/studio_scene.js";
import { createPoseControls, round3 } from "./studio/pose_controls.js";

function deepClone(obj) {
  return JSON.parse(JSON.stringify(obj));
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
  const qRole = (params.get("role") || "").toLowerCase();
  const initialRole = qRole === "nun" || qRole === "bhikkhuni" ? "bhikkhuni" : "bhikkhu";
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

  const studio = createStudioScene(canvas);
  const avatar = createMonasticAvatar({ role: initialRole, posture: initialPosture });
  studio.scene.add(avatar.group);
  btnRole.textContent = avatar.getLabel();

  let fullDoc = null;
  let savedSnapshot = null;
  let workingPose = null;

  const setStatus = (msg) => { statusEl.textContent = msg; };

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

  const controls = createPoseControls({
    container,
    chkMirror,
    onChange: applyWorkingPose,
    onBowlFilledChange: (filled) => avatar.setBowlFilled(filled),
  });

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

    downloadJson();
  }

  function selectPosture(pid) {
    avatar.setPosture(pid);
    workingPose = ensurePoseStructure(pid);
    applyWorkingPose();
    controls.render(workingPose, pid);
    studio.resetCameraForPosture(pid);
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
  btnGrid.addEventListener("click", () => studio.toggleGrid());
  btnCenterCam.addEventListener("click", () => studio.resetCameraForPosture(postureSelect.value));
  btnReset.addEventListener("click", () => {
    if (!savedSnapshot) return;
    fullDoc.poses[postureSelect.value] = deepClone(savedSnapshot.poses[postureSelect.value]);
    selectPosture(postureSelect.value);
    setStatus("Reverted to saved JSON");
  });
  btnCopy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(JSON.stringify(workingPose, null, 2));
      setStatus("Copied posture JSON");
    } catch {
      setStatus("Clipboard blocked — use Download");
    }
  });
  btnDownload.addEventListener("click", downloadJson);
  btnSave.addEventListener("click", savePoses);

  const resp = await fetch(`./assets/data/poses.json?v=${Date.now()}`, { cache: "no-cache" });
  if (!resp.ok) {
    setStatus("Failed to load poses.json");
    return;
  }
  fullDoc = await resp.json();
  savedSnapshot = deepClone(fullDoc);

  await new Promise((resolve) => {
    const check = () => (avatar.isReady() ? resolve() : setTimeout(check, 40));
    check();
  });
  avatar.setAllPoseData(deepClone(fullDoc.poses));
  selectPosture(initialPosture);
  setStatus("Loaded assets/data/poses.json");

  function tick() {
    requestAnimationFrame(tick);
    studio.render();
  }
  requestAnimationFrame(tick);
}

boot();
