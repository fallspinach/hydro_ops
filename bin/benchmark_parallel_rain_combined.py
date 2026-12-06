"""Isolated combined repair with four concurrent, independent rain windows."""
import argparse
import json
import multiprocessing
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import benchmark_combined_repair as benchmark
import pandas as pd


def window(argv):
    from benchmark_prism_window_retiming import main
    sys.argv = argv
    return main()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start', default='1982-01-15')
    parser.add_argument('--days', type=int, choices=[7, 14], default=7)
    parser.add_argument('--tile-workers', type=int, choices=[1, 4, 8], default=1)
    args = parser.parse_args()
    if pd.Timestamp(args.start)+pd.Timedelta(days=args.days-1) >= pd.Timestamp('2002-01-01'):
        parser.error('NLDAS-only timing benchmark cannot replace modern radar timing')
    # Each producer owns its scratch/output suffix; only the parent assembles.
    with ProcessPoolExecutor(max_workers=4, mp_context=multiprocessing.get_context('spawn')) as pool:
        futures = {}

        def cached_window():
            if not futures:
                for i, day in enumerate(pd.date_range(args.start, periods=args.days+1)):
                    argv = ['parallel-rain', '--day', str(day.date()), '--audit-current-prism',
                            '--export-reuse-mask', '--tile-rows', '256', '--work-suffix', f'w{i}']
                    futures[str(day.date())] = pool.submit(window, argv)
            return futures[sys.argv[sys.argv.index('--day')+1]].result()

        benchmark.rain_window = cached_window
        sys.argv = [sys.argv[0], '--start', args.start, '--days', str(args.days),
                    '--mode', 'combined', '--tile-workers', str(args.tile_workers)]
        benchmark.main()
    path = (Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])/'forcing/work'
            /f'combined-repair-{os.environ["SLURM_JOB_ID"]}'/'report.json')
    report = json.loads(path.read_text())
    report['rain_window_workers'] = 4
    part = path.with_suffix('.json.part')
    part.write_text(json.dumps(report, indent=2)+'\n')
    part.replace(path)


if __name__ == '__main__':
    main()
