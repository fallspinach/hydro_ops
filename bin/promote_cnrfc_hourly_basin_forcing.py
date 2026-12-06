"""Promote audited hourly forcing companions, preserving grid and routing archives."""
import json
import os
import sys
from pathlib import Path

from hydro_ops.basin_hourly_archive import promote_history

if __name__ == '__main__':
    print(json.dumps(promote_history(Path(os.environ['HYDRO_OPS_PROJECT_ROOT']), Path(sys.argv[1]).resolve())))
