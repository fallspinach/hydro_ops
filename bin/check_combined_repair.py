"""Automatic benchmark gates; numerical consistency is not production acceptance."""
import argparse
import json
import os
from pathlib import Path

import numpy as np
from finish_parallel_repair_trials import task_job
from netCDF4 import Dataset
from trial_fullgrid_temperature import field

from hydro_ops.forcing.repair_batch import calendar_from_windows
from hydro_ops.forcing.temperature_candidates import correct_temperature


def main():
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument('--preflight', action='store_true')
    group.add_argument('--compare-array', type=int)
    group.add_argument('--collect-job', type=int)
    args = p.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    report = {'status': 'running', 'production_modified': False, 'scientific_acceptance': False, 'results': []}
    output = root/'forcing/work'/f'combined-repair-check-{os.environ["SLURM_JOB_ID"]}.json'
    try:
        if args.preflight:
            for path in sorted((root/'forcing/work/temperature-candidates-20261117-v1/inputs').glob('*.npz')):
                with np.load(path) as ds:
                    base, lo, hi = ds['baseline'], ds['minimum'], ds['maximum']
                for days in (7, 14):
                    batched, _ = correct_temperature(base[:days+5], lo[:days+5], hi[:days+5], 'fast_8_vectorized')
                    maximum = 0.
                    for i in range(days):
                        single, _ = correct_temperature(base[i:i+6], lo[i:i+6], hi[i:i+6], 'fast_8_vectorized')
                        maximum = max(maximum, float(abs(calendar_from_windows(batched, i+2)-calendar_from_windows(single, 2)).max()))
                    report['results'].append({'month': path.stem, 'days': days, 'maximum_temperature_difference_K': maximum})
                    if maximum > .01:
                        raise ValueError('Batch halo sensitivity exceeds 0.01 K; investigate before full-grid runs')
        elif args.compare_array:
            jobs = [task_job(args.compare_array, i) for i in range(2)]
            roots = [root/'forcing/work'/f'combined-repair-{j}' for j in jobs]
            reports = [json.loads((r/'report.json').read_text()) for r in roots]
            for r, mode in zip(reports, ['separate', 'combined'], strict=True):
                assert r['status'] == 'completed_diagnostic' and r['mode'] == mode and len(r['files']) == 7
                assert all(w['spatial_reuse_diagnostic']['spatial_reuse_verified'] for w in r['rain_windows'])
            report['timings'] = [{k:r[k] for k in ('mode', 'elapsed_seconds', 'phases', 'peak_rss_KiB')} for r in reports]
            for a, b in zip(reports[0]['files'], reports[1]['files'], strict=True):
                assert Path(a['candidate']).name == Path(b['candidate']).name
                maximum = {n: 0. for n in ('RAINRATE', 'T2D', 'Q2D', 'LWDOWN')}
                with Dataset(a['candidate']) as x, Dataset(b['candidate']) as y:
                    np.testing.assert_array_equal(x['time'][:], y['time'][:])
                    assert x['time'].units == y['time'].units
                    for row in range(0, x['T2D'].shape[1], 256):
                        key = (slice(None), slice(row, row+256), slice(None))
                        for name in maximum:
                            v, w = field(x, name, key), field(y, name, key)
                            np.testing.assert_array_equal(np.isfinite(v), np.isfinite(w))
                            good = np.isfinite(v)
                            if good.any():
                                maximum[name] = max(maximum[name], float(abs(v[good]-w[good]).max()))
                report['results'].append({'day': Path(a['candidate']).name, 'maximum_difference': maximum})
                for name, tolerance in {'RAINRATE': 0., 'T2D': .01, 'Q2D': 1e-5, 'LWDOWN': .5}.items():
                    if maximum[name] > tolerance:
                        raise ValueError(f'Batch difference exceeds benchmark gate: {name} {maximum[name]}')
        else:
            path = root/'forcing/work'/f'combined-repair-{args.collect_job}'/'report.json'
            r = json.loads(path.read_text())
            if r['status'] != 'completed_diagnostic' or len(r['files']) != r['days']:
                raise ValueError('Incomplete follow-up')
            if not all(Path(f['candidate']).is_file() for f in r['files']):
                raise ValueError('Missing follow-up candidates')
            report['results'].append({'report': str(path), 'days': r['days'], 'elapsed_seconds': r['elapsed_seconds'],
                                      'phases': r['phases'], 'peak_rss_KiB': r['peak_rss_KiB']})
        report['status'] = 'passed_diagnostic_gate'
    except Exception as exc:
        report.update(status='needs_attention', error=repr(exc))
        raise
    finally:
        output.write_text(json.dumps(report, indent=2)+'\n')
        print(output, flush=True)


if __name__ == '__main__':
    main()
