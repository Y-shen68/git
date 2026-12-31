"""参数文件（schema v0.1）的解析与校验。"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SUPPORTED_SCHEMA = "0.1"
METHOD = "ballistic_deposition"
DEFAULT_CANDIDATES = 50


class ParamError(ValueError):
    """参数文件内容不合法。"""


@dataclass(frozen=True)
class RadiusSpec:
    """颗粒半径分布：constant(value) 或 uniform(min, max)。"""

    type: str
    value: float | None = None
    min: float | None = None
    max: float | None = None

    @property
    def bounds(self) -> tuple[float, float]:
        if self.type == "constant":
            assert self.value is not None
            return self.value, self.value
        assert self.min is not None and self.max is not None
        return self.min, self.max


@dataclass(frozen=True)
class DepositionParams:
    """一次沉积运行所需的全部参数。"""

    box_size: tuple[float, float, float]
    count: int
    radius: RadiusSpec
    seed: int
    method: str = METHOD
    candidates: int = DEFAULT_CANDIDATES
    schema_version: str = SUPPORTED_SCHEMA


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ParamError(f"{name} 必须是数字，实际为 {value!r}")
    result = float(value)
    if not math.isfinite(result):
        raise ParamError(f"{name} 必须是有限数字，实际为 {value!r}")
    return result


def _integer(value: Any, name: str, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ParamError(f"{name} 必须是整数，实际为 {value!r}")
    if value < minimum:
        raise ParamError(f"{name} 必须 >= {minimum}，实际为 {value}")
    return value


def _parse_radius(spec: Any) -> RadiusSpec:
    if not isinstance(spec, dict):
        raise ParamError("particles.radius 必须是对象")
    rtype = spec.get("type")
    if rtype == "constant":
        value = _number(spec.get("value"), "particles.radius.value")
        if value <= 0:
            raise ParamError(f"particles.radius.value 必须 > 0，实际为 {value}")
        return RadiusSpec(type="constant", value=value)
    if rtype == "uniform":
        lo = _number(spec.get("min"), "particles.radius.min")
        hi = _number(spec.get("max"), "particles.radius.max")
        if lo <= 0 or hi <= 0:
            raise ParamError(f"半径必须 > 0，实际 min={lo}, max={hi}")
        if lo > hi:
            raise ParamError(f"particles.radius.min ({lo}) 不能大于 max ({hi})")
        return RadiusSpec(type="uniform", min=lo, max=hi)
    raise ParamError(
        f"particles.radius.type 仅支持 'constant' 或 'uniform'，实际为 {rtype!r}"
    )


def parse_params(data: Any) -> DepositionParams:
    """校验并解析参数文档（已 json.loads 的 dict）。"""
    if not isinstance(data, dict):
        raise ParamError("参数文件顶层必须是 JSON 对象")

    schema = data.get("schema_version", SUPPORTED_SCHEMA)
    if schema != SUPPORTED_SCHEMA:
        raise ParamError(
            f"schema_version 仅支持 {SUPPORTED_SCHEMA!r}，实际为 {schema!r}"
        )

    box = data.get("box")
    if not isinstance(box, dict):
        raise ParamError("缺少 box 对象")
    size = box.get("size")
    if not isinstance(size, list) or len(size) != 3:
        raise ParamError("box.size 必须是长度为 3 的数组 [Lx, Ly, Lz]")
    lx, ly, lz = (_number(v, f"box.size[{i}]") for i, v in enumerate(size))
    for axis, length in zip("xyz", (lx, ly, lz)):
        if length <= 0:
            raise ParamError(f"box.size.{axis} 必须 > 0，实际为 {length}")
    box_size = (lx, ly, lz)

    particles = data.get("particles")
    if not isinstance(particles, dict):
        raise ParamError("缺少 particles 对象")
    count = _integer(particles.get("count"), "particles.count", 1)
    radius = _parse_radius(particles.get("radius"))

    seed = _integer(data.get("seed"), "seed", 0)

    method = data.get("method", METHOD)
    if method != METHOD:
        raise ParamError(f"method 仅支持 {METHOD!r}，实际为 {method!r}")

    candidates = _integer(
        data.get("candidates", DEFAULT_CANDIDATES), "candidates", 1
    )

    rmin, rmax = radius.bounds
    min_dim = min(box_size)
    if rmax > min_dim / 2:
        raise ParamError(
            f"最大颗粒直径 2*rmax={2 * rmax:g} 超过箱体最小边长 {min_dim:g}"
            f"（diameter must be <= min(Lx, Ly, Lz)）"
        )

    return DepositionParams(
        box_size=box_size,
        count=count,
        radius=radius,
        seed=seed,
        method=method,
        candidates=candidates,
        schema_version=SUPPORTED_SCHEMA,
    )


def load_params(path: str | Path) -> DepositionParams:
    """从 JSON 文件读取并校验参数。"""
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ParamError(f"无法读取参数文件 {path}: {exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ParamError(f"参数文件不是合法 JSON: {exc}") from exc
    return parse_params(data)
