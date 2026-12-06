#!/bin/bash
#SBATCH --job-name=repair-parallel-rain4-combined-7day-benchmark
#SBATCH --partition=shared-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=64
#SBATCH --tmp=120G
#SBATCH --time=03:00:00
#SBATCH --output=forcing/logs/parallel-rain-combined-%j.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
"$HYDRO_OPS_PYTHON" bin/benchmark_parallel_rain_combined.py "$@"
