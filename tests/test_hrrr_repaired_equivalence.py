import importlib.util
from pathlib import Path

import numpy as np
import pytest


@pytest.fixture
def compare(monkeypatch):
    directory = Path(__file__).resolve().parents[1]/'bin'
    monkeypatch.syspath_prepend(str(directory))
    spec = importlib.util.spec_from_file_location('hrrr_trial', directory/'validate_hrrr_repaired_temperature.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.baseline_tile_error


def test_empty_tile_keeps_zero_sample_counts(compare):
    tile = np.full((120, 3), np.nan)
    error, counts = compare(tile, tile.copy())
    assert error == 0
    np.testing.assert_array_equal(counts, np.zeros(120))


def test_empty_candidate_does_not_hide_mask_mismatch(compare):
    candidate = np.full((2, 3), np.nan)
    expected = candidate.copy()
    expected[1, 2] = 280
    with pytest.raises(AssertionError):
        compare(candidate, expected)


def test_nonempty_error_and_hour_counts(compare):
    candidate = np.array([[280., np.nan], [281., 282.]])
    expected = np.array([[280.25, np.nan], [281., 282.]])
    error, counts = compare(candidate, expected)
    assert error == .25
    np.testing.assert_array_equal(counts, [1, 2])


def test_shape_mismatch_rejected(compare):
    with pytest.raises(AssertionError):
        compare(np.ones((2, 3)), np.ones((2, 2)))


def test_stable_correction_promotes_working_arrays_without_mutation(compare):
    correction = compare.__globals__['stable_correction']
    base = (280 + np.sin(np.arange(96).reshape(4, 24, 1))).astype('f4')
    lo = np.full((4, 1), 278, dtype='f4')
    hi = np.full((4, 1), 283, dtype='f4')
    original = base.copy()
    result = correction(base, lo, hi)
    expected = correction(base.astype('f8'), lo.astype('f8'), hi.astype('f8'))
    assert result.dtype == np.dtype('f8')
    np.testing.assert_array_equal(result, expected)
    np.testing.assert_array_equal(base, original)
    assert base.dtype == np.dtype('f4')
    from hydro_ops.forcing.temperature_candidates import correct_temperature
    integrated, _ = correct_temperature(base, lo, hi, 'fast_8_stable')
    np.testing.assert_array_equal(integrated, result)
