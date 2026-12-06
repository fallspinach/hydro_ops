#!/bin/bash
#SBATCH --job-name=repair-modern-radar-timing-20260411-13
#SBATCH --partition=compute-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=128
#SBATCH --tmp=240G
#SBATCH --time=04:00:00
#SBATCH --output=forcing/logs/modern-repair-timing-%j.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
"$HYDRO_OPS_PYTHON" bin/benchmark_precipitation_multiday.py --start 2026-04-11 --days 3
