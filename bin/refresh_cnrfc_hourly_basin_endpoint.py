"""Revalidate a changed closing-hour file; reuse data only for exact float32 equality."""
import argparse
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from netCDF4 import Dataset, date2num, num2date
from scipy.sparse import load_npz

from hydro_ops.basin_hourly_forcing import FIELDS, extract, hourly_depth, identity
from hydro_ops.basin_statistics import sparse_area_means
from hydro_ops.web.globus_transfer import atomic_json, digest


def refresh(root, source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    prior = json.loads((source/'report.json').read_text())
    if prior['status'] != 'audit_passed':
        raise ValueError('Accepted prior extraction required')
    for item in prior['files']:
        if digest(source/item['path']) != item['sha256']:
            raise ValueError('Prior output checksum changed')
    end = datetime.fromisoformat(prior['end']).replace(tzinfo=UTC)+timedelta(days=1)
    boundary = root/f'forcing/outputs/cnrfc/{prior["stream"]}/hourly'/end.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
    changed = [item for item in prior['inputs'] if identity(Path(item['path'])) != item]
    cache = root/'timeseries/static/cnrfc/forecast_basins/weights'
    evidence = {'prior_report': str(source/'report.json'), 'prior_report_sha256': digest(source/'report.json'),
                'changed_inputs': [item['path'] for item in changed], 'endpoint': end.isoformat()}
    reusable = (len(changed) == 1 and Path(changed[0]['path']) == boundary
                and identity(Path(prior['daily_reference']['path'])) == prior['daily_reference']
                and digest(cache/'manifest.json') == prior['weights_sha256'])
    before = identity(boundary)
    if reusable:
        meta = json.loads((cache/'manifest.json').read_text())
        for name, checksum in meta['cache_hashes'].items():
            if digest(cache/name) != checksum:
                raise ValueError('Weights/grid changed')
        weights = load_npz(cache/'forcing.npz')
        with Dataset(boundary) as ds, Dataset(source/'basin_forcing.hourly.nc') as old, np.load(cache/'grid.npz') as grid:
            np.testing.assert_array_equal(ds['lat'][:], grid['lat'])
            np.testing.assert_array_equal(ds['lon'][:], grid['lon'])
            if list(old['basin_id'][:]) != meta['basins']:
                raise ValueError('Basin ordering mismatch')
            t = ds['time']
            dates = num2date(t[:], t.units, getattr(t, 'calendar', 'standard'))
            matches = [i for i, v in enumerate(dates) if (v.year, v.month, v.day, v.hour, v.minute, v.second)
                       == (end.year, end.month, end.day, 0, 0, 0)]
            if len(matches) != 1:
                raise ValueError('Missing/duplicate closing endpoint')
            old_time = old['time']
            expected = date2num([end-timedelta(hours=1), end], old_time.units, old_time.calendar)
            np.testing.assert_array_equal(old['time_bounds'][-1], expected)
            comparisons = {}
            for field, target in [('RAINRATE', FIELDS[0]), ('T2D', FIELDS[1])]:
                if ds[field].units not in (('kg/m^2/s', 'kg m-2 s-1') if field == 'RAINRATE' else ('K',)):
                    raise ValueError('Units changed')
                means, coverage = sparse_area_means(ds[field][matches[0]], weights)
                if not np.isfinite(means).all() or np.any(means < 0) or (field == 'T2D' and np.any(means <= 0)):
                    raise ValueError('Invalid endpoint means')
                values = hourly_depth(means) if field == 'RAINRATE' else means
                reference = np.ma.asarray(old[target][-1], dtype=np.float32).filled(np.nan)
                equal = np.array_equal(values.astype(np.float32), reference)
                reusable = reusable and equal
                comparisons[target] = {'float32_identical': bool(equal),
                                       'maximum_difference_from_stored_value': float(np.max(abs(values-reference))),
                                       'minimum_coverage': float(coverage.min())}
            evidence['comparison'] = comparisons
        if identity(boundary) != before:
            raise ValueError('Boundary changed during revalidation')
    if reusable:
        # Preserve the old report and immutable data; publish only a new candidate receipt.
        output.mkdir(parents=True, exist_ok=False)
        for item in prior['files']:
            os.link(source/item['path'], output/item['path'])
        updated = dict(prior, inputs=[before if Path(item['path']) == boundary else item for item in prior['inputs']])
        for item in updated['inputs']+[updated['daily_reference']]:
            if identity(Path(item['path'])) != item:
                raise ValueError('Source changed before candidate acceptance')
        evidence['action'] = 'exact_float32_endpoint_revalidated_data_reused'
        updated['endpoint_revalidation'] = evidence
        atomic_json(output/'report.json', updated)
    else:
        evidence['action'] = 'full_nrt_extraction_required'
        extract(root, prior['stream'], prior['start'], prior['end'], output)
    atomic_json(output/'endpoint-revalidation.json', evidence)
    print(json.dumps(evidence))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    refresh(Path(os.environ['HYDRO_OPS_PROJECT_ROOT']), args.source, args.output)
