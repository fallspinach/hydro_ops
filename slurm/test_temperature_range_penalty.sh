#!/bin/bash
#SBATCH --job-name=thermal-range-penalty-trial
#SBATCH --partition=shared-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --time=00:20:00
#SBATCH --array=0-44%15
#SBATCH --output=forcing/logs/thermal-range-%A_%a.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
months=(1991-10 2003-01 2003-07 2021-10 2025-05)
methods=(independent anchors transition soft_1 soft_4 soft_16 range_4 range_16 range_64)
month=${months[$((SLURM_ARRAY_TASK_ID / 9))]}
method=${methods[$((SLURM_ARRAY_TASK_ID % 9))]}
"$HYDRO_OPS_PYTHON" bin/compare_temperature_candidates.py \
  --inputs "forcing/work/temperature-candidates-20261117-v1/inputs/$month.npz" \
  --output "forcing/work/temperature-range-penalty-20261117-v1/results/$month/$method" \
  --method "$method"
