#!/bin/bash
#SBATCH --job-name=repair-fullgrid-sandbox-publish-retry-summaries
#SBATCH --partition=compute-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=64
#SBATCH --tmp=120G
#SBATCH --time=06:00:00
#SBATCH --output=forcing/logs/repair-fullsize-publication-%j.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
"$HYDRO_OPS_PYTHON" bin/test_fullsize_repair_publication.py "$@"
