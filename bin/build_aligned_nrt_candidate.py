"""Build/reuse an isolated aligned NRT candidate with the accepted repair kernels.

No live publication or operational activation. Independent audit remains required.
"""
import argparse
import fcntl
import json
import os
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from hydro_ops.forcing.aligned_nrt import POLICY, candidate_reusable, dependencies, snapshot
from hydro_ops.forcing.rain_repair_writer import fingerprint
from hydro_ops.forcing.repair_batch import source_baseline_receipt, source_baseline_root
from hydro_ops.forcing.repair_transaction import atomic_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stream', choices=('nrt', 'retro'), default='nrt')
    parser.add_argument('--start', default='2026-09-29')
    parser.add_argument('--days', type=int, choices=range(1, 8), default=2)
    parser.add_argument('--baseline-root', type=Path, required=True)
    parser.add_argument('--receipt', type=Path, required=True)
    parser.add_argument('--prism-root', type=Path, help='Explicit frozen PRISM snapshot')
    parser.add_argument('--run-key', help='Unique task name within the actual SLURM allocation')
    args = parser.parse_args()
    if args.run_key:
        if not args.run_key.replace('-', '').isalnum():
            parser.error('Run key must be alphanumeric with optional hyphens')
        os.environ['HYDRO_OPS_CONSTRAINT_RUN_KEY'] = args.run_key
    run_key = args.run_key or os.environ['SLURM_JOB_ID']
    first = datetime.strptime(args.start, '%Y-%m-%d').replace(tzinfo=UTC)
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    sys.path.insert(0, str(root/'bin'))
    from benchmark_combined_repair import main as constrain

    baseline = source_baseline_root(root, args.baseline_root)
    scratch = Path(f"/scratch/{os.environ['SLURM_JOB_USER']}/job_{os.environ['SLURM_JOB_ID']}")
    scratch.mkdir(parents=True, exist_ok=True)
    args.receipt.resolve().relative_to((root/'forcing/work').resolve())
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    lock = args.receipt.with_suffix('.lock').open('a+')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    baselines, targets = dependencies(root, baseline, first.date(), args.days, prism_root=args.prism_root)
    release_files = []
    if args.stream == 'retro':
        from hydro_ops.forcing.monthly_retro import release_receipts, stable_dependencies
        baselines, targets = stable_dependencies(root, baseline, first.date(), args.days,
                                                prism_root=args.prism_root)
        release_files = release_receipts(targets)
    receipts = [source_baseline_receipt(p) for p in baselines]
    # Baseline receipts carry source/asset identities; current constraint assets
    # and kernel files also participate in the candidate cache key.
    assets = [root/p for p in (
        'forcing/static/remapping/nwm_conus_1km/prism_bilinear.nc',
        'forcing/static/remapping/nwm_conus_1km/nwm_to_prism_conservative_masked.nc',
        'forcing/static/prism/prism_an_4km_elevation.nc',
        'nwm/static/forcing_grid/nwm_conus_1km_elevation.nc')]
    code = list((root/'src/hydro_ops/forcing').glob('*.py')) + [root/'bin'/p for p in (
        'build_aligned_nrt_candidate.py', 'benchmark_combined_repair.py',
        'combined_repair_tiles.py', 'benchmark_prism_window_retiming.py',
        'trial_fullgrid_temperature.py')]
    inputs = snapshot([*baselines, *receipts, *targets, *release_files, *assets, *code])
    signature = {'stream': args.stream, 'policy': POLICY, 'start': args.start, 'days': args.days, 'inputs': inputs}
    previous = json.loads(args.receipt.read_text()) if args.receipt.exists() else {}
    if candidate_reusable(previous, signature):
        print(json.dumps({'status': 'unchanged', 'candidate_report': previous['candidate_report']}))
        return
    records = {}
    identities = {}
    for offset in range(args.days+6):
        day = first+timedelta(days=offset-3)
        path = baseline/day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
        receipt = source_baseline_receipt(path)
        identities[str(receipt)] = fingerprint(receipt)
        identities[str(path)] = fingerprint(path)
        for hour in range(24):
            records[(day+timedelta(hours=hour)).isoformat()] = {
                'path': str(path), 'identity': list(fingerprint(path)), 'time_index': hour}
    manifest = scratch/'source-timing.json'
    atomic_json(manifest, {'status': 'prepared_diagnostic', 'hours': records})
    started = time.monotonic()
    sys.argv = [sys.argv[0], '--start', args.start, '--days', str(args.days), '--stream', args.stream,
                '--mode', 'combined', '--tile-workers', '4', '--thermal-method', 'fast_8_stable',
                '--baseline-root', str(baseline), '--timing-manifest', str(manifest)]
    if args.prism_root:
        sys.argv += ['--prism-root', str(args.prism_root.resolve())]
    constrain()
    for path, pin in identities.items():
        if fingerprint(Path(path)) != pin:
            raise ValueError(f'Baseline changed during constraints: {path}')
    report = root/f"forcing/work/combined-repair-{run_key}/report.json"
    data = json.loads(report.read_text())
    data['source_build'] = {'baseline_root': str(baseline), 'constraint_seconds': time.monotonic()-started,
                            'legacy_forcing_inputs_used': False, 'precipitation_remapped_twice': False}
    atomic_json(report, data)
    if snapshot(inputs) != inputs:
        raise ValueError('Constraint dependencies changed; candidate not reusable')
    outputs = snapshot([report, *[entry['candidate'] for entry in data['files']]])
    atomic_json(args.receipt, {'status': 'candidate_ready', 'scientific_acceptance': False,
        'production_modified': False, 'signature': signature, 'outputs': outputs,
        'candidate_report': str(report), 'candidate_job': os.environ['SLURM_JOB_ID'], 'run_key': run_key})
    lock.close()


if __name__ == '__main__':
    main()
