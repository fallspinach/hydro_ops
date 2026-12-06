import json

import pytest

from hydro_ops.web.basin_geometry import station_features, write_geometries


def row(key='A', lon='-120'):
    return {'ID': key, 'Latitude': '38', 'Longitude': lon, 'ReachID': '123',
            'Location': 'Station', 'River': 'River'}


def test_station_join_deduplicates_without_inventing_missing_points():
    points, report = station_features([row(), row(), row('EXTRA')], ['A', 'B'])
    assert len(points['features']) == 1
    assert points['features'][0]['geometry']['coordinates'] == [-120, 38]
    assert report['missing_station_ids'] == ['B']
    assert report['excluded_station_ids'] == ['EXTRA']
    assert report['duplicate_rows_consolidated'] == 1
    with pytest.raises(ValueError, match='Conflicting'):
        station_features([row(), row(lon='-121')], ['A'])
    with pytest.raises(ValueError, match='Invalid'):
        station_features([row(lon='nan')], ['A'])


def test_supplement_preserves_polygon_and_series_metadata(tmp_path):
    feature = {'type': 'Feature', 'properties': {'Basin': 'A'},
               'geometry': {'type': 'Polygon', 'coordinates': [[[0, 0], [1, 0], [1, 1], [0, 0]]]}}
    original = json.dumps({'type': 'FeatureCollection', 'features': [feature]})
    (tmp_path/'features.geojson').write_text(original)
    for resolution in ('hourly', 'daily', 'monthly'):
        (tmp_path/resolution).mkdir()
        (tmp_path/resolution/'collection.json').write_text(json.dumps({'geometry': {'href': '../features.geojson'}, 'assets': [1]}))
    csv = tmp_path/'stations.csv'
    csv.write_text('ID,Longitude,Latitude,ReachID,Location,River\nA,-120,38,123,Station,River\n')
    report = write_geometries(tmp_path, csv)
    assert report['matched'] == 1
    assert (tmp_path/'features.geojson').read_text() == original
    assert json.loads((tmp_path/'basins/A.geojson').read_text())['features'] == [feature]
    doc = json.loads((tmp_path/'daily/collection.json').read_text())
    assert doc['assets'] == [1] and doc['geometry']['href'] == '../features.geojson'
    assert doc['additionalGeometries']['stationPoints']['featureIdField'] == 'Basin'
