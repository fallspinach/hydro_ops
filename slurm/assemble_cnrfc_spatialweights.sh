#!/usr/bin/env bash
#SBATCH --partition=shared-128
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --time=00:30:00
#SBATCH --job-name=cnrfc-374-basins-spatialweights-consolidation-audit
#SBATCH --output=nwm/logs/basin-spatialweights-assembly-%j.out
set -euo pipefail
source "${SLURM_SUBMIT_DIR:?}/bin/project_environment.sh"
exec "$HYDRO_OPS_PYTHON" bin/assemble_cnrfc_spatialweights.py "$@"
