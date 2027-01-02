"""64-ray BVHTree Ambient Occlusion baking, character assembly, and binary export (Blender worker)."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import bmesh
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from .cloth_drape import (
    add_solid_hem_rim,
    build_centerline_fn,
    build_conformed_wrist_drape,
    build_sleeve_from_arm,
    build_structured_sanghati,
    enforce_bvh_clearance,
    grid_to_mesh,
    make_bvh,
    polar_envelope_mesh,
    smooth_grid_rows,
)
from .math_helpers import (
    clamp,
    compute_smooth_normals,
    lerp,
    pack_top4,
    smoothstep,
    smoothstep_arr,
    srgb_to_lin,
)
from .mh_loader import BONE_IDX, BONE_SPEC, apply_target, load_makehuman_base
from .rig_skinning import (
    adduct_fingers,
    assign_cloth_weights,
    joint_center,
    lower_eyelids,
    prepose_body,
)

AVATAR_CONFIGS = [
    {
        "role": "bhikkhu",
        "height": 1.74,
        "targets": [
            ("caucasian-male-young.target", 0.62),
            ("african-male-young.target", 0.20),
            ("asian-male-young.target", 0.10),
            ("asian-male-old.target", 0.08),
        ],
        "arm_rot": 0.60,
        "forearm_rot_x": 0.64,
        "leg_rot": 0.085,
        "skin_srgb": (0.68, 0.45, 0.30),
        "scalp_srgb": (0.46, 0.30, 0.20),
        "lip_srgb": (0.55, 0.29, 0.23),
    },
    {
        "role": "bhikkhuni",
        "height": 1.63,
        "targets": [
            ("caucasian-female-young.target", 0.62),
            ("african-female-young.target", 0.20),
            ("asian-female-young.target", 0.10),
            ("asian-female-old.target", 0.08),
        ],
        "arm_rot": 0.58,
        "forearm_rot_x": 0.60,
        "leg_rot": 0.075,
        "skin_srgb": (0.71, 0.49, 0.34),
        "scalp_srgb": (0.48, 0.32, 0.22),
        "lip_srgb": (0.59, 0.31, 0.25),
    },
]


def bake_bvh_ao(parts: list[tuple[str, np.ndarray, np.ndarray, int]]) -> list[np.ndarray]:
    bm = bmesh.new()
    for _, v, t, _ in parts:
        bv = [bm.verts.new((float(p[0]), float(p[1]), float(p[2]))) for p in v]
        for a, b, c in t:
            try:
                bm.faces.new((bv[int(a)], bv[int(b)], bv[int(c)]))
            except ValueError:
                pass
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    bvh = BVHTree.FromBMesh(bm, epsilon=0.0005)
    bm.free()

    n_rays = 64
    golden = math.pi * (3.0 - math.sqrt(5.0))
    hem_dirs = []
    for i in range(n_rays):
        z = (i + 0.5) / n_rays
        r = math.sqrt(max(0.0, 1.0 - z * z))
        phi = golden * i
        hem_dirs.append((math.cos(phi) * r, math.sin(phi) * r, z))

    max_dist = 0.34
    up_ref = Vector((0.0, 1.0, 0.0))
    alt_ref = Vector((1.0, 0.0, 0.0))

    aos = []
    for _, v, t, _ in parts:
        nrms = compute_smooth_normals(v, t)
        ao_arr = np.ones(v.shape[0], dtype=np.float32)
        for i in range(v.shape[0]):
            n = Vector((float(nrms[i, 0]), float(nrms[i, 1]), float(nrms[i, 2])))
            if n.length < 1e-6:
                n = Vector((0.0, 1.0, 0.0))
            else:
                n.normalize()
            orig = Vector((float(v[i, 0]), float(v[i, 1]), float(v[i, 2]))) + n * 0.0028
            ref = alt_ref if abs(n.dot(up_ref)) > 0.90 else up_ref
            t1 = n.cross(ref).normalized()
            t2 = n.cross(t1).normalized()
            hits = 0.0
            for dx, dy, dz in hem_dirs:
                rd = t1 * dx + t2 * dy + n * dz
                hit = bvh.ray_cast(orig, rd, max_dist)
                if hit[0] is not None:
                    hits += 1.0 - clamp(hit[3] / max_dist, 0.0, 1.0) * 0.65
            ao_arr[i] = clamp(1.0 - (hits / n_rays) * 0.85, 0.38, 1.0)
        aos.append(ao_arr)
    return aos


def _pad4(b: bytes) -> bytes:
    rem = len(b) % 4
    return b if rem == 0 else b + b"\x00" * (4 - rem)


def build_character(cfg: dict, mh_base: dict[str, Any], cache_dir: Path, out_dir: Path) -> dict:
    role = cfg["role"]
    is_monk = role == "bhikkhu"
    print(f"\n=== Building MakeHuman CC0 {role} ({cfg['height']}m) ===")

    base_verts = mh_base["base_verts"]
    base_groups = mh_base["base_groups"]
    skel_data = mh_base["skel_data"]
    mhw_data = mh_base["mhw_data"]
    mh_weights = mh_base["mh_weights"]
    body_tris_raw = mh_base["body_tris_raw"]
    l_eye_tris_raw = mh_base["l_eye_tris_raw"]
    r_eye_tris_raw = mh_base["r_eye_tris_raw"]

    # 1. Morph base.obj to authentic South Asian adult male or female
    verts = base_verts.copy()
    for tname, tw in cfg["targets"]:
        apply_target(verts, cache_dir, tname, tw)

    body_v_idx = np.unique(body_tris_raw.reshape(-1))
    verts *= 0.1
    min_y = float(verts[body_v_idx, 1].min())
    verts[:, 1] -= min_y
    cur_h = float(verts[body_v_idx, 1].max())
    verts *= cfg["height"] / cur_h

    raw_joints = {
        "pelvis":      joint_center(verts, skel_data, "root"),
        "spine":       joint_center(verts, skel_data, "spine03"),
        "chest":       joint_center(verts, skel_data, "spine01"),
        "neck":        joint_center(verts, skel_data, "neck01"),
        "head":        joint_center(verts, skel_data, "head"),
        "clavicle_L":  joint_center(verts, skel_data, "clavicle.L"),
        "upper_arm_L": joint_center(verts, skel_data, "upperarm01.L"),
        "forearm_L":   joint_center(verts, skel_data, "lowerarm01.L"),
        "hand_L":      joint_center(verts, skel_data, "wrist.L"),
        "clavicle_R":  joint_center(verts, skel_data, "clavicle.R"),
        "upper_arm_R": joint_center(verts, skel_data, "upperarm01.R"),
        "forearm_R":   joint_center(verts, skel_data, "lowerarm01.R"),
        "hand_R":      joint_center(verts, skel_data, "wrist.R"),
        "thigh_L":     joint_center(verts, skel_data, "upperleg01.L"),
        "shin_L":      joint_center(verts, skel_data, "lowerleg01.L"),
        "foot_L":      joint_center(verts, skel_data, "foot.L"),
        "toe_L":       joint_center(verts, skel_data, "toe1-1.L"),
        "thigh_R":     joint_center(verts, skel_data, "upperleg01.R"),
        "shin_R":      joint_center(verts, skel_data, "lowerleg01.R"),
        "foot_R":      joint_center(verts, skel_data, "foot.R"),
        "toe_R":       joint_center(verts, skel_data, "toe1-1.R"),
    }

    lower_eyelids(verts, body_v_idx, base_groups)
    adduct_fingers(verts, skel_data, mhw_data)

    # 2. Bake natural relaxed standing monastic pose directly as bind pose
    posed_all, posed_joints = prepose_body(
        verts,
        raw_joints,
        mh_weights,
        arm_rot_l=cfg["arm_rot"],
        forearm_rot_x=cfg["forearm_rot_x"],
        leg_rot_l=cfg["leg_rot"],
    )
    min_py = float(posed_all[body_v_idx, 1].min())
    posed_all[:, 1] -= min_py
    for k in posed_joints:
        posed_joints[k][1] -= min_py

    head_y = float(posed_joints["head"][1])
    neck_y = float(posed_joints["neck"][1])
    neck_z = float(posed_joints["neck"][2])
    waist_y = float(posed_joints["pelvis"][1]) + 0.04
    sh_l = posed_joints["upper_arm_L"]
    sh_r = posed_joints["upper_arm_R"]
    el_l = posed_joints["forearm_L"]
    el_r = posed_joints["forearm_R"]
    wr_l = posed_joints["hand_L"]
    wr_r = posed_joints["hand_R"]

    print(f"  Posed wrist_L={np.round(wr_l, 3).tolist()}  wrist_R={np.round(wr_r, 3).tolist()}  head_y={head_y:.3f}  neck_y={neck_y:.3f}")

    torso_mask = np.zeros(posed_all.shape[0], dtype=bool)
    torso_mask[body_v_idx] = (
        (posed_all[body_v_idx, 1] >= waist_y - 0.05)
        & (posed_all[body_v_idx, 1] <= neck_y + 0.02)
        & (mh_weights[body_v_idx, BONE_IDX["upper_arm_L"]] + mh_weights[body_v_idx, BONE_IDX["forearm_L"]] + mh_weights[body_v_idx, BONE_IDX["hand_L"]] < 0.45)
        & (mh_weights[body_v_idx, BONE_IDX["upper_arm_R"]] + mh_weights[body_v_idx, BONE_IDX["forearm_R"]] + mh_weights[body_v_idx, BONE_IDX["hand_R"]] < 0.45)
    )
    arm_l_mask = np.zeros(posed_all.shape[0], dtype=bool)
    arm_l_mask[body_v_idx] = (mh_weights[body_v_idx, BONE_IDX["upper_arm_L"]] + mh_weights[body_v_idx, BONE_IDX["forearm_L"]]) > 0.35
    arm_r_mask = np.zeros(posed_all.shape[0], dtype=bool)
    arm_r_mask[body_v_idx] = (mh_weights[body_v_idx, BONE_IDX["upper_arm_R"]] + mh_weights[body_v_idx, BONE_IDX["forearm_R"]]) > 0.35
    hand_l_mask = np.zeros(posed_all.shape[0], dtype=bool)
    hand_l_mask[body_v_idx] = mh_weights[body_v_idx, BONE_IDX["hand_L"]] > 0.45
    legs_mask = np.zeros(posed_all.shape[0], dtype=bool)
    legs_mask[body_v_idx] = (
        (posed_all[body_v_idx, 1] < waist_y - 0.02)
        & (mh_weights[body_v_idx, BONE_IDX["upper_arm_L"]] + mh_weights[body_v_idx, BONE_IDX["forearm_L"]] + mh_weights[body_v_idx, BONE_IDX["hand_L"]] < 0.25)
        & (mh_weights[body_v_idx, BONE_IDX["upper_arm_R"]] + mh_weights[body_v_idx, BONE_IDX["forearm_R"]] + mh_weights[body_v_idx, BONE_IDX["hand_R"]] < 0.25)
    )

    torso_pts = posed_all[torso_mask]
    arm_l_pts = posed_all[arm_l_mask]
    arm_r_pts = posed_all[arm_r_mask]
    hand_l_pts = posed_all[hand_l_mask]
    legs_pts = posed_all[legs_mask]
    torso_and_legs_pts = np.concatenate([torso_pts, legs_pts], axis=0)

    core_mask = np.zeros(posed_all.shape[0], dtype=bool)
    core_mask[body_v_idx] = (
        (torso_mask[body_v_idx] | legs_mask[body_v_idx])
        & (mh_weights[body_v_idx, BONE_IDX["head"]] <= 0.35)
    )
    cz_at, _cz_at_arr = build_centerline_fn(posed_all[core_mask], 0.08, neck_y + 0.02, n_s=48)
    print(f"  Centerline cz: waist={cz_at(waist_y):+.3f}  chest={cz_at(float(posed_joints['chest'][1])):+.3f}  neck={cz_at(neck_y):+.3f}")

    def make_upper_body_bvh(exclude_right_arm: bool) -> BVHTree:
        arm_r_w = mh_weights[:, BONE_IDX["upper_arm_R"]] + mh_weights[:, BONE_IDX["forearm_R"]] + mh_weights[:, BONE_IDX["hand_R"]]
        arm_l_low_w = mh_weights[:, BONE_IDX["forearm_L"]] + mh_weights[:, BONE_IDX["hand_L"]]
        arm_r_low_w = mh_weights[:, BONE_IDX["forearm_R"]] + mh_weights[:, BONE_IDX["hand_R"]]
        keep = (
            (posed_all[:, 1] >= waist_y - 0.12)
            & (arm_l_low_w < 0.40)
            & (arm_r_low_w < 0.40)
            & (mh_weights[:, BONE_IDX["head"]] < 0.40)
            & ~((posed_all[:, 1] > neck_y + 0.004) & (posed_all[:, 2] > neck_z + 0.070))
        )
        if exclude_right_arm:
            keep &= arm_r_w < 0.35
        tri_m = np.all(keep[body_tris_raw], axis=1)
        return make_bvh(posed_all, body_tris_raw[tri_m])

    def _assign(part_name: str, v_arr: np.ndarray, t_arr: np.ndarray, **kw):
        robe_weights_list[part_name] = assign_cloth_weights(
            posed_all,
            mh_weights,
            body_v_idx,
            torso_mask,
            arm_l_mask,
            arm_r_mask,
            posed_joints,
            waist_y,
            v_arr,
            t_arr,
            **kw,
        )

    # 3. Build continuous surface-conformed monastic robes
    parts: list[tuple[str, np.ndarray, np.ndarray, int]] = []
    robe_weights_list: dict[str, np.ndarray] = {}

    y_in_bot = 0.125 if is_monk else 0.115
    y_outer_bot = 0.215 if is_monk else 0.200
    y_in_top = y_outer_bot + 0.140
    in_v, in_t, in_rg, in_yr, _in_th = polar_envelope_mesh(
        legs_pts,
        y_bot=y_in_bot,
        y_top_fn=lambda _t: y_in_top,
        n_theta=48,
        n_y=12,
        pad_base=0.013,
        extra_flare_bot=0.011,
        max_y_sample=y_in_top + 0.02,
        cz_fn=cz_at,
        fold_fn=lambda y, th, v: math.sin(th * 6.0 + 0.4) * 0.003 * (1.0 - v * 0.65),
    )
    in_rg = np.minimum(in_rg, 0.21)
    in_v, in_t = add_solid_hem_rim(in_v, in_t, 48, 12, thickness=0.0035, bottom=True)
    parts.append(("inner_robe", in_v, in_t, 3))
    _assign("inner_robe", in_v, in_t, mask_right_arm=True, mask_left_arm=True, is_skirt=True)

    def inner_min_r(y: float, th: float) -> float:
        if y > y_in_top + 0.04:
            return 0.0
        fy = clamp((y - in_yr[0]) / max(1e-5, in_yr[-1] - in_yr[0]) * (in_rg.shape[0] - 1), 0.0, in_rg.shape[0] - 1.001)
        th_n = (th % math.tau) / math.tau * in_rg.shape[1]
        it = int(th_n) % in_rg.shape[1]
        return min(0.255, float(in_rg[int(fy), it]) + 0.033)

    def monk_ekamsa_y(th: float) -> float:
        y_left_neck = neck_y + 0.004
        y_right_ax = float(sh_r[1]) - 0.148
        s_t = math.sin(th)
        c_t = abs(math.cos(th))
        return lerp(y_right_ax, y_left_neck, smoothstep(-0.90, 0.90, s_t)) - 0.012 * c_t * (1.0 - abs(s_t))

    if is_monk:
        monk_upper_bvh = make_upper_body_bvh(exclude_right_arm=True)
        n_t = 64
        n_low = 30
        n_dome = 10
        n_y_tot = n_low + n_dome
        thetas = np.linspace(0.0, math.tau, n_t, endpoint=False)

        env_pts = np.concatenate([
            torso_and_legs_pts,
            arm_l_pts[arm_l_pts[:, 1] >= float(sh_l[1]) - 0.055],
        ], axis=0)

        p_top = np.zeros((n_t, 3), dtype=np.float32)
        for it, th in enumerate(thetas):
            th_f = float(th)
            y_e = monk_ekamsa_y(th_f)
            cz_e = cz_at(y_e)
            orig = Vector((math.sin(th_f) * 0.45, y_e, cz_e + math.cos(th_f) * 0.45))
            aim = Vector((0.0, y_e, cz_e))
            ray_d = (aim - orig).normalized()
            hit = monk_upper_bvh.ray_cast(orig, ray_d, 0.45)
            if hit[0] is not None:
                dx_h = float(hit[0].x)
                dz_h = float(hit[0].z) - cz_e
                r_h = math.hypot(dx_h, dz_h) + 0.0068
            else:
                r_h = 0.072 if math.sin(th_f) > 0.35 else 0.140
            p_top[it] = (math.sin(th_f) * r_h, y_e, cz_e + math.cos(th_f) * r_h)

        def monk_mid_y(th: float) -> float:
            y_e = monk_ekamsa_y(th)
            s_t = math.sin(th)
            return lerp(y_e - 0.09, float(sh_l[1]) - 0.005, smoothstep(-0.35, 0.65, s_t))

        low_v, _low_t, _rg, _yr, _th = polar_envelope_mesh(
            env_pts,
            y_bot=0.215,
            y_top_fn=monk_mid_y,
            n_theta=n_t,
            n_y=n_low,
            pad_base=0.011,
            extra_flare_bot=0.024,
            min_r_fn=inner_min_r,
            cz_fn=cz_at,
            fold_fn=lambda y, th, v: (
                math.sin(y * 32.0 - math.sin(th) * 4.2) * 0.0055 * smoothstep(waist_y - 0.05, float(sh_l[1]) - 0.06, y)
                + (math.sin(th * 8.0 + 0.5) * 0.0085 + math.cos(th * 13.0 - 0.7) * 0.0038) * (1.0 - smoothstep(waist_y - 0.12, waist_y + 0.25, y))
            ),
        )
        grid_v = np.zeros((n_y_tot, n_t, 3), dtype=np.float32)
        grid_v[:n_low] = low_v.reshape(n_low, n_t, 3)

        for idm in range(n_dome):
            s = (idm + 1) / float(n_dome)
            iy = n_low + idm
            for it, th in enumerate(thetas):
                p0 = grid_v[n_low - 1, it]
                p1 = p_top[it]
                s_t = math.sin(float(th))
                dome_w = smoothstep(-0.15, 0.45, s_t)
                u_xz = lerp(s, s ** 1.15, dome_w)
                u_y = lerp(s, 1.0 - (1.0 - s) ** 1.45, dome_w)
                grid_v[iy, it, 0] = lerp(float(p0[0]), float(p1[0]), u_xz)
                grid_v[iy, it, 1] = lerp(float(p0[1]), float(p1[1]), u_y)
                grid_v[iy, it, 2] = lerp(float(p0[2]), float(p1[2]), u_xz)

        enforce_bvh_clearance(
            grid_v, monk_upper_bvh, 26, n_y_tot,
            min_clear=0.0085, top_down_x_min=0.04, top_down_y_min=float(sh_l[1]) - 0.03, top_down_ray_y=neck_y + 0.06,
        )
        smooth_grid_rows(grid_v, 28, n_y_tot - 1, iters=2, alpha=0.40)
        enforce_bvh_clearance(
            grid_v, monk_upper_bvh, 26, n_y_tot,
            min_clear=0.0085, top_down_x_min=0.04, top_down_y_min=float(sh_l[1]) - 0.03, top_down_ray_y=neck_y + 0.06,
        )

        out_v, out_t = grid_to_mesh(grid_v)
        out_v, out_t = add_solid_hem_rim(out_v, out_t, n_t, n_y_tot, thickness=0.0040, bottom=True, top=True)

        sl_v, sl_t = build_sleeve_from_arm(
            arm_l_pts, sh_l, el_l, wr_l, side=+1.0,
            y_cuff=float(wr_l[1]) + 0.034,
            y_top=float(sh_l[1]) + 0.006,
            pad_top=0.010, pad_cuff=0.013,
            cap_taper_start=0.80, cap_taper_len=0.26,
            rim_bottom=True, rim_top=False,
        )
        wd_v, wd_t = build_conformed_wrist_drape(wr_l, hand_l_pts, float(wr_l[1]) + 0.034)

        parts.append(("outer_robe", out_v, out_t, 1))
        _assign("outer_robe", out_v, out_t, mask_right_arm=True, mask_left_arm=True, allow_left_cap=True, is_skirt=True)

        parts.append(("sleeve_L", sl_v, sl_t, 1))
        _assign("sleeve_L", sl_v, sl_t, mask_right_arm=True, mask_left_arm=False, sleeve_side="L")

        parts.append(("wrist_drape_L", wd_v, wd_t, 1))
        wd_w = np.zeros((wd_v.shape[0], len(BONE_SPEC)), dtype=np.float32)
        td = smoothstep_arr(float(wr_l[1]) + 0.034, float(wr_l[1]) - 0.11, wd_v[:, 1])
        wd_w[:, BONE_IDX["forearm_L"]] = 1.0 - td * 0.65
        wd_w[:, BONE_IDX["wrist_drape_L"]] = td * 0.65
        robe_weights_list["wrist_drape_L"] = wd_w

        sg_v, sg_t = build_structured_sanghati(out_v, out_t, waist_y, sh_l, neck_y, cz_at)
        parts.append(("sanghati_L", sg_v, sg_t, 2))
        _assign("sanghati_L", sg_v, sg_t, mask_right_arm=True, mask_left_arm=True, allow_left_cap=True)
    else:
        nun_upper_bvh = make_upper_body_bvh(exclude_right_arm=False)
        n_t = 64
        n_low = 32
        n_dome = 8
        n_y_tot = n_low + n_dome
        thetas = np.linspace(0.0, math.tau, n_t, endpoint=False)

        cz_neck = cz_at(neck_y)
        n_pts = posed_all[body_v_idx]
        n_pts = n_pts[(np.abs(n_pts[:, 1] - neck_y) <= 0.016) & (np.hypot(n_pts[:, 0], n_pts[:, 2] - cz_neck) < 0.090)]
        if n_pts.shape[0] < 12:
            n_pts = posed_all[body_v_idx]
        nt_th = np.arctan2(n_pts[:, 0], n_pts[:, 2] - cz_neck)
        nt_r = np.hypot(n_pts[:, 0], n_pts[:, 2] - cz_neck)
        r_neck = np.zeros(n_t, dtype=np.float32)
        n_valid = np.zeros(n_t, dtype=bool)
        for it, th in enumerate(thetas):
            dt = np.abs(np.arctan2(np.sin(nt_th - float(th)), np.cos(nt_th - float(th))))
            tm = dt <= (math.tau / n_t * 1.8)
            if np.any(tm):
                r_neck[it] = float(np.percentile(nt_r[tm], 90))
                n_valid[it] = True
        if np.any(n_valid) and not np.all(n_valid):
            pop = np.where(n_valid)[0]
            for it in range(n_t):
                if not n_valid[it]:
                    dl = (it - pop) % n_t
                    dr = (pop - it) % n_t
                    r_neck[it] = lerp(float(r_neck[pop[int(np.argmin(dl))]]), float(r_neck[pop[int(np.argmin(dr))]]), float(dl.min()) / max(1e-5, float(dl.min() + dr.min())))
        elif not np.any(n_valid):
            r_neck[:] = 0.056
        for _ in range(4):
            r_neck = (np.roll(r_neck, -1) + 2.0 * r_neck + np.roll(r_neck, 1)) * 0.25
        r_collar = r_neck + 0.010

        env_pts = np.concatenate([
            torso_and_legs_pts,
            arm_l_pts[arm_l_pts[:, 1] >= float(sh_l[1]) - 0.055],
            arm_r_pts[arm_r_pts[:, 1] >= float(sh_r[1]) - 0.055],
        ], axis=0)

        y_sh = float(sh_l[1]) + 0.004
        low_v, _low_t, _rg, _yr, _th = polar_envelope_mesh(
            env_pts,
            y_bot=0.200,
            y_top_fn=lambda _t: y_sh,
            n_theta=n_t,
            n_y=n_low,
            pad_base=0.010,
            extra_flare_bot=0.022,
            min_r_fn=inner_min_r,
            cz_fn=cz_at,
            fold_fn=lambda y, th, v: (
                math.sin(y * 28.0 - math.sin(th) * 3.8) * 0.0048 * smoothstep(waist_y - 0.04, y_sh - 0.06, y)
                + (math.sin(th * 9.0 + 0.3) * 0.0085 + math.cos(th * 14.0 - 0.6) * 0.0038) * (1.0 - smoothstep(waist_y - 0.10, waist_y + 0.25, y))
            ),
        )
        grid_v = np.zeros((n_y_tot, n_t, 3), dtype=np.float32)
        grid_v[:n_low] = low_v.reshape(n_low, n_t, 3)

        for idm in range(n_dome):
            s = (idm + 1) / float(n_dome)
            u_xz = s ** 1.15
            u_y = 1.0 - (1.0 - s) ** 1.45
            iy = n_low + idm
            for it, th in enumerate(thetas):
                th_f = float(th)
                p0 = grid_v[n_low - 1, it]
                y_col = neck_y + 0.003 - 0.013 * max(0.0, math.cos(th_f))
                cz_col = cz_at(y_col)
                p1 = (math.sin(th_f) * float(r_collar[it]), y_col, cz_col + math.cos(th_f) * float(r_collar[it]))
                grid_v[iy, it, 0] = lerp(float(p0[0]), p1[0], u_xz)
                grid_v[iy, it, 1] = lerp(float(p0[1]), p1[1], u_y)
                grid_v[iy, it, 2] = lerp(float(p0[2]), p1[2], u_xz)

        enforce_bvh_clearance(
            grid_v, nun_upper_bvh, 28, n_y_tot,
            min_clear=0.0085, top_down_x_min=None, top_down_y_min=float(sh_l[1]) - 0.04, top_down_ray_y=neck_y + 0.06,
        )
        smooth_grid_rows(grid_v, 30, n_y_tot - 1, iters=2, alpha=0.42)
        enforce_bvh_clearance(
            grid_v, nun_upper_bvh, 28, n_y_tot,
            min_clear=0.0085, top_down_x_min=None, top_down_y_min=float(sh_l[1]) - 0.04, top_down_ray_y=neck_y + 0.06,
        )

        out_base_v, out_base_t = grid_to_mesh(grid_v)
        out_nrms_base = compute_smooth_normals(out_base_v, out_base_t).reshape(n_y_tot, n_t, 3)

        out_v, out_t = add_solid_hem_rim(out_base_v, out_base_t, n_t, n_y_tot, thickness=0.0036, bottom=True, top=True)
        parts.append(("outer_robe", out_v, out_t, 1))
        _assign(
            "outer_robe", out_v, out_t,
            mask_right_arm=True, mask_left_arm=True,
            allow_left_cap=True, allow_right_cap=True,
            is_skirt=True,
        )

        sl_l_v, sl_l_t = build_sleeve_from_arm(
            arm_l_pts, sh_l, el_l, wr_l, side=+1.0,
            y_cuff=float(wr_l[1]) + 0.028, y_top=float(sh_l[1]) + 0.006,
            pad_top=0.010, pad_cuff=0.012, cap_taper_start=0.80, cap_taper_len=0.26,
            rim_bottom=True, rim_top=False,
        )
        sl_r_v, sl_r_t = build_sleeve_from_arm(
            arm_r_pts, sh_r, el_r, wr_r, side=-1.0,
            y_cuff=float(wr_r[1]) + 0.028, y_top=float(sh_r[1]) + 0.006,
            pad_top=0.010, pad_cuff=0.012, cap_taper_start=0.80, cap_taper_len=0.26,
            rim_bottom=True, rim_top=False,
        )
        parts.append(("sleeve_L", sl_l_v, sl_l_t, 1))
        _assign("sleeve_L", sl_l_v, sl_l_t, mask_right_arm=True, mask_left_arm=False, sleeve_side="L")
        parts.append(("sleeve_R", sl_r_v, sl_r_t, 1))
        _assign("sleeve_R", sl_r_v, sl_r_t, mask_right_arm=False, mask_left_arm=True, sleeve_side="R")

        n_sh = 18
        sh_grid = np.zeros((n_sh, n_t, 3), dtype=np.float32)
        for it, th in enumerate(thetas):
            th_f = float(th)
            y_hem = waist_y + 0.04 - 0.10 * math.sin(th_f - 0.35)
            col_ys = grid_v[:, it, 1]
            y_top_c = float(col_ys[-1])
            for is_ in range(n_sh):
                v_s = is_ / float(n_sh - 1)
                y_q = lerp(y_hem, y_top_c, v_s)
                px = float(np.interp(y_q, col_ys, grid_v[:, it, 0]))
                py = float(y_q)
                pz = float(np.interp(y_q, col_ys, grid_v[:, it, 2]))
                nx = float(np.interp(y_q, col_ys, out_nrms_base[:, it, 0]))
                ny = float(np.interp(y_q, col_ys, out_nrms_base[:, it, 1]))
                nz = float(np.interp(y_q, col_ys, out_nrms_base[:, it, 2]))
                nl = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
                nx /= nl
                ny /= nl
                nz /= nl
                offset = 0.0008 + 0.0045 * smoothstep(0.0, 0.16, v_s) + 0.0022 * math.sin(v_s * math.pi * 5.0) * smoothstep(0.45, 0.95, v_s)
                sh_grid[is_, it] = (px + nx * offset, py + ny * offset, pz + nz * offset)

        sh_v, sh_t = grid_to_mesh(sh_grid)
        sh_v, sh_t = add_solid_hem_rim(sh_v, sh_t, n_t, n_sh, thickness=0.0030, bottom=False, top=True)
        parts.append(("shawl_wrap", sh_v, sh_t, 2))
        _assign(
            "shawl_wrap", sh_v, sh_t,
            mask_right_arm=True, mask_left_arm=True,
            allow_left_cap=True, allow_right_cap=True,
        )

        col_v, col_t, _, _, _ = polar_envelope_mesh(
            n_pts,
            y_bot=neck_y - 0.012,
            y_top_fn=lambda th: neck_y + 0.007 - 0.006 * max(0.0, math.cos(th)),
            n_theta=32,
            n_y=6,
            pad_base=0.0042,
            max_y_sample=neck_y + 0.02,
            smooth_iters=2,
            cz_fn=cz_at,
        )
        col_v, col_t = add_solid_hem_rim(col_v, col_t, 32, 6, thickness=0.0022, bottom=False, top=True)
        parts.append(("inner_collar", col_v, col_t, 3))
        _assign("inner_collar", col_v, col_t, mask_right_arm=True, mask_left_arm=True)

    # 4. Cull hidden interior body faces (generous overlap margins prevent edge holes!)
    keep_vert = np.zeros(posed_all.shape[0], dtype=bool)
    for vi in body_v_idx:
        p = posed_all[vi]
        if is_monk:
            if (
                mh_weights[vi, BONE_IDX["upper_arm_R"]]
                + mh_weights[vi, BONE_IDX["forearm_R"]]
                + mh_weights[vi, BONE_IDX["hand_R"]]
                + mh_weights[vi, BONE_IDX["clavicle_R"]]
            ) > 0.05:
                keep_vert[vi] = True
                continue
            th = math.atan2(float(p[0]), float(p[2]) - cz_at(float(p[1])))
            if p[1] >= monk_ekamsa_y(th) - 0.065 and p[0] < 0.145:
                keep_vert[vi] = True
                continue
        if p[1] >= head_y - 0.055 or (
            p[1] >= neck_y - 0.055 and math.hypot(float(p[0]), float(p[2]) - cz_at(neck_y)) < 0.115
        ):
            keep_vert[vi] = True
        elif p[1] <= (0.195 if is_monk else 0.185):
            keep_vert[vi] = True
        elif (
            mh_weights[vi, BONE_IDX["hand_L"]] > 0.05
            or mh_weights[vi, BONE_IDX["hand_R"]] > 0.05
            or (mh_weights[vi, BONE_IDX["forearm_L"]] > 0.25 and p[1] <= float(wr_l[1]) + 0.11)
            or (mh_weights[vi, BONE_IDX["forearm_R"]] > 0.25 and p[1] <= float(wr_r[1]) + 0.11)
        ):
            keep_vert[vi] = True

    kept_body_tris = body_tris_raw[np.any(keep_vert[body_tris_raw], axis=1)]
    used_bv = np.unique(kept_body_tris.reshape(-1))
    b_remap = {int(old): i for i, old in enumerate(used_bv)}
    b_pos = posed_all[used_bv]
    b_tris = np.vectorize(lambda x: b_remap[int(x)], otypes=[np.int32])(kept_body_tris)
    b_W = mh_weights[used_bv]

    eye_parts = []
    for ename, etris_raw in (("eye_L", l_eye_tris_raw), ("eye_R", r_eye_tris_raw)):
        e_used = np.unique(etris_raw.reshape(-1))
        e_remap = {int(old): i for i, old in enumerate(e_used)}
        e_pos = posed_all[e_used]
        e_tris = np.vectorize(lambda x: e_remap[int(x)], otypes=[np.int32])(etris_raw)
        e_W = np.zeros((e_pos.shape[0], len(BONE_SPEC)), dtype=np.float32)
        e_W[:, BONE_IDX["head"]] = 1.0
        eye_parts.append((ename, e_pos, e_tris, e_W))

    all_parts_for_ao = [("body", b_pos, b_tris, 0)] + parts + [(ep[0], ep[1], ep[2], 4) for ep in eye_parts]
    print(f"  Baking 64-ray BVHTree Ambient Occlusion across {len(all_parts_for_ao)} meshes...")
    ao_lists = bake_bvh_ao(all_parts_for_ao)

    skin_lin = srgb_to_lin(cfg["skin_srgb"])
    scalp_lin = srgb_to_lin(cfg["scalp_srgb"])
    brow_lin = srgb_to_lin((0.18, 0.12, 0.09))
    lip_lin = srgb_to_lin(cfg["lip_srgb"])
    iris_lin = srgb_to_lin((0.17, 0.10, 0.06))
    pupil_lin = srgb_to_lin((0.025, 0.020, 0.018))
    sclera_lin = srgb_to_lin((0.88, 0.84, 0.80))

    head_c = posed_joints["head"]
    l_eye_c = posed_all[np.unique(l_eye_tris_raw.reshape(-1))].mean(axis=0)
    r_eye_c = posed_all[np.unique(r_eye_tris_raw.reshape(-1))].mean(axis=0)
    eye_y = 0.5 * (float(l_eye_c[1]) + float(r_eye_c[1]))
    eye_z = 0.5 * (float(l_eye_c[2]) + float(r_eye_c[2]))

    all_pos, all_nrm, all_uv, all_col, all_sw, all_si = [], [], [], [], [], []
    idx_by_mat: dict[int, list[int]] = {0: [], 1: [], 2: [], 3: [], 4: []}
    v_off = 0

    for p_idx, (pname, vp, tp, mat_idx) in enumerate(all_parts_for_ao):
        nrms = compute_smooth_normals(vp, tp)
        ao = ao_lists[p_idx]

        if pname == "body":
            W_mat = b_W
            cols = np.zeros((vp.shape[0], 3), dtype=np.float32)
            for i in range(vp.shape[0]):
                p = vp[i]
                c = skin_lin.copy()
                if p[1] > head_y - 0.04:
                    dy_f = float(p[2] - head_c[2])
                    hairline = eye_y + 0.052 + max(0.0, dy_f) * 0.14 - max(0.0, -dy_f) * 0.36
                    sc_t = smoothstep(hairline - 0.018, hairline + 0.024, float(p[1]))
                    c = c * (1.0 - sc_t) + scalp_lin * sc_t
                    if p[2] > eye_z - 0.012:
                        for ex_c in (float(l_eye_c[0]), float(r_eye_c[0])):
                            bd = math.hypot((p[0] - ex_c) / 0.024, (p[1] - (eye_y + 0.022)) / 0.008)
                            if bd < 1.0:
                                bt = (1.0 - bd) ** 1.3 * 0.45
                                c = c * (1.0 - bt) + brow_lin * bt
                    if p[2] > eye_z - 0.010:
                        ld = math.hypot(p[0] / 0.026, (p[1] - (eye_y - 0.062)) / 0.011)
                        if ld < 1.0:
                            lt = (1.0 - ld) * 0.50
                            c = c * (1.0 - lt) + lip_lin * lt
                c *= 0.36 + ao[i] * 0.64
                cols[i] = c
        elif mat_idx == 4:
            W_mat = eye_parts[0 if pname == "eye_L" else 1][3]
            ec = l_eye_c if pname == "eye_L" else r_eye_c
            cols = np.zeros((vp.shape[0], 3), dtype=np.float32)
            for i in range(vp.shape[0]):
                d = vp[i] - ec
                r_ax = math.hypot(float(d[0]), float(d[1]))
                if d[2] > 0.004:
                    if r_ax < 0.0032:
                        c = pupil_lin
                    elif r_ax < 0.0068:
                        c = iris_lin * (0.75 + 0.25 * (r_ax / 0.0068))
                    else:
                        c = sclera_lin * (0.88 + 0.12 * ao[i])
                else:
                    c = sclera_lin * 0.85
                cols[i] = c
        else:
            W_mat = robe_weights_list[pname]
            luma = np.clip(0.36 + ao * 0.66, 0.36, 1.02)
            cols = np.stack([luma, luma * 0.99, luma * 0.97], axis=1).astype(np.float32)

        si, sw = pack_top4(W_mat)
        all_pos.append(vp.astype(np.float32))
        all_nrm.append(nrms.astype(np.float32))
        if mat_idx in (0, 4):
            all_uv.append(np.stack([vp[:, 0] * 2.0, vp[:, 1] * 2.0], axis=1).astype(np.float32))
        else:
            th_uv = np.arctan2(vp[:, 0], vp[:, 2]) / math.tau
            all_uv.append(np.stack([th_uv * 2.2, vp[:, 1] * 1.4], axis=1).astype(np.float32))
        all_col.append(np.clip(cols, 0.0, 1.0).astype(np.float32))
        all_sw.append(sw.astype(np.float32))
        all_si.append(si.astype(np.uint16))

        idx_by_mat[mat_idx].extend((tp + v_off).reshape(-1).tolist())
        v_off += vp.shape[0]

    pos_f = np.concatenate(all_pos, axis=0)
    nrm_f = np.concatenate(all_nrm, axis=0)
    uv_f = np.concatenate(all_uv, axis=0)
    col_f = np.concatenate(all_col, axis=0)
    sw_f = np.concatenate(all_sw, axis=0)
    si_f = np.concatenate(all_si, axis=0)

    all_idx: list[int] = []
    groups = []
    for mat_idx in (0, 1, 2, 3, 4):
        lst = idx_by_mat[mat_idx]
        if not lst:
            continue
        groups.append({"start": len(all_idx), "count": len(lst), "materialIndex": mat_idx})
        all_idx.extend(lst)

    use_u32 = v_off > 65535
    idx_arr = np.array(all_idx, dtype=np.uint32 if use_u32 else np.uint16)

    chunks = {}
    blob = bytearray()
    for key, raw in [
        ("position", pos_f.tobytes()),
        ("normal", nrm_f.tobytes()),
        ("uv", uv_f.tobytes()),
        ("color", col_f.tobytes()),
        ("skinWeight", sw_f.tobytes()),
        ("skinIndex", si_f.tobytes()),
        ("index", idx_arr.tobytes()),
    ]:
        off = len(blob)
        blob.extend(_pad4(raw))
        chunks[key] = {"byteOffset": off, "byteLength": len(raw)}

    bin_path = out_dir / f"{role}.bin"
    bin_path.write_bytes(blob)
    sha12 = hashlib.sha256(blob).hexdigest()[:12]

    bone_meta = []
    for bname, parent in BONE_SPEC:
        wp = posed_joints[bname].tolist()
        if parent is None:
            lp = wp
            pi = -1
        else:
            pp = posed_joints[parent].tolist()
            lp = [wp[0] - pp[0], wp[1] - pp[1], wp[2] - pp[2]]
            pi = BONE_IDX[parent]
        bone_meta.append({
            "name": bname,
            "parent": pi,
            "pos": [round(lp[0], 5), round(lp[1], 5), round(lp[2], 5)],
            "worldPos": [round(wp[0], 5), round(wp[1], 5), round(wp[2], 5)],
        })

    tri_count = len(all_idx) // 3
    print(f"  EXPORTED {bin_path.name}: {v_off:,} verts, {tri_count:,} tris, {len(blob):,} bytes")
    return {
        "bin": f"{role}.bin",
        "vertexCount": int(v_off),
        "indexCount": int(len(all_idx)),
        "indexType": "uint32" if use_u32 else "uint16",
        "byteLength": len(blob),
        "sha256": sha12,
        "buffers": chunks,
        "groups": groups,
        "bones": bone_meta,
        "height": cfg["height"],
    }


def run_blender_worker(cache_dir: Path, out_dir: Path) -> int:
    mh_base = load_makehuman_base(cache_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schemaVersion": 1,
        "generator": "tools/build_avatars.py (MakeHuman CC0 1.0 + Blender 5.2.1 LTS)",
        "materials": ["skin", "outer_robe", "shawl_accent", "inner_robe", "eye"],
        "roles": {},
    }
    for cfg in AVATAR_CONFIGS:
        manifest["roles"][cfg["role"]] = build_character(cfg, mh_base, cache_dir, out_dir)

    meta_path = out_dir / "avatars.json"
    meta_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    total_kb = sum((out_dir / f"{r}.bin").stat().st_size for r in manifest["roles"]) / 1024
    print(f"\nDONE! Wrote {meta_path.name} + binary MakeHuman CC0 avatars ({total_kb:.1f} KB total)")
    return 0
