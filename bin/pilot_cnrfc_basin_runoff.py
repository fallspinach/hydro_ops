"""Read-only polygon-weighted local-inflow pilot, not routed outlet discharge."""
import argparse
import calendar
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import geopandas as gpd
import numpy as np
import requests
import shapely
from netCDF4 import Dataset, date2num, num2date
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from hydro_ops.basin_runoff import local_inflow, temporal_means
from hydro_ops.web.globus_transfer import atomic_json, digest

API = 'https://api.water.usgs.gov/fabric/pygeoapi/collections/catchmentsp/items'


def fetch_catchments(session, bbox, folder):
    """Persist responses and check pagination completeness before using geometries."""
    url = requests.Request('GET', API, params={'bbox': ','.join(map(str, bbox)),
                                              'limit': 100, 'f': 'json'}).prepare().url
    features, seen, pages, expected = [], set(), [], None
    while url:
        if url in seen:
            raise ValueError('Repeated pagination URL')
        seen.add(url)
        response = session.get(url, timeout=(30, 180))
        response.raise_for_status()
        payload = response.json()
        path = folder/f'page-{len(pages):04d}.json'
        atomic_json(path, payload)
        pages.append({'url': url, 'path': str(path), 'sha256': digest(path)})
        if expected is None:
            expected = payload['numberMatched']
        if payload.get('numberMatched') != expected:
            raise ValueError('Catchment inventory changed during pagination')
        features.extend(payload['features'])
        if len(features) >= expected:
            break
        url = next((x['href'] for x in payload.get('links', []) if x['rel'] == 'next'), None)
    if len(features) != expected:
        raise ValueError('Incomplete catchment download')
    return gpd.GeoDataFrame.from_features(features, crs=4326), pages


def write_series(path, basins, starts, ends, fields, resolution):
    with Dataset(path, 'w', clobber=False) as ds:
        ds.Conventions = 'CF-1.8'
        ds.time_zone = 'UTC'
        ds.description = 'Local channel inflows allocated by catchment overlap; not routed discharge.'
        ds.temporal_method = 'Hourly endpoint samples assigned to preceding hour; daily/monthly means of complete hourly samples.'
        ds.spatial_assumption = 'Runoff uniformly distributed within each contributing catchment.'
        ds.createDimension('time', len(starts))
        ds.createDimension('basin', len(basins))
        ds.createDimension('nv', 2)
        ds.createVariable('basin_id', str, ('basin',))[:] = np.asarray(basins, dtype=object)
        time = ds.createVariable('time', 'f8', ('time',))
        time.units, time.calendar = 'seconds since 1970-01-01', 'proleptic_gregorian'
        time.standard_name, time.bounds = 'time', 'time_bounds'
        bounds = np.column_stack([date2num(starts, time.units, time.calendar),
                                  date2num(ends, time.units, time.calendar)])
        ds.createVariable('time_bounds', 'f8', ('time', 'nv'))[:] = bounds
        time[:] = bounds.mean(axis=1)
        for name, values in fields.items():
            var = ds.createVariable(name, 'f4', ('time', 'basin'), zlib=True, complevel=2,
                                    shuffle=True, fill_value=np.float32(np.nan))
            var.units = 'm3 s-1'
            var.coordinates = 'basin_id'
            var.cell_methods = 'area: sum' + (' time: mean' if resolution != 'hourly' else '')
            var[:] = values


def main():
    raise SystemExit("Retired historical entry point; use extract_cnrfc_local_inflow_year.py. Shared helpers remain importable.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--basins', type=Path, required=True)
    parser.add_argument('--ids', nargs='+', default=['FOLC1', 'NFDC1', 'VNSC1'])
    parser.add_argument('--month', default='2025-04')
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    out = root/'nwm/work/basin-runoff'/os.environ['SLURM_JOB_ID']
    out.mkdir(parents=True, exist_ok=False)
    report = {'status': 'running', 'production_modified': False, 'source_basins': str(args.basins),
              'source_sha256': digest(args.basins), 'basins': {}, 'download_pages': []}
    atomic_json(out/'report.json', report)
    frame = gpd.read_file(args.basins)
    frame = frame[frame.Basin.isin(args.ids)].copy()
    if len(frame) != len(args.ids) or set(frame.Basin) != set(args.ids):
        raise ValueError('Missing or duplicate basin IDs')
    frame.geometry = frame.geometry.make_valid()
    frame.to_file(out/'pilot_basins.gpkg', driver='GPKG')
    with Dataset(root/'nwm/static/domains/cnrfc/parameters/RouteLink.nc') as ds:
        links = np.asarray(ds['link'][:], dtype=np.int64)
    if len(np.unique(links)) != len(links):
        raise ValueError('Duplicate model reach IDs')
    link_set = set(links.tolist())
    session = requests.Session()
    session.mount('https://', HTTPAdapter(max_retries=Retry(total=5, backoff_factor=2,
                  status_forcelist=[429, 500, 502, 503, 504])))
    records = []
    for basin in args.ids:
        geographic = frame[frame.Basin == basin].to_crs(4326)
        cache = out/'catchments'/basin
        cache.mkdir(parents=True)
        catchments, pages = fetch_catchments(session, geographic.total_bounds, cache)
        report['download_pages'].extend(pages)
        catchments.geometry = catchments.geometry.make_valid()
        # API's polygon identifier is featureid (NHDFlowline COMID), not objectid.
        catchments = catchments.dissolve(by='featureid').reset_index().to_crs(5070)
        geom = geographic.to_crs(5070).geometry.iloc[0]
        intersections = shapely.intersection(catchments.geometry.array, geom)
        area = shapely.area(intersections)
        selected = area > 0
        catchments = catchments[selected].copy()
        intersections, area = intersections[selected], area[selected]
        catchments['basin_fraction'] = np.clip(area/catchments.geometry.area.to_numpy(), 0, 1)
        matched = catchments.featureid.isin(link_set).to_numpy()
        covered = shapely.union_all(intersections[matched]).area
        report['basins'][basin] = {'catchments_intersecting': len(catchments),
            'matched_reaches': int(matched.sum()), 'unmatched_ids': catchments.loc[~matched, 'featureid'].tolist(),
            'basin_area_m2': geom.area, 'matched_union_area_fraction': covered/geom.area,
            'overlap_area_m2': float(area[matched].sum()-covered),
            'fractional_reaches': int(((catchments.basin_fraction > 0) & (catchments.basin_fraction < .999999)).sum())}
        catchments.to_file(out/f'{basin}-catchment-weights.gpkg', driver='GPKG')
        records.extend((basin, int(row.featureid), float(row.basin_fraction))
                       for row in catchments[matched].itertuples())
        atomic_json(out/'report.json', report)
    if any(x['matched_union_area_fraction'] < .99 for x in report['basins'].values()):
        report['status'] = 'blocked_spatial_coverage_requires_review'
        atomic_json(out/'report.json', report)
        raise ValueError('Insufficient matched catchment coverage; inspect report')
    ids = np.array(sorted({r[1] for r in records}), dtype=np.int64)
    indexes = {int(reach): i for i, reach in enumerate(ids)}
    weights = np.zeros((len(args.ids), len(ids)))
    for basin, reach, fraction in records:
        weights[args.ids.index(basin), indexes[reach]] = fraction
    np.savez_compressed(out/'basin_reach_weights.npz', basin_id=args.ids, feature_id=ids, fractions=weights)
    start = datetime.strptime(args.month, '%Y-%m').replace(tzinfo=UTC)
    days = calendar.monthrange(start.year, start.month)[1]
    end = start+timedelta(days=days)
    timestamps, pieces = [], []
    for i in range(days+1):
        date = start+timedelta(days=i)
        path = root/'nwm/outputs/cnrfc/retro/hourly'/date.strftime('%Y/%m/%Y%m%d.CHRTOUT_DOMAIN1')
        with Dataset(path) as ds:
            time = ds['time']
            decoded = num2date(time[:], time.units, only_use_cftime_datetimes=False)
            dates = [datetime(t.year, t.month, t.day, t.hour, t.minute, t.second, tzinfo=UTC) for t in decoded]
            ti = [j for j, t in enumerate(dates) if start < t <= end]
            if not ti:
                continue
            source_ids = np.asarray(ds['feature_id'][:], dtype=np.int64)
            lookup = {int(v): j for j, v in enumerate(source_ids)}
            ri = [lookup[int(v)] for v in ids]
            data = []
            for name in ['qSfcLatRunoff', 'qBucket']:
                if ds[name].units != 'm3 s-1':
                    raise ValueError('Unexpected units')
                data.append(ds[name][ti, ri])
            pieces.append(local_inflow(*data, weights))
            timestamps.extend(dates[j] for j in ti)
        atomic_json(out/'progress.json', {'last_source': str(path), 'hours_read': len(timestamps)})
    expected = [start+timedelta(hours=i+1) for i in range(days*24)]
    if timestamps != expected:
        raise ValueError('Missing, duplicate or out-of-order hourly endpoint records')
    hourly = {k: np.concatenate([p[k] for p in pieces]) for k in pieces[0]}
    if any(not np.isfinite(v).all() for v in hourly.values()):
        raise ValueError('Missing contributing-reach values; refusing incomplete basin sums')
    for resolution, count in [('hourly', 1), ('daily', 24), ('monthly', days*24)]:
        fields = {k: temporal_means(v, count) for k, v in hourly.items()}
        starts = [start+timedelta(hours=i) for i in range(0, days*24, count)]
        ends = [t+timedelta(hours=count) for t in starts]
        write_series(out/f'basin_local_inflow.{resolution}.nc', args.ids, starts, ends, fields, resolution)
    report.update(status='pilot_complete_requires_review', hours=len(timestamps),
                  variables=list(hourly), output_dtype='float32', calculation_dtype='float64',
                  excluded=['streamflow', 'qBtmVertRunoff'],
                  temporal_caveat='Daily/monthly means of hourly samples, not guaranteed identical to native sub-hourly model accumulators.')
    atomic_json(out/'report.json', report)
    print(out, flush=True)


if __name__ == '__main__':
    main()
