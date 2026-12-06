#!/bin/bash
#SBATCH --job-name=thermal-fixed-pass-summary
#SBATCH --partition=shared-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --time=00:10:00
#SBATCH --output=forcing/logs/thermal-fixed-pass-summary-%j.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
"$HYDRO_OPS_PYTHON" bin/summarize_temperature_candidates.py \
  --campaign forcing/work/temperature-fixed-pass-20261117-v1 \
  --inputs-dir forcing/work/temperature-candidates-20261117-v1/inputs \
  --methods soft_4 range_64 fast_2 fast_4 fast_8
