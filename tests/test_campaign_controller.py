"""Controller failures must preserve completed work and never open scientific gates."""
import json

import pytest

from hydro_ops.forcing.campaign_controller import advance, load_state, slurm_states, validate


def plan():
    def task(key, required=(), locks=()):
        return {'key': key, 'stage': 'build', 'cpus': 2, 'scratch_gb': 1, 'minutes': 5,
                'required': list(required), 'locks': list(locks), 'retry_safe': True,
                'command': ['@python@', 'worker.py'],
                'acceptance': [{'path': '@job@.json', 'equals': {'status': 'passed'}}]}
    return {'scope': 'isolated test only', 'cpu_limit': 4, 'max_retries': 2,
            'tasks': [task('a'), task('b', ['a']), task('independent')]}


def setup(tmp_path, p=None):
    p = p or plan()
    path = tmp_path/'state.json'
    state = load_state(p, path)
    submitted = []

    def submit(spec, args):
        job = str(100+len(submitted))
        submitted.append((spec['key'], job, args))
        return job
    return p, path, state, submitted, submit


def completed(job, state='COMPLETED', exit='0:0', cpus=2):
    return {job: {'state': state, 'exit': exit, 'cpus': cpus}}


def test_resume_and_acceptance_before_successor(tmp_path):
    p = plan()
    p['tasks'][1]['command'] += ['@job:a@']
    p, path, state, submitted, submit = setup(tmp_path, p)
    advance(p, state, tmp_path, path, {}, submit, now=0)
    assert [s[0] for s in submitted] == ['a', 'independent']
    state = load_state(p, path)
    advance(p, state, tmp_path, path, {}, submit, now=1)
    assert len(submitted) == 2  # Missing accounting is not completion.
    (tmp_path/'100.json').write_text('{"status":"passed"}')
    advance(p, state, tmp_path, path, completed('100'), submit, now=2)
    assert submitted[-1] == ('b', '102', ['@python@', 'worker.py', '100'])
    for job in ['101', '102']:
        (tmp_path/f'{job}.json').write_text('{"status":"passed"}')
    advance(p, state, tmp_path, path, completed('101') | completed('102'), submit, now=3)
    assert state['status'] == 'completed'
    advance(p, state, tmp_path, path, {}, submit, now=4)
    assert len(submitted) == 3


def test_bad_acceptance_blocks_descendants_but_not_independent_work(tmp_path):
    p = plan()
    p['cpu_limit'] = 2
    p, path, state, submitted, submit = setup(tmp_path, p)
    advance(p, state, tmp_path, path, {}, submit, now=0)
    (tmp_path/'100.json').write_text('{"status":"failed"}')
    advance(p, state, tmp_path, path, completed('100'), submit, now=1)
    assert state['tasks']['a']['status'] == 'failed'
    assert state['tasks']['b']['status'] == 'blocked'
    assert [s[0] for s in submitted] == ['a', 'independent']
    (tmp_path/'101.json').write_text('{"status":"passed"}')
    advance(p, state, tmp_path, path, completed('101'), submit, now=2)
    assert state['status'] == 'needs_attention'


def test_transient_retry_has_backoff_and_bound(tmp_path):
    p, path, state, submitted, submit = setup(tmp_path)
    advance(p, state, tmp_path, path, {}, submit, now=0)
    advance(p, state, tmp_path, path, completed('100', 'NODE_FAIL', '1:0'), submit, now=1)
    assert state['tasks']['a']['status'] == 'retry_wait'
    advance(p, state, tmp_path, path, {}, submit, now=60)
    assert len(submitted) == 2
    advance(p, state, tmp_path, path, {}, submit, now=61)
    assert submitted[-1][:2] == ('a', '102')
    advance(p, state, tmp_path, path, completed('102', 'PREEMPTED', '1:0'), submit, now=62)
    advance(p, state, tmp_path, path, {}, submit, now=182)
    assert submitted[-1][:2] == ('a', '103')
    advance(p, state, tmp_path, path, completed('103', 'NODE_FAIL', '1:0'), submit, now=183)
    assert state['tasks']['a']['status'] == 'failed'
    assert len(state['tasks']['a']['attempts']) == 3


@pytest.mark.parametrize('status', ['FAILED', 'OUT_OF_MEMORY', 'TIMEOUT', 'CANCELLED'])
def test_no_blind_retry_for_other_failures(tmp_path, status):
    p, path, state, submitted, submit = setup(tmp_path)
    advance(p, state, tmp_path, path, {}, submit, now=0)
    advance(p, state, tmp_path, path, completed('100', status, '1:0'), submit, now=1)
    assert state['tasks']['a']['status'] == 'failed'
    assert len(submitted) == 2


def test_uncertain_submission_is_durable_and_never_repeated(tmp_path):
    p, path, state, _, _ = setup(tmp_path)
    calls = []

    def submit(*args):
        calls.append(args)
        raise TimeoutError('Connection lost after sbatch')
    advance(p, state, tmp_path, path, {}, submit, now=0)
    assert state['status'] == 'needs_attention'
    resumed = load_state(p, path)
    advance(p, resumed, tmp_path, path, {}, submit, now=1)
    assert len(calls) == 1


def test_plan_changes_and_cycles_rejected(tmp_path):
    p, path, state, _, submit = setup(tmp_path)
    advance(p, state, tmp_path, path, {}, submit, now=0)
    p['cpu_limit'] = 8
    with pytest.raises(ValueError, match='Plan changed'):
        load_state(p, path)
    p['tasks'][0]['required'] = ['b']
    with pytest.raises(ValueError, match='Cyclic'):
        validate(p)


def test_locks_and_accounting_reservations(tmp_path):
    p = plan()
    p['tasks'][0]['locks'] = p['tasks'][2]['locks'] = ['month']
    p, path, state, submitted, submit = setup(tmp_path, p)
    advance(p, state, tmp_path, path, {}, submit, now=0)
    assert len(submitted) == 1
    advance(p, state, tmp_path, path, {}, submit, now=1)
    advance(p, state, tmp_path, path, {}, submit, now=902)
    assert state['status'] == 'needs_attention'
    assert state['tasks']['a']['status'] == 'active'
    assert len(submitted) == 1


def test_queue_overrides_stale_terminal_accounting(monkeypatch):
    values = iter(['100|NODE_FAIL|2|1:0\n', '100|PENDING|2\n'])
    monkeypatch.setattr('subprocess.check_output', lambda *a, **k: next(values))
    assert slurm_states(['100'], {})['100']['state'] == 'PENDING'


def test_declared_retry_safety_and_allocation_guard(tmp_path):
    p, path, state, _, submit = setup(tmp_path)
    p['tasks'][0]['retry_safe'] = False
    advance(p, state, tmp_path, path, {}, submit, now=0)
    advance(p, state, tmp_path, path, completed('100', 'NODE_FAIL', '1:0'), submit, now=1)
    assert state['tasks']['a']['status'] == 'failed'
    advance(p, state, tmp_path, path, completed('101', 'RUNNING', cpus=128), submit, now=2)
    assert state['status'] == 'needs_attention'
    assert json.loads(path.read_text())['tasks']['independent']['status'] == 'active'


def test_completed_job_absent_from_queue_uses_accounting(monkeypatch):
    calls = []
    def query(command, **kwargs):
        calls.append(command)
        if command[0] == 'sacct':
            return '100|COMPLETED|2|0:0\n'
        assert '-j' not in command
        return '999|RUNNING|64\n'
    monkeypatch.setattr('subprocess.check_output', query)
    assert slurm_states(['100'], {}) == completed('100')
    assert len(calls) == 2


def test_unknown_job_is_not_assumed_completed(monkeypatch):
    monkeypatch.setattr('subprocess.check_output', lambda *a, **k: '')
    assert slurm_states(['100'], {}) == {}


def test_real_queue_failure_remains_an_error(monkeypatch):
    import subprocess
    def query(command, **kwargs):
        if command[0] == 'sacct':
            return '100|COMPLETED|2|0:0\n'
        raise subprocess.CalledProcessError(1, command, stderr='controller unreachable')
    monkeypatch.setattr('subprocess.check_output', query)
    with pytest.raises(subprocess.CalledProcessError):
        slurm_states(['100'], {})
