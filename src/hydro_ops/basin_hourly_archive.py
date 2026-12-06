"""Immutable hourly forcing companions and month-scoped revision staging."""
import calendar
import fcntl
import json
import os
import tempfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
from netCDF4 import Dataset, num2date

from hydro_ops.atomic_collection import switch_publication
from hydro_ops.basin_hourly_forcing import FIELDS, extract, identity
from hydro_ops.basin_publication import hourly_forcing_companions, routing_companions
from hydro_ops.routing_updates import affected_months
from hydro_ops.web.globus_transfer import atomic_json, digest


def check_receipts(receipts):
    for item in receipts:
        if identity(Path(item['path'])) != item:
            raise ValueError('Hourly forcing source revised; candidate cannot be published')


def write_metadata(folder, report, receipts, weights_hash, campaign):
    path = folder/'basin_forcing.hourly.nc'
    stat = path.stat()
    with Dataset(path) as ds:
        t = ds['time']
        bounds = num2date([ds['time_bounds'][0, 0], ds['time_bounds'][-1, 1]], t.units, t.calendar)
        item = {'filename': path.name, 'sha256': digest(path), 'size': stat.st_size, 'mtime_ns': stat.st_mtime_ns,
                'records': len(t), 'time_bounds': [str(v) for v in bounds]}
    atomic_json(folder/'hourly-forcing-audit.json', report)
    atomic_json(folder/'hourly-forcing-manifest.json', {
        'status': 'accepted', 'files': [item], 'source_campaign': str(campaign),
        'weights_sha256': weights_hash, 'input_receipts': receipts,
        'audit_sha256': digest(folder/'hourly-forcing-audit.json'),
        'variables': {'precipitation_mm': {'units': 'mm', 'meaning': 'one-hour interval depth'},
                      'temperature_K': {'units': 'K', 'meaning': 'hourly air temperature'}},
        'time_policy': 'Explicit UTC (start,end] bounds; 01--00 endpoints form one day',
        'web_policy': 'Full internal Retro/NRT archive; hourly web scope undecided, NRT-only planned'})


def promote_history(root, campaign):
    audit = json.loads((campaign/'assembly-audit.json').read_text())
    plan = json.loads((campaign/'plan.json').read_text())
    if audit['status'] != 'consolidated_audit_passed':
        raise ValueError('Accepted consolidation required')
    results = {}
    for stream in ('retro', 'nrt'):
        candidates = [f for f in audit['files'] if f['stream'] == stream]
        if len(candidates) != 1:
            raise ValueError('One hourly file required per stream')
        item = candidates[0]
        source = Path(item['path'])
        if digest(source) != item['sha256']:
            raise ValueError('Candidate checksum mismatch')
        receipts, hashes = {}, set()
        for entry in plan['entries']:
            if entry['stream'] != stream:
                continue
            annual = json.loads((Path(entry['output'])/'report.json').read_text())
            if annual['status'] != 'audit_passed':
                raise ValueError('Annual extraction not accepted')
            hashes.add(annual['weights_sha256'])
            for r in annual['inputs']:
                if r['path'] in receipts and receipts[r['path']] != r:
                    raise ValueError('Conflicting boundary receipts')
                receipts[r['path']] = r
        weights = root/'timeseries/static/cnrfc/forecast_basins/weights/manifest.json'
        if hashes != {digest(weights)}:
            raise ValueError('Changed/mixed weights')
        destination = root/f'timeseries/outputs/cnrfc/{stream}/forecast_basins'
        with (root/f'timeseries/work/cnrfc-{stream}-forecast-basins.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            pinned = destination.resolve()
            previous = json.loads((pinned/'manifest.json').read_text())
            expected = digest(pinned/'manifest.json')
            existing = hourly_forcing_companions(pinned)
            if existing:
                old = json.loads((pinned/'hourly-forcing-manifest.json').read_text())
                if old['files'][0]['sha256'] != item['sha256'] or digest(pinned/source.name) != item['sha256']:
                    raise ValueError('Different hourly forcing already published')
                results[stream] = {'status': 'already_published'}
                continue
            allowed = {'manifest.json', 'assembly-audit.json', 'basin_statistics.daily.nc',
                       'basin_statistics.monthly.nc', *routing_companions(pinned)}
            if {p.name for p in pinned.iterdir()} != allowed:
                raise ValueError('Unexpected publication companions')
            with Dataset(source) as ds, Dataset(pinned/'basin_statistics.daily.nc') as daily:
                if list(ds['basin_id'][:]) != previous['basin_ids']:
                    raise ValueError('Basin IDs changed')
                def coverage(d):
                    t = d['time']
                    return [str(v) for v in num2date([d['time_bounds'][0, 0], d['time_bounds'][-1, 1]], t.units)]
                if coverage(ds) != coverage(daily) or len(ds['time']) != item['records']:
                    raise ValueError('Hourly/daily coverage mismatch')
            check_receipts(receipts.values())
            stage = Path(tempfile.mkdtemp(prefix='.forecast_basins-hourly-', dir=destination.parent))
            for path in pinned.iterdir():
                if path.name != 'manifest.json':
                    os.link(path, stage/path.name)
            os.link(source, stage/source.name)
            write_metadata(stage, {'status': 'audit_passed', 'consolidation_sha256': digest(campaign/'assembly-audit.json')},
                           list(receipts.values()), next(iter(hashes)), str(campaign.relative_to(root)))
            atomic_json(stage/'manifest.json', {**previous, 'hourly_forcing_included': True,
                        'hourly_forcing_manifest': 'hourly-forcing-manifest.json',
                        'published_at': datetime.now(UTC).isoformat(), 'previous_manifest_sha256': expected,
                        'retained_previous_directory': str(pinned.relative_to(root))})
            check_receipts(receipts.values())
            if digest(destination/'manifest.json') != expected:
                raise ValueError('Publication changed')
            switch_publication(stage, destination)
            results[stream] = {'status': 'published', 'records': item['records'], 'sha256': item['sha256']}
        atomic_json(campaign/'hourly-promotion.json', results)
    return results


def stage_update(root, published, output, end_date, daily_reference, revised_grid_months=()):
    output.mkdir(parents=True, exist_ok=False)
    hourly_forcing_companions(published)
    meta = json.loads((published/'hourly-forcing-manifest.json').read_text())
    source = published/'basin_forcing.hourly.nc'
    if digest(source) != meta['files'][0]['sha256']:
        raise ValueError('Published hourly forcing checksum mismatch')
    if digest(root/'timeseries/static/cnrfc/forecast_basins/weights/manifest.json') != meta['weights_sha256']:
        raise ValueError('Changed hourly forcing weights require rebuild')
    receipts = {i['path']: i for i in meta['input_receipts']}
    with Dataset(source) as ds:
        t = ds['time']
        a, b = num2date([ds['time_bounds'][0, 0], ds['time_bounds'][-1, 1]], t.units)
        start, old_stop = date(a.year, a.month, a.day), date(b.year, b.month, b.day)
        names = list(ds['basin_id'][:])
    end = date.fromisoformat(end_date)
    months = set(affected_months(list(receipts.values()), str(start), str(old_stop-timedelta(days=1)), end_date))
    months.update(m for m in revised_grid_months if start.strftime('%Y-%m') <= m <= end.strftime('%Y-%m'))
    months = sorted(months)
    report = {'status': 'unchanged', 'months_recomputed': months, 'daily_start': str(start), 'daily_end': end_date}
    if not months:
        atomic_json(output/'report.json', report)
        return None
    hours = ((end-start).days+1)*24
    fields = {name: np.full((hours, len(names)), np.nan, dtype=np.float32) for name in FIELDS}
    with Dataset(source) as ds:
        for field in FIELDS:
            fields[field][:len(ds['time'])] = ds[field][:]
    for month in months:
        year, number = map(int, month.split('-'))
        first = max(start, date(year, number, 1))
        last = min(end, date(year, number, calendar.monthrange(year, number)[1]))
        work = output/'months'/month
        child = extract(root, 'nrt', str(first), str(last), work, daily_reference=daily_reference)
        receipts.update({i['path']: i for i in child['inputs']})
        offset = (first-start).days*24
        with Dataset(work/'basin_forcing.hourly.nc') as ds:
            if list(ds['basin_id'][:]) != names:
                raise ValueError('Basin order changed')
            for field in FIELDS:
                fields[field][offset:offset+len(ds['time'])] = ds[field][:]
    target = output/source.name
    with Dataset(source) as template, Dataset(target, 'w', clobber=False) as ds:
        ds.setncatts({k: template.getncattr(k) for k in template.ncattrs()})
        for name, dim in template.dimensions.items():
            ds.createDimension(name, hours if name == 'time' else len(dim))
        for name, old in template.variables.items():
            options = {'fill_value': np.float32(np.nan), 'zlib': True, 'complevel': 2, 'shuffle': True,
                       'chunksizes': (min(744, hours), len(names))} if name in FIELDS else {}
            v = ds.createVariable(name, str if name == 'basin_id' else old.dtype, old.dimensions, **options)
            v.setncatts({k: old.getncattr(k) for k in old.ncattrs() if k != '_FillValue'})
            if name == 'basin_id':
                v[:] = old[:]
            elif name in FIELDS:
                if not np.isfinite(fields[name]).all():
                    raise ValueError('Missing hourly candidate values')
                v[:] = fields[name]
        first_second = template['time_bounds'][0, 0]
        edges = first_second+np.arange(hours+1)*3600
        ds['time_bounds'][:] = np.column_stack([edges[:-1], edges[1:]])
        ds['time'][:] = (edges[:-1]+edges[1:])/2
    check_receipts(receipts.values())
    report['status'] = 'audit_passed'
    write_metadata(output, report, list(receipts.values()), meta['weights_sha256'], str(output.relative_to(root)))
    atomic_json(output/'report.json', report)
    return output
