"""Daily model isolation, readiness gates and per-domain scheduling."""
# Model clocks deliberately use timezone-naive UTC.
# ruff: noqa: DTZ001
import hashlib
import json
from datetime import datetime

import pytest

from hydro_ops.wrf_hydro.nrt_cycle import discover_plan
from hydro_ops.wrf_hydro.nrt_schedule import (
    require_daily_acceptance,
    require_nrt_publication,
    submit_if_enabled,
)
from hydro_ops.wrf_hydro.production import restart_names, write_json


@pytest.mark.parametrize('domain', ['b120', 'yampa', 'ucrb'])
def test_planner_uses_own_domain_and_bootstraps_monthly_checkpoint(tmp_path, domain):
    forcing = tmp_path / f'forcing/outputs/{domain}/nrt/hourly/2026/10/20261030.LDASIN_DOMAIN1'
    forcing.parent.mkdir(parents=True); forcing.touch()
    initial = tmp_path / f'nwm/restarts/{domain}/nrt/2026/10'
    initial.mkdir(parents=True)
    for name in restart_names(datetime(2026, 10, 1)):
        (initial / name).touch()
    write_json(tmp_path / f'nwm/runs/{domain}/nrt/nrt_continuation_v1/interval-passed.json',
               {'passed': True, 'end': '2026-10-29 00:00:00'})
    plan = discover_plan(tmp_path, domain=domain)
    assert plan['start'] == '2026-10-01 00:00:00'
    assert plan['end'] == '2026-10-30 00:00:00'
    assert plan['initial_restart_dir'] == str(initial)
    with pytest.raises(ValueError, match='No CNRFC NRT forcing'):
        discover_plan(tmp_path)


def ready(root, domain):
    config = {'enabled': True, 'rewind_days': 11, 'mpi_ranks': 64 if domain == 'ucrb' else 32,
              'daily_acceptance': f'nwm/status/{domain}/test.json'}
    if domain == 'ucrb':
        config['canonical_acceptance'] = 'nwm/status/thermal_refresh_2026_v1/ucrb/nrt/acceptance.json'
        path = root/config['canonical_acceptance']
        plan = root/'nwm/status/thermal_refresh_2026_v1/plan.json'
        write_json(plan, {'domains': {'ucrb': {'mask_sha256': domain}}})
        checksum = hashlib.sha256(plan.read_bytes()).hexdigest()
        write_json(path, {'status': 'complete', 'domain': domain, 'stream': 'nrt',
                         'end': '2026-11-08 00:00:00', 'published_files': 1, 'plan_sha256': checksum})
        write_json(path.parent/'publication/transaction.json', {'status': 'complete', 'files': [{}]})
        write_json(path.parent/'gate.json', {'status': 'passed', 'domain': domain,
                   'restart_equivalence': 'passed', 'plan_sha256': checksum})
    write_json(root / f'config/{domain}_nrt_daily.json', config)
    write_json(root / config['daily_acceptance'], {'status': 'complete', 'test': True,
               'domain': domain, 'rst_typ': 1, 'daily_checkpoint_continuation': 'passed',
               'mask_sha256': domain})
    write_json(root / f'nwm/static/domains/{domain}/manifest.json', {'mask_sha256': domain})
    write_json(root / f'nwm/status/{domain}/nrt-promotion/promotion.json', {'status': 'complete'})
    return config


def test_readiness_rejects_wrong_domain_mask_or_restart_policy(tmp_path):
    config = ready(tmp_path, 'b120')
    require_daily_acceptance(tmp_path, 'b120', config)
    path = tmp_path / config['daily_acceptance']
    original = json.loads(path.read_text())
    for field, value in [('domain', 'yampa'), ('rst_typ', 0), ('mask_sha256', 'old'), ('test', False)]:
        write_json(path, original | {field: value})
        with pytest.raises(ValueError, match='acceptance'):
            require_daily_acceptance(tmp_path, 'b120', config)


def test_domains_submit_independently_with_own_dependency_and_once_per_day(tmp_path, monkeypatch):
    for domain in ('b120', 'yampa', 'ucrb'):
        ready(tmp_path, domain)
    calls = []
    def output(args, **kwargs):
        if args[0] == 'squeue':
            return 'wrfh-cnrfc-nrt-daily-replay-64mpi\n'
        if args[0] == 'sacct':
            return ''  # accounting lag retains explicit live dependency
        calls.append(args)
        return str(100 + len(calls))
    monkeypatch.setattr('subprocess.check_output', output)
    for domain, dependency in [('b120', '10'), ('yampa', '20'), ('ucrb', '30')]:
        record = submit_if_enabled(tmp_path, [dependency], domain)
        assert record['status'] == 'submitted'
        assert f'--ntasks={64 if domain == "ucrb" else 32}' in record['command']
        assert '--dependency=afterok:' + dependency in record['command']
        assert record['command'][-2:] == ['--domain', domain]
        assert submit_if_enabled(tmp_path, [dependency], domain)['status'] == 'already_submitted'
    assert len(calls) == 3


def test_ucrb_canonical_refresh_gate(tmp_path):
    config = ready(tmp_path, 'ucrb')
    require_daily_acceptance(tmp_path, 'ucrb', config)
    journal = (tmp_path/config['canonical_acceptance']).parent/'publication/transaction.json'
    write_json(journal, {'status': 'publishing', 'files': [{}]})
    with pytest.raises(ValueError, match='not accepted'):
        require_nrt_publication(tmp_path, 'ucrb')


def test_aligned_handoff_overrides_stale_daily_endpoint(tmp_path):
    from hydro_ops.wrf_hydro.nrt_schedule import aligned_handoff
    config = ready(tmp_path, 'b120')
    history = tmp_path/'nwm/status/history.json'
    write_json(history, {'status':'passed', 'rst_typ':1, 'end':'2026-11-18 00:00:00'})
    promotion = tmp_path/'nwm/status/aligned/promotion.json'
    write_json(promotion, {'status':'promoted'})
    handoff = tmp_path/'nwm/status/aligned/handoff.json'
    write_json(handoff, {'status':'passed','policy':'aligned_daily_handoff_v1','domain':'b120',
        'mask_sha256':'b120','history_acceptance':str(history.relative_to(tmp_path)),
        'history_sha256':hashlib.sha256(history.read_bytes()).hexdigest(),
        'promotion':str(promotion.relative_to(tmp_path)),'end':'2026-11-18 00:00:00'})
    config['canonical_handoff']=str(handoff.relative_to(tmp_path))
    write_json(tmp_path/'config/b120_nrt_daily.json',config)
    assert aligned_handoff(tmp_path,'b120',config)['end']=='2026-11-18 00:00:00'
    write_json(tmp_path/'nwm/status/b120/nrt-daily/latest.json',{'status':'complete','end':'2026-11-17 00:00:00'})
    forcing=tmp_path/'forcing/outputs/b120/nrt/hourly/2026/12/20261204.LDASIN_DOMAIN1'
    forcing.parent.mkdir(parents=True);forcing.touch()
    initial=datetime(2026,11,18)
    folder=tmp_path/'nwm/restarts/b120/nrt/2026/11';folder.mkdir(parents=True)
    for name in restart_names(initial):(folder/name).touch()
    plan=discover_plan(tmp_path,domain='b120')
    assert plan['start']==str(initial) and plan['previous_end']==str(initial)
    write_json(history, {'status':'failed'})
    with pytest.raises(ValueError,match='handoff'):
        aligned_handoff(tmp_path,'b120',config)


def test_cnrfc_96_rank_daily_command(tmp_path):
    from hydro_ops.wrf_hydro.nrt_schedule import command
    args=command(tmp_path,['123'],11,domain='cnrfc',mpi_ranks=96)
    assert '--ntasks=96' in args and '--snapshot-forcing' in args
    assert '--mem-per-cpu=2000M' in args
    with pytest.raises(ValueError):
        command(tmp_path,['123'],11,domain='b120',mpi_ranks=96)


def test_daily_followup_requires_both_forcing_dependencies(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from hydro_ops.wrf_hydro.nrt_schedule import submit_forcing_followup
    calls=[]
    monkeypatch.setattr('hydro_ops.config.load_settings',lambda:SimpleNamespace(slurm_account=''))
    monkeypatch.setattr('subprocess.check_output',lambda args,**kw:calls.append((args,kw)) or '99\n')
    monkeypatch.setenv('SBATCH_RESERVATION','must-not-inherit')
    assert submit_forcing_followup(tmp_path,'12','13',tmp_path/'forcing/work/a/state.json')=='99'
    args,kw=calls[0]
    assert '--dependency=afterok:12:13' in args
    assert 'SBATCH_RESERVATION' not in kw['env']
    assert 'submit_daily_nwm.py' in args[-1]
    with pytest.raises(ValueError):
        submit_forcing_followup(tmp_path,'12','bad',tmp_path/'forcing/work/a/state.json')


@pytest.mark.parametrize('domain', ['b120', 'yampa'])
def test_modern_handoff_replaces_legacy_flag_but_requires_snapshot(tmp_path, monkeypatch, domain):
    import importlib
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'bin'))
    runner = importlib.import_module('run_cnrfc_production')
    gate = tmp_path / 'gate.json'
    write_json(gate, {'status': 'passed', 'domain': domain, 'restart_equivalence': 'passed'})
    write_json(tmp_path / f'config/{domain}_nrt_daily.json',
               {'canonical_handoff': 'gate.json', 'archive_gate': 'gate.json'})
    args = {'campaign': 'nrt_continuation_v1', 'stream': 'nrt', 'domain': domain,
            'archive_gate': gate, 'start_date': '2026-11-18', 'end_date': '2026-11-20',
            'initial_restart_dir': tmp_path/'restart', 'cycle_workspace': tmp_path/'cycle',
            'continuation_end': datetime(2026, 11, 20)}
    with pytest.raises(ValueError, match='staged snapshot'):
        runner.run(tmp_path, 2026, **args)
    # Passing the modern handoff must reach the separate archive gate, even
    # without the obsolete nrt_handoff_verified field. No simulation is run.
    with pytest.raises(ValueError, match='Archive recovery acceptance'):
        runner.run(tmp_path, 2026, forcing_root=tmp_path/'forcing', **args)
    write_json(gate, {'status': 'passed', 'domain': domain, 'restart_equivalence': 'failed'})
    with pytest.raises(ValueError, match='accepted handoff'):
        runner.run(tmp_path, 2026, forcing_root=tmp_path/'forcing', **args)


@pytest.mark.parametrize('accounting,expected', [
    ('10|COMPLETED|0:0\n20|COMPLETED|0:0\n', []),
    ('10|COMPLETED|0:0\n20|RUNNING|0:0\n', ['20']),
    ('10|COMPLETED|0:0\n', ['20']),
    ('', ['10', '20']),
])
def test_retire_successful_dependencies_only(monkeypatch, accounting, expected):
    from hydro_ops.wrf_hydro.nrt_schedule import resolve_dependencies
    monkeypatch.setattr('subprocess.check_output', lambda *a, **kw: accounting)
    pending, evidence = resolve_dependencies(['10', '20'])
    assert pending == expected
    assert set(evidence) == {'10', '20'} - set(expected)


@pytest.mark.parametrize('row', ['10|FAILED|1:0', '10|COMPLETED|1:0', '10|CANCELLED|0:0'])
def test_failed_prerequisite_cannot_be_retired(monkeypatch, row):
    from hydro_ops.wrf_hydro.nrt_schedule import resolve_dependencies
    monkeypatch.setattr('subprocess.check_output', lambda *a, **kw: row)
    with pytest.raises(ValueError, match='did not succeed'):
        resolve_dependencies(['10'])


def test_completed_dependencies_submit_without_expired_ids(tmp_path, monkeypatch):
    ready(tmp_path, 'b120')
    monkeypatch.setenv('SBATCH_DEPENDENCY', 'afterok:expired')
    calls = []
    def output(args, **kwargs):
        if args[0] == 'squeue':
            return ''
        if args[0] == 'sacct':
            return '10|COMPLETED|0:0\n20|COMPLETED|0:0\n'
        calls.append(args)
        assert not any(a.startswith('--dependency=') for a in args)
        assert 'SBATCH_DEPENDENCY' not in kwargs['env']
        return '30'
    monkeypatch.setattr('subprocess.check_output', output)
    result = submit_if_enabled(tmp_path, ['10', '20'], 'b120')
    assert result['job_id'] == '30'
    assert set(result['completed_dependencies']) == {'10', '20'}
    assert len(calls) == 1
