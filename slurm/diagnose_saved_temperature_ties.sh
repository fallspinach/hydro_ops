#!/bin/bash
#SBATCH --job-name=repair-saved-extrema-near-tie-sensitivity
#SBATCH --partition=shared-128
#SBATCH --account=cnt108
#SBATCH --cpus-per-task=4
#SBATCH --time=00:15:00
#SBATCH --output=forcing/logs/temperature-tie-diagnostics-%j.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
"$HYDRO_OPS_PYTHON" bin/diagnose_saved_temperature_ties.py "$@"
