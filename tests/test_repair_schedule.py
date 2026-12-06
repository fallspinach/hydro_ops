import json
from dataclasses import asdict
from datetime import date

import pytest

from hydro_ops.forcing.repair_schedule import Task, ready_tasks, schedule, summary_months


def test_ready_dispatch_preserves_science_capacity_and_locks():
    tasks = [Task('b1', 'build', 32, 1), Task('b2', 'build', 32, 1),
             Task('a1', 'audit', 8, 1, ('b1',)),
             Task('p1', 'publish', 8, 1, ('a1',), ('month',)),
             Task('p2', 'publish', 8, 1, ('a1',), ('month',))]
    assert ready_tasks(tasks, set(), {'b1'}, 32, {}) == []
    assert ready_tasks(tasks, {'b1'}, {'b2'}, 40, {}) == ['a1']
    assert ready_tasks(tasks, {'b1', 'a1'}, {'b2'}, 48, {}) == ['p1']
    assert ready_tasks(tasks, {'b1', 'a1'}, {'b2', 'p1'}, 48, {}) == []


def test_ready_dispatch_uses_any_free_capacity_and_stage_limit():
    tasks = [Task(f'b{i}', 'build', 32, 1) for i in range(4)]
    assert ready_tasks(tasks, {'b0'}, {'b1'}, 64, {'build': 2}) == ['b2']
    assert ready_tasks(tasks, set(), set(), 128, {'build': 2}) == ['b0', 'b1']
    with pytest.raises(ValueError):
        ready_tasks(tasks, {'b0'}, {'b0'}, 128, {})
    with pytest.raises(ValueError):
        ready_tasks(tasks, set(), {'b0', 'b1'}, 32, {})


def test_ready_dispatch_does_not_need_expired_slurm_ids():
    tasks = [Task('audit', 'audit', 8, 1), Task('gate', 'gate', 8, 1, ('audit',))]
    # Completion represents verified acceptance, not a still-queryable SLURM ID.
    assert ready_tasks(tasks, {'audit'}, set(), 8, {}) == ['gate']
    assert ready_tasks(tasks, set(), {'audit'}, 8, {}) == []


def test_exported_production_tasks_keep_reader_gates_and_month_locks():
    tasks = [Task('prepare', 'prepare', 8, 1), Task('reader', 'build', 32, 1),
             Task('gate', 'gate', 8, 1),
             Task('publish', 'publish', 8, 1, ('prepare', 'reader', 'gate'), ('month',)),
             Task('other-publish', 'publish', 8, 1, ('prepare',), ('month',))]
    decoded = json.loads(json.dumps([asdict(task) for task in tasks]))
    restored = [Task(**{**t, 'required': tuple(t['required']), 'locks': tuple(t['locks'])}) for t in decoded]
    assert restored == tasks
    assert 'publish' not in ready_tasks(restored, {'prepare', 'gate'}, {'reader'}, 256, {'publish': 16})
    assert ready_tasks(restored, {'prepare', 'gate', 'reader'}, {'other-publish'}, 256, {'publish': 16}) == []


@pytest.mark.parametrize('cpu_limit,build_cpus,build_limit,publish_limit',
                         [(128, 16, 8, 3), (1024, 64, 16, 32)])
def test_cpu_and_lock_limits_survive_wrong_runtime_estimates(cpu_limit, build_cpus, build_limit, publish_limit):
    tasks = []
    for i in range(40):
        tasks.extend([
            Task(f'b{i}', 'build', build_cpus, 24),
            Task(f'a{i}', 'audit', 8, 23, (f'b{i}',)),
            Task(f'p{i}', 'publish', 8, 17, (f'a{i}',), (f'month-{i%7}',)),
        ])
    plan = schedule(tasks, cpu_limit=cpu_limit,
                    stage_limits={'build':build_limit, 'publish':publish_limit})
    by_key = {t.key:t for t in tasks}
    ends = {}
    intervals = []
    for i,row in enumerate(plan):
        t = by_key[row['key']]
        assert row['afterok'] == list(t.required)
        deps = row['afterok']+row['afterany']
        start = max((ends[d] for d in deps), default=0)
        end = start+t.minutes*(1+(i%5))
        ends[t.key] = end
        intervals.append((start,end,t))
    for instant in sorted({a for a,_,_ in intervals}):
        active = [t for a,b,t in intervals if a <= instant < b]
        assert sum(t.cpus for t in active) <= cpu_limit
        assert sum(t.stage=='publish' for t in active) <= publish_limit
        assert sum(t.stage=='build' for t in active) <= build_limit
        locks = [lock for t in active for lock in t.locks]
        assert len(locks) == len(set(locks))


def test_capacity_wait_does_not_require_scientific_success():
    plan = schedule([Task('a','build',8,10),Task('b','build',8,10)],cpu_limit=8)
    assert plan[1]['afterok'] == []
    assert plan[1]['afterany'] == ['a']


def test_downstream_gets_capacity_before_more_builds():
    plan = schedule([Task('b1','build',8,24),Task('b2','build',8,24),
                     Task('a1','audit',8,23,('b1',))],cpu_limit=8)
    assert [r['key'] for r in plan] == ['b1','a1','b2']


def test_month_summary_waits_for_next_midnight_writer():
    blocks = [{'key':'jan','start':date(1988,1,1),'end':date(1988,1,31)},
              {'key':'feb','start':date(1988,2,1),'end':date(1988,2,29)},
              {'key':'mar','start':date(1988,3,1),'end':date(1988,3,7)}]
    months = {m['start']:m for m in summary_months(blocks)}
    assert months[date(1988,1,1)]['required_publishers'] == ['feb','jan']
    assert months[date(1988,2,1)]['required_publishers'] == ['feb','mar']
    assert months[date(1988,2,1)]['end'] == date(1988,2,29)
    assert months[date(1987,12,1)]['required_publishers'] == ['jan']
    assert months[date(1987,12,1)]['summary_lock'] != months[date(1988,1,1)]['summary_lock']


@pytest.mark.parametrize('tasks', [[Task('a','build',9,1)],
    [Task('a','build',1,1,('missing',))],
    [Task('a','build',1,1,('b',)),Task('b','build',1,1,('a',))],
    [Task('a','build',1,1),Task('a','build',1,1)]])
def test_invalid_plans_fail_closed(tasks):
    with pytest.raises(ValueError):
        schedule(tasks,cpu_limit=8)
