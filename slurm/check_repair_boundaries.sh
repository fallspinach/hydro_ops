#!/bin/bash
#SBATCH --job-name=repair-year-leap-overlap-gate
#SBATCH --partition=shared-128
#SBATCH --account=cnt108
#SBATCH --cpus-per-task=8
#SBATCH --time=00:30:00
#SBATCH --output=forcing/logs/repair-boundary-check-%j.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
"$HYDRO_OPS_PYTHON" bin/check_repair_boundaries.py "$@"
