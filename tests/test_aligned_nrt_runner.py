# Model scheduling APIs use naive UTC datetimes.
# ruff: noqa: DTZ001
import importlib
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest


@pytest.mark.parametrize('domain', ['cnrfc', 'ucrb', 'b120', 'yampa'])
@pytest.mark.parametrize('month', [4, 5, 11])
def test_json_paths_reach_model_handoff(tmp_path, monkeypatch, domain, month):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'bin'))
    tool = importlib.import_module('run_aligned_nrt')
    monkeypatch.setenv('HYDRO_OPS_PROJECT_ROOT', str(tmp_path))
    state = tmp_path/'nwm/status'/tool.CAMPAIGN
    if month == 11:
        state = state/'november'
    state.mkdir(parents=True)
    test = tmp_path/'handoff.json'
    test.write_text('{}')
    checkpoint = tmp_path/'checkpoint'
    checkpoint.write_bytes(b'accepted state')
    record = {'handoff_test': str(test), 'handoff_sha256': tool.digest(test),
              'initial_restart_sha256': {str(checkpoint): tool.digest(checkpoint)}}
    (state/f'{domain}.json').write_text(json.dumps(record))
    (state/'acceptance.json').write_text(json.dumps({'status': 'passed'}))
    begin = max(tool.START, datetime(2026, month, 1))
    end = datetime(2026, 11, 18) if month == 11 else datetime(2026, month+1, 1)
    pins = {}
    day = begin
    while day <= end:
        for name in ('conus', domain):
            path = tmp_path/f'forcing/outputs/{name}/nrt/hourly'/day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'forcing')
            pins[str(path)] = tool.forcing_identity(path)
        day += timedelta(days=1)
    (state/'forcing.json').write_text(json.dumps({'pins': pins}))
    if month != 4:
        span = '20260418-20260501' if month == 5 else '20261001-20261101'
        previous = tmp_path/f'nwm/runs/{domain}/nrt/{tool.CAMPAIGN}/{span}-passed.json'
        previous.parent.mkdir(parents=True)
        previous.write_text(json.dumps({'passed': True, 'end': str(begin)}))
    calls = []
    monkeypatch.setattr(tool, 'run', lambda *args, **kwargs: calls.append(kwargs))
    monkeypatch.setattr(sys, 'argv', ['run_aligned_nrt.py', '--domain', domain, '--month', str(month)] + (['--november'] if month == 11 else []))
    tool.main()
    assert len(calls) == 1
    assert calls[0]['start_date'] == str(begin.date())
    assert calls[0]['end_date'] == str(end.date())
    expected = 'retro/aligned_fourfield_retro_v1/2026/04' if month == 4 else f'nrt/{tool.CAMPAIGN}/2026/{month:02d}'
    assert str(calls[0]['initial_restart_dir']).endswith(expected)
    # The path normalization must not weaken hash checks.
    checkpoint.write_bytes(b'changed state')
    with pytest.raises(AssertionError):
        tool.main()
    assert len(calls) == 1


def test_terminal_summary_deferral_is_bounded(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'bin'))
    tool = importlib.import_module('run_aligned_nrt')
    data = tmp_path/'forcing'
    data.write_bytes(b'accepted')
    audit = tmp_path/'audit.json'
    audit.write_text('{"status":"passed"}')
    record = {'verified': True, 'derived_products_pending': True,
              'derived_products_deferred': [{'resolution': 'daily', 'period': '2026-11-18'}],
              'combined_repair': {'status': 'published', 'policy': tool.POLICY,
                                  'published_identity': tool.identity(data), 'candidate_audit': str(audit)}}
    tool.accepted_manifest(record, data, terminal_day='2026-11-18')
    with pytest.raises(ValueError, match='Unfinalized'):
        tool.accepted_manifest(record, data)
    record['derived_products_deferred'][0]['period'] = '2026-11-17'
    with pytest.raises(ValueError, match='Unfinalized'):
        tool.accepted_manifest(record, data, terminal_day='2026-11-18')
