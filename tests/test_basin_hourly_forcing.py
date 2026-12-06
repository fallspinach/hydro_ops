from datetime import UTC, datetime, timedelta

import pytest

from hydro_ops.basin_hourly_forcing import endpoint_index, hourly_depth, validate_daily_differences


def test_precipitation_units():
    assert hourly_depth(1/3600) == 1
    assert hourly_depth(0) == 0


def test_daily_tolerances():
    validate_daily_differences({'precipitation_mm': .0000081, 'temperature_K': .0010487541})
    for precipitation, temperature in [(.0101, 0), (0, .0021), (0, float('nan'))]:
        with pytest.raises(ValueError):
            validate_daily_differences({'precipitation_mm': precipitation, 'temperature_K': temperature})


def test_endpoint_midnight():
    start = datetime(2026, 4, 16, tzinfo=UTC)
    end = start+timedelta(days=1)
    assert endpoint_index(start, start, end) is None
    assert endpoint_index(start+timedelta(hours=1), start, end) == 0
    assert endpoint_index(end, start, end) == 23
    assert endpoint_index(end+timedelta(hours=1), start, end) is None
    with pytest.raises(ValueError):
        endpoint_index(start+timedelta(minutes=30), start, end)
