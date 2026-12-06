"""Resume a stopped basin audit with parallel workers and shared bounded API slots."""
import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import geopandas as gpd
import numpy as np

from hydro_ops.web.globus_transfer import atomic_json, digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--basins', type=Path, required=True)
    parser.add_argument('--resume-from', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=64)
    parser.add_argument('--api-slots', type=int, default=8)
    args = parser.parse_args()
    if args.workers < 1 or args.api_slots < 1:
        parser.error('Worker and API slot counts must be positive')
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    out = root/'nwm/work/basin-runoff-audit'/os.environ['SLURM_JOB_ID']
    out.mkdir(parents=True, exist_ok=False)
    old = json.loads((args.resume_from/'report.json').read_text())
    if digest(args.basins) != old['source_sha256'] or digest(Path(old['routing_source'])) != old['routing_sha256']:
        raise ValueError('Source basins or routing network changed since previous audit')
    ids = sorted(gpd.read_file(args.basins).Basin.tolist())
    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate basin IDs')
    report = {k: old[k] for k in ['source', 'source_sha256', 'routing_source', 'routing_sha256', 'policy']}
    report.update(status='running', production_modified=False, expected_basins=len(ids),
                  resumed_from=str(args.resume_from), workers=args.workers, api_slots=args.api_slots,
                  basins={}, errors={}, weight_files={})
    for basin, result in old['basins'].items():
        path = args.resume_from/f'{basin}-weights.gpkg'
        if basin in ids and path.is_file() and basin not in old['errors']:
            report['basins'][basin] = result
            report['weight_files'][basin] = str(path.resolve())
    report['reused_basins'] = len(report['basins'])
    pending = [b for b in ids if b not in report['basins']]
    atomic_json(out/'report.json', report)
    scratch = Path('/scratch')/os.environ['SLURM_JOB_USER']/('job_'+os.environ['SLURM_JOB_ID'])
    lockdir = scratch/'basin-audit-api-slots'
    lockdir.mkdir(parents=True, exist_ok=True)

    def run(basin):
        destination = out/'workers'/basin
        log = out/(basin+'.log')
        command = [sys.executable, str(root/'bin/audit_cnrfc_basin_runoff_weights.py'),
                   '--basins', str(args.basins.resolve()), '--ids', basin, '--output', str(destination),
                   '--api-lock-dir', str(lockdir), '--api-slots', str(args.api_slots)]
        with log.open('x') as stream:
            result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT, check=False)
        path = destination/'report.json'
        if result.returncode or not path.exists():
            return basin, None, {'exit_code': result.returncode, 'log': str(log)}
        child = json.loads(path.read_text())
        if child['status'] != 'audit_complete_requires_review' or basin not in child['basins']:
            return basin, None, {'status': child['status'], 'log': str(log)}
        return basin, child['basins'][basin], None

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(run, basin): basin for basin in pending}
        for future in as_completed(futures):
            basin, result, error = future.result()
            if error:
                report['errors'][basin] = error
            else:
                report['basins'][basin] = result
                report['weight_files'][basin] = str(out/'workers'/basin/f'{basin}-weights.gpkg')
            atomic_json(out/'report.json', report)
            atomic_json(out/'progress.json', {'completed': len(report['basins']), 'errors': len(report['errors']),
                                             'total': len(ids), 'reused': report['reused_basins']})
            print(basin, 'complete' if not error else error, flush=True)
    basin_ids, reach_ids, fractions = [], [], []
    for basin, path in sorted(report['weight_files'].items()):
        frame = gpd.read_file(path)
        matched = frame[frame.matched_model_reach == 1]
        basin_ids.extend([basin]*len(matched))
        reach_ids.extend(matched.featureid.tolist())
        fractions.extend(matched.basin_fraction.tolist())
    np.savez_compressed(out/'basin_reach_weights_sparse.npz', basin_id=np.asarray(basin_ids),
                        feature_id=np.asarray(reach_ids, dtype=np.int64), fraction=np.asarray(fractions))
    report.update(status='audit_complete_requires_review' if len(report['basins']) == len(ids) else 'audit_incomplete_retry_needed',
                  passed_basins=[k for k, v in report['basins'].items() if v['status'] == 'passes_spatial_screen'],
                  review_basins=[k for k, v in report['basins'].items() if v['status'] == 'needs_review'])
    atomic_json(out/'report.json', report)
    if report['errors']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
