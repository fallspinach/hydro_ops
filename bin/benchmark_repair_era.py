"""Two-day modern combined candidate; no live publication or scientific acceptance."""
import argparse
import hashlib
import json
import multiprocessing
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import benchmark_combined_repair as benchmark
from netCDF4 import Dataset

from hydro_ops.forcing.operations import OperationalLayout
from hydro_ops.forcing.precipitation_cache import prepare
from hydro_ops.forcing.rain_repair_writer import fingerprint


def prepare_cache(task):
    root, first, days, directory, work, optimized, bank = task
    tick = time.monotonic()
    prepare(first, days, OperationalLayout.project_defaults(root), directory, work,
            remap_workers=2, scratch_optimized=optimized, stage4_mask_bank=bank)
    return directory, time.monotonic()-tick


def cache_spans(days, chunk_days=2):
    """Keep the reference plan; larger chunks trim excess trailing calendar days."""
    if chunk_days not in (2, 3) or days < 1:
        raise ValueError('Invalid cache plan')
    return [(offset, 2 if chunk_days == 2 else min(chunk_days, days+1-offset))
            for offset in range(-1, days+1, chunk_days)]


def payload_digests(path):
    """Compare numeric payloads, not path-dependent provenance or HDF5 bytes."""
    result = {}
    with Dataset(path) as ds:
        ds.set_auto_maskandscale(False)
        for name, variable in ds.variables.items():
            checksum = hashlib.sha256()
            if variable.ndim:
                for index in range(variable.shape[0]):
                    checksum.update(variable[index].tobytes())
            else:
                checksum.update(variable[...].tobytes())
            result[name] = {'shape': list(variable.shape), 'dtype': str(variable.dtype),
                            'sha256': checksum.hexdigest()}
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--tile-workers', type=int, choices=[1, 4], required=True)
    p.add_argument('--start', type=date.fromisoformat, required=True)
    p.add_argument('--stream', choices=('retro', 'nrt'), default='retro')
    p.add_argument('--following-context', type=Path, help='Read-only NRT context at the final retro boundary')
    p.add_argument('--days', type=int, choices=[*range(1, 8), 14], default=2)
    p.add_argument('--thermal-method', choices=['fast_8_vectorized', 'fast_8_stable'], default='fast_8_vectorized')
    p.add_argument('--cache-workers', type=int, choices=[1, 2, 4], default=1)
    p.add_argument('--cache-days', type=int, choices=[2, 3], default=2)
    p.add_argument('--scratch-optimized', action='store_true')
    p.add_argument('--stage4-mask-bank', type=Path)
    p.add_argument('--timing-only', action='store_true', help='Benchmark precipitation preparation; no candidate or publication')
    p.add_argument('--rebuild-prism-targets-from', type=date.fromisoformat,
                   help='NRT recovery: construct PRISM targets instead of trusting legacy totals')
    args = p.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    job = os.environ['SLURM_JOB_ID']
    scratch = Path(f"/scratch/{os.environ['SLURM_JOB_USER']}/job_{job}/modern-timing")
    scratch.mkdir(parents=True, exist_ok=False)
    report_path = root/'forcing/work'/f'modern-combined-{job}.json'
    report = {'status': 'running', 'production_modified': False, 'scientific_acceptance': False,
              'thermal_scope': 'NLDAS reference reconstruction; NLDAS-selected scope; 96-hour production equivalence gate passed separately',
              'start': str(args.start), 'stream': args.stream, 'hours': {}, 'caches': []}
    tick = time.monotonic()
    try:
        if not args.timing_only:
            missing = []
            for offset in range(-3, args.days+3):
                day = args.start + timedelta(days=offset)
                path = root/'forcing/inputs/nasa/nldas2/fora0125_hourly_v2.0'/day.strftime('%Y/NLDAS_FORA0125_H.A%Y%m%d.020.nc')
                if not path.is_file():
                    missing.append(str(path))
            if missing:
                raise FileNotFoundError('Archive native NLDAS daily inputs before remapping: '+', '.join(missing))
        # Two batches cover the three right-closed windows and full six-hour
        # CNRFC blocks. Only owned calendar hours enter the timing inventory.
        tasks = []
        for i, (offset, count) in enumerate(cache_spans(args.days, args.cache_days)):
            first = args.start + timedelta(days=offset)
            directory = scratch/f'cache{i}'
            tasks.append((root, first, count, directory, scratch/f'work{i}', args.scratch_optimized,
                          args.stage4_mask_bank))
        report['cache_workers'] = args.cache_workers
        report['cache_days'] = args.cache_days
        report['scratch_optimized'] = args.scratch_optimized
        report['expected_cache_hours'] = sum(task[2]*24 for task in tasks)
        if args.cache_workers == 1:
            completed = [prepare_cache(task) for task in tasks]
        else:
            with ProcessPoolExecutor(max_workers=args.cache_workers,
                                     mp_context=multiprocessing.get_context('spawn')) as pool:
                completed = list(pool.map(prepare_cache, tasks))
        report['cache_seconds'] = [seconds for _, seconds in completed]
        for (_, first, count, directory, _, _, _), (finished, _) in zip(tasks, completed, strict=True):
            assert directory == finished
            cache = json.loads((directory/'cache.json').read_text())
            report['caches'].append(cache)
            for stamp, identity in cache['outputs'].items():
                if first.isoformat() <= stamp[:10] < (first+timedelta(days=count)).isoformat():
                    path = Path(identity[0])
                    report['hours'][stamp] = {'path': str(path), 'identity': list(fingerprint(path))}
            report_path.write_text(json.dumps(report, indent=2)+'\n')
        report['replay_seconds'] = time.monotonic()-tick
        if args.timing_only:
            report['payloads'] = {stamp: payload_digests(Path(item['path']))
                                  for stamp, item in report['hours'].items()}
            report['status'] = 'completed_timing_benchmark'
            report['total_seconds'] = time.monotonic()-tick
            return
        manifest = scratch/'timing.json'
        manifest.write_text(json.dumps({'status': 'prepared_diagnostic', 'hours': report['hours']})+'\n')
        sys.argv = [sys.argv[0], '--start', str(args.start), '--days', str(args.days), '--mode', 'combined',
                    '--stream', args.stream,
                    '--tile-workers', str(args.tile_workers), '--timing-manifest', str(manifest),
                    '--thermal-method', args.thermal_method]
        if args.following_context:
            sys.argv += ['--following-context', str(args.following_context)]
        if args.rebuild_prism_targets_from:
            sys.argv += ['--rebuild-prism-targets-from', str(args.rebuild_prism_targets_from)]
        benchmark.main()
        # Source and static identities must still agree after the final writer.
        def verify(value):
            if isinstance(value, dict):
                for item in value.values():
                    verify(item)
            elif isinstance(value, list) and len(value) == 4 and isinstance(value[0], str):
                assert list(fingerprint(Path(value[0]))) == value[1:]
        for cache in report['caches']:
            verify(cache['inputs'])
            verify(cache['static'])
        report['status'] = 'completed_diagnostic'
        report['total_seconds'] = time.monotonic()-tick
        candidate_report = root/'forcing/work'/f'combined-repair-{job}'/'report.json'
        combined = json.loads(candidate_report.read_text())
        combined['modern_replay'] = {'report': str(report_path), 'seconds': report['replay_seconds'],
                                     'end_to_end_seconds': report['total_seconds']}
        candidate_report.write_text(json.dumps(combined, indent=2)+'\n')
    except Exception as exc:
        report.update(status='failed', error=repr(exc), total_seconds=time.monotonic()-tick)
        raise
    finally:
        report_path.write_text(json.dumps(report, indent=2)+'\n')


if __name__ == '__main__':
    main()
