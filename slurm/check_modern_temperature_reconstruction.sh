#!/bin/bash
#SBATCH --job-name=modern-temperature-equivalence-96h-gate
#SBATCH --partition=shared-128
#SBATCH --account=cnt108
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --time=00:10:00
#SBATCH --output=forcing/logs/modern-temperature-equivalence-check-%j.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
"$HYDRO_OPS_PYTHON" bin/check_modern_temperature_reconstruction.py "$@"
