"""Pure math, numpy geometry, and weight-smoothing helpers (host + Blender safe)."""

from __future__ import annotations

import math
import numpy as np


def clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


def lerp(a, b, t: float):
    return a + (b - a) * t


def smoothstep_arr(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / (e1 - e0 if abs(e1 - e0) > 1e-8 else 1e-8), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def smoothstep(e0: float, e1: float, x: float) -> float:
    t = clamp((x - e0) / (e1 - e0 if abs(e1 - e0) > 1e-8 else 1e-8), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def srgb_to_lin(rgb) -> np.ndarray:
    a = np.clip(np.asarray(rgb, dtype=np.float32), 0.0, 1.0)
    return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)


def rot_x(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]], dtype=np.float32)


def rot_y(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], dtype=np.float32)


def rot_z(a: float) -> np.ndarray:
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=np.float32)


def compute_smooth_normals(verts: np.ndarray, tris: np.ndarray) -> np.ndarray:
    nrms = np.zeros_like(verts, dtype=np.float32)
    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]
    fn = np.cross(v1 - v0, v2 - v0)
    np.add.at(nrms, tris[:, 0], fn)
    np.add.at(nrms, tris[:, 1], fn)
    np.add.at(nrms, tris[:, 2], fn)
    ln = np.linalg.norm(nrms, axis=1, keepdims=True)
    return nrms / np.where(ln > 1e-8, ln, 1.0)


def faces_to_tris(face_list) -> np.ndarray:
    tris = []
    for vi, _ in face_list:
        if len(vi) == 3:
            tris.append((vi[0], vi[1], vi[2]))
        elif len(vi) == 4:
            tris.append((vi[0], vi[1], vi[2]))
            tris.append((vi[0], vi[2], vi[3]))
        else:
            for k in range(1, len(vi) - 1):
                tris.append((vi[0], vi[k], vi[k + 1]))
    return np.array(tris, dtype=np.int32)


def laplacian_smooth_weights(W: np.ndarray, tris: np.ndarray, iters: int = 4, alpha: float = 0.45) -> np.ndarray:
    n = W.shape[0]
    nbrs = [set() for _ in range(n)]
    for a, b, c in tris:
        a, b, c = int(a), int(b), int(c)
        nbrs[a].add(b)
        nbrs[a].add(c)
        nbrs[b].add(a)
        nbrs[b].add(c)
        nbrs[c].add(a)
        nbrs[c].add(b)
    cur = W.copy()
    for _ in range(iters):
        nxt = cur.copy()
        for i in range(n):
            ns = nbrs[i]
            if not ns:
                continue
            avg = cur[list(ns)].mean(axis=0)
            nxt[i] = cur[i] * (1.0 - alpha) + avg * alpha
        s = nxt.sum(axis=1, keepdims=True)
        cur = nxt / np.where(s > 1e-8, s, 1.0)
    return cur


def laplacian_smooth_positions(
    verts: np.ndarray,
    tris: np.ndarray,
    iters: int = 2,
    alpha: float = 0.35,
    pinned_mask=None,
) -> np.ndarray:
    n = verts.shape[0]
    nbrs = [set() for _ in range(n)]
    for a, b, c in tris:
        a, b, c = int(a), int(b), int(c)
        nbrs[a].add(b)
        nbrs[a].add(c)
        nbrs[b].add(a)
        nbrs[b].add(c)
        nbrs[c].add(a)
        nbrs[c].add(b)
    cur = verts.copy()
    for _ in range(iters):
        nxt = cur.copy()
        for i in range(n):
            if pinned_mask is not None and pinned_mask[i]:
                continue
            ns = nbrs[i]
            if not ns:
                continue
            avg = cur[list(ns)].mean(axis=0)
            nxt[i] = cur[i] * (1.0 - alpha) + avg * alpha
        cur = nxt
    return cur


def pack_top4(W: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    n = W.shape[0]
    idx_out = np.zeros((n, 4), dtype=np.uint16)
    wgt_out = np.zeros((n, 4), dtype=np.float32)
    order = np.argsort(-W, axis=1)[:, :4]
    top_w = np.take_along_axis(W, order, axis=1)
    top_w = np.where(top_w > 1e-4, top_w, 0.0)
    s = top_w.sum(axis=1, keepdims=True)
    for i in range(n):
        if s[i, 0] <= 1e-6:
            idx_out[i, 0] = 0
            wgt_out[i, 0] = 1.0
        else:
            idx_out[i] = order[i].astype(np.uint16)
            wgt_out[i] = top_w[i] / s[i, 0]
    return idx_out, wgt_out


def transfer_weights_kdtree(
    src_pos: np.ndarray,
    src_W: np.ndarray,
    dst_pos: np.ndarray,
    k: int = 12,
    chunk: int = 256,
) -> np.ndarray:
    """Pure-numpy exact chunked k-NN inverse-distance weight transfer."""
    n_dst = dst_pos.shape[0]
    n_bones = src_W.shape[1]
    out = np.zeros((n_dst, n_bones), dtype=np.float32)
    for i0 in range(0, n_dst, chunk):
        i1 = min(n_dst, i0 + chunk)
        d2 = np.sum((dst_pos[i0:i1, None, :] - src_pos[None, :, :]) ** 2, axis=2)
        nn = np.argpartition(d2, k, axis=1)[:, :k]
        nn_d = np.sqrt(np.maximum(1e-8, np.take_along_axis(d2, nn, axis=1)))
        inv = 1.0 / (nn_d + 0.008)
        inv /= inv.sum(axis=1, keepdims=True)
        for j in range(i1 - i0):
            out[i0 + j] = (src_W[nn[j]] * inv[j, :, None]).sum(axis=0)
    return out


def merge_meshes(items: list[tuple[np.ndarray, np.ndarray]]) -> tuple[np.ndarray, np.ndarray]:
    vs, ts = [], []
    off = 0
    for v, t in items:
        if v.shape[0] == 0 or t.shape[0] == 0:
            continue
        vs.append(v)
        ts.append(t + off)
        off += v.shape[0]
    return np.concatenate(vs, axis=0), np.concatenate(ts, axis=0)
