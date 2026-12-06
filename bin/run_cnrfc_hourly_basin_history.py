"""Run one planned year of read-only hourly basin extraction."""
import json
import os
import sys
from pathlib import Path

from hydro_ops.basin_hourly_forcing import extract

plan = json.loads(Path(sys.argv[1]).read_text())
entry = plan['entries'][int(os.environ['SLURM_ARRAY_TASK_ID'])]
result = extract(Path(os.environ['HYDRO_OPS_PROJECT_ROOT']), entry['stream'], entry['start'], entry['end'], entry['output'])
print(json.dumps({k: v for k, v in result.items() if k != 'inputs'}))
