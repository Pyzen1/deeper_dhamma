/**
 * Multi-biome Ancient India terrain explorer for The Awakened One: Path of the Buddha (760x760 world).
 * Single clean selector lists all 45 unique canonical locations from buddha_map.db,
 * grouped by their 8 physiographic terrain regions.
 */
import * as THREE from "three";
import { GameController } from "./engine/controller.js";
import { GameRenderer, MIN_CAMERA_PITCH, MAX_CAMERA_PITCH, DEFAULT_FOLLOW_DISTANCE } from "./engine/renderer.js";
import { buildWorldTerrain } from "./engine/terrain/index.js";
import { Minimap, renderCompass, renderPitchDial } from "./engine/minimap.js";
import { createMonasticAvatar, POSTURE_LIST } from "./engine/avatar/index.js";
import { createWalker } from "./engine/walker.js";
import { createSoundscape } from "./engine/audio.js";
import { createTerrainHud } from "./ui/hud.js";
import {
  detectHardwareQuality,
  loadQualityPreference,
  saveQualityPreference,
  resolveQuality,
  normalizeQualityMode,
} from "./engine/quality.js";
import {
  TERRAIN_ARCHETYPES,
  FLAGSHIP_BIOME_STOPS,
  WALK_PATH_LOCATIONS,
  getLocationRecipe,
  getStopRecipe,
} from "./data/walk_path_recipes.js";

function boot() {
  const canvas = document.getElementById("canvas");
  const minimapCanvas = document.getElementById("minimap");
  const btnCompass = document.getElementById("btn-compass");
  const compassCanvas = document.getElementById("compass");
  const btnPitch = document.getElementById("btn-pitch");
  const pitchCanvas = document.getElementById("pitch-dial");

  const params = new URLSearchParams(window.location.search);
  const qRoleRaw = (params.get("role") || "").toLowerCase();
  const initialRole = qRoleRaw === "nun" || qRoleRaw === "bhikkhuni" ? "bhikkhuni" : "bhikkhu";
  const qPostureRaw = (params.get("posture") || "").toLowerCase();
  const initialPosture = POSTURE_LIST.some((p) => p.id === qPostureRaw) ? qPostureRaw : "stand";
  const qMute = params.get("mute");
  const initialMuted = qMute === "1" || qMute === "true" ? true : qMute === "0" ? false : null;
  const soundscape = createSoundscape({ initialMuted });

  const unlockAudioOnce = () => {
    soundscape.unlock();
    window.removeEventListener("pointerdown", unlockAudioOnce);
    window.removeEventListener("keydown", unlockAudioOnce);
  };
  window.addEventListener("pointerdown", unlockAudioOnce, { passive: true });
  window.addEventListener("keydown", unlockAudioOnce, { passive: true });

  const renderer = new GameRenderer(canvas, "third_person");
  const detectedQuality = detectHardwareQuality(renderer.renderer.getContext());
  const qQualityRaw = params.get("quality");
  const initialQualityMode = qQualityRaw ? normalizeQualityMode(qQualityRaw) : loadQualityPreference();
  let qualityState = resolveQuality(initialQualityMode, detectedQuality);
  renderer.applyQuality(qualityState.profile);

  const avatar = createMonasticAvatar({ role: initialRole, posture: initialPosture });
  avatar.group.rotation.y = Math.PI * 0.5;
  renderer.scene.add(avatar.group);

  const marker = new THREE.Mesh(
    new THREE.RingGeometry(0.35, 0.52, 24),
    new THREE.MeshBasicMaterial({ color: 0xf4dca0, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false })
  );
  marker.rotation.x = -Math.PI / 2;
  renderer.scene.add(marker);

  let world = null;
  let activeRecipe = null;
  let frameCount = 0;

  const syncAvatarHud = () => hud.syncBowlAndStudioLink(avatar.getRole(), avatar.getPosture(), avatar.isBowlFilled());

  function setRole(roleName) {
    avatar.setRole(roleName);
    hud.setRoleLabel(avatar.getLabel());
    syncAvatarHud();
  }

  function toggleRole() {
    avatar.toggleRole();
    hud.setRoleLabel(avatar.getLabel());
    syncAvatarHud();
  }

  function applyPostureResult(active) {
    hud.setPostureValue(active);
    if (active !== "stand" && active !== "alms") {
      walker.stopMotion(active);
    }
    if (active === "sit_meditate" || active === "anjali" || active === "kneel_bow") {
      soundscape.playGong(220, 0.052);
    }
    syncAvatarHud();
    return active;
  }

  function toggleAudio() {
    const muted = soundscape.toggleMute();
    hud.setAudioMuted(muted);
    return muted;
  }

  const setPosture = (postureId) => applyPostureResult(avatar.setPosture(postureId));
  const cyclePosture = () => applyPostureResult(avatar.cyclePosture());

  function toggleCamera() {
    const m = renderer.toggleCameraMode();
    if (m === "third_person") renderer.cameraYaw = avatar.group.rotation.y + Math.PI;
    hud.setCameraLabel(m);
  }

  const hud = createTerrainHud({
    archetypes: TERRAIN_ARCHETYPES,
    locations: WALK_PATH_LOCATIONS,
    postureList: POSTURE_LIST,
    initialPosture,
    onSelectLocation: (slug) => loadLocation(slug),
    onTimeChange: (t) => { timeOfDay = t; },
    onSelectPosture: (pid) => setPosture(pid),
    onToggleBowlFill: () => {
      avatar.setBowlFilled(!avatar.isBowlFilled());
      syncAvatarHud();
    },
    onToggleRole: toggleRole,
    onToggleCamera: toggleCamera,
    onToggleAudio: toggleAudio,
    onJumpLandmark: (zObj) =>
      jumpTo(zObj.x, zObj.z, {
        cameraYaw: zObj.yaw,
        distance: renderer.cameraMode === "isometric" ? zObj.dist : undefined,
      }),
    qualityState,
    onSelectQuality: (mode) => setQuality(mode, true),
  });

  function setQuality(mode, persist = true) {
    const chosen = persist ? saveQualityPreference(mode) : normalizeQualityMode(mode);
    qualityState = resolveQuality(chosen, detectedQuality);
    hud.setQualityMode(qualityState.mode);
    renderer.applyQuality(qualityState.profile);
    if (activeRecipe) {
      const p = avatar.group.position;
      const savedOpts = {
        x: p.x,
        z: p.z,
        cameraMode: renderer.cameraMode,
        distance: renderer.cameraMode === "isometric" ? renderer.isoDistance : renderer.followDistance,
        cameraYaw: renderer.cameraYaw,
        cameraPitch: renderer.cameraPitch,
        timeOfDay,
        facingYaw: avatar.group.rotation.y,
      };
      mountRecipe(activeRecipe, savedOpts);
    }
    return { mode: qualityState.mode, effective: qualityState.profile.id, detected: qualityState.detectedId };
  }

  let timeOfDay = hud.getInitialTimeOfDay();
  hud.setRoleLabel(avatar.getLabel());
  hud.setCameraLabel(renderer.cameraMode);
  hud.setAudioMuted(soundscape.getState().muted);
  syncAvatarHud();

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
    onOrbit: (dYaw, dPitch = 0, centerOnAvatar = false) => renderer.orbit(dYaw, dPitch, { centerOnAvatar }),
    onPan: (dx, dy) => renderer.panScreen(dx, dy),
    onZoom: (d) => renderer.zoom(d),
    onToggleCamera: toggleCamera,
    onToggleRole: toggleRole,
    onCyclePosture: cyclePosture,
    onToggleAudio: toggleAudio,
  });

  const walker = createWalker({
    avatar,
    controller,
    renderer,
    onPostureAutoStand: () => setPosture("stand"),
  });

  function jumpTo(x, z, opts = {}) {
    if (!world) return;
    const res = walker.jumpTo(world, x, z, opts);
    if (opts.cameraMode) hud.setCameraLabel(renderer.cameraMode);
    if (opts.timeOfDay !== undefined) {
      timeOfDay = Math.max(0, Math.min(1, opts.timeOfDay));
      hud.setTimeOfDay(timeOfDay);
    }
    const zInfo = world.getZoneAt(res.x, res.z);
    hud.setZoneLabel(zInfo.label);
    renderer.update(0.016, avatar.group.position, avatar.group.rotation.y, timeOfDay, zInfo.id, true);
  }

  function mountRecipe(recipe, cameraOpts = {}) {
    if (world) world.dispose();
    activeRecipe = recipe;
    world = buildWorldTerrain(renderer.scene, recipe, qualityState.profile);
    renderer.setTerrainMesh(world.terrainMesh);
    renderer.setCameraOccluders(world.cameraOccluders || []);
    renderer.setTerrainHeightFn(world.getTerrainHeight);
    renderer.setAtmosphereProfile(recipe.atmosphere);

    hud.setLocation(recipe);
    minimap.bake(world.minimapData);
    soundscape.setLocation(recipe);

    const z0 = (recipe.zones && recipe.zones[0]) || { x: -12, z: -6, yaw: 0.62, dist: 38 };
    const startPos = world.startPosition || { x: z0.x, z: z0.z };
    const targetMode = cameraOpts.cameraMode ?? renderer.cameraMode;
    const targetDist =
      cameraOpts.distance ?? (targetMode === "isometric" ? (z0.dist ?? 38) : DEFAULT_FOLLOW_DISTANCE);
    jumpTo(
      cameraOpts.x ?? startPos.x,
      cameraOpts.z ?? startPos.z,
      {
        cameraMode: targetMode,
        distance: targetDist,
        cameraYaw: cameraOpts.cameraYaw ?? z0.yaw ?? 0.62,
        cameraPitch: cameraOpts.cameraPitch,
        timeOfDay: cameraOpts.timeOfDay ?? timeOfDay,
        facingYaw: cameraOpts.facingYaw,
      }
    );
  }

  const loadLocation = (slug, cameraOpts = {}) => mountRecipe(getLocationRecipe(slug), cameraOpts);
  const loadStop = (key, cameraOpts = {}) => mountRecipe(getStopRecipe(key), cameraOpts);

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
    setAvatarPose: (poseOpts) => walker.setPreviewPose(poseOpts),
    orbit: (yaw) => { renderer.cameraYaw = yaw; },
    getState: () => {
      const p = avatar.group.position;
      const m = walker.getMotionState();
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
        speed: m.speed,
        gait: m.gait,
        waterDepth: m.waterDepth,
        cameraMode: renderer.cameraMode,
        cameraOccluded: Boolean(renderer.lastOcclusionHit),
        cameraYaw: Number(renderer.cameraYaw.toFixed(3)),
        cameraPitchDeg: Number(THREE.MathUtils.radToDeg(renderer.cameraPitch).toFixed(1)),
        isoDistance: Number(renderer.isoDistance.toFixed(1)),
        followDistance: Number(renderer.followDistance.toFixed(2)),
        effectiveFollowDistance: Number((renderer.effectiveFollowDistance ?? renderer.followDistance).toFixed(2)),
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
    getQuality: () => ({
      mode: qualityState.mode,
      effective: qualityState.profile.id,
      detected: qualityState.detectedId,
    }),
    setQuality: (mode) => setQuality(mode, false),
    getRendererInfo: () => ({
      geometries: renderer.renderer.info.memory.geometries,
      textures: renderer.renderer.info.memory.textures,
      triangles: renderer.renderer.info.render.triangles,
      calls: renderer.renderer.info.render.calls,
    }),
    getFaunaPositions: () => (world && world.getFaunaPositions ? world.getFaunaPositions() : {}),
    checkStart: () => {
      if (!world || !activeRecipe) return null;
      const p = avatar.group.position;
      return {
        placeSlug: activeRecipe.placeSlug,
        z0: activeRecipe.zones?.[0] || null,
        startPosition: world.startPosition,
        clear: world.isPositionClear(p.x, p.z, 0.35),
        hits: world.getCollisionHits(p.x, p.z, 0.35),
        waterDepth: world.getWaterDepthAt(p.x, p.z),
        inMoat: world.isInMoat(p.x, p.z, 0.5),
        colliderCount: world.colliderCount,
      };
    },
    testMove: (x0, z0, x1, z1) => (world ? world.moveWithCollision(x0, z0, x1, z1) : null),
    getWaterDepthAt: (x, z) => (world ? world.getWaterDepthAt(x, z) : 0),
    toggleAudio,
    getAudioState: () => soundscape.getState(),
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

    const stepInfo = walker.step(world, dt, elapsed);

    if (marker.material.opacity > 0) {
      marker.material.opacity = Math.max(0, marker.material.opacity - dt * 1.15);
    }

    const pos = avatar.group.position;
    const zInfo = world.getZoneAt(pos.x, pos.z);
    hud.setZoneLabel(zInfo.label);

    const baseContrast = (activeRecipe.atmosphere.dappleContrast ?? 0.85) * (0.82 + Math.sin(timeOfDay * Math.PI) * 0.22);
    world.update(elapsed, Math.min(1.05, baseContrast), pos);
    soundscape.update({
      dt,
      elapsed,
      timeOfDay,
      zoneId: zInfo.id,
      x: pos.x,
      z: pos.z,
      distanceDelta: stepInfo?.distanceDelta ?? 0,
      speed: stepInfo?.speed ?? 0,
      waterDepth: stepInfo?.waterDepth ?? 0,
      waterSignedDist: world.getWaterSignedDistance ? world.getWaterSignedDistance(pos.x, pos.z) : 999,
      surfaceKind: world.getSurfaceKind ? world.getSurfaceKind(pos.x, pos.z) : "earth",
    });
    renderer.update(dt, pos, avatar.group.rotation.y, timeOfDay, zInfo.id, false);
    renderer.render();
    minimap.render(
      avatar.group.position,
      avatar.group.rotation.y,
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
