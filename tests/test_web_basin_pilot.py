import numpy as np
import pytest

from hydro_ops.web.basin_pilot import (
    FLOW,
    GRID,
    join_streams,
    number,
    publication_windows,
    read_part,
    reader_examples,
    validate_values,
    variables,
)


def test_numbers():
    assert number(0) == '0.0000'
    assert number(np.nan) == ''
    assert number(-2.123456) == '-2.1235'


def test_stream_join():
    a = {'interval_start': '2026-04-16', 'interval_end': '2026-04-17', 'stream': 'retro'}
    b = {'interval_start': '2026-04-17', 'interval_end': '2026-04-18', 'stream': 'nrt'}
    assert join_streams([[b], [a]]) == [a, b]
    with pytest.raises(ValueError, match='Overlapping'):
        join_streams([[a], [a]])


def test_contract():
    assert list(variables('hourly')) == GRID[:2] + FLOW
    assert variables('hourly')['precipitation_mm']['displayMeaning'].startswith('mm per hour;')
    assert variables('hourly')['temperature_K']['aggregation']['requiredSamples'] == '1 hourly record'
    assert 'total_local_inflow' not in variables('daily')
    assert variables('monthly')['precipitation_mm']['temporalStatistic'] == 'interval accumulation'
    assert variables('daily')['temperature_K']['unit'] == 'K'
    assert variables('daily')['temperature_K']['validRange']['includeMinimum'] is False
    assert variables('daily')['precipitation_mm']['aggregation']['minimumFiniteAreaFraction'] == .99


@pytest.mark.parametrize('field', ['precipitation_mm', 'soil_water_mm', 'swe_mm', *FLOW])
def test_validity(field):
    validate_values(field, np.array([0., 1.]))
    for bad in [-1., np.nan, np.inf]:
        with pytest.raises(ValueError):
            validate_values(field, np.array([bad]))


def test_temperature_and_reader_examples():
    with pytest.raises(ValueError):
        validate_values('temperature_K', np.array([0.]))
    validate_values('temperature_K', np.array([273.15]))
    examples = reader_examples()
    assert examples['conversions'][0]['native'] - 273.15 == examples['conversions'][0]['expected']['degC']
    assert examples['conversions'][1]['native'] / 25.4 == examples['conversions'][1]['expected']['in']
    assert examples['midnight']['dailyInterval'][1] == examples['midnight']['sourceIntervalEnd']


def test_selected_hourly_reads(tmp_path):
    from netCDF4 import Dataset

    path = tmp_path/'basin_local_inflow.hourly.nc'
    with Dataset(path, 'w') as ds:
        ds.createDimension('time', 2)
        ds.createDimension('basin', 2)
        ds.createDimension('nv', 2)
        ids = ds.createVariable('basin_id', str, ('basin',))
        ids[:] = np.array(['A', 'B'], dtype=object)
        time = ds.createVariable('time', 'f8', ('time',))
        time.units = 'seconds since 2026-01-01'
        time[:] = [1800, 5400]
        ds.createVariable('time_bounds', 'f8', ('time', 'nv'))[:] = [[0, 3600], [3600, 7200]]
        for field, value in zip(FLOW, [1, 2, 3]):
            var = ds.createVariable(field, 'f4', ('time', 'basin'))
            var.units = 'm3 s-1'
            var[:] = value
        ds.createVariable('mapped_area_fraction', 'f8', ('basin',))[:] = [.8, .9]
    import shutil
    shutil.copyfile(path, tmp_path/'basin_forcing.hourly.nc')
    with Dataset(tmp_path/'basin_forcing.hourly.nc', 'a') as ds:
        for field, unit, value in [('precipitation_mm', 'mm', 2), ('temperature_K', 'K', 280)]:
            var = ds.createVariable(field, 'f4', ('time', 'basin'))
            var.units = unit
            var[:] = value
    rows, coverage = read_part(tmp_path, 'nrt', 'hourly', ['B'], '2026-01-01T01:00:00Z', '2026-01-01T02:00:00Z')
    assert coverage.tolist() == [.9]
    assert len(rows['B']) == 1
    assert rows['B'][0]['total_local_inflow_unscaled'] == '3.0000'
    assert rows['B'][0]['interval_end'] == '2026-01-01T02:00:00Z'
    assert rows['B'][0]['temperature_K'] == '280.0000'
    assert rows['B'][0]['precipitation_mm'] == '2.0000'


def test_publication_windows():
    windows = publication_windows(end='2026-11-16')
    assert windows['hourly'] == ('2025-10-01T00:00:00Z', '2026-11-17T00:00:00Z')
    assert windows['daily'][0] == '2015-10-01T00:00:00Z'
    assert windows['monthly'][0] == ''
    assert len(set(publication_windows('2020-01-01').values())) == 1
    with pytest.raises(ValueError, match='Reversed'):
        publication_windows('2027-01-01')


def test_reader_handoff_tracks_current_archive():
    from hydro_ops.web.basin_pilot import reader_examples
    assert reader_examples('2026-04-18T00:00:00Z')['streamHandoff']['boundary'] == '2026-04-18T00:00:00Z'


def test_operational_metadata_retains_reader_contract(tmp_path):
    import json

    from hydro_ops.web.basin_pilot import operational_metadata
    for resolution in ('hourly', 'daily', 'monthly'):
        p = tmp_path/resolution
        p.mkdir()
        (p/'collection.json').write_text(json.dumps({'id': resolution, 'pilot': True,
            'publication': {}, 'geometry': {'href': '../features.geojson'}, 'assets': [{'id': 'A'}]}))
    (tmp_path/'catalog.json').write_text(json.dumps({'schema': 'hydro-ops-feature-timeseries-pilot-index-v1',
        'pilot': True, 'layers': [{'resolution': 'daily', 'href': 'daily/collection.json'}]}))
    (tmp_path/'README.txt').write_text('CNRFC combined basin pilot.')
    operational_metadata(tmp_path)
    catalog = json.loads((tmp_path/'catalog.json').read_text())
    assert catalog['pilot'] is False
    assert catalog['schema'] == 'hydro-ops-feature-timeseries-pilot-index-v1'
    assert catalog['layers'][0]['href'] == 'daily/collection.json'
    doc = json.loads((tmp_path/'daily/collection.json').read_text())
    assert doc['assets'] == [{'id': 'A'}]
    assert doc['geometry']['href'] == '../features.geojson'
    assert doc['publication']['status'] == 'operational'
