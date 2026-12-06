#!/bin/bash
#SBATCH --job-name=repair-era-StageIV-preMRMS-2day
#SBATCH --partition=compute-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=128
#SBATCH --tmp=240G
#SBATCH --time=04:00:00
#SBATCH --output=forcing/logs/repair-era-%A_%a.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
if [[ $# -gt 0 ]]; then
  exec "$HYDRO_OPS_PYTHON" bin/run_repair_scratch_guard.py --scratch-gib "${HYDRO_OPS_REPAIR_SCRATCH_GIB:-256}" "$HYDRO_OPS_PYTHON" bin/benchmark_repair_era.py "$@"
fi
dates=(2003-01-15 2020-07-15)
"$HYDRO_OPS_PYTHON" bin/benchmark_repair_era.py --start "${dates[${SLURM_ARRAY_TASK_ID:?}]}" --tile-workers 4
