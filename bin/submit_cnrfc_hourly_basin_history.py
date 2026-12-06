"""Submit read-only annual hourly forcing extractions after passed pilot audits."""
import argparse
import json
import os
import subprocess
from datetime import UTC, date, datetime
from pathlib import Path

from hydro_ops.web.globus_transfer import atomic_json, digest

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--submit', action='store_true')
    parser.add_argument('--pilot', type=Path, required=True)
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    reports = list(args.pilot.glob('*/report.json'))
    if len(reports) != 3:
        raise ValueError('Three accepted pilot reports required')
    for path in reports:
        report = json.loads(path.read_text())
        if report['status'] != 'audit_passed' or report['basins'] != 374:
            raise ValueError('Pilot not accepted')
        for file in report['files']:
            if digest(path.parent/file['path']) != file['sha256']:
                raise ValueError('Pilot checksum mismatch')
    work = root/'timeseries/work'/('hourly-forcing-history-'+datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ'))
    work.mkdir(parents=True, exist_ok=False)
    entries = []
    for stream in ('retro', 'nrt'):
        source = (root/f'timeseries/outputs/cnrfc/{stream}/forecast_basins').resolve()
        manifest = json.loads((source/'manifest.json').read_text())
        if manifest['status'] != 'accepted':
            raise ValueError('Accepted archive required')
        start, end = [date.fromisoformat(manifest[k]) for k in ('daily_start', 'daily_end')]
        for year in range(start.year, end.year+1):
            entries.append({'stream': stream, 'year': year,
                            'start': max(start, date(year, 1, 1)).isoformat(),
                            'end': min(end, date(year, 12, 31)).isoformat(),
                            'output': str(work/stream/str(year))})
    plan = work/'plan.json'
    atomic_json(plan, {'entries': entries, 'pilot_reports': [str(p.resolve()) for p in reports],
                       'publication': 'staged_only_requires_consolidation_and_companion_integration',
                       'maximum_concurrent_tasks': 8, 'cpus_per_task': 8})
    print(plan, flush=True)
    if args.submit:
        env = dict(os.environ)
        env.pop('SBATCH_RESERVATION', None)
        job = subprocess.check_output(['sbatch', '--parsable', f'--array=0-{len(entries)-1}%8',
                                       'slurm/cnrfc_hourly_basin_history.sh', str(plan)], env=env, text=True).strip().split(';')[0]
        atomic_json(work/'jobs.json', {'extraction_array': job})
        audit = subprocess.check_output(['sbatch', '--parsable', '--dependency=afterok:'+job,
                                         '--kill-on-invalid-dep=yes', 'slurm/assemble_cnrfc_hourly_basin_history.sh',
                                         str(plan)], env=env, text=True).strip().split(';')[0]
        atomic_json(work/'jobs.json', {'extraction_array': job, 'assembly': audit})
        print(job)
