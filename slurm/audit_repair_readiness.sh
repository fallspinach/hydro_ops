#!/bin/bash
#SBATCH --job-name=repair-physics-basin-subset-ingestion-gate
#SBATCH --partition=shared-128
#SBATCH --account=cnt108
#SBATCH --cpus-per-task=32
#SBATCH --tmp=120G
#SBATCH --time=02:00:00
#SBATCH --output=forcing/logs/repair-readiness-%j.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
"$HYDRO_OPS_PYTHON" bin/audit_repair_readiness.py "$@"
