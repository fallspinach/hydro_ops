import json
from pathlib import Path

import pytest

from hydro_ops.basin_schedule import accepted_combined_test, command


def test_requires_model_success():
    args = command(Path('/project'), '123')
    assert '--dependency=afterok:123' in args
    assert '--kill-on-invalid-dep=yes' in args
    assert args[-1] == '--publish'
    with pytest.raises(ValueError):
        command(Path('/project'), '123;456')


def test_combined_requires_both_replay_and_live_acceptance(tmp_path):
    config={'combined':{'acceptance_job':'123','acceptance_report':'live.json','test_report':'test.json'}}
    assert accepted_combined_test(tmp_path,config) is None
    (tmp_path/'test.json').write_text(json.dumps({'status':'tests_passed'}))
    (tmp_path/'live.json').write_text(json.dumps({'status':'failed','job_id':'123'}))
    assert accepted_combined_test(tmp_path,config) is None
    (tmp_path/'live.json').write_text(json.dumps({'status':'published','job_id':'123','routing':{'status':'audit_passed'}}))
    test=accepted_combined_test(tmp_path,config)
    assert test==tmp_path/'test.json'
    args=command(tmp_path,'456',test)
    assert str(tmp_path/'slurm/update_cnrfc_combined_timeseries.sh') in args
    assert args[-2:]==['--test-report',str(test)]


def test_web_follower_is_independent_idempotent_and_strips_inherited_options(tmp_path, monkeypatch):
    from hydro_ops.basin_schedule import submit_web_after_extraction
    assert submit_web_after_extraction(tmp_path, '1')['status'] == 'disabled'
    (tmp_path/'config').mkdir()
    (tmp_path/'config/web_basins_daily.json').write_text(json.dumps({'enabled': True, 'mode': 'publish'}))
    calls = []
    monkeypatch.setenv('SBATCH_RESERVATION', 'forbidden')
    def submit(args, **kwargs):
        assert 'SBATCH_RESERVATION' not in kwargs['env']
        calls.append(args)
        return '456\n'
    monkeypatch.setattr('hydro_ops.basin_schedule.subprocess.check_output', submit)
    assert submit_web_after_extraction(tmp_path, '123')['job_id'] == '456'
    assert submit_web_after_extraction(tmp_path, '123')['job_id'] == '456'
    assert len(calls) == 1
    assert '--dependency=afterok:123' in calls[0]
    assert calls[0][-1] == '--publish'
    assert str(tmp_path/'timeseries/work/cnrfc-combined-123/cycle.json') in calls[0]
