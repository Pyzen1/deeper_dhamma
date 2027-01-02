/**
 * Minimal, silky inspection movement & camera controls:
 *   WASD / Arrows  walk smoothly
 *   Shift          faster glide
 *   Left click/tap click-to-walk on sculpted terrain
 *   Right drag / Q,E  orbit camera
 *   Middle drag    pan camera
 *   Mouse wheel    zoom
 *   C              toggle Iso / Follow camera
 */

export class GameController {
  /**
   * @param {HTMLCanvasElement} canvas
   * @param {object} callbacks
   */
  constructor(canvas, callbacks) {
    this.canvas = canvas;
    this.callbacks = callbacks;
    this.keys = new Set();
    /** @type {{x:number, z:number}|null} */
    this.walkTarget = null;
    this.walkTargetFast = false;
    this.lastClickTime = 0;
    this.draggingOrbit = false;
    this.draggingPan = false;
    this.lastDragX = 0;
    this.lastDragY = 0;

    this._onKeyDown = (e) => {
      if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Space"].includes(e.code)) {
        e.preventDefault();
      }
      this.keys.add(e.code);
      if (!e.repeat && e.code === "KeyC") {
        this.callbacks.onToggleCamera?.();
      }
      if (!e.repeat && e.code === "KeyR") {
        this.callbacks.onToggleRole?.();
      }
      if (!e.repeat && e.code === "KeyP") {
        this.callbacks.onCyclePosture?.();
      }
      if (!e.repeat && e.code === "KeyM") {
        this.callbacks.onToggleAudio?.();
      }
    };
    this._onKeyUp = (e) => this.keys.delete(e.code);
    this._onPointerDown = (e) => {
      if (e.button === 1) {
        e.preventDefault();
        this.draggingPan = true;
        this.lastDragX = e.clientX;
        this.lastDragY = e.clientY;
        return;
      }
      if (e.button === 2) {
        e.preventDefault();
        this.draggingOrbit = true;
        this.lastDragX = e.clientX;
        this.lastDragY = e.clientY;
        this.canvas.setPointerCapture?.(e.pointerId);
        return;
      }
      if (e.button === 0 || e.pointerType === "touch") {
        const hit = this.callbacks.screenToGround?.(e.clientX, e.clientY);
        if (hit) {
          const now = performance.now();
          this.walkTargetFast = now - this.lastClickTime < 320;
          this.lastClickTime = now;
          this.walkTarget = { x: hit.x, z: hit.z };
          this.callbacks.onWalkMarker?.(hit.x, hit.z);
        }
      }
    };
    this._onPointerMove = (e) => {
      if (!this.draggingOrbit && !this.draggingPan) return;
      const dx = e.clientX - this.lastDragX;
      const dy = e.clientY - this.lastDragY;
      this.lastDragX = e.clientX;
      this.lastDragY = e.clientY;
      if (this.draggingPan) {
        this.callbacks.onPan?.(dx, dy);
      } else {
        this.callbacks.onOrbit?.(-dx * 0.008, dy * 0.007, true);
      }
    };
    this._onPointerUp = (e) => {
      if (this.draggingOrbit || this.draggingPan) {
        this.canvas.releasePointerCapture?.(e.pointerId);
      }
      this.draggingOrbit = false;
      this.draggingPan = false;
    };
    this._onAuxClick = (e) => {
      if (e.button === 1) e.preventDefault();
    };
    this._onWheel = (e) => {
      e.preventDefault();
      this.callbacks.onZoom?.(e.deltaY * 0.02);
    };
    this._onContextMenu = (e) => e.preventDefault();
    this._onBlur = () => {
      this.keys.clear();
      this.draggingOrbit = false;
      this.draggingPan = false;
    };

    window.addEventListener("keydown", this._onKeyDown);
    window.addEventListener("keyup", this._onKeyUp);
    window.addEventListener("blur", this._onBlur);
    canvas.addEventListener("pointerdown", this._onPointerDown);
    window.addEventListener("pointermove", this._onPointerMove);
    window.addEventListener("pointerup", this._onPointerUp);
    window.addEventListener("pointercancel", this._onPointerUp);
    canvas.addEventListener("wheel", this._onWheel, { passive: false });
    canvas.addEventListener("contextmenu", this._onContextMenu);
    canvas.addEventListener("auxclick", this._onAuxClick);
  }

  dispose() {
    window.removeEventListener("keydown", this._onKeyDown);
    window.removeEventListener("keyup", this._onKeyUp);
    window.removeEventListener("blur", this._onBlur);
    this.canvas.removeEventListener("pointerdown", this._onPointerDown);
    window.removeEventListener("pointermove", this._onPointerMove);
    window.removeEventListener("pointerup", this._onPointerUp);
    window.removeEventListener("pointercancel", this._onPointerUp);
    this.canvas.removeEventListener("wheel", this._onWheel);
    this.canvas.removeEventListener("contextmenu", this._onContextMenu);
    this.canvas.removeEventListener("auxclick", this._onAuxClick);
  }

  clearWalkTarget() {
    this.walkTarget = null;
    this.walkTargetFast = false;
  }

  /**
   * Computes normalized world XZ movement relative to the active camera yaw
   * so W/A/S/D and Arrow keys always match screen perspective in both Iso and Follow modes.
   * @param {number} cameraYaw
   * @param {number} curX
   * @param {number} curZ
   */
  getMovementInput(cameraYaw, curX, curZ) {
    let forward = 0;
    let right = 0;
    if (this.keys.has("KeyW") || this.keys.has("ArrowUp")) forward += 1;
    if (this.keys.has("KeyS") || this.keys.has("ArrowDown")) forward -= 1;
    if (this.keys.has("KeyD") || this.keys.has("ArrowRight")) right += 1;
    if (this.keys.has("KeyA") || this.keys.has("ArrowLeft")) right -= 1;
    const shiftHeld = this.keys.has("ShiftLeft") || this.keys.has("ShiftRight");

    if (forward !== 0 || right !== 0) {
      this.walkTarget = null;
      this.walkTargetFast = false;
      const sin = Math.sin(cameraYaw);
      const cos = Math.cos(cameraYaw);
      const dx = -sin * forward + cos * right;
      const dz = -cos * forward - sin * right;
      const len = Math.hypot(dx, dz) || 1;
      return { dx: dx / len, dz: dz / len, fast: shiftHeld, targetDist: Infinity };
    }

    if (this.walkTarget) {
      const dx = this.walkTarget.x - curX;
      const dz = this.walkTarget.z - curZ;
      const dist = Math.hypot(dx, dz);
      if (dist < 0.20) {
        this.walkTarget = null;
        this.walkTargetFast = false;
        return { dx: 0, dz: 0, fast: false, targetDist: 0 };
      }
      const fast = shiftHeld || this.walkTargetFast;
      return { dx: dx / dist, dz: dz / dist, fast, targetDist: dist };
    }

    return { dx: 0, dz: 0, fast: shiftHeld, targetDist: 0 };
  }

  /** @param {number} dt */
  getOrbitDelta(dt) {
    let d = 0;
    if (this.keys.has("KeyQ")) d -= 1.4 * dt;
    if (this.keys.has("KeyE")) d += 1.4 * dt;
    return d;
  }
}
