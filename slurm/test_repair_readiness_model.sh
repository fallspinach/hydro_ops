#!/bin/bash
#SBATCH --job-name=repair-cnrfc-ucrb-warm-ingestion
#SBATCH --partition=shared-128
#SBATCH --account=cnt108
#SBATCH --nodes=1
#SBATCH --ntasks=64
#SBATCH --cpus-per-task=1
#SBATCH --tmp=120G
#SBATCH --time=03:00:00
#SBATCH --output=nwm/logs/repair-readiness-%A_%a.out
set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?}"
source bin/project_environment.sh
module purge
module load slurm/AWARE/23.02.7 cpu/0.21.2 intel/2023.2.4.31
module load intel-mpi/2021.14.2.9 netcdf-fortran/4.5.3
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
"$HYDRO_OPS_PYTHON" bin/test_repair_readiness_model.py "$@"
