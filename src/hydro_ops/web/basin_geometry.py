"""Optional station display anchors and lazy polygons for basin time series."""
import csv
import json
import math
import re
from pathlib import Path

from .globus_transfer import digest


def station_features(rows, basin_ids):
    groups = {}
    for row in rows:
        key = row['ID'].strip()
        groups.setdefault(key, []).append(row)
    features = []
    for key in sorted(set(groups) & set(basin_ids)):
        records = groups[key]
        locations = {(float(r['Longitude']), float(r['Latitude']), r['ReachID'].strip()) for r in records}
        if len(locations) != 1:
            raise ValueError(f'Conflicting station coordinates/reach IDs: {key}')
        lon, lat, reach = locations.pop()
        if not (math.isfinite(lon) and math.isfinite(lat) and -180 <= lon <= 180 and -90 <= lat <= 90):
            raise ValueError(f'Invalid station coordinate: {key}')
        names = list(dict.fromkeys(r['Location'].strip() for r in records))
        features.append({'type': 'Feature', 'id': key,
            'properties': {'Basin': key, 'station_id': key, 'name': names[0], 'providerNames': names,
                           'river': records[0]['River'], 'reach_id': reach,
                           'geometryRole': 'provider_forecast_point'},
            'geometry': {'type': 'Point', 'coordinates': [lon, lat]}})
    return {'type': 'FeatureCollection', 'features': features}, {
        'input_rows': sum(map(len, groups.values())), 'unique_source_ids': len(groups),
        'matched': len(features), 'missing_station_ids': sorted(set(basin_ids)-set(groups)),
        'excluded_station_ids': sorted(set(groups)-set(basin_ids)),
        'duplicate_rows_consolidated': sum(len(v)-1 for v in groups.values())}


def write_geometries(publication, station_csv):
    """Add geometry references without changing any time-series value or polygon."""
    publication, station_csv = Path(publication), Path(station_csv)
    polygons = json.loads((publication/'features.geojson').read_text())['features']
    ids = [f['properties']['Basin'] for f in polygons]
    if len(set(ids)) != len(ids) or any(not re.fullmatch(r'[A-Za-z0-9_-]+', k) for k in ids):
        raise ValueError('Duplicate/unsafe basin geometry IDs')
    with station_csv.open(newline='', encoding='utf-8-sig') as stream:
        points, report = station_features(csv.DictReader(stream), ids)

    def write(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, separators=(',', ':'), ensure_ascii=False, allow_nan=False)+'\n')

    write(publication/'stations.geojson', points)
    index = {}
    for feature in polygons:
        key = feature['properties']['Basin']
        path = publication/'basins'/f'{key}.geojson'
        write(path, {'type': 'FeatureCollection', 'features': [feature]})
        index[key] = {'href': f'basins/{key}.geojson', 'sha256': digest(path), 'bytes': path.stat().st_size}
    write(publication/'basin-geometries.json', {'featureIdField': 'Basin', 'features': index})
    common = {'crs': 'OGC:CRS84', 'coordinateOrder': 'longitude,latitude',
              'featureIdField': 'Basin', 'featureIdType': 'string'}
    for resolution in ('hourly', 'daily', 'monthly'):
        path = publication/resolution/'collection.json'
        doc = json.loads(path.read_text())
        doc['additionalGeometries'] = {
            'stationPoints': {**common, 'href': '../stations.geojson', 'geometryType': 'Point',
                'role': 'display_anchor', 'featureCount': len(points['features']),
                'sha256': digest(publication/'stations.geojson'),
                'bytes': (publication/'stations.geojson').stat().st_size,
                'datasetVersion': digest(publication/'stations.geojson'),
                'missingFeatureIds': report['missing_station_ids'],
                'source': {'url': 'https://cw3e.ucsd.edu/hydro/cnrfc/csv/fcst_points.csv',
                           'sha256': digest(station_csv)},
                'interpretation': 'Provider forecast locations joined by exact ID; not polygon centroids. Basin time series remain area statistics/local runoff, not point observations or routed outlet discharge.'},
            'basinPolygons': {**common, 'hrefTemplate': '../basins/{featureId}.geojson',
                'indexHref': '../basin-geometries.json', 'featureCount': len(ids),
                'role': 'spatial_support', 'loadPolicy': 'on-demand',
                'datasetVersion': digest(publication/'basin-geometries.json')}}
        write(path, doc)
    report.update(status='passed', polygon_count=len(ids), station_bytes=(publication/'stations.geojson').stat().st_size,
                  polygon_bytes_total=sum(v['bytes'] for v in index.values()))
    write(publication/'geometry-review.json', report)
    return report
