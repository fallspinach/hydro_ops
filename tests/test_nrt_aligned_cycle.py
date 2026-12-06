from datetime import date
from types import SimpleNamespace

import pytest

from hydro_ops.forcing.nrt_aligned_cycle import accepted_candidate, require_sandbox, targets


def test_live_roots_blocked_until_commissioned(tmp_path):
    engine = SimpleNamespace(root=tmp_path, output=tmp_path/'forcing/outputs/conus/nrt/hourly',
                             baseline=tmp_path/'forcing/work/baseline')
    with pytest.raises(ValueError, match='activation'):
        require_sandbox(engine)
    engine.output = tmp_path/'forcing/work/nrt'
    require_sandbox(engine)


def test_candidate_requires_physical_and_rain_gates():
    candidate = {'status': 'completed_diagnostic', 'thermal_method': 'fast_8_stable',
                 'thermal_reference': 'accepted_filled_source_baseline_temperature',
                 'source_build': {'legacy_forcing_inputs_used': False},
                 'rain_windows': [{'spatial_reuse_diagnostic': {'spatial_reuse_verified': True}}]}
    audit = {'status': 'passed_ingestion_checks_scientific_review_pending',
             'fullgrid': [{'all_eight_fields_finite_physical': True}]}
    assert accepted_candidate(candidate, audit)
    audit['fullgrid'][0]['all_eight_fields_finite_physical'] = False
    assert not accepted_candidate(candidate, audit)
    audit['fullgrid'][0]['all_eight_fields_finite_physical'] = True
    candidate['rain_windows'] = []
    assert not accepted_candidate(candidate, audit)


def test_missing_prism_halo_does_not_wait_for_latest(tmp_path, monkeypatch):
    prism = tmp_path/'forcing/work/prism'
    monkeypatch.setenv('HYDRO_OPS_ALIGNED_PRISM_ROOT', str(prism))
    engine = SimpleNamespace(root=tmp_path, baseline=tmp_path/'forcing/work/baseline')
    assert targets(engine, date(2026, 11, 22)) == []


def test_bounded_live_roots_require_gate_dates_and_no_private_prism(tmp_path, monkeypatch):
    import json
    work = tmp_path/'forcing/work'
    work.mkdir(parents=True)
    gate = work/'gate.json'
    gate.write_text(json.dumps({'status': 'passed_isolated_runner_and_downstream'}))
    plan = work/'live.json'
    plan.write_text(json.dumps({'scope': 'bounded_live_aligned_daily_cycle',
        'start': '2026-11-19', 'end': '2026-11-21', 'cron_enabled': False,
        'commissioning_report': 'forcing/work/gate.json'}))
    monkeypatch.setenv('HYDRO_OPS_ALIGNED_LIVE_PLAN', str(plan))
    engine = SimpleNamespace(root=tmp_path, output=tmp_path/'forcing/outputs/conus/nrt/hourly',
                             baseline=tmp_path/'forcing/outputs/conus/baseline/hourly')
    require_sandbox(engine, [date(2026, 11, 19)])
    with pytest.raises(ValueError, match='outside'):
        require_sandbox(engine, [date(2026, 11, 18)])
    monkeypatch.setenv('HYDRO_OPS_ALIGNED_PRISM_ROOT', str(work/'private'))
    with pytest.raises(ValueError, match='Private PRISM'):
        require_sandbox(engine, [date(2026, 11, 19)])
    monkeypatch.delenv('HYDRO_OPS_ALIGNED_PRISM_ROOT')
    gate.write_text(json.dumps({'status': 'failed'}))
    with pytest.raises(ValueError, match='accepted isolated'):
        require_sandbox(engine, [date(2026, 11, 19)])


def test_native_full_day_shares_constrained_context_without_enabling_prism(monkeypatch):
    from hydro_ops.forcing.nrt_aligned_cycle import native_baseline_latest
    from hydro_ops.forcing.nrt_cycle import RecentNrt
    engine=SimpleNamespace(layout=object(),config={})
    monkeypatch.setattr('hydro_ops.forcing.nrt_cycle.baseline_plan',lambda *a,**k:([],{}))
    latest=native_baseline_latest(engine,date(2026,11,22))
    assert latest is False
    calls=[]
    class StopAfterSelection(Exception):
        pass
    def baseline(day,**kwargs):
        calls.append(kwargs)
        raise StopAfterSelection
    engine.baseline_day=baseline
    engine.retain_legacy_constraint=lambda day:None
    engine.prism_paths=lambda day:pytest.fail('Native fallback must not enable legacy PRISM')
    with pytest.raises(StopAfterSelection):
        RecentNrt.produce_day(engine,date(2026,11,22),latest=True,baseline_latest=latest)
    assert calls==[{}]  # Same baseline mode as constrained neighbors.


def test_native_context_missing_does_not_block_extension(monkeypatch):
    from hydro_ops.forcing.nrt_aligned_cycle import native_baseline_latest
    engine=SimpleNamespace(layout=object(),config={})
    def missing(*args,**kwargs):
        raise ValueError('Missing precipitation candidates at required hours: midnight')
    monkeypatch.setattr('hydro_ops.forcing.nrt_cycle.baseline_plan',missing)
    assert native_baseline_latest(engine,date(2026,11,22)) is True
    def corrupt(*args,**kwargs):
        raise ValueError('Corrupt metadata')
    monkeypatch.setattr('hydro_ops.forcing.nrt_cycle.baseline_plan',corrupt)
    with pytest.raises(ValueError,match='Corrupt'):
        native_baseline_latest(engine,date(2026,11,22))
