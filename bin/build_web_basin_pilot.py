"""Create a local combined CNRFC basin pilot; no remote upload or cron changes."""
import argparse
import json
from pathlib import Path

from hydro_ops.web.basin_pilot import DEFAULT_BASINS, build

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument('--basins', nargs='+', default=DEFAULT_BASINS)
    selection.add_argument('--all-basins', action='store_true')
    parser.add_argument('--start', help='Optional common start override; otherwise hourly Oct 2025, daily Oct 2015, monthly full history')
    parser.add_argument('--end', default='2026-11-16')
    parser.add_argument('--operational', action='store_true', help='Use operational collection metadata')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if args.all_basins:
        ids = [json.loads((root/f'timeseries/outputs/cnrfc/{s}/forecast_basins/manifest.json').read_text())['basin_ids']
               for s in ('retro', 'nrt')]
        if set(ids[0]) != set(ids[1]):
            raise ValueError('Retro/NRT basin membership differs')
        args.basins = sorted(ids[0])
    print(json.dumps(build(root, args.output, args.basins, args.start, args.end, operational=args.operational)))
