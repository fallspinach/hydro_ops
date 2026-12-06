"""Persistent SLURM execution for explicitly bounded, acceptance-gated campaigns."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import time

from hydro_ops.forcing.repair_schedule import Task, ready_tasks
from hydro_ops.forcing.repair_transaction import atomic_json

ACTIVE = {'PENDING', 'RUNNING', 'CONFIGURING', 'COMPLETING', 'SUSPENDED', 'REQUEUED', 'RESIZING'}
TRANSIENT = {'NODE_FAIL', 'BOOT_FAIL', 'PREEMPTED'}
TOKEN = re.compile(r'@job:([^@]+)@')


def validate(plan):
    if not plan.get('scope') or not 1 <= plan['cpu_limit'] <= 1024:
        raise ValueError('An explicit scope and CPU ceiling are required')
    if not 0 <= plan.get('max_retries', 2) <= 2:
        raise ValueError('At most two infrastructure retries are allowed')
    tasks = [Task(t['key'], t['stage'], t['cpus'], 1, tuple(t.get('required', [])),
                  tuple(t.get('locks', []))) for t in plan['tasks']]
    ready_tasks(tasks, set(), set(), plan['cpu_limit'], plan.get('stage_limits', {}))
    reached = set()
    while True:
        additions = {t.key for t in tasks if set(t.required) <= reached}-reached
        if not additions:
            break
        reached |= additions
    if reached != {t.key for t in tasks}:
        raise ValueError('Cyclic or unreachable task graph')
    for spec in plan['tasks']:
        if (not re.fullmatch(r'[a-zA-Z0-9_-]+', spec['key']) or not 1 <= spec['cpus'] <= 128
                or not spec.get('command') or not spec.get('acceptance')
                or not 1 <= spec['scratch_gb'] <= 512
                or not 1 <= spec['minutes'] <= 2880):
            raise ValueError('Every task requires a command, acceptance and bounded resources')
        if not all(isinstance(a, str) for a in spec['command']):
            raise ValueError('Command must be an argument list')
        for check in spec['acceptance']:
            if not check.get('path') or not check.get('equals'):
                raise ValueError('Acceptance must check named report fields')
        for arg in spec['command']:
            if not set(TOKEN.findall(arg)) <= set(spec.get('required', [])):
                raise ValueError('Job references must name explicit prerequisites')
    return tasks


def verify(spec, job, root):
    evidence = []
    for check in spec['acceptance']:
        path = root/check['path'].replace('@job@', str(job))
        payload = path.read_bytes()
        data = json.loads(payload)
        for key, expected in check['equals'].items():
            value = data
            for component in key.split('.'):
                value = value[component]
            if value != expected:
                raise ValueError(f'{path}: acceptance mismatch for {key}')
        evidence.append({'path': str(path), 'sha256': hashlib.sha256(payload).hexdigest()})
    return evidence


def render(spec, state):
    return [TOKEN.sub(lambda m: str(state['tasks'][m[1]]['attempts'][-1]['job']), arg)
            for arg in spec['command']]


def load_state(plan, path):
    digest = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
    if path.exists():
        state = json.loads(path.read_text())
        if state['plan_sha256'] != digest:
            raise ValueError('Plan changed; do not reuse this campaign ledger')
        return state
    return {'status': 'ready', 'plan_sha256': digest, 'scope': plan['scope'],
            'tasks': {t['key']: {'status': 'waiting', 'attempts': []} for t in plan['tasks']}}


def advance(plan, state, root, path, observed, submit, *, now=None):
    """One resumable tick. Persist intent before submission; never guess its outcome."""
    now = time.time() if now is None else now
    tasks = validate(plan)
    specs = {s['key']: s for s in plan['tasks']}
    rows = state['tasks']
    if any(r['status'] == 'submission_pending' for r in rows.values()):
        state.update(status='needs_attention', blocker='Uncertain submission: reconcile before resuming')
        atomic_json(path, state)
        return
    for key, row in rows.items():
        if row['status'] != 'active':
            continue
        attempt = row['attempts'][-1]
        item = observed.get(str(attempt['job']))
        if not item:
            row.setdefault('unknown_since', now)
            continue  # Accounting lag never releases the reservation.
        row.pop('unknown_since', None)
        status = item['state'].split()[0].rstrip('+')
        attempt.update(slurm_state=status, allocated_cpus=item.get('cpus', 0))
        if item.get('cpus', 0) > specs[key]['cpus']:
            state.update(status='needs_attention', blocker=f'Unexpected resource allocation: {key}')
            atomic_json(path, state)
            return
        if status in ACTIVE:
            continue
        if status == 'COMPLETED' and item.get('exit') == '0:0':
            try:
                row['evidence'] = verify(specs[key], attempt['job'], root)
                row['status'] = 'accepted'
            except (OSError, ValueError, KeyError, TypeError) as error:
                row.update(status='failed', error=f'Acceptance failed: {error}')
        elif (status in TRANSIENT and specs[key].get('retry_safe', False)
              and len(row['attempts']) <= plan.get('max_retries', 2)):
            row.update(status='retry_wait', not_before=now+60*2**(len(row['attempts'])-1))
        else:
            row.update(status='failed', error=f'Job terminated: {status}, exit={item.get("exit")}')
    if any(now-r.get('unknown_since', now) > 900 for r in rows.values()):
        state.update(status='needs_attention', blocker='Accounting unavailable for over 15 minutes; reservations retained')
        atomic_json(path, state)
        return
    for row in rows.values():
        if row['status'] == 'retry_wait' and row['not_before'] <= now:
            row['status'] = 'waiting'
    for _ in tasks:
        for task in tasks:
            if (rows[task.key]['status'] == 'waiting'
                    and any(rows[k]['status'] in ('failed', 'blocked') for k in task.required)):
                rows[task.key].update(status='blocked', error='Prerequisite failed')
    accepted = {k for k, r in rows.items() if r['status'] == 'accepted'}
    reserved = {k for k, r in rows.items() if r['status'] == 'active'}
    disabled = {k for k, r in rows.items() if r['status'] in ('failed', 'blocked', 'retry_wait')}
    eligible = ready_tasks(tasks, accepted, reserved, plan['cpu_limit'], plan.get('stage_limits', {}),
                          disabled=disabled)
    for key in eligible:
        row = rows[key]
        if row['status'] != 'waiting':
            continue
        row['status'] = 'submission_pending'
        row['attempts'].append({'submitted_at': now, 'command': render(specs[key], state)})
        atomic_json(path, state)
        try:
            job = submit(specs[key], row['attempts'][-1]['command'])
            if not str(job).isdigit():
                raise ValueError('Invalid job identifier')
        except Exception as error:  # noqa: BLE001 -- every uncertain submission must remain reserved
            state.update(status='needs_attention', blocker=f'Uncertain submission for {key}: {error}')
            atomic_json(path, state)
            return
        row['attempts'][-1]['job'] = str(job)
        row['status'] = 'active'
        atomic_json(path, state)
    finished = all(r['status'] in ('accepted', 'failed', 'blocked') for r in rows.values())
    state['status'] = ('completed' if len(accepted) == len(tasks) else 'needs_attention') if finished else 'running'
    state['counts'] = {s: sum(r['status'] == s for r in rows.values())
                       for s in ('waiting', 'active', 'accepted', 'failed', 'blocked', 'retry_wait')}
    state['updated_at'] = now
    atomic_json(path, state)


def slurm_states(ids, env):
    if not ids:
        return {}
    raw = subprocess.check_output(['sacct', '-X', '-n', '-P', '-j', ','.join(ids),
                                   '-o', 'JobIDRaw,State,AllocCPUS,ExitCode'], text=True, env=env, timeout=60)
    result = {}
    for line in raw.splitlines():
        fields = line.split('|')
        if len(fields) >= 4:
            result[fields[0]] = {'state': fields[1], 'cpus': int(fields[2] or 0), 'exit': fields[3]}
    # A requeued job may still have an old terminal accounting record.
    # Query the live queue without a job filter: an aged-out ID makes some
    # SLURM versions reject the entire filtered query, even when sacct knows it.
    # Keep the live-queue override so a requeued job is never accepted early.
    queue = subprocess.check_output(['squeue', '-h', '-o', '%i|%T|%C'],
                                    text=True, env=env, timeout=60)
    for line in queue.splitlines():
        job, status, cpus = line.split('|')
        if job in ids:
            result[job] = {'state': status, 'cpus': int(cpus), 'exit': None}
    return result
