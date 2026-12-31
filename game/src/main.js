/**
 * Minimal terrain inspection sandbox for Pāṭipada (expanded 760x760 Ancient India world).
 * Clean slate: zero scenarios, zero dialogue — cohesive terrain, water, flora, fauna & lighting.
 */
import * as THREE from "three";
import { GameController } from "./engine/controller.js";
import { GameRenderer } from "./engine/renderer.js";
import { buildWorldTerrain, getZoneAt } from "./engine/terrain.js";

const BIOME_JUMPS = {
  jetavana: { x: -49.0, z: -14.0, yaw: 0.62, dist: 34 },
  savatthi: { x: -4.0, z: -24.0, yaw: 0.46, dist: 38 },
  riverbank: { x: 49.5, z: 13.5, yaw: 1.15, dist: 38 },
  andhavana: { x: -34.0, z: 44.0, yaw: 0.58, dist: 36 },
};

function timeLabel(t) {
  if (t < 0.22) return "Dawn";
  if (t < 0.45) return "Morning";
  if (t < 0.62) return "Noon";
  if (t < 0.84) return "Afternoon";
  return "Dusk";
}

function boot() {
  const canvas = document.getElementById("canvas");
  const zoneLabel = document.getElementById("zone-label");
  const timeText = document.getElementById("time-label");
  const timeSlider = document.getElementById("time-slider");
  const btnCamera = document.getElementById("btn-camera");
  const jumpButtons = Array.from(document.querySelectorAll("[data-jump]"));

  const renderer = new GameRenderer(canvas, "isometric");
  const world = buildWorldTerrain(renderer.scene);
  renderer.setTerrainMesh(world.terrainMesh);

  // Subtle human-scale (1.75m) saffron-robed monk/nun reference figure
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
  walker.position.set(-49.0, world.getTerrainHeight(-49.0, -14.0), -14.0);
  walker.rotation.y = Math.PI * 0.5;
  renderer.scene.add(walker);

  // Soft click-to-walk destination ring
  const marker = new THREE.Mesh(
    new THREE.RingGeometry(0.35, 0.52, 24),
    new THREE.MeshBasicMaterial({ color: 0xf4dca0, transparent: true, opacity: 0, side: THREE.DoubleSide, depthWrite: false })
  );
  marker.rotation.x = -Math.PI / 2;
  renderer.scene.add(marker);

  let timeOfDay = parseFloat(timeSlider.value);
  let frameCount = 0;

  const controller = new GameController(canvas, {
    screenToGround: (x, y) => renderer.screenToGround(x, y),
    onWalkMarker: (x, z) => {
      marker.position.set(x, world.getTerrainHeight(x, z) + 0.07, z);
      marker.material.opacity = 0.78;
    },
    onOrbit: (d) => renderer.orbit(d),
    onZoom: (d) => renderer.zoom(d),
    onToggleCamera: () => {
      const m = renderer.toggleCameraMode();
      if (m === "third_person") renderer.cameraYaw = walker.rotation.y + Math.PI;
      btnCamera.textContent = m === "isometric" ? "Iso" : "Follow";
    },
  });

  function jumpTo(x, z, opts = {}) {
    controller.clearWalkTarget();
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
    const zInfo = getZoneAt(res.x, res.z);
    zoneLabel.textContent = zInfo.label;
    renderer.update(0.016, walker.position, walker.rotation.y, timeOfDay, zInfo.id, true);
  }

  timeSlider.addEventListener("input", () => {
    timeOfDay = parseFloat(timeSlider.value);
    timeText.textContent = timeLabel(timeOfDay);
  });

  btnCamera.addEventListener("click", () => {
    const m = renderer.toggleCameraMode();
    if (m === "third_person") renderer.cameraYaw = walker.rotation.y + Math.PI;
    btnCamera.textContent = m === "isometric" ? "Iso" : "Follow";
  });

  jumpButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = BIOME_JUMPS[btn.dataset.jump];
      if (target) jumpTo(target.x, target.z, { cameraYaw: target.yaw, distance: target.dist });
    });
  });

  // Read-only debug & automated visual-inspection hook (`make inspect`)
  window.__TERRAIN_DEBUG__ = {
    ready: true,
    getState: () => {
      const p = walker.position;
      return {
        ready: true,
        frameCount,
        zone: getZoneAt(p.x, p.z).id,
        cameraMode: renderer.cameraMode,
        isoDistance: Number(renderer.isoDistance.toFixed(1)),
        timeOfDay: Number(timeOfDay.toFixed(2)),
        x: Number(p.x.toFixed(2)),
        y: Number(p.y.toFixed(3)),
        z: Number(p.z.toFixed(2)),
        groundY: Number(world.getTerrainHeight(p.x, p.z).toFixed(3)),
        canvasWidth: canvas.width,
        canvasHeight: canvas.height,
      };
    },
    jumpTo,
  };

  // Snap initial camera cleanly over Jetavana Grove & Lotus Tank
  jumpTo(-49.0, -14.0, { cameraMode: "isometric", distance: 34, cameraYaw: 0.62, timeOfDay: 0.34 });

  let last = performance.now();
  let elapsed = 0;
  function tick(now) {
    requestAnimationFrame(tick);
    const dt = Math.min(0.05, Math.max(0.001, (now - last) / 1000));
    last = now;
    elapsed += dt;
    frameCount += 1;

    const orbit = controller.getOrbitDelta(dt);
    if (orbit !== 0) renderer.orbit(orbit);

    const move = controller.getMovementInput(renderer.cameraYaw, walker.position.x, walker.position.z);
    if (Math.abs(move.dx) > 0.01 || Math.abs(move.dz) > 0.01) {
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

    const zInfo = getZoneAt(walker.position.x, walker.position.z);
    zoneLabel.textContent = zInfo.label;

    const baseContrast = 0.72 + Math.sin(timeOfDay * Math.PI) * 0.25 + (zInfo.id === "andhavana" ? 0.16 : 0.0);
    world.update(elapsed, Math.min(1.05, baseContrast));
    renderer.update(dt, walker.position, walker.rotation.y, timeOfDay, zInfo.id, false);
    renderer.render();
  }

  requestAnimationFrame(tick);
}

boot();
