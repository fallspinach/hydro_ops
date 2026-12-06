"""Read each routing day once; extract all basin local inflows with explicit coverage scaling."""
import calendar
import json
import os
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from netCDF4 import Dataset, num2date
from pilot_cnrfc_basin_runoff import write_series
from scipy.sparse import coo_matrix

from hydro_ops.basin_runoff import coverage_adjustment
from hydro_ops.basin_statistics import model_directory
from hydro_ops.web.globus_transfer import atomic_json, digest


def identity(path):
    stat = path.stat()
    return {'path': str(path), 'size': stat.st_size, 'mtime_ns': stat.st_mtime_ns}


def main():
    plan_path = Path(sys.argv[1])
    plan = json.loads(plan_path.read_text())
    entry = plan['entries'][int(os.environ['SLURM_ARRAY_TASK_ID'])]
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    entry = {**entry, 'model_root': str(model_directory(root, entry['stream'], entry.get('model_root')).resolve())}
    out = Path(entry['work'])
    out.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    report = {'status': 'running', 'entry': entry, 'errors': [], 'files': [], 'inputs': [], 'production_modified': False}
    atomic_json(out/'report.json', report)
    try:
        weight_path = root/plan['weights']
        if digest(weight_path) != plan['weights_sha256']:
            raise ValueError('Spatialweights changed')
        names = plan['basin_ids']
        coverage = np.array([plan['coverage'][b] for b in names])
        factor = coverage_adjustment(coverage)
        with np.load(weight_path) as data:
            basin_index = {b:i for i,b in enumerate(names)}
            rows = np.array([basin_index[str(b)] for b in data['basin_id']])
            reach = data['feature_id'].copy()
            fraction = data['fraction'].copy()
        start = datetime.fromisoformat(entry['start_date']).replace(tzinfo=UTC)
        end = datetime.fromisoformat(entry['end_date']).replace(tzinfo=UTC)+timedelta(days=1)
        hours = int((end-start).total_seconds()/3600)
        surface = np.full((hours, len(names)), np.nan)
        bucket = np.full_like(surface, np.nan)
        seen = np.zeros(hours, dtype=bool)
        reference_ids, matrix, support = None, None, None
        for day_index in range((end-start).days+1):
            day = start+timedelta(days=day_index)
            path = Path(entry['model_root'])/'hourly'/day.strftime('%Y/%m/%Y%m%d.CHRTOUT_DOMAIN1')
            before = identity(path)
            with Dataset(path) as ds:
                dates = num2date(ds['time'][:], ds['time'].units)
                stamps = [datetime(t.year,t.month,t.day,t.hour,t.minute,t.second,tzinfo=UTC) for t in dates]
                ti = [i for i,t in enumerate(stamps) if start < t <= end]
                ids = np.asarray(ds['feature_id'][:], dtype=np.int64)
                if reference_ids is None:
                    reference_ids = ids
                    lookup = {int(v):i for i,v in enumerate(ids)}
                    cols = np.array([lookup[int(v)] for v in reach])
                    matrix = coo_matrix((fraction,(rows,cols)), shape=(len(names),len(ids))).tocsr()
                    support = matrix.copy()
                    support.data[:] = 1
                else:
                    np.testing.assert_array_equal(ids, reference_ids)
                indices = np.array([int((stamps[i]-start).total_seconds()/3600)-1 for i in ti], dtype=np.int64)
                if any((stamps[i]-start).total_seconds()%3600 for i in ti) or np.any(seen[indices]):
                    raise ValueError('Nonhourly or duplicate timestamps')
                for var, target in [('qSfcLatRunoff',surface), ('qBucket',bucket)]:
                    if ds[var].units != 'm3 s-1':
                        raise ValueError('Unexpected runoff units')
                    field = np.ma.asarray(ds[var][ti,:], dtype=float).filled(np.nan)
                    valid = np.isfinite(field)
                    if np.any(support @ (~valid).astype(float).T > 0):
                        raise ValueError(f'Missing contributing reach values: {path} {var}')
                    target[indices] = (matrix @ np.where(valid,field,0).T).T
                seen[indices] = True
            if before != identity(path):
                raise ValueError('Routing input changed during read')
            report['inputs'].append(before)
            atomic_json(out/'progress.json', {'days_read':day_index+1,'total_files':(end-start).days+1})
        if not seen.all():
            raise ValueError('Missing hourly records')
        total = surface+bucket
        fields = {'surface_local_inflow_unscaled':surface, 'groundwater_local_inflow_unscaled':bucket,
                  'total_local_inflow_unscaled':total, 'total_local_inflow':total*factor[None,:]}
        for resolution in ('hourly','daily','monthly'):
            if resolution == 'hourly':
                starts = [start+timedelta(hours=i) for i in range(hours)]
                ends = [t+timedelta(hours=1) for t in starts]
                reduced = fields
            elif resolution == 'daily':
                starts = [start+timedelta(days=i) for i in range(hours//24)]
                ends = [t+timedelta(days=1) for t in starts]
                reduced = {k:v.reshape(-1,24,len(names)).mean(axis=1) for k,v in fields.items()}
            else:
                starts, ends = [], []
                for month in range(1,13):
                    a = datetime(start.year,month,1,tzinfo=UTC)
                    b = a+timedelta(days=calendar.monthrange(start.year,month)[1])
                    if start <= a and b <= end:
                        starts.append(a); ends.append(b)
                reduced = {k:np.array([v[int((a-start).total_seconds()/3600):int((b-start).total_seconds()/3600)].mean(axis=0)
                                      for a,b in zip(starts,ends,strict=True)]) for k,v in fields.items()}
            if not starts:
                continue
            path = out/f'basin_local_inflow.{resolution}.nc'
            write_series(path,names,starts,ends,reduced,resolution)
            with Dataset(path,'a') as ds:
                ds.coverage_policy = 'All basins: total_local_inflow = total_local_inflow_unscaled / mapped_area_fraction'
                ds.coverage_assumption = 'Unmapped area has the same runoff per unit area as mapped area; may be inaccurate for lakes/endorheic areas.'
                ds.spatial_method = plan['method']
                ds.createVariable('mapped_area_fraction','f8',('basin',))[:] = np.minimum(coverage,1)
                ds.createVariable('coverage_adjustment_factor','f8',('basin',))[:] = factor
                ds['mapped_area_fraction'].units = '1'
                ds['coverage_adjustment_factor'].units = '1'
                ds['total_local_inflow'].ancillary_variables = 'mapped_area_fraction coverage_adjustment_factor'
            with Dataset(path) as ds:
                for name,values in reduced.items():
                    np.testing.assert_array_equal(ds[name][:], values.astype('f4'))
                    if not np.isfinite(values).all():
                        raise ValueError('Invalid reduced values')
            report['files'].append({'path':str(path),'sha256':digest(path),'records':len(starts)})
        if any(identity(Path(item['path'])) != item for item in report['inputs']):
            raise ValueError('Inputs changed before final acceptance')
        report.update(status='extraction_audit_passed', hours=hours, basins=len(names), seconds=time.monotonic()-started,
                      weights_sha256=plan['weights_sha256'], coverage_scaling='all_basins_user_approved')
    except BaseException as exc:
        report.update(status='failed',error=str(exc))
        raise
    finally:
        atomic_json(out/'report.json',report)
    print(out, flush=True)


if __name__ == '__main__':
    main()
