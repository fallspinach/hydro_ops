#!/bin/bash
#SBATCH --job-name=repair-isolated-HRRR-GFS-NLDAS-handoff
#SBATCH --partition=compute-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=128
#SBATCH --tmp=240G
#SBATCH --time=04:00:00
#SBATCH --output=forcing/logs/repair-nrt-handoff-%j.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
"$HYDRO_OPS_PYTHON" bin/test_repair_nrt_handoff.py
