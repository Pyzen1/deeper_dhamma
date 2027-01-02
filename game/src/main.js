/**
 * Multi-biome Ancient India terrain explorer for The Awakened One: Path of the Buddha (760x760 world).
 * Single clean selector lists all 45 unique canonical locations from buddha_map.db,
 * grouped by their 8 physiographic terrain regions.
 */
import * as THREE from "three";
import { GameController } from "./engine/controller.js?v=7";
import { GameRenderer, MIN_CAMERA_PITCH, MAX_CAMERA_PITCH } from "./engine/renderer.js?v=9";
import { buildWorldTerrain } from "./engine/terrain.js";
import { Minimap, renderCompass, renderPitchDial } from "./engine/minimap.js?v=6";
import { createMonasticAvatar, POSTURE_LIST } from "./engine/avatar_builder.js?v=20";
import {
  TERRAIN_ARCHETYPES,
  FLAGSHIP_BIOME_STOPS,
  WALK_PATH_LOCATIONS,
  getLocationRecipe,
  getStopRecipe,
} from "./data/walk_path_recipes.js";

function timeLabel(t) {
  if (t < 0.22) return "Dawn";
  if (t < 0.45) return "Morning";
  if (t < 0.62) return "Noon";
  if (t < 0.84) return "Afternoon";
  return "Dusk";
}

function boot() {
  const canvas = document.getElementById("canvas");
  const locationSelect = document.getElementById("location-select");
  const landmarkChips = document.getElementById("landmark-chips");
  const zoneLabel = document.getElementById("zone-label");
  const timeText = document.getElementById("time-label");
  const timeSlider = document.getElementById("time-slider");
  const postureSelect = document.getElementById("posture-select");
  const btnBowlFill = document.getElementById("btn-bowl-fill");
  const btnRole = document.getElementById("btn-role");
  const btnCamera = document.getElementById("btn-camera");
  const linkPoseStudio = document.getElementById("link-pose-studio");
  const minimapCanvas = document.getElementById("minimap");
  const minimapLabel = document.getElementById("minimap-label");
  const btnCompass = document.getElementById("btn-compass");
  const compassCanvas = document.getElementById("compass");
  const btnPitch = document.getElementById("btn-pitch");
  const pitchCanvas = document.getElementById("pitch-dial");

  // Populate single selector with the 45 unique actual locations grouped by terrain region
  const regionGroups = new Map();
  for (const arch of Object.values(TERRAIN_ARCHETYPES)) {
    const og = document.createElement("optgroup");
    og.label = arch.label;
    locationSelect.appendChild(og);
    regionGroups.set(arch.id, og);
  }
  for (const loc of WALK_PATH_LOCATIONS) {
    const opt = document.createElement("option");
    opt.value = loc.placeSlug;
    opt.textContent = loc.placeName;
    const og = regionGroups.get(loc.archetypeId) || locationSelect;
    og.appendChild(opt);
  }

  const renderer = new GameRenderer(canvas, "isometric");

  const params = new URLSearchParams(window.location.search);
  const qRoleRaw = (params.get("role") || "").toLowerCase();
  const initialRole = qRoleRaw === "nun" || qRoleRaw === "bhikkhuni" ? "bhikkhuni" : "bhikkhu";
  const qPostureRaw = (params.get("posture") || "").toLowerCase();
  const initialPosture = POSTURE_LIST.some((p) => p.id === qPostureRaw) ? qPostureRaw : "stand";

  if (postureSelect) {
    for (const p of POSTURE_LIST) {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.textContent = p.label;
      postureSelect.appendChild(opt);
    }
    postureSelect.value = initialPosture;
  }

  // Procedural 3D monastic avatar (Bhikkhu / Bhikkhunī) with robes, postures & locomotion rig
  const avatar = createMonasticAvatar({ role: initialRole, posture: initialPosture });
  const walker = avatar.group;
  walker.rotation.y = Math.PI * 0.5;
  renderer.scene.add(walker);
  if (btnRole) btnRole.textContent = avatar.getLabel();

  function syncBowlButton() {
    if (!btnBowlFill) return;
    btnBowlFill.style.display = avatar.getPosture() === "alms" ? "inline-flex" : "none";
    btnBowlFill.textContent = avatar.isBowlFilled() ? "Empty Bowl" : "Fill Bowl";
  }

  function updatePoseStudioLink() {
    if (!linkPoseStudio) return;
    const roleQ = avatar.getRole() === "bhikkhuni" ? "nun" : "monk";
    linkPoseStudio.href = `./pose_editor.html?role=${roleQ}&posture=${encodeURIComponent(avatar.getPosture())}`;
    syncBowlButton();
  }

  function setRole(roleName) {
    avatar.setRole(roleName);
    if (btnRole) btnRole.textContent = avatar.getLabel();
    updatePoseStudioLink();
  }

  function toggleRole() {
    avatar.toggleRole();
    if (btnRole) btnRole.textContent = avatar.getLabel();
    updatePoseStudioLink();
  }

  function setPosture(postureId) {
    const active = avatar.setPosture(postureId);
    if (postureSelect) postureSelect.value = active;
    if (active !== "stand" && active !== "alms") {
      controller.clearWalkTarget();
      velX = 0;
      velZ = 0;
      currentSpeed = 0;
      currentGait = active;
    }
    updatePoseStudioLink();
    return active;
  }

  function cyclePosture() {
    const active = avatar.cyclePosture();
    if (postureSelect) postureSelect.value = active;
    if (active !== "stand" && active !== "alms") {
      controller.clearWalkTarget();
      velX = 0;
      velZ = 0;
      currentSpeed = 0;
      currentGait = active;
    }
    updatePoseStudioLink();
    return active;
  }
  updatePoseStudioLink();

  const marker = new THREE.Mesh(
    new THREE.RingGeometry(0.35, 0.52, 24),
    new THREE.MeshBasicMaterial({ color: 0xf4dca0, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false })
  );
  marker.rotation.x = -Math.PI / 2;
  renderer.scene.add(marker);

  let world = null;
  let activeRecipe = null;
  let timeOfDay = parseFloat(timeSlider.value);
  let frameCount = 0;
  let velX = 0;
  let velZ = 0;
  let currentSpeed = 0;
  let currentWaterDepth = 0;
  let currentGait = "idle";
  let previewPoseActive = false;

  const minimap = new Minimap(minimapCanvas, {
    onPan: (wx, wz) => renderer.setCameraFocus(wx, wz),
    onResetFocus: () => renderer.clearCameraFocus(),
    onZoom: (d) => renderer.zoom(d),
  });

  btnCompass?.addEventListener("click", () => renderer.resetNorth());
  btnPitch?.addEventListener("click", () => renderer.resetPitch());

  const controller = new GameController(canvas, {
    screenToGround: (x, y) => renderer.screenToGround(x, y),
    onWalkMarker: (x, z) => {
      if (!world) return;
      marker.position.set(x, world.getTerrainHeight(x, z) + 0.07, z);
      marker.material.opacity = 0.78;
    },
    onOrbit: (dYaw, dPitch = 0) => renderer.orbit(dYaw, dPitch),
    onPan: (dx, dy) => renderer.panScreen(dx, dy),
    onZoom: (d) => renderer.zoom(d),
    onToggleCamera: () => {
      const m = renderer.toggleCameraMode();
      if (m === "third_person") renderer.cameraYaw = walker.rotation.y + Math.PI;
      btnCamera.textContent = m === "isometric" ? "Iso" : "Follow";
    },
    onToggleRole: () => toggleRole(),
    onCyclePosture: () => cyclePosture(),
  });

  function shortChipLabel(label) {
    const cleaned = String(label || "").replace(/\s*&\s*$/, "").trim();
    if (cleaned.length <= 18) return cleaned;
    const words = cleaned.split(/\s+/).filter(Boolean);
    const keep = [];
    for (const w of words) {
      if (keep.length >= 1 && (w === "&" || w === "of" || w === "and")) break;
      const next = [...keep, w].join(" ");
      if (next.length > 18 && keep.length >= 1) break;
      keep.push(w);
    }
    return keep.join(" ").replace(/\s*&\s*$/, "");
  }

  function renderLandmarkChips(recipe) {
    landmarkChips.innerHTML = "";
    const zones = recipe.zones || [];
    for (const zObj of zones) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "chip";
      btn.textContent = shortChipLabel(zObj.label);
      btn.title = zObj.label;
      btn.addEventListener("click", () => {
        jumpTo(zObj.x, zObj.z, { cameraYaw: zObj.yaw, distance: zObj.dist });
      });
      landmarkChips.appendChild(btn);
    }
  }

  function jumpTo(x, z, opts = {}) {
    if (!world) return;
    controller.clearWalkTarget();
    renderer.clearCameraFocus();
    velX = 0;
    velZ = 0;
    currentSpeed = 0;
    currentGait = "idle";
    previewPoseActive = false;
    avatar.resetMotion();
    const res = world.resolveCollision(x, z);
    walker.position.set(res.x, world.getTerrainHeight(res.x, res.z), res.z);
    currentWaterDepth = world.getWaterDepthAt ? world.getWaterDepthAt(res.x, res.z) : 0;
    if (opts.facingYaw !== undefined) walker.rotation.y = opts.facingYaw;
    if (opts.cameraMode) {
      renderer.setCameraMode(opts.cameraMode);
      btnCamera.textContent = renderer.cameraMode === "isometric" ? "Iso" : "Follow";
    }
    if (opts.distance !== undefined) {
      if (renderer.cameraMode === "isometric") renderer.isoDistance = opts.distance;
      else renderer.followDistance = opts.distance;
    }
    if (opts.cameraYaw !== undefined) {
      renderer.cameraYaw = opts.cameraYaw;
    } else if (renderer.cameraMode === "third_person" && opts.facingYaw !== undefined) {
      renderer.cameraYaw = opts.facingYaw + Math.PI;
    }
    if (opts.cameraPitch !== undefined) {
      renderer.cameraPitch = Math.max(MIN_CAMERA_PITCH, Math.min(MAX_CAMERA_PITCH, opts.cameraPitch));
    }
    if (opts.timeOfDay !== undefined) {
      timeOfDay = Math.max(0, Math.min(1, opts.timeOfDay));
      timeSlider.value = String(timeOfDay);
      timeText.textContent = timeLabel(timeOfDay);
    }
    const zInfo = world.getZoneAt(res.x, res.z);
    zoneLabel.textContent = zInfo.label;
    renderer.update(0.016, walker.position, walker.rotation.y, timeOfDay, zInfo.id, true);
  }

  function mountRecipe(recipe, cameraOpts = {}) {
    if (world) world.dispose();
    activeRecipe = recipe;
    world = buildWorldTerrain(renderer.scene, recipe);
    renderer.setTerrainMesh(world.terrainMesh);
    renderer.setTerrainHeightFn(world.getTerrainHeight);
    renderer.setAtmosphereProfile(recipe.atmosphere);

    locationSelect.value = recipe.placeSlug;
    minimapLabel.textContent = recipe.placeName;
    minimap.bake(world.minimapData);
    renderLandmarkChips(recipe);

    const z0 = (recipe.zones && recipe.zones[0]) || { x: -12, z: -6, yaw: 0.62, dist: 38 };
    jumpTo(
      cameraOpts.x ?? z0.x,
      cameraOpts.z ?? z0.z,
      {
        cameraMode: cameraOpts.cameraMode ?? "isometric",
        distance: cameraOpts.distance ?? z0.dist ?? 38,
        cameraYaw: cameraOpts.cameraYaw ?? z0.yaw ?? 0.62,
        timeOfDay: cameraOpts.timeOfDay ?? timeOfDay,
        facingYaw: cameraOpts.facingYaw,
      }
    );
  }

  function loadLocation(slug, cameraOpts = {}) {
    mountRecipe(getLocationRecipe(slug), cameraOpts);
  }

  function loadStop(key, cameraOpts = {}) {
    mountRecipe(getStopRecipe(key), cameraOpts);
  }

  locationSelect.addEventListener("change", () => loadLocation(locationSelect.value));

  timeSlider.addEventListener("input", () => {
    timeOfDay = parseFloat(timeSlider.value);
    timeText.textContent = timeLabel(timeOfDay);
  });

  postureSelect?.addEventListener("change", () => setPosture(postureSelect.value));
  btnBowlFill?.addEventListener("click", () => {
    avatar.setBowlFilled(!avatar.isBowlFilled());
    syncBowlButton();
  });

  btnRole?.addEventListener("click", () => toggleRole());

  btnCamera.addEventListener("click", () => {
    const m = renderer.toggleCameraMode();
    if (m === "third_person") renderer.cameraYaw = walker.rotation.y + Math.PI;
    btnCamera.textContent = m === "isometric" ? "Iso" : "Follow";
  });

  // Read-only debug & automated visual-inspection hook (`make inspect`)
  window.__TERRAIN_DEBUG__ = {
    ready: true,
    listLocations: () => WALK_PATH_LOCATIONS.map((l) => ({ placeSlug: l.placeSlug, placeName: l.placeName, archetypeId: l.archetypeId })),
    listBiomes: () => Object.values(TERRAIN_ARCHETYPES).map((a) => ({ id: a.id, label: a.label, flagshipStop: FLAGSHIP_BIOME_STOPS[a.id] })),
    listPostures: () => POSTURE_LIST.map((p) => ({ ...p })),
    loadLocation,
    loadStop,
    jumpTo,
    setRole,
    setPosture,
    setAvatarPose: (poseOpts) => {
      if (!poseOpts) {
        previewPoseActive = false;
        avatar.resetMotion();
        return;
      }
      previewPoseActive = true;
      avatar.setPreviewPose(poseOpts);
    },
    orbit: (yaw) => { renderer.cameraYaw = yaw; },
    getState: () => {
      const p = walker.position;
      return {
        ready: Boolean(world && avatar.isReady()),
        frameCount,
        stopOrder: activeRecipe?.order ?? 0,
        placeSlug: activeRecipe?.placeSlug ?? "",
        placeName: activeRecipe?.placeName ?? "",
        archetypeId: activeRecipe?.archetypeId ?? "",
        zone: world ? world.getZoneAt(p.x, p.z).id : "",
        role: avatar.getRole(),
        posture: avatar.getPosture(),
        speed: Number(currentSpeed.toFixed(2)),
        gait: currentGait,
        waterDepth: Number(currentWaterDepth.toFixed(3)),
        cameraMode: renderer.cameraMode,
        cameraYaw: Number(renderer.cameraYaw.toFixed(3)),
        cameraPitchDeg: Number(THREE.MathUtils.radToDeg(renderer.cameraPitch).toFixed(1)),
        isoDistance: Number(renderer.isoDistance.toFixed(1)),
        cameraFocus: renderer.cameraFocus
          ? { x: Number(renderer.cameraFocus.x.toFixed(2)), z: Number(renderer.cameraFocus.z.toFixed(2)) }
          : null,
        timeOfDay: Number(timeOfDay.toFixed(2)),
        x: Number(p.x.toFixed(2)),
        y: Number(p.y.toFixed(3)),
        z: Number(p.z.toFixed(2)),
        groundY: world ? Number(world.getTerrainHeight(p.x, p.z).toFixed(3)) : 0,
        canvasWidth: canvas.width,
        canvasHeight: canvas.height,
      };
    },
  };

  // Honor URL query deep-links (?location=uruvela | ?stop=10 | ?role=nun)
  const qLocation = params.get("location");
  const qStop = params.get("stop");
  if (qLocation) loadLocation(qLocation, { timeOfDay: 0.34 });
  else if (qStop) loadStop(qStop, { timeOfDay: 0.34 });
  else loadLocation("savatthi", { timeOfDay: 0.34 });

  let last = performance.now();
  let elapsed = 0;
  function tick(now) {
    requestAnimationFrame(tick);
    const dt = Math.min(0.05, Math.max(0.001, (now - last) / 1000));
    last = now;
    elapsed += dt;
    frameCount += 1;

    if (!world || !activeRecipe) return;

    const orbit = controller.getOrbitDelta(dt);
    if (orbit !== 0) renderer.orbit(orbit);

    const move = controller.getMovementInput(renderer.cameraYaw, walker.position.x, walker.position.z);
    const hasInput = Math.abs(move.dx) > 0.01 || Math.abs(move.dz) > 0.01;
    let targetVx = 0;
    let targetVz = 0;
    if (hasInput) {
      previewPoseActive = false;
      renderer.clearCameraFocus();
      const curPosture = avatar.getPosture();
      if (curPosture !== "stand" && (curPosture !== "alms" || move.fast)) {
        setPosture("stand");
      }
      const baseSpeed = move.fast ? 9.6 : 4.2;
      const arriveScale = Number.isFinite(move.targetDist) ? Math.min(1, Math.max(0.28, move.targetDist / 1.4)) : 1;
      const targetSpeed = baseSpeed * arriveScale;
      targetVx = move.dx * targetSpeed;
      targetVz = move.dz * targetSpeed;
    }

    const rate = hasInput ? 12 : 14;
    const blend = 1 - Math.exp(-rate * dt);
    velX += (targetVx - velX) * blend;
    velZ += (targetVz - velZ) * blend;
    if (!hasInput && Math.hypot(velX, velZ) < 0.04) {
      velX = 0;
      velZ = 0;
    }

    const prevX = walker.position.x;
    const prevZ = walker.position.z;
    const prevYaw = walker.rotation.y;
    const res = world.resolveCollision(prevX + velX * dt, prevZ + velZ * dt);
    const actualDist = Math.hypot(res.x - prevX, res.z - prevZ);
    const actualSpeed = dt > 1e-4 ? actualDist / dt : 0;
    currentSpeed = actualSpeed;
    walker.position.set(res.x, world.getTerrainHeight(res.x, res.z), res.z);

    let turnRate = 0;
    if (actualSpeed > 0.08) {
      const targetYaw = Math.atan2(velX, velZ);
      let diff = targetYaw - prevYaw;
      while (diff > Math.PI) diff -= Math.PI * 2;
      while (diff < -Math.PI) diff += Math.PI * 2;
      const stepYaw = diff * (1 - Math.exp(-10 * dt));
      walker.rotation.y = prevYaw + stepYaw;
      turnRate = dt > 1e-4 ? stepYaw / dt : 0;
    }

    // Sample local terrain slope & curved-surface lying footprint under avatar
    const sinY = Math.sin(walker.rotation.y);
    const cosY = Math.cos(walker.rotation.y);
    const sampleD = 0.35;
    const hFront = world.getTerrainHeight(res.x + sinY * sampleD, res.z + cosY * sampleD);
    const hBack = world.getTerrainHeight(res.x - sinY * sampleD, res.z - cosY * sampleD);
    const hLeft = world.getTerrainHeight(res.x + cosY * sampleD, res.z - sinY * sampleD);
    const hRight = world.getTerrainHeight(res.x - cosY * sampleD, res.z + sinY * sampleD);
    const slopePitch = Math.atan2(hFront - hBack, sampleD * 2);
    const slopeRoll = Math.atan2(hRight - hLeft, sampleD * 2);

    // 5-point longitudinal + flank least-squares plane & curvature fit for lying postures
    const zPts = [-0.72, -0.36, 0.0, 0.42, 0.82];
    let sumZ = 0, sumH = 0, sumZZ = 0, sumZH = 0;
    const hPts = [0, 0, 0, 0, 0];
    for (let i = 0; i < 5; i++) {
      const zp = zPts[i];
      const hp = world.getTerrainHeight(res.x + sinY * zp, res.z + cosY * zp);
      hPts[i] = hp;
      sumZ += zp;
      sumH += hp;
      sumZZ += zp * zp;
      sumZH += zp * hp;
    }
    const nPts = 5;
    const meanZ = sumZ / nPts;
    const meanH = sumH / nPts;
    const denom = sumZZ - nPts * meanZ * meanZ;
    const slopeZ = denom > 1e-6 ? (sumZH - nPts * meanZ * meanH) / denom : 0;
    const liePitch = Math.atan(slopeZ);
    const lieGroundOffset = (meanH - slopeZ * meanZ) - walker.position.y;
    // Convexity under torso relative to head-to-feet chord (+ = crest under back, - = hollow/bowl)
    const chordMidH = 0.5 * (hPts[0] + hPts[4]);
    const midAvgH = (hPts[1] + hPts[2] + hPts[3]) / 3;
    const lieCurveDelta = midAvgH - chordMidH;
    const lieRoll = Math.atan2(hRight - hLeft, sampleD * 2);
    currentWaterDepth = world.getWaterDepthAt ? world.getWaterDepthAt(res.x, res.z) : 0;

    currentGait =
      actualSpeed >= 6.8
        ? "run"
        : move.fast && actualSpeed > 4.6
          ? "hurry"
          : actualSpeed >= 0.15
            ? "walk"
            : avatar.getPosture() === "stand"
              ? "idle"
              : avatar.getPosture();

    if (!previewPoseActive) {
      avatar.update({
        dt,
        elapsed,
        distanceDelta: actualDist,
        speed: actualSpeed,
        hurry: move.fast,
        turnRate,
        slopePitch,
        slopeRoll,
        liePitch,
        lieRoll,
        lieGroundOffset,
        lieCurveDelta,
        waterDepth: currentWaterDepth,
      });
    }

    if (marker.material.opacity > 0) {
      marker.material.opacity = Math.max(0, marker.material.opacity - dt * 1.15);
    }

    const zInfo = world.getZoneAt(walker.position.x, walker.position.z);
    zoneLabel.textContent = zInfo.label;

    const baseContrast = (activeRecipe.atmosphere.dappleContrast ?? 0.85) * (0.82 + Math.sin(timeOfDay * Math.PI) * 0.22);
    world.update(elapsed, Math.min(1.05, baseContrast));
    renderer.update(dt, walker.position, walker.rotation.y, timeOfDay, zInfo.id, false);
    renderer.render();
    minimap.render(
      walker.position,
      walker.rotation.y,
      controller.walkTarget,
      renderer.cameraFocus,
      renderer.getGroundViewRect()
    );
    renderCompass(compassCanvas, renderer.cameraYaw);
    renderPitchDial(pitchCanvas, renderer.cameraPitch, renderer.getDefaultPitch(), MIN_CAMERA_PITCH, MAX_CAMERA_PITCH);
  }

  requestAnimationFrame(tick);
}

boot();
