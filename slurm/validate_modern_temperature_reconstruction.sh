#!/bin/bash
#SBATCH --job-name=modern-NLDAS-temperature-production-equivalence
#SBATCH --partition=shared-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=64
#SBATCH --tmp=120G
#SBATCH --time=02:00:00
#SBATCH --output=forcing/logs/modern-temperature-equivalence-%A_%a.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
"$HYDRO_OPS_PYTHON" bin/validate_modern_temperature_reconstruction.py
