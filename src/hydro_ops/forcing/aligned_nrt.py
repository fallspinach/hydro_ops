"""Dependency closure for the accepted source-built NRT constraint kernel.

This interface does not activate or publish the operational daily cycle.
"""
from datetime import timedelta
from pathlib import Path

POLICY = 'source_aligned_13_12_fast8stable_v1'


def dependencies(root, baseline, start, days, *, prism_root=None):
    """Exact calendar inputs for rain windows and the thermal context stencil."""
    if not 1 <= days <= 7:
        raise ValueError('Expected one to seven target days')
    root, baseline = Path(root), Path(baseline)
    baselines = [baseline / (start + timedelta(days=i)).strftime(
        '%Y/%m/%Y%m%d.LDASIN_DOMAIN1') for i in range(-3, days + 3)]
    prism = Path(prism_root) if prism_root else root / 'forcing/inputs/oregon_state/prism/an/4km/daily'
    targets = []
    for variable, offsets in [('ppt', range(days + 1)),
                              ('tmin', range(-2, days + 3)),
                              ('tmax', range(-2, days + 3))]:
        targets.extend(prism / variable / (start + timedelta(days=i)).strftime(
            f'%Y/%m/prism_{variable}_us_25m_%Y%m%d.nc') for i in offsets)
    return baselines, targets


def snapshot(paths):
    """Fail before numerical work if any required dependency is unavailable."""
    result = {}
    missing = []
    for path in sorted(set(map(Path, paths))):
        try:
            stat = path.stat()
            if not path.is_file() or stat.st_size == 0:
                raise FileNotFoundError(path)
            result[str(path.resolve())] = [stat.st_ino, stat.st_size, stat.st_mtime_ns]
        except FileNotFoundError:
            missing.append(str(path))
    if missing:
        raise ValueError('Missing aligned NRT dependencies: ' + ', '.join(missing))
    return result


def candidate_reusable(record, signature):
    """Candidate reuse is separate from scientific acceptance/publication."""
    if record.get('status') != 'candidate_ready' or record.get('signature') != signature:
        return False
    try:
        return snapshot(record['outputs']) == record['outputs']
    except (KeyError, ValueError, OSError):
        return False
