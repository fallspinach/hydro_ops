"""Test near-tie selection on saved offending curves; no production-policy change."""
import argparse
import json
import os
from pathlib import Path

import numpy as np

from hydro_ops.forcing.repair_transaction import atomic_json
from hydro_ops.forcing.temperature_candidates import (
    extrema_hours,
    fixed_pass_range_pull,
    vectorized_soft_anchors,
)


def corrected(base, lo, hi, tolerance, smooth=False):
    initial, _ = vectorized_soft_anchors(base, lo, hi, extrema_tolerance=tolerance, smooth_conflicts=smooth)
    return fixed_pass_range_pull(initial.reshape(-1, 1), np.repeat(lo, 24, axis=0),
        np.repeat(hi, 24, axis=0), 8).reshape(base.shape)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stable', action='store_true')
    parser.add_argument('--jobs', nargs='+', type=int, help='Explicit saved diagnostic job reports')
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    output = root/'forcing/work'/f'temperature-tie-diagnostics-{os.environ["SLURM_JOB_ID"]}.json'
    report = {'status': 'diagnostic_complete_not_acceptance', 'production_modified': False,
              'scope': 'selected saved examples only; not a full-domain acceptance test', 'variants': []}
    examples = []
    for job in (args.jobs or ((5373956, 5373954) if args.stable else (5373148, 5373145))):
        data = json.loads((root/'forcing/work'/f'hrrr-repaired-equivalence-{job}.json').read_text())
        examples.extend(e for t in data['diagnostic_tiles'] for e in t['examples'])
    for tolerance in ((0., .001) if args.stable else (0., .0001, .0003, .001, .003, .01)):
        smooth = args.stable and tolerance > 0
        rows = []
        for e in examples:
            a, b = [np.array(e[key], dtype='f8')[:, :, None] for key in ('baseline_fast_K', 'baseline_cdo_K')]
            lo, hi = [np.array(e[key])[:, None] for key in ('target_min_K', 'target_max_K')]
            ca, cb = [corrected(x, lo, hi, tolerance, smooth) for x in (a, b)]
            old = np.array(e['corrected_fast_K'])[:, :, None]
            anchors = [extrema_hours(x, tolerance=tolerance) for x in (a, b)]
            rows.append({'conus_yx': e['conus_yx'],
                'anchor_hours_fast': [v[:, 0].tolist() for v in anchors[0]],
                'anchor_hours_cdo': [v[:, 0].tolist() for v in anchors[1]],
                'equivalence_max_K': float(abs(ca[1:3]-cb[1:3]).max()),
                'change_from_old_max_K': float(abs(ca[1:3]-old[1:3]).max()),
                'extrema_MAE_K': float((abs(ca.min(axis=1)-lo)+abs(ca.max(axis=1)-hi)).mean()/2),
                'max_hourly_jump_K': float(abs(np.diff(ca.reshape(-1))).max())})
        report['variants'].append({'tolerance_K': tolerance, 'smooth_conflicts': smooth, 'examples': len(rows),
            'maximum_equivalence_K': max(r['equivalence_max_K'] for r in rows),
            'examples_above_001K': sum(r['equivalence_max_K'] > .001 for r in rows), 'rows': rows})
    atomic_json(output, report)
    print(output)


if __name__ == '__main__':
    main()
