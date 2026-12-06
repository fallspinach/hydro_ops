"""Compare accepted basin forcing against an alternative Date/T2D(C)/PREC(mm) CSV."""
import argparse
import json
from pathlib import Path

from hydro_ops.basin_forcing_comparison import compare

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--alternative', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--basin', default='GYRC1')
    parser.add_argument('--alternative-labeling', choices=['start', 'end'], default='end',
                        help='Use start to shift alternative timestamps forward one hour before comparison')
    args = parser.parse_args()
    print(json.dumps(compare(Path(__file__).resolve().parents[1], args.alternative, args.output,
                             args.basin, args.alternative_labeling), indent=2))
