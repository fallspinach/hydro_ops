from datetime import UTC, date, datetime, timedelta

import pytest

from hydro_ops.forcing.physics import adjust_temperature_range
from hydro_ops.forcing.prism_time_windows import precipitation_day, window_samples


@pytest.mark.parametrize("day", [date(1981, 1, 1), date(2000, 2, 29), date(2000, 3, 1)])
def test_rain_endpoints_partition_physical_days(day):
    samples = window_samples(day, kind="precipitation_interval_end")
    assert len(samples) == 24
    assert samples[0].hour == 13 and samples[-1].hour == 12
    assert samples[-1].date() == day
    assert all(precipitation_day(t) == day for t in samples)
    following = window_samples(day + timedelta(days=1), kind="precipitation_interval_end")
    assert not set(samples) & set(following)
    assert following[0] - samples[-1] == timedelta(hours=1)
    assert samples[-1] - (samples[0] - timedelta(hours=1)) == timedelta(days=1)


def test_temperature_is_not_silently_shifted():
    samples = window_samples(date(2026, 4, 12), kind="temperature_instantaneous_left")
    assert samples[0] == datetime(2026, 4, 11, 12, tzinfo=UTC)
    assert samples[-1] == datetime(2026, 4, 12, 11, tzinfo=UTC)


def test_calendar_rain_split_is_thirteen_and_eleven():
    stamps = [datetime(2026, 4, 12, h, tzinfo=UTC) for h in range(24)]
    assert sum(precipitation_day(t) == date(2026, 4, 12) for t in stamps) == 13
    assert sum(precipitation_day(t) == date(2026, 4, 13) for t in stamps) == 11
    with pytest.raises(ValueError):
        precipitation_day(datetime(2026, 4, 12))  # noqa: DTZ001 -- test rejection


@pytest.mark.parametrize("day", [date(1981, 1, 1), date(2000, 2, 29), date(2000, 3, 1)])
def test_temperature_ending_noon_owned_once(day):
    samples = window_samples(day, kind="temperature_instantaneous_right")
    assert samples[-1] == datetime.combine(day, datetime.min.time(), tzinfo=UTC) + timedelta(hours=12)
    following = window_samples(day+timedelta(days=1), kind="temperature_instantaneous_right")
    assert not set(samples) & set(following)
    assert following[0]-samples[-1] == timedelta(hours=1)


def test_ending_noon_minimum_is_included_in_adjustment():
    import numpy as np

    baseline = np.full(48, 280.)
    baseline[25] = 290.
    baseline[36] = 270.  # ending noon, excluded by the legacy slice
    right = adjust_temperature_range(baseline[13:37], 275., 295.)
    left = adjust_temperature_range(baseline[12:36], 275., 295.)
    assert right.temperature[-1] == 275.
    assert right.temperature.max() == 295.
    assert right.range_scale == 1.
    assert left.range_scale == 2.
