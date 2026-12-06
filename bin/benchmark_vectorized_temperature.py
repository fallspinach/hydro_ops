"""Matched algorithm equivalence/timing gate, or collect full-grid comparison."""
import argparse
import json
import os
import time
from pathlib import Path

import numpy as np
from finish_parallel_repair_trials import task_job

from hydro_ops.forcing.temperature_candidates import correct_temperature


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--collect-array', type=int)
    args = p.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    output = root/'forcing/work'/f'thermal-vectorized-{os.environ["SLURM_JOB_ID"]}.json'
    report = {'production_modified': False, 'scientific_acceptance': False, 'results': []}
    try:
        if args.collect_array:
            for i in range(4):
                day = ['20030115', '20030715'][i//2]
                job = task_job(args.collect_array, i)
                path = root/'forcing/work'/f'thermal-fullgrid-{day}-{job}'/'report.json'
                r = json.loads(path.read_text())
                assert r['status'] == 'completed_diagnostic' and len(r['tiles']) == 15
                assert r['method'] == ['independent', 'fast_8_vectorized'][i%2]
                assert Path(r['candidate']).is_file() and r['unchanged_payload_chunks'] > 0
                tiles = r['tiles']
                result = {'day': day, 'method': r['method'], 'report': str(path),
                          'elapsed_seconds': r['elapsed_seconds'],
                          'corrected_cells': sum(t['corrected_cells'] for t in tiles)}
                for key in ['remap_seconds', 'correction_coupling_seconds', 'write_verify_seconds']:
                    result[key] = sum(t[key] for t in tiles)
                for key in ['tmin_undershoot_K', 'tmax_overshoot_K', 'max_added_jump_K']:
                    result[key] = max(t.get(key, 0) for t in tiles)
                report['results'].append(result)
        else:
            for path in sorted((root/'forcing/work/temperature-candidates-20261117-v1/inputs').glob('*.npz')):
                with np.load(path) as ds:
                    b, lo, hi = ds['baseline'], ds['minimum'], ds['maximum']
                for length in [6, len(b)]:
                    results = {}
                    for method in ['independent', 'fast_8', 'fast_8_vectorized']:
                        durations = []
                        for _ in range(3):
                            tick = time.perf_counter()
                            values, _ = correct_temperature(b[:length], lo[:length], hi[:length], method)
                            durations.append(time.perf_counter()-tick)
                        results[method] = float(np.median(durations))
                        if method == 'fast_8':
                            reference = values
                        if method == 'fast_8_vectorized':
                            difference = float(np.max(abs(values-reference)))
                            np.testing.assert_allclose(values, reference, rtol=0, atol=1e-10)
                    report['results'].append({'month': path.stem, 'days': length, 'cells': b.shape[-1],
                                              'median_seconds': results, 'max_difference_K': difference})
        report['status'] = 'completed_diagnostic'
    except Exception as exc:
        report.update(status='failed', error=repr(exc))
        raise
    finally:
        output.write_text(json.dumps(report, indent=2)+'\n')
        print(output, flush=True)


if __name__ == '__main__':
    main()
