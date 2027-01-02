/**
 * Three.js Pose Studio viewport: neutral warm/cool/rim studio lighting, flat y = 0.000
 * floor, toggleable reference grid, and spherical orbit/pan/zoom camera controls.
 */
import * as THREE from "three";

export function createStudioScene(canvas) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#1f1d19");

  const camera = new THREE.PerspectiveCamera(36, 1, 0.05, 80);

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

  const floor = new THREE.Mesh(
    new THREE.CircleGeometry(4.5, 48),
    new THREE.MeshStandardMaterial({ color: "#3e372e", roughness: 0.92, metalness: 0.0 })
  );
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = 0.0;
  floor.receiveShadow = true;
  scene.add(floor);

  const grid = new THREE.GridHelper(6, 24, "#b89052", "#4e4437");
  grid.position.y = 0.002;
  scene.add(grid);

  const camState = { yaw: 0.52, pitch: 0.24, dist: 2.35, targetY: 0.94 };

  function updateCamera() {
    const cx = Math.sin(camState.yaw) * Math.cos(camState.pitch) * camState.dist;
    const cy = camState.targetY + Math.sin(camState.pitch) * camState.dist;
    const cz = Math.cos(camState.yaw) * Math.cos(camState.pitch) * camState.dist;
    camera.position.set(cx, Math.max(0.06, cy), cz);
    camera.lookAt(0, camState.targetY, 0);
  }

  function resetCameraForPosture(pid) {
    if (pid === "lie_back" || pid === "lie_side") {
      Object.assign(camState, { targetY: 0.16, dist: 2.65, pitch: 0.42, yaw: 0.85 });
    } else if (pid === "sit_chair") {
      Object.assign(camState, { targetY: 0.66, dist: 2.05, pitch: 0.18, yaw: 0.95 });
    } else if (pid === "sit_meditate" || pid === "sit_rest" || pid === "kneel_bow") {
      Object.assign(camState, { targetY: 0.46, dist: 2.05, pitch: 0.25, yaw: 0.65 });
    } else if (pid === "alms") {
      Object.assign(camState, { targetY: 0.98, dist: 1.65, pitch: 0.22, yaw: 0.58 });
    } else {
      Object.assign(camState, { targetY: 0.92, dist: 2.35, pitch: 0.16, yaw: 0.48 });
    }
    updateCamera();
  }

  let dragging = false;
  let lastX = 0;
  let lastY = 0;
  let panMode = false;

  const onContextMenu = (e) => e.preventDefault();
  const onPointerDown = (e) => {
    dragging = true;
    panMode = e.shiftKey || e.button === 1;
    lastX = e.clientX;
    lastY = e.clientY;
    canvas.setPointerCapture(e.pointerId);
  };
  const onPointerMove = (e) => {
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
  };
  const onPointerUp = (e) => {
    dragging = false;
    canvas.releasePointerCapture(e.pointerId);
  };
  const onWheel = (e) => {
    e.preventDefault();
    camState.dist = Math.max(0.65, Math.min(6.0, camState.dist + e.deltaY * 0.0018));
    updateCamera();
  };
  const handleResize = () => {
    const w = window.innerWidth;
    const h = window.innerHeight;
    renderer.setSize(w, h, false);
    camera.aspect = w / Math.max(1, h);
    camera.updateProjectionMatrix();
  };

  canvas.addEventListener("contextmenu", onContextMenu);
  canvas.addEventListener("pointerdown", onPointerDown);
  canvas.addEventListener("pointermove", onPointerMove);
  canvas.addEventListener("pointerup", onPointerUp);
  canvas.addEventListener("wheel", onWheel, { passive: false });
  window.addEventListener("resize", handleResize);
  handleResize();

  return {
    scene,
    camera,
    resetCameraForPosture,
    toggleGrid: () => { grid.visible = !grid.visible; },
    render: () => renderer.render(scene, camera),
    dispose: () => {
      canvas.removeEventListener("contextmenu", onContextMenu);
      canvas.removeEventListener("pointerdown", onPointerDown);
      canvas.removeEventListener("pointermove", onPointerMove);
      canvas.removeEventListener("pointerup", onPointerUp);
      canvas.removeEventListener("wheel", onWheel);
      window.removeEventListener("resize", handleResize);
      floor.geometry.dispose();
      floor.material.dispose();
      renderer.dispose();
    },
  };
}
