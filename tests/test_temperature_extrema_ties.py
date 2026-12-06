import numpy as np
import pytest

from hydro_ops.forcing.temperature_candidates import (
    conflict_strength,
    extrema_hours,
    vectorized_soft_anchors,
)


def test_zero_tolerance_matches_legacy():
    b = np.random.default_rng(1).normal(size=(4, 24, 3))
    lo, hi = extrema_hours(b)
    np.testing.assert_array_equal(lo, b.argmin(axis=1))
    np.testing.assert_array_equal(hi, b.argmax(axis=1))


def test_near_equal_endpoints_choose_earliest_without_modifying_data():
    b = np.full((1, 24, 1), 290.)
    b[0, 0, 0], b[0, 23, 0] = 280.00003, 280.
    original = b.copy()
    assert extrema_hours(b)[0][0, 0] == 23
    assert extrema_hours(b, .001)[0][0, 0] == 0
    np.testing.assert_array_equal(b, original)


@pytest.mark.parametrize('tolerance', [-1., np.nan, np.inf])
def test_bad_tolerance_rejected(tolerance):
    with pytest.raises(ValueError):
        extrema_hours(np.ones((1, 24, 1)), tolerance)


def test_optional_default_preserves_results():
    b = np.random.default_rng(4).normal(280, 3, (4, 24, 2))
    lo, hi = b.min(axis=1)-1, b.max(axis=1)+1
    a, _ = vectorized_soft_anchors(b, lo, hi)
    c, _ = vectorized_soft_anchors(b, lo, hi, extrema_tolerance=0.)
    np.testing.assert_array_equal(a, c)


def test_smooth_trigger_continuity_and_eligibility():
    gap = np.array([3., 3., 3., 3., 3., 7., 0.])
    slope = np.array([.8, .9, 1., 1.1, 1.2, 2., 2.])
    np.testing.assert_allclose(conflict_strength(gap, slope, True), [0, 0, .5, 1, 1, 0, 0])
    assert abs(conflict_strength(np.array([3.]), np.array([1.00003]), True)[0] - .5) < .001
    np.testing.assert_array_equal(conflict_strength(gap, slope), [0, 0, 0, 1, 1, 0, 0])
