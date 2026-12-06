"""Cached full-history USGS publication; immutable station pins and ordered deployment."""
import copy
import hashlib
import json
import os
import time
import uuid
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path

from . import publication, station_usgs
from .globus_transfer import atomic_json, digest, lock, transfer_client
from .station_cycle import station_inventory
from .station_gzip import inventory
from .station_pilot import collection_index
from .usgs_contract import metadata_evidence, qualifier_dictionary

VERSION = 'usgs-production-v1'
_METADATA = None


def initialize_worker(root, metadata_inventory):
    global _METADATA
    _METADATA = metadata_evidence(Path(root), metadata_inventory)


def read(path):
    return json.loads(Path(path).read_text())


def export_station(root, entry, metadata_inventory, evidence_key):
    """Pin an inode before reading; active archive updates replace rather than mutate it."""
    root = Path(root)
    key = hashlib.sha256(json.dumps([station_usgs.VERSION, entry, evidence_key], sort_keys=True).encode()).hexdigest()
    cache = root/'web/publications/observations/usgs-station-cache'/entry['station_id']/key
    if (cache/'acceptance.json').exists():
        station_inventory(cache)
        return {'path': str(cache.relative_to(root)), 'reused': True}
    work = root/'web/work/usgs-station-exports'/uuid.uuid4().hex
    work.mkdir(parents=True)
    pin = work/'station.nc'
    try:
        source = root/'observations/processed/stations/v1'/entry['path']
        source.resolve().relative_to((root/'observations/processed/stations/v1').resolve())
        os.link(source, pin)
        if digest(pin) != entry['sha256']:
            raise ValueError('Source changed since catalog snapshot; retry later')
        temp = cache.with_name(key+'-'+uuid.uuid4().hex)
        station_usgs.build(root, temp, [entry['station_id']],
                           pinned_entries=[entry], pinned_sources={entry['path']: str(pin)}, pinned_metadata=_METADATA)
        temp.rename(cache)
        return {'path': str(cache.relative_to(root)), 'reused': False}
    finally:
        pin.unlink(missing_ok=True)
        work.rmdir()


def assemble(root, output, members, warnings):
    """Merge station manifests, hardlink their verified payloads, never combine series."""
    root, output = Path(root), Path(output)
    folder = output/'daily'
    folder.mkdir(parents=True, exist_ok=False)
    assets, series, features, sources, gaps, selections = [], [], [], [], [], []
    cases, codes, parsing = {}, set(), Counter()
    totals = Counter()
    for station, record in sorted(members.items()):
        cache = root/record['path']
        station_inventory(cache)
        doc = read(cache/'daily/collection.json')
        if len(doc['assets']) != 1 or doc['assets'][0]['featureId'] != station:
            raise ValueError('Cached station identity mismatch')
        if not assets:
            template = copy.deepcopy(doc)
        for asset in doc['assets']:
            asset['updateStatus'] = ('stale-retained' if any(w['station'] == station for w in warnings)
                                     else 'accepted-snapshot')
            target = folder/asset['href']
            target.parent.mkdir(parents=True, exist_ok=True)
            os.link(cache/'daily'/asset['href'], target)
        assets.extend(doc['assets'])
        series.extend(doc['series'])
        features.extend(read(cache/'daily/features.geojson')['features'])
        sources.extend(doc['provenance']['stationSources'])
        refs = read(cache/'daily/reference-records.json')
        for key, value in refs['realRecords'].items():
            cases.setdefault(key, value)
        gaps.extend(refs['absentDayCases'])
        selections.extend(refs['multiSeriesCases'])
        codes.update(record['qualifierCodes'])
        accepted = read(cache/'acceptance.json')
        parsing.update(accepted['qualifierParsingCounts'])
        for key in ('records', 'gzipBytes', 'uncompressedCsvBytes', 'metadataRetrievalVerifiedSeries'):
            totals[key] += accepted[key]
    revision = output.name+':daily'
    template.pop('pilot', None)
    template.update(releaseId=output.name, revision=revision, createdAt=datetime.now(UTC).isoformat(),
                    processingVersion=VERSION, assets=assets, series=series)
    template['geometry']['datasetVersion'] = revision
    template['provenance']['stationSources'] = sources
    template['quality']['qualifierDictionary'] = qualifier_dictionary(codes)
    template['publication'] = {
        'assetPartitioning': 'full-station-history', 'deploymentOrder': 'Data then metadata then catalog',
        'updatePolicy': 'Re-export changed accepted station snapshots only; retain prior station exports on individual failures',
        'acquisitionSchedule': 'Daily CNRFC/UCRB union; weekly remaining stations',
        'retention': 'Replace files at stable URLs; no historical release copies online',
        'cachePolicy': 'Revalidate metadata; cache assets by SHA-256, not URL alone',
        'warnings': warnings, 'dailyAutomation': 'Not enabled until incremental commissioning passes'}
    atomic_json(folder/'collection.json', template)
    atomic_json(folder/'features.geojson', {'type': 'FeatureCollection', 'features': features})
    atomic_json(folder/'reference-records.json', dict(refs, realRecords=cases, multiSeriesCases=selections, absentDayCases=gaps))
    (folder/'README.txt').write_text('USGS daily mean streamflow, parameter 00060/statistic 00003.\n'
        'Decompress gzip CSV, filter time_series_id, and plot discharge_display_m3_s against provider_date.\n'
        'Provider date labels are not UTC instants. Preserve signed flows, missing values and qualifier caveats.\n'
        'No default series unless a unique provider Primary exists. Never splice or average series.\n'
        'Stable URLs are mutable: revalidate metadata and cache assets by SHA-256.\n')
    result = dict(totals, status='passed', stations=len(members), series=len(series), assets=len(assets),
                  warnings=warnings, qualifierParsingCounts=dict(parsing),
                  scope='Verified station export fidelity; not independent scientific validation')
    atomic_json(folder/'acceptance.json', dict(result, files=inventory(folder)))
    layer = {'id': template['id'], 'title': template['title'], 'href': 'daily/collection.json',
             'revision': revision, 'resolution': 'daily', 'stations': len(members),
             'assets': len(assets), 'records': totals['records']}
    atomic_json(output/'catalog.json', collection_index(output.name, [layer], True))
    atomic_json(output/'acceptance.json', dict(result, files=inventory(output)))
    return result


def normalized_codes(cache):
    # The accepted exporter already enumerates normalized encountered codes.
    doc = read(cache/'daily/collection.json')
    return sorted(doc['quality']['qualifierDictionary'])


def run(root, *, workers=8, publish=False, metadata_inventory=None, timeout=18000):
    root = Path(root).resolve()
    control = root/'web/status/stations/usgs'
    control.mkdir(parents=True, exist_ok=True)
    with lock(control/'cycle.lock'):
        pending_path, accepted_path = control/'pending.json', control/'accepted.json'
        config = read(root/'config/web_globus_observations.json')
        config['destination_root'] = config['destination_root'].rstrip('/')+'/usgs/discharge'
        config['public_base_url'] = config['public_base_url'].rstrip('/')+'/usgs/discharge/'
        config['production_enabled'] = True  # Still requires explicit --publish per invocation.
        if pending_path.exists():
            pending = read(pending_path)
            if pending['config'] != config:
                raise ValueError('Pending destination changed')
        else:
            old = read(accepted_path) if accepted_path.exists() else {'members': {}}
            entries = [e for e in read(root/'observations/processed/stations/v1/catalog.json')['entries']
                       if e['provider'] == 'usgs']
            if not entries or len({e['station_id'] for e in entries}) != len(entries):
                raise ValueError('Empty or duplicate USGS station catalog')
            if set(old['members']) - {e['station_id'] for e in entries}:
                raise ValueError('Station retirement requires explicit review')
            _, evidence = metadata_evidence(root, metadata_inventory)
            members, warnings = {}, []
            with ProcessPoolExecutor(max_workers=workers, initializer=initialize_worker,
                                     initargs=(root, metadata_inventory)) as pool:
                futures = {pool.submit(export_station, root, e, metadata_inventory, evidence): e for e in entries}
                for future in as_completed(futures):
                    entry = futures[future]
                    station = entry['station_id']
                    try:
                        member = future.result()
                        previous = old['members'].get(station, {})
                        member['qualifierCodes'] = (previous['qualifierCodes'] if previous.get('path') == member['path'] else
                                                    normalized_codes(root/member['path']))
                        members[station] = member
                    except Exception as error:  # noqa: BLE001 -- isolate station failures; never silently omit them.
                        warnings.append({'station': station, 'errorType': type(error).__name__,
                                         'detail': str(error)[:240],
                                         'action': 'retained_previous' if station in old['members'] else 'initial_export_failed'})
                        if station in old['members']:
                            members[station] = old['members'][station]
                    atomic_json(control/'progress.json', {'finished': len(members)+sum(
                        w['action'] == 'initial_export_failed' for w in warnings), 'planned': len(entries), 'warnings': warnings})
            if len(members) != len(entries):
                raise ValueError('Initial export incomplete; successful caches retained for retry')
            if old.get('version') == VERSION and not warnings and not old.get('result', {}).get('warnings') and all(
                    old['members'].get(s, {}).get('path') == m['path'] for s, m in members.items()):
                result = {'status': 'unchanged', 'stations': len(members), 'transfers': 0}
                atomic_json(control/'latest.json', result)
                return result
            stamp = datetime.now(UTC).strftime('%Y%m%dT%H%M%S%fZ')
            folder = root/'web/publications/observations'/f'usgs-discharge-{stamp}'
            result = assemble(root, folder, members, warnings)
            plan = publication.prepare(root, folder, station_inventory(folder), config, incremental=True)
            pending = {'release': str(folder.relative_to(root)), 'members': members, 'version': VERSION,
                       'deployment': str(plan.relative_to(root)), 'config': config, 'result': result}
            atomic_json(pending_path, pending)
        if not publish:
            return {'status': 'prepared_not_published', 'release': pending['release'], 'result': pending['result']}
        deadline = time.monotonic()+timeout
        while time.monotonic() < deadline:
            with transfer_client(config) as client:
                state = publication.advance(root, root/pending['deployment'], client, enabled=True)
            if state['phase'] == 'published':
                atomic_json(accepted_path, pending)
                pending_path.unlink()
                result = dict(pending['result'], status='published', release=pending['release'], deployment=pending['deployment'])
                atomic_json(control/'latest.json', result)
                return result
            if state['phase'] == 'blocked':
                raise ValueError('Transfer failed; retain frozen pending plan for reviewed retry')
            time.sleep(5)
        raise TimeoutError('Transfer pending; rerun to resume without rebuilding')
