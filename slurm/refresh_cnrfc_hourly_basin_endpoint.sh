#!/usr/bin/env bash
#SBATCH --partition=shared-128
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --time=02:00:00
#SBATCH --job-name=cnrfc-hourly-basin-forcing-nrt-endpoint-refresh
#SBATCH --output=nwm/logs/basin-hourly-endpoint-%j.out
set -euo pipefail
source "${SLURM_SUBMIT_DIR:?}/bin/project_environment.sh"
exec "$HYDRO_OPS_PYTHON" bin/refresh_cnrfc_hourly_basin_endpoint.py "$@"
