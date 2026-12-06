#!/bin/bash
#SBATCH --job-name=combined-rain-thermal-repair-benchmark
#SBATCH --partition=shared-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=64
#SBATCH --tmp=120G
#SBATCH --time=03:00:00
#SBATCH --output=forcing/logs/combined-repair-%A_%a.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
if [[ $# -gt 0 ]]; then
  "$HYDRO_OPS_PYTHON" bin/run_repair_scratch_guard.py "$HYDRO_OPS_PYTHON" bin/benchmark_combined_repair.py "$@"
else
  modes=(separate combined)
  "$HYDRO_OPS_PYTHON" bin/run_repair_scratch_guard.py "$HYDRO_OPS_PYTHON" bin/benchmark_combined_repair.py --mode "${modes[${SLURM_ARRAY_TASK_ID:?}]}" --days 7
fi
