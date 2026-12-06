"""Read-only April 2025 gridded basin pilot; routing fractions are a separate gate."""
import argparse
import calendar
import hashlib
import os
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import geopandas as gpd
import numpy as np
import shapely
from netCDF4 import Dataset, num2date
from pyproj import CRS, Transformer

from hydro_ops.basin_statistics import area_mean, period_mean, write_basin_netcdfs
from hydro_ops.web.globus_transfer import atomic_json
from hydro_ops.wrf_hydro.climatology import column_soil_water


def bounds(ds, start, end):
    v = ds['time_bounds']
    units = getattr(v, 'units', ds['time'].units)
    b = num2date(v[:].reshape(-1), units, only_use_cftime_datetimes=False)
    if len(b) != 2 or b[0] != start or b[1] != end:
        raise ValueError('Unexpected or incomplete UTC time bounds')
    return (b[1]-b[0]).total_seconds()


def values(ds, name, slices):
    v = ds[name]
    allowed_units = {'SOIL_M': ('m3 m-3',), 'SNEQV': ('kg m-2',),
                     'T2D': ('K',), 'RAINRATE': ('kg/m^2/s', 'kg m-2 s-1')}
    if getattr(v, 'units', '') not in allowed_units[name]:
        raise ValueError('Unexpected units for '+name)
    if getattr(v, 'cell_methods', '') != 'time: mean':
        raise ValueError('Expected time-mean input '+name)
    y, x = slices
    a = v[0, y, :, x] if name == 'SOIL_M' else v[0, y, x]
    return column_soil_water(a) if name == 'SOIL_M' else np.ma.asarray(a, dtype=float).filled(np.nan)


def main():
    raise SystemExit("Retired historical entry point; use cnrfc_basin_grid_year.py. Shared helpers remain importable.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--basins', type=Path, required=True)
    parser.add_argument('--ids', nargs='+', default=['FOLC1', 'NFDC1', 'VNSC1'])
    parser.add_argument('--month', default='2025-04')
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    out = root/'nwm/work/basin-statistics'/os.environ['SLURM_JOB_ID']
    out.mkdir(parents=True, exist_ok=False)
    shutil.copy2(args.basins, out/'source_basins.gpkg')
    frame = gpd.read_file(out/'source_basins.gpkg')
    if frame.Basin.isna().any() or frame.Basin.duplicated().any():
        raise ValueError('Unique basin IDs required')
    frame = frame[frame.Basin.isin(args.ids)].copy()
    if set(frame.Basin) != set(args.ids):
        raise ValueError('Missing requested basin')
    repaired = frame.loc[~frame.geometry.is_valid, 'Basin'].tolist()
    frame.geometry = frame.geometry.make_valid()
    if (~frame.is_valid).any() or frame.is_empty.any():
        raise ValueError('Invalid repaired geometry')
    frame.to_file(out/'pilot_basins.gpkg', layer='basins', driver='GPKG')
    projected = frame.to_crs(5070)
    start = datetime.strptime(args.month, '%Y-%m')  # noqa: DTZ007 -- compare to naive UTC NetCDF dates
    days = calendar.monthrange(start.year, start.month)[1]
    end = start+timedelta(days=days)
    forcing = root/'forcing/outputs/cnrfc/retro'
    model = root/'nwm/outputs/cnrfc/retro/daily'
    sample = forcing/'daily'/start.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1.daily')
    land_sample = model/start.strftime('%Y/%m/%Y%m%d.LDASOUT_DOMAIN1.daily')
    with Dataset(sample) as ds:
        lon, lat = np.asarray(ds['lon'][:]), np.asarray(ds['lat'][:])
        corners_lon, corners_lat = np.asarray(ds['lon_bnds'][:]), np.asarray(ds['lat_bnds'][:])
        active = np.asarray(ds['subset_model_mask'][:]) == 1
    with Dataset(land_sample) as ds:
        crs = CRS.from_cf({k: ds['crs'].getncattr(k) for k in ds['crs'].ncattrs()})
        x, y = np.asarray(ds['x'][:]), np.asarray(ds['y'][:])
        # Check both orientation and coordinates, not merely array dimensions.
        xx, yy = Transformer.from_crs(crs, 4326, always_xy=True).transform(*np.meshgrid(x, y))
        error = max(float(np.max(abs(xx-lon))), float(np.max(abs(yy-lat))))
    # LDASOUT inherits spatial-metadata x/y, which differ from the authoritative
    # wrfinput geolocation. Verify the actual model input grid independently.
    parameters = root/'nwm/static/domains/cnrfc/parameters'
    with Dataset(parameters/'wrfinput_CONUS.nc') as ds:
        np.testing.assert_array_equal(ds['XLAT'][0], lat)
        np.testing.assert_array_equal(ds['XLONG'][0], lon)
    with Dataset(parameters/'GEOGRID_LDASOUT_Spatial_Metadata_CONUS.nc') as ds:
        np.testing.assert_allclose(x, ds['x'][:], atol=.01, rtol=0)
        np.testing.assert_allclose(y, ds['y'][::-1], atol=.01, rtol=0)
    transform = Transformer.from_crs(4326, 5070, always_xy=True)
    weights, diagnostics = {}, {}
    for row in projected.itertuples():
        name, geom = str(row.Basin), row.geometry
        geographic = frame.loc[frame.Basin == name].to_crs(4326).geometry.iloc[0]
        west, south, east, north = geographic.bounds
        candidate = ((corners_lon.max(-1) >= west) & (corners_lon.min(-1) <= east) &
                     (corners_lat.max(-1) >= south) & (corners_lat.min(-1) <= north))
        iy, ix = np.where(candidate)
        if not len(iy):
            raise ValueError('No intersecting grid cells')
        slices = (slice(int(iy.min()), int(iy.max())+1), slice(int(ix.min()), int(ix.max())+1))
        cx, cy = transform.transform(corners_lon[slices], corners_lat[slices])
        cells = shapely.polygons(np.stack([cx, cy], axis=-1))
        area = shapely.area(shapely.intersection(cells, geom))
        land_area = np.where(active[slices], area, 0)
        weights[name] = (slices, area, land_area)
        diagnostics[name] = {'basin_area_m2': geom.area, 'grid_intersection_area_m2': float(area.sum()),
            'model_active_area_m2': float(land_area.sum()), 'grid_coverage_fraction': float(area.sum()/geom.area),
            'model_active_fraction_of_basin': float(land_area.sum()/geom.area), 'cells': int((area>0).sum())}
        if area.sum()/geom.area < .999 or not land_area.sum():
            raise ValueError('Basin outside grid or without model support')
        np.savez_compressed(out/(name+'-weights.npz'), area_m2=area, model_area_m2=land_area,
                            y_start=slices[0].start, x_start=slices[1].start)
    daily = []
    for i in range(days):
        day = start+timedelta(days=i)
        with Dataset(forcing/'daily'/day.strftime('%Y/%m/%Y%m%d.LDASIN_DOMAIN1.daily')) as f, \
             Dataset(model/day.strftime('%Y/%m/%Y%m%d.LDASOUT_DOMAIN1.daily')) as m:
            seconds = bounds(f, day, day+timedelta(days=1))
            bounds(m, day, day+timedelta(days=1))
            for name, (slices, area, land_area) in weights.items():
                record = {'basin': name, 'date': day.date().isoformat(), 'seconds': seconds}
                for output, variable, ds, w, factor in [('precipitation_mm', 'RAINRATE', f, area, seconds),
                    ('temperature_K', 'T2D', f, area, 1), ('soil_water_mm', 'SOIL_M', m, land_area, 1),
                    ('swe_mm', 'SNEQV', m, land_area, 1)]:
                    value, coverage = area_mean(values(ds, variable, slices), w)
                    record[output], record[output+'_coverage'] = value*factor, coverage
                daily.append(record)
        atomic_json(out/'progress.json', {'days_done': i+1, 'days_planned': days})
    monthly = []
    with Dataset(forcing/'monthly'/start.strftime('%Y/%Y%m.LDASIN_DOMAIN1.monthly')) as f:
        seconds = bounds(f, start, end)
        for name, (slices, area, _) in weights.items():
            rows = [r for r in daily if r['basin'] == name]
            record = {'basin': name, 'month': args.month, 'seconds': seconds}
            for output, variable, factor in [('precipitation_mm', 'RAINRATE', seconds), ('temperature_K', 'T2D', 1)]:
                value, coverage = area_mean(values(f, variable, slices), area)
                record[output], record[output+'_coverage'] = value*factor, coverage
            for name_var in ['soil_water_mm', 'swe_mm']:
                record[name_var] = period_mean([r[name_var] for r in rows], [r['seconds'] for r in rows])
                record[name_var+'_minimum_daily_coverage'] = min(r[name_var+'_coverage'] for r in rows)
            record['precipitation_sum_of_daily_mm'] = float(np.sum([r['precipitation_mm'] for r in rows]))
            record['precipitation_monthly_minus_daily_mm'] = record['precipitation_mm']-record['precipitation_sum_of_daily_mm']
            record['temperature_monthly_minus_daily_K'] = record['temperature_K']-period_mean(
                [r['temperature_K'] for r in rows], [r['seconds'] for r in rows])
            monthly.append(record)
    write_basin_netcdfs(out/'time-series', daily, monthly)
    atomic_json(out/'report.json', {'status': 'pilot_complete_requires_review', 'routing_sums': 'not_calculated_no_catchment_weights',
        'source_sha256': hashlib.sha256((out/'source_basins.gpkg').read_bytes()).hexdigest(),
        'geometry_repaired_ids': repaired, 'basins': diagnostics, 'grid_max_coordinate_difference_degrees': error,
        'geolocation_basis': 'Forcing coordinates exactly match model wrfinput XLAT/XLONG; use these, not LDASOUT CRS-derived coordinates',
        'coordinate_metadata_warning': 'LDASOUT x/y agree with static spatial metadata (y reversed), but projected coordinates differ from wrfinput geolocation; investigate independently',
        'minimum_valid_area_fraction': .99, 'missing_policy': 'Below threshold blank; no missing-day extrapolation',
        'series_layout': 'time-series/basin_statistics.<daily|monthly>.nc; all basins; UTC time bounds; no seconds/coverage variables',
        'minimum_observed_coverage': min(v for row in daily+monthly for k, v in row.items() if k.endswith('_coverage')),
        'spatial_support': 'Forcing: full polygon-grid overlap; model: active land overlap; coverage reported separately',
        'precipitation': 'Accumulation mm per bounded day/month; display mm/day or mm/month',
        'soil_water_and_swe': 'Time-mean storage mm; 0.1/0.3/0.6/1.0 m soil layers',
        'production_modified': False, 'rows_daily': len(daily), 'rows_monthly': len(monthly)})
    print(out)


if __name__ == '__main__':
    main()
