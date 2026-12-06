#!/bin/bash
#SBATCH --job-name=thermal-independent-vs-vectorized-conus
#SBATCH --partition=shared-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=64
#SBATCH --tmp=120G
#SBATCH --time=01:00:00
#SBATCH --array=0-3%4
#SBATCH --output=forcing/logs/thermal-matched-%A_%a.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
days=(2003-01-15 2003-07-15)
methods=(independent fast_8_vectorized)
"$HYDRO_OPS_PYTHON" bin/trial_fullgrid_temperature.py --rows 256 \
 --day "${days[$((SLURM_ARRAY_TASK_ID / 2))]}" --method "${methods[$((SLURM_ARRAY_TASK_ID % 2))]}"
