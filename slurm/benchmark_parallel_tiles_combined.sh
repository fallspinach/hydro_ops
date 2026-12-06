#!/bin/bash
#SBATCH --job-name=repair-thermal-tiles4-rain4-combined-7day
#SBATCH --partition=compute-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=128
#SBATCH --tmp=120G
#SBATCH --time=03:00:00
#SBATCH --output=forcing/logs/parallel-tiles-combined-%j.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
"$HYDRO_OPS_PYTHON" bin/benchmark_parallel_rain_combined.py --tile-workers 4 "$@"
