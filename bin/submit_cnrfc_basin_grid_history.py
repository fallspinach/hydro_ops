"""Inventory shared daily coverage and submit bounded, read-only year batches.

Boundary years run first; interior years and consolidation require success.
The independently validated 2024 extraction is reused without recomputation.
"""
import argparse
import json
import os
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

from hydro_ops.web.globus_transfer import atomic_json, digest


def daily_dates(root):
    return {datetime.strptime(p.name[:8], '%Y%m%d').date()  # noqa: DTZ007 -- date only
            for year in root.iterdir() if year.is_dir()
            for month in year.iterdir() if month.is_dir()
            for p in month.iterdir() if p.name.endswith('.daily')}


def main():
    raise SystemExit("Retired historical entry point; use cnrfc_basin_grid_year.py with explicit accepted model root; old validated-year reuse is retired. Shared helpers remain importable.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--submit', action='store_true')
    parser.add_argument('--basins', type=Path, required=True)
    parser.add_argument('--validated-year', type=Path, required=True)
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    forcing = daily_dates(root/'forcing/outputs/cnrfc/retro/daily')
    model = daily_dates(root/'nwm/outputs/cnrfc/retro/daily')
    shared = forcing & model
    if not shared:
        raise ValueError('No shared data')
    start, end = min(shared), max(shared)
    dates = [start+timedelta(days=i) for i in range((end-start).days+1)]
    missing = [d.isoformat() for d in dates if d not in shared]
    if missing:
        raise ValueError(f'Internal shared coverage gaps require review: {missing}')
    prior = json.loads((args.validated_year/'report.json').read_text())
    if prior['status'] != 'validation_complete_requires_review' or prior['errors'] or prior['spatial_review_basins']:
        raise ValueError('Cannot reuse unsuccessful validation')
    for item in prior['files']:
        if digest(Path(item['path'])) != item['sha256']:
            raise ValueError('Validated output checksum mismatch')
    weights = args.validated_year/'weights'
    if json.loads((weights/'manifest.json').read_text())['source_sha256'] != digest(args.basins):
        raise ValueError('Basin geometry differs from validated weights')
    campaign = root/'nwm/work/basin-grid-history'/datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')
    campaign.mkdir(parents=True, exist_ok=False)
    entries, pending = [], []
    for year in range(start.year, end.year+1):
        first = max(start, start.replace(year=year, month=1, day=1))
        last = min(end, end.replace(year=year, month=12, day=31))
        reuse = year == prior['year'] and first.isoformat() == f'{year}-01-01' and last.isoformat() == f'{year}-12-31'
        entry = {'year': year, 'start_date': first.isoformat(), 'end_date': last.isoformat(),
                 'work': str(args.validated_year.resolve() if reuse else campaign/'years'/str(year)), 'reused': reuse}
        entries.append(entry)
        if not reuse:
            pending.append(entry)
    plan = {'source_basins': str(args.basins.resolve()), 'source_sha256': digest(args.basins),
            'weights': str(weights.resolve()), 'entries': entries, 'tasks': pending,
            'shared_start': start.isoformat(), 'shared_end': end.isoformat(), 'shared_days': len(shared),
            'forcing_only_dates': sorted(d.isoformat() for d in forcing-model),
            'model_only_dates': sorted(d.isoformat() for d in model-forcing),
            'concurrency': 4, 'cpus_per_year': 32, 'month_workers_per_year': 8,
            'monthly_policy': 'Complete calendar months only; no partial-month extrapolation',
            'production_modified': False}
    path = campaign/'plan.json'
    atomic_json(path, plan)
    print(path, flush=True)
    if not args.submit:
        return
    env = dict(os.environ)
    env.pop('SBATCH_RESERVATION', None)
    def submit(options, script):
        text = subprocess.check_output(['sbatch', '--parsable', *options, script, str(path)], env=env, text=True).strip()
        return text.split(';')[0]
    edges = sorted({0, len(pending)-1})
    boundary = submit(['--array='+','.join(map(str, edges))], 'slurm/cnrfc_basin_grid_history.sh')
    jobs = {'boundary_years': boundary}
    atomic_json(campaign/'jobs.json', jobs)
    interior = [i for i in range(len(pending)) if i not in edges]
    if interior:
        middle = submit(['--array='+','.join(map(str, interior))+'%4', '--dependency=afterok:'+boundary],
                        'slurm/cnrfc_basin_grid_history.sh')
        jobs['interior_years'] = middle
        atomic_json(campaign/'jobs.json', jobs)
    dependencies = ':'.join(jobs.values())
    jobs['consolidation'] = submit(['--dependency=afterok:'+dependencies], 'slurm/assemble_cnrfc_basin_grid_history.sh')
    atomic_json(campaign/'jobs.json', jobs)
    print(json.dumps(jobs), flush=True)


if __name__ == '__main__':
    main()
