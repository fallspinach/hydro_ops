import csv

import numpy as np
import pytest

from hydro_ops.basin_statistics import area_mean, period_mean, write_basin_csvs


def test_area_mean_and_coverage():
    assert area_mean([1, 3], [1, 3]) == (2.5, 1.)
    value, coverage = area_mean([1, np.nan], [1, 1])
    assert np.isnan(value) and coverage == .5
    assert area_mean(np.ma.array([1, 100], mask=[False, True]), [1, 0]) == (1., 1.)
    assert np.isnan(area_mean([1], [0])[0])


def test_complete_temporal_reduction():
    assert period_mean([1, 3], [1, 3]) == 2.5
    assert np.isnan(period_mean([1, np.nan], [86400, 86400]))
    # A constant flux becomes actual calendar-period precipitation depth.
    rate = period_mean([1/86400]*29, [86400]*29)
    assert rate*(29*86400) == pytest.approx(29.)
    with pytest.raises(ValueError):
        period_mean([1], [0])


def test_basin_csv_layout_rounding_and_order(tmp_path):
    rows = [{'basin': '001', 'date': '2025-04-02', 'x': 1.234567, 'missing': np.nan, 'x_coverage': 1.},
            {'basin': '001', 'date': '2025-04-01', 'x': -1e-8, 'missing': np.nan},
            {'basin': 'B', 'date': '2025-04-01', 'x': 2., 'missing': 3.}]
    files = write_basin_csvs(tmp_path, rows, [])
    assert len(files) == 2 and rows[0]['x'] == 1.234567
    with (tmp_path/'daily/001.csv').open() as stream:
        exported = list(csv.DictReader(stream))
    assert exported[0] == {'basin': '001', 'date': '2025-04-01', 'x': '0.0000', 'missing': '',
                           'time_start': '2025-04-01T00:00:00Z', 'time_end': '2025-04-02T00:00:00Z'}
    assert exported[1]['x'] == '1.2346'
    assert 'x_coverage' not in exported[1]
    with pytest.raises(FileExistsError):
        write_basin_csvs(tmp_path, rows, [])


def test_basin_csv_rejects_duplicate_or_unsafe_ids(tmp_path):
    row = {'basin': 'A', 'month': '2025-04', 'x': 2.}
    with pytest.raises(ValueError, match='Duplicate'):
        write_basin_csvs(tmp_path, [], [row, row])
    with pytest.raises(ValueError, match='Unsafe'):
        write_basin_csvs(tmp_path, [], [dict(row, basin='../escape')])


def test_monthly_coverage_is_not_exported(tmp_path):
    row = {'basin': 'A', 'month': '2025-04', 'x': 2., 'seconds': 2592000, 'x_minimum_daily_coverage': .999}
    write_basin_csvs(tmp_path, [], [row])
    with (tmp_path/'monthly/A.csv').open() as stream:
        result = list(csv.DictReader(stream))
    assert result == [{'basin': 'A', 'month': '2025-04', 'x': '2.0000',
                       'time_start': '2025-04-01T00:00:00Z', 'time_end': '2025-05-01T00:00:00Z'}]


def test_consolidated_netcdf(tmp_path):
    from netCDF4 import Dataset

    from hydro_ops.basin_statistics import write_basin_netcdfs
    rows = [{'basin': '001', 'month': '2024-02', 'seconds': 29*86400,
             'precipitation_mm': 12.345678901},
            {'basin': 'B', 'month': '2024-12', 'precipitation_mm': np.nan}]
    paths = write_basin_netcdfs(tmp_path, [], rows)
    assert paths == [tmp_path/'basin_statistics.monthly.nc']
    assert not (tmp_path/'monthly').exists()
    with Dataset(paths[0]) as ds:
        assert list(ds['basin_id'][:]) == ['001', 'B']
        assert ds['precipitation_mm'].dtype == np.dtype('float32')
        assert ds['time'].dtype == np.dtype('float64')
        assert ds['precipitation_mm'][0, 0] == np.float32(rows[0]['precipitation_mm'])
        assert ds['precipitation_mm'][0, 1] is np.ma.masked
        assert ds['precipitation_mm'][1, 1] is np.ma.masked
        assert list(np.diff(ds['time_bounds'][:], axis=1).ravel()) == [29*86400, 31*86400]
        assert ds['precipitation_mm'].filters()['zlib']
        assert 'seconds' not in ds.variables
    with pytest.raises(OSError):
        write_basin_netcdfs(tmp_path, [], rows)
    with pytest.raises(ValueError, match='Duration'):
        write_basin_netcdfs(tmp_path/'bad', [], [dict(rows[0], seconds=86400)])
    with pytest.raises(ValueError, match='Duplicate'):
        write_basin_netcdfs(tmp_path/'dup', [], [rows[0], rows[0]])


def test_sparse_means_match_individual_reductions():
    from scipy.sparse import csr_matrix

    from hydro_ops.basin_statistics import sparse_area_means
    weights = np.array([[1, 3, 0], [0, 0, 2], [0, 0, 0]], dtype=float)
    values = np.array([1., 3., np.nan])
    means, coverage = sparse_area_means(values, csr_matrix(weights))
    for i, row in enumerate(weights):
        expected, fraction = area_mean(values, row)
        np.testing.assert_allclose(means[i], expected, equal_nan=True)
        assert coverage[i] == fraction
    with pytest.raises(ValueError):
        sparse_area_means(values[:2], csr_matrix(weights))


def test_partial_year_month_selection():
    from hydro_ops.basin_statistics import selected_month_days
    assert selected_month_days(1979, 1, '1979-01-02', '1979-12-31') == list(range(2, 32))
    assert selected_month_days(2026, 4, '2026-01-01', '2026-04-16') == list(range(1, 17))
    assert selected_month_days(2026, 5, '2026-01-01', '2026-04-16') == []
    assert len(selected_month_days(2024, 2, '2024-01-01', '2024-12-31')) == 29
    with pytest.raises(ValueError):
        selected_month_days(2024, 1, '2024-12-01', '2024-01-01')


def test_model_directory_uses_current_retro_and_preserves_nrt(tmp_path):
    from hydro_ops.basin_statistics import model_directory

    assert model_directory(tmp_path, 'retro') == tmp_path/'nwm/outputs/cnrfc/retro/aligned_fourfield_retro_v1'
    assert model_directory(tmp_path, 'nrt') == tmp_path/'nwm/outputs/cnrfc/nrt'
    override = tmp_path/'accepted-other'
    assert model_directory(tmp_path, 'retro', override) == override
    with pytest.raises(ValueError, match='retired'):
        model_directory(tmp_path, 'retro', tmp_path/'nwm/outputs/cnrfc/retro')
