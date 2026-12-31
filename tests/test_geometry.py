import math

import numpy as np
import pytest

from granpack.geometry import (
    boundary_margin,
    pairwise_min_gap,
    resting_height,
    summarize_packing,
)
from granpack.params import ParamError, parse_params


def base_doc(**overrides):
    doc = {
        "schema_version": "0.1",
        "box": {"size": [10.0, 10.0, 10.0]},
        "particles": {"count": 10, "radius": {"type": "constant", "value": 1.0}},
        "seed": 1,
        "method": "ballistic_deposition",
    }
    doc.update(overrides)
    return doc


def test_resting_height_floor_when_empty():
    centers = np.zeros((0, 3))
    radii = np.zeros((0,))
    assert resting_height(5.0, 5.0, 1.0, centers, radii) == 1.0


def test_resting_height_stacked_directly_on_top():
    centers = np.array([[5.0, 5.0, 1.0]])
    radii = np.array([1.0])
    # 正上方接触：z = 1 + sqrt((1+1)^2 - 0^2) = 3
    assert resting_height(5.0, 5.0, 1.0, centers, radii) == pytest.approx(3.0, abs=1e-12)


def test_resting_height_offset_contact():
    centers = np.array([[5.0, 5.0, 1.0]])
    radii = np.array([1.0])
    # 水平相距 1：z = 1 + sqrt(4 - 1) = 1 + sqrt(3)
    assert resting_height(6.0, 5.0, 1.0, centers, radii) == pytest.approx(
        1.0 + math.sqrt(3.0), abs=1e-12
    )


def test_resting_height_far_sphere_ignored():
    centers = np.array([[0.0, 0.0, 5.0]])
    radii = np.array([1.0])
    # 水平距离远大于半径和，落到箱底
    assert resting_height(5.0, 5.0, 0.5, centers, radii) == 0.5


def test_resting_height_uses_floor_when_support_lower():
    # 半径 2 的球，水平距离 2.4 处有一个 z=0.5、半径 0.5 的小球：
    # 接触高度 = 0.5 + sqrt(2.5^2 - 2.4^2) = 1.2 < 2，因此由箱底托住，取 2.0
    centers = np.array([[7.4, 5.0, 0.5]])
    radii = np.array([0.5])
    assert resting_height(5.0, 5.0, 2.0, centers, radii) == 2.0


def test_pairwise_min_gap_and_overlap_count():
    centers = np.array([[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [5.0, 0.0, 0.0]])
    radii = np.array([1.0, 1.0, 1.0])
    gap, overlaps = pairwise_min_gap(centers, radii)
    assert gap == pytest.approx(0.0, abs=1e-12)
    assert overlaps == 0

    centers_overlap = np.array([[0.0, 0.0, 0.0], [1.5, 0.0, 0.0]])
    radii_overlap = np.array([1.0, 1.0])
    gap, overlaps = pairwise_min_gap(centers_overlap, radii_overlap)
    assert gap == pytest.approx(-0.5)
    assert overlaps == 1


def test_pairwise_single_particle_is_inf():
    gap, overlaps = pairwise_min_gap(np.zeros((1, 3)), np.array([1.0]))
    assert math.isinf(gap) and overlaps == 0


def test_boundary_margin():
    box = (10.0, 10.0, 10.0)
    centers = np.array([[5.0, 5.0, 5.0]])
    radii = np.array([1.0])
    assert boundary_margin(centers, radii, box) == pytest.approx(4.0)
    centers_bad = np.array([[0.5, 5.0, 5.0]])
    assert boundary_margin(centers_bad, radii, box) == pytest.approx(-0.5)


def test_summarize_solid_fraction():
    box = (10.0, 10.0, 10.0)
    centers = np.array([[5.0, 5.0, 1.0]])
    radii = np.array([1.0])
    stats = summarize_packing(centers, radii, box)
    assert stats["solid_fraction"] == pytest.approx(4.0 / 3.0 * math.pi / 1000.0)
    assert stats["overlaps"] == 0
    assert stats["min_gap"] is None
    assert stats["bbox"] == {"min": [5.0, 5.0, 1.0], "max": [5.0, 5.0, 1.0]}


def test_radius_larger_than_half_box_rejected():
    doc = base_doc(particles={"count": 1, "radius": {"type": "constant", "value": 5.5}})
    with pytest.raises(ParamError):
        parse_params(doc)


def test_radius_exactly_fits_box_allowed():
    doc = base_doc(particles={"count": 1, "radius": {"type": "constant", "value": 5.0}})
    params = parse_params(doc)
    assert params.radius.bounds == (5.0, 5.0)
