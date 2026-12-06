"""Read-only recent NRT coverage/source inventory for repair planning, not a rebuild."""
import argparse
import json
import os
from pathlib import Path

import numpy as np
from netCDF4 import Dataset, num2date

from hydro_ops.forcing.rain_repair_writer import fingerprint


def inventory_headers(root):
    """Cheap full-archive classification; not a payload or scientific audit."""
    from collections import Counter

    files = sorted((root/'forcing/outputs/conus/nrt/hourly').glob('*/*/*.LDASIN_DOMAIN1'))
    report = {'status': 'running', 'production_modified': False, 'scientific_acceptance': False,
              'scope': 'Header/manifest inventory only; source labels are not per-cell validation',
              'files': [], 'errors': []}
    for path in files:
        row = {'path': str(path), 'identity': list(fingerprint(path))}
        try:
            manifest = path.with_name(path.name+'.manifest.json')
            row['manifest_identity'] = list(fingerprint(manifest))
            m = json.loads(manifest.read_text())
            row['manifest_verified'] = m.get('verified', False)
            with Dataset(path) as ds:
                times = num2date(ds['time'][:], ds['time'].units)
                row.update(day=path.name[:8], records=len(times),
                           source_label=str(getattr(ds, 'forcing_source', 'unknown')),
                           prism_accepted=str(getattr(ds, 'prism_reconciliation_accepted', '')).lower() == 'true',
                           has_gfs_qc='gfs_fallback_qc' in ds.variables)
                row['calendar_complete'] = (len(times) == 24 and
                    [t.strftime('%Y%m%d%H') for t in times] == [path.name[:8]+f'{h:02d}' for h in range(24)])
            row['class'] = ('constrained_nldas_candidate' if row['calendar_complete']
                            and row['source_label'] == 'nldas2' and row['prism_accepted']
                            else 'separate_source_or_constraint_review')
            if (list(fingerprint(path)) != row['identity']
                    or list(fingerprint(manifest)) != row['manifest_identity']):
                raise ValueError('Inventory input changed')
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            row.update(**{'class': 'needs_attention', 'error': repr(exc)})
            report['errors'].append(str(path))
        report['files'].append(row)
    report.update(status='inventory_complete' if files and not report['errors'] else 'needs_attention',
                  counts=dict(Counter(row['class'] for row in report['files'])),
                  file_count=len(files))
    output = root/'forcing/work'/f'nrt-repair-inventory-{os.environ["SLURM_JOB_ID"]}.json'
    output.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'report': str(output), 'status': report['status'], 'counts': report['counts']}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventory-all', action='store_true')
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    if args.inventory_all:
        inventory_headers(root)
        return
    files = sorted((root/'forcing/outputs/conus/nrt/hourly/2026').glob('*/*.LDASIN_DOMAIN1'))[-12:]
    report = {'status': 'running', 'production_modified': False, 'scientific_acceptance': False,
              'scope': 'Read-only recent archive coverage; NOT HRRR/GFS repair equivalence', 'files': []}
    try:
        assert files
        with Dataset(root/'nwm/static/operational/nwm.v3.1.6/domain/wrfinput_CONUS_NLDAS2.nc') as ds:
            active = np.asarray(ds['XLAND'][:]).squeeze() == 1
        for path in files:
            pin = fingerprint(path)
            row = {'path': str(path), 'identity': pin, 'hours': []}
            with Dataset(path) as ds:
                times = num2date(ds['time'][:], ds['time'].units)
                assert 1 <= len(times) <= 24
                assert [t.hour for t in times] == list(range(len(times)))
                for h, stamp in enumerate(times):
                    item = {'time': str(stamp), 'source_ids': {}, 'gfs_flag_cells': 0, 'missing_active': {}}
                    for y in range(0, active.shape[0], 256):
                        region = active[y:y+256]
                        key = (h, slice(y, y+256), slice(None))
                        ids = np.ma.asarray(ds['forcing_source_id'][key]).compressed()
                        for value, count in zip(*np.unique(ids, return_counts=True), strict=True):
                            k = str(int(value))
                            item['source_ids'][k] = item['source_ids'].get(k, 0)+int(count)
                        if 'gfs_fallback_qc' in ds.variables:
                            item['gfs_flag_cells'] += int((np.ma.asarray(ds['gfs_fallback_qc'][key]).filled(0) != 0).sum())
                        for name in ('RAINRATE', 'T2D', 'Q2D', 'LWDOWN', 'PSFC', 'U2D', 'V2D', 'SWDOWN'):
                            values = np.ma.asarray(ds[name][key], dtype='f8').filled(np.nan)
                            item['missing_active'][name] = item['missing_active'].get(name, 0)+int((~np.isfinite(values) & region).sum())
                    row['hours'].append(item)
            assert fingerprint(path) == pin
            report['files'].append(row)
        missing = sum(sum(h['missing_active'].values()) for r in report['files'] for h in r['hours'])
        report['missing_active_values'] = missing
        report['status'] = 'coverage_inventory_complete' if missing == 0 else 'needs_attention'
        if missing:
            raise ValueError('Recent archive has missing active-cell data')
    except Exception as exc:
        report.update(status='needs_attention', error=repr(exc))
        raise
    finally:
        (root/'forcing/work'/f'nrt-repair-source-audit-{os.environ["SLURM_JOB_ID"]}.json').write_text(json.dumps(report, indent=2)+'\n')


if __name__ == '__main__':
    main()
