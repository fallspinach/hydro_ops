#!/bin/bash
#SBATCH --job-name=repair-wet-week-4thermal-isolated
#SBATCH --partition=compute-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=128
#SBATCH --tmp=280G
#SBATCH --time=08:00:00
#SBATCH --output=forcing/logs/repair-wet-week-%A_%a.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
dates=(2003-01-10 2026-04-09)
"$HYDRO_OPS_PYTHON" bin/benchmark_repair_era.py --start "${dates[${SLURM_ARRAY_TASK_ID:?}]}" --days 7 --tile-workers 4 "$@"
