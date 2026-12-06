"""Extract bounded hourly basin precipitation/temperature without altering publications."""
import argparse
import json
from pathlib import Path

from hydro_ops.basin_hourly_forcing import extract

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stream', choices=['retro', 'nrt'], required=True)
    parser.add_argument('--start', required=True)
    parser.add_argument('--end', required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = extract(Path(__file__).resolve().parents[1], args.stream, args.start, args.end, args.output)
    print(json.dumps({k: v for k, v in report.items() if k != 'inputs'}))
