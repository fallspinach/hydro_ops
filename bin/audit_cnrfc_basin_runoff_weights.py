"""Audit all local-watershed catchment weights; never extract or publish flows.

    sbatch slurm/audit_cnrfc_basin_runoff_weights.sh --basins /home/mpan/CNRFC_Basins.gpkg

Outputs retain fractional reach weights and explicit uncovered/overlapping areas.
The 99% spatial screen is a review aid, not automatic production acceptance.
"""
import argparse
import fcntl
import os
import re
import time
from pathlib import Path

import geopandas as gpd
import numpy as np
import requests
import shapely
from netCDF4 import Dataset
from pilot_cnrfc_basin_runoff import fetch_catchments
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from hydro_ops.web.globus_transfer import atomic_json, digest


class BoundedSession(requests.Session):
    """Cross-process API slots; geometry work does not hold a slot."""
    def __init__(self, directory, slots):
        super().__init__()
        self.directory, self.slots = directory, slots

    def get(self, *args, **kwargs):
        if self.directory is None:
            return super().get(*args, **kwargs)
        self.directory.mkdir(parents=True, exist_ok=True)
        while True:
            for slot in range(self.slots):
                with (self.directory/f'{slot}.lock').open('a') as lock:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        continue
                    try:
                        return super().get(*args, **kwargs)
                    finally:
                        fcntl.flock(lock, fcntl.LOCK_UN)
            time.sleep(.2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--basins', type=Path, required=True)
    parser.add_argument('--reuse-pilot', type=Path)
    parser.add_argument('--ids', nargs='+')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--api-lock-dir', type=Path)
    parser.add_argument('--api-slots', type=int, default=8)
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    if args.api_slots < 1:
        parser.error('--api-slots must be positive')
    out = args.output or root/'nwm/work/basin-runoff-audit'/os.environ['SLURM_JOB_ID']
    out.mkdir(parents=True, exist_ok=False)
    frame = gpd.read_file(args.basins)
    if frame.Basin.isna().any() or frame.Basin.duplicated().any():
        raise ValueError('Basin IDs must be present and unique')
    if not all(re.fullmatch('[A-Za-z0-9_-]+', str(v)) for v in frame.Basin):
        raise ValueError('Unsafe basin identifier')
    if args.ids:
        frame = frame[frame.Basin.isin(args.ids)].copy()
        if set(frame.Basin) != set(args.ids):
            raise ValueError('Missing requested basins')
    repaired = frame.loc[~frame.is_valid, 'Basin'].tolist()
    frame.geometry = frame.geometry.make_valid()
    if (~frame.is_valid).any() or frame.is_empty.any():
        raise ValueError('Invalid basin geometry after repair')
    frame.to_file(out/'basins.gpkg', driver='GPKG')
    route = root/'nwm/static/domains/cnrfc/parameters/RouteLink.nc'
    with Dataset(route) as ds:
        links = np.asarray(ds['link'][:], dtype=np.int64)
    if len(set(links)) != len(links):
        raise ValueError('Duplicate routing IDs')
    report = {'status': 'running', 'production_modified': False,
              'source': str(args.basins), 'source_sha256': digest(args.basins),
              'routing_source': str(route), 'routing_sha256': digest(route),
              'repaired_basin_geometries': repaired, 'expected_basins': len(frame),
              'basins': {}, 'errors': {}, 'download_pages': [],
              'policy': 'No renormalization or filling of uncovered areas. Screening only; manual review before production.'}
    session = BoundedSession(args.api_lock_dir, args.api_slots)
    session.mount('https://', HTTPAdapter(max_retries=Retry(total=5, backoff_factor=2,
                  status_forcelist=[429, 500, 502, 503, 504])))
    basins, reach_ids, fractions = [], [], []
    if args.reuse_pilot:
        import json
        previous = json.loads((args.reuse_pilot/'report.json').read_text())
        if previous['source_sha256'] != report['source_sha256']:
            raise ValueError('Pilot source geometry differs')
    for basin in sorted(frame.Basin):
        atomic_json(out/'progress.json', {'current_basin': basin, 'completed': len(report['basins']),
                                         'errors': len(report['errors']), 'total': len(frame)})
        try:
            geographic = frame[frame.Basin == basin].to_crs(4326)
            geom = geographic.to_crs(5070).geometry.iloc[0]
            old = args.reuse_pilot/f'{basin}-catchment-weights.gpkg' if args.reuse_pilot else None
            if old and old.exists():
                catchments = gpd.read_file(old).to_crs(5070)
                provenance = {'reused': str(old), 'sha256': digest(old)}
            else:
                cache = out/'catchments'/basin
                cache.mkdir(parents=True)
                catchments, pages = fetch_catchments(session, geographic.total_bounds, cache)
                report['download_pages'].extend(pages)
                provenance = {'downloaded_pages': len(pages)}
                catchments.geometry = catchments.geometry.make_valid()
                catchments = catchments.dissolve(by='featureid').reset_index().to_crs(5070)
            intersections = shapely.intersection(catchments.geometry.array, geom)
            areas = shapely.area(intersections)
            keep = areas > 0
            catchments = catchments[keep].copy()
            intersections, areas = intersections[keep], areas[keep]
            catchments['basin_fraction'] = areas/catchments.geometry.area.to_numpy()
            if not np.isfinite(catchments.basin_fraction).all() or (catchments.basin_fraction > 1+1e-8).any():
                raise ValueError('Invalid catchment fractions')
            catchments['basin_fraction'] = catchments.basin_fraction.clip(0, 1)
            matched = catchments.featureid.isin(links).to_numpy()
            matched_union = shapely.union_all(intersections[matched])
            all_union = shapely.union_all(intersections)
            covered = matched_union.area/geom.area
            overlap = max(0., float(areas[matched].sum()-matched_union.area))
            status = 'passes_spatial_screen' if covered >= .99 and overlap/geom.area < 1e-6 else 'needs_review'
            report['basins'][basin] = {
                'status': status, 'basin_area_km2': geom.area/1e6,
                'matched_area_fraction': covered, 'all_catchment_area_fraction': all_union.area/geom.area,
                'uncovered_area_km2': geom.difference(matched_union).area/1e6,
                'overlap_area_km2': overlap/1e6, 'matched_reaches': int(matched.sum()),
                'unmatched_ids': [int(v) for v in catchments.loc[~matched, 'featureid']],
                'fractional_matched_reaches': int(((catchments.basin_fraction < .999999) & matched).sum()),
                'source': provenance}
            catchments['matched_model_reach'] = matched.astype(int)
            catchments.to_file(out/f'{basin}-weights.gpkg', driver='GPKG')
            for row in catchments[matched].itertuples():
                basins.append(basin)
                reach_ids.append(int(row.featureid))
                fractions.append(float(row.basin_fraction))
        except Exception as exc:  # noqa: BLE001 -- record isolated basin failures; exit nonzero after audit
            # Individual API/geometry failures must not hide other basins' coverage.
            report['basins'].pop(basin, None)
            report['errors'][basin] = {'type': type(exc).__name__, 'message': str(exc)}
        atomic_json(out/'report.json', report)
        print(basin, report['basins'].get(basin, report['errors'].get(basin)), flush=True)
    np.savez_compressed(out/'basin_reach_weights_sparse.npz', basin_id=np.asarray(basins),
                        feature_id=np.asarray(reach_ids, dtype=np.int64), fraction=np.asarray(fractions))
    report.update(status='audit_complete_requires_review' if not report['errors'] else 'audit_incomplete_retry_needed',
                  passed_basins=[k for k, v in report['basins'].items() if v['status'] == 'passes_spatial_screen'],
                  review_basins=[k for k, v in report['basins'].items() if v['status'] == 'needs_review'])
    atomic_json(out/'report.json', report)
    if report['errors']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
