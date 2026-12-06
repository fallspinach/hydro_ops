"""Publish an audited basin-grid collection; replacement requires explicit compare-and-swap."""
import argparse
import fcntl
import json
import os
import shutil
import tempfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from netCDF4 import Dataset

from hydro_ops.atomic_collection import switch_publication
from hydro_ops.basin_publication import hourly_forcing_companions, routing_companions
from hydro_ops.web.globus_transfer import atomic_json, digest


def validate_handoff(previous, current, retro):
    """Allow a later NRT start only when accepted Retro owns the removed dates."""
    if (current['stream'] != 'nrt' or retro.get('status') != 'accepted'
            or retro.get('stream') != 'retro' or current['basin_ids'] != retro['basin_ids']
            or current['source_geometry_sha256'] != retro['source_geometry_sha256']
            or not retro['daily_start'] <= previous['daily_start'] < current['daily_start']
            or date.fromisoformat(current['daily_start']) != date.fromisoformat(retro['daily_end'])+timedelta(days=1)):
        raise ValueError('NRT handoff is not covered by accepted Retro')


def promote(root, campaign, execute=False, expected_manifest_sha256=None, routing_candidate=None, hourly_candidate=None,
            handoff_from_retro=False):
    audit_path = campaign / 'assembly-audit.json'
    audit = json.loads(audit_path.read_text())
    plan = json.loads((campaign / 'plan.json').read_text())
    if audit['status'] != 'consolidated_audit_passed' or audit['errors']:
        raise ValueError('Campaign has not passed its consolidation audit')
    weights = Path(plan['weights'])
    geometry = weights / 'basins.gpkg'
    if not geometry.is_file():
        geometry = weights.parent / 'basins.gpkg'
    meta = json.loads((weights / 'manifest.json').read_text())
    if meta['source_sha256'] != plan['source_sha256']:
        raise ValueError('Geometry identity mismatch')
    for name, checksum in meta['cache_hashes'].items():
        if digest(weights / name) != checksum:
            raise ValueError(f'Weight checksum mismatch: {name}')
    stream = plan.get('stream', 'retro')
    if stream not in ('retro', 'nrt'):
        raise ValueError('Unsupported stream')
    destination = root / f'timeseries/outputs/cnrfc/{stream}/forecast_basins'
    static = root / 'timeseries/static/cnrfc/forecast_basins'
    files = []
    for item in audit['files']:
        source = Path(item['path'])
        if digest(source) != item['sha256']:
            raise ValueError(f'Output checksum mismatch: {source}')
        with Dataset(source) as ds:
            if list(ds['basin_id'][:]) != meta['basins']:
                raise ValueError('Basin identity/order mismatch')
            variables = {name: {key: ds[name].getncattr(key)
                               for key in ('units', 'cell_methods', 'spatial_support')}
                         for name in ('precipitation_mm', 'temperature_K', 'soil_water_mm', 'swe_mm')}
            if len(ds.dimensions['time']) != item['records']:
                raise ValueError('Record count mismatch')
        files.append({**item, 'path': str((destination / source.name).relative_to(root)),
                      'source_path': str(source), 'variables': variables})
    if sorted(Path(f['path']).name for f in files) != ['basin_statistics.daily.nc', 'basin_statistics.monthly.nc']:
        raise ValueError('Expected exactly the daily and monthly gridded products')
    manifest = {'schema_version': 1, 'product_version': 'basin-grid-v1', 'status': 'accepted',
                'domain': 'cnrfc', 'stream': stream, 'collection': 'forecast_basins',
                'published_at': datetime.now(UTC).isoformat(), 'files': files,
                'basin_ids': meta['basins'], 'daily_start': audit['daily_start'], 'daily_end': audit['daily_end'],
                'monthly_policy': 'Complete calendar months only',
                'source_geometry_sha256': plan['source_sha256'],
                'published_geometry_sha256': digest(geometry),
                'static_path': str(static.relative_to(root)),
                'source_campaign': str(campaign.relative_to(root)), 'audit_sha256': digest(audit_path),
                'geolocation_policy': meta['geolocation_policy'],
                'routing_local_inflow_included': False, 'automatic_updates_enabled': False}
    if not execute:
        return manifest
    lock_dir = root / 'timeseries/work'
    lock_dir.mkdir(parents=True, exist_ok=True)
    with (lock_dir / f'cnrfc-{stream}-forecast-basins.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        replacing = destination.exists()
        companions = []
        hourly_companions = []
        if replacing:
            if expected_manifest_sha256 is None:
                raise FileExistsError(destination)
            if digest(destination/'manifest.json') != expected_manifest_sha256:
                raise ValueError('Publication changed since planning')
            previous = json.loads((destination/'manifest.json').read_text())
            if handoff_from_retro:
                if routing_candidate is None or hourly_candidate is None:
                    raise ValueError('Handoff requires rebuilt routing and hourly companions')
                retro = json.loads((root/'timeseries/outputs/cnrfc/retro/forecast_basins/manifest.json').read_text())
                validate_handoff(previous, manifest, retro)
                manifest['handoff_covered_by_retro'] = retro['daily_end']
            if (previous['basin_ids'] != manifest['basin_ids']
                    or previous['source_geometry_sha256'] != manifest['source_geometry_sha256']
                    or (manifest['daily_start'] != previous['daily_start'] and not handoff_from_retro)
                    or manifest['daily_end'] < previous['daily_end']):
                raise ValueError('Replacement changes collection identity or shrinks coverage')
            companions = routing_companions(destination)
            hourly_companions = hourly_forcing_companions(destination)
            expected_names = {'manifest.json', 'assembly-audit.json', *(Path(f['path']).name for f in files), *companions, *hourly_companions}
            if {p.name for p in destination.iterdir()} != expected_names:
                raise ValueError('Refusing to discard additional publication products')
        elif expected_manifest_sha256 is not None:
            raise ValueError('Expected previous publication is missing')
        # Static data can survive an interrupted promotion; reuse only exact copies.
        expected = {'basins.gpkg': geometry,
                    **{f'weights/{name}': weights / name
                       for name in ('manifest.json', *meta['cache_hashes'])}}
        if static.exists():
            for name, source in expected.items():
                if digest(static / name) != digest(source):
                    raise ValueError(f'Existing static file differs: {name}')
        else:
            static.parent.mkdir(parents=True, exist_ok=True)
            stage = Path(tempfile.mkdtemp(prefix='.forecast_basins-', dir=static.parent))
            for name, source in expected.items():
                target = stage / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
                if digest(target) != digest(source):
                    raise ValueError('Static copy checksum mismatch')
            os.rename(stage, static)
        destination.parent.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix='.forecast_basins-', dir=destination.parent))
        for item in files:
            target = stage / Path(item['path']).name
            shutil.copy2(item['source_path'], target)
            if digest(target) != item['sha256']:
                raise ValueError('Published copy checksum mismatch')
        shutil.copy2(audit_path, stage / 'assembly-audit.json')
        companion_source = routing_candidate or destination
        if routing_candidate is not None:
            companions = routing_companions(routing_candidate)
            if not companions:
                raise ValueError('Missing routing update candidate')
        for name in companions:
            # Accepted generations are immutable: link instead of copying hourly history.
            os.link(companion_source/name, stage/name)
        if companions:
            manifest['routing_local_inflow_included'] = True
            manifest['routing_manifest'] = 'routing-manifest.json'
            manifest['web_default_local_inflow'] = 'total_local_inflow_unscaled'
        hourly_source = hourly_candidate or destination
        if hourly_candidate is not None:
            hourly_companions = hourly_forcing_companions(hourly_candidate)
            if not hourly_companions:
                raise ValueError('Missing hourly forcing candidate')
        for name in hourly_companions:
            os.link(hourly_source/name, stage/name)
        if hourly_companions:
            manifest['hourly_forcing_included'] = True
            manifest['hourly_forcing_manifest'] = 'hourly-forcing-manifest.json'
        if replacing:
            manifest['previous_manifest_sha256'] = expected_manifest_sha256
            retained = destination.resolve() if destination.is_symlink() else stage
            manifest['retained_previous_directory'] = str(retained.relative_to(root))
        manifest['publication_layout'] = 'versioned_directory_symlink' if not replacing or destination.is_symlink() else 'directory_exchange'
        atomic_json(stage / 'manifest.json', manifest)
        # Recheck mutable source receipts immediately before exposing the collection.
        for entry in plan['entries']:
            report = json.loads((Path(entry['work'])/'report.json').read_text())
            for month in report['months'].values():
                for item in month['inputs']:
                    stat = Path(item['path']).stat()
                    if stat.st_size != item['size'] or stat.st_mtime_ns != item['mtime_ns']:
                        raise ValueError('Source revised after extraction; refusing publication')
        if routing_candidate is not None:
            routing = json.loads((routing_candidate/'routing-manifest.json').read_text())
            for item in routing['input_receipts']:
                stat = Path(item['path']).stat()
                if stat.st_size != item['size'] or stat.st_mtime_ns != item['mtime_ns']:
                    raise ValueError('Routing source revised before publication')
        if hourly_candidate is not None:
            hourly = json.loads((hourly_candidate/'hourly-forcing-manifest.json').read_text())
            for item in hourly['input_receipts']:
                stat = Path(item['path']).stat()
                if (stat.st_size, stat.st_mtime_ns) != (item['size'], item['mtime_ns']):
                    raise ValueError('Hourly forcing source revised before publication')
        switch_publication(stage, destination)
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('campaign', type=Path)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--expected-manifest-sha256', help='Explicitly permit replacement only of this manifest version')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    result = promote(root, args.campaign.resolve(), args.execute, args.expected_manifest_sha256)
    print(json.dumps({'executed': args.execute, 'files': [f['path'] for f in result['files']]}, indent=2))
