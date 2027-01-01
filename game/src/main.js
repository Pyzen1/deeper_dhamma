/**
 * Multi-biome Ancient India terrain explorer for Pāṭipada (760x760 world).
 * Single clean selector lists all 45 unique canonical locations from buddha_map.db,
 * grouped by their 8 physiographic terrain regions.
 */
import * as THREE from "three";
import { GameController } from "./engine/controller.js";
import { GameRenderer, MIN_CAMERA_PITCH, MAX_CAMERA_PITCH } from "./engine/renderer.js";
import { buildWorldTerrain } from "./engine/terrain.js";
import { Minimap, renderCompass, renderPitchDial } from "./engine/minimap.js";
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
  const btnCamera = document.getElementById("btn-camera");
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

  // Human-scale (1.75m) saffron-robed monk/nun reference figure
  const walker = new THREE.Group();
  const shadow = new THREE.Mesh(
    new THREE.CircleGeometry(0.68, 22),
    new THREE.MeshBasicMaterial({ color: 0x0e0905, transparent: true, opacity: 0.34, depthWrite: false })
  );
  shadow.rotation.x = -Math.PI / 2;
  shadow.position.y = 0.04;
  const robeMat = new THREE.MeshStandardMaterial({ color: "#b86424", roughness: 0.88 });
  const skinMat = new THREE.MeshStandardMaterial({ color: "#b47c54", roughness: 0.78 });
  const cloak = new THREE.Mesh(new THREE.CylinderGeometry(0.22, 0.39, 1.44, 12), robeMat);
  cloak.position.y = 0.74;
  cloak.castShadow = true;
  const head = new THREE.Mesh(new THREE.SphereGeometry(0.19, 14, 12), skinMat);
  head.position.y = 1.62;
  head.castShadow = true;
  walker.add(shadow, cloak, head);
  walker.rotation.y = Math.PI * 0.5;
  renderer.scene.add(walker);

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
    onZoom: (d) => renderer.zoom(d),
    onToggleCamera: () => {
      const m = renderer.toggleCameraMode();
      if (m === "third_person") renderer.cameraYaw = walker.rotation.y + Math.PI;
      btnCamera.textContent = m === "isometric" ? "Iso" : "Follow";
    },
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
    const res = world.resolveCollision(x, z);
    walker.position.set(res.x, world.getTerrainHeight(res.x, res.z), res.z);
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
    loadLocation,
    loadStop,
    jumpTo,
    orbit: (yaw) => { renderer.cameraYaw = yaw; },
    getState: () => {
      const p = walker.position;
      return {
        ready: Boolean(world),
        frameCount,
        stopOrder: activeRecipe?.order ?? 0,
        placeSlug: activeRecipe?.placeSlug ?? "",
        placeName: activeRecipe?.placeName ?? "",
        archetypeId: activeRecipe?.archetypeId ?? "",
        zone: world ? world.getZoneAt(p.x, p.z).id : "",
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

  // Honor URL query deep-links (?location=uruvela | ?stop=10)
  const params = new URLSearchParams(window.location.search);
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
    if (Math.abs(move.dx) > 0.01 || Math.abs(move.dz) > 0.01) {
      renderer.clearCameraFocus();
      const speed = move.fast ? 15.0 : 8.5;
      const res = world.resolveCollision(
        walker.position.x + move.dx * speed * dt,
        walker.position.z + move.dz * speed * dt
      );
      walker.position.set(res.x, world.getTerrainHeight(res.x, res.z), res.z);
      const targetYaw = Math.atan2(move.dx, move.dz);
      let diff = targetYaw - walker.rotation.y;
      while (diff > Math.PI) diff -= Math.PI * 2;
      while (diff < -Math.PI) diff += Math.PI * 2;
      walker.rotation.y += diff * Math.min(1, dt * 10);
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
