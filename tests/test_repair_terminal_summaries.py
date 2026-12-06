import importlib.util
import json
from datetime import date
from pathlib import Path

import pytest


def load(monkeypatch):
    directory = Path(__file__).resolve().parents[1]/'bin'
    monkeypatch.syspath_prepend(str(directory))
    spec = importlib.util.spec_from_file_location('terminal_release', directory/'prepare_combined_repair_release.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_normal_finalization_requires_both_days_and_months(monkeypatch):
    daily, monthly, deferred = load(monkeypatch).summary_scope([date(2026, 4, 1)])
    assert daily == {date(2026, 3, 31), date(2026, 4, 1)}
    assert monthly == {date(2026, 3, 1), date(2026, 4, 1)}
    assert not deferred


def test_terminal_keeps_complete_previous_month_and_daily(monkeypatch):
    daily, monthly, deferred = load(monkeypatch).summary_scope(
        [date(2026, 4, 1), date(2026, 4, 18)], date(2026, 4, 18))
    assert daily == {date(2026, 3, 31), date(2026, 4, 1), date(2026, 4, 17)}
    assert monthly == {date(2026, 3, 1)}
    assert {(d['resolution'], d['period']) for d in deferred} == {
        ('daily', '2026-04-18'), ('monthly', '2026-04')}


def test_terminal_cannot_hide_later_or_arbitrary_missing_products(monkeypatch):
    module = load(monkeypatch)
    with pytest.raises(ValueError):
        module.summary_scope([date(2026, 4, 19)], date(2026, 4, 18))
    with pytest.raises(ValueError):
        module.summary_scope([date(2026, 3, 31)], date(2026, 3, 31))


def test_release_stream_is_explicit_for_nrt_and_defaults_to_retro(monkeypatch):
    module = load(monkeypatch)
    assert module.release_stream({}) == 'retro'
    assert module.release_stream({'stream': 'nrt'}) == 'nrt'
    with pytest.raises(ValueError):
        module.release_stream({'stream': '../retro'})


def test_nrt_batch_requires_completed_live_trial_and_stream_match(monkeypatch, tmp_path):
    module = load(monkeypatch)
    path = tmp_path/'gate.json'
    passed = {'status': 'published_hourly_daily_current_monthly_pending', 'stream': 'nrt',
              'production_modified': True, 'originals_retained': True}
    path.write_text(json.dumps(passed))
    module.require_nrt_batch_gate({'stream': 'nrt'}, path)
    with pytest.raises(ValueError):
        module.require_nrt_batch_gate({'stream': 'retro'}, path)
    for change in ({'status': 'passed_sandbox_publication'}, {'production_modified': False},
                   {'stream': 'retro'}, {'originals_retained': False}):
        path.write_text(json.dumps(passed | change))
        with pytest.raises(ValueError):
            module.require_nrt_batch_gate({'stream': 'nrt'}, path)


def test_declared_archive_start_omits_only_out_of_scope_summary(monkeypatch):
    module = load(monkeypatch)
    start = date(2026, 3, 1)
    daily, monthly, deferred = module.summary_scope([start, date(2026, 3, 7)], archive_start=start)
    assert date(2026, 2, 28) not in daily
    assert start in daily and date(2026, 3, 6) in daily
    assert monthly == {start}
    assert not deferred
    for invalid in (date(2026, 2, 1), date(2026, 3, 2)):
        with pytest.raises(ValueError):
            module.summary_scope([start], archive_start=invalid)


def test_nrt_terminal_scope_keeps_complete_october_and_defers_open_november(monkeypatch):
    daily, months, deferred = load(monkeypatch).summary_scope(
        [date(2026, 11, 1), date(2026, 11, 18)], date(2026, 11, 18), stream='nrt')
    assert date(2026, 10, 31) in daily and date(2026, 11, 17) in daily
    assert date(2026, 11, 18) not in daily
    assert months == {date(2026, 10, 1)}
    assert {(r['resolution'], r['period']) for r in deferred} == {
        ('daily', '2026-11-18'), ('monthly', '2026-11')}
