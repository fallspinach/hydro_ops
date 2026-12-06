#!/bin/bash
#SBATCH --job-name=repair-overlap-year-leap-boundary
#SBATCH --partition=compute-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=128
#SBATCH --tmp=120G
#SBATCH --time=02:00:00
#SBATCH --output=forcing/logs/repair-boundary-%A_%a.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
dates=(1999-12-31 2000-01-01 2000-02-28 2000-02-29)
"$HYDRO_OPS_PYTHON" bin/benchmark_combined_repair.py --start "${dates[${SLURM_ARRAY_TASK_ID:?}]}" --days 2 --mode combined --tile-workers 4
