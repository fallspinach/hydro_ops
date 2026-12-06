"""Explicit area coverage and complete-period reductions for basin time series."""
import csv
import re
from datetime import UTC, date, datetime, timedelta
from numbers import Real
from pathlib import Path

import numpy as np


def model_directory(root, stream, explicit=None):
    """Default basin reads to the accepted Retro campaign or live NRT archive."""
    if stream not in ('retro', 'nrt'):
        raise ValueError('Unsupported model stream')
    base = Path(root)/f'nwm/outputs/cnrfc/{stream}'
    selected = Path(explicit) if explicit is not None else (
        base/'aligned_fourfield_retro_v1' if stream == 'retro' else base)
    if stream == 'retro' and selected.resolve() == base.resolve():
        raise ValueError('Old unqualified Retro output root is retired; select the accepted campaign')
    return selected


def selected_month_days(year, month, start_date, end_date):
    """Day numbers in an inclusive requested interval; never extend partial months."""
    import calendar
    start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    if start > end or start.year != year or end.year != year:
        raise ValueError('Date bounds must be ordered within the requested year')
    return [d for d in range(1, calendar.monthrange(year, month)[1]+1)
            if start <= date(year, month, d) <= end]


def period_bounds(label, resolution):
    """UTC calendar interval; independent of interval-end source record labels."""
    start = datetime.strptime(label, '%Y-%m-%d' if resolution == 'daily' else '%Y-%m').replace(tzinfo=UTC)
    end = start + timedelta(days=1)
    if resolution == 'monthly':
        end = start.replace(year=start.year + (start.month == 12), month=start.month % 12 + 1)
    return start, end


def write_basin_netcdfs(directory, daily, monthly):
    """Consolidate all basins per resolution in compressed float32, with UTC bounds.

    Float64 calculations are rounded only at serialization; time remains float64.
    Missing basin/time combinations remain missing, never zero-filled.
    """
    from netCDF4 import Dataset, date2num

    fields = {
        'precipitation_mm': ('mm', 'time: sum area: mean', 'full basin polygon'),
        'temperature_K': ('K', 'time: mean area: mean', 'full basin polygon'),
        'soil_water_mm': ('mm', 'time: mean area: mean', 'active model land within basin'),
        'swe_mm': ('mm', 'time: mean area: mean', 'active model land within basin'),
    }
    paths = []
    for resolution, rows, key in [('daily', daily, 'date'), ('monthly', monthly, 'month')]:
        if not rows:
            continue
        labels = sorted({r[key] for r in rows})
        basins = sorted({r['basin'] for r in rows})
        if len({(r[key], r['basin']) for r in rows}) != len(rows):
            raise ValueError('Duplicate basin/time records')
        intervals = [period_bounds(label, resolution) for label in labels]
        for row in rows:
            start, end = period_bounds(row[key], resolution)
            if 'seconds' in row and row['seconds'] != (end-start).total_seconds():
                raise ValueError('Duration disagrees with calendar time bounds')
        path = Path(directory)/f'basin_statistics.{resolution}.nc'
        path.parent.mkdir(parents=True, exist_ok=True)
        with Dataset(path, 'w', clobber=False) as ds:
            ds.Conventions = 'CF-1.8'
            ds.time_zone = 'UTC'
            ds.description = 'Basin statistics; absent records and failed coverage checks remain missing.'
            ds.createDimension('time', len(labels))
            ds.createDimension('basin', len(basins))
            ds.createDimension('nv', 2)
            basin = ds.createVariable('basin_id', str, ('basin',))
            basin[:] = np.asarray(basins, dtype=object)
            time = ds.createVariable('time', 'f8', ('time',))
            time.units = 'seconds since 1970-01-01 00:00:00'
            time.calendar = 'proleptic_gregorian'
            time.standard_name = 'time'
            time.bounds = 'time_bounds'
            bounds = ds.createVariable('time_bounds', 'f8', ('time', 'nv'))
            numeric = np.asarray([date2num(pair, time.units, time.calendar) for pair in intervals])
            bounds[:] = numeric
            time[:] = numeric.mean(axis=1)
            ti = {label: i for i, label in enumerate(labels)}
            bi = {basin: i for i, basin in enumerate(basins)}
            for name, (units, methods, support) in fields.items():
                var = ds.createVariable(name, 'f4', ('time', 'basin'), zlib=True, complevel=2,
                                        shuffle=True, fill_value=np.float32(np.nan))
                var.units, var.cell_methods, var.spatial_support = units, methods, support
                var.coordinates = 'basin_id'
                if name == 'precipitation_mm':
                    var.description = 'Accumulated depth over time_bounds, not a rate'
                data = np.full((len(labels), len(basins)), np.nan)
                for row in rows:
                    data[ti[row[key]], bi[row['basin']]] = row.get(name, np.nan)
                var[:] = data
        paths.append(path)
    return paths


def sparse_area_means(values, weights, minimum_coverage=.99):
    """Read a grid once and reduce all basins using a basin-by-cell sparse matrix."""
    values = np.ma.asarray(values, dtype=np.float64).filled(np.nan).ravel()
    if weights.shape[1] != values.size or np.any(~np.isfinite(weights.data)) or np.any(weights.data < 0):
        raise ValueError('Invalid sparse weights or grid shape')
    valid = np.isfinite(values)
    total = np.asarray(weights.sum(axis=1)).ravel()
    covered = np.asarray(weights @ valid.astype(float)).ravel()
    sums = np.asarray(weights @ np.where(valid, values, 0)).ravel()
    coverage = np.divide(covered, total, out=np.zeros_like(total), where=total > 0)
    means = np.divide(sums, covered, out=np.full_like(sums, np.nan), where=covered > 0)
    means[coverage < minimum_coverage] = np.nan
    return means, coverage


def write_basin_csvs(directory, daily, monthly):
    """One chronological CSV per basin/resolution; round only at serialization."""
    directory = Path(directory)
    groups = {}
    for resolution, rows, time_key in [('daily', daily, 'date'), ('monthly', monthly, 'month')]:
        for row in rows:
            basin = row['basin']
            if not isinstance(basin, str) or not re.fullmatch(r'[A-Za-z0-9_-]+', basin):
                raise ValueError('Unsafe basin ID')
            # Coverage remains an internal acceptance diagnostic, not a series column.
            start, end = period_bounds(row[time_key], resolution)
            cleaned = {k: v for k, v in row.items() if not k.endswith('_coverage') and k != 'seconds'}
            cleaned.update(time_start=start.isoformat().replace('+00:00', 'Z'),
                           time_end=end.isoformat().replace('+00:00', 'Z'))
            groups.setdefault((basin, resolution, time_key), []).append(cleaned)
    paths = []
    for (basin, resolution, time_key), rows in groups.items():
        if len({r[time_key] for r in rows}) != len(rows):
            raise ValueError('Duplicate basin/time records')
        path = directory/resolution/(basin+'.csv')
        if path.exists():
            raise FileExistsError(path)
        paths.append(path)
    def formatted(value):
        if isinstance(value, Real):
            if not np.isfinite(value):
                return ''
            text = f'{value:.4f}'
            return '0.0000' if text == '-0.0000' else text
        return value
    for (basin, resolution, time_key), rows in sorted(groups.items()):
        path = directory/resolution/(basin+'.csv')
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('x', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows({k: formatted(v) for k, v in row.items()}
                             for row in sorted(rows, key=lambda r: r[time_key]))
    return sorted(paths)


def area_mean(values, areas, minimum_coverage=0.99):
    values = np.ma.asarray(values, dtype=float).filled(np.nan)
    areas = np.asarray(areas, dtype=float)
    if values.shape != areas.shape or np.any(~np.isfinite(areas)) or np.any(areas < 0):
        raise ValueError('Invalid area weights or shape')
    total = areas.sum()
    valid = np.isfinite(values) & (areas > 0)
    covered = areas[valid].sum()
    fraction = covered/total if total else 0.
    mean = float(np.sum(values[valid]*areas[valid])/covered) if covered and fraction >= minimum_coverage else np.nan
    return mean, float(fraction)


def period_mean(values, seconds):
    values, seconds = np.asarray(values, dtype=float), np.asarray(seconds, dtype=float)
    if values.shape != seconds.shape or np.any(~np.isfinite(seconds)) or np.any(seconds <= 0):
        raise ValueError('Invalid period durations')
    if not values.size or np.any(~np.isfinite(values)):
        return np.nan
    return float(np.sum(values*seconds)/seconds.sum())
