"""Read-only USGS daily discharge web pilot; preserve native dates and series."""
import csv
import gzip
import io
import json
import math
import re
from collections import Counter
from datetime import UTC, date, datetime
from itertools import pairwise
from pathlib import Path

from hydro_ops.observations.station_store import read_station

from .globus_transfer import atomic_json, digest
from .station_gzip import inventory
from .station_pilot import collection_index
from .usgs_contract import (
    REUSE,
    SCHEMA,
    columns,
    metadata_evidence,
    qualifier_dictionary,
    qualifiers,
    synthetic_cases,
)

FACTOR = .028316846592
VERSION = 'hydro-ops-usgs-daily-pilot-v3'


def export_rows(table, station):
    meta = table.metadata
    if (meta['provider'], meta['station_id'], meta['product'], meta['sensor'], meta['resolution'], meta['units_si']) != (
            'usgs', station, 'discharge', '00060', 'daily', 'm3 s-1'):
        raise ValueError('Unexpected station identity')
    series = meta['auxiliary']['station.json']['series_metadata']
    rows, seen, observations = [], set(), set()
    for row in table.rows:
        spec = series[row['time_series_id']]
        if (spec['parameter_code'], spec['statistic_id'], spec['unit_of_measure']) != ('00060', '00003', 'ft^3/s'):
            raise ValueError('Not daily mean discharge')
        if spec.get('computation_period_identifier') != 'Daily':
            raise ValueError('Not a daily series')
        day = date.fromisoformat(row['provider_date'])
        if day.isoformat() != row['provider_date'] or row['monitoring_location_id'] != station or row['unit_of_measure'] != 'ft^3/s':
            raise ValueError('Invalid date/station/units')
        key = row['time_series_id'], row['provider_date']
        if key in seen or not row['observation_id'] or row['observation_id'] in observations:
            raise ValueError('Duplicate observation or series/date')
        seen.add(key)
        observations.add(row['observation_id'])
        value, native = row['discharge_m3_s'], row['discharge_cfs']
        if value:
            number = float(value)
            if (row['value_status'] not in ('numeric', 'numeric_negative') or not math.isfinite(number)
                    or not math.isclose(number, float(native)*FACTOR, rel_tol=1e-12, abs_tol=1e-12)):
                raise ValueError('Invalid normalized discharge')
            status = 'negative_retained' if number < 0 else 'retained'
        else:
            if native or row['value_status'] not in ('missing_or_nonnumeric', 'explicit_invalid_qualifier'):
                raise ValueError('Contradictory missing discharge')
            status = 'invalid_qualifier' if row['value_status'] == 'explicit_invalid_qualifier' else 'missing'
        codes, parsing = qualifiers(row['qualifier'])
        rows.append(dict(row, discharge_display_m3_s=value, display_status=status,
                         qualifier_codes=json.dumps(codes, separators=(',', ':')), qualifier_parse_status=parsing))
    return sorted(rows, key=lambda r: (r['time_series_id'], r['provider_date']))


def build(root, output, stations, metadata_inventory=None, *, pinned_entries=None, pinned_sources=None, pinned_metadata=None):
    root, output = Path(root).resolve(), Path(output).resolve()
    output.relative_to(root/'web/publications/observations')
    if not stations or len(set(stations)) != len(stations) or any(not re.fullmatch(r'USGS-\d+', s) for s in stations):
        raise ValueError('Explicit unique string USGS station IDs required')
    base = root/'observations/processed/stations/v1'
    metadata_rows, evidence = pinned_metadata if pinned_metadata is not None else metadata_evidence(root, metadata_inventory)
    catalog = ({'entries': pinned_entries} if pinned_entries is not None else
               json.loads((base/'catalog.json').read_text()))
    entries = [e for e in catalog['entries'] if e['provider'] == 'usgs' and e['station_id'] in stations]
    if len(entries) != len(stations) or {e['station_id'] for e in entries} != set(stations):
        raise ValueError('Missing or duplicate station archive')
    output.mkdir(parents=True, exist_ok=False)
    folder = output/'daily'
    folder.mkdir()
    assets, features, series, sources, cases = [], [], [], [], {}
    encountered, parsing_counts, selections, gap_examples = set(), Counter(), [], []
    total, uncompressed = 0, 0
    for entry in sorted(entries, key=lambda e: e['station_id']):
        station = entry['station_id']
        canonical_source = (base/entry['path']).resolve()
        canonical_source.relative_to(base)
        source = Path(pinned_sources[entry['path']]) if pinned_sources is not None else canonical_source
        if digest(source) != entry['sha256']:
            raise ValueError('Source/catalog checksum mismatch')
        table = read_station(source)
        rows = export_rows(table, station)
        if rows and set(rows[0]) != set(columns()):
            raise ValueError('Incomplete CSV column dictionary')
        for row in rows:
            encountered.update(json.loads(row['qualifier_codes']))
            parsing_counts[row['qualifier_parse_status']] += 1
        if not rows or len(rows) != entry['rows']:
            raise ValueError('Empty or incomplete station history')
        meta = table.metadata['auxiliary']['station.json']
        lon, lat = meta['longitude'], meta['latitude']
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            raise ValueError('Invalid station coordinates')
        properties = {k: meta.get(k) for k in ('time_zone_abbreviation', 'uses_daylight_savings',
            'time_zone_definition', 'time_zone_issue', 'site_type', 'nwm_feature_id', 'reporting_domains')}
        properties.update(station_id=station, name=meta['monitoring_location_name'],
                          metadataUrl='https://waterdata.usgs.gov/monitoring-location/'+station+'/')
        features.append({'type': 'Feature', 'id': station,
                         'geometry': {'type': 'Point', 'coordinates': [lon, lat]}, 'properties': properties})
        text = io.StringIO(newline='')
        writer = csv.DictWriter(text, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
        raw = text.getvalue().encode('utf-8')
        relative = f'data/{station}/history.csv.gz'
        target = folder/relative
        target.parent.mkdir(parents=True)
        target.write_bytes(gzip.compress(raw, compresslevel=6, mtime=0))
        if list(csv.DictReader(io.StringIO(gzip.decompress(target.read_bytes()).decode(), newline=''))) != rows:
            raise ValueError('Lossless gzip CSV verification failed')
        ids = sorted({r['time_series_id'] for r in rows})
        primary = [s for s in ids if meta['series_metadata'][s].get('primary') == 'Primary']
        default = primary[0] if len(primary) == 1 else None
        if len(ids) > 1:
            selections.append({'featureId': station, 'asset': relative, 'availableSeriesIds': ids,
                'expectedDefault': default, 'explicitSelectionRequired': default is None,
                'rule': 'Filter time_series_id before validation; never select first array element implicitly'})
        for sid in ids:
            group = [r for r in rows if r['time_series_id'] == sid]
            gaps = sum((date.fromisoformat(b['provider_date'])-date.fromisoformat(a['provider_date'])).days > 1
                       for a, b in pairwise(group))
            spec = meta['series_metadata'][sid]
            role = 'Primary' if spec.get('primary') == 'Primary' else 'Alternative'
            provider_description = spec.get('web_description') or spec.get('sublocation_identifier')
            description = provider_description or role
            if description == 'Surface Velocity':
                description = 'Surface Velocity method'
            label = f'Daily Q — {description} ({group[0]["provider_date"]}–{group[-1]["provider_date"]})'
            freshness = evidence if metadata_rows.get(sid) == spec else {
                'status': 'retrieval-time-unverified', 'retrievedBetween': None,
                'reason': 'No exact accepted inventory match; not inferred from file mtime or last_modified'}
            for a, b in pairwise(group):
                if (date.fromisoformat(b['provider_date'])-date.fromisoformat(a['provider_date'])).days > 1:
                    gap_examples.append({'asset': relative, 'seriesId': sid, 'precedingDate': a['provider_date'],
                        'followingDate': b['provider_date'], 'expected': {'breakLine': True, 'zeroFill': False}})
                    break
            series.append({'id': sid, 'featureId': station, 'variable': 'discharge', 'resolution': 'daily',
                'label': label, 'shortLabel': f'{role} · {group[0]["provider_date"][:4]}–{group[-1]["provider_date"][:4]}',
                'providerDescription': provider_description,
                'defaultForFeature': sid == default, 'providerMetadata': spec,
                'providerMetadataFreshness': freshness,
                'coverageMeaning': 'Actual published rows; providerMetadata.begin/end are a separate, possibly older snapshot',
                'rowFilter': {'column': 'time_series_id', 'equals': sid},
                'coverage': {'firstDate': group[0]['provider_date'], 'lastDate': group[-1]['provider_date'],
                             'rows': len(group), 'gapCount': gaps}})
        assets.append({'id': station+'-daily', 'href': relative, 'featureId': station, 'seriesIds': ids,
            'variables': ['discharge'], 'mediaType': 'text/csv', 'fileCompression': 'gzip', 'layout': 'long',
            'featureIdLocation': 'column:monitoring_location_id', 'seriesIdLocation': 'column:time_series_id',
            'partition': {'kind': 'full-station-history'}, 'sha256': digest(target), 'bytes': target.stat().st_size,
            'coverage': {'rows': len(rows), 'firstDate': min(r['provider_date'] for r in rows),
                'lastDate': max(r['provider_date'] for r in rows),
                'displayStatusCounts': dict(Counter(r['display_status'] for r in rows)),
                'approvalStatusCounts': dict(Counter(r['approval_status'] for r in rows))}})
        for row in rows:
            tags = [row['display_status'], 'approval:'+row['approval_status']]
            if row['discharge_display_m3_s'] and float(row['discharge_display_m3_s']) == 0:
                tags.append('zero')
            if row['qualifier']:
                tags.append('qualified')
            for tag in tags:
                cases.setdefault(tag, {'asset': relative, 'record': row,
                    'expectedPlot': {'dateLabel': row['provider_date'], 'seriesId': row['time_series_id'],
                        'valueSI': float(row['discharge_display_m3_s']) if row['discharge_display_m3_s'] else None}})
        sources.append({'path': str(canonical_source.relative_to(root)), 'sha256': entry['sha256'], 'rows': len(rows),
                        'downloadable': False, 'scope': 'Exact accepted local station snapshot; not a guarantee of latest remote data'})
        if digest(source) != entry['sha256']:
            raise ValueError('Source changed during export')
        total += len(rows)
        uncompressed += len(raw)
    revision = output.name+':daily'
    doc = {'convention': 'hydromet-feature-timeseries-proposal', 'conventionVersion': '0.1-draft',
        'id': 'hydro-ops-usgs-discharge-daily', 'title': 'USGS Daily Streamflow', 'pilot': True,
        'description': 'Observed daily mean discharge; not naturalized flow. Regulation and diversions may affect observations.',
        'type': 'feature-associated-time-series', 'releaseId': output.name, 'revision': revision,
        'createdAt': datetime.now(UTC).isoformat(), 'processingVersion': VERSION,
        'producer': {'name': 'CW3E Hydro Ops', 'contact': 'https://github.com/fallspinach/hydro_ops/issues',
                     'contactPurpose': 'Publication/data-processing issue reports; do not submit private information'},
        'attribution': 'U.S. Geological Survey', 'reuseTerms': {'status': 'provider-policy-verified',
            'statement': 'USGS-authored/produced data are U.S. public domain; credit USGS. Third-party material exceptions still apply.',
            'source': REUSE, 'scope': 'USGS source data; no license inferred for third-party material or software',
            'provisionalStatement': 'https://waterdata.usgs.gov/provisional-data-statement/'},
        'source': {'kind': 'observation', 'provider': 'USGS', 'parameterCode': '00060', 'statisticCode': '00003'},
        'geometry': {'href': 'features.geojson', 'crs': 'OGC:CRS84', 'coordinateOrder': 'longitude,latitude',
            'featureIdField': 'station_id', 'featureIdType': 'string', 'datasetVersion': revision},
        'featureAttributes': {'station_id': {'type': 'string'}, 'name': {'type': 'string'},
            'nwm_feature_id': {'type': 'string', 'meaning': 'Retained supplied NWM reach mapping; not newly validated'},
            'time_zone_definition': {'type': 'object', 'meaning': 'Provider time-zone catalog, not inferred historical UTC bounds'}},
        'variables': {'discharge': {'label': 'Daily Mean Streamflow', 'shortLabel': 'Daily Q',
            'quantity': 'volume_flow_rate', 'unit': 'm3 s-1', 'nativeUnit': 'ft^3/s',
            'column': 'discharge_display_m3_s', 'authoritativePlotColumn': 'discharge_display_m3_s',
            'rawNormalizedColumn': 'discharge_m3_s', 'nativeValueColumn': 'discharge_cfs', 'nativeToSI': FACTOR,
            'packing': {'scale': 1, 'offset': 0}, 'validationAlreadyApplied': True,
            'temporalStatistic': 'Provider daily mean, statistic 00003', 'spatialSupport': 'Discharge at monitoring location',
            'validRange': {'minimum': None, 'maximum': None, 'unit': 'm3 s-1', 'stage': 'decoded-physical-value',
                'onViolation': 'reject-nonfinite', 'rationale': 'Signed discharge can represent reverse flow; no universal upper cutoff'},
            'missingTokens': [''], 'qualityColumn': 'display_status'}},
        'time': {'column': 'provider_date', 'plotColumn': 'provider_date', 'format': 'YYYY-MM-DD',
            'calendar': 'gregorian', 'expectedCadence': 'P1D', 'zone': 'per-feature provider station metadata',
            'meaning': 'Native provider daily date label, not a UTC instant', 'aggregation': 'none; retain provider daily means',
            'displayCalendarDatePolicy': 'Preserve date label; never shift to browser-local or UTC date',
            'intervalUsePolicy': 'UTC interval bounds and historical DST alignment unverified; do not infer them',
            'timezoneFeatureProperties': ['time_zone_abbreviation', 'uses_daylight_savings', 'time_zone_definition'],
            'lastModifiedColumn': 'last_modified', 'lastModifiedMeaning': 'Provider record refresh time, not necessarily a value revision'},
        'csv': {'textEncoding': 'UTF-8', 'delimiter': ',', 'quoteCharacter': '"', 'header': True,
            'columns': columns(),
            'missingTokens': [''], 'recordKey': ['monitoring_location_id', 'time_series_id', 'provider_date'],
            'rowOrder': 'time_series_id then provider_date', 'duplicateRecords': 'reject', 'connectAcrossMissing': False,
            'absentPeriodPolicy': {'action': 'Insert presentation-only gaps within each series; never zero-fill'}},
        'quality': {'sourceStatusColumn': 'value_status', 'providerColumn': 'qualifier_codes',
            'rawProviderColumn': 'qualifier', 'qualifierParseStatusColumn': 'qualifier_parse_status', 'approvalColumn': 'approval_status',
            'approvalPolicy': 'Retain approved and provisional values; provisional values remain subject to revision',
            'qualifierEncoding': 'qualifier_codes is always a JSON array of strings; qualifier preserves the exact archive text',
            'qualifierDictionary': qualifier_dictionary(encountered),
            'qualifierCombinationPolicy': 'Retain ordered component codes; display all; no combined exclusion inferred',
            'unknownQualifierPolicy': 'Show unresolved code, preserve value and raw text; not proof of good quality',
            'malformedQualifierPolicy': 'Show parse warning; [] does not mean unqualified. Never discard raw text or mask solely for parse failure.',
            'approvalStatusDictionary': {'Approved': {'description': 'Provider processing review completed', 'exclude': False},
                'Provisional': {'description': 'Subject to provider review and revision', 'exclude': False}},
            'approvalStatusSource': SCHEMA, 'unknownApprovalPolicy': 'Retain and label unrecognized; never imply approved',
            'sourceValueStatusDictionary': {s: {'description': desc, 'exclude': excluded} for s, desc, excluded in [
                ('numeric', 'Finite archive-normalized value', False), ('numeric_negative', 'Finite signed negative value', False),
                ('missing_or_nonnumeric', 'No usable numeric source value', True),
                ('explicit_invalid_qualifier', 'Archive masked an explicit INVALID/MISSING/REJECTED qualifier', True)]},
            'qualifierPolicy': 'Preserve all qualifiers; archive masks explicit INVALID/MISSING/REJECTED. Do not infer other exclusions.',
            'displayStatusDictionary': {s: {'exclude': s in ('missing', 'invalid_qualifier'), 'description': {
                'retained': 'Finite value retained, including zero', 'negative_retained': 'Signed negative flow retained',
                'missing': 'Missing/nonnumeric value; do not plot', 'invalid_qualifier': 'Explicitly invalid source; do not plot'}[s]} for s in
                ('retained', 'negative_retained', 'missing', 'invalid_qualifier')},
            'unknownDisplayStatus': 'reject-record-and-report-contract-error', 'interpolation': 'none'},
        'series': series, 'seriesKey': ['monitoring_location_id', 'time_series_id'],
        'seriesKeyBindings': {'monitoring_location_id': {'column': 'monitoring_location_id', 'matchesSeriesField': 'featureId'},
                              'time_series_id': {'column': 'time_series_id', 'matchesSeriesField': 'id'}},
        'seriesSelectionPolicy': 'Default only a unique returned primary series; otherwise require explicit selection. Never splice or average series.',
        'assets': assets, 'provenance': {'pathRoot': 'hydro-ops-project-root', 'downloadable': False, 'stationSources': sources},
        'publication': {'assetPartitioning': 'full-station-history', 'deploymentOrder': 'Data then metadata then catalog',
            'updatePolicy': 'Local pilot only; no remote publication or cron changes',
            'plannedProductionPolicy': {'status': 'planned-not-enabled',
                'refresh': 'After daily CNRFC/UCRB acquisition and weekly remainder acquisition',
                'overwrite': 'Replace accepted changed station histories in place, then metadata; retain failed stations with stale status',
                'retention': 'No historical release copies required online; local accepted receipts retained',
                'cache': 'Readers revalidate catalog/metadata and key asset caches by SHA-256; do not assume stable URLs are immutable',
                'serverCacheHeaders': 'Not configured or verified; validate during hosted testing'}}}
    atomic_json(folder/'collection.json', doc)
    atomic_json(folder/'features.geojson', {'type': 'FeatureCollection', 'features': features})
    atomic_json(folder/'reference-records.json', {'realRecords': cases, 'multiSeriesCases': selections,
        'absentDayCases': gap_examples, 'syntheticCases': synthetic_cases()})
    (folder/'README.txt').write_text('USGS daily mean discharge pilot. Decompress each .csv.gz before parsing.\n'
        'Plot discharge_display_m3_s against provider_date, filtering time_series_id before drawing any line.\n'
        'Dates are provider calendar labels, not UTC instants. Preserve flags, gaps and signed flows.\n'
        'One history per station; multiple series are separate traces, never combined.\n'
        'qualifier is raw archive text; qualifier_codes is a JSON array, with qualifier_parse_status warnings.\n'
        'series.coverage describes published data, independently of older provider metadata endpoints.\n')
    current = {e['path']: e for e in (pinned_entries if pinned_entries is not None else
                                    json.loads((base/'catalog.json').read_text())['entries'])}
    if any(current.get(e['path'], {}).get('sha256') != e['sha256'] or
           digest(Path(pinned_sources[e['path']]) if pinned_sources is not None else base/e['path']) != e['sha256']
           for e in entries):
        raise ValueError('Selected archive changed before acceptance')
    if metadata_inventory is not None and metadata_evidence(root, metadata_inventory)[1] != evidence:
        raise ValueError('Metadata inventory changed during export')
    result = {'status': 'passed', 'stations': len(entries), 'series': len(series), 'assets': len(assets), 'records': total,
        'gzipBytes': sum(a['bytes'] for a in assets), 'uncompressedCsvBytes': uncompressed,
        'scope': 'Local export fidelity; browser and remote verification not yet performed', 'referenceCases': sorted(cases),
        'qualifierParsingCounts': dict(parsing_counts), 'metadataRetrievalVerifiedSeries': sum(
            s['providerMetadataFreshness']['status'] == 'accepted-inventory-snapshot' for s in series)}
    atomic_json(folder/'acceptance.json', dict(result, files=inventory(folder)))
    layer = {'id': doc['id'], 'title': doc['title'], 'href': 'daily/collection.json', 'revision': revision,
             'resolution': 'daily', 'stations': len(entries), 'assets': len(assets), 'records': total}
    atomic_json(output/'catalog.json', collection_index(output.name, [layer], False))
    atomic_json(output/'acceptance.json', dict(result, files=inventory(output)))
    return result
