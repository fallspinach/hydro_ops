import numpy as np
import pandas as pd
import pytest

from hydro_ops.basin_forcing_comparison import align_alternative, annual_statistics, metrics


def test_start_label_alignment():
    original = pd.DataFrame({'rain': [1., 2.]}, index=pd.to_datetime(['2020-09-30T23:00', '2020-10-01T00:00']))
    shifted = align_alternative(original, 'start')
    assert shifted.index[0] == pd.Timestamp('2020-10-01T00:00')
    assert shifted.rain.tolist() == original.rain.tolist()
    assert original.index[0] == pd.Timestamp('2020-09-30T23:00')
    pd.testing.assert_frame_equal(align_alternative(original, 'end'), original)
    with pytest.raises(ValueError):
        align_alternative(original, 'unknown')


def test_metrics():
    result = metrics([1, 2, np.nan], [2, 3, 7])
    assert result['count'] == 2
    assert result['bias_ours_minus_alternative'] == -1
    assert result['rmse'] == 1
    assert result['correlation'] == pytest.approx(1)


def test_water_year_endpoints_and_missing():
    index = pd.date_range('2019-10-01T01:00', '2020-10-01T00:00', freq='h')
    columns = [f'{s}_{v}' for s in ('ours', 'alternative') for v in ('temperature_C', 'precipitation_mm')]
    frame = pd.DataFrame(1., index=index, columns=columns)
    result = annual_statistics(frame)
    assert result.index.tolist() == [2020]
    assert result.loc[2020, 'complete']
    assert result.loc[2020, 'ours_precipitation_mm'] == 366*24
    frame.iloc[0, 0] = np.nan
    assert not annual_statistics(frame).loc[2020, 'complete']
