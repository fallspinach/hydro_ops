"""Calendar boundaries used by the final history audit."""
import runpy
from pathlib import Path


def test_history_partial_months_and_leap_day():
    module = runpy.run_path(str(Path(__file__).resolve().parents[1]/'bin/assemble_cnrfc_basin_grid_history.py'))
    intervals = module['expected_intervals']
    first = {'year': 1979, 'start_date': '1979-01-02', 'end_date': '1979-12-31'}
    assert len(intervals(first, 'daily')) == 364
    monthly = intervals(first, 'monthly')
    assert len(monthly) == 11 and monthly[0][0].isoformat() == '1979-02-01T00:00:00+00:00'
    last = {'year': 2026, 'start_date': '2026-01-01', 'end_date': '2026-04-16'}
    assert len(intervals(last, 'daily')) == 106
    assert len(intervals(last, 'monthly')) == 3
    leap = {'year': 2024, 'start_date': '2024-01-01', 'end_date': '2024-12-31'}
    assert len(intervals(leap, 'daily')) == 366
    february = intervals(leap, 'monthly')[1]
    assert (february[1]-february[0]).days == 29
