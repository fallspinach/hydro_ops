import copy
import csv
import gzip
import io
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from hydro_ops.web import station_usgs as mod
from hydro_ops.web import usgs_publication as production
from hydro_ops.web.globus_transfer import atomic_json, digest
from hydro_ops.web.usgs_contract import (
    columns,
    metadata_evidence,
    qualifier_dictionary,
    qualifiers,
    synthetic_cases,
)


@pytest.fixture
def table():
    station = 'USGS-00123'
    spec = {'parameter_code': '00060', 'statistic_id': '00003', 'unit_of_measure': 'ft^3/s',
            'computation_period_identifier': 'Daily', 'primary': 'Primary'}
    meta = {'provider': 'usgs', 'station_id': station, 'product': 'discharge', 'sensor': '00060',
            'resolution': 'daily', 'units_si': 'm3 s-1', 'auxiliary': {'station.json': {
                'longitude': -120., 'latitude': 38., 'monitoring_location_name': 'Test station',
                'time_zone_abbreviation': 'PST', 'uses_daylight_savings': 'Y',
                'nwm_feature_id': '0123', 'series_metadata': {'primary': spec, 'secondary': dict(spec, primary=None)}}}}
    rows = []
    for sid in ('primary', 'secondary'):
        for index, value in enumerate(('0', '-2', '')):
            rows.append({'observation_id': f'{sid}-{index}', 'monitoring_location_id': station,
                'time_series_id': sid, 'provider_date': f'2024-03-{9+index:02d}',
                'raw_value': value, 'discharge_cfs': value,
                'discharge_m3_s': str(float(value)*mod.FACTOR) if value else '',
                'unit_of_measure': 'ft^3/s', 'approval_status': 'Provisional', 'qualifier': '["ICE"]',
                'last_modified': '2024-04-01T00:00:00Z',
                'value_status': 'numeric_negative' if value == '-2' else 'numeric' if value else 'missing_or_nonnumeric'})
    return SimpleNamespace(rows=rows, metadata=meta)


def test_dates_signed_flow_flags_and_distinct_series(table):
    rows = mod.export_rows(table, 'USGS-00123')
    assert len(rows) == 6
    assert {r['provider_date'] for r in rows} == {'2024-03-09', '2024-03-10', '2024-03-11'}
    assert {r['display_status'] for r in rows} == {'retained', 'negative_retained', 'missing'}
    assert all(r['qualifier'] == '["ICE"]' for r in rows)
    assert rows[0]['discharge_display_m3_s'] == '0.0'
    assert 'timestamp_utc' not in rows[0]
    assert set(columns()) == set(rows[0])
    assert rows[0]['qualifier_codes'] == '["ICE"]'


@pytest.mark.parametrize('field,value', [('provider_date', '2024-03-09T00:00:00Z'),
    ('discharge_m3_s', 'nan'), ('discharge_m3_s', '999'), ('monitoring_location_id', 'USGS-999'),
    ('discharge_m3_s', ''), ('value_status', 'explicit_invalid_qualifier')])
def test_reject_inconsistent_records(table, field, value):
    table.rows[0][field] = value
    with pytest.raises(ValueError):
        mod.export_rows(table, 'USGS-00123')


def test_duplicate_series_day_rejected(table):
    table.rows.append(dict(table.rows[0], observation_id='another-id'))
    with pytest.raises(ValueError, match='Duplicate'):
        mod.export_rows(table, 'USGS-00123')


def test_production_cached_incremental_and_failed_revision(tmp_path, monkeypatch, table):
    base = tmp_path/'observations/processed/stations/v1'
    base.mkdir(parents=True)
    source = base/'station.nc'
    source.write_text('accepted')
    entry = {'provider': 'usgs', 'station_id': 'USGS-00123', 'path': 'station.nc',
             'sha256': digest(source), 'rows': 6}
    atomic_json(base/'catalog.json', {'entries': [entry]})
    config = tmp_path/'config'
    config.mkdir()
    atomic_json(config/'web_globus_observations.json', {
        'destination_root': '/observations', 'public_base_url': 'https://example.org/observations/',
        'destination_collection_id': 'test', 'source_project_root': '/source'})
    calls = []
    def reader(path):
        calls.append(path)
        return copy.deepcopy(table)
    monkeypatch.setattr(mod, 'read_station', reader)
    monkeypatch.setattr(production, 'ProcessPoolExecutor', ThreadPoolExecutor)
    monkeypatch.setattr(production, 'transfer_client', lambda config: nullcontext(None))
    monkeypatch.setattr(production.publication, 'advance', lambda *a, **kw: {'phase': 'published'})
    result = production.run(tmp_path, workers=1, publish=True)
    assert result['status'] == 'published' and result['records'] == 6
    release = tmp_path/result['release']
    doc = production.read(release/'daily/collection.json')
    assert 'pilot' not in doc
    assert production.read(release/'catalog.json')['schema'] == 'hydro-ops-observation-index-v1'
    assert doc['quality']['qualifierDictionary']['ICE']['definitionStatus'] == 'provider-documented'
    assert len(calls) == 1
    assert production.run(tmp_path, workers=1)['status'] == 'unchanged'
    assert len(calls) == 1
    # Catalog/source mismatch during concurrent replacement retains the old export.
    entry['sha256'] = '0'*64
    atomic_json(base/'catalog.json', {'entries': [entry]})
    revised = production.run(tmp_path, workers=1)
    assert revised['result']['warnings'][0]['action'] == 'retained_previous'
    next_release = tmp_path/revised['release']
    asset = doc['assets'][0]['href']
    assert (release/'daily'/asset).stat().st_ino == (next_release/'daily'/asset).stat().st_ino
    assert len(calls) == 1


def test_initial_production_failure_does_not_publish(tmp_path, monkeypatch):
    base = tmp_path/'observations/processed/stations/v1'
    base.mkdir(parents=True)
    atomic_json(base/'catalog.json', {'entries': [{'provider': 'usgs', 'station_id': 'USGS-00123',
                'path': 'absent.nc', 'sha256': '0'*64, 'rows': 1}]})
    (tmp_path/'config').mkdir()
    atomic_json(tmp_path/'config/web_globus_observations.json', {
        'destination_root': '/observations', 'public_base_url': 'https://example.org/observations/'})
    monkeypatch.setattr(production, 'ProcessPoolExecutor', ThreadPoolExecutor)
    with pytest.raises(ValueError, match='Initial export incomplete'):
        production.run(tmp_path, workers=1)
    assert not (tmp_path/'web/status/stations/usgs/pending.json').exists()


@pytest.mark.parametrize('change', [False, True])
def test_build_roundtrip_and_source_race(tmp_path, monkeypatch, table, change):
    table.metadata['auxiliary']['station.json']['series_metadata']['secondary']['web_description'] = 'Surface Velocity'
    base = tmp_path/'observations/processed/stations/v1'
    base.mkdir(parents=True)
    source = base/'station.nc'
    source.write_text('accepted')
    entry = {'provider': 'usgs', 'station_id': 'USGS-00123', 'path': 'station.nc',
             'sha256': digest(source), 'rows': 6}
    atomic_json(base/'catalog.json', {'entries': [entry]})
    def reader(path):
        if change:
            path.write_text('revised')
        return copy.deepcopy(table)
    monkeypatch.setattr(mod, 'read_station', reader)
    out = tmp_path/'web/publications/observations/pilot'
    if change:
        with pytest.raises(ValueError, match='changed'):
            mod.build(tmp_path, out, ['USGS-00123'])
        assert not (out/'acceptance.json').exists()
        return
    result = mod.build(tmp_path, out, ['USGS-00123'])
    assert result['stations'] == 1 and result['series'] == 2 and result['records'] == 6
    doc = json.loads((out/'daily/collection.json').read_text())
    assert [s['id'] for s in doc['series'] if s['defaultForFeature']] == ['primary']
    primary, secondary = doc['series']
    assert primary['shortLabel'] == 'Primary · 2024–2024'
    assert primary['label'].startswith('Daily Q — Primary (')
    assert secondary['label'].startswith('Daily Q — Surface Velocity method (')
    assert secondary['providerDescription'] == 'Surface Velocity'
    assert secondary['providerMetadata']['web_description'] == 'Surface Velocity'
    assert secondary['shortLabel'] == 'Alternative · 2024–2024'
    asset = doc['assets'][0]
    assert asset['seriesIds'] == ['primary', 'secondary']
    assert all('shortLabel' in s and s['providerMetadataFreshness']['retrievedBetween'] is None for s in doc['series'])
    rows = list(csv.DictReader(io.StringIO(gzip.decompress((out/'daily'/asset['href']).read_bytes()).decode())))
    assert rows == mod.export_rows(table, 'USGS-00123')
    for item in json.loads((out/'acceptance.json').read_text())['files']:
        assert digest(out/item['path']) == item['sha256']


@pytest.mark.parametrize('raw,codes,status', [
    ('', [], 'absent'), ('null', [], 'absent'), ('["ICE"]', ['ICE'], 'json'),
    ("['UNAVAIL']", ['UNAVAIL'], 'legacy-python-list'), ('ICE', ['ICE'], 'plain-token'),
    ("['ICE'", [], 'malformed'), ('[1]', [], 'malformed'), ('{}', [], 'malformed'),
    ('["ICE","NEW"]', ['ICE', 'NEW'], 'json'),
])
def test_qualifier_normalization(raw, codes, status):
    assert qualifiers(raw) == (codes, status)


def test_unresolved_policy_and_synthetic_examples():
    dictionary = qualifier_dictionary(['ICE', 'NEW', 'UNAVAIL'])
    assert dictionary['ICE']['definitionStatus'] == 'provider-documented'
    assert dictionary['NEW']['definitionStatus'] == 'unresolved'
    assert not any(v['exclude'] for v in dictionary.values())
    assert all(c['synthetic'] for c in synthetic_cases())


def test_raw_qualifier_and_values_unchanged(table):
    table.rows[0]['qualifier'] = "['ICE']"
    table.rows[1]['qualifier'] = "['BROKEN'"
    rows = mod.export_rows(table, 'USGS-00123')
    assert rows[0]['qualifier'] == "['ICE']" and rows[0]['qualifier_codes'] == '["ICE"]'
    assert rows[1]['qualifier_parse_status'] == 'malformed'
    assert rows[1]['discharge_display_m3_s'] == table.rows[1]['discharge_m3_s']


def test_metadata_retrieval_evidence(tmp_path):
    folder = tmp_path/'observations/static/stations/usgs/inventory'
    folder.mkdir(parents=True)
    atomic_json(folder/'time_series.json', {'time_series': [{'id': 'abc', 'provider_time_series': {'id': 'abc'}}]})
    receipt = {'status': 'passed', 'files_sha256': {'time_series.json': digest(folder/'time_series.json')},
        'sources': [{'url': 'https://api.waterdata.usgs.gov/ogcapi/v1/collections/time-series-metadata/items',
                     'retrieved_utc': '2026-10-28T18:17:00Z'}]}
    atomic_json(folder/'acceptance.json', receipt)
    rows, evidence = metadata_evidence(tmp_path, folder)
    assert rows['abc'] == {'id': 'abc'}
    assert evidence['retrievedBetween'] == ['2026-10-28T18:17:00Z']*2
    atomic_json(folder/'time_series.json', {'time_series': []})
    with pytest.raises(ValueError, match='Unaccepted'):
        metadata_evidence(tmp_path, folder)
