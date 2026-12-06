"""Read-only all-basin annual grid extraction with reusable sparse weights.

Month checkpoints are float64 NPZ files. Final daily/monthly NetCDF values are
float32. Resume with --work pointing to the same run: inputs and checkpoints are
verified before reuse. Source archives and existing pilot results are untouched.
"""
import argparse
import calendar
import json
import multiprocessing
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path

import geopandas as gpd
import numpy as np
import shapely
from netCDF4 import Dataset
from pilot_cnrfc_basin_statistics import bounds, values
from pyproj import CRS, Transformer
from scipy.sparse import csr_matrix, load_npz, save_npz

from hydro_ops.basin_statistics import (
    model_directory,
    selected_month_days,
    sparse_area_means,
    write_basin_netcdfs,
)
from hydro_ops.web.globus_transfer import atomic_json, digest

FIELDS = ['precipitation_mm', 'temperature_K', 'soil_water_mm', 'swe_mm']


def identity(path):
    stat = path.stat()
    return {'path': str(path), 'size': stat.st_size, 'mtime_ns': stat.st_mtime_ns}


def prepare(root, source, work, year, reference, weights_from=None, model_root=None):
    cache = weights_from or work/'weights'
    manifest = cache/'manifest.json'
    if weights_from and not manifest.is_file():
        raise ValueError('Requested reusable weights do not exist')
    if manifest.exists():
        meta = json.loads(manifest.read_text())
        if meta['source_sha256'] != digest(source):
            raise ValueError('Changed basin geometry')
        for item in meta['static_sources']:
            if identity(Path(item['path'])) != item:
                raise ValueError('Changed static model grid')
        for name, sha in meta['cache_hashes'].items():
            if digest(cache/name) != sha:
                raise ValueError('Corrupted weight cache')
        return meta
    cache.mkdir(parents=True, exist_ok=True)
    frame = gpd.read_file(source).sort_values('Basin').reset_index(drop=True)
    if frame.Basin.isna().any() or frame.Basin.duplicated().any():
        raise ValueError('Missing or duplicate basin IDs')
    repaired = frame.loc[~frame.is_valid, 'Basin'].tolist()
    frame.geometry = frame.geometry.make_valid()
    if (~frame.is_valid).any() or frame.is_empty.any():
        raise ValueError('Invalid basin polygons')
    frame.to_file(cache/'basins.gpkg', driver='GPKG')
    day = datetime(year, 1, 1)  # noqa: DTZ001 -- NetCDF helper compares naive UTC dates
    forcing = root/'forcing/outputs/cnrfc/retro/daily'/day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1.daily')
    land = model_directory(root, 'retro', model_root)/'daily'/day.strftime('%Y/%m/%Y%m%d.LDASOUT_DOMAIN1.daily')
    with Dataset(forcing) as ds:
        lon, lat = np.asarray(ds['lon'][:]), np.asarray(ds['lat'][:])
        clon, clat = np.asarray(ds['lon_bnds'][:]), np.asarray(ds['lat_bnds'][:])
        active = np.asarray(ds['subset_model_mask'][:]) == 1
    parameters = root/'nwm/static/domains/cnrfc/parameters'
    static = [parameters/'wrfinput_CONUS.nc', parameters/'GEOGRID_LDASOUT_Spatial_Metadata_CONUS.nc']
    with Dataset(static[0]) as ds:
        np.testing.assert_array_equal(ds['XLAT'][0], lat)
        np.testing.assert_array_equal(ds['XLONG'][0], lon)
    with Dataset(land) as ds:
        x, y = np.asarray(ds['x'][:]), np.asarray(ds['y'][:])
        crs = CRS.from_cf({k: ds['crs'].getncattr(k) for k in ds['crs'].ncattrs()})
        xx, yy = Transformer.from_crs(crs, 4326, always_xy=True).transform(*np.meshgrid(x, y))
        error = float(max(np.max(abs(xx-lon)), np.max(abs(yy-lat))))
    with Dataset(static[1]) as ds:
        np.testing.assert_allclose(x, ds['x'][:], rtol=0, atol=.01)
        np.testing.assert_allclose(y, ds['y'][::-1], rtol=0, atol=.01)
    np.savez_compressed(cache/'grid.npz', lon=lon, lat=lat, active=active, x=x, y=y,
                        lon_bnds=clon, lat_bnds=clat)
    transform = Transformer.from_crs(4326, 5070, always_xy=True)
    west, east, south, north = clon.min(-1), clon.max(-1), clat.min(-1), clat.max(-1)
    rr, cc, aa, ll, diagnostics = [], [], [], [], {}
    projected, geographic = frame.to_crs(5070), frame.to_crs(4326)
    for i, row in enumerate(projected.itertuples()):
        w, s, e, n = geographic.geometry.iloc[i].bounds
        iy, ix = np.where((east >= w) & (west <= e) & (north >= s) & (south <= n))
        geom = row.geometry
        if len(iy):
            cx, cy = transform.transform(clon[iy, ix], clat[iy, ix])
            cells = shapely.polygons(np.stack([cx, cy], axis=-1))
            area = shapely.area(shapely.intersection(cells, geom))
            keep = area > 0
            iy, ix, area = iy[keep], ix[keep], area[keep]
        else:
            area = np.array([], dtype=float)
        land_area = area*active[iy, ix]
        rr.extend([i]*len(area)); cc.extend((iy*lon.shape[1]+ix).tolist())
        aa.extend(area.tolist()); ll.extend(land_area.tolist())
        diagnostics[row.Basin] = {'basin_area_m2': geom.area, 'grid_area_fraction': float(area.sum()/geom.area),
            'active_land_area_fraction': float(land_area.sum()/geom.area),
            'passes_grid_screen': bool(area.sum()/geom.area >= .999 and land_area.sum() > 0)}
        atomic_json(work/'progress.json', {'stage': 'weights', 'basins_done': i+1, 'basins_total': len(frame)})
    shape = (len(frame), lon.size)
    full, land_weights = csr_matrix((aa, (rr, cc)), shape=shape), csr_matrix((ll, (rr, cc)), shape=shape)
    full.eliminate_zeros(); land_weights.eliminate_zeros()
    save_npz(cache/'forcing.npz', full); save_npz(cache/'land.npz', land_weights)
    comparisons = {}
    if reference:
        old = json.loads((reference/'report.json').read_text())
        if old['source_sha256'] != digest(source):
            raise ValueError('Reference pilot uses different basin geometry')
        for basin in old['basins']:
            i = frame.Basin.tolist().index(basin)
            with np.load(reference/f'{basin}-weights.npz') as saved:
                ys, xs = int(saved['y_start']), int(saved['x_start'])
                differences = []
                for matrix, key in [(full, 'area_m2'), (land_weights, 'model_area_m2')]:
                    expected = np.zeros(lon.shape)
                    ny, nx = saved[key].shape
                    expected[ys:ys+ny, xs:xs+nx] = saved[key]
                    actual = matrix.getrow(i).toarray().reshape(lon.shape)
                    np.testing.assert_allclose(actual, expected, atol=.01, rtol=1e-9)
                    differences.append(float(np.max(abs(actual-expected))))
                comparisons[basin] = differences
    meta = {'source_sha256': digest(source), 'basins': frame.Basin.tolist(), 'diagnostics': diagnostics,
            'repaired_geometries': repaired, 'grid_shape': list(lon.shape), 'static_sources': [identity(p) for p in static],
            'coordinate_metadata_discrepancy_degrees': error,
            'geolocation_policy': 'Verified wrfinput/forcing coordinates; do not use shifted LDASOUT projected geolocation.',
            'reference_pilot_weight_max_errors_m2': comparisons,
            'cache_hashes': {name: digest(cache/name) for name in ['grid.npz', 'forcing.npz', 'land.npz']}}
    atomic_json(manifest, meta)
    return meta


def process_month(root_string, work_string, year, month, cache_string=None, start_date=None, end_date=None, stream='retro', model_root=None):
    root, work = Path(root_string), Path(work_string)
    cache = Path(cache_string) if cache_string else work/'weights'
    start_date, end_date = start_date or f'{year}-01-01', end_date or f'{year}-12-31'
    day_numbers = selected_month_days(year, month, start_date, end_date)
    meta = json.loads((cache/'manifest.json').read_text())
    stamp = f'{year:04d}-{month:02d}'
    checkpoint = work/'months'/f'{stamp}.npz'
    receipt = checkpoint.with_suffix('.json')
    weight_hash = digest(cache/'manifest.json')
    if receipt.exists():
        record = json.loads(receipt.read_text())
        if (record.get('day_numbers') != day_numbers or record['weight_hash'] != weight_hash
                or digest(checkpoint) != record['checkpoint_sha256']):
            raise ValueError('Changed/corrupt month checkpoint')
        if any(identity(Path(item['path'])) != item for item in record['inputs']):
            raise ValueError('Changed source since checkpoint; use a fresh work directory')
        return record
    started = time.monotonic()
    weights = [load_npz(cache/'forcing.npz'), load_npz(cache/'land.npz')]
    grid = np.load(cache/'grid.npz')
    start = datetime(year, month, 1)  # noqa: DTZ001 -- input NetCDF helper uses naive UTC
    days = calendar.monthrange(year, month)[1]
    nb = len(meta['basins'])
    daily, coverage = np.full((len(day_numbers), nb, 4), np.nan), np.zeros((len(day_numbers), nb, 4))
    inputs = []
    good = np.array([meta['diagnostics'][b]['passes_grid_screen'] for b in meta['basins']])

    def check_grid(ds, model=False):
        for name in (['x', 'y'] if model else ['lon', 'lat', 'lon_bnds', 'lat_bnds']):
            np.testing.assert_array_equal(ds[name][:], grid[name])
        if not model:
            np.testing.assert_array_equal(ds['subset_model_mask'][:] == 1, grid['active'])

    for d, day_number in enumerate(day_numbers):
        day = start+timedelta(days=day_number-1)
        fp = root/f'forcing/outputs/cnrfc/{stream}/daily'/day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1.daily')
        mp = model_directory(root, stream, model_root)/'daily'/day.strftime('%Y/%m/%Y%m%d.LDASOUT_DOMAIN1.daily')
        inputs.extend([identity(fp), identity(mp)])
        with Dataset(fp) as f, Dataset(mp) as m:
            bounds(f, day, day+timedelta(days=1)); bounds(m, day, day+timedelta(days=1))
            check_grid(f); check_grid(m, True)
            for v, (ds, name, matrix, factor) in enumerate([
                (f, 'RAINRATE', weights[0], 86400), (f, 'T2D', weights[0], 1),
                (m, 'SOIL_M', weights[1], 1), (m, 'SNEQV', weights[1], 1)]):
                field = values(ds, name, (slice(None), slice(None)))
                result, cov = sparse_area_means(field, matrix)
                result[~good] = np.nan
                daily[d, :, v], coverage[d, :, v] = result*factor, cov
        atomic_json(work/'months'/f'{stamp}.progress.json', {'days_done': d+1, 'days_total': len(day_numbers)})
    monthly = daily.mean(axis=0)
    monthly[:, 0] = daily[:, :, 0].sum(axis=0)
    native = np.full((nb, 2), np.nan)
    path = root/f'forcing/outputs/cnrfc/{stream}/monthly'/start.strftime('%Y/%Y%m.LDASIN_DOMAIN1.monthly')
    complete_month = len(day_numbers) == days
    if complete_month:
        inputs.append(identity(path))
        with Dataset(path) as f:
            seconds = bounds(f, start, start+timedelta(days=days))
            check_grid(f)
            for v, (name, factor) in enumerate([('RAINRATE', seconds), ('T2D', 1)]):
                native[:, v], _ = sparse_area_means(values(f, name, (slice(None), slice(None))), weights[0])
                native[:, v] *= factor
                native[~good, v] = np.nan
    else:
        monthly[:] = np.nan
    diffs = native-monthly[:, :2]
    # Preserve the pilot's native monthly forcing; report any daily/native inconsistency.
    monthly[:, :2] = native
    if any(identity(Path(item['path'])) != item for item in inputs):
        raise ValueError('Inputs changed during extraction')
    temporary = checkpoint.with_suffix('.partial.npz')
    np.savez_compressed(temporary, daily=daily, monthly=monthly, coverage=coverage, monthly_daily_differences=diffs)
    temporary.replace(checkpoint)
    def finite_max(array):
        finite = array[np.isfinite(array)]
        return float(np.max(abs(finite))) if finite.size else None
    record = {'month': stamp, 'days': len(day_numbers), 'day_numbers': day_numbers,
              'complete_calendar_month': complete_month, 'seconds': time.monotonic()-started, 'inputs': inputs,
              'weight_hash': weight_hash, 'checkpoint_sha256': digest(checkpoint),
              'missing_daily_values': int(np.count_nonzero(~np.isfinite(daily))),
              'monthly_precipitation_max_difference_mm': finite_max(diffs[:, 0]),
              'monthly_temperature_max_difference_K': finite_max(diffs[:, 1])}
    atomic_json(receipt, record)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--basins', type=Path, required=True)
    parser.add_argument('--year', type=int, required=True)
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--work', type=Path)
    parser.add_argument('--reference-pilot', type=Path)
    parser.add_argument('--weights-from', type=Path)
    parser.add_argument('--start-date')
    parser.add_argument('--end-date')
    parser.add_argument('--model-root', type=Path, help='Explicit accepted model campaign root')
    parser.add_argument('--stream', choices=['retro', 'nrt'], default='retro')
    args = parser.parse_args()
    if args.workers < 1:
        parser.error('workers must be positive')
    if args.stream == 'nrt' and not args.weights_from:
        parser.error('NRT extraction requires validated reusable weights')
    start_date = args.start_date or f'{args.year}-01-01'
    end_date = args.end_date or f'{args.year}-12-31'
    selections = {m: selected_month_days(args.year, m, start_date, end_date) for m in range(1, 13)}
    months = [m for m, days in selections.items() if days]
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    work = args.work or root/'nwm/work/basin-grid-year'/os.environ['SLURM_JOB_ID']
    work.mkdir(parents=True, exist_ok=True)
    (work/'months').mkdir(exist_ok=True)
    configuration = {'year': args.year, 'source_sha256': digest(args.basins),
                     'start_date': start_date, 'end_date': end_date}
    args.model_root = model_directory(root, args.stream, args.model_root).resolve()
    configuration['model_root'] = str(args.model_root)
    if args.stream != 'retro':
        configuration['stream'] = args.stream
    if (work/'configuration.json').exists() and json.loads((work/'configuration.json').read_text()) != configuration:
        raise ValueError('Resume configuration mismatch')
    atomic_json(work/'configuration.json', configuration)
    meta = prepare(root, args.basins, work, args.year, args.reference_pilot, args.weights_from, args.model_root)
    cache = args.weights_from or work/'weights'
    report = {'status': 'running', 'production_modified': False, 'year': args.year, 'basins': len(meta['basins']),
              'stream': args.stream,
              'workers': args.workers, 'months': {}, 'errors': {}, 'start_date': start_date, 'end_date': end_date,
              'weights_directory': str(cache),
              'spatial_review_basins': [b for b, v in meta['diagnostics'].items() if not v['passes_grid_screen']]}
    with ProcessPoolExecutor(max_workers=args.workers, mp_context=multiprocessing.get_context('spawn')) as pool:
        futures = {pool.submit(process_month, str(root), str(work), args.year, month,
                               str(cache), start_date, end_date, args.stream, args.model_root): month for month in months}
        for future in as_completed(futures):
            month = str(futures[future])
            try:
                report['months'][month] = future.result()
            except Exception as exc:  # noqa: BLE001 -- preserve successes and report failures for retry
                report['errors'][month] = {'type': type(exc).__name__, 'message': str(exc)}
            atomic_json(work/'report.json', report)
            print('month', month, 'done', flush=True)
    if report['errors']:
        report['status'] = 'incomplete_retry_needed'
        atomic_json(work/'report.json', report)
        raise SystemExit(1)
    for record in report['months'].values():
        if any(identity(Path(item['path'])) != item for item in record['inputs']):
            raise ValueError('Inputs changed before final assembly; refusing mixed revisions')
    daily, monthly = [], []
    for month in months:
        stamp = f'{args.year:04d}-{month:02d}'
        with np.load(work/'months'/f'{stamp}.npz') as data:
            for d, fields in enumerate(data['daily']):
                for b, basin in enumerate(meta['basins']):
                    daily.append({'basin': basin, 'date': f'{stamp}-{selections[month][d]:02d}', **dict(zip(FIELDS, fields[b], strict=True))})
            if report['months'][str(month)]['complete_calendar_month']:
                for b, basin in enumerate(meta['basins']):
                    monthly.append({'basin': basin, 'month': stamp, **dict(zip(FIELDS, data['monthly'][b], strict=True))})
    # New output only: never replace an existing publication during this validation.
    files = write_basin_netcdfs(work/'time-series', daily, monthly)
    report.update(status='validation_complete_requires_review', daily_rows=len(daily), monthly_rows=len(monthly),
                  output_dtype='float32', calculation_dtype='float64',
                  files=[{'path': str(p), 'sha256': digest(p)} for p in files])
    atomic_json(work/'report.json', report)
    print(work, flush=True)


if __name__ == '__main__':
    main()
