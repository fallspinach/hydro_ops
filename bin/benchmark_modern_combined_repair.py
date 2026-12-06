"""Two-day modern combined candidate; no live publication or scientific acceptance."""
import argparse
import json
import os
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import benchmark_combined_repair as benchmark

from hydro_ops.forcing.operations import OperationalLayout
from hydro_ops.forcing.precipitation_cache import prepare
from hydro_ops.forcing.rain_repair_writer import fingerprint


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--tile-workers', type=int, choices=[1, 4], required=True)
    args = p.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    job = os.environ['SLURM_JOB_ID']
    scratch = Path(f"/scratch/{os.environ['SLURM_JOB_USER']}/job_{job}/modern-timing")
    scratch.mkdir(parents=True, exist_ok=False)
    report_path = root/'forcing/work'/f'modern-combined-{job}.json'
    report = {'status': 'running', 'production_modified': False, 'scientific_acceptance': False,
              'thermal_scope': 'NLDAS reference reconstruction; modern hybrid baseline equivalence not established',
              'hours': {}, 'caches': []}
    tick = time.monotonic()
    try:
        layout = OperationalLayout.project_defaults(root)
        # Two batches cover the three right-closed windows and full six-hour
        # CNRFC blocks. Only owned calendar hours enter the timing inventory.
        for i, first in enumerate((date(2026, 4, 11), date(2026, 4, 13))):
            directory = scratch/f'cache{i}'
            prepare(first, 2, layout, directory, scratch/f'work{i}', remap_workers=2)
            cache = json.loads((directory/'cache.json').read_text())
            report['caches'].append(cache)
            for stamp, identity in cache['outputs'].items():
                if first.isoformat() <= stamp[:10] < (first+timedelta(days=2)).isoformat():
                    path = Path(identity[0])
                    report['hours'][stamp] = {'path': str(path), 'identity': list(fingerprint(path))}
            report_path.write_text(json.dumps(report, indent=2)+'\n')
        report['replay_seconds'] = time.monotonic()-tick
        manifest = scratch/'timing.json'
        manifest.write_text(json.dumps({'status': 'prepared_diagnostic', 'hours': report['hours']})+'\n')
        sys.argv = [sys.argv[0], '--start', '2026-04-12', '--days', '2', '--mode', 'combined',
                    '--tile-workers', str(args.tile_workers), '--timing-manifest', str(manifest)]
        benchmark.main()
        # Source and static identities must still agree after the final writer.
        def verify(value):
            if isinstance(value, dict):
                for item in value.values():
                    verify(item)
            elif isinstance(value, list) and len(value) == 4 and isinstance(value[0], str):
                assert list(fingerprint(Path(value[0]))) == value[1:]
        for cache in report['caches']:
            verify(cache['inputs'])
            verify(cache['static'])
        report['status'] = 'completed_diagnostic'
        report['total_seconds'] = time.monotonic()-tick
        candidate_report = root/'forcing/work'/f'combined-repair-{job}'/'report.json'
        combined = json.loads(candidate_report.read_text())
        combined['modern_replay'] = {'report': str(report_path), 'seconds': report['replay_seconds'],
                                     'end_to_end_seconds': report['total_seconds']}
        candidate_report.write_text(json.dumps(combined, indent=2)+'\n')
    except Exception as exc:
        report.update(status='failed', error=repr(exc), total_seconds=time.monotonic()-tick)
        raise
    finally:
        report_path.write_text(json.dumps(report, indent=2)+'\n')


if __name__ == '__main__':
    main()
