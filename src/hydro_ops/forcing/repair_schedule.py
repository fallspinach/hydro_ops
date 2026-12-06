"""Static resource-bounded repair dependencies; no new execution controller.

Scientific edges remain afterok. CPU, stage limits and lock ordering add only
afterany edges. Elapsed estimates select an ordering, never release resources:
actual predecessor completion is required even if it takes longer than expected.
"""
from dataclasses import dataclass
from datetime import timedelta
from math import isfinite


@dataclass(frozen=True)
class Task:
    key: str
    stage: str
    cpus: int
    minutes: float
    required: tuple[str, ...] = ()
    locks: tuple[str, ...] = ()


def schedule(tasks, cpu_limit=768, stage_limits=None):
    """Return submission order, safety edges and capacity-only edges."""
    tasks = list(tasks)
    pending = {t.key: t for t in tasks}
    if len(pending) != len(tasks) or cpu_limit < 1:
        raise ValueError('Unique task IDs and a positive CPU limit are required')
    for t in tasks:
        if (not 0 < t.cpus <= cpu_limit or not isfinite(t.minutes) or t.minutes <= 0
                or not set(t.required) <= pending.keys()):
            raise ValueError(f'Invalid task or prerequisite: {t.key}')
    stage_limits = stage_limits or {'publish': 16}
    if any(n < 1 for n in stage_limits.values()):
        raise ValueError('Stage concurrency limits must be positive')
    cpu_slots = [(0., None)]*cpu_limit
    stage_slots = {s: [(0., None)]*n for s,n in stage_limits.items()}
    locks = {}
    finishes = {}
    result = []
    priority = {'gate': 0, 'publish': 1, 'prepare': 2, 'summary': 3,
                'subset': 4, 'finalize': 5, 'audit': 6, 'build': 7}
    while pending:
        choices = []
        cpu_order = sorted(range(cpu_limit), key=lambda i: cpu_slots[i][0])
        for key,t in pending.items():
            if not set(t.required) <= finishes.keys():
                continue
            cpus = cpu_order[:t.cpus]
            slots = stage_slots.get(t.stage)
            slot = min(range(len(slots)), key=lambda i: slots[i][0]) if slots else None
            start = max([cpu_slots[cpus[-1]][0],
                         *[finishes[d] for d in t.required],
                         *[locks.get(lock, (0., None))[0] for lock in t.locks],
                         slots[slot][0] if slots else 0.])
            choices.append((start, priority.get(t.stage, 8), key, cpus, slot))
        if not choices:
            raise ValueError('Scientific dependency cycle')
        start, _, key, cpus, slot = min(choices)
        t = pending.pop(key)
        owners = [cpu_slots[i][1] for i in cpus]
        owners += [locks[lock][1] for lock in t.locks if lock in locks]
        if slot is not None:
            owners.append(stage_slots[t.stage][slot][1])
        waits = set(owners)-{None}-set(t.required)
        end = start+t.minutes
        for i in cpus:
            cpu_slots[i] = (end,key)
        for lock in t.locks:
            locks[lock] = (end,key)
        if slot is not None:
            stage_slots[t.stage][slot] = (end,key)
        finishes[key] = end
        result.append({'key':key, 'stage':t.stage, 'cpus':t.cpus,
                       'afterok':list(t.required), 'afterany':sorted(waits),
                       'estimated_start_minutes':start,'estimated_end_minutes':end})
    return result


def summary_months(blocks):
    """Affected month ranges and hourly-writer dependencies, including midnight.

    Blocks have key/start/end. Existing boundary inputs outside the supplied
    campaign still require an audited coverage preflight before submission.
    """
    affected = set()
    for b in blocks:
        day = b['start']-timedelta(days=1)
        while day <= b['end']:
            affected.add(day.replace(day=1))
            day += timedelta(days=1)
    result = []
    for first in sorted(affected):
        stop = (first.replace(day=28)+timedelta(days=4)).replace(day=1)
        writers = sorted(b['key'] for b in blocks if b['start'] <= stop and b['end'] >= first)
        result.append({'start':first, 'end':stop-timedelta(days=1),
                       'boundary':stop, 'required_publishers':writers,
                       'summary_lock':f'summaries-{first.year}',
                       'subset_lock':f'summary-subsets-{first.year}'})
    return result


def ready_tasks(tasks, completed, reserved, cpu_limit, stage_limits, *, disabled=()):
    """Select ready tasks; pending SLURM submissions also reserve their resources.

    Caller must verify acceptance before marking completion. Submission failures
    or uncertain accounting must retain reservations, never free capacity early.
    This selector does not alter scientific dependencies or scratch admission.
    """
    tasks = list(tasks)
    by_key = {t.key: t for t in tasks}
    if (len(by_key) != len(tasks) or not (set(completed) | set(reserved)) <= by_key.keys()
            or set(completed) & set(reserved) or cpu_limit < 1):
        raise ValueError('Invalid dispatch state')
    for task in tasks:
        if not 0 < task.cpus <= cpu_limit or not set(task.required) <= by_key.keys():
            raise ValueError('Invalid task')
    active = [by_key[key] for key in reserved]
    used = sum(t.cpus for t in active)
    held = [lock for t in active for lock in t.locks]
    if used > cpu_limit or len(held) != len(set(held)):
        raise ValueError('Existing reservation conflict')
    priority = {'gate': 0, 'publish': 1, 'prepare': 2, 'summary': 3,
                'subset': 4, 'finalize': 5, 'audit': 6, 'build': 7}
    selected = []
    for task in sorted(tasks, key=lambda t: (priority.get(t.stage, 8), t.key)):
        if (task.key in completed or task.key in reserved or task.key in disabled
                or not set(task.required) <= set(completed)
                or used+task.cpus > cpu_limit or set(task.locks) & set(held)
                or sum(t.stage == task.stage for t in active) >= stage_limits.get(task.stage, len(tasks))):
            continue
        selected.append(task.key)
        active.append(task)
        used += task.cpus
        held.extend(task.locks)
    return selected
