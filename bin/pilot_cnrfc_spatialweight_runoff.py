"""Nine-basin spatialweights pilot; no publication or original archive changes.

Catchment fractions use sum(weight * basin cell-overlap fraction). Boundaries
inside a 250-m cell assume uniform distribution of each catchment's cell share.
Routing geolocation is checked against independent matching catchment polygons.
"""
import argparse
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import geopandas as gpd
import numpy as np
import shapely
from netCDF4 import Dataset, num2date
from pilot_cnrfc_basin_runoff import write_series
from pyproj import CRS, Transformer

from hydro_ops.basin_runoff import allocate_catchment_fractions, local_inflow, temporal_means
from hydro_ops.web.globus_transfer import atomic_json, digest


def edges(values):
    padded = np.pad(values, 1, mode='edge')
    padded[0, 1:-1] = 2*values[0]-values[1]
    padded[-1, 1:-1] = 2*values[-1]-values[-2]
    padded[:, 0] = 2*padded[:, 1]-padded[:, 2]
    padded[:, -1] = 2*padded[:, -2]-padded[:, -3]
    return .25*(padded[:-1, :-1]+padded[1:, :-1]+padded[:-1, 1:]+padded[1:, 1:])


def main():
    raise SystemExit("Retired historical entry point; use extract_cnrfc_local_inflow_year.py. Shared helpers remain importable.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--all-basins', action='store_true')
    parser.add_argument('--weights-only', action='store_true')
    parser.add_argument('--shard-index', type=int, default=0)
    parser.add_argument('--shard-count', type=int, default=1)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if not 0 <= args.shard_index < args.shard_count:
        parser.error('Invalid shard index/count')
    if args.shard_count > 1 and not args.weights_only:
        parser.error('Sharding requires --weights-only')
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    out = args.output or root/'nwm/work/basin-spatialweight-pilot'/os.environ['SLURM_JOB_ID']
    out.mkdir(parents=True, exist_ok=False)
    audit = json.loads((root/'nwm/work/basin-runoff-audit/5341771/report.json').read_text())
    names = ['FOLC1', 'NFDC1', 'VNSC1', *audit['review_basins']]
    if args.all_basins:
        names = sorted(audit['basins'])
    names = names[args.shard_index::args.shard_count]
    if not names:
        raise ValueError('Empty shard')
    source = Path(audit['source'])
    if digest(source) != audit['source_sha256']:
        raise ValueError('Basin geometry changed')
    frame = gpd.read_file(source)
    frame.geometry = frame.geometry.make_valid()
    geo, projected = frame.to_crs(4326), frame.to_crs(5070)
    parameters = root/'nwm/static/domains/cnrfc/parameters'
    with Dataset(parameters/'Fulldom_CONUS_FullRouting.nc') as ds:
        raw_lon, raw_lat = np.asarray(ds['LONGITUDE'][:]), np.asarray(ds['LATITUDE'][:])
    window = json.loads((parameters/'subset_manifest.json').read_text())['routing_window']
    conus = root/'nwm/static/operational/nwm.v3.1.6/domain'
    with Dataset(conus/'Fulldom_CONUS_FullRouting.nc') as ds:
        x = np.asarray(ds['x'][window['west_east_start']:window['west_east_end']+1])
        global_ny = len(ds['y'])
        y = np.asarray(ds['y'][global_ny-window['south_north_end']-1:global_ny-window['south_north_start']])
        crs = CRS.from_cf({k: ds['crs'].getncattr(k) for k in ds['crs'].ncattrs()})
    lon, lat = Transformer.from_crs(crs, 4326, always_xy=True).transform(*np.meshgrid(x, y))
    coordinate_difference = float(max(np.max(abs(lon-raw_lon)), np.max(abs(lat-raw_lat))))
    ny, nx = lon.shape
    spatial = parameters/'spatialweights.nc'
    with Dataset(spatial) as ds:
        ids = np.asarray(ds['IDmask'][:], dtype=np.int64)
        nodes = np.sort(np.asarray(ds['polyid'][:], dtype=np.int64))
        ix = np.asarray(ds['i_index'][:], dtype=np.int32)-1
        iy = ny-np.asarray(ds['j_index'][:], dtype=np.int32)
        weight = np.asarray(ds['weight'][:], dtype=float)
        regrid = np.asarray(ds['regridweight'][:], dtype=float)
    if np.any((ix < 0) | (ix >= nx) | (iy < 0) | (iy >= ny)):
        raise ValueError('Invalid routing indices')
    node_index = np.searchsorted(nodes, ids)
    np.testing.assert_array_equal(nodes[node_index], ids)
    # Verify subset records retain original global mapping indices and weights.
    alignment_reference_ids = [14996705, 14993653, 15022247]
    with Dataset(conus/'spatialweights_CONUS_FullRouting.nc') as ds:
        source_ids = np.asarray(ds['polyid'][:])
        stops = np.cumsum(np.asarray(ds['overlaps'][:], dtype=np.int64))
        for reach in alignment_reference_ids:
            i = int(np.flatnonzero(source_ids == reach)[0])
            a, b = (int(stops[i-1]) if i else 0), int(stops[i])
            pick = ids == reach
            np.testing.assert_array_equal(ds['IDmask'][a:b], ids[pick])
            np.testing.assert_array_equal(ds['i_index'][a:b], ix[pick]+1+window['west_east_start'])
            np.testing.assert_array_equal(ds['j_index'][a:b], ny-iy[pick]+window['south_north_start'])
            np.testing.assert_array_equal(ds['weight'][a:b], weight[pick])
    totals = np.bincount(node_index, weights=weight, minlength=len(nodes))
    with Dataset(parameters/'RouteLink.nc') as ds:
        links = np.asarray(ds['link'][:], dtype=np.int64)
    retained = np.isin(nodes, links)
    transform = Transformer.from_crs(4326, 5070, always_xy=True)
    all_weights, details = [], {}
    report = {'status': 'building_weights', 'production_modified': False, 'source_sha256': digest(source),
              'expected_basins': names, 'shard_index': args.shard_index, 'shard_count': args.shard_count,
              'spatialweights_sha256': digest(spatial), 'basins': details,
              'geolocation': 'Original CONUS routing x/y+CRS, global indices reconstructed from subset offsets; gated against matching catchment polygons in every basin',
              'subset_mapping_exactly_matches_conus_for_ids': alignment_reference_ids,
              'max_difference_from_routing_latlon_degrees': coordinate_difference,
              'method': 'sum(catchment-cell weight * basin-cell area fraction), no renormalization',
              'approximation': 'Uniform subcell allocation at ~250 m; corners interpolated from projected routing geolocation centers'}
    for name in names:
        geom = projected[projected.Basin == name].geometry.iloc[0]
        geographic = geo[geo.Basin == name].geometry.iloc[0]
        w, s, e, n = geographic.bounds
        yy, xx = np.where((lon >= w-.01) & (lon <= e+.01) & (lat >= s-.01) & (lat <= n+.01))
        y0, y1, x0, x1 = int(yy.min()), int(yy.max())+1, int(xx.min()), int(xx.max())+1
        cx, cy = transform.transform(lon[y0:y1, x0:x1], lat[y0:y1, x0:x1])
        ex, ey = edges(cx), edges(cy)
        corners = np.stack([np.stack([ex[:-1, :-1], ey[:-1, :-1]], -1),
                            np.stack([ex[:-1, 1:], ey[:-1, 1:]], -1),
                            np.stack([ex[1:, 1:], ey[1:, 1:]], -1),
                            np.stack([ex[1:, :-1], ey[1:, :-1]], -1)], axis=-2)
        cells = shapely.polygons(corners)
        cell_area = shapely.area(cells)
        overlap = shapely.area(shapely.intersection(cells, geom))
        fraction = np.clip(overlap/cell_area, 0, 1)
        keep = (ix >= x0) & (ix < x1) & (iy >= y0) & (iy < y1)
        x, y = ix[keep]-x0, iy[keep]-y0
        fractions = allocate_catchment_fractions(node_index[keep], weight[keep], fraction[y, x], len(nodes))
        mapped_area = np.zeros(fraction.shape)
        usable = retained[node_index[keep]]
        np.add.at(mapped_area, (y[usable], x[usable]), regrid[keep][usable])
        estimate = float(np.sum(overlap*np.clip(mapped_area, 0, 1))/geom.area)
        selected = (fractions > 0) & retained
        old = gpd.read_file(audit['weight_files'][name]).to_crs(5070)
        # Independent alignment check: mapping cell centers fall in matching USGS polygons.
        known = old[old.matched_model_reach == 1].copy()
        known['size'] = known.geometry.area
        scores = [0, 0]
        samples = []
        for row in known.sort_values('size', ascending=False).head(10).itertuples():
            pick = ids == int(row.featureid)
            sample = {'id': int(row.featureid), 'records': int(pick.sum()),
                      'polygon_center': list(Transformer.from_crs(5070, 4326, always_xy=True).transform(row.geometry.centroid.x, row.geometry.centroid.y)),
                      'mapping_centers': []}
            for option, rows in enumerate([iy[pick], ny-1-iy[pick]]):
                gx, gy = transform.transform(lon[rows, ix[pick]], lat[rows, ix[pick]])
                scores[option] += int(shapely.contains_xy(row.geometry, gx, gy).sum())
                sample['mapping_centers'].append([float(lon[rows, ix[pick]].mean()), float(lat[rows, ix[pick]].mean())] if len(rows) else None)
            samples.append(sample)
        if scores[0] <= scores[1] or scores[0] == 0:
            atomic_json(out/'alignment-failure.json', {'basin': name, 'scores': scores, 'samples': samples})
            raise ValueError(f'Orientation/geolocation verification failed for {name}')
        exact = {int(r.featureid): float(r.basin_fraction) for r in old[old.matched_model_reach == 1].itertuples()}
        both = np.array([int(v) in exact for v in nodes]) & selected
        differences = np.array([fractions[i]-exact[int(nodes[i])] for i in np.flatnonzero(both)])
        details[name] = {'previous_polygon_coverage': audit['basins'][name]['matched_area_fraction'],
                        'grid_mapped_area_fraction_estimate': estimate,
                        'grid_polygon_area_fraction': float(overlap.sum()/geom.area),
                        'reaches_selected': int(selected.sum()),
                        'new_reaches_not_in_old_weights': nodes[selected & ~np.isin(nodes, list(exact))].tolist(),
                        'selected_incomplete_catchments': nodes[selected & (totals < .999)].tolist(),
                        'selected_weight_sum_max': float(totals[selected].max()),
                        'known_polygon_fraction_max_abs_difference': float(np.max(abs(differences))),
                        'known_polygon_fraction_mean_abs_difference': float(np.mean(abs(differences))),
                        'orientation_scores_selected_opposite': scores,
                        'cells_with_mapping_share_above_one': int(((mapped_area > 1.000001) & (overlap > 0)).sum())}
        fractions[~retained] = 0
        all_weights.append(fractions)
        atomic_json(out/'report.json', report)
        print(name, 'coverage', estimate, 'complete', flush=True)
        np.savez_compressed(out/f'{name}-grid-coverage.npz', lon=lon[y0:y1, x0:x1], lat=lat[y0:y1, x0:x1],
                            basin_fraction=fraction, mapped_share=mapped_area)
    matrix = np.array(all_weights)
    selected = matrix.any(axis=0)
    nodes, matrix = nodes[selected], matrix[:, selected]
    np.savez_compressed(out/'basin_reach_weights.npz', basin_id=names, feature_id=nodes, fractions=matrix)
    if args.weights_only:
        report.update(status='weights_complete_requires_review', files_published=False,
                      weights_sha256=digest(out/'basin_reach_weights.npz'))
        atomic_json(out/'report.json', report)
        return
    start = datetime(2025, 4, 1, tzinfo=UTC)
    end = datetime(2025, 5, 1, tzinfo=UTC)
    pieces, timestamps = [], []
    for day in range(31):
        date = start+timedelta(days=day)
        path = root/'nwm/outputs/cnrfc/retro/hourly'/date.strftime('%Y/%m/%Y%m%d.CHRTOUT_DOMAIN1')
        with Dataset(path) as ds:
            time = ds['time']
            dates = [datetime(t.year, t.month, t.day, t.hour, t.minute, t.second, tzinfo=UTC)
                     for t in num2date(time[:], time.units)]
            ti = [i for i, t in enumerate(dates) if start < t <= end]
            if not ti:
                continue
            lookup = {int(v): i for i, v in enumerate(ds['feature_id'][:])}
            ri = [lookup[int(v)] for v in nodes]
            fields = []
            for name in ['qSfcLatRunoff', 'qBucket']:
                if ds[name].units != 'm3 s-1':
                    raise ValueError('Unexpected flow units')
                fields.append(ds[name][ti, ri])
            pieces.append(local_inflow(*fields, matrix))
            timestamps.extend(dates[i] for i in ti)
    if timestamps != [start+timedelta(hours=i+1) for i in range(720)]:
        raise ValueError('Incomplete hourly coverage')
    hourly = {k: np.concatenate([p[k] for p in pieces]) for k in pieces[0]}
    if not all(np.isfinite(v).all() for v in hourly.values()):
        raise ValueError('Missing contributing model values')
    for resolution, hours in [('hourly', 1), ('daily', 24), ('monthly', 720)]:
        starts = [start+timedelta(hours=i) for i in range(0, 720, hours)]
        file = out/f'basin_local_inflow.{resolution}.nc'
        write_series(file, names, starts, [t+timedelta(hours=hours) for t in starts],
                     {k: temporal_means(v, hours) for k, v in hourly.items()}, resolution)
        with Dataset(file, 'a') as ds:
            ds.spatial_method = report['method']
            ds.spatial_approximation = report['approximation']
    with Dataset(root/'nwm/work/basin-runoff/5333764/basin_local_inflow.hourly.nc') as old:
        for i, name in enumerate(old['basin_id'][:]):
            previous = np.asarray(old['total_local_inflow'][:, i], dtype=float)
            new = hourly['total_local_inflow'][:, names.index(name)]
            details[name]['flow_comparison'] = {'old_mean_m3s': float(previous.mean()), 'new_mean_m3s': float(new.mean()),
                'mean_change_percent': float((new.mean()/previous.mean()-1)*100),
                'max_hourly_absolute_difference_m3s': float(np.max(abs(new-previous)))}
    report.update(status='pilot_complete_requires_review', hours=720, files_published=False)
    atomic_json(out/'report.json', report)
    print(out, flush=True)


if __name__ == '__main__':
    main()
