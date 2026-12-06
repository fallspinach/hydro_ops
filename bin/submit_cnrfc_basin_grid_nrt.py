"""Inventory the common NRT daily record and submit extraction plus audit only."""
import argparse
import json
import os
import shlex
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

from hydro_ops.basin_updates import stage_reusable_months
from hydro_ops.web.globus_transfer import atomic_json, digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--submit', action='store_true')
    parser.add_argument('--reuse-from', type=Path, help='Previously audited NRT campaign; revised months are recomputed')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    forcing = {p.name[:8] for p in (root/'forcing/outputs/cnrfc/nrt/daily').glob('*/*/*.LDASIN_DOMAIN1.daily')}
    model = {p.name[:8] for p in (root/'nwm/outputs/cnrfc/nrt/daily').glob('*/*/*.LDASOUT_DOMAIN1.daily')}
    dates = sorted(forcing & model)
    if not dates:
        raise ValueError('No common NRT dates')
    start, end = [datetime.strptime(x, '%Y%m%d').replace(tzinfo=UTC).date() for x in (dates[0], dates[-1])]
    expected = [(start+timedelta(days=i)).strftime('%Y%m%d') for i in range((end-start).days+1)]
    if dates != expected or start.year != end.year:
        raise ValueError('Initial NRT pilot requires a contiguous single-year interval')
    # Reuse the exact source geometry and validated weights from the accepted campaign.
    published = json.loads((root/'timeseries/outputs/cnrfc/retro/forecast_basins/manifest.json').read_text())
    original_plan = json.loads((root/published['source_campaign']/'plan.json').read_text())
    source = Path(original_plan['source_basins'])
    weights = root/'timeseries/static/cnrfc/forecast_basins/weights'
    campaign = root/'timeseries/work'/('cnrfc-nrt-'+datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ'))
    work = campaign/'year'
    entry = {'year': start.year, 'start_date': str(start), 'end_date': str(end), 'work': str(work)}
    plan = {'stream': 'nrt', 'entries': [entry], 'weights': str(weights),
            'source_basins': str(source), 'source_sha256': digest(source),
            'shared_start': str(start), 'shared_end': str(end), 'shared_days': len(dates),
            'automatic_publication': False}
    print(plan)
    if not args.submit:
        return
    campaign.mkdir(parents=True, exist_ok=False)
    atomic_json(campaign/'plan.json', plan)
    if args.reuse_from:
        atomic_json(campaign/'reuse-plan.json', stage_reusable_months(args.reuse_from.resolve(), plan))
    env = dict(os.environ)
    env.pop('SBATCH_RESERVATION', None)
    def submit(command):
        return subprocess.check_output(['sbatch', '--parsable', *command], cwd=root, env=env, text=True).strip().split(';')[0]
    extraction = submit(['--job-name=cnrfc-374-basins-nrt-grid-initial-extraction',
                         'slurm/cnrfc_basin_grid_year.sh', '--basins', str(source),
                         '--year', str(start.year), '--stream', 'nrt', '--work', str(work),
                         '--weights-from', str(weights), '--start-date', str(start), '--end-date', str(end)])
    command = ('source bin/project_environment.sh\n"$HYDRO_OPS_PYTHON" '
               'bin/assemble_cnrfc_basin_grid_history.py '+shlex.quote(str(campaign/'plan.json')))
    audit = submit(['--dependency=afterok:'+extraction, '--partition=shared-128', '--nodes=1',
                    '--ntasks=1', '--cpus-per-task=4', '--time=00:30:00',
                    '--job-name=cnrfc-374-basins-nrt-grid-audit',
                    '--output='+str(campaign/'audit-%j.out'), '--wrap', command])
    atomic_json(campaign/'jobs.json', {'extraction': extraction, 'audit': audit})
    print(campaign, extraction, audit)


if __name__ == '__main__':
    main()
