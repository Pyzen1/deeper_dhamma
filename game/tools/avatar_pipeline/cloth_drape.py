"""Blender BVHTree-backed surface-conformed monastic cloth draping builders."""

from __future__ import annotations

import math
import numpy as np

import bmesh
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from .math_helpers import clamp, compute_smooth_normals, lerp, smoothstep


def make_bvh(verts: np.ndarray, tris: np.ndarray) -> BVHTree:
    bm = bmesh.new()
    bv = [bm.verts.new((float(p[0]), float(p[1]), float(p[2]))) for p in verts]
    for a, b, c in tris:
        try:
            bm.faces.new((bv[int(a)], bv[int(b)], bv[int(c)]))
        except ValueError:
            pass
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    bm.normal_update()
    tree = BVHTree.FromBMesh(bm, epsilon=0.0005)
    bm.free()
    return tree


def build_centerline_fn(pts: np.ndarray, y_lo: float, y_hi: float, n_s: int = 48):
    """Smooth 1D anterior-posterior slice centerline cz(y) so polar wraps hug curved spines."""
    ys = np.linspace(y_lo, y_hi, n_s, dtype=np.float32)
    czs = np.full(n_s, np.nan, dtype=np.float32)
    for i, y in enumerate(ys):
        m = np.abs(pts[:, 1] - y) <= 0.038
        if int(np.sum(m)) >= 4:
            zs = pts[m, 2]
            czs[i] = 0.5 * (float(np.percentile(zs, 3)) + float(np.percentile(zs, 97)))
    valid = np.isfinite(czs)
    if np.any(valid):
        czs = np.interp(ys, ys[valid], czs[valid]).astype(np.float32)
    else:
        czs = np.zeros(n_s, dtype=np.float32)
    for _ in range(6):
        sm = czs.copy()
        sm[1:-1] = (czs[:-2] + 2.0 * czs[1:-1] + czs[2:]) * 0.25
        czs = sm

    def cz_at(y: float) -> float:
        return float(np.interp(y, ys, czs))

    def cz_at_arr(y_arr: np.ndarray) -> np.ndarray:
        return np.interp(y_arr, ys, czs).astype(np.float32)

    return cz_at, cz_at_arr


def enforce_bvh_clearance(
    grid_v: np.ndarray,
    bvh: BVHTree,
    row_start: int,
    row_end: int,
    min_clear: float = 0.0085,
    top_down_x_min: float | None = None,
    top_down_y_min: float | None = None,
    top_down_ray_y: float | None = None,
) -> None:
    """Enforces anatomical clearance of a cloth grid against an upper-body BVHTree."""
    n_theta = grid_v.shape[1]
    down = Vector((0.0, -1.0, 0.0))
    for iy in range(row_start, row_end):
        for it in range(n_theta):
            px, py, pz = float(grid_v[iy, it, 0]), float(grid_v[iy, it, 1]), float(grid_v[iy, it, 2])
            if top_down_ray_y is not None:
                use_td = (top_down_x_min is None or px > top_down_x_min) and (top_down_y_min is None or py > top_down_y_min)
                if use_td:
                    td_hit = bvh.ray_cast(Vector((px, top_down_ray_y, pz)), down, 0.35)
                    if td_hit[0] is not None:
                        py = max(py, float(td_hit[0].y) + min_clear + 0.0005)
            p_vec = Vector((px, py, pz))
            hit_loc, hit_n, _idx, _hit_d = bvh.find_nearest(p_vec, 0.08)
            if hit_loc is not None and hit_n is not None and hit_n.length > 1e-6:
                hn = hit_n.normalized()
                signed_d = (p_vec - hit_loc).dot(hn)
                if signed_d < min_clear:
                    p_vec = hit_loc + hn * min_clear
            grid_v[iy, it, 0] = p_vec.x
            grid_v[iy, it, 1] = p_vec.y
            grid_v[iy, it, 2] = p_vec.z


def smooth_grid_rows(grid_v: np.ndarray, row_start: int, row_end: int, iters: int = 2, alpha: float = 0.40) -> None:
    """Gentle tangential smoothing of cloth grid rows (row_end exclusive, pinning border rows)."""
    n_y = grid_v.shape[0]
    for _ in range(iters):
        nxt = grid_v.copy()
        for iy in range(max(1, row_start), min(n_y - 1, row_end)):
            ang = (np.roll(grid_v[iy], -1, axis=0) + 2.0 * grid_v[iy] + np.roll(grid_v[iy], 1, axis=0)) * 0.25
            vert = (grid_v[iy - 1] + 2.0 * ang + grid_v[iy + 1]) * 0.25
            nxt[iy] = grid_v[iy] * (1.0 - alpha) + vert * alpha
        grid_v[:] = nxt


def grid_to_mesh(grid_v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Converts (n_y x n_theta) cloth grid into an outward-wound triangle mesh."""
    n_y, n_t, _ = grid_v.shape
    tris = []
    for iy in range(n_y - 1):
        for it in range(n_t):
            itn = (it + 1) % n_t
            a = iy * n_t + it
            b = iy * n_t + itn
            c = (iy + 1) * n_t + itn
            d = (iy + 1) * n_t + it
            tris.append((a, b, c))
            tris.append((a, c, d))
    return grid_v.reshape(-1, 3).astype(np.float32), np.array(tris, dtype=np.int32)


def polar_envelope_mesh(
    body_pts: np.ndarray,
    y_bot: float,
    y_top_fn,
    n_theta: int = 56,
    n_y: int = 28,
    pad_base: float = 0.011,
    extra_flare_bot: float = 0.0,
    fold_fn=None,
    min_r_fn=None,
    min_y_sample: float | None = None,
    max_y_sample: float | None = None,
    smooth_iters: int = 3,
    cz_fn=None,
):
    """Builds a continuous polar-lofted cloth mesh hugging body_pts around cz_fn(y)."""
    if cz_fn is None:
        cz_fn = lambda _y: 0.0
    sample_y_lo = y_bot if min_y_sample is None else min_y_sample
    sample_y_hi = 1.65 if max_y_sample is None else max_y_sample
    pts = body_pts[(body_pts[:, 1] >= sample_y_lo - 0.04) & (body_pts[:, 1] <= sample_y_hi + 0.04)]
    if pts.shape[0] < 10:
        pts = body_pts

    thetas = np.linspace(0.0, math.tau, n_theta, endpoint=False)
    ys_ref = np.linspace(y_bot, max(y_top_fn(float(t)) for t in thetas), n_y)
    r_grid = np.zeros((n_y, n_theta), dtype=np.float32)

    cz_pts = np.array([cz_fn(float(py)) for py in pts[:, 1]], dtype=np.float32)
    p_theta = np.arctan2(pts[:, 0], pts[:, 2] - cz_pts)
    p_r = np.hypot(pts[:, 0], pts[:, 2] - cz_pts)
    half_bin_y = max(0.045, (ys_ref[-1] - ys_ref[0]) / n_y * 1.15)
    half_bin_t = math.tau / n_theta * 1.45

    valid_rows = np.zeros(n_y, dtype=bool)
    for iy, y in enumerate(ys_ref):
        ym = np.abs(pts[:, 1] - y) <= half_bin_y
        if not np.any(ym):
            continue
        pt_y = p_theta[ym]
        pr_y = p_r[ym]
        valid = np.zeros(n_theta, dtype=bool)
        for it, th in enumerate(thetas):
            dt = np.abs(np.arctan2(np.sin(pt_y - th), np.cos(pt_y - th)))
            tm = dt <= half_bin_t
            if int(np.sum(tm)) >= 2:
                r_grid[iy, it] = float(np.percentile(pr_y[tm], 98))
                valid[it] = True
        if np.any(valid):
            valid_rows[iy] = True
            if not np.all(valid):
                pop_idx = np.where(valid)[0]
                for it in range(n_theta):
                    if valid[it]:
                        continue
                    d_left = (it - pop_idx) % n_theta
                    d_right = (pop_idx - it) % n_theta
                    il = pop_idx[int(np.argmin(d_left))]
                    ir = pop_idx[int(np.argmin(d_right))]
                    dl = float(d_left.min())
                    dr = float(d_right.min())
                    t_w = dl / max(1e-5, dl + dr)
                    r_grid[iy, it] = lerp(float(r_grid[iy, il]), float(r_grid[iy, ir]), t_w)

    if np.any(valid_rows) and not np.all(valid_rows):
        vr_idx = np.where(valid_rows)[0]
        for iy in range(n_y):
            if valid_rows[iy]:
                continue
            nearest = vr_idx[int(np.argmin(np.abs(vr_idx - iy)))]
            r_grid[iy] = r_grid[nearest]
    elif not np.any(valid_rows):
        r_grid[:] = 0.13

    for _ in range(smooth_iters):
        ang_s = (np.roll(r_grid, -1, axis=1) + 2.0 * r_grid + np.roll(r_grid, 1, axis=1)) * 0.25
        y_s = ang_s.copy()
        y_s[1:-1] = (ang_s[:-2] + 2.0 * ang_s[1:-1] + ang_s[2:]) * 0.25
        r_grid = np.maximum(y_s, r_grid * 0.94)

    verts = []
    for iy in range(n_y):
        v = iy / float(n_y - 1)
        for it, th in enumerate(thetas):
            y_top = y_top_fn(float(th))
            y = lerp(y_bot, y_top, v)
            fy = clamp((y - ys_ref[0]) / max(1e-5, ys_ref[-1] - ys_ref[0]) * (n_y - 1), 0.0, n_y - 1.001)
            i0 = int(fy)
            frac = fy - i0
            r = lerp(float(r_grid[i0, it]), float(r_grid[i0 + 1, it]), frac)
            r += pad_base + extra_flare_bot * ((1.0 - v) ** 1.35)
            if fold_fn is not None:
                r += fold_fn(y, float(th), v)
            if min_r_fn is not None:
                r = max(r, min_r_fn(y, float(th)))
            cz = cz_fn(y)
            verts.append((math.sin(th) * r, y, cz + math.cos(th) * r))

    tris = []
    for iy in range(n_y - 1):
        for it in range(n_theta):
            itn = (it + 1) % n_theta
            a = iy * n_theta + it
            b = iy * n_theta + itn
            c = (iy + 1) * n_theta + itn
            d = (iy + 1) * n_theta + it
            tris.append((a, b, c))
            tris.append((a, c, d))

    return np.array(verts, dtype=np.float32), np.array(tris, dtype=np.int32), r_grid, ys_ref, thetas


def add_solid_hem_rim(
    verts: np.ndarray,
    tris: np.ndarray,
    n_theta: int,
    n_y: int,
    thickness: float = 0.004,
    bottom: bool = True,
    top: bool = False,
):
    """Extrudes subtle thick cloth rim along open bottom/top borders."""
    nrms = compute_smooth_normals(verts, tris)
    new_v = verts.tolist()
    new_t = tris.tolist()

    def extrude_ring(row_idx: int, flip: bool):
        base = len(new_v)
        for it in range(n_theta):
            vi = row_idx * n_theta + it
            p = verts[vi]
            n = nrms[vi]
            new_v.append((float(p[0] - n[0] * thickness), float(p[1] - n[1] * thickness), float(p[2] - n[2] * thickness)))
        for it in range(n_theta):
            itn = (it + 1) % n_theta
            a = row_idx * n_theta + it
            b = row_idx * n_theta + itn
            c = base + itn
            d = base + it
            if flip:
                new_t.append((a, d, c))
                new_t.append((a, c, b))
            else:
                new_t.append((a, b, c))
                new_t.append((a, c, d))

    if bottom:
        extrude_ring(0, flip=False)
    if top:
        extrude_ring(n_y - 1, flip=True)
    return np.array(new_v, dtype=np.float32), np.array(new_t, dtype=np.int32)


def build_sleeve_from_arm(
    arm_verts: np.ndarray,
    shoulder_p: np.ndarray,
    elbow_p: np.ndarray,
    wrist_p: np.ndarray,
    side: float,
    y_cuff: float,
    y_top: float | None = None,
    pad_top: float = 0.015,
    pad_cuff: float = 0.016,
    cap_taper_start: float = 0.87,
    cap_taper_len: float = 0.22,
    rim_bottom: bool = True,
    rim_top: bool = False,
    n_theta: int = 24,
    n_len: int = 16,
):
    """Wraps a smooth draped sleeve directly around the posed arm centerline."""
    start_y = float(shoulder_p[1]) + 0.022 if y_top is None else float(y_top)
    ax = np.linspace(start_y, y_cuff, n_len)
    thetas = np.linspace(0.0, math.tau, n_theta, endpoint=False)
    r_grid = np.zeros((n_len, n_theta), dtype=np.float32)
    centers = np.zeros((n_len, 3), dtype=np.float32)

    for i, y in enumerate(ax):
        if y >= elbow_p[1]:
            t = clamp((shoulder_p[1] - y) / max(1e-5, shoulder_p[1] - elbow_p[1]), 0.0, 1.0)
            c = lerp(shoulder_p, elbow_p, t)
        else:
            t = clamp((elbow_p[1] - y) / max(1e-5, elbow_p[1] - wrist_p[1]), 0.0, 1.0)
            c = lerp(elbow_p, wrist_p, t)
        in_pull = smoothstep(elbow_p[1] + 0.06, start_y, y) * 0.026
        c = c.copy()
        c[0] -= side * in_pull
        centers[i] = c

        ym = np.abs(arm_verts[:, 1] - y) <= 0.045
        if np.any(ym):
            dx = arm_verts[ym, 0] - c[0]
            dz = arm_verts[ym, 2] - c[2]
            pt = np.arctan2(dx, dz)
            pr = np.hypot(dx, dz)
            valid = np.zeros(n_theta, dtype=bool)
            for it, th in enumerate(thetas):
                dt = np.abs(np.arctan2(np.sin(pt - th), np.cos(pt - th)))
                tm = dt <= (math.tau / n_theta * 1.6)
                if int(np.sum(tm)) >= 1:
                    r_grid[i, it] = float(np.percentile(pr[tm], 96))
                    valid[it] = True
            if np.any(valid) and not np.all(valid):
                pop = np.where(valid)[0]
                for it in range(n_theta):
                    if not valid[it]:
                        dl = (it - pop) % n_theta
                        dr = (pop - it) % n_theta
                        il = pop[int(np.argmin(dl))]
                        ir = pop[int(np.argmin(dr))]
                        r_grid[i, it] = lerp(float(r_grid[i, il]), float(r_grid[i, ir]), float(dl.min()) / max(1e-5, float(dl.min() + dr.min())))
            elif not np.any(valid):
                r_grid[i] = 0.046
        else:
            r_grid[i] = 0.046

    for _ in range(3):
        ang_s = (np.roll(r_grid, -1, axis=1) + 2.0 * r_grid + np.roll(r_grid, 1, axis=1)) * 0.25
        y_s = ang_s.copy()
        y_s[1:-1] = (ang_s[:-2] + 2.0 * ang_s[1:-1] + ang_s[2:]) * 0.25
        r_grid = np.maximum(y_s, r_grid * 0.94)

    verts = []
    for i in range(n_len):
        v = i / float(n_len - 1)
        pad = lerp(pad_top, pad_cuff, v)
        c = centers[i]
        cap_taper = lerp(cap_taper_start, 1.0, smoothstep(0.0, cap_taper_len, v))
        for it, th in enumerate(thetas):
            fold = math.sin(th * 5.0 + v * 4.0) * 0.0032 * (0.35 + v * 0.65)
            r = (r_grid[i, it] + pad + fold) * cap_taper
            verts.append((c[0] + math.sin(th) * r, float(ax[i]), c[2] + math.cos(th) * r))

    tris = []
    for i in range(n_len - 1):
        for it in range(n_theta):
            itn = (it + 1) % n_theta
            a = i * n_theta + it
            b = i * n_theta + itn
            c = (i + 1) * n_theta + itn
            d = (i + 1) * n_theta + it
            tris.append((a, d, c))
            tris.append((a, c, b))

    return add_solid_hem_rim(
        np.array(verts, dtype=np.float32),
        np.array(tris, dtype=np.int32),
        n_theta,
        n_len,
        thickness=0.0038,
        bottom=rim_bottom,
        top=rim_top,
    )


def build_structured_sanghati(
    outer_v: np.ndarray,
    outer_t: np.ndarray,
    waist_y: float,
    sh_l: np.ndarray,
    neck_y: float,
    cz_fn,
):
    """Projects a regular structured quad strip over the left shoulder of outer_robe."""
    outer_bvh = make_bvh(outer_v, outer_t)
    n_u, n_v = 14, 36
    x_lo, x_hi = 0.072, 0.168
    y_base = waist_y + 0.17
    y_peak = neck_y + 0.05
    z_c = float(sh_l[2])
    target_y = waist_y + 0.24

    grid = np.zeros((n_v, n_u, 3), dtype=np.float32)
    hit_nrms = np.zeros((n_v, n_u, 3), dtype=np.float32)

    for iv in range(n_v):
        v = iv / float(n_v - 1)
        ang = v * math.pi
        q_y = y_base + (y_peak - y_base) * math.sin(ang)
        q_z = z_c + 0.26 * math.cos(ang)
        cz_ref = cz_fn(min(q_y, float(sh_l[1])))
        for iu in range(n_u):
            u = iu / float(n_u - 1)
            q_x = lerp(x_lo, x_hi, u)
            orig = Vector((q_x, q_y, q_z))
            top_w = smoothstep(0.16, 0.42, v) * smoothstep(0.84, 0.58, v)
            aim_x = lerp(q_x * 0.22, q_x * 0.48, top_w)
            aim_y = lerp(q_y, min(q_y - 0.04, target_y), top_w)
            aim = Vector((aim_x, aim_y, cz_ref))
            ray_d = aim - orig
            hit = (None, None, None, None)
            if ray_d.length > 1e-5:
                ray_d.normalize()
                hit = outer_bvh.ray_cast(orig, ray_d, 0.45)
            if hit[0] is not None and hit[1] is not None and hit[1].length > 1e-6:
                hp = hit[0]
                hn = hit[1].normalized()
                if hn.dot(ray_d) > 0:
                    hn = -hn
            else:
                hit_n = outer_bvh.find_nearest(orig, 0.25)
                if hit_n[0] is not None and hit_n[1] is not None and hit_n[1].length > 1e-6:
                    hp = hit_n[0]
                    hn = hit_n[1].normalized()
                else:
                    hp = orig
                    hn = Vector((0.0, math.sin(ang), math.cos(ang)))
            grid[iv, iu] = (hp.x, hp.y, hp.z)
            hit_nrms[iv, iu] = (hn.x, hn.y, hn.z)

    for _ in range(3):
        nxt = grid.copy()
        for iv in range(1, n_v - 1):
            for iu in range(1, n_u - 1):
                avg = (grid[iv - 1, iu] + grid[iv + 1, iu] + grid[iv, iu - 1] + grid[iv, iu + 1]) * 0.25
                nxt[iv, iu] = grid[iv, iu] * 0.65 + avg * 0.35
        grid = nxt

    tris = []
    for iv in range(n_v - 1):
        for iu in range(n_u - 1):
            a = iv * n_u + iu
            b = a + 1
            c = (iv + 1) * n_u + iu + 1
            d = (iv + 1) * n_u + iu
            tris.append((a, b, c))
            tris.append((a, c, d))
    ot = np.array(tris, dtype=np.int32)
    base_v = grid.reshape(-1, 3)
    sn = compute_smooth_normals(base_v, ot)
    hn_flat = hit_nrms.reshape(-1, 3)
    dot_ok = np.sum(sn * hn_flat, axis=1, keepdims=True)
    sn = np.where(dot_ok < 0.0, -sn, sn)

    offsets = np.zeros((n_v, n_u), dtype=np.float32)
    for iv in range(n_v):
        v = iv / float(n_v - 1)
        end_fade = smoothstep(0.0, 0.07, v) * smoothstep(1.0, 0.93, v)
        for iu in range(n_u):
            u = iu / float(n_u - 1)
            offsets[iv, iu] = 0.0064 + 0.0014 * math.sin(u * math.pi * 4.0) * (0.45 + 0.55 * end_fade)
    ov = base_v + sn * offsets.reshape(-1, 1)

    # Enforce >= 0.0062 m clearance against outer_robe so smoothed sash never clips
    for i in range(ov.shape[0]):
        p_vec = Vector((float(ov[i, 0]), float(ov[i, 1]), float(ov[i, 2])))
        hit_loc, hit_n, _idx, _hit_d = outer_bvh.find_nearest(p_vec, 0.08)
        if hit_loc is not None and hit_n is not None and hit_n.length > 1e-6:
            hn = hit_n.normalized()
            signed_d = (p_vec - hit_loc).dot(hn)
            if signed_d < 0.0062:
                p_vec = hit_loc + hn * 0.0062
                ov[i, 0] = p_vec.x
                ov[i, 1] = p_vec.y
                ov[i, 2] = p_vec.z

    ply_thick = 0.0045
    nv = ov.shape[0]
    back_v = ov - sn * ply_thick
    side_t = []
    for iu in range(n_u - 1):
        a, b = iu, iu + 1
        side_t.append((b, a, a + nv))
        side_t.append((b, a + nv, b + nv))
        a, b = (n_v - 1) * n_u + iu, (n_v - 1) * n_u + iu + 1
        side_t.append((a, b, b + nv))
        side_t.append((a, b + nv, a + nv))
    for iv in range(n_v - 1):
        a, b = iv * n_u, (iv + 1) * n_u
        side_t.append((a, b, b + nv))
        side_t.append((a, b + nv, a + nv))
        a, b = iv * n_u + (n_u - 1), (iv + 1) * n_u + (n_u - 1)
        side_t.append((b, a, a + nv))
        side_t.append((b, a + nv, b + nv))

    all_v = np.concatenate([ov, back_v], axis=0).astype(np.float32)
    all_t = np.concatenate([ot, ot[:, [0, 2, 1]] + nv, np.array(side_t, dtype=np.int32)], axis=0).astype(np.int32)
    return all_v, all_t


def build_conformed_wrist_drape(wrist_p: np.ndarray, hand_verts: np.ndarray, y_cuff: float):
    """Soft gathered cloth curtain tucked inside rear-inboard left wrist cuff."""
    n_u, n_v = 10, 10
    y_top = y_cuff - 0.004
    cx = float(wrist_p[0]) - 0.018
    cz = float(wrist_p[2]) - 0.026
    verts = []
    for iv in range(n_v):
        v = iv / float(n_v - 1)
        y = lerp(y_top, y_top - 0.135, v)
        w = lerp(0.044, 0.068, math.sin(v * math.pi * 0.65)) * (1.0 - smoothstep(0.75, 1.0, v) * 0.22)
        for iu in range(n_u):
            u = iu / float(n_u - 1)
            ang = (u - 0.5) * 1.10
            pleat = math.sin(u * math.pi * 4.0) * 0.005 * (0.3 + v * 0.7)
            px = cx + math.cos(ang) * 0.012 - v * 0.010
            pz = cz + math.sin(ang) * w + pleat - v * 0.014
            verts.append((px, y, pz))
    verts_arr = np.array(verts, dtype=np.float32)

    d2 = np.sum((verts_arr[:, None, :] - hand_verts[None, :, :]) ** 2, axis=2)
    min_d = np.sqrt(d2.min(axis=1))
    for i in range(verts_arr.shape[0]):
        if min_d[i] < 0.024:
            nearest = hand_verts[int(np.argmin(d2[i]))]
            push = verts_arr[i] - nearest
            push[1] = 0.0
            ln = float(np.linalg.norm(push))
            if ln > 1e-5:
                verts_arr[i] += (push / ln) * (0.026 - min_d[i])
            else:
                verts_arr[i, 2] -= 0.026

    tris = []
    for iv in range(n_v - 1):
        for iu in range(n_u - 1):
            a = iv * n_u + iu
            b = a + 1
            c = (iv + 1) * n_u + iu + 1
            d = (iv + 1) * n_u + iu
            tris.append((a, b, c))
            tris.append((a, c, d))
    ot = np.array(tris, dtype=np.int32)
    sn = compute_smooth_normals(verts_arr, ot)
    nv = verts_arr.shape[0]
    back_v = verts_arr - sn * 0.003
    side_t = []
    for iu in range(n_u - 1):
        a, b = iu, iu + 1
        side_t.append((b, a, a + nv))
        side_t.append((b, a + nv, b + nv))
        a, b = (n_v - 1) * n_u + iu, (n_v - 1) * n_u + iu + 1
        side_t.append((a, b, b + nv))
        side_t.append((a, b + nv, a + nv))
    for iv in range(n_v - 1):
        a, b = iv * n_u, (iv + 1) * n_u
        side_t.append((a, b, b + nv))
        side_t.append((a, b + nv, a + nv))
        a, b = iv * n_u + (n_u - 1), (iv + 1) * n_u + (n_u - 1)
        side_t.append((b, a, a + nv))
        side_t.append((b, a + nv, b + nv))
    all_v = np.concatenate([verts_arr, back_v], axis=0).astype(np.float32)
    all_t = np.concatenate([ot, ot[:, [0, 2, 1]] + nv, np.array(side_t, dtype=np.int32)], axis=0).astype(np.int32)
    return all_v, all_t
