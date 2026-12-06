import importlib
from pathlib import Path

import pytest


def test_source_boundaries_use_filled_baseline_and_interval_end_split(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'bin'))
    m = importlib.import_module('check_repair_boundaries')
    baseline = tmp_path/'forcing/work/source/baseline'
    record = {'source_baseline_root': str(baseline)}
    assert m.reference_archive(tmp_path, record, record, 'nrt') == (baseline, 13)
    assert m.reference_archive(tmp_path, {}, {}, 'retro') == (
        tmp_path/'forcing/outputs/conus/retro/hourly', 12)
    for other in ({}, {'source_baseline_root': str(baseline.parent/'other')}):
        with pytest.raises(ValueError, match='same source baseline'):
            m.reference_archive(tmp_path, record, other, 'nrt')
    outside = {'source_baseline_root': str(tmp_path/'forcing/outputs/conus/nrt/hourly')}
    with pytest.raises(ValueError):
        m.reference_archive(tmp_path, outside, outside, 'nrt')


def test_only_declared_missing_nrt_predecessor_can_be_omitted(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'bin'))
    m = importlib.import_module('check_repair_boundaries')
    p = tmp_path/'missing'
    args = {'stream': 'nrt', 'offset': -1, 'first_day': '2026-03-01',
            'archive_start': '2026-03-01'}
    assert not m.archive_edge_required(p, **args)
    assert m.archive_edge_required(p, **(args | {'offset': 1}))
    assert m.archive_edge_required(p, **(args | {'archive_start': None}))
    for changes in ({'stream': 'retro'}, {'archive_start': '2026-03-02'}):
        with pytest.raises(ValueError):
            m.archive_edge_required(p, **(args | changes))
    p.touch()
    assert m.archive_edge_required(p, **args)
