import numpy as np
import pytest

from hydro_ops.forcing.temperature_candidates import (
    FAST_METHODS,
    METHODS,
    RANGE_METHODS,
    SOFT_METHODS,
    correct_temperature,
    fixed_pass_range_pull,
    range_penalized_correction,
    remap_reference_temperature,
    vectorized_soft_anchors,
)


@pytest.mark.parametrize("method", METHODS + SOFT_METHODS + RANGE_METHODS + FAST_METHODS)
def test_identity_and_shape(method):
    b = np.tile(280+5*np.sin(np.arange(24)*np.pi/12), (5, 3, 1)).transpose(0, 2, 1)
    result, _ = correct_temperature(b, b.min(axis=1), b.max(axis=1), method)
    np.testing.assert_allclose(result, b)


def test_anchors_hit_extrema_without_claiming_every_hour_is_bounded():
    b = np.tile(280+5*np.sin(np.arange(24)*np.pi/12), (5, 1))[:, :, None]
    shift = np.arange(5)[:, None]
    out, _ = correct_temperature(b, b.min(axis=1)+shift, b.max(axis=1)+shift, "anchors")
    for d in range(5):
        for h in (6, 18):
            assert out[d, h, 0] == pytest.approx(b[d, h, 0]+d)


def test_flat_curve_and_missing_rejection():
    b = np.full((5, 24, 1), 280.)
    out, info = correct_temperature(b, np.full((5, 1), 270.), np.full((5, 1), 290.), "anchors")
    np.testing.assert_allclose(out, b)
    assert info["midpoint_only_fraction"] == 1
    b[1, 2, 0] = np.nan
    with pytest.raises(ValueError):
        correct_temperature(b, np.full((5, 1), 270.), np.full((5, 1), 290.), "anchors")


def test_transition_only_changes_boundary_neighborhood():
    b = np.tile(np.arange(24)+270., (5, 1))[:, :, None]
    lo = b.min(axis=1)+np.arange(5)[:, None]
    hi = b.max(axis=1)+np.arange(5)[:, None]
    independent, _ = correct_temperature(b, lo, hi, "independent")
    out, _ = correct_temperature(b, lo, hi, "transition")
    np.testing.assert_allclose(out[:, 3:21], independent[:, 3:21])


@pytest.mark.parametrize("method", SOFT_METHODS)
def test_soft_conflicts_reduce_added_jump_and_leave_remote_hours_unchanged(method):
    b = np.tile(np.arange(24)+270., (7, 1))[:, :, None]
    shift = np.array([0, 0, 0, 10, 10, 10, 10])[:, None]
    lo, hi = b.min(axis=1)+shift, b.max(axis=1)+shift
    anchors, _ = correct_temperature(b, lo, hi, "anchors")
    soft, info = correct_temperature(b, lo, hi, method)
    assert info["conflicting_anchor_pairs"] == 1
    assert 0 < info["regularized_hour_fraction"] < 1
    assert np.max(abs(np.diff((soft-b).ravel()))) < np.max(abs(np.diff((anchors-b).ravel())))
    np.testing.assert_array_equal(soft[:2], anchors[:2])
    np.testing.assert_array_equal(soft[5:], anchors[5:])


def test_soft_does_not_trigger_on_large_native_front_with_constant_bias():
    b = np.tile(np.arange(24)+270., (5, 1))[:, :, None]
    b[2:] -= 15
    out, info = correct_temperature(b, b.min(axis=1)+3, b.max(axis=1)+3, "soft_4")
    np.testing.assert_allclose(out, b+3)
    assert info["conflicting_anchor_pairs"] == 0


def test_range_penalty_reduces_excursion_without_hard_clipping():
    ref = np.zeros(48)
    ref[24] = -6
    lower, upper = np.full(48, -1.), np.full(48, 10.)
    results = []
    for strength in (4, 16, 64):
        out, success, iterations = range_penalized_correction(
            ref, ref, np.ones(48), np.ones(47)*4, lower, upper, strength)
        assert success and iterations <= 120
        results.append(out.min())
    assert ref.min() < results[0] < results[1] < results[2] < -1


def test_range_penalty_leaves_disconnected_valid_hours_unchanged():
    ref = np.zeros(48)
    ref[24] = -6
    edges = np.zeros(47)
    edges[20:28] = 4
    out, success, _ = range_penalized_correction(
        ref, ref, np.ones(48), edges, np.full(48, -1.), np.full(48, 10.), 16)
    assert success
    np.testing.assert_array_equal(out[:20], ref[:20])
    np.testing.assert_array_equal(out[29:], ref[29:])


def test_fixed_pass_pull_reduces_excursion_and_is_local():
    original = np.zeros((48, 2))
    original[24, 0] = -6
    lows = np.full_like(original, -1)
    highs = np.full_like(original, 10)
    previous = -6
    for passes in (2, 4, 8):
        out = fixed_pass_range_pull(original, lows, highs, passes)
        assert previous < out.min() < -1
        previous = out.min()
        np.testing.assert_array_equal(out[:, 1], original[:, 1])
        np.testing.assert_array_equal(out[:24-passes], original[:24-passes])
    assert original[24, 0] == -6


def test_remapping_masks_empty_and_partial_rows_before_physics():
    from scipy.sparse import csr_matrix
    op = csr_matrix([[1., 0.], [0., 0.], [.25, .25], [.5, .5]])
    out = remap_reference_temperature(op, np.array([[280., 282.]]), np.zeros(4))
    np.testing.assert_allclose(out[0, [0, 3]], [280., 281.])
    assert np.isnan(out[0, [1, 2]]).all()
    with pytest.raises(ValueError, match='positive'):
        remap_reference_temperature(op, np.array([[0., 282.]]), np.zeros(4))


@pytest.mark.parametrize('block', [1, 7, 64])
def test_vectorized_soft_anchors_matches_reference_with_conflicts_and_flat_days(block):
    rng = np.random.default_rng(5931)
    b = 280+rng.normal(0, 5, (6, 24, 19))
    b[2, :, :4] = 280
    lo = b.min(axis=1)+rng.normal(0, 4, (6, 19))
    hi = lo+rng.uniform(2, 30, (6, 19))
    expected, original = correct_temperature(b, lo, hi, 'soft_4')
    actual, info = vectorized_soft_anchors(b, lo, hi, block_cells=block)
    np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-10)
    for key in ['conflicting_anchor_pairs', 'regularized_hour_fraction', 'midpoint_only_fraction']:
        assert info[key] == original[key]
    fast, _ = correct_temperature(b, lo, hi, 'fast_8_vectorized')
    old, _ = correct_temperature(b, lo, hi, 'fast_8')
    np.testing.assert_allclose(fast, old, rtol=0, atol=1e-10)
