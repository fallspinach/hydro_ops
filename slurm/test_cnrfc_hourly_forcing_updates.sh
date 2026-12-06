#!/usr/bin/env bash
#SBATCH --partition=shared-128
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=8
#SBATCH --time=01:00:00
#SBATCH --job-name=cnrfc-hourly-forcing-nochange-revision-extension
#SBATCH --output=nwm/logs/basin-hourly-update-test-%j.out
set -euo pipefail
source "${SLURM_SUBMIT_DIR:?}/bin/project_environment.sh"
"$HYDRO_OPS_PYTHON" bin/test_cnrfc_hourly_forcing_updates.py
"$HYDRO_OPS_PYTHON" bin/test_basin_routing_preservation.py
