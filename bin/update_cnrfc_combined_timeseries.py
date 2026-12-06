"""Stage gridded and local-inflow revisions, then publish one atomic collection."""
import argparse
import fcntl
import json
import os
import subprocess
import sys
from pathlib import Path

from promote_basin_grid_history import promote
from stage_cnrfc_routing_update import stage

from hydro_ops.basin_hourly_archive import stage_update
from hydro_ops.web.globus_transfer import atomic_json, digest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--publish',action='store_true')
    parser.add_argument('--test-report',type=Path,required=True)
    args=parser.parse_args()
    if json.loads(args.test_report.read_text())['status']!='tests_passed':
        raise ValueError('Combined update tests have not passed')
    root=Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    state=root/'timeseries/status/cnrfc/nrt/forecast_basins'
    with (state/'combined-cycle.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        output=root/'timeseries/work'/('cnrfc-combined-'+os.environ['SLURM_JOB_ID'])
        output.mkdir(parents=True,exist_ok=False)
        report={'status':'running','job_id':os.environ['SLURM_JOB_ID'],'campaign':str(output)}
        try:
            destination=root/'timeseries/outputs/cnrfc/nrt/forecast_basins'
            pinned=destination.resolve()
            expected=digest(pinned/'manifest.json')
            published=json.loads((pinned/'manifest.json').read_text())
            # The existing runner is intentionally invoked WITHOUT --publish.
            subprocess.run([sys.executable,'bin/update_cnrfc_basin_timeseries.py'],cwd=root,check=True)
            grid_work=root/'timeseries/work'/('cnrfc-daily-'+os.environ['SLURM_JOB_ID'])
            grid=json.loads((grid_work/'cycle.json').read_text())
            if grid['status'] not in ('unchanged','audit_passed_not_published'):
                raise ValueError('Grid update not accepted')
            candidate=stage(root,pinned,output/'routing',grid['daily_end'])
            report.update(gridded=grid['status'],routing=json.loads((output/'routing/report.json').read_text()))
            hourly_candidate = None
            config = json.loads((root/'config/basin_timeseries_daily.json').read_text())
            hourly_enabled = config.get('hourly_forcing', {}).get('enabled', False)
            if hourly_enabled:
                gate = root/config['hourly_forcing']['test_report']
                if json.loads(gate.read_text()).get('status') != 'tests_passed':
                    raise ValueError('Hourly forcing incremental tests have not passed')
                preservation = root/config['hourly_forcing']['preservation_report']
                if json.loads(preservation.read_text()).get('status') != 'passed':
                    raise ValueError('Hourly forcing companion preservation test has not passed')
                daily = (pinned if grid['status']=='unchanged' else grid_work/'time-series')/'basin_statistics.daily.nc'
                revised = grid.get('reuse', {}).get('recompute', {})
                hourly_candidate = stage_update(root, pinned, output/'hourly-forcing', grid['daily_end'], daily, revised)
                report['hourly_forcing'] = json.loads((output/'hourly-forcing/report.json').read_text())
            if digest(destination/'manifest.json')!=expected:
                raise ValueError('Publication changed during combined update')
            if grid['status']=='unchanged' and candidate is None and hourly_candidate is None:
                report['status']='unchanged'
            elif args.publish:
                campaign=grid_work if grid['status']!='unchanged' else root/published['source_campaign']
                promote(root,campaign,execute=True,expected_manifest_sha256=expected,routing_candidate=candidate,
                        hourly_candidate=hourly_candidate)
                report['status']='published'
            else:
                report['status']='audit_passed_not_published'
            if report['status'] in ('published', 'unchanged'):
                report['published_directory'] = str(destination.resolve().relative_to(root))
                report['published_manifests'] = {name: digest(destination/name) for name in (
                    'manifest.json', 'routing-manifest.json', 'hourly-forcing-manifest.json')}
                report['daily_end'] = grid['daily_end']
        except BaseException as exc:
            report.update(status='failed',error=str(exc))
            raise
        finally:
            atomic_json(output/'cycle.json',report)
            atomic_json(state/'combined-latest.json',report)
        print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
