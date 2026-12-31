"""几何计算：落点高度、成对间隙、边界裕量、堆积统计。"""

from __future__ import annotations

import math
from typing import Any

import numpy as np


def resting_height(
    x: float, y: float, r: float, centers: np.ndarray, radii: np.ndarray
) -> float:
    """球心在 (x, y)、半径为 r 的球竖直下落后的最低可停留球心高度（z 向上）。

    只考虑 XY 平面距离小于两球半径之和的已有球：若新球落在球 i 的"正上方
    投影"内，则它恰好接触球 i 时的球心高度为 z_i + sqrt((r+r_i)^2 - d_xy^2)。
    箱底为 z=0，因此结果不小于 r。
    """
    z = float(r)
    if len(radii) == 0:
        return z
    dx = centers[:, 0] - x
    dy = centers[:, 1] - y
    d2 = dx * dx + dy * dy
    reach = r + radii
    mask = d2 < reach * reach
    if np.any(mask):
        support = centers[mask, 2] + np.sqrt(
            np.maximum(reach[mask] ** 2 - d2[mask], 0.0)
        )
        z = max(z, float(support.max()))
    return z


def pairwise_min_gap(
    centers: np.ndarray, radii: np.ndarray, atol: float = 0.0
) -> tuple[float, int]:
    """返回 (最小成对间隙, 重叠对数)。间隙 = 球心距 - r_i - r_j。

    间隙 < -atol 才计为重叠（atol 为绝对容差，默认 0 即严格判断）。
    分块向量化计算上三角对，控制峰值内存。颗粒数 < 2 时最小间隙为 inf。
    """
    n = len(radii)
    if n < 2:
        return math.inf, 0
    centers = np.asarray(centers, dtype=np.float64)
    radii = np.asarray(radii, dtype=np.float64)
    min_gap = math.inf
    overlaps = 0
    # 每块最多约 200 万对，diff 张量约 48 MB
    block = max(1, min(n, 2_000_000 // n))
    for start in range(0, n, block):
        stop = min(n, start + block)
        diff = centers[start:stop, None, :] - centers[None, :, :]
        dist = np.sqrt(np.einsum("ijk,ijk->ij", diff, diff))
        gap = dist - radii[start:stop, None] - radii[None, :]
        cols = np.arange(n)[None, :]
        rows = np.arange(start, stop)[:, None]
        gap = np.where(cols > rows, gap, np.inf)
        min_gap = min(min_gap, float(gap.min()))
        overlaps += int(np.sum(gap < -atol))
    return min_gap, overlaps


def boundary_margin(
    centers: np.ndarray, radii: np.ndarray, box_size: tuple[float, float, float]
) -> float:
    """所有球到箱体六个面的最小裕量（>=0 表示完全在箱内）。"""
    n = len(radii)
    if n == 0:
        return math.inf
    lx, ly, lz = box_size
    lo = centers - radii[:, None]
    hi = np.array([lx, ly, lz], dtype=np.float64) - (centers + radii[:, None])
    return float(min(lo.min(), hi.min()))


def summarize_packing(
    centers: np.ndarray,
    radii: np.ndarray,
    box_size: tuple[float, float, float],
) -> dict[str, Any]:
    """引擎写盘前的自检统计。"""
    centers = np.asarray(centers, dtype=np.float64).reshape(-1, 3)
    radii = np.asarray(radii, dtype=np.float64)
    box_volume = float(box_size[0]) * float(box_size[1]) * float(box_size[2])
    # 与独立校验器一致：容差 = 1e-9 * 箱体最大边长
    atol = 1e-9 * max(float(v) for v in box_size)
    min_gap, overlaps = pairwise_min_gap(centers, radii, atol=atol)
    margin = boundary_margin(centers, radii, box_size)
    if len(radii):
        volume = float(np.sum((4.0 / 3.0) * math.pi * radii**3))
        bbox = {
            "min": [float(v) for v in centers.min(axis=0)],
            "max": [float(v) for v in centers.max(axis=0)],
        }
    else:
        volume = 0.0
        bbox = {"min": [], "max": []}
    return {
        "count": int(len(radii)),
        "solid_fraction": volume / box_volume,
        "min_gap": None if math.isinf(min_gap) else min_gap,
        "overlaps": overlaps,
        "min_boundary_margin": None if math.isinf(margin) else margin,
        "bbox": bbox,
    }
