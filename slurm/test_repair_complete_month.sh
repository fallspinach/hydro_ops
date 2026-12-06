#!/bin/bash
#SBATCH --job-name=repair-Jan2003-complete-month-summary-only
#SBATCH --partition=compute-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=64
#SBATCH --tmp=120G
#SBATCH --time=04:00:00
#SBATCH --output=forcing/logs/repair-complete-month-%j.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
"$HYDRO_OPS_PYTHON" bin/test_repair_complete_month.py
