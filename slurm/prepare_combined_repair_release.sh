#!/bin/bash
#SBATCH --job-name=repair-fourfield-release-metadata-retry-subsets
#SBATCH --partition=shared-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=64
#SBATCH --mem-per-cpu=2000M
#SBATCH --tmp=120G
#SBATCH --time=04:00:00
#SBATCH --output=forcing/logs/combined-release-%j.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
"$HYDRO_OPS_PYTHON" bin/prepare_combined_repair_release.py "$@"
