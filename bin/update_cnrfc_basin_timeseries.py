"""Revision-aware gridded NRT basin update after accepted CNRFC daily model output."""
import argparse
import fcntl
import json
import os
import subprocess
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from promote_basin_grid_history import promote

from hydro_ops.basin_updates import stage_reusable_months
from hydro_ops.web.globus_transfer import atomic_json, digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--publish', action='store_true')
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    state = root/'timeseries/status/cnrfc/nrt/forecast_basins'
    state.mkdir(parents=True, exist_ok=True)
    with (state/'cycle.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        output = root/'timeseries/work'/('cnrfc-daily-'+os.environ['SLURM_JOB_ID'])
        output.mkdir(parents=True, exist_ok=False)
        report = {'status': 'running', 'job_id': os.environ['SLURM_JOB_ID'], 'campaign': str(output)}
        try:
            manifest_path = root/'timeseries/outputs/cnrfc/nrt/forecast_basins/manifest.json'
            expected = digest(manifest_path)
            published = json.loads(manifest_path.read_text())
            previous = root/published['source_campaign']
            old_plan = json.loads((previous/'plan.json').read_text())
            forcing = {p.name[:8] for p in (root/'forcing/outputs/cnrfc/nrt/daily').glob('*/*/*.LDASIN_DOMAIN1.daily')}
            model = {p.name[:8] for p in (root/'nwm/outputs/cnrfc/nrt/daily').glob('*/*/*.LDASOUT_DOMAIN1.daily')}
            start = date.fromisoformat(published['daily_start'])
            available = sorted(x for x in forcing & model if x >= start.strftime('%Y%m%d'))
            end = datetime.strptime(available[-1], '%Y%m%d').replace(tzinfo=UTC).date()
            if end < date.fromisoformat(published['daily_end']):
                raise ValueError('Available common coverage regressed')
            if available != [(start+timedelta(days=i)).strftime('%Y%m%d') for i in range((end-start).days+1)]:
                raise ValueError('Gap in common forcing/model coverage')
            entries = [{'year': year, 'start_date': str(max(start, date(year, 1, 1))),
                        'end_date': str(min(end, date(year, 12, 31))), 'work': str(output/str(year))}
                       for year in range(start.year, end.year+1)]
            plan = {**old_plan, 'entries': entries, 'shared_end': str(end), 'shared_days': len(available),
                    'model_root': str(root/'nwm/outputs/cnrfc/nrt')}
            atomic_json(output/'plan.json', plan)
            reuse = stage_reusable_months(previous, plan)
            atomic_json(output/'reuse-plan.json', reuse)
            report['reuse'] = reuse
            if not reuse['recompute'] and str(end) == published['daily_end']:
                for item in published['files']:
                    if digest(root/item['path']) != item['sha256']:
                        raise ValueError('Published file checksum mismatch')
                report['status'] = 'unchanged'
            else:
                for entry in entries:
                    subprocess.run([sys.executable, 'bin/cnrfc_basin_grid_year.py', '--stream', 'nrt',
                                    '--year', str(entry['year']), '--start-date', entry['start_date'],
                                    '--end-date', entry['end_date'], '--work', entry['work'],
                                    '--basins', plan['source_basins'], '--weights-from', plan['weights'],
                                    '--workers', '8'], cwd=root, check=True)
                subprocess.run([sys.executable, 'bin/assemble_cnrfc_basin_grid_history.py',
                                str(output/'plan.json')], cwd=root, check=True)
                if args.publish:
                    promote(root, output, execute=True, expected_manifest_sha256=expected)
                report['status'] = 'published' if args.publish else 'audit_passed_not_published'
            report.update(daily_start=str(start), daily_end=str(end))
        except BaseException as exc:
            report.update(status='failed', error=str(exc))
            raise
        finally:
            atomic_json(output/'cycle.json', report)
            atomic_json(state/'latest.json', report)
        print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
