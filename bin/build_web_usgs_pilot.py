"""Build a local full-history daily USGS streamflow pilot for explicit station IDs."""
import argparse
import json
from pathlib import Path

from hydro_ops.web.station_usgs import build

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--output', type=Path, required=True)
parser.add_argument('--stations', nargs='+', required=True)
parser.add_argument('--metadata-inventory', type=Path, help='Accepted metadata snapshot; retrieval dates are reported only for exact matches')
args = parser.parse_args()
print(json.dumps(build(Path(__file__).resolve().parents[1], args.output, args.stations, args.metadata_inventory)))
