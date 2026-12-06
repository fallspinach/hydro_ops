"""Read-only comparison of unmatched ZNRC1 polygons with actual NWM routing support."""
import os
from pathlib import Path

import geopandas as gpd
import numpy as np
import shapely
from netCDF4 import Dataset

from hydro_ops.web.globus_transfer import atomic_json


def main():
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    out = root/'nwm/work/basin-runoff-diagnostics'/os.environ['SLURM_JOB_ID']
    out.mkdir(parents=True, exist_ok=False)
    catches = gpd.read_file(root/'nwm/work/basin-runoff-audit/5341771/workers/ZNRC1/ZNRC1-weights.gpkg').to_crs(4326)
    basins = gpd.read_file('/home/mpan/CNRFC_Basins.gpkg')
    basin = basins[basins.Basin == 'ZNRC1'].to_crs(4326).geometry.make_valid().iloc[0]
    missing = catches[catches.matched_model_reach == 0].copy()
    missing.geometry = missing.geometry.intersection(basin)
    w, s, e, n = basin.bounds
    report = {'production_modified': False, 'polygons': {str(int(row.featureid)): {} for row in missing.itertuples()}}
    for domain, path in [('conus', root/'nwm/static/operational/nwm.v3.1.6/domain/RouteLink_CONUS.nc'),
                         ('cnrfc', root/'nwm/static/domains/cnrfc/parameters/RouteLink.nc')]:
        with Dataset(path) as ds:
            lon, lat = np.asarray(ds['lon'][:]), np.asarray(ds['lat'][:])
            ids = np.asarray(ds['link'][:])
        keep = (lon >= w) & (lon <= e) & (lat >= s) & (lat <= n)
        lon, lat, ids = lon[keep], lat[keep], ids[keep]
        for row in missing.itertuples():
            inside = shapely.contains_xy(row.geometry, lon, lat)
            report['polygons'][str(int(row.featureid))][domain+'_reach_midpoint_ids'] = ids[inside].tolist()
    parameters = root/'nwm/static/domains/cnrfc/parameters'
    with Dataset(parameters/'Fulldom_CONUS_FullRouting.nc') as ds:
        lon, lat = np.asarray(ds['LONGITUDE'][:]), np.asarray(ds['LATITUDE'][:])
        ny, _nx = lon.shape
        iy, ix = np.where((lon >= w) & (lon <= e) & (lat >= s) & (lat <= n))
        ys, xs = slice(int(iy.min()), int(iy.max())+1), slice(int(ix.min()), int(ix.max())+1)
        lon, lat = lon[ys, xs], lat[ys, xs]
        channel = np.ma.asarray(ds['CHANNELGRID'][ys, xs]).filled(-9999)
        mask = np.ma.asarray(ds['basn_msk'][ys, xs]).filled(-9999)
    # Determine index orientation empirically against known matched polygons.
    known = catches[catches.matched_model_reach == 1].copy()
    known['size'] = known.to_crs(5070).geometry.area
    known = known.sort_values('size', ascending=False).head(10)
    known_geoms = {int(row.featureid): row.geometry for row in known.itertuples()}
    maps = [np.zeros(lon.shape, dtype=np.int32), np.zeros(lon.shape, dtype=np.int32)]
    scores = [0, 0]
    mapping_records = [[], []]
    with Dataset(parameters/'spatialweights.nc') as ds:
        polyids = np.asarray(ds['polyid'][:])
        report['unmatched_ids_in_cnrfc_spatialweights'] = [int(v) for v in missing.featureid if v in polyids]
        for start in range(0, len(ds['IDmask']), 1000000):
            stop = start+1000000
            ids = np.asarray(ds['IDmask'][start:stop])
            x = np.asarray(ds['i_index'][start:stop])-1
            j = np.asarray(ds['j_index'][start:stop])
            for orientation, y in enumerate([j-1, ny-j]):
                keep = (x >= xs.start) & (x < xs.stop) & (y >= ys.start) & (y < ys.stop)
                xx, yy, ii = x[keep]-xs.start, y[keep]-ys.start, ids[keep]
                maps[orientation][yy, xx] = 1
                mapping_records[orientation].append((yy, xx, ii))
                for key, geom in known_geoms.items():
                    pick = ii == key
                    scores[orientation] += int(shapely.contains_xy(geom, lon[yy[pick], xx[pick]], lat[yy[pick], xx[pick]]).sum())
    report['orientation_scores_direct_flipped'] = scores
    if max(scores) == 0 or scores[0] == scores[1]:
        raise ValueError('Cannot establish spatialweight index orientation')
    orientation = int(np.argmax(scores))
    report['selected_orientation'] = ['direct', 'flipped'][orientation]
    for row in missing.itertuples():
        key = str(int(row.featureid))
        inside = shapely.contains_xy(row.geometry, lon, lat)
        record = report['polygons'][key]
        record.update(grid_cells=int(inside.sum()), mapped_cells=int((inside & (maps[orientation] > 0)).sum()),
                      channelgrid_value_counts={str(int(v)): int(c) for v, c in zip(*np.unique(channel[inside], return_counts=True), strict=True)},
                      basn_msk_value_counts={str(int(v)): int(c) for v, c in zip(*np.unique(mask[inside], return_counts=True), strict=True)})
        found = set()
        for yy, xx, ii in mapping_records[orientation]:
            found.update(int(v) for v in ii[inside[yy, xx]])
        record['mapped_catchment_ids'] = sorted(found)
    conus = root/'nwm/static/operational/nwm.v3.1.6/domain'
    for name, variable in [('GWBUCKPARM_CONUS_FullRouting.nc', 'ComID'), ('spatialweights_CONUS_FullRouting.nc', 'polyid')]:
        with Dataset(conus/name) as ds:
            ids = np.asarray(ds[variable][:])
        report[name+'_unmatched_ids_present'] = [int(v) for v in missing.featureid if v in ids]
    atomic_json(out/'report.json', report)
    print(out, flush=True)


if __name__ == '__main__':
    main()
