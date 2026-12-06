"""Build/cache all USGS station exports and optionally publish to the production path."""
import argparse
import json
from pathlib import Path

from hydro_ops.web.usgs_publication import run

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--workers', type=int, choices=range(1, 17), default=8)
parser.add_argument('--publish', action='store_true')
parser.add_argument('--metadata-inventory', type=Path)
parser.add_argument('--timeout', type=int, default=18000)
args = parser.parse_args()
try:
    result = run(Path(__file__).resolve().parents[1], workers=args.workers, publish=args.publish,
                 metadata_inventory=args.metadata_inventory, timeout=args.timeout)
    print(json.dumps(result))
except Exception as error:  # noqa: BLE001 -- SDK exceptions must not disclose authentication details.
    raise SystemExit(type(error).__name__+': USGS publication stopped; inspect web/status/stations/usgs and deployment receipts') from None
