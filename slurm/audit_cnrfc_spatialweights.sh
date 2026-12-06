#!/usr/bin/env bash
#SBATCH --partition=shared-128
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=32
#SBATCH --time=02:00:00
#SBATCH --array=0-15%16
#SBATCH --job-name=cnrfc-374-basins-spatialweights-16way-audit
#SBATCH --output=nwm/logs/basin-spatialweights-all-%A_%a.out
set -euo pipefail
source "${SLURM_SUBMIT_DIR:?}/bin/project_environment.sh"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
base_python="$(dirname "$(dirname "$HYDRO_OPS_PYTHON")")/../../bin/python"
exec "$base_python" bin/pilot_cnrfc_spatialweight_runoff.py \
  --all-basins --weights-only --shard-count 16 --shard-index "$SLURM_ARRAY_TASK_ID" \
  --output "timeseries/work/cnrfc-spatialweights-${SLURM_ARRAY_JOB_ID}/shards/${SLURM_ARRAY_TASK_ID}"
