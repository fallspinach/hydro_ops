#!/bin/bash
#SBATCH --job-name=repair-readiness-campaign-final-report
#SBATCH --partition=shared-128
#SBATCH --account=cnt108
#SBATCH --cpus-per-task=1
#SBATCH --time=00:10:00
#SBATCH --output=forcing/logs/repair-readiness-campaign-%j.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
"$HYDRO_OPS_PYTHON" bin/report_repair_readiness_campaign.py "$@"
