/**
 * 2D spatial-hashed collision world supporting circles, oriented bounding boxes (OBBs),
 * and thick capsule segments with iterative Gauss-Seidel resolution, anti-tunneling
 * sub-stepping, and guaranteed clear-spot search.
 */
import {
  PLAYABLE_MIN_X,
  PLAYABLE_MAX_X,
  PLAYABLE_MIN_Z,
  PLAYABLE_MAX_Z,
} from "./world_bounds.js";

export const AVATAR_RADIUS = 0.36;

const CELL_SIZE = 8.0;
const INV_CELL_SIZE = 1.0 / CELL_SIZE;
const MAX_PASSES = 6;
const SUBSTEP_MAX_DIST = 0.20;
const MAX_SUBSTEPS = 24;

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

function cellKey(cx, cz) {
  return (cx + 512) * 1024 + (cz + 512);
}

export class CollisionWorld {
  constructor() {
    /** @type {Array<object>} */
    this.colliders = [];
    /** @type {Map<number, number[]>} */
    this._grid = new Map();
    this._dirty = true;
    this._stamps = new Uint32Array(0);
    this._stamp = 1;
    /** @type {number[]} */
    this._nearby = [];
    /** @type {((rx:number, rz:number, prevX:number, prevZ:number)=>({x:number, z:number, collided:boolean, normalX:number, normalZ:number}|null))|null} */
    this._waterConstraint = null;
  }

  setWaterConstraint(fn) {
    this._waterConstraint = typeof fn === "function" ? fn : null;
  }

  get count() {
    return this.colliders.length;
  }

  /**
   * Adds a circular collider centered at (x, z).
   */
  addCircle(x, z, r, tag = "") {
    if (!Number.isFinite(x) || !Number.isFinite(z) || !Number.isFinite(r) || r <= 0) return;
    this.colliders.push({ type: "circle", x, z, r, tag });
    this._dirty = true;
  }

  /**
   * Adds an oriented bounding box (OBB) matching arch_primitives.js makeLocalFrame yaw convention:
   *   world = (cx + lx*cos + lz*sin, cz - lx*sin + lz*cos)
   *   local = (dx*cos - dz*sin, dx*sin + dz*cos)
   */
  addBox(x, z, w, d, yaw = 0, tag = "") {
    if (!Number.isFinite(x) || !Number.isFinite(z) || w <= 0 || d <= 0) return;
    this.colliders.push({
      type: "obb",
      x,
      z,
      halfW: w * 0.5,
      halfD: d * 0.5,
      yaw,
      cos: Math.cos(yaw),
      sin: Math.sin(yaw),
      tag,
    });
    this._dirty = true;
  }

  /**
   * Adds a capsule segment collider from (x0, z0) to (x1, z1) with radius halfThick.
   */
  addSegment(x0, z0, x1, z1, halfThick, tag = "") {
    if (!Number.isFinite(x0) || !Number.isFinite(z0) || !Number.isFinite(x1) || !Number.isFinite(z1) || halfThick <= 0) {
      return;
    }
    this.colliders.push({ type: "capsule", x0, z0, x1, z1, r: halfThick, tag });
    this._dirty = true;
  }

  /**
   * Compatibility adapter allowing legacy `{ x, z, r }` push calls or typed collider objects.
   */
  push(item) {
    if (!item) return;
    if (item.type === "obb") {
      this.addBox(item.x, item.z, item.w ?? item.halfW * 2, item.d ?? item.halfD * 2, item.yaw ?? 0, item.tag ?? "");
    } else if (item.type === "capsule") {
      this.addSegment(item.x0, item.z0, item.x1, item.z1, item.r, item.tag ?? "");
    } else {
      this.addCircle(item.x, item.z, item.r, item.tag ?? "");
    }
  }

  _colliderAabb(c) {
    if (c.type === "circle") {
      return [c.x - c.r, c.z - c.r, c.x + c.r, c.z + c.r];
    }
    if (c.type === "capsule") {
      return [
        Math.min(c.x0, c.x1) - c.r,
        Math.min(c.z0, c.z1) - c.r,
        Math.max(c.x0, c.x1) + c.r,
        Math.max(c.z0, c.z1) + c.r,
      ];
    }
    // OBB world-space half extents
    const ac = Math.abs(c.cos);
    const as = Math.abs(c.sin);
    const ex = ac * c.halfW + as * c.halfD;
    const ez = as * c.halfW + ac * c.halfD;
    return [c.x - ex, c.z - ez, c.x + ex, c.z + ez];
  }

  finalize() {
    this._grid.clear();
    const n = this.colliders.length;
    if (this._stamps.length < n) {
      this._stamps = new Uint32Array(Math.max(n, 64));
    }
    for (let i = 0; i < n; i++) {
      const [minX, minZ, maxX, maxZ] = this._colliderAabb(this.colliders[i]);
      const cx0 = Math.floor(minX * INV_CELL_SIZE);
      const cx1 = Math.floor(maxX * INV_CELL_SIZE);
      const cz0 = Math.floor(minZ * INV_CELL_SIZE);
      const cz1 = Math.floor(maxZ * INV_CELL_SIZE);
      for (let cz = cz0; cz <= cz1; cz++) {
        for (let cx = cx0; cx <= cx1; cx++) {
          const k = cellKey(cx, cz);
          let bucket = this._grid.get(k);
          if (!bucket) {
            bucket = [];
            this._grid.set(k, bucket);
          }
          bucket.push(i);
        }
      }
    }
    this._dirty = false;
  }

  _collectNearby(x, z, r) {
    if (this._dirty) this.finalize();
    this._stamp += 1;
    if (this._stamp >= 0xfffffff0) {
      this._stamps.fill(0);
      this._stamp = 1;
    }
    const stamp = this._stamp;
    const out = this._nearby;
    out.length = 0;

    const cx0 = Math.floor((x - r) * INV_CELL_SIZE);
    const cx1 = Math.floor((x + r) * INV_CELL_SIZE);
    const cz0 = Math.floor((z - r) * INV_CELL_SIZE);
    const cz1 = Math.floor((z + r) * INV_CELL_SIZE);
    for (let cz = cz0; cz <= cz1; cz++) {
      for (let cx = cx0; cx <= cx1; cx++) {
        const bucket = this._grid.get(cellKey(cx, cz));
        if (!bucket) continue;
        for (let j = 0; j < bucket.length; j++) {
          const idx = bucket[j];
          if (this._stamps[idx] !== stamp) {
            this._stamps[idx] = stamp;
            out.push(idx);
          }
        }
      }
    }
    return out;
  }

  /**
   * Computes penetration push vector for a circle (rx, rz, radius) against collider c.
   * Returns null if not overlapping, else { px, pz, pen }.
   */
  _penetration(c, rx, rz, radius, prevX, prevZ) {
    if (c.type === "circle") {
      const dx = rx - c.x;
      const dz = rz - c.z;
      const minD = c.r + radius;
      const d2 = dx * dx + dz * dz;
      if (d2 >= minD * minD) return null;
      if (d2 > 1e-12) {
        const d = Math.sqrt(d2);
        const pen = minD - d;
        return { px: (dx / d) * pen, pz: (dz / d) * pen, pen };
      }
      // Degenerate center coincidence: push toward previous position (or +X fallback)
      const pdx = prevX - c.x;
      const pdz = prevZ - c.z;
      const pd = Math.hypot(pdx, pdz);
      const nx = pd > 1e-6 ? pdx / pd : 1;
      const nz = pd > 1e-6 ? pdz / pd : 0;
      return { px: nx * minD, pz: nz * minD, pen: minD };
    }

    if (c.type === "capsule") {
      const vx = c.x1 - c.x0;
      const vz = c.z1 - c.z0;
      const lenSq = vx * vx + vz * vz;
      let t = 0;
      if (lenSq > 1e-10) {
        t = clamp(((rx - c.x0) * vx + (rz - c.z0) * vz) / lenSq, 0, 1);
      }
      const qx = c.x0 + vx * t;
      const qz = c.z0 + vz * t;
      const dx = rx - qx;
      const dz = rz - qz;
      const minD = c.r + radius;
      const d2 = dx * dx + dz * dz;
      if (d2 >= minD * minD) return null;
      if (d2 > 1e-12) {
        const d = Math.sqrt(d2);
        const pen = minD - d;
        return { px: (dx / d) * pen, pz: (dz / d) * pen, pen };
      }
      // Exact centerline coincidence: push perpendicular to segment (or toward prev)
      let nx = 1;
      let nz = 0;
      if (lenSq > 1e-10) {
        const len = Math.sqrt(lenSq);
        nx = -vz / len;
        nz = vx / len;
        if ((prevX - qx) * nx + (prevZ - qz) * nz < 0) {
          nx = -nx;
          nz = -nz;
        }
      }
      return { px: nx * minD, pz: nz * minD, pen: minD };
    }

    // OBB
    const dx = rx - c.x;
    const dz = rz - c.z;
    const lx = dx * c.cos - dz * c.sin;
    const lz = dx * c.sin + dz * c.cos;
    const clx = clamp(lx, -c.halfW, c.halfW);
    const clz = clamp(lz, -c.halfD, c.halfD);
    const ox = lx - clx;
    const oz = lz - clz;
    const d2 = ox * ox + oz * oz;

    let plx = 0;
    let plz = 0;
    let pen = 0;
    if (d2 > 1e-10) {
      if (d2 >= radius * radius) return null;
      const d = Math.sqrt(d2);
      pen = radius - d;
      plx = (ox / d) * pen;
      plz = (oz / d) * pen;
    } else {
      // Center is inside the box: push out along shallowest face
      const distX = c.halfW - Math.abs(lx);
      const distZ = c.halfD - Math.abs(lz);
      if (distX <= distZ) {
        const sgn = lx >= 0 ? 1 : -1;
        pen = distX + radius;
        plx = sgn * pen;
      } else {
        const sgn = lz >= 0 ? 1 : -1;
        pen = distZ + radius;
        plz = sgn * pen;
      }
    }
    return {
      px: plx * c.cos + plz * c.sin,
      pz: -plx * c.sin + plz * c.cos,
      pen,
    };
  }

  /**
   * Resolves a point (with radius) against playable bounds and all nearby colliders
   * using multi-pass Gauss-Seidel iteration.
   */
  resolvePoint(x, z, radius = AVATAR_RADIUS, prevX = x, prevZ = z) {
    let rx = clamp(x, PLAYABLE_MIN_X, PLAYABLE_MAX_X);
    let rz = clamp(z, PLAYABLE_MIN_Z, PLAYABLE_MAX_Z);
    let collided = rx !== x || rz !== z;
    let aggX = rx - x;
    let aggZ = rz - z;

    for (let pass = 0; pass < MAX_PASSES; pass++) {
      const nearby = this._collectNearby(rx, rz, radius + 0.5);
      let maxPen = 0;
      for (let i = 0; i < nearby.length; i++) {
        const hit = this._penetration(this.colliders[nearby[i]], rx, rz, radius, prevX, prevZ);
        if (!hit) continue;
        rx += hit.px;
        rz += hit.pz;
        aggX += hit.px;
        aggZ += hit.pz;
        collided = true;
        if (hit.pen > maxPen) maxPen = hit.pen;
      }

      if (this._waterConstraint) {
        const wHit = this._waterConstraint(rx, rz, prevX, prevZ);
        if (wHit) {
          const wdx = wHit.x - rx;
          const wdz = wHit.z - rz;
          const wPen = Math.hypot(wdx, wdz);
          rx = wHit.x;
          rz = wHit.z;
          aggX += wdx > 1e-6 || wdx < -1e-6 ? wdx : wHit.normalX * 0.01;
          aggZ += wdz > 1e-6 || wdz < -1e-6 ? wdz : wHit.normalZ * 0.01;
          collided = true;
          if (wPen > maxPen) maxPen = wPen;
        }
      }

      const cx = clamp(rx, PLAYABLE_MIN_X, PLAYABLE_MAX_X);
      const cz = clamp(rz, PLAYABLE_MIN_Z, PLAYABLE_MAX_Z);
      if (cx !== rx || cz !== rz) {
        aggX += cx - rx;
        aggZ += cz - rz;
        rx = cx;
        rz = cz;
        collided = true;
      }

      if (maxPen < 1e-4) break;
    }

    const nLen = Math.hypot(aggX, aggZ);
    return {
      x: rx,
      z: rz,
      collided,
      normalX: nLen > 1e-6 ? aggX / nLen : 0,
      normalZ: nLen > 1e-6 ? aggZ / nLen : 0,
    };
  }

  /**
   * Moves continuously from (fromX, fromZ) to (toX, toZ) using sub-steps to prevent tunneling
   * through thin walls and railings even at high run speeds.
   */
  move(fromX, fromZ, toX, toZ, radius = AVATAR_RADIUS) {
    const dx = toX - fromX;
    const dz = toZ - fromZ;
    const dist = Math.hypot(dx, dz);
    const steps = Math.min(MAX_SUBSTEPS, Math.max(1, Math.ceil(dist / SUBSTEP_MAX_DIST)));

    let curX = fromX;
    let curZ = fromZ;
    let remDx = dx;
    let remDz = dz;
    let collided = false;
    let aggNX = 0;
    let aggNZ = 0;
    let hitCount = 0;

    for (let s = 0; s < steps; s++) {
      const remSteps = steps - s;
      const sx = remDx / remSteps;
      const sz = remDz / remSteps;
      const res = this.resolvePoint(curX + sx, curZ + sz, radius, curX, curZ);
      curX = res.x;
      curZ = res.z;
      remDx -= sx;
      remDz -= sz;
      if (res.collided) {
        collided = true;
        aggNX += res.normalX;
        aggNZ += res.normalZ;
        hitCount += 1;
        // Project remaining displacement onto the collision tangent so we slide smoothly
        const vn = remDx * res.normalX + remDz * res.normalZ;
        if (vn < 0) {
          remDx -= vn * res.normalX;
          remDz -= vn * res.normalZ;
        }
      }
    }

    const nLen = Math.hypot(aggNX, aggNZ);
    return {
      x: curX,
      z: curZ,
      collided,
      normalX: hitCount > 0 && nLen > 1e-6 ? aggNX / nLen : 0,
      normalZ: hitCount > 0 && nLen > 1e-6 ? aggNZ / nLen : 0,
    };
  }

  /**
   * Returns true if (x, z) is within playable bounds and clear of all colliders.
   */
  isClear(x, z, extraClearance = 0) {
    if (x < PLAYABLE_MIN_X || x > PLAYABLE_MAX_X || z < PLAYABLE_MIN_Z || z > PLAYABLE_MAX_Z) {
      return false;
    }
    const r = AVATAR_RADIUS + extraClearance;
    const nearby = this._collectNearby(x, z, r);
    for (let i = 0; i < nearby.length; i++) {
      if (this._penetration(this.colliders[nearby[i]], x, z, r, x, z)) {
        return false;
      }
    }
    return true;
  }

  /**
   * Returns tags/types of all colliders overlapping (x, z) with AVATAR_RADIUS + extraClearance.
   */
  getHits(x, z, extraClearance = 0) {
    const hits = [];
    if (x < PLAYABLE_MIN_X || x > PLAYABLE_MAX_X || z < PLAYABLE_MIN_Z || z > PLAYABLE_MAX_Z) {
      hits.push("playable_bounds");
    }
    const r = AVATAR_RADIUS + extraClearance;
    const nearby = this._collectNearby(x, z, r);
    for (let i = 0; i < nearby.length; i++) {
      const c = this.colliders[nearby[i]];
      if (this._penetration(c, x, z, r, x, z)) {
        hits.push(c.tag || c.type);
      }
    }
    return hits;
  }

  /**
   * Spirals outward from (x, z) to find the nearest clear spot satisfying optional predicate(x, z).
   */
  findNearestClearSpot(x, z, { extraClearance = 0.5, maxRadius = 28, step = 0.75, predicate = null } = {}) {
    const ok = (px, pz) => this.isClear(px, pz, extraClearance) && (!predicate || predicate(px, pz));
    if (ok(x, z)) return { x, z, shifted: false };

    for (let r = step; r <= maxRadius; r += step) {
      const count = Math.max(12, Math.ceil((Math.PI * 2 * r) / step));
      for (let i = 0; i < count; i++) {
        const a = (i / count) * Math.PI * 2;
        const px = x + Math.cos(a) * r;
        const pz = z + Math.sin(a) * r;
        if (ok(px, pz)) return { x: px, z: pz, shifted: true };
      }
    }
    const fallback = this.resolvePoint(x, z, AVATAR_RADIUS + extraClearance, x, z);
    return { x: fallback.x, z: fallback.z, shifted: true };
  }
}
