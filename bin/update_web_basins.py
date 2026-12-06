"""Publish the accepted CNRFC basin archive; resume transfers without rerunning extraction."""
import argparse
import os
from pathlib import Path

from hydro_ops.web.basin_cycle import run

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--extraction-report', type=Path, required=True)
    parser.add_argument('--work', type=Path)
    parser.add_argument('--publish', action='store_true')
    parser.add_argument('--activate-after-success', action='store_true')
    args = parser.parse_args()
    root = Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])
    work = args.work or root/'web/work'/('basin-cycle-'+os.environ['SLURM_JOB_ID'])
    try:
        result = run(root, args.extraction_report, work, publish=args.publish, activate=args.activate_after_success)
        print(result['status'])
    except Exception as error:  # noqa: BLE001 -- do not disclose SDK credentials
        raise SystemExit(f'{type(error).__name__}: see the saved basin web cycle report') from None
