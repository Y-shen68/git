"""重力弹道沉积（ballistic deposition）引擎。

逐个颗粒生成：随机取 K 个 XY 候选落点，对每个候选计算竖直下落后能被
箱底或已有球托住的最低球心高度，选最低且不越过箱顶的候选放置。
放置时在接触高度上叠加一个与箱体尺度成比例的安全间隙 eps，避免浮点
误差导致的伪重叠。算法天然保证任意两球不重叠（除非参数不可行而停止）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .params import DepositionParams, RadiusSpec

# 安全间隙相对箱体最大边长的比例
GAP_EPS_FACTOR = 1e-9
# 放置可行性的浮点容差（相对箱体最大边长）
FEASIBILITY_TOL = 1e-12


@dataclass
class DepositionResult:
    """一次沉积的结果。radii 长度为请求数；xyz 长度为实际放置数。"""

    xyz: np.ndarray
    radii: np.ndarray
    requested: int
    placed: int
    failed_index: int | None
    seed: int

    @property
    def complete(self) -> bool:
        return self.failed_index is None

    @property
    def placed_radii(self) -> np.ndarray:
        return self.radii[: self.placed]


def sample_radii(spec: RadiusSpec, count: int, rng: np.random.Generator) -> np.ndarray:
    """按分布采样 count 个半径。"""
    if spec.type == "constant":
        assert spec.value is not None
        return np.full(count, spec.value, dtype=np.float64)
    assert spec.min is not None and spec.max is not None
    return rng.uniform(spec.min, spec.max, size=count).astype(np.float64)


def deposit(params: DepositionParams) -> DepositionResult:
    """执行重力弹道沉积。容量不足时不抛异常，而是返回 placed < requested。"""
    lx, ly, lz = params.box_size
    scale = max(lx, ly, lz)
    eps = GAP_EPS_FACTOR * scale
    k = params.candidates

    rng = np.random.default_rng(params.seed)
    radii = sample_radii(params.radius, params.count, rng)
    centers = np.empty((params.count, 3), dtype=np.float64)

    placed = 0
    failed_index: int | None = None

    for i in range(params.count):
        r = float(radii[i])
        u = rng.random((k, 2))
        xs = r + u[:, 0] * max(lx - 2.0 * r, 0.0)
        ys = r + u[:, 1] * max(ly - 2.0 * r, 0.0)

        if placed == 0:
            zs = np.full(k, r, dtype=np.float64)
        else:
            cx = centers[:placed, 0]
            cy = centers[:placed, 1]
            cz = centers[:placed, 2]
            cr = radii[:placed]
            dx = xs[:, None] - cx[None, :]
            dy = ys[:, None] - cy[None, :]
            d2 = dx * dx + dy * dy
            reach = r + cr[None, :]
            reach2 = reach * reach
            hit = d2 < reach2
            support = cz[None, :] + np.sqrt(np.maximum(reach2 - d2, 0.0))
            support = np.where(hit, support, -np.inf)
            zs = np.maximum(support.max(axis=1), r)

        # 最优（最低）候选若不越过箱顶则放置，否则容量不足。
        # 贴顶/贴底恰好放得下时不再加 eps，避免把刚好合适的球误判为放不下。
        best = int(np.argmin(zs))
        z_rest = float(zs[best])
        if z_rest > lz - r + FEASIBILITY_TOL * scale:
            failed_index = i
            break
        z_place = min(z_rest + eps, lz - r)
        centers[i, 0] = xs[best]
        centers[i, 1] = ys[best]
        centers[i, 2] = z_place
        placed += 1

    return DepositionResult(
        xyz=centers[:placed].copy(),
        radii=radii,
        requested=params.count,
        placed=placed,
        failed_index=failed_index,
        seed=params.seed,
    )
