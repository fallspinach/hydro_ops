import importlib
import json
import os
import sys
from pathlib import Path

import pytest


def module(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]/'bin'))
    return importlib.import_module('plan_completed_retro_cleanup')


@pytest.mark.parametrize('relative', [
    'nwm/outputs/cnrfc/nrt/daily/1981/01/19810101.LDASOUT_DOMAIN1.daily',
    'nwm/outputs/cnrfc/retro/aligned_fourfield_retro_v1/daily/1981/01/19810101.LDASOUT_DOMAIN1.daily',
    'nwm/restarts/cnrfc/retro/1981/01/RESTART.1981010100_DOMAIN1',
    'nwm/outputs/cnrfc/retro/daily/1982/01/19810101.LDASOUT_DOMAIN1.daily',
    'nwm/analysis/cnrfc/retro/climatology/table.nc',
])
def test_current_nrt_restart_and_analysis_paths_excluded(tmp_path, monkeypatch, relative):
    assert module(monkeypatch).old_model_target(tmp_path, relative) is None


def test_plan_keeps_linked_current_and_changed_files_without_deleting(tmp_path, monkeypatch):
    m = module(monkeypatch)
    records = []
    for day in ('01', '02', '03'):
        old = tmp_path/f'nwm/outputs/cnrfc/retro/daily/1981/01/198101{day}.LDASOUT_DOMAIN1.daily'
        old.parent.mkdir(parents=True, exist_ok=True)
        old.write_bytes(b'old-data')
        target = m.old_model_target(tmp_path, str(old.relative_to(tmp_path)))
        target.parent.mkdir(parents=True, exist_ok=True)
        if day == '02':
            os.link(old, target)
        else:
            target.write_bytes(b'accepted-new')
        if day == '01':
            os.link(old, tmp_path/'external-link')
        s = old.stat()
        records.append({'path': str(old.relative_to(tmp_path)), 'device': s.st_dev, 'inode': s.st_ino,
                        'bytes': s.st_size, 'links': s.st_nlink, 'mtime_ns': s.st_mtime_ns,
                        'allocated_bytes': s.st_blocks*512})
        if day == '03':
            old.write_bytes(b'changed-since-inventory')
    accepted = tmp_path/f'nwm/runs/cnrfc/retro/{m.CAMPAIGN}/198101/accepted.json'
    accepted.parent.mkdir(parents=True)
    accepted.write_text(json.dumps({'passed': True, 'stream': 'retro',
        'outputs': str(tmp_path/f'nwm/outputs/cnrfc/retro/{m.CAMPAIGN}')}))
    ledger = tmp_path/'inventory.jsonl'
    ledger.write_text(''.join(json.dumps(r)+'\n' for r in records))
    inventory = tmp_path/'inventory.json'
    inventory.write_text(json.dumps({'status': 'review_required', 'workspaces': [], 'ledger': str(ledger)}))
    out = tmp_path/'forcing/status/cleanup/plan'
    monkeypatch.setenv('HYDRO_OPS_PROJECT_ROOT', str(tmp_path))
    monkeypatch.setattr(m.subprocess, 'check_output', lambda *a, **k: '')
    monkeypatch.setattr(sys, 'argv', ['plan', '--inventory', str(inventory), '--output-dir', str(out)])
    m.main()
    report = json.loads((out/'report.json').read_text())
    assert report['counts'] == {'deferred_model_cutover': 1, 'retained_current_inode': 1, 'blocked': 1}
    assert report['reclaimable_allocated_bytes'] == 0  # An external hard link survives.
    assert report['status'] == 'review_required'
    assert all((tmp_path/r['path']).exists() for r in records)
    assert json.loads((out/'retained-evidence.json').read_text())


def test_hourly_boundary_replacement_uses_record_time(tmp_path, monkeypatch):
    from datetime import datetime

    import netCDF4 as nc

    m = module(monkeypatch)
    old, new = tmp_path/'old.nc', tmp_path/'new.nc'
    def write(path, hours):
        with nc.Dataset(path, 'w') as ds:
            ds.createDimension('time', len(hours))
            v = ds.createVariable('time', 'f8', ('time',))
            v.units = 'hours since 2026-04-18 00:00:00'
            v[:] = hours
    write(old, [0]); write(new, [0])
    intervals = [(datetime(2026, 4, 1), datetime(2026, 4, 18), 'accepted.json')]  # noqa: DTZ001
    result = m.hourly_replacement_coverage(old, new, intervals)
    assert result['timestamps'] == ['2026-04-18T00:00:00']
    assert result['acceptance'] == ['accepted.json']
    write(new, [1])
    with pytest.raises(ValueError, match='missing'):
        m.hourly_replacement_coverage(old, new, intervals)
    write(old, [1]); write(new, [1])
    with pytest.raises(ValueError, match='outside accepted'):
        m.hourly_replacement_coverage(old, new, intervals)
    write(old, [0, 0]); write(new, [0])
    with pytest.raises(ValueError, match='duplicate'):
        m.hourly_replacement_coverage(old, new, intervals)
    write(old, [0]); write(new, [0])
    intervals = [(datetime(2026, 4, 18), datetime(2026, 4, 19), 'nrt.json')]  # noqa: DTZ001
    with pytest.raises(ValueError, match='outside accepted'):
        m.hourly_replacement_coverage(old, new, intervals)
