#!/bin/bash
#SBATCH --job-name=repair-publication-retry-summary-contracts
#SBATCH --partition=shared-128
#SBATCH --account=cnt108
#SBATCH --cpus-per-task=8
#SBATCH --tmp=20G
#SBATCH --time=01:00:00
#SBATCH --output=forcing/logs/repair-publication-contracts-%j.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
"$HYDRO_OPS_PYTHON" -m pytest -q tests/test_repair_batch.py tests/test_repair_transaction.py tests/test_rain_repair_writer.py tests/test_rain_summary_repair.py tests/test_rain_summary_publication.py tests/test_forcing_temporal_summary.py tests/test_gfs_fallback.py tests/test_gfs_publication.py tests/test_gfs_sparse_write.py --junitxml="forcing/work/repair-publication-contracts-${SLURM_JOB_ID}.xml"
