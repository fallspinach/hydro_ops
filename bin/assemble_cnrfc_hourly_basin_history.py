"""Verify annual hourly forcing shards and consolidate per stream; no live switch."""
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from netCDF4 import Dataset, date2num

from hydro_ops.basin_hourly_forcing import FIELDS, identity
from hydro_ops.web.globus_transfer import atomic_json, digest


def assemble(plan_path):
    plan_path = Path(plan_path)
    plan = json.loads(plan_path.read_text())
    report = {'status': 'auditing', 'production_modified': False, 'files': []}
    output = plan_path.parent/'time-series'
    output.mkdir(exist_ok=False)
    try:
        for stream in ('retro', 'nrt'):
            entries = [entry for entry in plan['entries'] if entry['stream'] == stream]
            records, receipts, weight_hashes = 0, [], set()
            for entry in entries:
                folder = Path(entry['output'])
                audit = json.loads((folder/'report.json').read_text())
                if audit['status'] != 'audit_passed' or audit['start'] != entry['start'] or audit['end'] != entry['end']:
                    raise ValueError('Unaccepted extraction shard')
                weight_hashes.add(audit['weights_sha256'])
                records += audit['records']
                for item in audit['files']:
                    if digest(folder/item['path']) != item['sha256']:
                        raise ValueError('Shard checksum changed')
                receipts.extend(audit['inputs'])
                receipts.append(audit['daily_reference'])
            if len(weight_hashes) != 1:
                raise ValueError('Mixed spatial weights')
            for item in receipts:
                if identity(Path(item['path'])) != item:
                    raise ValueError('Source revision detected; re-extract affected shard')
            target = output/stream/'basin_forcing.hourly.nc'
            target.parent.mkdir()
            first = Path(entries[0]['output'])/target.name
            with Dataset(first) as template, Dataset(target, 'w', clobber=False) as ds:
                basins = list(template['basin_id'][:])
                ds.setncatts({k: template.getncattr(k) for k in template.ncattrs()})
                ds.createDimension('time', records)
                ds.createDimension('basin', len(basins))
                ds.createDimension('nv', 2)
                ds.createVariable('basin_id', str, ('basin',))[:] = np.asarray(basins, dtype=object)
                for name in ['time', 'time_bounds', *FIELDS]:
                    old = template[name]
                    options = {'zlib': True, 'complevel': 2, 'shuffle': True,
                               'chunksizes': (min(744, records), len(basins)), 'fill_value': np.float32(np.nan)} if name in FIELDS else {}
                    v = ds.createVariable(name, old.dtype, old.dimensions, **options)
                    v.setncatts({k: old.getncattr(k) for k in old.ncattrs() if k != '_FillValue'})
                offset, last_end = 0, None
                for entry in entries:
                    start = datetime.fromisoformat(entry['start']).replace(tzinfo=UTC)
                    end = datetime.fromisoformat(entry['end']).replace(tzinfo=UTC)+timedelta(days=1)
                    count = int((end-start).total_seconds()/3600)
                    if last_end is not None and start != last_end:
                        raise ValueError('Gap/overlap between years')
                    last_end = end
                    with Dataset(Path(entry['output'])/target.name) as current:
                        if list(current['basin_id'][:]) != basins or len(current['time']) != count:
                            raise ValueError('Basin/time shape mismatch')
                        for name in ['time', 'time_bounds', *FIELDS]:
                            old, new = current[name], ds[name]
                            for attr in old.ncattrs():
                                if attr != '_FillValue' and old.getncattr(attr) != new.getncattr(attr):
                                    raise ValueError('Shard encoding/units changed')
                        first_second = date2num(start, ds['time'].units, ds['time'].calendar)
                        for i in range(0, count, 744):
                            stop = min(i+744, count)
                            edges = first_second+np.arange(i, stop+1)*3600
                            expected = np.column_stack([edges[:-1], edges[1:]])
                            np.testing.assert_array_equal(current['time_bounds'][i:stop], expected)
                            np.testing.assert_array_equal(current['time'][i:stop], expected.mean(axis=1))
                            for name in ['time', 'time_bounds', *FIELDS]:
                                values = current[name][i:stop]
                                if not np.isfinite(np.ma.asarray(values).filled(np.nan)).all():
                                    raise ValueError('Nonfinite shard data')
                                ds[name][offset+i:offset+stop] = values
                    offset += count
                if offset != records:
                    raise ValueError('Record count mismatch')
            for item in receipts:
                if identity(Path(item['path'])) != item:
                    raise ValueError('Source changed during consolidation')
            report['files'].append({'stream': stream, 'path': str(target), 'records': records,
                                    'sha256': digest(target), 'bytes': target.stat().st_size})
        report['status'] = 'consolidated_audit_passed'
    except BaseException as exc:
        report.update(status='failed', error=str(exc))
        raise
    finally:
        atomic_json(plan_path.parent/'assembly-audit.json', report)
    print(json.dumps(report))


if __name__ == '__main__':
    assemble(sys.argv[1])
