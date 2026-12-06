"""Inventory representative hours and prepare an isolated, frozen mask weight bank."""
import argparse
import json
import os
import shutil
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import xarray as xr
from netCDF4 import Dataset

from hydro_ops.forcing.operations import OperationalLayout, discover_precipitation_candidates
from hydro_ops.forcing.precipitation import open_precipitation_candidate
from hydro_ops.forcing.precipitation_day import (
    _attach_source_corners,
    _write_native_day,
    _write_source_scrip,
)
from hydro_ops.forcing.stage4_mask_weights import context, identity, mask_key, valid_mask
from hydro_ops.wrf_hydro.production import write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--start', type=datetime.fromisoformat)
    parser.add_argument('--end', type=datetime.fromisoformat, help='Exclusive end date')
    parser.add_argument('--inventory-only', action='store_true')
    parser.add_argument('--inventory-files', type=Path, nargs='+')
    parser.add_argument('--max-masks', type=int, default=4)
    parser.add_argument('--min-hours', type=int, default=1)
    args = parser.parse_args()
    if bool(args.start) != bool(args.end) or (args.start and args.end <= args.start):
        parser.error('Supply an increasing start/end pair')
    if not 1 <= args.max_masks <= 64 or args.min_hours < 1:
        parser.error('Invalid bounded cache selection')
    args.output.mkdir(parents=True, exist_ok=False)
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    scratch = Path(f'/scratch/{os.environ["SLURM_JOB_USER"]}/job_{os.environ["SLURM_JOB_ID"]}/mask-bank')
    scratch.mkdir(parents=True, exist_ok=False)
    layout = OperationalLayout.project_defaults(root)
    executable = shutil.which('cdo')
    report = {'status': 'inventory', 'production_modified': False, 'masks': {}, 'inventory': {},
              'context': context(layout.stage4_conservative, layout.remap_grid, executable)}
    tick = time.monotonic()
    try:
        # Include all halos used by the unchanged seven-day reference builder.
        spans = [(datetime(2003, 2, 6, 19, tzinfo=UTC), 246),
                 (datetime(2003, 7, 6, 19, tzinfo=UTC), 246)]
        if args.start:
            spans = [(args.start.replace(tzinfo=UTC), int((args.end-args.start).total_seconds()/3600))]
        if args.inventory_files:
            spans = []
            for path in args.inventory_files:
                incoming = json.loads(path.read_text())
                if incoming['status'] != 'inventoried' or incoming['context'] != report['context']:
                    raise ValueError('Unaccepted or incompatible inventory')
                for key, row in incoming['inventory'].items():
                    if key in report['inventory']:
                        report['inventory'][key]['hours'] += row['hours']
                    else:
                        report['inventory'][key] = dict(row)
            report['inventory_files'] = list(map(str, args.inventory_files))
        for first, hours in spans:
            current, opened = None, None
            try:
                for hour in range(hours):
                    stamp = first+timedelta(hours=hour)
                    candidates, _ = discover_precipitation_candidates(stamp, layout)
                    path = candidates.get('stage4_archive')
                    if path is None:
                        continue
                    if path != current:
                        if opened is not None:
                            opened.close()
                        opened = xr.open_dataset(path)
                        current = path
                    data = open_precipitation_candidate(path, 'stage4_archive', valid_time=stamp, source=opened)
                    values = data['precipitation_depth'].values[0]
                    mask = np.isfinite(values)
                    key = mask_key(mask)
                    entry = report['inventory'].setdefault(key, {'count': int(mask.sum()), 'hours': 0,
                        'example': str(path), 'time': stamp.isoformat(), 'source_identity': identity(path)})
                    entry['hours'] += 1
                    if hour % 720 == 0:
                        report['last_hour'] = stamp.isoformat()
                        write_json(args.output/'bank.json', report)
            finally:
                if opened is not None:
                    opened.close()
        if args.inventory_only:
            report['status'] = 'inventoried'
            return
        report['status'] = 'generating'
        write_json(args.output/'bank.json', report)
        source_grid = scratch/'source.nc'
        _write_source_scrip(layout.stage4_conservative, source_grid)
        # Bounded bank: at most the four most frequent exact masks; others use fallback.
        common = [k for k in sorted(report['inventory'],
                  key=lambda k: report['inventory'][k]['hours'], reverse=True)
                  if report['inventory'][k]['hours'] >= args.min_hours][:args.max_masks]
        report['cached_inventory_hours'] = sum(report['inventory'][k]['hours'] for k in common)
        report['total_inventory_hours'] = sum(r['hours'] for r in report['inventory'].values())
        report['selection'] = {'max_masks': args.max_masks, 'min_hours': args.min_hours}
        for key in common:
            row = report['inventory'][key]
            source = Path(row['example'])
            if identity(source) != row['source_identity']:
                raise ValueError('Training source changed')
            native = scratch/f'{key}.nc'
            _write_native_day([source], 'stage4_archive', [datetime.fromisoformat(row['time'])], native)
            _attach_source_corners(native, layout.stage4_conservative)
            with Dataset(native) as ds:
                if mask_key(valid_mask(ds['precipitation_depth'][0])) != key:
                    raise ValueError('Normalized example mask changed')
            weight = args.output/f'{key}.nc'
            before = time.monotonic()
            result = subprocess.run([executable, '-O', f'gencon,{layout.remap_grid}',
                f'-setgrid,{source_grid}', '-selname,precipitation_depth', str(native), str(weight)],
                check=True, capture_output=True, text=True)
            with Dataset(weight) as ds, Dataset(native) as source_data:
                mask = np.asarray(ds['src_grid_imask'][:], dtype=bool)
                expected = valid_mask(source_data['precipitation_depth'][0])
                if not np.array_equal(mask.ravel(), expected.ravel()):
                    raise ValueError('Generated weights do not encode the exact input mask')
            report['masks'][key] = {'count': row['count'], 'weights': identity(weight),
                'generation_seconds': time.monotonic()-before, 'diagnostics': result.stdout+result.stderr}
            write_json(args.output/'bank.json', report)
        report['status'] = 'ready'
    except Exception as error:
        report.update(status='failed', error=str(error))
        raise
    finally:
        report['elapsed_seconds'] = time.monotonic()-tick
        write_json(args.output/'bank.json', report)
    print(json.dumps({'status': report['status'], 'unique_masks': len(report['inventory']),
                      'cached_masks': len(report['masks'])}))


if __name__ == '__main__':
    main()
