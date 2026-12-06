#!/bin/bash
#SBATCH --job-name=repair-HRRR-GFS-temperature-CDO-equivalence
#SBATCH --partition=compute-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=128
#SBATCH --tmp=280G
#SBATCH --time=08:00:00
#SBATCH --output=forcing/logs/repair-hrrr-equivalence-%A_%a.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
"$HYDRO_OPS_PYTHON" bin/validate_hrrr_repaired_temperature.py "$@"
