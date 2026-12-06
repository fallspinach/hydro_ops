#!/bin/bash
#SBATCH --job-name=repair-NRT-HRRR-GFS-coverage-regression
#SBATCH --partition=shared-128
#SBATCH --account=cnt108
#SBATCH --cpus-per-task=8
#SBATCH --time=02:00:00
#SBATCH --output=forcing/logs/nrt-repair-source-audit-%j.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
"$HYDRO_OPS_PYTHON" -m pytest tests/test_gfs_fallback.py tests/test_gfs_publication.py tests/test_gfs_sparse_write.py -q
"$HYDRO_OPS_PYTHON" bin/audit_nrt_repair_sources.py
