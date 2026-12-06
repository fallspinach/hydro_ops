"""Replay no-change and stale-receipt updates without modifying live archives."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from netCDF4 import Dataset

from hydro_ops.basin_updates import stage_reusable_months
from hydro_ops.web.globus_transfer import atomic_json, digest


def main():
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    published = root/'timeseries/outputs/cnrfc/nrt/forecast_basins'
    publication = json.loads((published/'manifest.json').read_text())
    previous = root/publication['source_campaign']
    old_plan = json.loads((previous/'plan.json').read_text())
    output = root/'timeseries/work'/('cnrfc-nrt-update-test-'+os.environ['SLURM_JOB_ID'])
    output.mkdir(parents=True, exist_ok=False)
    report = {'status': 'running', 'production_modified': False, 'cases': {},
              'revision_test': 'Synthetic stale input receipt only; actual source data are unchanged'}
    atomic_json(output/'report.json', report)
    fixture = output/'stale-receipt-fixture'
    fixture.mkdir()
    fixture_plan = json.loads(json.dumps(old_plan))
    for entry in fixture_plan['entries']:
        old_work = Path(entry['work'])
        entry['work'] = str(fixture/str(entry['year']))
        target = Path(entry['work'])/'months'
        target.mkdir(parents=True)
        for source in (old_work/'months').glob('*'):
            if source.suffix in ('.json', '.npz'):
                shutil.copy2(source, target/source.name)
    stale = Path(fixture_plan['entries'][0]['work'])/'months/2026-05.json'
    record = json.loads(stale.read_text())
    record['inputs'][0]['mtime_ns'] -= 1
    atomic_json(stale, record)
    atomic_json(fixture/'plan.json', fixture_plan)
    shutil.copy2(previous/'assembly-audit.json', fixture/'assembly-audit.json')
    for name, reuse_source in [('no-change', previous), ('revised-day', fixture)]:
        started = time.monotonic()
        campaign = output/name
        campaign.mkdir()
        plan = json.loads(json.dumps(old_plan))
        for entry in plan['entries']:
            entry['work'] = str(campaign/str(entry['year']))
        atomic_json(campaign/'plan.json', plan)
        reuse = stage_reusable_months(reuse_source, plan)
        atomic_json(campaign/'reuse-plan.json', reuse)
        expected = {} if name == 'no-change' else {'2026-05': 'revised_source'}
        if reuse['recompute'] != expected:
            raise ValueError(f'Unexpected revisions (possibly active source updates): {reuse}')
        for entry in plan['entries']:
            command = [sys.executable, 'bin/cnrfc_basin_grid_year.py', '--stream', 'nrt',
                       '--year', str(entry['year']), '--start-date', entry['start_date'],
                       '--end-date', entry['end_date'], '--basins', plan['source_basins'],
                       '--weights-from', plan['weights'], '--work', entry['work'], '--workers', '8']
            with (campaign/'extraction.log').open('w') as log:
                subprocess.run(command, cwd=root, stdout=log, stderr=subprocess.STDOUT, check=True)
        with (campaign/'assembly.log').open('w') as log:
            subprocess.run([sys.executable, 'bin/assemble_cnrfc_basin_grid_history.py',
                            str(campaign/'plan.json')], cwd=root, stdout=log, stderr=subprocess.STDOUT, check=True)
        for resolution in ('daily', 'monthly'):
            filename = f'basin_statistics.{resolution}.nc'
            with Dataset(published/filename) as old, Dataset(campaign/'time-series'/filename) as new:
                for variable in old.variables:
                    np.testing.assert_array_equal(old[variable][:], new[variable][:])
        report['cases'][name] = {'status': 'passed', 'seconds': time.monotonic()-started,
                                 'reuse': reuse, 'all_output_values_equal_to_publication': True}
        atomic_json(output/'report.json', report)
    if any(digest(root/f['path']) != f['sha256'] for f in publication['files']):
        raise ValueError('Production publication changed during test')
    report['status'] = 'tests_passed'
    atomic_json(output/'report.json', report)
    print(output, flush=True)


if __name__ == '__main__':
    main()
