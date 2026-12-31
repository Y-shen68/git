import math

import numpy as np
import pytest

from granpack.deposit import deposit
from granpack.geometry import summarize_packing
from granpack.params import ParamError, parse_params

DEMO_DOC = {
    "schema_version": "0.1",
    "box": {"size": [10.0, 10.0, 10.0]},
    "particles": {
        "count": 300,
        "radius": {"type": "uniform", "min": 0.4, "max": 0.6},
    },
    "seed": 42,
    "method": "ballistic_deposition",
}


def test_demo_300_particles_non_overlapping_and_inside():
    params = parse_params(DEMO_DOC)
    result = deposit(params)
    assert result.complete
    assert result.placed == 300
    assert result.xyz.shape == (300, 3)
    stats = summarize_packing(result.xyz, result.placed_radii, params.box_size)
    assert stats["overlaps"] == 0
    assert stats["min_boundary_margin"] >= 0.0
    assert stats["min_gap"] > 0.0
    assert 0.4 <= result.placed_radii.min() and result.placed_radii.max() <= 0.6
    assert 0.0 < stats["solid_fraction"] < 0.8


def test_first_particle_lands_on_floor_with_eps():
    doc = {
        "schema_version": "0.1",
        "box": {"size": [10.0, 10.0, 10.0]},
        "particles": {"count": 1, "radius": {"type": "constant", "value": 1.0}},
        "seed": 7,
    }
    result = deposit(parse_params(doc))
    assert result.placed == 1
    x, y, z = result.xyz[0]
    assert z == pytest.approx(1.0 + 1e-9 * 10.0, abs=1e-15)
    assert 1.0 <= x <= 9.0 and 1.0 <= y <= 9.0


def test_constant_radius_many_particles():
    doc = {
        "schema_version": "0.1",
        "box": {"size": [8.0, 8.0, 6.0]},
        "particles": {"count": 120, "radius": {"type": "constant", "value": 0.5}},
        "seed": 3,
    }
    params = parse_params(doc)
    result = deposit(params)
    assert result.complete and result.placed == 120
    stats = summarize_packing(result.xyz, result.placed_radii, params.box_size)
    assert stats["overlaps"] == 0
    assert stats["min_boundary_margin"] >= 0.0


def test_infeasible_capacity_reports_partial_not_overlap():
    # 2x2x2 箱内只放得下 1 个半径 1 的球（第二个正上方会超出箱顶）
    doc = {
        "schema_version": "0.1",
        "box": {"size": [2.0, 2.0, 2.0]},
        "particles": {"count": 2, "radius": {"type": "constant", "value": 1.0}},
        "seed": 0,
    }
    params = parse_params(doc)
    result = deposit(params)
    assert not result.complete
    assert result.placed == 1
    assert result.failed_index == 1
    assert result.radii.shape == (2,)
    assert result.placed_radii.shape == (1,)
    stats = summarize_packing(result.xyz, result.placed_radii, params.box_size)
    assert stats["overlaps"] == 0


def test_tight_but_feasible_two_spheres_side_by_side():
    # 5x2x2 箱：高度只够放一层，两个半径 1 的球只能沿 x 方向并排
    doc = {
        "schema_version": "0.1",
        "box": {"size": [5.0, 2.0, 2.0]},
        "particles": {"count": 2, "radius": {"type": "constant", "value": 1.0}},
        "seed": 2,  # 该种子首个球落在 x<2，第二个球能在 500 个候选中并排放置
        "candidates": 500,
    }
    params = parse_params(doc)
    result = deposit(params)
    assert result.complete
    assert result.placed == 2
    stats = summarize_packing(result.xyz, result.placed_radii, params.box_size)
    assert stats["overlaps"] == 0
    assert stats["min_boundary_margin"] >= 0.0
    # 两球都在箱底附近（z ≈ 1+eps），不会叠放
    assert result.xyz[:, 2].max() < 1.1


def test_many_seeds_never_overlap():
    for seed in range(20):
        doc = dict(DEMO_DOC, seed=seed)
        params = parse_params(doc)
        result = deposit(params)
        assert result.complete, f"seed={seed} incomplete"
        stats = summarize_packing(result.xyz, result.placed_radii, params.box_size)
        assert stats["overlaps"] == 0, f"seed={seed} overlaps"
        assert stats["min_boundary_margin"] >= -1e-9 * 10, f"seed={seed} boundary"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d["particles"].__setitem__("count", 0),
        lambda d: d["particles"].__setitem__("count", -5),
        lambda d: d["particles"].__setitem__("count", 3.5),
        lambda d: d["particles"]["radius"].__setitem__("max", 0.1),  # min>max
        lambda d: d["particles"]["radius"].__setitem__("min", -1.0),
        lambda d: d["particles"].__setitem__("radius", {"type": "lognormal"}),
        lambda d: d.__setitem__("seed", -1),
        lambda d: d.__setitem__("method", "random_rejection"),
        lambda d: d["box"].__setitem__("size", [10.0, 0.0, 10.0]),
        lambda d: d["box"].__setitem__("size", [10.0, 10.0]),
        lambda d: d.__setitem__("schema_version", "9.9"),
    ],
)
def test_invalid_params_rejected(mutate):
    doc = {
        "schema_version": "0.1",
        "box": {"size": [10.0, 10.0, 10.0]},
        "particles": {"count": 3, "radius": {"type": "uniform", "min": 0.4, "max": 0.6}},
        "seed": 1,
    }
    mutate(doc)
    with pytest.raises(ParamError):
        parse_params(doc)


def test_nan_rejected():
    doc = {
        "schema_version": "0.1",
        "box": {"size": [10.0, 10.0, 10.0]},
        "particles": {"count": 1, "radius": {"type": "constant", "value": math.nan}},
        "seed": 0,
    }
    with pytest.raises(ParamError):
        parse_params(doc)
