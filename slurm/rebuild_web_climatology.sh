#!/usr/bin/env bash
#SBATCH --partition=shared-128
#SBATCH --qos=shared-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --mem-per-cpu=2000M
#SBATCH --tmp=2G
#SBATCH --time=08:15:00
#SBATCH --job-name=web-climatology-cutover-full-history
#SBATCH --output=forcing/logs/web-climatology-cutover-%j.out
set -euo pipefail
source "${SLURM_SUBMIT_DIR:?}/bin/project_environment.sh"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
exec "$HYDRO_OPS_PYTHON" bin/rebuild_web_climatology.py "$@"
