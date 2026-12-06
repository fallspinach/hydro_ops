"""Aligned constraint execution behind the existing NRT cycle lock.

The commissioning path is sandbox-only until its full-cycle activation gate passes.
Native latest-hour/GFS production remains owned by RecentNrt.
"""
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from datetime import timedelta
from pathlib import Path

from netCDF4 import Dataset

from hydro_ops.forcing.aligned_nrt import POLICY, dependencies, snapshot
from hydro_ops.forcing.repair_transaction import atomic_json


def live_commissioning_plan(root):
    """An explicit bounded canary does not enable unattended operational writes."""
    path = os.environ.get('HYDRO_OPS_ALIGNED_LIVE_PLAN')
    if not path:
        return None
    root = Path(root).resolve()
    plan_path = Path(path).resolve()
    plan_path.relative_to(root/'forcing/work')
    plan = json.loads(plan_path.read_text())
    gate_path = root/plan['commissioning_report']
    gate = json.loads(gate_path.read_text())
    if (gate.get('status') != 'passed_isolated_runner_and_downstream'
            or plan.get('scope') != 'bounded_live_aligned_daily_cycle'
            or plan.get('cron_enabled') is not False):
        raise ValueError('Live commissioning requires accepted isolated evidence and paused cron')
    from datetime import date
    start, end = date.fromisoformat(plan['start']), date.fromisoformat(plan['end'])
    if not 0 <= (end-start).days <= 2:
        raise ValueError('Live commissioning is limited to three calendar days')
    if os.environ.get('HYDRO_OPS_ALIGNED_PRISM_ROOT'):
        raise ValueError('Private PRISM overrides cannot publish into live roots')
    return plan


def require_sandbox(engine, days=()):
    plan = None
    for path in (engine.output, engine.baseline):
        if not path.resolve().is_relative_to((engine.root/'forcing/work').resolve()):
            plan = live_commissioning_plan(engine.root)
            if plan is None:
                raise ValueError('Aligned NRT cycle awaits operational activation; use isolated roots')
            expected = engine.root/'forcing/outputs/conus'
            if (engine.output.resolve() != (expected/'nrt/hourly').resolve()
                    or engine.baseline.resolve() != (expected/'baseline/hourly').resolve()):
                raise ValueError('Live commissioning requires canonical NRT and baseline roots')
    if plan is not None and (not days or any(not plan['start'] <= str(d) <= plan['end'] for d in days)):
        raise ValueError('Publication outside the bounded commissioning interval')


def targets(engine, day):
    """Selected mature targets are authoritative; halo-only targets may be newer."""
    from hydro_ops.forcing.prism_maturity import selected_nrt_paths
    override = os.environ.get('HYDRO_OPS_ALIGNED_PRISM_ROOT')
    if override:
        base = Path(override).resolve()
        base.relative_to((engine.root/'forcing/work').resolve())
        _, paths = dependencies(engine.root, engine.baseline, day, 1, prism_root=base)
        return paths if all(p.is_file() for p in paths) else []
    selected = selected_nrt_paths(engine.root, day)
    if not all(p.is_file() for p in selected):
        return []
    _, paths = dependencies(engine.root, engine.baseline, day, 1)
    chosen = {p.name: p for p in selected}
    result = []
    for path in paths:
        if path.name in chosen:
            result.append(chosen[path.name])
        else:
            # Validate an existing frozen halo selection before using it.
            label = day.__class__.fromisoformat(
                f'{path.stem[-8:-4]}-{path.stem[-4:-2]}-{path.stem[-2:]}')
            halo = selected_nrt_paths(engine.root, label)
            matching = next((p for p in halo if p.name == path.name and p.is_file()), None)
            result.append(matching or path)
    return result if all(p.is_file() for p in result) else []


def accepted_candidate(candidate, audit):
    return (candidate.get('status') == 'completed_diagnostic'
            and candidate.get('thermal_method') == 'fast_8_stable'
            and candidate.get('thermal_reference') == 'accepted_filled_source_baseline_temperature'
            and candidate.get('source_build', {}).get('legacy_forcing_inputs_used') is False
            and bool(candidate.get('rain_windows'))
            and all(w.get('spatial_reuse_diagnostic', {}).get('spatial_reuse_verified') is True
                    for w in candidate['rain_windows'])
            and audit.get('status') == 'passed_ingestion_checks_scientific_review_pending'
            and bool(audit.get('fullgrid'))
            and all(r.get('all_eight_fields_finite_physical') is True for r in audit['fullgrid']))


def native_baseline_latest(engine, day):
    """Share full context with constrained neighbors when it is available."""
    from hydro_ops.forcing.nrt_cycle import baseline_plan
    try:
        baseline_plan(day, engine.layout, engine.config)
    except FileNotFoundError:
        return True
    except ValueError as error:
        if not str(error).startswith('Missing precipitation candidates at required hours:'):
            raise
        return True
    return False


def run_days(engine, days, progress=lambda record: None):
    from hydro_ops.forcing import nrt_cycle as cycle
    require_sandbox(engine, days)
    results, timings = [], []
    # Unique ownership and the cycle lock serialize publication; each numerical
    # task keeps its real SLURM allocation while having a distinct run key.
    prepared = {}
    for day in dict.fromkeys(days):
        started = time.monotonic()
        prism = targets(engine, day)
        context = [day+timedelta(days=i) for i in range(-3, 4)]
        ready = bool(prism)
        if ready:
            for d in context:
                try:
                    selections, _ = cycle.baseline_plan(d, engine.layout, engine.config)
                except FileNotFoundError:
                    ready = False
                    break
                except ValueError as error:
                    if not str(error).startswith('Missing precipitation candidates at required hours:'):
                        raise
                    ready = False
                    break
                if any(s.product != 'nldas2' for s in selections):
                    ready = False
                    break
        if not ready:
            oldpath = cycle.day_path(engine.output, day)
            old = cycle.read_json(Path(str(oldpath)+'.nrt-receipt.json'))
            if old.get('prism_constrained'):
                if old.get('status') != 'passed' or old.get('published_identity') != cycle.identity(oldpath):
                    raise ValueError('Cannot retain stale constrained publication while context is unavailable')
                result = {'day': str(day), 'status': 'unchanged', 'prism_constrained': True,
                          'constraint_deferred': 'awaiting_validated_context', 'gfs_hours': old.get('gfs_hours', 0)}
            else:
                result = engine.produce_day(day, latest=True,
                                           baseline_latest=native_baseline_latest(engine, day))
                result['constraint_deferred'] = 'awaiting_mature_targets_or_validated_context'
            results.append(result)
            progress(result)
            continue
        records = []
        for d in context:
            if d not in prepared:
                prepared[d] = engine.baseline_day(d)
            records.append(prepared[d])
        code = [engine.root/'bin'/name for name in (
            'build_aligned_nrt_candidate.py', 'benchmark_combined_repair.py',
            'benchmark_prism_window_retiming.py', 'combined_repair_tiles.py',
            'audit_repair_readiness.py', 'trial_fullgrid_temperature.py')]
        code += list((engine.root/'src/hydro_ops/forcing').glob('*.py'))
        baselines = [p for p, _ in records]
        pins = snapshot([*baselines, *[Path(str(p)+'.nrt-receipt.json') for p in baselines], *prism, *code])
        inputs = {'policy': POLICY, 'dependencies': pins,
                  'baseline_fingerprints': [r['input_fingerprint'] for _, r in records],
                  'prism': [cycle.identity(p) for p in prism], 'assets': engine.assets}
        expected = cycle.fingerprint(inputs)
        destination = cycle.day_path(engine.output, day)
        receipt_path = Path(str(destination)+'.nrt-receipt.json')
        old = cycle.read_json(receipt_path)
        if cycle.up_to_date(destination, old, expected):
            results.append({'day': str(day), 'status': 'unchanged', 'prism_constrained': True,
                            'gfs_hours': old['gfs_hours']})
            progress(results[-1])
            continue
        key = f"{os.environ['SLURM_JOB_ID']}-{day:%Y%m%d}-{uuid.uuid4().hex[:8]}"
        work = engine.root/'forcing/work'/f'aligned-cycle-{key}'
        work.mkdir()
        frozen = work/'prism'
        for path in prism:
            variable = path.name.split('_')[1]
            target = frozen/variable/path.parent.parent.name/path.parent.name/path.name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
        def invoke(*args):
            subprocess.run([sys.executable, *map(str, args)], cwd=engine.root, check=True)
        invoke(engine.root/'bin/build_aligned_nrt_candidate.py', '--start', day, '--days', 1,
               '--baseline-root', engine.baseline, '--prism-root', frozen,
               '--receipt', work/'candidate.json', '--run-key', key)
        built = cycle.read_json(work/'candidate.json')
        candidate = cycle.read_json(Path(built['candidate_report']))
        invoke(engine.root/'bin/audit_repair_readiness.py', '--candidate-report', built['candidate_report'],
               '--output-directory', work/'audit', '--fullgrid', '--equivalence-gate',
               engine.root/'forcing/work/modern-temperature-equivalence-check-5368837.json')
        audit = cycle.read_json(work/'audit/report.json')
        if not accepted_candidate(candidate, audit):
            raise ValueError('Aligned candidate failed settled numerical/physical gates')
        source = Path(candidate['files'][0]['candidate'])
        staged = work/destination.name
        shutil.copy2(source, staged)
        with Dataset(staged, 'r+') as ds:
            if 'diagnostic_only' in ds.ncattrs():
                ds.delncattr('diagnostic_only')
            ds.prism_reconciliation_accepted = 'true'
            ds.prism_interval_end_hours = '13-12 UTC'
            ds.aligned_constraint_policy = POLICY
        engine.audit_final(staged, day, True)
        if snapshot(pins) != pins:
            raise ValueError('Inputs changed during aligned constraints; publication stopped')
        checksum = cycle.transfer(staged, destination)
        center = records[3][1]
        receipt = {'status': 'passed', 'day': str(day), 'input_fingerprint': expected,
            'complete_day': True, 'latest_model_ready_hour': cycle.utc_hours(day)[23].isoformat(),
            'inputs': inputs, 'published_identity': cycle.identity(destination), 'sha256': checksum,
            'as_of': engine.as_of.isoformat(), 'prism_constrained': True,
            'constraint_policy': POLICY, 'gfs_hours': center['gfs_hours'],
            'hourly_primary_sources': center['hourly_primary_sources'],
            'candidate_report': built['candidate_report'], 'physical_audit': str(work/'audit/report.json'),
            'derived_products_pending': True}
        atomic_json(receipt_path, receipt)
        atomic_json(Path(str(destination)+'.manifest.json'), {
            'daily_file': str(destination), 'verified': True, 'forcing_stream': 'nrt',
            'verification': cycle.POLICY, 'nrt_receipt': str(receipt_path), **receipt})
        results.append({'day': str(day), 'status': 'published', 'prism_constrained': True,
                        'gfs_hours': center['gfs_hours'], 'worker_seconds': time.monotonic()-started})
        timings.append({'day': str(day), 'seconds': time.monotonic()-started})
        progress(results[-1])
    return results, {'aligned_days': timings}
