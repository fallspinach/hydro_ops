#!/bin/bash
#SBATCH --job-name=thermal-fixed-pass-trial
#SBATCH --partition=shared-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --time=00:15:00
#SBATCH --array=0-24%15
#SBATCH --output=forcing/logs/thermal-fixed-pass-%A_%a.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
months=(1991-10 2003-01 2003-07 2021-10 2025-05)
methods=(soft_4 range_64 fast_2 fast_4 fast_8)
month=${months[$((SLURM_ARRAY_TASK_ID / 5))]}
method=${methods[$((SLURM_ARRAY_TASK_ID % 5))]}
"$HYDRO_OPS_PYTHON" bin/compare_temperature_candidates.py \
  --inputs "forcing/work/temperature-candidates-20261117-v1/inputs/$month.npz" \
  --output "forcing/work/temperature-fixed-pass-20261117-v1/results/$month/$method" \
  --method "$method"
