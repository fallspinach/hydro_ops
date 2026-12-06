"""Compare parallel-window candidates to the accepted serial-window benchmark."""
import argparse
import json
import os
from pathlib import Path

import numpy as np
from finish_parallel_repair_trials import task_job
from netCDF4 import Dataset
from trial_fullgrid_temperature import field


def main():
    p = argparse.ArgumentParser(description=__doc__)
    reference = p.add_mutually_exclusive_group(required=True)
    reference.add_argument('--reference-array', type=int)
    reference.add_argument('--reference-job', type=int)
    p.add_argument('--candidate-job', type=int, required=True)
    args = p.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])/'forcing/work'
    output = root/f'parallel-rain-check-{os.environ["SLURM_JOB_ID"]}.json'
    report = {'status': 'running', 'production_modified': False, 'scientific_acceptance': False}
    try:
        jobs = [task_job(args.reference_array, 1) if args.reference_array else args.reference_job, args.candidate_job]
        runs = [json.loads((root/f'combined-repair-{j}'/'report.json').read_text()) for j in jobs]
        assert runs[0]['start'] == runs[1]['start'] and runs[0]['days'] == runs[1]['days']
        for run in runs:
            assert run['status'] == 'completed_diagnostic' and run['days'] in (2, 7, 14)
            assert len(run['files']) == run['days'] and len(run['rain_windows']) == run['days']+1
            assert all(w['spatial_reuse_diagnostic']['spatial_reuse_verified'] for w in run['rain_windows'])
            if 'modern_replay' in run:
                replay = json.loads(Path(run['modern_replay']['report']).read_text())
                assert replay['status'] == 'completed_diagnostic'
                assert len(replay['hours']) == replay.get(
                    'expected_cache_hours', 48*len(range(-1, run['days']+1, 2)))
        if 'modern_replay' not in runs[1]:
            assert runs[1]['rain_window_workers'] == 4
        for a, b in zip(runs[0]['files'], runs[1]['files'], strict=True):
            assert Path(a['candidate']).name == Path(b['candidate']).name
            with Dataset(a['candidate']) as x, Dataset(b['candidate']) as y:
                np.testing.assert_array_equal(x['time'][:], y['time'][:])
                assert x['time'].units == y['time'].units
                for row in range(0, x['T2D'].shape[1], 256):
                    key = (slice(None), slice(row, row+256), slice(None))
                    for name in ('RAINRATE', 'T2D', 'Q2D', 'LWDOWN'):
                        np.testing.assert_array_equal(field(x, name, key), field(y, name, key))
        report['timings'] = [{k: r[k] for k in ('elapsed_seconds', 'phases', 'peak_rss_KiB')} for r in runs]
        report['wall_time_speedup'] = runs[0]['elapsed_seconds']/runs[1]['elapsed_seconds']
        if all('modern_replay' in run for run in runs):
            report['modern_replay'] = [run['modern_replay'] for run in runs]
        report['status'] = 'passed_exact_comparison'
        report['memory_note'] = 'Parent RSS excludes concurrent child RSS; inspect SLURM accounting too.'
    except Exception as exc:
        report.update(status='needs_attention', error=repr(exc))
        raise
    finally:
        output.write_text(json.dumps(report, indent=2)+'\n')
        print(output, flush=True)


if __name__ == '__main__':
    main()
