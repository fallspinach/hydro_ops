import importlib.util
import sys
from datetime import date
from pathlib import Path

import pytest

BIN = Path(__file__).resolve().parents[1] / 'bin'
sys.path.insert(0, str(BIN))
spec = importlib.util.spec_from_file_location('repaired_summaries', BIN/'subset_repaired_summaries.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_complete_and_leap_years(tmp_path):
    assert len(module.selected_paths(tmp_path, 1986)) == 365 + 12
    assert len(module.selected_paths(tmp_path, 1988)) == 366 + 12


def test_unrepaired_boundary_excludes_final_day_and_month(tmp_path):
    paths = module.selected_paths(tmp_path, 1990, date(1990, 12, 30))
    assert len(paths) == 364 + 11
    assert not any(p.name.startswith('19901231') for p in paths)
    assert not any(p.name.startswith('199012') and p.name.endswith('.monthly') for p in paths)
    assert any(p.name.startswith('19901230') for p in paths)


def test_month_only_subset_does_not_revisit_earlier_months(tmp_path):
    paths = module.selected_paths(tmp_path, 1988, date(1988, 2, 29), date(1988, 2, 1))
    assert len(paths) == 30
    assert all(p.name.startswith('198802') for p in paths)
    partial = module.selected_paths(tmp_path, 1988, date(1988, 2, 29), date(1988, 2, 2))
    assert len(partial) == 28
    assert not any(p.name.endswith('.monthly') for p in partial)


def test_subset_start_must_be_in_owned_year(tmp_path):
    with pytest.raises(ValueError):
        module.selected_paths(tmp_path, 1988, start=date(1987, 12, 1))


def test_archive_start_boundary_summary(tmp_path):
    paths = module.selected_paths(tmp_path, 1980, date(1980, 12, 31), date(1980, 12, 1))
    assert len(paths) == 32
    assert all(p.name.startswith('198012') for p in paths)


@pytest.mark.parametrize('year,end', [(1978, None), (1990, date(1991, 1, 1)),
                                     (1990, date(1989, 12, 31))])
def test_reject_invalid_ranges(tmp_path, year, end):
    with pytest.raises(ValueError):
        module.selected_paths(tmp_path, year, end)
def test_month_locks_allow_disjoint_months_but_exclude_year_writer(tmp_path):
    a, b = date(1991, 1, 1), date(1991, 2, 1)
    with module.month_ownership(tmp_path, 1991, a, a, True):
        with module.month_ownership(tmp_path, 1991, b, b, True):
            pass
        with pytest.raises(BlockingIOError), module.month_ownership(tmp_path, 1991, a, a, True):
            pass
        with pytest.raises(BlockingIOError), module.month_ownership(tmp_path, 1991, None, None):
            pass
    with (module.month_ownership(tmp_path, 1991, None, None),
          pytest.raises(BlockingIOError), module.month_ownership(tmp_path, 1991, b, b, True)):
        pass
    with pytest.raises(ValueError), module.month_ownership(tmp_path, 1991, a, b, True):
        pass
