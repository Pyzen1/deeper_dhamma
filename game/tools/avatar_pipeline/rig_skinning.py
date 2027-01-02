"""Rigging, pre-posing, finger adduction, eyelid adjustment, and cloth skinning (host + Blender safe)."""

from __future__ import annotations

import numpy as np

from .math_helpers import (
    faces_to_tris,
    laplacian_smooth_weights,
    rot_x,
    rot_y,
    rot_z,
    smoothstep_arr,
    transfer_weights_kdtree,
)
from .mh_loader import BONE_IDX, BONE_SPEC


def joint_center(verts: np.ndarray, skel_data: dict, mh_bone_name: str) -> np.ndarray:
    key = skel_data["bones"][mh_bone_name]["head"]
    idxs = skel_data["joints"][key]
    return verts[idxs].mean(axis=0)


def joint_tail(verts: np.ndarray, skel_data: dict, mh_bone_name: str) -> np.ndarray:
    key = skel_data["bones"][mh_bone_name]["tail"]
    idxs = skel_data["joints"][key]
    return verts[idxs].mean(axis=0)


def lower_eyelids(verts: np.ndarray, body_v_idx: np.ndarray, base_groups: dict) -> None:
    """Softly lowers upper eyelids for serene meditative okkhittacakkhu gaze."""
    for lid_group in ("joint-l-upperlid", "joint-r-upperlid"):
        if lid_group in base_groups:
            lid_vis = np.unique(faces_to_tris(base_groups[lid_group]).reshape(-1))
            lid_c = verts[lid_vis].mean(axis=0)
            dists = np.linalg.norm(verts[body_v_idx] - lid_c, axis=1)
            near = body_v_idx[dists < 0.022]
            falloff = np.clip(1.0 - dists[dists < 0.022] / 0.022, 0.0, 1.0)
            verts[near, 1] -= 0.0022 * falloff
            verts[near, 2] += 0.0008 * falloff


def _rot_from_to(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    an = a / max(1e-8, float(np.linalg.norm(a)))
    bn = b / max(1e-8, float(np.linalg.norm(b)))
    v = np.cross(an, bn)
    c = float(np.dot(an, bn))
    if c > 0.999999:
        return np.eye(3, dtype=np.float32)
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]], dtype=np.float32)
    return np.eye(3, dtype=np.float32) + K + K @ K * (1.0 / (1.0 + c))


def adduct_fingers(verts: np.ndarray, skel_data: dict, mhw_data: dict) -> None:
    """Adducts index, ring, and pinky fingers parallel to the middle finger."""
    finger_deltas = np.zeros_like(verts, dtype=np.float32)
    for side in ("L", "R"):
        d3 = joint_tail(verts, skel_data, f"finger3-3.{side}") - joint_center(verts, skel_data, f"finger3-1.{side}")
        d3 /= max(1e-8, float(np.linalg.norm(d3)))
        for fi in (2, 4, 5):
            piv = joint_center(verts, skel_data, f"finger{fi}-1.{side}")
            di = joint_tail(verts, skel_data, f"finger{fi}-3.{side}") - piv
            di /= max(1e-8, float(np.linalg.norm(di)))
            Ri = _rot_from_to(di, d3)
            wf = np.zeros(verts.shape[0], dtype=np.float32)
            for seg in (1, 2, 3):
                bname = f"finger{fi}-{seg}.{side}"
                for vi, wt in mhw_data["weights"].get(bname, []):
                    wf[int(vi)] += float(wt)
            wf = np.clip(wf, 0.0, 1.0)
            mask = wf > 1e-4
            if np.any(mask):
                rel = verts[mask] - piv
                moved = (rel @ Ri.T) + piv
                finger_deltas[mask] += (moved - verts[mask]) * wf[mask, None]
    verts += finger_deltas


def prepose_body(
    verts: np.ndarray,
    joints: dict[str, np.ndarray],
    mh_weights: np.ndarray,
    arm_rot_l: float,
    forearm_rot_x: float,
    leg_rot_l: float,
) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Deforms vertices & joints cleanly via exact hierarchical LBS from A-pose to relaxed standing."""
    mats: dict[str, np.ndarray] = {}

    def make_local(pivot: np.ndarray, R: np.ndarray) -> np.ndarray:
        M = np.eye(4, dtype=np.float32)
        M[:3, :3] = R
        M[:3, 3] = pivot - R @ pivot
        return M

    for bn in ("pelvis", "spine", "chest", "neck", "head", "clavicle_L", "clavicle_R"):
        mats[bn] = np.eye(4, dtype=np.float32)

    p_ua_l = joints["upper_arm_L"]
    p_fa_l = joints["forearm_L"]
    p_ha_l = joints["hand_L"]
    M_ua_l = make_local(p_ua_l, rot_x(-0.08) @ rot_z(-arm_rot_l))
    mats["upper_arm_L"] = M_ua_l
    p_fa_l_p = (M_ua_l[:3, :3] @ p_fa_l) + M_ua_l[:3, 3]
    M_fa_l = make_local(p_fa_l_p, rot_x(forearm_rot_x) @ rot_z(-0.08)) @ M_ua_l
    mats["forearm_L"] = M_fa_l
    p_ha_l_p = (M_fa_l[:3, :3] @ p_ha_l) + M_fa_l[:3, 3]
    mats["hand_L"] = make_local(p_ha_l_p, rot_y(0.18)) @ M_fa_l

    p_ua_r = joints["upper_arm_R"]
    p_fa_r = joints["forearm_R"]
    p_ha_r = joints["hand_R"]
    M_ua_r = make_local(p_ua_r, rot_x(-0.08) @ rot_z(arm_rot_l))
    mats["upper_arm_R"] = M_ua_r
    p_fa_r_p = (M_ua_r[:3, :3] @ p_fa_r) + M_ua_r[:3, 3]
    M_fa_r = make_local(p_fa_r_p, rot_x(forearm_rot_x) @ rot_z(0.08)) @ M_ua_r
    mats["forearm_R"] = M_fa_r
    p_ha_r_p = (M_fa_r[:3, :3] @ p_ha_r) + M_fa_r[:3, 3]
    mats["hand_R"] = make_local(p_ha_r_p, rot_y(-0.18)) @ M_fa_r

    for side, sgn in (("L", -1.0), ("R", +1.0)):
        p_th = joints[f"thigh_{side}"]
        p_ft = joints[f"foot_{side}"]
        M_th = make_local(p_th, rot_z(sgn * leg_rot_l))
        mats[f"thigh_{side}"] = M_th
        mats[f"shin_{side}"] = M_th
        p_ft_p = (M_th[:3, :3] @ p_ft) + M_th[:3, 3]
        M_ft = make_local(p_ft_p, rot_z(-sgn * leg_rot_l)) @ M_th
        mats[f"foot_{side}"] = M_ft
        mats[f"toe_{side}"] = M_ft

    mats["wrist_drape_L"] = mats["forearm_L"]
    mats["shawl_tail_L"] = mats["chest"]
    mats["skirt_front_L"] = mats["pelvis"]
    mats["skirt_front_R"] = mats["pelvis"]

    M_stack = np.stack([mats[bn] for bn, _ in BONE_SPEC], axis=0)
    v_h = np.concatenate([verts, np.ones((verts.shape[0], 1), dtype=np.float32)], axis=1)
    posed = np.zeros_like(verts)
    for bi in range(len(BONE_SPEC)):
        wb = mh_weights[:, bi]
        mask = wb > 1e-5
        if not np.any(mask):
            continue
        posed[mask] += (v_h[mask] @ M_stack[bi].T)[:, :3] * wb[mask, None]

    new_j = {}
    for bn, _ in BONE_SPEC:
        if bn in ("wrist_drape_L", "shawl_tail_L", "skirt_front_L", "skirt_front_R"):
            continue
        M = mats[bn]
        new_j[bn] = (M[:3, :3] @ joints[bn]) + M[:3, 3]
    new_j["wrist_drape_L"] = new_j["forearm_L"] * 0.15 + new_j["hand_L"] * 0.85 + np.array([0.00, 0.03, -0.025], dtype=np.float32)
    new_j["shawl_tail_L"] = new_j["chest"] + np.array([0.08, 0.06, 0.11], dtype=np.float32)
    new_j["skirt_front_L"] = np.array([new_j["thigh_L"][0], new_j["pelvis"][1] - 0.18, 0.09], dtype=np.float32)
    new_j["skirt_front_R"] = np.array([new_j["thigh_R"][0], new_j["pelvis"][1] - 0.18, 0.09], dtype=np.float32)
    return posed, new_j


def assign_cloth_weights(
    posed_all: np.ndarray,
    mh_weights: np.ndarray,
    body_v_idx: np.ndarray,
    torso_mask: np.ndarray,
    arm_l_mask: np.ndarray,
    arm_r_mask: np.ndarray,
    posed_joints: dict[str, np.ndarray],
    waist_y: float,
    v_arr: np.ndarray,
    t_arr: np.ndarray,
    mask_right_arm: bool = False,
    mask_left_arm: bool = False,
    allow_left_cap: bool = False,
    allow_right_cap: bool = False,
    allow_hands: bool = False,
    is_skirt: bool = False,
    sleeve_side: str | None = None,
) -> np.ndarray:
    sh_l = posed_joints["upper_arm_L"]
    sh_r = posed_joints["upper_arm_R"]

    if sleeve_side == "L":
        src_mask = arm_l_mask | torso_mask
        src_idx = body_v_idx[src_mask[body_v_idx]]
        W = transfer_weights_kdtree(posed_all[src_idx], mh_weights[src_idx], v_arr, k=12)
        for zbone in ("pelvis", "spine", "thigh_L", "thigh_R", "shin_L", "shin_R", "hand_L", "hand_R", "upper_arm_R", "forearm_R", "clavicle_R"):
            W[:, BONE_IDX[zbone]] = 0.0
        rs = W.sum(axis=1, keepdims=True)
        W = np.where(rs > 1e-6, W / np.where(rs > 1e-6, rs, 1.0), 0.0)
        W[rs[:, 0] <= 1e-6, BONE_IDX["forearm_L"]] = 1.0
        return laplacian_smooth_weights(W, t_arr, iters=4, alpha=0.45)

    if sleeve_side == "R":
        src_mask = arm_r_mask | torso_mask
        src_idx = body_v_idx[src_mask[body_v_idx]]
        W = transfer_weights_kdtree(posed_all[src_idx], mh_weights[src_idx], v_arr, k=12)
        for zbone in ("pelvis", "spine", "thigh_L", "thigh_R", "shin_L", "shin_R", "hand_L", "hand_R", "upper_arm_L", "forearm_L", "clavicle_L"):
            W[:, BONE_IDX[zbone]] = 0.0
        rs = W.sum(axis=1, keepdims=True)
        W = np.where(rs > 1e-6, W / np.where(rs > 1e-6, rs, 1.0), 0.0)
        W[rs[:, 0] <= 1e-6, BONE_IDX["forearm_R"]] = 1.0
        return laplacian_smooth_weights(W, t_arr, iters=4, alpha=0.45)

    W = transfer_weights_kdtree(posed_all[body_v_idx], mh_weights[body_v_idx], v_arr, k=12)
    if mask_right_arm:
        if allow_right_cap:
            cap_r = (
                smoothstep_arr(0.11, 0.17, -v_arr[:, 0])
                * smoothstep_arr(float(sh_r[1]) - 0.07, float(sh_r[1]) + 0.01, v_arr[:, 1])
                * 0.42
            )
            keep_ua = W[:, BONE_IDX["upper_arm_R"]] * cap_r
            moved = W[:, BONE_IDX["upper_arm_R"]] - keep_ua
            W[:, BONE_IDX["upper_arm_R"]] = keep_ua
            W[:, BONE_IDX["clavicle_R"]] += moved * 0.45
            W[:, BONE_IDX["chest"]] += moved * 0.55
        else:
            W[:, BONE_IDX["upper_arm_R"]] = 0.0
            W[:, BONE_IDX["clavicle_R"]] *= 0.25
        W[:, BONE_IDX["forearm_R"]] = 0.0
        W[:, BONE_IDX["hand_R"]] = 0.0
    if mask_left_arm:
        if allow_left_cap:
            cap_l = (
                smoothstep_arr(0.11, 0.17, v_arr[:, 0])
                * smoothstep_arr(float(sh_l[1]) - 0.07, float(sh_l[1]) + 0.01, v_arr[:, 1])
                * 0.42
            )
            keep_ua = W[:, BONE_IDX["upper_arm_L"]] * cap_l
            moved = W[:, BONE_IDX["upper_arm_L"]] - keep_ua
            W[:, BONE_IDX["upper_arm_L"]] = keep_ua
            W[:, BONE_IDX["clavicle_L"]] += moved * 0.45
            W[:, BONE_IDX["chest"]] += moved * 0.55
        else:
            W[:, BONE_IDX["upper_arm_L"]] = 0.0
        W[:, BONE_IDX["forearm_L"]] = 0.0
        W[:, BONE_IDX["hand_L"]] = 0.0
    if not allow_hands:
        W[:, BONE_IDX["hand_L"]] = 0.0
        W[:, BONE_IDX["hand_R"]] = 0.0

    below_k_saved = None
    if is_skirt:
        below_w = v_arr[:, 1] < waist_y
        if np.any(below_w):
            idx_b = np.where(below_w)[0]
            yb = v_arr[idx_b, 1]
            xb = v_arr[idx_b, 0]
            knee_y = float(posed_joints["shin_L"][1])
            hip_t = smoothstep_arr(waist_y, waist_y - 0.18, yb)
            knee_t = smoothstep_arr(knee_y + 0.09, knee_y - 0.08, yb)
            seam_half = 0.105 * (1.0 - knee_t) + 0.042 * knee_t
            t_side = np.clip((xb + seam_half) / (2.0 * seam_half), 0.0, 1.0)
            side_l = t_side * t_side * (3.0 - 2.0 * t_side)
            side_r = 1.0 - side_l
            pelv_w = 1.0 - hip_t
            thigh_w = hip_t * (1.0 - knee_t * 0.985)
            shin_w = hip_t * (knee_t * 0.985)
            W[idx_b, :] = 0.0
            W[idx_b, BONE_IDX["pelvis"]] = pelv_w
            W[idx_b, BONE_IDX["thigh_L"]] = thigh_w * side_l
            W[idx_b, BONE_IDX["thigh_R"]] = thigh_w * side_r
            W[idx_b, BONE_IDX["shin_L"]] = shin_w * side_l
            W[idx_b, BONE_IDX["shin_R"]] = shin_w * side_r
            below_k = v_arr[:, 1] < knee_y - 0.04
            if np.any(below_k):
                below_k_saved = (below_k, W[below_k].copy())

    rs = W.sum(axis=1, keepdims=True)
    W = np.where(rs > 1e-6, W / np.where(rs > 1e-6, rs, 1.0), 0.0)
    W[rs[:, 0] <= 1e-6, BONE_IDX["pelvis"]] = 1.0
    if is_skirt:
        W = laplacian_smooth_weights(W, t_arr, iters=1, alpha=0.20)
        if below_k_saved is not None:
            mask_k, saved_k = below_k_saved
            W[mask_k] = saved_k
        return W
    return laplacian_smooth_weights(W, t_arr, iters=4, alpha=0.45)
