"""Archived no-change, revision, extension replays; no live data modifications."""
import json
import os
import time
from pathlib import Path

import numpy as np
from netCDF4 import Dataset

from hydro_ops.basin_hourly_archive import stage_update
from hydro_ops.basin_hourly_forcing import FIELDS
from hydro_ops.web.globus_transfer import atomic_json, digest


def main():
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    live = (root/'timeseries/outputs/cnrfc/nrt/forecast_basins').resolve()
    original = json.loads((live/'hourly-forcing-manifest.json').read_text())
    end = json.loads((live/'manifest.json').read_text())['daily_end']
    out = root/'timeseries/work'/('hourly-forcing-update-test-'+os.environ['SLURM_JOB_ID'])
    out.mkdir(parents=True, exist_ok=False)
    report = {'status': 'running', 'production_modified': False, 'cases': {}}
    for case in ('no-change', 'revision', 'extension'):
        started = time.monotonic()
        fixture = out/(case+'-input')
        fixture.mkdir()
        metadata = json.loads(json.dumps(original))
        item = metadata['files'][0]
        source, destination = live/item['filename'], fixture/item['filename']
        if case == 'extension':
            with Dataset(source) as old, Dataset(destination, 'w') as new:
                count = len(old['time'])-24
                new.setncatts({k: old.getncattr(k) for k in old.ncattrs()})
                for key, dim in old.dimensions.items():
                    new.createDimension(key, count if key == 'time' else len(dim))
                for key, var in old.variables.items():
                    opts = {'fill_value': var.getncattr('_FillValue')} if '_FillValue' in var.ncattrs() else {}
                    v = new.createVariable(key, str if key == 'basin_id' else var.dtype, var.dimensions, **opts)
                    v.setncatts({k: var.getncattr(k) for k in var.ncattrs() if k != '_FillValue'})
                    v[:] = var[:count] if 'time' in var.dimensions else var[:]
            stat = destination.stat()
            item.update(sha256=digest(destination), records=count, size=stat.st_size, mtime_ns=stat.st_mtime_ns)
        else:
            os.link(source, destination)
        if case == 'revision':
            changed = [i for i in metadata['input_receipts'] if Path(i['path']).name.startswith('20260515.')]
            assert changed
            for item in changed:
                item['mtime_ns'] -= 1
        atomic_json(fixture/'hourly-forcing-manifest.json', metadata)
        candidate = stage_update(root, fixture, out/case, end, live/'basin_statistics.daily.nc')
        result = json.loads((out/case/'report.json').read_text())
        expected = [] if case == 'no-change' else ['2026-05'] if case == 'revision' else [end[:7]]
        assert result['months_recomputed'] == expected
        if case == 'no-change':
            assert candidate is None
        else:
            with Dataset(candidate/'basin_forcing.hourly.nc') as new, Dataset(source) as old:
                for key in [*FIELDS, 'time', 'time_bounds']:
                    np.testing.assert_array_equal(new[key][:], old[key][:])
        report['cases'][case] = {'status': 'passed', 'seconds': time.monotonic()-started,
                                 'months_recomputed': expected}
        atomic_json(out/'report.json', report)
    assert digest(live/'basin_forcing.hourly.nc') == original['files'][0]['sha256']
    report['status'] = 'tests_passed'
    atomic_json(out/'report.json', report)
    print(out)


if __name__ == '__main__':
    main()
