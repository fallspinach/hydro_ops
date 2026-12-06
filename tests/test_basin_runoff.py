import numpy as np
import pytest

from hydro_ops.basin_runoff import coverage_adjustment, local_inflow, temporal_means


def test_inverse_coverage_is_explicit():
    np.testing.assert_allclose(coverage_adjustment([1,.8,.95]),[1,1.25,1/.95])
    with pytest.raises(ValueError):
        coverage_adjustment([0])


def test_fractional_sum_and_missing():
    fields = local_inflow([[10, 20, np.nan]], [[2, 4, 6]], [[1, .5, 0], [0, 0, 1]])
    assert fields['surface_local_inflow'][0, 0] == 20
    assert fields['groundwater_local_inflow'][0, 0] == 4
    assert fields['total_local_inflow'][0, 0] == 24
    assert np.isnan(fields['total_local_inflow'][0, 1])


def test_reductions_and_invalid_weights():
    hours = np.arange(48.).reshape(48, 1)
    np.testing.assert_equal(temporal_means(hours, 24).ravel(), [11.5, 35.5])
    assert temporal_means(hours, 48)[0, 0] == 23.5
    hours[0] = np.nan
    assert np.isnan(temporal_means(hours, 24)[0, 0])
    with pytest.raises(ValueError):
        temporal_means(hours[:25], 24)
    for weights in [[[1.01]], [[-1]], [[0]], [[np.nan]]]:
        with pytest.raises(ValueError):
            local_inflow([[1]], [[1]], weights)


def test_grid_fraction_allocation_without_renormalization():
    from hydro_ops.basin_runoff import allocate_catchment_fractions
    result = allocate_catchment_fractions([0, 0, 1], [.4, .6, .7], [1, .5, 1], 3)
    np.testing.assert_allclose(result, [.7, .7, 0])
    # A clipped catchment stays 70%, not rescaled to 100%.
    with pytest.raises(ValueError):
        allocate_catchment_fractions([0, 0], [.8, .8], [1, 1], 1)
