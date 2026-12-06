#!/bin/bash
#SBATCH --job-name=thermal-fast8-chunk-aligned-stripes
#SBATCH --partition=shared-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=64
#SBATCH --tmp=120G
#SBATCH --time=02:00:00
#SBATCH --array=0-7%8
#SBATCH --output=forcing/logs/thermal-stripe-%A_%a.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
days=(2003-01-15 2003-07-15)
starts=(0 1024 2048 3072)
stops=(1024 2048 3072 3840)
part=$((SLURM_ARRAY_TASK_ID % 4))
"$HYDRO_OPS_PYTHON" bin/trial_fullgrid_temperature.py \
 --day "${days[$((SLURM_ARRAY_TASK_ID / 4))]}" --rows 256 \
 --row-start "${starts[$part]}" --row-stop "${stops[$part]}"
