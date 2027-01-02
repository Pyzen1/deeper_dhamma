/**
 * Monastic walker locomotion, acceleration damping, turning, slope/curvature sampling,
 * and preview-pose state machine.
 */
import * as THREE from "three";
import { MIN_CAMERA_PITCH, MAX_CAMERA_PITCH } from "./renderer.js";

export function createWalker({ avatar, controller, renderer, onPostureAutoStand }) {
  const object3d = avatar.group;
  let velX = 0;
  let velZ = 0;
  let currentSpeed = 0;
  let currentWaterDepth = 0;
  let currentGait = "idle";
  let previewPoseActive = false;

  function stopMotion(gait = "idle") {
    controller.clearWalkTarget();
    velX = 0;
    velZ = 0;
    currentSpeed = 0;
    currentGait = gait;
  }

  function jumpTo(world, x, z, opts = {}) {
    if (!world) return null;
    stopMotion("idle");
    renderer.clearCameraFocus();
    previewPoseActive = false;
    avatar.resetMotion();

    const res = world.resolveCollision(x, z);
    object3d.position.set(res.x, world.getTerrainHeight(res.x, res.z), res.z);
    currentWaterDepth = world.getWaterDepthAt ? world.getWaterDepthAt(res.x, res.z) : 0;

    if (opts.facingYaw !== undefined) object3d.rotation.y = opts.facingYaw;
    if (opts.cameraMode) {
      renderer.setCameraMode(opts.cameraMode);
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
    return { x: res.x, z: res.z };
  }

  function setPreviewPose(poseOpts) {
    if (!poseOpts) {
      previewPoseActive = false;
      avatar.resetMotion();
      return;
    }
    previewPoseActive = true;
    avatar.setPreviewPose(poseOpts);
  }

  function step(world, dt, elapsed) {
    const move = controller.getMovementInput(renderer.cameraYaw, object3d.position.x, object3d.position.z);
    const hasInput = Math.abs(move.dx) > 0.01 || Math.abs(move.dz) > 0.01;
    let targetVx = 0;
    let targetVz = 0;

    if (hasInput) {
      previewPoseActive = false;
      renderer.clearCameraFocus();
      const curPosture = avatar.getPosture();
      if (curPosture !== "stand" && (curPosture !== "alms" || move.fast)) {
        onPostureAutoStand?.();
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

    const prevX = object3d.position.x;
    const prevZ = object3d.position.z;
    const prevYaw = object3d.rotation.y;
    const res = world.resolveCollision(prevX + velX * dt, prevZ + velZ * dt);
    const actualDist = Math.hypot(res.x - prevX, res.z - prevZ);
    const actualSpeed = dt > 1e-4 ? actualDist / dt : 0;
    currentSpeed = actualSpeed;
    object3d.position.set(res.x, world.getTerrainHeight(res.x, res.z), res.z);

    let turnRate = 0;
    if (actualSpeed > 0.08) {
      const targetYaw = Math.atan2(velX, velZ);
      let diff = targetYaw - prevYaw;
      while (diff > Math.PI) diff -= Math.PI * 2;
      while (diff < -Math.PI) diff += Math.PI * 2;
      const stepYaw = diff * (1 - Math.exp(-10 * dt));
      object3d.rotation.y = prevYaw + stepYaw;
      turnRate = dt > 1e-4 ? stepYaw / dt : 0;
    }

    const surf = world.sampleSurfaceMotion(res.x, res.z, object3d.rotation.y, object3d.position.y);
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
        slopePitch: surf.slopePitch,
        slopeRoll: surf.slopeRoll,
        liePitch: surf.liePitch,
        lieRoll: surf.lieRoll,
        lieGroundOffset: surf.lieGroundOffset,
        lieCurveDelta: surf.lieCurveDelta,
        waterDepth: currentWaterDepth,
      });
    }
  }

  function getMotionState() {
    return {
      speed: Number(currentSpeed.toFixed(2)),
      gait: currentGait,
      waterDepth: Number(currentWaterDepth.toFixed(3)),
    };
  }

  return {
    object3d,
    stopMotion,
    jumpTo,
    setPreviewPose,
    step,
    getMotionState,
  };
}
