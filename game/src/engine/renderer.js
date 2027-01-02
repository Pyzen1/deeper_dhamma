/**
 * Three.js renderer for The Awakened One: Path of the Buddha's expanded 760x760 Ancient India world:
 *   - Camera-following texel-snapped 2048x2048 shadow map (sharp, zero shimmer)
 *   - Horizon-matched gradient sky dome shader (radius 720)
 *   - Linear distance fog fading seamlessly before the 760x760 terrain edge
 *   - Direct sculpted terrain raycasting
 *   - Dual camera profiles: "third_person" (follow, default) + "isometric"
 */
import * as THREE from "three";
import {
  PLAYABLE_MIN_X,
  PLAYABLE_MAX_X,
  PLAYABLE_MIN_Z,
  PLAYABLE_MAX_Z,
  MINIMAP_VIEW_PAD,
  MINIMAP_WIDTH,
  MINIMAP_HEIGHT,
} from "./world_bounds.js";

export const MIN_CAMERA_PITCH = THREE.MathUtils.degToRad(-22); // -22 deg low upward-looking orbit limit
export const MAX_CAMERA_PITCH = THREE.MathUtils.degToRad(85); // 85 deg near-overhead top limit
export const DEFAULT_FOLLOW_PITCH = 0; // 0 deg level horizontal Follow mode view
export const DEFAULT_FOLLOW_DISTANCE = Number((13.5 / 1.75).toFixed(2)); // 7.71 m (+75% default zoom vs 13.5 m)
export const DEFAULT_ISO_PITCH = Math.atan2(0.66, 0.88); // ~36.9 deg default isometric angle

export class GameRenderer {
  /**
   * @param {HTMLCanvasElement} canvas
   * @param {"isometric"|"third_person"} initialCameraMode
   */
  constructor(canvas, initialCameraMode = "third_person") {
    this.canvas = canvas;
    this.cameraMode = initialCameraMode;
    this.cameraYaw = 0.52;
    this.cameraPitch = initialCameraMode === "third_person" ? DEFAULT_FOLLOW_PITCH : DEFAULT_ISO_PITCH;
    this.isoDistance = 34;
    this.followDistance = DEFAULT_FOLLOW_DISTANCE;

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color("#e8d4b2");
    this.scene.fog = new THREE.Fog("#e8d4b2", 95, 295);

    this.camera = new THREE.PerspectiveCamera(
      initialCameraMode === "third_person" ? 48 : 34,
      window.innerWidth / window.innerHeight,
      0.08,
      860
    );

    this._maxDpr = 2.0;
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, this._maxDpr));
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
          float skyT = smoothstep(0.02, 0.85, pow(h, 0.72));
          vec3 col = mix(uHorizonColor, uZenithColor, skyT);
          float sunDot = max(dot(normalize(vWorldDir), normalize(uSunDir)), 0.0);
          col += uSunColor * (pow(sunDot, 10.0) * 0.18 + pow(sunDot, 80.0) * 0.34);
          gl_FragColor = vec4(col, 1.0);
          #include <tonemapping_fragment>
          #include <colorspace_fragment>
        }
      `,
    });
    this.skyDome = new THREE.Mesh(new THREE.SphereGeometry(720, 32, 18), skyMat);
    this.scene.add(this.skyDome);

    this.raycaster = new THREE.Raycaster();
    this._occRaycaster = new THREE.Raycaster();
    this._occDir = new THREE.Vector3();
    this.cameraOccluders = [];
    this._smoothFollowDist = null;
    this.lastOcclusionHit = false;
    this.effectiveFollowDistance = this.followDistance;
    this.groundPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
    /** @type {THREE.Object3D|null} */
    this.terrainMesh = null;
    this.pointerNdc = new THREE.Vector2();
    this.currentLookAt = new THREE.Vector3(-8, 0.8, -18);
    this.currentCamPos = new THREE.Vector3(10, 26, 8);
    this.cameraFocus = null;
    this._snapNextFrame = false;
    this._targetYaw = null;
    this._targetPitch = null;
    this.getTerrainHeight = null;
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
    this._desiredLook = new THREE.Vector3();
    this._desiredPos = new THREE.Vector3();

    this._onResize = () => this.resize();
    window.addEventListener("resize", this._onResize);
  }

  dispose() {
    window.removeEventListener("resize", this._onResize);
    this.skyDome.geometry.dispose();
    this.skyDome.material.dispose();
    this.renderer.dispose();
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

  /** @param {THREE.Object3D[]} meshes */
  setCameraOccluders(meshes) {
    this.cameraOccluders = Array.isArray(meshes) ? meshes : [];
    this._smoothFollowDist = null;
    this.lastOcclusionHit = false;
  }

  /** @param {((x:number, z:number)=>number)|null} fn */
  setTerrainHeightFn(fn) {
    this.getTerrainHeight = fn;
  }

  /**
   * Computes the current isometric/follow view half-extents at the active zoom distance.
   * @returns {{halfW:number, halfH:number}}
   */
  _getViewHalfExtents() {
    const dist =
      this.cameraMode === "isometric"
        ? Math.hypot(this.isoDistance * 0.88, this.isoDistance * 0.66)
        : Math.hypot(this.followDistance, 3.2);
    const vFovRad = THREE.MathUtils.degToRad(this.camera.fov);
    const visH = 2 * Math.tan(vFovRad * 0.5) * dist;
    const visW = visH * this.camera.aspect;
    return {
      halfW: Math.max(8, visW * 0.5),
      halfH: Math.max(5, visH * 0.5),
    };
  }

  /**
   * Computes camera clamp bounds in world space matching minimap.js view-box padding.
   * When the view box is as wide/tall as the padded map, lo >= hi and the axis locks to center.
   */
  _getCameraClampBounds() {
    const { halfW, halfH } = this._getViewHalfExtents();
    const padMX = MINIMAP_VIEW_PAD * ((PLAYABLE_MAX_X - PLAYABLE_MIN_X) / MINIMAP_WIDTH);
    const padMZ = MINIMAP_VIEW_PAD * ((PLAYABLE_MAX_Z - PLAYABLE_MIN_Z) / MINIMAP_HEIGHT);
    return {
      loX: PLAYABLE_MIN_X + halfW + padMX,
      hiX: PLAYABLE_MAX_X - halfW - padMX,
      loZ: PLAYABLE_MIN_Z + halfH + padMZ,
      hiZ: PLAYABLE_MAX_Z - halfH - padMZ,
      centerX: (PLAYABLE_MIN_X + PLAYABLE_MAX_X) * 0.5,
      centerZ: (PLAYABLE_MIN_Z + PLAYABLE_MAX_Z) * 0.5,
    };
  }

  /**
   * Clamps a world camera center so the minimap view box AND the 3D camera stop
   * together at the exact padded playable world edge (-92..74, -74..78).
   * @param {number} x
   * @param {number} z
   */
  _clampCameraCenter(x, z) {
    const { loX, hiX, loZ, hiZ, centerX, centerZ } = this._getCameraClampBounds();
    return {
      x: loX >= hiX ? centerX : Math.max(loX, Math.min(hiX, x)),
      z: loZ >= hiZ ? centerZ : Math.max(loZ, Math.min(hiZ, z)),
    };
  }

  /**
   * Pans the camera independently of the character (clamped so view box & camera stop together).
   * Ignored when both axes are already locked at map center (view fills entire minimap).
   * @param {number} x
   * @param {number} z
   */
  setCameraFocus(x, z) {
    const { loX, hiX, loZ, hiZ } = this._getCameraClampBounds();
    if (loX >= hiX && loZ >= hiZ) return;
    this.cameraFocus = this._clampCameraCenter(x, z);
    this._snapNextFrame = true;
  }

  /**
   * Pans the camera along the ground plane from screen-space drag deltas (middle mouse).
   * @param {number} dx @param {number} dy
   */
  panScreen(dx, dy) {
    const { loX, hiX, loZ, hiZ } = this._getCameraClampBounds();
    if (loX >= hiX && loZ >= hiZ) return;
    const dist = this.cameraMode === "isometric" ? this.isoDistance : this.followDistance;
    const scale = Math.max(0.002, dist * 0.0018);
    const baseX = this.cameraFocus ? this.cameraFocus.x : this.currentLookAt.x;
    const baseZ = this.cameraFocus ? this.cameraFocus.z : this.currentLookAt.z;
    const sinY = Math.sin(this.cameraYaw);
    const cosY = Math.cos(this.cameraYaw);
    // Right axis = (cosY, -sinY), Forward axis = (-sinY, -cosY)
    const worldDx = (-dx * cosY - dy * sinY) * scale;
    const worldDz = (dx * sinY - dy * cosY) * scale;
    this.cameraFocus = this._clampCameraCenter(baseX + worldDx, baseZ + worldDz);
    this._snapNextFrame = true;
  }

  clearCameraFocus() {
    if (this.cameraFocus) this._snapNextFrame = true;
    this.cameraFocus = null;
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

  applyQuality(profile) {
    if (!profile) return;
    this._maxDpr = profile.maxDpr ?? 2.0;
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, this._maxDpr));
    this.resize();
    const sSize = profile.shadowSize ?? 2048;
    if (this.sunLight.shadow.mapSize.x !== sSize || this.sunLight.shadow.mapSize.y !== sSize) {
      this.sunLight.shadow.mapSize.set(sSize, sSize);
      if (this.sunLight.shadow.map) {
        this.sunLight.shadow.map.dispose();
        this.sunLight.shadow.map = null;
      }
    }
    this.renderer.shadowMap.type = profile.softShadows ? THREE.PCFSoftShadowMap : THREE.PCFShadowMap;
    this.renderer.shadowMap.needsUpdate = true;
  }

  resize() {
    const w = window.innerWidth;
    const h = window.innerHeight;
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, this._maxDpr));
    this.renderer.setSize(w, h);
  }

  /** @param {"isometric"|"third_person"} mode */
  setCameraMode(mode) {
    this.cameraMode = mode === "third_person" ? "third_person" : "isometric";
    this.camera.fov = this.cameraMode === "third_person" ? 48 : 34;
    this.cameraPitch = this.cameraMode === "third_person" ? DEFAULT_FOLLOW_PITCH : DEFAULT_ISO_PITCH;
    this._targetPitch = null;
    this.camera.updateProjectionMatrix();
  }

  /** @returns {number} Active mode's default elevation angle in radians. */
  getDefaultPitch() {
    return this.cameraMode === "third_person" ? DEFAULT_FOLLOW_PITCH : DEFAULT_ISO_PITCH;
  }

  toggleCameraMode() {
    this.setCameraMode(this.cameraMode === "isometric" ? "third_person" : "isometric");
    return this.cameraMode;
  }

  /**
   * @param {number} deltaYaw
   * @param {number} [deltaPitch=0]
   */
  orbit(deltaYaw, deltaPitch = 0, { centerOnAvatar = false } = {}) {
    if (centerOnAvatar) {
      this.cameraFocus = null;
      this._snapNextFrame = true;
    }
    if (deltaYaw !== 0) {
      this._targetYaw = null;
      this.cameraYaw += deltaYaw;
    }
    if (deltaPitch !== 0) {
      this._targetPitch = null;
      this.cameraPitch = Math.max(MIN_CAMERA_PITCH, Math.min(MAX_CAMERA_PITCH, this.cameraPitch + deltaPitch));
    }
  }

  /** Smoothly rotates camera pitch back to the active mode's default elevation. */
  resetPitch() {
    const defPitch = this.getDefaultPitch();
    if (Math.abs(this.cameraPitch - defPitch) < 0.004) {
      this.cameraPitch = defPitch;
      this._targetPitch = null;
      return;
    }
    this._targetPitch = defPitch;
  }

  /** Smoothly rotates camera along the shortest arc back to face straight North (yaw = 0). */
  resetNorth() {
    this.cameraYaw = Math.atan2(Math.sin(this.cameraYaw), Math.cos(this.cameraYaw));
    if (Math.abs(this.cameraYaw) < 0.004) {
      this.cameraYaw = 0;
      this._targetYaw = null;
      return;
    }
    this._targetYaw = 0;
  }

  /** @param {number} deltaZoom */
  zoom(deltaZoom) {
    if (this.cameraMode === "isometric") {
      const scale = Math.max(0.08, this.isoDistance / 36);
      this.isoDistance = Math.max(0.55, Math.min(180, this.isoDistance + deltaZoom * scale));
    } else {
      const scale = Math.max(0.08, this.followDistance / 16);
      this.followDistance = Math.max(0.55, Math.min(48, this.followDistance + deltaZoom * 0.45 * scale));
    }
    if (this.cameraFocus) {
      this.cameraFocus = this._clampCameraCenter(this.cameraFocus.x, this.cameraFocus.z);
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
   * Returns a clean axis-aligned camera view rectangle centered on the current
   * look target, sized proportionally to the live zoom distance and screen aspect.
   * @returns {{cx:number, cz:number, halfW:number, halfH:number}}
   */
  getGroundViewRect() {
    const { halfW, halfH } = this._getViewHalfExtents();
    return {
      cx: this.currentLookAt.x,
      cz: this.currentLookAt.z,
      halfW,
      halfH,
    };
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

    // Smoothly rotate camera yaw/pitch along true circular arcs when resetting via toolbar dials
    let rotatingToReset = false;
    if (snap) {
      this._targetYaw = null;
      this._targetPitch = null;
    } else {
      if (this._targetYaw !== null) {
        const diff = Math.atan2(
          Math.sin(this._targetYaw - this.cameraYaw),
          Math.cos(this._targetYaw - this.cameraYaw)
        );
        if (Math.abs(diff) < 0.004) {
          this.cameraYaw = this._targetYaw;
          this._targetYaw = null;
        } else {
          this.cameraYaw += diff * Math.min(1, dt * 6.5);
        }
        rotatingToReset = true;
      }
      if (this._targetPitch !== null) {
        const pDiff = this._targetPitch - this.cameraPitch;
        if (Math.abs(pDiff) < 0.004) {
          this.cameraPitch = this._targetPitch;
          this._targetPitch = null;
        } else {
          this.cameraPitch += pDiff * Math.min(1, dt * 6.5);
        }
        rotatingToReset = true;
      }
    }

    // Clamp camera center only during free pan; when following/orbiting avatar, stay strictly centered on avatar
    let cx = targetPos.x;
    let cz = targetPos.z;
    if (this.cameraFocus) {
      const clamped = this._clampCameraCenter(this.cameraFocus.x, this.cameraFocus.z);
      this.cameraFocus.x = clamped.x;
      this.cameraFocus.z = clamped.z;
      cx = clamped.x;
      cz = clamped.z;
    }
    const focusY = this.cameraFocus
      ? (this.getTerrainHeight ? this.getTerrainHeight(cx, cz) : targetPos.y)
      : targetPos.y;
    const isoCloseT = Math.max(0, Math.min(1, (8 - this.isoDistance) / 7.8));
    const lookY = this.cameraMode === "third_person"
      ? focusY + 1.48
      : (this.cameraFocus ? focusY + 1.4 : focusY + 1.4 + isoCloseT * 0.16);
    const desiredLook = this._desiredLook.set(cx, lookY, cz);
    const desiredPos = this._desiredPos;

    if (this.cameraMode === "isometric") {
      const r = this.isoDistance * 1.1; // matches Math.hypot(0.88, 0.66) * isoDistance
      const cosP = Math.cos(this.cameraPitch);
      const sinP = Math.sin(this.cameraPitch);
      desiredPos.set(
        cx + Math.sin(this.cameraYaw) * cosP * r,
        lookY + sinP * r,
        cz + Math.cos(this.cameraYaw) * cosP * r
      );
      this._smoothFollowDist = null;
      this.lastOcclusionHit = false;
      this.effectiveFollowDistance = this.followDistance;
    } else {
      const r = this.followDistance;
      const cosP = Math.cos(this.cameraPitch);
      const sinP = Math.sin(this.cameraPitch);
      desiredPos.set(
        cx + Math.sin(this.cameraYaw) * cosP * r,
        lookY + sinP * r,
        cz + Math.cos(this.cameraYaw) * cosP * r
      );

      // Spring-arm solid occlusion pull-in (terrain, architecture, cliffs/rocks)
      if (!this.cameraFocus && this.cameraOccluders.length > 0) {
        this._occDir.subVectors(desiredPos, desiredLook).normalize();
        this._occRaycaster.set(desiredLook, this._occDir);
        this._occRaycaster.near = 0.25;
        this._occRaycaster.far = r + 0.15;
        const hits = this._occRaycaster.intersectObjects(this.cameraOccluders, false);
        let targetDist = r;
        let hitOcc = false;
        if (hits.length > 0 && hits[0].distance < r - 0.12) {
          targetDist = Math.max(1.15, hits[0].distance - 0.34);
          hitOcc = true;
        }
        if (snap || this._smoothFollowDist === null) {
          this._smoothFollowDist = targetDist;
        } else {
          const rate = targetDist < this._smoothFollowDist ? 18 : 4.5;
          this._smoothFollowDist += (targetDist - this._smoothFollowDist) * (1 - Math.exp(-rate * dt));
        }
        desiredPos.copy(desiredLook).addScaledVector(this._occDir, this._smoothFollowDist);
        this.lastOcclusionHit = hitOcc;
        this.effectiveFollowDistance = this._smoothFollowDist;
      } else {
        this._smoothFollowDist = null;
        this.lastOcclusionHit = false;
        this.effectiveFollowDistance = r;
      }
    }
    if (this.getTerrainHeight) {
      const camGroundY = this.getTerrainHeight(desiredPos.x, desiredPos.z);
      if (desiredPos.y < camGroundY + 0.28) desiredPos.y = camGroundY + 0.28;
    }

    const doSnap = snap || this._snapNextFrame || rotatingToReset;
    this._snapNextFrame = false;
    const damp = doSnap ? 1 : Math.min(1, dt * 5.2);
    this.currentLookAt.lerp(desiredLook, damp);
    this.currentCamPos.lerp(desiredPos, damp);
    this.camera.position.copy(this.currentCamPos);
    this.camera.lookAt(this.currentLookAt);
    this.skyDome.position.copy(this.camera.position);

    // Camera-following texel-snapped directional shadow map (zero shimmer)
    const span =
      this.cameraMode === "third_person"
        ? this.followDistance < 9
          ? 24
          : Math.max(36, Math.min(72, this.followDistance * 2.2))
        : this.isoDistance < 18
          ? 24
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