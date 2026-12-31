/**
 * Three.js renderer for Pāṭipada's expanded 760x760 Ancient India world:
 *   - Camera-following texel-snapped 2048x2048 shadow map (sharp, zero shimmer)
 *   - Horizon-matched gradient sky dome shader (radius 460)
 *   - Linear distance fog fading seamlessly before the 760x760 terrain edge
 *   - Direct sculpted terrain raycasting
 *   - Dual camera profiles: "isometric" (default) + "third_person" (follow)
 */
import * as THREE from "three";

export class GameRenderer {
  /**
   * @param {HTMLCanvasElement} canvas
   * @param {"isometric"|"third_person"} initialCameraMode
   */
  constructor(canvas, initialCameraMode = "isometric") {
    this.canvas = canvas;
    this.cameraMode = initialCameraMode;
    this.cameraYaw = 0.52;
    this.isoDistance = 34;
    this.followDistance = 13.5;

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color("#e8d4b2");
    this.scene.fog = new THREE.Fog("#e8d4b2", 95, 295);

    this.camera = new THREE.PerspectiveCamera(34, window.innerWidth / window.innerHeight, 0.5, 860);

    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setSize(window.innerWidth, window.innerHeight);
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.05;

    // Balanced sky-to-earth hemisphere fill (sunlit woodland contrast)
    this.hemiLight = new THREE.HemisphereLight("#dce8de", "#6b5842", 1.28);
    this.scene.add(this.hemiLight);

    // Primary camera-following directional sun
    this.sunLight = new THREE.DirectionalLight("#ffe0a4", 2.48);
    this.sunLight.castShadow = true;
    this.sunLight.shadow.mapSize.set(2048, 2048);
    this.sunLight.shadow.camera.near = 4;
    this.sunLight.shadow.camera.far = 320;
    this.sunLight.shadow.bias = -0.00018;
    this.sunLight.shadow.normalBias = 0.03;
    this._shadowSpan = 46;
    this._setShadowSpan(46);
    this.scene.add(this.sunLight, this.sunLight.target);

    // Cool subtle counter-rim fill
    this.fillLight = new THREE.DirectionalLight("#90b5bc", 0.55);
    this.fillLight.position.set(28, 30, 34);
    this.scene.add(this.fillLight);

    // Gradient sky dome (matched 1:1 to fog color at the horizon)
    this.skyUniforms = {
      uHorizonColor: { value: new THREE.Color("#e8d4b2") },
      uZenithColor: { value: new THREE.Color("#84a8be") },
      uSunColor: { value: new THREE.Color("#ffe3aa") },
      uSunDir: { value: new THREE.Vector3(-0.5, 0.7, -0.4).normalize() },
    };
    const skyMat = new THREE.ShaderMaterial({
      uniforms: this.skyUniforms,
      side: THREE.BackSide,
      depthWrite: false,
      fog: false,
      vertexShader: `
        varying vec3 vWorldDir;
        void main() {
          vWorldDir = normalize(position);
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: `
        uniform vec3 uHorizonColor;
        uniform vec3 uZenithColor;
        uniform vec3 uSunColor;
        uniform vec3 uSunDir;
        varying vec3 vWorldDir;
        void main() {
          float h = clamp(vWorldDir.y, 0.0, 1.0);
          vec3 col = mix(uHorizonColor, uZenithColor, pow(h, 0.54));
          float sunDot = max(dot(normalize(vWorldDir), normalize(uSunDir)), 0.0);
          col += uSunColor * (pow(sunDot, 10.0) * 0.22 + pow(sunDot, 80.0) * 0.42);
          gl_FragColor = vec4(col, 1.0);
        }
      `,
    });
    this.skyDome = new THREE.Mesh(new THREE.SphereGeometry(720, 32, 18), skyMat);
    this.scene.add(this.skyDome);

    this.raycaster = new THREE.Raycaster();
    this.groundPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
    /** @type {THREE.Object3D|null} */
    this.terrainMesh = null;
    this.pointerNdc = new THREE.Vector2();
    this.currentLookAt = new THREE.Vector3(-8, 0.8, -18);
    this.currentCamPos = new THREE.Vector3(10, 26, 8);
    this.forestBlend = 0;

    // Reusable colors
    this._dawnH = new THREE.Color("#e8c89e");
    this._noonH = new THREE.Color("#e4e1cc");
    this._duskH = new THREE.Color("#d59268");
    this._forestH = new THREE.Color("#4f6856");
    this._dawnZ = new THREE.Color("#8da8bc");
    this._noonZ = new THREE.Color("#6e9ab8");
    this._duskZ = new THREE.Color("#565770");
    this._dawnS = new THREE.Color("#ffd08a");
    this._noonS = new THREE.Color("#fff4dc");
    this._duskS = new THREE.Color("#e88a50");
    this._fogNear = 95;
    this._fogFar = 295;

    this._tmpH = new THREE.Color();
    this._tmpZ = new THREE.Color();
    this._tmpS = new THREE.Color();
    this._sunOffset = new THREE.Vector3(-38, 56, -28);
    this._sunRight = new THREE.Vector3();
    this._sunUp = new THREE.Vector3();

    window.addEventListener("resize", () => this.resize());
  }

  _setShadowSpan(n) {
    if (this._shadowSpan === n) return;
    this._shadowSpan = n;
    const k = this.sunLight.shadow.camera;
    k.left = -n;
    k.right = n;
    k.top = n;
    k.bottom = -n;
    k.updateProjectionMatrix();
  }

  /** @param {THREE.Object3D} mesh */
  setTerrainMesh(mesh) {
    this.terrainMesh = mesh;
  }

  /**
   * Adapts sky horizon/zenith colors, fog distances, and forest mist to the active biome.
   * @param {object} profile
   */
  setAtmosphereProfile(profile) {
    if (!profile) return;
    if (profile.horizonDawn) this._dawnH.set(profile.horizonDawn);
    if (profile.horizonNoon) this._noonH.set(profile.horizonNoon);
    if (profile.horizonDusk) this._duskH.set(profile.horizonDusk);
    if (profile.zenithNoon) this._noonZ.set(profile.zenithNoon);
    if (profile.forestTint) this._forestH.set(profile.forestTint);
    if (typeof profile.fogNear === "number") this._fogNear = profile.fogNear;
    if (typeof profile.fogFar === "number") this._fogFar = profile.fogFar;
  }

  resize() {
    const w = window.innerWidth;
    const h = window.innerHeight;
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  /** @param {"isometric"|"third_person"} mode */
  setCameraMode(mode) {
    this.cameraMode = mode === "third_person" ? "third_person" : "isometric";
    this.camera.fov = this.cameraMode === "third_person" ? 48 : 34;
    this.camera.updateProjectionMatrix();
  }

  toggleCameraMode() {
    this.setCameraMode(this.cameraMode === "isometric" ? "third_person" : "isometric");
    return this.cameraMode;
  }

  /** @param {number} deltaYaw */
  orbit(deltaYaw) {
    this.cameraYaw += deltaYaw;
  }

  /** @param {number} deltaZoom */
  zoom(deltaZoom) {
    if (this.cameraMode === "isometric") {
      const scale = Math.max(1, this.isoDistance / 36);
      this.isoDistance = Math.max(18, Math.min(180, this.isoDistance + deltaZoom * scale));
    } else {
      const scale = Math.max(1, this.followDistance / 16);
      this.followDistance = Math.max(8, Math.min(48, this.followDistance + deltaZoom * 0.45 * scale));
    }
  }

  /**
   * Raycasts directly onto the sculpted terrain mesh for click/tap-to-walk.
   * @param {number} clientX @param {number} clientY
   * @returns {THREE.Vector3|null}
   */
  screenToGround(clientX, clientY) {
    const rect = this.canvas.getBoundingClientRect();
    this.pointerNdc.x = ((clientX - rect.left) / rect.width) * 2 - 1;
    this.pointerNdc.y = -((clientY - rect.top) / rect.height) * 2 + 1;
    this.raycaster.setFromCamera(this.pointerNdc, this.camera);
    if (this.terrainMesh) {
      const hits = this.raycaster.intersectObject(this.terrainMesh, false);
      if (hits.length > 0) return hits[0].point;
    }
    const hit = new THREE.Vector3();
    return this.raycaster.ray.intersectPlane(this.groundPlane, hit) ? hit : null;
  }

  /**
   * Updates sun arc, texel-snapped shadow map, sky dome, distance fog & camera.
   * @param {number} dt
   * @param {THREE.Vector3} targetPos
   * @param {number} targetFacing
   * @param {number} timeOfDay 0 (dawn) -> 0.5 (noon) -> 1 (dusk)
   * @param {string} zoneId
   * @param {boolean} snap
   */
  update(dt, targetPos, targetFacing, timeOfDay, zoneId, snap = false) {
    const angle = (timeOfDay - 0.5) * Math.PI * 0.72;
    this._sunOffset.set(
      -Math.cos(angle) * 34 + Math.sin(angle) * 30,
      Math.max(24, Math.cos(angle) * 58),
      -26 + Math.sin(timeOfDay * Math.PI) * 18
    );
    this.skyUniforms.uSunDir.value.copy(this._sunOffset).normalize();

    if (timeOfDay < 0.5) {
      const t = timeOfDay * 2;
      this._tmpH.copy(this._dawnH).lerp(this._noonH, t);
      this._tmpZ.copy(this._dawnZ).lerp(this._noonZ, t);
      this._tmpS.copy(this._dawnS).lerp(this._noonS, t);
      this.sunLight.intensity = 2.15 + t * 0.35;
    } else {
      const t = (timeOfDay - 0.5) * 2;
      this._tmpH.copy(this._noonH).lerp(this._duskH, t);
      this._tmpZ.copy(this._noonZ).lerp(this._duskZ, t);
      this._tmpS.copy(this._noonS).lerp(this._duskS, t);
      this.sunLight.intensity = 2.5 - t * 0.75;
    }
    this.sunLight.color.copy(this._tmpS);
    this.skyUniforms.uSunColor.value.copy(this._tmpS);

    const wantForest = zoneId === "andhavana" ? 1 : 0;
    this.forestBlend += (wantForest - this.forestBlend) * (snap ? 1 : Math.min(1, dt * 1.8));
    this._tmpH.lerp(this._forestH, this.forestBlend * 0.44);
    this._tmpZ.lerp(this._forestH, this.forestBlend * 0.28);

    const zoomFogBoost =
      this.cameraMode === "isometric"
        ? Math.max(0, this.isoDistance - 48) * 1.35
        : Math.max(0, this.followDistance - 20) * 1.2;
    this.scene.background.copy(this._tmpH);
    this.scene.fog.color.copy(this._tmpH);
    this.scene.fog.near = this._fogNear - this.forestBlend * 22 + zoomFogBoost;
    this.scene.fog.far = this._fogFar - this.forestBlend * 72 + zoomFogBoost * 1.65;
    this.skyUniforms.uHorizonColor.value.copy(this._tmpH);
    this.skyUniforms.uZenithColor.value.copy(this._tmpZ);
    this.hemiLight.intensity = 1.28 - this.forestBlend * 0.24;

    // Clamped camera target inside expanded walkable basin
    const cx = Math.max(-88, Math.min(68, targetPos.x));
    const cz = Math.max(-70, Math.min(74, targetPos.z));
    const desiredLook = new THREE.Vector3(cx, targetPos.y + 1.4, cz);
    const desiredPos = new THREE.Vector3();

    if (this.cameraMode === "isometric") {
      const dist = this.isoDistance;
      desiredPos.set(
        cx + Math.sin(this.cameraYaw) * dist * 0.88,
        targetPos.y + dist * 0.66,
        cz + Math.cos(this.cameraYaw) * dist * 0.88
      );
    } else {
      const fwdX = -Math.sin(this.cameraYaw);
      const fwdZ = -Math.cos(this.cameraYaw);
      desiredPos.set(
        cx - fwdX * this.followDistance,
        targetPos.y + 5.2,
        cz - fwdZ * this.followDistance
      );
      desiredLook.set(
        cx + fwdX * 4.2,
        targetPos.y + 2.0,
        cz + fwdZ * 4.2
      );
    }

    const damp = snap ? 1 : Math.min(1, dt * 5.2);
    this.currentLookAt.lerp(desiredLook, damp);
    this.currentCamPos.lerp(desiredPos, damp);
    this.camera.position.copy(this.currentCamPos);
    this.camera.lookAt(this.currentLookAt);
    this.skyDome.position.copy(this.camera.position);

    // Camera-following texel-snapped directional shadow map (zero shimmer)
    const span =
      this.cameraMode === "third_person"
        ? Math.max(36, Math.min(72, this.followDistance * 2.2))
        : this.isoDistance < 28
          ? 40
          : this.isoDistance < 65
            ? 58
            : Math.min(140, Math.round(this.isoDistance * 0.9));
    this._setShadowSpan(span);
    const texelSize = (2 * span) / this.sunLight.shadow.mapSize.x;
    this._sunRight.set(0, 1, 0).cross(this._sunOffset).normalize();
    this._sunUp.crossVectors(this._sunOffset, this._sunRight).normalize();
    const tPos = this.sunLight.target.position.set(cx, 0, cz);
    for (const axis of [this._sunRight, this._sunUp]) {
      const proj = tPos.dot(axis);
      tPos.addScaledVector(axis, Math.round(proj / texelSize) * texelSize - proj);
    }
    this.sunLight.position.copy(tPos).add(this._sunOffset);
  }

  render() {
    this.renderer.render(this.scene, this.camera);
  }
}