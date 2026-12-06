"""Read-only, audited basin polygon/time-series pilot from accepted snapshots."""
import csv
import gzip
import io
import json
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path

import numpy as np
from netCDF4 import Dataset, num2date

from .globus_transfer import atomic_json, digest
from .station_gzip import inventory

GRID = ['precipitation_mm', 'temperature_K', 'soil_water_mm', 'swe_mm']
FLOW = ['surface_local_inflow_unscaled', 'groundwater_local_inflow_unscaled',
        'total_local_inflow_unscaled']
DEFAULT_BASINS = ['FOLC1', 'ZNRC1', 'WWHN2', 'FTCN2', 'MMCC1', 'PITC1', 'LRRC1', 'TBDN2', 'EWSN2']
DEFAULT_STARTS = {'hourly': '2025-10-01', 'daily': '2015-10-01', 'monthly': None}


def publication_windows(start=None, end='2026-11-16'):
    end_stamp = iso(datetime.fromisoformat(end) + timedelta(days=1))
    windows = {}
    for resolution, default in DEFAULT_STARTS.items():
        first = start or default
        lower = iso(datetime.fromisoformat(first)) if first else ''
        if lower >= end_stamp:
            raise ValueError('Reversed date range')
        windows[resolution] = (lower, end_stamp)
    return windows


def iso(value):
    return value.strftime('%Y-%m-%dT%H:%M:%SZ')


def number(value):
    return '' if not np.isfinite(value) else f'{value:.4f}'


def validate_values(field, values):
    """Fail closed without clipping or modifying authoritative source values."""
    if not np.isfinite(values).all():
        raise ValueError(f'{field}: missing/nonfinite source value; release rejected, source retained')
    invalid = values <= 0 if field == 'temperature_K' else values < 0
    if np.any(invalid):
        raise ValueError(f'{field}: below physical lower bound; release rejected, source retained')


def reader_examples(handoff='2026-04-17T00:00:00Z'):
    return {
        'kind': 'synthetic-reader-tests-not-observations',
        'conversions': [
            {'variable': 'temperature_K', 'native': 273.15, 'expected': {'degC': 0, 'degF': 32}},
            {'variable': 'precipitation_mm', 'native': 25.4, 'expected': {'in': 1}},
            {'variable': 'soil_water_mm', 'native': 254, 'expected': {'in': 10}},
            {'variable': 'swe_mm', 'native': 25.4, 'expected': {'in': 1}},
            {'variable': 'total_local_inflow_unscaled', 'native': 1, 'expected': {'ft3/s': 35.3146667215}}],
        'validity': [
            {'column': 'precipitation_mm', 'token': '0.0000', 'expectedValue': 0, 'status': 'valid'},
            {'column': 'swe_mm', 'token': '', 'expectedValue': None, 'status': 'missing', 'breakLine': True},
            {'column': 'soil_water_mm', 'token': '-1', 'expectedValue': None, 'status': 'invalid-negative', 'breakLine': True},
            {'column': 'temperature_K', 'token': '0', 'expectedValue': None, 'status': 'invalid-nonpositive', 'breakLine': True},
            {'column': 'total_local_inflow_unscaled', 'token': '-1', 'expectedValue': None, 'status': 'invalid-negative-local-inflow', 'breakLine': True}],
        'invalidProducerPolicy': 'Reject release; preserve source NetCDF and diagnostic reason; never emit invalid value as zero',
        'midnight': {'sourceIntervalEnd': '2026-04-17T00:00:00Z',
                     'hourlyInterval': ['2026-04-16T23:00:00Z', '2026-04-17T00:00:00Z'],
                     'dailyInterval': ['2026-04-16T00:00:00Z', '2026-04-17T00:00:00Z'],
                     'expectedDailyLabel': '2026-04-16', 'stream': 'retro'},
        'monthlyGap': {'precedingEnd': '2026-04-01T00:00:00Z', 'followingStart': '2026-05-01T00:00:00Z',
                       'expected': 'Break line across absent April; no interpolation, no zero, no cross-gap accumulation'},
        'streamHandoff': {'boundary': handoff,
                          'expected': 'Adjacent hourly/daily intervals; change provenance without inventing a gap'},
    }


def aggregation(field, resolution):
    if field in FLOW:
        return {
            'spatial': 'Sum of reach local inflow times basin reach fraction; no area denominator or coverage correction',
            'weights': 'Sum of spatialweights.nc catchment weight times basin overlap fraction of each routing cell (~250 m); uniform subcell allocation',
            'temporal': 'Equal-duration mean of complete hourly interval-end records',
            'requiredSamples': {'hourly': '1 hourly record', 'daily': '24 hourly records',
                                'monthly': '24 * calendar days hourly records'}[resolution],
            'missingSamples': 'Any missing contributing reach value or hour rejects extraction; no renormalization',
        }
    return {
        'spatial': 'Area-weighted grid/polygon intersections in EPSG:5070',
        'support': 'All intersecting grid cells' if field in GRID[:2] else 'Intersecting active model land cells only',
        'denominator': 'Sum of intersection areas with finite values, not total polygon area',
        'minimumFiniteAreaFraction': 0.99,
        'coverageReference': 'Sum of all spatial weights in the applicable full-grid/active-land support',
        'missingArea': 'Up to 1% of supported area may be excluded with denominator renormalized; below 99% yields missing and fails publication',
        'temporal': ('Hourly interval mean; precipitation converted to one-hour depth' if resolution == 'hourly'
                     else 'Native monthly forcing summary, checked against daily reductions' if resolution == 'monthly' and field in GRID[:2]
                     else 'Daily mean source fields' if resolution == 'daily' else 'Equal-duration mean of all daily basin means'),
        'precipitationConversion': 'RAINRATE mean * interval seconds = mm depth' if field == 'precipitation_mm' else None,
        'requiredSamples': ('1 hourly record' if resolution == 'hourly' else '24 hourly samples in daily source summary'
                            if resolution == 'daily' else 'All calendar days; partial months excluded'),
        'missingSamples': 'No temporal skip-missing averaging; required summaries and finite basin values must exist',
    }


def join_streams(parts):
    """Reject duplicates/overlap rather than silently choose a stream."""
    rows = sorted([row for part in parts for row in part], key=lambda r: r['interval_start'])
    for previous, following in pairwise(rows):
        if previous['interval_start'] >= previous['interval_end'] or following['interval_start'] >= following['interval_end']:
            raise ValueError('Invalid interval')
        if previous['interval_end'] > following['interval_start']:
            raise ValueError('Overlapping Retro/NRT intervals')
    return rows


def variables(resolution):
    result = {}
    definitions = {
        'precipitation_mm': ('Precipitation depth', 'P', 'precipitation_depth', 'mm', 'full basin polygon'),
        'temperature_K': ('Air temperature', 'T', 'absolute_temperature', 'K', 'full basin polygon'),
        'soil_water_mm': ('Column soil water storage', 'Soil water', 'water_equivalent_depth', 'mm', 'active model land within basin'),
        'swe_mm': ('Snow water equivalent', 'SWE', 'water_equivalent_depth', 'mm', 'active model land within basin'),
    }
    for field in FLOW:
        definitions[field] = (field.replace('_unscaled', '').replace('_', ' ').capitalize(),
                              {'surface_local_inflow_unscaled': 'Surface inflow',
                               'groundwater_local_inflow_unscaled': 'Groundwater inflow',
                               'total_local_inflow_unscaled': 'Local inflow'}[field],
                              'volume_flow_rate', 'm3 s-1', 'fraction-weighted sum of mapped local reach inflows within basin; not routed outlet discharge')
    for field in (GRID[:2] if resolution == 'hourly' else GRID) + FLOW:
        label, short, quantity, unit, support = definitions[field]
        result[field] = {
            'label': label, 'shortLabel': short, 'quantity': quantity, 'unit': unit,
            'column': field, 'authoritativePlotColumn': field, 'spatialSupport': support,
            'temporalStatistic': 'interval accumulation' if field == 'precipitation_mm' else 'interval mean',
            'packing': {'scale': 1, 'offset': 0}, 'missingTokens': [''],
            'validRange': {'minimum': 0, 'includeMinimum': field != 'temperature_K', 'maximum': None,
                           'unit': unit, 'stage': 'decoded-physical-value-before-rounding',
                           'onViolation': 'reject-release-retain-source-and-diagnostic',
                           'rationale': 'Nonnegative water depth/storage and local runoff addition; air temperature strictly above absolute zero. No universal upper bound asserted.'},
            'signConvention': ('Positive adds locally generated water to the channel; negative is invalid for this product, not reverse routed flow'
                               if field in FLOW else 'Nonnegative depth/storage; temperature is absolute kelvin'),
            'source': {'kind': 'derived_forcing' if field in GRID[:2] else 'derived_model_estimate',
                       'model': None if field in GRID[:2] else 'WRF-Hydro', 'modelVersion': None if field in GRID[:2] else '5.4.0',
                       'simulationType': 'Retrospective or near-real-time simulation, not observation or forecast'},
            'aggregation': aggregation(field, resolution),
        }
    period = {'hourly': 'hour', 'daily': 'day', 'monthly': 'calendar month'}[resolution]
    result.get('precipitation_mm', {}).update(
        displayMeaning=f'mm per {period}; interval depth, not mm/s')
    return result


def read_part(directory, stream, resolution, basins, start, end):
    """Read selected periods and basins only; compare units, identities and bounds."""
    names = [('basin_local_inflow', FLOW)]
    if resolution == 'hourly':
        names.insert(0, ('basin_forcing', GRID[:2]))
    else:
        names.insert(0, ('basin_statistics', GRID))
    data, common, coverage = {}, None, None
    for prefix, fields in names:
        with Dataset(directory/f'{prefix}.{resolution}.nc') as ds:
            ids = list(ds['basin_id'][:])
            if len(set(ids)) != len(ids):
                raise ValueError('Duplicate basin IDs')
            indices = [ids.index(basin) for basin in basins]
            time = ds['time']
            bounds = num2date(ds['time_bounds'][:], time.units,
                             getattr(time, 'calendar', 'standard'), only_use_cftime_datetimes=False)
            stamps = [(iso(a), iso(b)) for a, b in bounds]
            selected = [i for i, (a, b) in enumerate(stamps) if a >= start and b <= end]
            chosen = [stamps[i] for i in selected]
            if common is not None and chosen != common:
                raise ValueError('Gridded/routing period mismatch')
            common = chosen
            for field in fields:
                expected = variables(resolution)[field]['unit']
                if ds[field].units != expected:
                    raise ValueError(f'Unexpected units: {field}')
                data[field] = np.ma.asarray(ds[field][selected, indices], dtype=float).filled(np.nan)
                validate_values(field, data[field])
            if prefix == 'basin_local_inflow':
                coverage = np.asarray(ds['mapped_area_fraction'][indices], dtype=float)
                if not np.all((coverage > 0) & (coverage <= 1.000001)):
                    raise ValueError('Invalid mapped area fraction')
    if not np.allclose(data[FLOW[0]] + data[FLOW[1]], data[FLOW[2]], rtol=1e-6, atol=1e-5):
        raise ValueError('Local inflow components do not sum to total')
    rows = {basin: [] for basin in basins}
    for i, (a, b) in enumerate(common):
        for j, basin in enumerate(basins):
            rows[basin].append(dict(interval_start=a, interval_end=b, stream=stream,
                                    **{field: number(values[i, j]) for field, values in data.items()}))
    return rows, coverage


def operational_metadata(output):
    """Promote collection labels without changing its compatible reader schema."""
    output = Path(output)
    for resolution in ('hourly', 'daily', 'monthly'):
        path = output/resolution/'collection.json'
        doc = json.loads(path.read_text())
        doc.update(pilot=False, releaseId=output.name, revision=output.name+':'+resolution,
                   processingVersion='basin-web-v1')
        doc['publication'].update(status='operational',
            automation='Receipt-gated publication after accepted daily basin extraction; controlled by the operational scheduler',
            transport='Gzip CSV files; manifest-owned ordered Globus deployment with HTTPS verification')
        atomic_json(path, doc)
    path = output/'catalog.json'
    catalog = json.loads(path.read_text())
    # The historical schema name is part of the supported browser contract.
    catalog.update(pilot=False, publicationStatus='operational', releaseId=output.name)
    for layer in catalog['layers']:
        layer['revision'] = output.name+':'+layer['resolution']
    atomic_json(path, catalog)
    path = output/'README.txt'
    text = path.read_text().replace('CNRFC combined basin pilot.', 'CNRFC operational basin time-series collection.')
    path.write_text(text+'\nOperational collection; stable IDs and reader schema retained. Daily extraction and receipt-gated web publication are independently resumable stages.\n')


def build(root, output, basins, start=None, end='2026-11-16', *, operational=False):
    import geopandas as gpd

    root, output = Path(root).resolve(), Path(output).resolve()
    output.relative_to(root/'web/publications')
    if len(set(basins)) != len(basins) or not basins:
        raise ValueError('Unique, nonempty basin selection required')
    windows = publication_windows(start, end)
    snapshots, provenance, checks = {}, [], []
    # Resolve once: an operational atomic publication switch cannot mix versions.
    for stream in ('retro', 'nrt'):
        directory = (root/f'timeseries/outputs/cnrfc/{stream}/forecast_basins').resolve()
        snapshots[stream] = directory
        for name in ('manifest.json', 'routing-manifest.json', 'hourly-forcing-manifest.json'):
            doc = json.loads((directory/name).read_text())
            if doc['status'] != 'accepted':
                raise ValueError('Accepted snapshots required')
            provenance.append({'stream': stream, 'manifest': name,
                               'base': str(directory.relative_to(root)), 'pathRoot': 'hydro-ops-project-root',
                               'downloadable': False, 'sha256': digest(directory/name)})
            for entry in doc['files']:
                filename = entry.get('filename') or Path(entry['path']).name
                path = directory/filename
                if digest(path) != entry['sha256']:
                    raise ValueError(f'Source hash mismatch: {filename}')
                checks.append((path, path.stat().st_size, path.stat().st_mtime_ns))
    output.mkdir(parents=True, exist_ok=False)
    geometry_path = root/'timeseries/static/cnrfc/forecast_basins/basins.gpkg'
    geometry = gpd.read_file(geometry_path).to_crs('EPSG:4326')
    geometry['Basin'] = geometry['Basin'].astype(str)
    geometry = geometry.loc[geometry['Basin'].isin(basins), ['Basin', 'Descript', 'geometry']]
    geometry = geometry.rename(columns={'Descript': 'name'})
    if set(geometry.Basin) != set(basins) or len(geometry) != len(basins) or not geometry.is_valid.all():
        raise ValueError('Missing/duplicate/invalid basin geometry')
    geometry_json = json.loads(geometry.to_json(drop_id=True))
    layers, references = [], []
    for resolution in ('hourly', 'daily', 'monthly'):
        start_stamp, end_stamp = windows[resolution]
        folder = output/resolution
        (folder/'data').mkdir(parents=True)
        parts, coverage = [], None
        for stream, directory in snapshots.items():
            rows, fraction = read_part(directory, stream, resolution, basins, start_stamp, end_stamp)
            parts.append(rows)
            if coverage is not None and not np.array_equal(coverage, fraction):
                raise ValueError('Coverage metadata changed between streams')
            coverage = fraction
        assets, series = [], []
        fields = ['interval_start', 'interval_end', 'stream'] + list(variables(resolution))
        for j, basin in enumerate(basins):
            rows = join_streams([part[basin] for part in parts])
            if not rows:
                raise ValueError('Empty pilot series')
            text = io.StringIO(newline='')
            writer = csv.DictWriter(text, fields, lineterminator='\n')
            writer.writeheader()
            writer.writerows(rows)
            raw = text.getvalue().encode()
            path = folder/'data'/f'{basin}.csv.gz'
            path.write_bytes(gzip.compress(raw, compresslevel=6, mtime=0))
            decoded = list(csv.DictReader(io.StringIO(gzip.decompress(path.read_bytes()).decode())))
            if decoded != rows:
                raise ValueError('CSV gzip roundtrip failed')
            gaps = [{'start': a['interval_end'], 'end': b['interval_start']}
                    for a, b in pairwise(rows) if a['interval_end'] < b['interval_start']]
            assets.append({'id': f'cnrfc:{basin}:{resolution}', 'featureId': basin,
                           'href': f'data/{path.name}', 'format': 'csv', 'mediaType': 'text/csv',
                           'fileCompression': 'gzip', 'resolution': resolution, 'variables': fields[3:],
                           'bytes': path.stat().st_size, 'sha256': digest(path), 'records': len(rows),
                           'coverage': {'start': rows[0]['interval_start'], 'end': rows[-1]['interval_end'],
                                        'gaps': gaps},
                           'streamCoverage': {s: {'start': r[0]['interval_start'], 'end': r[-1]['interval_end'],
                                                  'records': len(r)}
                                              for s in ('retro', 'nrt') if (r := [v for v in rows if v['stream'] == s])}})
            for field in fields[3:]:
                series.append({'id': f'{basin}:{resolution}:{field}', 'featureId': basin,
                               'variable': field, 'resolution': resolution, 'asset': f'data/{path.name}'})
            references.append({'featureId': basin, 'resolution': resolution,
                               'first': rows[0], 'last': rows[-1],
                               'streamTransition': [r for i, r in enumerate(rows) if i and r['stream'] != rows[i-1]['stream']],
                               'gaps': gaps})
        features = json.loads(json.dumps(geometry_json))
        for feature in features['features']:
            feature['properties']['mapped_area_fraction'] = float(coverage[basins.index(feature['properties']['Basin'])])
        # One minified geometry shared across layers, unchanged coordinates.
        packed_geometry = json.dumps(features, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
        shared_geometry = output/'features.geojson'
        if shared_geometry.exists():
            if shared_geometry.read_text() != packed_geometry:
                raise ValueError('Geometry/coverage differs across resolutions')
        else:
            shared_geometry.write_text(packed_geometry)
        revision = output.name+':'+resolution
        doc = {
            'convention': 'hydromet-feature-timeseries-proposal', 'conventionVersion': '0.1-draft',
            'id': f'hydro-ops-cnrfc-basin-{resolution}', 'type': 'feature-associated-time-series',
            'title': f'CNRFC basin statistics — {resolution}', 'pilot': True,
            'releaseId': output.name, 'revision': revision, 'processingVersion': 'basin-web-pilot-v3',
            'publicationWindow': {'startInclusive': start_stamp or None, 'endExclusive': end_stamp,
                                  'filePartitioning': 'One file per basin and resolution; no year splitting'},
            'createdAt': datetime.now(UTC).isoformat(),
            'producer': {'name': 'CW3E Hydro Ops', 'contact': 'https://cw3e.ucsd.edu/'},
            'attribution': 'CW3E Hydro Ops; CNRFC forecast basin polygons; NOAA/NCAR WRF-Hydro and forcing providers',
            'reuseTerms': {'status': 'not-independently-verified', 'statement': 'Retain attribution; no additional license asserted'},
            'description': 'Basin means and local runoff generation, not routed discharge at basin outlets.',
            'geometry': {'href': '../features.geojson', 'crs': 'OGC:CRS84', 'coordinateOrder': 'longitude,latitude',
                         'featureIdField': 'Basin', 'featureIdType': 'string', 'datasetVersion': digest(shared_geometry),
                         'sha256': digest(shared_geometry), 'bytes': shared_geometry.stat().st_size,
                         'basinInterpretation': 'Supplied local CNRFC forecast areas; no upstream watershed union performed. Individual incremental/full-upstream classification and nesting have not been independently verified.'},
            'featureAttributes': {'Basin': {'type': 'string'},
                                  'name': {'type': 'string', 'sourceField': 'Descript', 'meaning': 'Source basin description, not an independently verified outlet name'},
                                  'mapped_area_fraction': {
                'type': 'number', 'unit': '1', 'meaning': 'Routing catchment mapped area / polygon area; not a grid-data coverage fraction'}},
            'variables': variables(resolution), 'defaultVariable': 'total_local_inflow_unscaled',
            'time': {'column': 'interval_start', 'plotColumn': 'interval_start', 'calendar': 'proleptic_gregorian',
                     'zone': 'UTC', 'format': 'ISO-8601', 'intervalStartColumn': 'interval_start',
                     'intervalEndColumn': 'interval_end', 'intervalClosure': '(start,end]',
                     'meaning': 'Interval start used for display; interval-end model records reduced over explicit bounds',
                     'expectedCadence': {'hourly': 'PT1H', 'daily': 'P1D', 'monthly': 'P1M'}[resolution],
                     'completeness': 'Only complete source intervals; no synthetic partial-month combinations',
                     'gapPolicy': 'Break plots across enumerated gaps; never interpolate or zero-fill'},
            'csv': {'textEncoding': 'UTF-8', 'delimiter': ',', 'quoteCharacter': '"', 'header': True,
                    'decimalSeparator': '.', 'missingTokens': [''], 'layout': 'wide', 'precision': '4 decimal places',
                    'featureIdSource': 'asset.featureId',
                    'featureIdBinding': {'source': 'asset.featureId', 'geometryProperty': 'Basin',
                                         'type': 'string', 'appliesTo': 'Every row of the asset',
                                         'unknownOrDuplicateFeature': 'reject'},
                    'recordKey': ['featureId', 'interval_start'],
                    'columns': {f: ('string' if f in fields[:3] else 'number') for f in fields},
                    'columnDefinitions': {**{f: {'description': variables(resolution)[f]['label'],
                                                'unit': variables(resolution)[f]['unit'], 'variable': f} for f in fields[3:]},
                                          'interval_start': {'description': 'UTC lower bound, excluded; used as display label'},
                                          'interval_end': {'description': 'UTC upper bound, included; last contributing endpoint'},
                                          'stream': {'description': 'Source publication stream for this interval', 'values': ['retro', 'nrt']}},
                    'order': 'chronological', 'duplicatePolicy': 'reject', 'fileCompression': 'gzip'},
            'streams': {'column': 'stream', 'values': ['retro', 'nrt'],
                        'joinPolicy': 'Disjoint source intervals; reject overlap; retain provenance per row'},
            'quality': {'missing': 'Empty field is missing, not zero', 'nonfinitePolicy': 'reject release',
                        'invalidPolicy': 'Reject release with field/reason; retain authoritative NetCDF unchanged; no clipping or zero substitution',
                        'rounding': 'Serialization only; up to 0.00005 native units per value',
                        'coverageCorrection': 'None: unscaled local totals only; scaled estimates retained internally',
                        'caveat': 'Unmapped areas may include lakes/endorheic areas. Local inflow excludes upstream routed discharge.'},
            'provenance': {'manifests': provenance,
                           'sourceGeometry': {'path': str(geometry_path.relative_to(root)), 'pathRoot': 'hydro-ops-project-root',
                                              'downloadable': False, 'sha256': digest(geometry_path),
                                              'description': 'Repaired forecast basin GPKG used in extraction'},
                           'publishedGeometrySha256': digest(shared_geometry),
                           'configurationReferences': [{'path': p, 'pathRoot': 'hydro-ops-project-root',
                                                        'downloadable': False, 'sha256': digest(root/p)}
                                                       for p in ['docs/basin_timeseries.md', 'docs/basin_local_inflow_spatialweights.md',
                                                                 'docs/cnrfc_nrt_daily_operations.md']],
                           'soilWater': 'Layer-depth weighted column storage using 0.1, 0.3, 0.6, 1.0 m layers',
                           'localInflow': 'qSfcLatRunoff + qBucket, fraction-weighted by spatialweights catchments'},
            'assets': assets, 'series': series,
            'publication': {'deploymentOrder': 'Data then metadata then catalog', 'automation': 'disabled pilot',
                            'transport': 'File gzip, not HTTP Content-Encoding; browser/HTTPS checks pending'},
        }
        atomic_json(folder/'collection.json', doc)
        layers.append({'id': doc['id'], 'title': doc['title'], 'href': f'{resolution}/collection.json',
                       'revision': revision, 'resolution': resolution, 'features': len(basins)})
    for path, size, mtime in checks:
        if (path.stat().st_size, path.stat().st_mtime_ns) != (size, mtime):
            raise ValueError('Pinned source mutated during export')
    atomic_json(output/'catalog.json', {'schema': 'hydro-ops-feature-timeseries-pilot-index-v1',
                                       'releaseId': output.name, 'pilot': True, 'layers': layers})
    atomic_json(output/'reference-records.json', references)
    handoff = json.loads((snapshots['nrt']/'manifest.json').read_text())['daily_start']+'T00:00:00Z'
    atomic_json(output/'reader-examples.json', reader_examples(handoff))
    (output/'README.txt').write_text(
        'CNRFC combined basin pilot. Load catalog.json, then resolution-specific collection.json.\n'
        'One gzip CSV per polygon/resolution; one shared minified features.geojson. Feature key Basin is a string.\n'
        'Streams share disjoint timelines. Source GPKG and published GeoJSON hashes are explicitly distinct.\n'
        'Hourly/daily/monthly precipitation depths, temperature and unscaled local inflow rates; daily/monthly soil water and SWE.\n'
        f'Publication windows (start inclusive, end exclusive): {json.dumps(windows)}. Empty start means full available history.\n'
        'Local inflow is not routed outlet flow. Coverage is metadata, not a correction.\n'
        'Monthly April 2026 is absent: neither source stream contains that complete month.\n'
        'Hourly records use interval bounds (start,end]; the next-day midnight record closes the preceding day.\n'
        'Values are rounded to 4 decimals. No scaled runoff, fabricated gaps or partial-month means are published.\n'
        'reader-examples.json supplies synthetic conversion, invalid/missing, midnight and line-break tests.\n'
        'Local export checks passed does not imply browser integration or hosted transport validation.\n')
    station_csv = root/'timeseries/static/cnrfc/forecast_basins/fcst_points.csv'
    if station_csv.exists():
        from .basin_geometry import write_geometries
        write_geometries(output, station_csv)
    if operational:
        operational_metadata(output)
    result = {'status': 'passed', 'features': len(basins), 'layers': len(layers),
              'checks': ['accepted source hashes', 'basin joins', 'matching grid/routing bounds',
                         'no stream overlap', 'component sums', 'gzip CSV roundtrip', 'source stability'],
              'browserValidation': 'pending', 'files': inventory(output)}
    atomic_json(output/'acceptance.json', result)
    return {k: v for k, v in result.items() if k != 'files'}
