"""Audit year batches and consolidate bounded basin series, without rereading grids."""
import calendar
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from netCDF4 import Dataset, date2num

from hydro_ops.basin_statistics import selected_month_days
from hydro_ops.web.globus_transfer import atomic_json, digest

FIELDS = ['precipitation_mm', 'temperature_K', 'soil_water_mm', 'swe_mm']


def expected_intervals(entry, resolution):
    intervals = []
    for month in range(1, 13):
        days = selected_month_days(entry['year'], month, entry['start_date'], entry['end_date'])
        if not days:
            continue
        if resolution == 'daily':
            for day in days:
                start = datetime(entry['year'], month, day, tzinfo=UTC)
                intervals.append((start, start+timedelta(days=1)))
        elif len(days) == calendar.monthrange(entry['year'], month)[1]:
            start = datetime(entry['year'], month, 1, tzinfo=UTC)
            intervals.append((start, start+timedelta(days=len(days))))
    return intervals


def main():
    path = Path(sys.argv[1])
    plan = json.loads(path.read_text())
    campaign = path.parent
    audit = {'status': 'auditing', 'production_modified': False, 'years': [], 'errors': []}
    reports = []
    for entry in plan['entries']:
        work = Path(entry['work'])
        report = json.loads((work/'report.json').read_text())
        if report['status'] != 'validation_complete_requires_review' or report['errors'] or report['spatial_review_basins']:
            audit['errors'].append({'year': entry['year'], 'reason': 'incomplete or spatial coverage review'})
        for record in report['months'].values():
            if record['missing_daily_values']:
                audit['errors'].append({'month': record['month'], 'reason': 'missing daily values'})
            for key, tolerance in [('monthly_precipitation_max_difference_mm', .01),
                                    ('monthly_temperature_max_difference_K', .001)]:
                if record[key] is not None and record[key] > tolerance:
                    audit['errors'].append({'month': record['month'], 'reason': key, 'value': record[key]})
            for source in record['inputs']:
                stat = Path(source['path']).stat()
                if stat.st_size != source['size'] or stat.st_mtime_ns != source['mtime_ns']:
                    audit['errors'].append({'year': entry['year'], 'reason': 'changed input', 'path': source['path']})
        for item in report['files']:
            if digest(Path(item['path'])) != item['sha256']:
                audit['errors'].append({'year': entry['year'], 'reason': 'output checksum mismatch'})
        audit['years'].append(entry['year'])
        reports.append(report)
    if audit['errors']:
        audit['status'] = 'blocked_requires_review'
        atomic_json(campaign/'assembly-audit.json', audit)
        raise SystemExit(1)
    output = campaign/'time-series'
    output.mkdir(exist_ok=True)
    files = []
    for resolution in ['daily', 'monthly']:
        intervals = [pair for entry in plan['entries'] for pair in expected_intervals(entry, resolution)]
        if any(intervals[i][1] != intervals[i+1][0] for i in range(len(intervals)-1)):
            raise ValueError('Gap or overlap in planned output')
        destination = output/f'basin_statistics.{resolution}.nc'
        temporary = destination.with_suffix('.partial.nc')
        if destination.exists() or temporary.exists():
            raise FileExistsError(destination)
        first = Path(plan['entries'][0]['work'])/'time-series'/destination.name
        with Dataset(first) as template, Dataset(temporary, 'w', clobber=False) as ds:
            basins = list(template['basin_id'][:])
            ds.setncatts({k: template.getncattr(k) for k in template.ncattrs()})
            ds.history = 'Audited year batches consolidated; original gridded archives unchanged.'
            ds.createDimension('time', len(intervals)); ds.createDimension('basin', len(basins)); ds.createDimension('nv', 2)
            ds.createVariable('basin_id', str, ('basin',))[:] = np.asarray(basins, dtype=object)
            for name in ['time', 'time_bounds', *FIELDS]:
                old = template[name]
                options = {'fill_value': np.float32(np.nan), 'zlib': True, 'complevel': 2,
                           'shuffle': True, 'chunksizes': (min(64, len(intervals)), len(basins))} if name in FIELDS else {}
                var = ds.createVariable(name, old.dtype, old.dimensions, **options)
                var.setncatts({k: old.getncattr(k) for k in old.ncattrs() if k != '_FillValue'})
            offset = 0
            for entry in plan['entries']:
                source = Path(entry['work'])/'time-series'/destination.name
                expected = expected_intervals(entry, resolution)
                with Dataset(source) as current:
                    if list(current['basin_id'][:]) != basins:
                        raise ValueError('Basin IDs/order changed')
                    if current['time'].units != ds['time'].units or current['time'].calendar != ds['time'].calendar:
                        raise ValueError('Time encoding changed')
                    numeric = np.asarray([date2num(pair, ds['time'].units, ds['time'].calendar) for pair in expected])
                    np.testing.assert_array_equal(current['time_bounds'][:], numeric)
                    np.testing.assert_array_equal(current['time'][:], numeric.mean(axis=1))
                    for name in FIELDS:
                        for attr in ['units', 'cell_methods', 'spatial_support']:
                            if current[name].getncattr(attr) != ds[name].getncattr(attr):
                                raise ValueError('Variable metadata changed')
                        values = np.ma.asarray(current[name][:], dtype=float).filled(np.nan)
                        if not np.isfinite(values).all() or (name != 'temperature_K' and np.any(values < 0)):
                            raise ValueError('Missing/invalid output values')
                    for name in ['time', 'time_bounds', *FIELDS]:
                        ds[name][offset:offset+len(expected)] = current[name][:]
                    offset += len(expected)
            if offset != len(intervals):
                raise ValueError('Wrong record count')
        files.append({'temporary': str(temporary), 'path': str(destination), 'records': len(intervals),
                      'sha256': digest(temporary)})
    for item in files:
        Path(item.pop('temporary')).replace(item['path'])
    audit.update(status='consolidated_audit_passed', files=files, basins=len(basins),
                 daily_start=plan['shared_start'], daily_end=plan['shared_end'])
    atomic_json(campaign/'assembly-audit.json', audit)
    print(output, flush=True)


if __name__ == '__main__':
    main()
