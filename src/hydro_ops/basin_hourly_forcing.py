"""Hourly forcing basin means, using the accepted sparse spatial weights."""
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from netCDF4 import Dataset, date2num, num2date
from scipy.sparse import load_npz

from hydro_ops.basin_statistics import sparse_area_means
from hydro_ops.web.globus_transfer import atomic_json, digest

FIELDS = ['precipitation_mm', 'temperature_K']
DAILY_TOLERANCES = {'precipitation_mm': .01, 'temperature_K': .002}


def validate_daily_differences(differences):
    for field, tolerance in DAILY_TOLERANCES.items():
        if not np.isfinite(differences[field]) or differences[field] > tolerance:
            raise ValueError(f'Hourly/daily {field} mismatch exceeds {tolerance}; review required')


def identity(path):
    stat = path.stat()
    return {'path': str(path), 'size': stat.st_size, 'mtime_ns': stat.st_mtime_ns}


def hourly_depth(rate):
    """kg m-2 s-1 -> mm accumulated in exactly one hour."""
    return rate * 3600


def endpoint_index(stamp, start, end):
    if not start < stamp <= end:
        return None
    seconds = (stamp-start).total_seconds()
    if seconds % 3600:
        raise ValueError('Nonhourly forcing timestamp')
    return int(seconds/3600)-1


def extract(root, stream, start_date, end_date, output, daily_reference=None):
    """Complete UTC days; next-day 00 UTC closes the final day. Never publish here."""
    root, output = Path(root).resolve(), Path(output).resolve()
    if stream not in ('retro', 'nrt'):
        raise ValueError('Unsupported stream')
    start = datetime.fromisoformat(start_date).replace(tzinfo=UTC)
    end = datetime.fromisoformat(end_date).replace(tzinfo=UTC) + timedelta(days=1)
    if start >= end:
        raise ValueError('Invalid date range')
    output.mkdir(parents=True, exist_ok=False)
    weights_path = root/'timeseries/static/cnrfc/forecast_basins/weights'
    meta = json.loads((weights_path/'manifest.json').read_text())
    for name, checksum in meta['cache_hashes'].items():
        if digest(weights_path/name) != checksum:
            raise ValueError('Weight/grid checksum mismatch')
    names = meta['basins']
    if any(not meta['diagnostics'][b]['passes_grid_screen'] for b in names):
        raise ValueError('Unaccepted spatial support')
    weights = load_npz(weights_path/'forcing.npz')
    with np.load(weights_path/'grid.npz') as grid:
        lat, lon = grid['lat'], grid['lon']
    hours = int((end-start).total_seconds()/3600)
    data = {name: np.full((hours, len(names)), np.nan) for name in FIELDS}
    seen = np.zeros(hours, dtype=bool)
    receipts = []
    minimum_coverage = 1.
    report = {'status': 'running', 'stream': stream, 'start': start_date, 'end': end_date,
              'weights_sha256': digest(weights_path/'manifest.json'), 'production_modified': False}
    try:
        # Include final endpoint file; published forcing is grouped 00--23 UTC.
        for day_index in range((end-start).days+1):
            day = start + timedelta(days=day_index)
            path = root/f'forcing/outputs/cnrfc/{stream}/hourly'/day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1')
            before = identity(path)
            with Dataset(path) as ds:
                np.testing.assert_array_equal(ds['lat'][:], lat)
                np.testing.assert_array_equal(ds['lon'][:], lon)
                if ds['RAINRATE'].units not in ('kg/m^2/s', 'kg m-2 s-1') or ds['T2D'].units != 'K':
                    raise ValueError('Unexpected forcing units')
                t = ds['time']
                dates = num2date(t[:], t.units, getattr(t, 'calendar', 'standard'))
                for i, dt in enumerate(dates):
                    stamp = datetime(dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second, tzinfo=UTC)
                    index = endpoint_index(stamp, start, end)
                    if index is None:
                        continue
                    if seen[index]:
                        raise ValueError('Duplicate hourly record')
                    for source, target in [('RAINRATE', FIELDS[0]), ('T2D', FIELDS[1])]:
                        values = np.ma.asarray(ds[source][i], dtype=float).filled(np.nan)
                        means, coverage = sparse_area_means(values, weights)
                        minimum_coverage = min(minimum_coverage, float(coverage.min()))
                        if not np.isfinite(means).all() or np.any(means < 0) or (source == 'T2D' and np.any(means <= 0)):
                            raise ValueError('Missing/invalid hourly basin means')
                        data[target][index] = hourly_depth(means) if source == 'RAINRATE' else means
                    seen[index] = True
            if before != identity(path):
                raise ValueError('Forcing input changed during extraction')
            receipts.append(before)
            atomic_json(output/'progress.json', {'files_done': day_index+1, 'files_total': (end-start).days+1})
        if not seen.all():
            raise ValueError('Missing endpoint hours')
        # Compare hourly reductions to the accepted daily basin archive, pinned once.
        published = (root/f'timeseries/outputs/cnrfc/{stream}/forecast_basins').resolve()
        daily_path = Path(daily_reference) if daily_reference else published/'basin_statistics.daily.nc'
        daily_receipt = identity(daily_path)
        differences = {}
        with Dataset(daily_path) as ds:
            if list(ds['basin_id'][:]) != names:
                raise ValueError('Daily basin order mismatch')
            t = ds['time']
            bounds = np.asarray(ds['time_bounds'][:])
            for field in FIELDS:
                reduced = data[field].reshape(-1, 24, len(names))
                reduced = reduced.sum(axis=1) if field == FIELDS[0] else reduced.mean(axis=1)
                errors = []
                for i in range((end-start).days):
                    pair = date2num([start+timedelta(days=i), start+timedelta(days=i+1)], t.units, getattr(t, 'calendar', 'standard'))
                    matches = np.where(np.all(bounds == pair, axis=1))[0]
                    if len(matches) != 1:
                        raise ValueError('Missing/duplicate accepted daily interval')
                    reference = np.ma.asarray(ds[field][matches[0]], dtype=float).filled(np.nan)
                    if not np.isfinite(reference).all():
                        raise ValueError('Invalid daily reference')
                    errors.append(float(np.max(abs(reference-reduced[i]))))
                differences[field] = max(errors)
        if daily_receipt != identity(daily_path):
            raise ValueError('Daily reference changed')
        report['daily_reduction_max_abs_difference'] = differences
        report['daily_reduction_tolerances'] = DAILY_TOLERANCES
        validate_daily_differences(differences)
        for entry in receipts:
            if identity(Path(entry['path'])) != entry:
                raise ValueError('Forcing revised during extraction')
        path = output/'basin_forcing.hourly.nc'
        with Dataset(path, 'w', clobber=False) as ds:
            ds.Conventions = 'CF-1.8'
            ds.description = 'Hourly basin forcing: precipitation interval depth and air temperature; not model-ready gridded forcing'
            ds.createDimension('time', hours)
            ds.createDimension('basin', len(names))
            ds.createDimension('nv', 2)
            ds.createVariable('basin_id', str, ('basin',))[:] = np.asarray(names, dtype=object)
            t = ds.createVariable('time', 'f8', ('time',))
            t.units, t.calendar, t.bounds = 'seconds since 1970-01-01', 'proleptic_gregorian', 'time_bounds'
            first = date2num(start, t.units, t.calendar)
            bounds = first + np.arange(hours+1)*3600
            ds.createVariable('time_bounds', 'f8', ('time', 'nv'))[:] = np.column_stack([bounds[:-1], bounds[1:]])
            t[:] = (bounds[:-1]+bounds[1:])/2
            for field in FIELDS:
                v = ds.createVariable(field, 'f4', ('time', 'basin'), zlib=True, complevel=2,
                                      shuffle=True, chunksizes=(min(744, hours), len(names)), fill_value=np.float32(np.nan))
                v.units = 'mm' if field == FIELDS[0] else 'K'
                v.cell_methods = 'time: sum area: mean' if field == FIELDS[0] else 'time: mean area: mean'
                v.spatial_support = 'finite full-grid basin intersection area; minimum 99% coverage'
                v[:] = data[field]
        report.update(status='audit_passed', records=hours, basins=len(names), minimum_area_coverage=minimum_coverage,
                      inputs=receipts, daily_reference=daily_receipt,
                      files=[{'path': path.name, 'sha256': digest(path), 'bytes': path.stat().st_size}])
    except BaseException as exc:
        report.update(status='failed', error=str(exc))
        raise
    finally:
        atomic_json(output/'report.json', report)
    return report
