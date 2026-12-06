"""Isolated real-data extension and atomic-publication failure/recovery tests."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

import numpy as np
from netCDF4 import Dataset
from promote_basin_grid_history import promote

from hydro_ops.basin_updates import stage_reusable_months
from hydro_ops.web.globus_transfer import atomic_json, digest


def main():
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    live = root/'timeseries/outputs/cnrfc/nrt/forecast_basins'
    live_hash = digest(live/'manifest.json')
    publication = json.loads((live/'manifest.json').read_text())
    previous = root/publication['source_campaign']
    original = json.loads((previous/'plan.json').read_text())
    sandbox = root/'timeseries/work'/('cnrfc-publication-update-test-'+os.environ['SLURM_JOB_ID'])
    sandbox.mkdir(parents=True, exist_ok=False)
    summary = {'status': 'running', 'live_publication_modified': False, 'cases': {}}
    atomic_json(sandbox/'report.json', summary)
    if original['shared_end'] != '2026-11-15':
        raise ValueError('This replay test expects the validated November 15 snapshot')

    def build(name, end, reuse_from):
        started = time.monotonic()
        campaign = sandbox/name
        campaign.mkdir()
        plan = json.loads(json.dumps(original))
        plan['shared_end'] = end
        plan['shared_days'] = original['shared_days'] - (end == '2026-11-14')
        for entry in plan['entries']:
            entry['end_date'] = end
            entry['work'] = str(campaign/'year')
        atomic_json(campaign/'plan.json', plan)
        reuse = stage_reusable_months(reuse_from, plan)
        atomic_json(campaign/'reuse-plan.json', reuse)
        if reuse['recompute'] != {'2026-11': 'changed_day_coverage'}:
            raise ValueError(f'Unexpected changed inputs: {reuse}')
        entry = plan['entries'][0]
        commands = [
            [sys.executable, 'bin/cnrfc_basin_grid_year.py', '--stream', 'nrt', '--year', '2026',
             '--start-date', entry['start_date'], '--end-date', end,
             '--basins', plan['source_basins'], '--weights-from', plan['weights'],
             '--work', entry['work'], '--workers', '8'],
            [sys.executable, 'bin/assemble_cnrfc_basin_grid_history.py', str(campaign/'plan.json')]]
        with (campaign/'execution.log').open('w') as log:
            for command in commands:
                subprocess.run(command, cwd=root, stdout=log, stderr=subprocess.STDOUT, check=True)
        summary['cases'][name] = {'status': 'passed', 'seconds': time.monotonic()-started, 'reuse': reuse}
        atomic_json(sandbox/'report.json', summary)
        return campaign

    shorter = build('through-nov14', '2026-11-14', previous)
    promote(sandbox, shorter, execute=True)
    destination = sandbox/'timeseries/outputs/cnrfc/nrt/forecast_basins'
    prior_hash = digest(destination/'manifest.json')
    prior = json.loads((destination/'manifest.json').read_text())
    extended = build('extend-nov15', '2026-11-15', shorter)

    def assert_unchanged():
        assert digest(destination/'manifest.json') == prior_hash
        for item in prior['files']:
            assert digest(sandbox/item['path']) == item['sha256']

    try:
        promote(sandbox, extended, execute=True, expected_manifest_sha256='stale-version')
    except ValueError as exc:
        assert 'changed since planning' in str(exc)
    else:
        raise AssertionError('Stale publisher was not rejected')
    assert_unchanged()
    summary['cases']['stale_writer_rejected'] = {'status': 'passed'}
    with patch.dict(promote.__globals__, {'switch_publication': lambda *a: (_ for _ in ()).throw(OSError('injected switch failure'))}):
        try:
            promote(sandbox, extended, execute=True, expected_manifest_sha256=prior_hash)
        except OSError as exc:
            assert 'injected switch failure' in str(exc)
        else:
            raise AssertionError('Failure injection did not run')
    assert_unchanged()
    summary['cases']['failure_preserves_previous'] = {'status': 'passed'}
    result = promote(sandbox, extended, execute=True, expected_manifest_sha256=prior_hash)
    retained = sandbox/result['retained_previous_directory']
    assert digest(retained/'manifest.json') == prior_hash
    for item in prior['files']:
        assert digest(retained/Path(item['path']).name) == item['sha256']
    for resolution in ('daily', 'monthly'):
        filename = f'basin_statistics.{resolution}.nc'
        with Dataset(destination/filename) as actual, Dataset(live/filename) as reference:
            for variable in reference.variables:
                np.testing.assert_array_equal(actual[variable][:], reference[variable][:])
    summary['cases']['atomic_replace_and_retry'] = {'status': 'passed', 'old_version_retained': True}
    assert digest(live/'manifest.json') == live_hash
    for item in publication['files']:
        assert digest(root/item['path']) == item['sha256']
    summary['status'] = 'tests_passed'
    atomic_json(sandbox/'report.json', summary)
    print(sandbox, flush=True)


if __name__ == '__main__':
    main()
