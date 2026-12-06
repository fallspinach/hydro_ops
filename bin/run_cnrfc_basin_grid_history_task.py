"""Run the year selected by a SLURM array from an immutable campaign plan."""
import json
import os
import subprocess
import sys
from pathlib import Path

from hydro_ops.web.globus_transfer import digest

plan = json.loads(Path(sys.argv[1]).read_text())
entry = plan['tasks'][int(os.environ['SLURM_ARRAY_TASK_ID'])]
if digest(Path(plan['source_basins'])) != plan['source_sha256']:
    raise ValueError('Source basin geometry changed')
subprocess.run([sys.executable, 'bin/cnrfc_basin_grid_year.py', '--basins', plan['source_basins'],
                '--year', str(entry['year']), '--start-date', entry['start_date'], '--end-date', entry['end_date'],
                '--work', entry['work'], '--weights-from', plan['weights'],
                '--workers', str(plan['month_workers_per_year'])], check=True)
