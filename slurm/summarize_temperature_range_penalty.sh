#!/bin/bash
#SBATCH --job-name=thermal-range-penalty-summary
#SBATCH --partition=shared-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --time=00:10:00
#SBATCH --output=forcing/logs/thermal-range-summary-%j.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
"$HYDRO_OPS_PYTHON" bin/summarize_temperature_candidates.py \
  --campaign forcing/work/temperature-range-penalty-20261117-v1 \
  --inputs-dir forcing/work/temperature-candidates-20261117-v1/inputs \
  --include-soft --include-range
